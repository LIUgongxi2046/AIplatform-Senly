import json
from uuid import UUID, uuid5

from sqlalchemy import Engine, text

from .business_domains import demo_exam_result
from .common import det_uuid, set_rls, set_run_rls
from .platform_domains import DEMO_API_OPERATIONS, register_demo_budget_adjustment


def owned_desktop_sessions(
    engine: Engine, env: UUID, org: UUID, subject: str, principal: UUID,
) -> list[UUID]:
    generated_ids = [str(det_uuid(org, "demo-desk-sess", idx)) for idx in range(10)]
    with engine.begin() as connection:
        set_rls(connection, env, org)
        sessions = connection.scalars(text("""
            SELECT desktop_session_id FROM desktop.desktop_session
            WHERE environment_id=:env AND organization_id=:org AND principal_id=:principal
              AND (desktop_session_id=ANY(:ids) OR (device_id=:device AND os_session_id=:os))
        """), {
            "env": str(env), "org": str(org), "principal": str(principal), "ids": generated_ids,
            "device": str(uuid5(env, f"preview-device:{subject}")), "os": f"SIMULATED-OS-{subject}",
        })
        return [UUID(session) for session in sessions]


def upgrade_records(
    engines: dict[str, Engine],
    env: UUID,
    org: UUID,
    reviewer: UUID,
) -> list[UUID]:
    common = {"env": str(env), "org": str(org)}
    scope = "environment_id=:env AND organization_id=:org"
    updates = {
        "desktop": [
            (
                "desktop.desktop_session",
                "desktop_session_id",
                "demo-desk-sess",
                "target_application_ref=:application",
                "target_application_ref='ERP 门店工作台'",
            )
        ],
        "adoption": [
            (
                "adoption.support_item",
                "support_item_id",
                "demo-sup-item",
                """category=CASE category WHEN '口述规则澄清' THEN 'RULE'
                      WHEN '源接口延迟核对' THEN 'INTERFACE' ELSE 'PERMISSION' END,
                      state=CASE state WHEN 'InProgress' THEN 'Assigned' ELSE state END,
                      contact_ref=requester_id""",
                """contact_ref='ops-support@senly.local' AND category IN
                        ('口述规则澄清','源接口延迟核对','权限配置协助')""",
            )
        ],
        "support": [
            (
                "support.reply",
                "reply_id",
                "demo-reply",
                "facts=facts->'items'",
                "jsonb_typeof(facts->'items')='array'",
            )
        ],
        "membership": [
            (
                "membership.outreach_request",
                "request_id",
                "demo-outreach",
                """recipient_receipts=(SELECT jsonb_agg(CASE WHEN item ? 'member_name'
                         THEN item ELSE item || jsonb_build_object('member_name',
                           '模拟会员'||lpad(substring(item->>'member_id' from 5)::int::text,2,'0'))
                         END ORDER BY pos) FROM jsonb_array_elements(recipient_receipts)
                         WITH ORDINALITY AS a(item,pos))""",
                """crm_application_number LIKE 'CRM-APP-%' AND EXISTS (SELECT 1
                            FROM jsonb_array_elements(recipient_receipts) item
                            WHERE NOT item ? 'member_name')""",
            )
        ],
        "data": [
            (
                "data.data_table",
                "table_id",
                None,
                """field_definitions=(SELECT jsonb_agg((f-'nullable') ||
                     jsonb_build_object('required',NOT (f->>'nullable')::boolean,'description',
                     CASE f->>'name' WHEN 'record_id' THEN '记录编号' ELSE '门店编号' END)
                     ORDER BY i)
                     FROM jsonb_array_elements(field_definitions) WITH ORDINALITY AS a(f,i))""",
                """field_definitions='[{"name":"record_id","type":"string","nullable": false},
                      {"name":"store_id","type":"string","nullable": false}]'::jsonb""",
            )
        ],
    }
    for domain, statements in updates.items():
        with engines[domain].begin() as conn:
            set_rls(conn, env, org)
            for table, key, namespace, changes, condition in statements:
                ids = [
                    str(det_uuid(org, namespace, idx))
                    if namespace
                    else f"DB-DEMO-TBL-{idx + 1:02d}"
                    for idx in range(12)
                ]
                conn.execute(
                    text(
                        f"UPDATE {table} SET {changes} WHERE {scope} AND {key}=ANY(:ids)"
                        f" AND {condition}"
                    ),
                    {
                        **common,
                        "ids": ids,
                        "application": str(det_uuid(org, "demo-desk-erp-application")),
                    },
                )
    with engines["context"].begin() as conn:
        set_rls(conn, env, org)
        for idx in range(12):
            conn.execute(
                text(f"""UPDATE context.context_grant SET targets=:targets WHERE {scope}
                AND context_grant_id=:id AND targets='["ERP 门店补货"]'::jsonb"""),
                {
                    **common,
                    "id": str(det_uuid(org, "demo-ctx-grant", idx)),
                    "targets": json.dumps([str(det_uuid(org, "demo-ctx-target", idx % 10))]),
                },
            )
    with engines["adoption"].begin() as conn:
        set_rls(conn, env, org)
        for idx in range(10):
            conn.execute(
                text(f"""UPDATE adoption.expansion_review SET scene_id=:scene WHERE {scope}
                AND expansion_review_id=:id AND scene_id=:code"""),
                {
                    **common,
                    "id": str(det_uuid(org, "demo-exp-rev", idx)),
                    "code": f"SCENE-DEMO-{idx + 10:02d}",
                    "scene": str(det_uuid(org, "demo-opp-scene", idx)),
                },
            )
    with engines["training"].begin() as conn:
        set_rls(conn, env, org)
        rows = conn.execute(
            text("""SELECT a.attempt_id,a.enrollment_id,a.passed,c.question_bank
            FROM training.attempt a
            JOIN training.course c USING(environment_id,organization_id,course_id)
            WHERE a.environment_id=:env AND a.organization_id=:org
              AND a.idempotency_key LIKE 'demo-attempt-ikey-%'
              AND a.score_basis->0 ? 'index'"""),
            common,
        ).mappings()
        for row in rows:
            if row["attempt_id"] != str(det_uuid(org, "demo-attempt", row["enrollment_id"])):
                continue
            answers, basis, score = demo_exam_result(row["question_bank"], row["passed"] == "true")
            conn.execute(
                text(
                    "UPDATE training.attempt SET answers=:answers, score_basis=:basis,"
                    f" score=:score WHERE {scope} AND attempt_id=:id"
                ),
                {
                    **common,
                    "id": row["attempt_id"],
                    "answers": json.dumps(answers),
                    "basis": json.dumps(basis),
                    "score": score,
                },
            )
    with engines["model_gateway"].begin() as conn:
        set_rls(conn, env, org)
        for idx in range(10):
            register_demo_budget_adjustment(conn, env, org, idx, reviewer)
    with engines["tooling"].begin() as conn:
        set_rls(conn, env, org)
        for idx, (path, operation, label) in enumerate(DEMO_API_OPERATIONS):
            conn.execute(
                text(f"""UPDATE tooling.api_registry SET path=:path, operation_id=:operation,
                name=:label, direction='Platform', system_name='Senly', api_environment='测试环境'
                WHERE {scope} AND api_id=:id AND operation_id=:old"""),
                {
                    **common,
                    "path": "/api/v1/" + path,
                    "operation": operation,
                    "label": label,
                    "id": f"API-DEMO-{idx + 1:04d}",
                    "old": f"demoSourceOp{idx + 1:02d}",
                },
            )
            conn.execute(
                text(f"""UPDATE tooling.access_grant SET grant_id=:new,status='Granted',
                grant_environment='测试环境' WHERE {scope}
                AND grant_id=:old AND status='Approved'"""),
                {
                    **common,
                    "old": f"GRANT-DEMO-{idx + 1:04d}",
                    "new": str(det_uuid(org, "demo-api-grant", idx)),
                },
            )
    steps = []
    with engines["runtime"].begin() as conn:
        for idx in range(14):
            run = det_uuid(org, "demo-runtime-run", idx)
            set_run_rls(conn, env, org, run)
            params = {
                **common,
                "run": run,
                "step": det_uuid(org, "demo-runtime-step", idx),
                "old": det_uuid(org, "demo-runtime-res", idx),
                "new": det_uuid(org, "demo-step-output", idx),
            }
            saved = (
                conn.execute(
                    text("""SELECT status,result_ref FROM runtime.step
                    WHERE environment_id=:env AND organization_id=:org
                      AND run_id=:run AND step_id=:step"""),
                    params,
                )
                .mappings()
                .one_or_none()
            )
            if saved is None:
                continue
            steps.append(params["step"])
            if saved["result_ref"] != params["old"]:
                continue
            if saved["status"] == "Succeeded":
                conn.execute(
                    text(f"""INSERT INTO runtime.result(
                      environment_id,organization_id,run_id,result_ref,resource_type,
                      object_id,version,schema_id,schema_version,content,created_at)
                    SELECT environment_id,organization_id,run_id,:new,'step_output',object_id,
                      version,schema_id,schema_version,content || jsonb_build_object(
                        'status','Succeeded','finished_at',created_at), created_at
                    FROM runtime.result WHERE {scope} AND run_id=:run AND object_id=:step
                      AND result_ref=:old AND resource_type='step'"""),
                    params,
                )
            conn.execute(
                text(f"""UPDATE runtime.step SET result_ref=CASE WHEN status='Succeeded' THEN
                CAST(:new AS uuid) ELSE NULL END,version=version+1 WHERE {scope}
                AND run_id=:run AND step_id=:step AND result_ref=:old AND EXISTS (
                  SELECT 1 FROM runtime.result WHERE {scope} AND run_id=:run
                    AND object_id=:step AND result_ref=:old AND resource_type='step')"""),
                params,
            )
    return steps


