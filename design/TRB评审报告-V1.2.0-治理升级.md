# Senly / HeySenly V1.2.0 治理升级联合架构评审报告（TRB Report）

| 评审属性 | 当前值 |
|---|---|
| 评审日期与模式 | 2026-12-03；`DESIGN_REVIEW / CONTINUOUS_DELIVERY`；能力类型 `DESIGN` |
| 评审原则 | 增量升级联合评审：将 V1.8.0/V1.2.0 增量设计与 [V1.7.0 需求](PRD.md)、[HLD V1.1.0](HLD.md)、[四份 LLD V1.1.0](LLD索引.md)、[基线 TRB 报告](TRB评审报告.md) 及仓库既有代码（`services/platform/src/senly/*`、`migrations/versions/0142—0144`）对齐核查 |
| 增量依据摘要 | `PRD-V1.8.0`: `661caf9f1c468cc859074a75fc1c06df1c62dec5cc57871ab3fce29616425152` · `HLD-V1.2.0`: `63b36b82e02f40900bee3bd8e2472ae433da6ba77ccdbb6b06488e45f2236486` · `governance-upgrade-v1.8.0.schema.json`: `2d017c3015e80ad133cc60ca23c37024c351c31caeaf6a508bac8084c87f46af` |
| 四域 LLD 摘要 | `LLD-DATA-V1.2.0`: `558cc01107a041002bf425fd4c2ce2149de46f8361fea8150d4785c236e95196` · `LLD-BACK-V1.2.0`: `cd880d107a7c8c8075bc304337ea23027ac9a0099fba827a012c542ed811839f` · `LLD-AGENT-V1.2.0`: `d48b1bf7eae96495b668e1138db690cd375ed86cdc703ec56148056b34e30bcb` · `LLD-FRONT-V1.2.0`: `99aa2c6dd5671d6296477b506b6251c6dd862c0af1305c6170e0e3e83778a820` |
| 基线依据摘要 | `PRD.md`: `b951e580a014243588222511b0071d4b7ce1b0f5058e844fdc0e3927210fad8a` · `HLD.md`: `049cb0f7412db2efc58418868731b458027b87dd8eb97c13cb4e27139ddbcf3a` · `TRB评审报告.md`: `60fe36f8cbc9ff27651c33a008317a8c411e2ebaa4308ecc78568a24b705823e` · `prd-prototype-map-v1.8.0.csv`: `6ab688759000fb00eda8ef67c2451e22bff9079340474abb22f0a54a2983e828` |
| 评审决议 | **`CONDITIONALLY_APPROVED`（限定 `DESIGN_REVIEW`；`TRB-U01—U06` 已闭环修复并复验，`V10`、`ENV01—ENV06` 与视觉比对保持 `NOT_RUN`）** |

## 1. 前端与后端接口及既有基线兼容性审查

联合审查 [LLD-FRONT V1.2.0](LLD-FRONT-V1.2.0-治理升级.md)、[LLD-BACK V1.2.0](LLD-BACK-V1.2.0-治理升级.md)、[Senly v10 原型规范](ui/new/Senly_AIplatform_v10/governance-upgrade-v11-spec.md) 与既有多文件工作台（[shared.schema.json](lld/shared.schema.json)、[senly/ontology/api.py](../services/platform/src/senly/ontology/api.py)）：

