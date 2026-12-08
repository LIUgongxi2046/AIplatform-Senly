# 核心数据字典

事务表使用 PostgreSQL。表中列出对接、验收和故障排查常用字段，完整 DDL 与约束以 [Alembic 迁移](../services/platform/migrations/versions/)为准。接口采用 [共享 Schema](../design/lld/shared.schema.json)和各领域响应模型。整数版本在接口按 Schema 序列化，未知费用按原状态保留。

| 物理表 | 字段和类型 | 关联与用途 |
|---|---|---|
| `runtime.run` | `environment_id`、`organization_id`、`run_id`、`application_id`、`manifest_id` 为 UUID。 `status` 为 varchar(24)，`version` 为 bigint，`deadline_at` 为 timestamptz | 环境、组织和 Run 构成主键。请求幂等按范围、发起人、应用与 `client_key` 建唯一约束。快照、步骤及事件按原 Run 查询 |
| `runtime.step` | `run_id`、`step_id` 和可空 `result_ref` 为 UUID，`node_key` 为 varchar(128)，`activation_no` 为 integer | 同一范围关联 `runtime.run`。同一节点的多次激活由 `activation_no` 区分 |
| `runtime.job` | `job_id`、`lease_owner` 为 UUID，`lease_until` 为 timestamptz，`fence` 为 bigint，`status` 为 varchar(24) | 主键为 `job_id`，以环境、组织、Run 和 Step 完整关联到原 Step。租约和 fence 用于工作进程接收 |
| `metering.model_call` | `call_id`、`run_id`、`step_id`、`model_id`、`pricing_version` 为 UUID，`model_revision` 为 bigint，`invocation_key` 为 varchar(128) | 记录实际模型调用，固定原 Run、Step、模型修订及计价版本 |
| `identity.admin_role` | `environment_id`、`role_id` 为 UUID，`code` 为 varchar(64)，`workbenches`、`actions` 为 JSONB 数组 | 环境与角色构成主键，角色代码在同一环境内唯一 |
| `identity.admin_user_binding` | `principal_id` 为 UUID，`subject` 为 text，`role_ids`、`extra_actions` 为 JSONB 数组，`enabled` 为 boolean | 查询按环境与主体执行。同一环境内 `subject` 唯一。管理员角色和成员绑定表均启用强制行级安全 |
| `operations.approval_application` | `title` 为可空 varchar(200) | `0144_approval_application_title` 增加展示字段，已有行可以保留空值 |
| `knowledge.document` | `doc_id` 为 UUID，`scope` 为 varchar(16)，`status` 为 varchar(24)，`index_state` 为 varchar(16)，`current_revision`、`published_revision` 为 bigint | 环境、组织与文档构成主键。支持 `PERSONAL` 和 `ENTERPRISE`，未发布时 `published_revision` 可空 |
| `knowledge.document_revision` | `revision` 为 bigint，`body` 为 text，`source_name`、`source_version` 为 varchar(256)，`source_locator` 为 varchar(512) | 范围、文档和修订组成主键。正文和来源按版本读取 |
| `knowledge.chunk` | `chunk_id`、`doc_id` 为 UUID，`doc_revision` 为 bigint，`ordinal` 为 integer，`section_path`、`locator` 为 JSONB，`checksum` 为 char(64) | 文档分段按范围、文档和修订查询。加入 `chunker_version` 与 `ordinal` 形成同版分段唯一约束 |
| `knowledge.index_manifest` | `manifest_id` 为 UUID，`doc_revision` 为 bigint，`profile_version` 为 varchar(100)，`state` 为 varchar(16)，`chunk_count` 为 integer | 索引版本及状态与原文档修订关联。状态为 `Building`、`Ready` 或 `Failed` |

## 检索元数据与使用方

`ChunkView` 暴露 `chunk_id`、`doc_id`、`doc_version`、`ordinal`、`section_path`、`locator`、`text`、`checksum`、`parser_version` 和 `chunker_version`。响应的 `doc_version` 使用版本字符串，分段正文映射自 `text_content`。引用消费须按当前范围与源授权读取原件及分段。[知识模型](../services/platform/src/senly/knowledge/models.py) · [知识开发记录](development/S008-FR08.md)

[LLD 数据设计](../design/LLD-DATA.md)规定独立检索实例的 `chunk_projection` 及 `embedding`。投影关联环境、组织、文档版本、索引清单、ACL 版本和原件定位，全文字段为 `lexemes tsvector`。向量按 `embedding_profile_id`、维度、距离及归一化配置使用。向量维度与企业检索指标由实际部署和验收确定。本机知识示例验证文档、分段和版本回读，企业检索接入进度查阅[实施任务](../planning/implementation-tasks.md)。

