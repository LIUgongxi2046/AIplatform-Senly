from alembic import op

revision = "0062_identity_directory_locks"
down_revision = "0061_data_scope_refs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION identity.directory_lock_key(
            target_environment uuid, target_organization uuid, target_kind text
        ) RETURNS bigint LANGUAGE plpgsql STABLE AS $$
        BEGIN
            IF target_environment IS NULL OR target_organization IS NULL OR target_kind IS NULL
                OR target_environment IS DISTINCT FROM
                    nullif(current_setting('senly.environment_id', true), '')::uuid
                OR target_organization IS DISTINCT FROM
                    nullif(current_setting('senly.organization_id', true), '')::uuid
                OR target_kind NOT IN (
                    'organizations', 'identity-mappings', 'authorization-roles',
                    'service-identities', 'workspaces', 'resource-authorizations',
                    'credential-references'
                ) THEN
                RAISE EXCEPTION 'Invalid directory lock scope or resource kind';
            END IF;
            RETURN hashtextextended(
                'senly.identity.directory:' || target_environment::text || ':' ||
                target_organization::text || ':' || target_kind, 612947305
            );
        END;
        $$
    """)
    for name, lock_function in (
        ("lock_directory_shared", "pg_advisory_xact_lock_shared"),
        ("lock_directory_exclusive", "pg_advisory_xact_lock"),
    ):
        op.execute(f"""
            CREATE FUNCTION identity.{name}(
                target_environment uuid, target_organization uuid, target_kind text
            ) RETURNS void LANGUAGE sql AS $$
                SELECT {lock_function}(
                    identity.directory_lock_key(
                        target_environment, target_organization, target_kind
                    )
                )
            $$
        """)
        op.execute(f"REVOKE ALL ON FUNCTION identity.{name}(uuid, uuid, text) FROM PUBLIC")


def downgrade() -> None:
    raise RuntimeError("身份目录事务锁不允许自动降级")
