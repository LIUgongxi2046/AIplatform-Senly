from alembic import op

revision = "0068_notification_policy_locks"
down_revision = "0067_identity_verify_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION personal.notification_policy_lock_key(
            target_environment uuid, target_organization uuid, target_policy uuid
        ) RETURNS bigint LANGUAGE plpgsql STABLE AS $$
        BEGIN
            IF target_environment IS NULL OR target_organization IS NULL OR target_policy IS NULL
                OR target_environment IS DISTINCT FROM
                    nullif(current_setting('senly.environment_id', true), '')::uuid
                OR target_organization IS DISTINCT FROM
                    nullif(current_setting('senly.organization_id', true), '')::uuid THEN
                RAISE EXCEPTION 'Invalid notification policy lock scope';
            END IF;
            RETURN hashtextextended(
                'senly.personal.notification.policy:' || target_environment::text || ':' ||
                target_organization::text || ':' || target_policy::text, 392841737
            );
        END;
        $$
    """)
    op.execute("""
        CREATE FUNCTION personal.lock_notification_policy_shared(
            target_environment uuid, target_organization uuid, target_policy uuid
        ) RETURNS void LANGUAGE sql AS $$
            SELECT pg_advisory_xact_lock_shared(
                personal.notification_policy_lock_key(
                    target_environment, target_organization, target_policy
                )
            )
        $$
    """)
    op.execute("""
        CREATE FUNCTION personal.lock_notification_policy_exclusive(
            target_environment uuid, target_organization uuid, target_policy uuid
        ) RETURNS void LANGUAGE plpgsql AS $$
        DECLARE lock_key bigint;
        BEGIN
            lock_key := personal.notification_policy_lock_key(
                target_environment, target_organization, target_policy
            );
            IF EXISTS (
                SELECT 1 FROM pg_locks WHERE pid=pg_backend_pid() AND locktype='advisory'
                    AND objsubid=1 AND mode='ShareLock' AND granted
                    AND classid=((lock_key >> 32) & 4294967295)::oid
                    AND objid=(lock_key & 4294967295)::oid
            ) THEN
                RAISE EXCEPTION 'Notification policy lock upgrade is not allowed';
            END IF;
            PERFORM pg_advisory_xact_lock(lock_key);
        END;
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION personal.lock_notification_policy_shared(uuid, uuid, uuid) "
        "FROM PUBLIC"
    )
    op.execute(
        "REVOKE ALL ON FUNCTION personal.lock_notification_policy_exclusive(uuid, uuid, uuid) "
        "FROM PUBLIC"
    )


def downgrade() -> None:
    raise RuntimeError("通知政策事务锁不允许自动降级")
