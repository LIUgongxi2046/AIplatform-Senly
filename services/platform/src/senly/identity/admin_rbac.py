import hashlib
import hmac
import secrets
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import MetaData, Table, insert, select, text, update
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.core_models import Kind, PrincipalView, SessionView
from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.application import bearer
from senly.identity.errors import IdentityFailure
from senly.identity.models import (
    AuthenticatedIdentity,
    IdentityRecord,
    ResourceGrant,
    ScopedMembership,
    TrustedExecutionContext,
)
from senly.identity.organizations import RetentionPolicySource
from senly.identity.postgres import PostgresIdentityStore
from senly.identity.service import IdentityService

type WorkbenchName = Literal["employee", "developer", "governance"]
ALL_WORKBENCHES: tuple[WorkbenchName, ...] = ("employee", "developer", "governance")


class PermissionDescriptor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str
    label: str
    category: str
    workbench: WorkbenchName


class AdminRoleView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_id: UUID
    code: str
    name: str
    description: str
    workbenches: list[WorkbenchName]
    actions: list[str]
    is_builtin: bool
    version: str
    updated_at: datetime


class AdminRoleCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")]
    name: Annotated[str, Field(min_length=1, max_length=120)]
    description: str = ""
    workbenches: list[WorkbenchName] = Field(min_length=1)
    actions: list[str] = Field(default_factory=list)


class AdminRoleUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    description: str | None = None
    workbenches: list[WorkbenchName] | None = None
    actions: list[str] | None = None
    expected_version: Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]


