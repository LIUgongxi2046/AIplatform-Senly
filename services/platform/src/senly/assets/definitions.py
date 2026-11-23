import hashlib
import json
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.engine import Connection, Engine

from senly.contracts.asset_models import (
    AssetPackageFile,
    AssetStatus,
    ContextProfileCreateInput,
    ContextProfilePackage,
    ContextProfilePatchInput,
    ContextProfileView,
    Encoding,
    SkillCreateInput,
    SkillPackage,
    SkillPatchInput,
    SkillView,
)
from senly.contracts.catalog_models import AssetValidationInput, AssetValidationView
from senly.contracts.registry import SchemaRegistry
from senly.identity.models import TrustedExecutionContext

from . import records, tables
from .errors import AssetFailure
from .revisions import AssetService, require_authority, within
from .skill_files import authorize_external_skill_file, verify_skill_file_contents

SKILL_SCHEMA = "urn:senly:lld:assets:1.0.0#/$defs/SkillDefinition"
CONTEXT_SCHEMA = "urn:senly:lld:assets:1.0.0#/$defs/ContextProfileDefinition"
EMPTY_LICENSE = UUID(int=0)


def package_file(
    *,
    path: str,
    resource_id: UUID,
    resource_version: str,
    media_type: str,
    content: str,
    license_ref: UUID = EMPTY_LICENSE,
) -> AssetPackageFile:
    encoded = content.encode()
    return AssetPackageFile(
        path=path,
        resource_id=resource_id,
        resource_version=resource_version,
        media_type=media_type,
        encoding=Encoding.UTF8,
        content=content,
        byte_length=str(len(encoded)),
        checksum=hashlib.sha256(encoded).hexdigest(),
        license_ref=license_ref,
    )


def starter_files(asset_id: UUID, name: str, purpose: str, revision: str) -> list[AssetPackageFile]:
    text = f"# {name}\n\n{purpose}\n"
    return [
        package_file(
            path="SKILL.md",
            resource_id=asset_id,
            resource_version=revision,
            media_type="text/markdown",
            content=text,
        )
    ]


