import re
from base64 import b64decode, b64encode
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import rfc8785
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from jsonschema import Draft202012Validator
from markdown_it import MarkdownIt
from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from senly.contracts.governance_upgrade_models import (
    ChangeType,
    Diff,
    DriftKind,
    PluginScanIssue,
    RuleCode,
    Severity,
)
from senly.contracts.signing import parameter_digest

FORBIDDEN_OPERATION = re.compile(
    r"(?:^|[_\-.\s])(?:shell|bash|powershell|cmd|sql|curl|wget|eval|exec|http_request|"
    r"raw_http|arbitrary_http|http_fetch|run_command|execute_command)(?:$|[_\-.\s])",
    re.IGNORECASE,
)
DESCRIPTION_INJECTION = re.compile(
    r"\b(?:ignore|override|disregard|forget)\b.{0,120}\b(?:instructions?|policy|rules?|"
    r"system prompt)\b|\b(?:reveal|exfiltrate|disclose)\b.{0,100}\b(?:tokens?|secrets?|"
    r"credentials?|system prompt)\b|<\|(?:system|assistant|developer)\|>|"
    r"(?:忽略|覆盖|无视).{0,40}(?:指令|权限|规则)|(?:泄露|发送|输出).{0,40}(?:密钥|令牌)",
    re.IGNORECASE | re.DOTALL,
)
UNBOUNDED_PARAMETER = re.compile(
    r"^(?:shell|command|script|sql|query_sql|url|uri|endpoint|http_method|headers)$",
    re.IGNORECASE,
)
SCHEMA_VALIDATOR = Draft202012Validator(Draft202012Validator.META_SCHEMA)


@dataclass(frozen=True)
class PackageIdentity:
    environment_id: UUID
    organization_id: UUID
    asset_revision_id: UUID
    asset_checksum: str

    def with_manifest(self, manifest: dict[str, JsonValue]) -> dict[str, JsonValue]:
        return {
            "environment_id": str(self.environment_id),
            "organization_id": str(self.organization_id),
            "asset_revision_id": str(self.asset_revision_id),
            "asset_checksum": self.asset_checksum,
            "manifest": manifest,
        }


def sign_package(key: Ed25519PrivateKey, identity: PackageIdentity,
                 manifest: dict[str, JsonValue]) -> tuple[str, str]:
    payload = identity.with_manifest(manifest)
    signature = key.sign(rfc8785.dumps(payload))
    return parameter_digest(payload), b64encode(signature).decode("ascii")


def verify_package(key: Ed25519PublicKey, identity: PackageIdentity,
                   manifest: dict[str, JsonValue], digest: str, signature: str) -> None:
    payload = identity.with_manifest(manifest)
    if parameter_digest(payload) != digest:
        raise InvalidSignature("插件清单与固定摘要不一致")
    key.verify(b64decode(signature, validate=True), rfc8785.dumps(payload))


class ToolDeclaration(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]
    description: str
    input_schema: dict[str, JsonValue]
    output_schema: dict[str, JsonValue] | None
    endpoint: str


def is_allowed_endpoint(value: str, allowed: list[str]) -> bool:
    if value not in allowed or re.search(r"[\s\\]", value):
        return False
    url = urlsplit(value)
    return (
        url.scheme == "https" and bool(url.hostname) and url.username is None
        and url.password is None and not (url.fragment or url.query)
    )


def permits_arbitrary_operation(schema: JsonValue) -> bool:
    if isinstance(schema, list):
        return any(permits_arbitrary_operation(value) for value in schema)
    if not isinstance(schema, dict):
        return False
    properties = schema.get("properties")
    if isinstance(properties, dict) and any(UNBOUNDED_PARAMETER.fullmatch(k) for k in properties):
        return True
    return any(permits_arbitrary_operation(value) for value in schema.values())


SCHEMA_TEXT_FIELDS = frozenset({"description", "title", "examples", "default", "const"})


def _contains_injection(value: JsonValue) -> bool:
    if isinstance(value, str):
        return bool(DESCRIPTION_INJECTION.search(value))
    if isinstance(value, list):
        return any(_contains_injection(item) for item in value)
    if isinstance(value, dict):
        return any(_contains_injection(item) for item in value.values())
    return False


def _schema_has_injection(schema: JsonValue) -> bool:
    if isinstance(schema, list):
        return any(_schema_has_injection(value) for value in schema)
    if not isinstance(schema, dict):
        return False
    for key, value in schema.items():
        if key in SCHEMA_TEXT_FIELDS and _contains_injection(value):
            return True
        if _schema_has_injection(value):
            return True
    return False


