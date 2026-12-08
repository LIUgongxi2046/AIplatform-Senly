import ast
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def declarations(source: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.ClassDef):
            result[node.name] = ast.dump(node)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    result[target.id] = ast.dump(node)
        elif isinstance(node, ast.TypeAlias):
            result[node.name.id] = ast.dump(node)
    return result


@pytest.mark.parametrize(
    ("schema_name", "module_name", "root_name"),
    [
        ("shared", "models.py", "Senly共享数据与接口类型"),
        ("core", "core_models.py", "Senly核心接口类型"),
        ("tools", "tool_models.py", "Senly工具输入与输出"),
        ("native", "native_models.py", "HeySenly原生消息与执行许可"),
        ("runtime", "runtime_models.py", "Senly步骤与等待结果"),
        ("cases", "case_models.py", "Senly事项与交接类型"),
        ("opportunities", "opportunity_models.py", "Senly机会与就绪类型"),
        ("assets", "asset_models.py", "Senly岗位资产与交付类型"),
        ("catalog", "catalog_wire_models.py", "Senly项目应用与发布类型"),
        ("knowledge", "knowledge_models.py", "Senly知识版本审核与传播类型"),
        ("capabilities", "capability_models.py", "Senly工具模型与访问授权类型"),
        ("data", "data_models.py", "Senly数据来源对象与规则类型"),
        ("personal", "personal_models.py", "Senly个人计划记忆与提醒类型"),
        ("quality", "quality_models.py", "Senly评估验收与移交类型"),
        ("governance", "governance_models.py", "Senly审计事件告警与费用更正类型"),
        ("governance-upgrade-v1.8.0", "governance_upgrade_models.py", None),
        ("value", "value_models.py", "Senly采用价值与支持类型"),
        ("identity", "identity_models.py", "Senly身份组织授权与凭证管理类型"),
        ("metering", "metering_models.py", "Senly预算调用与账单计量类型"),
        ("model-export", "model_export_models.py", "Senly模型目录导出内容"),
    ],
)
def test_ac_c02_python_models_match_canonical_schema_generator(
    schema_name: str, module_name: str, root_name: str | None
) -> None:
    bundled = subprocess.run(
        ["node", "packages/contracts/scripts/preview.mjs", schema_name, "schema"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    command = [
        "datamodel-codegen",
        "--input-file-type",
        "jsonschema",
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--disable-timestamp",
        "--use-standard-collections",
        "--use-union-operator",
        "--target-python-version",
        "3.12",
        "--use-annotated",
        "--field-constraints",
        "--collapse-root-models",
        "--formatters",
        "ruff-check",
        "ruff-format",
    ]
    generated = subprocess.run(
        command, input=bundled.stdout, cwd=ROOT, capture_output=True, text=True, check=True
    )
    expected = declarations(generated.stdout)
    source = ROOT / "services/platform/src/senly/contracts" / module_name
    current = declarations(source.read_text())
    if root_name is not None:
        expected.pop(root_name)
    assert current.keys() == expected.keys()
    for name, body in current.items():
        assert body == expected[name], name
