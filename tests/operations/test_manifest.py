import json
from pathlib import Path
from uuid import uuid4

import pytest
from pydantic import ValidationError

from deploy.manifest import DeploymentManifest

ROOT = Path(__file__).resolve().parents[2]


def test_deployment_template_records_missing_current_references() -> None:
    manifest = DeploymentManifest.model_validate_json(
        (ROOT / "deploy/deployment.template.json").read_text()
    )
    assert manifest.production_verification == "NOT_RUN"
    for environment in manifest.environments:
        with pytest.raises(ValueError, match="缺少必要引用"):
            environment.require_ready()
        with pytest.raises(ValueError, match="发布决定"):
            manifest.require_ready(environment.environment_class)


def test_environment_references_cannot_share_identity_or_database() -> None:
    payload = json.loads((ROOT / "deploy/deployment.template.json").read_text())
    identifier = str(uuid4())
    for environment in payload["environments"]:
        environment["database_ref"] = identifier
    with pytest.raises(ValidationError, match="环境引用需要独立"):
        DeploymentManifest.model_validate(payload)


def test_production_rejects_simulated_mode_and_plain_credentials() -> None:
    payload = json.loads((ROOT / "deploy/deployment.template.json").read_text())
    payload["environments"][2]["data_mode"] = "SIMULATED"
    with pytest.raises(ValidationError, match="生产环境需要真实"):
        DeploymentManifest.model_validate(payload)
    payload = json.loads((ROOT / "deploy/deployment.template.json").read_text())
    payload["environments"][2]["secret"] = "invalid-public-field"
    with pytest.raises(ValidationError):
        DeploymentManifest.model_validate(payload)


def test_monitoring_and_backup_templates_keep_current_missing_evidence() -> None:
    monitoring = json.loads((ROOT / "deploy/monitoring.template.json").read_text())
    assert len(monitoring["metrics"]) == 16
    assert monitoring["observation_status"] == "NOT_RUN"
    assert all(item["approved_threshold"] is None for item in monitoring["metrics"])
    assert monitoring["privacy"]["ordinary_logs_allow_credentials"] is False
    assert monitoring["privacy"]["ordinary_logs_allow_raw_content"] is False
    backup = json.loads((ROOT / "deploy/backup.template.json").read_text())
    assert len(backup["coverage"]) == 8
    assert backup["recovery_order"][3] == "APPLY_CURRENT_AUTHORIZATION_MODEL_STATE_AND_DELETION"
    assert backup["recovery_targets"]["measured_rto_seconds"] is None
    assert backup["recovery_targets"]["measured_rpo_seconds"] is None
    assert backup["restore_replays_business_actions"] is False
    assert backup["restore_replays_model_calls"] is False
    assert backup["restore_replays_native_input"] is False