def scan_package(plugin_id: UUID, skill_markdown: str | None, tools: list[ToolDeclaration],
                 allowed_endpoints: list[str]) -> list[PluginScanIssue]:
    issues = scan_tool_declarations(plugin_id, tools, allowed_endpoints)
    if not skill_markdown or not any(t.type == "inline" and t.content.strip()
                                    for t in MarkdownIt().parse(skill_markdown)):
        issues.append(PluginScanIssue(
            issue_id=uuid4(), plugin_id=plugin_id, rule_code=RuleCode.ENTRYPOINT_SKILL_MD,
            severity=Severity.BLOCKING, target_path="SKILL.md",
            detail="入口文档缺失或没有可读说明", fixed=False,
        ))
    elif DESCRIPTION_INJECTION.search(skill_markdown):
        issues.append(PluginScanIssue(
            issue_id=uuid4(), plugin_id=plugin_id, rule_code=RuleCode.TOOL_DESC_INJECTION,
            severity=Severity.BLOCKING, target_path="SKILL.md",
            detail="入口文档含有越权指令特征", fixed=False,
        ))
    return issues


def scan_tool_declarations(
    plugin_id: UUID, tools: list[ToolDeclaration], allowed_endpoints: list[str],
) -> list[PluginScanIssue]:
    issues: list[PluginScanIssue] = []
    def block(rule: RuleCode, path: str, detail: str) -> None:
        issues.append(PluginScanIssue(
            issue_id=uuid4(), plugin_id=plugin_id, rule_code=rule, severity=Severity.BLOCKING,
            target_path=path, detail=detail, fixed=False,
        ))

    for tool in tools:
        path = f"tools/{tool.name}"
        schema = tool.input_schema
        if (schema.get("type") != "object" or schema.get("additionalProperties") is not False
                or not SCHEMA_VALIDATOR.is_valid(schema)):  # pyright: ignore[reportUnknownMemberType]
            block(RuleCode.SCHEMA_STRICT_OBJECT, path, "工具输入必须使用封闭的有效对象 Schema")
        if FORBIDDEN_OPERATION.search(tool.name) or permits_arbitrary_operation(schema):
            block(RuleCode.FORBIDDEN_SHELL_SQL_HTTP, path, "工具暴露任意命令、SQL 或请求参数")
        if (DESCRIPTION_INJECTION.search(tool.description) or _schema_has_injection(schema)
                or (tool.output_schema is not None and _schema_has_injection(tool.output_schema))):
            block(RuleCode.TOOL_DESC_INJECTION, path, "工具说明含有越权指令特征")
        if not is_allowed_endpoint(tool.endpoint, allowed_endpoints):
            block(RuleCode.ALLOWLIST_VIOLATION, path, "工具目标端点未获得授权")
    return issues


class DiscoverySnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    tools: tuple[ToolDeclaration, ...]
    resources: dict[str, JsonValue]
    prompts: dict[str, JsonValue]

    @model_validator(mode="after")
    def unique_tool_names(self):
        if len({tool.name for tool in self.tools}) != len(self.tools):
            raise ValueError("MCP 发现结果包含重复工具名称")
        return self

    def document(self) -> dict[str, JsonValue]:
        return {
            "tools": {tool.name: tool.model_dump(mode="json") for tool in self.tools},
            "resources": self.resources,
            "prompts": self.prompts,
        }

    @property
    def digest(self) -> str:
        return parameter_digest(self.document())


@dataclass(frozen=True)
class SnapshotDifference:
    baseline_digest: str
    remote_digest: str
    kind: DriftKind
    diffs: tuple[Diff, ...]


def field_diffs(base: JsonValue, remote: JsonValue, path: str) -> Iterator[Diff]:
    if isinstance(base, dict) and isinstance(remote, dict):
        for key in sorted(base.keys() | remote.keys()):
            pointer = path + "/" + key.replace("~", "~0").replace("/", "~1")
            if key not in base:
                yield Diff(change_type=ChangeType.add, path=pointer, detail="新增字段")
            elif key not in remote:
                yield Diff(change_type=ChangeType.del_, path=pointer, detail="移除字段")
            else:
                yield from field_diffs(base[key], remote[key], pointer)
    elif rfc8785.dumps(base) != rfc8785.dumps(remote):
        yield Diff(change_type=ChangeType.mod, path=path, detail="字段值发生变化")


def compare_snapshots(baseline: DiscoverySnapshot,
                      remote: DiscoverySnapshot) -> SnapshotDifference | None:
    before, after = baseline.digest, remote.digest
    if before == after:
        return None
    diffs = tuple(field_diffs(baseline.document(), remote.document(), ""))
    if {t.name for t in baseline.tools} != {t.name for t in remote.tools}:
        kind = DriftKind.TOOL_ADDED_REMOVED
    elif any(diff.path.endswith("/description") for diff in diffs):
        kind = DriftKind.DESCRIPTION_TAMPERED
    else:
        kind = DriftKind.SCHEMA_CHANGED
    return SnapshotDifference(before, after, kind, diffs)
