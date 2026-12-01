from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

import httpx2 as httpx
from fastapi import FastAPI
from fastapi.responses import JSONResponse

from senly.identity.application import create_application
from senly.identity.models import IdentitySettings
from senly.identity.secrets import SecretProvider
from senly.identity.store import IdentityStore
from senly.model_gateway.real_adapter import RealModelSettings


@runtime_checkable
class DomainInstaller(Protocol):
    name: str

    def install(self, app: FastAPI) -> None: ...


@dataclass(frozen=True)
class DomainInstallerEntry:
    name: str
    installer: Callable[[FastAPI], None]

    def install(self, app: FastAPI) -> None:
        self.installer(app)


def load_real_model_settings() -> RealModelSettings | None:
    return RealModelSettings.from_env()


def create_platform_app(
    settings: IdentitySettings,
    store: IdentityStore,
    http_client: httpx.Client,
    secret_provider: SecretProvider,
    *,
    domain_installers: Sequence[DomainInstaller | DomainInstallerEntry] = (),
    readiness_check: Callable[[], bool] | None = None,
) -> FastAPI:
    app = create_application(settings, store, http_client, secret_provider)
    installed_domains: list[str] = []
    seen_domains: set[str] = set()
    for entry in domain_installers:
        domain_name = entry.name.strip()
        if not domain_name:
            raise ValueError("领域装配名称不能为空")
        if domain_name in seen_domains:
            raise ValueError(f"领域装配名称重复: {domain_name}")
        entry.install(app)
        seen_domains.add(domain_name)
        installed_domains.append(domain_name)

    app.state.installed_domains = tuple(installed_domains)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> JSONResponse:
        ready = True if readiness_check is None else bool(readiness_check())
        if not ready:
            return JSONResponse(
                {"status": "degraded", "mode": settings.mode},
                status_code=503,
            )
        return JSONResponse(
            {
                "status": "ok",
                "mode": settings.mode,
                "installed_domains": list(app.state.installed_domains),
            },
            status_code=200,
        )

    return app
