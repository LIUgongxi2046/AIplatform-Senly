from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.desktop import store
from senly.desktop.models import (
    CLIENT_RELEASE_STATE_LABELS,
    DESKTOP_SESSION_STATE_LABELS,
    AssistantSettingsInput,
    AssistantSettingsView,
    ClientReleasePage,
    ClientReleaseView,
    DesktopSessionCreateInput,
    DesktopSessionPage,
    DesktopSessionRevokeInput,
    DesktopSessionState,
    DesktopSessionView,
)
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource


class DesktopFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


def _digest(document: dict[str, Any]) -> str:
    return parameter_digest(document)


def _utc(value: Any) -> datetime:
    if not isinstance(value, datetime):
        raise TypeError("时间字段类型无效")
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _id_list(value: Any) -> list[UUID]:
    return [UUID(str(item)) for item in value]


def _session_view(row: Any) -> DesktopSessionView:
    state = DesktopSessionState(row["state"])
    return DesktopSessionView(
        environment_id=UUID(row["environment_id"]),
        organization_id=UUID(row["organization_id"]),
        desktop_session_id=UUID(row["desktop_session_id"]),
        version=str(row["version"]),
        created_at=_utc(row["created_at"]),
        created_by=UUID(row["created_by"]),
        updated_at=_utc(row["updated_at"]),
        device_id=UUID(row["device_id"]),
        principal_id=UUID(row["principal_id"]),
        os_session_id=row["os_session_id"],
        target_account_ref=UUID(row["target_account_ref"]) if row["target_account_ref"] else None,
        scope_ref=UUID(row["scope_ref"]),
        state=row["state"],
        state_label=DESKTOP_SESSION_STATE_LABELS[state],
        started_at=_utc(row["started_at"]),
        ended_at=_utc(row["ended_at"]) if row["ended_at"] else None,
        run_ids=_id_list(row["run_ids"]),
        review_ref=UUID(row["review_ref"]) if row["review_ref"] else None,
        retention_policy_id=UUID(row["retention_policy_id"]),
        target_application_ref=(
            UUID(row["target_application_ref"]) if row["target_application_ref"] else None
        ),
        outcome=row["outcome"],
        review_state=row["review_state"],
        draft_state=row["draft_state"],
        question_ref=row["question_ref"],
        guidance_timeline_ref=row["guidance_timeline_ref"],
        draft_snapshot_ref=row["draft_snapshot_ref"],
        revoke_reason=row["revoke_reason"],
    )


