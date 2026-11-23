from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from senly.cases.modes import (
    FinanceCheckItem,
    FinanceDisposal,
    FinanceDisposalItem,
    FinanceProfile,
    HrMaterial,
    HrProfile,
    InvestigationProfile,
    LegalCheckItem,
    LegalProfile,
    LegalSignature,
    ModeError,
    MultiOrganizationProfile,
    OrganizationShare,
    PlanOption,
    ReminderProfile,
    ResourcePlanProfile,
    delivery_next_status,
    next_status,
    parse_profile,
    signatures_complete,
)

NOW = datetime(2026, 11, 17, 8, 0, tzinfo=UTC)
DEADLINE = NOW + timedelta(hours=8)


def investigation() -> InvestigationProfile:
    return InvestigationProfile(
        object_type="order",
        query_scope="订单 ORD-1106-24816",
        filters={"store": "SIMULATED-store"},
        data_as_of=NOW,
        snapshot_ref="urn:senly:simulation:investigation:1",
        object_ids=["ORD-1106-24816"],
        plan_options=["联系物流复核", "等待更新", "转交主管"],
        resource_constraint="今天 16:00 前反馈",
    )


def resource_plan(*, satisfied: bool) -> ResourcePlanProfile:
    return ResourcePlanProfile(
        objective="补齐门店安全库存",
        resource_refs=["WMS-LOT-261005"],
        constraint_version=uuid4(),
        constraints_satisfied=satisfied,
        plans=[
            PlanOption(
                name="方案甲",
                parameter_summary="补货 56 盒",
                cost=Decimal("672.00"),
                estimated_benefit=Decimal("1800.00"),
                constraints_satisfied=satisfied,
            )
        ],
        selected_plan="方案甲",
    )


def finance() -> FinanceProfile:
    return FinanceProfile(
        period="2026年10月",
        entity="SIMULATED运营中心",
        statement_ref="BILL-202610-086",
        statement_version="1",
        source_amount=Decimal("128460.00"),
        statement_amount=Decimal("128680.00"),
        difference_reason="2 笔运费归属待核查",
        check_items=[
            FinanceCheckItem(
                name="运费归属",
                source_location="账单第 4 页",
                fact="2 笔运费跨账期",
                owner=uuid4(),
            )
        ],
        disposal_items=[
            FinanceDisposalItem(
                object_name="运费凭证",
                expected="运输费用凭证 2 份",
                boundary="本账期",
                verified=True,
            )
        ],
        original_approval_ref="FIN-APP-1107-028",
    )


def hr() -> HrProfile:
    return HrProfile(
        request_type="在职证明",
        applicant="SIMULATED员工",
        applicant_id=uuid4(),
        organization="SIMULATED运营中心",
        purpose="个人事务",
        policy="员工服务管理办法 v2.1",
        delivery_method="电子文件",
        material_scope="本人身份与在职信息",
        materials=[
            HrMaterial(
                name="在职信息",
                source="身份目录",
                version="v1",
                delivery_condition="本人申请",
            )
        ],
    )


def legal() -> LegalProfile:
    return LegalProfile(
        material_name="年度服务合同续签材料",
        purpose="合同专业复核",
        version="v1.3",
        policy_basis="采购合同管理办法 v3.0",
        clauses=["第 4 条", "第 8 条", "第 12 条"],
        pending_check="服务范围与付款条件",
        professional_owner=uuid4(),
        checks=[
            LegalCheckItem(
                item="服务范围",
                location="第 4 条",
                fact="范围与原合同一致",
                owner=uuid4(),
            )
        ],
        required_signers=["法务", "行政"],
    )


def test_reminder_requires_resolution_before_completion() -> None:
    profile = ReminderProfile(
        rule_ref="urn:senly:simulation:rule:1",
        trigger_key="SIMULATED-trigger-1",
        priority_reason="高优先级",
    )
    with pytest.raises(ModeError):
        next_status("reminder", "complete", "AwaitingAcceptance", profile, now=NOW)
    profile.stage = "AwaitingAcceptance"
    assert (
        next_status("reminder", "complete", "AwaitingAcceptance", profile, now=NOW)
        == "Completed"
    )


def test_investigation_snapshot_and_plan_are_required_for_decision() -> None:
    profile = investigation()
    with pytest.raises(ModeError):
        next_status(
            "investigation", "decide", "InProgress", profile, decision="confirm", now=NOW
        )
    profile.conclusion = "运输节点更新延迟"
    profile.selected_plan = "联系物流复核"
    assert (
        next_status("investigation", "decide", "InProgress", profile, decision="confirm", now=NOW)
        == "AwaitingAcceptance"
    )
    assert profile.filters["store"] == "SIMULATED-store"


def test_resource_plan_rejects_unsatisfied_constraints() -> None:
    profile = resource_plan(satisfied=False)
    with pytest.raises(ModeError):
        next_status(
            "resource_plan", "decide", "InProgress", profile, decision="confirm", now=NOW
        )


def test_resource_plan_confirmation_requires_adjustment_recheck() -> None:
    profile = resource_plan(satisfied=True)
    profile.plans[0].constraints_satisfied = False
    with pytest.raises(ModeError):
        next_status(
            "resource_plan", "decide", "InProgress", profile, decision="confirm", now=NOW
        )


