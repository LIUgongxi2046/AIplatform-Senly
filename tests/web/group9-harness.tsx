import type {
  AcceptanceView,
  HandoverView,
  VerificationItemView,
} from "../../apps/web/src/features/acceptance/api";
import type {
  ObjectView,
  RelationView,
  RuleView,
} from "../../apps/web/src/features/ontology/api";

export {
  context,
  installFetch,
  props,
  renderPage,
  requestView,
  type FetchCall,
} from "./opportunities-harness.tsx";

export function objectView(changes: Partial<ObjectView> = {}): ObjectView {
  return {
    object_id: "44444444-4444-4444-8444-444444444444",
    version: "1",
    name: "门店",
    kind: "OBJECT_TYPE",
    kind_label: "业务对象",
    identifier: "OBJ-STORE",
    fields_text: "store_id",
    relation_endpoint: "Store → StockBatch → ReplenishmentDraft",
    cardinality: "门店与商品对应多个批次，草稿绑定一个来源快照",
    valid_from: "2026-11-01T00:00:00Z",
    valid_until: "2027-10-31T00:00:00Z",
    source_mapping: "SRC-MDM",
    permission: "组织 + 岗位 + 业务对象范围",
    status: "Draft",
    status_label: "草稿",
    validation_state: "NOT_RUN",
    validation_label: "未验证",
    owner_id: "11111111-1111-4111-8111-111111111111",
    owner_name: "SIMULATED开发",
    created_at: "2026-11-07T02:00:00Z",
    updated_at: "2026-11-07T03:00:00Z",
    ...changes,
  };
}

export function objectPage(items: ObjectView[]) {
  return { items, next_cursor: null };
}

export function ruleView(changes: Partial<RuleView> = {}): RuleView {
  return {
    rule_id: "55555555-5555-4555-8555-555555555555",
    version: "1",
    name: "门店归属与营业状态规则",
    kind: "COMPUTATION_RULE",
    kind_label: "计算规则",
    inputs_text: "门店营业状态与组织归属",
    outputs_text: "确定门店归属组织与营业状态有效性",
    unit: "门店",
    subject: "广东 / 华东组织",
    approval: "领域负责人复核",
    tool: "CP03 受控动作",
    unique_key: "rule-store-1",
    completion_state: "阻断当前对象并保留原因",
    description: "门店归属组织，营业状态按有效期管理",
    status: "Draft",
    status_label: "草稿",
    validation_state: "NOT_RUN",
    validation_label: "未验证",
    owner_id: "11111111-1111-4111-8111-111111111111",
    owner_name: "SIMULATED开发",
    created_at: "2026-11-07T02:00:00Z",
    updated_at: "2026-11-07T03:00:00Z",
    ...changes,
  };
}

export function rulePage(items: RuleView[]) {
  return { items, next_cursor: null };
}

export function relationView(
  changes: Partial<RelationView> = {},
): RelationView {
  return {
    relation_id: "66666666-6666-4666-8666-666666666666",
    subject_id: "44444444-4444-4444-8444-444444444444",
    object_id: "77777777-7777-4777-8777-777777777777",
    relation_label: "Store → StockBatch",
    cardinality: "一对多",
    constraint_text: "门店对应多个批次",
    source_batch: "BATCH-MDM-1108-0900",
    status: "Active",
    status_label: "有效",
    valid_from: "2026-11-01T00:00:00Z",
    valid_until: null,
    ...changes,
  };
}

export function relationPage(items: RelationView[]) {
  return { items, next_cursor: null };
}

export function impactView() {
  return {
    resource_id: "44444444-4444-4444-8444-444444444444",
    resource_name: "门店",
    current_version: "1",
    consumers: [],
    relations: [],
    open_work_count: 0,
    compatible: true,
    compatibility_note: "字段向后兼容",
  };
}

export function acceptanceView(
  changes: Partial<AcceptanceView> = {},
): AcceptanceView {
  return {
    acceptance_id: "44444444-4444-4444-8444-444444444444",
    version: "1",
    scene_id: "SCENE-REPORT",
    scene_title: "门店经营日报",
    name: "门店经营日报验收",
    approved_scope: "广东 128 家门店",
    owner_id: "11111111-1111-4111-8111-111111111111",
    owner_name: "SIMULATED管理",
    config_version: "v2.4.1",
    fixed_count: 120,
    target_environment: "验收环境",
    task_set_source: "原样本集位置与用途授权",
    expected_conditions: "日报数据与结算记录一致",
    review_decision: null,
    result_diff: null,
    evidence_ref: null,
    handling_basis: null,
    state: "Draft",
    state_label: "草稿",
    full_scope_received: false,
    remaining_conditions: null,
    created_at: "2026-11-07T02:00:00Z",
    created_by: "11111111-1111-4111-8111-111111111111",
    updated_at: "2026-11-07T03:00:00Z",
    ...changes,
  };
}

export function acceptancePage(items: AcceptanceView[]) {
  return { items, next_cursor: null };
}

export function itemView(
  changes: Partial<VerificationItemView> = {},
): VerificationItemView {
  return {
    item_id: "55555555-5555-4555-8555-555555555555",
    acceptance_id: "44444444-4444-4444-8444-444444444444",
    version: "1",
    assertion: "正常样例符合业务口径",
    requested_result: "Passed",
    requested_result_label: "通过",
    actual_result_ref: "EVI-1",
    evidence_refs: ["EVI-1"],
    notes: "已核对",
    independence: "Independent",
    recorded_by: "11111111-1111-4111-8111-111111111111",
    recorded_at: "2026-11-07T03:00:00Z",
    ...changes,
  };
}

export function itemPage(items: VerificationItemView[]) {
  return { items, next_cursor: null, original_denominator: items.length };
}

export function handoverView(
  changes: Partial<HandoverView> = {},
): HandoverView {
  return {
    handover_id: "66666666-6666-4666-8666-666666666666",
    acceptance_id: "44444444-4444-4444-8444-444444444444",
    version: "1",
    receiver_team: "运营管理组",
    asset_package: "经营日报 v2.4 资料包",
    independent_operations: "独立完成日报核对与维护",
    support_term: "ONGOING",
    support_ends_at: null,
    evidence_ref: "EVI-REPORT-v1.2",
    handling_basis: "接收团队与支持条件已确认",
    state: "Received",
    state_label: "已接收",
    created_at: "2026-11-07T03:00:00Z",
    created_by: "11111111-1111-4111-8111-111111111111",
    updated_at: "2026-11-07T03:00:00Z",
    ...changes,
  };
}
