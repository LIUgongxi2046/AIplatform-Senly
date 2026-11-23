from collections.abc import Callable
from contextlib import nullcontext
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine


class JobLease(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    environment_id: UUID
    organization_id: UUID
    run_id: UUID
    step_id: UUID
    job_id: UUID
    lease_owner: UUID
    lease_until: AwareDatetime
    fence: Annotated[int, Field(gt=0)]
    step_version: Annotated[int, Field(gt=0)]
    run_version: Annotated[int, Field(gt=0)]


class RuntimeQueue:
    def __init__(
        self,
        engine: Engine,
        on_claim: Callable[[Connection, JobLease], UUID] | None = None,
        on_complete: Callable[[Connection, JobLease], UUID] | None = None,
    ) -> None:
        self.engine = engine
        self.on_claim = on_claim
        self.on_complete = on_complete

    def _set_scope(
        self, connection: Connection, environment_id: UUID, organization_id: UUID
    ) -> None:
        # 范围仅在当前事务有效，连接归还后自动清理。
        connection.execute(
            text(
                "SELECT set_config('senly.environment_id', :environment_id, true), "
                "set_config('senly.organization_id', :organization_id, true)"
            ),
            {"environment_id": str(environment_id), "organization_id": str(organization_id)},
        )

    def claim(
        self,
        environment_id: UUID,
        organization_id: UUID,
        queue: str,
        owner: UUID,
        lease_seconds: int,
        *,
        run_id: UUID | None = None,
        job_id: UUID | None = None,
        connection: Connection | None = None,
    ) -> JobLease | None:
        if lease_seconds <= 0 or not 1 <= len(queue) <= 32:
            raise ValueError("作业队列或租约期限无效")
        if connection is not None and not connection.in_transaction():
            raise ValueError("领取作业需要调用方当前事务")
        with self.engine.begin() if connection is None else nullcontext(connection) as connection:
            self._set_scope(connection, environment_id, organization_id)
            selected_run = connection.execute(
                text(
                    "SELECT r.run_id FROM runtime.run r WHERE r.environment_id=:environment_id "
                    "AND r.organization_id=:organization_id AND r.status='Running' "
                    "AND (CAST(:run_id AS uuid) IS NULL OR r.run_id=:run_id) "
                    "AND r.deadline_at>statement_timestamp() "
                    "AND EXISTS (SELECT 1 FROM runtime.job j "
                    "JOIN runtime.step s USING(environment_id,organization_id,run_id,step_id) "
                    "WHERE j.environment_id=r.environment_id "
                    "AND j.organization_id=r.organization_id "
                    "AND j.run_id=r.run_id AND j.queue=:queue AND "
                    "(CAST(:job_id AS uuid) IS NULL OR j.job_id=:job_id) AND "
                    "((j.status='Ready' AND s.status='Ready' "
                    "AND j.available_at<=statement_timestamp()) "
                    "OR (j.status='Leased' AND s.status='Running' "
                    "AND j.lease_until<=statement_timestamp()))) "
                    "ORDER BY r.created_at,r.run_id FOR UPDATE OF r SKIP LOCKED LIMIT 1"
                ),
                {
                    "environment_id": environment_id,
                    "organization_id": organization_id,
                    "queue": queue,
                    "run_id": run_id,
                    "job_id": job_id,
                },
            ).scalar_one_or_none()
            if selected_run is None:
                return None
            statement = text(
                "WITH selected AS ("
                "SELECT j.job_id, s.version AS step_version, r.version AS run_version, "
                "r.deadline_at FROM runtime.job j "
                "JOIN runtime.step s USING (environment_id, organization_id, run_id, step_id) "
                "JOIN runtime.run r USING (environment_id, organization_id, run_id) "
                "WHERE j.environment_id = :environment_id "
                "AND j.organization_id = :organization_id AND j.queue = :queue "
                "AND r.run_id=:selected_run "
                "AND (CAST(:job_id AS uuid) IS NULL OR j.job_id=:job_id) "
                "AND r.status = 'Running' AND r.deadline_at > statement_timestamp() "
                "AND ((j.status = 'Ready' AND s.status = 'Ready' "
                "AND j.available_at <= statement_timestamp()) OR "
                "(j.status = 'Leased' AND s.status = 'Running' "
                "AND j.lease_until <= statement_timestamp())) "
                "ORDER BY j.available_at, j.job_id "
                "FOR UPDATE OF j, s, r SKIP LOCKED LIMIT 1) "
                "UPDATE runtime.job j SET status = 'Leased', lease_owner = :owner, "
                "lease_until = LEAST(selected.deadline_at, statement_timestamp() "
                "+ make_interval(secs => :lease_seconds)), fence = j.fence + 1 "
                "FROM selected WHERE j.job_id = selected.job_id "
                "RETURNING j.environment_id, j.organization_id, j.run_id, j.step_id, "
                "j.job_id, j.lease_owner, j.lease_until, j.fence, "
                "selected.step_version + 1 AS step_version, selected.run_version"
            )
            parameters = {
                "environment_id": environment_id,
                "organization_id": organization_id,
                "queue": queue,
                "owner": owner,
                "lease_seconds": lease_seconds,
                "selected_run": selected_run,
                "job_id": job_id,
            }
            row = connection.execute(statement, parameters).mappings().one_or_none()
            if row is None:
                return None
            lease = JobLease.model_validate(dict(row))
            values = lease.model_dump()
            connection.execute(
                text(
                    "UPDATE runtime.step SET status = 'Running', version = version + 1 "
                    "WHERE environment_id = :environment_id AND organization_id = :organization_id "
                    "AND run_id = :run_id AND step_id = :step_id"
                ),
                values,
            )
            connection.execute(
                text(
                    "UPDATE runtime.step_attempt SET status = 'Expired', "
                    "finished_at = statement_timestamp() WHERE environment_id = :environment_id "
                    "AND organization_id = :organization_id AND job_id = :job_id "
                    "AND status = 'Running' AND fence < :fence"
                ),
                values,
            )
            connection.execute(
                text(
                    "INSERT INTO runtime.step_attempt "
                    "(environment_id, organization_id, job_id, fence, lease_owner, status) "
                    "VALUES (:environment_id, :organization_id, :job_id, :fence, "
                    ":lease_owner, 'Running')"
                ),
                values,
            )
            if self.on_claim is not None:
                self.on_claim(connection, lease)
                run_version = connection.execute(
                    text(
                        "SELECT version FROM runtime.run WHERE environment_id=:environment_id "
                        "AND organization_id=:organization_id AND run_id=:run_id"
                    ),
                    lease.model_dump(),
                ).scalar_one()
                lease = lease.model_copy(update={"run_version": run_version})
            return lease

    def validate_current(self, connection: Connection, lease: JobLease) -> None:
        self._require_current(connection, lease)

    def _require_current(
        self, connection: Connection, lease: JobLease, observation: bool = False
    ) -> None:
        if not self.has_current(connection, lease, observation):
            raise ValueError("作业执行资格已经失效")

    def has_current(
        self, connection: Connection, lease: JobLease, observation: bool = False,
    ) -> bool:
        self._set_scope(connection, lease.environment_id, lease.organization_id)
        connection.execute(
            text(
                "SELECT run_id FROM runtime.run WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id FOR UPDATE"
            ),
            lease.model_dump(),
        ).scalar_one_or_none()
        current = connection.execute(
            text(
                "SELECT j.job_id FROM runtime.job j "
                "JOIN runtime.step s USING (environment_id, organization_id, run_id, step_id) "
                "JOIN runtime.run r USING (environment_id, organization_id, run_id) "
                "WHERE j.environment_id = :environment_id AND j.organization_id = :organization_id "
                "AND j.run_id = :run_id AND j.step_id = :step_id AND j.job_id = :job_id "
                "AND j.status = 'Leased' AND j.lease_owner = :lease_owner AND j.fence = :fence "
                "AND j.lease_until > statement_timestamp() "
                "AND (r.status='Running' OR (:observation AND r.status='Unknown')) "
                "AND r.deadline_at > statement_timestamp() AND s.status = 'Running' "
                "AND s.version = :step_version FOR UPDATE OF j, s, r"
            ),
            {**lease.model_dump(), "observation": observation},
        ).scalar_one_or_none()
        return current is not None

    def renew(self, lease: JobLease, lease_seconds: int) -> JobLease:
        with self.engine.begin() as connection:
            return self.renew_in_transaction(connection, lease, lease_seconds)

    def renew_in_transaction(
        self, connection: Connection, lease: JobLease, lease_seconds: int,
    ) -> JobLease:
        if not connection.in_transaction():
            raise ValueError("续租需要调用方当前事务")
        if lease_seconds <= 0:
            raise ValueError("租约期限必须大于零")
        self._require_current(connection, lease)
        expiry = connection.execute(
            text(
                "UPDATE runtime.job j SET lease_until = LEAST(r.deadline_at, "
                "statement_timestamp() + make_interval(secs => :lease_seconds)) "
                "FROM runtime.run r WHERE j.job_id = :job_id "
                "AND r.environment_id = j.environment_id "
                "AND r.organization_id = j.organization_id AND r.run_id = j.run_id "
                "RETURNING j.lease_until"
            ),
            {"job_id": lease.job_id, "lease_seconds": lease_seconds},
        ).scalar_one()
        if not isinstance(expiry, datetime):
            raise TypeError("数据库租约时点无效")
        return lease.model_copy(update={"lease_until": expiry})

    def complete(self, lease: JobLease, result_ref: UUID, expected_run_version: int) -> UUID:
        with self.engine.begin() as connection:
            return self.complete_in_transaction(connection, lease, result_ref, expected_run_version)

    def validate_lease(
        self, connection: Connection, lease: JobLease, observation: bool = False
    ) -> None:
        self._require_current(connection, lease, observation)

    def complete_in_transaction(
        self, connection: Connection, lease: JobLease, result_ref: UUID, expected_run_version: int
    ) -> UUID:
        self._require_current(connection, lease)
        result = connection.execute(
            text(
                "SELECT result_ref FROM runtime.result WHERE environment_id=:environment_id "
                "AND organization_id=:organization_id AND run_id=:run_id AND result_ref=:result_ref"
            ),
            {**lease.model_dump(), "result_ref": result_ref},
        ).scalar_one_or_none()
        if result is None:
            raise LookupError("步骤完成需要当前Run的不可变结果内容")
        event_id = uuid4()
        values = {
            **lease.model_dump(),
            "result_ref": result_ref,
            "expected_run_version": expected_run_version,
            "event_id": event_id,
        }
        changed = connection.execute(
            text(
                "UPDATE runtime.run SET version = version + 1 "
                "WHERE environment_id = :environment_id AND organization_id = :organization_id "
                "AND run_id = :run_id AND version = :expected_run_version RETURNING version"
            ),
            values,
        ).scalar_one_or_none()
        if changed is None:
            raise ValueError("Run版本已经变化")
        connection.execute(
            text(
                "UPDATE runtime.step SET status = 'Succeeded', result_ref = :result_ref, "
                "version = version + 1 WHERE environment_id = :environment_id "
                "AND organization_id = :organization_id AND step_id = :step_id"
            ),
            values,
        )
        connection.execute(
            text(
                "UPDATE runtime.job SET status = 'Completed', lease_owner = NULL, "
                "lease_until = NULL WHERE job_id = :job_id"
            ),
            values,
        )
        connection.execute(
            text(
                "UPDATE runtime.step_attempt SET status = 'Succeeded', "
                "finished_at = statement_timestamp() WHERE environment_id = :environment_id "
                "AND organization_id = :organization_id AND job_id = :job_id AND fence = :fence"
            ),
            values,
        )
        if self.on_complete is not None:
            return self.on_complete(connection, lease)
        connection.execute(
            text(
                "INSERT INTO runtime.outbox (event_id, environment_id, organization_id, "
                "aggregate_id, aggregate_version, event_type, schema_version, payload_ref) "
                "VALUES (:event_id, :environment_id, :organization_id, :step_id, "
                ":step_version + 1, 'step.updated', '1.0.0', :result_ref)"
            ),
            values,
        )
        return event_id
