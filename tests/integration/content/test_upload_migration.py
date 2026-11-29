import os
import time
from datetime import timedelta
from uuid import UUID, uuid4

import psycopg.errors
import pytest
from senly.content.simulation import SimulatedSourceAuthority, register_simulated_source
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError


def test_upload_tables_enforce_scope_and_restricted_role() -> None:
    admin = create_engine(os.environ["SENLY_CONTENT_ADMIN_URL"], hide_parameters=True)
    restricted = create_engine(os.environ["SENLY_CONTENT_DATABASE_URL"], hide_parameters=True)
    environment, organization, policy = uuid4(), uuid4(), uuid4()
    values = {"environment": environment, "organization": organization, "policy": policy}
    scope = text(
        "SELECT set_config('senly.environment_id',:environment,true),"
        "set_config('senly.organization_id',:organization,true)"
    )
    parameters = {key: str(value) for key, value in values.items()}
    with admin.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO content.source_policy "
                "(environment_id,organization_id,policy_id,version,source_id,source_version,"
                "license_ref,retention_policy_id,acl_version,purpose,allowed_media_types,"
                "max_bytes,max_pages,valid_from,valid_until) VALUES "
                "(:environment,:organization,:policy,1,gen_random_uuid(),'1',gen_random_uuid(),"
                "gen_random_uuid(),1,'SIMULATED-FR31','[\"text/markdown\"]'::jsonb,100000,10,"
                "now()-interval '1 minute',now()+interval '1 hour')"
            ),
            values,
        )
    with restricted.begin() as connection:
        flags = connection.execute(
            text(
                "SELECT rolsuper,rolcreatedb,rolcreaterole,rolinherit,rolbypassrls "
                "FROM pg_roles WHERE rolname=current_user"
            )
        ).one()
        assert not any(flags)
        rows = connection.execute(
            text(
                "SELECT n.nspname,c.relname,c.relrowsecurity,c.relforcerowsecurity "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname IN ('content','knowledge') AND c.relkind='r'"
            )
        ).all()
        actual_tables = {(row[0], row[1]) for row in rows}
        content_tables = {pair for pair in actual_tables if pair[0] == "content"}
        assert content_tables == {
            ("content", "source_policy"),
            ("content", "source_revision"),
            ("content", "source_current"),
            ("content", "source_license"),
            ("content", "retention_rule"),
            ("content", "source_acl"),
            ("content", "upload_session"),
            ("content", "upload_write"),
            ("content", "promotion"),
            ("content", "object_content"),
            ("content", "command"),
        }
        assert ("knowledge", "document_version") in actual_tables
        assert all(row[2] and row[3] for row in rows)
        assert connection.scalar(text("SELECT count(*) FROM content.source_policy")) == 0
        connection.execute(scope, parameters)
        assert connection.scalar(text("SELECT count(*) FROM content.source_policy")) == 1
        connection.execute(scope, {**parameters, "organization": str(uuid4())})
        assert connection.scalar(text("SELECT count(*) FROM content.source_policy")) == 0
    with pytest.raises(DBAPIError), restricted.begin() as connection:
        connection.execute(scope, parameters)
        connection.execute(text("UPDATE content.source_policy SET max_bytes=1"))
    with pytest.raises(DBAPIError), admin.begin() as connection:
        connection.execute(
            text("UPDATE content.source_policy SET max_bytes=1 WHERE policy_id=:policy"), values
        )
    with pytest.raises(DBAPIError) as invalid, restricted.begin() as connection:
        connection.execute(scope, parameters)
        connection.execute(
            text(
                "INSERT INTO content.upload_session "
                "(environment_id,organization_id,upload_id,principal_id,purpose,policy_id,"
                "policy_version,name,media_type,size_bytes,checksum,object_key,created_at,"
                "expires_at,status,document_id,job_id) VALUES "
                "(:environment,:organization,gen_random_uuid(),gen_random_uuid(),'SIMULATED-FR31',"
                ":policy,1,'HLD.md','text/markdown',1,repeat('a',64),'quarantine/invalid',"
                "now(),now()+interval '1 hour','Completed',gen_random_uuid(),gen_random_uuid())"
            ),
            values,
        )
    assert isinstance(invalid.value.orig, psycopg.errors.CheckViolation)
    restricted.dispose()
    admin.dispose()


