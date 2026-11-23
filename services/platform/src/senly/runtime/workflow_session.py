from dataclasses import dataclass
from typing import cast

from pydantic import JsonValue
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Connection

from .results import RunScope


@dataclass
class WorkflowSession:
    scope: RunScope
    version: int
    variables: dict[str, JsonValue]

    @classmethod
    def load(cls, connection: Connection, scope: RunScope) -> "WorkflowSession":
        connection.execute(text("""
            INSERT INTO runtime.workflow_session_snapshot (
                environment_id, organization_id, run_id, version, variables, created_by
            )
            SELECT r.environment_id, r.organization_id, r.run_id,
                COALESCE(s.version, 0), COALESCE(s.variables, '{}'::jsonb), r.initiator_id
            FROM runtime.run r
            LEFT JOIN runtime.workflow_session_variables s
                USING (
                    environment_id, organization_id, application_id, session_id,
                    initiator_id, executor_id, purpose
                )
            WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
                AND r.run_id=:run_id AND r.admission ? 'schema_debug'
            ON CONFLICT (environment_id, organization_id, run_id) DO NOTHING
        """), scope.parameters())
        row = connection.execute(text("""
            SELECT version, variables FROM runtime.workflow_session_snapshot
            WHERE environment_id=:environment_id AND organization_id=:organization_id
                AND run_id=:run_id
        """), scope.parameters()).one()
        return cls(scope, row.version, cast(dict[str, JsonValue], row.variables))

    def update(self, connection: Connection, name: str, value: JsonValue) -> bool:
        args = {**self.scope.parameters(), "version": self.version, "changes": {name: value}}
        version = connection.execute(text("""
            INSERT INTO runtime.workflow_session_variables AS stored (
                environment_id, organization_id, application_id, session_id,
                initiator_id, executor_id, purpose, version, variables
            )
            SELECT r.environment_id, r.organization_id, r.application_id, r.session_id,
                r.initiator_id, r.executor_id, r.purpose, 1, :changes
            FROM runtime.run r
            WHERE r.environment_id=:environment_id AND r.organization_id=:organization_id
                AND r.run_id=:run_id AND r.admission ? 'schema_debug'
                AND (:version=0 OR EXISTS (
                    SELECT 1 FROM runtime.workflow_session_variables s
                    WHERE (s.environment_id, s.organization_id, s.application_id, s.session_id,
                           s.initiator_id, s.executor_id, s.purpose) =
                          (r.environment_id, r.organization_id, r.application_id, r.session_id,
                           r.initiator_id, r.executor_id, r.purpose)
                        AND s.version=:version
                ))
            ON CONFLICT (
                environment_id, organization_id, application_id, session_id,
                initiator_id, executor_id, purpose
            )
            DO UPDATE SET variables=stored.variables || excluded.variables,
                version=stored.version+1, updated_at=statement_timestamp()
            WHERE stored.version=:version
            RETURNING version
        """).bindparams(bindparam("changes", type_=JSONB)), args).scalar_one_or_none()
        if version is None:
            return False
        connection.execute(text("""
            UPDATE runtime.workflow_session_snapshot
            SET variables=variables || :changes, version=:updated, updated_at=statement_timestamp()
            WHERE environment_id=:environment_id AND organization_id=:organization_id
                AND run_id=:run_id AND version=:version
            RETURNING version
        """).bindparams(bindparam("changes", type_=JSONB)), {
            **args, "updated": version,
        }).scalar_one()
        self.version = version
        self.variables[name] = value
        return True