| 审查项与基准来源 | 增量升级兼容结论 | 核查证据与修复动作 |
|---|---|---|
| **共享流事件与资源枚举**（`shared.schema.json` `StreamEvent` / `ResourcePointer`） | **COMPATIBLE / PASS** | 既有 13 类 `event_type` 与 6 类 `resource_type` 未做破坏性扩展；`N20` `ActionProposal` 推送固定映射至 `action.updated`（`resource_type="action"`），`J10` `HookDecisionRecord` 与 `T17` 停用投影映射至 `audit.updated`（`resource_type="audit"`） |
| **乐观锁 `If-Match` 格式**（`senly/ontology/api.py:47-49`） | **FIXED / PASS**（`TRB-U04`） | 既有本体写入端强制要求带双引号整型 ETag（`r'^"[1-9][0-9]*"$'`，缺失 428、冲突 409）；`LLD-BACK V1.2.0 §2` 已明确统一沿用同一引号 ETag 语法，并在 `J09` 409 时保留本地编辑态 |
| **302 页目录与既有路由并存**（`prd-prototype-map-v1.8.0.csv`、`navigation-v7.js`） | **PASS**（原型端已跑通） | 新增 `J09—J13`、`N17—N20`、`T15—T19` 共 14 页直接复用 `H01/W01/A01/J01/N01/N07/T01/T14/G01` 既有父入口与导航栏；`/api/v1/objects`、`/rules`、`/tooling/*`、`/evaluations/*` 保持原样服役，与 `/api/v1/harness/*` `/ontology/*` `/plugins/*` 并存 |
| **`N20` 审批终态边界与 `T19` 凭据隔离** | **FIXED / PASS**（`TRB-U06`） | 已在 `LLD-FRONT V1.2.0 §2` 明确区分：S003 静态原型批准提案直达 `Verified` 仅限演示；生产前端提交 `Approved` 后仅展示受理/在途态，必须等待后端 `CP03` 异步回执经 SSE `action.updated` 推进至 `Verified`/`Unknown`；`T19` `CredentialBrokerBindingView` 强制零回显 `client_secret` |

### 1.1 跨层字段传播与转换核查表

| 业务字段 | 数据库列（DDL） | 后端 DTO / Schema（`v1.8.0.schema.json`） | Agent 工具 / 上下文 | 前端类型 / 消费页面 | 转换与校验规则 | 状态 |
|---|---|---|---|---|---|---|
| `version`（乐观锁） | `bigint NOT NULL DEFAULT 1` | `shared#/$defs/Version`（十进制字符串） | `expected_version`（`stage_ontology_action`） | `If-Match: "\"<n>\""`（`J09`/`N20`/`T17`/`J13`） | 后端统一转换引号 ETag ↔ `bigint`；不匹配返回 409 不丢失编辑 | `PASS`（`DESIGN`） |
| `canary_pct` | `integer CHECK (0..100)` | `HarnessProfilePatchInput`（仅 `expected_version` 必传、`minProperties=2`） | 准入切流按启动修订锁定，在途零漂移 | `J09` `Canary` 仅调灰度；`T17` 调整灰度弹窗 | `TRB-U05` 已修复局部补丁允许仅提交 `{expected_version, canary_pct}` | `PASS`（`DESIGN`） |
| `audit_event_id` | `uuid`（`hook_decision_record` / `emergency_disable_receipt`） | `HookDecisionRecord.audit_event_id` | Hook 求值同事务保存审计指针 | `J10` 审计流水 / `T17` 停用回执 | 复接既有 `AuditStore`（`governance.audit_event`），禁止存明文 Secret | `PASS`（`DESIGN`） |
| `wait_id` / `cp03_action_id` | `uuid`（`ontology.action_proposal`） | `ActionProposal.wait_id` / `cp03_action_id` | `stage_ontology_action` 触发 `runtime.wait` | `N20` / `W01` 待办与回执追踪 | 原审批批准且 `current_ver==staged_ver` 才交接 `T04` `action_intent` | `PASS`（`DESIGN`） |
| `mcp_service_id` | `varchar(36) NOT NULL`（`plugins.mcp_drift_record`） | `McpDriftRecord.mcp_service_id` | `PreToolUse` / `McpGateway` 校验发现基线 | `T18` 漂移队列与吊销联动 `INST-02` | 直接关联既有 `tooling.mcp_service.service_id` | `PASS`（`DESIGN`） |
| `secret_mask` | `varchar(64)`（`client_secret_cipher` 为 `bytea`） | `CredentialBrokerBindingInput` vs `View`（不含 `client_secret`） | 服务端 OBO 内存换票，禁入上下文与轨迹 | `T19` 掩码显示、输入框恒空 | `check_lld_v12.py` 已断言 `View` 出现 `client_secret` 即拒 | `PASS`（`DESIGN`） |

