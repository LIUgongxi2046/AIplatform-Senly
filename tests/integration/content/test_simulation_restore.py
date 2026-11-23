import fcntl
import json
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import TypedDict
from uuid import UUID, uuid4

import pytest
from botocore.exceptions import ClientError
from senly.content import simulation
from sqlalchemy import create_engine, text


class SourceArguments(TypedDict):
    environment_id: UUID
    organization_id: UUID
    principal_id: UUID
    authority: simulation.SimulatedSourceAuthority
    policy_id: UUID
    policy_version: int


def test_restore_reads_original_source_in_read_only_transaction() -> None:
    engine = create_engine(os.environ["SENLY_CONTENT_ADMIN_URL"], hide_parameters=True)
    readonly = create_engine(
        os.environ["SENLY_CONTENT_ADMIN_URL"],
        hide_parameters=True,
        execution_options={"postgresql_readonly": True},
    )
    environment, organization, principal, policy = uuid4(), uuid4(), uuid4(), uuid4()
    authority = simulation.SimulatedSourceAuthority(
        source_id=uuid4(),
        source_version="SIMULATED-restore-1",
        license_ref=uuid4(),
        retention_policy_id=uuid4(),
        acl_version=1,
        purpose="SIMULATED-FR31-restore",
        max_bytes=100_000,
        max_pages=10,
    )
    arguments: SourceArguments = {
        "environment_id": environment,
        "organization_id": organization,
        "principal_id": principal,
        "authority": authority,
        "policy_id": policy,
        "policy_version": 1,
    }
    registered = simulation.register_simulated_source(engine, **arguments)
    assert simulation.read_simulated_source(readonly, **arguments) == registered
    with engine.begin() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM content.source_policy WHERE environment_id=:environment"
                ),
                {"environment": environment},
            )
            == 1
        )
        connection.execute(
            text(
                "UPDATE content.source_acl SET revoked_at=now() "
                "WHERE environment_id=:environment AND organization_id=:organization"
            ),
            {"environment": environment, "organization": organization},
        )
    with pytest.raises(ValueError, match="来源ACL"):
        simulation.read_simulated_source(readonly, **arguments)
    absent: SourceArguments = {**arguments, "environment_id": uuid4()}
    with pytest.raises(ValueError, match="来源政策"):
        simulation.read_simulated_source(readonly, **absent)
    with engine.begin() as connection:
        assert (
            connection.scalar(
                text(
                    "SELECT count(*) FROM content.source_policy WHERE environment_id=:environment"
                ),
                {"environment": absent["environment_id"]},
            )
            == 0
        )
    readonly.dispose()
    engine.dispose()


def test_object_storage_restore_preserves_original_bucket_and_object(tmp_path: Path) -> None:
    directory = tmp_path / "objects"
    directory.mkdir()
    root = Path(__file__).resolve().parents[3]
    bucket = "senly-restore-" + uuid4().hex
    with simulation.start_simulated_object_storage(directory, root, bucket) as created:
        created.client.put_object(Bucket=bucket, Key="original.txt", Body=b"SIMULATED-original")
    with simulation.start_simulated_object_storage(
        directory, root, bucket, restore=True
    ) as restored:
        response = restored.client.get_object(Bucket=bucket, Key="original.txt")
        with response["Body"] as content:
            assert content.read() == b"SIMULATED-original"


def test_object_storage_restore_refuses_missing_bucket(tmp_path: Path) -> None:
    directory = tmp_path / "missing-objects"
    directory.mkdir()
    root = Path(__file__).resolve().parents[3]
    with pytest.raises(ClientError) as missing:
        simulation.start_simulated_object_storage(
            directory, root, "senly-missing-" + uuid4().hex, restore=True
        )
    metadata = missing.value.response.get("ResponseMetadata")
    assert metadata is not None and metadata.get("HTTPStatusCode") == 404


def test_object_storage_refuses_second_owner_of_same_directory(tmp_path: Path) -> None:
    directory = tmp_path / "exclusive-objects"
    directory.mkdir()
    root = Path(__file__).resolve().parents[3]
    with simulation.start_simulated_object_storage(directory, root, "senly-exclusive"):
        with pytest.raises(RuntimeError, match="对象服务启动失败"):
            duplicate = simulation.start_simulated_object_storage(
                directory, root, "senly-exclusive", restore=True
            )
            duplicate.close()


def test_parent_termination_stops_owned_object_service_before_restore(tmp_path: Path) -> None:
    directory = tmp_path / "parent-objects"
    directory.mkdir()
    root = Path(__file__).resolve().parents[3]
    parent_script = Path(__file__).with_name("object_storage_parent.py")
    with (tmp_path / "parent.log").open("w") as errors:
        parent = subprocess.Popen(
            [sys.executable, str(parent_script), str(directory)],
            cwd=root,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
        )
        assert parent.stdout is not None
        state = json.loads(parent.stdout.readline())
        assert state["running"] is True
        parent.kill()
        parent.communicate(timeout=10)
    lock_path = directory.with_name(directory.name + ".lock")
    assert lock_path.is_file()

    def deadline(signum: int, frame: object) -> None:
        raise TimeoutError("原对象服务没有释放目录")

    previous = signal.signal(signal.SIGALRM, deadline)
    signal.alarm(10)
    try:
        with lock_path.open("r+b") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            fcntl.flock(lock, fcntl.LOCK_UN)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
    with simulation.start_simulated_object_storage(
        directory, root, "senly-parent-recovery", restore=True
    ) as restored:
        assert restored.process.poll() is None