class Desktop:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies

    def _scope(self, connection: Connection, context: TrustedExecutionContext) -> dict[str, str]:
        values = {
            "environment": str(context.environment_id),
            "organization": str(context.organization_id),
        }
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            values,
        )
        return values

    def _policy(self, context: TrustedExecutionContext) -> Any:
        policy = self.policies.current(context)
        now = datetime.now(UTC)
        if (
            str(policy.environment_id) != str(context.environment_id)
            or str(policy.organization_id) != str(context.organization_id)
            or not policy.source_ref.strip()
            or not policy.valid_from <= now < policy.valid_until
        ):
            raise DesktopFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        event_type: str,
        object_ref: str,
        object_version: int,
        evidence: Sequence[str],
    ) -> None:
        policy = self._policy(context)
        roots = dict.fromkeys([policy.source_ref, *evidence])
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=store.new_id(),
                resource_id=resource_id,
                event_type=event_type,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=datetime.now(UTC),
                object_ref=object_ref,
                object_version=str(object_version),
                outcome=Outcome.Succeeded,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise DesktopFailure(403, "DESKTOP_SCOPE_DENIED", "当前请求超出授权动作")

    def _replay(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
    ) -> dict[str, Any] | None:
        row = (
            connection.execute(
                select(store.command).where(
                    store.command.c.environment_id == str(context.environment_id),
                    store.command.c.organization_id == str(context.organization_id),
                    store.command.c.operation == operation,
                    store.command.c.idempotency_key == key,
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["parameter_hash"] != digest:
            raise DesktopFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return dict(row["response"])

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        operation: str,
        key: str,
        digest: str,
        resource_id: str,
        version: int,
        response: dict[str, Any],
    ) -> None:
        connection.execute(
            store.command.insert().values(
                environment_id=str(context.environment_id),
                organization_id=str(context.organization_id),
                operation=operation,
                idempotency_key=key,
                parameter_hash=digest,
                resource_id=resource_id,
                result_version=version,
                response=response,
                created_at=datetime.now(UTC),
            )
        )

    def _session_row(
        self,
        connection: Connection,
        scope: dict[str, str],
        desktop_session_id: UUID,
    ) -> Any:
        row = (
            connection.execute(
                select(store.desktop_session).where(
                    store.desktop_session.c.environment_id == scope["environment"],
                    store.desktop_session.c.organization_id == scope["organization"],
                    store.desktop_session.c.desktop_session_id == str(desktop_session_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise DesktopFailure(404, "DESKTOP_SESSION_UNAVAILABLE", "当前范围没有对应设备会话")
        return row

    def list_sessions(
        self,
        context: TrustedExecutionContext,
        *,
        device_id: UUID | None,
        state: str | None,
        cursor: str | None,
        limit: int,
    ) -> DesktopSessionPage:
        self._require_action(context, "desktop_session.read")
        offset = int(cursor) if cursor is not None else 0
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            conditions = [
                store.desktop_session.c.environment_id == scope["environment"],
                store.desktop_session.c.organization_id == scope["organization"],
                store.desktop_session.c.principal_id == str(context.executor_id),
            ]
            if device_id is not None:
                conditions.append(store.desktop_session.c.device_id == str(device_id))
            if state is not None:
                conditions.append(store.desktop_session.c.state == state)
            total = int(
                connection.execute(
                    select(func.count()).select_from(store.desktop_session).where(*conditions)
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    select(store.desktop_session)
                    .where(*conditions)
                    .order_by(store.desktop_session.c.started_at.desc())
                    .offset(offset)
                    .limit(limit + 1)
                )
                .mappings()
                .all()
            )
            has_more = len(rows) > limit
            rows = rows[:limit]
            return DesktopSessionPage(
                items=[_session_view(row) for row in rows],
                next_cursor=str(offset + len(rows)) if has_more else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def get_current_session(self, context: TrustedExecutionContext) -> DesktopSessionView:
        self._require_action(context, "desktop_session.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.desktop_session)
                    .where(
                        store.desktop_session.c.environment_id == scope["environment"],
                        store.desktop_session.c.organization_id == scope["organization"],
                        store.desktop_session.c.principal_id == str(context.executor_id),
                    )
                    .order_by(store.desktop_session.c.started_at.desc())
                    .limit(1)
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise DesktopFailure(404, "DESKTOP_SESSION_UNAVAILABLE", "当前没有可用的设备会话")
            return _session_view(row)

    def get_session(
        self,
        context: TrustedExecutionContext,
        desktop_session_id: UUID,
    ) -> DesktopSessionView:
        self._require_action(context, "desktop_session.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._session_row(connection, scope, desktop_session_id)
            if row["principal_id"] != str(context.executor_id):
                raise DesktopFailure(403, "DESKTOP_SESSION_DENIED", "当前会话不属于当前员工")
            return _session_view(row)

    def create_session(
        self,
        context: TrustedExecutionContext,
        body: DesktopSessionCreateInput,
        key: str,
    ) -> DesktopSessionView:
        self._require_action(context, "desktop_session.write")
        digest = _digest({"input": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "desktop_session.create", key, digest)
            if replay is not None:
                return DesktopSessionView.model_validate(replay)
            if (
                body.target_account_ref is not None
                and body.target_account_ref != context.executor_id
            ):
                raise DesktopFailure(
                    403, "DESKTOP_TARGET_ACCOUNT_MISMATCH", "目标业务账号与当前员工映射不一致"
                )
            now = datetime.now(UTC)
            policy = self._policy(context)
            desktop_session_id = store.new_id()
            version = 1
            connection.execute(
                store.desktop_session.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    desktop_session_id=str(desktop_session_id),
                    version=version,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                    device_id=str(body.device_id),
                    principal_id=str(context.executor_id),
                    os_session_id=body.os_session_id,
                    target_account_ref=(
                        str(body.target_account_ref) if body.target_account_ref else None
                    ),
                    scope_ref=str(body.scope_ref),
                    state=DesktopSessionState.AUTHENTICATED.value,
                    started_at=now,
                    ended_at=None,
                    run_ids=[],
                    review_ref=None,
                    retention_policy_id=str(policy.retention_policy_id),
                    target_application_ref=None,
                    outcome=None,
                    review_state=None,
                    draft_state=None,
                    question_ref=None,
                    guidance_timeline_ref=None,
                    draft_snapshot_ref=None,
                    revoke_reason=None,
                )
            )
            row = self._session_row(connection, scope, desktop_session_id)
            view = _session_view(row)
            self._audit(
                connection,
                context,
                resource_id=desktop_session_id,
                event_type="desktop.session.started",
                object_ref=f"desktop.desktop_session:{desktop_session_id}",
                object_version=version,
                evidence=[str(body.device_id), str(context.executor_id)],
            )
            self._remember(
                connection,
                context,
                operation="desktop_session.create",
                key=key,
                digest=digest,
                resource_id=str(desktop_session_id),
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def revoke_session(
        self,
        context: TrustedExecutionContext,
        desktop_session_id: UUID,
        body: DesktopSessionRevokeInput,
        key: str,
    ) -> DesktopSessionView:
        self._require_action(context, "desktop_session.revoke")
        digest = _digest({"id": str(desktop_session_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "desktop_session.revoke", key, digest)
            if replay is not None:
                return DesktopSessionView.model_validate(replay)
            row = self._session_row(connection, scope, desktop_session_id)
            if row["principal_id"] != str(context.executor_id):
                raise DesktopFailure(403, "DESKTOP_SESSION_DENIED", "当前会话不属于当前员工")
            if str(row["version"]) != body.expected_version:
                raise DesktopFailure(412, "DESKTOP_SESSION_VERSION_STALE", "会话版本已经变化")
            if row["state"] in {
                DesktopSessionState.LOCKED.value,
                DesktopSessionState.REVOKED.value,
            }:
                raise DesktopFailure(409, "DESKTOP_SESSION_TERMINAL", "会话已经锁定或撤销")
            now = datetime.now(UTC)
            version = int(row["version"]) + 1
            connection.execute(
                store.desktop_session.update()
                .where(
                    store.desktop_session.c.environment_id == scope["environment"],
                    store.desktop_session.c.organization_id == scope["organization"],
                    store.desktop_session.c.desktop_session_id == str(desktop_session_id),
                )
                .values(
                    state=DesktopSessionState.REVOKED.value,
                    ended_at=now,
                    revoke_reason=body.reason,
                    version=version,
                    updated_at=now,
                )
            )
            updated = self._session_row(connection, scope, desktop_session_id)
            view = _session_view(updated)
            self._audit(
                connection,
                context,
                resource_id=desktop_session_id,
                event_type="desktop.session.revoked",
                object_ref=f"desktop.desktop_session:{desktop_session_id}",
                object_version=version,
                evidence=[str(context.executor_id)],
            )
            self._remember(
                connection,
                context,
                operation="desktop_session.revoke",
                key=key,
                digest=digest,
                resource_id=str(desktop_session_id),
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def get_settings(self, context: TrustedExecutionContext) -> AssistantSettingsView:
        self._require_action(context, "desktop.settings.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = (
                connection.execute(
                    select(store.assistant_settings).where(
                        store.assistant_settings.c.environment_id == scope["environment"],
                        store.assistant_settings.c.organization_id == scope["organization"],
                        store.assistant_settings.c.principal_id == str(context.executor_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                return _default_settings(context)
            return _settings_view(row)

    def save_settings(
        self,
        context: TrustedExecutionContext,
        body: AssistantSettingsInput,
        key: str,
    ) -> AssistantSettingsView:
        self._require_action(context, "desktop.settings.write")
        digest = _digest({"input": body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            replay = self._replay(connection, context, "desktop.settings.save", key, digest)
            if replay is not None:
                return AssistantSettingsView.model_validate(replay)
            now = datetime.now(UTC)
            existing = (
                connection.execute(
                    select(store.assistant_settings).where(
                        store.assistant_settings.c.environment_id == scope["environment"],
                        store.assistant_settings.c.organization_id == scope["organization"],
                        store.assistant_settings.c.principal_id == str(context.executor_id),
                    )
                )
                .mappings()
                .one_or_none()
            )
            if existing is None:
                version = 1
                connection.execute(
                    store.assistant_settings.insert().values(
                        environment_id=scope["environment"],
                        organization_id=scope["organization"],
                        principal_id=str(context.executor_id),
                        version=version,
                        created_at=now,
                        created_by=str(context.executor_id),
                        updated_at=now,
                        shortcut_key=body.shortcut_key,
                        tray_entry=body.tray_entry,
                        floating_entry=body.floating_entry,
                        voice_input=body.voice_input,
                        voice_output=body.voice_output,
                        default_authorization=body.default_authorization,
                        quiet_period=body.quiet_period,
                        lock_screen_hide=body.lock_screen_hide,
                        auto_read=body.auto_read,
                        continuous_listening=body.continuous_listening,
                        reading_speed=body.reading_speed,
                    )
                )
            else:
                version = int(existing["version"]) + 1
                connection.execute(
                    store.assistant_settings.update()
                    .where(
                        store.assistant_settings.c.environment_id == scope["environment"],
                        store.assistant_settings.c.organization_id == scope["organization"],
                        store.assistant_settings.c.principal_id == str(context.executor_id),
                    )
                    .values(
                        version=version,
                        updated_at=now,
                        shortcut_key=body.shortcut_key,
                        tray_entry=body.tray_entry,
                        floating_entry=body.floating_entry,
                        voice_input=body.voice_input,
                        voice_output=body.voice_output,
                        default_authorization=body.default_authorization,
                        quiet_period=body.quiet_period,
                        lock_screen_hide=body.lock_screen_hide,
                        auto_read=body.auto_read,
                        continuous_listening=body.continuous_listening,
                        reading_speed=body.reading_speed,
                    )
                )
            view = AssistantSettingsView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                principal_id=context.executor_id,
                version=str(version),
                updated_at=now,
                shortcut_key=body.shortcut_key,
                tray_entry=body.tray_entry,
                floating_entry=body.floating_entry,
                voice_input=body.voice_input,
                voice_output=body.voice_output,
                default_authorization=body.default_authorization,
                quiet_period=body.quiet_period,
                lock_screen_hide=body.lock_screen_hide,
                auto_read=body.auto_read,
                continuous_listening=body.continuous_listening,
                reading_speed=body.reading_speed,
            )
            self._audit(
                connection,
                context,
                resource_id=context.executor_id,
                event_type="desktop.settings.saved",
                object_ref=f"desktop.assistant_settings:{context.executor_id}",
                object_version=version,
                evidence=[str(context.executor_id)],
            )
            self._remember(
                connection,
                context,
                operation="desktop.settings.save",
                key=key,
                digest=digest,
                resource_id=str(context.executor_id),
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def list_client_releases(self, context: TrustedExecutionContext) -> ClientReleasePage:
        self._require_action(context, "desktop.client_release.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            rows = (
                connection.execute(
                    select(store.client_release)
                    .where(
                        store.client_release.c.environment_id == scope["environment"],
                        store.client_release.c.organization_id == scope["organization"],
                    )
                    .order_by(store.client_release.c.platform)
                )
                .mappings()
                .all()
            )
            return ClientReleasePage(
                items=[_release_view(row) for row in rows],
                next_cursor=None,
                total=len(rows),
                as_of=datetime.now(UTC),
            )


def _settings_view(row: Any) -> AssistantSettingsView:
    return AssistantSettingsView(
        environment_id=UUID(row["environment_id"]),
        organization_id=UUID(row["organization_id"]),
        principal_id=UUID(row["principal_id"]),
        version=str(row["version"]),
        updated_at=_utc(row["updated_at"]),
        shortcut_key=row["shortcut_key"],
        tray_entry=row["tray_entry"],
        floating_entry=row["floating_entry"],
        voice_input=row["voice_input"],
        voice_output=row["voice_output"],
        default_authorization=row["default_authorization"],
        quiet_period=row["quiet_period"],
        lock_screen_hide=row["lock_screen_hide"],
        auto_read=row["auto_read"],
        continuous_listening=row["continuous_listening"],
        reading_speed=row["reading_speed"],
    )


def _default_settings(context: TrustedExecutionContext) -> AssistantSettingsView:
    return AssistantSettingsView(
        environment_id=context.environment_id,
        organization_id=context.organization_id,
        principal_id=context.executor_id,
        version="1",
        updated_at=datetime.now(UTC),
        shortcut_key="Ctrl + S + H",
        tray_entry=True,
        floating_entry=True,
        voice_input=True,
        voice_output=True,
        default_authorization=True,
        quiet_period="22:00—08:00",
        lock_screen_hide=True,
        auto_read=False,
        continuous_listening=False,
        reading_speed="自然",
    )


def _release_view(row: Any) -> ClientReleaseView:
    return ClientReleaseView(
        environment_id=UUID(row["environment_id"]),
        organization_id=UUID(row["organization_id"]),
        release_id=UUID(row["release_id"]),
        platform=row["platform"],
        client_version=row["client_version"],
        architecture=row["architecture"],
        state=row["state"],
        state_label=CLIENT_RELEASE_STATE_LABELS[row["state"]],
        signer=row["signer"],
        checksum=row["checksum"],
        install_doc_ref=row["install_doc_ref"],
        version=str(row["version"]),
        updated_at=_utc(row["updated_at"]),
    )


def seed_reference_data(
    engine: Engine,
    environment_id: UUID,
    organization_id: UUID,
    *,
    actor_id: UUID,
) -> None:
    now = datetime.now(UTC)
    environment = str(environment_id)
    organization = str(organization_id)
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": environment, "organization": organization},
        )
        existing = connection.execute(
            select(func.count())
            .select_from(store.client_release)
            .where(
                store.client_release.c.environment_id == environment,
                store.client_release.c.organization_id == organization,
            )
        ).scalar_one()
        if int(existing) > 0:
            return
        for platform in ("Windows", "macOS"):
            connection.execute(
                store.client_release.insert().values(
                    environment_id=environment,
                    organization_id=organization,
                    release_id=str(store.new_id()),
                    version=1,
                    created_at=now,
                    created_by=str(actor_id),
                    updated_at=now,
                    platform=platform,
                    client_version=None,
                    architecture=None,
                    state="Pending",
                    signer=None,
                    checksum=None,
                    install_doc_ref=None,
                )
            )
