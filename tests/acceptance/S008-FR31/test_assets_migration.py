from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import DBAPIError
from starlette.testclient import TestClient
from test_asset_revisions import create_revision

from tests.security.test_request_identity import IdentityEnvironment


def test_migrated_assets_force_scope_and_preserve_original_content_and_version(
    environment: IdentityEnvironment, asset_client: TestClient, asset_engine: Engine
) -> None:
    _, revision, content = create_revision(environment, asset_client)
    values = {
        "environment": str(environment.settings.environment_id),
        "organization": str(environment.identity.memberships[0].organization_id),
        "content_id": content["content_id"],
        "revision_id": revision["asset_revision_id"],
    }
    setting = text(
        "SELECT set_config('senly.environment_id',:environment,true),"
        "set_config('senly.organization_id',:organization,true)"
    )
    with asset_engine.begin() as connection:
        tables = connection.execute(
            text(
                "SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='assets' AND c.relkind='r'"
            )
        ).all()
        assert {row[0] for row in tables} >= {
            "content",
            "revision",
            "validation",
            "decision",
            "command",
        }
        assert all(row[1] and row[2] for row in tables)
        assert connection.scalar(text("SELECT count(*) FROM assets.content")) == 0
        connection.execute(setting, values)
        assert connection.scalar(text("SELECT count(*) FROM assets.content")) == 1
        connection.execute(setting, {**values, "organization": str(uuid4())})
        assert connection.scalar(text("SELECT count(*) FROM assets.content")) == 0
    with pytest.raises(DBAPIError), asset_engine.begin() as connection:
        connection.execute(setting, values)
        connection.execute(
            text("UPDATE assets.content SET checksum=repeat('a',64) WHERE content_id=:content_id"),
            values,
        )
    with pytest.raises(DBAPIError), asset_engine.begin() as connection:
        connection.execute(setting, values)
        connection.execute(
            text(
                "UPDATE assets.revision SET checksum=repeat('a',64),version=version+1 "
                "WHERE asset_revision_id=:revision_id"
            ),
            values,
        )
    with pytest.raises(DBAPIError), asset_engine.begin() as connection:
        connection.execute(setting, values)
        connection.execute(
            text(
                "UPDATE assets.revision SET version=version+1,status='Published',"
                "review_state='Approved',review_ref=gen_random_uuid(),"
                "evaluation_ref=gen_random_uuid(),manifest_ref=gen_random_uuid() "
                "WHERE asset_revision_id=:revision_id"
            ),
            values,
        )
    with asset_engine.begin() as connection:
        connection.execute(setting, values)
        current = connection.execute(
            text(
                "SELECT version,status,checksum FROM assets.revision "
                "WHERE asset_revision_id=:revision_id"
            ),
            values,
        ).one()
        assert current == (1, "Draft", content["checksum"])
