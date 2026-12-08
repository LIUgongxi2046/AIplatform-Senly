from asyncio import timeout
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from os import urandom
from ssl import CERT_REQUIRED, SSLContext, TLSVersion
from typing import Annotated
from uuid import UUID, uuid4

from authlib.integrations.httpx_client import OAuth2ClientAuth
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from httpx2 import AsyncClient
from pydantic import AnyUrl, BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import MetaData, Table, select
from sqlalchemy.engine import Engine, RowMapping

from senly.contracts.governance_upgrade_models import (
    CredentialBrokerBindingView,
    DelegatedScope,
    IdentifierCode,
)
from senly.contracts.versions import require_version_match
from senly.identity.models import TrustedExecutionContext
from senly.plugins.packages import PluginPackages, failure, scoped, scoped_transaction
from senly.plugins.security import is_allowed_endpoint

ACCESS_TOKEN = "urn:ietf:params:oauth:token-type:access_token"
TOKEN_EXCHANGE = "urn:ietf:params:oauth:grant-type:token-exchange"


class SecretVault:
    def __init__(self, key: bytes) -> None:
        self.cipher = AESGCM(key)

    @classmethod
    def generate(cls):
        return cls(AESGCM.generate_key(bit_length=256))

    def seal(self, environment: UUID, organization: UUID, binding: UUID, secret: str) -> bytes:
        nonce = urandom(12)
        aad = b"senly:cp26:credential:v1:" + environment.bytes + organization.bytes + binding.bytes
        return nonce + self.cipher.encrypt(nonce, secret.encode("utf-8"), aad)

    def open(self, environment: UUID, organization: UUID, binding: UUID,
             payload: bytes) -> SecretStr:
        aad = b"senly:cp26:credential:v1:" + environment.bytes + organization.bytes + binding.bytes
        raw = self.cipher.decrypt(payload[:12], payload[12:], aad)
        return SecretStr(raw.decode("utf-8"))


class CredentialInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    expected_version: Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]
    plugin_id: UUID
    token_endpoint: AnyUrl
    delegated_scopes: Annotated[list[DelegatedScope], Field(min_length=1)]
    client_id: IdentifierCode
    client_secret: Annotated[SecretStr, Field(min_length=8, max_length=512)]


class CredentialBindings:
    def __init__(self, packages: PluginPackages, vault: SecretVault,
                 key_ref: str, endpoints: frozenset[str]) -> None:
        self.packages = packages
        self.vault = vault
        self.key_ref = key_ref
        self.endpoints = endpoints
        self.table = Table("credential_broker_binding", MetaData(), schema="plugins",
                           autoload_with=packages.engine, resolve_fks=False)
        self.public_columns = tuple(
            self.table.c[f] for f in CredentialBrokerBindingView.model_fields
        )

    @staticmethod
    def view(row: RowMapping) -> CredentialBrokerBindingView:
        return CredentialBrokerBindingView.model_validate(
            dict(row) | {"version": str(row["version"])}
        )

    def list(self, context: TrustedExecutionContext) -> list[CredentialBrokerBindingView]:
        with scoped_transaction(self.packages.engine, context) as connection:
            rows = connection.execute(select(*self.public_columns).where(
                *scoped(self.table, context),
            ).order_by(self.table.c.updated_at.desc())).mappings()
            return [self.view(row) for row in rows]

    def read_for_execution(
        self, engine: Engine, context: TrustedExecutionContext, plugin_id: UUID,
    ) -> tuple[CredentialBrokerBindingView, SecretStr]:
        if context.action not in {"plugin.credential.test", "mcp.invoke", "mcp.write"}:
            raise failure(403, "OBO_DELEGATION_DENIED", "当前授权不允许委托换票")
        with scoped_transaction(engine, context) as connection:
            row = connection.execute(select(
                *self.public_columns, self.table.c.client_secret_cipher,
            ).where(*scoped(self.table, context), self.table.c.plugin_id == plugin_id)
            ).mappings().one_or_none()
            if row is None or row["kms_key_ref"] != self.key_ref:
                raise failure(403, "OBO_DELEGATION_DENIED", "当前插件没有可用的委托凭据")
            view = self.view({column.name: row[column.name] for column in self.public_columns})
            secret = self.vault.open(
                context.environment_id, context.organization_id, view.binding_id,
                row["client_secret_cipher"],
            )
            return view, secret

    def save(self, context: TrustedExecutionContext, body: CredentialInput,
             version: str) -> CredentialBrokerBindingView:
        require_version_match(version, body.expected_version)
        endpoint = str(body.token_endpoint)
        if not is_allowed_endpoint(endpoint, list(self.endpoints)):
            raise failure(422, "PLUGIN_IDP_NOT_ALLOWED", "委托端点未获批准")
        scopes = [value.root for value in body.delegated_scopes]
        if any(not value.isascii() or any(char.isspace() for char in value) for value in scopes):
            raise failure(422, "PLUGIN_DELEGATED_SCOPE_INVALID", "委托权限格式无效")
        table = self.table
        with scoped_transaction(self.packages.engine, context) as connection:
            package = self.packages.lookup(connection, context, body.plugin_id, lock=True)
            if package["status"] != "Published":
                raise failure(422, "PLUGIN_NOT_PUBLISHED", "仅可为已上架插件保存凭据")
            prior = connection.execute(select(*self.public_columns).where(
                *scoped(table, context), table.c.plugin_id == body.plugin_id,
            )).mappings().one_or_none()
            require_version_match(version, prior["version"] if prior else 1)
            binding = prior["binding_id"] if prior else uuid4()
            cipher = self.vault.seal(context.environment_id, context.organization_id, binding,
                                     body.client_secret.get_secret_value())
            values = {
                "token_endpoint": endpoint, "delegated_scopes": scopes,
                "client_id": body.client_id.root,
                "client_secret_cipher": cipher, "secret_mask": "sec_••••****",
                "kms_key_ref": self.key_ref, "updated_at": datetime.now(UTC),
                "version": prior["version"] + 1 if prior else 2,
            }
            statement = table.update().where(*scoped(table, context), table.c.binding_id == binding)
            if prior is None:
                statement = table.insert().values(
                    environment_id=context.environment_id, organization_id=context.organization_id,
                    plugin_id=body.plugin_id, binding_id=binding,
                )
            result = connection.execute(statement.values(**values).returning(*self.public_columns))
            return self.view(result.mappings().one())


