from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from senly.contracts.asset_models import (
    ArtifactCreateInput,
    ArtifactExportInput,
    ArtifactPage,
    ArtifactView,
    AssetDeliverInput,
    AssetDeliveryReceipt,
    AssetDeliveryReceiptPage,
    AssetReceiveInput,
    ContextProfileCreateInput,
    ContextProfileExportInput,
    ContextProfilePage,
    ContextProfilePatchInput,
    ContextProfileView,
    SkillCreateInput,
    SkillExportInput,
    SkillPackage,
    SkillPage,
    SkillPatchInput,
    SkillView,
)
from senly.contracts.catalog_models import (
    AssetRevisionPage,
    AssetRevisionPublishInput,
    AssetValidationInput,
    AssetValidationView,
    CatalogReviewInput,
    ItemsModel,
)
from senly.contracts.registry import SchemaRegistry
from senly.identity.errors import IdentityFailure
from senly.identity.models import TrustedExecutionContext
from senly.runtime.cursors import CursorCodec

from .artifacts import ArtifactService
from .definitions import DefinitionService, package_file
from .delivery import RECEIPT_COLUMNS
from .errors import AssetFailure
from .exports import AssetExportService

type Authorize = Any
type CollectionAuthority = Any
type DeliveryFactory = Any
type OnAssetRegistered = Callable[[TrustedExecutionContext, UUID, str], None]
type IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
type ExpectedVersion = Annotated[str | None, Header(alias="If-Match", pattern='^"[1-9][0-9]*"$')]


class TemplateInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: Annotated[str, Field(min_length=1)]
    result: str | None = None


class DependencyItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: str
    asset_id: str
    version: str
    status: str
    reason: str | None = None


class DependencyPage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[DependencyItem]
    checked_at: datetime


def expected(value: str | None) -> str:
    if value is None:
        raise AssetFailure(428, "ASSET_VERSION_REQUIRED", "资产操作需要当前If-Match版本")
    return value[1:-1]