## 2. 后端、Agent 与既有核心服务边界审查

联合审查 [LLD-BACK V1.2.0](LLD-BACK-V1.2.0-治理升级.md)、[LLD-AGENT V1.2.0](LLD-AGENT-V1.2.0-治理升级.md)、[HLD V1.2.0](HLD-V1.2.0-治理升级.md) 与现有平台实现（[tool-catalog.json](lld/tool-catalog.json)、[senly/agent/tool_registry.py](../services/platform/src/senly/agent/tool_registry.py)、[senly/tooling/mcp.py](../services/platform/src/senly/tooling/mcp.py)）：

| 审查对象与既有边界 | 发现问题与修复结果 | 复验依据 |
|---|---|---|
| **`ToolRegistry` 枚举与 `Plan` 零工具约束**（`tool_registry.py:59-67`、`tool-catalog.json`） | **`TRB-U02`（P0 已修复）**：原增量文档曾把工具 `side_effect` 误写为 `READ_ONLY`/`PLATFORM_STAGE_ONLY` 并让 `Plan Agent` 直接调用 `stage_ontology_action`，与既有 `ToolRegistry.resolve()`（`Plan` 禁止任何工具、`side_effect` 限于 `READ`/`PLATFORM_WRITE`/`EXTERNAL_WRITE`）冲突。现已统一修正为 `READ`（扩展 `_EXPLORE_TOOLS`）与 `PLATFORM_WRITE`（由受控执行/编排步调用，`Plan` 保持纯规划输出 `ActionProposalIntent`） | `HLD V1.2.0 §2.2`、`LLD-AGENT V1.2.0 §1/§3/§5` |
| **MCP 安全网关与既有 `McpGateway` 复用**（`senly/tooling/mcp.py:71`） | **`TRB-U03`（P0 已修复）**：原增量文档拟建独立 `McpDriftGateway` 模块；已修正为直接包裹复用仓库既有 `senly.tooling.mcp.McpGateway`（沿用其 `PROTOCOL_VERSIONS`、`tooling.mcp_service` 与 `MCP_WRITE_SCOPE_DENIED`），在其出站与定时发现层挂接 `rfc8785` 规范化快照对比与 `DriftBlocked` 熔断 | `HLD V1.2.0 §2.2`、`LLD-BACK V1.2.0 §4.2` |
| **6 挂载点 JSON-AST 字段覆写**（`governance-upgrade-v1.8.0.schema.json`） | **`TRB-U05`（P1 已修复）**：原型 `HK-003`/`HK-006` 使用了 `approval.valid`、`schema.valid(output)` 语义，而 Schema 原正则缺少 `approval`/`schema` 前缀；已扩充白名单前缀并由 `check_lld_v12.py` 实测通过 | `governance-upgrade-v1.8.0.schema.json`、`check_lld_v12.py` |
| **已有基础设施复用（零平行权威）** | **PASS**：确认 `HarnessProfile` / `PluginPackage` 归档复用既有 `assets.revision` 与 `CP05` 不可变版本机制；人工审批等待复用 `runtime.wait`；审计复用 `AuditStore`；异步触发与停用失效传播复用 `runtime.outbox` + PostgreSQL `LISTEN/NOTIFY`，不引入第二套任务或事件中心 | `LLD-DATA V1.2.0 §1.1`、`LLD-BACK V1.2.0 §1/§3` |

### 2.1 既有实现复用与增量扩展对照表

