from datetime import UTC, datetime
from uuid import UUID, uuid5

from senly.contracts.identity_models import (
    IdentityLifecycle,
    IdentitySource,
    OrganizationDefinition,
    OrganizationKind,
    OrganizationView,
)
from senly.contracts.signing import parameter_digest
from sqlalchemy import Table, insert, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection


def seed_preview_organization(
    connection: Connection,
    resource: Table,
    revision: Table,
    environment_id: UUID,
    organization_id: UUID,
    owner_id: UUID,
) -> None:
    now = datetime.now(UTC)
    scope = {"environment_id": environment_id, "organization_id": organization_id}
    connection.execute(
        text(
            "SELECT set_config('senly.environment_id', :env, true), "
            "set_config('senly.organization_id', :org, true)"
        ),
        {"env": str(environment_id), "org": str(organization_id)},
    )
    view = OrganizationView(
        environment_id=environment_id,
        organization_id=organization_id,
        resource_id=organization_id,
        version="1",
        created_by=owner_id,
        created_at=now,
        updated_at=now,
        definition=OrganizationDefinition(
            name="大药业集团",
            code="SENLY-GROUP",
            kind=OrganizationKind.GROUP,
            parent_organization_id=None,
            legal_entity_id=None,
            region_ref=None,
            owner_id=owner_id,
            source=IdentitySource(
                source_system_id=uuid5(organization_id, "sim-hr"),
                external_id=str(organization_id),
                source_version="1",
                source_record_ref=f"sim-hr/organizations/{organization_id}",
            ),
        ),
        status=IdentityLifecycle.Active,
        verification_ref=uuid5(organization_id, "sim-organization-verification"),
    )
    payload = view.model_dump(mode="json")
    common = {
        **scope,
        "resource_id": organization_id,
        "version": 1,
        "payload": payload,
        "created_at": now,
    }
    created = connection.scalar(
        pg_insert(resource)
        .values(**common, resource_kind="organizations", created_by=owner_id, updated_at=now)
        .on_conflict_do_nothing(index_elements=["environment_id", "organization_id", "resource_id"])
        .returning(resource.c.resource_id)
    )
    if created is not None:
        connection.execute(
            insert(revision).values(
                **common,
                actor_id=owner_id,
                operation_id="organization.create",
                request_hash=parameter_digest(
                    {"resource_id": str(organization_id), "source": "sim-hr"}
                ),
            )
        )