## V1.8.0 治理升级数据表（`0145—0149`）

Alembic 修订 [0145_harness_governance](../services/platform/migrations/versions/0145_harness_governance.py) 至 [0149_governance_wiring](../services/platform/migrations/versions/0149_governance_wiring.py) 在 287 张基线表基础上新增 **27 张治理物理表**与 **1 张只读兼容视图**（全部 27 张表均启用 `ENABLE` 与 `FORCE ROW LEVEL SECURITY`）。运行角色最小权限授权见 [governance-upgrade.sql](../deploy/roles/governance-upgrade.sql)，字段模型定义另见 [V1.8.0 LLD 数据设计](../design/LLD-DATA-V1.2.0-治理升级.md)。

### Harness 域（`harness.*`，10 张表）

| 物理表 | 核心键、字段与主要约束 |
|---|---|
| `harness.sandbox_profile` | 主键 `(environment_id, sandbox_profile_id)`，`UNIQUE (environment_id, code)`；约束 `runtime_kind`（OSS07 三类）、`image_digest`、`network_policy`、`timeout_sec`（10—1800） |
| `harness.profile_revision` | 主键 `(environment_id, organization_id, profile_id)`，`UNIQUE (environment_id, organization_id, code, revision)`；含 `status`、`offline_gate_status`、`canary_pct`、`max_turns`、`max_tool_calls`；`0149` 新增 `offline_evaluation_id`、`reviewed_by`（`reviewed_by <> created_by`）与 `fixed_hook_policies` |
| `harness.harness_profile_binding` | `0149` 新增；主键 `(environment_id, organization_id, application_id)`，关联 `catalog.application` 与 `active_profile_id` / 可空 `canary_profile_id`（`canary_profile_id <> active_profile_id`） |
| `harness.hook_policy` | 主键 `(environment_id, organization_id, policy_id)`；约束 6 个 `mount_point`、`scope`（`ENTERPRISE_MANDATORY` 强制 `mandatory = true`）、`decision`（Allow/Ask/Deny）、`ast_json` |
| `harness.hook_decision_record` | 主键 `(environment_id, organization_id, record_id)`；关联 `runtime.step`、`hook_policy` 与 `governance.audit_event`；`0149` 允许无策略记录保留 `replay_facts` |
| `harness.sandbox_execution_record` | 主键 `(environment_id, organization_id, job_id)`；记录 `exit_code`、`cleanup_status`（Pending/Cleaned/CleanupFailed）与 `sandbox_profile_id` |
| `harness.trajectory_snapshot` | 主键 `(environment_id, organization_id, snapshot_id)`，`UNIQUE (environment_id, organization_id, run_id)`；固定 `profile_id`、`profile_revision`、`final_status`、`total_tokens` 与 `snapshot_checksum` |
| `harness.online_eval_rule` | 主键 `(environment_id, organization_id, rule_id)`；含 `sample_rate_pct`、`daily_token_budget`、`used_tokens_today`；`0149` 新增 `target_dataset_id` 与 `minimum_score` |
| `harness.online_eval_task` | `0149` 新增；主键 `(environment_id, organization_id, task_id)`，`UNIQUE (environment_id, organization_id, snapshot_id, rule_id)`；状态 `Pending/Skipped/Completed/Failed`，含配额部分索引 `harness_pending_online_tasks` |
| `harness.golden_sample_candidate` | 主键 `(environment_id, organization_id, candidate_id)`；强制 `sanitized_confirmed = true`，记录 `score`、`status`（SanitizedCandidate/ApprovedForDataset/Rejected）与 `target_dataset_id` |

### 本体治理域（`ontology.*`，10 张物理表 + 1 张只读视图）

