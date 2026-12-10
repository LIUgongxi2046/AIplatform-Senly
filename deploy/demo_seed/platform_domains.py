import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from senly.assets.definitions import starter_files
from senly.assets.records import AssetMetadata
from senly.metering.models import HistoricalAttribution
from sqlalchemy import Connection, text

from .common import DemoSeedContext, count_rows, det_uuid, set_rls, set_run_rls

DEMO_API_OPERATIONS = (
    ("inventory/exceptions", "listInventoryExceptions", "库存异常"),
    ("inventory/exceptions/summary", "summarizeInventoryExceptions", "库存异常概览"),
    ("opportunities/scenes", "listScenes", "业务场景"),
    ("training/courses", "listTrainingCourses", "培训课程"),
    ("support/tickets", "listSupportTickets", "客服工单"),
    ("pharmacy/tasks", "listPharmacyTasks", "药事任务"),
    ("suppliers/profiles", "listSupplierProfiles", "供应商档案"),
    ("suppliers/materials", "listSupplierMaterials", "供应商材料"),
    ("membership/campaigns", "listMembershipCampaigns", "会员活动"),
    ("recall/notices", "listRecallNotices", "召回通知"),
    ("followup/tasks", "listFollowupTasks", "随访任务"),
    ("replenishment/plans", "listReplenishmentPlans", "补货计划"),
)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def register_demo_budget_adjustment(
    conn: Connection, env: UUID, org: UUID, idx: int, reviewer: UUID,
) -> None:
    scope = det_uuid(org, "demo-budget-scope", idx)
    adjustment = det_uuid(org, "demo-budget-adjustment", idx)
    params = {
        "env": env, "org": org, "scope": scope, "adjustment": adjustment, "reviewer": reviewer,
    }
    conn.execute(text("""
        INSERT INTO metering.budget_adjustment (
            environment_id,organization_id,adjustment_id,scope_id,expected_scope_version,
            requested_limit_amount,currency,valid_from,valid_until,reason,evidence_refs,
            state,created_by,created_at,updated_at,reviewed_by,reviewed_at,approval_ref,
            review_reason,review_evidence_refs
        ) SELECT environment_id,organization_id,:adjustment,scope_id,version,limit_amount,
            currency,valid_from,valid_until,'SIMULATED 部门预算登记',
            jsonb_build_array(approval_ref),
            'Approved',created_by,created_at,updated_at,:reviewer,updated_at,approval_ref,
            'SIMULATED 部门预算复核',jsonb_build_array(approval_ref)
          FROM metering.budget_scope WHERE environment_id=:env AND organization_id=:org
            AND scope_id=:scope AND latest_adjustment_ref IS NULL
    """), params)
    conn.execute(text("""
        UPDATE metering.budget_scope SET latest_adjustment_ref=:adjustment,
            approved_by=:reviewer, approved_at=updated_at, version=version+1
        WHERE environment_id=:env AND organization_id=:org AND scope_id=:scope
          AND latest_adjustment_ref IS NULL
    """), params)


