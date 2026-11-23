from sqlalchemy import text
from sqlalchemy.engine import Connection

from senly.contracts.data_models import ActionDefinition

ACTION_DEPENDENCIES = text("""
    SELECT EXISTS (
        SELECT 1 FROM tooling.tool AS tool
        JOIN tooling.tool_version AS version
          ON version.environment_id = tool.environment_id
         AND version.organization_id = tool.organization_id
         AND version.tool_id = tool.tool_id
         AND version.tool_version = tool.tool_version
        WHERE tool.environment_id = :environment AND tool.organization_id = :organization
          AND tool.resource_id = :tool_id AND tool.revision = :tool_revision
          AND tool.status = 'Enabled' AND tool.mode = 'Write' AND version.status = 'Enabled'
    ) AND EXISTS (
        SELECT 1 FROM data.source_connection AS source
        WHERE source.environment_id = :environment AND source.organization_id = :organization
          AND source.resource_id = :source_id AND source.status = 'NORMAL'
          AND source.validation_state = 'PASSED'
    )
""")


def current_action_dependencies(
    connection: Connection, scope: dict[str, str], definition: ActionDefinition
) -> bool:
    return bool(connection.scalar(ACTION_DEPENDENCIES, {
        **scope,
        "tool_id": definition.tool_binding.resource_id,
        "tool_revision": int(definition.tool_binding.revision),
        "source_id": definition.source_id,
    }))