class DefinitionService:
    def __init__(self, assets: AssetService, schemas: SchemaRegistry) -> None:
        self.assets = assets
        self.schemas = schemas
        self.engine: Engine = assets.engine

    def _metadata(
        self, connection: Connection, context: TrustedExecutionContext, row: Any
    ) -> records.AssetMetadata:
        return records.read_metadata(connection, context, row["asset_revision_id"])

    def _skill_view(
        self, connection: Connection, context: TrustedExecutionContext, row: Any
    ) -> SkillView:
        metadata = self._metadata(connection, context, row)
        content = records.content_row(connection, context, row["content_ref"])
        return SkillView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            skill_id=row["asset_id"],
            version=str(row["version"]),
            created_at=row["created_at"],
            created_by=row["created_by"],
            updated_at=row["updated_at"],
            name=metadata.name,
            owner_id=metadata.owner_id,
            revision=str(row["revision"]),
            asset_revision_id=row["asset_revision_id"],
            status=AssetStatus(row["status"]),
            definition=content["content"],
            checksum=row["checksum"],
            manifest_ref=row["manifest_ref"],
            evaluation_ref=row["evaluation_ref"],
            import_ref=metadata.import_ref,
            export_result_ref=None,
            delivery_result_ref=None,
        )

    def _context_view(
        self, connection: Connection, context: TrustedExecutionContext, row: Any
    ) -> ContextProfileView:
        metadata = self._metadata(connection, context, row)
        content = records.content_row(connection, context, row["content_ref"])
        return ContextProfileView(
            environment_id=row["environment_id"],
            organization_id=row["organization_id"],
            profile_id=row["asset_id"],
            version=str(row["version"]),
            created_at=row["created_at"],
            created_by=row["created_by"],
            updated_at=row["updated_at"],
            name=metadata.name,
            owner_id=metadata.owner_id,
            revision=str(row["revision"]),
            asset_revision_id=row["asset_revision_id"],
            status=AssetStatus(row["status"]),
            definition=content["content"],
            checksum=row["checksum"],
            manifest_ref=row["manifest_ref"],
            evaluation_ref=row["evaluation_ref"],
            import_ref=metadata.import_ref,
            export_result_ref=None,
            delivery_result_ref=None,
        )

    def create_skill(
        self, context: TrustedExecutionContext, body: SkillCreateInput, key: str
    ) -> SkillView:
        require_authority(context, context.organization_id, "skill.create")
        records.validate_definition(self.schemas, SKILL_SCHEMA, body.definition)
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            digest, original = records.command(
                connection, context, "skill.create", key, body.model_dump(mode="json")
            )
            if original is not None:
                row = records.latest_revision(connection, context, original)
                return self._skill_view(connection, context, row)
            asset_id = uuid4()
            content_id, checksum = records.create_content(
                connection,
                context,
                "SKILL",
                "1.0.0",
                SKILL_SCHEMA,
                body.definition.model_dump(mode="json"),
            )
            revision_id = records.insert_revision(
                connection,
                context,
                asset_id=asset_id,
                revision=1,
                kind="SKILL",
                schema_version="1.0.0",
                content_id=content_id,
                checksum=checksum,
            )
            records.record_metadata(
                connection,
                context,
                revision_id,
                records.AssetMetadata(
                    name=body.name,
                    owner_id=body.owner_id,
                    import_ref=body.import_ref,
                    files=starter_files(asset_id, body.name, body.definition.purpose, "1"),
                    template=None,
                    result=None,
                ),
            )
            records.remember(connection, context, "skill.create", key, digest, asset_id)
            return self._skill_view(
                connection, context, records.revision_row(connection, context, revision_id)
            )

    def get_skill(
        self, context: TrustedExecutionContext, skill_id: UUID, revision: str | None
    ) -> SkillView:
        require_authority(context, skill_id, "skill.read")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = records.find_revision(connection, context, skill_id, revision)
            return self._skill_view(connection, context, row)

    def list_skills(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        owner_id: UUID | None,
        query: str | None,
        limit: int,
    ) -> list[SkillView]:
        require_authority(context, context.organization_id, "skill.read")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            statement = (
                select(tables.revision)
                .where(within(tables.revision, context), tables.revision.c.kind == "SKILL")
                .order_by(tables.revision.c.created_at.desc())
            )
            rows = list(connection.execute(statement).mappings())
            latest: dict[UUID, Any] = {}
            for row in rows:
                latest.setdefault(row["asset_id"], row)
            values: list[SkillView] = []
            for row in latest.values():
                view = self._skill_view(connection, context, row)
                if status is not None and view.status.value != status:
                    continue
                if owner_id is not None and view.owner_id != owner_id:
                    continue
                if query is not None and query.casefold() not in view.name.casefold():
                    continue
                values.append(view)
            return values[:limit]

    def update_skill(
        self, context: TrustedExecutionContext, skill_id: UUID, body: SkillPatchInput, key: str
    ) -> SkillView:
        require_authority(context, skill_id, "skill.update")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            digest, original = records.command(
                connection,
                context,
                f"skill.update:{skill_id}",
                key,
                body.model_dump(mode="json", exclude_none=True),
            )
            if original is not None:
                row = records.revision_row(connection, context, original)
                return self._skill_view(connection, context, row)
            current = records.latest_revision(connection, context, skill_id, lock=True)
            metadata = self._metadata(connection, context, current)
            definition = (
                current_definition(connection, context, current)
                if body.definition is None
                else body.definition.model_dump(mode="json")
            )
            records.validate_definition(
                self.schemas,
                SKILL_SCHEMA,
                body.definition or current_definition_model(connection, context, current),
            )
            content_id, checksum = records.create_content(
                connection, context, "SKILL", "1.0.0", SKILL_SCHEMA, definition
            )
            revision = int(current["revision"]) + 1
            revision_id = records.insert_revision(
                connection,
                context,
                asset_id=skill_id,
                revision=revision,
                kind="SKILL",
                schema_version="1.0.0",
                content_id=content_id,
                checksum=checksum,
            )
            records.record_metadata(
                connection,
                context,
                revision_id,
                metadata.model_copy(
                    update={
                        "name": body.name if body.name is not None else metadata.name,
                        "owner_id": (
                            body.owner_id if body.owner_id is not None else metadata.owner_id
                        ),
                        "files": [
                            file.model_copy(update={"resource_version": str(revision)})
                            if file.resource_id == skill_id else file
                            for file in metadata.files
                        ],
                    }
                ),
            )
            records.remember(
                connection, context, f"skill.update:{skill_id}", key, digest, revision_id
            )
            return self._skill_view(
                connection, context, records.revision_row(connection, context, revision_id)
            )

    def validate_skill(
        self,
        context: TrustedExecutionContext,
        skill_id: UUID,
        body: AssetValidationInput,
        expected: str,
        key: str,
    ) -> AssetValidationView:
        require_authority(context, skill_id, "skill.validate")
        row = self.get_revision(context, skill_id)
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            delegated = self.assets.authorize(
                connection, context, row["asset_revision_id"], "asset_revision.validate"
            )
        return self.assets.validate(delegated, row["asset_revision_id"], body, expected, key)

    def get_revision(self, context: TrustedExecutionContext, skill_id: UUID) -> Any:
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            return records.latest_revision(connection, context, skill_id)

    def current_skill(self, context: TrustedExecutionContext, skill_id: UUID) -> SkillView:
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = records.latest_revision(connection, context, skill_id)
            return self._skill_view(connection, context, row)

    def versions(self, context: TrustedExecutionContext, asset_id: UUID, kind: str) -> list[Any]:
        require_authority(context, asset_id, f"{kind}.read")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            rows = (
                connection.execute(
                    select(tables.revision)
                    .where(
                        within(tables.revision, context),
                        tables.revision.c.asset_id == asset_id,
                        tables.revision.c.kind == kind.upper(),
                    )
                    .order_by(tables.revision.c.revision.desc())
                )
                .mappings()
                .all()
            )
            return [self.assets.revision_view(row) for row in rows]

    def publish(
        self,
        context: TrustedExecutionContext,
        skill_id: UUID,
        body: Any,
        expected: str,
        key: str,
        kind: str,
    ) -> Any:
        require_authority(context, skill_id, f"{kind}.publish")
        row = self.get_revision(context, skill_id)
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            delegated = self.assets.authorize(
                connection, context, row["asset_revision_id"], "asset_revision.publish"
            )
        self.assets.transition(delegated, row["asset_revision_id"], body, expected, key)
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            current = records.latest_revision(connection, context, skill_id)
            return (
                self._skill_view(connection, context, current)
                if kind == "skill"
                else self._context_view(connection, context, current)
            )

    def _read_skill_package(
        self, context: TrustedExecutionContext, skill_id: UUID,
        revision: str | None, file_path: str | None,
    ) -> tuple[SkillView, ContextProfilePackage, list[AssetPackageFile]]:
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = records.find_revision(connection, context, skill_id, revision)
            view = self._skill_view(connection, context, row)
            metadata = self._metadata(connection, context, row)
            files = list(metadata.files)
            if not files:
                files = starter_files(skill_id, view.name, view.definition.purpose, view.revision)
            if file_path is not None:
                files = [file for file in files if file.path == file_path]
            external_files = [file for file in files if file.resource_id != skill_id]
            profile_id = view.definition.context_profile_ref
            profile_revision = None
            if external_files and view.status in (AssetStatus.Published, AssetStatus.Disabled):
                dependencies = connection.scalar(
                    select(tables.validation.c.dependency_versions).where(
                        within(tables.validation, context),
                        tables.validation.c.validation_id == row["evaluation_ref"],
                        tables.validation.c.asset_revision_id == view.asset_revision_id,
                        tables.validation.c.checksum == view.checksum,
                        tables.validation.c.passed.is_(True),
                    ),
                )
                if dependencies is None:
                    raise AssetFailure(409, "ASSET_VALIDATION_REQUIRED", "Skill 缺少发布校验")
                versions = [
                    item["version"] for item in dependencies
                    if item["resource_id"] == str(profile_id)
                ]
                if len(versions) != 1:
                    raise AssetFailure(409, "ASSET_DEPENDENCY_UNAVAILABLE", "Skill 缺少固定上下文")
                (profile_revision,) = versions
            context_profile = self._package_context_profile(
                connection, context, profile_id, profile_revision,
            )
            for file in external_files:
                authorize_external_skill_file(
                    self.assets, connection, context, view.definition,
                    context_profile.definition, file,
                )
                verify_skill_file_contents(file)
        return view, context_profile, files

    def skill_file(
        self, context: TrustedExecutionContext, skill_id: UUID,
        revision: str | None, file_path: str,
    ) -> AssetPackageFile | None:
        _, _, files = self._read_skill_package(context, skill_id, revision, file_path)
        return next(iter(files), None)

    def skill_package(
        self, context: TrustedExecutionContext, skill_id: UUID, *, revision: str | None = None,
    ) -> SkillPackage:
        view, context_profile, files = self._read_skill_package(context, skill_id, revision, None)
        return SkillPackage(
            format_version="1.0.0",
            kind="SKILL",
            source_environment_id=view.environment_id,
            source_organization_id=view.organization_id,
            skill_id=view.skill_id,
            version=view.revision,
            owner=view.owner_id,
            name=view.name,
            purpose=view.definition.purpose,
            allowed_roles=view.definition.allowed_roles,
            instruction_ref=view.definition.instruction_ref,
            input_schema_ref=view.definition.input_schema_ref,
            output_schema_ref=view.definition.output_schema_ref,
            precondition_ref=view.definition.precondition_ref,
            workflow_ref=view.definition.workflow_ref,
            human_decision_ref=view.definition.human_decision_ref,
            tool_versions=view.definition.tool_versions,
            model_versions=view.definition.model_versions,
            knowledge_manifest=view.definition.knowledge_manifest,
            context_profile_ref=view.definition.context_profile_ref,
            required_permissions=view.definition.required_permissions,
            budget_scope_id=view.definition.budget_scope_id,
            completion_rule=view.definition.completion_rule,
            exception_rule_ref=view.definition.exception_rule_ref,
            output_template_ref=view.definition.output_template_ref,
            supporting_files=view.definition.supporting_files,
            business_evidence_refs=view.definition.business_evidence_refs,
            sample_refs=view.definition.sample_refs,
            evaluation_ref=view.evaluation_ref,
            checksum=view.checksum,
            context_profile=context_profile,
            entrypoint="SKILL.md",
            files=files,
        )

    def _package_context_profile(
        self,
        connection: Connection,
        context: TrustedExecutionContext,
        profile_id: UUID,
        revision: str | None = None,
    ) -> ContextProfilePackage:
        try:
            row = records.find_revision(connection, context, profile_id, revision, share=True)
            view = self._context_view(connection, context, row)
        except AssetFailure as error:
            if error.status_code == 404:
                raise AssetFailure(
                    409, "ASSET_DEPENDENCY_UNAVAILABLE", "Skill固定上下文没有可用版本"
                ) from error
            raise
        if revision is not None and view.status is not AssetStatus.Published:
            raise AssetFailure(409, "ASSET_DEPENDENCY_UNAVAILABLE", "固定上下文当前无法使用")
        file = package_file(
            path="context-profile.json",
            resource_id=view.profile_id,
            resource_version=view.revision,
            media_type="application/json",
            content=json.dumps(view.definition.model_dump(mode="json"), ensure_ascii=False),
        )
        return ContextProfilePackage(
            format_version="1.0.0",
            kind="CONTEXT_PROFILE",
            source_environment_id=view.environment_id,
            source_organization_id=view.organization_id,
            profile_id=view.profile_id,
            version=view.revision,
            owner=view.owner_id,
            name=view.name,
            definition=view.definition,
            evaluation_ref=view.evaluation_ref,
            checksum=view.checksum,
            files=[file],
        )

    def save_package_files(
        self,
        context: TrustedExecutionContext,
        skill_id: UUID,
        files: list[AssetPackageFile],
        template: str | None,
        result: str | None,
        *,
        expected_revision: str,
    ) -> SkillPackage:
        require_authority(context, skill_id, "skill.update")
        if not files:
            raise AssetFailure(422, "INVALID_ASSET_INPUT", "资产包至少需要一个文件")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = records.latest_revision(connection, context, skill_id, lock=True)
            if row["kind"] != "SKILL" or str(row["revision"]) != expected_revision:
                raise AssetFailure(409, "ASSET_VERSION_CONFLICT", "Skill 当前文件版本已经变化")
            metadata = self._metadata(connection, context, row)
            revision_id = row["asset_revision_id"]
            if row["status"] == AssetStatus.Published.value:
                revision = int(row["revision"]) + 1
                revision_id = records.insert_revision(
                    connection, context, asset_id=skill_id, revision=revision, kind="SKILL",
                    schema_version=row["schema_version"], content_id=row["content_ref"],
                    checksum=row["checksum"],
                )
                files = [
                    file.model_copy(update={"resource_version": str(revision)})
                    if file.resource_id == skill_id else file
                    for file in files
                ]
            elif row["status"] != AssetStatus.Draft.value:
                raise AssetFailure(409, "ASSET_STATE_CONFLICT", "当前 Skill 状态不能保存文件草稿")
            records.record_metadata(
                connection,
                context,
                revision_id,
                metadata.model_copy(
                    update={"files": files, "template": template, "result": result}
                ),
            )
        return self.skill_package(context, skill_id)

    def create_context(
        self, context: TrustedExecutionContext, body: ContextProfileCreateInput, key: str
    ) -> ContextProfileView:
        require_authority(context, context.organization_id, "context_profile.create")
        records.validate_definition(self.schemas, CONTEXT_SCHEMA, body.definition)
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            digest, original = records.command(
                connection, context, "context_profile.create", key, body.model_dump(mode="json")
            )
            if original is not None:
                row = records.latest_revision(connection, context, original)
                return self._context_view(connection, context, row)
            asset_id = uuid4()
            content_id, checksum = records.create_content(
                connection,
                context,
                "CONTEXT_PROFILE",
                "1.0.0",
                CONTEXT_SCHEMA,
                body.definition.model_dump(mode="json"),
            )
            revision_id = records.insert_revision(
                connection,
                context,
                asset_id=asset_id,
                revision=1,
                kind="CONTEXT_PROFILE",
                schema_version="1.0.0",
                content_id=content_id,
                checksum=checksum,
            )
            records.record_metadata(
                connection,
                context,
                revision_id,
                records.AssetMetadata(
                    name=body.name,
                    owner_id=body.owner_id,
                    import_ref=body.import_ref,
                    files=[],
                    template=None,
                    result=None,
                ),
            )
            records.remember(connection, context, "context_profile.create", key, digest, asset_id)
            return self._context_view(
                connection, context, records.revision_row(connection, context, revision_id)
            )

    def get_context(
        self, context: TrustedExecutionContext, profile_id: UUID, revision: str | None
    ) -> ContextProfileView:
        require_authority(context, profile_id, "context_profile.read")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            row = records.find_revision(connection, context, profile_id, revision)
            return self._context_view(connection, context, row)

    def list_contexts(
        self,
        context: TrustedExecutionContext,
        *,
        status: str | None,
        owner_id: UUID | None,
        query: str | None,
        limit: int,
    ) -> list[ContextProfileView]:
        require_authority(context, context.organization_id, "context_profile.read")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            statement = (
                select(tables.revision)
                .where(
                    within(tables.revision, context),
                    tables.revision.c.kind == "CONTEXT_PROFILE",
                )
                .order_by(tables.revision.c.created_at.desc())
            )
            rows = list(connection.execute(statement).mappings())
            latest: dict[UUID, Any] = {}
            for row in rows:
                latest.setdefault(row["asset_id"], row)
            values: list[ContextProfileView] = []
            for row in latest.values():
                view = self._context_view(connection, context, row)
                if status is not None and view.status.value != status:
                    continue
                if owner_id is not None and view.owner_id != owner_id:
                    continue
                if query is not None and query.casefold() not in view.name.casefold():
                    continue
                values.append(view)
            return values[:limit]

    def update_context(
        self,
        context: TrustedExecutionContext,
        profile_id: UUID,
        body: ContextProfilePatchInput,
        key: str,
    ) -> ContextProfileView:
        require_authority(context, profile_id, "context_profile.update")
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            digest, original = records.command(
                connection,
                context,
                f"context_profile.update:{profile_id}",
                key,
                body.model_dump(mode="json", exclude_none=True),
            )
            if original is not None:
                row = records.revision_row(connection, context, original)
                return self._context_view(connection, context, row)
            current = records.latest_revision(connection, context, profile_id)
            metadata = self._metadata(connection, context, current)
            if body.definition is None:
                current_definition = current_definition_model(connection, context, current)
                records.validate_definition(self.schemas, CONTEXT_SCHEMA, current_definition)
                definition = current_definition.model_dump(mode="json")
            else:
                records.validate_definition(self.schemas, CONTEXT_SCHEMA, body.definition)
                definition = body.definition.model_dump(mode="json")
            content_id, checksum = records.create_content(
                connection, context, "CONTEXT_PROFILE", "1.0.0", CONTEXT_SCHEMA, definition
            )
            revision_id = records.insert_revision(
                connection,
                context,
                asset_id=profile_id,
                revision=int(current["revision"]) + 1,
                kind="CONTEXT_PROFILE",
                schema_version="1.0.0",
                content_id=content_id,
                checksum=checksum,
            )
            records.record_metadata(
                connection,
                context,
                revision_id,
                metadata.model_copy(
                    update={
                        "name": body.name if body.name is not None else metadata.name,
                        "owner_id": (
                            body.owner_id if body.owner_id is not None else metadata.owner_id
                        ),
                    }
                ),
            )
            records.remember(
                connection,
                context,
                f"context_profile.update:{profile_id}",
                key,
                digest,
                revision_id,
            )
            return self._context_view(
                connection, context, records.revision_row(connection, context, revision_id)
            )

    def import_skill(
        self, context: TrustedExecutionContext, package: SkillPackage, key: str
    ) -> SkillView:
        require_authority(context, context.organization_id, "skill.create")
        records.validate_definition(self.schemas, SKILL_SCHEMA, definition_payload(package))
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            digest, original = records.command(
                connection, context, "skill.import", key, package.model_dump(mode="json")
            )
            if original is not None:
                return self._skill_view(
                    connection, context, records.latest_revision(connection, context, original)
                )
            asset_id = uuid4()
            content_id, checksum = records.create_content(
                connection,
                context,
                "SKILL",
                "1.0.0",
                SKILL_SCHEMA,
                definition_payload(package),
            )
            revision_id = records.insert_revision(
                connection,
                context,
                asset_id=asset_id,
                revision=1,
                kind="SKILL",
                schema_version="1.0.0",
                content_id=content_id,
                checksum=checksum,
            )
            records.record_metadata(
                connection,
                context,
                revision_id,
                records.AssetMetadata(
                    name=package.name,
                    owner_id=context.executor_id,
                    import_ref=uuid4(),
                    files=[
                        file.model_copy(update={"resource_id": asset_id, "resource_version": "1"})
                        if file.resource_id == package.skill_id else file
                        for file in package.files
                    ],
                    template=None,
                    result=None,
                ),
            )
            records.remember(connection, context, "skill.import", key, digest, asset_id)
            return self._skill_view(
                connection, context, records.revision_row(connection, context, revision_id)
            )

    def import_context(
        self, context: TrustedExecutionContext, package: ContextProfilePackage, key: str
    ) -> ContextProfileView:
        require_authority(context, context.organization_id, "context_profile.create")
        records.validate_definition(self.schemas, CONTEXT_SCHEMA, package.definition)
        with self.engine.begin() as connection:
            records.set_scope(connection, context)
            digest, original = records.command(
                connection, context, "context_profile.import", key, package.model_dump(mode="json")
            )
            if original is not None:
                return self._context_view(
                    connection, context, records.latest_revision(connection, context, original)
                )
            asset_id = uuid4()
            content_id, checksum = records.create_content(
                connection,
                context,
                "CONTEXT_PROFILE",
                "1.0.0",
                CONTEXT_SCHEMA,
                package.definition.model_dump(mode="json"),
            )
            revision_id = records.insert_revision(
                connection,
                context,
                asset_id=asset_id,
                revision=1,
                kind="CONTEXT_PROFILE",
                schema_version="1.0.0",
                content_id=content_id,
                checksum=checksum,
            )
            records.record_metadata(
                connection,
                context,
                revision_id,
                records.AssetMetadata(
                    name=package.name,
                    owner_id=context.executor_id,
                    import_ref=uuid4(),
                    files=[],
                    template=None,
                    result=None,
                ),
            )
            records.remember(connection, context, "context_profile.import", key, digest, asset_id)
            return self._context_view(
                connection, context, records.revision_row(connection, context, revision_id)
            )


def definition_payload(package: SkillPackage) -> dict[str, Any]:
    keys = (
        "purpose",
        "allowed_roles",
        "instruction_ref",
        "input_schema_ref",
        "output_schema_ref",
        "precondition_ref",
        "workflow_ref",
        "human_decision_ref",
        "tool_versions",
        "model_versions",
        "knowledge_manifest",
        "context_profile_ref",
        "required_permissions",
        "budget_scope_id",
        "completion_rule",
        "exception_rule_ref",
        "output_template_ref",
        "supporting_files",
        "business_evidence_refs",
        "sample_refs",
    )
    payload = package.model_dump(mode="json")
    return {key: payload[key] for key in keys}


def current_definition_model(
    connection: Connection, context: TrustedExecutionContext, row: Any
) -> Any:
    from senly.contracts.asset_models import ContextProfileDefinition, SkillDefinition

    content = records.content_row(connection, context, row["content_ref"])
    model = SkillDefinition if row["kind"] == "SKILL" else ContextProfileDefinition
    return model.model_validate(content["content"])


def current_definition(connection: Connection, context: TrustedExecutionContext, row: Any) -> Any:
    return current_definition_model(connection, context, row).model_dump(mode="json")
