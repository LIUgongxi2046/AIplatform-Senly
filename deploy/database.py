import argparse
import json
import os
import shlex
import shutil
import subprocess
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Engine

from deploy.evidence import RecordedCommand, write_json_once

type Recorder = Callable[[str, tuple[str, ...]], RecordedCommand]


def require_tool(name: str) -> str:
    executable = shutil.which(name)
    if executable is None:
        raise FileNotFoundError("缺少必要工程命令 " + name)
    return executable


def require_success(result: RecordedCommand) -> None:
    if result.exit_code != 0:
        raise subprocess.CalledProcessError(result.exit_code, result.command)


class ManagedPostgres:
    def __init__(self, root: Path, output: Path, run_id: UUID, record: Recorder) -> None:
        self.root = root
        self.output = output
        self.record = record
        self.data = output / "postgres"
        self.socket = root / ".s" / ("pg-c08-" + run_id.hex[:8])
        self.port = 55440
        self.database_name = "senly_c08_verification"
        self.admin = "senly_c08_owner"
        self.started_at: datetime | None = None
        self.start_attempted = False
        self.control = require_tool("pg_ctl")
        self.initialize = require_tool("initdb")
        self.create_database = require_tool("createdb")

    def url(self, username: str) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=username,
            database=self.database_name,
            query={"host": str(self.socket), "port": str(self.port)},
        )

    def start(self) -> None:
        if self.data.exists() or self.socket.exists():
            raise FileExistsError("独立数据库目录已经存在")
        self.socket.mkdir(mode=0o700, parents=True)
        write_json_once(
            self.output / "database-owner.json",
            {
                "task_id": "S008-C08",
                "data_mode": "SIMULATED",
                "data_directory": str(self.data),
                "socket_directory": str(self.socket),
                "port": self.port,
                "database": self.database_name,
                "owner_process_id": os.getpid(),
                "tcp_enabled": False,
            },
        )
        initialize = (
            self.initialize,
            "-D",
            str(self.data),
            "--username=" + self.admin,
            "--auth-local=trust",
            "--auth-host=reject",
            "--encoding=UTF8",
            "--locale=C",
        )
        require_success(self.record("postgres-init", initialize))
        self.start_attempted = True
        options = f"-k {shlex.quote(str(self.socket))} -p {self.port} -h ''"
        start = (
            self.control,
            "-D",
            str(self.data),
            "-l",
            str(self.output / "postgres-server.log"),
            "-o",
            options,
            "-w",
            "start",
        )
        require_success(self.record("postgres-start", start))
        self.started_at = datetime.now(UTC)
        create = (
            self.create_database,
            "--host=" + str(self.socket),
            "--port=" + str(self.port),
            "--username=" + self.admin,
            "--no-password",
            self.database_name,
        )
        require_success(self.record("database-create", create))

    def stop(self) -> None:
        if not self.start_attempted:
            return
        status = self.record("postgres-status", (self.control, "-D", str(self.data), "status"))
        if status.exit_code == 0:
            stop = (self.control, "-D", str(self.data), "-m", "fast", "-w", "stop")
            require_success(self.record("postgres-stop", stop))
        elif status.exit_code != 3:
            raise subprocess.CalledProcessError(status.exit_code, status.command)


