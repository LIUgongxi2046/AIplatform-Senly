from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    SecretStr,
    model_validator,
)

from senly.contracts.core_models import CapabilityView, MembershipView, PrincipalView

type Version = Annotated[str, Field(pattern="^[1-9][0-9]*$")]
type Digest = Annotated[str, Field(pattern="^[a-f0-9]{64}$")]


class IdentitySettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    environment_id: UUID
    mode: Literal["SIMULATED", "PRODUCTION"]
    issuer: Annotated[str, Field(min_length=1)]
    audience: Annotated[str, Field(min_length=1)]
    jwks_uri: HttpUrl
    authorization_endpoint: HttpUrl
    token_endpoint: HttpUrl
    allowed_algorithms: tuple[
        Literal["RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512"],
        ...,
    ] = Field(min_length=1)
    web_origin: HttpUrl
    client_id: Annotated[str, Field(min_length=1)]
    client_secret_ref: UUID
    oidc_session_secret_ref: UUID
    session_lifetime_seconds: int = Field(gt=0)
    authorization_lifetime_seconds: int = Field(gt=0)
    max_access_token_lifetime_seconds: int = Field(gt=0)
    auto_bind_default_scope: bool = False

    @model_validator(mode="after")
    def validate_endpoints(self) -> Self:
        issuer = HttpUrl(self.issuer)
        for endpoint in (
            issuer,
            self.jwks_uri,
            self.authorization_endpoint,
            self.token_endpoint,
            self.web_origin,
        ):
            if (
                endpoint.scheme != "https"
                or endpoint.username is not None
                or endpoint.password is not None
                or endpoint.fragment is not None
            ):
                raise ValueError("身份服务地址必须使用HTTPS并且不包含用户凭据或fragment")
        if issuer.query is not None:
            raise ValueError("issuer不能包含query")
        if self.web_origin.path not in {None, "/"} or self.web_origin.query is not None:
            raise ValueError("web_origin只能包含HTTPS源地址")
        return self


class ScopedMembership(MembershipView):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID


class ResourceGrant(CapabilityView):
    model_config = ConfigDict(extra="forbid", frozen=True)

    grant_id: UUID
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    revoked_at: AwareDatetime | None
    approval_ref: UUID


class ServiceOwnership(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    organization_id: UUID
    department_id: UUID
    responsible_employee_id: UUID
    cost_center_id: UUID
    budget_scope_id: UUID
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    approval_ref: UUID


class ServiceDelegation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    delegation_id: UUID
    environment_id: UUID
    organization_id: UUID
    executor_id: UUID
    initiator_id: UUID
    initiator_issuer: str
    initiator_subject: str
    initiator_authentication_version: Version
    executor_authentication_version: Version
    department_id: UUID
    responsible_employee_id: UUID
    cost_center_id: UUID
    budget_scope_id: UUID
    resource_ids: tuple[UUID, ...] = Field(min_length=1)
    actions: tuple[str, ...] = Field(min_length=1)
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    revoked_at: AwareDatetime | None
    approval_ref: UUID


class IdentityRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID
    issuer: str
    subject: str
    principal: PrincipalView
    enabled: bool
    authentication_version: Version
    tokens_valid_after: AwareDatetime
    allowed_client_ids: tuple[str, ...] = Field(min_length=1)
    memberships: tuple[ScopedMembership, ...]
    grants: tuple[ResourceGrant, ...]
    policy_version: Version
    service_ownership: ServiceOwnership | None
    delegations: tuple[ServiceDelegation, ...]


class SessionValidity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID
    principal_id: UUID
    authentication_version: Version
    expires_at: AwareDatetime
    revoked_at: AwareDatetime | None


class SessionRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID
    session_digest: Digest
    csrf_digest: Digest
    principal_id: UUID
    issuer: str
    subject: str
    client_id: str
    authentication_version: Version
    created_at: AwareDatetime
    expires_at: AwareDatetime
    revoked_at: AwareDatetime | None


class AuthorizationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    state_digest: Digest
    binding_digest: Digest
    nonce: SecretStr
    code_verifier: SecretStr
    expires_at: AwareDatetime


class BrowserSession(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    session_cookie: SecretStr
    csrf_cookie: SecretStr
    record: SessionRecord


class AuthenticatedIdentity(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    principal_id: UUID
    issuer: str
    subject: str
    client_id: str
    transport: Literal["BEARER", "SESSION"]
    issued_at: AwareDatetime
    expires_at: AwareDatetime
    token_id: str | None
    session_digest: Digest | None


class AccessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    action: Annotated[str, Field(min_length=1, max_length=64)]
    purpose: Annotated[str, Field(min_length=1, max_length=128)]
    delegation_id: UUID | None = None


class TrustedExecutionContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID
    organization_id: UUID
    resource_id: UUID
    action: str
    purpose: str
    initiator_id: UUID
    executor_id: UUID
    department_id: UUID | None
    responsible_employee_id: UUID | None
    cost_center_id: UUID | None
    budget_scope_id: UUID | None
    delegation_id: UUID | None
    delegation_approval_ref: UUID | None
    grant_id: UUID
    approval_ref: UUID
    policy_version: Version
    initiator_policy_version: Version
    checked_at: AwareDatetime