| 既有模块 / 能力 | 既有行为与保留责任 | V1.8.0 增量扩展方式（零推倒重来） | 兼容与副作用守卫 | 验证状态 |
|---|---|---|---|---|
| `senly/ontology`（`object_definition`、`rule_validation`、`/api/v1/objects`） | `0142` 文本对象、Rule 校验队列与 CRUD 保持可用 | 新增 `strong_object_type`、`strong_link_type`、`security_marking`、`lineage_edge`、`action_proposal` 与 `/api/v1/ontology/*` | 既有测试与 `/api/v1/objects` 调用方 100% 保留；历史记录经 `v_legacy_0142_object_readonly` 只读回读 | `NOT_RUN`（待 `0146` 迁移） |
| `senly/tooling`（`mcp.McpGateway`、`access_grants`、`/api/v1/tooling/*`） | MCP 工具登记发现、访问授权审批、只读写域守卫 | `senly/plugins` 打包签名、私有市场与漂移/OBO 网关复用 `tooling.mcp_service` 与 `McpGateway` | 漂移触发 `DriftBlocked`（绝不自动更新基线）；OAuth 换票超时 3000ms、0 重试 | `NOT_RUN`（待 `0147` 迁移） |
| `senly/agent`（`ToolRegistry`、`ContextBuilder`、`AgentStepExecutor`、`verify`） | 11 项工具、固定前缀上下文、`max_model_retries=0` | `_EXPLORE_TOOLS` 扩展 2 项本体只读工具；执行器扩展 `stage_ontology_action`；`Step` 注入 6 挂载点 AST Hook | `Plan` 保持零工具；`REPLAY` 物理关闭写工具（`external_write_count=0`） | `NOT_RUN`（待 `M-U1`） |
| `senly/quality` & `senly/assets`（`evaluation`、`revision`） | 离线评估、Skill 与 ContextProfile 不可变修订 | 接入 `OnlineEvalRule`（每日 Token 硬上限）、脱敏 `GoldenSampleCandidate`、`PluginPackage` 引用 `assets.revision` | 仅在 `sanitized_confirmed=true` 且质量负责人批准后生成数据集新草稿，禁覆写旧版 | `NOT_RUN`（待 `M-U3`） |

## 3. Agent、数据模型与既有存储迁移兼容审查

联合审查 [LLD-DATA V1.2.0](LLD-DATA-V1.2.0-治理升级.md)、[LLD-AGENT V1.2.0](LLD-AGENT-V1.2.0-治理升级.md) 与实际 Alembic 迁移脚本（`0142_data_product_revisions`—`0144_approval_application_title`、`senly/ontology/store.py`）：

1. **`0142` 兼容视图与类型转换修复（`TRB-U01` · P0 已修复）**：`senly/ontology/store.py` 证实仓库现有表名为 `ontology.object_definition`（且范围列类型为 `String(36)`）。已修正 `ontology.v_legacy_0142_object_readonly` 改为直接查询 `ontology.object_definition` 并将 `environment_id::uuid` / `organization_id::uuid` 显式转换对齐；同时在 `ontology.strong_object_type` 新增 `legacy_object_id` 承接渐进结构化升版。
2. **连续 Alembic 迁移链**：现有数据库 head 为 `0144_approval_application_title`；增量迁移按 `0145_harness_governance` → `0146_ontology_strong_typing` → `0147_plugin_mcp_gateway` 顺序延续，全部 38 条 DDL/CTE/锁序 SQL 语句已通过 `pglast.parse_sql` 语法解析。
3. **三域 RLS 纵深隔离与权限下推**：新增核心运行表均启用 `ENABLE / FORCE ROW LEVEL SECURITY`，由运行角色（`NOSUPERUSER`、`NOBYPASSRLS`）配合服务层 `SecurityMarking` 在属性投影（`REDACT_FIELD`）与多跳遍历（`DENY_403_TRUNCATE`）双重生效；递归 CTE `lineage_walk` 检测有向环（409）并在破坏性变更时在同一事务锁定下游 `REVALIDATION_REQUIRED`。
4. **双闭环防污染**：在线评估在 `runtime.outbox` 异步通道运行，受规则级 `daily_token_budget` 硬上限截流；低分样本须经正则脱敏设 `sanitized_confirmed=true` 并由 `J13` 人工批复后才生成数据集新草稿。

