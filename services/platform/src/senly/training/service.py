from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection, Engine

from senly.contracts.governance_models import EvidenceRef, IntegrityState, Outcome
from senly.contracts.signing import parameter_digest
from senly.governance.audit import AuditEventDraft, AuditStore
from senly.identity.models import TrustedExecutionContext
from senly.identity.organizations import RetentionPolicySource
from senly.training import store
from senly.training.models import (
    ATTEMPT_STATE_LABELS,
    COURSE_STATUS_LABELS,
    ENROLLMENT_STATE_LABELS,
    AttemptInput,
    AttemptPage,
    AttemptState,
    AttemptView,
    Chapter,
    ChapterView,
    CourseExplainInput,
    CourseExplainView,
    CoursePage,
    CourseStatus,
    CourseSummaryView,
    CourseView,
    EnrollmentState,
    EnrollmentView,
    ExamQuestionView,
    ExamView,
    PassRule,
    ProgressInput,
    Question,
    ScoreBasisView,
)

PrincipalPosition = Callable[[UUID], str | None]
TutorAdvisor = Callable[[TrustedExecutionContext, CourseView, str], dict[str, Any]]


class TrainingFailure(Exception):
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
    return value.astimezone(UTC) if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _question_bank(value: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in value]


def _chapters(value: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in value]


