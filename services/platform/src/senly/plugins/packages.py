from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from hmac import compare_digest
from typing import Annotated, Literal
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import AnyUrl, BaseModel, ConfigDict, Field
from sqlalchemy import MetaData, Table, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine, RowMapping

from senly.assets.tables import revision
from senly.contracts.governance_upgrade_models import (
    Category,
    IdentifierCode,
    OntologyDep,
    PluginPackage,
    PluginScanIssue,
    RuleCode,
    Severity,
    VisibilityScope,
)
from senly.contracts.models import RecoveryAction
from senly.contracts.signing import parameter_digest
from senly.contracts.versions import require_version_match
from senly.identity.errors import IdentityFailure
from senly.identity.models import TrustedExecutionContext
from senly.plugins.security import (
    PackageIdentity,
    ToolDeclaration,
    is_allowed_endpoint,
    scan_package,
    sign_package,
    verify_package,
)


def failure(status: int, code: str, message: str) -> IdentityFailure:
    recovery = RecoveryAction.REVISE_INPUT if status == 422 else RecoveryAction.CONTACT_OWNER
    return IdentityFailure(status, code, message, recovery)


def set_plugin_scope(connection: Connection, scope: TrustedExecutionContext) -> None:
    connection.execute(text("""
        SELECT set_config('senly.environment_id', :environment, true),
               set_config('senly.organization_id', :organization, true)
    """), {
        "environment": str(scope.environment_id), "organization": str(scope.organization_id),
    })


@contextmanager
def scoped_transaction(engine: Engine, scope: TrustedExecutionContext) -> Generator[Connection]:
    with engine.begin() as connection:
        set_plugin_scope(connection, scope)
        yield connection


def scoped(table: Table, scope: TrustedExecutionContext):
    return (table.c.environment_id == scope.environment_id,
            table.c.organization_id == scope.organization_id)


class ManifestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plugin_code: IdentifierCode
    version: Annotated[str, Field(min_length=1, max_length=64)]
    entrypoint: Literal["SKILL.md"]
    skill_refs: Annotated[list[IdentifierCode], Field(min_length=1)]
    mcp_tool_refs: list[IdentifierCode]
    context_profile_ref: IdentifierCode
    ontology_deps: list[OntologyDep]
    outbound_allowlist: list[AnyUrl]
    rfc8785_digest: Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")] | None = None


class PackageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_revision_id: UUID
    name: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
    category: Category
    visibility_scope: VisibilityScope
    position_ids: list[UUID]
    manifest: ManifestInput


class PackageActor(BaseModel):
    model_config = ConfigDict(frozen=True)

    context: TrustedExecutionContext
    position_ids: frozenset[UUID]
    can_develop: bool
    can_review: bool


@dataclass(frozen=True)
class PackageMaterials:
    skill_markdown: str | None
    tools: tuple[ToolDeclaration, ...]

    @property
    def digest(self) -> str:
        return parameter_digest({
            "skill_markdown": self.skill_markdown,
            "tools": [tool.model_dump(mode="json")
                      for tool in sorted(self.tools, key=lambda tool: tool.name)],
        })


type ResolveMaterials = Callable[
    [TrustedExecutionContext, UUID, ManifestInput], PackageMaterials
]


class ScanResult(BaseModel):
    package: PluginPackage
    issues: list[PluginScanIssue]