| 物理表 / 视图 | 核心键、字段与主要约束 |
|---|---|
| `ontology.v_legacy_0142_object_readonly` | `0146` 建立的只读视图，向后暴露 `0142` 遗留对象定义，仅授予 `senly_ontology` 只读 `SELECT` |
| `ontology.strong_object_type` | 主键 `(environment_id, organization_id, object_type_id)`；支持 `StrongTyped` 与 `LegacyTextReadonly`，外键可选回指 `ontology.object_definition` |
| `ontology.strong_link_type` | 主键 `(environment_id, organization_id, link_type_id)`；绑定源/目标 `strong_object_type` 与基数枚举（`ONE_TO_ONE` 等） |
| `ontology.semantic_interface` | 主键 `(environment_id, interface_id)`，`UNIQUE (environment_id, code)`；定义跨对象共享必填属性集合 |
| `ontology.action_type_definition` | 主键 `(environment_id, organization_id, action_type_id)`，`UNIQUE (environment_id, organization_id, code)`；绑定 `target_object_type_id`、`input_schema` 与 `requires_approval` |
| `ontology.security_marking` | 主键 `(environment_id, organization_id, marking_id)`；配置 `OBJECT`/`PROPERTY`/`LINK` 级 `allowed_roles` 与 `deny_policy`（`REDACT_FIELD` / `DENY_403_TRUNCATE`） |
| `ontology.lineage_edge` | 主键 `(environment_id, organization_id, edge_id)`；禁止自环；`0149` 新增 `blocked_at` 与 `revalidation_evaluation_id` 关联 `quality.evaluation` |
| `ontology.action_proposal` | 主键 `(environment_id, organization_id, proposal_id)`，`UNIQUE (environment_id, organization_id, business_key)`；外键绑定 `runtime.step`、`runtime.wait` 与 `integration.action_intent`；含 `staged_source_version`、`current_source_version`、`params_digest`、`parameters`、`state`（10 个生命周期状态）与 `approver_id` |
| `ontology.ontology_pack_import` | `0148` 新增；主键 `(environment_id, organization_id, import_id)`，`UNIQUE (environment_id, organization_id, pack_id, package_version)`；记录 `package_digest`、`source_mapping` 与 `definition_refs` |
| `ontology.source_object` | `0148` 新增；主键 `(environment_id, organization_id, object_id, source_version)`，唯一部分索引限制当前有效行（`valid_until IS NULL`）；含 `store_scope_id`、`legal_scope_id` 与 `properties` |
| `ontology.source_link` | `0148` 新增；复合主键关联双端 `source_object` 版本与 `strong_link_type` |

### 插件市场与 MCP 网关域（`plugins.*`，7 张表）

| 物理表 | 核心键、字段与主要约束 |
|---|---|
| `plugins.plugin_package` | 主键 `(environment_id, organization_id, plugin_id)`，`UNIQUE (environment_id, organization_id, plugin_code, plugin_version)`；记录 `rfc8785_digest`、`signature`、`visibility_scope` 与 `reviewed_by <> submitted_by` |
| `plugins.plugin_scan_issue` | 主键 `(environment_id, organization_id, issue_id)`；规则枚举涵盖 `SCHEMA_STRICT_OBJECT`、`TOOL_DESC_INJECTION`、`FORBIDDEN_SHELL_SQL_HTTP`、`ALLOWLIST_VIOLATION`、`ENTRYPOINT_SKILL_MD` |
| `plugins.credential_broker_binding` | 主键 `(environment_id, organization_id, binding_id)`；存储加密列 `client_secret_cipher`（仅 `senly_tooling` 列级可读）与展示字段 `secret_mask`、`kms_key_ref`（`senly_plugins` 排除密文列查询权限） |
| `plugins.plugin_installation` | 主键 `(environment_id, organization_id, installation_id)`；约束状态 `Installing`/`Active`/`DriftBlocked`/`EmergencyDisabled`/`Uninstalled`；`0149` 新增可选 `application_id` 外键关联 `catalog.application` |
| `plugins.mcp_drift_record` | 主键 `(environment_id, organization_id, drift_id)`；关联 `plugin_installation` 与 `tooling.mcp_service`；`0149` 将 `drift_kind` 扩展至 4 类（含 `DISCOVERY_UNAVAILABLE`） |
| `plugins.mcp_reviewed_baseline` | `0149` 新增；主键 `(environment_id, organization_id, mcp_service_id)`；保存最近人工签核的 `snapshot`、`reviewed_by` 与 `reviewed_at` |
| `plugins.emergency_disable_receipt` | 主键 `(environment_id, receipt_id)`；支持 `GLOBAL`（`target_organization_id IS NULL`）与 `ORGANIZATION` 范围，强 RLS 按组织或全局策略隔离并关联 `governance.audit_event` |

> **受限数据库角色补充**：`senly_harness`、`senly_ontology`、`senly_plugins` 均为 `NOSUPERUSER NOBYPASSRLS NOINHERIT` 角色；其中 `senly_harness` 仅对 `catalog.application`、`catalog.application_revision`、`assets.revision` 与 `quality.evaluation*` 拥有最小列级只读 `SELECT` 权限。
