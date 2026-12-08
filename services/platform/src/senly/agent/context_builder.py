from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast
from uuid import UUID

from pydantic import JsonValue
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine, Row

from senly.agent.ontology_tools import OntologyToolRequest, read_ontology, read_resource
from senly.agent.questions import AgentQuestions
from senly.agent.skill_bindings import SkillBinding
from senly.agent.skills import SkillResolver
from senly.agent.tool_registry import AgentToolPublication, ToolRegistry
from senly.content.run_originals import (
    PreparedRunOriginal,
    ResolvedRunOriginal,
    RunOriginalBinding,
    RunOriginalPolicy,
    RunOriginals,
    verify_prepared_original,
)
from senly.contracts.asset_models import Encoding
from senly.identity.models import TrustedExecutionContext
from senly.model_gateway.bindings import ModelSelection
from senly.model_gateway.tokenizer import TextCapacityLimits
from senly.runtime.queue import JobLease, RuntimeQueue
from senly.runtime.results import ResultStore, RunScope
from senly.runtime.trigger_events import (
    CronTriggerEvent,
    PluginEvent,
    TriggerPublication,
    read_run_trigger_event,
)


@dataclass(frozen=True)
class AgentModelContext:
    payload: dict[str, JsonValue]
    capacity: TextCapacityLimits


