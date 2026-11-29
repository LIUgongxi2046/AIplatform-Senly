from collections.abc import Callable
from datetime import datetime
from typing import Any, Literal, cast
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from cronsim import CronSim
from pydantic import BaseModel, TypeAdapter
from senly.assets.workflow import (
    WORKFLOW_KIND,
    append_application_workflow,
    create_initial_application_workflow,
    read_application_workflow,
    validate_workflow,
)
from senly.contracts.catalog_models import (
    ApplicationCreateInput,
    ApplicationPatchInput,
    ApplicationView,
    CatalogDependency,
    CatalogSubmitInput,
    ProjectCreateInput,
    ProjectDefinition,
    ProjectPatchInput,
    ProjectView,
)
from senly.contracts.registry import SchemaRegistry
from senly.contracts.workflow_feature_models import ChatflowFeatures, EmptyPackageFeatures
from senly.contracts.workflow_legacy_models import LegacyWorkflowPackage
from senly.contracts.workflow_models import (
    WORKFLOW_SYSTEM_NAMESPACE,
    ApplicationWorkflowInput,
    ApplicationWorkflowView,
    WorkflowGraph,
    WorkflowMode,
    WorkflowVariable,
    WorkflowVariableScope,
    workflow_system_variables,
)
from senly.contracts.workflow_package_models import (
    PACKAGE_CREDENTIAL_MARKER,
    LegacyWorkflowPreview,
    WorkflowPackage,
    WorkflowPackageApplication,
    WorkflowPackageContent,
    WorkflowPackageCopy,
    WorkflowPackageReplacement,
)
from senly.contracts.workflow_trigger_models import (
    ScheduleTriggerDraft,
    WebhookTriggerDraft,
    WorkflowTriggerDrafts,
)
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import CursorCodec
from senly.runtime.results import RunScope, set_scope
from senly.runtime.service import request_digest
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection, Engine, RowMapping

from .workflow_legacy import preview_legacy_package

