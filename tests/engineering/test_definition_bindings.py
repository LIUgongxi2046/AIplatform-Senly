import hashlib
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import pytest
from pydantic import ValidationError
from senly.contracts.bindings import DefinitionSchemaBinding
from senly.contracts.publication import ContractBundle, verify_publication
from senly.contracts.registry import SchemaRegistry

ROOT = Path(__file__).resolve().parents[2]
VERSION = uuid5(NAMESPACE_URL, "SIMULATED/definition/document")
SOURCE = ROOT / "design/lld/sample_dataset.json"
DIGEST = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
SCHEMA_URI = (ROOT / "design/lld/sample.schema.json").as_uri()


@pytest.mark.parametrize("kind", ["SOURCE", "PARAMETERS"])
def test_precise_definition_binding_validates_actual_document(kind: str) -> None:
    schema = json.loads((ROOT / "design/lld/sample.schema.json").read_text())
    registry = SchemaRegistry(schema, base_uri=SCHEMA_URI)
    binding = DefinitionSchemaBinding(
        tool_id="query_business_object",
        definition_version=VERSION,
        definition_sha256=DIGEST,
        source_schema_ref=SCHEMA_URI,
        parameter_schema_ref=SCHEMA_URI,
    )
    registry.validate_definition_content(
        json.loads(SOURCE.read_text()),
        binding=binding,
        tool_id="query_business_object",
        definition_version=VERSION,
        definition_sha256=DIGEST,
        content_kind=kind,
    )
    with pytest.raises(ValueError, match="不一致"):
        registry.validate_definition_content(
            json.loads(SOURCE.read_text()),
            binding=binding,
            tool_id="prepare_action",
            definition_version=VERSION,
            definition_sha256=DIGEST,
            content_kind=kind,
        )
    with pytest.raises(ValueError, match="不符合Schema"):
        registry.validate_definition_content(
            {},
            binding=binding,
            tool_id="query_business_object",
            definition_version=VERSION,
            definition_sha256=DIGEST,
            content_kind=kind,
        )


def test_missing_precise_binding_is_rejected() -> None:
    with pytest.raises(ValidationError, match="必须绑定"):
        DefinitionSchemaBinding(
            tool_id="query_business_object", definition_version=VERSION, definition_sha256=DIGEST
        )


def test_required_definition_versions_publish_and_missing_version_rejects(
    contract_bundle: ContractBundle,
) -> None:
    binding = DefinitionSchemaBinding(
        tool_id="query_business_object",
        definition_version=VERSION,
        definition_sha256=DIGEST,
        source_schema_ref=SCHEMA_URI,
    )
    bundle = ContractBundle(
        schema_version="1.0.0",
        artifacts=contract_bundle.artifacts,
        definition_bindings=(binding,),
    )
    verify_publication(
        bundle,
        ROOT,
        set(),
        {"query_business_object"},
        required_definitions={("query_business_object", VERSION)},
    )
    with pytest.raises(ValueError, match="精确Schema绑定"):
        verify_publication(
            bundle,
            ROOT,
            set(),
            {"query_business_object"},
            required_definitions={
                ("query_business_object", uuid5(NAMESPACE_URL, "SIMULATED/definition/other"))
            },
        )