## 4. 综合评审决议、整改闭环与下游交接

**评审决议：`CONDITIONALLY_APPROVED`（限定 `DESIGN_REVIEW` 范围，V1.8.0/V1.2.0 增量设计与 V1.7.0/V1.1.0 既有基线已完成一致性对齐，可进入 `S007` 正式工单分解规划阶段；生产与工程运行验收仍保持 `NOT_RUN`）。**

### 4.1 跨文档联合审查发现与整改闭环台账（`TRB-U01—TRB-U07`）

| 问题 ID | 发现位置与对比基准 | 冲突描述 | 严重等级 | 修复结果与复验状态 | 责任归属 |
|---|---|---|---|---|---|
| `TRB-U01` | `LLD-DATA-V1.2.0 §4.2` ↔ `senly/ontology/store.py` & `migrations` | 遗漏复用真实表名 `ontology.object_definition` 与既有 `runtime.wait` / `governance.audit_event` / `assets.revision` / `tooling.mcp_service` 关联列 | **P0** | **CLOSED（已修复并复验）**：视图直读 `ontology.object_definition`、`strong_object_type` 加 `legacy_object_id`、补齐外键关联列，`pglast` 38 条通过 | `S005-1` / `LLD-DATA-V1.2.0` |
| `TRB-U02` | `LLD-AGENT-V1.2.0 §3/§5` ↔ `tool-catalog.json` & `tool_registry.py` | 错用 `READ_ONLY`/`PLATFORM_STAGE_ONLY` 且违背 `Plan` 零工具红线 | **P0** | **CLOSED（已修复并复验）**：改为 `READ`（扩展 `_EXPLORE_TOOLS`）与 `PLATFORM_WRITE`（由执行步调用，`Plan` 仅输出规划） | `S004` / `S005-3` |
| `TRB-U03` | `HLD-V1.2.0 §2.2` & `LLD-BACK-V1.2.0 §4.2` ↔ `tooling/mcp.py` | 未显式复用既有 `senly.tooling.mcp.McpGateway` 而拟另起网关类 | **P0** | **CLOSED（已修复并复验）**：明确包裹扩展既有 `McpGateway` 与 `tooling.mcp_service` | `S004` / `S005-2` |
| `TRB-U04` | `LLD-BACK-V1.2.0 §2/§4` ↔ `ontology/api.py` & 既有路由 | 未写明既有路由并存策略与带双引号整型 ETag 格式 | **P1** | **CLOSED（已修复并复验）**：明确双路由并存与 `r'^"[1-9][0-9]*"$'` 引号 ETag 规范 | `S005-2` |
| `TRB-U05` | `governance-upgrade-v1.8.0.schema.json` ↔ 原型 `J09`/`J10` | `HookAstNode.field` 缺少 `approval`/`schema` 前缀；`HarnessProfilePatchInput` 要求全部字段致 `Canary` 无法局部修改 | **P1** | **CLOSED（已修复并复验）**：扩充 AST 前缀并改为 `minProperties=2` 局部补丁，已通过 `check_lld_v12.py` 实测 | `S005` 共享 Schema |
| `TRB-U06` | `LLD-FRONT-V1.2.0 §2/§6` ↔ `shared.schema.json` & `S003` 原型 | 原型 `N20` 批准直达 `Verified` 需明确不可直接套用于正式前端，且需显式绑定 `action.updated`/`audit.updated` | **P1** | **CLOSED（已修复并复验）**：补全异步 `CP03` 推进与 `StreamEvent` 映射约束 | `S005-4` |
| `TRB-U07` | `design/PRD-V1.8.0`、`design/validate_*.py`、`planning/validate_plan.py` | 增量文件当前采用不破坏 V1.7.0 脚本基线的独立文件形式，主基线脚本尚只校验 39 FR / 288 页 / 4 份原 LLD | **P2（转 `S007` 计划合入）** | **OPEN_HANDOFF**：按 `PRD-V1.8.0 §13.3` 在 `S007` 正式登记 `UPG-T01—T11` 时合并主基线并同步更新脚本基线计数与 `LLD索引.md` | `S007` 规划统筹 |

