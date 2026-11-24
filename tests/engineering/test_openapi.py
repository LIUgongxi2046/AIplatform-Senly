import json
from pathlib import Path

from markdown_it import MarkdownIt
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.runtime_models import (
    RunStepSpan,
    StepAttemptView,
    StepEvidenceNode,
    StepEvidenceView,
    StepEvidenceWait,
    StepOutputView,
    StepSpanPage,
    TechnicalRunItem,
    TechnicalRunPage,
    TechnicalRunSummary,
)
from senly.runtime.inspection import ArtifactView, StepView, TechnicalView
from senly.runtime.trigger_events import PluginEvent, WebhookEvent
from senly.runtime.webhooks import WebhookReceiptView

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_run_openapi_and_external_references_validate(
    contract_bundle: ContractBundle,
) -> None:
    run_bundle = contract_bundle.model_copy(update={
        "artifacts": tuple(artifact for artifact in contract_bundle.artifacts
                           if artifact.kind == "JSON_SCHEMA" or artifact.artifact_id == "runs"),
    })
    verify_publication(
        run_bundle, ROOT, {
            "receiveTriggerEvent", "receiveGitHubPush", "receiveFeishuMessage", "listRunArtifacts",
            "verifyWeComCallback", "receiveWeComMessage",
            "getRunTechnical", "listTechnicalRuns", "readRunStepOutput",
            "listRunStepSpans", "readRunStepEvidence",
            "startSchemaDebug", "listSchemaDebugRuns", "resumeSchemaDebugRun",
            "getWorkflowModelCall", "reconcileWorkflowModelCall",
        }, set(),
    )
    document = json.loads((ROOT / "services/platform/openapi/runs.openapi.json").read_bytes())
    schemas = document["components"]["schemas"]
    path = document["paths"]["/api/v1/triggers/{trigger_id}/events"]["post"]
    event = path["requestBody"]["content"]["application/json"]["schema"]
    assert set(event["properties"]) == PluginEvent.model_fields.keys()
    assert set(event["required"]) == WebhookEvent.model_fields.keys()
    assert event["dependentRequired"] == {"plugin": ["event"], "event": ["plugin"]}
    receipt = path["responses"]["202"]["content"]["application/json"]["schema"]
    assert set(receipt["properties"]) == WebhookReceiptView.model_fields.keys()
    github = document["paths"]["/api/v1/triggers/{trigger_id}/github"]["post"]
    event_header = next(parameter for parameter in github["parameters"]
                        if parameter["name"] == "X-GitHub-Event")
    assert set(event_header["schema"]["enum"]) == {"push", "ping"}
    assert "content" not in github["responses"]["204"]
    assert set(schemas["RunArtifactView"]["properties"]) == ArtifactView.model_fields.keys()
    assert set(schemas["RunTechnicalStep"]["properties"]) == StepView.model_fields.keys()
    runtime = json.loads((ROOT / "design/lld/runtime.schema.json").read_bytes())["$defs"]
    for model in (
        TechnicalRunItem, TechnicalRunPage, TechnicalRunSummary, StepOutputView,
        RunStepSpan, StepSpanPage, StepEvidenceView, StepEvidenceNode, StepAttemptView,
        StepEvidenceWait,
    ):
        assert set(runtime[model.__name__]["required"]) == model.model_fields.keys()
    detail = document["paths"]["/api/v1/runs/{run_id}/technical"]["get"]
    body = detail["responses"]["200"]["content"]["application/json"]["schema"]
    assert set(body["required"]) == TechnicalView.model_fields.keys()


def test_ac_c02_core_openapi_and_external_references_validate(
    contract_bundle: ContractBundle,
) -> None:
    tokens = MarkdownIt().enable("table").parse((ROOT / "design/LLD-BACK.md").read_text())
    tables: list[list[list[str]]] = []
    table: list[list[str]] = []
    row: list[str] | None = None
    for token in tokens:
        if token.type == "table_open":
            table = []
        elif token.type == "tr_open":
            row = []
        elif token.type == "inline" and row is not None:
            row.append(token.content)
        elif token.type == "tr_close" and row is not None:
            table.append(row)
            row = None
        elif token.type == "table_close":
            tables.append(table)
    core_table = next(values for values in tables if values[0][0] == "operation_id")
    expected = {name for values in core_table[1:] for name in values[0].split(" / ")}
    assert {"continueRun", "getRunContinuation", "listRunWaits"} <= expected
    assert {
        "getOriginalWrite", "reconcileOriginalWrite", "checkRunStatus", "listRunAuditEvents",
    } <= expected
    assert {
        "listTriggers", "setTriggerState", "listTriggerStateHistory", "receiveTriggerEvent",
    } <= expected
    assert {"queryBusinessDocument", "writeUpload", "reconcileUpload"} <= expected
    assert {"readRunStepOutput", "listRunStepSpans", "readRunStepEvidence"} <= expected
    assert len(expected) == 50
    verify_publication(contract_bundle, ROOT, expected, set())
