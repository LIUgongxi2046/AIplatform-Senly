from typing import Any
from uuid import uuid5

from senly.contracts.signing import parameter_digest
from senly.runtime.admission import SCHEMA_DEBUG_NODE, SCHEMA_DEBUG_REPORT
from senly.runtime.results import ResultStore, RunScope
from sqlalchemy import text
from sqlalchemy.engine import Connection, Row

EVALUATION_RECEIPT = "urn:senly:lld:quality:1.0.0#/$defs/EvaluationExecutionReceipt"
EVALUATION_REPORT = "urn:senly:lld:quality:1.0.0#/$defs/EvaluationExecutionReport"
EVALUATION_OBSERVATION = "urn:senly:lld:quality:1.0.0#/$defs/EvaluationSchemaObservation"


def register_evaluation_receipt(results: ResultStore) -> None:
    results.registry.require_schema_references((EVALUATION_RECEIPT,))
    results.schema_versions[EVALUATION_RECEIPT] = "1.0.0"


def verify_evaluation_completion(connection: Connection, scope: RunScope) -> bool:
    row = connection.execute(text("""
        SELECT e.evaluation_id,e.manifest_id,e.snapshot,e.dependency_snapshot,e.fixed_samples,
               q.report,q.observations,r.content
        FROM quality.evaluation e JOIN quality.evaluation_result q
            USING(environment_id,organization_id,evaluation_id)
        JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id)
        JOIN runtime.result r ON (r.environment_id,r.organization_id,r.run_id,r.result_ref)
            =(e.environment_id,e.organization_id,e.run_id,q.result_ref)
        WHERE e.environment_id=:environment_id AND e.organization_id=:organization_id
          AND e.run_id=:run_id AND s.status='Succeeded' AND s.result_ref=q.result_ref
          AND r.resource_type='step_output' AND r.object_id=e.step_id AND r.schema_id=:schema
          AND r.schema_version='1.0.0'
    """), {**scope.parameters(), "schema": EVALUATION_RECEIPT}).one_or_none()
    if row is None:
        return False
    samples = row.report["samples"]
    evidence = [item["actual_result_ref"] for item in samples]
    integrity = (
        row.content["evaluation_id"] == row.report["evaluation_id"] == str(row.evaluation_id)
        and row.content["snapshot_sha256"] == row.report["snapshot_sha256"]
        == row.snapshot["snapshot_sha256"]
        and [item["sample"] for item in samples] == row.fixed_samples
        and len(evidence) == len(row.observations) and set(evidence) == row.observations.keys()
        and row.content["report_sha256"] == parameter_digest({
            "report": row.report, "observations": row.observations,
        })
    )
    if not integrity:
        return False
    pinned = row.dependency_snapshot.get("workflow_execution")
    if pinned is None or "sample_input_checksums" not in pinned:
        return all("case_run_id" not in item for item in row.observations.values())
    children = connection.execute(text("""
        SELECT c.run_id,c.status,c.admission->'evaluation_sample'->>'sample_id' AS sample_id,
               o.result_ref,o.content,w.wait_id,w.status AS wait_status,w.decision_ref
        FROM runtime.run c JOIN runtime.result o USING(environment_id,organization_id,run_id)
        LEFT JOIN runtime.wait w ON (w.environment_id,w.organization_id,w.run_id)
            =(c.environment_id,c.organization_id,c.run_id)
          AND w.document->>'wake_condition_ref'='workflow-debug-review'
        WHERE c.environment_id=:environment_id AND c.organization_id=:organization_id
          AND c.parent_run_id=:run_id AND c.manifest_id=:manifest_id
          AND c.admission->'evaluation_sample'->>'evaluation_id'=:evaluation_id
          AND o.schema_id=:schema AND o.resource_type='step_output'
    """), {**scope.parameters(), "manifest_id": row.manifest_id,
           "evaluation_id": str(row.evaluation_id), "schema": SCHEMA_DEBUG_REPORT})
    observed: dict[str, Row[Any]] = {}
    for child in children:
        if child.status in {"Succeeded", "Failed"}:
            expected_result = uuid5(child.run_id, SCHEMA_DEBUG_NODE)
        elif child.wait_id is not None and child.status == child.wait_status:
            expected_result = uuid5(child.wait_id, "workflow-review-report")
        else:
            continue
        if child.result_ref == expected_result:
            observed[str(child.run_id)] = child
    if len(observed) != len(samples):
        return False
    for sample in samples:
        item = row.observations[sample["actual_result_ref"]]
        child = observed.get(item.get("case_run_id"))
        if child is None or child.content.get("workflow") is None:
            return False
        workflow = child.content["workflow"]
        if child.wait_id is not None:
            review = next((step for step in workflow["steps"] if step.get("wait_id") == str(
                child.wait_id,
            )), None)
            if review is None or (child.wait_status == "Resolved" and (
                child.decision_ref is None or review.get("decision_ref") != str(child.decision_ref)
            )) or (child.wait_status == "Rejected" and child.decision_ref is None):
                return False
        output = workflow.get("output")
        digest = parameter_digest(output) if output is not None else None
        if (
            item["sample_id"] != child.sample_id
            or item["sample_id"] != sample["sample"]["sample_id"]
            or item["input_ref"] != sample["sample"]["input_ref"]
            or item["input_checksum"] != pinned["sample_input_checksums"][child.sample_id]
            or item["case_result_ref"] != str(child.result_ref)
            or item["run_state"] != child.status
            or item["output_sha256"] != digest
            or workflow["revision_ref"] != pinned["workflow_revision_ref"]
            or workflow["checksum"] != pinned["workflow_sha256"]
            or workflow["output_schema_checksum"] != pinned["output_schema_sha256"]
            or child.content["input_schema_checksum"] != pinned["input_schema_sha256"]
            or (sample["state"] == "Passed") != (
                child.status == "Succeeded" and digest == item["expected_sha256"]
            )
        ):
            return False
    return True