SOURCE_TABLES = (
    "source_revision",
    "source_current",
    "source_license",
    "retention_rule",
    "source_acl",
    "source_policy",
)


def _source_counts(
    connection: Connection, environment: UUID, organization: UUID
) -> tuple[int, ...]:
    return tuple(
        connection.scalar(
            text(
                f"SELECT count(*) FROM content.{table} "
                "WHERE environment_id=:environment AND organization_id=:organization"
            ),
            {"environment": environment, "organization": organization},
        )
        for table in SOURCE_TABLES
    )


def _simulated_authority(**updates: object) -> SimulatedSourceAuthority:
    values: dict[str, object] = {
        "source_id": uuid4(),
        "source_version": "1",
        "license_ref": uuid4(),
        "retention_policy_id": uuid4(),
        "acl_version": 1,
        "purpose": "SIMULATED-FR31",
        "max_bytes": 100_000,
        "max_pages": 10,
    }
    values.update(updates)
    return SimulatedSourceAuthority(**values)  # type: ignore[arg-type]


def test_simulated_source_registration_rejects_conflicts_without_partial_rows() -> None:
    admin = create_engine(os.environ["SENLY_CONTENT_ADMIN_URL"], hide_parameters=True)
    environment, organization, principal, policy = uuid4(), uuid4(), uuid4(), uuid4()
    authority = _simulated_authority()
    registered = register_simulated_source(
        admin,
        environment_id=environment,
        organization_id=organization,
        principal_id=principal,
        authority=authority,
        policy_id=policy,
        policy_version=1,
    )
    assert registered["max_pages"] == 10
    with admin.begin() as connection:
        assert _source_counts(connection, environment, organization) == (1, 1, 1, 1, 1, 1)
    again = register_simulated_source(
        admin,
        environment_id=environment,
        organization_id=organization,
        principal_id=principal,
        authority=authority,
        policy_id=policy,
        policy_version=1,
    )
    assert again["valid_until"] == registered["valid_until"]
    with admin.begin() as connection:
        assert _source_counts(connection, environment, organization) == (1, 1, 1, 1, 1, 1)
    conflicting = _simulated_authority(
        source_id=authority.source_id,
        source_version=authority.source_version,
        license_ref=authority.license_ref,
        retention_policy_id=authority.retention_policy_id,
        acl_version=authority.acl_version,
        purpose=authority.purpose,
        max_bytes=100_001,
        max_pages=authority.max_pages,
    )
    with pytest.raises(ValueError, match="模拟来源政策与当前配置不一致"):
        register_simulated_source(
            admin,
            environment_id=environment,
            organization_id=organization,
            principal_id=principal,
            authority=conflicting,
            policy_id=policy,
            policy_version=1,
        )
    with admin.begin() as connection:
        assert _source_counts(connection, environment, organization) == (1, 1, 1, 1, 1, 1)
    with admin.begin() as connection:
        connection.execute(
            text(
                "UPDATE content.source_acl SET revoked_at=now() "
                "WHERE environment_id=:environment AND organization_id=:organization"
            ),
            {"environment": environment, "organization": organization},
        )
    with pytest.raises(ValueError, match="模拟来源ACL与当前配置不一致"):
        register_simulated_source(
            admin,
            environment_id=environment,
            organization_id=organization,
            principal_id=principal,
            authority=authority,
            policy_id=policy,
            policy_version=1,
        )
    with admin.begin() as connection:
        assert _source_counts(connection, environment, organization) == (1, 1, 1, 1, 1, 1)
    expiring_environment, expiring_policy = uuid4(), uuid4()
    expiring = _simulated_authority()
    register_simulated_source(
        admin,
        environment_id=expiring_environment,
        organization_id=organization,
        principal_id=principal,
        authority=expiring,
        policy_id=expiring_policy,
        policy_version=1,
        validity=timedelta(seconds=2),
    )
    time.sleep(3)
    with pytest.raises(ValueError, match="模拟来源政策与当前配置不一致"):
        register_simulated_source(
            admin,
            environment_id=expiring_environment,
            organization_id=organization,
            principal_id=principal,
            authority=expiring,
            policy_id=expiring_policy,
            policy_version=1,
            validity=timedelta(seconds=2),
        )
    admin.dispose()
