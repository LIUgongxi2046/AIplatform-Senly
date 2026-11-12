import json
from pathlib import Path

from pydantic import BaseModel
from senly.contracts.registry import SchemaRegistry
from senly.contracts.runtime_models import StepResult, WaitResult

ROOT = Path(__file__).resolve().parents[2]


def test_ac_c02_runtime_models_preserve_all_declared_fields() -> None:
    schema = json.loads((ROOT / "design/lld/runtime.schema.json").read_text())
    dependencies = [
        json.loads((ROOT / f"design/lld/{name}.schema.json").read_text())
        for name in ("shared", "tools")
    ]
    registry = SchemaRegistry(schema, dependencies=dependencies)
    models: dict[str, type[BaseModel]] = {"StepResult": StepResult, "WaitResult": WaitResult}
    registry.require_definitions(models)
    for name, model in models.items():
        definition = schema["$defs"][name]
        assert set(model.model_fields) == set(definition["properties"])
        assert {key for key, field in model.model_fields.items() if field.is_required()} == set(
            definition["required"]
        )
