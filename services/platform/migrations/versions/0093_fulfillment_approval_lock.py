from alembic import op

revision = "0093_fulfillment_approval_lock"
down_revision = "0092_model_verification_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION operations.lock_fulfillment_approval(p_case_number text)
        RETURNS text
        LANGUAGE sql
        SECURITY DEFINER
        SET search_path = pg_catalog
        AS $function$
            SELECT a.approval_id::text
            FROM operations.inventory_exception AS c
            JOIN operations.approval_application AS a
              ON a.environment_id = c.environment_id
             AND a.organization_id = c.organization_id
             AND a.case_id = c.case_id
            WHERE c.environment_id = NULLIF(current_setting('senly.environment_id', true), '')
              AND c.organization_id = NULLIF(current_setting('senly.organization_id', true), '')
              AND c.case_number = p_case_number
            ORDER BY a.submitted_at DESC, a.approval_id DESC
            LIMIT 1
            FOR UPDATE OF c, a
        $function$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION operations.lock_fulfillment_approval(text) FROM PUBLIC")
    op.execute(
        """
        DO $block$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'senly_fr06_fulfillment')
            THEN
                GRANT EXECUTE ON FUNCTION operations.lock_fulfillment_approval(text)
                TO senly_fr06_fulfillment;
            END IF;
        END
        $block$
        """
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION operations.lock_fulfillment_approval(text)")
