import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0014_model_verification"
down_revision = "0013_model_registry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("command", sa.Column("request_document", JSONB()), schema="model_gateway")
    op.add_column(
        "verification", sa.Column("required_checks", ARRAY(sa.Text())), schema="model_gateway"
    )
    op.execute(
        sa.text(
            "CREATE FUNCTION model_gateway.protect_verification() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN IF (NEW.environment_id,NEW.organization_id,NEW.verification_id,"
            "NEW.model_id,"
            "NEW.revision,NEW.run_id,NEW.required_checks,NEW.document->>'profile_ref') "
            "IS DISTINCT FROM (OLD.environment_id,OLD.organization_id,OLD.verification_id,"
            "OLD.model_id,OLD.revision,OLD.run_id,OLD.required_checks,"
            "OLD.document->>'profile_ref') THEN "
            "RAISE EXCEPTION 'Immutable model verification identity'; END IF; "
            "IF OLD.document->>'status' NOT IN ('Pending','Unknown') OR "
            "NEW.document->>'status' NOT IN ('Passed','Failed','Unknown') THEN "
            "RAISE EXCEPTION 'Invalid model verification transition'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER verification_identity BEFORE UPDATE ON model_gateway.verification "
            "FOR EACH ROW EXECUTE FUNCTION model_gateway.protect_verification()"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER retain_verification BEFORE DELETE ON model_gateway.verification "
            "FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DROP TRIGGER retain_verification ON model_gateway.verification"))
    op.execute(sa.text("DROP TRIGGER verification_identity ON model_gateway.verification"))
    op.execute(sa.text("DROP FUNCTION model_gateway.protect_verification()"))
    op.drop_column("verification", "required_checks", schema="model_gateway")
    op.drop_column("command", "request_document", schema="model_gateway")
