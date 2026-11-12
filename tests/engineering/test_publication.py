from pathlib import Path

import pytest
from senly.contracts.publication import ContractArtifact, ContractBundle, verify_publication

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_current_real_artifact_bundle_validates(contract_bundle: ContractBundle) -> None:
    verify_publication(
        contract_bundle,
        ROOT,
        required_operations={"createRun", "getRunSnapshot", "streamRun"},
        required_tools={"read_reference", "ask_user_question", "create_case"},
    )


def test_ac_c02_session_operation_is_registered(contract_bundle: ContractBundle) -> None:
    verify_publication(contract_bundle, ROOT, {"getSession"}, set())


def test_ac_c02_required_unregistered_operation_rejects_publication(
    contract_bundle: ContractBundle,
) -> None:
    with pytest.raises(ValueError, match="unregisteredOperation"):
        verify_publication(contract_bundle, ROOT, {"unregisteredOperation"}, set())


def test_ac_c02_artifact_digest_must_match_actual_file(contract_bundle: ContractBundle) -> None:
    bundle = contract_bundle
    artifacts = list(bundle.artifacts)
    artifacts[0] = ContractArtifact.model_validate(
        {**artifacts[0].model_dump(), "sha256": artifacts[1].sha256}
    )
    altered = ContractBundle(schema_version="1.0.0", artifacts=tuple(artifacts))
    with pytest.raises(ValueError, match="内容摘要不一致"):
        verify_publication(altered, ROOT, set(), set())


def test_ac_c02_identical_pinned_bundle_is_compatible(contract_bundle: ContractBundle) -> None:
    bundle = contract_bundle
    verify_publication(bundle, ROOT, set(), set(), previous=bundle)


def test_ac_c02_missing_actual_source_schema_blocks_object_tool(
    contract_bundle: ContractBundle,
) -> None:
    with pytest.raises(ValueError, match="发布缺少源字段Schema query_business_object"):
        verify_publication(contract_bundle, ROOT, set(), {"query_business_object"})


def test_ac_c02_missing_actual_parameter_schema_blocks_action_tool(
    contract_bundle: ContractBundle,
) -> None:
    with pytest.raises(ValueError, match="发布缺少动作参数Schema prepare_action"):
        verify_publication(contract_bundle, ROOT, set(), {"prepare_action"})