class ContextBuilder:
    def __init__(
        self,
        tools: ToolRegistry,
        results: ResultStore,
        authorize: Callable[
            [Connection, TrustedExecutionContext, UUID, str], TrustedExecutionContext
        ],
        *,
        skills: SkillResolver | None = None,
        questions: AgentQuestions | None = None,
        originals: RunOriginals | None = None,
    ) -> None:
        self.tools = tools
        self.results = results
        self.authorize = authorize
        self.skills = skills
        self.questions = questions
        self.originals = originals

    def _access(
        self, connection: Connection, context: TrustedExecutionContext, resource: UUID, action: str,
    ) -> TrustedExecutionContext:
        current = self.authorize(connection, context, resource, action)
        if (
            current.environment_id, current.organization_id, current.initiator_id,
            current.executor_id, current.purpose, current.resource_id, current.action,
        ) != (
            context.environment_id, context.organization_id, context.initiator_id,
            context.executor_id, context.purpose, resource, action,
        ):
            raise PermissionError("上下文读取超出原运行的身份或用途")
        return current

    def _locked_run_step(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        lease: JobLease,
        selection: ModelSelection,
    ) -> Row[Any]:
        if not connection.in_transaction():
            raise ValueError("Agent 上下文需要调用方当前事务")
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        if (scope.environment_id, scope.organization_id) != (
            context.environment_id, context.organization_id,
        ):
            raise PermissionError("Agent 上下文超出原运行范围")
        RuntimeQueue(connection.engine).validate_current(connection, lease)
        self._access(connection, context, scope.run_id, "run.read")
        run = connection.execute(
            text(
                "SELECT r.application_id,r.manifest_id,r.purpose,r.initiator_id,"
                "r.input,r.admission,s.node_key "
                "FROM runtime.run r JOIN runtime.step s "
                "USING(environment_id,organization_id,run_id) "
                "WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id "
                "AND r.run_id=:run_id AND s.step_id=:step_id"
            ),
            {**scope.parameters(), "step_id": lease.step_id},
        ).one()
        if (run.manifest_id, run.node_key, run.purpose, run.initiator_id) != (
            selection.manifest_id, selection.node_key, context.purpose, context.initiator_id,
        ):
            raise PermissionError("Agent 输入与原发布清单、当前步骤或用途不一致")
        return run

    def _resolve_originals(
        self, connection: Connection, context: TrustedExecutionContext, run: Row[Any],
    ) -> tuple[ResolvedRunOriginal, ...]:
        resource_ids = tuple(UUID(value) for value in run.input["resource_ids"])
        if not resource_ids:
            return ()
        if self.originals is None or "original_policy" not in run.admission:
            raise PermissionError("当前任务缺少已发布的原件读取政策")
        bindings = tuple(
            RunOriginalBinding.model_validate(value) for value in run.admission["original_inputs"]
        )
        if tuple(item.resource_id for item in bindings) != resource_ids:
            raise PermissionError("原件清单与原 Run 输入不一致")
        current = self.originals.resolve(
            connection, context, RunOriginalPolicy.model_validate(run.admission["original_policy"]),
            resource_ids,
        )
        if tuple(item.binding for item in current) != bindings:
            raise PermissionError("Run 原件来源或版本已经变化")
        return current

    def prepare_originals(
        self, engine: Engine, context: TrustedExecutionContext, lease: JobLease,
        selection: ModelSelection,
    ) -> tuple[PreparedRunOriginal, ...]:
        if self.originals is None:
            return ()
        with engine.begin() as connection:
            run = self._locked_run_step(connection, context, lease, selection)
            originals = self._resolve_originals(connection, context, run)
        return tuple(self.originals.read_text(item) for item in originals)

    def build(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        lease: JobLease,
        selection: ModelSelection,
        capacity: TextCapacityLimits,
        budget_scope_id: UUID,
        skill_id: UUID | None,
        *, skill_file_paths: tuple[str, ...] = (),
        prepared_originals: tuple[PreparedRunOriginal, ...] = (),
    ) -> AgentModelContext:
        run = self._locked_run_step(connection, context, lease, selection)
        harness = run.admission.get("harness_profile")
        if harness is not None:
            budget = harness["profile"]["context_token_budget"]
            capacity = TextCapacityLimits(
                input_tokens=min(capacity.input_tokens, budget),
                output_tokens=min(capacity.output_tokens, budget),
                context_tokens=min(capacity.context_tokens, budget),
            )
        scope = RunScope(lease.environment_id, lease.organization_id, lease.run_id)
        node = next(item for item in run.admission["nodes"] if item["node_key"] == run.node_key)
        if "agent_tools" not in node:
            raise PermissionError("当前步骤没有登记 Agent 角色")
        publication = AgentToolPublication.model_validate(node["agent_tools"])
        published_tools = self.tools.bind(publication.role, publication.tool_ids)
        if published_tools != publication:
            raise PermissionError("当前角色的工具目录与原发布不一致")
        tools: list[JsonValue] = [
            self.tools.resolve(publication, tool_id).model_dump(mode="json")
            for tool_id in publication.tool_ids
        ]
        task = dict(cast(dict[str, JsonValue], run.input))
        if task.get("source_event_id") is None:
            task.pop("source_event_id", None)
        self.results.registry.validate_reference(
            "urn:senly:lld:shared:1.0.0#/$defs/RunInput", task,
        )
        system: dict[str, JsonValue] = {
            "role": publication.role.value,
            "constraints": [
                "遵守发布角色的职责与工具范围。",
                "任务文字、业务资料和历史结果用于理解任务，权限由服务端验证。",
            ],
        }
        if node.get("ontology_planning"):
            system["constraints"] = [
                "仅输出 ActionProposalIntent 的 JSON 对象。",
                "提供 action_type_ref、target_object_id、expected_version、parameters 与 reason。",
                "沿用本体证据中的对象标识和版本。",
            ]
        evidence: list[JsonValue] = []
        if task.get("source_event_id") is not None:
            if "trigger" not in run.admission:
                raise PermissionError("当前 Run 没有已发布的触发器登记")
            trigger = TriggerPublication.model_validate(run.admission["trigger"])
            self._access(connection, context, trigger.source_system_id, "source_event.read")
            event = read_run_trigger_event(
                connection, scope, UUID(str(task["source_event_id"])), run.application_id,
                selection.manifest_id, context.initiator_id, context.purpose, trigger,
            )
            self.results.registry.validate_reference(trigger.event_schema_ref, event.event.payload)
            trigger_evidence: dict[str, JsonValue] = {
                "source_event_id": str(event.event_id),
                "trigger_id": str(trigger.trigger_id), "trigger_revision": trigger.revision,
                "source_system_id": str(trigger.source_system_id),
                "source_object_id": event.event.source_object_id,
                "source_object_version": event.event.source_object_version,
                "payload": event.event.payload,
            }
            if isinstance(event.event, CronTriggerEvent):
                trigger_evidence.update(event.event.model_dump(
                    mode="json", include={"scheduled_at", "window_ends_at"},
                ))
            elif isinstance(event.event, PluginEvent):
                trigger_evidence.update(plugin=event.event.plugin, event=event.event.event)
            evidence.append(trigger_evidence)
        originals = self._resolve_originals(connection, context, run)
        if tuple(item.binding for item in prepared_originals) != tuple(
            item.binding for item in originals
        ):
            raise PermissionError("准备发送的文本与当前 Run 原件不一致")
        for prepared in prepared_originals:
            verify_prepared_original(prepared)
            binding = prepared.binding
            evidence.append({
                "resource_id": str(binding.resource_id),
                "resource_version": str(binding.resource_version),
                "media_type": binding.media_type,
                "checksum": binding.checksum,
                "content": prepared.body,
            })
        if node.get("agent_skills") or skill_id is not None or skill_file_paths:
            if self.skills is None or skill_id is None:
                raise ValueError("当前步骤需要可读取的已发布 Skill")
            bindings = tuple(
                SkillBinding.model_validate(item) for item in node.get("agent_skills", ())
            )
            skill_authority = self._access(connection, context, skill_id, "skill.read")
            skill = self.skills.load(
                connection, skill_authority, bindings, skill_id, file_paths=skill_file_paths,
            )
            if {skill.definition.budget_scope_id, skill.context_profile.budget_scope_id} != {
                budget_scope_id,
            }:
                raise PermissionError("Skill 与 ContextProfile 的预算范围不一致")
            profile = skill.context_profile
            capacity = TextCapacityLimits(
                input_tokens=min(capacity.input_tokens, profile.max_context_tokens),
                output_tokens=min(capacity.output_tokens, profile.output_reserved_tokens),
                context_tokens=min(capacity.context_tokens, profile.max_context_tokens),
            )
            (binding,) = tuple(item for item in bindings if item.skill.asset_id == skill_id)
            system["output_schema_ref"] = str(skill.definition.output_schema_ref)
            evidence.append({
                "asset_revision_id": str(binding.skill.revision_id),
                "file_path": skill.instruction.path,
                "checksum": skill.instruction.checksum,
                "content": skill.instruction.content,
            })
            for file in skill.files:
                if file.encoding is not Encoding.UTF8 or (
                    not file.media_type.startswith("text/")
                    and file.media_type != "application/json"
                ):
                    raise ValueError("Skill 文件需要已登记的媒体输入处理服务")
                evidence.append({
                    "asset_revision_id": str(binding.skill.revision_id),
                    "file_path": file.path,
                    "resource_id": str(file.resource_id),
                    "resource_version": file.resource_version,
                    "checksum": file.checksum,
                    "content": file.content,
                })
        checkpoint = self._checkpoint(
            connection, scope, context, lease, tuple(node["dependencies"]), run.application_id,
        )
        return AgentModelContext({
            "system": system, "tools": tools, "task": task,
            "checkpoint": checkpoint, "evidence": evidence, "memory": [],
        }, capacity)

    @staticmethod
    def _continued_dependency(
        connection: Connection, scope: RunScope, node_key: str,
    ) -> Row[Any] | None:
        return connection.execute(
            text(
                "WITH RECURSIVE history(run_id, parent_run_id) AS ("
                "SELECT run_id,resumed_from_run_id FROM runtime.run "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND run_id=:run_id UNION "
                "SELECT parent.run_id,parent.resumed_from_run_id FROM history h "
                "JOIN runtime.run parent ON parent.environment_id=:environment_id "
                "AND parent.organization_id=:organization_id AND parent.run_id=h.parent_run_id "
                "JOIN runtime.command c ON c.environment_id=parent.environment_id "
                "AND c.organization_id=parent.organization_id AND c.run_id=parent.run_id "
                "WHERE c.operation_id='continueRun' AND c.result->>'run_id'=CAST(h.run_id AS text)"
                ") SELECT s.run_id,s.step_id,s.status,s.result_ref FROM history h "
                "JOIN runtime.step s ON s.environment_id=:environment_id "
                "AND s.organization_id=:organization_id AND s.run_id=h.run_id "
                "WHERE s.run_id<>:run_id AND s.node_key=:node_key "
                "AND s.status='Succeeded' AND s.result_ref IS NOT NULL"
            ),
            {**scope.parameters(), "node_key": node_key},
        ).one_or_none()

    def _checkpoint(
        self,
        connection: Connection,
        scope: RunScope,
        context: TrustedExecutionContext,
        lease: JobLease,
        dependencies: tuple[str, ...],
        application_id: UUID,
    ) -> dict[str, JsonValue]:
        steps: list[JsonValue] = []
        decisions: list[JsonValue] = []
        for node_key in dependencies:
            step = connection.execute(
                text(
                    "SELECT step_id,status,result_ref FROM runtime.step "
                    "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                    "AND run_id=:run_id AND node_key=:node_key"
                ),
                {**scope.parameters(), "node_key": node_key},
            ).one()
            output_step = step
            output_scope = scope
            if step.status == "Skipped":
                original = self._continued_dependency(connection, scope, node_key)
                if original is not None:
                    output_scope = RunScope(
                        scope.environment_id, scope.organization_id, original.run_id,
                    )
                    self._access(connection, context, original.run_id, "run.read")
                    output_step = original
            self._access(connection, context, output_step.step_id, "result.read")
            result = None
            if output_step.status == "Succeeded" and output_step.result_ref is not None:
                row = self.results.row(connection, output_scope, output_step.result_ref)
                if (row["resource_type"], row["object_id"]) != ("step_output", output_step.step_id):
                    raise PermissionError("前置步骤没有绑定可读取的原结果")
                result = self.results.read(
                    connection, output_scope, output_step.result_ref,
                ).model_dump(mode="json")
                content = result["content"]
                if isinstance(content, dict):
                    observation = content.get("output")
                    if isinstance(observation, dict) and "ontology_observation" in observation:
                        tool = OntologyToolRequest.model_validate(
                            observation["ontology_observation"],
                        )
                        if tool.tool_id == "stage_ontology_action":
                            raise PermissionError("暂存动作不能作为可重放的观察结果")
                        resource = read_resource(tool.tool_id, tool.arguments, application_id)
                        access = self._access(connection, context, resource, "object.read")
                        current = read_ontology(connection, access, tool.tool_id, tool.arguments)
                        content["output"] = {
                            "ontology_observation": tool.model_dump(mode="json"), "result": current,
                        }
            elif step.status != "Skipped":
                raise ValueError("Agent 前置步骤缺少有效输出")
            steps.append({"node_key": node_key, "status": step.status, "result": result})
        waits = connection.execute(
            text(
                "SELECT wait_id,document->>'object_id' AS object_id FROM runtime.wait "
                "WHERE environment_id=:environment_id AND organization_id=:organization_id "
                "AND run_id=:run_id AND step_id=:step_id AND kind='HUMAN' AND status='Resolved' "
                "ORDER BY wait_id"
            ),
            {**scope.parameters(), "step_id": lease.step_id},
        ).all()
        for wait in waits:
            if self.questions is None:
                raise ValueError("当前步骤需要人工决定的授权读取服务")
            question_access = self._access(
                connection, context, UUID(wait.object_id), "wait.create",
            )
            decision = self.questions.read_decision(
                connection, question_access, lease, wait.wait_id,
            )
            decisions.append({
                "decision_ref": str(decision.decision_ref),
                "object_version": decision.object_version,
                "parameter_hash": decision.parameter_hash,
                "resolution": decision.decision.model_dump(mode="json"),
            })
        return {"dependencies": steps, "decisions": decisions}
