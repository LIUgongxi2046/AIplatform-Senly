import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import DBAPIError, IntegrityError

ROOT = Path(__file__).resolve().parents[3]
BASELINE = "0144_approval_application_title"
LEGACY = "0142_data_product_revisions"
UPGRADE = "0149_governance_wiring"
LEGACY_VIEW = "ontology.v_legacy_0142_object_readonly"
GOVERNANCE_TABLES = {
    "senly_harness": {"harness." + table for table in (
        "sandbox_profile", "profile_revision", "hook_policy", "hook_decision_record",
        "sandbox_execution_record", "trajectory_snapshot", "online_eval_rule",
        "golden_sample_candidate", "harness_profile_binding", "online_eval_task",
    )},
    "senly_ontology": {"ontology." + table for table in (
        "strong_object_type", "strong_link_type", "semantic_interface", "action_type_definition",
        "security_marking", "lineage_edge", "action_proposal", "ontology_pack_import",
        "source_object", "source_link",
    )},
    "senly_plugins": {"plugins." + table for table in (
        "plugin_package", "plugin_scan_issue", "credential_broker_binding", "plugin_installation",
        "mcp_drift_record", "emergency_disable_receipt", "mcp_reviewed_baseline",
    )},
}


def tables(connection: Connection) -> set[str]:
    return set(connection.scalars(text("""
        SELECT n.nspname || '.' || c.relname
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p') AND n.nspname NOT IN ('information_schema', 'pg_catalog')
          AND n.nspname NOT LIKE 'pg_toast%'
    """)))


def scope(connection: Connection, environment: str, organization: str) -> None:
    connection.execute(text("""
        SELECT set_config('senly.environment_id', :environment, true),
               set_config('senly.organization_id', :organization, true)
    """), {"environment": environment, "organization": organization})


@pytest.mark.parametrize("source_revision", [None, BASELINE, LEGACY],
                         ids=["fresh", "from-0144", "from-0142"])
