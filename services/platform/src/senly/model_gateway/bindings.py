from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from senly.contracts.capability_models import (
    ModelActiveConfiguration,
    ModelConfiguration,
    ModelStatus,
)
from senly.model_gateway.errors import ModelInputError
from senly.model_gateway.registry import ModelRegistry
from senly.runtime.queue import JobLease, RuntimeQueue


class ModelSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    manifest_id: UUID
    node_key: Annotated[str, Field(min_length=1, max_length=128)]
    capability: Annotated[str, Field(min_length=1, max_length=64)]
    model_id: UUID
    revision: Annotated[str, Field(pattern="^[1-9][0-9]*$")]


class BoundModel(ModelSelection):
    activation_id: UUID | None
    configuration_ref: UUID
    definition: ModelConfiguration
    activation: ModelActiveConfiguration | None


class ModelBindings:
    def __init__(self, registry: ModelRegistry, queue: RuntimeQueue) -> None:
        self.registry = registry
        self.queue = queue

    def bind_verification(
        self, connection: Connection, lease: JobLease, selection: ModelSelection
    ) -> BoundModel:
        if not connection.in_transaction():
            raise ModelInputError("模型验证绑定需要调用方当前事务")
        self.queue.validate_current(connection, lease)
        record = connection.execute(
            text(
                "SELECT v.model_id,v.revision,v.manifest_id,v.node_key,v.capability,"
                "r.configuration_ref,r.definition FROM model_gateway.verification_execution v "
                "JOIN model_gateway.model_revision r USING "
                "(environment_id,organization_id,model_id,revision) "
                "WHERE v.environment_id=:environment AND v.organization_id=:organization "
                "AND v.run_id=:run AND v.step_id=:step AND v.job_id=:job"
            ),
            {
                "environment": lease.environment_id,
                "organization": lease.organization_id,
                "run": lease.run_id,
                "step": lease.step_id,
                "job": lease.job_id,
            },
        ).one()
        if (
            record.model_id,
            str(record.revision),
            record.manifest_id,
            record.node_key,
            record.capability,
        ) != (
            selection.model_id,
            selection.revision,
            selection.manifest_id,
            selection.node_key,
            selection.capability,
        ):
            raise ModelInputError("模型验证运行与固定模型选择不一致")
        current = self.registry.current(
            connection, lease.environment_id, lease.organization_id, selection.model_id
        )
        definition = ModelConfiguration.model_validate(record.definition)
        if (
            current.status != ModelStatus.Draft
            or current.revision != selection.revision
            or current.definition != definition
            or selection.capability not in {item.name for item in definition.capabilities}
        ):
            raise ModelInputError("当前模型草稿与验证运行的固定版本不一致")
        return BoundModel(
            **selection.model_dump(),
            activation_id=None,
            configuration_ref=record.configuration_ref,
            definition=definition,
            activation=None,
        )

    def verification_candidate(
        self, connection: Connection, lease: JobLease, selection: ModelSelection
    ) -> BoundModel:
        if not connection.in_transaction():
            raise ModelInputError("模型验证准备需要调用方当前事务")
        self.queue.validate_current(connection, lease)
        run = connection.execute(
            text(
                "SELECT r.manifest_id,s.node_key FROM runtime.run r JOIN runtime.step s "
                "USING(environment_id,organization_id,run_id) "
                "WHERE r.environment_id=:environment AND r.organization_id=:organization "
                "AND r.run_id=:run AND s.step_id=:step"
            ),
            {
                "environment": lease.environment_id,
                "organization": lease.organization_id,
                "run": lease.run_id,
                "step": lease.step_id,
            },
        ).one()
        if (run.manifest_id, run.node_key) != (selection.manifest_id, selection.node_key):
            raise ModelInputError("模型验证选择与原运行步骤不一致")
        current = self.registry.current(
            connection, lease.environment_id, lease.organization_id, selection.model_id
        )
        if (
            current.status != ModelStatus.Draft
            or current.revision != selection.revision
            or selection.capability not in {item.name for item in current.definition.capabilities}
        ):
            raise ModelInputError("模型验证需要当前草稿的确切配置版本")
        configuration_ref = connection.execute(
            text(
                "SELECT configuration_ref FROM model_gateway.model_revision "
                "WHERE environment_id=:environment AND organization_id=:organization "
                "AND model_id=:model AND revision=:revision"
            ),
            {
                "environment": lease.environment_id,
                "organization": lease.organization_id,
                "model": selection.model_id,
                "revision": int(selection.revision),
            },
        ).scalar_one()
        return BoundModel(
            **selection.model_dump(),
            activation_id=None,
            configuration_ref=configuration_ref,
            definition=current.definition,
            activation=None,
        )

    def bind(
        self, connection: Connection, lease: JobLease, selection: ModelSelection
    ) -> BoundModel:
        if not connection.in_transaction():
            raise ModelInputError("模型绑定需要调用方当前事务")
        # 先验证并锁定Run及执行资格，模型管理沿用相同锁定顺序。
        self.queue.validate_current(connection, lease)
        values = {
            "environment": lease.environment_id,
            "organization": lease.organization_id,
            "run": lease.run_id,
            "step": lease.step_id,
            **selection.model_dump(),
        }
        run = connection.execute(
            text(
                "SELECT r.manifest_id,s.node_key FROM runtime.run r JOIN runtime.step s "
                "USING(environment_id,organization_id,run_id) "
                "WHERE r.environment_id=:environment AND r.organization_id=:organization "
                "AND r.run_id=:run AND s.step_id=:step"
            ),
            values,
        ).one()
        if (run.manifest_id, run.node_key) != (selection.manifest_id, selection.node_key):
            raise ModelInputError("模型选择与原Run发布版本或当前节点不一致")
        previous = connection.execute(
            text(
                "SELECT model_id,revision,manifest_id,activation_id "
                "FROM model_gateway.run_binding WHERE environment_id=:environment "
                "AND organization_id=:organization AND run_id=:run "
                "AND node_key=:node_key AND capability=:capability"
            ),
            values,
        ).one_or_none()
        if previous is not None and (
            previous.model_id,
            str(previous.revision),
            previous.manifest_id,
        ) != (selection.model_id, selection.revision, selection.manifest_id):
            raise ModelInputError("原Run节点已经绑定其他模型或配置版本")
        current = self.registry.current(
            connection, lease.environment_id, lease.organization_id, selection.model_id
        )
        if current.status == ModelStatus.Disabled:
            raise ModelInputError("当前模型已经停用")
        if current.status not in {ModelStatus.Enabled, ModelStatus.Retiring}:
            raise ModelInputError("当前模型尚未启用")
        if current.status == ModelStatus.Retiring:
            if previous is None or current.exit_plan is None:
                raise ModelInputError("退出中的模型禁止新增Run绑定")
            allowed = connection.execute(
                text(
                    "SELECT EXISTS(SELECT 1 FROM model_gateway.exit_run "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND model_id=:model_id AND decision_ref=:decision AND run_id=:run) "
                    "AND statement_timestamp()<:effective"
                ),
                {
                    **values,
                    "decision": current.exit_plan.decision_ref,
                    "effective": current.exit_plan.effective_at,
                },
            ).scalar_one()
            if not allowed:
                raise ModelInputError("原Run不满足当前模型退出清单或生效期限")
        activation_id = previous.activation_id if previous is not None else None
        if previous is None:
            active = current.active_configuration
            if active is None or active.revision != selection.revision:
                raise ModelInputError("新Run的确切模型版本当前没有启用")
            activation_id = connection.execute(
                text(
                    "SELECT activation_id FROM model_gateway.activation "
                    "WHERE environment_id=:environment AND organization_id=:organization "
                    "AND model_id=:model_id AND revision=:revision AND document=:document"
                ).bindparams(bindparam("document", type_=JSONB)),
                {
                    **values,
                    "revision": int(selection.revision),
                    "document": active.model_dump(mode="json"),
                },
            ).scalar_one()
        if activation_id is None:
            raise ModelInputError("模型绑定缺少启用记录")
        record = connection.execute(
            text(
                "SELECT a.document,r.configuration_ref,r.definition "
                "FROM model_gateway.activation a JOIN model_gateway.model_revision r "
                "USING(environment_id,organization_id,model_id,revision) "
                "WHERE a.environment_id=:environment AND a.organization_id=:organization "
                "AND a.model_id=:model_id AND a.revision=:revision "
                "AND a.activation_id=:activation"
            ),
            {**values, "revision": int(selection.revision), "activation": activation_id},
        ).one()
        activation = ModelActiveConfiguration.model_validate(record.document)
        definition = ModelConfiguration.model_validate(record.definition)
        if activation.revision != selection.revision or activation.definition != definition:
            raise ModelInputError("原模型启用记录与配置版本不一致")
        if selection.capability not in {item.name for item in definition.capabilities}:
            raise ModelInputError("确切模型配置没有登记所需能力")
        if previous is None:
            connection.execute(
                text(
                    "INSERT INTO model_gateway.run_binding(environment_id,organization_id,run_id,"
                    "node_key,capability,model_id,revision,activation_id,manifest_id) "
                    "VALUES(:environment,:organization,:run,:node_key,:capability,:model_id,"
                    ":revision,:activation,:manifest_id)"
                ),
                {**values, "revision": int(selection.revision), "activation": activation_id},
            )
        return BoundModel(
            **selection.model_dump(),
            activation_id=activation_id,
            configuration_ref=record.configuration_ref,
            definition=definition,
            activation=activation,
        )
