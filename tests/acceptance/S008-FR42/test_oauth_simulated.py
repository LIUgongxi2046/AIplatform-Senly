import asyncio
import json
import secrets
from base64 import b64encode
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address
from pathlib import Path
from ssl import PROTOCOL_TLS_SERVER, SSLContext, create_default_context
from threading import Thread
from urllib.parse import parse_qs
from uuid import uuid4

import pytest
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from pydantic import SecretStr
from senly.contracts.governance_upgrade_models import CredentialBrokerBindingView
from senly.identity.errors import IdentityFailure
from senly.plugins.credentials import ACCESS_TOKEN, TOKEN_EXCHANGE, OAuthBroker


def localhost_tls(directory: Path) -> tuple[SSLContext, SSLContext]:
    key = Ed25519PrivateKey.generate()
    subject = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "SIMULATED FR42 IdP")])
    now = datetime.now(UTC)
    certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(minutes=1))
                   .not_valid_after(now + timedelta(minutes=20))
                   .add_extension(x509.SubjectAlternativeName([x509.IPAddress(IPv4Address("127.0.0.1"))]),
                                  critical=False).sign(key, algorithm=None))
    cert_path, key_path = directory / "idp.pem", directory / "idp-key.pem"
    cert_path.write_bytes(certificate.public_bytes(Encoding.PEM))
    key_path.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
    key_path.chmod(0o600)
    server = SSLContext(PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert_path, key_path)
    return server, create_default_context(cafile=cert_path)


def test_c08_https_exchange_receives_employee_identity_and_revocation_blocks(tmp_path):
    client_secret = secrets.token_urlsafe(32)
    employee_token, access_token = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    auth = "Basic " + b64encode(f"inventory:{client_secret}".encode()).decode("ascii")
    exchanges: list[str] = []
    calls: list[str] = []
    authorized = True

    class SimulatedIdentityProvider(BaseHTTPRequestHandler):
        def do_POST(self):
            data = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
            exchanges.append(self.path)
            fields = {
                "grant_type": [TOKEN_EXCHANGE], "subject_token": [employee_token],
                "subject_token_type": [ACCESS_TOKEN], "requested_token_type": [ACCESS_TOKEN],
                "audience": ["inventory"], "scope": ["inventory.read"],
            }
            valid = (self.path == "/oauth2/token" and self.headers.get("Authorization") == auth
                     and data == fields)
            response = (
                {"access_token": access_token, "token_type": "Bearer", "expires_in": 90,
                 "issued_token_type": ACCESS_TOKEN, "scope": "inventory.read"}
                if valid else {"error": "invalid_grant", "error_description": employee_token}
            )
            content = json.dumps(response).encode()
            self.send_response(200 if valid else 401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, _format, *_args):
            return None

    async def employee_assertion() -> SecretStr:
        if not authorized:
            raise IdentityFailure(403, "OBO_DELEGATION_DENIED", "员工授权已经撤销")
        return SecretStr(employee_token)

    async def dispatch(token: SecretStr) -> dict[str, str]:
        assert secrets.compare_digest(token.get_secret_value(), access_token)
        calls.append("inventory.read")
        return {"inventory_status": "Available"}

    server_tls, client_tls = localhost_tls(tmp_path)
    with ThreadingHTTPServer(("127.0.0.1", 0), SimulatedIdentityProvider) as server:
        server.socket = server_tls.wrap_socket(server.socket, server_side=True)
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        endpoint = f"https://127.0.0.1:{server.server_port}/oauth2/token"
        binding = CredentialBrokerBindingView.model_validate({
            "binding_id": uuid4(), "environment_id": uuid4(), "organization_id": uuid4(),
            "plugin_id": uuid4(), "token_endpoint": endpoint,
            "delegated_scopes": ["inventory.read"],
            "client_id": "inventory", "secret_mask": "sec_••••****", "kms_key_ref": "kms:simulated",
            "version": "1", "updated_at": datetime.now(UTC),
        })
        broker = OAuthBroker(frozenset({endpoint}), client_tls)

        async def call(authorize=employee_assertion):
            return await broker.execute(binding, SecretStr(client_secret), "inventory",
                                        frozenset({"inventory.read"}), authorize, dispatch)

        async def invalid_assertion() -> SecretStr:
            return SecretStr("invalid-simulated-subject")

        try:
            assert asyncio.run(call()) == {"inventory_status": "Available"}
            with pytest.raises(IdentityFailure) as denied:
                asyncio.run(call(invalid_assertion))
            assert denied.value.status_code == 401
            assert employee_token not in str(denied.value)
            authorized = False
            with pytest.raises(IdentityFailure) as revoked:
                asyncio.run(call())
            assert revoked.value.status_code == 403
            assert exchanges == ["/oauth2/token", "/oauth2/token"]
            assert calls == ["inventory.read"]
        finally:
            server.shutdown()
            worker.join()
