from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

import httpx2 as httpx
import pytest
from fastapi import APIRouter, FastAPI
from pydantic import HttpUrl, SecretStr
from senly.app import (
    DomainInstallerEntry,
    create_platform_app,
    load_real_model_settings,
)
from senly.identity.models import IdentitySettings
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider
from senly.identity.simulation import SimulatedIdentityStore
from senly.model_gateway.real_adapter import (
    RealModelConversationAdapter,
    RealModelSettings,
)
from starlette.testclient import TestClient

from deploy.real_model_adapter import (
    RealModelConversationAdapter as CompatRealModelConversationAdapter,
)
from deploy.real_model_adapter import (
    RealModelSettings as CompatRealModelSettings,
)


def _identity_settings(
    mode: Literal["SIMULATED", "PRODUCTION"] = "SIMULATED",
) -> IdentitySettings:
    return IdentitySettings(
        environment_id=uuid4(),
        mode=mode,
        issuer="https://idp.example.internal",
        audience="senly-platform",
        jwks_uri=HttpUrl("https://idp.example.internal/jwks.json"),
        authorization_endpoint=HttpUrl("https://idp.example.internal/authorize"),
        token_endpoint=HttpUrl("https://idp.example.internal/token"),
        allowed_algorithms=("RS256",),
        web_origin=HttpUrl("https://localhost:5199"),
        client_id="senly-web",
        client_secret_ref=uuid4(),
        oidc_session_secret_ref=uuid4(),
        session_lifetime_seconds=3600,
        authorization_lifetime_seconds=300,
        max_access_token_lifetime_seconds=900,
    )


def _secret_provider(settings: IdentitySettings) -> SimulatedSecretProvider:
    consumer_id = uuid4()
    now = datetime.now(UTC)
    valid_until = now + timedelta(hours=1)
    return SimulatedSecretProvider(
        consumer_id,
        (
            SecretVersion(
                credential_ref=settings.oidc_session_secret_ref,
                version_id=uuid4(),
                environment_id=settings.environment_id,
                consumer_ids=frozenset({consumer_id}),
                purpose="oidc.browser_binding",
                valid_from=now - timedelta(minutes=1),
                valid_until=valid_until,
                revoked_at=None,
                value=SecretStr("senly-test-oidc-browser-binding-secret-value-001"),
            ),
            SecretVersion(
                credential_ref=settings.client_secret_ref,
                version_id=uuid4(),
                environment_id=settings.environment_id,
                consumer_ids=frozenset({consumer_id}),
                purpose="oidc.client_authentication",
                valid_from=now - timedelta(minutes=1),
                valid_until=valid_until,
                revoked_at=None,
                value=SecretStr("senly-test-oidc-client-secret-value-001"),
            ),
        ),
    )


def test_create_platform_app_rejects_simulated_dependencies_in_production() -> None:
    settings = _identity_settings("PRODUCTION")
    store = SimulatedIdentityStore()
    secrets = _secret_provider(settings)
    with httpx.Client() as http_client:
        with pytest.raises(ValueError, match="生产环境不能使用模拟身份存储"):
            create_platform_app(settings, store, http_client, secrets)


def test_create_platform_app_installs_domains_and_exposes_healthz() -> None:
    settings = _identity_settings("SIMULATED")
    store = SimulatedIdentityStore()
    secrets = _secret_provider(settings)
    ready = True

    def install_demo_domain(app: FastAPI) -> None:
        router = APIRouter(prefix="/api/v1/demo")

        @router.get("/ping")
        def ping() -> dict[str, bool]:
            return {"ok": True}

        app.include_router(router)

    with httpx.Client() as http_client:
        app = create_platform_app(
            settings,
            store,
            http_client,
            secrets,
            domain_installers=(
                DomainInstallerEntry(name="demo", installer=install_demo_domain),
            ),
            readiness_check=lambda: ready,
        )

    assert app.state.installed_domains == ("demo",)
    with TestClient(app, base_url="https://localhost") as client:
        healthy = client.get("/healthz")
        assert healthy.status_code == 200
        assert healthy.json() == {
            "status": "ok",
            "mode": "SIMULATED",
            "installed_domains": ["demo"],
        }
        assert client.get("/api/v1/demo/ping").json() == {"ok": True}

        ready = False
        degraded = client.get("/healthz")
        assert degraded.status_code == 503
        assert degraded.json() == {"status": "degraded", "mode": "SIMULATED"}


def test_create_platform_app_rejects_duplicate_domain_names() -> None:
    settings = _identity_settings("SIMULATED")
    store = SimulatedIdentityStore()
    secrets = _secret_provider(settings)
    entry = DomainInstallerEntry(name="knowledge", installer=lambda _app: None)
    with httpx.Client() as http_client:
        with pytest.raises(ValueError, match="领域装配名称重复"):
            create_platform_app(
                settings,
                store,
                http_client,
                secrets,
                domain_installers=(entry, entry),
            )


def test_real_adapter_reexports_match_package_symbols(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert CompatRealModelSettings is RealModelSettings
    assert CompatRealModelConversationAdapter is RealModelConversationAdapter
    monkeypatch.delenv("SENLY_REAL_MODEL_BASE_URL", raising=False)
    monkeypatch.delenv("SENLY_REAL_MODEL_NAME", raising=False)
    monkeypatch.delenv("SENLY_REAL_MODEL_API_KEY", raising=False)
    assert load_real_model_settings() is None