class AdminUserView(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal_id: UUID
    subject: str
    display_name: str
    enabled: bool
    role_ids: list[UUID]
    roles: list[AdminRoleView]
    extra_actions: list[str]
    allowed_workbenches: list[WorkbenchName]
    effective_actions: list[str]
    is_multi_role: bool
    policy_version: str
    version: str
    updated_at: datetime


class AdminUserCreateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    subject: Annotated[str, Field(min_length=2, max_length=64, pattern=r"^[a-zA-Z0-9._-]+$")]
    display_name: Annotated[str, Field(min_length=1, max_length=120)]
    password: Annotated[SecretStr, Field(min_length=6, max_length=128)]
    enabled: bool = True
    role_ids: list[UUID] = Field(min_length=1)
    extra_actions: list[str] = Field(default_factory=list)


class AdminUserUpdateInput(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    display_name: Annotated[str | None, Field(min_length=1, max_length=120)] = None
    password: Annotated[SecretStr | None, Field(min_length=6, max_length=128)] = None
    enabled: bool | None = None
    role_ids: list[UUID] | None = None
    extra_actions: list[str] | None = None
    expected_version: Annotated[str, Field(pattern=r"^[1-9][0-9]*$")]


class SessionWorkbenchRole(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role_id: UUID
    code: str
    name: str
    workbenches: list[WorkbenchName]


class SessionWorkbenchProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal_id: UUID
    subject: str
    display_name: str
    roles: list[SessionWorkbenchRole]
    allowed_workbenches: list[WorkbenchName]
    default_workbench: WorkbenchName
    is_multi_role: bool


PERMISSION_CATALOG: tuple[PermissionDescriptor, ...] = (
    PermissionDescriptor(
        action="application.run",
        label="运行智能体应用",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="application.read",
        label="查看已发布应用",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="conversation.read",
        label="读取对话会话",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="conversation.write",
        label="发起与继续对话",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="knowledge.read",
        label="检索与阅读知识",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="knowledge.write",
        label="编辑与上报知识",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="case.read",
        label="查看业务事项",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="case.create",
        label="创建与发起事项",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="handoff.read",
        label="查看跨岗交接",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="handoff.create",
        label="创建与接收交接",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="artifact.read",
        label="读取交付成果",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="notification.read",
        label="读取通知中心",
        category="业务工作台",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="desktop_session.read",
        label="读取桌面客户端会话",
        category="HeySenly 协同",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="desktop_session.write",
        label="注册与连接桌面会话",
        category="HeySenly 协同",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="desktop.client_release.read",
        label="查看并下载客户端安装包",
        category="HeySenly 协同",
        workbench="employee",
    ),
    PermissionDescriptor(
        action="project.read",
        label="查看开发项目",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="project.create",
        label="创建开发项目",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="application.create",
        label="创建与编排应用草稿",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="application.debug",
        label="调试应用与工作流",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="application.publish",
        label="发布应用版本",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="model.read",
        label="读取模型服务目录",
        category="模型与算力",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="model.call",
        label="调用已启用模型",
        category="模型与算力",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="tool.read",
        label="查看工具目录",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="tool.write",
        label="维护工具定义",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="api.read",
        label="查看接口与授权",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="api.write",
        label="管理接口注册",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="skill.read",
        label="查看 Skills 资产",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="skill.create",
        label="创建 Skills 资产",
        category="开发工作台",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="data_product.read",
        label="查看数据产品与表",
        category="数据与本体",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="business_object.read",
        label="查看业务对象与规则",
        category="数据与本体",
        workbench="developer",
    ),
    PermissionDescriptor(
        action="usage.read",
        label="查看调用计量统计",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="budget.read",
        label="查看预算与配额",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="model.access.read",
        label="查看模型访问授权",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="model.access.approve",
        label="审批模型访问授权",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="identity_mapping.read",
        label="查看人员与身份台账",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="identity_mapping.write",
        label="创建与管理员工账号",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="authorization_role.read",
        label="查看授权角色目录",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="authorization_role.write",
        label="配置角色与权限集合",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="organization.read",
        label="查看组织范围",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="resource_authorization.read",
        label="查看资源授权",
        category="治理与合规",
        workbench="governance",
    ),
    PermissionDescriptor(
        action="service_identity.read",
        label="查看服务身份",
        category="治理与合规",
        workbench="governance",
    ),
)

GOVERNANCE_ADMIN_ACTIONS = frozenset({
    "identity_mapping.read",
    "identity_mapping.write",
    "authorization_role.read",
    "authorization_role.write",
    "organization.read",
    "resource_authorization.read",
    "service_identity.read",
    "usage.read",
    "budget.read",
    "model.read",
    "model.call",
    "model.verify",
    "model.access.read",
    "model.access.approve",
    "model.access.revoke",
    "notification.read",
    "desktop.client_release.read",
    "desktop.settings.read",
    "desktop_session.read",
    "run.read",
    "application.read",
    "artifact.read",
})


def hash_password(raw: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.scrypt(
        raw.encode("utf-8"),
        salt=salt.encode("ascii"),
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    ).hex()
    return f"scrypt${salt}${digest}"


def verify_password(raw: str, stored: str) -> bool:
    parts = stored.split("$")
    if len(parts) != 3 or parts[0] != "scrypt":
        return False
    _, salt, expected_hex = parts
    candidate = hashlib.scrypt(
        raw.encode("utf-8"),
        salt=salt.encode("ascii"),
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    ).hex()
    return hmac.compare_digest(candidate, expected_hex)


def _ordered_workbenches(items: Iterable[str]) -> list[WorkbenchName]:
    allowed = set(items)
    return [wb for wb in ALL_WORKBENCHES if wb in allowed]


def builtin_role_id(environment_id: UUID, code: str) -> UUID:
    return uuid5(environment_id, f"senly-builtin-role:{code}")


class AdminRbacService:
    def __init__(
        self,
        *,
        engine: Engine,
        audit_engine: Engine,
        identity_store: PostgresIdentityStore,
        identity_service: IdentityService,
        audit: AuditStore,
        policies: RetentionPolicySource,
        environment_id: UUID,
        organization_id: UUID,
        primary_record: IdentityRecord,
        role_actions_by_code: Mapping[str, frozenset[str]],
        extra_resources_provider: Callable[[], Iterable[tuple[UUID, frozenset[str]]]] | None = None,
    ) -> None:
        self.engine = engine
        self.audit_engine = audit_engine
        self.identity_store = identity_store
        self.identity_service = identity_service
        self.audit = audit
        self.policies = policies
        self.environment_id = environment_id
        self.organization_id = organization_id
        self.primary_record = primary_record
        self.role_actions_by_code = dict(role_actions_by_code)
        self.extra_resources_provider = extra_resources_provider

        meta = MetaData(schema="identity")
        self.admin_role = Table("admin_role", meta, autoload_with=engine)
        self.admin_user_binding = Table("admin_user_binding", meta, autoload_with=engine)

    def _record_audit(
        self,
        *,
        actor: IdentityRecord,
        action: str,
        event_type: str,
        resource_id: UUID,
        object_ref: str,
        object_version: str,
    ) -> None:
        now = datetime.now(UTC)
        ctx = TrustedExecutionContext(
            environment_id=self.environment_id,
            organization_id=self.organization_id,
            resource_id=resource_id,
            action=action,
            purpose="管理端权限变更审计",
            initiator_id=actor.principal.principal_id,
            executor_id=actor.principal.principal_id,
            department_id=None,
            responsible_employee_id=actor.principal.principal_id,
            cost_center_id=None,
            budget_scope_id=None,
            delegation_id=None,
            delegation_approval_ref=None,
            grant_id=uuid4(),
            approval_ref=uuid4(),
            policy_version=actor.policy_version,
            initiator_policy_version=actor.policy_version,
            checked_at=now,
        )
        policy = self.policies.current(ctx)
        with self.audit_engine.begin() as conn:
            conn.execute(
                text(
                    "SELECT set_config('senly.environment_id', :env, true), "
                    "set_config('senly.organization_id', :org, true)"
                ),
                {"env": str(self.environment_id), "org": str(self.organization_id)},
            )
            self.audit.append(
                conn,
                ctx,
                AuditEventDraft(
                    event_id=uuid4(),
                    resource_id=resource_id,
                    event_type=event_type,
                    run_id=None,
                    step_id=None,
                    trace_id=None,
                    span_id=None,
                    parent_span_id=None,
                    occurred_at=now,
                    object_ref=object_ref,
                    object_version=object_version,
                    outcome=Outcome.Succeeded,
                    evidence_refs=[EvidenceRef(root=policy.source_ref)],
                    retention_policy_id=policy.retention_policy_id,
                    correction_of=None,
                    correction_reason=None,
                    integrity_state=IntegrityState.Complete,
                ),
            )

    def _role_view(self, row: RowMapping) -> AdminRoleView:
        return AdminRoleView(
            role_id=UUID(str(row["role_id"])),
            code=str(row["code"]),
            name=str(row["name"]),
            description=str(row["description"]),
            workbenches=_ordered_workbenches(list(row["workbenches"])),
            actions=sorted(set(str(a) for a in row["actions"])),
            is_builtin=bool(row["is_builtin"]),
            version=str(row["version"]),
            updated_at=row["updated_at"],
        )

    def ensure_builtin_roles_and_users(
        self, accounts_by_subject: Mapping[str, tuple[str, str]]
    ) -> None:
        now = datetime.now(UTC)
        primary_actions = (
            frozenset(g.action for g in self.primary_record.grants) | GOVERNANCE_ADMIN_ACTIONS
        )
        emp_actions = frozenset(self.role_actions_by_code.get("employee", ()))
        dev_actions = frozenset(self.role_actions_by_code.get("developer", ()))
        gov_actions = primary_actions | frozenset(self.role_actions_by_code.get("governance", ()))
        super_actions = primary_actions | emp_actions | dev_actions | gov_actions

        builtin_defs: tuple[tuple[str, str, str, list[WorkbenchName], frozenset[str]], ...] = (
            (
                "employee",
                "业务员工",
                "默认业务工作台与智能体使用权限",
                ["employee"],
                emp_actions,
            ),
            (
                "developer",
                "应用开发员",
                "开发工作台、应用编排、工具与数据权限",
                ["developer"],
                dev_actions,
            ),
            (
                "governance",
                "系统管理员",
                "管理工作台、人员权限、模型审计与合规权限",
                ["governance"],
                gov_actions,
            ),
            (
                "super",
                "全权限超级管理员",
                "多角色聚合权限，支持工作台切换与全量管理操作",
                ["employee", "developer", "governance"],
                super_actions,
            ),
        )

        with self.identity_store.transaction() as conn:
            for code, name, desc, wbs, actions in builtin_defs:
                rid = builtin_role_id(self.environment_id, code)
                existing = conn.execute(
                    select(self.admin_role).where(
                        self.admin_role.c.environment_id == self.environment_id,
                        self.admin_role.c.code == code,
                    )
                ).mappings().one_or_none()
                if existing is None:
                    conn.execute(
                        insert(self.admin_role).values(
                            environment_id=self.environment_id,
                            role_id=rid,
                            code=code,
                            name=name,
                            description=desc,
                            workbenches=list(wbs),
                            actions=sorted(actions),
                            is_builtin=True,
                            version=1,
                            created_at=now,
                            updated_at=now,
                        )
                    )
            for subject, (display_name, role_code) in accounts_by_subject.items():
                record = self.identity_store.read_identity_in_transaction(
                    conn, self.identity_service.settings.issuer, subject
                )
                if record is None:
                    continue
                pid = record.principal.principal_id
                rid = builtin_role_id(self.environment_id, role_code)
                existing_user = conn.execute(
                    select(self.admin_user_binding).where(
                        self.admin_user_binding.c.environment_id == self.environment_id,
                        self.admin_user_binding.c.principal_id == pid,
                    )
                ).mappings().one_or_none()
                if existing_user is None:
                    conn.execute(
                        insert(self.admin_user_binding).values(
                            environment_id=self.environment_id,
                            principal_id=pid,
                            subject=subject,
                            display_name=display_name or record.principal.display_name,
                            enabled=record.enabled,
                            role_ids=[str(rid)],
                            extra_actions=[],
                            password_scrypt=None,
                            version=1,
                            created_at=now,
                            updated_at=now,
                        )
                    )
                    if role_code == "super":
                        self._sync_user_identity_in_transaction(conn, pid)

    def _resource_action_pairs(self, allowed_actions: set[str]) -> list[tuple[UUID, str, str]]:
        now = datetime.now(UTC)
        pairs: dict[tuple[UUID, str], str] = {}
        default_purpose = next(
            (
                g.purpose
                for g in self.primary_record.grants
                if g.organization_id == self.organization_id
            ),
            "通用工作授权",
        )
        for g in self.primary_record.grants:
            if g.revoked_at is None and g.valid_until > now and g.action in allowed_actions:
                pairs[(g.resource_id, g.action)] = g.purpose
        for act in allowed_actions:
            pairs.setdefault((self.organization_id, act), default_purpose)
        if self.extra_resources_provider is not None:
            for rid, res_actions in self.extra_resources_provider():
                for act in res_actions:
                    if act in allowed_actions:
                        pairs.setdefault((rid, act), default_purpose)
        return [(rid, act, purpose) for (rid, act), purpose in pairs.items()]

    def _sync_user_identity_in_transaction(
        self,
        conn: Connection,
        principal_id: UUID,
        *,
        role_rows: Mapping[str, RowMapping] | None = None,
    ) -> IdentityRecord | None:
        binding = conn.execute(
            select(self.admin_user_binding)
            .where(
                self.admin_user_binding.c.environment_id == self.environment_id,
                self.admin_user_binding.c.principal_id == principal_id,
            )
            .with_for_update()
        ).mappings().one_or_none()
        if binding is None:
            return None
        resolved_roles = (
            role_rows
            if role_rows is not None
            else {
                str(r["role_id"]): r
                for r in conn.execute(
                    select(self.admin_role).where(
                        self.admin_role.c.environment_id == self.environment_id
                    )
                ).mappings().all()
            }
        )
        role_ids = [UUID(str(rid)) for rid in binding["role_ids"]]
        effective_actions: set[str] = {str(a) for a in binding["extra_actions"]}
        for rid in role_ids:
            r = resolved_roles.get(str(rid))
            if r is not None:
                effective_actions.update(str(a) for a in r["actions"])
        issuer = self.identity_service.settings.issuer
        subject = str(binding["subject"])
        current = self.identity_store.read_identity_in_transaction(conn, issuer, subject)
        now = datetime.now(UTC)
        validity = now + timedelta(days=365)
        pairs = self._resource_action_pairs(effective_actions)
        grants = tuple(
            ResourceGrant(
                environment_id=self.environment_id,
                organization_id=self.organization_id,
                resource_id=rid,
                action=act,
                purpose=purpose,
                grant_id=uuid4(),
                valid_from=now - timedelta(minutes=1),
                valid_until=validity,
                revoked_at=None,
                approval_ref=uuid4(),
            )
            for rid, act, purpose in pairs
        )
        enabled = bool(binding["enabled"])
        if current is None:
            memberships = (
                ScopedMembership(
                    environment_id=self.environment_id,
                    organization_id=self.organization_id,
                    membership_id=uuid4(),
                    position_id=uuid4(),
                    role_ids=role_ids or [uuid4()],
                    valid_from=now - timedelta(minutes=1),
                    valid_until=validity,
                ),
            )
            new_rec = IdentityRecord(
                environment_id=self.environment_id,
                issuer=issuer,
                subject=subject,
                principal=PrincipalView(
                    principal_id=principal_id,
                    kind=Kind.EMPLOYEE,
                    display_name=str(binding["display_name"]),
                    status="Active" if enabled else "Disabled",
                ),
                enabled=enabled,
                authentication_version="1",
                tokens_valid_after=now - timedelta(minutes=1),
                allowed_client_ids=(self.identity_service.settings.client_id,),
                policy_version="1",
                memberships=memberships,
                grants=grants,
                service_ownership=None,
                delegations=(),
            )
        else:
            memberships = tuple(
                m.model_copy(
                    update={
                        "role_ids": role_ids or m.role_ids,
                        "valid_until": validity,
                    }
                )
                for m in current.memberships
            )
            if not memberships:
                memberships = (
                    ScopedMembership(
                        environment_id=self.environment_id,
                        organization_id=self.organization_id,
                        membership_id=uuid4(),
                        position_id=uuid4(),
                        role_ids=role_ids or [uuid4()],
                        valid_from=now - timedelta(minutes=1),
                        valid_until=validity,
                    ),
                )
            new_rec = current.model_copy(
                update={
                    "principal": current.principal.model_copy(
                        update={
                            "display_name": str(binding["display_name"]),
                            "status": "Active" if enabled else "Disabled",
                        }
                    ),
                    "enabled": enabled,
                    "tokens_valid_after": now if not enabled else current.tokens_valid_after,
                    "policy_version": str(int(current.policy_version) + 1),
                    "memberships": memberships,
                    "grants": grants,
                }
            )
        self.identity_store.put_identity_in_transaction(conn, new_rec)
        if not enabled:
            conn.execute(
                update(self.identity_store.session)
                .where(
                    self.identity_store.session.c.environment_id == self.environment_id,
                    self.identity_store.session.c.principal_id == principal_id,
                    self.identity_store.session.c.revoked_at.is_(None),
                )
                .values(revoked_at=now)
            )
        return new_rec

    def sync_user_identity(self, principal_id: UUID) -> IdentityRecord | None:
        with self.identity_store.transaction() as conn:
            return self._sync_user_identity_in_transaction(conn, principal_id)

    def workbench_profile(self, identity: AuthenticatedIdentity) -> SessionWorkbenchProfile:
        record = self.identity_service.read_current(identity)
        return self.profile_for_principal(
            record.principal,
            record.subject,
            (grant.action for grant in record.grants if grant.revoked_at is None),
        )

    def profile_for_principal(
        self, principal: PrincipalView, subject: str, actions: Iterable[str]
    ) -> SessionWorkbenchProfile:
        with self.identity_store.transaction() as conn:
            binding = conn.execute(
                select(self.admin_user_binding).where(
                    self.admin_user_binding.c.environment_id == self.environment_id,
                    self.admin_user_binding.c.principal_id == principal.principal_id,
                )
            ).mappings().one_or_none()
            role_rows = {
                str(r["role_id"]): self._role_view(r)
                for r in conn.execute(
                    select(self.admin_role).where(
                        self.admin_role.c.environment_id == self.environment_id,
                        self.admin_role.c.role_id.in_(binding["role_ids"] if binding else []),
                    )
                ).mappings().all()
            }
        roles: list[SessionWorkbenchRole] = []
        wbs: list[str] = []
        if binding is not None:
            for rid in binding["role_ids"]:
                rv = role_rows.get(str(rid))
                if rv is not None:
                    roles.append(
                        SessionWorkbenchRole(
                            role_id=rv.role_id,
                            code=rv.code,
                            name=rv.name,
                            workbenches=rv.workbenches,
                        )
                    )
                    wbs.extend(rv.workbenches)
        if not wbs:
            granted = set(actions)
            if "identity_mapping.read" in granted or "authorization_role.read" in granted:
                wbs.append("governance")
            if "application.create" in granted or "project.create" in granted:
                wbs.append("developer")
            if not wbs or "conversation.write" in granted or "application.run" in granted:
                wbs.insert(0, "employee")
        allowed: list[WorkbenchName] = _ordered_workbenches(wbs)
        if not allowed:
            allowed = ["employee"]
        return SessionWorkbenchProfile(
            principal_id=principal.principal_id,
            subject=subject,
            display_name=principal.display_name,
            roles=roles,
            allowed_workbenches=allowed,
            default_workbench=allowed[0],
            is_multi_role=len(allowed) > 1,
        )

    def require_admin(self, identity: AuthenticatedIdentity) -> IdentityRecord:
        record = self.identity_service.read_current(identity)
        now = datetime.now(UTC)
        actions = {
            g.action
            for g in record.grants
            if g.environment_id == self.environment_id
            and g.revoked_at is None
            and g.valid_from <= now < g.valid_until
        }
        required_admin_actions = {
            "identity_mapping.read",
            "authorization_role.read",
            "authorization_role.write",
        }
        if not (required_admin_actions & actions):
            raise IdentityFailure(
                403,
                "ADMIN_ACCESS_DENIED",
                "当前账号没有管理端人员与权限配置权限",
            )
        return record

    def require_admin_write(self, identity: AuthenticatedIdentity) -> IdentityRecord:
        record = self.require_admin(identity)
        now = datetime.now(UTC)
        actions = {
            g.action
            for g in record.grants
            if g.environment_id == self.environment_id
            and g.revoked_at is None
            and g.valid_from <= now < g.valid_until
        }
        profile = self.workbench_profile(identity)
        if "governance" not in profile.allowed_workbenches and not (
            {"identity_mapping.write", "authorization_role.write"} & actions
        ):
            raise IdentityFailure(403, "ADMIN_WRITE_DENIED", "当前账号没有管理端修改权限")
        return record

    def verify_dynamic_login(
        self, username: str, raw_password: str
    ) -> tuple[bool | None, str | None]:
        with self.identity_store.transaction() as conn:
            row = conn.execute(
                select(self.admin_user_binding).where(
                    self.admin_user_binding.c.environment_id == self.environment_id,
                    self.admin_user_binding.c.subject == username,
                )
            ).mappings().one_or_none()
            if row is None:
                return None, None
            if not bool(row["enabled"]):
                return False, None
            stored = row["password_scrypt"]
            if not stored:
                return None, str(row["subject"])
            if verify_password(raw_password, str(stored)):
                return True, str(row["subject"])
            return False, str(row["subject"])

    def is_user_enabled(self, username: str) -> bool:
        with self.identity_store.transaction() as conn:
            row = conn.execute(
                select(self.admin_user_binding).where(
                    self.admin_user_binding.c.environment_id == self.environment_id,
                    self.admin_user_binding.c.subject == username,
                )
            ).mappings().one_or_none()
            if row is None:
                return True
            return bool(row["enabled"])

    def list_roles(self) -> list[AdminRoleView]:
        with self.identity_store.transaction() as conn:
            rows = conn.execute(
                select(self.admin_role)
                .where(self.admin_role.c.environment_id == self.environment_id)
                .order_by(self.admin_role.c.is_builtin.desc(), self.admin_role.c.created_at.asc())
            ).mappings().all()
            return [self._role_view(row) for row in rows]

    def create_role(self, actor: IdentityRecord, body: AdminRoleCreateInput) -> AdminRoleView:
        now = datetime.now(UTC)
        rid = uuid4()
        wbs = _ordered_workbenches(body.workbenches)
        actions = sorted(set(body.actions))
        with self.identity_store.transaction() as conn:
            dup = conn.execute(
                select(self.admin_role.c.role_id).where(
                    self.admin_role.c.environment_id == self.environment_id,
                    self.admin_role.c.code == body.code,
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise IdentityFailure(409, "ROLE_CODE_EXISTS", "角色编码已存在")
            conn.execute(
                insert(self.admin_role).values(
                    environment_id=self.environment_id,
                    role_id=rid,
                    code=body.code,
                    name=body.name.strip(),
                    description=body.description.strip(),
                    workbenches=list(wbs),
                    actions=actions,
                    is_builtin=False,
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
            )
            row = conn.execute(
                select(self.admin_role).where(
                    self.admin_role.c.environment_id == self.environment_id,
                    self.admin_role.c.role_id == rid,
                )
            ).mappings().one()
        self._record_audit(
            actor=actor,
            action="authorization_role.write",
            event_type="admin.role.create",
            resource_id=rid,
            object_ref=f"admin-role:{rid}",
            object_version="1",
        )
        return self._role_view(row)

    def update_role(
        self, actor: IdentityRecord, role_id: UUID, body: AdminRoleUpdateInput
    ) -> AdminRoleView:
        now = datetime.now(UTC)
        with self.identity_store.transaction() as conn:
            current = conn.execute(
                select(self.admin_role)
                .where(
                    self.admin_role.c.environment_id == self.environment_id,
                    self.admin_role.c.role_id == role_id,
                )
                .with_for_update()
            ).mappings().one_or_none()
            if current is None:
                raise IdentityFailure(404, "ROLE_NOT_FOUND", "当前范围没有对应角色")
            if str(current["version"]) != body.expected_version:
                raise IdentityFailure(409, "ROLE_VERSION_CONFLICT", "角色版本已变更，请刷新后重试")
            next_name = body.name.strip() if body.name is not None else str(current["name"])
            next_desc = (
                body.description.strip()
                if body.description is not None
                else str(current["description"])
            )
            next_wbs = (
                _ordered_workbenches(body.workbenches)
                if body.workbenches is not None
                else _ordered_workbenches(list(current["workbenches"]))
            )
            if not next_wbs:
                raise IdentityFailure(400, "WORKBENCH_REQUIRED", "至少选择一个可用工作台")
            next_actions = (
                sorted(set(body.actions))
                if body.actions is not None
                else sorted(set(str(a) for a in current["actions"]))
            )
            next_version = int(current["version"]) + 1
            conn.execute(
                update(self.admin_role)
                .where(
                    self.admin_role.c.environment_id == self.environment_id,
                    self.admin_role.c.role_id == role_id,
                )
                .values(
                    name=next_name,
                    description=next_desc,
                    workbenches=list(next_wbs),
                    actions=next_actions,
                    version=next_version,
                    updated_at=now,
                )
            )
            row = conn.execute(
                select(self.admin_role).where(
                    self.admin_role.c.environment_id == self.environment_id,
                    self.admin_role.c.role_id == role_id,
                )
            ).mappings().one()
            role_rows = {
                str(r["role_id"]): r
                for r in conn.execute(
                    select(self.admin_role).where(
                        self.admin_role.c.environment_id == self.environment_id
                    )
                ).mappings().all()
            }
            bindings = conn.execute(
                select(self.admin_user_binding)
                .where(self.admin_user_binding.c.environment_id == self.environment_id)
                .order_by(self.admin_user_binding.c.principal_id.asc())
                .with_for_update()
            ).mappings().all()
            for u in bindings:
                if str(role_id) in {str(r) for r in u["role_ids"]}:
                    self._sync_user_identity_in_transaction(
                        conn,
                        UUID(str(u["principal_id"])),
                        role_rows=role_rows,
                    )
        self._record_audit(
            actor=actor,
            action="authorization_role.write",
            event_type="admin.role.update",
            resource_id=role_id,
            object_ref=f"admin-role:{role_id}",
            object_version=str(next_version),
        )
        return self._role_view(row)

    def _build_user_view(
        self, row: RowMapping, role_map: Mapping[str, AdminRoleView], policy_version: str
    ) -> AdminUserView:
        role_ids = [UUID(str(r)) for r in row["role_ids"]]
        roles = [role_map[str(r)] for r in role_ids if str(r) in role_map]
        wbs = _ordered_workbenches(wb for r in roles for wb in r.workbenches) or ["employee"]
        actions = sorted(
            {*(str(a) for a in row["extra_actions"]), *(a for r in roles for a in r.actions)}
        )
        return AdminUserView(
            principal_id=UUID(str(row["principal_id"])),
            subject=str(row["subject"]),
            display_name=str(row["display_name"]),
            enabled=bool(row["enabled"]),
            role_ids=role_ids,
            roles=roles,
            extra_actions=sorted(set(str(a) for a in row["extra_actions"])),
            allowed_workbenches=wbs,
            effective_actions=actions,
            is_multi_role=len(wbs) > 1,
            policy_version=policy_version,
            version=str(row["version"]),
            updated_at=row["updated_at"],
        )

    def list_users(self) -> list[AdminUserView]:
        roles = {str(r.role_id): r for r in self.list_roles()}
        with self.identity_store.transaction() as conn:
            bindings = conn.execute(
                select(self.admin_user_binding)
                .where(self.admin_user_binding.c.environment_id == self.environment_id)
                .order_by(self.admin_user_binding.c.created_at.asc())
            ).mappings().all()
            policy_versions = {
                str(p["principal_id"]): str(p["policy_version"])
                for p in conn.execute(
                    select(
                        self.identity_store.principal.c.principal_id,
                        self.identity_store.principal.c.policy_version,
                    ).where(self.identity_store.principal.c.environment_id == self.environment_id)
                ).mappings().all()
            }
        return [
            self._build_user_view(
                b, roles, policy_versions.get(str(b["principal_id"]), "1")
            )
            for b in bindings
        ]

    def create_user(
        self,
        actor: IdentityRecord,
        body: AdminUserCreateInput,
        preview_subjects: dict[str, str] | None = None,
    ) -> AdminUserView:
        now = datetime.now(UTC)
        pid = uuid4()
        with self.identity_store.transaction() as conn:
            role_rows = {
                str(r["role_id"]): r
                for r in conn.execute(
                    select(self.admin_role).where(
                        self.admin_role.c.environment_id == self.environment_id
                    )
                ).mappings().all()
            }
            roles = {rid: self._role_view(r) for rid, r in role_rows.items()}
            for rid in body.role_ids:
                if str(rid) not in roles:
                    raise IdentityFailure(400, "INVALID_ROLE_ID", f"未知角色标识 {rid}")
            dup = conn.execute(
                select(self.admin_user_binding.c.principal_id).where(
                    self.admin_user_binding.c.environment_id == self.environment_id,
                    self.admin_user_binding.c.subject == body.subject,
                )
            ).scalar_one_or_none()
            if dup is not None:
                raise IdentityFailure(409, "USER_SUBJECT_EXISTS", "账号已存在")
            conn.execute(
                insert(self.admin_user_binding).values(
                    environment_id=self.environment_id,
                    principal_id=pid,
                    subject=body.subject,
                    display_name=body.display_name.strip(),
                    enabled=body.enabled,
                    role_ids=[str(r) for r in body.role_ids],
                    extra_actions=sorted(set(body.extra_actions)),
                    password_scrypt=hash_password(body.password.get_secret_value()),
                    version=1,
                    created_at=now,
                    updated_at=now,
                )
            )
            row = conn.execute(
                select(self.admin_user_binding).where(
                    self.admin_user_binding.c.environment_id == self.environment_id,
                    self.admin_user_binding.c.principal_id == pid,
                )
            ).mappings().one()
            record = self._sync_user_identity_in_transaction(conn, pid, role_rows=role_rows)
        if preview_subjects is not None and record is not None:
            preview_subjects[record.subject] = record.subject
        self._record_audit(
            actor=actor,
            action="identity_mapping.write",
            event_type="admin.user.create",
            resource_id=pid,
            object_ref=f"admin-user:{pid}",
            object_version="1",
        )
        return self._build_user_view(row, roles, record.policy_version if record else "1")

    def update_user(
        self,
        actor: IdentityRecord,
        principal_id: UUID,
        body: AdminUserUpdateInput,
    ) -> AdminUserView:
        now = datetime.now(UTC)
        if body.role_ids is not None and not body.role_ids:
            raise IdentityFailure(400, "ROLE_REQUIRED", "账号至少需要绑定一个角色")
        with self.identity_store.transaction() as conn:
            role_rows = {
                str(r["role_id"]): r
                for r in conn.execute(
                    select(self.admin_role).where(
                        self.admin_role.c.environment_id == self.environment_id
                    )
                ).mappings().all()
            }
            roles = {rid: self._role_view(r) for rid, r in role_rows.items()}
            if body.role_ids is not None:
                for rid in body.role_ids:
                    if str(rid) not in roles:
                        raise IdentityFailure(400, "INVALID_ROLE_ID", f"未知角色标识 {rid}")
            current = conn.execute(
                select(self.admin_user_binding)
                .where(
                    self.admin_user_binding.c.environment_id == self.environment_id,
                    self.admin_user_binding.c.principal_id == principal_id,
                )
                .with_for_update()
            ).mappings().one_or_none()
            if current is None:
                raise IdentityFailure(404, "USER_NOT_FOUND", "当前范围没有对应账号")
            if str(current["version"]) != body.expected_version:
                raise IdentityFailure(409, "USER_VERSION_CONFLICT", "账号版本已变更，请刷新后重试")
            next_name = (
                body.display_name.strip()
                if body.display_name is not None
                else str(current["display_name"])
            )
            next_enabled = body.enabled if body.enabled is not None else bool(current["enabled"])
            next_roles = (
                [str(r) for r in body.role_ids]
                if body.role_ids is not None
                else [str(r) for r in current["role_ids"]]
            )
            next_extra = (
                sorted(set(body.extra_actions))
                if body.extra_actions is not None
                else sorted(set(str(a) for a in current["extra_actions"]))
            )
            next_scrypt = (
                hash_password(body.password.get_secret_value())
                if body.password is not None
                else current["password_scrypt"]
            )
            next_version = int(current["version"]) + 1
            conn.execute(
                update(self.admin_user_binding)
                .where(
                    self.admin_user_binding.c.environment_id == self.environment_id,
                    self.admin_user_binding.c.principal_id == principal_id,
                )
                .values(
                    display_name=next_name,
                    enabled=next_enabled,
                    role_ids=next_roles,
                    extra_actions=next_extra,
                    password_scrypt=next_scrypt,
                    version=next_version,
                    updated_at=now,
                )
            )
            row = conn.execute(
                select(self.admin_user_binding).where(
                    self.admin_user_binding.c.environment_id == self.environment_id,
                    self.admin_user_binding.c.principal_id == principal_id,
                )
            ).mappings().one()
            record = self._sync_user_identity_in_transaction(
                conn, principal_id, role_rows=role_rows
            )
        self._record_audit(
            actor=actor,
            action="identity_mapping.write",
            event_type="admin.user.update",
            resource_id=principal_id,
            object_ref=f"admin-user:{principal_id}",
            object_version=str(next_version),
        )
        return self._build_user_view(row, roles, record.policy_version if record else "1")


def install_admin_rbac(
    app: FastAPI,
    *,
    service: AdminRbacService,
    identity: IdentityService,
    preview_subjects: dict[str, str] | None = None,
) -> None:
    router = APIRouter()

    @router.get("/api/v1/session/workbench-profile", response_model=SessionWorkbenchProfile)
    def get_workbench_profile(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> SessionWorkbenchProfile:
        authenticated = identity.authenticate(request, credentials)
        return service.workbench_profile(authenticated)

    @router.get("/api/v1/admin/permissions", response_model=list[PermissionDescriptor])
    def list_permissions(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> list[PermissionDescriptor]:
        authenticated = identity.authenticate(request, credentials)
        service.require_admin(authenticated)
        return list(PERMISSION_CATALOG)

    @router.get("/api/v1/admin/roles", response_model=list[AdminRoleView])
    def list_roles(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> list[AdminRoleView]:
        authenticated = identity.authenticate(request, credentials)
        service.require_admin(authenticated)
        return service.list_roles()

    @router.post("/api/v1/admin/roles", status_code=201, response_model=AdminRoleView)
    def create_role(
        body: AdminRoleCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> AdminRoleView:
        authenticated = identity.authenticate(request, credentials)
        if authenticated.transport == "SESSION":
            identity.verify_cookie_write(request, authenticated)
        actor = service.require_admin_write(authenticated)
        return service.create_role(actor, body)

    @router.patch("/api/v1/admin/roles/{role_id}", response_model=AdminRoleView)
    def update_role(
        role_id: UUID,
        body: AdminRoleUpdateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> AdminRoleView:
        authenticated = identity.authenticate(request, credentials)
        if authenticated.transport == "SESSION":
            identity.verify_cookie_write(request, authenticated)
        actor = service.require_admin_write(authenticated)
        return service.update_role(actor, role_id, body)

    @router.get("/api/v1/admin/users", response_model=list[AdminUserView])
    def list_users(
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> list[AdminUserView]:
        authenticated = identity.authenticate(request, credentials)
        service.require_admin(authenticated)
        return service.list_users()

    @router.post("/api/v1/admin/users", status_code=201, response_model=AdminUserView)
    def create_user(
        body: AdminUserCreateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> AdminUserView:
        authenticated = identity.authenticate(request, credentials)
        if authenticated.transport == "SESSION":
            identity.verify_cookie_write(request, authenticated)
        actor = service.require_admin_write(authenticated)
        return service.create_user(actor, body, preview_subjects=preview_subjects)

    @router.patch("/api/v1/admin/users/{principal_id}", response_model=AdminUserView)
    def update_user(
        principal_id: UUID,
        body: AdminUserUpdateInput,
        request: Request,
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> AdminUserView:
        authenticated = identity.authenticate(request, credentials)
        if authenticated.transport == "SESSION":
            identity.verify_cookie_write(request, authenticated)
        actor = service.require_admin_write(authenticated)
        return service.update_user(actor, principal_id, body)

    app.include_router(router)

    def attach_profile(
        response: Response, identity: AuthenticatedIdentity, session: SessionView
    ) -> None:
        profile = service.profile_for_principal(
            session.principal, identity.subject, (grant.action for grant in session.capabilities)
        )
        response.headers["x-senly-allowed-workbenches"] = ",".join(profile.allowed_workbenches)
        response.headers["x-senly-default-workbench"] = profile.default_workbench

    app.state.attach_session_workbench_profile = attach_profile
