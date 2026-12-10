import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import test, { afterEach } from "node:test";
import { fileURLToPath } from "node:url";
import React from "react";
import { installFetch, props, renderPage } from "./opportunities-harness.tsx";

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
    if (url.endsWith(".css")) {
      return { format: "module", shortCircuit: true, source: "export {};" };
    }
    if (url.includes("?url")) {
      return { format: "module", shortCircuit: true, source: `export default ${JSON.stringify(url)};` };
    }
    return nextLoad(url, ctx);
  },
});

const { cleanup, fireEvent, screen, waitFor, within } = await import("@testing-library/react");
const { StrongTypesPage } = await import("../../apps/web/src/features/ontology/StrongTypesPage");
const { SecurityMarkingsPage } = await import("../../apps/web/src/features/ontology/SecurityMarkingsPage");
const { LineagePage } = await import("../../apps/web/src/features/ontology/LineagePage");
const { default: ProfilesPage } = await import("../../apps/web/src/features/harness/ProfilesPage");
const { default: HooksPage } = await import("../../apps/web/src/features/harness/HooksPage");
const { default: TrajectoryPage } = await import("../../apps/web/src/features/harness/TrajectoryPage");

afterEach(() => cleanup());

const ENV_ID = "22222222-2222-4222-8222-222222222222";
const ORG_ID = "33333333-3333-4333-8333-333333333333";

