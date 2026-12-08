# Senly / HeySenly 数据与强类型本体详细设计（LLD-DATA V1.2.0 治理升级增量）

| 文档属性 | 当前值 |
|---|---|
| 版本与日期 | LLD-DATA V1.2.0（治理升级增量），2026-12-03 |
| 执行模式 | UPDATE / CREATED / PROPOSED；能力类型 `DESIGN` |
| 需求依据 | [PRD V1.8.0 治理升级增量](PRD-V1.8.0-治理升级.md)（SHA-256 `661caf9f1c468cc859074a75fc1c06df1c62dec5cc57871ab3fce29616425152`）及 [PRD V1.7.0](PRD.md) |
| 架构依据 | [HLD V1.2.0 治理升级增量](HLD-V1.2.0-治理升级.md)（SHA-256 `63b36b82e02f40900bee3bd8e2472ae433da6ba77ccdbb6b06488e45f2236486`）及 [HLD V1.1.0](HLD.md) |
| 继承基线 | [LLD-DATA V1.1.0](LLD-DATA.md)、[共享 Schema](lld/shared.schema.json)、[V1.8.0 增量 Schema](lld/governance-upgrade-v1.8.0.schema.json)（SHA-256 `2d017c3015e80ad133cc60ca23c37024c351c31caeaf6a508bac8084c87f46af`） |
| 界面映射 | [V1.8.0 页面映射](prd-prototype-map-v1.8.0.csv)（SHA-256 `6ab688759000fb00eda8ef67c2451e22bff9079340474abb22f0a54a2983e828`） |
| 工程状态 | 业务验收、真实迁移执行与外部数据源联调均为 `NOT_RUN`；当前迁移基线为 `0144_approval_application_title` |

## 1. 架构上下文与增量实体目录

