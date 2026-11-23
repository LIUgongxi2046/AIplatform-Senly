from __future__ import annotations

import base64
import binascii
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import UTC, date, datetime, time
from typing import Any, cast
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.governance_models import (
    EvidenceRef,
    IntegrityState,
    Outcome,
)
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import CursorCodec
from senly.runtime.errors import CursorUnavailable
from senly.runtime.service import request_digest

from .errors import KnowledgeFailure
from .media import DecodedImport, decode_import, extraction_lines
from .models import (
    ChunkPage,
    ChunkView,
    CompilationPage,
    CompilationView,
    CompileInput,
    ConflictPage,
    ConflictResolveInput,
    ConflictStatus,
    ConflictView,
    ConsumerReceiptView,
    CreateDocumentInput,
    CreateImportInput,
    DocumentPage,
    DocumentStatus,
    DocumentSummary,
    DocumentView,
    ExtractionField,
    FavoriteInput,
    ImportPage,
    ImportView,
    IndexInput,
    IndexState,
    IndexView,
    KnowledgeScope,
    ParseState,
    ParseTaskPage,
    ParseTaskView,
    PermissionInput,
    PermissionView,
    PipelineConfig,
    PipelineFormat,
    PipelineInput,
    PipelineView,
    PromoteImportInput,
    ReferenceEntry,
    ReferencePage,
    RemovalResult,
    RemoveInput,
    RestoreInput,
    ReviewExtractionInput,
    ReviewInput,
    ReviewState,
    StageView,
    StartParseInput,
    SubmissionEventView,
    SubmissionPage,
    SubmissionStatus,
    SubmissionView,
    SubmitInput,
    TaskStatus,
    UpdateDocumentInput,
    VersionEntry,
    VersionPage,
    WithdrawInput,
)

type Authorize = Callable[[], TrustedExecutionContext]
type Permissions = Callable[[], frozenset[str]]

MAX_LIMIT = 100
ALLOWED_PARSERS = {
    "Markdown 标题与文本段",
    "纯文本文本段",
    "外部结构化解析",
    "外部 OCR",
}
SENSITIVE_READ = "knowledge.sensitive.read"
CHUNKER_VERSION = "knowledge-chunker-v1"


def _digest(value: Any) -> str:
    return request_digest(value)


def _utc(value: date) -> datetime:
    return datetime.combine(value, time.min, tzinfo=UTC)


def _no_permissions() -> frozenset[str]:
    return frozenset()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _tags(values: Iterable[str]) -> list[str]:
    ordered = list(dict.fromkeys(values))
    if len(ordered) != len(list(values)):
        raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "标签不能重复")
    return ordered


