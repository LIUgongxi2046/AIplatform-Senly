# API 与集成指南

## OpenAPI 与事件

FastAPI 后端在自身 HTTP 监听地址提供 `/openapi.json` 和 `/docs`。以启动日志中的 `backend_origin` 获取当前进程生成的规范。预览 Web 入口只代理业务 API 与指定本机认证路径，因此从后端地址读取规范。

| 内容 | 机器规范 | 服务器入口 |
|---|---|---|
| 会话、登录、岗位范围、登出 | [Core OpenAPI 3.1](../services/platform/openapi/core.openapi.json) | [identity/application.py](../services/platform/src/senly/identity/application.py) |
| Run、快照、流程决定、SSE | [Runs OpenAPI 3.1](../services/platform/openapi/runs.openapi.json)、[共享事件 Schema](../design/lld/shared.schema.json) | [runtime/api.py](../services/platform/src/senly/runtime/api.py) |
| 模型验证人工复核 | [Model Verification OpenAPI 3.1](../services/platform/openapi/model-verification.openapi.json) | [model_gateway](../services/platform/src/senly/model_gateway/) |
| V1.8.0 三域治理接口（Harness / 本体 / 插件网关） | [V1.8.0 治理升级 Schema](../design/lld/governance-upgrade-v1.8.0.schema.json) | [harness/api.py](../services/platform/src/senly/harness/api.py)、[ontology/governance_api.py](../services/platform/src/senly/ontology/governance_api.py)、[plugins/api.py](../services/platform/src/senly/plugins/api.py) |
| 知识、目录、授权、计量等 | [资源描述](../services/platform/openapi/)、[领域 Schema](../design/LLD索引.md) | [正式平台路由](../services/platform/src/senly/) |

`*.resources.json` 提供项目生成工具的领域描述。使用当前进程的 OpenAPI 查看已登记的路由和请求类型。FastAPI 自动生成的 Run 事件响应标注为 `application/json`，客户端应使用 Runs OpenAPI 中的 `text/event-stream` 及共享事件 Schema 处理该端点。写入权限和错误处理依据对应路由。

## 浏览器与服务身份

1. 浏览器从 `GET /api/v1/auth/login` 开始，完成身份提供方回调后通过 `GET /api/v1/session` 读取会话。尚未选定工作范围时，使用 `POST /api/v1/session/scope` 提交当前环境、组织、任职、岗位、用途及版本。
2. 浏览器写请求携带会话 Cookie、当前页面 `Origin`，并把同会话的 `senly_csrf` 值送入 `X-CSRF-Token`。具体写接口声明 `Idempotency-Key` 时，重读同一业务请求沿用原键和原输入。对 `/api/v1/ontology` 等受控路由，非只读方法（`method not in {"GET", "HEAD", "OPTIONS"}`）按 Fail-Closed 规则执行 Cookie CSRF 校验。
3. 服务身份使用受控入口提供的 Bearer 令牌，调用方具备登记的作用范围与授权。从响应读取错误 `code`、`request_id` 和 `recovery_action`。收到认证、权限或版本错误时，核对当前会话与目标记录后按响应指示处理。

## 知识审核示例

从同一个 SIMULATED HTTPS 入口建立两个独立会话，分别由员工和审核人员操作。下表路径均以 `/api/v1/knowledge` 开头。

| 角色 | 请求 | 成功结果及后续读取 |
|---|---|---|
| 员工 | `POST /documents` | HTTP 201。保存个人知识草稿，读取 `doc_id`、`doc_version` |
| 员工 | `POST /documents/{id}/submit` | HTTP 202。按原版本提交，读取 `submission_id`、`snapshot_version` |
| 审核人员 | `POST /submissions/{id}/review` | HTTP 200。审批请求携带 `snapshot_version`、决定、理由和证据引用。批准后示例读取 `published_doc_id` |
| 员工 | `GET /documents/{id}`、`GET /documents/{id}/index` | HTTP 200。按发布后的知识编号回读正文、来源、发布状态及索引清单 |

写操作的幂等键长度为 1—128。回读请求依据当前权限处理。可执行示例和处理方式见[知识审核脚本](../deploy/knowledge_example.py)与[运维手册](operations/knowledge-and-agent.md)。

