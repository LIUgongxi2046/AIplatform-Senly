import base64
import json
import os
import sys
import tarfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import SecretStr, ValidationError
from senly.identity.secrets import SecretVersion, SimulatedSecretProvider

from deploy.archive import archive_evidence
from deploy.evidence import (
    EvidenceDocument,
    SignedEvidence,
    capture_inputs,
    changed_inputs,
    digest_file,
    record_command,
    resolve_artifact,
    seal_evidence,
    verify_evidence,
    write_json_once,
)


def test_input_snapshot_detects_modification_addition_and_deletion(tmp_path: Path) -> None:
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    data = inputs / "record.json"
    data.write_text(json.dumps({"mode": "SIMULATED", "version": 1}))
    before = capture_inputs(tmp_path, ("inputs",))
    data.write_text(json.dumps({"mode": "SIMULATED", "version": 2}))
    assert changed_inputs(before, capture_inputs(tmp_path, ("inputs",))) == ("inputs/record.json",)
    data.unlink()
    (inputs / "new.json").write_text(json.dumps({"mode": "SIMULATED"}))
    assert changed_inputs(before, capture_inputs(tmp_path, ("inputs",))) == (
        "inputs/new.json",
        "inputs/record.json",
    )


def test_default_inputs_include_office_type_declarations() -> None:
    root = Path(__file__).resolve().parents[2]
    before = capture_inputs(root)
    path = "typings/msoffcrypto/__init__.pyi"
    assert before[path] == digest_file(root / path)
    after = {**before, path: "0" * 64}
    assert changed_inputs(before, after) == (path,)


def test_missing_registered_input_fails_immediately(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        capture_inputs(tmp_path, ("missing",))


def test_evidence_files_are_created_once(tmp_path: Path) -> None:
    target = tmp_path / "evidence.json"
    write_json_once(target, {"mode": "SIMULATED"})
    with pytest.raises(FileExistsError):
        write_json_once(target, {"mode": "SIMULATED"})
    assert json.loads(target.read_text()) == {"mode": "SIMULATED"}
    assert target.stat().st_mode & 0o777 == 0o400


def test_signed_receipt_verifies_real_command_input_and_output(tmp_path: Path) -> None:
    inputs, output = tmp_path / "inputs", tmp_path / ".research_work/output"
    inputs.mkdir()
    output.mkdir(parents=True)
    data = inputs / "record.json"
    data.write_text(json.dumps({"mode": "SIMULATED", "source": "S008-C08"}))
    before = capture_inputs(tmp_path, ("inputs",))
    check = record_command(
        tmp_path,
        output,
        "json-read",
        (sys.executable, "-m", "json.tool", str(data)),
        dict(os.environ),
    )
    assert check.exit_code == 0
    now = datetime.now(UTC)
    document = EvidenceDocument(
        verification_scope="COMPONENT_CHECK",
        run_id=uuid4(),
        environment_class="DEVELOPMENT",
        data_mode="SIMULATED",
        started_at=check.started_at,
        finished_at=now,
        planned_checks=("json-read",),
        checks=(check,),
        inputs=before,
        input_roots=("inputs",),
        outputs={check.output_path: digest_file(output / check.output_path)},
        data_version="SIMULATED-v1",
        runtime_versions={"python": sys.version},
        source_changes=(),
        result="PASS",
    )
    key = Ed25519PrivateKey.generate()
    environment_id, consumer_id, credential_ref = uuid4(), uuid4(), uuid4()
    version = SecretVersion(
        credential_ref=credential_ref,
        version_id=uuid4(),
        environment_id=environment_id,
        consumer_ids=frozenset({consumer_id}),
        purpose="engineering.evidence.sign",
        valid_from=now - timedelta(seconds=1),
        valid_until=now + timedelta(minutes=5),
        revoked_at=None,
        value=SecretStr(base64.b64encode(key.private_bytes_raw()).decode("ascii")),
    )
    provider = SimulatedSecretProvider(consumer_id, (version,))
    receipt = seal_evidence(document, provider, credential_ref, environment_id)
    verify_evidence(tmp_path, output, receipt)
    private = output / "private"
    private.mkdir(mode=0o700)
    (private / "fixture.json").write_text(json.dumps({"data_mode": "SIMULATED"}))
    write_json_once(output / "receipt.json", receipt.model_dump(mode="json"))
    archive_path = archive_evidence(tmp_path, output)
    with tarfile.open(archive_path, "r:gz") as archive:
        assert set(archive.getnames()) == {"json-read.log", "receipt.json"}
    assert archive_path.stat().st_mode & 0o777 == 0o400
    with pytest.raises(FileExistsError):
        archive_evidence(tmp_path, output)
    restricted_output = tmp_path / ".research_work/restricted-evidence"
    restricted_output.mkdir()
    restricted_document = document.model_copy(
        update={
            "outputs": {"private/fixture.json": digest_file(private / "fixture.json")},
        }
    )
    restricted_receipt = seal_evidence(
        restricted_document, provider, credential_ref, environment_id
    )
    write_json_once(restricted_output / "receipt.json", restricted_receipt.model_dump(mode="json"))
    with pytest.raises(ValueError, match="公开归档不能包含私有"):
        archive_evidence(tmp_path, restricted_output)
    altered = receipt.model_dump(mode="json")
    altered["document"]["data_version"] = "SIMULATED-v2"
    with pytest.raises(InvalidSignature):
        verify_evidence(tmp_path, output, SignedEvidence.model_validate(altered))
    altered = receipt.model_dump(mode="json")
    altered["credential_version"] = str(uuid4())
    with pytest.raises(InvalidSignature):
        verify_evidence(tmp_path, output, SignedEvidence.model_validate(altered))
    (inputs / "added.json").write_text(json.dumps({"mode": "SIMULATED"}))
    with pytest.raises(ValueError, match="输入已经变化"):
        verify_evidence(tmp_path, output, receipt)
    with pytest.raises(ValidationError):
        EvidenceDocument.model_validate(
            {**document.model_dump(mode="json"), "planned_checks": ["json-read", "not-run"]}
        )


def test_evidence_path_cannot_escape_registered_root(tmp_path: Path) -> None:
    inside = tmp_path / "inside"
    inside.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text(json.dumps({"mode": "SIMULATED"}))
    with pytest.raises(ValueError):
        resolve_artifact(inside, "../outside.json")