class KnowledgeService:
    def __init__(
        self,
        engine: Engine,
        authorize: Authorize,
        audit: AuditStore,
        permissions: Permissions | None = None,
    ) -> None:
        self.engine = engine
        self.authorize = authorize
        self.audit = audit
        self.permissions = permissions or _no_permissions

    # ------------------------------------------------------------------ 事务与范围

    def _set_scope(self, connection: Connection, context: TrustedExecutionContext) -> None:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {
                "environment": str(context.environment_id),
                "organization": str(context.organization_id),
            },
        )

    def _current(self, action: str) -> TrustedExecutionContext:
        context = self.authorize()
        if context.action != action:
            raise KnowledgeFailure(403, "KNOWLEDGE_DENIED", "当前主体没有所需知识权限")
        return context

    def _capabilities(self) -> frozenset[str]:
        return self.permissions()

    def _require_review(self) -> TrustedExecutionContext:
        context = self._current("knowledge.review")
        if "knowledge.review" not in self._capabilities():
            raise KnowledgeFailure(403, "KNOWLEDGE_DENIED", "当前主体没有知识审核权限")
        return context

    def _require_publish(self) -> TrustedExecutionContext:
        context = self._current("knowledge.publish")
        if "knowledge.publish" not in self._capabilities():
            raise KnowledgeFailure(403, "KNOWLEDGE_DENIED", "当前主体没有知识发布权限")
        return context

    def _idempotent(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
    ) -> dict[str, Any] | None:
        if not 1 <= len(key) <= 128:
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "幂等键长度无效")
        row = (
            connection.execute(
                text(
                    "SELECT request_digest,result FROM knowledge.command WHERE "
                    "environment_id=:environment AND organization_id=:organization "
                    "AND principal_id=:principal AND operation=:operation "
                    "AND idempotency_key=:key"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "principal": context.executor_id,
                    "operation": operation,
                    "key": key,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            return None
        if row["request_digest"] != digest:
            raise KnowledgeFailure(409, "KNOWLEDGE_IDEMPOTENCY_CONFLICT", "幂等键对应不同输入")
        value = row["result"]
        if not isinstance(value, dict):
            raise KnowledgeFailure(500, "KNOWLEDGE_RESULT_INVALID", "原命令结果格式无效")
        return cast(dict[str, Any], value)

    def _remember(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        digest: str,
        result: Mapping[str, Any],
    ) -> None:
        connection.execute(
            text(
                "INSERT INTO knowledge.command(environment_id,organization_id,principal_id,"
                "operation,idempotency_key,request_digest,result,created_at) VALUES "
                "(:environment,:organization,:principal,:operation,:key,:digest,"
                "CAST(:result AS jsonb),:created)"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "principal": context.executor_id,
                "operation": operation,
                "key": key,
                "digest": digest,
                "result": _json(dict(result)),
                "created": datetime.now(UTC),
            },
        )

    def _audit(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        resource_id: UUID,
        kind: str,
        version: int,
        operation: str,
        evidence: Sequence[str],
        outcome: Outcome = Outcome.Succeeded,
    ) -> None:
        if version < 1:
            raise ValueError("知识审计版本必须为正整数")
        now = datetime.now(UTC)
        roots = dict.fromkeys(
            [f"urn:senly:knowledge:{kind}:{resource_id}:v{version}", *evidence]
        )
        event_id = uuid4()
        policy = (
            connection.execute(
                text(
                    "SELECT retention_policy_id FROM knowledge.document WHERE "
                    "environment_id=:environment AND organization_id=:organization "
                    "AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": resource_id,
                },
            ).scalar_one_or_none()
            if kind == "document"
            else None
        )
        if policy is None:
            policy = uuid5(NAMESPACE_URL, f"knowledge-retention:{context.organization_id}")
        self.audit.append(
            connection,
            context,
            AuditEventDraft(
                event_id=event_id,
                resource_id=resource_id,
                event_type=operation,
                run_id=None,
                step_id=None,
                trace_id=None,
                span_id=None,
                parent_span_id=None,
                occurred_at=now,
                object_ref=f"urn:senly:knowledge:{kind}:{resource_id}",
                object_version=str(version),
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    # ------------------------------------------------------------------ 文档读取

    _DOCUMENT_COLUMNS = (
        "d.environment_id,d.organization_id,d.doc_id,d.scope,d.owner_id,d.owner_name,"
        "d.title,d.category,d.department_id,d.department_label,d.classification,d.folder,"
        "d.tags,d.status,d.review_state,d.parse_state,d.index_state,"
        "d.current_revision AS doc_version,d.published_revision,d.source_name,d.source_version,"
        "d.source_locator,d.source_import_id,d.valid_from,d.valid_until,d.search_enabled,"
        "d.download_enabled,d.allowed_roles,d.license_text AS license,"
        "d.acl_policy_ref,d.license_ref,d.retention_policy_id,d.source_id,d.submission_id,"
        "d.published_at,d.created_at,d.updated_at,d.deleted_at,r.body"
    )

    def _document_row(
        self, connection: Connection, context: TrustedExecutionContext, doc_id: UUID
    ) -> Mapping[Any, Any]:
        row = (
            connection.execute(
                text(
                    f"SELECT {self._DOCUMENT_COLUMNS} FROM knowledge.document d "
                    "JOIN knowledge.document_revision r ON "
                    "r.environment_id=d.environment_id AND r.organization_id=d.organization_id "
                    "AND r.doc_id=d.doc_id AND r.revision=d.current_revision "
                    "WHERE d.environment_id=:environment AND d.organization_id=:organization "
                    "AND d.doc_id=:doc FOR UPDATE OF d"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KnowledgeFailure(
                404, "KNOWLEDGE_DOCUMENT_UNAVAILABLE", "当前范围没有这份知识资料"
            )
        return row

    def _view(self, row: Mapping[Any, Any], context: TrustedExecutionContext) -> DocumentView:
        capabilities = self._capabilities()
        scope = KnowledgeScope(row["scope"])
        owner = row["owner_id"] == context.executor_id
        can_edit = (scope is KnowledgeScope.PERSONAL and owner) or "knowledge.write" in capabilities
        can_review = "knowledge.review" in capabilities and row["owner_id"] != context.executor_id
        can_publish = "knowledge.publish" in capabilities
        row_keys = set(row.keys())
        valid_from = row["valid_from"] if "valid_from" in row_keys else None
        valid_until = row["valid_until"] if "valid_until" in row_keys else None
        return DocumentView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            doc_id=row["doc_id"],
            scope=scope,
            owner_id=row["owner_id"],
            owner_name=row["owner_name"],
            title=row["title"],
            category=row["category"],
            department_id=row["department_id"],
            department_label=row["department_label"],
            classification=row["classification"],
            folder=row["folder"],
            tags=list(row["tags"]),
            status=DocumentStatus(row["status"]),
            review_state=ReviewState(row["review_state"]),
            parse_state=ParseState(row["parse_state"]),
            index_state=IndexState(row["index_state"]),
            doc_version=str(row["doc_version"]),
            published_version=(
                None if row["published_revision"] is None else str(row["published_revision"])
            ),
            source_name=row["source_name"],
            source_version=row["source_version"],
            source_locator=row["source_locator"],
            source_import_id=row["source_import_id"],
            valid_from=valid_from,
            valid_until=valid_until,
            search_enabled=row["search_enabled"],
            download_enabled=row["download_enabled"],
            allowed_roles=row["allowed_roles"],
            license=row["license"],
            submission_id=row["submission_id"],
            body="" if row["status"] == DocumentStatus.Deleted.value else row["body"],
            published_at=row["published_at"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            can_edit=can_edit,
            can_review=can_review,
            can_publish=can_publish,
        )

    def _accessible(self, row: Mapping[Any, Any], context: TrustedExecutionContext) -> bool:
        if row["scope"] == KnowledgeScope.PERSONAL.value:
            return row["owner_id"] == context.executor_id
        capabilities = self._capabilities()
        if "knowledge.review" in capabilities or "knowledge.publish" in capabilities:
            return True
        if row["status"] != DocumentStatus.Published.value:
            return False
        if (
            row["classification"] in {"sensitive", "confidential"}
            and SENSITIVE_READ not in capabilities
        ):
            return False
        now = datetime.now(UTC)
        if row["valid_from"] is not None and row["valid_from"] > now:
            return False
        if row["valid_until"] is not None and row["valid_until"] <= now:
            return False
        return True

    def require_catalog_dependency(
        self, connection: Connection, context: TrustedExecutionContext, doc_id: UUID, version: str,
    ) -> None:
        if (context.resource_id, context.action) != (context.organization_id, "knowledge.read"):
            raise KnowledgeFailure(403, "KNOWLEDGE_DENIED", "当前主体没有知识读取权限")
        row = connection.execute(text("""
            SELECT d.scope,d.owner_id,d.status,d.classification,d.valid_from,d.valid_until
            FROM knowledge.document d JOIN knowledge.document_revision r
              ON r.environment_id=d.environment_id AND r.organization_id=d.organization_id
              AND r.doc_id=d.doc_id
            WHERE d.environment_id=:environment AND d.organization_id=:organization
              AND d.doc_id=:doc AND r.revision::text=:revision
              AND d.scope='ENTERPRISE' AND d.status NOT IN ('Revoked','Deleted','Rejected','Failed')
              AND (r.revision=d.published_revision OR
                   (d.published_revision IS NULL AND r.revision=d.current_revision))
        """), {
            "environment": context.environment_id, "organization": context.organization_id,
            "doc": doc_id, "revision": version,
        }).mappings().one_or_none()
        if row is None:
            raise KnowledgeFailure(422, "KNOWLEDGE_VERSION_UNAVAILABLE", "企业知识版本不可用")
        now = datetime.now(UTC)
        if (
            not self._accessible(row, context)
            or (row["valid_from"] is not None and row["valid_from"] > now)
            or (row["valid_until"] is not None and row["valid_until"] <= now)
        ):
            raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")

    def get_document(self, doc_id: UUID) -> DocumentView:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            return self._view(row, context)

    def list_documents(
        self,
        *,
        scope: KnowledgeScope | None,
        status: str | None,
        category: str | None,
        query: str | None,
        mine: bool,
        favorites: bool,
        contributed: bool,
        cursor: str | None,
        limit: int,
    ) -> DocumentPage:
        context = self._current("knowledge.read")
        if not 1 <= limit <= MAX_LIMIT:
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "分页条数超出允许范围")
        filters = {
            "scope": None if scope is None else scope.value,
            "status": status,
            "category": category,
            "query": query,
            "mine": mine,
            "favorites": favorites,
            "contributed": contributed,
        }
        digest = _digest({"filters": filters, "principal": str(context.executor_id)})
        offset = self._decode_cursor(cursor, digest)
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            conditions = [
                "d.environment_id=:environment",
                "d.organization_id=:organization",
                "d.deleted_at IS NULL",
            ]
            parameters: dict[str, Any] = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "principal": context.executor_id,
            }
            if scope is not None:
                conditions.append("d.scope=:scope")
                parameters["scope"] = scope.value
            if status is not None:
                conditions.append("d.status=:status")
                parameters["status"] = status
            if category:
                conditions.append("d.category=:category")
                parameters["category"] = category
            if query:
                conditions.append(
                    "(d.title ILIKE :query OR d.category ILIKE :query OR d.folder ILIKE :query "
                    "OR d.owner_name ILIKE :query OR d.source_name ILIKE :query "
                    "OR r.body ILIKE :query)"
                )
                parameters["query"] = f"%{query}%"
            if mine:
                conditions.append("d.owner_id=:principal")
            if favorites:
                conditions.append(
                    "EXISTS(SELECT 1 FROM knowledge.favorite f WHERE "
                    "f.environment_id=d.environment_id AND f.organization_id=d.organization_id "
                    "AND f.principal_id=:principal AND f.doc_id=d.doc_id)"
                )
            if contributed:
                conditions.append("d.owner_id=:principal")
                conditions.append("d.scope='ENTERPRISE'")
            if scope is None:
                conditions.append(
                    "(d.scope='ENTERPRISE' OR (d.scope='PERSONAL' AND d.owner_id=:principal))"
                )
            if "knowledge.review" not in self._capabilities() and (
                "knowledge.publish" not in self._capabilities()
            ):
                conditions.append(
                    "(d.scope='PERSONAL' OR (d.status='Published' "
                    "AND (d.valid_from IS NULL OR d.valid_from<=now()) "
                    "AND (d.valid_until IS NULL OR d.valid_until>now())"
                    "))"
                )
            where = " AND ".join(conditions)
            rows = (
                connection.execute(
                    text(
                        f"SELECT {self._DOCUMENT_COLUMNS} FROM knowledge.document d "
                        "JOIN knowledge.document_revision r ON "
                        "r.environment_id=d.environment_id "
                        "AND r.organization_id=d.organization_id AND r.doc_id=d.doc_id "
                        "AND r.revision=d.current_revision "
                        f"WHERE {where} ORDER BY d.updated_at DESC,d.doc_id ASC "
                        "LIMIT :limit OFFSET :offset"
                    ),
                    {**parameters, "limit": limit + 1, "offset": offset},
                )
                .mappings()
                .all()
            )
            summary_scope = "" if scope is None else " AND d.scope=:scope "
            summary_rows = (
                connection.execute(
                    text(
                        "SELECT d.status,count(*) AS total FROM knowledge.document d "
                        "WHERE d.environment_id=:environment AND d.organization_id=:organization "
                        "AND d.deleted_at IS NULL AND "
                        "(d.scope='ENTERPRISE' OR (d.scope='PERSONAL' AND d.owner_id=:principal))"
                        f"{summary_scope} GROUP BY d.status"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
        counts = {str(row["status"]): int(row["total"]) for row in summary_rows}
        items = [self._view(row, context) for row in rows[:limit]]
        next_cursor = None
        if len(rows) > limit:
            next_cursor = self._encode_cursor(offset + limit, digest)
        return DocumentPage(
            items=items,
            next_cursor=next_cursor,
            as_of=datetime.now(UTC),
            summary=DocumentSummary(
                total=sum(counts.values()),
                draft=counts.get(DocumentStatus.Draft.value, 0),
                pending=counts.get(DocumentStatus.Submitted.value, 0),
                returned=counts.get(DocumentStatus.Rejected.value, 0),
                published=counts.get(DocumentStatus.Published.value, 0),
                revoked=counts.get(DocumentStatus.Revoked.value, 0),
            ),
        )

    def _decode_cursor(self, cursor: str | None, digest: str) -> int:
        if cursor is None:
            return 0
        try:
            decoded = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("ascii")
            stored, offset = decoded.split(":", 1)
            value = int(offset)
        except (ValueError, UnicodeDecodeError, binascii.Error):
            raise KnowledgeFailure(410, "KNOWLEDGE_CURSOR_EXPIRED", "分页游标无效") from None
        if stored != digest[:24] or value < 0:
            raise KnowledgeFailure(410, "KNOWLEDGE_CURSOR_EXPIRED", "分页游标与当前筛选不一致")
        return value

    def _encode_cursor(self, offset: int, digest: str) -> str:
        return base64.urlsafe_b64encode(f"{digest[:24]}:{offset}".encode()).decode()

    # ------------------------------------------------------------------ 创建与编辑

    def create_document(
        self, body: CreateDocumentInput, key: str
    ) -> DocumentView:
        context = self._current("knowledge.write")
        digest = _digest(body.model_dump(mode="json"))
        tags = _tags(body.tags)
        if body.valid_from is not None and body.valid_until is not None:
            if body.valid_until <= body.valid_from:
                raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "有效期结束必须晚于开始")
        now = datetime.now(UTC)
        doc_id = uuid4()
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.create", key, digest)
            if prior is not None:
                return self._view(
                    self._document_row(connection, context, UUID(str(prior["doc_id"]))),
                    context,
                )
            owner_name = body.owner_name or "当前员工"
            source_id = uuid5(
                NAMESPACE_URL,
                f"knowledge-source:{context.organization_id}:{body.source_name}",
            )
            license_ref = uuid5(NAMESPACE_URL, f"knowledge-license:{context.organization_id}")
            retention = uuid5(NAMESPACE_URL, f"knowledge-retention:{context.organization_id}")
            acl = uuid5(NAMESPACE_URL, f"knowledge-acl:{context.organization_id}:{doc_id}")
            connection.execute(
                text(
                    "INSERT INTO knowledge.document(environment_id,organization_id,doc_id,scope,"
                    "scope_ref,owner_id,owner_name,title,category,department_id,department_label,"
                    "classification,folder,tags,status,review_state,parse_state,index_state,"
                    "current_revision,published_revision,source_name,source_version,source_locator,"
                    "source_import_id,valid_from,valid_until,search_enabled,download_enabled,"
                    "allowed_roles,license_text,acl_policy_ref,"
                    "license_ref,retention_policy_id,source_id,created_by,created_at,updated_at) "
                    "VALUES(:environment,:organization,:doc,:scope,:scope_ref,:owner,:owner_name,"
                    ":title,:category,NULL,:department,:classification,:folder,"
                    "CAST(:tags AS jsonb),'Draft','Draft','Ready','NotStarted',1,NULL,:source_name,"
                    ":source_version,:source_locator,NULL,:valid_from,:valid_until,:search,:download,"
                    ":allowed_roles,'企业内部使用',:acl,"
                    ":license,:retention,:source,:owner,:created,:created)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "scope": body.scope.value,
                    "scope_ref": context.organization_id,
                    "owner": context.executor_id,
                    "owner_name": owner_name,
                    "title": body.title,
                    "category": body.category,
                    "department": body.department_label,
                    "classification": body.classification,
                    "folder": body.folder,
                    "tags": _json(tags),
                    "source_name": body.source_name,
                    "source_version": body.source_version,
                    "source_locator": body.source_locator,
                    "valid_from": body.valid_from,
                    "valid_until": body.valid_until,
                    "search": body.search_enabled,
                    "download": body.download_enabled,
                    "allowed_roles": body.allowed_roles,
                    "acl": acl,
                    "license": license_ref,
                    "retention": retention,
                    "source": source_id,
                    "created": now,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO knowledge.document_revision(environment_id,organization_id,"
                    "doc_id,revision,title,category,department_id,department_label,classification,"
                    "folder,tags,body,source_name,source_version,source_locator,created_by,"
                    "created_at,reason) VALUES(:environment,:organization,:doc,1,:title,:category,"
                    "NULL,:department,:classification,:folder,CAST(:tags AS jsonb),:body,"
                    ":source_name,:source_version,:source_locator,:owner,:created,'创建知识资料')"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "title": body.title,
                    "category": body.category,
                    "department": body.department_label,
                    "classification": body.classification,
                    "folder": body.folder,
                    "tags": _json(tags),
                    "body": body.body,
                    "source_name": body.source_name,
                    "source_version": body.source_version,
                    "source_locator": body.source_locator,
                    "owner": context.executor_id,
                    "created": now,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=doc_id,
                kind="document",
                version=1,
                operation="knowledge.document.created",
                evidence=[f"knowledge-scope:{body.scope.value}"],
                outcome=Outcome.Accepted,
            )
            result = {"doc_id": str(doc_id)}
            self._remember(connection, context, "knowledge.create", key, digest, result)
            row = self._document_row(connection, context, doc_id)
            return self._view(row, context)

    def update_document(
        self, doc_id: UUID, body: UpdateDocumentInput, key: str
    ) -> DocumentView:
        context = self._current("knowledge.write")
        tags = _tags(body.tags)
        digest = _digest({"doc": str(doc_id), **body.model_dump(mode="json")})
        conflict_id: UUID | None = None
        result: DocumentView | None = None
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.update", key, digest)
            if prior is not None:
                return self._view(self._document_row(connection, context, doc_id), context)
            row = self._document_row(connection, context, doc_id)
            self._require_edit(row, context)
            if row["status"] == DocumentStatus.Deleted.value:
                raise KnowledgeFailure(410, "KNOWLEDGE_DELETED", "已删除资料不能继续编辑")
            current = int(row["doc_version"])
            if str(current) != body.doc_version:
                conflict_id = uuid4()
                connection.execute(
                    text(
                        "INSERT INTO knowledge.version_conflict(environment_id,organization_id,"
                        "conflict_id,doc_id,base_version,incoming_version,published_version,"
                        "status,created_at) VALUES(:environment,:organization,:conflict,:doc,"
                        ":base,:incoming,:published,'Open',:now)"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "conflict": conflict_id,
                        "doc": doc_id,
                        "base": body.doc_version,
                        "incoming": body.doc_version,
                        "published": str(current),
                        "now": datetime.now(UTC),
                    },
                )
                return_value = None
            else:
                return_value = self._apply_update(
                    connection, context, doc_id, row, body, tags, key, digest
                )
            result = return_value
        if conflict_id is not None:
            raise KnowledgeFailure(
                409,
                "KNOWLEDGE_VERSION_CONFLICT",
                f"资料已有新的当前版本，冲突记录 {conflict_id}",
            )
        if result is None:
            raise KnowledgeFailure(500, "KNOWLEDGE_STATE_INVALID", "资料更新结果缺失")
        return result

    def _apply_update(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        doc_id: UUID,
        row: Mapping[Any, Any],
        body: UpdateDocumentInput,
        tags: list[str],
        key: str,
        digest: str,
    ) -> DocumentView:
        current = int(row["doc_version"])
        revision = current + 1
        now = datetime.now(UTC)
        connection.execute(
            text(
                "INSERT INTO knowledge.document_revision(environment_id,organization_id,"
                "doc_id,revision,title,category,department_id,department_label,classification,"
                "folder,tags,body,source_name,source_version,source_locator,created_by,"
                "created_at,reason) VALUES(:environment,:organization,:doc,:revision,:title,"
                ":category,:department_id,:department,:classification,:folder,"
                "CAST(:tags AS jsonb),:body,:source_name,:source_version,:source_locator,"
                ":principal,:created,:reason)"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "doc": doc_id,
                "revision": revision,
                "title": body.title,
                "category": body.category,
                "department_id": row["department_id"],
                "department": row["department_label"],
                "classification": row["classification"],
                "folder": body.folder,
                "tags": _json(tags),
                "body": body.body,
                "source_name": body.source_name,
                "source_version": body.source_version,
                "source_locator": body.source_locator,
                "principal": context.executor_id,
                "created": now,
                "reason": body.reason,
            },
        )
        connection.execute(
            text(
                "UPDATE knowledge.document SET title=:title,category=:category,folder=:folder,"
                "tags=CAST(:tags AS jsonb),source_name=:source_name,"
                "source_version=:source_version,source_locator=:source_locator,"
                "current_revision=:revision,status='Draft',review_state='Draft',"
                "index_state='NotStarted',updated_at=:updated WHERE "
                "environment_id=:environment AND organization_id=:organization AND doc_id=:doc"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "doc": doc_id,
                "revision": revision,
                "title": body.title,
                "category": body.category,
                "folder": body.folder,
                "tags": _json(tags),
                "source_name": body.source_name,
                "source_version": body.source_version,
                "source_locator": body.source_locator,
                "updated": now,
            },
        )
        self._audit(
            connection,
            context,
            resource_id=doc_id,
            kind="document",
            version=revision,
            operation="knowledge.document.updated",
            evidence=[f"knowledge-reason:{body.reason}"],
        )
        self._remember(
            connection, context, "knowledge.update", key, digest, {"doc_id": str(doc_id)}
        )
        return self._view(self._document_row(connection, context, doc_id), context)

    def _require_edit(self, row: Mapping[Any, Any], context: TrustedExecutionContext) -> None:
        if row["scope"] == KnowledgeScope.PERSONAL.value:
            if row["owner_id"] != context.executor_id:
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "个人知识仅本人可以编辑")
            return
        if "knowledge.write" not in self._capabilities():
            raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "企业知识需要内容维护权限")

    # ------------------------------------------------------------------ 提交与审核

    def submit_document(self, doc_id: UUID, body: SubmitInput, key: str) -> SubmissionView:
        context = self._current("knowledge.write")
        digest = _digest({"doc": str(doc_id), **body.model_dump(mode="json")})
        if body.effective_until < body.effective_from:
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "生效结束日期不能早于开始日期")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.submit", key, digest)
            if prior is not None:
                return self._submission_view(
                    connection, context, UUID(str(prior["submission_id"]))
                )
            row = self._document_row(connection, context, doc_id)
            self._require_edit(row, context)
            if str(row["doc_version"]) != body.doc_version:
                raise KnowledgeFailure(
                    409, "KNOWLEDGE_VERSION_CONFLICT", "提交版本与当前版本不一致"
                )
            pending = connection.scalar(
                text(
                    "SELECT count(*) FROM knowledge.submission WHERE environment_id=:environment "
                    "AND organization_id=:organization AND doc_id=:doc AND status='pending'"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                },
            )
            if pending:
                raise KnowledgeFailure(
                    409, "KNOWLEDGE_SUBMISSION_PENDING", "这份资料已有待审核版本"
                )
            snapshot = connection.scalar(
                text(
                    "SELECT COALESCE(max(snapshot_version),0)+1 FROM knowledge.submission "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                },
            )
            if not isinstance(snapshot, int):
                raise KnowledgeFailure(500, "KNOWLEDGE_STATE_INVALID", "提交快照版本读取失败")
            submission_id = uuid4()
            now = datetime.now(UTC)
            connection.execute(
                text(
                    "INSERT INTO knowledge.submission(environment_id,organization_id,"
                    "submission_id,doc_id,doc_revision,snapshot_version,title,category,body,tags,"
                    "source_name,source_version,source_locator,audience,effective_from,"
                    "effective_until,purpose,status,submitted_by,submitted_by_name,department_label,"
                    "submitted_at,created_at) VALUES(:environment,:organization,:submission,:doc,"
                    ":revision,:snapshot,:title,:category,:body,CAST(:tags AS jsonb),:source_name,"
                    ":source_version,:source_locator,:audience,:effective_from,:effective_until,"
                    ":purpose,'pending',:principal,:owner,:department,:now,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "submission": submission_id,
                    "doc": doc_id,
                    "revision": row["doc_version"],
                    "snapshot": snapshot,
                    "title": row["title"],
                    "category": row["category"],
                    "body": row["body"],
                    "tags": _json(list(row["tags"])),
                    "source_name": row["source_name"],
                    "source_version": row["source_version"],
                    "source_locator": row["source_locator"],
                    "audience": body.audience,
                    "effective_from": body.effective_from,
                    "effective_until": body.effective_until,
                    "purpose": body.purpose,
                    "principal": context.executor_id,
                    "owner": row["owner_name"],
                    "department": row["department_label"],
                    "now": now,
                },
            )
            connection.execute(
                text(
                    "UPDATE knowledge.document SET status='Submitted',review_state='PendingReview',"
                    "submission_id=:submission,updated_at=:now WHERE environment_id=:environment "
                    "AND organization_id=:organization AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "submission": submission_id,
                    "now": now,
                },
            )
            self._event(
                connection, context, submission_id, 0, "提交知识",
                f"固定个人修订 r{row['doc_version']}，提交后正文保持不变",
            )
            self._audit(
                connection,
                context,
                resource_id=doc_id,
                kind="document",
                version=int(row["doc_version"]),
                operation="knowledge.document.submitted",
                evidence=[f"knowledge-submission:{submission_id}"],
                outcome=Outcome.Accepted,
            )
            self._remember(
                connection, context, "knowledge.submit", key, digest,
                {"submission_id": str(submission_id)},
            )
            return self._submission_view(connection, context, submission_id)

    def _event(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        submission_id: UUID,
        ordinal: int,
        action: str,
        detail: str,
    ) -> None:
        connection.execute(
            text(
                "INSERT INTO knowledge.submission_event(environment_id,organization_id,"
                "submission_id,ordinal,action,detail,actor_id,actor_name,occurred_at) VALUES "
                "(:environment,:organization,:submission,:ordinal,:action,:detail,:principal,"
                ":name,:now)"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "submission": submission_id,
                "ordinal": ordinal,
                "action": action,
                "detail": detail,
                "principal": context.executor_id,
                "name": "当前员工",
                "now": datetime.now(UTC),
            },
        )

    _SUBMISSION_COLUMNS = (
        "s.environment_id,s.organization_id,s.submission_id,s.doc_id,"
        "s.doc_revision AS doc_version,s.snapshot_version,s.title,s.category,s.body,s.tags,"
        "s.source_name,s.source_version,s.source_locator,s.audience,s.effective_from,"
        "s.effective_until,s.purpose,s.status,s.submitted_by,s.submitted_by_name,"
        "s.department_label,s.submitted_at,s.reviewer_id,s.review_decision,s.review_reason,"
        "s.reviewed_at,s.published_doc_id,s.published_revision AS published_version"
    )

    def _submission_row(
        self, connection: Connection, context: TrustedExecutionContext, submission_id: UUID
    ) -> Mapping[Any, Any]:
        row = (
            connection.execute(
                text(
                    f"SELECT {self._SUBMISSION_COLUMNS} FROM knowledge.submission s "
                    "WHERE s.environment_id=:environment AND s.organization_id=:organization "
                    "AND s.submission_id=:submission FOR UPDATE OF s"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "submission": submission_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KnowledgeFailure(
                404, "KNOWLEDGE_SUBMISSION_UNAVAILABLE", "当前范围没有这条上报记录"
            )
        return row

    def _submission_view(
        self, connection: Connection, context: TrustedExecutionContext, submission_id: UUID
    ) -> SubmissionView:
        row = self._submission_row(connection, context, submission_id)
        events = (
            connection.execute(
                text(
                    "SELECT action,detail,actor_id,actor_name,occurred_at FROM "
                    "knowledge.submission_event WHERE environment_id=:environment AND "
                    "organization_id=:organization AND submission_id=:submission "
                    "ORDER BY ordinal"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "submission": submission_id,
                },
            )
            .mappings()
            .all()
        )
        return SubmissionView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            submission_id=row["submission_id"],
            doc_id=row["doc_id"],
            doc_version=str(row["doc_version"]),
            snapshot_version=str(row["snapshot_version"]),
            title=row["title"],
            category=row["category"],
            body=row["body"],
            tags=list(row["tags"]),
            source_name=row["source_name"],
            source_version=row["source_version"],
            source_locator=row["source_locator"],
            audience=row["audience"],
            effective_from=row["effective_from"],
            effective_until=row["effective_until"],
            purpose=row["purpose"],
            status=SubmissionStatus(row["status"]),
            submitted_by=row["submitted_by"],
            submitted_by_name=row["submitted_by_name"],
            department_label=row["department_label"],
            submitted_at=row["submitted_at"],
            reviewer_id=row["reviewer_id"],
            review_decision=row["review_decision"],
            review_reason=row["review_reason"],
            reviewed_at=row["reviewed_at"],
            published_doc_id=row["published_doc_id"],
            published_version=(
                None if row["published_version"] is None else str(row["published_version"])
            ),
            events=[
                SubmissionEventView(
                    action=event["action"],
                    detail=event["detail"],
                    actor_id=event["actor_id"],
                    actor_name=event["actor_name"],
                    occurred_at=event["occurred_at"],
                )
                for event in events
            ],
        )

    def get_submission(self, submission_id: UUID, review: bool = False) -> SubmissionView:
        context = self._current("knowledge.review") if review else self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._submission_row(connection, context, submission_id)
            self._require_submission_access(row, context, review)
            return self._submission_view(connection, context, submission_id)

    def _require_submission_access(
        self,
        row: Mapping[Any, Any],
        context: TrustedExecutionContext,
        review: bool,
    ) -> None:
        if review:
            if "knowledge.review" not in self._capabilities():
                raise KnowledgeFailure(403, "KNOWLEDGE_DENIED", "当前主体没有知识审核权限")
            return
        if row["submitted_by"] != context.executor_id:
            raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "上报记录仅提交人可查看")

    def list_submissions(
        self,
        *,
        review: bool,
        status: str | None,
        category: str | None,
        query: str | None,
        limit: int,
        cursor: str | None,
        cursors: CursorCodec,
    ) -> SubmissionPage:
        context = self._current("knowledge.review") if review else self._current("knowledge.read")
        if review and "knowledge.review" not in self._capabilities():
            raise KnowledgeFailure(403, "KNOWLEDGE_DENIED", "当前主体没有知识审核权限")
        digest = request_digest(
            {
                "resource": "knowledge.review-queue" if review else "knowledge.submissions",
                "purpose": context.purpose,
                "status": status,
                "category": category,
                "query": query,
                "limit": limit,
            }
        )
        try:
            position = cursors.decode_page(cursor, context, digest) if cursor else None
        except CursorUnavailable as error:
            raise KnowledgeFailure(410, "KNOWLEDGE_CURSOR_EXPIRED", str(error)) from error
        except PermissionError as error:
            raise KnowledgeFailure(403, "KNOWLEDGE_CURSOR_DENIED", str(error)) from error
        scope = [
            "s.environment_id=:environment",
            "s.organization_id=:organization",
            "s.submitted_at<=:as_of",
        ]
        parameters: dict[str, Any] = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "principal": context.executor_id,
        }
        if not review:
            scope.append("s.submitted_by=:principal")
        conditions = scope.copy()
        if status:
            conditions.append("s.status=:status")
            parameters["status"] = status
        if category:
            conditions.append("s.category=:category")
            parameters["category"] = category
        if query:
            conditions.append(
                "(strpos(lower(s.title), lower(:query)) > 0 "
                "OR strpos(lower(s.submitted_by_name), lower(:query)) > 0 "
                "OR strpos(lower(s.category), lower(:query)) > 0 "
                "OR strpos(lower(s.department_label), lower(:query)) > 0 "
                "OR strpos(lower(CAST(s.submission_id AS text)), lower(:query)) > 0 "
                "OR EXISTS (SELECT 1 FROM jsonb_array_elements_text(s.tags) AS tag(value) "
                "WHERE strpos(lower(tag.value), lower(:query)) > 0))"
            )
            parameters["query"] = query
        with self.engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            self._set_scope(connection, context)
            as_of = (
                position.as_of
                if position
                else connection.execute(text("SELECT statement_timestamp()")).scalar_one()
            )
            parameters["as_of"] = as_of
            matched_where = " AND ".join(conditions)
            matched = connection.execute(
                text(f"SELECT count(*) FROM knowledge.submission s WHERE {matched_where}"),
                parameters,
            ).scalar_one()
            if position is not None:
                conditions.append(
                    "(s.submitted_at<:before OR "
                    "(s.submitted_at=:before AND s.submission_id>:last_id))"
                )
                parameters.update(before=position.created_at, last_id=position.run_id)
            rows = (
                connection.execute(
                    text(
                        f"SELECT {self._SUBMISSION_COLUMNS} FROM knowledge.submission s "
                        f"WHERE {' AND '.join(conditions)} "
                        "ORDER BY s.submitted_at DESC,s.submission_id ASC LIMIT :limit"
                    ),
                    {**parameters, "limit": limit + 1},
                )
                .mappings()
                .all()
            )
            counts = (
                connection.execute(
                    text(
                        "SELECT s.status,count(*) AS total FROM knowledge.submission s WHERE "
                        f"{' AND '.join(scope)} GROUP BY s.status"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
            items = [
                self._submission_view(connection, context, row["submission_id"])
                for row in rows[:limit]
            ]
        count_map = {str(row["status"]): int(row["total"]) for row in counts}
        next_cursor = None
        if len(rows) > limit:
            last = items[-1]
            next_cursor = cursors.page(
                context, digest, last.submitted_at, last.submission_id, as_of
            )
        return SubmissionPage(
            items=items,
            next_cursor=next_cursor,
            as_of=as_of,
            total_count=str(matched),
            summary=DocumentSummary(
                total=sum(count_map.values()),
                draft=0,
                pending=count_map.get("pending", 0),
                returned=count_map.get("returned", 0),
                published=count_map.get("approved", 0),
                revoked=count_map.get("withdrawn", 0),
            ),
        )

    def review_submission(
        self, submission_id: UUID, body: ReviewInput, key: str
    ) -> SubmissionView:
        context = self._current("knowledge.review")
        if "knowledge.review" not in self._capabilities():
            raise KnowledgeFailure(403, "KNOWLEDGE_DENIED", "当前主体没有知识审核权限")
        digest = _digest({"submission": str(submission_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.review", key, digest)
            if prior is not None:
                return self._submission_view(connection, context, submission_id)
            row = self._submission_row(connection, context, submission_id)
            if row["submitted_by"] == context.executor_id:
                raise KnowledgeFailure(403, "KNOWLEDGE_SELF_REVIEW", "提交人不能审核本人提交")
            if row["status"] != SubmissionStatus.pending.value:
                raise KnowledgeFailure(409, "KNOWLEDGE_SUBMISSION_HANDLED", "这条上报已经处理")
            if str(row["snapshot_version"]) != body.snapshot_version:
                raise KnowledgeFailure(409, "KNOWLEDGE_VERSION_CONFLICT", "审核快照版本已经变化")
            now = datetime.now(UTC)
            review_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO knowledge.review(environment_id,organization_id,review_id,"
                    "submission_id,decision,reason,evidence_refs,reviewer_id,reviewed_at) VALUES "
                    "(:environment,:organization,:review,:submission,:decision,:reason,"
                    "CAST(:evidence AS jsonb),:principal,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "review": review_id,
                    "submission": submission_id,
                    "decision": body.decision,
                    "reason": body.reason,
                    "evidence": _json(body.evidence_refs),
                    "principal": context.executor_id,
                    "now": now,
                },
            )
            if body.decision == "return":
                connection.execute(
                    text(
                        "UPDATE knowledge.submission SET status='returned',reviewer_id=:principal,"
                        "review_decision='return',review_reason=:reason,reviewed_at=:now WHERE "
                        "environment_id=:environment AND organization_id=:organization AND "
                        "submission_id=:submission"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "submission": submission_id,
                        "principal": context.executor_id,
                        "reason": body.reason,
                        "now": now,
                    },
                )
                connection.execute(
                    text(
                        "UPDATE knowledge.document SET status='Rejected',review_state='Rejected',"
                        "updated_at=:now WHERE environment_id=:environment AND "
                        "organization_id=:organization AND doc_id=:doc"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": row["doc_id"],
                        "now": now,
                    },
                )
                self._event(connection, context, submission_id, 1, "退回修改", body.reason)
                self._audit(
                    connection,
                    context,
                    resource_id=row["doc_id"],
                    kind="document",
                    version=int(row["doc_version"]),
                    operation="knowledge.document.reviewed",
                    evidence=[f"knowledge-review:{review_id}"],
                    outcome=Outcome.Rejected,
                )
            else:
                published_doc_id, published_version = self._publish_submission(
                    connection, context, row, review_id, now
                )
                connection.execute(
                    text(
                        "UPDATE knowledge.submission SET status='approved',reviewer_id=:principal,"
                        "review_decision='approve',review_reason=:reason,reviewed_at=:now,"
                        "published_doc_id=:published,published_revision=:version WHERE "
                        "environment_id=:environment AND organization_id=:organization AND "
                        "submission_id=:submission"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "submission": submission_id,
                        "principal": context.executor_id,
                        "reason": body.reason,
                        "now": now,
                        "published": published_doc_id,
                        "version": published_version,
                    },
                )
                connection.execute(
                    text(
                        "UPDATE knowledge.document SET status='Published',review_state='Approved',"
                        "published_revision=:version,published_at=:now,updated_at=:now WHERE "
                        "environment_id=:environment AND organization_id=:organization "
                        "AND doc_id=:doc"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": row["doc_id"],
                        "version": published_version,
                        "now": now,
                    },
                )
                self._event(
                    connection, context, submission_id, 1, "审核通过并入库",
                    f"企业版本 r{published_version} 已发布，审核依据：{body.reason}",
                )
                self._audit(
                    connection,
                    context,
                    resource_id=published_doc_id,
                    kind="document",
                    version=published_version,
                    operation="knowledge.document.published",
                    evidence=[
                        f"knowledge-review:{review_id}",
                        f"knowledge-submission:{submission_id}",
                    ],
                )
            self._remember(
                connection, context, "knowledge.review", key, digest,
                {"submission_id": str(submission_id)},
            )
            return self._submission_view(connection, context, submission_id)

    def _publish_submission(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        submission: Mapping[Any, Any],
        review_id: UUID,
        now: datetime,
    ) -> tuple[UUID, int]:
        enterprise_id = uuid5(
            NAMESPACE_URL,
            f"knowledge-enterprise:{context.environment_id}:{context.organization_id}:"
            f"{submission['doc_id']}",
        )
        source = (
            connection.execute(
                text(
                    "SELECT allowed_roles,license_text,parse_state,source_import_id,owner_name "
                    "FROM knowledge.document WHERE environment_id=:environment "
                    "AND organization_id=:organization AND doc_id=:doc FOR UPDATE"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": submission["doc_id"],
                },
            )
            .mappings()
            .one()
        )
        draft = (
            connection.execute(
                text(
                    "SELECT base_revision,organization_scope,allowed_roles,source_file,license,"
                    "valid_from,valid_until,search_enabled,download_enabled FROM "
                    "knowledge.permission_draft WHERE environment_id=:environment AND "
                    "organization_id=:organization AND doc_id=:doc AND base_revision<=:revision "
                    "AND applied_revision IS NULL"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": submission["doc_id"],
                    "revision": int(submission["doc_version"]),
                },
            )
            .mappings()
            .one_or_none()
        )
        allowed_roles = source["allowed_roles"] if draft is None else draft["allowed_roles"]
        license_text = source["license_text"] if draft is None else draft["license"]
        department = (
            submission["department_label"] if draft is None else draft["organization_scope"]
        )
        source_file = submission["source_name"] if draft is None else draft["source_file"]
        valid_from = (
            _utc(submission["effective_from"]) if draft is None else draft["valid_from"]
        )
        valid_until = (
            _utc(submission["effective_until"]) if draft is None else draft["valid_until"]
        )
        search_enabled = True if draft is None else draft["search_enabled"]
        download_enabled = True if draft is None else draft["download_enabled"]
        if not str(source["owner_name"]).strip() or not str(allowed_roles).strip():
            raise KnowledgeFailure(
                409, "KNOWLEDGE_PUBLISH_BLOCKED", "负责人或 ACL 未配置，不能发布"
            )
        if not str(license_text).strip():
            raise KnowledgeFailure(409, "KNOWLEDGE_PUBLISH_BLOCKED", "使用许可未配置，不能发布")
        if valid_from is None or valid_until is None or valid_until <= valid_from:
            raise KnowledgeFailure(409, "KNOWLEDGE_PUBLISH_BLOCKED", "有效期无效，不能发布")
        if source["parse_state"] == ParseState.Failed.value:
            raise KnowledgeFailure(409, "KNOWLEDGE_PUBLISH_BLOCKED", "解析失败，不能发布")
        if source["source_import_id"] is not None:
            import_status = connection.scalar(
                text(
                    "SELECT status FROM knowledge.import_record WHERE environment_id=:environment "
                    "AND organization_id=:organization AND import_id=:import"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "import": source["source_import_id"],
                },
            )
            if import_status == "Failed":
                raise KnowledgeFailure(409, "KNOWLEDGE_PUBLISH_BLOCKED", "导入解析失败，不能发布")
        if submission["effective_until"] < submission["effective_from"]:
            raise KnowledgeFailure(409, "KNOWLEDGE_PUBLISH_BLOCKED", "有效期无效，不能发布")
        existing = (
            connection.execute(
                text(
                    "SELECT doc_id,current_revision FROM knowledge.document WHERE "
                    "environment_id=:environment AND organization_id=:organization "
                    "AND doc_id=:doc FOR UPDATE"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": enterprise_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        revision = 1 if existing is None else int(existing["current_revision"]) + 1
        acl = uuid5(
            NAMESPACE_URL,
            f"knowledge-acl:{context.organization_id}:{enterprise_id}:{revision}",
        )
        if existing is None:
            connection.execute(
                text(
                    "INSERT INTO knowledge.document(environment_id,organization_id,doc_id,scope,"
                    "scope_ref,owner_id,owner_name,title,category,department_id,department_label,"
                    "classification,folder,tags,status,review_state,parse_state,index_state,"
                    "current_revision,published_revision,source_name,source_version,source_locator,"
                    "valid_from,valid_until,search_enabled,download_enabled,allowed_roles,"
                    "license_text,acl_policy_ref,"
                    "license_ref,retention_policy_id,source_id,submission_id,published_at,"
                    "created_by,created_at,updated_at) VALUES(:environment,:organization,:doc,"
                    "'ENTERPRISE',:organization,:principal,:owner,:title,:category,NULL,"
                    ":department,'internal','企业知识',CAST(:tags AS jsonb),'Indexing','Approved',"
                    "'Ready','Building',:revision,:revision,:source_name,:source_version,"
                    ":source_locator,:from,:until,:search,:download,:allowed_roles,:license_text,"
                    ":acl,:license,:retention,:source,"
                    ":submission,:now,:principal,:now,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": enterprise_id,
                    "principal": context.executor_id,
                    "owner": submission["submitted_by_name"],
                    "title": submission["title"],
                    "category": submission["category"],
                    "department": department,
                    "tags": _json(list(submission["tags"])),
                    "revision": revision,
                    "source_name": source_file,
                    "source_version": submission["source_version"],
                    "source_locator": submission["source_locator"],
                    "from": valid_from,
                    "until": valid_until,
                    "search": search_enabled,
                    "download": download_enabled,
                    "allowed_roles": allowed_roles,
                    "license_text": license_text,
                    "acl": acl,
                    "license": uuid5(NAMESPACE_URL, f"knowledge-license:{context.organization_id}"),
                    "retention": uuid5(
                        NAMESPACE_URL,
                        f"knowledge-retention:{context.organization_id}",
                    ),
                    "source": uuid5(NAMESPACE_URL, f"knowledge-source:{context.organization_id}"),
                    "submission": submission["submission_id"],
                    "now": now,
                },
            )
        connection.execute(
            text(
                "INSERT INTO knowledge.document_revision(environment_id,organization_id,doc_id,"
                "revision,title,category,department_id,department_label,classification,folder,"
                "tags,body,source_name,source_version,source_locator,created_by,created_at,reason) "
                "VALUES(:environment,:organization,:doc,:revision,:title,:category,NULL,"
                ":department,'internal','企业知识',CAST(:tags AS jsonb),:body,:source_name,"
                ":source_version,:source_locator,:principal,:now,:reason)"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "doc": enterprise_id,
                "revision": revision,
                "title": submission["title"],
                "category": submission["category"],
                "department": department,
                "tags": _json(list(submission["tags"])),
                "body": submission["body"],
                "source_name": source_file,
                "source_version": submission["source_version"],
                "source_locator": submission["source_locator"],
                "principal": context.executor_id,
                "now": now,
                "reason": f"审核通过记录 {review_id}",
            },
        )
        connection.execute(
            text(
                "UPDATE knowledge.document SET title=:title,category=:category,"
                "tags=CAST(:tags AS jsonb),department_label=:department,"
                "source_name=:source_file,valid_from=:from,valid_until=:until,"
                "search_enabled=:search,download_enabled=:download,"
                "allowed_roles=:allowed_roles,license_text=:license_text,"
                "current_revision=:revision,published_revision=:revision,status='Indexing',"
                "review_state='Approved',index_state='Building',submission_id=:submission,"
                "published_at=:now,updated_at=:now,deleted_at=NULL WHERE "
                "environment_id=:environment "
                "AND organization_id=:organization AND doc_id=:doc"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "doc": enterprise_id,
                "title": submission["title"],
                "category": submission["category"],
                "tags": _json(list(submission["tags"])),
                "department": department,
                "source_file": source_file,
                "from": valid_from,
                "until": valid_until,
                "search": search_enabled,
                "download": download_enabled,
                "allowed_roles": allowed_roles,
                "license_text": license_text,
                "revision": revision,
                "submission": submission["submission_id"],
                "now": now,
            },
        )
        self._build_index(
            connection,
            context,
            enterprise_id,
            revision,
            str(submission["body"]),
            "SIMULATED-publish-v1",
        )
        connection.execute(
            text(
                "UPDATE knowledge.document SET status='Published',index_state='Ready',"
                "updated_at=:now WHERE environment_id=:environment "
                "AND organization_id=:organization AND doc_id=:doc"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "doc": enterprise_id,
                "now": now,
            },
        )
        if draft is not None:
            connection.execute(
                text(
                    "UPDATE knowledge.permission_draft SET applied_doc_id=:applied_doc,"
                    "applied_revision=:applied_revision WHERE environment_id=:environment "
                    "AND organization_id=:organization AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": submission["doc_id"],
                    "applied_doc": enterprise_id,
                    "applied_revision": revision,
                },
            )
        return enterprise_id, revision

    def withdraw_submission(
        self, submission_id: UUID, body: WithdrawInput, key: str
    ) -> SubmissionView:
        context = self._current("knowledge.write")
        digest = _digest({"submission": str(submission_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.withdraw", key, digest)
            if prior is not None:
                return self._submission_view(connection, context, submission_id)
            row = self._submission_row(connection, context, submission_id)
            if row["submitted_by"] != context.executor_id:
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "只有提交人可以撤回上报")
            if row["status"] != SubmissionStatus.pending.value:
                raise KnowledgeFailure(
                    409, "KNOWLEDGE_SUBMISSION_HANDLED", "只有审核中的上报可以撤回"
                )
            if str(row["snapshot_version"]) != body.snapshot_version:
                raise KnowledgeFailure(409, "KNOWLEDGE_VERSION_CONFLICT", "提交快照版本已经变化")
            now = datetime.now(UTC)
            connection.execute(
                text(
                    "UPDATE knowledge.submission SET status='withdrawn',reviewed_at=:now WHERE "
                    "environment_id=:environment AND organization_id=:organization AND "
                    "submission_id=:submission"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "submission": submission_id,
                    "now": now,
                },
            )
            connection.execute(
                text(
                    "UPDATE knowledge.document SET status='Draft',review_state='Draft',"
                    "submission_id=NULL,updated_at=:now WHERE environment_id=:environment "
                    "AND organization_id=:organization AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": row["doc_id"],
                    "now": now,
                },
            )
            self._event(connection, context, submission_id, 1, "撤回上报", body.reason)
            self._audit(
                connection,
                context,
                resource_id=row["doc_id"],
                kind="document",
                version=int(row["doc_version"]),
                operation="knowledge.document.withdrawn",
                evidence=[f"knowledge-submission:{submission_id}"],
                outcome=Outcome.Accepted,
            )
            self._remember(
                connection, context, "knowledge.withdraw", key, digest,
                {"submission_id": str(submission_id)},
            )
            return self._submission_view(connection, context, submission_id)

    # ------------------------------------------------------------------ 索引与分段

    def _build_index(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        doc_id: UUID,
        revision: int,
        body: str,
        profile_version: str,
    ) -> tuple[UUID, int]:
        if not body.strip():
            raise KnowledgeFailure(422, "KNOWLEDGE_INDEX_EMPTY", "正文为空，不能建立索引")
        connection.execute(
            text(
                "DELETE FROM knowledge.chunk WHERE environment_id=:environment AND "
                "organization_id=:organization AND doc_id=:doc AND chunker_version=:chunker"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "doc": doc_id,
                "chunker": CHUNKER_VERSION,
            },
        )
        chunks = self._chunks(body)
        manifest_id = uuid4()
        now = datetime.now(UTC)
        connection.execute(
            text(
                "INSERT INTO knowledge.index_manifest(environment_id,organization_id,"
                "manifest_id,doc_id,doc_revision,profile_version,state,chunk_count,created_at,"
                "ready_at) VALUES(:environment,:organization,:manifest,:doc,:revision,:profile,"
                "'Building',:count,:now,NULL)"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "manifest": manifest_id,
                "doc": doc_id,
                "revision": revision,
                "profile": profile_version,
                "count": len(chunks),
                "now": now,
            },
        )
        for ordinal, (section, locator, chunk_body) in enumerate(chunks):
            connection.execute(
                text(
                    "INSERT INTO knowledge.chunk(environment_id,organization_id,chunk_id,doc_id,"
                    "doc_revision,ordinal,section_path,locator,text_content,checksum,"
                    "parser_version,chunker_version,created_at) VALUES(:environment,:organization,"
                    ":chunk,:doc,:revision,:ordinal,CAST(:section AS jsonb),"
                    "CAST(:locator AS jsonb),"
                    ":body,:checksum,'markdown-v1',:chunker,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "chunk": uuid4(),
                    "doc": doc_id,
                    "revision": revision,
                    "ordinal": ordinal,
                    "section": _json(section),
                    "locator": _json(locator),
                    "body": chunk_body,
                    "checksum": hashlib.sha256(chunk_body.encode()).hexdigest(),
                    "chunker": CHUNKER_VERSION,
                    "now": now,
                },
            )
        connection.execute(
            text(
                "UPDATE knowledge.index_manifest SET state='Ready',ready_at=:now WHERE "
                "environment_id=:environment AND organization_id=:organization AND "
                "manifest_id=:manifest"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "manifest": manifest_id,
                "now": now,
            },
        )
        return manifest_id, len(chunks)

    def _chunks(self, body: str) -> list[tuple[list[str], dict[str, str | int], str]]:
        lines = body.splitlines()
        chunks: list[tuple[list[str], dict[str, str | int], str]] = []
        heading: list[str] = []
        buffer: list[str] = []
        start = 1
        size = 0

        def flush(last_line: int) -> None:
            locator: dict[str, str | int] = {
                "line_start": start,
                "line_end": last_line,
            }
            chunks.append((list(heading), locator, "\n".join(buffer)))

        for number, line in enumerate(lines, start=1):
            if line.startswith("#"):
                title = line.lstrip("#").strip()
                if buffer:
                    flush(number - 1)
                    buffer = []
                heading = heading[: max(line.count("#") - 1, 0)] + [title]
                start = number
                size = 0
            buffer.append(line)
            size += len(line) + 1
            if size >= 650:
                flush(number)
                buffer = []
                start = number + 1
                size = 0
        if buffer and any(item.strip() for item in buffer):
            flush(len(lines))
        return chunks

    def rebuild_index(self, doc_id: UUID, body: IndexInput, key: str) -> IndexView:
        context = self._current("knowledge.write")
        digest = _digest({"doc": str(doc_id), **body.model_dump(mode="json")})
        if not body.profile_version.strip():
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "索引配置版本不能为空")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.index", key, digest)
            if prior is not None:
                return self._index_view(connection, context, doc_id)
            row = self._document_row(connection, context, doc_id)
            self._require_edit(row, context)
            if str(row["doc_version"]) != body.doc_version:
                raise KnowledgeFailure(
                    409, "KNOWLEDGE_VERSION_CONFLICT", "索引版本与当前版本不一致"
                )
            connection.execute(
                text(
                    "UPDATE knowledge.document SET index_state='Building',updated_at=:now WHERE "
                    "environment_id=:environment AND organization_id=:organization AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "now": datetime.now(UTC),
                },
            )
            self._build_index(
                connection, context, doc_id, int(row["doc_version"]), str(row["body"]),
                body.profile_version,
            )
            connection.execute(
                text(
                    "UPDATE knowledge.document SET index_state='Ready',status=CASE WHEN "
                    "status='Indexing' THEN 'Published' ELSE status END,updated_at=:now WHERE "
                    "environment_id=:environment AND organization_id=:organization AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "now": datetime.now(UTC),
                },
            )
            self._audit(
                connection,
                context,
                resource_id=doc_id,
                kind="document",
                version=int(row["doc_version"]),
                operation="knowledge.index.rebuilt",
                evidence=[f"knowledge-profile:{body.profile_version}"],
            )
            self._remember(
                connection, context, "knowledge.index", key, digest, {"doc_id": str(doc_id)}
            )
            return self._index_view(connection, context, doc_id)

    def get_index(self, doc_id: UUID) -> IndexView:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            return self._index_view(connection, context, doc_id)

    def _index_view(
        self, connection: Connection, context: TrustedExecutionContext, doc_id: UUID
    ) -> IndexView:
        row = (
            connection.execute(
                text(
                    "SELECT m.manifest_id,m.doc_revision,m.profile_version,m.state,m.chunk_count,"
                    "m.error_message,m.ready_at FROM knowledge.index_manifest m WHERE "
                    "m.environment_id=:environment AND m.organization_id=:organization AND "
                    "m.doc_id=:doc ORDER BY m.created_at DESC LIMIT 1"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            document = self._document_row(connection, context, doc_id)
            return IndexView(
                doc_id=doc_id,
                doc_version=str(document["doc_version"]),
                state=IndexState(document["index_state"]),
                manifest_id=None,
                profile_version=None,
                chunk_count=0,
                error_message=None,
                built_at=None,
            )
        return IndexView(
            doc_id=doc_id,
            doc_version=str(row["doc_revision"]),
            state=IndexState("Ready" if row["state"] == "Ready" else "Failed"),
            manifest_id=row["manifest_id"],
            profile_version=row["profile_version"],
            chunk_count=int(row["chunk_count"]),
            error_message=row["error_message"],
            built_at=row["ready_at"],
        )

    def list_chunks(self, doc_id: UUID, doc_version: str | None) -> ChunkPage:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            revision = int(row["doc_version"] if doc_version is None else doc_version)
            chunks = (
                connection.execute(
                    text(
                        "SELECT chunk_id,doc_id,doc_revision,ordinal,section_path,locator,"
                        "text_content,checksum,parser_version,chunker_version FROM knowledge.chunk "
                        "WHERE environment_id=:environment AND organization_id=:organization AND "
                        "doc_id=:doc AND doc_revision=:revision AND chunker_version=:chunker "
                        "ORDER BY ordinal"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": doc_id,
                        "revision": revision,
                        "chunker": CHUNKER_VERSION,
                    },
                )
                .mappings()
                .all()
            )
        return ChunkPage(
            items=[
                ChunkView(
                    chunk_id=chunk["chunk_id"],
                    doc_id=chunk["doc_id"],
                    doc_version=str(chunk["doc_revision"]),
                    ordinal=int(chunk["ordinal"]),
                    section_path=list(chunk["section_path"]),
                    locator=dict(chunk["locator"]),
                    text=chunk["text_content"],
                    checksum=chunk["checksum"],
                    parser_version=chunk["parser_version"],
                    chunker_version=chunk["chunker_version"],
                )
                for chunk in chunks
            ],
            as_of=datetime.now(UTC),
        )

    # ------------------------------------------------------------------ 权限与生效

    def get_permissions(self, doc_id: UUID) -> PermissionView:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            return self._permission_view(connection, context, doc_id)

    def _permission_view(
        self, connection: Connection, context: TrustedExecutionContext, doc_id: UUID
    ) -> PermissionView:
        row = self._document_row(connection, context, doc_id)
        draft = (
            connection.execute(
                text(
                    "SELECT base_revision,organization_scope,allowed_roles,source_file,license,"
                    "valid_from,valid_until,search_enabled,download_enabled FROM "
                    "knowledge.permission_draft WHERE environment_id=:environment AND "
                    "organization_id=:organization AND doc_id=:doc AND applied_revision IS NULL"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if draft is not None and int(draft["base_revision"]) == int(row["doc_version"]):
            return PermissionView(
                doc_id=doc_id,
                organization_scope=draft["organization_scope"],
                allowed_roles=draft["allowed_roles"],
                owner_name=row["owner_name"],
                doc_version=str(draft["base_revision"]),
                valid_from=draft["valid_from"],
                valid_until=draft["valid_until"],
                license=draft["license"],
                source_file=draft["source_file"],
                search_enabled=draft["search_enabled"],
                download_enabled=draft["download_enabled"],
                acl_policy_ref=row["acl_policy_ref"],
            )
        return PermissionView(
            doc_id=doc_id,
            organization_scope=row["department_label"],
            allowed_roles=row["allowed_roles"],
            owner_name=row["owner_name"],
            doc_version=str(row["doc_version"]),
            valid_from=row["valid_from"],
            valid_until=row["valid_until"],
            license=row["license"],
            source_file=row["source_name"],
            search_enabled=row["search_enabled"],
            download_enabled=row["download_enabled"],
            acl_policy_ref=row["acl_policy_ref"],
        )

    def update_permissions(self, doc_id: UUID, body: PermissionInput, key: str) -> PermissionView:
        context = self._require_publish()
        digest = _digest({"doc": str(doc_id), **body.model_dump(mode="json")})
        if body.valid_from is not None and body.valid_until is not None:
            if body.valid_until <= body.valid_from:
                raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "有效期结束必须晚于开始")
        if not body.allowed_roles.strip():
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "允许的岗位不能为空")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.permissions", key, digest)
            if prior is not None:
                return self._permission_view(connection, context, doc_id)
            row = self._document_row(connection, context, doc_id)
            if str(row["doc_version"]) != body.doc_version:
                raise KnowledgeFailure(
                    409, "KNOWLEDGE_VERSION_CONFLICT", "权限草稿版本与当前版本不一致"
                )
            now = datetime.now(UTC)
            connection.execute(
                text(
                    "INSERT INTO knowledge.permission_draft(environment_id,organization_id,"
                    "doc_id,base_revision,organization_scope,allowed_roles,source_file,license,"
                    "valid_from,valid_until,search_enabled,download_enabled,created_by,created_at) "
                    "VALUES(:environment,:organization,:doc,:revision,:scope,:roles,:source_file,"
                    ":license,:valid_from,:valid_until,:search,:download,:principal,:now) "
                    "ON CONFLICT(environment_id,organization_id,doc_id) DO UPDATE SET "
                    "base_revision=EXCLUDED.base_revision,"
                    "organization_scope=EXCLUDED.organization_scope,"
                    "allowed_roles=EXCLUDED.allowed_roles,source_file=EXCLUDED.source_file,"
                    "license=EXCLUDED.license,valid_from=EXCLUDED.valid_from,"
                    "valid_until=EXCLUDED.valid_until,search_enabled=EXCLUDED.search_enabled,"
                    "download_enabled=EXCLUDED.download_enabled,created_by=EXCLUDED.created_by,"
                    "created_at=EXCLUDED.created_at,applied_doc_id=NULL,applied_revision=NULL"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "revision": int(row["doc_version"]),
                    "scope": body.organization_scope,
                    "roles": body.allowed_roles,
                    "source_file": body.source_file,
                    "license": body.license,
                    "valid_from": body.valid_from,
                    "valid_until": body.valid_until,
                    "search": body.search_enabled,
                    "download": body.download_enabled,
                    "principal": context.executor_id,
                    "now": now,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=doc_id,
                kind="document",
                version=int(row["doc_version"]),
                operation="knowledge.permissions.drafted",
                evidence=[f"knowledge-source:{body.source_file}"],
            )
            self._remember(
                connection, context, "knowledge.permissions", key, digest,
                {"doc_id": str(doc_id)},
            )
            return self._permission_view(connection, context, doc_id)

    # ------------------------------------------------------------------ 版本、引用、停用与删除

    def get_document_version(self, doc_id: UUID, version: str) -> DocumentView:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            body = connection.scalar(
                text(
                    "SELECT body FROM knowledge.document_revision WHERE "
                    "environment_id=:environment AND organization_id=:organization AND "
                    "doc_id=:doc AND revision=:revision"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "revision": int(version),
                },
            )
            if body is None:
                raise KnowledgeFailure(404, "KNOWLEDGE_VERSION_UNAVAILABLE", "当前资料没有该版本")
            view = self._view(row, context)
            return view.model_copy(
                update={"doc_version": version, "body": str(body)}
            )

    def list_versions(self, doc_id: UUID) -> VersionPage:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            versions = (
                connection.execute(
                    text(
                        "SELECT r.revision,r.title,r.created_by,r.created_at,r.reason,d.status "
                        "FROM knowledge.document_revision r JOIN knowledge.document d ON "
                        "d.environment_id=r.environment_id AND "
                        "d.organization_id=r.organization_id AND d.doc_id=r.doc_id "
                        "WHERE r.environment_id=:environment AND r.organization_id=:organization "
                        "AND r.doc_id=:doc ORDER BY r.revision DESC"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": doc_id,
                    },
                )
                .mappings()
                .all()
            )
        return VersionPage(
            items=[
                VersionEntry(
                    doc_version=str(item["revision"]),
                    title=item["title"],
                    status=DocumentStatus(item["status"]),
                    created_by=item["created_by"],
                    created_at=item["created_at"],
                    reason=item["reason"],
                )
                for item in versions
            ],
            as_of=datetime.now(UTC),
        )

    def list_references(self, doc_id: UUID) -> ReferencePage:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            references = (
                connection.execute(
                    text(
                        "SELECT reference_id,doc_revision,chunk_id,checksum,locator,quote,"
                        "consumer_label,used_by,used_at FROM knowledge.reference_record WHERE "
                        "environment_id=:environment AND organization_id=:organization AND "
                        "doc_id=:doc ORDER BY used_at DESC,reference_id"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": doc_id,
                    },
                )
                .mappings()
                .all()
            )
        authorized = (
            row["status"] == DocumentStatus.Published.value
            and (
                row["valid_from"] is None or row["valid_from"] <= datetime.now(UTC)
            )
            and (row["valid_until"] is None or row["valid_until"] > datetime.now(UTC))
        )
        items = [
            ReferenceEntry(
                reference_id=item["reference_id"],
                submission_id=None,
                doc_id=doc_id,
                doc_version=str(item["doc_revision"]),
                chunk_id=item["chunk_id"],
                checksum=item["checksum"],
                version=str(item["doc_revision"]),
                quote=item["quote"],
                locator=str(item["locator"].get("label", item["locator"])),
                used_by=(
                    f"{item['consumer_label']} · {item['used_by']}"
                    if item["used_by"] is not None
                    else str(item["consumer_label"])
                ),
                used_at=item["used_at"],
                authorized=authorized,
            )
            for item in references
        ]
        return ReferencePage(items=items, as_of=datetime.now(UTC))

    def _record_reference(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        doc_id: UUID,
        revision: int,
        chunk_id: UUID,
        checksum: str,
        locator: Mapping[str, Any],
        quote: str,
        consumer_label: str,
    ) -> None:
        connection.execute(
            text(
                "INSERT INTO knowledge.reference_record(environment_id,organization_id,"
                "reference_id,doc_id,doc_revision,chunk_id,checksum,locator,quote,consumer_ref,"
                "consumer_label,used_by,used_at) VALUES(:environment,:organization,:reference,"
                ":doc,:revision,:chunk,:checksum,CAST(:locator AS jsonb),:quote,:consumer,"
                ":label,:principal,:now)"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "reference": uuid4(),
                "doc": doc_id,
                "revision": revision,
                "chunk": chunk_id,
                "checksum": checksum,
                "locator": _json(dict(locator)),
                "quote": quote[:2000],
                "consumer": uuid5(NAMESPACE_URL, f"knowledge-consumer:{consumer_label}"),
                "label": consumer_label,
                "principal": context.executor_id,
                "now": datetime.now(UTC),
            },
        )

    def revoke(self, doc_id: UUID, body: RemoveInput, key: str) -> RemovalResult:
        return self._withdraw_document(doc_id, body, key, revoke=True)

    def remove(self, doc_id: UUID, body: RemoveInput, key: str) -> RemovalResult:
        return self._withdraw_document(doc_id, body, key, revoke=False)

    def _withdraw_document(
        self, doc_id: UUID, body: RemoveInput, key: str, revoke: bool
    ) -> RemovalResult:
        context = self._require_publish()
        digest = _digest({"doc": str(doc_id), "revoke": revoke, **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(
                connection, context, "knowledge.revoke" if revoke else "knowledge.remove",
                key, digest,
            )
            if prior is not None:
                row = self._document_row(connection, context, doc_id)
                return RemovalResult(
                    doc_id=doc_id,
                    status=DocumentStatus(row["status"]),
                    tombstone_id=(
                        None
                        if revoke
                        else self._tombstone_id(connection, context, doc_id)
                    ),
                    removed_admin=False,
                    receipts=[],
                )
            row = self._document_row(connection, context, doc_id)
            if str(row["doc_version"]) != body.doc_version:
                raise KnowledgeFailure(409, "KNOWLEDGE_VERSION_CONFLICT", "资料版本已经变化")
            if row["status"] == DocumentStatus.Deleted.value:
                raise KnowledgeFailure(410, "KNOWLEDGE_DELETED", "资料已经删除")
            now = datetime.now(UTC)
            tombstone_id = None
            propagation_result = f"SIMULATED-knowledge-propagation:{doc_id}"
            if revoke:
                status = DocumentStatus.Revoked
            else:
                status = DocumentStatus.Deleted
                tombstone_id = uuid4()
                propagation_result = f"SIMULATED-knowledge-tombstone:{tombstone_id}"
                connection.execute(
                    text(
                        "INSERT INTO knowledge.tombstone(environment_id,organization_id,"
                        "tombstone_id,doc_id,policy_ref,propagation_result,deleted_by,deleted_at) "
                        "VALUES(:environment,:organization,:tombstone,:doc,:policy,:propagation,"
                        ":principal,:now)"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "tombstone": tombstone_id,
                        "doc": doc_id,
                        "policy": row["retention_policy_id"],
                        "propagation": propagation_result,
                        "principal": context.executor_id,
                        "now": now,
                    },
                )
                connection.execute(
                    text(
                        "DELETE FROM knowledge.chunk WHERE environment_id=:environment AND "
                        "organization_id=:organization AND doc_id=:doc"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": doc_id,
                    },
                )
            propagation_id = uuid4()
            consumers = list(dict.fromkeys(body.consumer_set)) or [
                uuid5(NAMESPACE_URL, "knowledge-consumer:retrieval"),
                uuid5(NAMESPACE_URL, "knowledge-consumer:cache"),
            ]
            for consumer in consumers:
                connection.execute(
                    text(
                        "INSERT INTO knowledge.consumer_receipt(environment_id,organization_id,"
                        "propagation_id,consumer_ref,status,detail,created_at) VALUES "
                        "(:environment,:organization,:propagation,:consumer,:status,:detail,:now) "
                        "ON CONFLICT(environment_id,organization_id,propagation_id,consumer_ref) "
                        "DO NOTHING"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "propagation": propagation_id,
                        "consumer": consumer,
                        "status": "Restricted" if revoke else "Deleted",
                        "detail": body.reason,
                        "now": now,
                    },
                )
            connection.execute(
                text(
                    "UPDATE knowledge.document SET status=:status,index_state='NotStarted',"
                    "updated_at=:now,deleted_at=:deleted WHERE environment_id=:environment AND "
                    "organization_id=:organization AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "status": status.value,
                    "now": now,
                    "deleted": None if revoke else now,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=doc_id,
                kind="document",
                version=int(row["doc_version"]),
                operation="knowledge.document.revoked" if revoke else "knowledge.document.deleted",
                evidence=[f"knowledge-reason:{body.reason}", propagation_result],
                outcome=Outcome.Succeeded,
            )
            self._remember(
                connection, context, "knowledge.revoke" if revoke else "knowledge.remove",
                key, digest, {"doc_id": str(doc_id)},
            )
            receipts = [
                ConsumerReceiptView(
                    consumer_ref=consumer,
                    status="Restricted" if revoke else "Deleted",
                    detail=body.reason,
                )
                for consumer in consumers
            ]
            return RemovalResult(
                doc_id=doc_id,
                status=status,
                tombstone_id=tombstone_id,
                removed_admin=True,
                receipts=receipts,
            )

    def _tombstone_id(
        self, connection: Connection, context: TrustedExecutionContext, doc_id: UUID
    ) -> UUID | None:
        value = connection.scalar(
            text(
                "SELECT tombstone_id FROM knowledge.tombstone WHERE environment_id=:environment "
                "AND organization_id=:organization AND doc_id=:doc ORDER BY deleted_at DESC LIMIT 1"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "doc": doc_id,
            },
        )
        return value if isinstance(value, UUID) else None

    def restore(self, doc_id: UUID, body: RestoreInput, key: str) -> DocumentView:
        context = self._require_publish()
        digest = _digest({"doc": str(doc_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.restore", key, digest)
            if prior is not None:
                return self._view(self._document_row(connection, context, doc_id), context)
            row = self._document_row(connection, context, doc_id)
            if row["status"] == DocumentStatus.Deleted.value:
                raise KnowledgeFailure(409, "KNOWLEDGE_RESTORE_DENIED", "已删除原文不能直接恢复")
            if row["status"] != DocumentStatus.Revoked.value:
                raise KnowledgeFailure(409, "KNOWLEDGE_RESTORE_DENIED", "只有已停用资料可以恢复")
            if row["published_revision"] is None:
                raise KnowledgeFailure(409, "KNOWLEDGE_RESTORE_DENIED", "资料没有可恢复的发布版本")
            now = datetime.now(UTC)
            connection.execute(
                text(
                    "UPDATE knowledge.document SET status='Published',review_state='Approved',"
                    "index_state=CASE WHEN index_state='NotStarted' THEN 'Building' ELSE "
                    "index_state END,updated_at=:now WHERE environment_id=:environment AND "
                    "organization_id=:organization AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "now": now,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=doc_id,
                kind="document",
                version=int(row["doc_version"]),
                operation="knowledge.document.restored",
                evidence=[f"knowledge-reason:{body.reason}"],
            )
            self._remember(
                connection, context, "knowledge.restore", key, digest, {"doc_id": str(doc_id)}
            )
            return self._view(self._document_row(connection, context, doc_id), context)

    # ------------------------------------------------------------------ 处理流水线与编译

    def get_pipeline(self, doc_id: UUID) -> PipelineView:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            return self._pipeline_view(connection, context, row)

    def save_pipeline(self, doc_id: UUID, body: PipelineInput, key: str) -> PipelineView:
        context = self._current("knowledge.write")
        digest = _digest({"doc": str(doc_id), **body.model_dump(mode="json")})
        if body.config.parser not in ALLOWED_PARSERS:
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "解析器不在已登记范围")
        if not 200 <= body.config.chunk_size <= 2000:
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "分段长度必须位于 200 至 2000")
        if not 0 <= body.config.chunk_overlap < body.config.chunk_size:
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "重叠长度必须小于分段长度")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.pipeline", key, digest)
            row = self._document_row(connection, context, doc_id)
            self._require_edit(row, context)
            if str(row["doc_version"]) != body.doc_version:
                raise KnowledgeFailure(
                    409, "KNOWLEDGE_VERSION_CONFLICT", "流水线版本与当前资料不一致"
                )
            if prior is None:
                connection.execute(
                    text(
                        "INSERT INTO knowledge.pipeline(environment_id,organization_id,"
                        "pipeline_id,doc_id,doc_revision,config,created_by,created_at) VALUES "
                        "(:environment,:organization,:pipeline,:doc,:revision,"
                        "CAST(:config AS jsonb),"
                        ":principal,:now)"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "pipeline": uuid4(),
                        "doc": doc_id,
                        "revision": row["doc_version"],
                        "config": _json(body.config.model_dump(mode="json")),
                        "principal": context.executor_id,
                        "now": datetime.now(UTC),
                    },
                )
                self._audit(
                    connection,
                    context,
                    resource_id=doc_id,
                    kind="document",
                    version=int(row["doc_version"]),
                    operation="knowledge.pipeline.saved",
                    evidence=[f"knowledge-parser:{body.config.parser}"],
                )
                self._remember(
                    connection, context, "knowledge.pipeline", key, digest, {"doc_id": str(doc_id)}
                )
            return self._pipeline_view(connection, context, row)

    def _pipeline_view(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        document: Mapping[Any, Any],
    ) -> PipelineView:
        row = (
            connection.execute(
                text(
                    "SELECT pipeline_id,doc_revision,config,created_at FROM knowledge.pipeline "
                    "WHERE environment_id=:environment AND organization_id=:organization AND "
                    "doc_id=:doc ORDER BY created_at DESC LIMIT 1"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": document["doc_id"],
                },
            )
            .mappings()
            .one_or_none()
        )
        config = PipelineConfig() if row is None else PipelineConfig.model_validate(row["config"])
        manifest = (
            connection.execute(
                text(
                    "SELECT state,chunk_count,profile_version FROM knowledge.index_manifest "
                    "WHERE environment_id=:environment AND organization_id=:organization AND "
                    "doc_id=:doc ORDER BY created_at DESC LIMIT 1"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": document["doc_id"],
                },
            )
            .mappings()
            .one_or_none()
        )
        index_state = IndexState(document["index_state"])
        manifest_state = "未建立" if manifest is None else str(manifest["state"])
        return PipelineView(
            pipeline_id=(
                uuid5(
                    NAMESPACE_URL,
                    f"knowledge-pipeline:{context.environment_id}:"
                    f"{context.organization_id}:{document['doc_id']}",
                )
                if row is None
                else row["pipeline_id"]
            ),
            doc_id=document["doc_id"],
            doc_version=str(document["doc_version"]),
            config=config,
            stages=[
                StageView(
                    stage="解析",
                    input_ref=document["source_name"],
                    status=str(document["parse_state"]),
                    source=str(document["source_version"]),
                ),
                StageView(
                    stage="分段",
                    input_ref=f"当前版本 r{document['doc_version']}",
                    status="Ready" if index_state is not IndexState.NotStarted else "Pending",
                    source="knowledge-chunker-v1",
                ),
                StageView(
                    stage="Embedding",
                    input_ref=config.embedding_model,
                    status="Ready" if index_state is IndexState.Ready else "Pending",
                    source="SIMULATED-embedding-profile",
                ),
                StageView(
                    stage="索引",
                    input_ref=(
                        "尚未建立" if manifest is None else str(manifest["profile_version"])
                    ),
                    status=manifest_state,
                    source=(
                        "0" if manifest is None else str(manifest["chunk_count"])
                    ),
                ),
            ],
            created_at=datetime.now(UTC) if row is None else row["created_at"],
        )

    def compile_document(self, doc_id: UUID, body: CompileInput, key: str) -> CompilationView:
        context = self._current("knowledge.write")
        digest = _digest({"doc": str(doc_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.compile", key, digest)
            if prior is not None:
                return self._latest_compilation(connection, context, doc_id, body.format)
            row = self._document_row(connection, context, doc_id)
            self._require_edit(row, context)
            if str(row["doc_version"]) != body.doc_version:
                raise KnowledgeFailure(409, "KNOWLEDGE_VERSION_EXPIRED", "编译版本与当前资料不一致")
            if row["status"] != DocumentStatus.Published.value:
                raise KnowledgeFailure(409, "KNOWLEDGE_COMPILE_BLOCKED", "只有已发布版本可以编译")
            if row["index_state"] != IndexState.Ready.value:
                raise KnowledgeFailure(409, "KNOWLEDGE_COMPILE_BLOCKED", "当前版本索引尚未就绪")
            content = self._compile(str(row["body"]), str(row["title"]), body.format)
            compilation_id = uuid4()
            checksum = hashlib.sha256(content.encode()).hexdigest()
            now = datetime.now(UTC)
            chunks = (
                connection.execute(
                    text(
                        "SELECT chunk_id,checksum,locator,text_content FROM knowledge.chunk WHERE "
                        "environment_id=:environment AND organization_id=:organization AND "
                        "doc_id=:doc AND doc_revision=:revision AND chunker_version=:chunker "
                        "ORDER BY ordinal"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": doc_id,
                        "revision": int(row["doc_version"]),
                        "chunker": CHUNKER_VERSION,
                    },
                )
                .mappings()
                .all()
            )
            if not chunks:
                raise KnowledgeFailure(409, "KNOWLEDGE_COMPILE_BLOCKED", "当前版本没有可用分段")
            for chunk in chunks:
                locator = dict(chunk["locator"])
                line_start = locator.get("line_start", "?")
                line_end = locator.get("line_end", "?")
                locator["label"] = f"第 {line_start}–{line_end} 行"
                self._record_reference(
                    connection,
                    context,
                    doc_id=doc_id,
                    revision=int(row["doc_version"]),
                    chunk_id=chunk["chunk_id"],
                    checksum=chunk["checksum"],
                    locator=locator,
                    quote=str(chunk["text_content"]),
                    consumer_label=f"编译产物 {body.format.value}",
                )
            connection.execute(
                text(
                    "INSERT INTO knowledge.compilation(environment_id,organization_id,"
                    "compilation_id,doc_id,doc_revision,format,content,checksum,created_by,"
                    "created_at) VALUES(:environment,:organization,:compilation,:doc,:revision,"
                    ":format,:content,:checksum,:principal,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "compilation": compilation_id,
                    "doc": doc_id,
                    "revision": row["doc_version"],
                    "format": body.format.value,
                    "content": content,
                    "checksum": checksum,
                    "principal": context.executor_id,
                    "now": now,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=doc_id,
                kind="document",
                version=int(row["doc_version"]),
                operation="knowledge.compilation.created",
                evidence=[f"knowledge-format:{body.format.value}"],
            )
            self._remember(
                connection, context, "knowledge.compile", key, digest, {"doc_id": str(doc_id)}
            )
            return CompilationView(
                compilation_id=compilation_id,
                doc_id=doc_id,
                doc_version=str(row["doc_version"]),
                format=body.format,
                content=content,
                checksum=checksum,
                created_at=now,
            )

    def list_compilations(self, doc_id: UUID, format: PipelineFormat | None) -> CompilationPage:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            conditions = [
                "environment_id=:environment",
                "organization_id=:organization",
                "doc_id=:doc",
            ]
            parameters: dict[str, Any] = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "doc": doc_id,
            }
            if format is not None:
                conditions.append("format=:format")
                parameters["format"] = format.value
            rows = (
                connection.execute(
                    text(
                        "SELECT compilation_id,doc_id,doc_revision,format,content,checksum,"
                        "created_at FROM knowledge.compilation WHERE "
                        f"{' AND '.join(conditions)} ORDER BY created_at DESC LIMIT 50"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
        return CompilationPage(
            items=[
                CompilationView(
                    compilation_id=item["compilation_id"],
                    doc_id=item["doc_id"],
                    doc_version=str(item["doc_revision"]),
                    format=PipelineFormat(item["format"]),
                    content=item["content"],
                    checksum=item["checksum"],
                    created_at=item["created_at"],
                )
                for item in rows
            ],
            as_of=datetime.now(UTC),
        )

    def _latest_compilation(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        doc_id: UUID,
        format: PipelineFormat,
    ) -> CompilationView:
        row = (
            connection.execute(
                text(
                    "SELECT compilation_id,doc_id,doc_revision,format,content,checksum,created_at "
                    "FROM knowledge.compilation WHERE environment_id=:environment AND "
                    "organization_id=:organization AND doc_id=:doc AND format=:format "
                    "ORDER BY created_at DESC LIMIT 1"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "format": format.value,
                },
            )
            .mappings()
            .one()
        )
        return CompilationView(
            compilation_id=row["compilation_id"],
            doc_id=row["doc_id"],
            doc_version=str(row["doc_revision"]),
            format=PipelineFormat(row["format"]),
            content=row["content"],
            checksum=row["checksum"],
            created_at=row["created_at"],
        )

    def _compile(self, body: str, title: str, format: PipelineFormat) -> str:
        lines = body.splitlines()
        if format is PipelineFormat.Wiki:
            return body
        if format is PipelineFormat.Tree:
            headings = [line for line in lines if line.startswith("#")]
            return "\n".join(headings) if headings else f"# {title}"
        if format is PipelineFormat.PageIndex:
            blocks: list[str] = []
            if not lines:
                return f"1-1: {title}"
            start = 1
            for index, line in enumerate(lines, start=1):
                if line.startswith("#") and index > start:
                    blocks.append(f"{start}-{index - 1}: {lines[start - 1]}")
                    start = index
            blocks.append(f"{start}-{len(lines)}: {lines[start - 1]}")
            return "\n".join(blocks)
        if format is PipelineFormat.Graph:
            links = [line for line in lines if "[[" in line]
            return "\n".join(links) if links else f"{title} -> 企业知识"
        if format is PipelineFormat.MindMap:
            return "\n".join(
                "  " * (len(line) - len(line.lstrip("#"))) + line.lstrip("#").strip()
                for line in lines
                if line.startswith("#")
            ) or title
        if format is PipelineFormat.Timeline:
            items = [line.strip("- ").strip() for line in lines if line.strip().startswith("- ")]
            return "\n".join(items) if items else title
        return _json({"title": title, "body": body})

    # ------------------------------------------------------------------ 导入与解析

    def create_import(self, body: CreateImportInput, key: str) -> ImportView:
        context = self._current("knowledge.write")
        digest = _digest(body.model_dump(mode="json"))
        document = DecodedImport("")
        if body.content is not None or body.content_base64 is not None:
            document = decode_import(
                body.file_name, body.media_type, body.content, body.content_base64
            )
        matrix = self._extract(document, body.media_type)
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.import", key, digest)
            if prior is not None:
                return self._import_view(
                    self._import_row(connection, context, UUID(str(prior["import_id"])))
                )
            duplicate = connection.scalar(
                text(
                    "SELECT import_id FROM knowledge.import_record WHERE "
                    "environment_id=:environment AND organization_id=:organization AND "
                    "source_ref=:source_ref AND source_version=:source_version"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "source_ref": body.source_ref,
                    "source_version": body.source_version,
                },
            )
            if duplicate is not None:
                raise KnowledgeFailure(409, "KNOWLEDGE_IMPORT_DUPLICATE", "同来源版本已有导入记录")
            import_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO knowledge.import_record(environment_id,organization_id,"
                    "import_id,name,collection,source_type,source_ref,source_version,owner_label,"
                    "organization_scope,license,region,file_name,media_type,status,content,matrix,"
                    "created_by,created_at,updated_at) VALUES(:environment,:organization,:import,"
                    ":name,:collection,:source_type,:source_ref,:source_version,:owner,:scope,"
                    ":license,:region,:file_name,:media_type,'Pending',:content,"
                    "CAST(:matrix AS jsonb),"
                    ":principal,:now,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "import": import_id,
                    "name": body.collection,
                    "collection": body.collection,
                    "source_type": body.source_type,
                    "source_ref": body.source_ref,
                    "source_version": body.source_version,
                    "owner": body.owner_label,
                    "scope": body.organization_scope,
                    "license": body.license,
                    "region": body.region,
                    "file_name": body.file_name,
                    "media_type": body.media_type,
                    "content": document.content,
                    "matrix": _json(matrix),
                    "principal": context.executor_id,
                    "now": now,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=import_id,
                kind="import",
                version=1,
                operation="knowledge.import.created",
                evidence=[f"knowledge-source:{body.source_ref}"],
                outcome=Outcome.Accepted,
            )
            self._remember(
                connection, context, "knowledge.import", key, digest, {"import_id": str(import_id)}
            )
            row = self._import_row(connection, context, import_id)
            return self._import_view(row)

    def get_import(self, import_id: UUID) -> ImportView:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            return self._import_view(self._import_row(connection, context, import_id))

    def list_imports(self) -> ImportPage:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            rows = (
                connection.execute(
                    text(
                        "SELECT import_id,name,collection,source_type,source_ref,source_version,"
                        "owner_label,organization_scope,license,region,file_name,media_type,status,"
                        "content,matrix,created_at,updated_at FROM knowledge.import_record WHERE "
                        "environment_id=:environment AND organization_id=:organization "
                        "ORDER BY created_at DESC LIMIT 50"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                    },
                )
                .mappings()
                .all()
            )
        return ImportPage(items=[self._import_view(row) for row in rows], as_of=datetime.now(UTC))

    def _import_row(
        self, connection: Connection, context: TrustedExecutionContext, import_id: UUID
    ) -> Mapping[Any, Any]:
        row = (
            connection.execute(
                text(
                    "SELECT import_id,name,collection,source_type,source_ref,source_version,"
                    "owner_label,organization_scope,license,region,file_name,media_type,status,"
                    "content,matrix,created_at,updated_at FROM knowledge.import_record WHERE "
                    "environment_id=:environment AND organization_id=:organization AND "
                    "import_id=:import"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "import": import_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KnowledgeFailure(404, "KNOWLEDGE_IMPORT_UNAVAILABLE", "当前范围没有这条导入记录")
        return row

    def _import_view(self, row: Mapping[Any, Any]) -> ImportView:
        matrix = row["matrix"]
        return ImportView(
            import_id=row["import_id"],
            name=row["name"],
            collection=row["collection"],
            source_type=row["source_type"],
            source_ref=row["source_ref"],
            source_version=row["source_version"],
            owner_label=row["owner_label"],
            organization_scope=row["organization_scope"],
            license=row["license"],
            region=row["region"],
            file_name=row["file_name"],
            media_type=row["media_type"],
            status=row["status"],
            content=row["content"] or "",
            matrix=(
                cast(list[dict[str, str]], matrix) if isinstance(matrix, list) else []
            ),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _extract(self, document: DecodedImport, media_type: str) -> list[dict[str, str]]:
        fields: list[dict[str, str]] = []
        for locator, line in extraction_lines(document, media_type):
            stripped = line.strip().lstrip("-*").strip()
            if "：" not in stripped and ":" not in stripped:
                continue
            separator = "：" if "：" in stripped else ":"
            name, value = stripped.split(separator, 1)
            if not name.strip() or not value.strip() or len(name) > 60:
                continue
            fields.append(
                {
                    "field": name.strip(),
                    "original_locator": locator,
                    "extracted_value": value.strip(),
                    "reviewed_value": value.strip(),
                    "basis": "原文一致",
                }
            )
        return fields

    def start_parse(self, import_id: UUID, body: StartParseInput, key: str) -> ParseTaskView:
        context = self._current("knowledge.write")
        if body.parser not in ALLOWED_PARSERS:
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "解析器不在已登记范围")
        digest = _digest({"import": str(import_id), **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.parse", key, digest)
            if prior is not None:
                return self._parse_view(
                    connection, context, UUID(str(prior["task_id"]))
                )
            row = self._import_row(connection, context, import_id)
            if body.parser in {"外部结构化解析", "外部 OCR"}:
                supported = False
            else:
                supported = bool(str(row["content"] or "").strip())
            status = TaskStatus.Ready.value if supported else TaskStatus.Failed.value
            task_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO knowledge.parse_task(environment_id,organization_id,task_id,"
                    "import_id,status,progress,parser,result_ref,error_message,started_at,"
                    "finished_at,created_at) VALUES(:environment,:organization,:task,:import,"
                    ":status,:progress,:parser,:result,:error,:now,:finished,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "task": task_id,
                    "import": import_id,
                    "status": status,
                    "progress": 100 if supported else 0,
                    "parser": body.parser,
                    "result": (
                        f"urn:senly:knowledge:extraction:{import_id}" if supported else None
                    ),
                    "error": (
                        None
                        if supported
                        else "外部解析服务未接入，当前只支持 Markdown 与纯文本解析"
                        if body.parser in {"外部结构化解析", "外部 OCR"}
                        else "当前导入记录没有可提取的正文"
                    ),
                    "now": now,
                    "finished": now,
                },
            )
            connection.execute(
                text(
                    "UPDATE knowledge.import_record SET status=:status,updated_at=:now WHERE "
                    "environment_id=:environment AND organization_id=:organization AND "
                    "import_id=:import"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "import": import_id,
                    "status": status,
                    "now": now,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=import_id,
                kind="import",
                version=1,
                operation="knowledge.import.parsed",
                evidence=[f"knowledge-parser:{body.parser}"],
            )
            self._remember(
                connection,
                context,
                "knowledge.parse",
                key,
                digest,
                {"task_id": str(task_id)},
            )
            return self._parse_view(connection, context, task_id)

    def list_parse_tasks(self, import_id: UUID | None) -> ParseTaskPage:
        context = self._current("knowledge.read")
        conditions = [
            "environment_id=:environment",
            "organization_id=:organization",
        ]
        parameters: dict[str, Any] = {
            "environment": context.environment_id,
            "organization": context.organization_id,
        }
        if import_id is not None:
            conditions.append("import_id=:import")
            parameters["import"] = import_id
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            rows = (
                connection.execute(
                    text(
                        "SELECT task_id FROM knowledge.parse_task WHERE "
                        f"{' AND '.join(conditions)} ORDER BY created_at DESC LIMIT 50"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
            items = [self._parse_view(connection, context, row["task_id"]) for row in rows]
        return ParseTaskPage(items=items, as_of=datetime.now(UTC))

    def _parse_view(
        self, connection: Connection, context: TrustedExecutionContext, task_id: UUID
    ) -> ParseTaskView:
        row = (
            connection.execute(
                text(
                    "SELECT t.task_id,t.import_id,t.status,t.progress,t.parser,t.result_ref,"
                    "t.error_message,t.started_at,t.finished_at,t.created_at,i.matrix "
                    "FROM knowledge.parse_task t JOIN knowledge.import_record i ON "
                    "i.environment_id=t.environment_id AND "
                    "i.organization_id=t.organization_id AND i.import_id=t.import_id "
                    "WHERE t.environment_id=:environment AND t.organization_id=:organization "
                    "AND t.task_id=:task"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "task": task_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise KnowledgeFailure(404, "KNOWLEDGE_PARSE_UNAVAILABLE", "当前范围没有这条解析任务")
        matrix = row["matrix"]
        fields = (
            [
                ExtractionField.model_validate(item)
                for item in cast(list[dict[str, object]], matrix)
            ]
            if isinstance(matrix, list)
            else []
        )
        return ParseTaskView(
            task_id=row["task_id"],
            import_id=row["import_id"],
            status=TaskStatus(row["status"]),
            progress=int(row["progress"]),
            parser=row["parser"],
            result_ref=row["result_ref"],
            error_message=row["error_message"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            created_at=row["created_at"],
            fields=fields,
        )

    def cancel_parse(self, task_id: UUID, key: str) -> ParseTaskView:
        context = self._current("knowledge.write")
        digest = _digest({"task": str(task_id)})
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.parse.cancel", key, digest)
            if prior is not None:
                return self._parse_view(connection, context, task_id)
            row = self._parse_view(connection, context, task_id)
            if row.status not in {TaskStatus.Pending, TaskStatus.Running}:
                raise KnowledgeFailure(409, "KNOWLEDGE_PARSE_HANDLED", "解析任务已经结束")
            connection.execute(
                text(
                    "UPDATE knowledge.parse_task SET status='Cancelled',finished_at=:now,"
                    "error_message='调用方取消了解析任务' WHERE environment_id=:environment AND "
                    "organization_id=:organization AND task_id=:task"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "task": task_id,
                    "now": datetime.now(UTC),
                },
            )
            self._audit(
                connection,
                context,
                resource_id=row.import_id,
                kind="import",
                version=1,
                operation="knowledge.import.cancelled",
                evidence=[f"knowledge-task:{task_id}"],
                outcome=Outcome.Accepted,
            )
            self._remember(
                connection,
                context,
                "knowledge.parse.cancel",
                key,
                digest,
                {"task_id": str(task_id)},
            )
            return self._parse_view(connection, context, task_id)

    def review_extraction(
        self, import_id: UUID, body: ReviewExtractionInput, key: str
    ) -> ImportView:
        context = self._current("knowledge.write")
        if not body.confirmed:
            raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "保存核查前需要确认已核对原文")
        digest = _digest({"import": str(import_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(
                connection, context, "knowledge.import.review", key, digest
            )
            if prior is not None:
                return self._import_view(
                    self._import_row(connection, context, import_id)
                )
            row = self._import_row(connection, context, import_id)
            sources = Counter(
                (item["field"], item["original_locator"], item["extracted_value"])
                for item in self._import_view(row).matrix
            )
            reviewed_sources = Counter(
                (item.field, item.original_locator, item.extracted_value) for item in body.fields
            )
            if reviewed_sources != sources:
                raise KnowledgeFailure(
                    409, "KNOWLEDGE_EXTRACTION_SOURCE_CHANGED", "提取字段或原文位置与导入记录不一致"
                )
            matrix = [
                {
                    "field": item.field,
                    "original_locator": item.original_locator,
                    "extracted_value": item.extracted_value,
                    "reviewed_value": item.reviewed_value,
                    "basis": item.basis,
                }
                for item in body.fields
            ]
            reviewed_at = datetime.now(UTC)
            connection.execute(
                text(
                    "UPDATE knowledge.import_record SET matrix=CAST(:matrix AS jsonb),"
                    "status='Ready',updated_at=:now WHERE environment_id=:environment AND "
                    "organization_id=:organization AND import_id=:import"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "import": import_id,
                    "matrix": _json(matrix),
                    "now": reviewed_at,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=import_id,
                kind="import",
                version=1,
                operation="knowledge.import.reviewed",
                evidence=[f"knowledge-import:{row['import_id']}"],
            )
            self._remember(
                connection,
                context,
                "knowledge.import.review",
                key,
                digest,
                {"import_id": str(import_id)},
            )
            return self._import_view(self._import_row(connection, context, import_id))

    def promote_import(
        self, import_id: UUID, body: PromoteImportInput, key: str
    ) -> DocumentView:
        context = self._current("knowledge.write")
        digest = _digest({"import": str(import_id), **body.model_dump(mode="json")})
        now = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.import.promote", key, digest)
            if prior is not None:
                return self._view(
                    self._document_row(connection, context, UUID(str(prior["doc_id"]))),
                    context,
                )
            row = self._import_row(connection, context, import_id)
            if row["status"] == "Failed":
                raise KnowledgeFailure(409, "KNOWLEDGE_IMPORT_FAILED", "解析失败的资料不能转入知识")
            if row["status"] != "Ready":
                raise KnowledgeFailure(
                    409, "KNOWLEDGE_IMPORT_HANDLED", "当前导入记录已经转入知识"
                )
            if not str(row["content"] or "").strip():
                raise KnowledgeFailure(409, "KNOWLEDGE_IMPORT_EMPTY", "导入记录没有可转入的正文")
            if not body.allowed_roles.strip():
                raise KnowledgeFailure(422, "KNOWLEDGE_INPUT_INVALID", "允许的岗位不能为空")
            doc_id = uuid4()
            tags = _json([row["collection"]])
            source_ref = str(row["source_ref"])
            connection.execute(
                text(
                    "INSERT INTO knowledge.document(environment_id,organization_id,doc_id,scope,"
                    "scope_ref,owner_id,owner_name,title,category,department_id,department_label,"
                    "classification,folder,tags,status,review_state,parse_state,index_state,"
                    "current_revision,published_revision,source_name,source_version,source_locator,"
                    "source_import_id,valid_from,valid_until,search_enabled,download_enabled,"
                    "allowed_roles,license_text,acl_policy_ref,license_ref,retention_policy_id,"
                    "source_id,created_by,created_at,updated_at) VALUES("
                    ":environment,:organization,:doc,:scope,:organization,:principal,:owner,"
                    ":title,:category,NULL,:department,:classification,:folder,"
                    "CAST(:tags AS jsonb),'Draft','Draft','Ready','NotStarted',1,NULL,"
                    ":source_name,:source_version,:source_locator,:import,"
                    "NULL,NULL,true,true,:allowed_roles,:license,:acl,:license_ref,:retention,"
                    ":source,:principal,:now,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "scope": body.scope.value,
                    "principal": context.executor_id,
                    "owner": row["owner_label"],
                    "title": row["name"],
                    "category": row["collection"],
                    "department": body.department_label,
                    "classification": body.classification,
                    "folder": body.folder,
                    "tags": tags,
                    "source_name": row["file_name"],
                    "source_version": row["source_version"],
                    "source_locator": f"导入记录 {import_id}",
                    "import": import_id,
                    "allowed_roles": body.allowed_roles,
                    "license": row["license"],
                    "acl": uuid5(
                        NAMESPACE_URL,
                        f"knowledge-acl:{context.organization_id}:{doc_id}:1",
                    ),
                    "license_ref": uuid5(
                        NAMESPACE_URL, f"knowledge-license:{context.organization_id}"
                    ),
                    "retention": uuid5(
                        NAMESPACE_URL, f"knowledge-retention:{context.organization_id}"
                    ),
                    "source": uuid5(
                        NAMESPACE_URL, f"knowledge-source:{source_ref}"
                    ),
                    "now": now,
                },
            )
            connection.execute(
                text(
                    "INSERT INTO knowledge.document_revision(environment_id,organization_id,"
                    "doc_id,revision,title,category,department_id,department_label,classification,"
                    "folder,tags,body,source_name,source_version,source_locator,created_by,"
                    "created_at,reason) VALUES(:environment,:organization,:doc,1,:title,:category,"
                    "NULL,:department,:classification,:folder,CAST(:tags AS jsonb),:body,"
                    ":source_name,:source_version,:source_locator,:principal,:now,:reason)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "doc": doc_id,
                    "title": row["name"],
                    "category": row["collection"],
                    "department": body.department_label,
                    "classification": body.classification,
                    "folder": body.folder,
                    "tags": tags,
                    "body": row["content"],
                    "source_name": row["file_name"],
                    "source_version": row["source_version"],
                    "source_locator": f"导入记录 {import_id}",
                    "principal": context.executor_id,
                    "now": now,
                    "reason": f"由导入记录 {import_id} 转入",
                },
            )
            connection.execute(
                text(
                    "UPDATE knowledge.import_record SET status='Linked',updated_at=:now WHERE "
                    "environment_id=:environment AND organization_id=:organization AND "
                    "import_id=:import"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "import": import_id,
                    "now": now,
                },
            )
            self._audit(
                connection,
                context,
                resource_id=doc_id,
                kind="document",
                version=1,
                operation="knowledge.document.imported",
                evidence=[f"knowledge-import:{import_id}"],
                outcome=Outcome.Accepted,
            )
            self._remember(
                connection,
                context,
                "knowledge.import.promote",
                key,
                digest,
                {"doc_id": str(doc_id)},
            )
            return self._view(self._document_row(connection, context, doc_id), context)

    # ------------------------------------------------------------------ 收藏、冲突、版本

    def add_favorite(self, body: FavoriteInput) -> DocumentView:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = self._document_row(connection, context, body.doc_id)
            if not self._accessible(row, context):
                raise KnowledgeFailure(403, "KNOWLEDGE_ACCESS_DENIED", "当前主体没有这份资料的权限")
            connection.execute(
                text(
                    "INSERT INTO knowledge.favorite(environment_id,organization_id,principal_id,"
                    "doc_id,created_at) VALUES(:environment,:organization,:principal,:doc,:now) "
                    "ON CONFLICT DO NOTHING"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "principal": context.executor_id,
                    "doc": body.doc_id,
                    "now": datetime.now(UTC),
                },
            )
            self._audit(
                connection,
                context,
                resource_id=body.doc_id,
                kind="document",
                version=int(row["doc_version"]),
                operation="knowledge.favorite.added",
                evidence=[f"knowledge-principal:{context.executor_id}"],
            )
            return self._view(self._document_row(connection, context, body.doc_id), context)

    def remove_favorite(self, doc_id: UUID) -> DocumentView:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            self._document_row(connection, context, doc_id)
            connection.execute(
                text(
                    "DELETE FROM knowledge.favorite WHERE environment_id=:environment AND "
                    "organization_id=:organization AND principal_id=:principal AND doc_id=:doc"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "principal": context.executor_id,
                    "doc": doc_id,
                },
            )
            return self._view(self._document_row(connection, context, doc_id), context)

    def list_conflicts(self) -> ConflictPage:
        context = self._current("knowledge.read")
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            rows = (
                connection.execute(
                    text(
                        "SELECT conflict_id,doc_id,base_version,incoming_version,published_version,"
                        "status,resolution,reason,created_at,resolved_at FROM "
                        "knowledge.version_conflict WHERE environment_id=:environment AND "
                        "organization_id=:organization ORDER BY created_at DESC LIMIT 100"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                    },
                )
                .mappings()
                .all()
            )
        return ConflictPage(
            items=[
                ConflictView(
                    conflict_id=row["conflict_id"],
                    doc_id=row["doc_id"],
                    base_version=row["base_version"],
                    incoming_version=row["incoming_version"],
                    published_version=row["published_version"],
                    status=ConflictStatus(row["status"]),
                    resolution=row["resolution"],
                    reason=row["reason"],
                    created_at=row["created_at"],
                    resolved_at=row["resolved_at"],
                )
                for row in rows
            ],
            as_of=datetime.now(UTC),
        )

    def resolve_conflict(
        self, conflict_id: UUID, body: ConflictResolveInput, key: str
    ) -> ConflictView:
        context = self._current("knowledge.write")
        digest = _digest({"conflict": str(conflict_id), **body.model_dump(mode="json")})
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "knowledge.conflict", key, digest)
            row = (
                connection.execute(
                    text(
                        "SELECT conflict_id,doc_id,base_version,incoming_version,published_version,"
                        "status,resolution,reason,created_at,resolved_at FROM "
                        "knowledge.version_conflict WHERE environment_id=:environment AND "
                        "organization_id=:organization AND conflict_id=:conflict FOR UPDATE"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "conflict": conflict_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise KnowledgeFailure(
                    404, "KNOWLEDGE_CONFLICT_UNAVAILABLE", "当前范围没有这条版本冲突"
                )
            if prior is None:
                if row["status"] != ConflictStatus.Open.value:
                    raise KnowledgeFailure(409, "KNOWLEDGE_CONFLICT_HANDLED", "版本冲突已经处理")
                status = (
                    ConflictStatus.DraftKept.value
                    if body.resolution == "DraftKept"
                    else ConflictStatus.PublishedKept.value
                )
                connection.execute(
                    text(
                        "UPDATE knowledge.version_conflict SET "
                        "status=:status,resolution=:resolution,"
                        "reason=:reason,resolved_at=:now,resolved_by=:principal WHERE "
                        "environment_id=:environment AND organization_id=:organization AND "
                        "conflict_id=:conflict"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "conflict": conflict_id,
                        "status": status,
                        "resolution": body.resolution,
                        "reason": body.reason,
                        "now": datetime.now(UTC),
                        "principal": context.executor_id,
                    },
                )
                self._audit(
                    connection,
                    context,
                    resource_id=row["doc_id"],
                    kind="document",
                    version=1,
                    operation="knowledge.conflict.resolved",
                    evidence=[
                        f"knowledge-conflict:{conflict_id}",
                        f"knowledge-reason:{body.reason}",
                    ],
                )
                self._remember(
                    connection, context, "knowledge.conflict", key, digest,
                    {"conflict_id": str(conflict_id)},
                )
            return ConflictView(
                conflict_id=conflict_id,
                doc_id=row["doc_id"],
                base_version=row["base_version"],
                incoming_version=row["incoming_version"],
                published_version=row["published_version"],
                status=ConflictStatus(
                    ConflictStatus.DraftKept.value
                    if body.resolution == "DraftKept"
                    else ConflictStatus.PublishedKept.value
                ),
                resolution=body.resolution,
                reason=body.reason,
                created_at=row["created_at"],
                resolved_at=datetime.now(UTC),
            )

    def record_conflict(
        self, doc_id: UUID, base_version: str, incoming_version: str, published_version: str
    ) -> UUID:
        context = self._current("knowledge.write")
        conflict_id = uuid4()
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            connection.execute(
                text(
                    "INSERT INTO knowledge.version_conflict(environment_id,organization_id,"
                    "conflict_id,doc_id,base_version,incoming_version,published_version,status,"
                    "created_at) VALUES(:environment,:organization,:conflict,:doc,:base,:incoming,"
                    ":published,'Open',:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "conflict": conflict_id,
                    "doc": doc_id,
                    "base": base_version,
                    "incoming": incoming_version,
                    "published": published_version,
                    "now": datetime.now(UTC),
                },
            )
        return conflict_id
