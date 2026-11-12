import sqlalchemy as sa
from alembic import op

revision = "0012_model_call_identity"
down_revision = "0011_metering"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "CREATE FUNCTION metering.protect_call_identity() RETURNS trigger LANGUAGE plpgsql "
            "AS $$ BEGIN IF (NEW.environment_id,NEW.organization_id,NEW.call_id,NEW.run_id,"
            "NEW.step_id,NEW.invocation_key,NEW.request_hash,NEW.original_call_id,NEW.initiator_id,"
            "NEW.executor_id,NEW.model_id,NEW.model_revision,NEW.model_version,NEW.pricing_version,"
            "NEW.trace_id,NEW.span_id,NEW.configuration,NEW.native_unit,"
            "NEW.currency,NEW.created_at) "
            "IS DISTINCT FROM (OLD.environment_id,OLD.organization_id,OLD.call_id,OLD.run_id,"
            "OLD.step_id,OLD.invocation_key,OLD.request_hash,OLD.original_call_id,OLD.initiator_id,"
            "OLD.executor_id,OLD.model_id,OLD.model_revision,OLD.model_version,OLD.pricing_version,"
            "OLD.trace_id,OLD.span_id,OLD.configuration,OLD.native_unit,"
            "OLD.currency,OLD.created_at) "
            "THEN RAISE EXCEPTION 'Immutable original model call identity'; END IF; "
            "IF OLD.provider_request_id IS NOT NULL AND NEW.provider_request_id IS DISTINCT "
            "FROM OLD.provider_request_id THEN RAISE EXCEPTION 'Immutable provider request'; "
            "END IF; IF NEW.version<>OLD.version+1 THEN "
            "RAISE EXCEPTION 'Model call version must advance once'; END IF; "
            "IF NEW.usage_version NOT IN (OLD.usage_version,OLD.usage_version+1) THEN "
            "RAISE EXCEPTION 'Invalid usage evidence version'; END IF; "
            "IF NOT (NEW.send_state=OLD.send_state OR "
            "(OLD.send_state='Prepared' AND NEW.send_state IN ('Sending','NotSent')) OR "
            "(OLD.send_state='Sending' AND NEW.send_state IN ('Sent','NotSent','SendUnknown')) OR "
            "(OLD.send_state='SendUnknown' AND NEW.send_state IN ('Sent','NotSent'))) THEN "
            "RAISE EXCEPTION 'Invalid model sending transition'; END IF; RETURN NEW; END $$"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER model_call_identity BEFORE UPDATE ON metering.model_call "
            "FOR EACH ROW EXECUTE FUNCTION metering.protect_call_identity()"
        )
    )
    op.execute(
        sa.text(
            "CREATE TRIGGER retain_model_call BEFORE DELETE ON metering.model_call "
            "FOR EACH ROW EXECUTE FUNCTION metering.reject_mutation()"
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DROP TRIGGER retain_model_call ON metering.model_call"))
    op.execute(sa.text("DROP TRIGGER model_call_identity ON metering.model_call"))
    op.execute(sa.text("DROP FUNCTION metering.protect_call_identity()"))
