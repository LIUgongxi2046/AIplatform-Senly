# Senly / HeySenly 后端详细设计与安全网关规范（LLD-BACK V1.2.0 治理升级增量）

| 文档属性 | 当前值 |
|---|---|
| 版本与日期 | LLD-BACK V1.2.0（治理升级增量），2026-12-03 |
| 执行模式 | UPDATE / CREATED / PROPOSED；能力类型 `DESIGN` |
| 需求依据 | [PRD V1.8.0 治理升级增量](PRD-V1.8.0-治理升级.md)（SHA-256 `661caf9f1c468cc859074a75fc1c06df1c62dec5cc57871ab3fce29616425152`） |
| 架构与数据 | [HLD V1.2.0](HLD-V1.2.0-治理升级.md)（SHA-256 `63b36b82e02f40900bee3bd8e2472ae433da6ba77ccdbb6b06488e45f2236486`）、[LLD-DATA V1.2.0](LLD-DATA-V1.2.0-治理升级.md)、[V1.8.0 增量 Schema](lld/governance-upgrade-v1.8.0.schema.json)（SHA-256 `2d017c3015e80ad133cc60ca23c37024c351c31caeaf6a508bac8084c87f46af`） |
| 继承基线 | [LLD-BACK V1.1.0](LLD-BACK.md)、[共享 Schema](lld/shared.schema.json)、[V1.8.0 页面映射](prd-prototype-map-v1.8.0.csv) |
| 技术基线与状态 | 纯 Python 3.12 / FastAPI / Pydantic v2 / SQLAlchemy 2 / Alembic（`pyproject.toml`）；联调与集成验收保持 `NOT_RUN` |

## 1. 上游资产映射与模块化进程边界

V1.8.0 后端全量采用仓库既有纯 Python 工程基线（`services/platform/src/senly/*`，不引入 Java 或其他语言运行时），将 `CP24—CP26` 按模块化单工程部署于现有管理 API、运行 API、连接器 Worker 与异步治理 Worker 进程中：

| 模块目录（`services/platform/src/senly/`） | 负责 CP / FR | 核心服务类与边界 | 进程归属与外部凭证隔离 |
|---|---|---|---|
| `harness`（新增，`CP24`） | `FR40` / `J09—J13` | `ProfileService`、`HookAstCompiler`、`HookEngine`、`ReplayService`、`OnlineEvalService`（协同 `senly/quality`） | 管理 API 写配置；运行 Worker 与连接器进程内只读求值 Hook；核心审计复用 `AuditStore` 写 `governance.audit_event`，异步事件走 `runtime.outbox` |
| `ontology`（升级，`CP25`） | `FR41` / `N17—N20` | `StrongOntologyService`、`SecurityMarkingEvaluator`、`LineageBlockingService`、`ProposalStagingService`（沿用既有 `OntologyService` / `RuleValidationScheduler`） | 管理 API 管定义与血缘；保留 `/api/v1/objects` 与 `/api/v1/rules` 既有接口，增量开放 `/api/v1/ontology/*`；`runtime.wait` 与 `CP03` 协同执行出站写回 |
| `plugins`（新增，协同 `tooling`/`assets`，`CP26`） | `FR42` / `T15—T19` | `PluginPackageService`、`StaticSecurityScanner`、包裹复用既有 `senly.tooling.mcp.McpGateway`、`OAuthBrokerService`、`EmergencyCircuitService` | 管理 API 负责打包审核与停用（审计进 `governance.audit_event`）；保留 `/api/v1/tooling/*` 与 `/api/v1/access-grants/*`，增量开放 `/api/v1/plugins/*`；连接器 Worker 持有 `OAuthBrokerService` 解密权限 |

