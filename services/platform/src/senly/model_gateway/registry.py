from datetime import UTC, datetime
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import Text, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.engine import Connection, Engine

from senly.contracts.capability_models import (
    CapabilityEnableInput,
    CapabilityVerificationResult,
    Mode,
    ModelActiveConfiguration,
    ModelCreateInput,
    ModelDisableInput,
    ModelExitPlan,
    ModelPatchInput,
    ModelStatus,
    ModelView,
    Status,
    VerificationState,
)
from senly.contracts.signing import parameter_digest
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.errors import (
    ModelCommandConflict,
    ModelInputError,
    ModelUnavailable,
    ModelVersionConflict,
)
from senly.model_gateway.provider import ProviderReply


class ModelRegistry:
    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    def set_scope(
        self, connection: Connection, environment_id: UUID, organization_id: UUID
    ) -> None:
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id',:environment,true),"
                "set_config('senly.organization_id',:organization,true)"
            ),
            {"environment": str(environment_id), "organization": str(organization_id)},
        )

    def current(
        self, connection: Connection, environment_id: UUID, organization_id: UUID, model_id: UUID
    ) -> ModelView:
        self.set_scope(connection, environment_id, organization_id)
        document = connection.execute(
            text(
                "SELECT document FROM model_gateway.model_resource "
                "WHERE environment_id=:environment "
                "AND organization_id=:organization AND model_id=:model FOR UPDATE"
            ),
            {"environment": environment_id, "organization": organization_id, "model": model_id},
        ).scalar_one_or_none()
        if document is None:
            raise ModelUnavailable("当前范围没有对应模型")
        return ModelView.model_validate(document)

    def _authorize(self, context: TrustedExecutionContext, model_id: UUID, action: str) -> None:
        if context.resource_id != model_id or context.action != action:
            raise PermissionError("当前授权与模型对象或操作不一致")

    def _once(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        operation: str,
        key: str,
        payload: dict[str, JsonValue],
        object_id: UUID,
    ) -> tuple[UUID, bool]:
        if not 1 <= len(key) <= 128:
            raise ModelInputError("模型管理幂等键长度无效")
        self.set_scope(connection, context.environment_id, context.organization_id)
        values = {
            "environment": context.environment_id,
            "organization": context.organization_id,
            "principal": context.executor_id,
            "operation": operation,
            "key": key,
            "digest": parameter_digest(payload),
            "object": object_id,
            "payload": payload,
        }
        created = connection.execute(
            text(
                "INSERT INTO model_gateway.command(environment_id,organization_id,principal_id,"
                "operation,client_key,request_hash,object_id,request_document) "
                "VALUES(:environment,:organization,:principal,:operation,:key,"
                ":digest,:object,:payload) "
                "ON CONFLICT DO NOTHING "
                "RETURNING object_id"
            ).bindparams(bindparam("payload", type_=JSONB)),
            values,
        ).scalar_one_or_none()
        if created is not None:
            return created, True
        prior = (
            connection.execute(
                text(
                    "SELECT object_id,request_hash FROM model_gateway.command "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND principal_id=:principal AND operation=:operation AND client_key=:key"
                ),
                values,
            )
            .mappings()
            .one()
        )
        if prior["request_hash"] != values["digest"]:
            raise ModelCommandConflict("模型管理幂等键已经绑定其他输入")
        return prior["object_id"], False

    def _save(self, connection: Connection, view: ModelView, expected_version: str) -> None:
        changed = connection.execute(
            text(
                "UPDATE model_gateway.model_resource SET version=:version,revision=:revision,"
                "status=:status,document=:document WHERE environment_id=:environment "
                "AND organization_id=:organization AND model_id=:model AND version=:expected "
                "RETURNING model_id"
            ).bindparams(bindparam("document", type_=JSONB)),
            {
                "environment": view.environment_id,
                "organization": view.organization_id,
                "model": view.model_id,
                "version": int(view.version),
                "revision": int(view.revision),
                "status": view.status.value,
                "document": view.model_dump(mode="json"),
                "expected": int(expected_version),
            },
        ).scalar_one_or_none()
        if changed is None:
            raise ModelVersionConflict("模型资源版本已经变化")

    def _revision(self, connection: Connection, view: ModelView, actor: UUID) -> None:
        connection.execute(
            text(
                "INSERT INTO model_gateway.model_revision(environment_id,organization_id,model_id,"
                "revision,configuration_ref,definition,created_by) "
                "VALUES(:environment,:organization,"
                ":model,:revision,:configuration,:definition,:actor)"
            ).bindparams(bindparam("definition", type_=JSONB)),
            {
                "environment": view.environment_id,
                "organization": view.organization_id,
                "model": view.model_id,
                "revision": int(view.revision),
                "configuration": uuid4(),
                "definition": view.definition.model_dump(mode="json"),
                "actor": actor,
            },
        )

    def create(
        self, context: TrustedExecutionContext, request: ModelCreateInput, key: str
    ) -> ModelView:
        self._authorize(context, context.organization_id, "model.create")
        with self.engine.begin() as connection:
            model_id, fresh = self._once(
                connection, context, "model.create", key, request.model_dump(mode="json"), uuid4()
            )
            if not fresh:
                return self.current(
                    connection, context.environment_id, context.organization_id, model_id
                )
            now = datetime.now(UTC)
            view = ModelView(
                environment_id=context.environment_id,
                organization_id=context.organization_id,
                model_id=model_id,
                version="1",
                created_at=now,
                created_by=context.executor_id,
                updated_at=now,
                name=request.name,
                owner_id=request.owner_id,
                revision="1",
                definition=request.definition,
                status=ModelStatus.Draft,
                verification_state=VerificationState.NOT_RUN,
                verification_ref=None,
                verification_revision=None,
                active_configuration=None,
                exit_plan=None,
                last_access_request_ref=None,
                impact_snapshot_ref=None,
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.model_resource(environment_id,organization_id,"
                    "model_id,version,revision,status,document) VALUES(:environment,:organization,"
                    ":model,1,1,'Draft',:document)"
                ).bindparams(bindparam("document", type_=JSONB)),
                {
                    "environment": view.environment_id,
                    "organization": view.organization_id,
                    "model": model_id,
                    "document": view.model_dump(mode="json"),
                },
            )
            self._revision(connection, view, context.executor_id)
            return self.current(
                connection, context.environment_id, context.organization_id, model_id
            )

    def get(
        self, context: TrustedExecutionContext, model_id: UUID, revision: str | None = None
    ) -> ModelView:
        self._authorize(context, model_id, "model.read")
        with self.engine.begin() as connection:
            view = self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
            if revision is None or revision == view.revision:
                return view
            values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "model": model_id,
                "revision": int(revision),
            }
            definition = connection.execute(
                text(
                    "SELECT definition FROM model_gateway.model_revision "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND model_id=:model AND revision=:revision"
                ),
                values,
            ).scalar_one_or_none()
            if definition is None:
                raise ModelUnavailable("当前模型没有对应配置revision")
            verification = connection.execute(
                text(
                    "SELECT v.document FROM model_gateway.verification v JOIN runtime.run r "
                    "USING(environment_id,organization_id,run_id) "
                    "WHERE v.environment_id=:environment AND v.organization_id=:organization "
                    "AND v.model_id=:model AND v.revision=:revision "
                    "ORDER BY r.created_at DESC,r.run_id DESC LIMIT 1"
                ),
                values,
            ).scalar_one_or_none()
            outcome = (
                CapabilityVerificationResult.model_validate(verification)
                if verification is not None
                else None
            )
            return ModelView.model_validate(
                {
                    **view.model_dump(),
                    "revision": revision,
                    "definition": definition,
                    "verification_state": outcome.status if outcome else VerificationState.NOT_RUN,
                    "verification_ref": outcome.verification_id if outcome else None,
                    "verification_revision": revision if outcome else None,
                }
            )

    def patch(
        self,
        context: TrustedExecutionContext,
        model_id: UUID,
        request: ModelPatchInput,
        expected_version: str,
        key: str,
    ) -> ModelView:
        self._authorize(context, model_id, "model.update")
        payload: dict[str, JsonValue] = {
            "model_id": str(model_id),
            "expected_version": expected_version,
            "input": request.model_dump(mode="json", exclude_unset=True),
        }
        with self.engine.begin() as connection:
            _, fresh = self._once(connection, context, "model.update", key, payload, model_id)
            view = self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
            if not fresh:
                return view
            if view.version != expected_version:
                raise ModelVersionConflict("模型资源版本已经变化")
            updates = request.model_dump(exclude_unset=True)
            if not updates or any(value is None for value in updates.values()):
                raise ModelInputError("模型更新需要有效字段，字段不能清空")
            if request.definition is not None and request.definition != view.definition:
                updates.update(
                    {
                        "revision": str(int(view.revision) + 1),
                        "verification_state": VerificationState.NOT_RUN,
                        "verification_ref": None,
                        "verification_revision": None,
                    }
                )
                if view.status == ModelStatus.Verified:
                    updates["status"] = ModelStatus.Draft
            updated = ModelView.model_validate(
                {
                    **view.model_dump(),
                    **updates,
                    "version": str(int(view.version) + 1),
                    "updated_at": datetime.now(UTC),
                }
            )
            self._save(connection, updated, expected_version)
            if updated.revision != view.revision:
                self._revision(connection, updated, context.executor_id)
            return self.current(
                connection, context.environment_id, context.organization_id, model_id
            )

    def enable(
        self,
        context: TrustedExecutionContext,
        model_id: UUID,
        request: CapabilityEnableInput,
        expected_version: str,
        key: str,
    ) -> ModelView:
        self._authorize(context, model_id, "model.enable")
        payload: dict[str, JsonValue] = {
            "model_id": str(model_id),
            "expected_version": expected_version,
            "input": request.model_dump(mode="json"),
        }
        with self.engine.begin() as connection:
            _, fresh = self._once(connection, context, "model.enable", key, payload, model_id)
            view = self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
            if not fresh:
                return view
            if (view.version, view.revision) != (expected_version, request.revision):
                raise ModelVersionConflict("模型资源或配置revision已经变化")
            verification = self.verification(
                connection,
                context.environment_id,
                context.organization_id,
                request.verification_ref,
            )
            if (
                verification.resource_id != model_id
                or verification.revision != view.revision
                or verification.status != VerificationState.Passed
                or view.verification_ref != verification.verification_id
                or view.verification_revision is None
                or view.verification_revision.root != view.revision
            ):
                raise ModelInputError("当前配置尚未通过指定验证")
            if (
                not verification.call_ids
                or not verification.checks
                or any(
                    check.required and check.status != Status.Passed
                    for check in verification.checks
                )
            ):
                raise ModelInputError("模型验证缺少实际调用或必需检查依据")
            active = ModelActiveConfiguration(
                revision=view.revision,
                definition=view.definition,
                verification_ref=verification.verification_id,
                policy_version=context.policy_version,
                activated_at=datetime.now(UTC),
                activated_by=context.executor_id,
            )
            connection.execute(
                text(
                    "INSERT INTO model_gateway.activation(environment_id,organization_id,"
                    "activation_id,"
                    "model_id,revision,verification_id,document) VALUES(:environment,:organization,"
                    ":activation,:model,:revision,:verification,:document)"
                ).bindparams(bindparam("document", type_=JSONB)),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "activation": uuid4(),
                    "model": model_id,
                    "revision": int(view.revision),
                    "verification": verification.verification_id,
                    "document": active.model_dump(mode="json"),
                },
            )
            updated = ModelView.model_validate(
                {
                    **view.model_dump(),
                    "version": str(int(view.version) + 1),
                    "updated_at": datetime.now(UTC),
                    "status": ModelStatus.Enabled,
                    "active_configuration": active,
                    "exit_plan": None,
                }
            )
            self._save(connection, updated, expected_version)
            return self.current(
                connection, context.environment_id, context.organization_id, model_id
            )

    def verification(
        self,
        connection: Connection,
        environment_id: UUID,
        organization_id: UUID,
        verification_id: UUID,
    ) -> CapabilityVerificationResult:
        self.set_scope(connection, environment_id, organization_id)
        document = connection.execute(
            text(
                "SELECT document FROM model_gateway.verification WHERE environment_id=:environment "
                "AND organization_id=:organization AND verification_id=:verification"
            ),
            {
                "environment": environment_id,
                "organization": organization_id,
                "verification": verification_id,
            },
        ).scalar_one_or_none()
        if document is None:
            raise ModelUnavailable("当前范围没有对应模型验证")
        return CapabilityVerificationResult.model_validate(document)

    def record_response(
        self,
        connection: Connection,
        environment_id: UUID,
        organization_id: UUID,
        reply: ProviderReply,
    ) -> UUID:
        self.set_scope(connection, environment_id, organization_id)
        values = {
            "environment": environment_id,
            "organization": organization_id,
            "call": reply.call_id,
            "source": reply.source_key,
            "reference": uuid4(),
            "document": reply.model_dump(mode="json"),
        }
        connection.execute(
            text(
                "INSERT INTO model_gateway.response(environment_id,organization_id,response_ref,"
                "call_id,source_key,document) VALUES(:environment,:organization,:reference,:call,"
                ":source,:document) ON CONFLICT(environment_id,organization_id,call_id,source_key) "
                "DO NOTHING"
            ).bindparams(bindparam("document", type_=JSONB)),
            values,
        )
        stored = (
            connection.execute(
                text(
                    "SELECT response_ref,document FROM model_gateway.response "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND call_id=:call AND source_key=:source"
                ),
                values,
            )
            .mappings()
            .one()
        )
        if stored["document"] != values["document"]:
            raise ModelCommandConflict("原模型响应来源已经绑定其他内容")
        return stored["response_ref"]

    def record_verification(
        self,
        context: TrustedExecutionContext,
        result: CapabilityVerificationResult,
        required_checks: frozenset[str],
    ) -> ModelView:
        self._authorize(context, result.resource_id, "model.verify")
        if (result.environment_id, result.organization_id, result.resource_kind.value) != (
            context.environment_id,
            context.organization_id,
            "MODEL",
        ):
            raise PermissionError("模型验证结果超出当前范围")
        with self.engine.begin() as connection:
            self.set_scope(connection, context.environment_id, context.organization_id)
            initiator = connection.execute(
                text(
                    "SELECT initiator_id FROM runtime.run WHERE environment_id=:environment "
                    "AND organization_id=:organization AND run_id=:run FOR UPDATE"
                ),
                {
                    "environment": context.environment_id,
                    "organization": context.organization_id,
                    "run": result.run_id,
                },
            ).scalar_one()
            if initiator != context.initiator_id:
                raise PermissionError("模型验证任务不属于当前可信发起范围")
            view = self.current(
                connection, context.environment_id, context.organization_id, result.resource_id
            )
            values = {
                "environment": context.environment_id,
                "organization": context.organization_id,
                "verification": result.verification_id,
                "model": result.resource_id,
                "revision": int(result.revision),
                "run": result.run_id,
                "document": result.model_dump(mode="json"),
                "checks": sorted(required_checks),
            }
            previous = (
                connection.execute(
                    text(
                        "SELECT document,required_checks FROM model_gateway.verification "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND verification_id=:verification"
                    ),
                    values,
                )
                .mappings()
                .one_or_none()
            )
            actual_required = frozenset(check.check_id for check in result.checks if check.required)
            if not required_checks or actual_required != required_checks:
                raise ModelInputError("模型验证检查集合与固定Profile不一致")
            if previous is None and result.status != VerificationState.Pending:
                raise ModelInputError("模型验证必须具有已登记的原任务和Profile")
            if previous is not None:
                if previous["document"] == values["document"]:
                    return view
                original = CapabilityVerificationResult.model_validate(previous["document"])
                if (
                    previous["required_checks"] != values["checks"]
                    or original.profile_ref != result.profile_ref
                    or original.resource_id != result.resource_id
                    or original.revision != result.revision
                    or original.run_id != result.run_id
                    or original.status not in {VerificationState.Pending, VerificationState.Unknown}
                    or result.status
                    not in {
                        VerificationState.Passed,
                        VerificationState.Failed,
                        VerificationState.Unknown,
                    }
                ):
                    raise ModelInputError("模型验证结果不能更改原任务、Profile或已确定结论")
            if result.status == VerificationState.Passed:
                passed = {
                    check.check_id
                    for check in result.checks
                    if check.required and check.status == Status.Passed and check.evidence_refs
                }
                if (
                    not required_checks <= passed
                    or not result.call_ids
                    or len(result.call_ids) != len(set(result.call_ids))
                ):
                    raise ModelInputError("模型验证缺少Profile要求的实际检查依据")
                definition = connection.execute(
                    text(
                        "SELECT definition FROM model_gateway.model_revision "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND model_id=:model AND revision=:revision"
                    ),
                    values,
                ).scalar_one()
                for call_id in result.call_ids:
                    call = (
                        connection.execute(
                            text(
                                "SELECT * FROM metering.model_call "
                                "WHERE environment_id=:environment "
                                "AND organization_id=:organization "
                                "AND call_id=:call AND run_id=:run"
                            ),
                            {**values, "call": call_id},
                        )
                        .mappings()
                        .one()
                    )
                    if (
                        call["model_id"] != result.resource_id
                        or call["model_revision"] != int(result.revision)
                        or call["send_state"] != "Sent"
                        or call["usage_state"] not in {"Known", "Reconciled"}
                        or call["actual_amount"] is None
                        or call["configuration"]["definition"] != definition
                    ):
                        raise ModelInputError("验证调用缺少确切模型、配置、发送或用量依据")
                    reply = connection.execute(
                        text(
                            "SELECT document FROM model_gateway.response "
                            "WHERE environment_id=:environment AND organization_id=:organization "
                            "AND call_id=:call AND document->>'status'='Completed' "
                            "ORDER BY created_at DESC,response_ref DESC LIMIT 1"
                        ),
                        {**values, "call": call_id},
                    ).scalar_one()
                    actual = ProviderReply.model_validate(reply)
                    if actual.model_version != call["model_version"] or not actual.native_usage:
                        raise ModelInputError("模型验证没有取得对应版本的实际响应和原生用量")
            if previous is None:
                connection.execute(
                    text(
                        "INSERT INTO model_gateway.verification(environment_id,organization_id,"
                        "verification_id,model_id,revision,run_id,document,required_checks) "
                        "VALUES(:environment,:organization,:verification,:model,:revision,:run,"
                        ":document,:checks)"
                    ).bindparams(
                        bindparam("document", type_=JSONB), bindparam("checks", type_=ARRAY(Text))
                    ),
                    values,
                )
            else:
                connection.execute(
                    text(
                        "UPDATE model_gateway.verification SET document=:document "
                        "WHERE environment_id=:environment AND organization_id=:organization "
                        "AND verification_id=:verification"
                    ).bindparams(bindparam("document", type_=JSONB)),
                    values,
                )
            if view.revision != result.revision:
                return view
            updated = ModelView.model_validate(
                {
                    **view.model_dump(),
                    "version": str(int(view.version) + 1),
                    "updated_at": datetime.now(UTC),
                    "verification_state": result.status,
                    "verification_ref": result.verification_id,
                    "verification_revision": result.revision,
                    "status": (
                        ModelStatus.Verified
                        if result.status == VerificationState.Passed
                        and view.status == ModelStatus.Draft
                        else view.status
                    ),
                }
            )
            self._save(connection, updated, view.version)
            return self.current(
                connection, context.environment_id, context.organization_id, view.model_id
            )

    def disable(
        self,
        context: TrustedExecutionContext,
        model_id: UUID,
        request: ModelDisableInput,
        expected_version: str,
        key: str,
        existing_run_ids: tuple[UUID, ...],
    ) -> ModelView:
        self._authorize(context, model_id, "model.disable")
        payload: dict[str, JsonValue] = {
            "model_id": str(model_id),
            "expected_version": expected_version,
            "input": request.model_dump(mode="json"),
            "existing_run_ids": [str(run_id) for run_id in sorted(existing_run_ids)],
        }
        with self.engine.begin() as connection:
            _, fresh = self._once(connection, context, "model.disable", key, payload, model_id)
            if fresh and request.mode == Mode.NORMAL_EXIT:
                for run_id in sorted(existing_run_ids):
                    connection.execute(
                        text(
                            "SELECT run_id FROM runtime.run WHERE environment_id=:environment "
                            "AND organization_id=:organization AND run_id=:run FOR UPDATE"
                        ),
                        {
                            "environment": context.environment_id,
                            "organization": context.organization_id,
                            "run": run_id,
                        },
                    ).scalar_one()
            view = self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
            if not fresh:
                return view
            if (view.version, view.revision) != (expected_version, request.revision):
                raise ModelVersionConflict("模型资源或配置revision已经变化")
            exit_plan = None
            status = ModelStatus.Disabled
            if request.mode == Mode.NORMAL_EXIT:
                if (
                    view.status != ModelStatus.Enabled
                    or request.effective_at is None
                    or request.effective_at <= datetime.now(UTC)
                    or request.existing_run_set_ref is None
                    or request.continuation_policy_ref is None
                ):
                    raise ModelInputError("正常退出需要已启用模型、生效期限及完整存量规则")
                exit_plan = ModelExitPlan(
                    effective_at=request.effective_at,
                    existing_run_set_ref=request.existing_run_set_ref,
                    continuation_policy_ref=request.continuation_policy_ref,
                    owner_id=request.owner_id,
                    decision_ref=uuid4(),
                )
                status = ModelStatus.Retiring
                for run_id in sorted(existing_run_ids):
                    connection.execute(
                        text(
                            "INSERT INTO model_gateway.exit_run(environment_id,organization_id,"
                            "model_id,decision_ref,run_id) "
                            "VALUES(:environment,:organization,:model,"
                            ":decision,:run)"
                        ),
                        {
                            "environment": context.environment_id,
                            "organization": context.organization_id,
                            "model": model_id,
                            "decision": exit_plan.decision_ref,
                            "run": run_id,
                        },
                    )
            elif existing_run_ids:
                raise ModelInputError("紧急停用不接受继续调用清单")
            updated = ModelView.model_validate(
                {
                    **view.model_dump(),
                    "version": str(int(view.version) + 1),
                    "updated_at": datetime.now(UTC),
                    "status": status,
                    "exit_plan": exit_plan,
                    "impact_snapshot_ref": request.impact_snapshot_ref,
                }
            )
            self._save(connection, updated, expected_version)
            return self.current(
                connection, context.environment_id, context.organization_id, model_id
            )
