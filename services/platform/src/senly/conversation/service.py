# ruff: noqa: E501
from __future__ import annotations

import base64
import hashlib
import json
import math
import re
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, cast
from uuid import NAMESPACE_URL, UUID, uuid4, uuid5

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext

from .errors import ConversationFailure
from .models import (
    CancelRetrievalInput,
    CitationView,
    ConversationSummary,
    CreateThreadInput,
    FeedbackCloseInput,
    FeedbackDecision,
    FeedbackInput,
    FeedbackStatus,
    FeedbackView,
    GeneratedAnswer,
    HandoffActionInput,
    HandoffCreateInput,
    HandoffPage,
    HandoffRecipientPage,
    HandoffRecipientView,
    HandoffStatus,
    HandoffView,
    MessageRole,
    MessageStatus,
    MessageView,
    ModelUsageSummary,
    ReferenceView,
    RetrievalInput,
    RetrievalPage,
    RetrievalResultItem,
    RetrievalStatus,
    RetrievalStep,
    RetrievalView,
    SearchHit,
    SearchHitKind,
    SearchPage,
    SourcePage,
    SourceView,
    ThreadDetail,
    ThreadPage,
    ThreadStatus,
    ThreadView,
    TurnInput,
    TurnResult,
)

type Authorize = Callable[[UUID | None, str], TrustedExecutionContext]
type AnswerGenerator = Callable[
    [TrustedExecutionContext, str, Sequence[CitationView]], GeneratedAnswer
]
MAX_LIMIT = 100
DEFAULT_LIMIT = 8
CHUNKER_VERSION = "knowledge-chunker-v1"
PROFILE_VERSION = "knowledge-lexical-v1"
MAX_DOCUMENTS = 500
MAX_CHUNKS_PER_DOCUMENT = 400
SENSITIVE_CLASSIFICATIONS = {"sensitive", "confidential"}


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalize(value: str) -> str:
    return re.sub(r"[\s，。！？、；：,.!?;:'\"“”‘’（）()【】\[\]<>《》]+", "", value.lower())


def _terms(value: str) -> set[str]:
    compact = _normalize(value)
    result: set[str] = set()
    for sequence in re.findall(r"[\u4e00-\u9fff]+", compact):
        if len(sequence) == 1:
            result.add(sequence)
        for index in range(len(sequence) - 1):
            result.add(sequence[index : index + 2])
    for token in re.findall(r"[a-z0-9][a-z0-9_.-]{1,63}", value.lower()):
        result.add(token)
    return result


def _score(question: str, title: str, body: str) -> float:
    query_terms = _terms(question)
    document_terms = _terms(title + "\n" + body)
    if not query_terms or not document_terms:
        return 0.0
    overlap = len(query_terms & document_terms)
    lexical = overlap / math.sqrt(len(query_terms) * len(document_terms))
    compact_question = _normalize(question)
    compact_document = _normalize(title + body)
    bonus = 0.2 if compact_question and compact_question in compact_document else 0.0
    return round(min(1.0, lexical + bonus), 6)


def _locator_label(locator: Mapping[str, Any], section_path: Sequence[str]) -> str:
    section = " / ".join(section_path[-2:])
    if "line_start" in locator:
        label = f"第 {locator['line_start']}—{locator.get('line_end', locator['line_start'])} 行"
        return f"{section} · {label}" if section else label
    if "page" in locator:
        label = f"第 {locator['page']} 页"
        return f"{section} · {label}" if section else label
    return section or "发布正文"


def _encode_cursor(offset: int) -> str:
    return base64.urlsafe_b64encode(str(offset).encode()).decode().rstrip("=")


def _decode_cursor(cursor: str | None) -> int:
    if cursor is None:
        return 0
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        offset = int(base64.urlsafe_b64decode(padded.encode()).decode())
    except (ValueError, UnicodeDecodeError) as error:
        raise ConversationFailure(422, "CONVERSATION_CURSOR_INVALID", "分页游标无效") from error
    if offset < 0:
        raise ConversationFailure(422, "CONVERSATION_CURSOR_INVALID", "分页游标无效")
    return offset


def _aware(value: datetime) -> datetime:
    return value.astimezone(UTC)


