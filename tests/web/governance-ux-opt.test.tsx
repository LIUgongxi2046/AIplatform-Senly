import React from "react";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { context, installFetch, props, renderPage } from "./opportunities-harness.tsx";

registerHooks({
  load(url, ctx, nextLoad) {
    if (url.endsWith(".csv?raw") || url.endsWith(".csv")) {
      const filePath = fileURLToPath(new URL(url.replace(/\?raw$/, "")));
      return {
        format: "module",
        shortCircuit: true,
        source: `export default ${JSON.stringify(readFileSync(filePath, "utf8"))}`,
      };
    }
    return nextLoad(url, ctx);
  },
});

const { fireEvent, render, screen, waitFor } = await import("@testing-library/react");
const { QueryClient, QueryClientProvider } = await import("@tanstack/react-query");
const { MemoryRouter } = await import("react-router");
const { InstallationsPage, DriftPage } = await import("../../apps/web/src/features/plugins/PluginPages");
const { ActionProposalsPage } = await import("../../apps/web/src/features/ontology/ActionProposalsPage");
const { default: ProfilesPage } = await import("../../apps/web/src/features/harness/ProfilesPage");

const ENV_ID = "22222222-2222-4222-8222-222222222222";
const ORG_ID = "33333333-3333-4333-8333-333333333333";
const ORG_B = "33333333-3333-4333-8333-333333333339";
const ACTOR_ID = "11111111-1111-4111-8111-111111111111";