def _seed_assets(ctx: DemoSeedContext, now: datetime) -> dict[str, list[UUID]]:
    engine = ctx.engines["assets"]
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    skill_rev_ids: list[UUID] = []
    dataset_rev_ids: list[UUID] = []
    all_content_ids: list[UUID] = []
    all_rev_ids: list[UUID] = []

    with engine.begin() as conn:
        set_rls(conn, env, org)
        existing_skills = (
            conn.execute(
                text(
                    "SELECT asset_revision_id FROM assets.revision "
                    "WHERE environment_id = :env AND organization_id = :org "
                    "AND kind = 'SKILL' AND status = 'Published'"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        skill_rev_ids.extend(existing_skills)

        existing_datasets = (
            conn.execute(
                text(
                    "SELECT asset_revision_id FROM assets.revision "
                    "WHERE environment_id = :env AND organization_id = :org "
                    "AND kind = 'EVALUATION_DATASET' AND status = 'Published'"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        dataset_rev_ids.extend(existing_datasets)

        existing_cnt = count_rows(conn, "assets", "revision", env, org, uuid_cols=True)
        needed = max(0, 14 - existing_cnt)
        for idx in range(needed):
            kind = "SKILL" if idx % 2 == 0 else "SEPARATION_POLICY"
            cid = det_uuid(org, "demo-asset-content", idx)
            aid = det_uuid(org, "demo-asset-id", idx)
            rid = det_uuid(org, "demo-asset-rev", idx)
            if kind == "SKILL":
                name = f"医药零售演示技能 #{idx + 1:02d}"
                profile_id = conn.execute(text(
                    "SELECT asset_id FROM assets.revision WHERE environment_id=:env "
                    "AND organization_id=:org AND kind='CONTEXT_PROFILE' AND status='Published' "
                    "ORDER BY created_at, asset_id LIMIT 1"
                ), {"env": env, "org": org}).scalar_one()
                files = starter_files(aid, name, ctx.purpose, "1")
                content_obj: dict[str, Any] = {
                    "purpose": ctx.purpose,
                    "allowed_roles": [str(det_uuid(org, "SIMULATED-agent-skill-role"))],
                    "budget_scope_id": str(ctx.budget_scope_id),
                    "instruction_ref": str(det_uuid(org, "demo-skill-instr", idx)),
                    "input_schema_ref": str(det_uuid(org, "demo-skill-in", idx)),
                    "output_schema_ref": str(det_uuid(org, "demo-skill-out", idx)),
                    "precondition_ref": str(det_uuid(org, "demo-skill-pre", idx)),
                    "workflow_ref": str(det_uuid(org, "demo-skill-wf", idx)),
                    "human_decision_ref": str(det_uuid(org, "demo-skill-hd", idx)),
                    "completion_rule": str(det_uuid(org, "demo-skill-comp", idx)),
                    "exception_rule_ref": str(det_uuid(org, "demo-skill-exc", idx)),
                    "output_template_ref": str(det_uuid(org, "demo-skill-tpl", idx)),
                    "context_profile_ref": str(profile_id),
                    "required_permissions": ["context_profile.read"],
                    "tool_versions": [],
                    "model_versions": [],
                    "knowledge_manifest": None,
                    "supporting_files": [str(file.resource_id) for file in files],
                    "business_evidence_refs": [],
                    "sample_refs": [],
                }
                schema_ref = "urn:senly:lld:assets:1.0.0#/$defs/SkillDefinition"
            else:
                content_obj = {
                    "kind": "SEPARATION_POLICY",
                    "name": f"SIMULATED 业务职责分离策略 #{idx + 1:02d}",
                    "owner_id": str(actor),
                    "scope_ref": str(org),
                    "source_policy_ref": str(det_uuid(org, "demo-sep-pol", idx)),
                    "rules": [],
                }
                schema_ref = "urn:senly:lld:identity:1.0.0#/$defs/SeparationPolicyDefinition"

            csum = _sha256_text(json.dumps(content_obj, sort_keys=True))
            conn.execute(
                text(
                    """
                    INSERT INTO assets.content (
                        environment_id, organization_id, content_id, kind, schema_version,
                        schema_ref, content, checksum, created_at, created_by
                    ) VALUES (
                        :env, :org, :cid, :kind, '1.0.0', :sref, :content, :csum, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "cid": cid,
                    "kind": kind,
                    "sref": schema_ref,
                    "content": json.dumps(content_obj, ensure_ascii=False),
                    "csum": csum,
                    "now": now,
                    "actor": actor,
                },
            )
            vid = det_uuid(org, "demo-asset-val", idx)
            review_did = det_uuid(org, "demo-asset-review", idx)
            pub_did = det_uuid(org, "demo-asset-pub", idx)
            conn.execute(
                text(
                    """
                    INSERT INTO assets.revision (
                        environment_id, organization_id, asset_revision_id, asset_id,
                        revision, project_id, kind, schema_version, content_ref, checksum,
                        status, review_state, review_ref, evaluation_ref, manifest_ref,
                        version, created_at, created_by, updated_at
                    ) VALUES (
                        :env, :org, :rid, :aid, 1, NULL, :kind, '1.0.0', :cid, :csum,
                        'Draft', 'Draft', NULL, NULL, NULL, 1, :now, :actor, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rid": rid,
                    "aid": aid,
                    "kind": kind,
                    "cid": cid,
                    "csum": csum,
                    "now": now,
                    "actor": actor,
                },
            )
            if kind == "SKILL":
                metadata = AssetMetadata(name=name, owner_id=actor, import_ref=None,
                                         files=files, template=None, result=None)
                conn.execute(text("""
                    INSERT INTO assets.decision (
                        environment_id, organization_id, decision_id, asset_revision_id,
                        operation, actor_id, expected_version, reason, evidence_refs,
                        dependency_versions, details, created_at
                    ) VALUES (:env, :org, :id, :rid, 'asset_revision.review', :actor, 1,
                        '资产登记元数据', '[]', '[]', :details, :now) ON CONFLICT DO NOTHING
                """), {
                    "env": env, "org": org, "id": det_uuid(org, "demo-asset-metadata", idx),
                    "rid": rid, "actor": actor, "details": metadata.model_dump_json(), "now": now,
                })
            conn.execute(
                text(
                    """
                    INSERT INTO assets.validation (
                        environment_id, organization_id, validation_id, asset_revision_id,
                        checksum, checks, dependency_versions, passed, created_at, created_by
                    ) VALUES (
                        :env, :org, :vid, :rid, :csum,
                        CAST(:checks AS jsonb),
                        CAST(:deps AS jsonb), true, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "vid": vid,
                    "rid": rid,
                    "csum": csum,
                    "checks": json.dumps([{"name": "demo_schema_check", "passed": True}]),
                    "deps": "[]",
                    "now": now,
                    "actor": actor,
                },
            )
            conn.execute(
                text(
                    """
                    UPDATE assets.revision
                    SET status = 'ReviewPending',
                        review_state = 'PendingReview',
                        evaluation_ref = :vid,
                        version = 2,
                        updated_at = :now
                    WHERE environment_id = :env
                      AND organization_id = :org
                      AND asset_revision_id = :rid
                      AND version = 1
                    """
                ),
                {"env": env, "org": org, "rid": rid, "vid": vid, "now": now},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO assets.decision (
                        environment_id, organization_id, decision_id, asset_revision_id,
                        operation, actor_id, expected_version, reason, evidence_refs,
                        evaluation_ref, dependency_versions, details, created_at
                    ) VALUES (
                        :env, :org, :did, :rid, 'asset_revision.review', :actor, 2,
                        'SIMULATED 演示数据自动审核通过', CAST(:ev AS jsonb), :vid,
                        CAST(:deps AS jsonb), CAST(:details AS jsonb), :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "did": review_did,
                    "rid": rid,
                    "actor": actor,
                    "ev": "[]",
                    "vid": vid,
                    "deps": "[]",
                    "details": json.dumps({"decision": "APPROVE"}),
                    "now": now,
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO assets.decision (
                        environment_id, organization_id, decision_id, asset_revision_id,
                        operation, actor_id, expected_version, reason, evidence_refs,
                        evaluation_ref, dependency_versions, details, created_at
                    ) VALUES (
                        :env, :org, :did, :rid, 'asset_revision.publish', :actor, 2,
                        'SIMULATED 演示数据发布', CAST(:ev AS jsonb), :vid,
                        CAST(:deps AS jsonb), CAST(:details AS jsonb), :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "did": pub_did,
                    "rid": rid,
                    "actor": actor,
                    "ev": "[]",
                    "vid": vid,
                    "deps": "[]",
                    "details": json.dumps({"manifest": "demo"}),
                    "now": now,
                },
            )
            conn.execute(
                text(
                    """
                    UPDATE assets.revision
                    SET status = 'Published',
                        review_state = 'Approved',
                        review_ref = :review_did,
                        evaluation_ref = :vid,
                        manifest_ref = :pub_did,
                        version = 3,
                        updated_at = :now
                    WHERE environment_id = :env
                      AND organization_id = :org
                      AND asset_revision_id = :rid
                      AND version = 2
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rid": rid,
                    "review_did": review_did,
                    "vid": vid,
                    "pub_did": pub_did,
                    "now": now,
                },
            )
            all_content_ids.append(cid)
            all_rev_ids.append(rid)
            all_rev_ids.append(aid)
            if kind == "SKILL":
                skill_rev_ids.append(rid)

    perms: list[tuple[UUID, str]] = []
    for cid in all_content_ids:
        perms.append((cid, "asset_content.read"))
    for rid in all_rev_ids:
        perms.append((rid, "asset_revision.read"))
        perms.append((rid, "skill.read"))
    if perms:
        for subj in ("senly.governance", "senly.super", "senly.developer", "senly.employee"):
            ctx.grant_resources(subj, perms)
    return {"skill_revs": skill_rev_ids, "dataset_revs": dataset_rev_ids}


def _seed_model_gateway_and_metering(ctx: DemoSeedContext, now: datetime) -> list[UUID]:
    mg_engine = ctx.engines["model_gateway"]
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    model_ids: list[UUID] = []

    model_specs = [
        ("SIMULATED 医药问答通用模型", "LLM", "senly-pharma-qa-v2"),
        ("SIMULATED 临床说明书抽取模型", "LLM", "senly-doc-extract-v1"),
        ("SIMULATED 门店经营分析模型", "LLM", "senly-ops-analyst-v1"),
        ("SIMULATED 知识向量检索模型", "EMBEDDING", "senly-embed-zh-v2"),
        ("SIMULATED 处方审核推理模型", "LLM", "senly-rx-review-v1"),
        ("SIMULATED 语音转写听写模型", "ASR", "senly-asr-store-v1"),
        ("SIMULATED 客服质检分类模型", "LLM", "senly-support-cls-v1"),
        ("SIMULATED 供应链异常研判模型", "LLM", "senly-supply-judge-v1"),
        ("SIMULATED 慢病随访话术模型", "LLM", "senly-followup-v1"),
        ("SIMULATED 多模态单据识别模型", "OCR", "senly-ocr-gsp-v1"),
        ("SIMULATED 质量合规复核模型", "LLM", "senly-qa-audit-v1"),
    ]
    with mg_engine.begin() as conn:
        set_rls(conn, env, org)
        existing = (
            conn.execute(
                text(
                    "SELECT model_id FROM model_gateway.model_resource "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        model_ids.extend(existing)
        seq = int(
            conn.execute(
                text(
                    "SELECT COALESCE(sequence, 0) FROM model_gateway.directory_sequence "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).scalar_one()
        )
        for idx, (mname, cap_name, mver) in enumerate(model_specs):
            if len(model_ids) >= 12:
                break
            mid = det_uuid(org, "demo-model", idx)
            cfg_ref = det_uuid(org, "demo-model-cfg", idx)
            defn = {
                "region": "SIMULATED-local",
                "provider": "senly-simulated",
                "timeout_ms": 5000,
                "native_unit": "request",
                "capabilities": [
                    {
                        "name": cap_name,
                        "limits_ref": str(det_uuid(org, "demo-model-lim", idx)),
                        "input_schema_ref": str(det_uuid(org, "demo-model-in", idx)),
                        "output_schema_ref": str(det_uuid(org, "demo-model-out", idx)),
                    }
                ],
                "endpoint_ref": str(det_uuid(org, "demo-model-ep", idx)),
                "model_version": mver,
                "credential_ref": str(det_uuid(org, "demo-model-cred", idx)),
                "auth_policy_ref": str(det_uuid(org, "demo-model-auth", idx)),
                "data_policy_ref": str(ctx.data_policy_ref),
                "pricing_version": str(ctx.pricing_version),
                "input_limits_ref": str(det_uuid(org, "demo-model-ilim", idx)),
                "usage_schema_ref": str(det_uuid(org, "demo-model-usg", idx)),
                "output_limits_ref": str(det_uuid(org, "demo-model-olim", idx)),
                "usage_mapping_ref": str(det_uuid(org, "demo-model-umap", idx)),
                "retention_policy_id": str(ctx.retention_policy_id),
                "service_objective_ref": str(det_uuid(org, "demo-model-slo", idx)),
            }
            ver_ref = str(det_uuid(org, "demo-model-ver", idx))
            doc = {
                "environment_id": str(env),
                "organization_id": str(org),
                "model_id": str(mid),
                "name": mname,
                "status": "Enabled",
                "version": "1",
                "revision": "1",
                "owner_id": str(actor),
                "exit_plan": None,
                "created_at": now.isoformat(),
                "created_by": str(actor),
                "updated_at": now.isoformat(),
                "verification_ref": ver_ref,
                "verification_state": "Passed",
                "verification_revision": "1",
                "impact_snapshot_ref": None,
                "last_access_request_ref": None,
                "active_configuration": {
                    "revision": "1",
                    "definition": defn,
                    "activated_at": now.isoformat(),
                    "activated_by": str(actor),
                    "policy_version": "1",
                    "verification_ref": ver_ref,
                },
                "definition": defn,
            }
            inserted = conn.execute(
                text(
                    """
                    INSERT INTO model_gateway.model_resource (
                        environment_id, organization_id, model_id, version, revision,
                        status, document
                    ) VALUES (
                        :env, :org, :mid, 1, 1, 'Enabled', :doc
                    ) ON CONFLICT DO NOTHING RETURNING model_id
                    """
                ),
                {"env": env, "org": org, "mid": mid, "doc": json.dumps(doc, ensure_ascii=False)},
            ).scalar_one_or_none()
            if inserted is not None:
                seq += 1
                committed_at = now + timedelta(milliseconds=idx + 1)
                conn.execute(
                    text(
                        """
                        INSERT INTO model_gateway.model_revision (
                            environment_id, organization_id, model_id, revision,
                            configuration_ref, definition, created_by, created_at
                        ) VALUES (
                            :env, :org, :mid, 1, :cfg, :defn, :actor, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "mid": mid,
                        "cfg": cfg_ref,
                        "defn": json.dumps(defn, ensure_ascii=False),
                        "actor": actor,
                        "now": now,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO model_gateway.directory_commit (
                            environment_id, organization_id, sequence, committed_at
                        ) VALUES (:env, :org, :seq, :cat) ON CONFLICT DO NOTHING
                        """
                    ),
                    {"env": env, "org": org, "seq": seq, "cat": committed_at},
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO model_gateway.directory_version (
                            environment_id, organization_id, model_id, version, sequence,
                            document, source, created_at
                        ) VALUES (
                            :env, :org, :mid, 1, :seq, :doc, 'Recorded', :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "mid": mid,
                        "seq": seq,
                        "doc": json.dumps(doc, ensure_ascii=False),
                        "now": now,
                    },
                )
                model_ids.append(mid)

        conn.execute(
            text(
                "UPDATE model_gateway.directory_sequence SET sequence = :seq "
                "WHERE environment_id = :env AND organization_id = :org"
            ),
            {"seq": seq, "env": env, "org": org},
        )

    perms = []
    for mid in model_ids:
        perms.append((mid, "model.read"))
        perms.append((mid, "model.call"))
    for subj in ("senly.governance", "senly.super", "senly.developer", "senly.employee"):
        ctx.grant_resources(subj, perms)

    with mg_engine.begin() as conn:
        set_rls(conn, env, org)
        if count_rows(conn, "metering", "budget_scope", env, org, uuid_cols=True) < 10:
            for idx in range(10):
                bsid = det_uuid(org, "demo-budget-scope", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO metering.budget_scope (
                            environment_id, organization_id, scope_id, parent_scope_id,
                            currency, limit_amount, confirmed_amount, reserved_amount,
                            version, valid_from, valid_until, approval_ref, scope_kind,
                            subject_ref, state, created_by, created_at, updated_at
                        ) VALUES (
                            :env, :org, :sid, NULL, 'CNY', :lim, :conf, 0, 1, :vfrom,
                            :vuntil, :aref, 'DEPARTMENT', :org, 'Active', :actor, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "sid": bsid,
                        "lim": Decimal(5000 + idx * 1000),
                        "conf": Decimal(120 + idx * 15),
                        "vfrom": now - timedelta(days=7),
                        "vuntil": now + timedelta(days=180),
                        "aref": det_uuid(org, "demo-budget-app", idx),
                        "actor": actor,
                        "now": now,
                    },
                )
                register_demo_budget_adjustment(
                    conn, env, org, idx, ctx.preview_principals["senly.super"]
                )
                pv = det_uuid(org, "demo-pricing", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO metering.pricing (
                            environment_id, organization_id, pricing_version, currency,
                            definition, created_at
                        ) VALUES (:env, :org, :pv, 'CNY', :defn, :now) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "pv": pv,
                        "defn": json.dumps(
                            {
                                "currency": "CNY",
                                "rounding": "ROUND_HALF_EVEN",
                                "pricing_version": str(pv),
                                "source_version": "1",
                                "usage_mapping_ref": str(det_uuid(org, "demo-pricing-map", idx)),
                                "source_ref": str(det_uuid(org, "demo-pricing-src", idx)),
                                "rates": [
                                    {
                                        "native_unit": "request",
                                        "unit_amount": "0.02",
                                        "source_field": "request_count",
                                        "unit_quantity": "1",
                                    }
                                ],
                            }
                        ),
                        "now": now,
                    },
                )

    return model_ids


def _seed_catalog(
    ctx: DemoSeedContext,
    now: datetime,
    model_ids: list[UUID],
    skill_revs: list[UUID],
) -> tuple[list[UUID], list[UUID]]:
    engine = ctx.engines["catalog"]
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    project_ids: list[UUID] = []
    app_ids: list[UUID] = []

    catalog_specs = [
        ("门店日常巡检助手", "门店运营", "Workflow"),
        ("处方药安全核对智能体", "药事合规", "CodeAgent"),
        ("近效期商品促销建议", "商品运营", "Workflow"),
        ("供应商GSP材料预审", "采购质量", "Workflow"),
        ("慢病会员季度回访助手", "会员运营", "Chatflow"),
        ("全渠道客服工单速查", "客户服务", "Chatflow"),
        ("冷链超温应急处置流", "质量合规", "Workflow"),
        ("医保对账差异核查助手", "财务稽核", "Workflow"),
        ("质量召回批次追踪应用", "质量合规", "Workflow"),
        ("门店新员工培训练习助手", "人才培训", "Chatflow"),
        ("区域新品铺货成效看板", "经营分析", "Workflow"),
    ]
    model_ref = str(model_ids[0]) if model_ids else str(det_uuid(org, "demo-model", 0))

    with engine.begin() as conn:
        set_rls(conn, env, org)
        existing_projs = (
            conn.execute(
                text(
                    "SELECT project_id FROM catalog.project "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        project_ids.extend(existing_projs)
        existing_apps = (
            conn.execute(
                text(
                    "SELECT application_id FROM catalog.application "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        app_ids.extend(existing_apps)

        for idx, (aname, bdomain, akind) in enumerate(catalog_specs):
            if len(project_ids) >= 12 and len(app_ids) >= 12:
                break
            pid = det_uuid(org, "demo-catalog-proj", idx)
            aid = det_uuid(org, "demo-catalog-app", idx)
            pdef = {
                "purpose": ctx.purpose,
                "scope_ref": str(det_uuid(org, "demo-proj-scope", idx)),
                "description": f"{bdomain}演示项目 #{idx + 1:02d}",
                "onboarding_ref": None,
                "budget_scope_id": str(ctx.budget_scope_id),
                "development_team": "SIMULATED 开发团队",
                "processing_region": "SIMULATED-ENV01",
                "business_domain_ref": None,
                "business_domain_label": bdomain,
                "service_objective_ref": str(det_uuid(org, "demo-proj-obj", idx)),
            }
            conn.execute(
                text(
                    """
                    INSERT INTO catalog.project (
                        environment_id, organization_id, project_id, version, created_at, created_by
                    ) VALUES (:env, :org, :pid, 1, :now, :actor) ON CONFLICT DO NOTHING
                    """
                ),
                {"env": env, "org": org, "pid": pid, "now": now, "actor": actor},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO catalog.project_revision (
                        environment_id, organization_id, project_id, revision, name,
                        owner_id, definition, recorded_at, recorded_by
                    ) VALUES (
                        :env, :org, :pid, 1, :name, :actor, :defn, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "pid": pid,
                    "name": f"SIMULATED {bdomain}项目 #{idx + 1:02d}",
                    "actor": actor,
                    "defn": json.dumps(pdef, ensure_ascii=False),
                    "now": now,
                },
            )
            adef = {
                "kind": akind,
                "purpose": ctx.purpose,
                "budget_scope_id": str(ctx.budget_scope_id),
                "input_schema_ref": str(det_uuid(org, "demo-app-in", idx)),
                "output_schema_ref": str(det_uuid(org, "demo-app-out", idx)),
                "processing_region": "SIMULATED-ENV01",
                "channel_config_refs": [],
                "dependency_versions": [{"resource_id": model_ref, "version": "1"}],
                "required_permissions": ["model.read"],
                "sdk_compatibility_ref": str(det_uuid(org, "demo-app-sdk", idx)),
                "service_objective_ref": str(det_uuid(org, "demo-app-obj", idx)),
                "configuration_revision_id": str(det_uuid(org, "demo-app-cfg", idx)),
            }
            conn.execute(
                text(
                    """
                    INSERT INTO catalog.application (
                        environment_id, organization_id, application_id, version,
                        created_at, created_by, project_id
                    ) VALUES (:env, :org, :aid, 1, :now, :actor, :pid) ON CONFLICT DO NOTHING
                    """
                ),
                {"env": env, "org": org, "aid": aid, "now": now, "actor": actor, "pid": pid},
            )
            conn.execute(
                text(
                    """
                    INSERT INTO catalog.application_revision (
                        environment_id, organization_id, application_id, revision, name,
                        owner_id, definition, recorded_at, recorded_by
                    ) VALUES (
                        :env, :org, :aid, 1, :name, :actor, :defn, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "aid": aid,
                    "name": aname,
                    "actor": actor,
                    "defn": json.dumps(adef, ensure_ascii=False),
                    "now": now,
                },
            )
            if pid not in project_ids:
                project_ids.append(pid)
            if aid not in app_ids:
                app_ids.append(aid)

    perms: list[tuple[UUID, str]] = []
    for pid in project_ids:
        perms.append((pid, "project.read"))
    for aid in app_ids:
        perms.extend(
            [
                (aid, "application.read"),
                (aid, "application.run"),
                (aid, "run.create"),
                (aid, "run.read"),
                (aid, "result.read"),
                (aid, "wait.decide"),
            ]
        )
    for subj in ("senly.governance", "senly.super", "senly.developer", "senly.employee"):
        ctx.grant_resources(subj, perms)
    return project_ids, app_ids


def _seed_runtime_and_quality(
    ctx: DemoSeedContext,
    now: datetime,
    app_ids: list[UUID],
    model_ids: list[UUID],
) -> tuple[list[tuple[UUID, UUID]], list[UUID]]:
    engine = ctx.engines["runtime"]
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    run_steps: list[tuple[UUID, UUID]] = []
    eval_ids: list[UUID] = []

    with engine.begin() as conn:
        set_rls(conn, env, org)
        existing_runs = conn.execute(
            text(
                "SELECT r.run_id, s.step_id "
                "FROM runtime.run r "
                "JOIN runtime.step s USING (environment_id, organization_id, run_id) "
                "WHERE r.environment_id = :env AND r.organization_id = :org "
                "ORDER BY r.created_at"
            ),
            {"env": env, "org": org},
        ).all()
        for r_id, s_id in existing_runs:
            run_steps.append((r_id, s_id))

        sample_manifest = conn.execute(
            text(
                "SELECT manifest_id FROM catalog.release_manifest "
                "WHERE environment_id = :env AND organization_id = :org LIMIT 1"
            ),
            {"env": env, "org": org},
        ).scalar_one_or_none() or det_uuid(org, "demo-manifest-fallback")

        existing_run_cnt = count_rows(conn, "runtime", "run", env, org, uuid_cols=True)
        for idx in range(max(0, 14 - existing_run_cnt)):
            rid = det_uuid(org, "demo-runtime-run", idx)
            sid = det_uuid(org, "demo-runtime-step", idx)
            res_ref = det_uuid(org, "demo-runtime-res", idx)
            cursor_id = det_uuid(org, "demo-runtime-cursor", idx)
            target_app = app_ids[idx % len(app_ids)]
            status = ["Succeeded", "WaitingHuman", "Succeeded", "Failed", "Cancelled"][idx % 5]
            fin = now if status in ("Succeeded", "Failed", "Cancelled") else None
            set_run_rls(conn, env, org, rid)
            conn.execute(
                text(
                    """
                    INSERT INTO runtime.run (
                        environment_id, organization_id, run_id, initiator_id, executor_id,
                        application_id, manifest_id, client_key, request_hash, status, version,
                        deadline_at, created_at, finished_at, session_id, parent_run_id,
                        resumed_from_run_id, purpose, input, business_state, admission,
                        metering_state, audit_state
                    ) VALUES (
                        :env, :org, :rid, :actor, :actor, :aid, :mid, :ckey, :rhash, :status,
                        1, :deadline, :now, :fin, NULL, NULL, NULL, :purpose, :inp, :bstate,
                        :adm, 'Reconciled', 'Complete'
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rid": rid,
                    "actor": actor,
                    "aid": target_app,
                    "mid": sample_manifest,
                    "ckey": f"demo-run-ckey-{idx:04d}",
                    "rhash": _sha256_text(f"demo-run-{idx}"),
                    "status": status,
                    "deadline": now + timedelta(days=7),
                    "now": now,
                    "fin": fin,
                    "purpose": ctx.purpose,
                    "inp": json.dumps(
                        {
                            "text": f"演示运行任务 #{idx + 1:02d}：门店运营核查",
                            "variables": {},
                            "resource_ids": [],
                            "source_event_id": None,
                        },
                        ensure_ascii=False,
                    ),
                    "bstate": json.dumps(
                        {
                            "state": None,
                            "version": None,
                            "authority": "NOT_APPLICABLE",
                            "object_id": None,
                            "evidence_refs": [],
                            "not_applicable_reason": "SIMULATED演示任务",
                        },
                        ensure_ascii=False,
                    ),
                    "adm": json.dumps(
                        {
                            "nodes": [
                                {
                                    "queue": "runtime-compute",
                                    "node_key": "compute",
                                    "dependencies": [],
                                }
                            ],
                            "project_id": None,
                            "input_schema_ref": "urn:senly:simulation:runtime-input:1.0.0",
                            "completion_rule_ref": (
                                "urn:senly:fulfillment:completion:verified-receipt:1.0"
                            ),
                        }
                    ),
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO runtime.stream_head (
                        environment_id, organization_id, run_id, sequence, cursor, expires_at
                    ) VALUES (:env, :org, :rid, 1, :cursor, :exp) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rid": rid,
                    "cursor": cursor_id,
                    "exp": now + timedelta(days=30),
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO runtime.step (
                        environment_id, organization_id, run_id, step_id, node_key,
                        activation_no, status, result_ref, version
                    ) VALUES (
                        :env, :org, :rid, :sid, 'compute', 0, :sstatus, :rref, 1
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rid": rid,
                    "sid": sid,
                    "sstatus": "Succeeded" if status == "Succeeded" else "Ready",
                    "rref": res_ref if status == "Succeeded" else None,
                },
            )
            run_steps.append((rid, sid))
            if status != "Succeeded":
                continue
            conn.execute(
                text(
                    """
                    INSERT INTO runtime.result (
                        environment_id, organization_id, run_id, result_ref, resource_type,
                        object_id, version, schema_id, schema_version, content, created_at
                    ) VALUES (
                        :env, :org, :rid, :rref, 'step_output', :sid, 1,
                        'urn:senly:lld:runtime:1.0.0#/$defs/StepResult', '1.0.0', :content, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "rid": rid,
                    "rref": res_ref,
                    "sid": sid,
                    "content": json.dumps(
                        {
                            "error": None,
                            "run_id": str(rid),
                            "status": "Succeeded",
                            "step_id": str(sid),
                            "version": "1",
                            "blockers": [],
                            "node_key": "compute",
                            "result_ref": None,
                            "started_at": None,
                            "finished_at": now.isoformat(),
                            "activation_no": 0,
                            "environment_id": str(env),
                            "schema_version": "1.0.0",
                            "organization_id": str(org),
                        }
                    ),
                    "now": now,
                },
            )

        set_rls(conn, env, org)
        if count_rows(conn, "runtime", "wait", env, org, uuid_cols=True) < 12:
            for idx in range(11):
                rid, sid = run_steps[idx % len(run_steps)]
                wid = det_uuid(org, "demo-runtime-wait", idx)
                wstatus = ["Pending", "Resolved", "Rejected", "Expired"][idx % 4]
                wdoc = {
                    "kind": "HUMAN",
                    "run_id": str(rid),
                    "step_id": str(sid),
                    "wait_id": str(wid),
                    "version": "1",
                    "status": wstatus,
                    "schema_version": "1.0.0",
                    "environment_id": str(env),
                    "organization_id": str(org),
                    "object_id": str(det_uuid(org, "demo-wait-obj", idx)),
                    "object_version": "1",
                    "source_ref": f"demo_approval/item-{idx + 1}",
                    "parameter_hash": _sha256_text(f"wait-param-{idx}"),
                    "expires_at": (now + timedelta(days=30)).isoformat(),
                    "responsible_role": "门店运营主管",
                    "responsible_principal_id": str(actor),
                    "wake_condition_ref": "demo-human-review",
                    "decision_ref": None,
                    "resolution_ref": None,
                    "answer_schema": None,
                    "evidence_refs": [],
                    "question": {
                        "question_type": "CONFIRM_ACTION",
                        "prompt_text": f"请核对门店运营调拨建议 #{idx + 1:02d} 是否批准执行",
                        "object_ref": str(det_uuid(org, "demo-wait-obj", idx)),
                        "parameter_hash": _sha256_text(f"wait-param-{idx}"),
                        "expires_at": (now + timedelta(days=30)).isoformat(),
                    },
                }
                conn.execute(
                    text(
                        """
                        INSERT INTO runtime.wait (
                            environment_id, organization_id, run_id, step_id, wait_id,
                            version, kind, status, document, resolved_at
                        ) VALUES (
                            :env, :org, :rid, :sid, :wid, 1, 'HUMAN', :wstatus, :doc, :res_at
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": rid,
                        "sid": sid,
                        "wid": wid,
                        "wstatus": wstatus,
                        "doc": json.dumps(wdoc, ensure_ascii=False),
                        "res_at": now if wstatus != "Pending" else None,
                    },
                )

        if count_rows(conn, "runtime", "cron_schedule", env, org, uuid_cols=True) < 12:
            for idx in range(12):
                tid = det_uuid(org, "demo-cron-sched", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO runtime.cron_schedule (
                            environment_id, organization_id, trigger_id, trigger_revision,
                            application_id, manifest_id, node_key, publication_digest,
                            cron, timezone, next_run_at, recorded_at
                        ) VALUES (
                            :env, :org, :tid, '1', :aid, :mid, 'trigger-cron-start', :pdig,
                            :cron, 'Asia/Shanghai', :nrun, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "tid": tid,
                        "aid": app_ids[idx % len(app_ids)],
                        "mid": sample_manifest,
                        "pdig": _sha256_text(f"cron-{idx}"),
                        "cron": f"{(idx * 5) % 60} 8 * * *",
                        "nrun": now + timedelta(days=1),
                        "now": now,
                    },
                )

        set_rls(conn, env, org)
        existing_evals = (
            conn.execute(
                text(
                    "SELECT evaluation_id FROM quality.evaluation "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        eval_ids.extend(existing_evals)

    mg_engine = ctx.engines["model_gateway"]
    with mg_engine.begin() as conn:
        set_rls(conn, env, org)
        active_budget_scope = (
            conn.execute(
                text(
                    "SELECT scope_id FROM metering.budget_scope "
                    "WHERE environment_id = :env AND organization_id = :org "
                    "ORDER BY created_at LIMIT 1"
                ),
                {"env": env, "org": org},
            ).scalar_one_or_none()
            or ctx.budget_scope_id
        )
        active_pricing_version = (
            conn.execute(
                text(
                    "SELECT pricing_version FROM metering.pricing "
                    "WHERE environment_id = :env AND organization_id = :org "
                    "ORDER BY created_at LIMIT 1"
                ),
                {"env": env, "org": org},
            ).scalar_one_or_none()
            or ctx.pricing_version
        )
        if count_rows(conn, "metering", "run_account", env, org, uuid_cols=True) < 12:
            model = conn.execute(text("""
                SELECT model_id, configuration_ref, definition FROM model_gateway.model_revision
                WHERE environment_id=:env AND organization_id=:org AND revision=1
                  AND lower(definition->>'provider') IN (
                      'senly-simulated', 'simulated-model-directory'
                  )
                ORDER BY model_id LIMIT 1
            """), {"env": env, "org": org}).mappings().one()
            mid = model["model_id"]
            definition = model["definition"]
            configuration = {
                "configuration_ref": str(model["configuration_ref"]),
                "credential_version": str(det_uuid(org, "demo-credential-version", 0)),
                **{key: definition[key]
                   for key in ("provider", "endpoint_ref", "region", "credential_ref")},
            }
            for idx, (rid, sid) in enumerate(run_steps[:12]):
                set_run_rls(conn, env, org, rid)
                conn.execute(
                    text(
                        """
                        INSERT INTO metering.run_account (
                            environment_id, organization_id, run_id, root_run_id,
                            budget_scope_id, organization_snapshot_ref, attribution, created_at
                        ) VALUES (
                            :env, :org, :rid, :rid, :bsid, :org, :attr, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": rid,
                        "bsid": active_budget_scope,
                        "attr": HistoricalAttribution(
                            organization_snapshot_ref=org, initiator_id=actor,
                            principal_kind="EMPLOYEE",
                            membership_id=None, position_id=None, department_id=None,
                            responsible_employee_id=None, cost_center_id=None,
                            source_ref=det_uuid(org, "attr", idx), source_version="1",
                            captured_at=now,
                        ).model_dump_json(),
                        "now": now,
                    },
                )
                call_id = det_uuid(org, "demo-model-call", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO metering.model_call (
                            environment_id, organization_id, call_id, run_id, step_id,
                            invocation_key, request_hash, original_call_id, initiator_id,
                            executor_id, model_id, model_revision, model_version,
                            pricing_version, trace_id, span_id, configuration,
                            provider_request_id, send_state, usage_state, input_units,
                            output_units, native_unit, actual_amount, currency,
                            raw_usage_ref, usage_version, version, created_at, sending_at
                        ) VALUES (
                            :env, :org, :cid, :rid, :sid, :ikey, :rhash, NULL, :actor,
                            :actor, :mid, 1, :model_version, :pv, :tid, :spid,
                            :configuration, :prid, 'Sent', 'Known', 420, 180, 'token',
                            0.01, 'CNY', :ruref, 1, 1, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "cid": call_id,
                        "rid": rid,
                        "sid": sid,
                        "ikey": f"demo-mcall-{idx}",
                        "rhash": _sha256_text(f"mcall-{idx}"),
                        "actor": actor,
                        "mid": mid,
                        "pv": active_pricing_version,
                        "configuration": json.dumps(configuration),
                        "model_version": definition["model_version"],
                        "tid": det_uuid(org, "demo-trace", idx),
                        "spid": det_uuid(org, "demo-span", idx),
                        "prid": f"SIM-REQ-{idx + 1:04d}",
                        "ruref": det_uuid(org, "demo-raw-usage", idx),
                        "now": now,
                    },
                )
                conn.execute(text("""
                    INSERT INTO metering.reservation (environment_id, organization_id, call_id,
                        scope_id, amount, status, version)
                    VALUES (:env, :org, :call, :scope, 0.01, 'Settled', 1) ON CONFLICT DO NOTHING
                """), {"env": env, "org": org, "call": call_id, "scope": active_budget_scope})
                conn.execute(
                    text(
                        """
                        INSERT INTO metering.usage_record (
                            environment_id, organization_id, record_id, call_id, source_key,
                            correction_version, request_hash, kind, evidence_ref, actor_id,
                            reason, document, created_at
                        ) VALUES (
                            :env, :org, :rec_id, :cid, :skey, 1, :rhash, 'USAGE',
                            :eref, :actor, 'SIMULATED模拟用量采集', :doc, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rec_id": det_uuid(org, "demo-usage-rec", idx),
                        "cid": call_id,
                        "skey": f"SIMULATED-usage-{idx}",
                        "rhash": _sha256_text(f"usage-{idx}"),
                        "eref": det_uuid(org, "demo-usage-evi", idx),
                        "actor": actor,
                        "doc": json.dumps({"evidence": {"native_usage": [
                            {"category": category, "source_field": field, "quantity": quantity,
                             "native_unit": "token", "state": "Known", "included_in": [],
                             "reason": None, "accounting_role": "INDEPENDENT",
                             "evidence_ref": str(det_uuid(org, "demo-usage-evi", idx))}
                            for category, field, quantity in (
                                ("INPUT", "prompt_tokens", "420"),
                                ("OUTPUT", "completion_tokens", "180"),
                            )
                        ]}}),
                        "now": now,
                    },
                )

    run_perms: list[tuple[UUID, str]] = []
    for rid, _ in run_steps:
        run_perms.extend(
            [(rid, "run.read"), (rid, "result.read"), (rid, "audit.read"), (rid, "wait.decide")]
        )
    for eid in eval_ids:
        run_perms.extend(
            [
                (eid, "evaluation.read"),
                (eid, "evaluation.read_snapshot"),
                (eid, "evaluation.read_samples"),
            ]
        )
    for subj in ("senly.governance", "senly.super", "senly.developer", "senly.employee"):
        ctx.grant_resources(subj, run_perms)
    generated_runs = {det_uuid(org, "demo-runtime-run", idx) for idx in range(14)}
    ctx.grant_resources(
        "senly.developer", [(sid, "result.read") for rid, sid in run_steps if rid in generated_runs]
    )

    return run_steps, eval_ids


def _seed_conversation_and_knowledge(ctx: DemoSeedContext, now: datetime) -> None:
    conv_engine = ctx.engines["conversation"]
    know_engine = ctx.engines["knowledge"]
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    principals = list(ctx.preview_principals.values()) or [actor]

    topics = [
        (
            "门店近效期药品促销审批规则",
            "请说明近效期90天内药品打折需要哪几级审批？",
            "根据《门店近效期管理规范》，需门店店长初审并经运营主管复核后生效。",
        ),
        (
            "冷链药品收货温控核验标准",
            "冷藏药品到店时温度计显示 9℃ 应如何处理？",
            "超出 2-8℃ 标准区间时应立即拒收或置入待验隔离区，并上报质量部。",
        ),
        (
            "处方药线上复诊续方流程",
            "患者无近期电子处方时能否直接配发处方药？",
            "不可以，必须经执业药师审核有效处方或引导互联网医院复诊开方。",
        ),
        (
            "会员慢病随访退订规则",
            "会员在企微回复退订后系统如何阻断外呼？",
            "退订事件同步至会员授权表后，外呼筛选规则自动排除该会员。",
        ),
        (
            "供应商GSP资质到期预警",
            "供应商资质过期前多少天触发预警？",
            "系统在资质有效期前 30 天自动生成待复核任务并推送采购质量岗位。",
        ),
        (
            "质量召回封存清点要求",
            "收到质量召回通知后门店需在几小时内完成封存？",
            "需在 24 小时内完成同批次下架封存、清点数量并上传处置回执。",
        ),
        (
            "补货计划包装规格取整逻辑",
            "为什么补货建议数量与销量缺口略有差异？",
            "确定性补货计算会按商品整箱包装规格向上取整并校验最小起订量。",
        ),
        (
            "医保结算异常核对口径",
            "医保刷卡扣款成功但 POS 未出单如何对账？",
            "需核对医保对账流水与 POS 唯一请求键，不得重复发起扣款。",
        ),
        (
            "阴凉区温湿度巡检频次",
            "门店阴凉区每日需记录几次温湿度？",
            "每日上、下午营业高峰前各记录一次，并留存连续监测台账。",
        ),
        (
            "新店开业 GSP 资料准备清单",
            "新开门店验收前需要备齐哪些证照？",
            "需备齐药品经营许可证、营业执照、执业药师注册证及温控校准报告。",
        ),
        (
            "会员积分兑换合规说明",
            "处方药消费是否参与门店积分活动？",
            "处方药不参与赠送或促购积分活动，仅限非药品及合规健康商品。",
        ),
        (
            "客服退款核实资金原路退回",
            "会员申请退货退款后多久到账？",
            "审核通过并确认商品入库后，原路退回一般 1-3 个工作日到账。",
        ),
    ]
    with conv_engine.begin() as conn:
        set_rls(conn, env, org)
        if count_rows(conn, "conversation", "thread", env, org, uuid_cols=True) < 13:
            for idx, (title, q, a) in enumerate(topics):
                pid = principals[idx % len(principals)]
                tid = det_uuid(org, "demo-conv-thread", idx)
                ret_id = det_uuid(org, "demo-conv-ret", idx)
                m1 = det_uuid(org, "demo-conv-m1", idx)
                m2 = det_uuid(org, "demo-conv-m2", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO conversation.thread (
                            environment_id, organization_id, thread_id, principal_id,
                            title, capability, application_version, status, message_count,
                            current_retrieval_id, created_at, updated_at, version
                        ) VALUES (
                            :env, :org, :tid, :pid, :title, '企业知识检索', 'v1', 'Active',
                            2, NULL, :now, :now, 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {"env": env, "org": org, "tid": tid, "pid": pid, "title": title, "now": now},
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO conversation.retrieval (
                            environment_id, organization_id, retrieval_id, thread_id,
                            principal_id, question, status, answer, evidence_sufficient,
                            top_k, document_id, requested_version, profile_version,
                            citations, results, steps, created_at, completed_at, version
                        ) VALUES (
                            :env, :org, :rid, :tid, :pid, :q, 'Completed', :a, true,
                            5, NULL, NULL, 'v1', '[]'::jsonb, '[]'::jsonb, '[]'::jsonb,
                            :now, :now, 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": ret_id,
                        "tid": tid,
                        "pid": pid,
                        "q": q,
                        "a": a,
                        "now": now,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO conversation.message (
                            environment_id, organization_id, thread_id, message_id,
                            ordinal, role, text_content, status, retrieval_id, citations,
                            verified, created_at, version
                        ) VALUES (
                            :env, :org, :tid, :mid, 1, 'User', :q, 'Completed', :rid,
                            '[]'::jsonb, true, :now, 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "tid": tid,
                        "mid": m1,
                        "q": q,
                        "rid": ret_id,
                        "now": now,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO conversation.message (
                            environment_id, organization_id, thread_id, message_id,
                            ordinal, role, text_content, status, retrieval_id, citations,
                            verified, created_at, version
                        ) VALUES (
                            :env, :org, :tid, :mid, 2, 'Assistant', :a, 'Completed', :rid,
                            '[]'::jsonb, true, :now, 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "tid": tid,
                        "mid": m2,
                        "a": a,
                        "rid": ret_id,
                        "now": now,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO conversation.feedback (
                            environment_id, organization_id, feedback_id, retrieval_id,
                            message_id, principal_id, decision, status, reason,
                            created_at, closed_at, closed_by, close_reason, version
                        ) VALUES (
                            :env, :org, :fid, :rid, :mid, :pid, 'Adopted', 'Open',
                            '引用制度章节准确清晰', :now, NULL, NULL, NULL, 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "fid": det_uuid(org, "demo-conv-fb", idx),
                        "rid": ret_id,
                        "mid": m2,
                        "pid": pid,
                        "now": now,
                    },
                )

    with know_engine.begin() as conn:
        set_rls(conn, env, org)
        if count_rows(conn, "knowledge", "document", env, org, uuid_cols=True) < 14:
            doc_titles = [
                ("门店GSP收货验收与养护规范", "质量合规", "GSP质量手册"),
                ("冷链药品全程温控管理制度", "质量合规", "冷链专项"),
                ("执业药师审方与处方留存制度", "药事服务", "处方管理"),
                ("门店近效期与滞销商品处理办法", "运营规范", "库存管理"),
                ("质量召回门店下架封存操作SOP", "质量合规", "应急处置"),
                ("慢病会员随访与隐私授权规范", "会员运营", "合规指引"),
                ("门店早晚交接班与营业对账规范", "运营规范", "门店日常"),
                ("医药电商同城急送打包与交接标准", "履约配送", "O2O标准"),
                ("供应商资质档案年度复核规程", "采购质量", "供应商管理"),
                ("医保定点零售药店结算稽核办法", "财务稽核", "医保合规"),
                ("门店突发断电及应急发电机切换指南", "安全保障", "应急预案"),
                ("不良反应监测及报告填报SOP", "药事服务", "药械警戒"),
                ("新入职门店员工个人学习笔记", "个人笔记", "我的草稿"),
            ]
            for idx, (title, cat, folder) in enumerate(doc_titles):
                did = det_uuid(org, "demo-know-doc", idx)
                is_personal = idx == len(doc_titles) - 1
                scope_val = "PERSONAL" if is_personal else "ENTERPRISE"
                scope_ref = principals[0] if is_personal else org
                body_text = (
                    f"# {title}\n\n1. 适用范围：华南大区全部直营医药门店。\n"
                    "2. 核心要求：严格留存单据版本、批次号与复核记录，确保可追溯。"
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO knowledge.document (
                            environment_id, organization_id, doc_id, scope, scope_ref,
                            owner_id, owner_name, title, category, department_id,
                            department_label, classification, folder, tags, status,
                            review_state, parse_state, index_state, current_revision,
                            published_revision, source_name, source_version, source_locator,
                            source_import_id, valid_from, valid_until, search_enabled,
                            download_enabled, allowed_roles, license_text, acl_policy_ref,
                            license_ref, retention_policy_id, source_id, submission_id,
                            published_at, created_by, created_at, updated_at, deleted_at
                        ) VALUES (
                            :env, :org, :did, :scope, :sref, :actor, :oname, :title, :cat,
                            NULL, '华南运营中心', 'internal', :folder, :tags, :status,
                            :rstate, 'Ready', 'Ready', 1, :pub_rev, '企业制度库', 'v2.0',
                            :sloc, NULL, :vfrom, :vuntil, true, true, '全员可见', '企业内部使用',
                            :acl_ref, :lic_ref, :ret_id, :src_id, NULL, :pub_at,
                            :actor, :now, :now, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "did": did,
                        "scope": scope_val,
                        "sref": scope_ref,
                        "actor": actor,
                        "oname": ctx.primary_actor_name,
                        "title": title,
                        "cat": cat,
                        "folder": folder,
                        "tags": json.dumps([cat, "SOP"], ensure_ascii=False),
                        "status": "Draft" if is_personal else "Published",
                        "rstate": "Draft" if is_personal else "Approved",
                        "pub_rev": None if is_personal else 1,
                        "sloc": f"docs/{cat}/{idx + 1:02d}.md",
                        "vfrom": now - timedelta(days=30),
                        "vuntil": now + timedelta(days=365),
                        "acl_ref": det_uuid(org, "demo-know-acl", idx),
                        "lic_ref": det_uuid(org, "demo-know-lic", idx),
                        "ret_id": ctx.retention_policy_id,
                        "src_id": det_uuid(org, "demo-know-src", idx),
                        "pub_at": None if is_personal else now,
                        "now": now,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO knowledge.document_revision (
                            environment_id, organization_id, doc_id, revision, title,
                            category, department_id, department_label, classification,
                            folder, tags, body, source_name, source_version, source_locator,
                            created_by, created_at, reason
                        ) VALUES (
                            :env, :org, :did, 1, :title, :cat, NULL, '华南运营中心',
                            'internal', :folder, :tags, :body, '企业制度库', 'v2.0',
                            :sloc, :actor, :now, 'SIMULATED 演示知识初始化'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "did": did,
                        "title": title,
                        "cat": cat,
                        "folder": folder,
                        "tags": json.dumps([cat, "SOP"], ensure_ascii=False),
                        "body": body_text,
                        "sloc": f"docs/{cat}/{idx + 1:02d}.md",
                        "actor": actor,
                        "now": now,
                    },
                )
                for chunk_ord in range(2):
                    ctext = f"{title} 第 {chunk_ord + 1} 段：{body_text}"
                    conn.execute(
                        text(
                            """
                            INSERT INTO knowledge.chunk (
                                environment_id, organization_id, chunk_id, doc_id,
                                doc_revision, ordinal, section_path, locator, text_content,
                                checksum, parser_version, chunker_version, created_at
                            ) VALUES (
                                :env, :org, :cid, :did, 1, :ord, :spath, :loc, :ctext,
                                :csum, 'parser-v1', 'chunker-v1', :now
                            ) ON CONFLICT DO NOTHING
                            """
                        ),
                        {
                            "env": env,
                            "org": org,
                            "cid": det_uuid(org, "demo-know-chunk", idx, chunk_ord),
                            "did": did,
                            "ord": chunk_ord,
                            "spath": json.dumps(
                                [title, f"第{chunk_ord + 1}节"], ensure_ascii=False
                            ),
                            "loc": json.dumps({"page": chunk_ord + 1, "offset": chunk_ord * 120}),
                            "ctext": ctext,
                            "csum": _sha256_text(ctext),
                            "now": now,
                        },
                    )
                conn.execute(
                    text(
                        """
                        INSERT INTO knowledge.index_manifest (
                            environment_id, organization_id, manifest_id, doc_id,
                            doc_revision, profile_version, state, chunk_count,
                            error_message, created_at, ready_at
                        ) VALUES (
                            :env, :org, :mid, :did, 1, 'v1', 'Ready', 2, NULL, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "mid": det_uuid(org, "demo-know-im", idx),
                        "did": did,
                        "now": now,
                    },
                )
                sub_id = det_uuid(org, "demo-know-sub", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO knowledge.submission (
                            environment_id, organization_id, submission_id, doc_id,
                            doc_revision, snapshot_version, title, category, body, tags,
                            source_name, source_version, source_locator, audience,
                            effective_from, effective_until, purpose, status, submitted_by,
                            submitted_by_name, department_label, submitted_at, reviewer_id,
                            review_decision, review_reason, reviewed_at, published_doc_id,
                            published_revision, created_at
                        ) VALUES (
                            :env, :org, :sid, :did, 1, 1, :title, :cat, :body, :tags,
                            '企业制度库', 'v2.0', :sloc, 'company', :efrom, :euntil,
                            '企业知识合规发布', :sstatus, :actor, :oname, '华南运营中心',
                            :now, :rby, :rdec, :rreason, :rat, :pdoc, :prev, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "sid": sub_id,
                        "did": did,
                        "title": title,
                        "cat": cat,
                        "body": body_text,
                        "tags": json.dumps([cat, "SOP"], ensure_ascii=False),
                        "sloc": f"docs/{cat}/{idx + 1:02d}.md",
                        "efrom": date(2026, 12, 1),
                        "euntil": date(2027, 12, 31),
                        "sstatus": "pending" if is_personal else "approved",
                        "actor": actor,
                        "oname": ctx.primary_actor_name,
                        "rby": None if is_personal else actor,
                        "rdec": None if is_personal else "approve",
                        "rreason": None if is_personal else "版本及来源核对无误",
                        "rat": None if is_personal else now,
                        "pdoc": None if is_personal else did,
                        "prev": None if is_personal else 1,
                        "now": now,
                    },
                )
                if not is_personal:
                    conn.execute(
                        text(
                            """
                            INSERT INTO knowledge.review (
                                environment_id, organization_id, review_id, submission_id,
                                decision, reason, evidence_refs, reviewer_id, reviewed_at
                            ) VALUES (
                                :env, :org, :rid, :sid, 'approve', '核对制度来源与正文完整',
                                '[]'::jsonb, :actor, :now
                            ) ON CONFLICT DO NOTHING
                            """
                        ),
                        {
                            "env": env,
                            "org": org,
                            "rid": det_uuid(org, "demo-know-rev", idx),
                            "sid": sub_id,
                            "actor": actor,
                            "now": now,
                        },
                    )
                imp_id = det_uuid(org, "demo-know-imp", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO knowledge.import_record (
                            environment_id, organization_id, import_id, name, collection,
                            source_type, source_ref, source_version, owner_label,
                            organization_scope, license, region, file_name, media_type,
                            status, content, matrix, created_by, created_at, updated_at
                        ) VALUES (
                            :env, :org, :imp_id, :title, :folder, 'MARKDOWN', :sref,
                            'v2.0', '质量与运营部', '全集团', '内部资料授权', '华南',
                            :fname, 'text/markdown', 'Ready', :body, '{}'::jsonb,
                            :actor, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "imp_id": imp_id,
                        "title": title,
                        "folder": folder,
                        "sref": f"import://docs/{idx + 1:02d}",
                        "fname": f"doc_{idx + 1:02d}.md",
                        "body": body_text,
                        "actor": actor,
                        "now": now,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO knowledge.parse_task (
                            environment_id, organization_id, task_id, import_id, status,
                            progress, parser, result_ref, error_message, started_at,
                            finished_at, created_at
                        ) VALUES (
                            :env, :org, :tid, :imp_id, 'Ready', 100, 'markdown-parser',
                            :rref, NULL, :now, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "tid": det_uuid(org, "demo-know-pt", idx),
                        "imp_id": imp_id,
                        "rref": f"parse/doc_{idx + 1:02d}",
                        "now": now,
                    },
                )


def _seed_tooling_and_integration(
    ctx: DemoSeedContext,
    now: datetime,
    run_steps: list[tuple[UUID, UUID]],
) -> list[str]:
    tool_engine = ctx.engines["tooling"]
    env = str(ctx.environment_id)
    org = str(ctx.organization_id)
    actor = str(ctx.primary_actor_id)
    mcp_service_ids: list[str] = []
    mcp_endpoint = ctx.mcp_endpoints[0] if ctx.mcp_endpoints else "https://localhost:54635/mcp"

    with tool_engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        mcp_service_ids.extend(
            conn.execute(
                text(
                    "SELECT service_id FROM tooling.mcp_service "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        for idx in range(10):
            if len(mcp_service_ids) >= 10:
                break
            sid = str(det_uuid(ctx.organization_id, "demo-mcp-service", idx))
            conn.execute(
                text(
                    """
                    INSERT INTO tooling.mcp_service (
                        environment_id, organization_id, service_id, name,
                        protocol_version, transport, endpoint, command, credential_ref,
                        scope, test_role, supported_versions, status, revision,
                        created_at, created_by, updated_at
                    ) VALUES (
                        :env, :org, :sid, :name, '2026-07-28', 'StreamableHTTP',
                        :ep, NULL, :cred, :scope, '运营主管', '["2026-07-28"]'::jsonb,
                        'Active', 1, :now, :actor, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "sid": sid,
                    "name": f"SIMULATED 业务集成 MCP #{idx + 1:02d}",
                    "ep": mcp_endpoint,
                    "cred": f"SIMULATED-MCP-CRED-{idx + 1:02d}",
                    "scope": "ReadOnly" if idx % 2 == 0 else "ConfirmWrite",
                    "now": now,
                    "actor": actor,
                },
            )
            conn.execute(
                text(
                    """
                    INSERT INTO tooling.mcp_capability (
                        environment_id, organization_id, service_id, kind, name, title,
                        description, schema, read_only, resource_uri, mime_type,
                        arguments, content, discovered_at
                    ) VALUES (
                        :env, :org, :sid, 'Tool', :cname, :ctitle, :cdesc, :schema,
                        true, NULL, NULL, NULL, NULL, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "sid": sid,
                    "cname": f"demo_mcp_cap_{idx + 1:02d}",
                    "ctitle": f"只读核验能力 #{idx + 1:02d}",
                    "cdesc": "SIMULATED MCP 工具能力演示描述",
                    "schema": json.dumps(
                        {"type": "object", "properties": {"id": {"type": "string"}}}
                    ),
                    "now": now,
                },
            )
            mcp_service_ids.append(sid)

        if (
            count_rows(conn, "tooling", "api_registry", ctx.environment_id, ctx.organization_id)
            < 12
        ):
            for idx, (path, operation_id, label) in enumerate(DEMO_API_OPERATIONS):
                aid = f"API-DEMO-{idx + 1:04d}"
                conn.execute(
                    text(
                        """
                        INSERT INTO tooling.api_registry (
                            environment_id, organization_id, api_id, revision,
                            created_at, created_by, updated_at, name, category,
                            direction, project_name, system_name, method, path,
                            operation_id, api_version, stage, owner_name, scope,
                            description, api_environment
                        ) VALUES (
                            :env, :org, :aid, 1, :now, :actor, :now, :name, '业务集成',
                            'Platform', '门店运营项目', 'Senly', 'GET', :path, :op_id,
                            'v1', 'Published', :oname, '当前组织', 'SIMULATED 演示接口登记',
                            '测试环境'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "aid": aid,
                        "now": now,
                        "actor": actor,
                        "name": label,
                        "path": f"/api/v1/{path}",
                        "op_id": operation_id,
                        "oname": ctx.primary_actor_name,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO tooling.api_version (
                            environment_id, organization_id, api_id, api_version,
                            registered_at, actor, change_note, status
                        ) VALUES (
                            :env, :org, :aid, 'v1', :now, :oname, '初始演示版本', 'Active'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "aid": aid,
                        "now": now,
                        "oname": ctx.primary_actor_name,
                    },
                )

        if count_rows(conn, "tooling", "call_record", ctx.environment_id, ctx.organization_id) < 12:
            tids = (
                conn.execute(
                    text(
                        "SELECT tool_id, protocol FROM tooling.tool "
                        "WHERE environment_id = :env AND organization_id = :org LIMIT 14"
                    ),
                    {"env": env, "org": org},
                )
                .all()
            )
            if tids:
                for idx in range(12):
                    tid, protocol = tids[idx % len(tids)]
                    conn.execute(
                        text(
                            """
                            INSERT INTO tooling.call_record (
                                environment_id, organization_id, call_id, tool_id, kind,
                                decision, decision_reason, outcome, http_status,
                                parameter_fingerprint, source_version, request_revision,
                                idempotency_key, request, response, is_error, reused,
                                confirmation_ref, verification_case, actor_id, actor_name,
                                created_at, executed_at, duration_ms
                            ) VALUES (
                                :env, :org, :cid, :tid, :protocol, 'Allow',
                                '符合只读工具准入策略', 'Succeeded', 200, :fp, 'v1', 1,
                                :ikey, '{"sample": true}'::jsonb, '{"ok": true}'::jsonb,
                                false, false, NULL, NULL, :actor, :oname, :now, :now, 42
                            ) ON CONFLICT DO NOTHING
                            """
                        ),
                        {
                            "env": env,
                            "org": org,
                            "cid": str(det_uuid(ctx.organization_id, "demo-tool-call", idx)),
                            "protocol": protocol,
                            "tid": tid,
                            "fp": _sha256_text(f"call-{idx}"),
                            "ikey": f"demo-call-ikey-{idx}",
                            "actor": actor,
                            "oname": ctx.primary_actor_name,
                            "now": now,
                        },
                    )

        if (
            count_rows(conn, "tooling", "prompt_template", ctx.environment_id, ctx.organization_id)
            < 12
        ):
            for idx in range(12):
                conn.execute(
                    text(
                        """
                        INSERT INTO tooling.prompt_template (
                            environment_id, organization_id, name, title, description,
                            arguments, content, updated_at
                        ) VALUES (
                            :env, :org, :name, :title, 'SIMULATED 提示词模板演示',
                            '[{"name": "store_id", "required": true}]'::jsonb,
                            '请仅依据授权数据源返回结果并保留引用版本。', :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "name": f"demo_prompt_{idx + 1:02d}",
                        "title": f"门店运营分析提示模板 #{idx + 1:02d}",
                        "now": now,
                    },
                )

        if (
            count_rows(conn, "tooling", "store_metric", ctx.environment_id, ctx.organization_id)
            < 12
        ):
            for idx in range(12):
                conn.execute(
                    text(
                        """
                        INSERT INTO tooling.store_metric (
                            environment_id, organization_id, store_id, store_name,
                            business_date, sales, orders, source_version, watermark, updated_at
                        ) VALUES (
                            :env, :org, :sid, :sname, :bdate, :sales, :orders,
                            'SIMULATED-ERP-SALES-20261208', :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "sid": f"DEMO-STORE-{idx + 1:02d}",
                        "sname": f"华南医药示范店 #{idx + 1:02d}",
                        "bdate": date(2026, 12, 8),
                        "sales": Decimal(50000 + idx * 3200),
                        "orders": 600 + idx * 45,
                        "now": now,
                    },
                )

        if (
            count_rows(
                conn, "tooling", "inventory_snapshot", ctx.environment_id, ctx.organization_id
            )
            < 12
        ):
            for idx in range(12):
                conn.execute(
                    text(
                        """
                        INSERT INTO tooling.inventory_snapshot (
                            environment_id, organization_id, store_id, store_name,
                            product_id, product_name, unit, batch, available,
                            safety_stock, source_snapshot, request_revision, updated_at
                        ) VALUES (
                            :env, :org, :sid, :sname, :pid, :pname, '盒', :batch,
                            :avail, 60, 'SNAP-DEMO-v1', 1, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "sid": f"DEMO-STORE-{idx + 1:02d}",
                        "sname": f"华南医药示范店 #{idx + 1:02d}",
                        "pid": f"SKU-DEMO-{idx + 1:03d}",
                        "pname": f"演示常备药品 #{idx + 1:02d}",
                        "batch": f"LOT-2612{idx + 1:02d}",
                        "avail": 15 + idx * 3,
                        "now": now,
                    },
                )

        if (
            count_rows(conn, "tooling", "access_grant", ctx.environment_id, ctx.organization_id)
            < 12
        ):
            api_ids = (
                conn.execute(
                    text(
                        "SELECT api_id FROM tooling.api_registry "
                        "WHERE environment_id = :env AND organization_id = :org LIMIT 12"
                    ),
                    {"env": env, "org": org},
                )
                .scalars()
                .all()
            )
            for idx, aid in enumerate(api_ids):
                conn.execute(
                    text(
                        """
                        INSERT INTO tooling.access_grant (
                            environment_id, organization_id, grant_id, api_id,
                            project_name, consumer, grant_environment, scope, rpm,
                            daily_budget, expires_at, status, applicant, reviewer,
                            credential_ref, reason, history, created_at, updated_at
                        ) VALUES (
                            :env, :org, :gid, :aid, '门店运营项目', '智能体平台',
                            '测试环境', '只读查询', 120, 500.00, :exp, 'Granted',
                            :actor, :actor, :cred, '演示数据访问授权', '[]'::jsonb, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "gid": str(det_uuid(ctx.organization_id, "demo-api-grant", idx)),
                        "aid": aid,
                        "exp": date(2027, 12, 31),
                        "actor": ctx.primary_actor_name,
                        "cred": f"CRED-DEMO-{idx + 1:04d}",
                        "now": now,
                    },
                )

    int_engine = ctx.engines["integration"]
    with int_engine.begin() as conn:
        set_rls(conn, ctx.environment_id, ctx.organization_id)
        if (
            count_rows(
                conn,
                "integration",
                "action_intent",
                ctx.environment_id,
                ctx.organization_id,
                uuid_cols=True,
            )
            < 12
        ):
            for idx in range(12):
                rid, sid = run_steps[idx % len(run_steps)]
                aid = det_uuid(ctx.organization_id, "demo-action-intent", idx)
                set_run_rls(conn, ctx.environment_id, ctx.organization_id, rid)
                conn.execute(
                    text(
                        """
                        INSERT INTO integration.action_intent (
                            environment_id, organization_id, action_id, source_system_id,
                            business_key, run_id, step_id, definition_version,
                            parameter_hash, approval_ref, source_request_id, status, version
                        ) VALUES (
                            :env, :org, :aid, :ssid, :bkey, :rid, :sid, :dver, :phash,
                            :aref, :sreq, 'Verified', 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": ctx.environment_id,
                        "org": ctx.organization_id,
                        "aid": aid,
                        "ssid": det_uuid(ctx.organization_id, "demo-src-sys", 1),
                        "bkey": f"BKEY-INT-{idx + 1:04d}",
                        "rid": rid,
                        "sid": sid,
                        "dver": det_uuid(ctx.organization_id, "demo-act-dver", idx),
                        "phash": _sha256_text(f"int-act-{idx}"),
                        "aref": det_uuid(ctx.organization_id, "demo-act-aref", idx),
                        "sreq": f"SRC-REQ-{idx + 1:04d}",
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO integration.action_receipt (
                            environment_id, organization_id, action_id, source_event_id,
                            source_version, payload_ref, source_state, received_at
                        ) VALUES (
                            :env, :org, :aid, :sevt, '1', :pref, 'ACCEPTED', :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": ctx.environment_id,
                        "org": ctx.organization_id,
                        "aid": aid,
                        "sevt": f"INT-EVT-{idx + 1:04d}",
                        "pref": det_uuid(ctx.organization_id, "demo-act-pref", idx),
                        "now": now,
                    },
                )

    return mcp_service_ids


def _seed_semantics_data_cases_identity_desktop_context_personal(
    ctx: DemoSeedContext,
    now: datetime,
) -> None:
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    principals = list(ctx.preview_principals.values()) or [actor]

    sem_engine = ctx.engines["semantics"]
    with sem_engine.begin() as conn:
        set_rls(conn, env, org)
        if count_rows(conn, "semantics", "metric_definition", env, org) < 12:
            extra_metrics = [
                ("inventory_turnover", "库存周转率", "次", "销售成本 / 平均库存"),
                ("expiry_loss_rate", "效期损耗率", "%", "过期报损金额 / 销售成本 * 100"),
                ("member_active_ratio", "活跃会员占比", "%", "近90天消费会员 / 总会员 * 100"),
                ("prescription_compliance", "处方合规率", "%", "审方通过处方 / 总处方 * 100"),
                ("cold_chain_alert_rate", "冷链告警处置率", "%", "按时闭环告警 / 总告警 * 100"),
                ("fulfillment_accuracy", "门店收货准确率", "%", "无差异收货单 / 总收货单 * 100"),
            ]
            for idx, (ident, name, unit, formula) in enumerate(extra_metrics):
                mid = str(det_uuid(org, "demo-sem-metric", idx))
                defn = {
                    "name": name,
                    "identifier": ident,
                    "formula": formula,
                    "dimensions": "组织、门店、日期",
                    "unit": unit,
                    "currency": "CNY",
                    "time_boundary": "自然日 00:00:00 至 23:59:59",
                    "timezone": "Asia/Shanghai",
                    "owner_id": str(actor),
                    "owner_name": ctx.primary_actor_name,
                    "source_ref": "ERP-POS",
                    "source_version": "v1.0",
                    "calculation_scope": "华南全区直营门店",
                    "status": "Published",
                }
                conn.execute(
                    text(
                        """
                        INSERT INTO semantics.metric_definition (
                            environment_id, organization_id, metric_id, version, name,
                            identifier, formula, dimensions, unit, currency,
                            time_boundary, timezone, owner_id, owner_name, source_ref,
                            source_version, calculation_scope, status, definition,
                            created_at, updated_at, created_by
                        ) VALUES (
                            :env, :org, :mid, 1, :name, :ident, :formula,
                            '组织、门店、日期', :unit, 'CNY', '自然日 00:00:00 至 23:59:59',
                            'Asia/Shanghai', :actor, :oname, 'ERP-POS', 'v1.0',
                            '华南全区直营门店', 'Published', :defn, :now, :now, :actor
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "mid": mid,
                        "name": name,
                        "ident": ident,
                        "formula": formula,
                        "unit": unit,
                        "actor": str(actor),
                        "oname": ctx.primary_actor_name,
                        "defn": json.dumps(defn, ensure_ascii=False),
                        "now": now,
                    },
                )
        if count_rows(conn, "semantics", "object_mapping", env, org) < 12:
            for idx in range(11):
                mpid = str(det_uuid(org, "demo-sem-map", idx))
                ident = f"demo_object_map_{idx + 1:02d}"
                name = f"业务对象映射 #{idx + 1:02d}"
                defn = {
                    "name": name,
                    "identifier": ident,
                    "source_id": f"ERP.table_{idx + 1:02d}",
                    "unified_id": f"ontology.object_{idx + 1:02d}",
                    "unit_rule": "统一换算为最小销售包装单位",
                    "constraint_text": "按组织和门店范围读取",
                    "source_ref": "ERP",
                    "source_version": "v1.0",
                    "status": "Published",
                    "owner_id": str(actor),
                    "owner_name": ctx.primary_actor_name,
                }
                conn.execute(
                    text(
                        """
                        INSERT INTO semantics.object_mapping (
                            environment_id, organization_id, mapping_id, version, name,
                            identifier, source_id, unified_id, unit_rule, constraint_text,
                            valid_from, valid_until, source_ref, source_version, status,
                            owner_id, owner_name, definition, created_at, updated_at, created_by
                        ) VALUES (
                            :env, :org, :mpid, 1, :name, :ident, :src, :uni,
                            '统一换算为最小销售包装单位', '按组织和门店范围读取', :now,
                            NULL, 'ERP', 'v1.0', 'Published', :actor, :oname, :defn,
                            :now, :now, :actor
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "mpid": mpid,
                        "name": name,
                        "ident": ident,
                        "src": f"ERP.table_{idx + 1:02d}",
                        "uni": f"ontology.object_{idx + 1:02d}",
                        "actor": str(actor),
                        "oname": ctx.primary_actor_name,
                        "defn": json.dumps(defn, ensure_ascii=False),
                        "now": now,
                    },
                )

    data_engine = ctx.engines["data"]
    with data_engine.begin() as conn:
        set_rls(conn, env, org)
        extra_sources = [
            ("SRC-COLDCHAIN", "冷链温湿度监测", "EVENT", "IoT"),
            ("SRC-INSURANCE", "医保对账流水", "REST_API", "医保结算"),
        ]
        for s_id, s_name, s_kind, s_sys in extra_sources:
            conn.execute(
                text(
                    """
                    INSERT INTO data.source_connection (
                        environment_id, organization_id, source_id, name, kind, system,
                        owner_name, scope, frequency, watermark_field, key_fields,
                        license, api_id, credential_ref, schema_version, last_batch_id,
                        status, read_count, rejected_count, validation_state,
                        validated_at, created_at, updated_at, version, resource_id
                    ) VALUES (
                        :env, :org, :sid, :sname, :skind, :ssys, '赵诚', '华南全部门店',
                        '每15分钟', 'recorded_at', '["store_id", "record_id"]'::jsonb,
                        '内部数据授权', :api_id, :cred, 'v1.0', NULL, 'NORMAL', 1200,
                        0, 'PASSED', :now, :now, :now, 1, :res_id
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": str(env),
                    "org": str(org),
                    "sid": s_id,
                    "sname": s_name,
                    "skind": s_kind,
                    "ssys": s_sys,
                    "api_id": f"connector/{s_id}",
                    "cred": f"CRED-{s_id}",
                    "now": now,
                    "res_id": det_uuid(org, "demo-data-src-res", s_id),
                },
            )
        src_ids = (
            conn.execute(
                text(
                    "SELECT source_id FROM data.source_connection "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": str(env), "org": str(org)},
            )
            .scalars()
            .all()
        )
        if count_rows(conn, "data", "data_table", env, org) < 12:
            for idx in range(12):
                tid = f"DB-DEMO-TBL-{idx + 1:02d}"
                sid = src_ids[idx % len(src_ids)]
                conn.execute(
                    text(
                        """
                        INSERT INTO data.data_table (
                            environment_id, organization_id, table_id, name, owner_name,
                            scope, source_id, version, primary_key, row_policy,
                            field_definitions, record_count, created_at, updated_at
                        ) VALUES (
                            :env, :org, :tid, :tname, '李晓晴', '华南128家门店', :sid,
                            'v1.0', 'record_id', 'record.organization = user.organization',
                            :fdefs, 12, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "tid": tid,
                        "tname": f"演示业务数据表 #{idx + 1:02d}",
                        "sid": sid,
                        "fdefs": json.dumps(
                            [
                                {"name": "record_id", "type": "string", "required": True,
                                 "description": "记录编号"},
                                {"name": "store_id", "type": "string", "required": True,
                                 "description": "门店编号"},
                            ]
                        ),
                        "now": now,
                    },
                )
        if count_rows(conn, "data", "data_record", env, org) < 14:
            for idx in range(12):
                conn.execute(
                    text(
                        """
                        INSERT INTO data.data_record (
                            environment_id, organization_id, table_id, record_id, values,
                            status, source_version, created_at, updated_at, version
                        ) VALUES (
                            :env, :org, 'DB-DEMO-TBL-01', :rid, :vals, '已核验', 'v1.0',
                            :now, :now, 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "rid": f"REC-DEMO-{idx + 1:04d}",
                        "vals": json.dumps(
                            {
                                "record_id": f"REC-DEMO-{idx + 1:04d}",
                                "store_id": "GZ-TH-0248",
                                "status": "已核验",
                            },
                            ensure_ascii=False,
                        ),
                        "now": now,
                    },
                )
        if count_rows(conn, "data", "sync_batch", env, org) < 12:
            for idx in range(10):
                sid = src_ids[idx % len(src_ids)]
                bid = f"BATCH-DEMO-{idx + 1:04d}"
                conn.execute(
                    text(
                        """
                        INSERT INTO data.sync_batch (
                            environment_id, organization_id, batch_id, source_id, mode,
                            read_count, accepted_count, quarantined_count,
                            deduplicated_count, status, started_at, finished_at,
                            watermark, reason, run_id, parent_batch_id,
                            counts_reconciled, version
                        ) VALUES (
                            :env, :org, :bid, :sid, '增量', 1200, 1196, 2, 2,
                            'SUCCEEDED', :now, :now, '2026-12-08 20:00:00',
                            '定时增量同步完成', NULL, NULL, true, 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {"env": str(env), "org": str(org), "bid": bid, "sid": sid, "now": now},
                )
        if count_rows(conn, "data", "data_consumer", env, org) < 12:
            for idx in range(10):
                conn.execute(
                    text(
                        """
                        INSERT INTO data.data_consumer (
                            environment_id, organization_id, consumer_id, source_id,
                            ordinal, name, kind, revision, owner_name, open_work_ref, impact
                        ) VALUES (
                            :env, :org, :cid, :sid, :ord, :cname, '对象', 'v1.0', '赵诚',
                            NULL, '字段兼容，按当前版本读取'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "cid": f"CONS-DEMO-{idx + 1:02d}",
                        "sid": src_ids[idx % len(src_ids)],
                        "ord": idx + 10,
                        "cname": f"数据消费方 #{idx + 1:02d}",
                    },
                )
        if count_rows(conn, "data", "source_quality_rule", env, org) < 12:
            for _idx, sid in enumerate(src_ids[:12]):
                conn.execute(
                    text(
                        """
                        INSERT INTO data.source_quality_rule (
                            environment_id, organization_id, source_id, frequency,
                            watermark_field, key_fields, null_ratio_limit,
                            duplicate_ratio_limit, maximum_age_seconds, deletion_policy,
                            updated_at, updated_by, version
                        ) VALUES (
                            :env, :org, :sid, '每小时', 'updated_at', '["id"]'::jsonb,
                            0.01, 0.0, 3600, '依据源系统删除事件同步', :now, '赵诚', 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {"env": str(env), "org": str(org), "sid": sid, "now": now},
                )
        if count_rows(conn, "data", "data_relation", env, org) < 10:
            for idx in range(10):
                conn.execute(
                    text(
                        """
                        INSERT INTO data.data_relation (
                            environment_id, organization_id, relation_id, ordinal,
                            subject_label, relation_label, object_label, subject_id,
                            object_id, cardinality, constraint_text, impact
                        ) VALUES (
                            :env, :org, :rid, :ord, 'ERP 数据源', '供给', :olbl, :sid,
                            :oid, '1:N', '按当前发布版本与授权范围读取', '经营看板消费'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "rid": f"REL-DEMO-{idx + 1:02d}",
                        "ord": idx + 10,
                        "olbl": f"业务表 #{idx + 1:02d}",
                        "sid": src_ids[idx % len(src_ids)],
                        "oid": f"DB-DEMO-TBL-{idx + 1:02d}",
                    },
                )

    cases_engine = ctx.engines["cases"]
    case_ids: list[UUID] = []
    with cases_engine.begin() as conn:
        set_rls(conn, env, org)
        existing_cases = (
            conn.execute(
                text(
                    "SELECT case_id FROM cases.business_case "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        case_ids.extend(existing_cases)
        if len(case_ids) < 12:
            for idx in range(12):
                cid = det_uuid(org, "demo-biz-case", idx)
                wid = det_uuid(org, "demo-biz-witem", idx)
                ev_id = det_uuid(org, "demo-biz-evt", idx)
                status = ["AwaitingAssignment", "InProgress", "Completed", "AwaitingReceipt"][
                    idx % 4
                ]
                conn.execute(
                    text(
                        """
                        INSERT INTO cases.business_case (
                            environment_id, organization_id, case_id, version,
                            created_at, created_by, updated_at, case_type, business_key,
                            title, purpose, owner_id, status, priority, deadline_at,
                            authority, source_system_id, external_case_id, business_state,
                            completion_rule_id, rule_version, source_refs,
                            acceptance_ref, reopened_from_version
                        ) VALUES (
                            :env, :org, :cid, 1, :now, :actor, :now, 'ops_reminder',
                            :bkey, :title, :purpose, :actor, :status, 'High',
                            :deadline, 'PLATFORM_CASE', NULL, NULL, :bstate,
                            :crule, 1, '[]'::jsonb, NULL, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "cid": cid,
                        "now": now,
                        "actor": actor,
                        "bkey": f"demo-case-bkey-{idx + 1:04d}",
                        "title": f"门店运营处置事项 #{idx + 1:02d}",
                        "purpose": ctx.purpose,
                        "status": status,
                        "deadline": now + timedelta(days=7),
                        "bstate": json.dumps(
                            {
                                "state": status,
                                "version": "1",
                                "authority": "PLATFORM_CASE",
                                "object_id": str(cid),
                                "evidence_refs": [],
                                "source_case_ref": f"INV-{250 + idx:04d}",
                                "not_applicable_reason": None,
                                "profile": {
                                    "mode": "reminder",
                                    "stage": "assigned",
                                    "decision": None,
                                    "rule_ref": f"demo-rule-{idx}",
                                    "trigger_key": f"TRG-{idx}",
                                    "excluded_reason": None,
                                    "priority_reason": "门店重点关注事项",
                                },
                            },
                            ensure_ascii=False,
                        ),
                        "crule": det_uuid(org, "demo-crule", idx),
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO cases.work_item (
                            environment_id, organization_id, work_item_id, version,
                            created_at, created_by, updated_at, case_id, owner_id,
                            title, status, required, result_ref, deadline_at, receipt_ref
                        ) VALUES (
                            :env, :org, :wid, 1, :now, :actor, :now, :cid, :actor,
                            :wtitle, :wstatus, true, :res_ref, :deadline, :rcpt_ref
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "wid": wid,
                        "now": now,
                        "actor": actor,
                        "cid": cid,
                        "wtitle": f"核对并处置工单 #{idx + 1:02d}",
                        "wstatus": "Completed" if status == "Completed" else "AwaitingReceipt",
                        "res_ref": (
                            f"urn:senly:cases:result:demo-{idx + 1:02d}"
                            if status == "Completed"
                            else None
                        ),
                        "deadline": now + timedelta(days=7),
                        "rcpt_ref": (
                            det_uuid(org, "demo-case-work-rcpt", idx)
                            if status == "Completed"
                            else None
                        ),
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO cases.business_event (
                            environment_id, organization_id, event_id, version,
                            created_at, created_by, updated_at, case_id, source_ref,
                            source_event_key, event_type, case_version, evidence_refs,
                            handoff_id
                        ) VALUES (
                            :env, :org, :ev_id, 1, :now, :actor, :now, :cid,
                            :sref, :sekey, 'case.created', 1, '[]'::jsonb, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "ev_id": ev_id,
                        "now": now,
                        "actor": actor,
                        "cid": cid,
                        "sref": f"case/{cid}",
                        "sekey": f"case-evt-{idx}",
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO cases.notification_outbox (
                            environment_id, organization_id, notification_id, version,
                            created_at, created_by, updated_at, case_id, event_id,
                            recipient_id, purpose, status, delivery_run_id,
                            delivery_ref, receipt_ref
                        ) VALUES (
                            :env, :org, :nid, 1, :now, :actor, :now, :cid, :ev_id,
                            :actor, :purpose, 'Delivered', NULL, :dref, :rref
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "nid": det_uuid(org, "demo-case-notif", idx),
                        "now": now,
                        "actor": actor,
                        "cid": cid,
                        "ev_id": ev_id,
                        "purpose": ctx.purpose,
                        "dref": f"DLV-CASE-{idx + 1:04d}",
                        "rref": f"RCPT-OUTBOX-{idx + 1:04d}",
                    },
                )
                if cid not in case_ids:
                    case_ids.append(cid)

    case_perms = [(cid, "case.read") for cid in case_ids]
    for subj in ("senly.governance", "senly.super", "senly.developer", "senly.employee"):
        ctx.grant_resources(subj, case_perms)

    desk_engine = ctx.engines["desktop"]
    with desk_engine.begin() as conn:
        set_rls(conn, env, org)
        if count_rows(conn, "desktop", "desktop_session", env, org) < 12:
            for idx in range(10):
                pid = principals[idx % len(principals)]
                conn.execute(
                    text(
                        """
                        INSERT INTO desktop.desktop_session (
                            environment_id, organization_id, desktop_session_id, version,
                            created_at, created_by, updated_at, device_id, principal_id,
                            os_session_id, target_account_ref, scope_ref, state,
                            started_at, ended_at, run_ids, review_ref, retention_policy_id,
                            target_application_ref, outcome, review_state, draft_state,
                            question_ref, guidance_timeline_ref, draft_snapshot_ref, revoke_reason
                        ) VALUES (
                            :env, :org, :dsid, 1, :now, :pid, :now, :dev_id, :pid,
                            :ossid, :pid, :org, :state, :now, :ended_at, '[]'::jsonb,
                            NULL, :ret_id, :application, NULL, NULL, NULL,
                            NULL, NULL, NULL, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "dsid": str(det_uuid(org, "demo-desk-sess", idx)),
                        "application": str(det_uuid(org, "demo-desk-erp-application")),
                        "now": now,
                        "pid": str(pid),
                        "dev_id": str(det_uuid(org, "demo-desk-dev", idx)),
                        "ossid": f"SIMULATED-OS-DEMO-{idx + 1:02d}",
                        "state": "Authenticated" if idx % 3 != 2 else "SignedOut",
                        "ended_at": now if idx % 3 == 2 else None,
                        "ret_id": str(ctx.retention_policy_id),
                    },
                )
        if count_rows(conn, "desktop", "client_release", env, org) < 10:
            plats = [
                "macOS-arm64",
                "macOS-x64",
                "Windows-arm64",
                "Linux-deb",
                "Linux-rpm",
                "Linux-AppImage",
                "Chrome-Extension",
            ]
            for idx, plat in enumerate(plats):
                conn.execute(
                    text(
                        """
                        INSERT INTO desktop.client_release (
                            environment_id, organization_id, release_id, version,
                            created_at, created_by, updated_at, platform,
                            client_version, architecture, state, signer, checksum,
                            install_doc_ref
                        ) VALUES (
                            :env, :org, :rid, 1, :now, :actor, :now, :plat, '0.1.0',
                            'universal', 'Available', 'Senly Release Signer', :csum,
                            'docs/operations/desktop-install.md'
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "rid": str(det_uuid(org, "demo-desk-rel", idx)),
                        "now": now,
                        "actor": str(actor),
                        "plat": plat,
                        "csum": _sha256_text(f"rel-{plat}"),
                    },
                )

    ctx_engine = ctx.engines["context"]
    with ctx_engine.begin() as conn:
        set_rls(conn, env, org)
        if count_rows(conn, "context", "context_target", env, org) < 12:
            for idx in range(10):
                conn.execute(
                    text(
                        """
                        INSERT INTO context.context_target (
                            environment_id, organization_id, target_id, version,
                            created_at, created_by, updated_at, target_name,
                            target_kind, application
                        ) VALUES (
                            :env, :org, :tid, 1, :now, :actor, :now, :tname,
                            'window', :app
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "tid": str(det_uuid(org, "demo-ctx-target", idx)),
                        "now": now,
                        "actor": str(actor),
                        "tname": f"门店业务窗口 #{idx + 1:02d} · 营业核对",
                        "app": f"门店系统 #{idx + 1:02d}",
                    },
                )
        if count_rows(conn, "context", "context_grant", env, org) < 12:
            for idx in range(12):
                pid = principals[idx % len(principals)]
                conn.execute(
                    text(
                        """
                        INSERT INTO context.context_grant (
                            environment_id, organization_id, context_grant_id, version,
                            created_at, created_by, updated_at, device_session_id,
                            principal_id, types, targets, purpose, expires_at,
                            scope_ref, processing_region, retention_policy_id, state,
                            revocation_ref, capture_stopped_receipt_ref, revoke_reason
                        ) VALUES (
                            :env, :org, :cgid, 1, :now, :pid, :now, :dsid, :pid,
                            '["screen_capture", "voice_transcript"]'::jsonb,
                            :targets, :purpose, :exp, :org,
                            'SIMULATED-local', :ret_id, :state, NULL, NULL, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "cgid": str(det_uuid(org, "demo-ctx-grant", idx)),
                        "targets": json.dumps([str(det_uuid(org, "demo-ctx-target", idx % 10))]),
                        "now": now,
                        "pid": str(pid),
                        "dsid": str(det_uuid(org, "demo-desk-sess", idx % 10)),
                        "purpose": ctx.purpose,
                        "exp": now + timedelta(hours=8),
                        "ret_id": str(ctx.retention_policy_id),
                        "state": "Active" if idx % 3 != 2 else "Revoked",
                    },
                )
        if count_rows(conn, "context", "voice_transcript", env, org) < 12:
            for idx in range(12):
                pid = principals[idx % len(principals)]
                conn.execute(
                    text(
                        """
                        INSERT INTO context.voice_transcript (
                            environment_id, organization_id, voice_session_id, version,
                            created_at, created_by, updated_at, principal_id,
                            transcript, target_name, key_fields
                        ) VALUES (
                            :env, :org, :vsid, 1, :now, :pid, :now, :pid,
                            '请帮我核对广州天河体育西店维生素C片当前可用库存与补货建议。',
                            'ERP 门店补货',
                            '{"store": "广州天河体育西店", "sku": "维生素C片"}'::jsonb
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "vsid": str(det_uuid(org, "demo-voice-tr", idx)),
                        "now": now,
                        "pid": str(pid),
                    },
                )

    pers_engine = ctx.engines["personal"]
    with pers_engine.begin() as conn:
        set_rls(conn, env, org)
        if count_rows(conn, "personal", "notification_message", env, org, uuid_cols=True) < 16:
            for p_idx, pid in enumerate(principals):
                settings_id = det_uuid(org, "demo-pers-settings", pid)
                conn.execute(
                    text(
                        """
                        INSERT INTO personal.notification_settings (
                            environment_id, organization_id, settings_id, owner_id,
                            current_revision, dispatch_state, created_by,
                            created_at, updated_at
                        ) VALUES (
                            :env, :org, :sid, :pid, 1, 'Enabled', :pid, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {"env": env, "org": org, "sid": settings_id, "pid": pid, "now": now},
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO personal.notification_settings_revision (
                            environment_id, organization_id, settings_id, owner_id,
                            revision, definition, source_ref, created_by, created_at
                        ) VALUES (
                            :env, :org, :sid, :pid, 1,
                            '{"channels": ["WORKBENCH"], "quiet_hours": null}'::jsonb,
                            'SIMULATED-demo-settings', :pid, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {"env": env, "org": org, "sid": settings_id, "pid": pid, "now": now},
                )
                for n_idx in range(4):
                    idx = p_idx * 4 + n_idx
                    nid = det_uuid(org, "demo-pers-msg", idx)
                    ev_id = det_uuid(org, "demo-pers-evt", idx)
                    sres = det_uuid(org, "demo-pers-sres", idx)
                    conn.execute(
                        text(
                            """
                            INSERT INTO personal.notification_message (
                                environment_id, organization_id, notification_id,
                                receiver_id, event_id, settings_id, source_resource_id,
                                created_by, settings_revision, source_run_id,
                                source_version, source_kind, event_type,
                                source_occurred_at, deduplication_hash, channel,
                                dispatch_state, delivery_status, receipt_ref,
                                send_after, sent_at, delivered_at, presentation,
                                content_ref, title, error, created_at, updated_at, version
                            ) VALUES (
                                :env, :org, :nid, :pid, :ev_id, :sid, :sres, :actor,
                                1, NULL, 1, 'CASE', 'HUMAN_REQUIRED', :now, :dhash,
                                'WORKBENCH', 'Enabled', 'Delivered', :rref, :now, :now,
                                :now, 'PRESENCE_ONLY', NULL, :title, NULL, :now, :now, 1
                            ) ON CONFLICT DO NOTHING
                            """
                        ),
                        {
                            "env": env,
                            "org": org,
                            "nid": nid,
                            "pid": pid,
                            "ev_id": ev_id,
                            "sid": settings_id,
                            "sres": sres,
                            "actor": actor,
                            "now": now,
                            "dhash": _sha256_text(f"pers-msg-{idx}"),
                            "rref": f"RCPT-INAPP-{idx + 1:04d}",
                            "title": f"待办通知 #{idx + 1:02d}：请复核门店业务与治理状态",
                        },
                    )

    id_engine = ctx.engines["identity"]
    with id_engine.begin() as conn:
        set_rls(conn, env, org)
        if count_rows(conn, "identity", "principal", env, None, uuid_cols=True) < 12:
            for idx in range(2):
                pid = det_uuid(org, "demo-id-principal", idx)
                subj = f"demo-store-clerk-{idx + 1:02d}"
                conn.execute(
                    text(
                        """
                        INSERT INTO identity.principal (
                            environment_id, principal_id, issuer, subject, kind,
                            display_name, status, enabled, authentication_version,
                            tokens_valid_after, allowed_client_ids, policy_version,
                            service_ownership, delegations
                        ) VALUES (
                            :env, :pid, :issuer, :subj, 'EMPLOYEE', :dname, 'Active',
                            true, 1, :now, ARRAY['senly-web-simulation'], 1, NULL, '[]'::jsonb
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "pid": pid,
                        "issuer": ctx.issuer,
                        "subj": subj,
                        "dname": f"示范门店药师 {idx + 1:02d}",
                        "now": now,
                    },
                )
        if count_rows(conn, "identity", "managed_resource", env, org, uuid_cols=True) < 12:
            for idx in range(8):
                rid = det_uuid(org, "demo-id-dept", idx)
                payload = {
                    "environment_id": str(env),
                    "organization_id": str(org),
                    "workspace_id": str(rid),
                    "resource_id": str(rid),
                    "version": "1",
                    "created_by": str(actor),
                    "created_at": now.isoformat(),
                    "updated_at": now.isoformat(),
                    "status": "Active",
                    "definition": {
                        "name": f"华南营运第{idx + 1}工作区",
                        "code": f"WS-HN-{idx + 1:02d}",
                        "organization_id": str(org),
                        "manager_id": str(actor),
                    },
                }
                conn.execute(
                    text(
                        """
                        INSERT INTO identity.managed_resource (
                            environment_id, organization_id, resource_id, resource_kind,
                            version, payload, created_by, created_at, updated_at
                        ) VALUES (
                            :env, :org, :rid, 'workspaces', 1, :payload, :actor, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": rid,
                        "payload": json.dumps(payload, ensure_ascii=False),
                        "actor": actor,
                        "now": now,
                    },
                )
                conn.execute(
                    text(
                        """
                        INSERT INTO identity.managed_revision (
                            environment_id, organization_id, resource_id, version,
                            payload, actor_id, operation_id, request_hash, created_at
                        ) VALUES (
                            :env, :org, :rid, 1, :payload, :actor, 'workspace.create',
                            :rhash, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": rid,
                        "payload": json.dumps(payload, ensure_ascii=False),
                        "actor": actor,
                        "rhash": _sha256_text(f"dept-{idx}"),
                        "now": now,
                    },
                )
        if count_rows(conn, "identity", "admin_role", env, None, uuid_cols=True) < 10:
            roles_spec = [
                ("store_manager", "门店店长", ["employee"]),
                ("pharmacist", "执业药师", ["employee"]),
                ("quality_auditor", "质量复核员", ["governance"]),
                ("supply_planner", "供应链计划员", ["employee", "governance"]),
                ("app_reviewer", "应用独立签核员", ["developer", "governance"]),
                ("security_officer", "安全合规专员", ["governance"]),
            ]
            for rcode, rname, wbs in roles_spec:
                conn.execute(
                    text(
                        """
                        INSERT INTO identity.admin_role (
                            environment_id, role_id, code, name, description,
                            workbenches, actions, is_builtin, version,
                            created_at, updated_at
                        ) VALUES (
                            :env, :rid, :rcode, :rname, :rdesc, :wbs, '["knowledge.read"]'::jsonb,
                            false, 1, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "rid": det_uuid(org, "demo-admin-role", rcode),
                        "rcode": rcode,
                        "rname": rname,
                        "rdesc": f"SIMULATED {rname}岗位角色",
                        "wbs": json.dumps(wbs),
                        "now": now,
                    },
                )


def seed_platform_domains(ctx: DemoSeedContext) -> dict[str, Any]:
    now = datetime.now(UTC)
    asset_refs = _seed_assets(ctx, now)
    model_ids = _seed_model_gateway_and_metering(ctx, now)
    project_ids, app_ids = _seed_catalog(ctx, now, model_ids, asset_refs["skill_revs"])
    run_steps, eval_ids = _seed_runtime_and_quality(ctx, now, app_ids, model_ids)
    _seed_conversation_and_knowledge(ctx, now)
    mcp_service_ids = _seed_tooling_and_integration(ctx, now, run_steps)
    _seed_semantics_data_cases_identity_desktop_context_personal(ctx, now)
    return {
        "project_ids": project_ids,
        "application_ids": app_ids,
        "run_steps": run_steps,
        "eval_ids": eval_ids,
        "skill_revs": asset_refs["skill_revs"],
        "dataset_revs": asset_refs["dataset_revs"],
        "model_ids": model_ids,
        "mcp_service_ids": mcp_service_ids,
    }