type DraftKind = Literal["project", "application"]
type DraftView = ProjectView | ApplicationView
type DraftAuthority = Callable[
    [Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext
]
type VisibleResources = Callable[[Connection], dict[DraftKind, list[UUID]]]
type DebugCounts = Callable[[TrustedExecutionContext, dict[UUID, UUID], datetime], dict[UUID, int]]
type KnowledgeDependencyReader = Callable[
    [Connection, TrustedExecutionContext, UUID, str], None
]

_PROJECT_DISPLAY_NAMES = """
    ,(SELECT display_name FROM identity.principal
       WHERE environment_id=h.environment_id AND principal_id=r.owner_id) AS owner_display_name
    ,(SELECT display_name FROM identity.principal
       WHERE environment_id=h.environment_id AND principal_id=h.created_by) AS creator_display_name
"""
_TRIGGER_DRAFTS = TypeAdapter(WorkflowTriggerDrafts)


class CatalogFailure(Exception):
    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


def _portable_configuration(value: object) -> bool:
    if isinstance(value, dict):
        items = cast(dict[str, object], value)
        sensitive = {
            "authorization", "authentication", "credential", "credentialref", "headers",
            "password", "apikey", "accesstoken", "secret", "clientsecret", "cookie",
            "认证", "凭证", "密钥", "请求头",
        }
        return all(
            (key.casefold().replace("_", "").replace("-", "") not in sensitive or not item)
            and _portable_configuration(item)
            for key, item in items.items()
        )
    if isinstance(value, list):
        return all(_portable_configuration(item) for item in cast(list[object], value))
    return True


def _package_variables(content: WorkflowPackageContent) -> list[WorkflowVariable]:
    groups: dict[WorkflowVariableScope, list[WorkflowVariable]] = {
        "INPUT": content.input_variables, "ENVIRONMENT": content.environment_variables,
        "SESSION": content.conversation_variables, "SYSTEM": content.system_variables,
    }
    variables = [item for group in groups.values() for item in group]
    if (
        len(content.input_variables) + len(content.environment_variables)
        + len(content.conversation_variables) > 100
        or len({(item.scope, item.name) for item in variables}) != len(variables)
        or any(item.scope != scope for scope, group in groups.items() for item in group)
    ):
        raise CatalogFailure(422, "CATALOG_PACKAGE_VARIABLES_INVALID", "应用包的变量分组或名称无效")
    if any(
        item.type == "secret" and item.credential_ref != PACKAGE_CREDENTIAL_MARKER
        for item in variables
    ):
        raise CatalogFailure(
            422, "CATALOG_PACKAGE_CREDENTIAL_INVALID", "应用包需要使用待映射凭证标记",
        )
    return variables


def _validate_trigger_drafts(triggers: WorkflowTriggerDrafts) -> set[str]:
    names = {trigger.name.casefold() for trigger in triggers}
    paths = [trigger.path for trigger in triggers if isinstance(trigger, WebhookTriggerDraft)]
    if len(names) != len(triggers) or len(set(paths)) != len(paths):
        raise CatalogFailure(422, "CATALOG_TRIGGER_DUPLICATE", "触发器名称和 Webhook 路径不能重复")
    credentials: set[str] = set()
    for trigger in triggers:
        if isinstance(trigger, ScheduleTriggerDraft):
            if len(trigger.cron.split()) != 5:
                raise CatalogFailure(
                    422, "CATALOG_TRIGGER_CRON_INVALID", "请输入有效的五段 Cron 表达式",
                )
            CronSim(trigger.cron, datetime(2000, 1, 1, tzinfo=ZoneInfo(trigger.timezone)))
        else:
            credentials.add(trigger.credential_variable)
    return credentials


def _require_trigger_credentials(references: set[str], variables: list[WorkflowVariable]) -> None:
    available = {
        item.name for item in variables if item.scope == "ENVIRONMENT" and item.type == "secret"
    }
    if references - available:
        raise CatalogFailure(
            422, "CATALOG_TRIGGER_CREDENTIAL_UNAVAILABLE", "触发器认证需要已声明的环境凭证变量",
        )


def _validate_package(package: WorkflowPackage) -> list[WorkflowVariable]:
    if len(package.model_dump_json(exclude_unset=True).encode()) > 2_000_000:
        raise CatalogFailure(413, "CATALOG_PACKAGE_TOO_LARGE", "应用包超过 2 MB")
    content = package.workflow
    if content.graph.variables:
        raise CatalogFailure(
            422, "CATALOG_PACKAGE_VARIABLES_INVALID", "请在应用包变量分组中声明变量",
        )
    variables = _package_variables(content)
    _require_trigger_credentials(_validate_trigger_drafts(content.triggers), variables)
    credential_fields = {f"{{{{env.{item.name}}}}}" for item in variables if item.type == "secret"}
    for node in content.graph.nodes:
        config = node.configuration.copy()
        if node.kind == "tool" and isinstance(reference := config.get("凭证"), str) and (
            reference in credential_fields
        ):
            del config["凭证"]
        if not _portable_configuration(config):
            raise CatalogFailure(
                422, "CATALOG_PACKAGE_CONFIGURATION_INVALID", "节点含有不可传输的认证配置",
            )
    if len({item.resource_id for item in content.dependencies}) != len(content.dependencies):
        raise CatalogFailure(422, "DUPLICATE_CATALOG_DEPENDENCY", "同一依赖只能引用一个版本")
    validate_workflow(content.graph.model_dump(exclude_unset=True), complete=True)
    return variables


def scope_values(context: TrustedExecutionContext) -> dict[str, UUID]:
    return {"environment_id": context.environment_id, "organization_id": context.organization_id}


_APPLICATION_FIELDS = """, h.project_id,s.submitted_at,s.evaluation_manifest_id,
    v.review_id,v.evaluation_id AS review_evaluation_id,v.decision AS review_decision,v.reviewed_at,
    live.manifest_id AS release_manifest_id, live.revision AS release_revision,
    live.version AS release_version, live.status AS release_status, live.effective_at
"""
_RELEASE_JOIN = """
    LEFT JOIN LATERAL (
        SELECT p.manifest_id,p.version,p.status,p.effective_at,m.revision,m.definition,m.checksum
        FROM catalog.release_pointer p JOIN catalog.release_manifest m
            USING(environment_id,organization_id,application_id,manifest_id)
        WHERE p.environment_id=h.environment_id AND p.organization_id=h.organization_id
          AND p.application_id=h.application_id {condition}
        ORDER BY p.version DESC LIMIT 1
    ) live ON true
"""


class CatalogDrafts:
    def __init__(
        self, engine: Engine, authorize: DraftAuthority, cursors: CursorCodec,
        schemas: SchemaRegistry, knowledge_dependency: KnowledgeDependencyReader | None = None,
    ) -> None:
        self.engine = engine
        self.authorize = authorize
        self.cursors = cursors
        self.schemas = schemas
        self.knowledge_dependency = knowledge_dependency

    def _authority(
        self, connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        current = self.authorize(connection, context, resource, action)
        if (
            current.environment_id, current.organization_id, current.executor_id,
            current.initiator_id, current.purpose, current.resource_id, current.action,
        ) != (
            context.environment_id, context.organization_id, context.executor_id,
            context.initiator_id, context.purpose, resource, action,
        ):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "授权超出当前项目或应用范围")
        return current

    def _current(self, connection: Connection, context: TrustedExecutionContext) -> None:
        set_scope(connection, RunScope(
            context.environment_id, context.organization_id, context.resource_id,
        ))
        current = self._authority(connection, context, context.resource_id, context.action)
        if current.model_copy(update={"checked_at": context.checked_at}) != context:
            raise CatalogFailure(409, "CATALOG_AUTHORITY_CHANGED", "当前权限已经变化")

    @staticmethod
    def _row(
        connection: Connection, context: TrustedExecutionContext, kind: DraftKind, object_id: UUID,
        revision: int | None = None, *, lock: bool = False,
        release_manifest: UUID | None = None, published: bool = False,
    ) -> RowMapping:
        application = kind == "application"
        parent = _APPLICATION_FIELDS if application else ""
        submission = """
            LEFT JOIN catalog.application_submission s
                USING(environment_id,organization_id,application_id,revision)
            LEFT JOIN catalog.application_review v
                USING(environment_id,organization_id,application_id,revision)
        """ + _RELEASE_JOIN.format(condition="""
            AND (NOT :published OR p.effective_at<=statement_timestamp())
            AND (CAST(:release_manifest AS uuid) IS NULL OR (
                p.manifest_id=:release_manifest AND p.status='ACTIVE'))
        """) if application else ""
        names = _PROJECT_DISPLAY_NAMES if kind == "project" else ""
        from_manifest = published or release_manifest is not None
        definition = "live.definition" if from_manifest else "r.definition"
        checksum = ",live.checksum AS manifest_checksum" if from_manifest else ""
        selected = "live.revision" if published else "COALESCE(:revision,h.version)"
        active = "AND live.status='ACTIVE'" if published else ""
        lock_clause = " FOR UPDATE OF h" if lock else ""
        row = connection.execute(text(f"""
            SELECT h.environment_id,h.organization_id,h.{kind}_id,h.created_at,h.created_by,
                   r.revision,r.name,r.owner_id,{definition},
                   r.recorded_at AS updated_at {parent} {names} {checksum}
            FROM catalog.{kind} h JOIN catalog.{kind}_revision r
                USING(environment_id,organization_id,{kind}_id)
            {submission}
            WHERE h.environment_id=:environment_id AND h.organization_id=:organization_id
              AND h.{kind}_id=:object_id AND r.revision={selected}
              {active}
            {lock_clause}
        """), {
            **scope_values(context), "object_id": object_id, "revision": revision,
            "release_manifest": release_manifest, "published": published,
        }).mappings().one_or_none()
        if row is None:
            raise CatalogFailure(404, "CATALOG_RESOURCE_UNAVAILABLE", "当前用途没有对应资源修订")
        if release_manifest is not None and row["release_manifest_id"] is None:
            raise CatalogFailure(409, "CATALOG_RELEASE_UNAVAILABLE", "原发布指针不可用")
        if row["definition"]["purpose"] != context.purpose:
            raise CatalogFailure(404, "CATALOG_RESOURCE_UNAVAILABLE", "当前用途没有对应资源修订")
        if from_manifest and request_digest(row["definition"]) != row["manifest_checksum"]:
            raise CatalogFailure(409, "CATALOG_RELEASE_CHECKSUM_CHANGED", "发布配置摘要不一致")
        return row

    @staticmethod
    def _view(kind: DraftKind, row: RowMapping) -> DraftView:
        values = {
            **row, "version": str(row["revision"]), "revision": str(row["revision"]),
            "status": "Draft", "review_state": "Draft", "review_ref": None, "evaluation_ref": None,
        }
        if kind == "project":
            return ProjectView.model_validate({
                **values, "development_state": "DEVELOPING", "release_refs": [],
            })
        submitted_at = values.pop("submitted_at", None)
        decision = values.pop("review_decision", None)
        review_id = values.pop("review_id", None)
        evaluation_id = values.pop("review_evaluation_id", None)
        reviewed_at = values.pop("reviewed_at", None)
        if submitted_at is not None:
            values.update(
                status="ReviewPending", review_state="PendingReview", updated_at=submitted_at,
            )
        if decision is not None:
            approved = decision == "APPROVE"
            values.update(
                status="ReviewPending" if approved else "Draft",
                review_state="Approved" if approved else "Rejected", updated_at=reviewed_at,
                review_ref=review_id, evaluation_ref=evaluation_id,
            )
        manifest_id = values.pop("release_manifest_id")
        release_revision = values.pop("release_revision")
        release_status = values.pop("release_status")
        release_version = values.pop("release_version")
        effective_at = values.pop("effective_at")
        values.pop("manifest_checksum", None)
        pointer = None
        if manifest_id is not None:
            pointer = {
                "environment_id": row["environment_id"], "organization_id": row["organization_id"],
                "application_id": row["application_id"], "manifest_id": manifest_id,
                "version": str(release_version), "status": release_status,
                "effective_at": effective_at,
            }
            if release_revision == row["revision"]:
                values.update(
                    status="Published" if release_status == "ACTIVE" else "Disabled",
                    updated_at=effective_at,
                )
        return ApplicationView.model_validate({
            **values, "release_pointer": pointer,
            "configuration_checksum": request_digest(row["definition"]),
        })

    def _project(
        self, connection: Connection, context: TrustedExecutionContext, project_id: UUID,
    ) -> None:
        self._authority(connection, context, project_id, "project.read")
        self._row(connection, context, "project", project_id)

    def _read(
        self, connection: Connection, context: TrustedExecutionContext, kind: DraftKind,
        object_id: UUID, revision: int | None = None, *, release_manifest: UUID | None = None,
        published: bool = False,
    ) -> DraftView:
        row = self._row(connection, context, kind, object_id, revision,
                        release_manifest=release_manifest, published=published)
        if kind == "application":
            self._project(connection, context, row["project_id"])
        return self._view(kind, row)

    def get(
        self, context: TrustedExecutionContext, kind: DraftKind, object_id: UUID,
        revision: int | None, *, release_manifest: UUID | None = None, published: bool = False,
    ) -> DraftView:
        if (context.resource_id, context.action) != (object_id, f"{kind}.read"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能读取该资源")
        if published and (kind != "application" or revision is not None
                          or release_manifest is not None):
            raise CatalogFailure(422, "CATALOG_RELEASE_QUERY_INVALID", "生效版本查询需使用应用编号")
        with self.engine.begin() as connection:
            self._current(connection, context)
            return self._read(
                connection, context, kind, object_id, revision,
                release_manifest=release_manifest, published=published,
            )

    def debug_application(
        self, context: TrustedExecutionContext, application_id: UUID, revision: int | None,
    ) -> ApplicationView:
        if (context.resource_id, context.action) != (application_id, "application.debug"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能调试该应用")
        with self.engine.begin() as connection:
            self._current(connection, context)
            self._authority(connection, context, application_id, "application.read")
            result = self._read(connection, context, "application", application_id)
            assert isinstance(result, ApplicationView)
            if revision is not None and int(result.revision) != revision:
                raise CatalogFailure(409, "CATALOG_VERSION_CONFLICT", "当前草稿版本已经变化")
            return result

    def _command(
        self, connection: Connection, context: TrustedExecutionContext, key: str,
        body: BaseModel, expected: int | None, *, operation: str | None = None,
    ) -> tuple[dict[str, Any], RowMapping | None]:
        action = operation or context.action
        digest = request_digest({
            "purpose": context.purpose, "resource": str(context.resource_id), "expected": expected,
            "body": body.model_dump(mode="json", exclude_unset=True),
        })
        values = {
            **scope_values(context), "principal_id": context.executor_id,
            "operation": action, "request_key": key, "request_digest": digest,
        }
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {
            "key": f"catalog:{context.environment_id}:{context.organization_id}:"
                   f"{context.executor_id}:{action}:{key}",
        })
        original = connection.execute(text("""
            SELECT resource_id,revision,request_digest FROM catalog.command
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND principal_id=:principal_id AND operation=:operation AND request_key=:request_key
        """), values).mappings().one_or_none()
        if original is not None and original["request_digest"] != digest:
            raise CatalogFailure(409, "IDEMPOTENCY_CONFLICT", "原请求标识关联不同内容或版本")
        return values, original

    @staticmethod
    def _remember(
        connection: Connection, values: dict[str, Any], resource: UUID, revision: int,
    ) -> None:
        connection.execute(text("""
            INSERT INTO catalog.command(environment_id,organization_id,principal_id,operation,
                request_key,request_digest,resource_id,revision)
            VALUES(:environment_id,:organization_id,:principal_id,:operation,
                :request_key,:request_digest,:resource_id,:revision)
        """), {**values, "resource_id": resource, "revision": revision})

    def _record_revision(
        self, connection: Connection, context: TrustedExecutionContext, kind: DraftKind,
        resource: UUID, revision: int, proposed: dict[str, Any], recorded_at: datetime,
    ) -> None:
        definition = proposed["definition"]
        if definition["purpose"] != context.purpose:
            raise CatalogFailure(403, "CATALOG_PURPOSE_DENIED", "当前授权用途与配置用途不一致")
        schema = "urn:senly:lld:catalog:1.0.0#/$defs/" + kind.title() + "Definition"
        if not self.schemas.is_valid_reference(schema, definition):
            raise CatalogFailure(422, "INVALID_CATALOG_DEFINITION", "配置不符合当前发布的 Schema")
        owner_exists = connection.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM identity.principal p JOIN identity.membership m
                    USING(environment_id,principal_id)
                WHERE p.environment_id=:environment_id AND p.principal_id=:owner_id
                  AND p.enabled AND m.organization_id=:organization_id
                  AND m.valid_from<=statement_timestamp()
                  AND (m.valid_until IS NULL OR m.valid_until>statement_timestamp())
            )
        """), {**scope_values(context), "owner_id": proposed["owner_id"]})
        if not owner_exists:
            raise CatalogFailure(
                422, "CATALOG_OWNER_UNAVAILABLE", "负责人需要属于当前组织的有效任职",
            )
        source = None
        trigger_credentials: set[str] = set()
        if kind == "application":
            triggers = _TRIGGER_DRAFTS.validate_python(definition.get("workflow_triggers") or [])
            if definition.get("chatflow_features") is not None or triggers:
                self._require_workflow_kind(definition["kind"])
            trigger_credentials = _validate_trigger_drafts(triggers)
            dependencies = [item["resource_id"] for item in definition["dependency_versions"]]
            if len(dependencies) != len(set(dependencies)):
                raise CatalogFailure(
                    422, "DUPLICATE_CATALOG_DEPENDENCY", "同一依赖只能引用一个版本",
                )
            policy = definition.get("inference_policy")
            if policy is not None:
                self._inference_models(
                    connection, context, policy, definition["dependency_versions"],
                )
            bindings = definition.get("dependency_bindings")
            if bindings is not None:
                self._typed_dependencies(
                    connection, context, bindings, definition["dependency_versions"],
                )
            workflow_ref = definition.get("workflow_revision_ref")
            if workflow_ref is not None:
                self._require_workflow_kind(definition["kind"])
                source = self._workflow_source(connection, context, resource, UUID(workflow_ref))
                if source["status"] == "Disabled":
                    raise CatalogFailure(422, "CATALOG_WORKFLOW_UNAVAILABLE", "工作流修订已经停用")
        connection.execute(text(f"""
            INSERT INTO catalog.{kind}_revision(environment_id,organization_id,{kind}_id,revision,
                name,owner_id,definition,recorded_at,recorded_by)
            VALUES(:environment_id,:organization_id,:resource,:revision,
                :name,:owner_id,:definition,:recorded_at,:recorded_by)
        """).bindparams(bindparam("definition", type_=JSONB)), {
            **scope_values(context), **proposed, "resource": resource, "revision": revision,
            "recorded_at": recorded_at, "recorded_by": context.executor_id,
        })
        if trigger_credentials:
            if source is None:
                _require_trigger_credentials(trigger_credentials, [])
            else:
                if not source["owned"]:
                    self._authority(
                        connection, context, source["content_ref"], "asset_content.read",
                    )
                workflow = read_application_workflow(
                    connection, resource, revision, source["checksum"],
                )
                _require_trigger_credentials(trigger_credentials, workflow.variables)

    def _inference_models(
        self, connection: Connection, context: TrustedExecutionContext, policy: dict[str, Any],
        dependencies: list[dict[str, str]],
    ) -> None:
        revisions = {item["resource_id"]: item["version"] for item in dependencies}
        model_bindings = {
            (item["resource_id"], item["version"])
            for item in (policy["primary_model"], policy["standby_model"])
        }
        for model, version in sorted(model_bindings):
            if revisions.get(model) != version:
                raise CatalogFailure(422, "CATALOG_MODEL_NOT_PINNED", "推理模型必须固定到依赖清单")
            self._authority(connection, context, UUID(model), "model.read")
            exists = connection.scalar(text("""
                SELECT EXISTS (
                    SELECT model_id FROM model_gateway.model_revision
                    WHERE environment_id=:environment_id AND organization_id=:organization_id
                      AND model_id=:model AND revision::text=:revision
                )
            """), {**scope_values(context), "model": UUID(model), "revision": version})
            if not exists:
                raise CatalogFailure(422, "CATALOG_MODEL_VERSION_UNKNOWN", "当前范围没有该模型修订")

    def _typed_dependencies(
        self, connection: Connection, context: TrustedExecutionContext, bindings: dict[str, Any],
        dependencies: list[dict[str, str]],
    ) -> None:
        revisions = {item["resource_id"]: item["version"] for item in dependencies}
        skill, knowledge, tool = (bindings[key] for key in ("skill", "knowledge", "read_tool"))
        resources = {item["resource_id"] for item in (skill, knowledge, tool)}
        if len(resources) != 3 or any(
            revisions.get(item["resource_id"]) != item["version"]
            for item in (skill, knowledge, tool)
        ):
            raise CatalogFailure(422, "CATALOG_DEPENDENCY_NOT_PINNED", "依赖类型及固定版本不匹配")

        skill_id = UUID(skill["resource_id"])
        self._authority(connection, context, skill_id, "skill.read")
        skill_exists = connection.scalar(text("""
            SELECT EXISTS (
                SELECT asset_id FROM assets.revision
                WHERE environment_id=:environment_id AND organization_id=:organization_id
                  AND asset_id=:resource AND revision::text=:revision
                  AND kind='SKILL' AND status<>'Disabled'
            )
        """), {**scope_values(context), "resource": skill_id, "revision": skill["version"]})
        if not skill_exists:
            raise CatalogFailure(422, "CATALOG_SKILL_UNAVAILABLE", "当前范围没有该 Skill 修订")

        if self.knowledge_dependency is None:
            raise CatalogFailure(503, "CATALOG_KNOWLEDGE_UNAVAILABLE", "知识依赖服务尚未接入")
        knowledge_context = self._authority(
            connection, context, context.organization_id, "knowledge.read",
        )
        self.knowledge_dependency(
            connection, knowledge_context, UUID(knowledge["resource_id"]), knowledge["version"],
        )

        self._authority(connection, context, context.organization_id, "tool.read")
        tool_exists = connection.scalar(text("""
            SELECT EXISTS (
                SELECT resource_id FROM tooling.tool
                WHERE environment_id=CAST(:environment_id AS text)
                  AND organization_id=CAST(:organization_id AS text)
                  AND resource_id=:resource AND revision::text=:revision
                  AND mode='Read' AND status<>'Disabled' AND credential_ref=:credential
            )
        """), {
            **scope_values(context), "resource": UUID(tool["resource_id"]),
            "revision": tool["version"], "credential": bindings["tool_credential_ref"],
        })
        if not tool_exists:
            raise CatalogFailure(
                422, "CATALOG_TOOL_BINDING_UNAVAILABLE", "只读工具版本或凭证引用不可用",
            )

    def _changed_schema_refs(
        self, connection: Connection, context: TrustedExecutionContext,
        previous: dict[str, Any], proposed: dict[str, Any],
    ) -> None:
        keys = ("input_schema_ref", "output_schema_ref")
        changed = {proposed[key] for key in keys if proposed[key] != previous.get(key)}
        for reference in sorted(changed):
            content_id = UUID(reference)
            self._authority(connection, context, content_id, "asset_content.read")
            exists = connection.scalar(text("""
                SELECT EXISTS (
                    SELECT content_id FROM assets.content
                    WHERE environment_id=:environment_id AND organization_id=:organization_id
                      AND content_id=:content AND kind='APPLICATION_SCHEMA'
                      AND schema_version='1.0.0'
                )
            """), {**scope_values(context), "content": content_id})
            if not exists:
                raise CatalogFailure(
                    422, "CATALOG_SCHEMA_UNAVAILABLE", "当前范围没有对应应用 Schema 正文",
                )

    @staticmethod
    def _require_workflow_kind(application_kind: str) -> WorkflowMode:
        if application_kind == "Workflow" or application_kind == "Chatflow":
            return application_kind
        raise CatalogFailure(
            422, "CATALOG_WORKFLOW_KIND_REQUIRED", "当前应用类型不支持引用工作流图",
        )

    def _workflow_source(
        self, connection: Connection, context: TrustedExecutionContext,
        application_id: UUID, revision_id: UUID,
        shared_sources: list[TrustedExecutionContext] | None = None,
    ) -> RowMapping:
        row = connection.execute(text("""
            SELECT r.revision,r.status,r.content_ref,r.checksum,
                r.asset_id=a.application_id AND COALESCE(r.project_id=a.project_id,false) AS owned
            FROM assets.revision r JOIN catalog.application a USING(environment_id,organization_id)
            WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
              AND a.application_id=:application_id AND r.asset_revision_id=:revision_id
              AND r.kind=:kind AND r.schema_version='1.0.0'
        """), {
            **scope_values(context), "application_id": application_id,
            "revision_id": revision_id, "kind": WORKFLOW_KIND,
        }).mappings().one_or_none()
        if row is None or not row["owned"]:
            authority = self._authority(connection, context, revision_id, "asset_revision.read")
            if shared_sources is not None:
                shared_sources.append(authority)
        if row is None:
            raise CatalogFailure(
                422, "CATALOG_WORKFLOW_UNAVAILABLE", "当前范围没有可引用的工作流修订",
            )
        return row

    def _workflow_view(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping,
        shared_sources: list[TrustedExecutionContext] | None = None,
    ) -> ApplicationWorkflowView:
        mode = self._require_workflow_kind(row["definition"]["kind"])
        app_id: UUID = row["application_id"]
        version: int = row["revision"]
        reference = row["definition"].get("workflow_revision_ref")
        if reference is None:
            return ApplicationWorkflowView(
                application_id=app_id, application_revision=str(version),
                mode=mode,
                workflow_revision_ref=None, asset_revision=None, checksum=None, workflow=None,
                system_variables=workflow_system_variables(None),
            )
        revision_id = UUID(reference)
        source = self._workflow_source(connection, context, app_id, revision_id, shared_sources)
        if not source["owned"]:
            authority = self._authority(
                connection, context, source["content_ref"], "asset_content.read",
            )
            if shared_sources is not None:
                shared_sources.append(authority)
        graph = read_application_workflow(connection, app_id, version, source["checksum"])
        return ApplicationWorkflowView(
            application_id=app_id, application_revision=str(version),
            mode=mode,
            workflow_revision_ref=revision_id, asset_revision=str(source["revision"]),
            checksum=source["checksum"],
            workflow=graph, system_variables=workflow_system_variables(graph),
        )

    def workflow(
        self, context: TrustedExecutionContext, application_id: UUID, revision: int | None,
        *, shared_sources: list[TrustedExecutionContext] | None = None,
    ) -> ApplicationWorkflowView:
        if (context.resource_id, context.action) != (application_id, "application.read"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能读取工作流草稿")
        with self.engine.begin() as connection:
            self._current(connection, context)
            row = self._row(connection, context, "application", application_id, revision)
            self._project(connection, context, row["project_id"])
            return self._workflow_view(connection, context, row, shared_sources)

    def export_package(
        self, context: TrustedExecutionContext, application_id: UUID, revision: int | None,
    ) -> tuple[WorkflowPackage, int]:
        if (context.resource_id, context.action) != (application_id, "application.export"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能导出应用包")
        with self.engine.begin() as connection:
            self._current(connection, context)
            self._authority(connection, context, application_id, "application.read")
            row = self._row(connection, context, "application", application_id, revision)
            self._project(connection, context, row["project_id"])
            source = self._workflow_view(connection, context, row)
            if source.workflow is None:
                raise CatalogFailure(422, "CATALOG_PACKAGE_NO_GRAPH", "请保存工作流后导出应用包")
            variables = source.workflow.variables
            graph = WorkflowGraph.model_validate(source.workflow.model_dump(
                exclude_unset=True, exclude={"variables"},
            ))
            features = row["definition"].get("chatflow_features")
            package = WorkflowPackage(
                kind="senly-workflow", version="2.0",
                app=WorkflowPackageApplication(
                    id=application_id, name=row["name"], mode=source.mode,
                ),
                workflow=WorkflowPackageContent(
                    graph=graph,
                    input_variables=[item for item in variables if item.scope == "INPUT"],
                    environment_variables=[
                        item.model_copy(update={"credential_ref": PACKAGE_CREDENTIAL_MARKER})
                        if item.type == "secret" else item
                        for item in variables if item.scope == "ENVIRONMENT"
                    ],
                    conversation_variables=[item for item in variables if item.scope == "SESSION"],
                    system_variables=source.system_variables,
                    dependencies=[CatalogDependency.model_validate(item) for item in (
                        row["definition"]["dependency_versions"]
                    )],
                    triggers=_TRIGGER_DRAFTS.validate_python(
                        row["definition"].get("workflow_triggers") or [],
                    ), observability={}, settings={},
                    features=ChatflowFeatures.model_validate(features) if features is not None
                    else EmptyPackageFeatures(),
                ),
            )
            _validate_package(package)
            return package, int(source.application_revision)

    def preview_package(
        self, context: TrustedExecutionContext, application_id: UUID,
        package: WorkflowPackage | LegacyWorkflowPackage,
    ) -> WorkflowPackage | LegacyWorkflowPreview:
        if (context.resource_id, context.action) != (application_id, "application.read"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能预览应用包")
        with self.engine.begin() as connection:
            self._current(connection, context)
            application = self._read(connection, context, "application", application_id)
            if isinstance(package, LegacyWorkflowPackage):
                if len(package.model_dump_json(exclude_unset=True).encode()) > 2_000_000:
                    raise CatalogFailure(413, "CATALOG_PACKAGE_TOO_LARGE", "应用包超过 2 MB")
                assert isinstance(application, ApplicationView)
                preview = preview_legacy_package(package, application.definition)
                if preview.package is not None:
                    _validate_package(preview.package)
                return preview
            _validate_package(package)
            return package

    def _package_draft(
        self, connection: Connection, context: TrustedExecutionContext, row: RowMapping,
        replacement: WorkflowPackageReplacement, *, application_id: UUID,
    ) -> ApplicationWorkflowInput:
        package = replacement.package
        variables = _validate_package(package)
        content = package.workflow
        if content.observability or content.settings:
            raise CatalogFailure(
                422, "CATALOG_PACKAGE_CONFIGURATION_UNAVAILABLE", "目标草稿无法接收这些应用设置",
            )
        if {item.resource_id: item.version for item in content.dependencies} != {
            UUID(item["resource_id"]): item["version"]
            for item in row["definition"]["dependency_versions"]
        }:
            raise CatalogFailure(
                422, "CATALOG_PACKAGE_DEPENDENCIES_CHANGED", "应用包依赖与目标草稿的固定版本不一致",
            )
        bindings = replacement.credential_bindings
        if set(bindings) != {item.name for item in variables if item.type == "secret"}:
            raise CatalogFailure(
                422, "CATALOG_PACKAGE_CREDENTIAL_INVALID", "请映射全部且仅映射已声明的凭证变量",
            )
        registered: dict[UUID, UUID] = {}
        for reference in sorted(set(bindings.values())):
            self._authority(connection, context, reference, "credential_reference.read")
            credential = connection.scalar(text("""
                SELECT identity.workflow_package_reference(:reference,:consumer,:purpose)
            """), {
                "reference": reference, "purpose": context.purpose,
                "consumer": application_id,
            })
            if not isinstance(credential, UUID):
                raise CatalogFailure(
                    422, "CATALOG_PACKAGE_CREDENTIAL_UNAVAILABLE", "目标应用没有可用的凭证引用",
                )
            registered[reference] = credential
        definitions = [
            item.model_copy(update={"credential_ref": str(registered[bindings[item.name]])})
            if item.type == "secret" else item for item in variables if item.scope != "SYSTEM"
        ]
        return ApplicationWorkflowInput.model_validate({
            **content.graph.model_dump(exclude_unset=True), "mode": package.app.mode,
            "variables": [item.model_dump(exclude_unset=True) for item in definitions],
        })

    def save_workflow(
        self, context: TrustedExecutionContext, application_id: UUID,
        body: ApplicationWorkflowInput | WorkflowPackageReplacement, expected: int, key: str,
    ) -> ApplicationWorkflowView:
        if (context.resource_id, context.action) != (application_id, "application.update_draft"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能编辑工作流草稿")
        with self.engine.begin() as connection:
            self._current(connection, context)
            self._authority(connection, context, application_id, "application.read")
            from_package = isinstance(body, WorkflowPackageReplacement)
            operation = (
                "application.workflow_package.replace" if from_package
                else "application.workflow.save"
            )
            values, original = self._command(
                connection, context, key, body, expected, operation=operation,
            )
            if original is not None:
                row = self._row(
                    connection, context, "application", application_id, original["revision"],
                )
                self._project(connection, context, row["project_id"])
                return self._workflow_view(connection, context, row)
            row = self._row(connection, context, "application", application_id, lock=True)
            self._project(connection, context, row["project_id"])
            if row["revision"] != expected:
                raise CatalogFailure(409, "CATALOG_VERSION_CONFLICT", "当前草稿版本已经变化")
            draft = self._package_draft(
                connection, context, row, body, application_id=application_id,
            ) if from_package else body
            current_mode = self._require_workflow_kind(row["definition"]["kind"])
            current_graph = None
            if row["definition"].get("workflow_revision_ref") is not None:
                current_graph = self._workflow_view(connection, context, row).workflow
            submitted_system = {
                item.name: item for item in draft.variables if item.scope == "SYSTEM"
            }
            if submitted_system and submitted_system != {
                item.name: item for item in (current_graph.variables if current_graph else [])
                if item.scope == "SYSTEM"
            }:
                raise CatalogFailure(
                    422, "CATALOG_SYSTEM_VARIABLE_READ_ONLY", "系统变量由运行服务提供",
                )
            if any(node.id == WORKFLOW_SYSTEM_NAMESPACE for node in draft.nodes) and (
                current_graph is None
                or all(node.id != WORKFLOW_SYSTEM_NAMESPACE for node in current_graph.nodes)
            ):
                raise CatalogFailure(
                    422, "CATALOG_WORKFLOW_NAMESPACE_RESERVED", "节点编号属于系统变量作用域",
                )
            graph_data = draft.model_dump(
                exclude_unset=True, exclude={"mode"},
            )
            if (
                "variables" not in graph_data and current_graph is not None
                and "variables" in current_graph.model_fields_set
            ):
                graph_data["variables"] = current_graph.model_dump(exclude_unset=True)["variables"]
            if "variables" in graph_data:
                graph_data["variables"] = [
                    item for item in graph_data["variables"] if item["scope"] != "SYSTEM"
                ]
            graph = WorkflowGraph.model_validate(graph_data)
            workflow_ref = append_application_workflow(connection, context, self.schemas, graph)
            definition: dict[str, Any] = {
                **row["definition"],
                "kind": draft.mode if draft.mode is not None else current_mode,
                "workflow_revision_ref": str(workflow_ref),
            }
            if from_package and "features" in body.package.workflow.model_fields_set:
                self._apply_package_features(definition, body.package.workflow.features)
            if from_package and "triggers" in body.package.workflow.model_fields_set:
                definition["workflow_triggers"] = [
                    item.model_dump(mode="json") for item in body.package.workflow.triggers
                ]
            proposed = {"name": row["name"], "owner_id": row["owner_id"], "definition": definition}
            revision = self._advance(
                connection, context, "application", application_id, row, proposed, values,
            )
            return self._workflow_view(
                connection, context, self._row(
                    connection, context, "application", application_id, revision,
                ),
            )

    def copy_package(
        self, context: TrustedExecutionContext, source_id: UUID,
        body: WorkflowPackageCopy, expected: int, key: str,
    ) -> DraftView:
        if (context.resource_id, context.action) != (context.organization_id, "application.create"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能创建独立应用")
        name = body.name.strip()
        if name in {"__proto__", "prototype", "constructor"}:
            raise CatalogFailure(422, "CATALOG_APPLICATION_NAME_INVALID", "该名称为保留名称")
        with self.engine.begin() as connection:
            self._current(connection, context)
            source_authority = self._authority(connection, context, source_id, "application.read")
            values, original = self._command(
                connection, source_authority, key, body, expected,
                operation="application.workflow_package.copy",
            )
            source = self._row(connection, context, "application", source_id, lock=original is None)
            project_id: UUID = source["project_id"]
            self._project(connection, context, project_id)
            if original is not None:
                return self._read(
                    connection, context, "application",
                    original["resource_id"], original["revision"],
                )
            if source["revision"] != expected:
                raise CatalogFailure(409, "CATALOG_VERSION_CONFLICT", "来源应用的草稿版本已经变化")
            self._require_workflow_kind(source["definition"]["kind"])
            self._require_application_copy_name(connection, context, project_id, name)
            draft = self._package_draft(
                connection, context, source, body, application_id=body.application_id,
            )
            if any(node.id == WORKFLOW_SYSTEM_NAMESPACE for node in draft.nodes):
                raise CatalogFailure(
                    422, "CATALOG_WORKFLOW_NAMESPACE_RESERVED", "节点编号属于系统变量作用域",
                )
            definition: dict[str, Any] = {
                **source["definition"], "kind": body.package.app.mode,
                "configuration_revision_id": str(uuid4()), "channel_config_refs": [],
            }
            self._apply_package_features(definition, body.package.workflow.features)
            definition["workflow_triggers"] = [
                item.model_dump(mode="json") for item in body.package.workflow.triggers
            ]
            self._changed_schema_refs(connection, context, {}, definition)
            graph = WorkflowGraph.model_validate(
                draft.model_dump(exclude_unset=True, exclude={"mode"}),
            )
            now: datetime = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
            resource = self._insert(connection, context, "application", {
                "project_id": project_id, "name": name, "owner_id": context.initiator_id,
                "definition": definition,
            }, now, resource=body.application_id, workflow=graph)
            self._remember(connection, values, resource, 1)
            return self._read(connection, context, "application", resource, 1)

    @staticmethod
    def _apply_package_features(
        definition: dict[str, Any], features: ChatflowFeatures | EmptyPackageFeatures,
    ) -> None:
        if isinstance(features, ChatflowFeatures):
            definition["chatflow_features"] = features.model_dump(mode="json")
        else:
            definition.pop("chatflow_features", None)

    @staticmethod
    def _require_application_copy_name(
        connection: Connection, context: TrustedExecutionContext, project_id: UUID, name: str,
    ) -> None:
        scope = scope_values(context)
        lock = f"catalog:application-name:{context.environment_id}:{context.organization_id}"
        connection.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {
            "key": f"{lock}:{project_id}:{name}",
        })
        taken = connection.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM catalog.application a JOIN catalog.application_revision d
                  USING(environment_id,organization_id,application_id)
                WHERE a.environment_id=:environment_id AND a.organization_id=:organization_id
                  AND a.project_id=:project_id AND a.version=d.revision AND d.name=:name
            )
        """), {**scope, "project_id": project_id, "name": name})
        if taken:
            raise CatalogFailure(409, "CATALOG_APPLICATION_NAME_TAKEN", "当前项目已使用该应用名称")

    def create(
        self, context: TrustedExecutionContext, body: ProjectCreateInput | ApplicationCreateInput,
        key: str,
    ) -> DraftView:
        kind: DraftKind = "application" if isinstance(body, ApplicationCreateInput) else "project"
        if (context.resource_id, context.action) != (context.organization_id, f"{kind}.create"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能在该组织创建资源")
        with self.engine.begin() as connection:
            self._current(connection, context)
            values, original = self._command(connection, context, key, body, None)
            if original is not None:
                return self._read(
                    connection, context, kind, original["resource_id"], original["revision"],
                )
            if isinstance(body, ApplicationCreateInput):
                self._project(connection, context, body.project_id)
            proposed = body.model_dump(mode="json")
            application = None
            if isinstance(body, ProjectCreateInput) and body.template is not None:
                proposed, application = self._template(connection, context, body)
            if kind == "project":
                self._require_project_name(connection, context, body.name)
            now: datetime = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
            resource = self._insert(connection, context, kind, proposed, now)
            if application is not None:
                self._insert(connection, context, "application", {
                    **application, "project_id": resource,
                }, now)
            self._remember(connection, values, resource, 1)
            return self._read(connection, context, kind, resource, 1)

    def _insert(
        self, connection: Connection, context: TrustedExecutionContext,
        kind: DraftKind, proposed: dict[str, Any], now: datetime, *,
        resource: UUID | None = None, workflow: WorkflowGraph | None = None,
    ) -> UUID:
        resource = resource if resource is not None else uuid4()
        parent_column, parent_value = (
            (",project_id", ",:project_id") if kind == "application" else ("", "")
        )
        inserted = connection.scalar(text(f"""
            INSERT INTO catalog.{kind}(environment_id,organization_id,{kind}_id,version,
                created_at,created_by{parent_column})
            VALUES(:environment_id,:organization_id,:resource,1,:now,:principal_id{parent_value})
            ON CONFLICT DO NOTHING RETURNING {kind}_id
        """), {
            **scope_values(context), **proposed, "resource": resource, "now": now,
            "principal_id": context.executor_id,
        })
        if inserted is None:
            raise CatalogFailure(409, "CATALOG_RESOURCE_ID_TAKEN", "当前资源编号已使用")
        if workflow is not None:
            workflow_ref = create_initial_application_workflow(
                connection, context, self.schemas, workflow, resource,
            )
            proposed = {
                **proposed, "definition": {
                    **proposed["definition"], "workflow_revision_ref": str(workflow_ref),
                },
            }
        self._record_revision(connection, context, kind, resource, 1, proposed, now)
        return resource

    def _template(
        self, connection: Connection, context: TrustedExecutionContext, body: ProjectCreateInput,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        template = body.template
        assert template is not None
        self._authority(connection, context, context.organization_id, "application.create")
        self._authority(connection, context, template.project_id, "project.read")
        self._authority(connection, context, template.application_id, "application.read")
        project = self._row(connection, context, "project", template.project_id, lock=True)
        application = self._row(
            connection, context, "application", template.application_id, lock=True,
        )
        if application["project_id"] != template.project_id:
            raise CatalogFailure(422, "CATALOG_TEMPLATE_MISMATCH", "模板应用不属于指定项目")
        if (str(project["revision"]), str(application["revision"])) != (
            template.project_revision, template.application_revision,
        ):
            raise CatalogFailure(409, "CATALOG_TEMPLATE_CHANGED", "起始模板已经更新，请重新选择")
        if body.definition.purpose != context.purpose:
            raise CatalogFailure(403, "CATALOG_PURPOSE_DENIED", "当前授权用途与配置用途不一致")
        definition = ProjectDefinition.model_validate(project["definition"]).model_dump(mode="json")
        edits = body.definition.model_dump(mode="json", exclude_unset=True)
        fields = ("business_domain_ref", "business_domain_label", "development_team", "description")
        for field in fields:
            if field in body.definition.model_fields_set:
                definition[field] = edits[field]
        proposed = {
            "name": body.name, "owner_id": body.owner_id,
            "definition": {**definition, "scope_ref": str(body.definition.scope_ref)},
        }
        return proposed, {
            "name": body.name, "owner_id": body.owner_id,
            "definition": {**application["definition"], "channel_config_refs": []},
        }

    @staticmethod
    def _require_project_name(
        connection: Connection, context: TrustedExecutionContext, name: str,
        skip: UUID | None = None,
    ) -> None:
        key = f"catalog:project-name:{context.environment_id}:{context.organization_id}:{name}"
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": key},
        )
        occupied = connection.scalar(text("""
            SELECT EXISTS (
                SELECT 1 FROM catalog.project p JOIN catalog.project_revision r
                  ON r.environment_id=p.environment_id AND r.organization_id=p.organization_id
                 AND r.project_id=p.project_id AND r.revision=p.version
                WHERE p.environment_id=:environment_id AND p.organization_id=:organization_id
                  AND r.name=:name AND r.definition->>'purpose'=:purpose
                  AND (CAST(:skip AS uuid) IS NULL OR p.project_id<>:skip)
            )
        """), {**scope_values(context), "name": name, "purpose": context.purpose, "skip": skip})
        if occupied:
            raise CatalogFailure(409, "CATALOG_PROJECT_NAME_IN_USE", "当前用途存在同名项目")

    def patch(
        self, context: TrustedExecutionContext, object_id: UUID,
        body: ProjectPatchInput | ApplicationPatchInput, expected: int, key: str,
    ) -> DraftView:
        kind: DraftKind = "application" if isinstance(body, ApplicationPatchInput) else "project"
        if (context.resource_id, context.action) != (object_id, f"{kind}.update_draft"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能修改该草稿")
        changes = body.model_dump(mode="json", exclude_unset=True)
        if not changes or any(value is None for value in changes.values()):
            raise CatalogFailure(422, "INVALID_CATALOG_UPDATE", "草稿修改需要至少一项有效字段")
        with self.engine.begin() as connection:
            self._current(connection, context)
            values, original = self._command(connection, context, key, body, expected)
            if original is not None:
                return self._read(
                    connection, context, kind, original["resource_id"], original["revision"],
                )
            row = self._row(connection, context, kind, object_id, lock=True)
            if kind == "application":
                self._project(connection, context, row["project_id"])
            if row["revision"] != expected:
                raise CatalogFailure(409, "CATALOG_VERSION_CONFLICT", "当前草稿版本已经变化")
            proposed = {field: row[field] for field in ("name", "owner_id", "definition")}
            proposed.update(changes)
            if kind == "application" and "definition" in changes:
                self._changed_schema_refs(
                    connection, context, row["definition"], proposed["definition"],
                )
            if kind == "project" and proposed["name"] != row["name"]:
                self._require_project_name(connection, context, proposed["name"], object_id)
            revision = self._advance(
                connection, context, kind, object_id, row, proposed, values,
            )
            return self._read(connection, context, kind, object_id, revision)

    def submit_application(
        self, context: TrustedExecutionContext, application_id: UUID, body: CatalogSubmitInput,
        expected: int, key: str,
    ) -> DraftView:
        if (context.resource_id, context.action) != (application_id, "application.submit"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能提交该应用审核")
        with self.engine.begin() as connection:
            self._current(connection, context)
            values, original = self._command(connection, context, key, body, expected)
            if original is not None:
                return self._read(
                    connection, context, "application", original["resource_id"],
                    original["revision"],
                )
            row = self._row(connection, context, "application", application_id, lock=True)
            self._project(connection, context, row["project_id"])
            if row["revision"] != expected or str(row["revision"]) != body.revision:
                raise CatalogFailure(409, "CATALOG_VERSION_CONFLICT", "当前草稿版本已经变化")
            if row["submitted_at"] is not None:
                raise CatalogFailure(409, "CATALOG_SUBMISSION_EXISTS", "当前修订已经提交审核")
            dependencies = [item.model_dump(mode="json") for item in body.dependency_versions]
            pinned = row["definition"]["dependency_versions"]
            if sorted((item["resource_id"], item["version"]) for item in dependencies) != sorted(
                (item["resource_id"], item["version"]) for item in pinned
            ):
                raise CatalogFailure(
                    409, "CATALOG_DEPENDENCIES_CHANGED", "提交的依赖与当前修订不一致",
                )
            if body.evaluation_ref is not None:
                raise CatalogFailure(
                    409, "CATALOG_EVALUATION_UNAVAILABLE", "当前应用没有可核验的独立评估回执",
                )
            submitted = connection.execute(text("""
                INSERT INTO catalog.application_submission(environment_id,organization_id,
                    application_id,revision,submitted_by,reason,configuration_checksum,
                    dependency_versions)
                VALUES(:environment_id,:organization_id,:application_id,:revision,
                    :principal_id,:reason,:checksum,:dependencies)
                ON CONFLICT (environment_id,organization_id,application_id,revision) DO NOTHING
                RETURNING revision
            """).bindparams(bindparam("dependencies", type_=JSONB)), {
                **values, "application_id": application_id, "revision": expected,
                "reason": body.reason, "checksum": request_digest(row["definition"]),
                "dependencies": pinned,
            }).scalar_one_or_none()
            if submitted is None:
                raise CatalogFailure(409, "CATALOG_SUBMISSION_EXISTS", "当前修订已经提交审核")
            self._remember(connection, values, application_id, expected)
            return self._read(connection, context, "application", application_id, expected)

    def _advance(
        self, connection: Connection, context: TrustedExecutionContext, kind: DraftKind,
        object_id: UUID, current: RowMapping, proposed: dict[str, Any], values: dict[str, Any],
    ) -> int:
        if kind == "application":
            definition = proposed["definition"]
            previous = current["definition"]
            features = definition.get("chatflow_features")
            triggers: list[dict[str, Any]] = definition.get("workflow_triggers") or []
            if (
                previous.get("chatflow_features") != features
                or (previous.get("workflow_triggers") or []) != triggers
                or ((features is not None or triggers) and previous["kind"] != definition["kind"])
            ):
                definition["configuration_revision_id"] = str(uuid4())
        now: datetime = connection.execute(text("SELECT clock_timestamp()")).scalar_one()
        revision = int(current["revision"]) + 1
        self._record_revision(connection, context, kind, object_id, revision, proposed, now)
        connection.execute(text(f"""
            UPDATE catalog.{kind} SET version=:revision
            WHERE environment_id=:environment_id AND organization_id=:organization_id
              AND {kind}_id=:resource
        """), {**values, "revision": revision, "resource": object_id})
        self._remember(connection, values, object_id, revision)
        return revision

    def list_page(
        self, context: TrustedExecutionContext, kind: DraftKind, visible: VisibleResources,
        filters: dict[str, Any], cursor: str | None, limit: int,
        *, debug_counts: DebugCounts | None = None,
        debuggable: Callable[[Connection], list[UUID]] | None = None,
    ) -> tuple[list[DraftView], str | None, datetime]:
        if (context.resource_id, context.action) != (context.organization_id, f"{kind}.read"):
            raise CatalogFailure(403, "CATALOG_SCOPE_DENIED", "当前授权不能读取该目录")
        digest = request_digest({"catalog": kind, "purpose": context.purpose, "filters": filters})
        with self.engine.begin() as connection:
            self._current(connection, context)
            ids = visible(connection)
            debug_ids = sorted(set(ids["application"]).intersection(debuggable(connection))) if (
                kind == "project" and debug_counts is not None and debuggable is not None
            ) else []
            visible_digest = request_digest({
                **{key: sorted(map(str, values)) for key, values in ids.items()},
                **({"application_debug": list(map(str, debug_ids))} if debug_ids else {}),
            })
            position = self.cursors.decode_page(
                cursor, context, digest, visible_digest,
            ) if cursor is not None else None
            as_of = position.as_of if position is not None else connection.execute(
                text("SELECT statement_timestamp()"),
            ).scalar_one()
            counts: dict[str, str] = {}
            if debug_counts is not None and debug_ids and ids["project"]:
                app_projects = self._debug_applications(
                    connection, context, debug_ids, ids["project"], as_of,
                )
                counts = {str(key): str(count) for key, count in
                          debug_counts(context, app_projects, as_of).items()}
            rows = self._listed_rows(
                connection, context, kind, ids, filters, as_of,
                position.run_id if position is not None else None, limit + 1, counts,
            )
            if position is not None and not rows:
                raise CatalogFailure(409, "CATALOG_CURSOR_CHANGED", "原游标位置已超出当前目录")
        selected = rows[:limit]
        next_cursor = None
        if len(rows) > limit:
            last = selected[-1]
            next_cursor = self.cursors.page(
                context, digest, last["updated_at"], last[f"{kind}_id"], as_of, visible_digest,
            )
        return [self._view(kind, row) for row in selected], next_cursor, as_of

    def _debug_applications(
        self, connection: Connection, context: TrustedExecutionContext,
        applications: list[UUID], projects: list[UUID], as_of: datetime,
    ) -> dict[UUID, UUID]:
        pairs = dict(connection.execute(text("""
            SELECT a.application_id,a.project_id FROM catalog.application a
            JOIN LATERAL (
                SELECT definition FROM catalog.application_revision r
                WHERE (r.environment_id,r.organization_id,r.application_id)
                    =(a.environment_id,a.organization_id,a.application_id) AND r.recorded_at<=:as_of
                ORDER BY r.revision DESC LIMIT 1
            ) r ON r.definition->>'purpose'=:purpose
            WHERE a.environment_id=:environment_id AND a.organization_id=:organization_id
              AND a.application_id=ANY(:applications) AND a.project_id=ANY(:projects)
        """), {
            **scope_values(context), "applications": applications, "projects": projects,
            "as_of": as_of, "purpose": context.purpose,
        }).tuples().all())
        for project_id in sorted(set(pairs.values())):
            self._authority(connection, context, project_id, "project.read")
        for application_id in sorted(pairs):
            self._authority(connection, context, application_id, "application.read")
            self._authority(connection, context, application_id, "application.debug")
        return pairs

    @staticmethod
    def _listed_rows(
        connection: Connection, context: TrustedExecutionContext, kind: DraftKind,
        ids: dict[DraftKind, list[UUID]], filters: dict[str, Any], as_of: datetime,
        anchor: UUID | None, limit: int, debug_counts: dict[str, str],
    ) -> list[RowMapping]:
        application = kind == "application"
        if not ids[kind] or (not application and filters.get("status") not in {None, "Draft"}):
            return []
        values = {
            **scope_values(context), **filters, "ids": ids[kind], "project_ids": ids["project"],
            "application_ids": ids["application"], "as_of": as_of, "purpose": context.purpose,
            "anchor": anchor, "limit": limit, "debug_counts": debug_counts,
        }
        parent = _APPLICATION_FIELDS if application else ""
        submission = """
            LEFT JOIN catalog.application_submission s ON
                (s.environment_id,s.organization_id,s.application_id,s.revision)
                =(h.environment_id,h.organization_id,h.application_id,r.revision)
                AND s.submitted_at<=:as_of
            LEFT JOIN catalog.application_review v ON
                (v.environment_id,v.organization_id,v.application_id,v.revision)
                =(s.environment_id,s.organization_id,s.application_id,s.revision)
                AND v.reviewed_at<=:as_of
        """ if application else ""
        release_join = (
            _RELEASE_JOIN.format(condition="AND p.effective_at<=:as_of") if application else ""
        )
        release_filter = """
            AND (CAST(:status AS text) IS DISTINCT FROM 'Published' OR d.revision=live.revision)
        """ if application else ""
        names = _PROJECT_DISPLAY_NAMES if kind == "project" else ""
        debug_count = "(CAST(:debug_counts AS jsonb)->>h.project_id::text)"
        recorded_at = (
            "COALESCE(CASE WHEN live.revision=r.revision THEN live.effective_at END,"
            "v.reviewed_at,s.submitted_at,r.recorded_at)"
            if application else "r.recorded_at"
        )
        order = f"{recorded_at} DESC,h.{kind}_id DESC"
        if kind == "project" and filters.get("sort") == "NAME_ASC":
            order = "lower(r.name), h.project_id"
        elif kind == "project" and filters.get("sort") == "DEBUG_RUNS_DESC":
            order = f"{debug_count}::bigint DESC NULLS LAST,{order}"
        count_column = f",{debug_count} AS debug_run_count" if kind == "project" else ""
        restrictions = """
            AND h.project_id=ANY(:project_ids)
            AND (CAST(:project_id AS uuid) IS NULL OR h.project_id=CAST(:project_id AS uuid))
            AND (CAST(:kind AS text) IS NULL OR r.definition->>'kind'=:kind)
            AND (CAST(:status AS text) IS NULL OR :status=
                CASE WHEN live.revision=r.revision AND live.status='ACTIVE' THEN 'Published'
                    WHEN live.revision=r.revision AND live.status='DISABLED' THEN 'Disabled'
                    WHEN s.submitted_at IS NULL OR v.decision='REJECT'
                    THEN 'Draft' ELSE 'ReviewPending' END)
        """ if kind == "application" else """
            AND (CAST(:search AS text) IS NULL OR strpos(lower(r.name),lower(:search))>0)
            AND (CAST(:business_domain_ref AS text) IS NULL
                OR r.definition->>'business_domain_ref'=:business_domain_ref)
            AND (CAST(:owner_id AS uuid) IS NULL OR r.owner_id=CAST(:owner_id AS uuid))
            AND (CAST(:development_state AS text) IS NULL OR :development_state='DEVELOPING')
            AND CAST(:development_blocked AS boolean) IS NULL
            AND (CAST(:application_kind AS text) IS NULL OR EXISTS (
                SELECT 1 FROM catalog.application a JOIN LATERAL (
                    SELECT ar.definition FROM catalog.application_revision ar
                    WHERE ar.environment_id=a.environment_id
                      AND ar.organization_id=a.organization_id
                      AND ar.application_id=a.application_id AND ar.recorded_at<=:as_of
                    ORDER BY ar.revision DESC LIMIT 1
                ) ar ON true
                WHERE a.environment_id=h.environment_id AND a.organization_id=h.organization_id
                  AND a.project_id=h.project_id AND a.application_id=ANY(:application_ids)
                  AND ar.definition->>'purpose'=:purpose
                  AND ar.definition->>'kind'=:application_kind
            ))
        """
        parent_field = """,project_id,submitted_at,evaluation_manifest_id,
                       review_id,review_evaluation_id,review_decision,reviewed_at,
                       release_manifest_id,release_revision,release_version,release_status,effective_at
        """ if application else ""
        names_fields = (
            ",owner_display_name,creator_display_name,debug_run_count" if kind == "project" else ""
        )
        statement = text(f"""
            WITH matching AS (
                SELECT h.environment_id,h.organization_id,h.{kind}_id,h.created_at,h.created_by,
                       r.revision,r.name,r.owner_id,r.definition,
                       r.recorded_at AS updated_at {parent} {names} {count_column},
                       row_number() OVER (ORDER BY {order}) AS position
                FROM catalog.{kind} h {release_join} JOIN LATERAL (
                    SELECT revision,name,owner_id,definition,recorded_at
                    FROM catalog.{kind}_revision d
                    WHERE d.environment_id=h.environment_id AND d.organization_id=h.organization_id
                      AND d.{kind}_id=h.{kind}_id AND d.recorded_at<=:as_of
                      {release_filter}
                    ORDER BY d.revision DESC LIMIT 1
                ) r ON true
                {submission}
                WHERE h.environment_id=:environment_id AND h.organization_id=:organization_id
                  AND h.{kind}_id=ANY(:ids) AND r.definition->>'purpose'=:purpose
                {restrictions}
            )
            SELECT environment_id,organization_id,{kind}_id,created_at,created_by,
                   revision,name,owner_id,definition,updated_at {parent_field} {names_fields}
            FROM matching WHERE position > CASE WHEN CAST(:anchor AS uuid) IS NULL THEN 0
                ELSE (SELECT position FROM matching WHERE {kind}_id=:anchor) END
            ORDER BY position LIMIT :limit
        """)
        if kind == "project":
            statement = statement.bindparams(bindparam("debug_counts", type_=JSONB))
        return list(connection.execute(statement, values).mappings())