class Training:
    def __init__(
        self,
        engine: Engine,
        audit: AuditStore,
        policies: RetentionPolicySource,
        *,
        position_of: PrincipalPosition | None = None,
        tutor_advisor: TutorAdvisor | None = None,
    ) -> None:
        self.engine = engine
        self.audit = audit
        self.policies = policies
        self.position_of = position_of
        self.tutor_advisor = tutor_advisor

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
            raise TrainingFailure(503, "AUDIT_POLICY_UNAVAILABLE", "当前审计保留政策无效")
        return policy

    def _lock_write(self, connection: Connection, scope: dict[str, str]) -> None:
        key = f"training:write:{scope['environment']}:{scope['organization']}"
        connection.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key}
        )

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
        outcome: Outcome = Outcome.Succeeded,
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
                outcome=outcome,
                evidence_refs=[EvidenceRef(root=root) for root in roots],
                retention_policy_id=policy.retention_policy_id,
                correction_of=None,
                correction_reason=None,
                integrity_state=IntegrityState.Complete,
            ),
        )

    def _require_action(self, context: TrustedExecutionContext, action: str) -> None:
        if context.action != action:
            raise TrainingFailure(403, "TRAINING_SCOPE_DENIED", "当前请求超出授权动作")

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
        response = dict(row["response"])
        if (
            response.get("principal_id") != str(context.executor_id)
            or row["parameter_hash"] != digest
        ):
            raise TrainingFailure(409, "IDEMPOTENCY_KEY_REUSED", "重复请求的内容已经变化")
        return response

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

    def _principal_position(self, principal_id: UUID) -> str | None:
        if self.position_of is None:
            return None
        return self.position_of(principal_id)

    def _course_row(self, connection: Connection, scope: dict[str, str], course_id: UUID) -> Any:
        row = (
            connection.execute(
                select(store.course).where(
                    store.course.c.environment_id == scope["environment"],
                    store.course.c.organization_id == scope["organization"],
                    store.course.c.course_id == str(course_id),
                )
            )
            .mappings()
            .one_or_none()
        )
        if row is None:
            raise TrainingFailure(404, "COURSE_UNAVAILABLE", "当前范围没有对应课程")
        return row

    def _enrollment_row(
        self,
        connection: Connection,
        scope: dict[str, str],
        course_id: UUID,
        principal_id: UUID,
    ) -> Any:
        return (
            connection.execute(
                select(store.enrollment).where(
                    store.enrollment.c.environment_id == scope["environment"],
                    store.enrollment.c.organization_id == scope["organization"],
                    store.enrollment.c.course_id == str(course_id),
                    store.enrollment.c.principal_id == str(principal_id),
                )
            )
            .mappings()
            .one_or_none()
        )

    def _guard_course(self, context: TrustedExecutionContext, course: Any) -> None:
        if CourseStatus(course["status"]) is not CourseStatus.PUBLISHED:
            raise TrainingFailure(422, "COURSE_NOT_PUBLISHED", "课程未发布，不能进行学习或考核")
        position = self._principal_position(context.executor_id)
        if position is not None and course["position"] != position:
            raise TrainingFailure(403, "COURSE_POSITION_DENIED", "当前岗位没有该课程的授权")

    def _summary(self, row: Any, enrollment_row: Any) -> CourseSummaryView:
        state = enrollment_row["state"] if enrollment_row is not None else None
        label = ENROLLMENT_STATE_LABELS[EnrollmentState(state)] if state is not None else None
        progress = enrollment_row["progress"] if enrollment_row is not None else None
        published = CourseStatus(row["status"]) is CourseStatus.PUBLISHED
        return CourseSummaryView(
            course_id=UUID(row["course_id"]),
            course_number=row["course_number"],
            title=row["title"],
            position=row["position"],
            chapter_count=row["chapter_count"],
            syllabus_version=row["syllabus_version"],
            status=row["status"],
            status_label=COURSE_STATUS_LABELS[CourseStatus(row["status"])],
            enrollment_state=state,
            enrollment_label=label,
            progress=progress,
            can_learn=published,
            can_exam=published and bool(row["question_bank"]),
        )

    def list_courses(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        position: str | None,
        query: str | None,
        cursor: str | None,
        limit: int,
    ) -> CoursePage:
        self._require_action(context, "training.course.read")
        offset = int(cursor) if cursor is not None else 0
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            conditions = [
                store.course.c.environment_id == scope["environment"],
                store.course.c.organization_id == scope["organization"],
                store.course.c.status == CourseStatus.PUBLISHED.value,
            ]
            assigned_position = self._principal_position(context.executor_id)
            if assigned_position is not None:
                conditions.append(store.course.c.position == assigned_position)
            if status in {item.value for item in EnrollmentState}:
                state = select(store.enrollment.c.enrollment_id).where(
                    store.enrollment.c.environment_id == scope["environment"],
                    store.enrollment.c.organization_id == scope["organization"],
                    store.enrollment.c.course_id == store.course.c.course_id,
                    store.enrollment.c.principal_id == str(context.executor_id),
                    store.enrollment.c.state == status,
                )
                conditions.append(state.exists())
            elif status is not None:
                conditions.append(store.course.c.status == status)
            if position is not None:
                conditions.append(store.course.c.position == position)
            if query:
                pattern = f"%{query}%"
                conditions.append(
                    store.course.c.title.ilike(pattern)
                    | store.course.c.position.ilike(pattern)
                    | store.course.c.course_number.ilike(pattern)
                )
            total = int(
                connection.execute(
                    select(func.count()).select_from(store.course).where(*conditions)
                ).scalar_one()
            )
            rows = (
                connection.execute(
                    select(store.course)
                    .where(*conditions)
                    .order_by(store.course.c.course_number)
                    .offset(offset)
                    .limit(limit + 1)
                )
                .mappings()
                .all()
            )
            has_more = len(rows) > limit
            rows = rows[:limit]
            principal = str(context.executor_id)
            enrollment_rows: dict[str, Any] = {}
            if rows:
                course_ids = [row["course_id"] for row in rows]
                enrollments = (
                    connection.execute(
                        select(store.enrollment).where(
                            store.enrollment.c.environment_id == scope["environment"],
                            store.enrollment.c.organization_id == scope["organization"],
                            store.enrollment.c.principal_id == principal,
                            store.enrollment.c.course_id.in_(course_ids),
                        )
                    )
                    .mappings()
                    .all()
                )
                enrollment_rows = {item["course_id"]: item for item in enrollments}
            items = [
                self._summary(row, enrollment_rows.get(row["course_id"])) for row in rows
            ]
            return CoursePage(
                items=items,
                next_cursor=str(offset + len(rows)) if has_more else None,
                total=total,
                as_of=datetime.now(UTC),
            )

    def get_course(self, context: TrustedExecutionContext, course_id: UUID) -> CourseView:
        self._require_action(context, "training.course.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._course_row(connection, scope, course_id)
            self._guard_course(context, row)
            enrollment_row = self._enrollment_row(connection, scope, course_id, context.executor_id)
            completed: list[int] = (
                [int(item) for item in enrollment_row["completed_chapters"]]
                if enrollment_row is not None
                else []
            )
            chapters = [
                ChapterView(
                    index=int(item["index"]),
                    title=str(item["title"]),
                    content=str(item["content"]),
                    completed=int(item["index"]) in completed,
                )
                for item in _chapters(row["chapters"])
            ]
            enrollment_view = None
            if enrollment_row is not None:
                enrollment_view = EnrollmentView(
                    environment_id=UUID(enrollment_row["environment_id"]),
                    organization_id=UUID(enrollment_row["organization_id"]),
                    enrollment_id=UUID(enrollment_row["enrollment_id"]),
                    course_id=UUID(enrollment_row["course_id"]),
                    principal_id=UUID(enrollment_row["principal_id"]),
                    position=enrollment_row["position"],
                    progress=enrollment_row["progress"],
                    state=enrollment_row["state"],
                    state_label=ENROLLMENT_STATE_LABELS[
                        EnrollmentState(enrollment_row["state"])
                    ],
                    completed_chapters=completed,
                    version=str(enrollment_row["version"]),
                    updated_at=_utc(enrollment_row["updated_at"]),
                )
            published = CourseStatus(row["status"]) is CourseStatus.PUBLISHED
            return CourseView(
                course_id=UUID(row["course_id"]),
                course_number=row["course_number"],
                title=row["title"],
                position=row["position"],
                syllabus_version=row["syllabus_version"],
                status=row["status"],
                status_label=COURSE_STATUS_LABELS[CourseStatus(row["status"])],
                chapters=chapters,
                enrollment=enrollment_view,
                latest_attempt_id=self._latest_attempt_id(connection, scope, course_id, context),
                can_learn=published,
                can_exam=published and bool(row["question_bank"]),
            )

    def save_progress(
        self,
        context: TrustedExecutionContext,
        course_id: UUID,
        body: ProgressInput,
        key: str,
    ) -> EnrollmentView:
        self._require_action(context, "training.progress.write")
        digest = _digest({"course_id": str(course_id), **body.model_dump()})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            self._lock_write(connection, scope)
            row = self._course_row(connection, scope, course_id)
            self._guard_course(context, row)
            replay = self._replay(connection, context, "progress.save", key, digest)
            if replay is not None:
                return EnrollmentView.model_validate(replay)
            chapter_count = int(row["chapter_count"])
            completed = sorted(
                {int(index) for index in body.completed_chapters if 0 <= int(index) < chapter_count}
            )
            progress = int(round(len(completed) / chapter_count * 100)) if chapter_count else 0
            enrollment_row = self._enrollment_row(connection, scope, course_id, context.executor_id)
            now = datetime.now(UTC)
            position = row["position"]
            if enrollment_row is None:
                state = (
                    EnrollmentState.PENDING_EXAM
                    if body.intent == "complete" and progress >= 100
                    else EnrollmentState.LEARNING
                )
                enrollment_id = str(store.new_id())
                version = 1
                connection.execute(
                    store.enrollment.insert().values(
                        environment_id=scope["environment"],
                        organization_id=scope["organization"],
                        enrollment_id=enrollment_id,
                        course_id=str(course_id),
                        principal_id=str(context.executor_id),
                        position=position,
                        progress=progress,
                        state=state.value,
                        completed_chapters=completed,
                        version=version,
                        created_at=now,
                        created_by=str(context.executor_id),
                        updated_at=now,
                    )
                )
            else:
                if enrollment_row["state"] == EnrollmentState.COMPLETED and progress == 100:
                    state = EnrollmentState.COMPLETED
                elif body.intent == "complete" and progress >= 100:
                    state = EnrollmentState.PENDING_EXAM
                else:
                    state = EnrollmentState.LEARNING
                enrollment_id = enrollment_row["enrollment_id"]
                version = int(enrollment_row["version"]) + 1
                connection.execute(
                    store.enrollment.update()
                    .where(
                        store.enrollment.c.environment_id == scope["environment"],
                        store.enrollment.c.organization_id == scope["organization"],
                        store.enrollment.c.enrollment_id == enrollment_id,
                    )
                    .values(
                        progress=progress,
                        state=state.value,
                        completed_chapters=completed,
                        version=version,
                        updated_at=now,
                    )
                )
            view = EnrollmentView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                enrollment_id=UUID(enrollment_id),
                course_id=course_id,
                principal_id=context.executor_id,
                position=position,
                progress=progress,
                state=state.value,
                state_label=ENROLLMENT_STATE_LABELS[state],
                completed_chapters=completed,
                version=str(version),
                updated_at=now,
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(enrollment_id),
                event_type="training.enrollment.progress",
                object_ref=f"training.enrollment:{enrollment_id}",
                object_version=version,
                evidence=[str(course_id), str(context.executor_id)],
            )
            self._remember(
                connection,
                context,
                operation="progress.save",
                key=key,
                digest=digest,
                resource_id=enrollment_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def get_exam(self, context: TrustedExecutionContext, course_id: UUID) -> ExamView:
        self._require_action(context, "training.course.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._course_row(connection, scope, course_id)
            self._guard_course(context, row)
            question_bank = _question_bank(row["question_bank"])
            if not question_bank:
                raise TrainingFailure(422, "QUESTION_BANK_UNAVAILABLE", "题库未审核或尚未发布")
            questions = [
                ExamQuestionView(
                    index=int(item["index"]),
                    question=str(item["question"]),
                    options=[str(option) for option in item["options"]],
                )
                for item in question_bank
            ]
            return ExamView(
                course_id=UUID(row["course_id"]),
                course_number=row["course_number"],
                title=row["title"],
                question_bank_version=row["syllabus_version"],
                questions=questions,
                can_submit=True,
                latest_attempt_id=self._latest_attempt_id(connection, scope, course_id, context),
            )

    def submit_attempt(
        self,
        context: TrustedExecutionContext,
        course_id: UUID,
        body: AttemptInput,
        key: str,
    ) -> AttemptView:
        self._require_action(context, "training.attempt.submit")
        digest = _digest({"course_id": str(course_id), **body.model_dump()})
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            self._lock_write(connection, scope)
            row = self._course_row(connection, scope, course_id)
            self._guard_course(context, row)
            replay = self._replay(connection, context, "attempt.submit", key, digest)
            if replay is not None:
                return AttemptView.model_validate(replay)
            question_bank = _question_bank(row["question_bank"])
            if not question_bank:
                raise TrainingFailure(422, "QUESTION_BANK_UNAVAILABLE", "题库未审核或尚未发布")
            if body.question_bank_version != row["syllabus_version"]:
                raise TrainingFailure(
                    409, "QUESTION_BANK_VERSION_STALE", "题库版本已经变化，请重新获取考核"
                )
            questions: dict[int, dict[str, Any]] = {
                int(item["index"]): item for item in question_bank
            }
            for answer in body.answers:
                if answer.question_index not in questions:
                    raise TrainingFailure(422, "QUESTION_INDEX_INVALID", "答题项不属于当前题库")
                if answer.answer not in questions[answer.question_index]["options"]:
                    raise TrainingFailure(422, "ANSWER_OPTION_INVALID", "答案不属于当前题目的选项")
            if len(body.answers) != len(questions):
                raise TrainingFailure(422, "ATTEMPT_INCOMPLETE", "请完成当前题库的全部题目")
            pass_rule = PassRule.model_validate(row["pass_rule"])
            now = datetime.now(UTC)
            score_basis: list[dict[str, Any]] = []
            correct = 0
            for answer in body.answers:
                question = questions[answer.question_index]
                matched = answer.answer == str(question["answer"])
                if matched:
                    correct += 1
                score_basis.append(
                    {
                        "question_index": answer.question_index,
                        "question": str(question["question"]),
                        "your_answer": answer.answer,
                        "correct_answer": str(question["answer"]),
                        "basis": str(question["basis"]),
                        "correct": matched,
                    }
                )
            score = int(round(correct / len(questions) * 100)) if questions else 0
            passed = score >= pass_rule.pass_score
            state = AttemptState.SCORED if passed else AttemptState.RETRAINING
            retraining = None if passed else pass_rule.retraining_requirement
            attempt_id = str(store.new_id())
            enrollment_id = self._record_enrollment_score(connection, scope, context, row, passed)
            attempt_number = _attempt_number(connection, scope)
            version = 1
            connection.execute(
                store.attempt.insert().values(
                    environment_id=scope["environment"],
                    organization_id=scope["organization"],
                    attempt_id=attempt_id,
                    attempt_number=attempt_number,
                    enrollment_id=enrollment_id,
                    course_id=str(course_id),
                    principal_id=str(context.executor_id),
                    question_bank_version=body.question_bank_version,
                    answers=[item.model_dump() for item in body.answers],
                    score=score,
                    score_state="Scored",
                    state=state.value,
                    score_basis=score_basis,
                    retraining_requirement=retraining,
                    pass_score=pass_rule.pass_score,
                    passed="true" if passed else "false",
                    idempotency_key=key,
                    submitted_at=now,
                    scored_at=now,
                    version=version,
                    created_at=now,
                    created_by=str(context.executor_id),
                    updated_at=now,
                )
            )
            view = AttemptView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                attempt_id=UUID(attempt_id),
                attempt_number=attempt_number,
                course_id=course_id,
                principal_id=context.executor_id,
                question_bank_version=body.question_bank_version,
                score=score,
                pass_score=pass_rule.pass_score,
                passed=passed,
                state=state.value,
                state_label=ATTEMPT_STATE_LABELS[state],
                score_basis=[ScoreBasisView.model_validate(item) for item in score_basis],
                retraining_requirement=retraining,
                version=str(version),
                submitted_at=now,
            )
            self._audit(
                connection,
                context,
                resource_id=UUID(attempt_id),
                event_type="training.attempt.submit",
                object_ref=f"training.attempt:{attempt_id}",
                object_version=version,
                evidence=[str(course_id), str(context.executor_id), body.question_bank_version],
            )
            self._remember(
                connection,
                context,
                operation="attempt.submit",
                key=key,
                digest=digest,
                resource_id=attempt_id,
                version=version,
                response=view.model_dump(mode="json"),
            )
            return view

    def _latest_attempt_id(
        self,
        connection: Connection,
        scope: dict[str, str],
        course_id: UUID,
        context: TrustedExecutionContext,
    ) -> UUID | None:
        attempt_id = connection.execute(
            select(store.attempt.c.attempt_id)
            .where(
                store.attempt.c.environment_id == scope["environment"],
                store.attempt.c.organization_id == scope["organization"],
                store.attempt.c.course_id == str(course_id),
                store.attempt.c.principal_id == str(context.executor_id),
            )
            .order_by(store.attempt.c.submitted_at.desc(), store.attempt.c.attempt_id.desc())
            .limit(1)
        ).scalar_one_or_none()
        return UUID(attempt_id) if attempt_id is not None else None

    def _record_enrollment_score(
        self,
        connection: Connection,
        scope: dict[str, str],
        context: TrustedExecutionContext,
        course: Any,
        passed: bool,
    ) -> str:
        enrollment_row = self._enrollment_row(
            connection, scope, UUID(course["course_id"]), context.executor_id
        )
        now = datetime.now(UTC)
        state = EnrollmentState.LEARNING if passed else EnrollmentState.RETRAINING
        if enrollment_row is not None:
            enrollment_id = str(enrollment_row["enrollment_id"])
            if passed:
                state = (
                    EnrollmentState.COMPLETED
                    if enrollment_row["progress"] == 100
                    else EnrollmentState(enrollment_row["state"])
                )
            if state != enrollment_row["state"]:
                connection.execute(
                    store.enrollment.update()
                    .where(
                        store.enrollment.c.environment_id == scope["environment"],
                        store.enrollment.c.organization_id == scope["organization"],
                        store.enrollment.c.enrollment_id == enrollment_id,
                    )
                    .values(
                        state=state.value,
                        version=store.enrollment.c.version + 1,
                        updated_at=now,
                    )
                )
            return enrollment_id
        enrollment_id = str(store.new_id())
        connection.execute(
            store.enrollment.insert().values(
                environment_id=scope["environment"],
                organization_id=scope["organization"],
                enrollment_id=enrollment_id,
                course_id=course["course_id"],
                principal_id=str(context.executor_id),
                position=course["position"],
                progress=0,
                state=state.value,
                completed_chapters=[],
                version=1,
                created_at=now,
                created_by=str(context.executor_id),
                updated_at=now,
            )
        )
        return enrollment_id

    def get_attempt(self, context: TrustedExecutionContext, attempt_id: UUID) -> AttemptView:
        self._require_action(context, "training.attempt.read")
        if context.resource_id not in {attempt_id, context.organization_id}:
            raise TrainingFailure(403, "TRAINING_SCOPE_DENIED", "当前授权不包含该答卷")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            statement = select(store.attempt).where(
                store.attempt.c.environment_id == scope["environment"],
                store.attempt.c.organization_id == scope["organization"],
                store.attempt.c.attempt_id == str(attempt_id),
            )
            if context.resource_id == context.organization_id:
                statement = statement.where(
                    store.attempt.c.principal_id == str(context.executor_id)
                )
            row = (
                connection.execute(statement)
                .mappings()
                .one_or_none()
            )
            if row is None:
                raise TrainingFailure(404, "ATTEMPT_UNAVAILABLE", "当前范围没有对应答卷")
            state = AttemptState(row["state"])
            basis = [ScoreBasisView.model_validate(dict(item)) for item in row["score_basis"]]
            return AttemptView(
                environment_id=UUID(row["environment_id"]),
                organization_id=UUID(row["organization_id"]),
                attempt_id=UUID(row["attempt_id"]),
                attempt_number=row["attempt_number"],
                course_id=UUID(row["course_id"]),
                principal_id=UUID(row["principal_id"]),
                question_bank_version=row["question_bank_version"],
                score=row["score"],
                pass_score=row["pass_score"],
                passed=row["passed"] == "true",
                state=row["state"],
                state_label=ATTEMPT_STATE_LABELS[state],
                score_basis=basis,
                retraining_requirement=row["retraining_requirement"],
                version=str(row["version"]),
                submitted_at=_utc(row["submitted_at"]),
            )

    def list_attempts(self, context: TrustedExecutionContext, course_id: UUID) -> AttemptPage:
        self._require_action(context, "training.attempt.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            course_row = self._course_row(connection, scope, course_id)
            self._guard_course(context, course_row)
            rows = (
                connection.execute(
                    select(store.attempt)
                    .where(
                        store.attempt.c.environment_id == scope["environment"],
                        store.attempt.c.organization_id == scope["organization"],
                        store.attempt.c.course_id == str(course_id),
                        store.attempt.c.principal_id == str(context.executor_id),
                    )
                    .order_by(
                        store.attempt.c.submitted_at.desc(),
                        store.attempt.c.attempt_id.desc(),
                    )
                )
                .mappings()
                .all()
            )
            items = [
                AttemptView(
                    environment_id=UUID(row["environment_id"]),
                    organization_id=UUID(row["organization_id"]),
                    attempt_id=UUID(row["attempt_id"]),
                    attempt_number=row["attempt_number"],
                    course_id=UUID(row["course_id"]),
                    principal_id=UUID(row["principal_id"]),
                    question_bank_version=row["question_bank_version"],
                    score=row["score"],
                    pass_score=row["pass_score"],
                    passed=row["passed"] == "true",
                    state=row["state"],
                    state_label=ATTEMPT_STATE_LABELS[AttemptState(row["state"])],
                    score_basis=[
                        ScoreBasisView.model_validate(dict(item)) for item in row["score_basis"]
                    ],
                    retraining_requirement=row["retraining_requirement"],
                    version=str(row["version"]),
                    submitted_at=_utc(row["submitted_at"]),
                )
                for row in rows
            ]
            return AttemptPage(items=items, total=len(items), as_of=datetime.now(UTC))

    def explain_course(
        self, context: TrustedExecutionContext, course_id: UUID, body: CourseExplainInput
    ) -> CourseExplainView:
        self._require_action(context, "training.course.read")
        with self.engine.begin() as connection:
            scope = self._scope(connection, context)
            row = self._course_row(connection, scope, course_id)
            self._guard_course(context, row)
        course_view = self.get_course(context, course_id)
        if self.tutor_advisor is None:
            raise TrainingFailure(
                503,
                "MODEL_ADAPTER_UNAVAILABLE",
                "真实大模型通道未就绪，无法提供课程讲解",
            )
        result = self.tutor_advisor(context, course_view, body.question)
        raw_basis = result.get("basis")
        basis = (
            [str(item) for item in raw_basis]
            if isinstance(raw_basis, list)
            else [f"{course_view.title} {course_view.syllabus_version}"]
        )
        return CourseExplainView(
            course_id=course_id,
            answer=str(result["answer"]),
            basis=basis,
            model_call_id=(
                str(result["model_call_id"]) if result.get("model_call_id") is not None else None
            ),
        )


def _attempt_number(connection: Connection, scope: dict[str, str]) -> str:
    count = int(
        connection.execute(
            select(func.count())
            .select_from(store.attempt)
            .where(
                store.attempt.c.environment_id == scope["environment"],
                store.attempt.c.organization_id == scope["organization"],
            )
        ).scalar_one()
    )
    return f"EXAM-{count + 1:05d}"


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
    scope = {"environment_id": environment, "organization_id": organization}
    with engine.begin() as connection:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment_id,true),"
                "set_config('senly.organization_id',:organization_id,true)"
            ),
            scope,
        )
        existing = connection.execute(
            select(func.count())
            .select_from(store.course)
            .where(
                store.course.c.environment_id == environment,
                store.course.c.organization_id == organization,
            )
        ).scalar_one()
        if int(existing) > 0:
            return
        chapters = [
            Chapter(
                index=0,
                title="开店与闭店操作",
                content="本章说明门店每日开店检查、设备开启与闭店清场的标准动作。",
            ),
            Chapter(
                index=1,
                title="营业数据核对",
                content="本章说明营业数据核对步骤，包括订单、收款与交接账目。",
            ),
        ]
        questions = [
            Question(
                index=0,
                question="闭店前必须完成的核对动作是",
                options=["营业数据核对", "直接锁门", "无需核对", "仅关闭照明"],
                answer="营业数据核对",
                basis="门店开闭店操作 v2.1 · 第四章 · 营业数据核对",
            ),
            Question(
                index=1,
                question="营业数据核对的责任人是",
                options=["门店负责人", "任意访客", "无需复核", "外部供应商"],
                answer="门店负责人",
                basis="门店开闭店操作 v2.1 · 第四章 · 营业数据核对",
            ),
        ]
        course_specs = [
            ("TRN-OPS-001", "门店开闭店操作"),
            ("TRN-OPS-002", "商品陈列规范"),
            ("TRN-OPS-003", "会员服务标准"),
        ]
        for number, title in course_specs:
            connection.execute(
                store.course.insert().values(
                    **scope,
                    course_id=str(store.new_id()),
                    course_number=number,
                    title=title,
                    position="门店运营",
                    chapter_count=len(chapters),
                    chapters=[chapter.model_dump() for chapter in chapters],
                    question_bank=[question.model_dump() for question in questions],
                    pass_rule={
                        "pass_score": 60,
                        "retraining_requirement": "成绩未达到通过线，需要重新学习课程后再次考核。",
                    },
                    syllabus_version="v2.1",
                    status=CourseStatus.PUBLISHED.value,
                    published_by=str(actor_id),
                    published_at=now,
                    version=1,
                    created_at=now,
                    created_by=str(actor_id),
                    updated_at=now,
                )
            )