**启动预检扩充**：沿用 [LLD-BACK V1.1.0 §1](LLD-BACK.md#1-上游资产与服务责任)，启动时追加核验 `0145—0147` 迁移头、KMS 凭据主密钥句柄、`governance-upgrade-v1.8.0.schema.json` 注册完整性以及企业强制 Hook 基底集存在；缺少任意必须配置立即启动失败并阻断 `/health/ready`。

## 2. 安全、输入校验、幂等与并发控制

1. **Pydantic 强校验与只写凭据**：全部增量请求/响应 DTO 启用 `model_config = ConfigDict(extra="forbid")`，字段保持 `snake_case`。`CredentialBrokerBindingInput` 接收明文 `client_secret` 后即刻调用 KMS/AEAD（`cryptography`）加密为 `client_secret_cipher` 与脱敏掩码 `secret_mask`，响应 DTO `CredentialBrokerBindingView` 与日志严格排除原始密钥字段。
2. **乐观锁与幂等键**：所有产生状态变化的 POST/创建操作要求 `Idempotency-Key`（同键异体返回 409 `IDEMPOTENCY_CONFLICT`）；所有 `HarnessProfile` 保存、`HookPolicy` 启停、样本批复、提案决定、漂移重审与全域紧急停用写操作强制校验 `If-Match` 请求头。`If-Match` 严格沿用既有 `senly/ontology/api.py` 的带双引号整型 ETag 格式（`r'^"[1-9][0-9]*"$'`），缺失返回 428，与当前整数 `version` 不匹配返回 409 `VERSION_CONFLICT` 且不丢失前端编辑态。
3. **受控 JSON-AST 静态编译器与复杂度限制**：`HookAstCompiler` 仅允许 `HookAstNode` 白名单操作（`all/any/not/cmp`）与登记上下文前缀，最大嵌套深度 `<= 6`、节点总数 `<= 32`，编译失败返回 `422 HOOK_AST_INVALID`。`PluginManifest` 签名摘要强制经 `rfc8785.dumps()` 规范化计算 SHA-256，工具输入 Schema 强制校验 `additionalProperties=false`，发现任意 `shell`/`sql`/未登记 `http` 工具或描述提示词注入特征即判 `ScanFailed`。
4. **职责分离强制拦截（403）**：`PluginPackage` 审核检查 `current_principal_id != package.submitted_by`（同时在 DB 层设 `CHECK` 双保险）；普通开发者尝试修改或停用 `scope='ENTERPRISE_MANDATORY'` Hook 或签核 `McpDriftRecord` 时直接返回 `403`。

## 3. 事务边界与并发锁序

承接 [HLD V1.2.0 §4.2](HLD-V1.2.0-治理升级.md#42-增量事务边界t08t11) 定义的 `T08—T11`，数据库事务始终保持短事务提交，**禁止在事务内发起任何网络 I/O**：

| 事务 | 固定加锁顺序（防冲突） | 事务内原子写入 | 事务外动作与广播 |
|---|---|---|---|
| `T08` 配置发布与全域停用 | `profile_revision` / `plugin_package` → `plugin_installation`（按 `installation_id` 升序）→ `emergency_disable_receipt` | 校验 `If-Match` 版本、更新发布/停用状态、写入不可变审计与 `Outbox` | 提交后执行 `NOTIFY senly_gov_invalidation`，多实例接收后立即清除本地指针 |
| `T09` Hook 裁决与轨迹固化 | `hook_decision_record`（仅插入）→ `runtime.step` / `runtime.run` → `trajectory_snapshot` | 同事务记录 `HookDecisionRecord`、`Run` 终态与脱敏轨迹元数据 | 若 `OnlineEvalRule` 命中且未超每日上限，异步投递 `Outbox` 唤醒 `OnlineEvalWorker` |
| `T10` 本体血缘变更与阻断 | 按 `(upstream_kind, upstream_id)` 固定排序锁定 `strong_object_type` → `lineage_edge` | `WITH RECURSIVE` 判环（含环回滚返回 409）→ 将全部受影响下游边置 `REVALIDATION_REQUIRED` | 事务外通知受影响应用/插件负责人前往 `N19` 复验 |
| `T11` 提案暂存与写回交接 | 按 `business_key` 锁 `action_proposal` → 读 `strong_object_type` 当前版本 | `ApprovalPending` 批准后核验 `current_source_version == staged_source_version`；一致则锁定 `business_key` 转 `Dispatching` 并写入 `integration.action_intent`（`T04`） | 事务外由连接器 Worker 经 `CP26` 网关出站写入 ERP/WMS，回读后另起短事务更新终态或 `Unknown` |

```sql
SELECT installation_id, version, state
FROM plugins.plugin_installation
WHERE environment_id = $1
  AND organization_id = $2
  AND state IN ('Active', 'DriftBlocked')
ORDER BY installation_id ASC
FOR UPDATE;
```

## 4. 增量 REST 接口、错误语义与外部集成协议

### 4.1 增量内部 REST 接口族与既有路由并存矩阵

为保持既有调用方零中断，V1.8.0 采用增量路由并存扩展方式：既有 `/api/v1/evaluations/*`（`J01—J08`）、`/api/v1/objects` & `/api/v1/rules`（`N07—N14`）、`/api/v1/tooling/*` & `/api/v1/access-grants/*`（`T01—T14`）保持原样继续服役，以下增量路由服务 `J09—J13`、`N17—N20`、`T15—T19`：

| 方法与路径 | 请求 / 响应 Schema（`$ref` `governance-upgrade-v1.8.0.schema.json`） | 授权角色与核心校验语义 |
|---|---|---|
| `GET /api/v1/harness/profiles` / `POST .../clone` | 查询列表 / 克隆输出 `#/$defs/HarnessProfileRevision` | `developer`/`governance` 可读；不可原地修改 `Active`/`Disabled`（409 `IMMUTABLE_REVISION`） |
| `PATCH /api/v1/harness/profiles/{profile_id}` | `#/$defs/HarnessProfilePatchInput` → `#/$defs/HarnessProfileRevision` | `Canary` 仅允许改 `canary_pct`；需 `If-Match`（409/428） |
| `POST /api/v1/harness/profiles/{profile_id}/publish` / `.../rollback` | 发布要求 `offline_gate_status=Passed`（否则 422）；回滚仅限 `Canary` | 在途历史 Run 保持启动时绑定修订，不受新指针影响（`BR31`） |
| `GET/POST/PATCH /api/v1/harness/hooks`、`GET /api/v1/harness/hooks/audit` | `#/$defs/HookPolicyDefinition` / `#/$defs/HookDecisionRecord` 分页 | 开发者停用企业强制 Rule 返回 403；AST 非法返回 422 |
| `POST /api/v1/harness/sandboxes/runs/{job_id}/reclaim` | 更新 `cleanup_status=Cleaned` 并返回 `#/$defs/SandboxExecutionRecord` | 仅 `governance` 可执行强制回收 |
| `POST /api/v1/harness/trajectories/{id}/replay` | `#/$defs/TrajectoryReplayRequest` → `#/$defs/TrajectoryReplayDiff` | 强约束 `external_write_count=0`，固定工具观察不入库 |
| `PATCH /api/v1/harness/eval/rules/{id}`、`POST .../candidates/{id}/decision` | `#/$defs/OnlineEvalRule`、`#/$defs/CandidateReviewInput` → `#/$defs/GoldenSampleCandidate` | 仅批复 `sanitized_confirmed=true` 样本，写入目标数据集新草稿（禁止覆盖旧集） |
| `GET/POST /api/v1/ontology/types`、`POST .../packs/export`、`POST .../packs/import` | `#/$defs/ObjectTypeDefinition`、`#/$defs/OntologyPack` | 缺单位/主键/映射返回 422 `SOURCE_MAPPING_MISSING`；兼容回读 `0142` 视图 |
| `POST /api/v1/ontology/markings/simulate`、`GET/POST .../lineage` | `#/$defs/SecuritySimulationRequest` → `#/$defs/SecuritySimulationResult`、`#/$defs/LineageEdge` | 试算只读不写库；血缘含环返回 409；上游变更自动标红下游 |
| `GET /api/v1/ontology/proposals`、`POST .../decision`、`POST .../query-action` | `#/$defs/ActionProposal`、`#/$defs/ActionProposalDecisionInput` | 严格按当前审批人或 `governance` 过滤（跨范围 403）；退回必填 `reason`；`Unknown` 仅许只读 `query_action` |
| `GET /api/v1/plugins/market`、`POST .../packages/{id}/scan`、`POST .../approve` | `#/$defs/PluginPackage`、`#/$defs/PluginScanIssue` | 业务岗位只返回 `Published`；`ScanFailed` 禁审（422）；提交人自审返回 403 `SELF_APPROVAL_DENIED` |
| `POST /api/v1/plugins/installations`、`PATCH .../canary`、`POST /api/v1/plugins/emergency-disable` | `#/$defs/PluginInstallRequest`、`#/$defs/EmergencyDisableRequest` | `emergency-disable` 需 `governance` + `If-Match` + 非空 `reason`，即时触发全链路拒绝 |
| `GET /api/v1/plugins/mcp-drifts`、`POST .../decision`、`PUT/GET /api/v1/plugins/credentials`、`GET /api/v1/plugins/metrics` | `#/$defs/McpDriftRecord`、`#/$defs/McpDriftDecisionInput`、`#/$defs/CredentialBrokerBindingInput` → `View`、`#/$defs/PluginMetricSummary` | 普通开发禁签核漂移（403）；`CredentialBrokerBindingView` 永不返回明文 `client_secret` |

### 4.2 外部集成防线（MCP 防漂移与 OAuth 2.1 OBO 网关）

- **MCP 安全网关协议（包裹扩展既有 `senly.tooling.mcp.McpGateway` + `OSS01`）**：不另建独立 MCP 客户端，直接在既有 `services/platform/src/senly/tooling/mcp.py` 的 `McpGateway`（复用 `PROTOCOL_VERSIONS = ("2026-07-28", "2025-11-25")`、`tooling.mcp_service`、`McpDiscoveryView` 与 `MCP_WRITE_SCOPE_DENIED`）上挂接规范化快照对比层。连接器发起 `tools/call` 前与 `McpDriftMonitorWorker` 周期巡检均拉取远端元数据（超时 `5000ms`、自动重试 `0` 次），经 `rfc8785.dumps()` 计算 SHA-256 与基线比对。一旦发现哈希不一致或超时不可达，**立即阻断出站**，在短事务写入 `McpDriftRecord`（含 `mcp_service_id`）并置 `PluginInstallation.state = 'DriftBlocked'`，向 `PreToolUse` 返回结构化 `ErrorEnvelope(code='MCP_DRIFT_BLOCKED', recovery_action='CONTACT_OWNER', retryable=false)`。
- **OAuth 2.1 On-Behalf-Of 换票协议（复用 `Authlib` + `httpx`）**：连接器 worker 从企业 KMS 解密读取 `client_secret_cipher`，在受控内存中以当前登录员工的可信主体断言向 IdP `token_endpoint` 发起短时换票（超时 `3000ms`、禁止重试 `0` 次、TLS >= 1.2/1.3 验证）。换票失败（HTTP 401/403）或员工已撤权时立即拒绝出站，返回 `ErrorEnvelope(code='OBO_DELEGATION_DENIED', recovery_action='REAUTHENTICATE', retryable=false)`，并严格禁止将任何上游响应头或原始 Token 串写入异常消息与日志。

## 5. 治理状态机与编排生命周期承载

```mermaid
stateDiagram-v2
    [*] --> Staged : "stage_ontology_action"
    Staged --> RuleValidated : "前置强类型与业务规则通过"
    Staged --> Failed : "规则缺失"
    RuleValidated --> ApprovalPending : "写入持久 Wait"
    ApprovalPending --> Rejected : "人工退回(必填依据)"
    ApprovalPending --> Expired : "超期释放"
    ApprovalPending --> Failed : "审批后源版本变更"
    ApprovalPending --> Approved : "批准且版本一致"
    Approved --> Dispatching : "T11/T04 锁定业务键"
    Dispatching --> Verified : "源回执成功 + PostToolUse通过"
    Dispatching --> Unknown : "出站超时/源未明"
    Unknown --> Verified : "只读 query_action 确认已建单"
    Unknown --> Failed : "只读 query_action 确认未生效"
```

- **编排衔接约束**：`ActionProposal` 与 `PluginInstallation` 的权威持久化、锁版本更新与事件投递由后端承担；LangGraph（`OSS08`）节点编排、6 挂载点顺序求值与 `REPLAY` 固定观察替换细则引用 [LLD-AGENT V1.2.0](LLD-AGENT-V1.2.0-治理升级.md) 唯一规范。当处于 `REPLAY` 模式时，后端连接器执行器开关物理禁用所有具备外部副作用的工具调用（`external_write_count = 0`）。

## 6. 缓存边界与异步 Worker 隔离

1. **失效传播机制（满足 `NFR19`）**：已发布不可变资产（`HarnessProfile` 文本、`PluginPackage` 归档、`OntologyPack`）按 SHA-256 在进程内缓存；生效指针与熔断开关（`PluginInstallation.state`、`emergency_disable_receipt`、`McpDriftRecord.status`）禁止长 TTL 盲目信任。管理 API 提交状态变更事务时同步发送 PostgreSQL `LISTEN/NOTIFY`（`senly_gov_invalidation`），工作节点收到通知或达到短窗口检查点即回表核验权威版本。
2. **异步评估与漂移巡检隔离**：`OnlineEvalWorker` 与 `McpDriftMonitorWorker` 采用独立数据库连接池配额与异步队列（复用 `SELECT ... FOR UPDATE SKIP LOCKED` 短事务领取，网络请求放事务外）。评估消费严格先按 `budget_day` 原子校验 `used_tokens_today + est_tokens <= daily_token_budget`，超限即跳过并标记规则待调额，绝不影响主运行表与业务响应时延。

## 7. 可观测性、OpenTelemetry 白名单与告警

复用 [HLD V1.1.0 §3.3](HLD.md#33-组件采用清单与工程交接) `OSS06`（OpenTelemetry SDK + OTLP Exporter），7 类新增埋点事件由 `Outbox` 投影并仅输出脱敏标识符：

| 事件名称 | 触发点与必须字段白名单 | 分级告警阈值建议（`PROPOSED` / `NOT_RUN`） |
|---|---|---|
| `harness.hook.evaluated` | `environment_id`, `organization_id`, `run_id`, `step_id`, `mount_point`, `policy_id`, `decision`, `latency_ms` | P1：单挂载点连续 `Deny` 异常飙升或求值 P95 > 50ms |
| `harness.trajectory.recorded` | `run_id`, `profile_id`, `profile_revision`, `final_status`, `total_tokens`, `snapshot_checksum` | P1：终态 Run 缺少匹配 `TrajectorySnapshot`（审计缺口） |
| `harness.eval.loop_synced` | `eval_mode`, `rule_id`, `candidate_id`, `verdict` | P1：在线规则触发 `daily_token_budget` 硬上限暂停 |
| `ontology.lineage.impact_blocked` | `upstream_id`, `downstream_id`, `downstream_kind`, `revalidation_state` | P2：存在长期未处理 `REVALIDATION_REQUIRED` 的阻断应用 |
| `ontology.action_proposal.transitioned` | `proposal_id`, `action_type_ref`, `state`, `staged_source_version`, `cp03_action_id` | P0：`Unknown` 核查连续超期或出现版本冲突出站拦截事件 |
| `plugin.mcp.drift_detected` | `installation_id`, `mcp_service_name`, `drift_kind`, `baseline_digest`, `remote_digest` | P0：触发 `DriftBlocked` 即刻通知安全审核员（`T18`） |
| `plugin.emergency_disabled` | `scope`, `target_organization_id`, `actor_id`, `reason` | P0：全域/组织停用立即广播通知并校验多实例清理回执 |

## 8. 后端工程与 QA 验收清单

| 验收 ID | 验收内容与测试方法 | 预期可观察结果 | 当前状态 |
|---|---|---|---|
| `BACK-10` | `T08—T11` 短事务、`If-Match` 409/428、不可变 `Active` 修订保护及固定加锁序并发压测 | 不匹配版本返回 409 且保留前端未提交字段；`Active` Profile 写更新返回 409 `IMMUTABLE_REVISION`；并发停用与审批无事务冲突 | `NOT_RUN` |
| `BACK-11` | `T15—T18` 插件静态安全扫描、`SELF_APPROVAL_DENIED`（403）、MCP 快照篡改触发 `DriftBlocked` 与 `T18` 吊销联动 | 宽松 Schema 与提示注入 100% 判 `ScanFailed`；开发者自审 403；远端加工具或改描述立即阻断并写 `McpDriftRecord`；吊销同步更新安装为 `EmergencyDisabled` | `NOT_RUN` |
| `BACK-12` | `T19` OAuth 2.1 `CredentialBrokerBinding` 加密保存、On-Behalf-Of 换票成功与撤权拒绝、响应与日志扫描 | `CredentialBrokerBindingView`、ErrorEnvelope 与轨迹/Trace 均 0 次出现明文 `client_secret` 或 OAuth Token；撤权用户换票立即 401/403 拒止 | `NOT_RUN` |
| `BACK-13` | `NFR19` 全域停用与在途 Run 并发竞态、`N20` `ActionProposal` 源版本漂移与 `Unknown` 核查测试 | 停用事务提交后新 Step 在 `PreToolUse` / `InputAdmission` 100% 拒绝；版本漂移转 `Failed`；`Unknown` 仅许只读 `query_action` 核查绝不重发 | `NOT_RUN` |