class PluginPackages:
    def __init__(self, engine: Engine, key: Ed25519PrivateKey, materials: ResolveMaterials,
                 egress_allowlist: frozenset[str]) -> None:
        self.engine = engine
        self.key = key
        self.materials = materials
        self.egress_allowlist = egress_allowlist
        self.packages = Table("plugin_package", MetaData(), schema="plugins", autoload_with=engine,
                              resolve_fks=False)
        self.issues = Table("plugin_scan_issue", MetaData(), schema="plugins", autoload_with=engine,
                            resolve_fks=False)

    def identity(self, connection: Connection, context: TrustedExecutionContext,
                 asset_revision_id: UUID) -> PackageIdentity:
        asset = connection.execute(
            select(revision.c.checksum, revision.c.status, revision.c.kind).where(
                *scoped(revision, context), revision.c.asset_revision_id == asset_revision_id,
            )
        ).one_or_none()
        if asset is None or asset.kind != "SKILL" or asset.status != "Published":
            raise failure(422, "PLUGIN_ASSET_UNAVAILABLE", "需要当前组织的已发布 Skill 修订")
        return PackageIdentity(context.environment_id, context.organization_id,
                               asset_revision_id, asset.checksum)

    @staticmethod
    def view(row: RowMapping) -> PluginPackage:
        return PluginPackage.model_validate({
            key: row[key] for key in (
                "plugin_id", "environment_id", "organization_id", "category", "name", "status",
                "visibility_scope", "signature", "submitted_by", "reviewed_by",
            )
        } | {"manifest": row["manifest_json"]["manifest"], "version": str(row["version"])})

    def create(self, context: TrustedExecutionContext, body: PackageRequest) -> PluginPackage:
        if (body.visibility_scope is VisibilityScope.ROLE_SCOPED) != bool(body.position_ids):
            raise failure(422, "PLUGIN_VISIBILITY_INVALID", "岗位可见设置需要指定岗位")
        with scoped_transaction(self.engine, context) as connection:
            identity = self.identity(connection, context, body.asset_revision_id)
        materials = self.materials(context, body.asset_revision_id, body.manifest)
        values = body.model_dump(mode="json", exclude={"asset_revision_id"})
        del values["manifest"]["rfc8785_digest"]
        values["materials_digest"] = materials.digest
        with scoped_transaction(self.engine, context) as connection:
            if self.identity(connection, context, body.asset_revision_id) != identity:
                raise failure(409, "PLUGIN_ASSET_CHANGED", "插件资产修订已经变化")
            digest, signature = sign_package(self.key, identity, values)
            if body.manifest.rfc8785_digest is not None and digest != body.manifest.rfc8785_digest:
                raise failure(422, "PLUGIN_DIGEST_MISMATCH", "插件清单与提交摘要不一致")
            values["manifest"]["rfc8785_digest"] = digest
            packages = self.packages
            result = connection.execute(insert(packages).values(
                environment_id=context.environment_id, organization_id=context.organization_id,
                plugin_id=uuid4(), name=body.name, status="Draft", category=body.category.value,
                plugin_code=body.manifest.plugin_code.root, plugin_version=body.manifest.version,
                visibility_scope=body.visibility_scope.value, manifest_json=values,
                asset_revision_id=identity.asset_revision_id, rfc8785_digest=digest,
                signature=signature, submitted_by=context.executor_id,
            ).on_conflict_do_nothing(index_elements=[
                packages.c.environment_id, packages.c.organization_id, packages.c.plugin_code,
                packages.c.plugin_version,
            ]).returning(packages)).mappings().one_or_none()
            if result is None:
                raise failure(409, "PLUGIN_REVISION_EXISTS", "该插件修订已经存在")
            return self.view(result)

    def lookup(self, connection: Connection, context: TrustedExecutionContext,
               key: UUID, *, lock: bool = False) -> RowMapping:
        query = select(self.packages).where(*scoped(self.packages, context),
                                            self.packages.c.plugin_id == key)
        result = connection.execute(
            query.with_for_update() if lock else query
        ).mappings().one_or_none()
        if result is None:
            raise failure(404, "PLUGIN_UNAVAILABLE", "当前组织没有对应插件")
        return result

    def verify(self, connection: Connection, context: TrustedExecutionContext,
               row: RowMapping) -> ManifestInput:
        identity = self.identity(connection, context, row["asset_revision_id"])
        values = row["manifest_json"]
        manifest = ManifestInput.model_validate(values["manifest"])
        unsigned = values | {"manifest": {k: v for k, v in values["manifest"].items()
                                           if k != "rfc8785_digest"}}
        digest, signature = sign_package(self.key, identity, unsigned)
        identity_fields = ("name", "category", "visibility_scope")
        if (digest != manifest.rfc8785_digest or digest != row["rfc8785_digest"]
                or not compare_digest(signature, row["signature"])
                or any(values[field] != row[field] for field in identity_fields)
                or manifest.plugin_code.root != row["plugin_code"]
                or manifest.version != row["plugin_version"]):
            raise failure(422, "PLUGIN_SIGNATURE_INVALID", "插件签名或固定清单不一致")
        verify_package(self.key.public_key(), identity, unsigned, digest, signature)
        return manifest

    def reports(self, connection: Connection, context: TrustedExecutionContext,
                key: UUID) -> list[PluginScanIssue]:
        fields = tuple(PluginScanIssue.model_fields)
        rows = connection.execute(select(*(self.issues.c[f] for f in fields)).where(
            *scoped(self.issues, context), self.issues.c.plugin_id == key,
        ).order_by(self.issues.c.rule_code, self.issues.c.target_path)).mappings()
        return [PluginScanIssue.model_validate(dict(row)) for row in rows]

    def get_report(self, context: TrustedExecutionContext, key: UUID) -> ScanResult:
        with scoped_transaction(self.engine, context) as connection:
            return ScanResult(package=self.view(self.lookup(connection, context, key)),
                              issues=self.reports(connection, context, key))

    def scan(self, context: TrustedExecutionContext, key: UUID, version: str) -> ScanResult:
        with scoped_transaction(self.engine, context) as connection:
            row = self.lookup(connection, context, key)
            require_version_match(version, row["version"])
            if row["status"] != "Draft" or row["submitted_by"] != context.executor_id:
                raise failure(403, "PLUGIN_SCAN_DENIED", "仅提交人可扫描当前草稿")
            manifest = self.verify(connection, context, row)
        materials = self.materials(context, row["asset_revision_id"], manifest)
        if materials.digest != row["manifest_json"]["materials_digest"]:
            raise failure(422, "PLUGIN_MATERIALS_CHANGED", "打包材料与签名清单不一致")
        declared = [str(endpoint) for endpoint in manifest.outbound_allowlist]
        approved = [url for url in declared if url in self.egress_allowlist]
        reports = scan_package(key, materials.skill_markdown, list(materials.tools), approved)
        if (len(approved) != len(declared)
                or any(not is_allowed_endpoint(url, approved) for url in declared)):
            reports.append(PluginScanIssue(
                issue_id=uuid4(), plugin_id=key, rule_code=RuleCode.ALLOWLIST_VIOLATION,
                severity=Severity.BLOCKING, target_path="manifest/outbound_allowlist",
                detail="插件声明了未获批准的外联地址", fixed=False,
            ))
        with scoped_transaction(self.engine, context) as connection:
            row = self.lookup(connection, context, key, lock=True)
            require_version_match(version, row["version"])
            self.verify(connection, context, row)
            for report in reports:
                connection.execute(self.issues.insert().values(
                    environment_id=context.environment_id, organization_id=context.organization_id,
                    **report.model_dump(mode="json"),
                ))
            package = self.transition(connection, context, row,
                                      "ScanFailed" if reports else "ReviewPending")
            return ScanResult(package=package, issues=reports)

    def approve(self, context: TrustedExecutionContext, key: UUID, version: str) -> PluginPackage:
        with scoped_transaction(self.engine, context) as connection:
            row = self.lookup(connection, context, key, lock=True)
            if context.executor_id == row["submitted_by"]:
                raise failure(403, "SELF_APPROVAL_DENIED", "提交人不能审核自己的插件")
            require_version_match(version, row["version"])
            if row["status"] != "ReviewPending":
                raise failure(422, "PLUGIN_REVIEW_NOT_READY", "仅通过安全扫描的插件可以签核")
            self.verify(connection, context, row)
            return self.transition(connection, context, row, "Published",
                                   reviewed_by=context.executor_id)

    def transition(self, connection: Connection, context: TrustedExecutionContext,
                   row: RowMapping, status: str, **values: UUID) -> PluginPackage:
        changed = connection.execute(self.packages.update().where(
            *scoped(self.packages, context), self.packages.c.plugin_id == row["plugin_id"],
        ).values(status=status, version=row["version"] + 1, **values)
            .returning(self.packages)).mappings().one()
        return self.view(changed)

    def market(self, actor: PackageActor) -> list[PluginPackage]:
        context = actor.context
        with scoped_transaction(self.engine, context) as connection:
            rows = connection.execute(select(self.packages).where(
                *scoped(self.packages, context),
            ).order_by(self.packages.c.name, self.packages.c.plugin_version)).mappings()
            return [self.view(row) for row in rows if (
                (row["status"] == "Published" or actor.can_review or
                 (actor.can_develop and row["submitted_by"] == context.executor_id)) and
                (row["visibility_scope"] != "ROLE_SCOPED" or actor.can_review or
                 actor.position_ids.intersection(
                     UUID(v) for v in row["manifest_json"]["position_ids"]
                 ))
            )]