def legacy_skill_profiles(engine: Engine, env: UUID, org: UUID):
    profiles = []
    with engine.begin() as conn:
        set_rls(conn, env, org)
        for idx in range(0, 14, 2):
            profile = det_uuid(org, "demo-skill-ctx", idx)
            params = {
                "env": env,
                "org": org,
                "skill": det_uuid(org, "demo-asset-id", idx),
                "profile": profile,
                "revision": det_uuid(org, "demo-profile-revision", idx),
                "metadata": det_uuid(org, "demo-profile-metadata", idx),
            }
            required = conn.scalar(
                text("""SELECT 1 FROM assets.revision s JOIN assets.content c
                ON (s.environment_id,s.organization_id,s.content_ref)=
                   (c.environment_id,c.organization_id,c.content_id)
                WHERE s.environment_id=:env AND s.organization_id=:org AND s.asset_id=:skill
                  AND c.content->>'context_profile_ref'=CAST(:profile AS text) LIMIT 1"""),
                params,
            )
            if not required:
                continue
            conn.execute(
                text("""INSERT INTO assets.revision(
                  environment_id,organization_id,asset_revision_id,asset_id,revision,kind,
                  schema_version,content_ref,checksum,status,review_state,version,
                  created_at,created_by,updated_at)
                SELECT environment_id,organization_id,:revision,:profile,1,kind,schema_version,
                  content_ref,checksum,'Draft','Draft',1,now(),created_by,now() FROM assets.revision
                WHERE environment_id=:env AND organization_id=:org AND kind='CONTEXT_PROFILE'
                  AND status='Published' ORDER BY created_at,asset_id LIMIT 1
                ON CONFLICT DO NOTHING"""),
                params,
            )
            conn.execute(
                text("""INSERT INTO assets.decision(environment_id,organization_id,decision_id,
                    asset_revision_id,operation,actor_id,expected_version,reason,evidence_refs,
                    dependency_versions,details,created_at)
                SELECT environment_id,organization_id,:metadata,:revision,'asset_revision.review',
                    created_by,1,'资产登记元数据','[]','[]',
                    jsonb_build_object('record','ASSET_METADATA','name',
                    '门店业务资料范围','owner_id',created_by,'files','[]'::jsonb,'template',NULL,
                    'result',NULL,'import_ref',NULL),now() FROM assets.revision
                WHERE environment_id=:env AND organization_id=:org AND asset_revision_id=:revision
                ON CONFLICT DO NOTHING"""),
                params,
            )
            row = (
                conn.execute(
                    text("""SELECT asset_revision_id,status,version FROM assets.revision
                WHERE environment_id=:env AND organization_id=:org
                  AND asset_revision_id=:revision"""),
                    params,
                )
                .mappings()
                .one()
            )
            profiles.append(
                (
                    profile,
                    {
                        **row,
                        "asset_revision_id": str(row["asset_revision_id"]),
                        "version": str(row["version"]),
                    },
                )
            )
    return profiles