def install_asset_domains(
    application: Any,
    *,
    schemas: SchemaRegistry,
    definitions_for: Callable[[Request], DefinitionService],
    artifacts: ArtifactService,
    exports_for: Callable[[Request], AssetExportService],
    delivery_for: DeliveryFactory,
    authorize: Authorize,
    collection_authority: CollectionAuthority,
    cursors: CursorCodec,
    on_asset_registered: OnAssetRegistered | None = None,
) -> None:
    router = APIRouter(prefix="/api/v1")

    def body_format(
        response: Response, body: BaseModel, name: str, status_code: int = 200
    ) -> BaseModel:
        family = "catalog" if name in {"AssetRevisionPage", "AssetValidationView"} else "assets"
        schemas.validate_reference(
            f"urn:senly:lld:{family}:1.0.0#/$defs/{name}", body.model_dump(mode="json")
        )
        response.status_code = status_code
        return body

    def download(content: bytes, media_type: str, filename: str) -> Response:
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @router.get("/skills", response_model=SkillPage, operation_id="listSkills")
    def list_skills(
        request: Request,
        response: Response,
        status: str | None = None,
        owner_id: UUID | None = None,
        q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        cursor: str | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> BaseModel:
        context = collection_authority(request, "skill.read")
        if cursor is not None:
            cursors.decode_page(cursor, context, "skills")
        items = definitions_for(request).list_skills(
            context, status=status, owner_id=owner_id, query=q, limit=limit
        )
        return body_format(
            response,
            SkillPage(items=items, next_cursor=None, as_of=datetime.now(UTC)),
            "SkillPage",
        )

    @router.post("/skills", response_model=SkillView, status_code=201, operation_id="createSkill")
    def create_skill(
        request: Request, response: Response, body: SkillCreateInput, key: IdempotencyKey
    ) -> BaseModel:
        context = collection_authority(request, "skill.create")
        view = definitions_for(request).create_skill(context, body, key)
        if on_asset_registered is not None and view.created_by == context.executor_id:
            on_asset_registered(context, view.skill_id, "skill.read")
        return body_format(response, view, "SkillView", 201)

    @router.post(
        "/skills/import", response_model=SkillView, status_code=201, operation_id="importSkill"
    )
    def import_skill(
        request: Request, response: Response, body: SkillPackage, key: IdempotencyKey
    ) -> BaseModel:
        context = collection_authority(request, "skill.create")
        view = definitions_for(request).import_skill(context, body, key)
        if on_asset_registered is not None and view.created_by == context.executor_id:
            on_asset_registered(context, view.skill_id, "skill.read")
        return body_format(response, view, "SkillView", 201)

    @router.get("/skills/{id}", response_model=SkillView, operation_id="getSkill")
    def get_skill(
        id: UUID,
        request: Request,
        response: Response,
        revision: Annotated[str | None, Query(pattern="^[1-9][0-9]*$")] = None,
    ) -> BaseModel:
        return body_format(
            response,
            definitions_for(request).get_skill(authorize(request, id, "skill.read"), id, revision),
            "SkillView",
        )

    @router.patch("/skills/{id}", response_model=SkillView, operation_id="updateSkill")
    def update_skill(
        id: UUID,
        request: Request,
        response: Response,
        body: SkillPatchInput,
        key: IdempotencyKey,
    ) -> BaseModel:
        context = authorize(request, id, "skill.update")
        return body_format(
            response, definitions_for(request).update_skill(context, id, body, key), "SkillView"
        )

    @router.get(
        "/skills/{id}/versions",
        response_model=AssetRevisionPage,
        operation_id="listSkillVersions",
    )
    def list_skill_versions(id: UUID, request: Request, response: Response) -> BaseModel:
        context = authorize(request, id, "skill.read")
        return body_format(
            response,
            AssetRevisionPage(
                items=definitions_for(request).versions(context, id, "skill"),
                next_cursor=None,
                as_of=datetime.now(UTC),
            ),
            "AssetRevisionPage",
        )

    @router.get("/skills/{id}/package", response_model=SkillPackage, operation_id="getSkillPackage")
    def get_package(
        id: UUID, request: Request, response: Response,
        revision: Annotated[str | None, Query(pattern="^[1-9][0-9]{0,18}$")] = None,
    ) -> BaseModel:
        context = authorize(request, id, "skill.read")
        return body_format(
            response, definitions_for(request).skill_package(context, id, revision=revision),
            "SkillPackage",
        )

    @router.post("/skills/{id}/package", response_model=SkillPackage, operation_id="saveSkillFiles")
    def save_package(
        id: UUID, request: Request, response: Response, body: TemplateInput
    ) -> BaseModel:
        context = authorize(request, id, "skill.update")
        package = definitions_for(request).skill_package(context, id)
        files = [item for item in package.files if item.path != "templates/result.md"]
        files.append(
            package_file(
                path="templates/result.md",
                resource_id=id,
                resource_version=package.version,
                media_type="text/markdown",
                content=body.content,
            )
        )
        if body.result is not None:
            files = [item for item in files if item.path != "examples/output.json"]
            files.append(
                package_file(
                    path="examples/output.json",
                    resource_id=id,
                    resource_version=package.version,
                    media_type="application/json",
                    content=body.result,
                )
            )
        return body_format(
            response,
            definitions_for(request).save_package_files(
                context, id, files, body.content, body.result, expected_revision=package.version,
            ),
            "SkillPackage",
        )

    @router.post(
        "/skills/{id}/validate",
        response_model=AssetValidationView,
        operation_id="validateSkill",
    )
    def validate_skill(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetValidationInput,
        key: IdempotencyKey,
        expected_version: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "skill.validate")
        return body_format(
            response,
            definitions_for(request).validate_skill(
                context, id, body, expected(expected_version), key
            ),
            "AssetValidationView",
        )

    @router.post(
        "/skills/{id}/dependencies/check",
        response_model=AssetValidationView,
        operation_id="checkSkillDependencies",
    )
    def check_dependencies(
        id: UUID,
        request: Request,
        response: Response,
        key: IdempotencyKey,
        expected_version: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "skill.validate")
        definitions = definitions_for(request)
        revision = definitions.get_revision(context, id)
        current = definitions.current_skill(context, id)
        dependencies = [
            ItemsModel(resource_id=item.resource_id, version=item.version)
            for item in [*current.definition.tool_versions, *current.definition.model_versions]
        ]
        body = AssetValidationInput(
            revision=str(revision["revision"]), dependency_versions=dependencies
        )
        return body_format(
            response,
            definitions.validate_skill(context, id, body, expected(expected_version), key),
            "AssetValidationView",
        )

    @router.get(
        "/skills/{id}/dependencies",
        response_model=DependencyPage,
        operation_id="listSkillDependencies",
    )
    def list_dependencies(id: UUID, request: Request) -> BaseModel:
        context = authorize(request, id, "skill.read")
        definitions = definitions_for(request)
        skill = definitions.get_skill(context, id, None)
        items: list[DependencyItem] = []
        for category, dependencies in (
            ("TOOL", skill.definition.tool_versions),
            ("MODEL", skill.definition.model_versions),
        ):
            for dependency in dependencies:
                try:
                    view = definitions.get_skill(
                        context.model_copy(
                            update={
                                "resource_id": dependency.resource_id,
                                "action": "skill.read",
                            }
                        ),
                        dependency.resource_id,
                        dependency.version,
                    )
                    state = view.status.value
                    reason = None
                except (AssetFailure, IdentityFailure):
                    state = "Missing"
                    reason = "固定依赖尚未发布或当前范围不可见"
                items.append(
                    DependencyItem(
                        category=category,
                        asset_id=str(dependency.resource_id),
                        version=dependency.version,
                        status=state,
                        reason=reason,
                    )
                )
        if skill.definition.knowledge_manifest is not None:
            items.append(
                DependencyItem(
                    category="KNOWLEDGE",
                    asset_id=str(skill.definition.knowledge_manifest),
                    version="1",
                    status="Unchecked",
                    reason="知识清单由发布清单固定",
                )
            )
        items.append(
            DependencyItem(
                category="CONTEXT_PROFILE",
                asset_id=str(skill.definition.context_profile_ref),
                version="1",
                status="Unchecked",
                reason="上下文配置按Skill所选版本读取",
            )
        )
        return DependencyPage(items=items, checked_at=datetime.now(UTC))

    @router.post("/skills/{id}/publish", response_model=SkillView, operation_id="publishSkill")
    def publish_skill(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetRevisionPublishInput,
        key: IdempotencyKey,
        expected_version: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "skill.publish")
        return body_format(
            response,
            definitions_for(request).publish(
                context, id, body, expected(expected_version), key, "skill"
            ),
            "SkillView",
        )

    @router.post(
        "/skills/{id}/deliver",
        response_model=AssetDeliveryReceipt,
        operation_id="deliverSkill",
    )
    def deliver_skill(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetDeliverInput,
        key: IdempotencyKey,
    ) -> BaseModel:
        context = authorize(request, id, "skill.deliver")
        skill = definitions_for(request).get_skill(context, id, None)
        delegated = context.model_copy(update={"resource_id": skill.asset_revision_id})
        receipt = delivery_for(request).deliver(delegated, skill.asset_revision_id, body, key)
        return body_format(response, receipt, "AssetDeliveryReceipt", 202)

    @router.post("/skills/{id}/export", operation_id="exportSkill")
    def export_skill(id: UUID, request: Request, body: SkillExportInput) -> Response:
        context = authorize(request, id, "skill.export")
        return download(*exports_for(request).skill(context, id, body.format.value, body.revision))

    @router.get(
        "/context-profiles",
        response_model=ContextProfilePage,
        operation_id="listContextProfiles",
    )
    def list_contexts(
        request: Request,
        response: Response,
        status: str | None = None,
        owner_id: UUID | None = None,
        q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> BaseModel:
        context = collection_authority(request, "context_profile.read")
        items = definitions_for(request).list_contexts(
            context, status=status, owner_id=owner_id, query=q, limit=limit
        )
        return body_format(
            response,
            ContextProfilePage(items=items, next_cursor=None, as_of=datetime.now(UTC)),
            "ContextProfilePage",
        )

    @router.post(
        "/context-profiles",
        response_model=ContextProfileView,
        status_code=201,
        operation_id="createContextProfile",
    )
    def create_context(
        request: Request, response: Response, body: ContextProfileCreateInput, key: IdempotencyKey
    ) -> BaseModel:
        context = collection_authority(request, "context_profile.create")
        view = definitions_for(request).create_context(context, body, key)
        if on_asset_registered is not None and view.created_by == context.executor_id:
            on_asset_registered(context, view.profile_id, "context_profile.read")
        return body_format(response, view, "ContextProfileView", 201)

    @router.get(
        "/context-profiles/{id}",
        response_model=ContextProfileView,
        operation_id="getContextProfile",
    )
    def get_context(
        id: UUID,
        request: Request,
        response: Response,
        revision: Annotated[str | None, Query(pattern="^[1-9][0-9]*$")] = None,
    ) -> BaseModel:
        return body_format(
            response,
            definitions_for(request).get_context(
                authorize(request, id, "context_profile.read"), id, revision
            ),
            "ContextProfileView",
        )

    @router.patch(
        "/context-profiles/{id}",
        response_model=ContextProfileView,
        operation_id="updateContextProfile",
    )
    def update_context(
        id: UUID,
        request: Request,
        response: Response,
        body: ContextProfilePatchInput,
        key: IdempotencyKey,
    ) -> BaseModel:
        context = authorize(request, id, "context_profile.update")
        return body_format(
            response,
            definitions_for(request).update_context(context, id, body, key),
            "ContextProfileView",
        )

    @router.get(
        "/context-profiles/{id}/versions",
        response_model=AssetRevisionPage,
        operation_id="listContextProfileVersions",
    )
    def list_context_versions(id: UUID, request: Request, response: Response) -> BaseModel:
        context = authorize(request, id, "context_profile.read")
        return body_format(
            response,
            AssetRevisionPage(
                items=definitions_for(request).versions(context, id, "context_profile"),
                next_cursor=None,
                as_of=datetime.now(UTC),
            ),
            "AssetRevisionPage",
        )

    @router.post(
        "/context-profiles/{id}/publish",
        response_model=ContextProfileView,
        operation_id="publishContextProfile",
    )
    def publish_context(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetRevisionPublishInput,
        key: IdempotencyKey,
        expected_version: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "context_profile.publish")
        return body_format(
            response,
            definitions_for(request).publish(
                context, id, body, expected(expected_version), key, "context_profile"
            ),
            "ContextProfileView",
        )

    @router.post("/context-profiles/{id}/export", operation_id="exportContextProfile")
    def export_context(id: UUID, request: Request, body: ContextProfileExportInput) -> Response:
        context = authorize(request, id, "context_profile.export")
        return download(*exports_for(request).context(context, id))

    @router.post(
        "/context-profiles/{id}/deliver",
        response_model=AssetDeliveryReceipt,
        operation_id="deliverContextProfile",
    )
    def deliver_context(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetDeliverInput,
        key: IdempotencyKey,
    ) -> BaseModel:
        context = authorize(request, id, "context_profile.deliver")
        profile = definitions_for(request).get_context(context, id, None)
        delegated = context.model_copy(update={"resource_id": profile.asset_revision_id})
        receipt = delivery_for(request).deliver(delegated, profile.asset_revision_id, body, key)
        return body_format(response, receipt, "AssetDeliveryReceipt", 202)

    @router.get("/artifacts", response_model=ArtifactPage, operation_id="listArtifacts")
    def list_artifacts(
        request: Request,
        response: Response,
        status: str | None = None,
        source_run_id: UUID | None = None,
        q: Annotated[str | None, Query(min_length=1, max_length=200)] = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> BaseModel:
        context = collection_authority(request, "artifact.read")
        items = artifacts.list(
            context, status=status, source_run_id=source_run_id, query=q, limit=limit
        )
        return body_format(
            response,
            ArtifactPage(items=items, next_cursor=None, as_of=datetime.now(UTC)),
            "ArtifactPage",
        )

    @router.post(
        "/artifacts", response_model=ArtifactView, status_code=201, operation_id="createArtifact"
    )
    def create_artifact(
        request: Request, response: Response, body: ArtifactCreateInput, key: IdempotencyKey
    ) -> BaseModel:
        context = collection_authority(request, "artifact.create")
        view = artifacts.create(context, body, key)
        if on_asset_registered is not None and view.created_by == context.executor_id:
            on_asset_registered(context, view.artifact_id, "artifact.read")
        return body_format(response, view, "ArtifactView", 201)

    @router.get("/artifacts/{id}", response_model=ArtifactView, operation_id="getArtifact")
    def get_artifact(
        id: UUID,
        request: Request,
        response: Response,
        artifact_version: Annotated[str | None, Query(pattern="^[1-9][0-9]*$")] = None,
    ) -> BaseModel:
        return body_format(
            response,
            artifacts.get(authorize(request, id, "artifact.read"), id, artifact_version),
            "ArtifactView",
        )

    @router.post(
        "/artifacts/{id}/validate",
        response_model=AssetValidationView,
        operation_id="validateArtifact",
    )
    def validate_artifact(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetValidationInput,
        key: IdempotencyKey,
        expected_version: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "artifact.validate")
        return body_format(
            response,
            artifacts.validate(context, id, body, expected(expected_version), key),
            "AssetValidationView",
        )

    @router.post(
        "/artifacts/{id}/review", response_model=ArtifactView, operation_id="reviewArtifact"
    )
    def review_artifact(
        id: UUID,
        request: Request,
        response: Response,
        body: CatalogReviewInput,
        key: IdempotencyKey,
        expected_version: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "artifact.review")
        return body_format(
            response,
            artifacts.review(context, id, body, expected(expected_version), key),
            "ArtifactView",
        )

    @router.post(
        "/artifacts/{id}/publish", response_model=ArtifactView, operation_id="publishArtifact"
    )
    def publish_artifact(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetRevisionPublishInput,
        key: IdempotencyKey,
        expected_version: ExpectedVersion = None,
    ) -> BaseModel:
        context = authorize(request, id, "artifact.publish")
        return body_format(
            response,
            artifacts.publish(context, id, body, expected(expected_version), key),
            "ArtifactView",
        )

    @router.post("/artifacts/{id}/export", operation_id="exportArtifact")
    def export_artifact(id: UUID, request: Request, body: ArtifactExportInput) -> Response:
        context = authorize(request, id, "artifact.export")
        return download(*exports_for(request).artifact(context, id, body.revision))

    @router.post(
        "/artifacts/{id}/deliver",
        response_model=AssetDeliveryReceipt,
        operation_id="deliverArtifact",
    )
    def deliver_artifact(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetDeliverInput,
        key: IdempotencyKey,
    ) -> BaseModel:
        context = authorize(request, id, "artifact.deliver")
        revision_id = artifacts.deliverable_revision(context, id, body.version)
        delegated = context.model_copy(update={"resource_id": revision_id})
        receipt = delivery_for(request).deliver(delegated, revision_id, body, key)
        return body_format(response, receipt, "AssetDeliveryReceipt", 202)

    @router.get(
        "/asset-deliveries",
        response_model=AssetDeliveryReceiptPage,
        operation_id="listAssetDeliveries",
    )
    def list_deliveries(
        request: Request,
        response: Response,
        origin_resource_id: UUID | None = None,
        artifact_id: UUID | None = None,
        receiver_id: UUID | None = None,
        run_id: UUID | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> BaseModel:
        context = collection_authority(request, "asset_delivery.read")
        service = delivery_for(request)
        rows = service.list_rows(
            context,
            {
                "origin_resource_id": origin_resource_id,
                "artifact_id": artifact_id,
                "receiver_id": receiver_id,
                "run_id": run_id,
            },
            limit,
            datetime.now(UTC),
            None,
        )
        items: list[AssetDeliveryReceipt] = []
        for row in rows[:limit]:
            values = {name: row[name] for name in RECEIPT_COLUMNS}
            values["origin_revision"] = str(row["origin_revision"])
            values["artifact_version"] = str(row["artifact_version"])
            items.append(AssetDeliveryReceipt.model_validate(values))
        return body_format(
            response,
            AssetDeliveryReceiptPage(items=items, next_cursor=None, as_of=datetime.now(UTC)),
            "AssetDeliveryReceiptPage",
        )

    @router.get(
        "/asset-deliveries/{id}",
        response_model=AssetDeliveryReceipt,
        operation_id="getAssetDelivery",
    )
    def get_delivery(id: UUID, request: Request, response: Response) -> BaseModel:
        context = authorize(request, id, "asset_delivery.read")
        return body_format(response, delivery_for(request).get(context, id), "AssetDeliveryReceipt")

    @router.post(
        "/asset-deliveries/{id}/receive",
        response_model=AssetDeliveryReceipt,
        operation_id="receiveAssetDelivery",
    )
    def receive_delivery(
        id: UUID,
        request: Request,
        response: Response,
        body: AssetReceiveInput,
        key: IdempotencyKey,
    ) -> BaseModel:
        context = authorize(request, id, "asset_delivery.receive")
        return body_format(
            response, delivery_for(request).receive(context, id, body, key), "AssetDeliveryReceipt"
        )

    application.include_router(router)