def test_multi_organization_exit_keeps_unresolved_responsibility() -> None:
    profile = MultiOrganizationProfile(
        shares=[
            OrganizationShare(
                organization_id=uuid4(),
                shared_fields=["case_id", "status"],
                shared_actions=["handoff.accept"],
                state="Joined",
            )
        ],
        private_field_policy="只共享明确列出的字段",
        unresolved_organization_ids=[uuid4()],
    )
    assert next_status("multi_organization", "org_exit", "InProgress", profile, now=NOW) == (
        "WaitingExternal"
    )
    with pytest.raises(ModeError):
        next_status("multi_organization", "complete", "AwaitingAcceptance", profile, now=NOW)


def test_finance_difference_is_computed_and_disposal_needs_confirmation() -> None:
    profile = finance()
    assert profile.difference_amount == Decimal("220.00")
    with pytest.raises(ModeError):
        next_status("finance_discrepancy", "disposal", "InProgress", profile, now=NOW)
    profile.quality_state = "Passed"
    assert (
        next_status(
            "finance_discrepancy", "decide", "InProgress", profile, decision="confirm", now=NOW
        )
        == "InProgress"
    )


def test_finance_completion_requires_received_result() -> None:
    profile = finance()
    with pytest.raises(ModeError):
        next_status("finance_discrepancy", "complete", "AwaitingAcceptance", profile, now=NOW)
    profile.disposal = FinanceDisposal(
        explanation="运费跨账期入账",
        evidence_refs=["urn:senly:simulation:finance:evidence:1"],
        approval_ref="FIN-APP-1107-028",
        decided_at=NOW,
        decision_ref=uuid4(),
    )
    profile.receipt_state = "Received"
    assert (
        next_status("finance_discrepancy", "receipt", "InProgress", profile, now=NOW)
        == "AwaitingAcceptance"
    )
    assert next_status(
        "finance_discrepancy", "complete", "AwaitingAcceptance", profile, now=NOW
    ) == ("Completed")


def test_hr_submission_does_not_complete_before_receipt() -> None:
    profile = hr()
    with pytest.raises(ModeError):
        next_status("hr_service", "stage", "InProgress", profile, now=NOW)
    profile.process_ref = "HR-1107-026"
    assert next_status("hr_service", "stage", "InProgress", profile, now=NOW) == "InProgress"
    with pytest.raises(ModeError):
        next_status("hr_service", "complete", "AwaitingAcceptance", profile, now=NOW)
    profile.receipt_state = "Received"
    assert next_status("hr_service", "complete", "AwaitingAcceptance", profile, now=NOW) == (
        "Completed"
    )


def test_legal_countersign_requires_every_registered_signer_and_version() -> None:
    profile = legal()
    for role in ("法务", "行政"):
        profile.signatures.append(
            LegalSignature(
                role=role,
                material_version="v1.3",
                decision="Approved",
                evidence_refs=["urn:senly:simulation:signature:" + role],
                signed_at=NOW,
                signature_ref=uuid4(),
            )
        )
    assert signatures_complete(profile)
    status = next_status(
        "legal_material", "countersign", "InProgress", profile, decision="Approved", now=NOW
    )
    assert status == "AwaitingAcceptance"
    profile.version = "v1.4"
    assert not signatures_complete(profile)


def test_legal_receipt_rejects_material_without_complete_signatures() -> None:
    profile = legal()
    with pytest.raises(ModeError):
        next_status("legal_material", "receipt", "InProgress", profile, now=NOW)
    profile.signatures = [
        LegalSignature(
            role=role,
            material_version="v1.3",
            decision="Approved",
            evidence_refs=["urn:senly:simulation:signature:" + role],
            signed_at=NOW,
            signature_ref=uuid4(),
        )
        for role in ("法务", "行政")
    ]
    profile.receipt_state = "Received"
    assert (
        next_status("legal_material", "receipt", "InProgress", profile, now=NOW)
        == "AwaitingAcceptance"
    )
    assert next_status("legal_material", "complete", "AwaitingAcceptance", profile, now=NOW) == (
        "Completed"
    )


def test_notification_delivery_has_no_implicit_retry() -> None:
    assert delivery_next_status("Pending", "Delivered") == "Delivered"
    assert delivery_next_status("Delivered", "Received") == "Received"
    assert delivery_next_status("Unknown", "Delivered") == "Delivered"
    with pytest.raises(ModeError):
        delivery_next_status("Pending", "Received")
    with pytest.raises(ModeError):
        delivery_next_status("Failed", "Delivered")


def test_unknown_mode_and_unknown_profile_fields_are_rejected() -> None:
    with pytest.raises(ModeError):
        parse_profile("SIMULATED-unknown", {"mode": "SIMULATED-unknown"})
    with pytest.raises(ValueError):
        parse_profile("finance_discrepancy", {**finance().model_dump(), "amount": "1"})


def test_open_profile_requires_registered_object_and_plan() -> None:
    profile = parse_profile(
        "investigation",
        {
            **investigation().model_dump(),
            "object_ids": [str(UUID(int=1))],
        },
    )
    assert isinstance(profile, InvestigationProfile)
    assert profile.object_ids == [str(UUID(int=1))]
