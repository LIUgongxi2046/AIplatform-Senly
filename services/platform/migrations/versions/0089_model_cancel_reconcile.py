from alembic import op

revision = "0089_model_cancel_reconcile"
down_revision = "0088_access_grant_initiator"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE OR REPLACE FUNCTION model_gateway.protect_verification() RETURNS trigger
        LANGUAGE plpgsql SET search_path=pg_catalog AS $$
        BEGIN
          IF (NEW.environment_id,NEW.organization_id,NEW.verification_id,NEW.model_id,
              NEW.revision,NEW.run_id,NEW.required_checks,NEW.document->>'profile_ref')
             IS DISTINCT FROM
             (OLD.environment_id,OLD.organization_id,OLD.verification_id,OLD.model_id,
              OLD.revision,OLD.run_id,OLD.required_checks,OLD.document->>'profile_ref') THEN
            RAISE EXCEPTION 'Immutable model verification identity';
          END IF;
          IF OLD.document->>'status' NOT IN ('Pending','Unknown') OR
             (NEW.document->>'status' NOT IN ('Passed','Failed','Unknown') AND NOT (
               OLD.document->>'status'='Pending' AND NEW.document->>'status'='NOT_RUN' AND
               current_user=pg_get_userbyid((SELECT proowner FROM pg_proc WHERE oid=
                 'model_gateway.reconcile_cancelled_verification(uuid,uuid,uuid,uuid,uuid)'::regprocedure))
             )) THEN
            RAISE EXCEPTION 'Invalid model verification transition';
          END IF;
          RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE FUNCTION model_gateway.reconcile_cancelled_verification(
          p_environment uuid, p_organization uuid, p_run uuid, p_verification uuid, p_executor uuid
        ) RETURNS TABLE(result_document jsonb, model_document jsonb)
        LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
        DECLARE
          original_run runtime.run%ROWTYPE;
          binding model_gateway.verification_authority%ROWTYPE;
          original_model model_gateway.model_resource%ROWTYPE;
          verification model_gateway.verification%ROWTYPE;
          item record;
          sent jsonb := '[]'::jsonb;
          checks jsonb;
          outcome text;
          result jsonb;
          next_model jsonb;
          sequence_number bigint;
          changed_at timestamptz := clock_timestamp();
        BEGIN
          IF p_environment IS DISTINCT FROM
               NULLIF(current_setting('senly.environment_id',true),'')::uuid
             OR p_organization IS DISTINCT FROM
               NULLIF(current_setting('senly.organization_id',true),'')::uuid
          THEN RAISE EXCEPTION '取消收敛范围无效' USING ERRCODE='42501'; END IF;
          PERFORM 1 FROM identity.principal p WHERE p.environment_id=p_environment
              AND p.principal_id=p_executor AND p.kind='SERVICE' AND p.enabled AND p.status='Active'
              AND p.service_ownership->>'organization_id'=p_organization::text
              AND (p.service_ownership->>'valid_from')::timestamptz<=changed_at
              AND changed_at<(p.service_ownership->>'valid_until')::timestamptz
              FOR SHARE;
          IF NOT FOUND THEN
            RAISE EXCEPTION '取消收敛服务身份无效' USING ERRCODE='42501';
          END IF;
          SELECT * INTO STRICT original_run FROM runtime.run r
            WHERE r.environment_id=p_environment AND r.organization_id=p_organization
              AND r.run_id=p_run FOR UPDATE;
          IF original_run.status<>'Cancelled' THEN
            RAISE EXCEPTION '只有原Run取消后才能收敛' USING ERRCODE='23514';
          END IF;
          SELECT * INTO STRICT binding FROM model_gateway.verification_authority a
            WHERE a.environment_id=p_environment AND a.organization_id=p_organization
              AND a.verification_id=p_verification AND a.run_id=p_run;
          IF binding.principal_id<>original_run.initiator_id THEN
            RAISE EXCEPTION '原Run发起人与身份依据不一致' USING ERRCODE='23514';
          END IF;
          SELECT * INTO STRICT original_model FROM model_gateway.model_resource m
            WHERE m.environment_id=p_environment AND m.organization_id=p_organization
              AND m.model_id=binding.model_id FOR UPDATE;
          SELECT * INTO STRICT verification FROM model_gateway.verification v
            WHERE v.environment_id=p_environment AND v.organization_id=p_organization
              AND v.verification_id=p_verification AND v.run_id=p_run
              AND v.model_id=binding.model_id AND v.revision=binding.revision FOR UPDATE;
          IF verification.document->>'status'<>'Pending' THEN
            RETURN QUERY SELECT verification.document, NULL::jsonb;
            RETURN;
          END IF;
          FOR item IN SELECT c.call_id,c.send_state FROM metering.model_call c
              WHERE c.environment_id=p_environment AND c.organization_id=p_organization
                AND c.run_id=p_run AND c.step_id=binding.step_id ORDER BY c.call_id FOR SHARE
          LOOP
            IF item.send_state IN ('Sending','Sent','SendUnknown') THEN
              sent := sent || jsonb_build_array(item.call_id::text);
            END IF;
          END LOOP;
          outcome := CASE WHEN jsonb_array_length(sent)>0 THEN 'Unknown' ELSE 'NOT_RUN' END;
          SELECT COALESCE(jsonb_agg(
            CASE WHEN outcome='NOT_RUN' AND value->>'status'='Pending'
              THEN jsonb_set(value,'{status}',to_jsonb('NOT_RUN'::text)) ELSE value END
            ORDER BY position), '[]'::jsonb) INTO checks
            FROM jsonb_array_elements(verification.document->'checks')
              WITH ORDINALITY AS c(value,position);
          result := verification.document || jsonb_build_object(
            'status',outcome,'call_ids',sent,'checks',checks,'error',jsonb_build_object(
              'code','MODEL_VERIFICATION_CANCELLED','request_id',gen_random_uuid()::text,
              'message','原模型验证运行已取消',
              'recovery_action',CASE WHEN outcome='Unknown'
                THEN 'RECONCILE_ORIGINAL' ELSE 'READ_CURRENT' END,
              'retryable',false,'related_refs',jsonb_build_array('run:'||p_run::text)
            )
          );
          UPDATE model_gateway.verification SET document=result
            WHERE environment_id=p_environment AND organization_id=p_organization
              AND verification_id=p_verification;
          next_model := NULL;
          IF original_model.document->>'verification_ref'=p_verification::text
             AND original_model.revision=binding.revision
             AND original_model.document->>'verification_revision'=binding.revision::text THEN
            next_model := original_model.document || jsonb_build_object(
              'version',(original_model.version+1)::text,'updated_at',changed_at,
              'verification_state',outcome
            );
            UPDATE model_gateway.model_resource
              SET version=original_model.version+1,document=next_model
              WHERE environment_id=p_environment AND organization_id=p_organization
                AND model_id=binding.model_id;
            INSERT INTO model_gateway.directory_sequence(environment_id,organization_id,sequence)
              VALUES(p_environment,p_organization,1)
              ON CONFLICT(environment_id,organization_id) DO UPDATE
              SET sequence=model_gateway.directory_sequence.sequence+1
              RETURNING sequence INTO sequence_number;
            INSERT INTO model_gateway.directory_commit(
              environment_id,organization_id,sequence,committed_at
            )
              VALUES(p_environment,p_organization,sequence_number,changed_at);
            INSERT INTO model_gateway.directory_version(
              environment_id,organization_id,model_id,version,sequence,document,source
            ) VALUES(p_environment,p_organization,binding.model_id,original_model.version+1,
              sequence_number,next_model,'Recorded');
          END IF;
          RETURN QUERY SELECT result,next_model;
        END;
        $$
    """)
    op.execute(
        "REVOKE ALL ON FUNCTION "
        "model_gateway.reconcile_cancelled_verification(uuid,uuid,uuid,uuid,uuid) FROM PUBLIC"
    )


def downgrade() -> None:
    raise RuntimeError("模型取消核查事实不能自动降级")