class ExchangedToken(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    access_token: SecretStr
    token_type: str
    issued_token_type: str
    expires_in: Annotated[int, Field(gt=0, le=3600)]
    scope: str | None = None


type Reauthorize = Callable[[], Awaitable[SecretStr]]


class OAuthBroker:
    def __init__(self, endpoints: frozenset[str], tls: SSLContext) -> None:
        if not tls.check_hostname or tls.verify_mode != CERT_REQUIRED:
            raise ValueError("委托换票需要验证 TLS 证书与主机名")
        tls.minimum_version = TLSVersion.TLSv1_2
        self.endpoints = endpoints
        self.tls = tls

    async def execute[T](self, binding: CredentialBrokerBindingView, secret: SecretStr,
                         audience: str, required_scopes: frozenset[str],
                         reauthorize: Reauthorize,
                         dispatch: Callable[[SecretStr], Awaitable[T]]) -> T:
        endpoint = str(binding.token_endpoint)
        if (not is_allowed_endpoint(endpoint, list(self.endpoints)) or not required_scopes
                or not required_scopes.issubset(value.root for value in binding.delegated_scopes)):
            raise failure(403, "OBO_DELEGATION_DENIED", "委托端点或权限未获批准")
        assertion = await reauthorize()
        auth = OAuth2ClientAuth(binding.client_id, secret.get_secret_value(), "client_secret_basic")
        async with timeout(3), AsyncClient(
            verify=self.tls, timeout=3, trust_env=False, follow_redirects=False,
        ) as client:
            response = await client.post(endpoint, auth=auth, data={
                "grant_type": TOKEN_EXCHANGE, "subject_token": assertion.get_secret_value(),
                "subject_token_type": ACCESS_TOKEN, "requested_token_type": ACCESS_TOKEN,
                "audience": audience, "scope": " ".join(sorted(required_scopes)),
            })
            if not response.is_success:
                raise failure(401, "OBO_DELEGATION_DENIED", "员工委托换票失败")
            token = ExchangedToken.model_validate_json(response.content)
        if (token.token_type.casefold() != "bearer" or token.issued_token_type != ACCESS_TOKEN
                or (token.scope is not None and frozenset(token.scope.split()) != required_scopes)):
            raise failure(403, "OBO_DELEGATION_DENIED", "委托令牌不满足当前调用需求")
        await reauthorize()
        return await dispatch(token.access_token)
