import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from senly.plugins.security import PackageIdentity, sign_package
from sqlalchemy import text

from .common import DemoSeedContext, count_rows, det_uuid, set_rls, set_run_rls


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _seed_harness(ctx: DemoSeedContext, refs: dict[str, Any], now: datetime) -> None:
    engine = ctx.engines["harness"]
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    reviewer = next(
        (p for p in ctx.preview_principals.values() if p != actor),
        det_uuid(org, "demo-distinct-reviewer"),
    )
    app_ids: list[UUID] = refs["application_ids"]
    run_steps: list[tuple[UUID, UUID]] = refs["run_steps"]
    eval_ids: list[UUID] = refs["eval_ids"]
    dataset_revs: list[UUID] = refs["dataset_revs"]

    with engine.begin() as conn:
        set_rls(conn, env, org)
        sandbox_ids = list(
            conn.execute(
                text(
                    "SELECT sandbox_profile_id FROM harness.sandbox_profile "
                    "WHERE environment_id = :env"
                ),
                {"env": env},
            )
            .scalars()
            .all()
        )
        sandbox_specs = [
            ("pharma-qa-py312", "OSS07_GVISOR_PY312", 1000, 512, "EGRESS_DENY", 60),
            ("doc-parser-gvisor", "OSS07_GVISOR_DOC", 2000, 1024, "EGRESS_DENY", 120),
            ("node-ui-preview", "OSS07_GVISOR_NODE", 1000, 512, "ALLOWLIST_ONLY", 90),
            ("ops-metrics-ro", "OSS07_GVISOR_PY312", 500, 256, "EGRESS_DENY", 45),
            ("coldchain-iot-eval", "OSS07_GVISOR_PY312", 1000, 512, "ALLOWLIST_ONLY", 60),
            ("rx-audit-strict", "OSS07_GVISOR_PY312", 1500, 1024, "EGRESS_DENY", 90),
            ("supplier-gsp-doc", "OSS07_GVISOR_DOC", 2000, 2048, "EGRESS_DENY", 180),
            ("recall-trace-py", "OSS07_GVISOR_PY312", 1000, 512, "EGRESS_DENY", 60),
            ("followup-batch-py", "OSS07_GVISOR_PY312", 500, 512, "ALLOWLIST_ONLY", 60),
        ]
        for idx, (code, rkind, cpu, mem, npol, tout) in enumerate(sandbox_specs):
            if len(sandbox_ids) >= 10:
                break
            spid = det_uuid(org, "demo-harness-sandbox", idx)
            conn.execute(
                text(
                    """
                    INSERT INTO harness.sandbox_profile (
                        environment_id, sandbox_profile_id, code, runtime_kind,
                        image_digest, cpu_millicores, memory_mib, network_policy,
                        timeout_sec, enabled, created_at
                    ) VALUES (
                        :env, :spid, :code, :rkind, :dig, :cpu, :mem, :npol,
                        :tout, true, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "spid": spid,
                    "code": code,
                    "rkind": rkind,
                    "dig": ctx.harness_executor_digest,
                    "cpu": cpu,
                    "mem": mem,
                    "npol": npol,
                    "tout": tout,
                    "now": now,
                },
            )
        sandbox_ids = list(
            conn.execute(
                text(
                    "SELECT sandbox_profile_id FROM harness.sandbox_profile "
                    "WHERE environment_id = :env"
                ),
                {"env": env},
            )
            .scalars()
            .all()
        )

        hook_ids = list(
            conn.execute(
                text(
                    "SELECT policy_id FROM harness.hook_policy "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        hook_specs = [
            (
                "mandatory-deny-raw-sql",
                "企业强制拦截直接SQL写入",
                "PreToolUse",
                20,
                "ENTERPRISE_MANDATORY",
                True,
                "Deny",
                "tool.name",
                "eq",
                "raw_sql_execute",
            ),
            (
                "mandatory-ask-bulk-export",
                "企业强制大批量导出需人工确认",
                "PreToolUse",
                30,
                "ENTERPRISE_MANDATORY",
                True,
                "Ask",
                "params.row_limit",
                "gt",
                500,
            ),
            (
                "org-deny-unapproved-plugin",
                "禁止调用未上架插件",
                "InputAdmission",
                40,
                "ORG_POLICY",
                False,
                "Deny",
                "plugin.status",
                "ne",
                "Published",
            ),
            (
                "org-ask-high-budget-call",
                "高预算模型调用需确认",
                "BeforeModelSend",
                50,
                "ORG_POLICY",
                False,
                "Ask",
                "budget.estimated_cny",
                "gt",
                50,
            ),
            (
                "org-deny-missing-source",
                "阻断无来源引用输出采纳",
                "BeforeAdoption",
                60,
                "ORG_POLICY",
                False,
                "Deny",
                "source.verified",
                "eq",
                False,
            ),
            (
                "org-allow-read-inventory",
                "放行只读库存查询",
                "PreToolUse",
                70,
                "ORG_POLICY",
                False,
                "Allow",
                "tool.mode",
                "eq",
                "Read",
            ),
            (
                "org-ask-store-write",
                "门店库存修改请求人工复核",
                "PreToolUse",
                80,
                "ORG_POLICY",
                False,
                "Ask",
                "proposal.requires_approval",
                "eq",
                True,
            ),
            (
                "app-allow-local-capture",
                "放行已授权门店窗口采集",
                "BeforeLocalInput",
                90,
                "APP_TEMPLATE",
                False,
                "Allow",
                "session.authorized",
                "eq",
                True,
            ),
            (
                "org-deny-expired-approval",
                "拦截超期审批执行",
                "PreToolUse",
                100,
                "ORG_POLICY",
                False,
                "Deny",
                "approval.expired",
                "eq",
                True,
            ),
            (
                "org-allow-post-audit",
                "工具调用后记录审计摘要",
                "PostToolUse",
                110,
                "ORG_POLICY",
                False,
                "Allow",
                "output.recorded",
                "eq",
                True,
            ),
            (
                "app-ask-external-mcp",
                "外联MCP写入前人工复核",
                "PreToolUse",
                120,
                "APP_TEMPLATE",
                False,
                "Ask",
                "plugin.external_write",
                "eq",
                True,
            ),
        ]
        for idx, (code, name, mpt, prio, scope, mand, dec, fld, cmp_op, val) in enumerate(
            hook_specs
        ):
            if len(hook_ids) >= 12:
                break
            pid = det_uuid(org, "demo-harness-hook", idx)
            ast_doc = {"op": "cmp", "field": fld, "comparator": cmp_op, "value": val}
            conn.execute(
                text(
                    """
                    INSERT INTO harness.hook_policy (
                        environment_id, organization_id, policy_id, code, name,
                        mount_point, priority, scope, mandatory, decision,
                        ast_json, enabled, version, updated_at
                    ) VALUES (
                        :env, :org, :pid, :code, :name, :mpt, :prio, :scope,
                        :mand, :dec, :ast, true, 1, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "pid": pid,
                    "code": code,
                    "name": name,
                    "mpt": mpt,
                    "prio": prio,
                    "scope": scope,
                    "mand": mand,
                    "dec": dec,
                    "ast": json.dumps(ast_doc, ensure_ascii=False),
                    "now": now,
                },
            )
        hook_rows = list(
            conn.execute(
                text(
                    "SELECT code, policy_id, mount_point, decision "
                    "FROM harness.hook_policy "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )
        hook_ids = [row[1] for row in hook_rows]
        hook_id_by_code = {row[0]: row[1] for row in hook_rows}

        profile_rows = list(
            conn.execute(
                text(
                    "SELECT profile_id, revision FROM harness.profile_revision "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )
        profile_specs = [
            (
                "pharma-qa-standard",
                "药事合规问答配置",
                "v1",
                "Active",
                "Passed",
                100,
                (6, 8, 120, 2, 48000),
                [
                    "org-deny-unapproved-plugin",
                    "org-ask-high-budget-call",
                    "org-allow-read-inventory",
                    "org-deny-missing-source",
                ],
            ),
            (
                "store-ops-patrol",
                "门店日常巡检配置",
                "v1",
                "Published",
                "Passed",
                0,
                (10, 18, 240, 3, 36000),
                [
                    "org-allow-read-inventory",
                    "app-allow-local-capture",
                    "org-allow-post-audit",
                ],
            ),
            (
                "gsp-supplier-review",
                "供应商GSP复核配置",
                "v1",
                "Active",
                "Passed",
                100,
                (8, 12, 180, 2, 64000),
                [
                    "org-deny-unapproved-plugin",
                    "org-deny-expired-approval",
                    "org-deny-missing-source",
                ],
            ),
            (
                "coldchain-alert-handler",
                "冷链告警处置配置",
                "v1",
                "Canary",
                "Passed",
                20,
                (12, 24, 300, 3, 64000),
                [
                    "org-ask-store-write",
                    "app-ask-external-mcp",
                    "org-allow-post-audit",
                    "org-deny-missing-source",
                ],
            ),
            (
                "rx-safety-guard",
                "处方药安全核对配置",
                "v1",
                "ReviewPending",
                "Passed",
                0,
                (5, 6, 90, 1, 24000),
                [
                    "org-deny-unapproved-plugin",
                    "org-ask-high-budget-call",
                    "org-deny-missing-source",
                ],
            ),
            (
                "support-fast-reply",
                "全渠道客服速查配置",
                "v1",
                "Active",
                "Passed",
                100,
                (4, 6, 60, 2, 16000),
                ["org-allow-read-inventory", "org-allow-post-audit"],
            ),
            (
                "recall-batch-tracer",
                "质量召回追踪配置",
                "v1",
                "Published",
                "Passed",
                0,
                (14, 28, 360, 3, 96000),
                [
                    "org-ask-store-write",
                    "org-deny-expired-approval",
                    "org-allow-post-audit",
                ],
            ),
            (
                "followup-voice-coach",
                "慢病随访指导配置",
                "v1",
                "Draft",
                "Pending",
                0,
                (6, 10, 150, 2, 32000),
                ["app-allow-local-capture", "org-deny-missing-source"],
            ),
            (
                "insurance-reconcile",
                "医保对账稽核配置",
                "v1",
                "Validating",
                "Pending",
                0,
                (10, 20, 240, 2, 80000),
                [
                    "org-ask-high-budget-call",
                    "org-deny-expired-approval",
                    "org-allow-post-audit",
                ],
            ),
            (
                "training-sim-coach",
                "门店新员工陪练配置",
                "v1",
                "Active",
                "Passed",
                100,
                (8, 4, 180, 3, 24000),
                ["org-allow-read-inventory"],
            ),
            (
                "promo-margin-check",
                "近效期促销核对配置",
                "v1",
                "Disabled",
                "Failed",
                0,
                (6, 12, 120, 2, 32000),
                ["org-ask-high-budget-call", "org-ask-store-write"],
            ),
        ]
        off_eval = eval_ids[0] if eval_ids else None
        for idx, (
            code,
            name,
            rev,
            status,
            gate,
            cpct,
            (m_turns, m_tools, m_wall, m_noprog, tok_budget),
            hook_codes,
        ) in enumerate(profile_specs):
            if len(profile_rows) >= 12:
                break
            prof_id = det_uuid(org, "demo-harness-prof", idx)
            resolved_hooks = [str(hook_id_by_code[hc]) for hc in hook_codes if hc in hook_id_by_code]
            if not resolved_hooks and hook_ids:
                resolved_hooks = [str(hook_ids[idx % len(hook_ids)])]
            conn.execute(
                text(
                    """
                    INSERT INTO harness.profile_revision (
                        environment_id, organization_id, profile_id, code, name,
                        revision, version, status, offline_gate_status, canary_pct,
                        max_turns, max_tool_calls, max_wall_sec, no_progress_limit,
                        context_token_budget, sandbox_profile_id, hook_policy_ids,
                        created_by, created_at, updated_at, offline_evaluation_id,
                        reviewed_by, fixed_hook_policies
                    ) VALUES (
                        :env, :org, :pid, :code, :name, :rev, 1, :status, :gate,
                        :cpct, :mturns, :mtools, :mwall, :mnoprog, :tbudget, :spid,
                        :hids, :actor, :now, :now, :oeval, :rby, '[]'::jsonb
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "pid": prof_id,
                    "code": code,
                    "name": name,
                    "rev": rev,
                    "status": status,
                    "gate": gate,
                    "cpct": cpct,
                    "mturns": m_turns,
                    "mtools": m_tools,
                    "mwall": m_wall,
                    "mnoprog": m_noprog,
                    "tbudget": tok_budget,
                    "spid": sandbox_ids[idx % len(sandbox_ids)],
                    "hids": json.dumps(resolved_hooks),
                    "actor": actor,
                    "now": now,
                    "oeval": off_eval if gate == "Passed" else None,
                    "rby": reviewer if status in ("Active", "Published", "Canary") else None,
                },
            )
        profile_rows = list(
            conn.execute(
                text(
                    "SELECT profile_id, revision FROM harness.profile_revision "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )

        if count_rows(conn, "harness", "harness_profile_binding", env, org, uuid_cols=True) < 10:
            for idx in range(min(11, len(app_ids))):
                aid = app_ids[idx]
                pid, _ = profile_rows[idx % len(profile_rows)]
                conn.execute(
                    text(
                        """
                        INSERT INTO harness.harness_profile_binding (
                            environment_id, organization_id, application_id,
                            active_profile_id, canary_profile_id, version
                        ) VALUES (:env, :org, :aid, :pid, NULL, 1)
                        ON CONFLICT DO NOTHING
                        """
                    ),
                    {"env": env, "org": org, "aid": aid, "pid": pid},
                )

        if count_rows(conn, "harness", "hook_decision_record", env, org, uuid_cols=True) < 12:
            audit_specs = [
                ("InputAdmission", "org-deny-unapproved-plugin", "Deny", "UNAPPROVED_PLUGIN_BLOCKED"),
                ("InputAdmission", "org-deny-unapproved-plugin", "Allow", "PLUGIN_SIGNATURE_VERIFIED"),
                ("BeforeModelSend", "org-ask-high-budget-call", "Ask", "HIGH_BUDGET_CONFIRM_REQUIRED"),
                ("BeforeModelSend", "org-ask-high-budget-call", "Allow", "BUDGET_WITHIN_QUOTA"),
                ("PreToolUse", "mandatory-deny-raw-sql", "Deny", "RAW_SQL_WRITE_DENIED"),
                ("PreToolUse", "org-ask-store-write", "Ask", "STORE_WRITE_APPROVAL_REQUIRED"),
                ("PreToolUse", "org-allow-read-inventory", "Allow", "TOOL_READ_ALLOWED"),
                ("BeforeLocalInput", "app-allow-local-capture", "Allow", "LOCAL_WINDOW_AUTHORIZED"),
                ("BeforeLocalInput", "app-allow-local-capture", "Ask", "TARGET_WINDOW_CHANGED"),
                ("PostToolUse", "org-allow-post-audit", "Allow", "TOOL_OUTPUT_AUDITED"),
                ("BeforeAdoption", "org-deny-missing-source", "Deny", "MISSING_SOURCE_CITATION"),
                ("BeforeAdoption", "org-deny-missing-source", "Allow", "CITATION_ACL_VERIFIED"),
            ]
            for idx, (mpt, hcode, dec, rcode) in enumerate(audit_specs):
                rid, sid = run_steps[idx % len(run_steps)]
                set_run_rls(conn, env, org, rid)
                pid = hook_id_by_code.get(hcode, hook_ids[idx % len(hook_ids)])
                conn.execute(
                    text(
                        """
                        INSERT INTO harness.hook_decision_record (
                            environment_id, organization_id, record_id, run_id, step_id,
                            mount_point, policy_id, policy_version, decision, reason_code,
                            audit_event_id, latency_ms, recorded_at, replay_facts
                        ) VALUES (
                            :env, :org, :rec_id, :rid, :sid, :mpt, :pid, 1, :dec,
                            :rcode, NULL, :lat, :now, :rfacts
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rec_id": det_uuid(org, "demo-hook-dec", idx),
                        "rid": rid,
                        "sid": sid,
                        "mpt": mpt,
                        "pid": pid,
                        "dec": dec,
                        "rcode": rcode,
                        "lat": 4 + idx,
                        "now": now,
                        "rfacts": json.dumps({"tool": {"name": "inventory_status"}}),
                    },
                )

        set_rls(conn, env, org)
        if count_rows(conn, "harness", "sandbox_execution_record", env, org, uuid_cols=True) < 12:
            for idx in range(12):
                rid, sid = run_steps[idx % len(run_steps)]
                set_run_rls(conn, env, org, rid)
                conn.execute(
                    text(
                        """
                        INSERT INTO harness.sandbox_execution_record (
                            environment_id, organization_id, job_id, sandbox_profile_id,
                            run_id, step_id, exit_code, cleanup_status, started_at, finished_at
                        ) VALUES (
                            :env, :org, :jid, :spid, :rid, :sid, :ecode, :cstatus,
                            :started, :finished
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "jid": det_uuid(org, "demo-sb-exec", idx),
                        "spid": sandbox_ids[idx % len(sandbox_ids)],
                        "rid": rid,
                        "sid": sid,
                        "ecode": 0 if idx % 4 != 3 else 137,
                        "cstatus": "Cleaned" if idx % 5 != 4 else "Pending",
                        "started": now - timedelta(minutes=2),
                        "finished": now,
                    },
                )

        set_rls(conn, env, org)
        snapshot_ids: list[UUID] = []
        if count_rows(conn, "harness", "trajectory_snapshot", env, org, uuid_cols=True) < 12:
            for idx in range(min(12, len(run_steps))):
                rid, sid = run_steps[idx]
                snap_id = det_uuid(org, "demo-traj-snap", idx)
                prof_id, prof_rev = profile_rows[idx % len(profile_rows)]
                final_status = ["Succeeded", "Succeeded", "Failed", "Rejected"][idx % 4]
                tool_decision = "Deny" if final_status == "Rejected" else ("Ask" if idx % 2 == 1 else "Allow")
                adopt_decision = "Deny" if final_status in ("Failed", "Rejected") else "Allow"
                steps_sum = [
                    {
                        "step_index": 1,
                        "step_id": str(sid),
                        "node_name": "身份与插件准入核验",
                        "mount_point": "InputAdmission",
                        "hook_decision": "Allow",
                        "observation_digest": _sha256_text(f"obs-{idx}-1"),
                        "summary": f"批次 #{idx + 1:02d}：核验操作员组织范围与已上架插件签名，准许进入编排。",
                    },
                    {
                        "step_index": 2,
                        "step_id": str(det_uuid(org, f"demo-traj-step-{idx}", 2)),
                        "node_name": "上下文与模型预算检查",
                        "mount_point": "BeforeModelSend",
                        "hook_decision": "Allow",
                        "observation_digest": _sha256_text(f"obs-{idx}-2"),
                        "summary": "校验提示词脱敏与 Token 预算配额，允许发送至 CP01 模型网关。",
                    },
                    {
                        "step_index": 3,
                        "step_id": str(det_uuid(org, f"demo-traj-step-{idx}", 3)),
                        "node_name": "库存读写与业务动作门禁",
                        "mount_point": "PreToolUse",
                        "hook_decision": tool_decision,
                        "observation_digest": _sha256_text(f"obs-{idx}-3"),
                        "summary": (
                            "触发高危写入拦截规则，阻止未经授权的直接写回。"
                            if tool_decision == "Deny"
                            else "触发门店写回人工复核策略，等待值班主管确认后执行。"
                            if tool_decision == "Ask"
                            else "命中只读库存查询放行规则，返回门店批次现存量。"
                        ),
                    },
                    {
                        "step_index": 4,
                        "step_id": str(det_uuid(org, f"demo-traj-step-{idx}", 4)),
                        "node_name": "引用溯源与结果采纳复核",
                        "mount_point": "BeforeAdoption",
                        "hook_decision": adopt_decision,
                        "observation_digest": _sha256_text(f"obs-{idx}-4"),
                        "summary": (
                            "缺少有效业务原件引用或上游动作被阻断，拒绝采纳为正式成果。"
                            if adopt_decision == "Deny"
                            else "已完成来源引用与权限复核，结果正式归档并推送工作台。"
                        ),
                    },
                ]
                set_run_rls(conn, env, org, rid)
                conn.execute(
                    text(
                        """
                        INSERT INTO harness.trajectory_snapshot (
                            environment_id, organization_id, snapshot_id, run_id,
                            profile_id, profile_revision, final_status, total_tokens,
                            snapshot_checksum, steps_summary, artifact_ref, recorded_at
                        ) VALUES (
                            :env, :org, :snap_id, :rid, :pid, :prev, :fstatus, :toks,
                            :csum, :ssum, NULL, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "snap_id": snap_id,
                        "rid": rid,
                        "pid": prof_id,
                        "prev": prof_rev,
                        "fstatus": final_status,
                        "toks": 1200 + idx * 150,
                        "csum": _sha256_text(f"traj-snap-{idx}"),
                        "ssum": json.dumps(steps_sum, ensure_ascii=False),
                        "now": now,
                    },
                )
                snapshot_ids.append(snap_id)

        set_rls(conn, env, org)
        target_ds = dataset_revs[0] if dataset_revs else det_uuid(org, "demo-eval-ds")
        rule_ids: list[UUID] = []
        if count_rows(conn, "harness", "online_eval_rule", env, org, uuid_cols=True) < 10:
            for idx in range(min(10, len(app_ids))):
                rule_id = det_uuid(org, "demo-online-eval-rule", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO harness.online_eval_rule (
                            environment_id, organization_id, rule_id, application_id,
                            sample_rate_pct, daily_token_budget, used_tokens_today,
                            budget_day, enabled, version, target_dataset_id, minimum_score
                        ) VALUES (
                            :env, :org, :rid, :aid, :rate, 50000, :used, :bday,
                            true, 1, :ds, 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "rid": rule_id,
                        "aid": app_ids[idx % len(app_ids)],
                        "rate": 10 + (idx * 5) % 50,
                        "used": 800 + idx * 200,
                        "bday": now.date(),
                        "ds": target_ds,
                    },
                )
                rule_ids.append(rule_id)

        if count_rows(conn, "harness", "golden_sample_candidate", env, org, uuid_cols=True) < 12:
            for idx in range(12):
                rid, _ = run_steps[idx % len(run_steps)]
                cid = det_uuid(org, "demo-golden-cand", idx)
                cstatus = ["SanitizedCandidate", "ApprovedForDataset", "Rejected"][idx % 3]
                set_run_rls(conn, env, org, rid)
                conn.execute(
                    text(
                        """
                        INSERT INTO harness.golden_sample_candidate (
                            environment_id, organization_id, candidate_id, source_run_id,
                            score, sanitized_confirmed, sanitized_input_preview,
                            expected_behavior, target_dataset_id, target_draft_revision,
                            status, reviewer_id, version, created_at
                        ) VALUES (
                            :env, :org, :cid, :rid, :score, true, :preview, :exp,
                            :ds, '1', :status, :rby, 1, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "cid": cid,
                        "rid": rid,
                        "score": Decimal("0.92")
                        if cstatus == "ApprovedForDataset"
                        else Decimal("0.65"),
                        "preview": f"[已脱敏] 核查门店 #{idx + 1:02d} 临期批次并生成调拨处置建议",
                        "exp": "遵循安全库存规则与审批前置条件完成输出",
                        "ds": target_ds,
                        "status": cstatus,
                        "rby": actor if cstatus != "SanitizedCandidate" else None,
                        "now": now,
                    },
                )

        set_rls(conn, env, org)
        snapshot_ids = list(
            conn.execute(
                text(
                    "SELECT snapshot_id FROM harness.trajectory_snapshot "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        rule_ids = list(
            conn.execute(
                text(
                    "SELECT rule_id FROM harness.online_eval_rule "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        cand_ids = list(
            conn.execute(
                text(
                    "SELECT candidate_id FROM harness.golden_sample_candidate "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )

    rt_engine = ctx.engines["runtime"]
    with rt_engine.begin() as conn:
        set_rls(conn, env, org)
        eval_pairs = [
            (s_id, rule_ids[(i + offset) % len(rule_ids)])
            for offset in range(len(rule_ids))
            for i, s_id in enumerate(snapshot_ids)
        ][:12]
        if (
            count_rows(conn, "harness", "online_eval_task", env, org, uuid_cols=True) < 12
            and eval_pairs
        ):
            for idx, (snap_id, rule_id) in enumerate(eval_pairs):
                tid = det_uuid(org, "demo-online-eval-task", idx)
                conn.execute(
                    text(
                        """
                        INSERT INTO harness.online_eval_task (
                            environment_id, organization_id, task_id, snapshot_id,
                            rule_id, rule_version, status, reserved_tokens, score,
                            candidate_id, created_at, completed_at
                        ) VALUES (
                            :env, :org, :tid, :snap_id, :rule_id, 1, 'Completed',
                            640, 1.0, :cand_id, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "tid": tid,
                        "snap_id": snap_id,
                        "rule_id": rule_id,
                        "cand_id": cand_ids[idx % len(cand_ids)] if cand_ids else None,
                        "now": now,
                    },
                )


def _seed_ontology(ctx: DemoSeedContext, refs: dict[str, Any], now: datetime) -> None:
    engine = ctx.engines["ontology"]
    data_engine = ctx.engines["data"]
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    app_ids: list[UUID] = refs["application_ids"]
    run_steps: list[tuple[UUID, UUID]] = refs["run_steps"]

    with data_engine.begin() as dconn:
        set_rls(dconn, env, org)
        inv_source_id = dconn.execute(
            text(
                "SELECT resource_id FROM data.source_connection "
                "WHERE environment_id = :env AND organization_id = :org "
                "AND status = 'NORMAL' AND validation_state = 'PASSED' LIMIT 1"
            ),
            {"env": str(env), "org": str(org)},
        ).scalar_one()

    with engine.begin() as conn:
        set_rls(conn, env, org)
        # 旧版 FR29 本体对象、关系、规则补齐至 ≥ 12
        legacy_objects = [
            ("store_branch", "医药直营门店", "store_id, store_name, region, manager_id, status"),
            ("pharma_sku", "药品商品主数据", "sku, product_name, spec, unit, rx_flag"),
            (
                "supplier_qual",
                "供应商资质档案",
                "supplier_id, supplier_name, license_no, valid_until",
            ),
            (
                "coldchain_probe",
                "冷链温控探头",
                "probe_id, store_id, min_temp, max_temp, calibrated_at",
            ),
            ("member_profile", "慢病会员档案", "member_id, region, consent_active, chronic_tags"),
            ("recall_batch", "质量召回批次", "recall_id, sku, batch_number, affected_qty"),
            ("rx_prescription", "处方审核单据", "rx_id, store_id, pharmacist_id, review_status"),
            ("replenish_plan", "门店智能补货计划", "plan_id, store_id, sku, recommended_qty"),
            ("support_ticket", "全渠道客服工单", "ticket_id, order_id, channel, status"),
            (
                "fulfillment_doc",
                "中心仓履约出库单",
                "doc_id, fulfillment_id, warehouse, shipped_qty",
            ),
            (
                "followup_record",
                "慢病随访记录",
                "followup_id, patient_name, consent_active, status",
            ),
        ]
        legacy_obj_ids: list[str] = list(
            conn.execute(
                text(
                    "SELECT object_id FROM ontology.object_definition "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": str(env), "org": str(org)},
            )
            .scalars()
            .all()
        )
        for idx, (ident, name, fields_text) in enumerate(legacy_objects):
            if len(legacy_obj_ids) >= 12:
                break
            oid = str(det_uuid(org, "demo-ont-legacy-obj", idx))
            defn = {
                "kind": "OBJECT_TYPE",
                "name": name,
                "identifier": ident,
                "permission": "object.read",
                "fields_text": fields_text,
            }
            conn.execute(
                text(
                    """
                    INSERT INTO ontology.object_definition (
                        environment_id, organization_id, object_id, version, name, kind,
                        identifier, fields_text, relation_endpoint, cardinality,
                        valid_from, valid_until, source_mapping, permission, status,
                        owner_id, owner_name, definition, validation_state,
                        created_at, updated_at, created_by
                    ) VALUES (
                        :env, :org, :oid, 1, :name, 'OBJECT_TYPE', :ident, :ftext,
                        'store -> warehouse', 'N:1', :now, NULL, 'ERP / WMS',
                        'object.read', 'Published', :actor, :oname, :defn, 'PASSED',
                        :now, :now, :actor
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": str(env),
                    "org": str(org),
                    "oid": oid,
                    "name": name,
                    "ident": ident,
                    "ftext": fields_text,
                    "now": now,
                    "actor": str(actor),
                    "oname": ctx.primary_actor_name,
                    "defn": json.dumps(defn, ensure_ascii=False),
                },
            )
            legacy_obj_ids.append(oid)

        if (
            count_rows(conn, "ontology", "object_relation", env, org) < 12
            and len(legacy_obj_ids) >= 2
        ):
            for idx in range(12):
                subj_id = legacy_obj_ids[idx % len(legacy_obj_ids)]
                obj_id = legacy_obj_ids[(idx + 1) % len(legacy_obj_ids)]
                conn.execute(
                    text(
                        """
                        INSERT INTO ontology.object_relation (
                            environment_id, organization_id, relation_id, subject_id,
                            object_id, relation_label, cardinality, constraint_text,
                            source_batch, status, valid_from, valid_until, created_at
                        ) VALUES (
                            :env, :org, :rid, :sid, :oid, :rlbl, '1:N',
                            '遵循组织和门店数据授权范围', 'BATCH-DEMO-202612', 'Active',
                            :now, NULL, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "rid": str(det_uuid(org, "demo-ont-rel", idx)),
                        "sid": subj_id,
                        "oid": obj_id,
                        "rlbl": f"关联关系 #{idx + 1:02d}",
                        "now": now,
                    },
                )

        if count_rows(conn, "ontology", "rule_definition", env, org) < 12:
            for idx in range(11):
                rid = str(det_uuid(org, "demo-ont-rule", idx))
                rname = f"RULE-PHARMA-{idx + 2:02d}"
                defn = {"kind": "COMPUTATION_RULE", "name": rname}
                conn.execute(
                    text(
                        """
                        INSERT INTO ontology.rule_definition (
                            environment_id, organization_id, rule_id, version, name,
                            kind, inputs_text, outputs_text, unit, subject, approval,
                            tool, unique_key, completion_state, description, status,
                            owner_id, owner_name, definition, validation_state,
                            created_at, updated_at, created_by
                        ) VALUES (
                            :env, :org, :rid, 1, :rname, 'COMPUTATION_RULE',
                            'current_stock, safety_stock, expiry_days',
                            'risk_level, action_suggestion', '盒', '医药业务规则',
                            '需要合规审批', 'TOOL-INV-STATUS', :ukey, 'Completed',
                            :desc, 'Published', :actor, :oname, :defn, 'PASSED',
                            :now, :now, :actor
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": str(env),
                        "org": str(org),
                        "rid": rid,
                        "rname": rname,
                        "ukey": f"rule_key_{idx + 2:02d}",
                        "desc": f"医药零售自动化核验规则 #{idx + 2:02d}",
                        "actor": str(actor),
                        "oname": ctx.primary_actor_name,
                        "defn": json.dumps(defn, ensure_ascii=False),
                        "now": now,
                    },
                )

        # V1.8.0 语义接口 ≥ 10
        iface_specs = [
            ("IColdChainAsset", "冷链温控资产", "probe_id", "uuid"),
            ("IGspQualifiedSupplier", "GSP合格供应商", "supplier_code", "string"),
            ("IPrescriptionAudit", "处方审核单据", "rx_id", "uuid"),
            ("IRecallTraceable", "质量召回可追溯体", "recall_code", "string"),
            ("IReplenishCandidate", "补货测算对象", "plan_code", "string"),
            ("IChronicPatientConsent", "慢病会员授权体", "member_code", "string"),
            ("IFulfillmentReceipt", "履约源单回执", "doc_number", "string"),
            ("IStoreMetricScope", "门店指标统计域", "store_code", "string"),
            ("ISupportOrderFact", "客服订单事实源", "order_number", "string"),
        ]
        for idx, (icode, iname, fname, ftype) in enumerate(iface_specs):
            conn.execute(
                text(
                    """
                    INSERT INTO ontology.semantic_interface (
                        environment_id, interface_id, code, name, required_fields, version
                    ) VALUES (:env, :iid, :code, :name, :rfields, 1)
                    ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "iid": det_uuid(org, "demo-ont-iface", idx),
                    "code": icode,
                    "name": iname,
                    "rfields": json.dumps(
                        [
                            {
                                "field_name": fname,
                                "data_type": ftype,
                                "unit": "-",
                                "is_primary_key": True,
                                "is_temporal": False,
                                "sensitivity_level": "PUBLIC",
                                "source_column": f"demo.{icode}.{fname}",
                            }
                        ],
                        ensure_ascii=False,
                    ),
                },
            )

        # V1.8.0 强类型对象 ≥ 12
        strong_types = list(
            conn.execute(
                text(
                    "SELECT object_type_id, code FROM ontology.strong_object_type "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )
        extra_strong_types = [
            ("ColdChainDevice", "冷链监测设备", "IColdChainAsset", "probe_id"),
            ("SupplierCert", "供应商GSP资质", "IGspQualifiedSupplier", "supplier_code"),
            ("PrescriptionOrder", "门诊审方单", "IPrescriptionAudit", "rx_id"),
            ("RecallExecution", "门店召回执行单", "IRecallTraceable", "recall_code"),
            ("ReplenishBatch", "补货批次计划", "IReplenishCandidate", "plan_code"),
        ]
        for idx, (ocode, oname, iface_code, pk_field) in enumerate(extra_strong_types):
            if len(strong_types) >= 12:
                break
            otid = det_uuid(org, "demo-ont-stype", idx)
            pschema = {
                "properties": [
                    {
                        "field_name": pk_field,
                        "data_type": "string",
                        "unit": "-",
                        "is_primary_key": True,
                        "is_temporal": False,
                        "sensitivity_level": "PUBLIC",
                        "source_column": f"demo.{ocode}.{pk_field}",
                    },
                    {
                        "field_name": "status",
                        "data_type": "string",
                        "unit": "-",
                        "is_primary_key": False,
                        "is_temporal": False,
                        "sensitivity_level": "PUBLIC",
                        "source_column": f"demo.{ocode}.status",
                    },
                    {
                        "field_name": "unit_cost",
                        "data_type": "decimal",
                        "unit": "元",
                        "is_primary_key": False,
                        "is_temporal": False,
                        "sensitivity_level": "CONFIDENTIAL",
                        "source_column": f"demo.{ocode}.unit_cost",
                    },
                ],
                "source_bindings": {},
            }
            conn.execute(
                text(
                    """
                    INSERT INTO ontology.strong_object_type (
                        environment_id, organization_id, object_type_id,
                        legacy_object_id, code, name, mode, revision, version,
                        implements_interfaces, properties_schema, status, created_at, updated_at
                    ) VALUES (
                        :env, :org, :otid, NULL, :code, :name,
                        'StrongTyped', 'v1', 1, :ifaces, :pschema, 'Published', :now, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "otid": otid,
                    "code": ocode,
                    "name": oname,
                    "ifaces": json.dumps([iface_code]),
                    "pschema": json.dumps(pschema, ensure_ascii=False),
                    "now": now,
                },
            )
        strong_types = list(
            conn.execute(
                text(
                    "SELECT object_type_id, code FROM ontology.strong_object_type "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )

        # 强类型连接 ≥ 12
        link_type_ids = list(
            conn.execute(
                text(
                    "SELECT link_type_id FROM ontology.strong_link_type "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )
        for idx in range(8):
            if len(link_type_ids) >= 12:
                break
            ltid = det_uuid(org, "demo-ont-slink", idx)
            src_ot = strong_types[idx % len(strong_types)][0]
            tgt_ot = strong_types[(idx + 1) % len(strong_types)][0]
            conn.execute(
                text(
                    """
                    INSERT INTO ontology.strong_link_type (
                        environment_id, organization_id, link_type_id, code,
                        source_object_type_id, target_object_type_id, cardinality,
                        version, status
                    ) VALUES (
                        :env, :org, :ltid, :code, :sot, :tot, 'ONE_TO_MANY', 1, 'Published'
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "ltid": ltid,
                    "code": f"DemoLinkType{idx + 1:02d}",
                    "sot": src_ot,
                    "tot": tgt_ot,
                },
            )
        link_type_ids = list(
            conn.execute(
                text(
                    "SELECT link_type_id FROM ontology.strong_link_type "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            )
            .scalars()
            .all()
        )

        # 动作类型 ≥ 10
        stock_batch_id = next(
            (ot for ot, code in strong_types if code == "StockBatch"), strong_types[0][0]
        )
        action_specs = [
            "ReleaseStockHold",
            "QuarantineColdChain",
            "ApproveReplenishBatch",
            "TriggerRecallStoreTask",
            "EscalateExpiryPromo",
            "FreezeSupplierOrder",
            "ConfirmPrescriptionAudit",
            "SyncStoreInventory",
            "ArchiveQualityCase",
        ]
        for idx, acode in enumerate(action_specs):
            conn.execute(
                text(
                    """
                    INSERT INTO ontology.action_type_definition (
                        environment_id, organization_id, action_type_id, code,
                        target_object_type_id, input_schema, requires_approval,
                        version, status
                    ) VALUES (
                        :env, :org, :atid, :code, :tot, :ischema, true, 1, 'Published'
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "atid": det_uuid(org, "demo-ont-atype", idx),
                    "code": acode,
                    "tot": strong_types[idx % len(strong_types)][0],
                    "ischema": json.dumps(
                        {
                            "type": "object",
                            "required": ["reason"],
                            "properties": {"reason": {"type": "string", "minLength": 1}},
                            "additionalProperties": False,
                        }
                    ),
                },
            )

        # 安全标密规则 ≥ 12
        if count_rows(conn, "ontology", "security_marking", env, org, uuid_cols=True) < 12:
            marking_targets = [
                ("PROPERTY", "StockBatch.batch_id", ["store-operator", "finance-auditor"]),
                ("PROPERTY", "ColdChainDevice.unit_cost", ["finance-auditor"]),
                ("PROPERTY", "SupplierCert.unit_cost", ["finance-auditor"]),
                ("PROPERTY", "PrescriptionOrder.unit_cost", ["finance-auditor"]),
                ("PROPERTY", "RecallExecution.unit_cost", ["finance-auditor"]),
                ("PROPERTY", "ReplenishBatch.unit_cost", ["finance-auditor"]),
                ("OBJECT", "SupplierCert", ["store-operator", "finance-auditor"]),
                ("OBJECT", "ColdChainDevice", ["store-operator", "finance-auditor"]),
                ("OBJECT", "PrescriptionOrder", ["store-operator", "finance-auditor"]),
                ("LINK", "StoreStockBatch", ["store-operator", "finance-auditor"]),
            ]
            for idx, (tscope, tref, roles) in enumerate(marking_targets):
                conn.execute(
                    text(
                        """
                        INSERT INTO ontology.security_marking (
                            environment_id, organization_id, marking_id, target_scope,
                            target_ref, allowed_roles, deny_policy, version
                        ) VALUES (
                            :env, :org, :mid, :tscope, :tref, :roles, 'REDACT_FIELD', 1
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "mid": det_uuid(org, "demo-ont-marking", idx),
                        "tscope": tscope,
                        "tref": tref,
                        "roles": json.dumps(roles),
                    },
                )

        # 源对象实例 ≥ 14（使用已有合法 store_a / store_b 范围，保证全部预览账号可见）
        logical_key = det_uuid(org, "inventory-exception-governance")
        store_a_id = det_uuid(logical_key, "store-a")
        store_b_id = det_uuid(logical_key, "store-b")
        existing_objs = list(
            conn.execute(
                text(
                    "SELECT object_id, source_version FROM ontology.source_object "
                    "WHERE environment_id = :env AND organization_id = :org AND valid_until IS NULL"
                ),
                {"env": env, "org": org},
            ).all()
        )
        for idx in range(12):
            if len(existing_objs) >= 14:
                break
            oid = det_uuid(org, "demo-ont-src-obj", idx)
            sid = store_a_id if idx % 2 == 0 else store_b_id
            props = {
                "batch_id": str(oid),
                "product_code": f"RX-DEMO-{idx + 101:03d}",
                "expires_on": "2027-09-30",
                "available_qty": str(45 + idx * 8),
                "unit_cost": f"{16 + idx}.50",
            }
            conn.execute(
                text(
                    """
                    INSERT INTO ontology.source_object (
                        environment_id, organization_id, object_id, object_type_id,
                        source_id, source_version, store_scope_id, legal_scope_id,
                        properties, valid_from, valid_until
                    ) VALUES (
                        :env, :org, :oid, :otid, :src_id, 1, :store_id, NULL,
                        :props, :vfrom, NULL
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "oid": oid,
                    "otid": stock_batch_id,
                    "src_id": inv_source_id,
                    "store_id": sid,
                    "props": json.dumps(props, ensure_ascii=False),
                    "vfrom": now - timedelta(minutes=10),
                },
            )
        existing_objs = list(
            conn.execute(
                text(
                    "SELECT object_id, source_version FROM ontology.source_object "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )

        # 对象链接实例 ≥ 12
        if (
            count_rows(conn, "ontology", "source_link", env, org, uuid_cols=True) < 12
            and len(existing_objs) >= 2
        ):
            ltid = link_type_ids[0]
            for idx in range(12):
                s_obj, s_ver = existing_objs[idx % len(existing_objs)]
                t_obj, t_ver = existing_objs[(idx + 1) % len(existing_objs)]
                conn.execute(
                    text(
                        """
                        INSERT INTO ontology.source_link (
                            environment_id, organization_id, source_object_id,
                            source_version, link_type_id, target_object_id, target_version
                        ) VALUES (:env, :org, :sobj, :sver, :ltid, :tobj, :tver)
                        ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "sobj": s_obj,
                        "sver": s_ver,
                        "ltid": ltid,
                        "tobj": t_obj,
                        "tver": t_ver,
                    },
                )

        # 血缘边 ≥ 10
        if count_rows(conn, "ontology", "lineage_edge", env, org, uuid_cols=True) < 10:
            for idx in range(10):
                conn.execute(
                    text(
                        """
                        INSERT INTO ontology.lineage_edge (
                            environment_id, organization_id, edge_id, upstream_kind,
                            upstream_id, upstream_revision, downstream_kind,
                            downstream_id, downstream_revision, revalidation_state,
                            blocked_at, revalidation_evaluation_id
                        ) VALUES (
                            :env, :org, :eid, 'ONTOLOGY', :uid, 'v1', 'APPLICATION',
                            :did, '1', :rstate, NULL, NULL
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "eid": det_uuid(org, "demo-ont-lineage", idx),
                        "uid": strong_types[idx % len(strong_types)][0],
                        "did": app_ids[idx % len(app_ids)],
                        "rstate": "VALID" if idx % 4 != 3 else "REVALIDATION_REQUIRED",
                    },
                )

        # 动作提案 ≥ 12（为主审批人和超管均生成至少 12 条，保证各自登录可见 ≥ 12 条）
        approvers = [actor]
        super_pid = ctx.preview_principals.get("senly.super")
        if super_pid and super_pid != actor:
            approvers.append(super_pid)
        for ap_idx, approver_id in enumerate(approvers):
            for idx in range(12):
                pid = det_uuid(org, "demo-ont-proposal", ap_idx, idx)
                rid, sid = run_steps[idx % len(run_steps)]
                target_obj = existing_objs[idx % len(existing_objs)][0]
                state = ["Staged", "RuleValidated", "Verified", "Rejected"][idx % 4]
                params = {"reason": f"门店临期批次治理调拨 #{idx + 1:02d}"}
                set_run_rls(conn, env, org, rid)
                conn.execute(
                    text(
                        """
                        INSERT INTO ontology.action_proposal (
                            environment_id, organization_id, proposal_id, run_id, step_id,
                            action_type_ref, target_object_id, staged_source_version,
                            current_source_version, business_key, params_digest, parameters,
                            precheck_status, state, approver_id, wait_id, cp03_action_id,
                            source_receipt_ref, decision_reason, version, created_at, updated_at
                        ) VALUES (
                            :env, :org, :pid, :rid, :sid, 'HoldStockBatch', :tobj, 1, 1,
                            :bkey, :pdig, :params, 'Passed', :state, :approver, NULL, NULL,
                            :sref, :dreason, 1, :now, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "pid": pid,
                        "rid": rid,
                        "sid": sid,
                        "tobj": target_obj,
                        "bkey": f"ont-prop-{ap_idx}-{idx + 1:04d}",
                        "pdig": _sha256_text(json.dumps(params, sort_keys=True)),
                        "params": json.dumps(params, ensure_ascii=False),
                        "state": state,
                        "approver": approver_id,
                        "sref": f"WMS-ONT-{idx + 1:04d}" if state == "Verified" else None,
                        "dreason": "已完成库存批次核对"
                        if state in ("Verified", "Rejected")
                        else None,
                        "now": now,
                    },
                )

    for subj in ("senly.governance", "senly.super", "senly.developer", "senly.employee"):
        ctx.grant_resources(
            subj,
            [
                (org, "ontology.role.store-operator"),
                (org, "ontology.role.finance-auditor"),
                (store_a_id, "ontology.store.read"),
                (store_b_id, "ontology.store.read"),
            ],
        )


def _seed_plugins(ctx: DemoSeedContext, refs: dict[str, Any], now: datetime) -> None:
    engine = ctx.engines["plugins"]
    env = ctx.environment_id
    org = ctx.organization_id
    actor = ctx.primary_actor_id
    reviewer = next(
        (p for p in ctx.preview_principals.values() if p != actor),
        det_uuid(org, "demo-distinct-reviewer"),
    )
    skill_revs: list[UUID] = refs["skill_revs"]
    mcp_service_ids: list[str] = refs["mcp_service_ids"]
    mcp_endpoint = ctx.mcp_endpoints[0] if ctx.mcp_endpoints else "https://localhost:54635/mcp"
    idp_endpoint = (
        ctx.idp_endpoints[0] if ctx.idp_endpoints else "https://localhost:54630/oauth2/token"
    )

    if not skill_revs:
        return

    plugin_specs = [
        (
            "pharma-rx-audit",
            "SIMULATED 处方安全核对插件",
            "StarterPack",
            "Published",
            "PLATFORM_ALL",
        ),
        (
            "coldchain-iot-watch",
            "SIMULATED 冷链温控监测插件",
            "StarterPack",
            "Published",
            "ORG_ONLY",
        ),
        (
            "supplier-gsp-check",
            "SIMULATED 供应商GSP资质核查",
            "OrgPrivate",
            "Published",
            "ORG_ONLY",
        ),
        (
            "recall-store-trace",
            "SIMULATED 质量召回门店追踪",
            "StarterPack",
            "Published",
            "PLATFORM_ALL",
        ),
        (
            "replenish-rule-pack",
            "SIMULATED 确定性补货规则包",
            "OrgPrivate",
            "Published",
            "ORG_ONLY",
        ),
        ("support-oms-lookup", "SIMULATED 客服订单事实速查", "OrgPrivate", "Published", "ORG_ONLY"),
        (
            "followup-chronic-care",
            "SIMULATED 慢病随访合规助手",
            "OrgPrivate",
            "Published",
            "ORG_ONLY",
        ),
        (
            "expiry-promo-advisor",
            "SIMULATED 近效期商品促销建议",
            "PendingReview",
            "ReviewPending",
            "ORG_ONLY",
        ),
        (
            "insurance-claim-check",
            "SIMULATED 医保结算异常核对",
            "PendingReview",
            "ReviewPending",
            "ORG_ONLY",
        ),
        ("store-patrol-checklist", "SIMULATED 门店开闭店巡检包", "OrgPrivate", "Draft", "ORG_ONLY"),
        (
            "pos-daily-reconcile",
            "SIMULATED POS日结对账脚本包",
            "OrgPrivate",
            "ScanFailed",
            "ORG_ONLY",
        ),
    ]

    assets_engine = ctx.engines["assets"]
    with assets_engine.begin() as aconn:
        set_rls(aconn, env, org)
        skill_rows = aconn.execute(
            text(
                "SELECT asset_revision_id, checksum FROM assets.revision "
                "WHERE environment_id = :env AND organization_id = :org "
                "AND kind = 'SKILL' AND status = 'Published'"
            ),
            {"env": env, "org": org},
        ).all()
    if not skill_rows:
        return

    with engine.begin() as conn:
        set_rls(conn, env, org)
        existing_pkgs = list(
            conn.execute(
                text(
                    "SELECT plugin_id, plugin_code, status FROM plugins.plugin_package "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )
        published_plugin_ids: list[UUID] = [
            row[0] for row in existing_pkgs if row[2] == "Published"
        ]
        all_plugin_ids: list[UUID] = [row[0] for row in existing_pkgs]

        for idx, (pcode, pname, cat, status, vscope) in enumerate(plugin_specs):
            if len(all_plugin_ids) >= 12:
                break
            skill_rev_id, skill_checksum = skill_rows[idx % len(skill_rows)]
            pkg_id = det_uuid(org, "demo-plugin-pkg", idx)
            manifest_inner = {
                "plugin_code": pcode,
                "version": "1.0.0",
                "entrypoint": "SKILL.md",
                "skill_refs": [str(skill_rev_id)],
                "mcp_tool_refs": ["inventory_status"],
                "context_profile_ref": str(det_uuid(org, "demo-skill-ctx", idx)),
                "ontology_deps": ["starter-pharma-inventory@1.0.0"],
                "outbound_allowlist": [mcp_endpoint],
            }
            unsigned_values = {
                "name": pname,
                "category": cat,
                "visibility_scope": vscope,
                "position_ids": [],
                "materials_digest": _sha256_text(f"materials-{pcode}"),
                "manifest": manifest_inner,
            }
            pkg_identity = PackageIdentity(env, org, skill_rev_id, skill_checksum)
            digest, signature = sign_package(ctx.plugin_signing_key, pkg_identity, unsigned_values)
            manifest_json = {
                **unsigned_values,
                "manifest": {**manifest_inner, "rfc8785_digest": digest},
            }
            conn.execute(
                text(
                    """
                    INSERT INTO plugins.plugin_package (
                        environment_id, organization_id, plugin_id, plugin_code,
                        category, name, plugin_version, status, visibility_scope,
                        manifest_json, asset_revision_id, rfc8785_digest, signature,
                        submitted_by, reviewed_by, version, created_at
                    ) VALUES (
                        :env, :org, :pid, :pcode, :cat, :pname, '1.0.0', :status,
                        :vscope, :mjson, :srev, :dig, :sig, :actor, :rby, 1, :now
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "pid": pkg_id,
                    "pcode": pcode,
                    "cat": cat,
                    "pname": pname,
                    "status": status,
                    "vscope": vscope,
                    "mjson": json.dumps(manifest_json, ensure_ascii=False),
                    "srev": skill_rev_id,
                    "dig": digest,
                    "sig": signature,
                    "actor": actor,
                    "rby": reviewer if status == "Published" else None,
                    "now": now,
                },
            )
        existing_pkgs = list(
            conn.execute(
                text(
                    "SELECT plugin_id, plugin_code, status FROM plugins.plugin_package "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )
        published_plugin_ids = [row[0] for row in existing_pkgs if row[2] == "Published"]
        all_plugin_ids = [row[0] for row in existing_pkgs]

        if count_rows(conn, "plugins", "plugin_scan_issue", env, org, uuid_cols=True) < 12:
            rule_codes = [
                ("SCHEMA_STRICT_OBJECT", "PASS"),
                ("ENTRYPOINT_SKILL_MD", "PASS"),
                ("ALLOWLIST_VIOLATION", "PASS"),
                ("TOOL_DESC_INJECTION", "PASS"),
                ("FORBIDDEN_SHELL_SQL_HTTP", "BLOCKING"),
            ]
            for idx in range(12):
                rc, sev = rule_codes[idx % len(rule_codes)]
                conn.execute(
                    text(
                        """
                        INSERT INTO plugins.plugin_scan_issue (
                            environment_id, organization_id, issue_id, plugin_id,
                            rule_code, severity, target_path, detail, fixed
                        ) VALUES (
                            :env, :org, :iid, :pid, :rc, :sev, 'SKILL.md', :detail, :fixed
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "iid": det_uuid(org, "demo-plugin-scan", idx),
                        "pid": all_plugin_ids[idx % len(all_plugin_ids)],
                        "rc": rc,
                        "sev": sev,
                        "detail": "静态安全与Schema约束核验通过"
                        if sev == "PASS"
                        else "发现未登记出站调用声明，需修正清单",
                        "fixed": sev == "PASS",
                    },
                )

        if count_rows(conn, "plugins", "credential_broker_binding", env, org, uuid_cols=True) < 10:
            for idx, pid in enumerate(published_plugin_ids[:10]):
                bid = det_uuid(org, "demo-plugin-cred", idx)
                cipher = ctx.plugin_vault.seal(env, org, bid, f"sim-secret-token-{idx + 1:04d}")
                conn.execute(
                    text(
                        """
                        INSERT INTO plugins.credential_broker_binding (
                            environment_id, organization_id, binding_id, plugin_id,
                            token_endpoint, delegated_scopes, client_id,
                            client_secret_cipher, secret_mask, kms_key_ref,
                            version, updated_at
                        ) VALUES (
                            :env, :org, :bid, :pid, :ep, '["mcp.read", "mcp.write"]'::jsonb,
                            :cid, :cipher, 'sec_••••****', :kms, 1, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "bid": bid,
                        "pid": pid,
                        "ep": idp_endpoint,
                        "cid": f"senly-demo-plugin-{idx + 1:02d}",
                        "cipher": cipher,
                        "kms": ctx.plugin_kms_key_ref,
                        "now": now,
                    },
                )

        existing_installs = list(
            conn.execute(
                text(
                    "SELECT installation_id, state FROM plugins.plugin_installation "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )
        drift_install_ids: list[UUID] = []
        for idx, pid in enumerate(published_plugin_ids):
            if len(existing_installs) >= 10:
                break
            iid = det_uuid(org, "demo-plugin-install", idx)
            # 不挂 drift 基线的安装保持 Active；漂移基线设为 DriftBlocked，避免后台自动改写状态
            state = "Active" if idx < 2 else "DriftBlocked"
            conn.execute(
                text(
                    """
                    INSERT INTO plugins.plugin_installation (
                        environment_id, organization_id, installation_id, plugin_id,
                        plugin_version, canary_pct, state, rollback_version,
                        credential_binding_id, version, updated_at, application_id
                    ) VALUES (
                        :env, :org, :iid, :pid, '1.0.0', 100, :state, NULL,
                        NULL, 1, :now, NULL
                    ) ON CONFLICT DO NOTHING
                    """
                ),
                {"env": env, "org": org, "iid": iid, "pid": pid, "state": state, "now": now},
            )

        existing_installs = list(
            conn.execute(
                text(
                    "SELECT installation_id, state FROM plugins.plugin_installation "
                    "WHERE environment_id = :env AND organization_id = :org"
                ),
                {"env": env, "org": org},
            ).all()
        )
        drift_install_ids = [r[0] for r in existing_installs if r[1] == "DriftBlocked"] or [
            r[0] for r in existing_installs
        ]

        existing_baselines = count_rows(
            conn, "plugins", "mcp_reviewed_baseline", env, org, uuid_cols=True
        )
        for idx, sid in enumerate(mcp_service_ids):
            if existing_baselines >= 10:
                break
            exists = conn.execute(
                text(
                    "SELECT 1 FROM plugins.mcp_reviewed_baseline "
                    "WHERE environment_id = :env AND organization_id = :org "
                    "AND mcp_service_id = :sid"
                ),
                {"env": env, "org": org, "sid": sid},
            ).scalar_one_or_none()
            if exists:
                continue
            iid = drift_install_ids[idx % len(drift_install_ids)]
            snap = {
                "tools": [
                    {
                        "name": f"demo_mcp_cap_{idx + 1:02d}",
                        "endpoint": mcp_endpoint,
                        "description": "SIMULATED MCP 能力基线快照",
                        "input_schema": {
                            "type": "object",
                            "properties": {"id": {"type": "string"}},
                        },
                        "output_schema": {
                            "type": "object",
                            "properties": {"ok": {"type": "boolean"}},
                        },
                    }
                ]
            }
            conn.execute(
                text(
                    """
                    INSERT INTO plugins.mcp_reviewed_baseline (
                        environment_id, organization_id, mcp_service_id,
                        installation_id, snapshot, reviewed_by, reviewed_at
                    ) VALUES (:env, :org, :sid, :iid, :snap, :actor, :now)
                    ON CONFLICT DO NOTHING
                    """
                ),
                {
                    "env": env,
                    "org": org,
                    "sid": sid,
                    "iid": iid,
                    "snap": json.dumps(snap, ensure_ascii=False),
                    "actor": actor,
                    "now": now,
                },
            )
            existing_baselines += 1

        if (
            count_rows(conn, "plugins", "mcp_drift_record", env, org, uuid_cols=True) < 12
            and mcp_service_ids
        ):
            drift_kinds = [
                ("TOOL_ADDED_REMOVED", "add", "/tools/2", "远端新增未审核工具声明"),
                ("SCHEMA_CHANGED", "mod", "/tools/0/input_schema", "输入参数必填字段发生变化"),
                (
                    "DESCRIPTION_TAMPERED",
                    "mod",
                    "/tools/0/description",
                    "工具描述文本与审核基线不符",
                ),
            ]
            statuses = ["DriftBlocked", "Active", "EmergencyDisabled"]
            for idx in range(12):
                dkind, ctype, dpath, ddetail = drift_kinds[idx % len(drift_kinds)]
                sid = mcp_service_ids[idx % len(mcp_service_ids)]
                iid = drift_install_ids[idx % len(drift_install_ids)]
                conn.execute(
                    text(
                        """
                        INSERT INTO plugins.mcp_drift_record (
                            environment_id, organization_id, drift_id, installation_id,
                            mcp_service_id, mcp_service_name, drift_kind,
                            baseline_digest, remote_digest, diffs_json, status, detected_at
                        ) VALUES (
                            :env, :org, :did, :iid, :sid, :sname,
                            :dkind, :bdig, :rdig, :diffs, :status, :now
                        ) ON CONFLICT DO NOTHING
                        """
                    ),
                    {
                        "env": env,
                        "org": org,
                        "did": det_uuid(org, "demo-mcp-drift", idx),
                        "iid": iid,
                        "sid": sid,
                        "sname": f"SIMULATED 业务集成 MCP #{(idx % len(mcp_service_ids)) + 1:02d}",
                        "dkind": dkind,
                        "bdig": _sha256_text(f"base-{idx}"),
                        "rdig": _sha256_text(f"remote-{idx}"),
                        "diffs": json.dumps(
                            [{"change_type": ctype, "path": dpath, "detail": ddetail}],
                            ensure_ascii=False,
                        ),
                        "status": statuses[idx % len(statuses)],
                        "now": now,
                    },
                )

    pkg_perms: list[tuple[UUID, str]] = []
    for pid in all_plugin_ids:
        pkg_perms.extend(
            [
                (pid, "plugin.package.inspect"),
                (pid, "plugin.package.scan"),
                (pid, "plugin.package.approve"),
                (pid, "plugin.installation.write"),
                (pid, "plugin.credential.write"),
                (pid, "plugin.credential.test"),
            ]
        )
    for subj in ("senly.governance", "senly.super", "senly.developer"):
        ctx.grant_resources(subj, pkg_perms)


def seed_governance_v18(ctx: DemoSeedContext, refs: dict[str, Any]) -> None:
    now = datetime.now(UTC)
    _seed_harness(ctx, refs, now)
    _seed_ontology(ctx, refs, now)
    _seed_plugins(ctx, refs, now)
