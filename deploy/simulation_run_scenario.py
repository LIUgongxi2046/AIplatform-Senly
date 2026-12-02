import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from senly.contracts.models import Authority, BusinessState, CreateRunRequest
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import TrustedExecutionContext
from senly.runtime.admission import Admission, NodeDefinition, SimulatedManifestProvider
from senly.runtime.results import ResultStore
from senly.runtime.service import RunService
from senly.runtime.simulation_parse import PARSE_INPUT_SCHEMA
from senly.runtime.stream import StreamStore
from sqlalchemy import create_engine


def actor(
    environment: UUID,
    organization: UUID,
    principal: UUID,
    resource: UUID,
    action: str,
) -> TrustedExecutionContext:
    return TrustedExecutionContext(
        environment_id=environment,
        organization_id=organization,
        resource_id=resource,
        action=action,
        purpose="SIMULATED-FR12",
        initiator_id=principal,
        executor_id=principal,
        department_id=None,
        responsible_employee_id=None,
        cost_center_id=None,
        budget_scope_id=None,
        delegation_id=None,
        delegation_approval_ref=None,
        grant_id=uuid4(),
        approval_ref=uuid4(),
        policy_version="1",
        initiator_policy_version="1",
        checked_at=datetime.now(UTC),
    )


def scenario(
    nodes: tuple[NodeDefinition, ...] = (NodeDefinition("compute"),),
) -> tuple[RunService, SimulatedManifestProvider, TrustedExecutionContext, CreateRunRequest]:
    root = Path(__file__).resolve().parents[1]
    documents = {
        path.name: json.loads(path.read_text())
        for path in (root / "design/lld").glob("*.schema.json")
        if path.name != "sample.schema.json"
    }
    input_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:senly:simulation:runtime-input:1.0.0",
        "type": "object",
        "additionalProperties": False,
    }
    answer_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "urn:senly:simulation:human-answer:1.0.0",
        "type": "object",
        "required": ["reason"],
        "properties": {"reason": {"type": "string", "minLength": 1}},
        "additionalProperties": False,
    }
    registry = SchemaRegistry(
        documents.pop("shared.schema.json"),
        [*documents.values(), input_schema, answer_schema, PARSE_INPUT_SCHEMA],
    )
    versions = {
        "urn:senly:lld:runtime:1.0.0#/$defs/StepResult": "1.0.0",
        "urn:senly:lld:shared:1.0.0#/$defs/MessageContent": "1.0.0",
        "urn:senly:lld:shared:1.0.0#/$defs/MessageResult": "1.0.0",
        "urn:senly:lld:tools:1.0.0#/$defs/ActionResult": "1.0.0",
        "urn:senly:simulation:human-answer:1.0.0": "1.0.0",
    }
    engine = create_engine(os.environ["SENLY_TEST_DATABASE_URL"], hide_parameters=True)
    results = ResultStore(registry, versions)
    app_id, manifest_id = uuid4(), uuid4()
    admission = Admission(
        app_id,
        manifest_id,
        "urn:senly:simulation:runtime-input:1.0.0",
        "SIMULATED-goal-v1",
        nodes,
        BusinessState(
            authority=Authority.NOT_APPLICABLE,
            object_id=None,
            state=None,
            version=None,
            evidence_refs=[],
            not_applicable_reason="SIMULATED运行目标没有源交易",
        ),
    )
    provider = SimulatedManifestProvider({manifest_id: admission})
    service = RunService(
        StreamStore(engine, results, timedelta(hours=1)),
        provider,
        mode="SIMULATED",
    )
    context = actor(uuid4(), uuid4(), uuid4(), app_id, "application.run")
    request = CreateRunRequest.model_validate(
        {
            "application_id": str(app_id),
            "manifest_id": str(manifest_id),
            "input": {"text": "SIMULATED持久运行", "resource_ids": [], "variables": {}},
            "purpose": context.purpose,
            "deadline_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
        }
    )
    return service, provider, context, request