### 4.2 需求覆盖与证据适用性汇总

| 审查维度 | 适用性与当前结论 | 依据与边界声明 |
|---|---|---|
| 既有基线不变性（`FR01—FR39`、288 页、128 BDD、`FR16=INACTIVE`） | `APPLICABLE / PASS`（设计结构） | `validate_plan.py`、`validate_design_documents.py`、`validate_prd_traceability.py --scope prd` 全数 `PASS` |
| 增量覆盖（`FR40`、`FR41`、`FR42`、`CP24—CP26`、`WF21—WF23`、14 页、18 BDD、`NFR18—21`） | `APPLICABLE / PASS`（设计结构与原型交互） | `check_hld_v12.py`、`check_lld_v12.py`、`check_s003_v18.py`、`governance-v11-integration.cjs` 全数 `PASS` |
| 真实数据库迁移、Python 后端实施与端到端联调 | `APPLICABLE / NOT_RUN` | 对应 `0145—0147` 迁移与 `DATA-09`、`DATA-10`、`DATA-11`、`DATA-12`、`BACK-10`、`BACK-11`、`BACK-12`、`BACK-13`、`AGENT-09`、`AGENT-10`、`AGENT-11`、`AGENT-12`、`FRONT-11`、`FRONT-12`、`FRONT-13`、`FRONT-14`、`V10` 待 `S008—S011` 实施验证 |
| 视觉比对与外部生产接入（`ENV01—ENV06`） | `NOT_RUN` | 遵守当前授权，`visual_validation=NOT_RUN`、`production_integration=NOT_RUN` |

### 4.3 准入条件与 `S007` 交接清单（`C01—C10`）

继承 [基线 TRB 报告 §4.2](TRB评审报告.md#42-条件责任与复核入口) 的 `C01`、`C02`、`C03`、`C04`、`C05`、`C06`、`C07`，增量补充 `C08—C10` 作为后续 `S008—S011` 放行前置条件：

| 条件编号 | 责任岗位与阶段 | 必须交付的验证证据 | 关联增量检查 |
|---|---|---|---|
| `C08 / HLD-U07` | 身份安全与 `CP26` 负责人（`S008`/`S010`） | 外部（或 `SIMULATED`）OAuth 2.1 OBO 换票连通、撤权即时阻断（401/403）及 Secret 零泄露扫描证据 | `BACK-12`、`FRONT-14`、`AC13` |
| `C09 / HLD-U08` | 集成与安全审核团队（`S008`/`S010`） | 远端 MCP 发现基线比对、工具增删/Schema/描述篡改触发 `DriftBlocked`、管理员重审或吊销联动实例停用实测 | `BACK-11`、`AGENT-09`、`AC13` |
| `C10 / HLD-U09 & V10` | 运维、质量与全链路工程团队（`S008`/`S009`/`S011`） | `0145—0147` 迁移 + `0142` 只读兼容、`OSS07` 清理回执、全链路 30 任务库存异常 `StarterPack` 垂直样板 `SIMULATED` 闭环及 `NFR18—21` 实测 | `DATA-09—12`、`BACK-10/13`、`AGENT-10—12`、`FRONT-11—13`、`V10` |

**向 `S007` 移交执行事项**：按 [完成目标](../planning/完成目标.md) 与 [实施任务](../planning/implementation-tasks.md) 建立 `UPG-T01—T11` 正式工单、更新 [LLD索引.md](LLD索引.md) 登记 V1.2.0 增量设计与 `governance-upgrade-v1.8.0.schema.json`、并在 `S008` 启动时将 V1.8.0 主数据/页面映射合入主基线校验脚本（`TRB-U07`）。