function uuid(n: number): string {
  return `00000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
}

const batchTypeId = uuid(101);
const storeTypeId = uuid(102);
const supplierTypeId = uuid(103);

const sampleTypes = [
  {
    object_type_id: batchTypeId,
    environment_id: ENV_ID,
    organization_id: ORG_ID,
    code: "StockBatch",
    name: "库存批次",
    mode: "StrongTyped",
    revision: "v2",
    version: "1",
    implements_interfaces: ["TrackableInventory"],
    properties: [
      {
        field_name: "batch_code",
        data_type: "string",
        unit: "code",
        is_primary_key: true,
        is_temporal: false,
        sensitivity_level: "PUBLIC",
        source_column: "wms.batch_code",
      },
      {
        field_name: "unit_cost",
        data_type: "decimal",
        unit: "CNY",
        is_primary_key: false,
        is_temporal: false,
        sensitivity_level: "CONFIDENTIAL",
        source_column: "erp.unit_cost",
      },
    ],
    status: "Published",
  },
  {
    object_type_id: storeTypeId,
    environment_id: ENV_ID,
    organization_id: ORG_ID,
    code: "Store",
    name: "门店",
    mode: "StrongTyped",
    revision: "v1",
    version: "1",
    implements_interfaces: [],
    properties: [
      {
        field_name: "store_id",
        data_type: "uuid",
        unit: "id",
        is_primary_key: true,
        is_temporal: false,
        sensitivity_level: "PUBLIC",
        source_column: "mdm.store_id",
      },
    ],
    status: "Published",
  },
  {
    object_type_id: supplierTypeId,
    environment_id: ENV_ID,
    organization_id: ORG_ID,
    code: "Supplier",
    name: "供应商",
    mode: "StrongTyped",
    revision: "v1",
    version: "1",
    implements_interfaces: [],
    properties: [
      {
        field_name: "supplier_id",
        data_type: "uuid",
        unit: "id",
        is_primary_key: true,
        is_temporal: false,
        sensitivity_level: "ORG_SCOPED",
        source_column: "srm.supplier_id",
      },
    ],
    status: "Draft",
  },
];

test("N17 可视化图谱：展示中文对象名、接口、绑定动作、连线并支持节点联动高亮", async () => {
  installFetch((call) => {
    if (call.path === "/api/v1/ontology/types") return { body: sampleTypes };
    if (call.path === "/api/v1/ontology/legacy-types") return { body: [] };
    if (call.path === "/api/v1/ontology/interfaces") {
      return {
        body: [
          {
            interface_id: uuid(201),
            environment_id: ENV_ID,
            code: "TrackableInventory",
            name: "可追踪库存",
            required_fields: [sampleTypes[0].properties[0]],
            version: "1",
          },
        ],
      };
    }
    if (call.path === "/api/v1/ontology/links") {
      return {
        body: [
          {
            link_type_id: uuid(301),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            code: "belongs_to_store",
            source_object_type_id: batchTypeId,
            target_object_type_id: storeTypeId,
            cardinality: "MANY_TO_ONE",
            version: "1",
            status: "Published",
          },
        ],
      };
    }
    if (call.path === "/api/v1/ontology/action-types") {
      return {
        body: [
          {
            action_type_id: uuid(401),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            code: "hold_batch",
            target_object_type_id: batchTypeId,
            input_schema: { type: "object" },
            requires_approval: true,
            version: "1",
            status: "Published",
          },
        ],
      };
    }
    return undefined;
  });

  await renderPage(<StrongTypesPage {...props("", "governance")} />, "/N17");
  await waitFor(() => assert.ok(screen.getByRole("region", { name: "本体对象关系图谱" })));

  assert.ok(screen.getByLabelText("实体关系连线画布"));
  assert.ok(screen.getByText(/第 1 层/));
  assert.ok(screen.getByText(/第 2 层/));
  assert.ok(screen.getByText("接口：可追踪库存"));
  assert.ok(screen.getByText("动作：hold_batch（需审批）"));
  assert.ok(screen.getByText(/belongs_to_store · N:1 多对一/));
  assert.ok(screen.getAllByText("PK").length >= 1);
  assert.ok(screen.getByText("机密"));
  assert.ok(screen.getByRole("region", { name: "对象概览" }));

  const batchCard = screen.getAllByRole("button", { name: /库存批次/ }).find((el) =>
    el.className.includes("gov-graph-card"),
  )!;
  const storeCardCheck = screen.getAllByRole("button", { name: /门店/ }).find((el) =>
    el.className.includes("gov-graph-card"),
  )!;
  assert.notEqual(batchCard.style.left, storeCardCheck.style.left);

  const edgePill = screen.getByRole("button", { name: "belongs_to_store · N:1" });
  fireEvent.click(edgePill);
  await waitFor(() => assert.ok(screen.getByRole("region", { name: "关系详情" })));
  assert.ok(screen.getByText(/多个【库存批次】归属于同一个【门店】/));

  const storeCard = screen.getAllByRole("button", { name: /门店/ }).find((el) =>
    el.className.includes("gov-graph-card"),
  )!;
  const supplierCard = screen.getAllByRole("button", { name: /供应商/ }).find((el) =>
    el.className.includes("gov-graph-card"),
  )!;
  assert.ok(storeCard.className.includes("related"));
  assert.ok(supplierCard.className.includes("dimmed"));

  fireEvent.click(storeCard);
  await waitFor(() => assert.ok(screen.getByText("门店 属性规范")));
  assert.equal(storeCard.getAttribute("aria-pressed"), "true");
});

test("N18 权限矩阵：按岗位与字段展示允许/脱敏/拒绝并可点击打开规则编辑", async () => {
  installFetch((call) => {
    if (call.path === "/api/v1/ontology/types") return { body: [sampleTypes[0]] };
    if (call.path === "/api/v1/ontology/markings") {
      return {
        body: [
          {
            marking_id: uuid(501),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            target_scope: "PROPERTY",
            target_ref: "StockBatch.unit_cost",
            allowed_roles: ["SOUTH_SUPPLY"],
            deny_policy: "REDACT_FIELD",
            version: "1",
          },
          {
            marking_id: uuid(502),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            target_scope: "LINK",
            target_ref: "StockBatch",
            allowed_roles: ["SOUTH_SUPPLY", "EAST_MANAGER"],
            deny_policy: "DENY_403_TRUNCATE",
            version: "1",
          },
        ],
      };
    }
    if (call.path === "/api/v1/ontology/markings/simulate") {
      return {
        body: {
          persona_code: "SOUTH_SUPPLY",
          object_type_id: batchTypeId,
          visible_fields: ["batch_code", "unit_cost"],
          redacted_fields: [],
          cross_link_allowed: true,
          denial_code: null,
        },
      };
    }
    return undefined;
  });

  await renderPage(<SecurityMarkingsPage {...props("", "governance")} />, "/N18");
  await waitFor(() => assert.ok(screen.getByRole("region", { name: "岗位与字段权限矩阵" })));

  const redactButtons = screen.getAllByRole("button", { name: "敏感脱敏" });
  assert.equal(redactButtons.length, 2);
  assert.ok(screen.getByRole("button", { name: "403 截断" }));

  fireEvent.click(redactButtons[0]);
  await waitFor(() => assert.ok(screen.getByRole("dialog", { name: "编辑安全标记" })));
});

test("N19 血缘拓扑：映射中文业务名、点击节点高亮上下游并支持切换 LogicFlow 画布", async () => {
  const sourceId = uuid(601);
  const appId = uuid(602);
  const isolatedId = "aaaaaaaa-0000-4000-8000-000000000603";
  installFetch((call) => {
    if (call.path === "/api/v1/ontology/types") return { body: [sampleTypes[0]] };
    if (call.path === "/api/v1/ontology/lineage") {
      return {
        body: [
          {
            edge_id: uuid(701),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            upstream_kind: "SOURCE",
            upstream_id: sourceId,
            upstream_revision: "1",
            downstream_kind: "ONTOLOGY",
            downstream_id: batchTypeId,
            downstream_revision: "v2",
            revalidation_state: "VALID",
          },
          {
            edge_id: uuid(702),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            upstream_kind: "ONTOLOGY",
            upstream_id: batchTypeId,
            upstream_revision: "v2",
            downstream_kind: "APPLICATION",
            downstream_id: appId,
            downstream_revision: "3",
            revalidation_state: "REVALIDATION_REQUIRED",
          },
          {
            edge_id: uuid(703),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            upstream_kind: "SOURCE",
            upstream_id: isolatedId,
            upstream_revision: "1",
            downstream_kind: "PRODUCT",
            downstream_id: uuid(604),
            downstream_revision: "1",
            revalidation_state: "VALID",
          },
        ],
      };
    }
    return undefined;
  });

  await renderPage(<LineagePage {...props("", "governance")} />, "/N19");
  const topology = await waitFor(() =>
    screen.getByRole("region", { name: "交互血缘拓扑视图" }),
  );
  const topo = within(topology);

  const ontologyNode = topo.getByRole("button", { name: /库存批次 \(StockBatch\)/ });
  const appNode = topo.getByRole("button", { name: /上线应用 · 00000000/ });
  const isolatedNode = topo.getByRole("button", { name: new RegExp(isolatedId.slice(0, 8)) });

  assert.ok(ontologyNode.className.includes("is-related"));
  assert.ok(appNode.className.includes("is-blocked"));
  assert.ok(isolatedNode.className.includes("is-dimmed"));

  fireEvent.click(screen.getByRole("button", { name: "LogicFlow 画布" }));
  await waitFor(() => assert.ok(screen.getByRole("region", { name: "血缘依赖画布" })));
});

test("J09 治理闭环：展示离线门禁、灰度比例与沙箱边界并随 Profile 切换更新", async () => {
  const sb1 = uuid(801);
  const sb2 = uuid(802);
  installFetch((call) => {
    if (call.path === "/api/v1/harness/profiles") {
      return {
        body: [
          {
            profile_id: uuid(811),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            code: "hp-canary",
            name: "灰度策略",
            revision: "v2",
            version: "2",
            status: "Canary",
            offline_gate_status: "Passed",
            canary_pct: 25,
            max_turns: 8,
            max_tool_calls: 20,
            max_wall_sec: 120,
            no_progress_limit: 3,
            context_token_budget: 64000,
            sandbox_profile_id: sb1,
            hook_policy_ids: [uuid(901), uuid(902)],
            bound_application_count: 2,
            created_by: uuid(999),
            created_at: "2026-12-08T00:00:00Z",
            updated_at: "2026-12-08T00:00:00Z",
          },
          {
            profile_id: uuid(812),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            code: "hp-draft",
            name: "草稿策略",
            revision: "v3",
            version: "1",
            status: "Draft",
            offline_gate_status: "Pending",
            canary_pct: 0,
            max_turns: 12,
            max_tool_calls: 30,
            max_wall_sec: 240,
            no_progress_limit: 4,
            context_token_budget: 128000,
            sandbox_profile_id: sb2,
            hook_policy_ids: [],
            bound_application_count: 0,
            created_by: uuid(999),
            created_at: "2026-12-08T00:00:00Z",
            updated_at: "2026-12-08T00:00:00Z",
          },
        ],
      };
    }
    if (call.path === "/api/v1/harness/sandboxes") {
      return {
        body: [
          {
            sandbox_profile_id: sb1,
            environment_id: ENV_ID,
            code: "SB-STRICT",
            runtime_kind: "OSS07_GVISOR_PY312",
            image_digest: "a".repeat(64),
            cpu_millicores: 1000,
            memory_mib: 512,
            network_policy: "EGRESS_DENY",
            timeout_sec: 60,
            enabled: true,
          },
          {
            sandbox_profile_id: sb2,
            environment_id: ENV_ID,
            code: "SB-ALLOWLIST",
            runtime_kind: "OSS07_GVISOR_NODE",
            image_digest: "b".repeat(64),
            cpu_millicores: 2000,
            memory_mib: 1024,
            network_policy: "ALLOWLIST_ONLY",
            timeout_sec: 120,
            enabled: true,
          },
        ],
      };
    }
    if (call.path.startsWith("/api/v1/harness/hooks?mount_point=")) {
      const mountPoint = new URLSearchParams(call.path.split("?")[1] ?? "").get("mount_point");
      if (mountPoint === "InputAdmission") {
        return {
          body: [
            {
              policy_id: uuid(901),
              environment_id: ENV_ID,
              organization_id: ORG_ID,
              code: "HK-BASE-01",
              name: "企业底线输入校验",
              mount_point: "InputAdmission",
              priority: 1,
              scope: "ENTERPRISE_MANDATORY",
              mandatory: true,
              decision: "Deny",
              ast: { op: "cmp", field: "session.role", comparator: "eq", value: "GUEST" },
              enabled: true,
              version: "1",
              updated_at: "2026-12-08T00:00:00Z",
            },
          ],
        };
      }
      if (mountPoint === "PreToolUse") {
        return {
          body: [
            {
              policy_id: uuid(902),
              environment_id: ENV_ID,
              organization_id: ORG_ID,
              code: "HK-TOOL-02",
              name: "外部写回人工审批",
              mount_point: "PreToolUse",
              priority: 10,
              scope: "ORG_POLICY",
              mandatory: false,
              decision: "Ask",
              ast: { op: "cmp", field: "tool.kind", comparator: "in", value: ["ERP", "WMS"] },
              enabled: true,
              version: "1",
              updated_at: "2026-12-08T00:00:00Z",
            },
          ],
        };
      }
      return { body: [] };
    }
    if (call.path.startsWith("/api/v1/harness/offline-evaluations")) {
      return { body: [] };
    }
    if (call.path.includes("/binding-target")) {
      return {
        body: {
          profile_id: uuid(811),
          profile_code: "hp-canary",
          profile_revision: "v2",
          offline_evaluation_id: null,
          application_id: null,
          application_name: null,
          application_revision: null,
          verdict: null,
          completed_at: null,
          authority_revoked: false,
          current_binding: null,
        },
      };
    }
    return undefined;
  });

  await renderPage(<ProfilesPage {...props("", "governance")} />, "/J09");
  await waitFor(() => assert.ok(screen.getByRole("region", { name: "Harness 治理闭环概览" })));
  await waitFor(() => assert.ok(screen.getByText("外部写回人工审批")));

  assert.equal(screen.queryByText(/J09 · /), null);
  assert.ok(screen.getByText(/当前运行摘要：该配置处于「Canary」状态（25% 灰度）/));
  assert.ok(screen.getByText("企业底线输入校验"));
  assert.ok(screen.getByText(/条件：tool\.kind 属于 \[ERP、WMS\]/));
  assert.ok(screen.getByText("完全禁止外网出站"));
  assert.ok(screen.getByText("25% 灰度比例"));
  assert.ok(screen.getByText("SB-STRICT"));
  assert.ok(screen.getByText("已绑定 2 个上线应用"));

  fireEvent.click(screen.getByRole("button", { name: "配置对比" }));
  await waitFor(() => assert.ok(screen.getByRole("region", { name: "配置版本对比" })));
  assert.ok(screen.getAllByText("收紧").length >= 1);

  fireEvent.click(screen.getByRole("button", { name: "执行蓝图" }));
  fireEvent.click(screen.getByRole("button", { name: "hp-draft · 草稿策略" }));
  await waitFor(() => assert.ok(screen.getByText("SB-ALLOWLIST")));
  assert.ok(screen.getByText("仅允许白名单域名出站"));
  assert.ok(screen.getByText("0% 灰度比例"));
});

test("J10 拦截管道：展示 6 阶段管道与审计计数，将 AST 翻译为中文条件并支持切换阶段", async () => {
  installFetch((call) => {
    if (call.path === "/api/v1/harness/hooks?mount_point=InputAdmission") {
      return {
        body: [
          {
            policy_id: uuid(901),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            code: "HK-INPUT-01",
            name: "高危越权输入拦截",
            mount_point: "InputAdmission",
            priority: 10,
            scope: "ENTERPRISE_MANDATORY",
            mandatory: true,
            decision: "Deny",
            ast: {
              op: "all",
              children: [
                { op: "cmp", field: "session.role", comparator: "ne", value: "ADMIN" },
                { op: "cmp", field: "params.text", comparator: "contains", value: "绕过审批" },
              ],
            },
            enabled: true,
            version: "1",
            updated_at: "2026-12-08T00:00:00Z",
          },
        ],
      };
    }
    if (call.path === "/api/v1/harness/hooks?mount_point=PreToolUse") {
      return {
        body: [
          {
            policy_id: uuid(902),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            code: "HK-TOOL-01",
            name: "外部写回人工复核",
            mount_point: "PreToolUse",
            priority: 20,
            scope: "ORG_POLICY",
            mandatory: false,
            decision: "Ask",
            ast: { op: "cmp", field: "tool.kind", comparator: "in", value: ["ERP", "WMS"] },
            enabled: true,
            version: "1",
            updated_at: "2026-12-08T00:00:00Z",
          },
        ],
      };
    }
    if (call.path.startsWith("/api/v1/harness/hooks/audit")) {
      return {
        body: [
          {
            record_id: uuid(951),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            run_id: uuid(961),
            step_id: uuid(971),
            mount_point: "InputAdmission",
            policy_id: uuid(901),
            policy_version: "1",
            decision: "Deny",
            reason_code: "PROMPT_POLICY_DENY",
            audit_event_id: uuid(981),
            latency_ms: 4,
            recorded_at: "2026-12-08T00:00:00Z",
          },
          {
            record_id: uuid(952),
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            run_id: uuid(962),
            step_id: uuid(972),
            mount_point: "PreToolUse",
            policy_id: uuid(902),
            policy_version: "1",
            decision: "Ask",
            reason_code: "APPROVAL_REQUIRED",
            audit_event_id: uuid(982),
            latency_ms: 8,
            recorded_at: "2026-12-08T00:01:00Z",
          },
        ],
      };
    }
    return undefined;
  });

  await renderPage(<HooksPage {...props("", "governance")} />, "/J10");
  await waitFor(() => assert.ok(screen.getByText(/HK-INPUT-01 · 高危越权输入拦截/)));
  assert.ok(screen.getByRole("tablist", { name: "6 阶段拦截管道" }));

  assert.ok(screen.getByText(/触发条件：session\.role 不等于 ADMIN 且 params\.text 包含 绕过审批/));
  assert.ok(screen.getByText("技术条件（AST）"));

  fireEvent.click(screen.getByRole("tab", { name: /阶段 3 · PreToolUse/ }));
  await waitFor(() => assert.ok(screen.getByText(/HK-TOOL-01 · 外部写回人工复核/)));
  assert.ok(screen.getByText(/触发条件：tool\.kind 属于 \[ERP、WMS\]/));
});

test("J12 轨迹回放：显示快照概览与挂载点徽标，回放后渲染并排对比卡片", async () => {
  const snapId = uuid(1001);
  const prof1 = uuid(1011);
  const prof2 = uuid(1012);
  installFetch((call) => {
    if (call.path === "/api/v1/harness/trajectories") {
      return {
        body: [
          {
            snapshot_id: snapId,
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            run_id: uuid(1021),
            profile_id: prof1,
            profile_revision: "v1",
            final_status: "Succeeded",
            total_tokens: 1850,
            snapshot_checksum: "c".repeat(64),
            steps: [
              {
                step_index: 1,
                step_id: uuid(1031),
                node_name: "校验库存动作",
                mount_point: "PreToolUse",
                hook_decision: "Allow",
                observation_digest: "d".repeat(64),
                summary: "允许读取库存批次",
              },
              {
                step_index: 2,
                step_id: uuid(1032),
                node_name: "提交暂扣提案",
                mount_point: "BeforeAdoption",
                hook_decision: "Ask",
                observation_digest: "e".repeat(64),
                summary: "进入人工审批",
              },
            ],
            recorded_at: "2026-12-08T00:00:00Z",
          },
        ],
      };
    }
    if (call.path === "/api/v1/harness/profiles") {
      return {
        body: [
          {
            profile_id: prof2,
            environment_id: ENV_ID,
            organization_id: ORG_ID,
            code: "hp-strict",
            name: "严格配置",
            revision: "v2",
            version: "1",
            status: "Active",
            offline_gate_status: "Passed",
            canary_pct: 100,
            max_turns: 6,
            max_tool_calls: 10,
            max_wall_sec: 120,
            no_progress_limit: 2,
            context_token_budget: 32000,
            sandbox_profile_id: uuid(1041),
            hook_policy_ids: [],
            bound_application_count: 1,
            created_by: uuid(999),
            created_at: "2026-12-08T00:00:00Z",
            updated_at: "2026-12-08T00:00:00Z",
          },
        ],
      };
    }
    if (call.path === `/api/v1/harness/trajectories/${snapId}/replay` && call.method === "POST") {
      return {
        body: {
          replay_id: uuid(1051),
          snapshot_id: snapId,
          base_profile_id: prof1,
          target_profile_id: prof2,
          external_write_count: 0,
          token_delta: -120,
          step_diffs: [
            {
              step_index: 1,
              diff_kind: "MATCHED",
              base_summary: "允许读取库存批次",
              replay_summary: "允许读取库存批次",
            },
            {
              step_index: 2,
              diff_kind: "BLOCKED",
              base_summary: "进入人工审批",
              replay_summary: "新规则阻断自动写回",
            },
          ],
          completed_at: "2026-12-08T00:05:00Z",
        },
      };
    }
    return undefined;
  });

  await renderPage(<TrajectoryPage {...props("", "governance")} />, "/J12");
  await waitFor(() => assert.ok(screen.getByText("总 Token 1,850")));
  assert.ok(screen.getByText("工具调用前"));
  assert.ok(screen.getByText("结果采纳前"));

  fireEvent.click(screen.getByRole("button", { name: "执行回放并生成 Diff" }));
  await waitFor(() => assert.ok(screen.getByRole("region", { name: "确定性回放并排对比" })));

  assert.ok(screen.getByText("一致 1"));
  assert.ok(screen.getByText("阻断 1"));
  assert.ok(screen.getByText("Token 差值 -120"));
  assert.ok(screen.getByText("新规则阻断自动写回"));
});
