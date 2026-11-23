from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from senly.agent.verification import ModelVerificationEvidence, verify_model_evidence


@pytest.mark.parametrize(
    ("receipt_status", "amount_available", "expected", "endpoint", "usage"),
    [
        ("Completed", True, "Passed", "Passed", "Passed"),
        ("Completed", False, "Unknown", "Passed", "Unknown"),
        ("NotSent", True, "Failed", "Failed", "Passed"),
        ("Cancelled", False, "Failed", "Failed", "Unknown"),
        (None, False, "Unknown", "Unknown", "Unknown"),
    ],
)
def test_model_receipt_and_usage_join(
    receipt_status: str | None,
    amount_available: bool,
    expected: str,
    endpoint: str,
    usage: str,
) -> None:
    call_id, verification_id, profile_id = uuid4(), uuid4(), uuid4()
    receipt_ref = None if receipt_status is None else uuid4()
    evidence = ModelVerificationEvidence.model_validate({
        "call_id": call_id,
        "verification_id": verification_id,
        "profile_ref": profile_id,
        "receipt_status": receipt_status,
        "receipt_evidence_ref": receipt_ref,
        "usage_state": "Known" if amount_available else "Unknown",
        "actual_amount": "0.00000000" if amount_available else None,
        "required_check_ids": ("endpoint", "identity", "capability", "usage"),
    })
    deadline = datetime.now(UTC) + timedelta(minutes=1)
    report = verify_model_evidence(evidence, deadline=deadline)
    assert report.status == expected
    assert {
        check_id: (check.status, check.evidence_ref)
        for check_id, check in report.checks.items()
    } == {
        "endpoint": (endpoint, receipt_ref or call_id),
        "usage": (usage, call_id),
        "identity": ("Passed", verification_id),
        "capability": ("Passed", profile_id),
    }
    assert verify_model_evidence(evidence, deadline=deadline) == report
    with pytest.raises(TimeoutError, match="执行期限已到"):
        verify_model_evidence(evidence, deadline=datetime.now(UTC) - timedelta(seconds=1))


@pytest.mark.parametrize("required", [("usage", "usage"), ("endpoint", "unregistered")])
def test_model_verification_rejects_ambiguous_check_definitions(required: tuple[str, ...]) -> None:
    with pytest.raises(ValueError, match="核查项目"):
        ModelVerificationEvidence.model_validate({
            "call_id": uuid4(),
            "verification_id": uuid4(),
            "profile_ref": uuid4(),
            "receipt_status": None,
            "receipt_evidence_ref": None,
            "usage_state": "Unknown",
            "actual_amount": None,
            "required_check_ids": required,
        })
