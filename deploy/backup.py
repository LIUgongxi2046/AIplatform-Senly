import argparse
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url

from deploy.database import require_success, require_tool
from deploy.evidence import digest_file, record_command, write_json_once


class BackupReceipt(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    backup_id: UUID
    data_mode: Literal["SIMULATED"]
    database: str
    migration_revision: str
    started_at: AwareDatetime
    finished_at: AwareDatetime
    archive_path: str
    archive_sha256: str
    inventory_sha256: str
    restoration_status: Literal["NOT_RUN"] = "NOT_RUN"


def create_backup(root: Path, output: Path, url: URL, expected_database: str) -> BackupReceipt:
    root = root.resolve()
    output = output.resolve()
    if not output.is_relative_to(root / ".research_work"):
        raise ValueError("备份证据必须位于当前项目专用目录")
    if url.database != expected_database or url.password is not None:
        raise ValueError("当前SIMULATED备份需要登记的独立本地数据库身份")
    host = url.query.get("host")
    port = url.query.get("port")
    if not isinstance(host, str) or not Path(host).resolve().is_relative_to(root / ".s"):
        raise ValueError("当前SIMULATED备份只读取项目独立Unix socket实例")
    if not isinstance(port, str) or url.username is None:
        raise ValueError("备份缺少明确端口或数据库角色")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.connect() as connection:
            actual_database = connection.scalar(text("SELECT current_database()"))
            revision = connection.scalar(text("SELECT version_num FROM alembic_version"))
        if actual_database != expected_database or not isinstance(revision, str):
            raise ValueError("备份实例身份或迁移版本无法确认")
    finally:
        engine.dispose()
    environment = dict(os.environ)
    environment.update(
        PGHOST=host,
        PGPORT=port,
        PGUSER=url.username,
        PGDATABASE=expected_database,
    )
    environment.pop("PGPASSWORD", None)
    archive = output / "database.dump"
    started = datetime.now(UTC)
    require_success(
        record_command(
            root,
            output,
            "database-backup",
            (require_tool("pg_dump"), "--format=custom", "--no-password", "--file=" + str(archive)),
            environment,
        )
    )
    archive.chmod(0o400)
    inventory = record_command(
        root,
        output,
        "backup-inventory",
        (require_tool("pg_restore"), "--list", str(archive)),
        environment,
    )
    require_success(inventory)
    receipt = BackupReceipt(
        backup_id=uuid4(),
        data_mode="SIMULATED",
        database=expected_database,
        migration_revision=revision,
        started_at=started,
        finished_at=datetime.now(UTC),
        archive_path=archive.name,
        archive_sha256=digest_file(archive),
        inventory_sha256=inventory.output_sha256,
    )
    write_json_once(output / "backup-receipt.json", receipt.model_dump(mode="json"))
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description="备份项目独立SIMULATED数据库并核验归档目录")
    parser.add_argument("--mode", required=True, choices=("SIMULATED",))
    parser.add_argument("--output", required=True, type=Path)
    arguments = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    receipt = create_backup(
        root,
        arguments.output,
        make_url(os.environ["SENLY_DATABASE_URL"]),
        os.environ["SENLY_C08_DATABASE_NAME"],
    )
    print("SIMULATED备份及归档目录核验通过 " + receipt.archive_sha256)


if __name__ == "__main__":
    main()
