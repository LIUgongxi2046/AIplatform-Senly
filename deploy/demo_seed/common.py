from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import Engine, text
from sqlalchemy.engine import Connection


@dataclass
class DemoSeedContext:
    environment_id: UUID
    organization_id: UUID
    primary_actor_id: UUID
    primary_actor_name: str
    primary_subject: str
    purpose: str
    issuer: str
    retention_policy_id: UUID
    data_policy_ref: UUID
    budget_scope_id: UUID
    pricing_version: UUID
    engines: dict[str, Engine]
    preview_principals: dict[str, UUID]
    preview_names: dict[str, str]
    grant_org_actions: Callable[[str, Sequence[str]], None]
    grant_resources: Callable[[str, Sequence[tuple[UUID, str]]], None]
    plugin_signing_key: Any
    plugin_vault: Any
    plugin_kms_key_ref: str
    mcp_endpoints: tuple[str, ...]
    idp_endpoints: tuple[str, ...]
    idp_secret_file: Path | None
    mcp_gateway: Any
    gov_authorize: Callable[[UUID, str], Any]
    harness_executor_digest: str
    output_dir: Path
    extra: dict[str, Any] = field(default_factory=dict)


def det_uuid(namespace: UUID, *parts: object) -> UUID:
    return uuid5(namespace, "/".join(str(p) for p in parts))


def set_rls(conn: Connection, env_id: UUID, org_id: UUID) -> None:
    conn.execute(
        text(
            "SELECT set_config('senly.environment_id', :env, true), "
            "set_config('senly.organization_id', :org, true)"
        ),
        {"env": str(env_id), "org": str(org_id)},
    )


def set_run_rls(conn: Connection, env_id: UUID, org_id: UUID, run_id: UUID) -> None:
    conn.execute(
        text(
            "SELECT set_config('senly.environment_id', :env, true), "
            "set_config('senly.organization_id', :org, true), "
            "set_config('senly.run_id', :run, true)"
        ),
        {"env": str(env_id), "org": str(org_id), "run": str(run_id)},
    )


def count_rows(
    conn: Connection,
    schema: str,
    table_name: str,
    env_id: UUID,
    org_id: UUID | None = None,
    *,
    uuid_cols: bool = False,
) -> int:
    env_val: Any = env_id if uuid_cols else str(env_id)
    if org_id is None:
        return int(
            conn.execute(
                text(f'SELECT count(*) FROM "{schema}"."{table_name}" WHERE environment_id = :env'),
                {"env": env_val},
            ).scalar_one()
        )
    org_val: Any = org_id if uuid_cols else str(org_id)
    return int(
        conn.execute(
            text(
                f'SELECT count(*) FROM "{schema}"."{table_name}" '
                "WHERE environment_id = :env AND organization_id = :org"
            ),
            {"env": env_val, "org": org_val},
        ).scalar_one()
    )