class ConversationService:
    def __init__(
        self,
        engine: Engine,
        authorize: Authorize,
        audit: AuditStore,
        permissions: Callable[[], frozenset[str]] | None = None,
        answer_generator: AnswerGenerator | None = None,
    ) -> None:
        self.engine = engine
        self.authorize = authorize
        self.audit = audit
        self.permissions = permissions or (lambda: frozenset[str]())
        self.answer_generator = answer_generator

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

    def _context(self, resource_id: UUID | None, action: str) -> TrustedExecutionContext:
        context = self.authorize(resource_id, action)
        if context.action != action:
            raise ConversationFailure(403, "CONVERSATION_DENIED", "当前主体没有所需会话权限")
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
            raise ConversationFailure(422, "CONVERSATION_INPUT_INVALID", "幂等键长度无效")
        row = (
            connection.execute(
                text(
                    "SELECT request_digest,result FROM conversation.command "
                    "WHERE environment_id=:environment AND organization_id=:organization "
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
            raise ConversationFailure(409, "CONVERSATION_IDEMPOTENCY_CONFLICT", "幂等键对应不同输入")
        value = row["result"]
        if not isinstance(value, dict):
            raise ConversationFailure(500, "CONVERSATION_RESULT_INVALID", "原命令结果格式无效")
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
                "INSERT INTO conversation.command(environment_id,organization_id,principal_id,"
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
        evidence: Sequence[str] = (),
        outcome: Outcome = Outcome.Succeeded,
    ) -> None:
        if version < 1:
            raise ValueError("会话审计版本必须为正整数")
        now = datetime.now(UTC)
        policy = uuid5(NAMESPACE_URL, f"conversation-retention:{context.organization_id}")
        event_id = uuid5(
            NAMESPACE_URL,
            f"conversation-audit:{context.environment_id}:{context.organization_id}:"
            f"{kind}:{resource_id}:{version}:{operation}",
        )
        roots = dict.fromkeys(
            [f"urn:senly:conversation:{kind}:{resource_id}:v{version}", *evidence]
        )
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
                object_ref=f"urn:senly:conversation:{kind}:{resource_id}",
                object_version=str(version),
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    # ------------------------------------------------------------------ 会话

    def _thread_view(self, row: RowMapping) -> ThreadView:
        return ThreadView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            thread_id=row["thread_id"],
            principal_id=row["principal_id"],
            title=row["title"],
            capability=row["capability"],
            application_version=row["application_version"],
            status=ThreadStatus(row["status"]),
            message_count=row["message_count"],
            current_retrieval_id=row["current_retrieval_id"],
            created_at=_aware(row["created_at"]),
            updated_at=_aware(row["updated_at"]),
            version=str(row["version"]),
        )

    def _thread_row(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        thread_id: UUID,
        *,
        lock: bool = False,
    ) -> RowMapping:
        suffix = " FOR UPDATE" if lock else ""
        row = (
            connection.execute(
                text(
                    "SELECT * FROM conversation.thread WHERE environment_id=:environment "
                    "AND organization_id=:organization AND thread_id=:thread "
                    "AND principal_id=:principal" + suffix
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "thread": thread_id,
                    "principal": context.executor_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ConversationFailure(404, "CONVERSATION_THREAD_UNAVAILABLE", "当前范围没有该会话")
        return row

    def create_thread(
        self, body: CreateThreadInput, key: str, context: TrustedExecutionContext
    ) -> ThreadView:
        if context.action != "conversation.write":
            raise ConversationFailure(403, "CONVERSATION_DENIED", "当前主体没有新建会话权限")
        digest = _digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "create-thread", key, digest)
            if prior is not None:
                return ThreadView.model_validate(prior)
            now = datetime.now(UTC)
            thread_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO conversation.thread(environment_id,organization_id,thread_id,"
                    "principal_id,title,capability,application_version,status,message_count,"
                    "current_retrieval_id,created_at,updated_at,version) VALUES "
                    "(:environment,:organization,:thread,:principal,:title,:capability,"
                    ":application_version,'Active',0,NULL,:now,:now,1)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "thread": thread_id,
                    "principal": context.executor_id,
                    "title": body.title,
                    "capability": body.capability,
                    "application_version": body.application_version,
                    "now": now,
                },
            )
            row = self._thread_row(connection, context, thread_id)
            view = self._thread_view(row)
            self._audit(
                connection,
                context,
                resource_id=thread_id,
                kind="thread",
                version=1,
                operation="conversation.thread.created",
                evidence=[f"conversation-capability:{body.capability}"],
            )
            self._remember(connection, context, "create-thread", key, digest, view.model_dump(mode="json"))
            return view

    def list_threads(
        self,
        context: TrustedExecutionContext,
        *,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> ThreadPage:
        if not 1 <= limit <= MAX_LIMIT:
            raise ConversationFailure(422, "CONVERSATION_INPUT_INVALID", "分页条数超出允许范围")
        offset = _decode_cursor(cursor)
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            parameters: dict[str, Any] = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "principal": context.executor_id,
                "limit": limit + 1,
                "offset": offset,
            }
            filter_sql = ""
            if query:
                filter_sql = " AND title ILIKE :query ESCAPE '\\'"
                parameters["query"] = f"%{_escape(query)}%"
            rows = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.thread WHERE environment_id=:environment "
                        "AND organization_id=:organization AND principal_id=:principal "
                        "AND status='Active'" + filter_sql + " "
                        "ORDER BY updated_at DESC,thread_id LIMIT :limit OFFSET :offset"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
            items = [self._thread_view(row) for row in rows[:limit]]
            next_cursor = _encode_cursor(offset + limit) if len(rows) > limit else None
            return ThreadPage(items=items, next_cursor=next_cursor, as_of=datetime.now(UTC))

    def get_thread(self, context: TrustedExecutionContext, thread_id: UUID) -> ThreadDetail:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            thread = self._thread_view(self._thread_row(connection, context, thread_id))
            rows = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.message WHERE environment_id=:environment "
                        "AND organization_id=:organization AND thread_id=:thread "
                        "ORDER BY ordinal"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "thread": thread_id,
                    },
                )
                .mappings()
                .all()
            )
            return ThreadDetail(
                thread=thread, messages=[self._message_view(row) for row in rows]
            )

    def _message_view(self, row: RowMapping) -> MessageView:
        citations = [CitationView.model_validate(item) for item in row["citations"]]
        return MessageView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            thread_id=row["thread_id"],
            message_id=row["message_id"],
            ordinal=row["ordinal"],
            role=MessageRole(row["role"]),
            text=row["text_content"],
            status=MessageStatus(row["status"]),
            retrieval_id=row["retrieval_id"],
            citations=citations,
            verified=row["verified"],
            created_at=_aware(row["created_at"]),
            version=str(row["version"]),
        )

    # ------------------------------------------------------------------ 检索

    def _document_rows(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        document_id: UUID | None,
        doc_version: int | None,
    ) -> list[RowMapping]:
        now = datetime.now(UTC)
        parameters: dict[str, Any] = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "now": now,
            "limit": MAX_DOCUMENTS,
        }
        filter_sql = ""
        if document_id is not None:
            filter_sql += " AND d.doc_id=:document"
            parameters["document"] = document_id
        if doc_version is not None:
            filter_sql += " AND d.published_revision=:doc_version"
            parameters["doc_version"] = doc_version
        rows = (
            connection.execute(
                text(
                    "SELECT d.environment_id,d.organization_id,d.doc_id,d.title,d.category,"
                    "d.department_label,d.classification,d.status,d.search_enabled,"
                    "d.download_enabled,d.published_revision,d.current_revision,d.acl_policy_ref,"
                    "d.source_name,d.source_version,d.source_locator,d.valid_from,d.valid_until,"
                    "d.published_at,d.updated_at,r.body FROM knowledge.document d "
                    "JOIN knowledge.document_revision r ON r.environment_id=d.environment_id "
                    "AND r.organization_id=d.organization_id AND r.doc_id=d.doc_id "
                    "AND r.revision=COALESCE(d.published_revision,d.current_revision) "
                    "WHERE d.environment_id=:environment AND d.organization_id=:organization "
                    "AND d.status='Published' AND d.search_enabled=true "
                    "AND d.published_revision IS NOT NULL "
                    "AND d.index_state='Ready' "
                    "AND (d.valid_from IS NULL OR d.valid_from<=:now) "
                    "AND (d.valid_until IS NULL OR d.valid_until>:now) "
                    "AND d.deleted_at IS NULL" + filter_sql + " "
                    "ORDER BY d.updated_at DESC,d.doc_id LIMIT :limit"
                ),
                parameters,
            )
            .mappings()
            .all()
        )
        if document_id is not None and not rows:
            known = connection.execute(
                text(
                    "SELECT status,published_revision,search_enabled,valid_from,valid_until,"
                    "deleted_at,classification FROM knowledge.document WHERE "
                    "environment_id=:environment AND organization_id=:organization "
                    "AND doc_id=:document"
                ),
                parameters,
            ).mappings().one_or_none()
            if known is None:
                raise ConversationFailure(404, "CONVERSATION_DOCUMENT_UNAVAILABLE", "当前范围没有该知识资料")
            if known["status"] in {"Revoked", "Deleted"} or known["deleted_at"] is not None:
                raise ConversationFailure(410, "CONVERSATION_DOCUMENT_REVOKED", "知识资料已经停用")
            if known["classification"] in SENSITIVE_CLASSIFICATIONS:
                raise ConversationFailure(403, "CONVERSATION_DOCUMENT_DENIED", "当前岗位不能读取该知识资料")
            if doc_version is not None and known["published_revision"] != doc_version:
                raise ConversationFailure(409, "CONVERSATION_VERSION_CONFLICT", "知识版本已经变化")
            if not known["search_enabled"] or known["status"] != "Published":
                raise ConversationFailure(403, "CONVERSATION_DOCUMENT_DENIED", "知识资料当前不可检索")
            if known["valid_until"] is not None and known["valid_until"] <= now:
                raise ConversationFailure(410, "CONVERSATION_DOCUMENT_EXPIRED", "知识资料已经过期")
            raise ConversationFailure(409, "CONVERSATION_INDEX_UNAVAILABLE", "知识资料索引尚未就绪")
        return list(rows)

    def _chunk_rows(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        rows: Sequence[RowMapping],
    ) -> list[dict[str, Any]]:
        chunks: list[dict[str, Any]] = []
        for document in rows:
            for chunk in (
                connection.execute(
                    text(
                        "SELECT chunk_id,doc_id,doc_revision,ordinal,section_path,locator,"
                        "text_content,checksum FROM knowledge.chunk WHERE "
                        "environment_id=:environment AND organization_id=:organization "
                        "AND doc_id=:doc AND doc_revision=:revision "
                        "AND chunker_version=:chunker ORDER BY ordinal LIMIT :limit"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": document["doc_id"],
                        "revision": document["published_revision"],
                        "chunker": CHUNKER_VERSION,
                        "limit": MAX_CHUNKS_PER_DOCUMENT,
                    },
                )
                .mappings()
                .all()
            ):
                chunks.append({"document": document, **dict(chunk)})
        return chunks

    def _retrieve(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        retrieval_id: UUID,
        thread_id: UUID | None,
        question: str,
        top_k: int,
        document_id: UUID | None,
        doc_version: int | None,
        now: datetime,
        generate_answer: bool = True,
    ) -> RetrievalView:
        connection.execute(
            text(
                "INSERT INTO conversation.retrieval(environment_id,organization_id,retrieval_id,"
                "thread_id,principal_id,question,status,answer,evidence_sufficient,top_k,"
                "document_id,requested_version,profile_version,citations,results,steps,"
                "created_at,completed_at,version) VALUES "
                "(:environment,:organization,:retrieval,:thread,:principal,:question,'NoEvidence',"
                "NULL,false,:top_k,:document,:requested_version,:profile,'[]','[]','[]',"
                ":now,:now,1)"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "retrieval": retrieval_id,
                "thread": thread_id,
                "principal": context.executor_id,
                "question": question,
                "top_k": top_k,
                "document": document_id,
                "requested_version": doc_version,
                "profile": PROFILE_VERSION,
                "now": now,
            },
        )
        documents = self._document_rows(
            connection, context, document_id=document_id, doc_version=doc_version
        )
        steps = [
            RetrievalStep(
                name="问题归一化",
                status="completed",
                detail=f"提取 {len(_terms(question))} 个检索词项",
                at=now,
            ),
            RetrievalStep(
                name="授权范围过滤",
                status="completed",
                detail=f"当前授权范围内有 {len(documents)} 份有效已发布资料",
                at=now,
            ),
        ]
        chunks = self._chunk_rows(connection, context, documents)
        scored: list[tuple[float, dict[str, Any]]] = []
        for chunk in chunks:
            document = chunk["document"]
            score = _score(question, document["title"], chunk["text_content"])
            if score > 0:
                scored.append((score, chunk))
        scored.sort(
            key=lambda item: (
                -item[0],
                str(item[1]["document"]["doc_id"]),
                int(item[1]["ordinal"]),
            )
        )
        selected = scored[:top_k]
        steps.append(
            RetrievalStep(
                name="词法召回与排序",
                status="completed",
                detail=f"从 {len(chunks)} 个分段中命中 {len(scored)} 个，保留 {len(selected)} 个",
                at=now,
            )
        )
        citations: list[CitationView] = []
        results: list[RetrievalResultItem] = []
        for score, chunk in selected:
            document = chunk["document"]
            locator = dict(chunk["locator"])
            section_path = [str(item) for item in chunk["section_path"]]
            label = _locator_label(locator, section_path)
            reference_id = uuid4()
            source_ref = (
                f"urn:senly:knowledge:document:{document['doc_id']}:"
                f"v{document['published_revision']}#chunk:{chunk['chunk_id']}"
            )
            excerpt = str(chunk["text_content"]).strip()
            connection.execute(
                text(
                    "INSERT INTO conversation.reference(environment_id,organization_id,"
                    "reference_id,retrieval_id,doc_id,doc_version,chunk_id,title,section_path,"
                    "locator,locator_label,excerpt,content_hash,source_ref,acl_version,score,"
                    "retrieved_at) VALUES (:environment,:organization,:reference,:retrieval,"
                    ":doc,:version,:chunk,:title,CAST(:section AS jsonb),CAST(:locator AS jsonb),"
                    ":label,:excerpt,:hash,:source,:acl,:score,:now)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "reference": reference_id,
                    "retrieval": retrieval_id,
                    "doc": document["doc_id"],
                    "version": document["published_revision"],
                    "chunk": chunk["chunk_id"],
                    "title": document["title"],
                    "section": _json(section_path),
                    "locator": _json(locator),
                    "label": label,
                    "excerpt": excerpt,
                    "hash": chunk["checksum"],
                    "source": source_ref,
                    "acl": document["published_revision"],
                    "score": score,
                    "now": now,
                },
            )
            citation = CitationView(
                reference_id=reference_id,
                doc_id=document["doc_id"],
                doc_version=str(document["published_revision"]),
                chunk_id=chunk["chunk_id"],
                title=document["title"],
                section_path=section_path,
                locator=locator,
                excerpt=excerpt,
                source_ref=source_ref,
                score=score,
                locator_label=label,
            )
            citations.append(citation)
            results.append(
                RetrievalResultItem(
                    reference_id=reference_id,
                    doc_id=document["doc_id"],
                    doc_version=str(document["published_revision"]),
                    chunk_id=chunk["chunk_id"],
                    title=document["title"],
                    excerpt=excerpt,
                    section_path=section_path,
                    locator=locator,
                    locator_label=label,
                    score=score,
                )
            )
        sufficient = bool(citations)
        status = RetrievalStatus.Completed if sufficient else RetrievalStatus.NoEvidence
        steps.append(
            RetrievalStep(
                name="引用复核",
                status="completed",
                detail="引用版本、分段摘要与当前发布版本一致"
                if sufficient
                else "没有达到证据阈值的当前有效分段",
                at=now,
            )
        )
        answer = self._answer(citations) if (sufficient and generate_answer) else None
        if generate_answer or not sufficient:
            steps.append(
                RetrievalStep(
                    name="有依据回答",
                    status="completed",
                    detail="按引用片段生成回答，停止生成无来源结论"
                    if sufficient
                    else "未生成确定回答，保留未回答状态",
                    at=now,
                )
            )
        view = RetrievalView(
            environment_id=context.environment_id,
            organization_id=context.organization_id,
            retrieval_id=retrieval_id,
            thread_id=thread_id,
            principal_id=context.executor_id,
            question=question,
            status=status,
            answer=answer,
            evidence_sufficient=sufficient,
            top_k=top_k,
            document_id=document_id,
            requested_version=None if doc_version is None else str(doc_version),
            profile_version=PROFILE_VERSION,
            citations=citations,
            results=results,
            steps=steps,
            created_at=now,
            completed_at=now,
            version="1",
        )
        connection.execute(
            text(
                "UPDATE conversation.retrieval SET status=:status,answer=:answer,"
                "evidence_sufficient=:sufficient,citations=CAST(:citations AS jsonb),"
                "results=CAST(:results AS jsonb),steps=CAST(:steps AS jsonb),"
                "completed_at=:now WHERE environment_id=:environment "
                "AND organization_id=:organization AND retrieval_id=:retrieval"
            ),
            {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "retrieval": retrieval_id,
                "status": status.value,
                "answer": answer,
                "sufficient": sufficient,
                "citations": _json([item.model_dump(mode="json") for item in citations]),
                "results": _json([item.model_dump(mode="json") for item in results]),
                "steps": _json([item.model_dump(mode="json") for item in steps]),
                "now": now,
            },
        )
        return view

    def _answer(self, citations: Sequence[CitationView]) -> str:
        lines: list[str] = []
        for index, citation in enumerate(citations[:3], start=1):
            excerpt = " ".join(citation.excerpt.split())
            if len(excerpt) > 240:
                excerpt = excerpt[:237] + "..."
            lines.append(
                f"{index}. {excerpt}（{citation.title} v{citation.doc_version}，"
                f"{citation.locator_label}）"
            )
        return (
            "根据当前授权范围内已发布的资料：\n"
            + "\n".join(lines)
            + "\n以上内容按原文片段引用，请结合资料适用范围和有效期核对。"
        )

    @staticmethod
    def _extract_usage(steps: Sequence[RetrievalStep]) -> ModelUsageSummary | None:
        for step in reversed(steps):
            if step.name == "模型生成与计量" and step.metadata is not None:
                return ModelUsageSummary.model_validate(step.metadata)
        return None

    def _retrieval_view(self, row: RowMapping) -> RetrievalView:
        steps = [RetrievalStep.model_validate(item) for item in row["steps"]]
        return RetrievalView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            retrieval_id=row["retrieval_id"],
            thread_id=row["thread_id"],
            principal_id=row["principal_id"],
            question=row["question"],
            status=RetrievalStatus(row["status"]),
            answer=row["answer"],
            evidence_sufficient=row["evidence_sufficient"],
            top_k=row["top_k"],
            document_id=row["document_id"],
            requested_version=(
                None if row["requested_version"] is None else str(row["requested_version"])
            ),
            profile_version=row["profile_version"],
            citations=[CitationView.model_validate(item) for item in row["citations"]],
            results=[RetrievalResultItem.model_validate(item) for item in row["results"]],
            steps=steps,
            usage=self._extract_usage(steps),
            created_at=_aware(row["created_at"]),
            completed_at=None if row["completed_at"] is None else _aware(row["completed_at"]),
            version=str(row["version"]),
        )

    def create_turn(
        self,
        context: TrustedExecutionContext,
        read_context: TrustedExecutionContext,
        thread_id: UUID,
        body: TurnInput,
        key: str,
    ) -> TurnResult:
        if context.environment_id != read_context.environment_id or (
            context.organization_id != read_context.organization_id
        ):
            raise ConversationFailure(403, "CONVERSATION_SCOPE_CHANGED", "写入与读取范围不一致")
        digest = _digest(
            {"thread_id": str(thread_id), **body.model_dump(mode="json")}
        )
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "create-turn", key, digest)
            if prior is not None:
                return TurnResult.model_validate(prior)
            thread = self._thread_row(connection, context, thread_id, lock=True)
            if thread["status"] != ThreadStatus.Active.value:
                raise ConversationFailure(409, "CONVERSATION_THREAD_ARCHIVED", "会话已经归档")
            if (
                body.expected_thread_version is not None
                and str(thread["version"]) != body.expected_thread_version
            ):
                raise ConversationFailure(409, "CONVERSATION_VERSION_CONFLICT", "会话版本已经变化")
            now = datetime.now(UTC)
            ordinal = int(
                connection.execute(
                    text(
                        "SELECT COALESCE(MAX(ordinal),-1)+1 FROM conversation.message "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND thread_id=:thread"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "thread": thread_id,
                    },
                ).scalar_one()
            )
            user_message_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO conversation.message(environment_id,organization_id,thread_id,"
                    "message_id,ordinal,role,text_content,status,retrieval_id,citations,verified,"
                    "created_at,version) VALUES (:environment,:organization,:thread,:message,"
                    ":ordinal,'User',:text,'Completed',NULL,'[]',true,:now,1)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "thread": thread_id,
                    "message": user_message_id,
                    "ordinal": ordinal,
                    "text": body.question,
                    "now": now,
                },
            )
            retrieval_id = uuid4()
            use_external_model = self.answer_generator is not None
            retrieval = self._retrieve(
                connection,
                read_context,
                retrieval_id=retrieval_id,
                thread_id=thread_id,
                question=body.question,
                top_k=body.top_k,
                document_id=body.document_id,
                doc_version=None if body.doc_version is None else int(body.doc_version),
                now=now,
                generate_answer=not use_external_model,
            )
            if not use_external_model:
                return self._finalize_turn_in_transaction(
                    connection,
                    context,
                    thread=thread,
                    thread_id=thread_id,
                    user_message_id=user_message_id,
                    ordinal=ordinal,
                    body=body,
                    retrieval=retrieval,
                    now=now,
                    key=key,
                    digest=digest,
                )

        generated: GeneratedAnswer | None = None
        if retrieval.evidence_sufficient and self.answer_generator is not None:
            generated = self.answer_generator(read_context, body.question, retrieval.citations)
        completed_at = datetime.now(UTC)
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            thread = self._thread_row(connection, context, thread_id, lock=True)
            if generated is not None:
                usage = generated.usage
                usage_meta: dict[str, str | int | None] = {
                    "run_id": str(usage.run_id),
                    "call_id": str(usage.call_id),
                    "model_version": usage.model_version,
                    "provider_request_id": usage.provider_request_id,
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                    "total_tokens": usage.total_tokens,
                }
                token_text = (
                    f"输入 {usage.input_tokens} / 输出 {usage.output_tokens} / "
                    f"合计 {usage.total_tokens} tokens"
                    if usage.input_tokens is not None and usage.output_tokens is not None
                    else "用量未知"
                )
                steps = [
                    *retrieval.steps,
                    RetrievalStep(
                        name="模型生成与计量",
                        status="completed",
                        detail=f"模型 {usage.model_version} · {token_text} · Run {usage.run_id}",
                        at=completed_at,
                        metadata=usage_meta,
                    ),
                ]
                connection.execute(
                    text(
                        "UPDATE conversation.retrieval SET answer=:answer,"
                        "steps=CAST(:steps AS jsonb),completed_at=:completed_at "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND retrieval_id=:retrieval"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "retrieval": retrieval_id,
                        "answer": generated.text,
                        "steps": _json([item.model_dump(mode="json") for item in steps]),
                        "completed_at": completed_at,
                    },
                )
                retrieval = retrieval.model_copy(
                    update={
                        "answer": generated.text,
                        "steps": steps,
                        "usage": usage,
                        "completed_at": completed_at,
                    }
                )
            return self._finalize_turn_in_transaction(
                connection,
                context,
                thread=thread,
                thread_id=thread_id,
                user_message_id=user_message_id,
                ordinal=ordinal,
                body=body,
                retrieval=retrieval,
                now=completed_at,
                key=key,
                digest=digest,
            )

    def _finalize_turn_in_transaction(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        *,
        thread: RowMapping,
        thread_id: UUID,
        user_message_id: UUID,
        ordinal: int,
        body: TurnInput,
        retrieval: RetrievalView,
        now: datetime,
        key: str,
        digest: str,
    ) -> TurnResult:
            retrieval_id = retrieval.retrieval_id
            assistant_id = uuid4()
            message_status = (
                MessageStatus.Completed
                if retrieval.evidence_sufficient
                else MessageStatus.NoEvidence
            )
            connection.execute(
                text(
                    "INSERT INTO conversation.message(environment_id,organization_id,thread_id,"
                    "message_id,ordinal,role,text_content,status,retrieval_id,citations,verified,"
                    "created_at,version) VALUES (:environment,:organization,:thread,:message,"
                    ":ordinal,'Assistant',:text,:status,:retrieval,CAST(:citations AS jsonb),"
                    ":verified,:now,1)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "thread": thread_id,
                    "message": assistant_id,
                    "ordinal": ordinal + 1,
                    "text": retrieval.answer
                    or "当前没有找到可用于回答的有效资料。请补充问题范围，或转交内容负责人核查。",
                    "status": message_status.value,
                    "retrieval": retrieval_id,
                    "citations": _json(
                        [item.model_dump(mode="json") for item in retrieval.citations]
                    ),
                    "verified": retrieval.evidence_sufficient,
                    "now": now,
                },
            )
            new_version = int(thread["version"]) + 1
            title = str(thread["title"])
            if int(thread["message_count"]) == 0:
                title = body.question.strip()[:28]
            connection.execute(
                text(
                    "UPDATE conversation.thread SET title=:title,capability=:capability,"
                    "message_count=message_count+2,current_retrieval_id=:retrieval,"
                    "updated_at=:now,version=:version WHERE environment_id=:environment "
                    "AND organization_id=:organization AND thread_id=:thread"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "thread": thread_id,
                    "title": title,
                    "capability": body.capability,
                    "retrieval": retrieval_id,
                    "now": now,
                    "version": new_version,
                },
            )
            user_row = connection.execute(
                text(
                    "SELECT * FROM conversation.message WHERE environment_id=:environment "
                    "AND organization_id=:organization AND message_id=:message"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "message": user_message_id,
                },
            ).mappings().one()
            assistant_row = connection.execute(
                text(
                    "SELECT * FROM conversation.message WHERE environment_id=:environment "
                    "AND organization_id=:organization AND message_id=:message"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "message": assistant_id,
                },
            ).mappings().one()
            updated = self._thread_row(connection, context, thread_id)
            result = TurnResult(
                thread=self._thread_view(updated),
                user_message=self._message_view(user_row),
                assistant_message=self._message_view(assistant_row),
                retrieval=retrieval,
            )
            self._audit(
                connection,
                context,
                resource_id=thread_id,
                kind="thread",
                version=new_version,
                operation="conversation.turn.completed",
                evidence=[
                    f"conversation-retrieval:{retrieval_id}",
                    f"conversation-message:{assistant_id}",
                ],
            )
            self._remember(
                connection, context, "create-turn", key, digest, result.model_dump(mode="json")
            )
            return result

    def run_retrieval(
        self,
        context: TrustedExecutionContext,
        body: RetrievalInput,
        key: str,
    ) -> RetrievalView:
        digest = _digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "run-retrieval", key, digest)
            if prior is not None:
                return RetrievalView.model_validate(prior)
            retrieval_id = uuid4()
            now = datetime.now(UTC)
            view = self._retrieve(
                connection,
                context,
                retrieval_id=retrieval_id,
                thread_id=None,
                question=body.query,
                top_k=body.top_k,
                document_id=body.document_id,
                doc_version=None if body.doc_version is None else int(body.doc_version),
                now=now,
            )
            self._audit(
                connection,
                context,
                resource_id=retrieval_id,
                kind="retrieval",
                version=1,
                operation="conversation.retrieval.completed",
                evidence=[
                    f"conversation-document:{body.document_id}" if body.document_id else "conversation-scope"
                ],
            )
            self._remember(
                connection, context, "run-retrieval", key, digest, view.model_dump(mode="json")
            )
            return view

    def list_retrievals(
        self,
        context: TrustedExecutionContext,
        *,
        thread_id: UUID | None,
        document_id: UUID | None,
        cursor: str | None,
        limit: int,
    ) -> RetrievalPage:
        if not 1 <= limit <= MAX_LIMIT:
            raise ConversationFailure(422, "CONVERSATION_INPUT_INVALID", "分页条数超出允许范围")
        offset = _decode_cursor(cursor)
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            parameters: dict[str, Any] = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "principal": context.executor_id,
                "limit": limit + 1,
                "offset": offset,
            }
            filter_sql = ""
            if thread_id is not None:
                filter_sql += " AND thread_id=:thread"
                parameters["thread"] = thread_id
            if document_id is not None:
                filter_sql += " AND document_id=:document"
                parameters["document"] = document_id
            rows = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.retrieval WHERE environment_id=:environment "
                        "AND organization_id=:organization AND principal_id=:principal"
                        + filter_sql
                        + " ORDER BY created_at DESC,retrieval_id LIMIT :limit OFFSET :offset"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
            return RetrievalPage(
                items=[self._retrieval_view(row) for row in rows[:limit]],
                next_cursor=_encode_cursor(offset + limit) if len(rows) > limit else None,
                as_of=datetime.now(UTC),
            )

    def get_retrieval(self, context: TrustedExecutionContext, retrieval_id: UUID) -> RetrievalView:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.retrieval WHERE environment_id=:environment "
                        "AND organization_id=:organization AND retrieval_id=:retrieval "
                        "AND principal_id=:principal"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "retrieval": retrieval_id,
                        "principal": context.executor_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ConversationFailure(404, "CONVERSATION_RETRIEVAL_UNAVAILABLE", "当前范围没有该检索记录")
            return self._retrieval_view(row)

    def cancel_retrieval(
        self,
        context: TrustedExecutionContext,
        retrieval_id: UUID,
        body: CancelRetrievalInput,
    ) -> RetrievalView:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.retrieval WHERE environment_id=:environment "
                        "AND organization_id=:organization AND retrieval_id=:retrieval "
                        "AND principal_id=:principal FOR UPDATE"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "retrieval": retrieval_id,
                        "principal": context.executor_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ConversationFailure(404, "CONVERSATION_RETRIEVAL_UNAVAILABLE", "当前范围没有该检索记录")
            if row["status"] != RetrievalStatus.Waiting.value:
                raise ConversationFailure(409, "CONVERSATION_RETRIEVAL_TERMINAL", "检索已经结束，不能取消")
            now = datetime.now(UTC)
            steps = list(row["steps"])
            steps.append(
                RetrievalStep(
                    name="取消检索",
                    status="completed",
                    detail=body.reason,
                    at=now,
                ).model_dump(mode="json")
            )
            connection.execute(
                text(
                    "UPDATE conversation.retrieval SET status='Cancelled',answer=:answer,"
                    "steps=CAST(:steps AS jsonb),completed_at=:now,version=version+1 "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND retrieval_id=:retrieval"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "retrieval": retrieval_id,
                    "answer": "本次检索已经取消，未生成新的回答。",
                    "steps": _json(steps),
                    "now": now,
                },
            )
            updated = connection.execute(
                text(
                    "SELECT * FROM conversation.retrieval WHERE environment_id=:environment "
                    "AND organization_id=:organization AND retrieval_id=:retrieval"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "retrieval": retrieval_id,
                },
            ).mappings().one()
            self._audit(
                connection,
                context,
                resource_id=retrieval_id,
                kind="retrieval",
                version=int(updated["version"]),
                operation="conversation.retrieval.cancelled",
                evidence=[f"conversation-cancel-reason:{body.reason}"],
            )
            return self._retrieval_view(updated)

    # ------------------------------------------------------------------ 引用

    def _reference_row(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        reference_id: UUID,
    ) -> RowMapping:
        row = (
            connection.execute(
                text(
                    "SELECT r.*,t.principal_id AS retrieval_principal FROM "
                    "conversation.reference r JOIN conversation.retrieval t ON "
                    "t.environment_id=r.environment_id AND t.organization_id=r.organization_id "
                    "AND t.retrieval_id=r.retrieval_id WHERE r.environment_id=:environment "
                    "AND r.organization_id=:organization AND r.reference_id=:reference "
                    "AND t.principal_id=:principal"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "reference": reference_id,
                    "principal": context.executor_id,
                },
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise ConversationFailure(404, "CONVERSATION_REFERENCE_UNAVAILABLE", "当前范围没有该引用")
        return row

    def read_reference(
        self,
        context: TrustedExecutionContext,
        reference_id: UUID,
        *,
        download: bool,
    ) -> ReferenceView:
        action = "knowledge.download" if download else "knowledge.read"
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            reference = self._reference_row(connection, context, reference_id)
            document = (
                connection.execute(
                    text(
                        "SELECT d.*,r.body,r.title AS revision_title FROM knowledge.document d "
                        "JOIN knowledge.document_revision r ON r.environment_id=d.environment_id "
                        "AND r.organization_id=d.organization_id AND r.doc_id=d.doc_id "
                        "AND r.revision=:version WHERE d.environment_id=:environment "
                        "AND d.organization_id=:organization AND d.doc_id=:doc"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "doc": reference["doc_id"],
                        "version": reference["doc_version"],
                    },
                )
                .mappings()
                .one_or_none()
            )
            if document is None:
                raise ConversationFailure(410, "CONVERSATION_REFERENCE_REVOKED", "引用原件已经不可读取")
            if document["status"] in {"Revoked", "Deleted"} or document["deleted_at"] is not None:
                raise ConversationFailure(410, "CONVERSATION_REFERENCE_REVOKED", "引用原件已经停用")
            now = datetime.now(UTC)
            if document["valid_from"] is not None and document["valid_from"] > now:
                raise ConversationFailure(403, "CONVERSATION_REFERENCE_DENIED", "引用原件尚未生效")
            if document["valid_until"] is not None and document["valid_until"] <= now:
                raise ConversationFailure(410, "CONVERSATION_REFERENCE_EXPIRED", "引用原件已经过期")
            if document["classification"] in SENSITIVE_CLASSIFICATIONS:
                raise ConversationFailure(403, "CONVERSATION_REFERENCE_DENIED", "当前岗位不能读取该引用原件")
            current = self.authorize(document["doc_id"], action)
            if current.environment_id != context.environment_id or (
                current.organization_id != context.organization_id
            ):
                raise ConversationFailure(403, "CONVERSATION_SCOPE_CHANGED", "引用读取范围已经变化")
            if download and not document["download_enabled"]:
                raise ConversationFailure(403, "CONVERSATION_DOWNLOAD_DENIED", "该资料未开放下载")
            return ReferenceView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                reference_id=reference["reference_id"],
                doc_id=reference["doc_id"],
                doc_version=str(reference["doc_version"]),
                version=str(document["current_revision"]),
                title=reference["title"],
                category=document["category"],
                source_name=document["source_name"],
                source_version=document["source_version"],
                source_locator=document["source_locator"],
                section_path=[str(item) for item in reference["section_path"]],
                locator=dict(reference["locator"]),
                locator_label=reference["locator_label"],
                excerpt=reference["excerpt"],
                body=document["body"],
                acl_version=str(reference["acl_version"]),
                retrieved_at=_aware(reference["retrieved_at"]),
                effective_from=(
                    None if document["valid_from"] is None else _aware(document["valid_from"])
                ),
                effective_until=(
                    None if document["valid_until"] is None else _aware(document["valid_until"])
                ),
                download_available=document["download_enabled"],
                status="Valid",
            )

    # ------------------------------------------------------------------ 反馈

    def _feedback_view(self, row: RowMapping) -> FeedbackView:
        return FeedbackView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            feedback_id=row["feedback_id"],
            retrieval_id=row["retrieval_id"],
            message_id=row["message_id"],
            principal_id=row["principal_id"],
            decision=FeedbackDecision(row["decision"]),
            status=FeedbackStatus(row["status"]),
            reason=row["reason"],
            created_at=_aware(row["created_at"]),
            closed_at=None if row["closed_at"] is None else _aware(row["closed_at"]),
            closed_by=row["closed_by"],
            close_reason=row["close_reason"],
            version=str(row["version"]),
        )

    def submit_feedback(
        self,
        context: TrustedExecutionContext,
        body: FeedbackInput,
        key: str,
    ) -> FeedbackView:
        digest = _digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "feedback", key, digest)
            if prior is not None:
                return FeedbackView.model_validate(prior)
            message = (
                connection.execute(
                    text(
                        "SELECT m.*,t.principal_id AS thread_principal FROM "
                        "conversation.message m JOIN conversation.thread t ON "
                        "t.environment_id=m.environment_id AND t.organization_id=m.organization_id "
                        "AND t.thread_id=m.thread_id WHERE m.environment_id=:environment "
                        "AND m.organization_id=:organization AND m.message_id=:message "
                        "AND t.principal_id=:principal"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "message": body.message_id,
                        "principal": context.executor_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if message is None or message["role"] != MessageRole.Assistant.value:
                raise ConversationFailure(404, "CONVERSATION_MESSAGE_UNAVAILABLE", "当前范围没有该回答")
            if message["retrieval_id"] is None:
                raise ConversationFailure(409, "CONVERSATION_FEEDBACK_UNAVAILABLE", "该回答没有可反馈的检索记录")
            existing = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.feedback WHERE environment_id=:environment "
                        "AND organization_id=:organization AND principal_id=:principal "
                        "AND message_id=:message FOR UPDATE"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "principal": context.executor_id,
                        "message": body.message_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if existing is not None:
                if existing["decision"] != body.decision.value or existing["reason"] != body.reason:
                    raise ConversationFailure(409, "CONVERSATION_FEEDBACK_CONFLICT", "该回答已经记录其他反馈")
                return self._feedback_view(existing)
            now = datetime.now(UTC)
            feedback_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO conversation.feedback(environment_id,organization_id,"
                    "feedback_id,retrieval_id,message_id,principal_id,decision,status,reason,"
                    "created_at,closed_at,closed_by,close_reason,version) VALUES "
                    "(:environment,:organization,:feedback,:retrieval,:message,:principal,"
                    ":decision,'Open',:reason,:now,NULL,NULL,NULL,1)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "feedback": feedback_id,
                    "retrieval": message["retrieval_id"],
                    "message": body.message_id,
                    "principal": context.executor_id,
                    "decision": body.decision.value,
                    "reason": body.reason,
                    "now": now,
                },
            )
            row = connection.execute(
                text(
                    "SELECT * FROM conversation.feedback WHERE environment_id=:environment "
                    "AND organization_id=:organization AND feedback_id=:feedback"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "feedback": feedback_id,
                },
            ).mappings().one()
            view = self._feedback_view(row)
            self._audit(
                connection,
                context,
                resource_id=feedback_id,
                kind="feedback",
                version=1,
                operation="conversation.feedback.created",
                evidence=[f"conversation-message:{body.message_id}"],
            )
            self._remember(
                connection, context, "feedback", key, digest, view.model_dump(mode="json")
            )
            return view

    def close_feedback(
        self,
        context: TrustedExecutionContext,
        feedback_id: UUID,
        body: FeedbackCloseInput,
    ) -> FeedbackView:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.feedback WHERE environment_id=:environment "
                        "AND organization_id=:organization AND feedback_id=:feedback FOR UPDATE"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "feedback": feedback_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ConversationFailure(404, "CONVERSATION_FEEDBACK_UNAVAILABLE", "当前范围没有该反馈")
            if row["status"] == FeedbackStatus.Closed.value:
                return self._feedback_view(row)
            now = datetime.now(UTC)
            connection.execute(
                text(
                    "UPDATE conversation.feedback SET status='Closed',closed_at=:now,"
                    "closed_by=:principal,close_reason=:reason,version=version+1 "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND feedback_id=:feedback"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "feedback": feedback_id,
                    "principal": context.executor_id,
                    "reason": body.reason,
                    "now": now,
                },
            )
            updated = connection.execute(
                text(
                    "SELECT * FROM conversation.feedback WHERE environment_id=:environment "
                    "AND organization_id=:organization AND feedback_id=:feedback"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "feedback": feedback_id,
                },
            ).mappings().one()
            self._audit(
                connection,
                context,
                resource_id=feedback_id,
                kind="feedback",
                version=int(updated["version"]),
                operation="conversation.feedback.closed",
                evidence=[f"conversation-feedback-close:{body.reason}"],
            )
            return self._feedback_view(updated)

    # ------------------------------------------------------------------ 转交

    def _recipients(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
    ) -> list[HandoffRecipientView]:
        now = datetime.now(UTC)
        rows = (
            connection.execute(
                text(
                    "SELECT p.principal_id,p.display_name,m.position_id,m.membership_id "
                    "FROM identity.principal p JOIN identity.membership m ON "
                    "m.environment_id=p.environment_id AND m.principal_id=p.principal_id "
                    "WHERE p.environment_id=:environment AND m.organization_id=:organization "
                    "AND p.enabled=true AND p.status='Active' AND p.kind='EMPLOYEE' "
                    "AND m.valid_from<=:now AND (m.valid_until IS NULL OR m.valid_until>:now) "
                    "AND p.principal_id<>:principal "
                    "ORDER BY p.display_name,p.principal_id,m.valid_from DESC"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "principal": context.executor_id,
                    "now": now,
                },
            )
            .mappings()
            .all()
        )
        unique: dict[UUID, HandoffRecipientView] = {}
        for row in rows:
            unique.setdefault(
                row["principal_id"],
                HandoffRecipientView(
                    principal_id=row["principal_id"],
                    display_name=row["display_name"],
                    position_id=row["position_id"],
                    membership_id=row["membership_id"],
                ),
            )
        return list(unique.values())

    def handoff_recipients(
        self, context: TrustedExecutionContext
    ) -> HandoffRecipientPage:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            return HandoffRecipientPage(
                items=self._recipients(connection, context), as_of=datetime.now(UTC)
            )

    def _handoff_view(self, row: RowMapping) -> HandoffView:
        return HandoffView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            handoff_id=row["handoff_id"],
            thread_id=row["thread_id"],
            retrieval_id=row["retrieval_id"],
            sender_id=row["sender_id"],
            receiver_id=row["receiver_id"],
            receiver_name=row["receiver_name"],
            receiver_role=row["receiver_role"],
            reason=row["reason"],
            deadline_at=_aware(row["deadline_at"]),
            status=HandoffStatus(row["status"]),
            accepted_at=None if row["accepted_at"] is None else _aware(row["accepted_at"]),
            returned_at=None if row["returned_at"] is None else _aware(row["returned_at"]),
            decision_reason=row["decision_reason"],
            created_at=_aware(row["created_at"]),
            updated_at=_aware(row["updated_at"]),
            version=str(row["version"]),
        )

    def create_handoff(
        self,
        context: TrustedExecutionContext,
        body: HandoffCreateInput,
        key: str,
    ) -> HandoffView:
        digest = _digest(body.model_dump(mode="json"))
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            prior = self._idempotent(connection, context, "create-handoff", key, digest)
            if prior is not None:
                return HandoffView.model_validate(prior)
            retrieval = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.retrieval WHERE environment_id=:environment "
                        "AND organization_id=:organization AND retrieval_id=:retrieval "
                        "AND principal_id=:principal"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "retrieval": body.retrieval_id,
                        "principal": context.executor_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if retrieval is None:
                raise ConversationFailure(404, "CONVERSATION_RETRIEVAL_UNAVAILABLE", "当前范围没有该检索记录")
            if retrieval["thread_id"] is None:
                raise ConversationFailure(409, "CONVERSATION_HANDOFF_SOURCE_INVALID", "只有会话中的回答可以转交")
            recipients = {item.principal_id: item for item in self._recipients(connection, context)}
            receiver = recipients.get(body.receiver_id)
            if receiver is None:
                raise ConversationFailure(403, "CONVERSATION_RECEIVER_UNAVAILABLE", "接收人当前不在本组织岗位范围")
            if body.deadline_at.astimezone(UTC) <= datetime.now(UTC):
                raise ConversationFailure(422, "CONVERSATION_INPUT_INVALID", "处理期限必须晚于当前时点")
            now = datetime.now(UTC)
            handoff_id = uuid4()
            connection.execute(
                text(
                    "INSERT INTO conversation.handoff(environment_id,organization_id,handoff_id,"
                    "thread_id,retrieval_id,sender_id,receiver_id,receiver_name,receiver_role,"
                    "reason,deadline_at,status,accepted_at,returned_at,decision_reason,"
                    "created_at,updated_at,version) VALUES "
                    "(:environment,:organization,:handoff,:thread,:retrieval,:sender,:receiver,"
                    ":receiver_name,:receiver_role,:reason,:deadline,'AwaitingReceipt',NULL,NULL,"
                    "NULL,:now,:now,1)"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "handoff": handoff_id,
                    "thread": retrieval["thread_id"],
                    "retrieval": body.retrieval_id,
                    "sender": context.executor_id,
                    "receiver": body.receiver_id,
                    "receiver_name": receiver.display_name,
                    "receiver_role": body.receiver_role,
                    "reason": body.reason,
                    "deadline": body.deadline_at.astimezone(UTC),
                    "now": now,
                },
            )
            row = connection.execute(
                text(
                    "SELECT * FROM conversation.handoff WHERE environment_id=:environment "
                    "AND organization_id=:organization AND handoff_id=:handoff"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "handoff": handoff_id,
                },
            ).mappings().one()
            view = self._handoff_view(row)
            self._audit(
                connection,
                context,
                resource_id=handoff_id,
                kind="handoff",
                version=1,
                operation="conversation.handoff.created",
                evidence=[
                    f"conversation-retrieval:{body.retrieval_id}",
                    f"conversation-receiver:{body.receiver_id}",
                ],
            )
            self._remember(
                connection, context, "create-handoff", key, digest, view.model_dump(mode="json")
            )
            return view

    def list_handoffs(
        self,
        context: TrustedExecutionContext,
        *,
        view: str,
        status: str | None,
        cursor: str | None,
        limit: int,
    ) -> HandoffPage:
        if view not in {"recipient", "sender"}:
            raise ConversationFailure(422, "CONVERSATION_INPUT_INVALID", "转交视图无效")
        offset = _decode_cursor(cursor)
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            parameters: dict[str, Any] = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "principal": context.executor_id,
                "limit": limit + 1,
                "offset": offset,
            }
            side = "receiver_id" if view == "recipient" else "sender_id"
            filter_sql = ""
            if status:
                filter_sql = " AND status=:status"
                parameters["status"] = status
            rows = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.handoff WHERE environment_id=:environment "
                        "AND organization_id=:organization AND "
                        + side
                        + "=:principal"
                        + filter_sql
                        + " ORDER BY updated_at DESC,handoff_id LIMIT :limit OFFSET :offset"
                    ),
                    parameters,
                )
                .mappings()
                .all()
            )
            return HandoffPage(
                items=[self._handoff_view(row) for row in rows[:limit]],
                next_cursor=_encode_cursor(offset + limit) if len(rows) > limit else None,
                as_of=datetime.now(UTC),
            )

    def get_handoff(self, context: TrustedExecutionContext, handoff_id: UUID) -> HandoffView:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.handoff WHERE environment_id=:environment "
                        "AND organization_id=:organization AND handoff_id=:handoff "
                        "AND (sender_id=:principal OR receiver_id=:principal)"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "handoff": handoff_id,
                        "principal": context.executor_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ConversationFailure(404, "CONVERSATION_HANDOFF_UNAVAILABLE", "当前范围没有该转交记录")
            return self._handoff_view(row)

    def decide_handoff(
        self,
        context: TrustedExecutionContext,
        handoff_id: UUID,
        body: HandoffActionInput,
        *,
        accept: bool,
    ) -> HandoffView:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.handoff WHERE environment_id=:environment "
                        "AND organization_id=:organization AND handoff_id=:handoff FOR UPDATE"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "handoff": handoff_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ConversationFailure(404, "CONVERSATION_HANDOFF_UNAVAILABLE", "当前范围没有该转交记录")
            if row["receiver_id"] != context.executor_id:
                raise ConversationFailure(403, "CONVERSATION_HANDOFF_DENIED", "只有接收人可以确认或退回")
            if str(row["version"]) != body.expected_version:
                raise ConversationFailure(409, "CONVERSATION_VERSION_CONFLICT", "转交版本已经变化")
            if row["status"] != HandoffStatus.AwaitingReceipt.value:
                raise ConversationFailure(409, "CONVERSATION_HANDOFF_TERMINAL", "转交已经处理")
            now = datetime.now(UTC)
            status = HandoffStatus.Accepted if accept else HandoffStatus.Returned
            connection.execute(
                text(
                    "UPDATE conversation.handoff SET status=:status,"
                    "accepted_at=CASE WHEN :accept THEN :now ELSE accepted_at END,"
                    "returned_at=CASE WHEN :accept THEN returned_at ELSE :now END,"
                    "decision_reason=:reason,updated_at=:now,version=version+1 "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND handoff_id=:handoff"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "handoff": handoff_id,
                    "status": status.value,
                    "accept": accept,
                    "reason": body.reason,
                    "now": now,
                },
            )
            updated = connection.execute(
                text(
                    "SELECT * FROM conversation.handoff WHERE environment_id=:environment "
                    "AND organization_id=:organization AND handoff_id=:handoff"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "handoff": handoff_id,
                },
            ).mappings().one()
            self._audit(
                connection,
                context,
                resource_id=handoff_id,
                kind="handoff",
                version=int(updated["version"]),
                operation="conversation.handoff.accepted"
                if accept
                else "conversation.handoff.returned",
                evidence=[f"conversation-handoff-decision:{body.reason}"],
            )
            return self._handoff_view(updated)

    def complete_handoff(
        self,
        context: TrustedExecutionContext,
        handoff_id: UUID,
        body: HandoffActionInput,
    ) -> HandoffView:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            row = (
                connection.execute(
                    text(
                        "SELECT * FROM conversation.handoff WHERE environment_id=:environment "
                        "AND organization_id=:organization AND handoff_id=:handoff FOR UPDATE"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "handoff": handoff_id,
                    },
                )
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise ConversationFailure(404, "CONVERSATION_HANDOFF_UNAVAILABLE", "当前范围没有该转交记录")
            if row["sender_id"] != context.executor_id:
                raise ConversationFailure(403, "CONVERSATION_HANDOFF_DENIED", "只有发起人可以完成转交")
            if str(row["version"]) != body.expected_version:
                raise ConversationFailure(409, "CONVERSATION_VERSION_CONFLICT", "转交版本已经变化")
            if row["status"] != HandoffStatus.Accepted.value:
                raise ConversationFailure(409, "CONVERSATION_HANDOFF_TERMINAL", "转交当前不能完成")
            now = datetime.now(UTC)
            connection.execute(
                text(
                    "UPDATE conversation.handoff SET status='Completed',decision_reason=:reason,"
                    "updated_at=:now,version=version+1 WHERE environment_id=:environment "
                    "AND organization_id=:organization AND handoff_id=:handoff"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "handoff": handoff_id,
                    "reason": body.reason,
                    "now": now,
                },
            )
            updated = connection.execute(
                text(
                    "SELECT * FROM conversation.handoff WHERE environment_id=:environment "
                    "AND organization_id=:organization AND handoff_id=:handoff"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "handoff": handoff_id,
                },
            ).mappings().one()
            self._audit(
                connection,
                context,
                resource_id=handoff_id,
                kind="handoff",
                version=int(updated["version"]),
                operation="conversation.handoff.completed",
                evidence=[f"conversation-handoff-completion:{body.reason}"],
            )
            return self._handoff_view(updated)

    # ------------------------------------------------------------------ 来源与搜索

    def list_sources(self, context: TrustedExecutionContext) -> SourcePage:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            rows = self._document_rows(
                connection, context, document_id=None, doc_version=None
            )
            return SourcePage(
                items=[
                    SourceView(
                        doc_id=row["doc_id"],
                        title=row["title"],
                        category=row["category"],
                        department_label=row["department_label"],
                        published_version=str(row["published_revision"]),
                        source_name=row["source_name"],
                        source_version=row["source_version"],
                        effective_from=(
                            None if row["valid_from"] is None else _aware(row["valid_from"])
                        ),
                        effective_until=(
                            None if row["valid_until"] is None else _aware(row["valid_until"])
                        ),
                    )
                    for row in rows
                ],
                as_of=datetime.now(UTC),
            )

    def search(self, context: TrustedExecutionContext, query: str, limit: int) -> SearchPage:
        if not 1 <= limit <= 50:
            raise ConversationFailure(422, "CONVERSATION_INPUT_INVALID", "搜索条数超出允许范围")
        pattern = f"%{_escape(query)}%"
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            documents = self._document_rows(
                connection, context, document_id=None, doc_version=None
            )
            hits: list[SearchHit] = []
            for row in documents:
                if query.lower() in (str(row["title"]) + "\n" + str(row["body"])).lower():
                    hits.append(
                        SearchHit(
                            kind=SearchHitKind.Knowledge,
                            object_id=row["doc_id"],
                            title=row["title"],
                            detail=f"{row['category']} · v{row['published_revision']}",
                            href=f"/K10?document={row['doc_id']}",
                        )
                    )
            threads = (
                connection.execute(
                    text(
                        "SELECT thread_id,title,capability,updated_at FROM conversation.thread "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND principal_id=:principal AND title ILIKE :pattern ESCAPE '\\' "
                        "ORDER BY updated_at DESC LIMIT :limit"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "principal": context.executor_id,
                        "pattern": pattern,
                        "limit": limit,
                    },
                )
                .mappings()
                .all()
            )
            for row in threads:
                hits.append(
                    SearchHit(
                        kind=SearchHitKind.Thread,
                        object_id=row["thread_id"],
                        title=row["title"],
                        detail=f"会话 · {row['capability']}",
                        href=f"/W03?thread={row['thread_id']}",
                    )
                )
            retrievals = (
                connection.execute(
                    text(
                        "SELECT retrieval_id,question,status,created_at FROM conversation.retrieval "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND principal_id=:principal AND (question ILIKE :pattern ESCAPE '\\' "
                        "OR answer ILIKE :pattern ESCAPE '\\') "
                        "ORDER BY created_at DESC LIMIT :limit"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "principal": context.executor_id,
                        "pattern": pattern,
                        "limit": limit,
                    },
                )
                .mappings()
                .all()
            )
            for row in retrievals:
                hits.append(
                    SearchHit(
                        kind=SearchHitKind.Retrieval,
                        object_id=row["retrieval_id"],
                        title=row["question"],
                        detail=f"检索 · {row['status']}",
                        href=f"/K13?retrieval={row['retrieval_id']}",
                    )
                )
            handoffs = (
                connection.execute(
                    text(
                        "SELECT handoff_id,reason,status,receiver_name FROM conversation.handoff "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND (sender_id=:principal OR receiver_id=:principal) "
                        "AND reason ILIKE :pattern ESCAPE '\\' "
                        "ORDER BY updated_at DESC LIMIT :limit"
                    ),
                    {
                        "environment": context.environment_id,
                        "organization": context.organization_id,
                        "principal": context.executor_id,
                        "pattern": pattern,
                        "limit": limit,
                    },
                )
                .mappings()
                .all()
            )
            for row in handoffs:
                hits.append(
                    SearchHit(
                        kind=SearchHitKind.Handoff,
                        object_id=row["handoff_id"],
                        title=row["reason"][:120],
                        detail=f"转交 · {row['receiver_name']} · {row['status']}",
                        href=f"/W05?handoff={row['handoff_id']}",
                    )
                )
            return SearchPage(query=query, items=hits[:limit], as_of=datetime.now(UTC))

    def summary(self, context: TrustedExecutionContext) -> ConversationSummary:
        with self.engine.begin() as connection:
            self._set_scope(connection, context)
            parameters = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "principal": context.executor_id,
            }
            threads = connection.execute(
                text(
                    "SELECT count(*) FROM conversation.thread WHERE environment_id=:environment "
                    "AND organization_id=:organization AND principal_id=:principal"
                ),
                parameters,
            ).scalar_one()
            messages = connection.execute(
                text(
                    "SELECT count(*) FROM conversation.message m JOIN conversation.thread t ON "
                    "t.environment_id=m.environment_id AND t.organization_id=m.organization_id "
                    "AND t.thread_id=m.thread_id WHERE m.environment_id=:environment "
                    "AND m.organization_id=:organization AND t.principal_id=:principal"
                ),
                parameters,
            ).scalar_one()
            retrievals = connection.execute(
                text(
                    "SELECT count(*) FROM conversation.retrieval WHERE environment_id=:environment "
                    "AND organization_id=:organization AND principal_id=:principal"
                ),
                parameters,
            ).scalar_one()
            handoffs = connection.execute(
                text(
                    "SELECT count(*) FROM conversation.handoff WHERE environment_id=:environment "
                    "AND organization_id=:organization AND (sender_id=:principal OR receiver_id=:principal)"
                ),
                parameters,
            ).scalar_one()
            feedback = connection.execute(
                text(
                    "SELECT count(*) FROM conversation.feedback WHERE environment_id=:environment "
                    "AND organization_id=:organization AND principal_id=:principal"
                ),
                parameters,
            ).scalar_one()
            return ConversationSummary(
                threads=int(threads),
                messages=int(messages),
                retrievals=int(retrievals),
                handoffs=int(handoffs),
                feedback=int(feedback),
                as_of=datetime.now(UTC),
            )