## Run、SSE 与 Webhook

- `POST /api/v1/runs` 返回 HTTP 202 和原 Run 的 `run_id`、`cursor`。客户端通过 `GET /api/v1/runs/{run_id}/snapshot` 读取现状，再用 `GET /api/v1/runs/{run_id}/events` 订阅 `text/event-stream`。
- 恢复事件时可传服务端发出的 `cursor` 或事件标识对应的 `Last-Event-ID`。同时发送时两者须指向同一位置。位置过期时根据错误回读快照。人工决定使用原 Run 和 Wait 资源，按同一 `run_id` 核对后续状态及结果。
- 入站签名事件使用 `POST /api/v1/triggers/{trigger_id}/events`，GitHub Push 有独立的 `/github` 入口。发布方配置、签名凭证引用、身份、验签和原回执读取见[工程运维中的触发器说明](operations/engineering.md)。

## V1.8.0 治理升级接口

V1.8.0 在正式装配入口挂载三域治理路由（[harness/api.py](../services/platform/src/senly/harness/api.py)、[ontology/governance_api.py](../services/platform/src/senly/ontology/governance_api.py)、[plugins/api.py](../services/platform/src/senly/plugins/api.py)），写接口均校验工作范围版本、权限及幂等键，错误码随 JSON 响应体返回。

### Harness 工程治理（`/api/v1/harness`）

| 路径 | 方法与职责 | 权限、并发与关键响应 |
|---|---|---|
| `/profiles`、`/profiles/{profile_id}`、`/profiles/{profile_id}/clone` | 读取修订列表、修改配置与克隆（HTTP 201） | 修改返回 `ETag`，克隆与写操作检查 `harness.profile.write` |
| `/offline-evaluations?q=...` | 按评估/应用名称、编号、版本或关键字检索当前组织可见且调用方有权读取的离线评估记录 | 返回 `OfflineEvaluationOption[]`；结合调用方 `evaluation.read` 与 `application.read` 权限过滤 |
| `/profiles/{profile_id}/binding-target` | 依据当前 Profile 关联离线评估解析唯一已绑定待发布应用，用于 J09 直接绑定 | 返回 `ProfileBindingTarget` |
| `/profiles/{profile_id}/validate` | 提交离线门禁验证（`OfflineGateInput`） | 核验 `harness.profile.write` 及调用方对目标 `evaluation_id`/应用读取权限，无权拒绝 `403 EVALUATION_SCOPE_DENIED` |
| `/profiles/{profile_id}/publish`、`/bind`、`/rollback` | 独立审核发布、绑定到应用及回滚 | 发布检查 `harness.profile.publish` 且禁止自审（`reviewed_by <> created_by`）；绑定检查 `harness.profile.bind` |
| `/hooks`、`/hooks/audit`、`/hooks/{policy_id}`、`/hooks/{policy_id}/mandatory` | 管理 6 挂载点 AST Hook 策略、企业强制规则与裁决审计 | `ENTERPRISE_MANDATORY` 规则在运行与管理链路均优先受保护 |
| `/sandboxes`、`/sandboxes/runs`、`/sandboxes/runs/{job_id}/reclaim` | 沙箱规格与执行台账查询及回收 | 按隔离沙箱作业编号查询 |
| `/trajectories`、`/trajectories/{snapshot_id}/replay` | Run 轨迹快照回读与按时间顺序回放 | 按当前环境与组织范围读取 |
| `/online-evals`、`/online-evals/{rule_id}`、`/golden-candidates`、`/eval/candidates/{candidate_id}/decision` | 在线评估抽样规则（HTTP 201/PATCH）与脱敏金标候选晋升决策 | 晋升检查审校权限并写入 `harness.golden_sample_candidate` |

### 本体治理与动作提案（`/api/v1/ontology`）