def test_harness_ontology_plugin_postgresql18_migration(
    source_revision: str | None, tmp_path: Path,
) -> None:
    upgrade_legacy = source_revision is not None
    admin = create_engine(os.environ["SENLY_C09_ADMIN_URL"], hide_parameters=True)
    database_name = "senly_c09_" + uuid4().hex
    url = admin.url.set(database=database_name)
    engine = create_engine(url, hide_parameters=True)
    environment, organization, other_organization, principal = (str(uuid4()) for _ in range(4))
    object_id = "c09-legacy-" + uuid4().hex
    fields = "product_code | text | required"
    values = {"environment": environment, "organization": organization, "object": object_id}
    grants = (ROOT / "deploy/roles/governance-upgrade.sql").read_text()
    count_types = text("SELECT count(*) FROM ontology.strong_object_type")
    current_revision = text("SELECT version_num FROM alembic_version")

    def migrate(action: str, target: str) -> None:
        command = [sys.executable, "-m", "alembic", action, target]
        result = subprocess.run(
            command, cwd=ROOT, capture_output=True, text=True, check=False,
            env={**os.environ, "SENLY_DATABASE_URL": url.render_as_string(hide_password=False)},
        )
        (tmp_path / f"{action}-{target}.log").write_text(
            f"{' '.join(command)}\nexit_code={result.returncode}\n{result.stdout}{result.stderr}"
        )
        result.check_returncode()

    with admin.connect().execution_options(isolation_level="AUTOCOMMIT") as control:
        control.exec_driver_sql(
            f"CREATE DATABASE {database_name} TEMPLATE template0 ENCODING 'UTF8'"
        )
        try:
            baseline: set[str] = set()
            if source_revision is not None:
                migrate("upgrade", source_revision)
                with engine.begin() as connection:
                    baseline = tables(connection)
                    assert len(baseline) >= 285
                    connection.execute(text("""
                        INSERT INTO ontology.object_definition (
                            environment_id, organization_id, object_id, version, name, kind,
                            identifier, fields_text, relation_endpoint, cardinality, valid_from,
                            source_mapping, permission, owner_id, owner_name, definition,
                            created_at, updated_at, created_by
                        ) VALUES (
                            :environment, :organization, :object, 7, 'Product', 'OBJECT_TYPE',
                            'product', :fields, '', '', now(), 'product_id', 'object.read',
                            :principal, 'C09', '{}'::jsonb, now(), now(), :principal
                        )
                    """), {**values, "principal": principal, "fields": fields})

            migrate("upgrade", UPGRADE)
            with engine.begin() as connection:
                assert connection.scalar(text("SHOW server_version_num"))[:2] == "18"
                assert connection.scalar(current_revision) == UPGRADE
                current = tables(connection)
                added = set().union(*GOVERNANCE_TABLES.values())
                assert len(added) == 27
                assert added <= current
                if source_revision == BASELINE:
                    assert current == baseline | added
                assert baseline <= current - added
                assert len(current - added) >= 285
                print(f"{UPGRADE}: baseline={len(current - added)} added={len(added)}")
                connection.exec_driver_sql("GRANT USAGE ON SCHEMA ontology TO senly_ontology")
                connection.exec_driver_sql(
                    "GRANT SELECT ON ontology.object_definition TO senly_ontology"
                )
                connection.exec_driver_sql(grants)

            for role, relations in GOVERNANCE_TABLES.items():
                restricted = create_engine(url.set(username=role), hide_parameters=True)
                with restricted.begin() as connection:
                    flags = connection.execute(text("""
                        SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user
                    """)).one()
                    assert tuple(flags) == (False, False)
                    for relation in sorted(relations):
                        permission = connection.execute(text("""
                            SELECT c.relrowsecurity, c.relforcerowsecurity,
                                has_table_privilege(c.oid, 'SELECT') OR
                                has_any_column_privilege(c.oid, 'SELECT'),
                                has_table_privilege(c.oid, 'INSERT')
                            FROM pg_class c WHERE c.oid = to_regclass(:relation)
                        """), {"relation": relation}).one()
                        can_insert = relation != "harness.online_eval_task"
                        assert tuple(permission) == (True, True, True, can_insert), relation
                restricted.dispose()

            with engine.begin() as connection:
                connection.exec_driver_sql("SET LOCAL ROLE senly_c03_runtime")
                assert connection.execute(text("""
                    SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user
                """)).one() == (False, False)
                scope(connection, environment, organization)
                for relation in ("harness.hook_decision_record", "harness.trajectory_snapshot",
                                 "harness.online_eval_task"):
                    assert connection.scalar(text(
                        "SELECT has_table_privilege(:relation, 'INSERT')"
                    ), {"relation": relation})
                    assert not connection.scalar(text(
                        "SELECT has_table_privilege(:relation, 'DELETE')"
                    ), {"relation": relation})

            with engine.begin() as connection:
                connection.exec_driver_sql("SET LOCAL ROLE senly_harness")
                scope(connection, environment, other_organization)
                assert connection.scalar(text("SELECT count(*) FROM harness.online_eval_task")) == 0
                with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                    connection.execute(text("""
                        INSERT INTO harness.harness_profile_binding (
                            environment_id, organization_id, application_id, active_profile_id
                        ) VALUES (:environment, :organization, :application, :profile)
                    """), {**values, "application": uuid4(), "profile": uuid4()})
                assert denied.value.orig.sqlstate == "42501"

            with engine.begin() as connection:
                connection.exec_driver_sql("SET LOCAL ROLE senly_ontology")
                scope(connection, environment, organization)
                rows = connection.execute(text(f"""
                    SELECT environment_id, organization_id, object_id, revision, fields_text
                    FROM {LEGACY_VIEW}
                """)).all()
                if upgrade_legacy:
                    (row,) = rows
                    assert (str(row[0]), str(row[1]), *row[2:]) == (
                        environment, organization, object_id, "7", fields,
                    )
                else:
                    assert rows == []
                insert = text("""
                    INSERT INTO ontology.strong_object_type (
                        environment_id, organization_id, object_type_id, legacy_object_id,
                        code, name, mode, revision, properties_schema, status
                    ) VALUES (
                        :environment, :organization, :type_id, :legacy_id,
                        :code, 'Product', 'StrongTyped', '1', '{}'::jsonb, 'Draft'
                    )
                """)
                connection.execute(insert, {**values, "type_id": uuid4(), "code": "product",
                                            "legacy_id": object_id if upgrade_legacy else None})
                assert connection.scalar(count_types) == 1
                if upgrade_legacy:
                    with pytest.raises(IntegrityError) as bad_reference, connection.begin_nested():
                        connection.execute(insert, {**values, "type_id": uuid4(), "code": "missing",
                                                    "legacy_id": uuid4().hex})
                    assert bad_reference.value.orig.sqlstate == "23503"

            with engine.begin() as connection:
                connection.exec_driver_sql("SET LOCAL ROLE senly_ontology")
                assert connection.scalar(text(f"SELECT count(*) FROM {LEGACY_VIEW}")) == 0
                assert connection.scalar(count_types) == 0
                scope(connection, environment, other_organization)
                assert connection.scalar(text(f"SELECT count(*) FROM {LEGACY_VIEW}")) == 0
                assert connection.scalar(count_types) == 0
                with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                    connection.execute(insert, {
                        **values, "type_id": uuid4(), "code": "denied", "legacy_id": None,
                    })
                assert denied.value.orig.sqlstate == "42501"
                scope(connection, str(uuid4()), organization)
                assert connection.scalar(text(f"SELECT count(*) FROM {LEGACY_VIEW}")) == 0
                scope(connection, environment, organization)
                assert connection.scalar(text(
                    "SELECT has_table_privilege(:relation, 'UPDATE')"
                ), {"relation": LEGACY_VIEW}) is False
                with pytest.raises(DBAPIError) as denied, connection.begin_nested():
                    connection.execute(text(f"UPDATE {LEGACY_VIEW} SET name = 'Changed'"))
                assert denied.value.orig.sqlstate == "55000"

            if source_revision == BASELINE:
                migrate("downgrade", BASELINE)
                with engine.connect() as connection:
                    assert tables(connection) == baseline
                    assert connection.scalar(current_revision) == BASELINE
                    assert connection.scalar(text(
                        "SELECT fields_text FROM ontology.object_definition"
                    )) == fields
        finally:
            engine.dispose()
            control.exec_driver_sql(f"DROP DATABASE {database_name}")
    admin.dispose()