def create_runtime_roles(engine: Engine, expected_database: str) -> None:
    statements = (
        "CREATE ROLE senly_c03_runtime LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS",
        "CREATE ROLE senly_c08_identity LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS",
        "GRANT USAGE ON SCHEMA runtime TO senly_c03_runtime",
        "GRANT USAGE ON SCHEMA content TO senly_c03_runtime",
        "GRANT EXECUTE ON FUNCTION content.lock_run_original(uuid,uuid,uuid,uuid,uuid,text) "
        "TO senly_c03_runtime",
        "GRANT SELECT ON content.source_current, content.source_license, content.source_acl, "
        "content.retention_rule TO senly_c03_runtime",
        "GRANT UPDATE (source_id) ON content.source_current, content.source_license, "
        "content.source_acl TO senly_c03_runtime",
        "GRANT UPDATE (retention_policy_id) ON content.retention_rule TO senly_c03_runtime",
        "GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA runtime TO senly_c03_runtime",
        "REVOKE UPDATE, DELETE ON runtime.trigger_event FROM senly_c03_runtime",
        "REVOKE UPDATE, DELETE ON runtime.cron_schedule, runtime.cron_occurrence "
        "FROM senly_c03_runtime",
        "REVOKE UPDATE, DELETE ON runtime.catalog_cron_binding FROM senly_c03_runtime",
        "GRANT UPDATE (next_run_at) ON runtime.cron_schedule TO senly_c03_runtime",
        "GRANT USAGE ON SCHEMA metering TO senly_c03_runtime",
        "GRANT EXECUTE ON FUNCTION metering.cron_budget_allows(uuid,uuid,uuid,text,numeric) "
        "TO senly_c03_runtime",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA runtime TO senly_c03_runtime",
        "GRANT USAGE ON SCHEMA governance TO senly_c03_runtime",
        "GRANT SELECT ON governance.audit_event TO senly_c03_runtime",
        "GRANT USAGE ON SCHEMA integration TO senly_c03_runtime",
        "GRANT SELECT (environment_id, organization_id, action_id, run_id, step_id, "
        "status, version) ON integration.action_intent TO senly_c03_runtime",
        "GRANT SELECT (environment_id, organization_id, action_id, source_event_id, "
        "source_version, source_state, received_at) "
        "ON integration.action_receipt TO senly_c03_runtime",
        "GRANT USAGE ON SCHEMA identity TO senly_c08_identity",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
        "IN SCHEMA identity TO senly_c08_identity",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA identity TO senly_c08_identity",
        "GRANT EXECUTE ON FUNCTION identity.lock_token_revocation(uuid, text, text) "
        "TO senly_c08_identity",
        "CREATE ROLE senly_fr12_identity LOGIN NOSUPERUSER NOCREATEDB "
        "NOCREATEROLE NOINHERIT NOBYPASSRLS",
        "GRANT USAGE ON SCHEMA identity TO senly_fr12_identity",
        "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES "
        "IN SCHEMA identity TO senly_fr12_identity",
        "GRANT EXECUTE ON FUNCTION identity.lock_token_revocation(uuid, text, text) "
        "TO senly_fr12_identity",
        "GRANT EXECUTE ON FUNCTION identity.lock_principal(uuid, uuid), "
        "identity.lock_external_identity(uuid, text, text), "
        "identity.lock_session(uuid, text) TO senly_fr12_identity",
        "GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA identity TO senly_fr12_identity",
        "CREATE ROLE senly_fr07_gateway LOGIN NOSUPERUSER NOCREATEDB "
        "NOCREATEROLE NOINHERIT NOBYPASSRLS",
        "GRANT USAGE ON SCHEMA runtime,metering,model_gateway TO senly_fr07_gateway",
        "GRANT SELECT ON ALL TABLES IN SCHEMA runtime TO senly_fr07_gateway",
        "DO $$ BEGIN IF to_regclass('runtime.workflow_model_identity') IS NOT NULL THEN "
        "REVOKE ALL ON runtime.workflow_model_identity FROM senly_fr07_gateway; "
        "REVOKE UPDATE, DELETE ON runtime.workflow_model_identity FROM senly_c03_runtime; "
        "END IF; END $$",
        "DO $$ BEGIN IF to_regclass('runtime.workflow_tool_observation') IS NOT NULL THEN "
        "REVOKE ALL ON runtime.workflow_tool_observation FROM senly_fr07_gateway; "
        "REVOKE UPDATE, DELETE ON runtime.workflow_tool_observation FROM senly_c03_runtime; "
        "END IF; END $$",
        "DO $$ BEGIN IF to_regclass('runtime.workflow_session_variables') IS NOT NULL THEN "
        "REVOKE ALL ON runtime.workflow_session_variables, runtime.workflow_session_snapshot "
        "FROM senly_fr07_gateway; "
        "REVOKE UPDATE ON runtime.workflow_session_variables, runtime.workflow_session_snapshot "
        "FROM senly_c03_runtime; "
        "GRANT UPDATE(version,variables,updated_at) ON runtime.workflow_session_variables, "
        "runtime.workflow_session_snapshot TO senly_c03_runtime; "
        "END IF; END $$",
        "GRANT UPDATE(version) ON runtime.run TO senly_fr07_gateway",
        "GRANT SELECT,INSERT,UPDATE ON ALL TABLES IN SCHEMA metering TO senly_fr07_gateway",
        "GRANT SELECT,INSERT,UPDATE ON ALL TABLES IN SCHEMA model_gateway TO senly_fr07_gateway",
    )
    with engine.begin() as connection:
        if connection.scalar(text("SELECT current_database()")) != expected_database:
            raise ValueError("当前数据库不属于登记的独立验证实例")
        connection.exec_driver_sql(
            (Path(__file__).resolve().parent / "roles" / "fr30-cases.sql").read_text(
                encoding="utf-8"
            )
        )
        for statement in statements:
            connection.execute(text(statement))
        for name in (
            "fr07-identity-read",
            "fr31-content",
            "fr31-source-read",
            "fr31-identity-read",
            "fr31-runtime",
            "fr08-knowledge",
            "fr01-conversation",
            "fr11-catalog",
            "fr26-opportunities",
            "fr31-assets",
            "fr31-artifacts",
            "fr02-operations",
            "fr06-fulfillment",
            "fr07-management",
            "fr07-runtime",
            "fr07-export-authority",
            "fr07-model-export-worker",
            "fr07-verification-reader",
            "fr07-verification-reconcile",
            "quality",
            "context",
            "desktop",
            "data",
            "fr14-audit",
            "fr14-export",
            "semantics",
            "training",
            "ontology",
            "tooling",
            "governance-upgrade",
            "support",
            "acceptance",
            "pharmacy",
            "suppliers",
            "adoption",
            "personal-notification",
            "membership",
            "recall",
            "replenishment",
            "followup",
            "readiness",
        ):
            connection.exec_driver_sql(
                (Path(__file__).resolve().parent / "roles" / (name + ".sql")).read_text(
                    encoding="utf-8"
                )
            )