| 路径 | 方法与职责 | 权限、安全标记与并发约束 |
|---|---|---|
| `/packs/starter`、`/packs/export`、`/packs/import`、`/legacy-types` | 查看与导出/导入强类型 `OntologyPack`，以及只读查询 `0142` 遗留对象 | 导入（HTTP 201）校验 RFC8785 摘要并登记 `ontology_pack_import` |
| `/markings`、`/markings/{key}`、`/markings/simulate` | 维护 `SecurityMarking` 字段/对象/关系级策略并模拟角色脱敏结果 | 支持 `REDACT_FIELD` 与 `DENY_403_TRUNCATE` |
| `/graph/query`、`/graph/traverse`、`/sources/{source_id}/objects/{key}`、`/sources/{source_id}/links` | 按强类型对象与关系执行图查询、多跳遍历与源对象版本同步 | 基于当前范围与 `SecurityMarking` 裁决字段可读性与跨门店隔离 |
| `/lineage`、`/lineage/impact`、`/lineage/{edge_id}/revalidate` | 查询上下游血缘依赖、影响分析与复验解除 | `REVALIDATION_REQUIRED` 状态下阻断受影响下游执行 |
| `/proposals`、`/proposals/{key}` | 查询本人负责审批的 `ActionProposal` 列表与详情 | 仅 `approver_id == context.executor_id` 可读，否则 `403 ONTOLOGY_SCOPE_DENIED`；详情返回 `proposal`、`decision_reason` 与 `business_summary` |
| `/proposals/{key}/decision`、`/proposals/{key}/query-action` | 提交审批决定并触发 CP03 写回，或按原 `cp03_action_id` 只读核查状态 | 要求 `If-Match`、`expected_version`（失配 `409 VERSION_CONFLICT`）与 `Idempotency-Key`；与 `/proposals`、`/{key}` 统一按权限递归将受限 `parameters` 脱敏为 `[已按权限脱敏]`（含 `source_object` 缺失场景），内部 `params_digest` 保持原值不变 |
| `/{family}`、`/{family}/{key}`、`/{family}/{key}/publish`、`/{family}/{key}/disable`、`/interfaces/{key}` | 管理强类型对象类型、关系类型、语义接口与动作类型定义 | 按家族路径执行 CRUD、发布与停用；仅接口支持 `DELETE /interfaces/{key}`（HTTP 204） |

### 插件市场与 MCP 漂移网关（`/api/v1/plugins`）

| 路径 | 方法与职责 | 权限、扫描与熔断约束 |
|---|---|---|
| `/market`、`/packages`、`/packages/{key}/scan`、`/packages/{key}/approve` | 查询私有市场目录、提交插件包（HTTP 201）、执行静态扫描与独立签核 | 扫描覆盖包入口（`ENTRYPOINT_SKILL_MD`）、Schema、`input_schema`/`output_schema` 描述与 `SKILL.md` 正文注入检测（命中阻断码 `TOOL_DESC_INJECTION`）；签核禁止自审（`reviewed_by <> submitted_by`） |
| `/installations`、`/installations/{key}/canary`、`/upgrade`、`/bind`、`/rollback` | 管理组织级安装、灰度比例、版本升级、应用绑定与回滚 | 安装态受 `Active` / `DriftBlocked` / `EmergencyDisabled` 控制 |
| `/emergency-disable/impact` | 统计当前组织将受紧急停用影响的生效安装数量、组织编号、组织名称与平台全域汇总数 | 要求 `plugin.installation.read` |
| `/emergency-disable` | 发起组织级（`ORGANIZATION`）或全域级（`GLOBAL`）紧急停用并发送异步失效通知 | 分别检查 `plugin.disable.organization` 与 `plugin.disable.global`，记录不可变 `emergency_disable_receipt` |
| `/credentials`、`/credentials/{plugin_id}/test`、`/observability` | 维护插件 OAuth 2.1 OBO 凭据引用、连通性自检与观测指标（调用数、P95、错误率） | 接口仅返回 `secret_mask` 与 `kms_key_ref`，不回传明文或密文 |
| `/mcp-drifts`、`/installations/{key}/mcp-baselines/{service_id}`、`/mcp-drifts/{key}/decision` | 查询 MCP 漂移记录（支持 `?installation_id=<uuid>` 筛选）、建立初版基线及 Diff 重审/吊销决策 | 签核须匹配 `expected_version` 并实时拉取受控发现快照核对；吊销将服务与安装置为不可用 |
