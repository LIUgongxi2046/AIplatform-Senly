import hashlib
import hmac
import math
import secrets
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import cast
from uuid import UUID

import httpx2 as httpx
from fastapi import Request
from fastapi.security import HTTPAuthorizationCredentials
from joserfc import jwt
from joserfc.errors import InvalidClaimError
from joserfc.jwk import KeySet
from pydantic import SecretStr

from senly.contracts.core_models import (
    CapabilityView,
    Kind,
    MembershipView,
    SessionScopeSelectionInput,
    SessionView,
)
from senly.contracts.models import RecoveryAction
from senly.contracts.signing import parameter_digest
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AccessRequest,
    AuthenticatedIdentity,
    BrowserSession,
    IdentityRecord,
    IdentitySettings,
    ResourceGrant,
    SessionRecord,
    SessionValidity,
    TrustedExecutionContext,
)
from senly.identity.scopes import scope_is_current, selection_expiry
from senly.identity.store import IdentityStore


class IdentityService:
    def __init__(
        self, settings: IdentitySettings, store: IdentityStore, http_client: httpx.Client
    ) -> None:
        self.settings = settings
        self.store = store
        self.http_client = http_client
        self.organization_names: Callable[[set[UUID]], dict[UUID, str]] | None = None

    def authenticate(
        self, request: Request, credentials: HTTPAuthorizationCredentials | None
    ) -> AuthenticatedIdentity:
        session_cookie = request.cookies.get("senly_session")
        if session_cookie is not None and request.headers.get("authorization") is not None:
            raise IdentityFailure(400, "AMBIGUOUS_AUTHENTICATION", "请求包含多种身份凭据")
        if session_cookie is not None:
            digest = hashlib.sha256(session_cookie.encode()).hexdigest()
            identity = self.authenticate_session_reference(SecretStr(digest))
            request.state.senly_authenticated_identity = identity
            return identity
        if credentials is None:
            raise IdentityFailure(401, "AUTHENTICATION_REQUIRED", "请求需要有效身份")
        identity = self._authenticate_bearer(credentials.credentials)
        request.state.senly_authenticated_identity = identity
        return identity

    def authenticate_session_reference(self, session_digest: SecretStr) -> AuthenticatedIdentity:
        digest = session_digest.get_secret_value()
        session = self.store.read_session(digest)
        if session is None or session.revoked_at is not None:
            raise IdentityFailure(401, "SESSION_REVOKED", "当前会话无效或已经撤销")
        identity = AuthenticatedIdentity(
            principal_id=session.principal_id,
            issuer=session.issuer,
            subject=session.subject,
            client_id=session.client_id,
            transport="SESSION",
            issued_at=session.created_at,
            expires_at=session.expires_at,
            token_id=None,
            session_digest=digest,
        )
        self.read_current(identity, include_grants=False)
        return identity

    def authenticate_service_token(self, token: SecretStr) -> AuthenticatedIdentity:
        identity = self._authenticate_bearer(token.get_secret_value())
        if self.read_current(identity, include_grants=False).principal.kind != Kind.SERVICE:
            raise IdentityFailure(403, "SERVICE_IDENTITY_REQUIRED", "后台执行需要可信服务身份")
        return identity

    def _authenticate_bearer(self, value: str) -> AuthenticatedIdentity:
        token = self._verify_access_token(value)
        record = self.store.read_identity(
            cast(str, token.claims["iss"]), cast(str, token.claims["sub"]), include_grants=False
        )
        if record is None:
            raise IdentityFailure(
                403, "IDENTITY_NOT_REGISTERED", "当前身份尚未登记", RecoveryAction.REQUEST_ACCESS
            )
        identity = AuthenticatedIdentity(
            principal_id=record.principal.principal_id,
            issuer=cast(str, token.claims["iss"]),
            subject=cast(str, token.claims["sub"]),
            client_id=cast(str, token.claims["client_id"]),
            transport="BEARER",
            issued_at=datetime.fromtimestamp(cast(float, token.claims["iat"]), UTC),
            expires_at=datetime.fromtimestamp(cast(float, token.claims["exp"]), UTC),
            token_id=cast(str, token.claims["jti"]),
            session_digest=None,
        )
        self.read_current(identity, include_grants=False)
        return identity

    def _verify_access_token(self, value: str) -> jwt.Token:
        response = self.http_client.get(
            str(self.settings.jwks_uri), timeout=5, follow_redirects=False
        )
        response.raise_for_status()
        keys = KeySet.import_key_set(response.json())
        token = jwt.decode(value, keys, algorithms=self.settings.allowed_algorithms)
        if token.header.get("typ") not in {"at+jwt", "application/at+jwt"}:
            raise InvalidClaimError("typ")
        jwt.JWTClaimsRegistry(
            iss={"essential": True, "value": self.settings.issuer},
            aud={"essential": True, "value": self.settings.audience},
            sub={"essential": True},
            client_id={"essential": True},
            exp={"essential": True},
            iat={"essential": True},
            jti={"essential": True},
        ).validate(token.claims)
        if not isinstance(token.claims["client_id"], str):
            raise InvalidClaimError("client_id")
        for name in ("exp", "iat", "nbf"):
            if name in token.claims:
                timestamp: object = token.claims[name]
                if (
                    isinstance(timestamp, bool)
                    or not isinstance(timestamp, (int, float))
                    or not math.isfinite(timestamp)
                    or timestamp < 0
                ):
                    raise InvalidClaimError(name)
        lifetime = cast(float, token.claims["exp"]) - cast(float, token.claims["iat"])
        if not 0 < lifetime <= self.settings.max_access_token_lifetime_seconds:
            raise InvalidClaimError("exp")
        return token

    def create_browser_session(
        self, issuer: str, subject: str, issued_at: datetime, previous_cookie: str | None
    ) -> BrowserSession:
        record = self.store.read_identity(issuer, subject)
        if (
            record is None
            or not record.enabled
            or record.environment_id != self.settings.environment_id
            or record.principal.kind != Kind.EMPLOYEE
            or self.settings.client_id not in record.allowed_client_ids
            or issued_at < record.tokens_valid_after
        ):
            raise IdentityFailure(403, "LOGIN_IDENTITY_DENIED", "当前身份不能建立员工会话")
        session_cookie = secrets.token_urlsafe(32)
        csrf_cookie = secrets.token_urlsafe(32)
        now = datetime.now(UTC)
        session = SessionRecord(
            environment_id=self.settings.environment_id,
            session_digest=hashlib.sha256(session_cookie.encode()).hexdigest(),
            csrf_digest=hashlib.sha256(csrf_cookie.encode()).hexdigest(),
            principal_id=record.principal.principal_id,
            issuer=record.issuer,
            subject=record.subject,
            client_id=self.settings.client_id,
            authentication_version=record.authentication_version,
            created_at=now,
            expires_at=now + timedelta(seconds=self.settings.session_lifetime_seconds),
            revoked_at=None,
        )
        previous_digest = (
            None
            if previous_cookie is None
            else hashlib.sha256(previous_cookie.encode()).hexdigest()
        )
        self.store.rotate_session(session, previous_digest)
        if self.settings.auto_bind_default_scope:
            self._auto_bind_default_scope(record, session, now)
        return BrowserSession(
            session_cookie=SecretStr(session_cookie),
            csrf_cookie=SecretStr(csrf_cookie),
            record=session,
        )

    def _auto_bind_default_scope(
        self, record: IdentityRecord, session: SessionRecord, now: datetime
    ) -> None:
        memberships = [
            item
            for item in record.memberships
            if item.environment_id == self.settings.environment_id
            and item.valid_from <= now
            and (item.valid_until is None or now < item.valid_until)
        ]
        for membership in memberships:
            if membership.membership_id is None or membership.position_id is None:
                continue
            grant = next(
                (
                    item
                    for item in record.grants
                    if item.environment_id == self.settings.environment_id
                    and item.organization_id == membership.organization_id
                    and item.revoked_at is None
                    and item.valid_from <= now < item.valid_until
                ),
                None,
            )
            if grant is None:
                continue
            selection = SessionScopeSelectionInput(
                environment_id=self.settings.environment_id,
                organization_id=membership.organization_id,
                membership_id=membership.membership_id,
                position_id=membership.position_id,
                purpose=grant.purpose,
                policy_version=record.policy_version,
                expected_scope_version=None,
            )
            selection_expiry(record, session, selection, now)
            self.store.select_scope(
                session.session_digest,
                record.principal.principal_id,
                selection,
                f"auto-bind/{session.session_digest}",
                parameter_digest(selection.model_dump(mode="json")),
            )
            return

    def verify_cookie_write(self, request: Request, identity: AuthenticatedIdentity) -> None:
        self.read_current(identity)
        if identity.transport != "SESSION" or identity.session_digest is None:
            raise IdentityFailure(400, "SESSION_REQUIRED", "当前操作需要浏览器会话")
        if request.headers.get("origin") != str(self.settings.web_origin).rstrip("/"):
            raise IdentityFailure(403, "ORIGIN_DENIED", "请求来源未获准")
        token = request.headers.get("x-csrf-token")
        session = self.store.read_session(identity.session_digest)
        if token is None or session is None:
            raise IdentityFailure(403, "CSRF_REQUIRED", "请求需要有效CSRF验证")
        digest = hashlib.sha256(token.encode()).hexdigest()
        if not hmac.compare_digest(digest, session.csrf_digest):
            raise IdentityFailure(403, "CSRF_DENIED", "CSRF验证未通过")

    def read_current(
        self, identity: AuthenticatedIdentity, *, include_grants: bool = True
    ) -> IdentityRecord:
        return self.validate_current(
            identity,
            partial(self.store.read_identity, include_grants=include_grants),
            self.store.is_token_revoked,
            self.store.read_session,
        )

    def validate_current(
        self,
        identity: AuthenticatedIdentity,
        read_identity: Callable[[str, str], IdentityRecord | None],
        is_token_revoked: Callable[[str, str], bool],
        read_session: Callable[[str], SessionRecord | SessionValidity | None],
    ) -> IdentityRecord:
        decision = self.check_current(identity, read_identity, is_token_revoked, read_session)
        if isinstance(decision, IdentityFailure):
            raise decision
        return decision

    def check_current(
        self,
        identity: AuthenticatedIdentity,
        read_identity: Callable[[str, str], IdentityRecord | None],
        is_token_revoked: Callable[[str, str], bool],
        read_session: Callable[[str], SessionRecord | SessionValidity | None],
    ) -> IdentityRecord | IdentityFailure:
        now = datetime.now(UTC)
        if now >= identity.expires_at:
            return IdentityFailure(401, "AUTHENTICATION_EXPIRED", "当前身份凭据已经到期")
        record = read_identity(identity.issuer, identity.subject)
        if record is None or record.principal.principal_id != identity.principal_id:
            return IdentityFailure(401, "IDENTITY_CHANGED", "当前身份映射已经变化")
        if record.environment_id != self.settings.environment_id:
            return IdentityFailure(403, "ENVIRONMENT_DENIED", "当前身份没有环境访问权限")
        if not record.enabled:
            return IdentityFailure(
                403, "IDENTITY_DISABLED", "当前身份已经停用", RecoveryAction.REQUEST_ACCESS
            )
        if identity.client_id not in record.allowed_client_ids:
            return IdentityFailure(403, "CLIENT_DENIED", "当前应用没有身份访问权限")
        if identity.issued_at < record.tokens_valid_after:
            return IdentityFailure(401, "AUTHENTICATION_REVOKED", "原身份凭据已经失效")
        if identity.transport == "BEARER":
            if identity.token_id is None:
                return IdentityFailure(401, "INVALID_TOKEN", "令牌身份缺少必要关联")
            if is_token_revoked(identity.issuer, identity.token_id):
                return IdentityFailure(401, "TOKEN_REVOKED", "原令牌已经撤销")
        else:
            if identity.session_digest is None:
                return IdentityFailure(401, "INVALID_SESSION", "会话身份缺少必要关联")
            session = read_session(identity.session_digest)
            now = datetime.now(UTC)
            if (
                session is None
                or session.environment_id != self.settings.environment_id
                or session.principal_id != record.principal.principal_id
                or session.revoked_at is not None
                or session.expires_at <= now
                or session.authentication_version != record.authentication_version
            ):
                return IdentityFailure(401, "SESSION_REVOKED", "当前会话已经失效")
        if datetime.now(UTC) >= identity.expires_at:
            return IdentityFailure(401, "AUTHENTICATION_EXPIRED", "当前身份凭据已经到期")
        return record

    def session_view(self, identity: AuthenticatedIdentity) -> SessionView:
        record = self.read_current(identity)
        now = datetime.now(UTC)
        scope = (
            None
            if identity.session_digest is None
            else self.store.read_scope(identity.session_digest)
        )
        if not scope_is_current(scope, record, now):
            scope = None
        memberships = [
            membership
            for membership in record.memberships
            if membership.environment_id == self.settings.environment_id
            and membership.valid_from <= now
            and (membership.valid_until is None or now < membership.valid_until)
        ]
        organizations = {membership.organization_id for membership in memberships}
        names = {}
        if organizations and self.organization_names is not None:
            names = self.organization_names(organizations)
        grants = [
            grant
            for grant in record.grants
            if grant.environment_id == self.settings.environment_id
            and grant.organization_id in organizations
            and grant.valid_from <= now < grant.valid_until
            and grant.revoked_at is None
        ]
        return SessionView(
            principal=record.principal,
            memberships=[
                MembershipView.model_validate(
                    {
                        "organization_id": membership.organization_id,
                        **({"organization_name": names[membership.organization_id]}
                           if membership.organization_id in names else {}),
                        "valid_from": membership.valid_from,
                        "valid_until": membership.valid_until,
                        **membership.model_dump(
                            include={"membership_id", "position_id", "role_ids"},
                            exclude_none=True,
                        ),
                    }
                )
                for membership in memberships
            ],
            capabilities=[
                CapabilityView(
                    environment_id=grant.environment_id,
                    organization_id=grant.organization_id,
                    resource_id=grant.resource_id,
                    action=grant.action,
                    purpose=grant.purpose,
                )
                for grant in grants
            ],
            policy_version=record.policy_version,
            current_scope=scope,
        )

    def select_session_scope(
        self, identity: AuthenticatedIdentity, selection: SessionScopeSelectionInput, key: str
    ) -> SessionView:
        record = self.read_current(identity)
        if identity.transport != "SESSION" or identity.session_digest is None:
            raise IdentityFailure(400, "SESSION_REQUIRED", "组织与岗位选择需要当前浏览器会话")
        session = self.store.read_session(identity.session_digest)
        if session is None:
            raise IdentityFailure(401, "SESSION_REVOKED", "当前会话已经失效")
        selection_expiry(record, session, selection, datetime.now(UTC))
        self.store.select_scope(
            identity.session_digest,
            identity.principal_id,
            selection,
            key,
            parameter_digest(selection.model_dump(mode="json")),
        )
        return self.session_view(identity)

    def authorize(
        self, identity: AuthenticatedIdentity, access: AccessRequest
    ) -> TrustedExecutionContext:
        # 每次消费读取当前授权，历史归属继续使用经过验证的身份关联。
        read_identity = partial(self.store.read_identity, grant_for=access)
        record = self.validate_current(
            identity, read_identity, self.store.is_token_revoked, self.store.read_session
        )
        return self.authorize_record(record, access, read_identity)

    def authorize_record(
        self,
        record: IdentityRecord,
        access: AccessRequest,
        resolve_identity: Callable[[str, str], IdentityRecord | None],
    ) -> TrustedExecutionContext:
        decision = self.check_authorization(record, access, resolve_identity)
        if isinstance(decision, IdentityFailure):
            raise decision
        return decision

    def check_authorization(
        self,
        record: IdentityRecord,
        access: AccessRequest,
        resolve_identity: Callable[[str, str], IdentityRecord | None],
    ) -> TrustedExecutionContext | IdentityFailure:
        now = datetime.now(UTC)
        if access.environment_id != self.settings.environment_id:
            return IdentityFailure(403, "ENVIRONMENT_DENIED", "请求超出当前环境")
        grant = self._check_grant(record, access, now)
        if isinstance(grant, IdentityFailure):
            return grant
        initiator = record
        department_id = None
        responsible_employee_id = None
        cost_center_id = None
        budget_scope_id = None
        delegation_approval_ref = None
        if record.principal.kind == Kind.SERVICE:
            owner = record.service_ownership
            if owner is None:
                return IdentityFailure(403, "SERVICE_OWNERSHIP_DENIED", "服务身份责任或用途无效")
            department_id = owner.department_id
            responsible_employee_id = owner.responsible_employee_id
            cost_center_id = owner.cost_center_id
            budget_scope_id = owner.budget_scope_id
            if access.delegation_id is not None:
                delegation = next(
                    (
                        item
                        for item in record.delegations
                        if item.delegation_id == access.delegation_id
                    ),
                    None,
                )
                if (
                    delegation is None
                    or delegation.environment_id != access.environment_id
                    or delegation.organization_id != access.organization_id
                    or delegation.executor_id != record.principal.principal_id
                    or delegation.executor_authentication_version != record.authentication_version
                    or delegation.purpose != access.purpose
                    or access.resource_id not in delegation.resource_ids
                    or access.action not in delegation.actions
                    or delegation.revoked_at is not None
                    or not delegation.valid_from <= now < delegation.valid_until
                ):
                    return IdentityFailure(403, "DELEGATION_DENIED", "服务委托无效或超出范围")
                original = resolve_identity(
                    delegation.initiator_issuer, delegation.initiator_subject
                )
                if (
                    original is None
                    or not original.enabled
                    or original.environment_id != access.environment_id
                    or original.principal.principal_id != delegation.initiator_id
                    or original.authentication_version
                    != delegation.initiator_authentication_version
                ):
                    return IdentityFailure(403, "INITIATOR_DENIED", "原发起人当前身份无效")
                original_grant = self._check_grant(original, access, now)
                if isinstance(original_grant, IdentityFailure):
                    return original_grant
                initiator = original
                department_id = delegation.department_id
                responsible_employee_id = delegation.responsible_employee_id
                cost_center_id = delegation.cost_center_id
                budget_scope_id = delegation.budget_scope_id
                delegation_approval_ref = delegation.approval_ref
        elif access.delegation_id is not None:
            return IdentityFailure(403, "DELEGATION_DENIED", "当前身份不能声明服务委托")
        return TrustedExecutionContext(
            environment_id=access.environment_id,
            organization_id=access.organization_id,
            resource_id=access.resource_id,
            action=access.action,
            purpose=access.purpose,
            initiator_id=initiator.principal.principal_id,
            executor_id=record.principal.principal_id,
            department_id=department_id,
            responsible_employee_id=responsible_employee_id,
            cost_center_id=cost_center_id,
            budget_scope_id=budget_scope_id,
            delegation_id=access.delegation_id,
            delegation_approval_ref=delegation_approval_ref,
            grant_id=grant.grant_id,
            approval_ref=grant.approval_ref,
            policy_version=record.policy_version,
            initiator_policy_version=initiator.policy_version,
            checked_at=now,
        )

    def _check_grant(
        self, record: IdentityRecord, access: AccessRequest, now: datetime
    ) -> ResourceGrant | IdentityFailure:
        if record.principal.kind == Kind.SERVICE:
            owner = record.service_ownership
            if (
                owner is None
                or owner.organization_id != access.organization_id
                or owner.purpose != access.purpose
                or not owner.valid_from <= now < owner.valid_until
            ):
                return IdentityFailure(403, "SERVICE_OWNERSHIP_DENIED", "服务身份责任或用途无效")
        elif not any(
            item.environment_id == access.environment_id
            and item.organization_id == access.organization_id
            and item.valid_from <= now
            and (item.valid_until is None or now < item.valid_until)
            for item in record.memberships
        ):
            return IdentityFailure(403, "MEMBERSHIP_DENIED", "当前组织成员关系无效")
        for grant in record.grants:
            if (
                grant.environment_id == access.environment_id
                and grant.organization_id == access.organization_id
                and grant.resource_id == access.resource_id
                and grant.action == access.action
                and grant.purpose == access.purpose
                and grant.valid_from <= now < grant.valid_until
                and grant.revoked_at is None
            ):
                return grant
        return IdentityFailure(
            403, "RESOURCE_ACCESS_DENIED", "当前资源访问未经授权", RecoveryAction.REQUEST_ACCESS
        )
