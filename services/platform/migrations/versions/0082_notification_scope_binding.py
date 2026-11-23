import sqlalchemy as sa
from alembic import op

revision = "0082_notification_scope"
down_revision = "0081_access_verify_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("notification_delivery_attempt", "notification_delivery_confirmation"):
        op.add_column(table, sa.Column("recipient_scope_id", sa.Uuid()), schema="personal")
        op.add_column(
            table, sa.Column("recipient_scope_version", sa.BigInteger()), schema="personal"
        )
        op.create_check_constraint(
            f"{table}_scope_pair", table,
            "(recipient_scope_id IS NULL AND recipient_scope_version IS NULL) OR "
            "(recipient_scope_id IS NOT NULL AND recipient_scope_version IS NOT NULL "
            "AND recipient_scope_version > 0)", schema="personal",
        )
    columns = [
        "environment_id", "organization_id", "attempt_id", "notification_id", "receiver_id",
        "channel", "recipient_session_digest", "source_request_ref", "recipient_scope_id",
        "recipient_scope_version",
    ]
    op.create_unique_constraint(
        "notification_attempt_scope_identity", "notification_delivery_attempt", columns,
        schema="personal",
    )
    op.create_foreign_key(
        "notification_confirmation_scope_fk", "notification_delivery_confirmation",
        "notification_delivery_attempt", columns, columns,
        source_schema="personal", referent_schema="personal",
    )
    op.execute("""
        CREATE FUNCTION personal.check_notification_scope(
            target_environment uuid, target_organization uuid, target_receiver uuid,
            target_session text, target_scope uuid, target_version bigint
        ) RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        BEGIN
            IF target_environment IS DISTINCT FROM
                nullif(current_setting('senly.environment_id',true),'')::uuid OR
               target_organization IS DISTINCT FROM
                nullif(current_setting('senly.organization_id',true),'')::uuid THEN
                RAISE EXCEPTION 'Notification scope context mismatch';
            END IF;
            IF NOT identity.lock_principal(target_environment, target_receiver) OR
               NOT identity.lock_session(target_environment, target_session) THEN
                RAISE EXCEPTION 'Notification identity or session is unavailable';
            END IF;
            PERFORM 1 FROM identity.session_scope ss JOIN identity.session s
                ON s.environment_id=ss.environment_id AND s.session_digest=ss.session_digest
                AND s.principal_id=ss.principal_id
                WHERE ss.environment_id=target_environment
                AND ss.organization_id=target_organization
                AND ss.principal_id=target_receiver AND ss.session_digest=target_session
                AND ss.scope_id=target_scope AND ss.scope_version=target_version
                AND s.scope_version=ss.scope_version AND s.revoked_at IS NULL
                AND s.expires_at>statement_timestamp() AND ss.expires_at>statement_timestamp();
            IF NOT FOUND THEN RAISE EXCEPTION 'Notification session scope is not current'; END IF;
        END;
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION "
        "personal.check_notification_scope(uuid,uuid,uuid,text,uuid,bigint) FROM PUBLIC"
    )
    op.execute("""
        CREATE FUNCTION personal.guard_notification_scope() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        BEGIN
            IF TG_OP='INSERT' THEN
                IF NEW.channel='WORKBENCH' THEN
                    IF NEW.recipient_scope_id IS NULL OR NEW.recipient_scope_version IS NULL THEN
                        RAISE EXCEPTION 'Workbench delivery requires current scope';
                    END IF;
                    PERFORM personal.check_notification_scope(
                        NEW.environment_id, NEW.organization_id, NEW.receiver_id,
                        NEW.recipient_session_digest, NEW.recipient_scope_id,
                        NEW.recipient_scope_version
                    );
                END IF;
            ELSIF (NEW.recipient_scope_id, NEW.recipient_scope_version) IS DISTINCT FROM
                  (OLD.recipient_scope_id, OLD.recipient_scope_version) THEN
                RAISE EXCEPTION 'Notification scope is immutable';
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    for table in ("notification_delivery_attempt", "notification_delivery_confirmation"):
        op.execute(
            f"CREATE TRIGGER notification_scope_guard BEFORE INSERT OR UPDATE ON personal.{table} "
            "FOR EACH ROW EXECUTE FUNCTION personal.guard_notification_scope()"
        )


def downgrade() -> None:
    raise RuntimeError("通知会话范围绑定不允许自动降级")