function uuid(n: number): string {
  return `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
}

test("UX1 & UX2: T17 组织停用移至组织操作区，T18 按安装定位且不回退首条", async () => {
  const pkg1 = uuid(101);
  const inst1 = uuid(201);
  const inst2 = uuid(202);
  const drift2a = uuid(301);
  const drift2b = uuid(302);
  const sandboxId = uuid(401);
  assert.ok(sandboxId);

  let failImpact = false;
  const calls = installFetch((call) => {
    if (call.path === "/api/v1/plugins/market") {
      return {
        body: [{
          plugin_id: pkg1, environment_id: ENV_ID, organization_id: ORG_ID,
          category: "OrgPrivate", name: "库存插件", status: "Published",
          visibility_scope: "ORG_ONLY",
          manifest: {
            plugin_code: "inv-plugin", version: "1.0.0", entrypoint: "SKILL.md",
            skill_refs: ["inv:1"], mcp_tool_refs: ["inventory_status"],
            context_profile_ref: "ctx:1", ontology_deps: ["StockBatch:1"],
            outbound_allowlist: ["https://wms.senly.test/mcp"],
            rfc8785_digest: "a".repeat(64),
          },
          signature: "sig", submitted_by: ACTOR_ID, reviewed_by: uuid(999), version: "1",
        }],
      };
    }
    if (call.path === "/api/v1/plugins/installations") {
      return {
        body: {
          circuit_version: "1",
          receipt: null,
          installations: [
            {
              installation_id: inst1, environment_id: ENV_ID, organization_id: ORG_ID,
              plugin_id: pkg1, plugin_version: "1.0.0", canary_pct: 100, state: "Active",
              rollback_version: null, credential_binding_id: null, version: "1",
            },
            {
              installation_id: inst2, environment_id: ENV_ID, organization_id: ORG_ID,
              plugin_id: pkg1, plugin_version: "1.0.0", canary_pct: 100, state: "DriftBlocked",
              rollback_version: null, credential_binding_id: null, version: "2",
            },
          ],
        },
      };
    }
    if (call.path === "/api/v1/plugins/emergency-disable/impact") {
      if (failImpact) return { status: 503, body: { code: "IMPACT_UNAVAILABLE" } };
      return {
        body: {
          organization_id: ORG_ID, organization_name: "华南医药运营组织",
          active_installation_count: 1, counted_at: "2026-12-08T01:00:00Z",
          circuit_version: "1", receipt: null,
        },
      };
    }
    if (call.path === "/api/v1/plugins/emergency-disable" && call.method === "POST") {
      return {
        body: {
          receipt_id: uuid(501), audit_event_id: uuid(502), actor_id: ACTOR_ID,
          scope: "ORGANIZATION", reason: "核查停用", disabled_at: "2026-12-08T01:01:00Z",
        },
      };
    }
    if (call.path.startsWith("/api/v1/plugins/mcp-drifts")) {
      return {
        body: [
          {
            drift_id: drift2a, environment_id: ENV_ID, organization_id: ORG_ID,
            installation_id: inst2, mcp_service_id: "svc-a", mcp_service_name: "仓储服务甲",
            drift_kind: "SCHEMA_CHANGED", baseline_digest: "b".repeat(64),
            remote_digest: "c".repeat(64),
            diffs: [{ change_type: "mod", path: "/tools/a", detail: "字段变更" }],
            status: "DriftBlocked", detected_at: "2026-12-08T00:10:00Z",
          },
          {
            drift_id: drift2b, environment_id: ENV_ID, organization_id: ORG_ID,
            installation_id: inst2, mcp_service_id: "svc-b", mcp_service_name: "仓储服务乙",
            drift_kind: "DESCRIPTION_TAMPERED", baseline_digest: "d".repeat(64),
            remote_digest: "e".repeat(64),
            diffs: [{ change_type: "mod", path: "/tools/b", detail: "描述变更" }],
            status: "DriftBlocked", detected_at: "2026-12-08T00:20:00Z",
          },
        ],
      };
    }
    return undefined;
  });

  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/T17"]}>{children}</MemoryRouter>
    </QueryClientProvider>
  );
  const { rerender, unmount } = render(<InstallationsPage {...props("", "governance")} />, { wrapper });
  await waitFor(() => assert.ok(screen.getByRole("button", { name: "停用本组织全部插件调用" })));
  assert.equal(screen.queryByRole("button", { name: "单组织停用" }), null);
  const driftLink = screen.getByRole("link", { name: "查看阻断" });
  assert.equal(driftLink.getAttribute("href"), `/T18?installation_id=${inst2}`);

  fireEvent.click(screen.getByRole("button", { name: "停用本组织全部插件调用" }));
  await waitFor(() => assert.ok(screen.getByText("华南医药运营组织")));
  assert.ok(screen.getByText("1 个"));
  assert.ok(screen.getByText("确认后，本组织不能发起新的插件调用。"));
  fireEvent.click(screen.getByRole("button", { name: "关闭" }));
  assert.equal(calls.some((c) => c.path === "/api/v1/plugins/emergency-disable"), false);

  // Switch organization clears dialog
  fireEvent.click(screen.getByRole("button", { name: "停用本组织全部插件调用" }));
  await waitFor(() => assert.ok(screen.getByRole("dialog")));
  rerender(<InstallationsPage {...{ ...props("", "governance"), context: { ...context(), organization_id: ORG_B } }} />);
  await waitFor(() => assert.equal(screen.queryByRole("dialog"), null));

  // Impact failure fallback keeps disable capability
  failImpact = true;
  rerender(<InstallationsPage {...props("", "governance")} />);
  await waitFor(() => assert.ok(screen.getByRole("button", { name: "停用本组织全部插件调用" })));
  fireEvent.click(screen.getByRole("button", { name: "停用本组织全部插件调用" }));
  await waitFor(() => assert.ok(screen.getByText("影响数量暂不可用")));
  fireEvent.change(screen.getByLabelText("停用原因"), { target: { value: "应急组织停用" } });
  fireEvent.click(screen.getByLabelText("确认影响范围"));
  fireEvent.click(screen.getByRole("button", { name: "确认停用" }));
  await waitFor(() => assert.ok(calls.some((c) => c.path === "/api/v1/plugins/emergency-disable")));
  unmount();

  // T18 multi-record selection & missing record isolation
  await renderPage(<DriftPage {...props(`installation_id=${inst2}`, "governance")} />, `/T18?installation_id=${inst2}`);
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "选择待重审的 MCP 阻断记录" })));
  assert.equal(screen.queryByRole("button", { name: "签核当前发现并恢复" }), null);
  fireEvent.click(screen.getAllByRole("button", { name: "选择记录" })[1]!);
  await waitFor(() => assert.ok(screen.getByText("仓储服务乙")));
  assert.ok(screen.getByRole("button", { name: "维持阻断并吊销" }));

  await renderPage(
    <DriftPage {...props(`installation_id=${inst2}&record=${uuid(999)}`, "governance")} />,
    `/T18?installation_id=${inst2}&record=${uuid(999)}`,
  );
  await waitFor(() => assert.ok(screen.getByRole("heading", { name: "当前阻断记录不可处理" })));
  assert.equal(screen.queryByRole("button", { name: "维持阻断并吊销" }), null);
});

test("UX3: N20 顶部业务后果、按钮同步、失败不推算与 Unknown 核查", async () => {
  const prop1 = uuid(601);
  const prop2 = uuid(602);
  const prop3 = uuid(603);
  const run1 = uuid(701);
  const batch1 = uuid(801);
  const batch2 = uuid(802);
  let failDetail = false;
  let queryCalls = 0;

  const baseProposal = (id: string, target: string, state: string, staged: string, current: string) => ({
    proposal_id: id, environment_id: ENV_ID, organization_id: ORG_ID,
    run_id: run1, step_id: uuid(702), action_type_ref: "HoldStockBatch",
    target_object_id: target, staged_source_version: staged, current_source_version: current,
    business_key: `bk-${id}`, params_digest: "f".repeat(64),
    parameters: { reason: "近效期暂扣" }, precheck_status: "Passed",
    state, approver_id: ACTOR_ID, wait_id: uuid(703),
    cp03_action_id: state === "Unknown" ? uuid(704) : null,
    source_receipt_ref: null, version: "1",
    created_at: "2026-12-08T00:00:00Z", updated_at: "2026-12-08T00:00:00Z",
  });
  const list = [
    baseProposal(prop1, batch1, "ApprovalPending", "1", "1"),
    baseProposal(prop2, batch2, "Unknown", "1", "1"),
    baseProposal(prop3, batch1, "ApprovalPending", "1", "2"),
  ];

  installFetch((call) => {
    if (call.path === "/api/v1/session") {
      return {
        body: {
          principal: { principal_id: ACTOR_ID, kind: "EMPLOYEE", display_name: "门店店长", status: "Active" },
          memberships: [], capabilities: [], policy_version: "1", current_scope: null,
        },
      };
    }
    if (call.path === `/api/v1/runs/${run1}/snapshot`) {
      return {
        body: {
          run: {
            run_id: run1, environment_id: ENV_ID, organization_id: ORG_ID,
            initiator_id: ACTOR_ID, manifest_id: uuid(705), version: "2",
            resumed_from_run_id: null, execution_state: "Succeeded",
            business_state: { authority: "NOT_APPLICABLE", object_id: null, state: null, version: null, evidence_refs: [], not_applicable_reason: "SIMULATED" },
            metering_state: "Pending", audit_state: "Pending", snapshot_sequence: "1",
            cursor: "c1", created_at: "2026-12-08T00:00:00Z", deadline_at: "2026-12-08T01:00:00Z",
          },
          resources: [],
        },
      };
    }
    if (call.path === "/api/v1/ontology/proposals") return { body: list };
    if (call.path === `/api/v1/ontology/proposals/${prop1}`) {
      if (failDetail) return { status: 503, body: { code: "DETAIL_UNAVAILABLE" } };
      return {
        body: {
          proposal: list[0], decision_reason: null,
          business_summary: {
            action_code: "HoldStockBatch", action_label: "暂扣库存批次",
            approve_button_label: "批准暂扣此批次",
            object_type_code: "StockBatch", object_type_name: "库存批次",
            target_object_id: batch1, store_display: "广州天河店",
            batch_display: `RX-AMOX-500 · ${batch1}`,
            scope_description: "按提案范围暂扣此批次（提案参数未指定部分数量）",
            quantity: null, unit: null,
            visible_fields: [{ field: "available_qty", label: "当前可用库存", value: "120", unit: "盒" }],
            redacted_fields: ["unit_cost"], missing_fields: [],
            expected_impact: "批准后将经 CP03 向源系统提交库存暂扣指令。",
            object_access: "AVAILABLE",
          },
        },
      };
    }
    if (call.path === `/api/v1/ontology/proposals/${prop2}`) {
      return {
        body: {
          proposal: list[1], decision_reason: null,
          business_summary: {
            action_code: "HoldStockBatch", action_label: "暂扣库存批次",
            approve_button_label: "批准暂扣此批次",
            object_type_code: "StockBatch", object_type_name: "库存批次",
            target_object_id: batch2, store_display: "深圳南山店",
            batch_display: `RX-CEF-250 · ${batch2}`,
            scope_description: "按提案范围暂扣此批次（提案参数未指定部分数量）",
            quantity: null, unit: null, visible_fields: [], redacted_fields: ["unit_cost", "available_qty"],
            missing_fields: ["门店名称"], expected_impact: "等待只读核查源单据回执。",
            object_access: "AVAILABLE",
          },
        },
      };
    }
    if (call.path === `/api/v1/ontology/proposals/${prop3}`) {
      return {
        body: {
          proposal: list[2], decision_reason: null,
          business_summary: {
            action_code: "HoldStockBatch", action_label: "暂扣库存批次",
            approve_button_label: "批准暂扣此批次",
            object_type_code: "StockBatch", object_type_name: "库存批次",
            target_object_id: batch1, store_display: "广州天河店",
            batch_display: `RX-AMOX-500 · ${batch1}`,
            scope_description: "按提案范围暂扣此批次（提案参数未指定部分数量）",
            quantity: null, unit: null, visible_fields: [], redacted_fields: [],
            missing_fields: [], expected_impact: "版本已漂移。", object_access: "AVAILABLE",
          },
        },
      };
    }
    if (call.path === `/api/v1/ontology/proposals/${prop2}/query-action` && call.method === "POST") {
      queryCalls += 1;
      return { body: list[1] };
    }
    return undefined;
  });

  await renderPage(
    <ActionProposalsPage {...props("", "employee")} />, "/N20",
  );
  await waitFor(() => assert.ok(screen.getByRole("button", { name: "批准暂扣此批次" })));
  assert.ok(screen.getByText(/广州天河店/));
  assert.ok(screen.getByText(/120 盒/));
  assert.ok(screen.getByText(/受当前岗位字段权限限制已隐藏：unit_cost/));

  // Switch to Unknown proposal -> shows 核查原单据
  fireEvent.click(screen.getByRole("button", { name: prop2 }));
  await waitFor(() => assert.ok(screen.getByRole("button", { name: "核查原单据" })));
  await waitFor(() => assert.ok(screen.getByText(/深圳南山店/)));
  fireEvent.click(screen.getByRole("button", { name: "核查原单据" }));
  await waitFor(() => assert.equal(queryCalls, 1));

  // Switch to drifted proposal -> approve blocked
  fireEvent.click(screen.getByRole("button", { name: prop3 }));
  await waitFor(() => assert.ok(screen.getByText(/源版本已更新/)));
  await waitFor(() => assert.ok(screen.getByRole("button", { name: "批准暂扣此批次" })));
  assert.equal((screen.getByRole("button", { name: "批准暂扣此批次" }) as HTMLButtonElement).disabled, true);

  // Detail read failure does not extrapolate
  failDetail = true;
  fireEvent.click(screen.getByRole("button", { name: prop1 }));
  await waitFor(() => assert.ok(screen.getByText("业务后果读取失败，不推算数量、单位或库存结果。")));
  assert.ok(screen.getByRole("button", { name: "重新读取" }));
});

test("UX4: J09 离线评估检索、失败重试与直接展示已评估应用绑定", async () => {
  const profileDraft = uuid(901);
  const profilePublished = uuid(902);
  const sandboxId = uuid(903);
  const appA = uuid(904);
  const appB = uuid(905);
  const evalA = uuid(906);
  const evalB = uuid(907);
  let failEvalList = true;

  const calls = installFetch((call) => {
    if (call.path === "/api/v1/harness/profiles") {
      return {
        body: [
          {
            profile_id: profileDraft, environment_id: ENV_ID, organization_id: ORG_ID,
            code: "hp-draft", name: "草稿配置", revision: "v2", version: "1",
            status: "Draft", offline_gate_status: "Pending", canary_pct: 0,
            max_turns: 6, max_tool_calls: 12, max_wall_sec: 300, no_progress_limit: 2,
            context_token_budget: 32000, sandbox_profile_id: sandboxId, hook_policy_ids: [],
            bound_application_count: 0, created_by: uuid(999),
            created_at: "2026-12-08T00:00:00Z", updated_at: "2026-12-08T00:00:00Z",
          },
          {
            profile_id: profilePublished, environment_id: ENV_ID, organization_id: ORG_ID,
            code: "hp-pub", name: "待绑定配置", revision: "v1", version: "2",
            status: "Published", offline_gate_status: "Passed", canary_pct: 0,
            max_turns: 6, max_tool_calls: 12, max_wall_sec: 300, no_progress_limit: 2,
            context_token_budget: 32000, sandbox_profile_id: sandboxId, hook_policy_ids: [],
            bound_application_count: 0, created_by: uuid(999),
            created_at: "2026-12-08T00:00:00Z", updated_at: "2026-12-08T00:00:00Z",
          },
        ],
      };
    }
    if (call.path === "/api/v1/harness/sandboxes") {
      return {
        body: [{
          sandbox_profile_id: sandboxId, environment_id: ENV_ID, code: "sbx-1",
          runtime_kind: "OSS07_GVISOR_PY312", image_digest: "1".repeat(64),
          cpu_millicores: 500, memory_mib: 512, network_policy: "EGRESS_DENY",
          timeout_sec: 60, enabled: true,
        }],
      };
    }
    if (call.path.startsWith("/api/v1/harness/offline-evaluations")) {
      if (failEvalList) return { status: 503, body: { code: "EVAL_READ_ERROR" } };
      const q = new URLSearchParams(call.path.split("?")[1] ?? "").get("q") ?? "";
      const all = [
        {
          evaluation_id: evalA, application_id: appA, application_name: "库存异常处置助手",
          application_revision: "1", verdict: "Passed", gate_eligible: true,
          completed_at: "2026-12-08T01:00:00Z",
        },
        {
          evaluation_id: evalB, application_id: appB, application_name: "库存异常巡检助手",
          application_revision: "2", verdict: "Failed", gate_eligible: false,
          completed_at: "2026-12-08T00:30:00Z",
        },
      ];
      const needle = q.toLowerCase();
      return {
        body: needle ? all.filter((i) => i.application_name.toLowerCase().includes(needle) || i.evaluation_id.includes(needle)) : all,
      };
    }
    if (call.path === `/api/v1/harness/profiles/${profilePublished}/binding-target`) {
      return {
        body: {
          profile_id: profilePublished, profile_code: "hp-pub", profile_revision: "v1",
          offline_evaluation_id: evalA, application_id: appA,
          application_name: "库存异常处置助手", application_revision: "1",
          verdict: "Passed", completed_at: "2026-12-08T01:00:00Z",
          authority_revoked: false, current_binding: null,
        },
      };
    }
    if (call.path === `/api/v1/harness/profiles/${profilePublished}/bind` && call.method === "POST") {
      return {
        body: {
          profile_id: profilePublished, environment_id: ENV_ID, organization_id: ORG_ID,
          code: "hp-pub", name: "待绑定配置", revision: "v1", version: "3",
          status: "Active", offline_gate_status: "Passed", canary_pct: 0,
          max_turns: 6, max_tool_calls: 12, max_wall_sec: 300, no_progress_limit: 2,
          context_token_budget: 32000, sandbox_profile_id: sandboxId, hook_policy_ids: [],
          bound_application_count: 1, created_by: uuid(999),
          created_at: "2026-12-08T00:00:00Z", updated_at: "2026-12-08T00:00:00Z",
        },
      };
    }
    return undefined;
  });

  await renderPage(
    <ProfilesPage {...props("", "governance")} />, "/J09",
  );
  await waitFor(() => assert.ok(screen.getByRole("button", { name: "重新读取" })));
  failEvalList = false;
  fireEvent.click(screen.getByRole("button", { name: "重新读取" }));
  await waitFor(() => assert.ok(screen.getByText("库存异常处置助手")));
  assert.ok(screen.getByText("库存异常巡检助手"));

  fireEvent.change(screen.getByLabelText("检索离线评估"), { target: { value: "不存在" } });
  await waitFor(() => assert.ok(screen.getByText("未检索到可用离线评估")));

  fireEvent.change(screen.getByLabelText("检索离线评估"), { target: { value: evalA } });
  await waitFor(() => assert.ok(screen.getByDisplayValue(evalA)));

  // Switch to Published profile -> shows evaluated application & binds without manual ID input
  fireEvent.click(screen.getByRole("button", { name: "hp-pub · 待绑定配置" }));
  await waitFor(() => assert.ok(screen.getByText(/库存异常处置助手/)));
  fireEvent.click(screen.getByRole("button", { name: "确认绑定应用" }));
  await waitFor(() => assert.ok(calls.some((c) =>
    c.path === `/api/v1/harness/profiles/${profilePublished}/bind`
    && (c.body as { application_id?: string }).application_id === appA,
  )));
});