def health_report(engine: Engine, root: Path, expected_database: str) -> dict[str, Any]:
    expected_revision = ScriptDirectory.from_config(
        Config(str(root / "alembic.ini"))
    ).get_current_head()
    with engine.connect() as connection:
        database = connection.scalar(text("SELECT current_database()"))
        version = int(connection.scalar(text("SHOW server_version_num")))
        revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        if database != expected_database or not 180000 <= version < 190000:
            raise ValueError("数据库身份或PostgreSQL版本不符合当前验证配置")
        if revision != expected_revision:
            raise ValueError("实际数据库迁移与当前源码版本不一致")
        policy_sql = text(
            "SELECT n.nspname AS schema_name,c.relname AS table_name,c.relrowsecurity,"
            "c.relforcerowsecurity FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
            "WHERE n.nspname IN ('runtime','identity','metering','model_gateway') "
            "AND c.relkind='r' "
            "ORDER BY n.nspname,c.relname"
        )
        policies = connection.execute(policy_sql).mappings().all()
        schemas = {row["schema_name"] for row in policies}
        if schemas != {"runtime", "identity", "metering", "model_gateway"} or any(
            not row["relrowsecurity"] or not row["relforcerowsecurity"] for row in policies
        ):
            raise ValueError("业务表尚未具备强制RLS")
        jobs_sql = text(
            "SELECT count(*) AS ready_count,EXTRACT(EPOCH FROM "
            "(statement_timestamp()-min(available_at))) AS oldest_age_seconds "
            "FROM runtime.job WHERE status='Ready' AND available_at<=statement_timestamp()"
        )
        jobs = connection.execute(jobs_sql).mappings().one()
        outbox_sql = text(
            "SELECT count(*) AS pending_count,EXTRACT(EPOCH FROM "
            "(statement_timestamp()-min(created_at))) AS oldest_age_seconds "
            "FROM runtime.outbox WHERE delivered_at IS NULL"
        )
        outbox = connection.execute(outbox_sql).mappings().one()
    return {
        "data_mode": "SIMULATED",
        "database": database,
        "server_version_num": version,
        "migration_revision": revision,
        "expected_revision": expected_revision,
        "forced_rls_tables": [dict(row) for row in policies],
        "ready_job_count": jobs["ready_count"],
        "oldest_ready_job_seconds": str(jobs["oldest_age_seconds"])
        if jobs["oldest_age_seconds"] is not None
        else None,
        "pending_outbox_count": outbox["pending_count"],
        "oldest_outbox_seconds": str(outbox["oldest_age_seconds"])
        if outbox["oldest_age_seconds"] is not None
        else None,
        "observed_at": datetime.now(UTC).isoformat(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="检查独立SIMULATED数据库及运行指标")
    parser.add_argument("operation", choices=("roles", "health"))
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    engine = create_engine(os.environ["SENLY_DATABASE_URL"], hide_parameters=True)
    if arguments.operation == "roles":
        create_runtime_roles(engine, os.environ["SENLY_C08_DATABASE_NAME"])
        print("独立实例的受限运行角色已建立")
    else:
        if arguments.output is None:
            raise ValueError("健康检查需要明确输出文件")
        result = health_report(engine, root, os.environ["SENLY_C08_DATABASE_NAME"])
        write_json_once(arguments.output, result)
        print(json.dumps({"result": "PASS", "migration_revision": result["migration_revision"]}))
    engine.dispose()


if __name__ == "__main__":
    main()