本增量设计覆盖 `FR40`（`CP24`）、`FR41`（`CP25`）与 `FR42`（`CP26`），完整继承 [HLD V1.2.0](HLD-V1.2.0-治理升级.md) 的 `ADR-011`、`ADR-012`、`ADR-013` 以及 [LLD-DATA V1.1.0 §1.1](LLD-DATA.md#11-类型与身份规范) 的字段类型基准（稳定 `uuid`、范围双键 `(environment_id, organization_id)`、`bigint` 对象版本、UTC `timestamptz`、十进制数值不填零表示未知、64 位十六进制 SHA-256 摘要）。所有三域数据仍由同一 PostgreSQL 18 事务库（各自独立 schema + RLS）与版本化对象存储承载，不为本体或血缘增设独立外部图数据库（满足 `NFR21` 开源单库一键复建要求）。

### 1.1 增量实体清单与消费边界

| 所属域 / Schema | 实体表名 | 主责 FR / 事务 | 唯一权威与读取消费方 |
|---|---|---|---|
| `harness`（`CP24`） | `profile_revision`、`hook_policy`、`hook_decision_record`（含 `audit_event_id` 关联 `governance.audit_event`）、`sandbox_profile`、`sandbox_execution_record`、`trajectory_snapshot`、`online_eval_rule`、`golden_sample_candidate` | `FR40` / `T08`、`T09` | `senly/harness` 独占写入；异步事件经既有 `runtime.outbox`；`RunService`、`CP01`、`CP03`、`OnlineEvalWorker` 及页面 `J09—J13` 只读消费 |
| `ontology`（`CP25`） | `strong_object_type`（含 `legacy_object_id` 桥接既有 `ontology.object_definition`）、`strong_link_type`、`semantic_interface`、`action_type_definition`、`security_marking`、`lineage_edge`、`action_proposal`（含 `wait_id` 关联 `runtime.wait`、`cp03_action_id` 关联 `integration.action_intent`）、`v_legacy_0142_object_readonly` | `FR41` / `T10`、`T11` | `senly/ontology` 独占写入；保留既有 `ontology.object_definition` / `rule_definition` / `object_relation` / `consumer` / `command` 并存（既有 `String(36)` 范围列与新表 `uuid` 在视图与桥接查询中显式转换） |
| `plugins`（`CP26`） | `plugin_package`（引用既有 `assets.revision` 而不复制 Skill/Context 正文）、`plugin_scan_issue`、`plugin_installation`、`mcp_drift_record`（含 `mcp_service_id` 关联 `tooling.mcp_service`）、`credential_broker_binding`、`emergency_disable_receipt`（含 `audit_event_id`） | `FR42` / `T08` | `senly/plugins` 独占写入，复用 `tooling.mcp_service` 与 `runtime.outbox`；`RunService`、连接器 Worker、`McpDriftMonitorWorker` 及页面 `T15—T19` 消费；`client_secret_cipher` 禁止离开服务端数据层 |

## 2. 行业无关数据寻源与 Starter Pack 采集矩阵

V1.8.0 严格区分**行业无关通用治理内核**与**内置大药业 Starter Pack 示范包**。内核数据规范只定义 JSON Schema、单位引用、强类型字段约束与插件包摘要，不硬编码医药、门店或财务字段。

| 数据来源类别 | 当前许可与适用边界 | 采集方式与版本绑定 | 质量、更新与负责人 |
|---|---|---|---|
| [PRD V1.8.0](PRD-V1.8.0-治理升级.md) 与 [V1.8.0 页面映射](prd-prototype-map-v1.8.0.csv) | 开源工程设计依据；原型数值仅限演示 | UTF-8 Markdown / CSV，记录文件 SHA-256 | 产品与设计维护者；需求变更触发设计校验器重跑 |
| 开源 `OntologyPack` 标准包（含大药业库存异常 `StarterPack`） | 用户本地自托管导入；演示包内仅含合成模拟数据（`contains_credentials=false`） | CLI 或 `N17` 导入标准 JSON，校验 `senly-ontology-v2` 与环境数据源映射 | 本体架构师；缺少单位、主键或数据源映射即阻断为 `422 SOURCE_MAPPING_MISSING`（`E7`） |
| 历史 `0142` 文本本体定义（`ontology.business_object` 等） | 仓库既有迁移产物，保留只读向后兼容 | 通过只读兼容视图 `v_legacy_0142_object_readonly` 暴露只读记录 | 本体架构师与数据迁移负责人；新建或升版必须转入强类型结构（`BR35` / `RISK17`） |
| 外部 OAuth 2.1 IdP 与 MCP 远端发现快照 | `UNKNOWN`（受 `HLD-U07` / `HLD-U08` 约束；`SIMULATED` 环境使用本地模拟服务） | 连接器每次发现拉取 `tools/list` 计算规范化 RFC8785 摘要 | 安全审核员与集成负责人；任何变更阻断为 `DriftBlocked`（`BR41`） |
| 生产在线低分轨迹抽样（`GoldenSampleCandidate`） | `UNKNOWN`（受 `HLD-U09` 预算配额与脱敏策略审批约束） | `OnlineEvalWorker` 异步领取终态轨迹，先脱敏再入库 | 质量负责人；严禁自动化任务直接写入或覆盖已发布 `Golden Set`（`BR34`） |

## 3. 强类型清洗、脱敏与兼容性管道

```mermaid
flowchart LR
    Pack["OntologyPack 导入 / 历史 0142 表"] --> SchemaCheck["JSON Schema 校验（字段/单位/主键/无凭据）"]
    SchemaCheck -->|"缺失映射或非法类型 E7"| Reject["返回 422 阻断并保持 Draft"]
    SchemaCheck -->|"校验通过"| LineageCheck["WITH RECURSIVE 环路检查与下游标红"]
    LineageCheck --> StrongStore["写入 ontology 强类型表"]
    Old0142["0142 遗留 fields_text"] -->|"只读兼容映射"| CompatView["v_legacy_0142_object_readonly"]
    RunEnd["Run 终态轨迹（含可能 PII/凭据）"] --> MaskPipe["结构化正则脱敏 + 凭据剥离流水线"]
    MaskPipe -->|"sanitized_confirmed=true"| CandPool["GoldenSampleCandidate 待审池"]
    CandPool -->|"质量负责人显式批复 J13"| DraftSet["生成 EvaluationDataset 新草稿版本"]
```

- **强类型准入规则（`BR35`）**：发布强类型 `ObjectType` 必须满足至少 1 个主键属性（`is_primary_key = true`）、全部数值/日期字段明确声明 `unit` 与 `data_type`、非 `LegacyTextReadonly` 对象禁止继续使用 `legacy_text` 承载新属性。
- **双阶脱敏与不可覆盖原则（`BR34` / `RISK19`）**：进入 `golden_sample_candidate` 的记录必须经过脱敏流水线将手机号、员工账号、身份证及授权令牌替换为确定性占位符并置 `sanitized_confirmed = TRUE`；质量负责人在 `J13` 批准后只能写入目标数据集的新 `Draft` 修订，历史已发布数据集修订永久只读。

## 4. 三域存储 Schema、PostgreSQL 18 DDL 与 RLS 策略

以下 DDL 遵循 PostgreSQL 18 语法并按依赖顺序从既有 `0144_approval_application_title` 追加 Alembic 迁移：`0145_harness_governance` → `0146_ontology_strong_typing` → `0147_plugin_mcp_gateway`。全部运行表由 `(environment_id, organization_id)` 隔离并强制启用行级安全策略（`FORCE ROW LEVEL SECURITY`）。

### 4.1 迁移 `0145_harness_governance`（`harness` schema）

```sql
CREATE SCHEMA IF NOT EXISTS harness;

CREATE TABLE harness.sandbox_profile (
  environment_id uuid NOT NULL,
  sandbox_profile_id uuid NOT NULL,
  code varchar(128) NOT NULL,
  runtime_kind varchar(48) NOT NULL CHECK (runtime_kind IN ('OSS07_GVISOR_PY312', 'OSS07_GVISOR_DOC', 'OSS07_GVISOR_NODE')),
  image_digest char(64) NOT NULL,
  cpu_millicores integer NOT NULL CHECK (cpu_millicores BETWEEN 250 AND 16000),
  memory_mib integer NOT NULL CHECK (memory_mib BETWEEN 256 AND 65536),
  network_policy varchar(32) NOT NULL CHECK (network_policy IN ('EGRESS_DENY', 'ALLOWLIST_ONLY')),
  timeout_sec integer NOT NULL CHECK (timeout_sec BETWEEN 10 AND 1800),
  enabled boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, sandbox_profile_id),
  UNIQUE (environment_id, code)
);

CREATE TABLE harness.profile_revision (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  profile_id uuid NOT NULL,
  code varchar(128) NOT NULL,
  name varchar(200) NOT NULL,
  revision varchar(64) NOT NULL,
  version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
  status varchar(24) NOT NULL CHECK (status IN ('Draft', 'Validating', 'ReviewPending', 'Published', 'Canary', 'Active', 'Disabled')),
  offline_gate_status varchar(16) NOT NULL CHECK (offline_gate_status IN ('Pending', 'Passed', 'Failed')),
  canary_pct integer NOT NULL CHECK (canary_pct BETWEEN 0 AND 100),
  max_turns integer NOT NULL CHECK (max_turns BETWEEN 1 AND 100),
  max_tool_calls integer NOT NULL CHECK (max_tool_calls BETWEEN 1 AND 200),
  max_wall_sec integer NOT NULL CHECK (max_wall_sec BETWEEN 10 AND 3600),
  no_progress_limit integer NOT NULL CHECK (no_progress_limit BETWEEN 1 AND 10),
  context_token_budget integer NOT NULL CHECK (context_token_budget BETWEEN 1000 AND 2000000),
  sandbox_profile_id uuid NOT NULL,
  hook_policy_ids jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_by uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, profile_id),
  UNIQUE (environment_id, organization_id, code, revision),
  FOREIGN KEY (environment_id, sandbox_profile_id)
    REFERENCES harness.sandbox_profile (environment_id, sandbox_profile_id)
);

CREATE INDEX idx_harness_profile_active
  ON harness.profile_revision (environment_id, organization_id, status, updated_at DESC);

CREATE TABLE harness.hook_policy (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  policy_id uuid NOT NULL,
  code varchar(128) NOT NULL,
  name varchar(200) NOT NULL,
  mount_point varchar(32) NOT NULL CHECK (mount_point IN (
    'InputAdmission', 'BeforeModelSend', 'PreToolUse', 'BeforeLocalInput', 'PostToolUse', 'BeforeAdoption'
  )),
  priority integer NOT NULL CHECK (priority BETWEEN 1 AND 1000),
  scope varchar(32) NOT NULL CHECK (scope IN ('ENTERPRISE_MANDATORY', 'ORG_POLICY', 'APP_TEMPLATE')),
  mandatory boolean NOT NULL,
  decision varchar(16) NOT NULL CHECK (decision IN ('Allow', 'Ask', 'Deny')),
  ast_json jsonb NOT NULL,
  enabled boolean NOT NULL DEFAULT true,
  version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, policy_id),
  UNIQUE (environment_id, organization_id, code),
  CHECK (scope <> 'ENTERPRISE_MANDATORY' OR mandatory = true)
);

CREATE TABLE harness.hook_decision_record (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  record_id uuid NOT NULL,
  run_id uuid NOT NULL,
  step_id uuid NOT NULL,
  mount_point varchar(32) NOT NULL CHECK (mount_point IN (
    'InputAdmission', 'BeforeModelSend', 'PreToolUse', 'BeforeLocalInput', 'PostToolUse', 'BeforeAdoption'
  )),
  policy_id uuid NOT NULL,
  policy_version bigint NOT NULL,
  decision varchar(16) NOT NULL CHECK (decision IN ('Allow', 'Ask', 'Deny')),
  reason_code varchar(64) NOT NULL,
  audit_event_id uuid,
  latency_ms integer NOT NULL CHECK (latency_ms >= 0),
  recorded_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, record_id)
);

CREATE INDEX idx_hook_decision_run_step
  ON harness.hook_decision_record (environment_id, organization_id, run_id, step_id, recorded_at);

CREATE TABLE harness.sandbox_execution_record (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  job_id uuid NOT NULL,
  sandbox_profile_id uuid NOT NULL,
  run_id uuid NOT NULL,
  step_id uuid NOT NULL,
  exit_code integer,
  cleanup_status varchar(24) NOT NULL CHECK (cleanup_status IN ('Pending', 'Cleaned', 'CleanupFailed')),
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  PRIMARY KEY (environment_id, organization_id, job_id),
  FOREIGN KEY (environment_id, sandbox_profile_id)
    REFERENCES harness.sandbox_profile (environment_id, sandbox_profile_id)
);

CREATE TABLE harness.trajectory_snapshot (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  snapshot_id uuid NOT NULL,
  run_id uuid NOT NULL,
  profile_id uuid NOT NULL,
  profile_revision varchar(64) NOT NULL,
  final_status varchar(24) NOT NULL CHECK (final_status IN ('Succeeded', 'Failed', 'Rejected', 'Expired', 'Cancelled')),
  total_tokens integer NOT NULL CHECK (total_tokens >= 0),
  snapshot_checksum char(64) NOT NULL,
  steps_summary jsonb NOT NULL,
  artifact_ref uuid,
  recorded_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, snapshot_id),
  UNIQUE (environment_id, organization_id, run_id)
);

CREATE TABLE harness.online_eval_rule (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  rule_id uuid NOT NULL,
  application_id uuid NOT NULL,
  sample_rate_pct integer NOT NULL CHECK (sample_rate_pct BETWEEN 1 AND 100),
  daily_token_budget integer NOT NULL CHECK (daily_token_budget >= 1000),
  used_tokens_today integer NOT NULL DEFAULT 0 CHECK (used_tokens_today >= 0),
  budget_day date NOT NULL,
  enabled boolean NOT NULL DEFAULT true,
  version bigint NOT NULL DEFAULT 1,
  PRIMARY KEY (environment_id, organization_id, rule_id)
);

CREATE TABLE harness.golden_sample_candidate (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  candidate_id uuid NOT NULL,
  source_run_id uuid NOT NULL,
  score numeric(8,4) NOT NULL,
  sanitized_confirmed boolean NOT NULL CHECK (sanitized_confirmed = true),
  sanitized_input_preview text NOT NULL,
  expected_behavior text NOT NULL,
  target_dataset_id uuid NOT NULL,
  target_draft_revision varchar(64),
  status varchar(32) NOT NULL CHECK (status IN ('SanitizedCandidate', 'ApprovedForDataset', 'Rejected')),
  reviewer_id uuid,
  version bigint NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, candidate_id)
);
```

### 4.2 迁移 `0146_ontology_strong_typing`（`ontology` schema + `0142` 兼容）

```sql
CREATE SCHEMA IF NOT EXISTS ontology;

CREATE TABLE ontology.strong_object_type (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  object_type_id uuid NOT NULL,
  legacy_object_id varchar(64),
  code varchar(128) NOT NULL,
  name varchar(200) NOT NULL,
  mode varchar(32) NOT NULL CHECK (mode IN ('StrongTyped', 'LegacyTextReadonly')),
  revision varchar(64) NOT NULL,
  version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
  implements_interfaces jsonb NOT NULL DEFAULT '[]'::jsonb,
  properties_schema jsonb NOT NULL,
  status varchar(24) NOT NULL CHECK (status IN ('Draft', 'Published', 'Disabled')),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, object_type_id),
  UNIQUE (environment_id, organization_id, code, revision)
);

CREATE TABLE ontology.strong_link_type (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  link_type_id uuid NOT NULL,
  code varchar(128) NOT NULL,
  source_object_type_id uuid NOT NULL,
  target_object_type_id uuid NOT NULL,
  cardinality varchar(24) NOT NULL CHECK (cardinality IN ('ONE_TO_ONE', 'ONE_TO_MANY', 'MANY_TO_ONE', 'MANY_TO_MANY')),
  version bigint NOT NULL DEFAULT 1,
  status varchar(24) NOT NULL CHECK (status IN ('Draft', 'Published', 'Disabled')),
  PRIMARY KEY (environment_id, organization_id, link_type_id),
  FOREIGN KEY (environment_id, organization_id, source_object_type_id)
    REFERENCES ontology.strong_object_type (environment_id, organization_id, object_type_id),
  FOREIGN KEY (environment_id, organization_id, target_object_type_id)
    REFERENCES ontology.strong_object_type (environment_id, organization_id, object_type_id)
);

CREATE TABLE ontology.semantic_interface (
  environment_id uuid NOT NULL,
  interface_id uuid NOT NULL,
  code varchar(128) NOT NULL,
  name varchar(200) NOT NULL,
  required_fields jsonb NOT NULL,
  version bigint NOT NULL DEFAULT 1,
  PRIMARY KEY (environment_id, interface_id),
  UNIQUE (environment_id, code)
);

CREATE TABLE ontology.action_type_definition (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  action_type_id uuid NOT NULL,
  code varchar(128) NOT NULL,
  target_object_type_id uuid NOT NULL,
  input_schema jsonb NOT NULL,
  requires_approval boolean NOT NULL DEFAULT true,
  version bigint NOT NULL DEFAULT 1,
  status varchar(24) NOT NULL CHECK (status IN ('Draft', 'Published', 'Disabled')),
  PRIMARY KEY (environment_id, organization_id, action_type_id),
  UNIQUE (environment_id, organization_id, code),
  FOREIGN KEY (environment_id, organization_id, target_object_type_id)
    REFERENCES ontology.strong_object_type (environment_id, organization_id, object_type_id)
);

CREATE TABLE ontology.security_marking (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  marking_id uuid NOT NULL,
  target_scope varchar(16) NOT NULL CHECK (target_scope IN ('OBJECT', 'PROPERTY', 'LINK')),
  target_ref varchar(256) NOT NULL,
  allowed_roles jsonb NOT NULL,
  deny_policy varchar(32) NOT NULL CHECK (deny_policy IN ('REDACT_FIELD', 'DENY_403_TRUNCATE')),
  version bigint NOT NULL DEFAULT 1,
  PRIMARY KEY (environment_id, organization_id, marking_id)
);

CREATE TABLE ontology.lineage_edge (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  edge_id uuid NOT NULL,
  upstream_kind varchar(24) NOT NULL CHECK (upstream_kind IN ('SOURCE', 'PRODUCT', 'ONTOLOGY', 'RULE', 'PLUGIN')),
  upstream_id uuid NOT NULL,
  upstream_revision varchar(64) NOT NULL,
  downstream_kind varchar(24) NOT NULL CHECK (downstream_kind IN ('PRODUCT', 'ONTOLOGY', 'PLUGIN', 'SKILL', 'WORKFLOW', 'APPLICATION')),
  downstream_id uuid NOT NULL,
  downstream_revision varchar(64) NOT NULL,
  revalidation_state varchar(32) NOT NULL CHECK (revalidation_state IN ('VALID', 'REVALIDATION_REQUIRED')),
  PRIMARY KEY (environment_id, organization_id, edge_id),
  UNIQUE (environment_id, organization_id, upstream_kind, upstream_id, downstream_kind, downstream_id),
  CHECK (NOT (upstream_kind = downstream_kind AND upstream_id = downstream_id))
);

CREATE INDEX idx_lineage_downstream
  ON ontology.lineage_edge (environment_id, organization_id, downstream_kind, downstream_id, revalidation_state);

CREATE TABLE ontology.action_proposal (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  proposal_id uuid NOT NULL,
  run_id uuid NOT NULL,
  step_id uuid NOT NULL,
  action_type_ref varchar(128) NOT NULL,
  target_object_id uuid NOT NULL,
  staged_source_version bigint NOT NULL,
  current_source_version bigint NOT NULL,
  business_key varchar(256) NOT NULL,
  params_digest char(64) NOT NULL,
  parameters jsonb NOT NULL,
  precheck_status varchar(16) NOT NULL CHECK (precheck_status IN ('Passed', 'Failed')),
  state varchar(24) NOT NULL CHECK (state IN (
    'Staged', 'RuleValidated', 'ApprovalPending', 'Approved', 'Dispatching',
    'Verified', 'Unknown', 'Rejected', 'Failed', 'Expired'
  )),
  approver_id uuid NOT NULL,
  wait_id uuid,
  cp03_action_id uuid,
  source_receipt_ref varchar(256),
  decision_reason text,
  version bigint NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, proposal_id),
  UNIQUE (environment_id, organization_id, business_key)
);

CREATE OR REPLACE VIEW ontology.v_legacy_0142_object_readonly AS
SELECT
  environment_id::uuid AS environment_id,
  organization_id::uuid AS organization_id,
  object_id,
  name,
  kind,
  identifier,
  version::text AS revision,
  fields_text,
  relation_endpoint,
  cardinality,
  source_mapping,
  permission,
  status,
  updated_at
FROM ontology.object_definition;
```

### 4.3 迁移 `0147_plugin_mcp_gateway`（`plugins` schema）与 RLS 保护

```sql
CREATE SCHEMA IF NOT EXISTS plugins;

CREATE TABLE plugins.plugin_package (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  plugin_id uuid NOT NULL,
  plugin_code varchar(128) NOT NULL,
  category varchar(32) NOT NULL CHECK (category IN ('StarterPack', 'OrgPrivate', 'PendingReview')),
  name varchar(200) NOT NULL,
  plugin_version varchar(64) NOT NULL,
  status varchar(24) NOT NULL CHECK (status IN ('Draft', 'Scanning', 'ScanFailed', 'ReviewPending', 'Published', 'Revoked')),
  visibility_scope varchar(24) NOT NULL CHECK (visibility_scope IN ('PLATFORM_ALL', 'ORG_ONLY', 'ROLE_SCOPED')),
  manifest_json jsonb NOT NULL,
  rfc8785_digest char(64) NOT NULL,
  signature text NOT NULL,
  submitted_by uuid NOT NULL,
  reviewed_by uuid,
  version bigint NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, plugin_id),
  UNIQUE (environment_id, organization_id, plugin_code, plugin_version),
  CHECK (reviewed_by IS NULL OR reviewed_by <> submitted_by)
);

CREATE TABLE plugins.plugin_scan_issue (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  issue_id uuid NOT NULL,
  plugin_id uuid NOT NULL,
  rule_code varchar(64) NOT NULL CHECK (rule_code IN (
    'SCHEMA_STRICT_OBJECT', 'TOOL_DESC_INJECTION', 'FORBIDDEN_SHELL_SQL_HTTP', 'ALLOWLIST_VIOLATION', 'ENTRYPOINT_SKILL_MD'
  )),
  severity varchar(16) NOT NULL CHECK (severity IN ('BLOCKING', 'PASS')),
  target_path varchar(256) NOT NULL,
  detail text NOT NULL,
  fixed boolean NOT NULL DEFAULT false,
  PRIMARY KEY (environment_id, organization_id, issue_id),
  FOREIGN KEY (environment_id, organization_id, plugin_id)
    REFERENCES plugins.plugin_package (environment_id, organization_id, plugin_id)
);

CREATE TABLE plugins.credential_broker_binding (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  binding_id uuid NOT NULL,
  plugin_id uuid NOT NULL,
  token_endpoint varchar(512) NOT NULL,
  delegated_scopes jsonb NOT NULL,
  client_id varchar(128) NOT NULL,
  client_secret_cipher bytea NOT NULL,
  secret_mask varchar(64) NOT NULL,
  kms_key_ref varchar(256) NOT NULL,
  version bigint NOT NULL DEFAULT 1,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, binding_id)
);

CREATE TABLE plugins.plugin_installation (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  installation_id uuid NOT NULL,
  plugin_id uuid NOT NULL,
  plugin_version varchar(64) NOT NULL,
  canary_pct integer NOT NULL CHECK (canary_pct BETWEEN 0 AND 100),
  state varchar(24) NOT NULL CHECK (state IN ('Installing', 'Active', 'DriftBlocked', 'EmergencyDisabled', 'Uninstalled')),
  rollback_version varchar(64),
  credential_binding_id uuid,
  version bigint NOT NULL DEFAULT 1,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, installation_id),
  FOREIGN KEY (environment_id, organization_id, credential_binding_id)
    REFERENCES plugins.credential_broker_binding (environment_id, organization_id, binding_id)
);

CREATE TABLE plugins.mcp_drift_record (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  drift_id uuid NOT NULL,
  installation_id uuid NOT NULL,
  mcp_service_id varchar(36) NOT NULL,
  mcp_service_name varchar(200) NOT NULL,
  drift_kind varchar(32) NOT NULL CHECK (drift_kind IN ('TOOL_ADDED_REMOVED', 'SCHEMA_CHANGED', 'DESCRIPTION_TAMPERED')),
  baseline_digest char(64) NOT NULL,
  remote_digest char(64) NOT NULL,
  diffs_json jsonb NOT NULL,
  status varchar(24) NOT NULL CHECK (status IN ('DriftBlocked', 'Active', 'EmergencyDisabled')),
  detected_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, drift_id),
  FOREIGN KEY (environment_id, organization_id, installation_id)
    REFERENCES plugins.plugin_installation (environment_id, organization_id, installation_id)
);

CREATE TABLE plugins.emergency_disable_receipt (
  environment_id uuid NOT NULL,
  receipt_id uuid NOT NULL,
  scope varchar(24) NOT NULL CHECK (scope IN ('GLOBAL', 'ORGANIZATION')),
  target_organization_id uuid,
  actor_id uuid NOT NULL,
  audit_event_id uuid,
  reason text NOT NULL,
  disabled_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, receipt_id)
);

ALTER TABLE harness.profile_revision ENABLE ROW LEVEL SECURITY;
ALTER TABLE harness.profile_revision FORCE ROW LEVEL SECURITY;
ALTER TABLE ontology.strong_object_type ENABLE ROW LEVEL SECURITY;
ALTER TABLE ontology.strong_object_type FORCE ROW LEVEL SECURITY;
ALTER TABLE ontology.action_proposal ENABLE ROW LEVEL SECURITY;
ALTER TABLE ontology.action_proposal FORCE ROW LEVEL SECURITY;
ALTER TABLE plugins.plugin_installation ENABLE ROW LEVEL SECURITY;
ALTER TABLE plugins.plugin_installation FORCE ROW LEVEL SECURITY;
```

### 4.4 血缘环路检测与破坏性变更传播查询（PostgreSQL 18 递归 CTE）

```sql
WITH RECURSIVE lineage_walk AS (
  SELECT
    edge_id,
    upstream_kind,
    upstream_id,
    downstream_kind,
    downstream_id,
    ARRAY[upstream_id, downstream_id] AS visited_ids,
    false AS has_cycle
  FROM ontology.lineage_edge
  WHERE environment_id = $1
    AND organization_id = $2
    AND upstream_id = $3
  UNION ALL
  SELECT
    e.edge_id,
    e.upstream_kind,
    e.upstream_id,
    e.downstream_kind,
    e.downstream_id,
    w.visited_ids || e.downstream_id,
    e.downstream_id = ANY (w.visited_ids)
  FROM ontology.lineage_edge e
  JOIN lineage_walk w
    ON e.upstream_kind = w.downstream_kind
   AND e.upstream_id = w.downstream_id
  WHERE e.environment_id = $1
    AND e.organization_id = $2
    AND NOT w.has_cycle
)
SELECT edge_id, downstream_kind, downstream_id, has_cycle
FROM lineage_walk;
```

## 5. 多跳本体图谱遍历与检索融合

```mermaid
graph TD
    Query["Agent 工具请求 query_ontology_graph / traverse_ontology_links"] --> ACL["提取可信主体身份 + 组织门店范围"]
    ACL --> Marking["查询 ontology.security_marking 规则集"]
    Marking -->|"属性级 REDACT_FIELD"| FieldFilter["构建字段投影列表（剔除受限列并记脱敏缺口）"]
    Marking -->|"关系级 DENY_403_TRUNCATE"| LinkGuard["计算允许关系白名单与最大跳数（<= 4）"]
    FieldFilter & LinkGuard --> PGQuery["执行 PostgreSQL 18 RLS + 递归遍历查询"]
    PGQuery -->|"非结构化文档佐证补充"| Hybrid["并行融合 CP02 全文与 pgvector 混合召回"]
    PGQuery & Hybrid --> Result["返回带版本引用与 redacted_fields 缺口标记的证据包"]
```

- **双点融合规则**：`Explore Agent` 查询实时结构化事实（库存批次、门店安全上限、成本属性权限）由 `ontology` 强类型查询实时下推 `SecurityMarking`；制度规章与操作 SOP 原文引用继续由 `CP02` 检索提供并复验当前 ACL，两路均禁止在无有效证据时猜测数值或跨区穿透。

## 6. 增量 Schema 与 Starter Pack 样本交付规范

三域接口与数据对象的 JSON Schema 唯一权威维护于 [V1.8.0 增量 Schema](lld/governance-upgrade-v1.8.0.schema.json)（与 [共享 Schema](lld/shared.schema.json) 共用 `UUID`、`Version`、`ErrorEnvelope`）。下例为大药业 `StarterPack` 导出的标准行业无关格式 `OntologyPack` 最小有效载荷（`contains_credentials=false`，供本地初始化与回归校验使用）：

```json
{
  "pack_id": "starter-pharma-inventory",
  "version": "1.0.0",
  "schema_standard": "senly-ontology-v2",
  "contains_credentials": false,
  "object_types": [
    {
      "object_type_id": "11111111-1111-4111-8111-111111111101",
      "environment_id": "00000000-0000-4000-8000-000000000001",
      "organization_id": "00000000-0000-4000-8000-000000000010",
      "code": "OBJ-STOCK-BATCH",
      "name": "库存批次（StockBatch）",
      "mode": "StrongTyped",
      "revision": "v3.2",
      "version": "3",
      "implements_interfaces": ["ITraceableBatch", "IInventoryItem"],
      "properties": [
        {
          "field_name": "batch_id",
          "data_type": "uuid",
          "unit": "-",
          "is_primary_key": true,
          "is_temporal": false,
          "sensitivity_level": "PUBLIC",
          "source_column": "wms_batch.id"
        },
        {
          "field_name": "available_qty",
          "data_type": "decimal",
          "unit": "盒",
          "is_primary_key": false,
          "is_temporal": false,
          "sensitivity_level": "ORG_SCOPED",
          "source_column": "wms_inv.avail_qty"
        },
        {
          "field_name": "unit_cost",
          "data_type": "decimal",
          "unit": "CNY/盒",
          "is_primary_key": false,
          "is_temporal": false,
          "sensitivity_level": "CONFIDENTIAL",
          "source_column": "erp_cost.unit_price"
        }
      ],
      "status": "Published"
    }
  ],
  "link_types": [],
  "interfaces": [],
  "action_types": [],
  "package_digest": "8d14c902a1b2c3d4e5f60718293a4b5c6d7e8f90123456789abcdef012345678"
}
```

## 7. 数据治理验收清单

| 验收 ID | 验收范围与测试动作 | 通过标准 | 当前状态 |
|---|---|---|---|
| `DATA-09` | PostgreSQL 18 空库建库、`0144` 升版至 `0145—0147` 迁移与 `0142` 历史兼容回读 | 正反向迁移无报错；历史 `fields_text` 通过 `v_legacy_0142_object_readonly` 完整只读；新建无主键/缺单位强类型对象被拒绝 | `NOT_RUN` |
| `DATA-10` | 启用 `FORCE ROW LEVEL SECURITY` 下执行 `SecurityMarking` 三级账号（`SOUTH_SUPPLY` / `EAST_MANAGER` / `CLERK`）与跨组织多跳查询 | 越权属性 100% 从投影剔除并返回 `redacted_fields`；跨区多跳路径立即截断返回 `DENY_403_TRUNCATE`；受限数据库角色无法绕过隔离 | `NOT_RUN` |
| `DATA-11` | 插入有向血缘环路与上游破坏性变更传播 | 环路写入触发 `UNIQUE/CTE` 检查阻断（409）；上游破坏性变更在同一事务内将直接与间接下游全部置 `REVALIDATION_REQUIRED` | `NOT_RUN` |
| `DATA-12` | 在线低分轨迹脱敏流水线入库 `golden_sample_candidate` 与 `J13` 批复写入新草稿 | 明文密钥/手机号未通过脱敏前禁止入池（`sanitized_confirmed=true` 约束）；批复仅生成目标数据集新草稿，原数据集不可变 | `NOT_RUN` |
