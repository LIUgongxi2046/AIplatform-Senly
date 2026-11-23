from alembic import op

revision = "0088_access_grant_initiator"
down_revision = "0087_model_verify_authority"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("access_record_payload", "access_grant_record", schema="tooling")
    op.create_check_constraint(
        "access_record_payload",
        "access_grant_record",
        "(jsonb_typeof(payload)='object' AND payload->>'environment_id'=environment_id "
        "AND payload->>'organization_id'=organization_id "
        "AND payload->>'grant_id'=grant_id::text "
        "AND payload->>'version'=version::text AND payload->>'status'=status "
        "AND payload->>'enforcement_state'=enforcement_state "
        "AND payload->>'verification_state'=verification_state "
        "AND payload->'effective'=to_jsonb(effective) "
        "AND payload#>>'{definition,resource_kind}'=resource_kind "
        "AND payload#>>'{definition,resource_id}'=resource_id::text "
        "AND payload#>>'{definition,resource_revision}'=resource_revision::text "
        "AND payload#>>'{definition,consumer,kind}'=consumer_kind "
        "AND payload#>>'{definition,consumer,consumer_id}'=consumer_id::text "
        "AND payload->>'created_by'=created_by::text "
        "AND payload->>'requested_by'=(payload->>'requested_by')::uuid::text "
        "AND (payload->>'created_at')::timestamptz=created_at "
        "AND (payload->>'updated_at')::timestamptz=updated_at) IS TRUE",
        schema="tooling",
    )
    op.execute("""
        CREATE OR REPLACE FUNCTION tooling.guard_access_grant_record() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF TG_OP='INSERT' THEN
            IF NEW.version<>1 OR NEW.status<>'Draft' OR NEW.effective
                OR NEW.enforcement_state<>'DISABLED' OR NEW.verification_state<>'NOT_RUN' THEN
              RAISE EXCEPTION '访问授权初始状态无效' USING ERRCODE='23514';
            END IF;
            RETURN NEW;
          END IF;
          IF TG_OP='DELETE' THEN
            RAISE EXCEPTION '访问授权记录不能删除' USING ERRCODE='23514';
          END IF;
          IF OLD.status IN ('Rejected','Revoked','Expired','Superseded') THEN
            RAISE EXCEPTION '终态访问授权不能修改' USING ERRCODE='23514';
          END IF;
          IF (NEW.environment_id,NEW.organization_id,NEW.grant_id,NEW.resource_kind,
              NEW.resource_id,NEW.api_resource_id,NEW.tool_resource_id,NEW.resource_revision,
              NEW.consumer_kind,NEW.consumer_id,NEW.created_by,NEW.created_at,
              NEW.payload->'definition',NEW.payload->'request_ref',NEW.payload->'requested_by')
             IS DISTINCT FROM
             (OLD.environment_id,OLD.organization_id,OLD.grant_id,OLD.resource_kind,
              OLD.resource_id,OLD.api_resource_id,OLD.tool_resource_id,OLD.resource_revision,
              OLD.consumer_kind,OLD.consumer_id,OLD.created_by,OLD.created_at,
              OLD.payload->'definition',OLD.payload->'request_ref',OLD.payload->'requested_by')
             OR NEW.version<>OLD.version+1 OR NEW.updated_at<OLD.updated_at THEN
            RAISE EXCEPTION '访问授权原始依据或版本无效' USING ERRCODE='23514';
          END IF;
          IF NEW.status<>OLD.status AND NOT (
            (OLD.status='Draft' AND NEW.status IN ('Pending','Revoked')) OR
            (OLD.status='Pending' AND NEW.status IN ('Approved','Rejected','Revoked','Expired')) OR
            (OLD.status='Approved' AND NEW.status IN ('Revoked','Expired','Superseded'))
          ) THEN
            RAISE EXCEPTION '访问授权状态变更无效' USING ERRCODE='23514';
          END IF;
          RETURN NEW;
        END;
        $$
    """)


def downgrade() -> None:
    raise RuntimeError("访问授权原发起人记录不能自动降级")
