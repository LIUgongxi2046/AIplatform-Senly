# Senly / HeySenly AI 系统概要设计与架构决策文档（HLD V1.2.0 治理升级增量）

| 文档属性 | 当前值 |
|---|---|
| 版本与日期 | HLD V1.2.0（治理升级增量），2026-12-02 |
| 执行模式 | UPDATE / CONTINUOUS_DELIVERY |
| 继承基线 | [HLD V1.1.0](HLD.md)（SHA-256 `049cb0f7412db2efc58418868731b458027b87dd8eb97c13cb4e27139ddbcf3a`） |
| 需求依据 | [PRD V1.8.0 治理升级增量](PRD-V1.8.0-治理升级.md)（SHA-256 `661caf9f1c468cc859074a75fc1c06df1c62dec5cc57871ab3fce29616425152`）及 [PRD V1.7.0](PRD.md)（SHA-256 `b951e580a014243588222511b0071d4b7ce1b0f5058e844fdc0e3927210fad8a`） |
| 界面依据 | [Senly v10 工作台](ui/new/Senly_AIplatform_v10/index.html)、[V1.8.0 原型规范](ui/new/Senly_AIplatform_v10/governance-upgrade-v11-spec.md)、[V1.8.0 页面映射](prd-prototype-map-v1.8.0.csv)（SHA-256 `6ab688759000fb00eda8ef67c2451e22bff9079340474abb22f0a54a2983e828`） |
| 代码与迁移基线 | `services/platform/src/senly/*`，Alembic 当前 head `0144_approval_application_title`（增量迁移从 `0145+` 追加，`0142` 历史本体文本定义保持只读兼容） |
| 架构状态 | CREATED / PROPOSED；能力类型 `DESIGN` |
| 工程与业务验收 | `SIMULATED` 联调、真实外部系统、`ENV01—ENV06` 生产环境与视觉比对均为 `NOT_RUN` |
| 维护责任 | S004 维护本增量文件的系统边界、模块职责、ADR-011—013 与下游交接；业务规则以 PRD V1.8.0 与 V1.7.0 为准 |

## 1. 架构目标与系统约束

### 1.1 需求交接与可行性评估

Senly / HeySenly 定位为开源企业级 AI 中台。V1.8.0 在保留 [HLD V1.1.0](HLD.md) 模块化单体工程与事务边界的基础上，将企业 Harness 运行治理（`FR40 / CP24`）、强类型企业本体治理与动作暂存写回（`FR41 / CP25`）以及企业 AI 插件管理与 MCP 安全网关（`FR42 / CP26`）内聚为**行业无关、可自托管复建的三域治理控制面**，并将既有大药业零售“库存异常处置”定位为可插拔的内置行业示例包（`StarterPack`）。

当前仓库已具备 FastAPI / SQLAlchemy / Alembic（迁移已至 `0144_approval_application_title`）、TypeScript / React / Vite 工作台以及 Electron + `senly-device` 本地执行服务，且已纳入 `rfc8785==0.1.4`、`Authlib`、`joserfc`、`cryptography`、`jsonschema[format]`、`httpx`、`langgraph` 等依赖。平台运行状态权威仍由 `runtime` 模块持有，研发交付与任务追踪沿用 [开发记录索引](../docs/development/index.md) 与 [实施任务](../planning/implementation-tasks.md)。

| 交接检查项 | 已有依据与架构处理 | 爆炸半径控制与待验证项 |
|---|---|---|
| 多端触点 | 沿用业务、开发、管理 Web 工作台（增量纳入 `J09—J13`、`N17—N20`、`T15—T19` 共 14 页）与 HeySenly 桌面端/本地执行器，新增 CLI / `StarterPack` 导入命令 | 桌面端 `BeforeLocalInput` 强制校验锁屏与换班状态；真实企业 VDI 与移动渠道按 `HLD-U05` 保持 `NOT_RUN` |
| 开源内核与 Starter Pack 分层 | 平台内核只实现强类型协议、Hook 规则引擎、插件签名注册中心、MCP 防漂移与双闭环评估；大药业场景以 `OntologyPack` + `PluginPackage` + `GoldenTaskSample` 导入验证 | 内核严禁硬编码单一行业表结构或业务分支；单仓库支持一键清空并重新导入 `SIMULATED` 示例包 |
| 三域单一权威与爆炸半径 | `CP24`（Harness）、`CP25`（Ontology）、`CP26`（Plugin/MCP）各自维护唯一写入权威；外部交易写回必须先在 `CP25` 生成 `ActionProposal` 经原审批，再经 `CP03` 携带业务唯一键出站 | 禁止 Hook 静默改写参数或自动重试外部写入；禁止跳过原审批；全域插件停用事务提交后即时拒绝新步骤准入 |
| AI 风险与安全控制 | 声明式 Hook 使用无副作用受控 JSON-AST 表达式并强制企业底线高于插件模板；MCP 工具输入强制 `additionalProperties=false` 且拦截描述注入；`SecurityMarking` 下推至图谱与 `ContextBuilder` | 远端 MCP 能力变更（`tools/list` / Schema / 描述文本）100% 阻断为 `DriftBlocked`；未脱敏样本严禁进入评估集 |
| 独立验证节点与双闭环 | `Verification` 保持只读复核与回读身份；`TrajectorySnapshot` 在测试态支持固定历史工具观察进行 `REPLAY` 对比（零外部写库）；`OnlineEvalWorker` 在事务外异步抽样 | 离线回归门禁未通过 100% 阻止应用或 Profile 发布；在线低分样本经 PII/凭据脱敏并由质量负责人人工批复后才生成数据集新修订 |

### 1.2 系统范围与责任

本增量设计覆盖 `FR40—FR42`、`CP24—CP26`、`WF21—WF23`、`BR31—BR42`、`E7—E12`、`NFR18—NFR21`、`AC11—AC13` 及已确认决策 `UPG-D01`（主线 PRD V1.8.0）、`UPG-D02`（三域唯一权威边界）、`UPG-D03`（开源通用内核与 Starter Pack 垂直样板）、`UPG-D04`（v10 增量原型后 1:1 实现）、`UPG-D05`（`SIMULATED` 闭环验收与 `ENV01—ENV06` 独立准入），完整继承 [业务目标与价值测算](../planning/业务目标与价值测算.md) 与 [完成目标](../planning/完成目标.md)，并完整保留 [HLD V1.1.0](HLD.md) 的 `FR01—FR39`、`CP01—CP23`、`WF01—WF20`、`BR01—BR30`、`NFR01—NFR17` 及 `FR16=INACTIVE` 约束。

依据架构复杂度控制原则，V1.8.0 **不把 `CP24—CP26` 独立为三套微服务**：`CP24` 对应 `senly/harness` 模块、`CP25` 升级现有 `senly/ontology` 模块、`CP26` 新增 `senly/plugins` 模块并协同现有 `senly/tooling` 与 `senly/assets`，均部署在模块化平台主进程与受限 Worker 中，通过 PostgreSQL 独立 schema 与严格仓库边界隔离。外部 ERP/WMS/OA 仍维持业务交易与原审批最终权威。

### 1.3 增量 NFR 承载与测量

| 需求 | 设计目标与约束 | 承载位置与验收方法 |
|---|---|---|
| `NFR18` | 声明式 Hook 规则引擎单次判定建议 `P95 <= 50ms`（`PROPOSED`，不含人工 `Ask` 等待与外部网络 I/O）；核心 `HookDecisionRecord` 与 `TrajectorySnapshot` 100% 不采样持久化 | 承载于 `senly/harness` 内存 AST 评估器与运行事务提交路径；在受控并发下以单调时钟采样并核对审计记录与拦截数 1:1 一致（`NOT_RUN`） |
| `NFR19` | 插件全域紧急停用或 MCP 漂移阻断事务提交后，新 Step 准入与工具调用 100% 即时拒绝；多实例本地只读指针失效传播建议 `P95 <= 5s`（`PROPOSED`） | 承载于 `senly/plugins` 权威表 + Outbox + PostgreSQL `LISTEN/NOTIFY` 及每次准入/调用前版本核验；并发测试停用与调用竞态并测传播耗时（`NOT_RUN`） |
| `NFR20` | `SecurityMarking` 下推覆盖 100% 强类型图谱查询、多跳遍历与 `ContextBuilder` 上下文装配路径；越权节点与受限属性泄露数为 0 | 承载于 `senly/ontology` 查询规划器、PostgreSQL RLS 及上下文装配过滤器；通过跨组织/跨门店/低密级账号矩阵验证合法与越权拒绝（`NOT_RUN`） |
| `NFR21` | 开源单仓库支持从空 PostgreSQL 18（及从 `0144` 既有迁移）一键升级，并可导入 `SIMULATED` 示范 `StarterPack` 跑通端到端垂直样板 | 承载于 Alembic `0145+` 迁移脚本、`0142` 只读兼容视图与本地引导命令；在干净环境执行建库、升级与 `V10` 30 任务全链路测试（`NOT_RUN`） |

### 1.4 必要未知与适用门槛

本节继承 [HLD V1.1.0 §1.4](HLD.md#14-必要未知及适用门槛) 的 `HLD-U01—HLD-U06`，并新增三域生产准入未知门槛：

| 标识 | 必须取得的信息 | 责任方 | 影响范围与完成依据 |
|---|---|---|---|
| `HLD-U07` | 生产环境外部 OAuth 2.1 / OIDC IdP 的 Token 交换（RFC 8693 / On-Behalf-Of）能力、Scope 粒度与员工离职吊销延迟 | 企业身份与安全团队 | 外部系统生产委托调用；取得真实 IdP 沙箱端点、证书、换票延迟与撤权失效实测记录（未具备前使用 `SIMULATED` IdP） |
| `HLD-U08` | 生产第三方或企业自建 MCP Server 的协议版本兼容、外联白名单出口策略及长连接稳定性基准 | 集成与安全团队 | 真实外部 MCP 工具启用；取得发现快照基线、出口防火墙规则与超时熔断阈值实测（未具备前使用 `SIMULATED` MCP 服务） |
| `HLD-U09` | 生产 Linux 宿主机的 `gVisor/runsc`（`OSS07`）内核参数、只读根文件系统兼容清单及企业级在线评估每日 Token 成本配额 | 运维与质量预算负责人 | 生产隔离沙箱运行与正式线上抽样配额；取得容器冷启耗时、清理回执及预算审批配置（未具备前仅开放受控模拟配额） |

## 2. 业务上下文与专职化智能体边界

### 2.1 C4 Context 增量视图

```mermaid
graph TD
    Employee["业务员工与原审批人（Web / HeySenly / 提案队列 N20）"] --> Portal["Senly 三端工作台与开源 CLI"]
    Dev["应用与插件开发者（J09/J12/J13 / N17/N19 / T15/T16/T19）"] --> Portal
    Admin["平台治理与安全审核员（J10/J11 / N18 / T17/T18）"] --> Portal
    Starter["内置行业示例包（大药业库存 Starter Pack）"] -.->|"导入示例本体/插件/样本"| Portal
    Portal --> Kernel["Senly 模块化治理内核（CP24 Harness / CP25 Ontology / CP26 Plugin + 既有 CP01-CP23）"]
    IAM["企业 HR 与 OAuth 2.1 IdP"] --> Kernel
    Kernel -->|"CP01 受控模型出口与在线评估计量"| Model["获准大语言模型服务"]
    Kernel -->|"Explore 只读受控图谱（SecurityMarking 下推）"| OntoData["强类型本体存储与数据源（CP25 / CP12）"]
    Kernel -->|"CP03 + CP26 MCP 防漂移网关与 OBO 委托"| ExtSys["外部 MCP Server / REST API / ERP / WMS / OA"]
    Kernel -->|"OSS07 受限沙箱隔离执行"| Sandbox["一次性代码与文档执行环境"]
    Desktop["HeySenly 本地执行服务（CP21）"] -->|"BeforeLocalInput 锁屏换班校验"| Kernel
```

### 2.2 专职化模块、智能体角色与物理承载

平台继续坚持**进程内按角色装配工具集合、跨信任边界才进程/沙盒隔离**的原则，各节点及治理模块职责如下：

| 节点 / 模块角色 | 核心职责与权限边界 | 交互协议与挂载工具 | 物理承载与生命周期 |
|---|---|---|---|
| **Harness 管理与 Hook 引擎（`senly/harness` / `CP24`）** | 维护 `HarnessProfile` 不可变版本、执行 6 挂载点声明式 Hook、管理 `SandboxProfile` 清理回执、保存 `TrajectorySnapshot`、触发离线门禁与在线评估规则 | 进程内同步 Hook 调用、REST/SSE 管理接口、数据库短事务与 Outbox | 主平台服务（管理 API / 运行 API / Worker 内共置库），配置只读不可变，按版本指针切换 |
| **本体治理与暂存服务（`senly/ontology` / `CP25`）** | 维护 `ObjectType / LinkType / Interface / ActionType`、`OntologyPack` 导入导出、全链路 `LineageEdge` 影响阻断、`SecurityMarking` 权限过滤与 `ActionProposal` 暂存状态机 | 只读工具 `query_ontology_graph`、`traverse_ontology_links`；暂存工具 `stage_ontology_action`；只读核查 `query_action` | 主平台服务模块与独立 `ontology` schema；保留 `0142` 只读兼容视图 |
| **插件中心与 MCP 安全网关（`senly/plugins` + `tooling` / `CP26`）** | 组合打包与 RFC8785 摘要签名、静态安全扫描、私有注册中心、组织/岗位安装灰度、包裹并扩展既有 `senly.tooling.mcp.McpGateway` 执行 MCP 快照漂移比对、OAuth 2.1 员工委托换票与全域紧急停用 | 既有 `McpGateway`（`OSS01` + `tooling.mcp_service`）、Authlib + `httpx`（`OBO` 换票）、连接器受限出站通道 | 平台管理接口（审核/停用）+ 独立连接器 Worker（执行 MCP 防漂移与 OBO 出站）+ `McpDriftMonitorWorker` |
| **探索者（`Explore Agent`）** | **绝对只读**，基于当前员工身份调用本体只读图谱检索与知识检索，强制下推 `SecurityMarking` 与脱敏缺口标注；剥离一切写入与提案权 | 扩展 `_EXPLORE_TOOLS` 纳入 `query_ontology_graph`、`traverse_ontology_links`（`side_effect=READ`），沿用既有 `CP02` 只读工具 | 运行 Worker 步级执行单元；仅保留版本化对象证据与脱敏缺口说明 |
| **规划者（`Plan Agent`）** | 沿用 `HLD V1.1.0 §2.2` 与 `ToolRegistry` 零工具约束，纯脑力节点仅输出结构化规划与动作提案意图至 `AgentStepOutput`，严禁直接调用任何业务或外部写入工具 | 仅通过 `CP01` 模型出口生成结构化计划（前缀绑定 `HarnessProfile` 修订）；动作暂存由下游受控编排步触发 | 运行 Worker 步级执行；输出提案意图交协调器接收 |
| **执行者（`Execute Agent`）** | 先在受控 `PLATFORM_WRITE` 步骤调用 `stage_ontology_action` 生成 `ActionProposal` 释放人工等待；仅在取得原审批有效批准且 `PreToolUse` Hook 放行后，经 `CP26 / CP03` 网关按业务唯一键出站或提交 `OSS07` 沙箱执行；不持有上游明文密钥 | `stage_ontology_action`（`PLATFORM_WRITE`）、`CP03` 动作通道、`CP26` OBO 网关、`OSS07` 受限启动器、`CP21` 本地执行器 | 协调器 / 连接器 Worker 或 `OSS07` 一次性容器；禁止任意 shell、未登记 HTTP 与绕过审批 |
| **验证与双闭环评估器（`Verification` & `OnlineEvalWorker`）** | `Verification` 独立核验源回执、后置条件与血缘复验；`OnlineEvalWorker` 在事务外异步抽样评分，剥离 PII/凭据后形成 `GoldenSampleCandidate` 等待质量负责人审批 | 只读 `query_action`、确定性 Schema 校验器、`CP01`（独立评估预算池） | 独立后台 Worker；拥有最小只读与候选入库写权，禁止改写生产 Run 终态或覆盖既有 `Golden Set` |

### 2.3 增量功能归属与业务终态

| FR | 主责能力与流程 | 关联界面与入口 | 关联业务规则 | 产出及消费者 / 业务终态 |
|---|---|---|---|---|
| `FR40` | `CP24`，`WF21` | `J09`、`J10`、`J11`、`J12`、`J13` | `BR31`、`BR32`、`BR33`、`BR34` | 不可变 `HarnessProfile` 修订（未过离线门禁禁发）、6 挂载点 `HookDecisionRecord`（审计无缺口）、`SandboxExecutionRecord`（清理确认）、`TrajectorySnapshot` 与 `REPLAY` Diff、`OnlineEvalRule` 与人工批复后的 `EvaluationDataset` 新草稿；承接 `AC11` |
| `FR41` | `CP25`，`WF22` | `N17`、`N18`、`N19`、`N20` | `BR35`、`BR36`、`BR37`、`BR38` | 强类型对象/关系/接口与行业无关 `OntologyPack`（`0142` 只读兼容）、多跳 `SecurityMarking` 越权截断结果、全链路血缘 `REVALIDATION_REQUIRED` 阻断清单、绑定源版本与原审批的 `ActionProposal` 经 `CP03` 写回至 `Verified` 或只读核查 `Unknown`；承接 `AC12` |
| `FR42` | `CP26`，`WF23` | `T15`、`T16`、`T17`、`T18`、`T19` | `BR39`、`BR40`、`BR41`、`BR42` | 签名校验且过扫描的 `PluginPackage`（提交人不可自审）、分级私有注册中心、按组织灰度 `PluginInstallation`、`McpDriftRecord` 阻断队列与重审记录、服务端托管 OAuth 2.1 `CredentialBrokerBinding`（密钥零回显）及秒级全域 `EmergencyDisabled`；承接 `AC13` |

## 3. 技术选型与深度架构决策记录

### 3.1 增量技术基线

V1.8.0 不引入未经论证的外部新服务或重型中间件，完全复用 [pyproject.toml](../pyproject.toml) 与 [HLD V1.1.0 §3.1](HLD.md#31-技术基线) 既有设施实现三域治理：

| 域与职责 | 增量采用技术与复用组件 | 核心约束与原因 |
|---|---|---|
| 声明式 Hook 规则引擎 | Python 受控无副作用 JSON-AST 表达式求值器 + PostgreSQL `harness` 表 | 禁用 `eval()` / 任意 Python 脚本或外联副作用函数；静态编译校验深度与操作数白名单，满足 `NFR18` 确定性与微秒级求值要求 |
| 强类型本体与全链路血缘 | PostgreSQL 18 `JSONB` + `jsonschema[format]` + 递归 CTE（`WITH RECURSIVE`）+ `RLS` | 复用既有 PostgreSQL 18 与 JSON Schema 校验器实现属性类型/单位/主键验证、多跳关系遍历安全裁剪与有向血缘环路检测，避免引入独立图数据库运维负担 |
| 插件摘要与静态扫描 | `rfc8785==0.1.4` 规范化 JSON 摘要 + `joserfc` / `cryptography` 签名 + AST/Schema 静态扫描器 | 复用已有标准库生成不可变 `PluginPackage` 内容摘要与签名；强制工具参数 `additionalProperties=false` 并扫描工具描述越权注入模式 |
| MCP 防漂移与委托鉴权 | `OSS01`（MCP Python SDK）+ `Authlib` + `httpx` + `cryptography` 凭证密文信封 | 网关统一截获 `tools/list` / `resources/list` / `prompts/list` 规范化哈希；On-Behalf-Of 短时令牌仅驻留受控内存或短期密态，不写入轨迹或回传前端 |
| 血缘拓扑与工作台编辑 | `OSS02`（LogicFlow）、`OSS04`（CodeMirror）、`OSS06`（OpenTelemetry） | `N19` 复用既有 LogicFlow 画布承载 5 列全链路血缘与红框阻断；`J10/N17/T16` 复用 CodeMirror；全链路埋点直出既有 OTLP 白名单出口 |

### 3.2 深度决策记录（ADR-011—ADR-013）

本节增量新增 `ADR-011` 至 `ADR-013`，决策生命周期为 `PROPOSED`，核心定位与边界确认状态为 `CONFIRMED`（来源于 `SRC20` / `UPG-D01—D05`）。每项均显式声明权衡代价、**绝对禁止事项**与重新评估条件。

#### ADR-011：企业 Harness 控制面、6 挂载点受控 JSON-AST Hook 与双闭环评估边界（`CP24 / FR40`）

- **来源与状态**：`PRD V1.8.0` §8.40、`BR31—BR34`、`NFR18`、`UPG-D02`；状态 `PROPOSED / CONFIRMED`，负责模块 `senly/harness`（协同 `senly/runtime`、`senly/quality`）。
- **上下文**：随着多步 Agent 与 MCP 工具增多，循环上限、上下文配额、安全拦截与在线评估逻辑若分散在业务代码中，既无法版本化审计与灰度对比，又可能在开发者配置插件时被意外降级企业安全底线；同时生产在线评估若同步耦合主链路或直接回写数据集，会拖慢业务并污染评估基线。
- **备选方案**：
  - 方案 A：允许插件/应用以 Python 脚本钩子直接挂载运行期拦截逻辑，允许在评估达标时自动更新基线 Prompt 或数据集。
  - 方案 B：将运行边界资产化为版本不可变的 `HarnessProfile`；6 个固定挂载点采用受控无副作用 JSON-AST 声明式规则引擎，按“企业强制底线 → 组织/应用策略 → 插件模板”固定优先序求值且仅返回 `Allow / Ask / Deny`；双闭环评估严格分离在线业务（异步队列 + 每日 Token 硬上限 + 脱敏人工批复入库草稿）与历史轨迹确定性 `REPLAY`（固定工具观察不写源库）。
- **最终决策**：采用 **方案 B**。
- **权衡与代价**：受控 JSON-AST 表达能力有限，需平台维护标准上下文变量字典及静态规则编译器；`REPLAY` 与在线抽样队列额外消耗离线/评估模型预算并需要质量团队人工审核 `GoldenSampleCandidate`；但换取了 6 挂载点 `P95 <= 50ms` 的确定性控制、企业底线不可绕过、以及生产零并发延迟与零基线污染。
- **绝对禁止事项**：
  1. 绝对禁止在 Hook 引擎中执行动态代码（`eval`/`exec`）、网络外呼或静默改写工具参数（参数不合规必须 `Deny` 或由责任人修改重提）。
  2. 绝对禁止插件或应用层覆盖、降级或跳过标有 `mandatory=true` 的企业强制安全 Hook，或对已达上限的模型/外部写入开启隐含自动重试。
  3. 绝对禁止在线评估任务阻塞原 Run 终态、将未脱敏 PII/凭据入库候选池、或未经人工批复直接覆盖已发布 `EvaluationDataset`。
- **验证与负责人**：`S005-2` / `S005-3` / `S009` 验证在途 Run 版本锁定、`PreToolUse` 企业 `Deny` 不可覆盖、并发 `REPLAY` 零外部写入及脱敏回流人工门禁（对应 `AC11` / `HLD-V14`）。
- **重新评估条件**：当业务提出无法由受控 AST 表达的跨系统实时风控判定时，应将其建模为独立受控校验工具并通过 `PreToolUse` 显式调用，而非开放任意脚本 Hook。

#### ADR-012：PostgreSQL 18 原生强类型本体、SecurityMarking 双点下推与 ActionProposal 暂存写回（`CP25 / FR41`）

- **来源与状态**：`PRD V1.8.0` §8.41、`BR35—BR38`、`NFR20`、`UPG-D02`；状态 `PROPOSED / CONFIRMED`，负责模块 `senly/ontology`（协同 `senly/tooling`、`senly/data`、`senly/cases`）。
- **上下文**：既有 `0142` 迁移中的 `ontology` 表仅保存纯文本字段摘要，缺乏字段类型、单位换算、多态 `Interface` 与跨组织安全边界；若引入独立商业/开源图数据库作为主存储，不仅违背 `NFR21` 单库一键复建原则，还会引发事务权威分裂与跨库 ACL 同步滞后风险。
- **备选方案**：
  - 方案 A：独立部署图数据库同步业务实体与血缘，Agent 直接调用写回工具修改外部 ERP/WMS。
  - 方案 B：以 PostgreSQL 18 作为强类型本体与全链路血缘的单一权威（保留 `0142` 历史文本只读兼容视图），结合 `jsonschema[format]` 校验属性/单位/主键，利用递归 CTE + 行级安全与服务层双点过滤执行 `SecurityMarking` 下推，并强制 Agent 写回先生成绑定源版本与参数摘要的 `ActionProposal` 经原审批后交 `CP03` 执行。
- **最终决策**：采用 **方案 B**。
- **权衡与代价**：单库存储本体实例图谱在超十亿边场景下的深度图分析性能弱于专用图引擎，需控制 `traverse_ontology_links` 最大跳数与节点配额，并仔细维护 `LineageEdge` 环路检查；但换取了开源单仓库一键启动（`NFR21`）、`ActionProposal` 与 `Run/Step` 强事务一致以及零图库授权同步窗口。
- **绝对禁止事项**：
  1. 绝对禁止 Agent 或模型直接发起无 `ActionProposal` 暂存与原审批确认的外部写回；批准后源对象版本若已漂移（`staged_ver != current_ver`）或写回超时 `Unknown`，绝对禁止强行覆盖或重发相同业务键请求。
  2. 绝对禁止在未下推当前员工 `SecurityMarking`（含属性与关系范围）的情况下执行多跳关系遍历，或在发生上游破坏性变更时绕过 `REVALIDATION_REQUIRED` 阻断发布下游资产。
  3. 绝对禁止在 `OntologyPack` 导出包中夹带真实环境连接字符串、凭据或明文业务样本数据。
- **验证与负责人**：`S005-1` / `S005-2` / `S005-3` / `S010` 验证 `0142` 只读兼容、三级权限试算与真实多跳拦截、5 列血缘阻断解除、源版本失配拦截及 `Unknown` 只读 `query_action` 核查（对应 `AC12` / `HLD-V15`）。
- **重新评估条件**：若未来出现百万级以上节点实时子图聚类或 5 跳以上低延迟全图分析需求，且 PostgreSQL 递归 CTE 索引优化无法满足时，再评估以只读派生投影方式同步至独立图索引（权威写入与权限裁决仍留 PostgreSQL）。

#### ADR-013：组合式 PluginPackage 私有注册中心、MCP 快照防漂移网关与 OAuth 2.1 On-Behalf-Of 委托代理（`CP26 / FR42`）

- **来源与状态**：`PRD V1.8.0` §8.42、`BR39—BR42`、`NFR19`、`UPG-D02`；状态 `PROPOSED / CONFIRMED`，负责模块 `senly/plugins`（协同 `senly/tooling`、`senly/assets`、`senly/identity`）。
- **上下文**：Skill、MCP 服务、ContextProfile 与 Hook 模板分散管理导致复用成本高且版本易漂移；外部 MCP 服务端具备隐蔽升级或篡改工具描述（Tool Poisoning / Rug Pull）的风险；若使用高权限共享静态账号调用外部系统，既会破坏员工级审计归属，又会扩大凭据泄露爆炸半径。
- **备选方案**：
  - 方案 A：仅登记远程 MCP URL 并在每次会话实时信任远端返回的 `tools/list`，通过全局共享 API Key 调用外部系统。
  - 方案 B：建立组合式 `PluginPackage`（RFC8785 规范化摘要 + 签名 + 静态安全扫描 + 职责分离独立审核），经企业私有注册中心按组织/岗位固定版本分发；统一经网关校验远端 MCP 快照哈希，发现任何增删、Schema 或描述变更即自动置 `DriftBlocked` 并停止调用；所有出站认证通过服务端 `CredentialBrokerBinding` 执行 OAuth 2.1 On-Behalf-Of 换票，并支持事务内秒级全域停用。
- **最终决策**：采用 **方案 B**。
- **权衡与代价**：远端 MCP 服务端微调工具描述文本也会触发 `DriftBlocked` 等待安全管理员重审，增加运维响应成本；每个插件集成均需配置合法 `CredentialBrokerBinding` 与外联白名单；但彻底消除了影子工具、描述投毒注入、提交人自审及共享静态账号越权风险。
- **绝对禁止事项**：
  1. 绝对禁止插件包在运行时隐式下载未锁定哈希的远端代码、绕过静态扫描或由提交开发者自行签核上架；`additionalProperties=false` 缺失或含任意 shell/SQL/任意 HTTP 工具一律阻断为 `ScanFailed`。
  2. 绝对禁止在发生 `DriftBlocked` 或 `EmergencyDisabled` 后继续放行新的 Step 准入或工具调用，或由模型/连接器自动接受远端新基线。
  3. 绝对禁止使用高权限共享静态账号替代员工 OAuth 2.1 委托调用，禁止把 Client Secret 或短时访问令牌回传给前端、模型输入、错误消息或写入 `TrajectorySnapshot`。
- **验证与负责人**：`S005-2` / `S005-4` / `S010` 验证扫描阻断、开发者 403 自审拦截、MCP 字段级漂移阻断与重审、OAuth 掩码零回显与离职撤权拦截、以及全域停用竞态 100% 拒绝新调用（对应 `AC13` / `HLD-V16`）。
- **重新评估条件**：当引入经企业安全签章的可信静态只读元数据同步机制时，可评估针对非安全关键文案字段的分级确认策略，但工具增删与输入/输出 Schema 变更必须永久保持强制 `DriftBlocked`。

### 3.3 开源组件与依赖增量消费清单

所有既有组件权威信息继续由 [HLD V1.1.0 §3.3](HLD.md#33-组件采用清单与工程交接) 唯一维护。本增量仅登记已有组件在 V1.8.0 三域治理中的新增消费关系，不另设组件台账：

| 组件 ID（继承） | V1.8.0 新增消费范围 | 增量配置产出方 → 消费方与新增验证点 |
|---|---|---|
| `OSS01` MCP Python SDK | `CP26` MCP 安全网关与漂移比对（`FR42` / `T18`） | `PluginPackage` 固定远端端点与基线快照摘要 → 连接器 Worker 与 `McpDriftMonitorWorker` 每次调用及定时拉取比对，漂移立即阻断 |
| `OSS02` LogicFlow | `CP25` 全链路血缘与变更阻断画布（`FR41` / `N19`） | 本体与血缘服务产出 5 列拓扑节点及 `REVALIDATION_REQUIRED` 状态 → Web 前端 `N19` 只读交互拓扑与点击阻断清单下钻 |
| `OSS04` CodeMirror | `J10` 声明式 Hook 规则、`N17` `OntologyPack` JSON、`T16` 清单（`FR40—FR42`） | 开发者/管理员编辑受控规则或包定义 → 浏览器诊断提示 + 服务端静态 AST / Schema 强校验双重把关 |
| `OSS06` OpenTelemetry | 7 类治理事件与插件维度运行指标采集（`FR40—FR42` / `T19`） | Hook 引擎、网关与评估器产出白名单结构化 Span/Metric → 观测看板 `T19` 展示 P95、错误率与拦截率（不含敏感正文与 Secret） |
| `OSS07` gVisor/runsc | `CP24` 沙箱配置目录与回收台账（`FR40` / `J11`） | 运维登记不可变镜像摘要、网络阻断 `EGRESS_DENY` 与配额 Profile → 启动器读取并回写 `SandboxExecutionRecord` 清理核查回执 |
| `OSS08` LangGraph | 受控 `Explore` / `Plan` 步内受限推理图（`FR40—FR41`） | 绑定当前 `HarnessProfile` 的 `max_turns` / `max_tool_calls` / `no_progress` 上限 → 受限 Worker 执行，超限即终止不重规划 |

## 4. 整体物理与逻辑架构

### 4.1 C4 Container 与模块部署增量视图

```mermaid
flowchart TB
    subgraph Client["终端信任区域"]
        WebUI["React Web 工作台（含 J09-J13 / N17-N20 / T15-T19 14页 + LogicFlow/CodeMirror）"]
        Hey["HeySenly 客户端与本地执行器（CP21 BeforeLocalInput 检查）"]
        CLI["开源 CLI（OntologyPack / StarterPack 导入与迁移工具）"]
    end

    subgraph App["平台应用区域（模块化单工程）"]
        AdminAPI["管理 API：Harness/Hook 配置、本体与血缘、插件注册中心审核、全域紧急停用"]
        RunAPI["运行 API：Run 准入、ActionProposal 审批（N20）、SSE 事件游标流"]
        HarnessMod["CP24 senly/harness：Profile 版本、6 挂载点 JSON-AST Hook、REPLAY 引擎"]
        OntoMod["CP25 senly/ontology：强类型图谱、SecurityMarking 过滤器、血缘阻断、ActionProposal 状态机"]
        PluginMod["CP26 senly/plugins：PluginPackage 打包签名扫描、安装指针、紧急停用权威"]
        ModelsMod["CP01 模型出口：Budget 预占、Prompt Cache 前缀路由、零自动重试"]
        ActionMod["CP03 动作执行网关：原审批核验、业务唯一键、与 CP26 对接"]
    end

    subgraph Isolated["受限执行与异步治理区域"]
        ConnWorker["连接器 Worker：MCP 快照比对 + OAuth 2.1 On-Behalf-Of 换票出站"]
        EvalWorker["异步 Worker：OnlineEvalWorker 抽样脱敏 + McpDriftMonitorWorker"]
        OSS07["OSS07 一次性隔离沙箱：EGRESS_DENY + 目录清理回执"]
    end

    subgraph Storage["数据与密钥权威区域"]
        PG["PostgreSQL 18（harness / ontology / plugins / runtime 独立 schema + RLS + Outbox + LISTEN/NOTIFY）"]
        ObjStore["版本化对象存储（签名 PluginPackage / TrajectorySnapshot / 候选样本）"]
        KMS["企业 KMS 与凭据托管（仅保存 Client Secret 密文引用）"]
    end

    WebUI & Hey & CLI --> AdminAPI & RunAPI
    AdminAPI --> HarnessMod & OntoMod & PluginMod
    RunAPI --> HarnessMod & OntoMod & ActionMod
    HarnessMod -->|"BeforeModelSend"| ModelsMod
    HarnessMod -->|"PreToolUse / PostToolUse"| ActionMod
    HarnessMod -->|"隔离代码执行"| OSS07
    OntoMod -->|"ActionProposal 进入原审批"| ActionMod
    PluginMod -->|"生效指针与基线摘要"| ActionMod
    ActionMod --> ConnWorker
    HarnessMod & OntoMod & PluginMod --> PG & ObjStore
    PG -->|"Outbox / 通知"| EvalWorker
    KMS --> ConnWorker & ModelsMod
```

### 4.2 增量事务边界（`T08—T11`）

延续 [HLD V1.1.0 §4.2](HLD.md#42-c4-component与事务责任) 的 `T01—T07`，新增三域控制面原子事务，所有网络 I/O（模型调用、MCP 远端发现、OAuth 换票、ERP 出站）均在事务之外执行：

| 事务 | 所属权威模块 | 原子写入对象 | 并发守卫与下游触发 |
|---|---|---|---|
| `T08` 配置与紧急停用事务 | `senly/harness`、`senly/plugins` | `HarnessProfile` / `HookPolicy` / `PluginPackage` / `PluginInstallation` 新修订或 `EmergencyDisabled` 标志、环境级版本号、不可变审计与 `Outbox` 事件 | 写编辑使用 `If-Match` 乐观锁版本比较（不匹配返回 409）；停用事务提交同步触发 PostgreSQL `NOTIFY` 失效广播 |
| `T09` Hook 裁决与轨迹固化 | `senly/harness`、`senly/runtime` | `HookDecisionRecord`（`run_id + step_id + point`）、Run 终态、脱敏后的 `TrajectorySnapshot` 元数据、异步评估触发事件（`Outbox`） | 核心裁决与 Run 状态同事务提交；轨迹校验和不可篡改；异步评估排队不阻碍用户响应 |
| `T10` 本体发布与血缘阻断 | `senly/ontology` | 强类型 `ObjectType / LinkType / Interface / ActionType` 修订、`LineageEdge` 邻接边及全部受影响下游（`Plugin/Skill/Workflow/App`）的 `REVALIDATION_REQUIRED` 标记 | 保存血缘先校验无向/有向环（含环返回 409）；检测破坏性变更在同一事务锁定受影响下游发布资格 |
| `T11` 动作暂存与核查交接 | `senly/ontology` + `CP03` | `ActionProposal` 暂存记录（含 `staged_source_version`、`params_digest`、前置规则结论、环境范围唯一键）、人工等待 `Wait` 及终态状态跃迁 | 重复同键创建返回原 `proposal_id`（参数不同返回 409）；批准出站前复验 `current_source_version == staged_source_version`，交接 `T04` 原子锁唯一键出站 |

### 4.3 增量接口族与错误语义

接口精确 OpenAPI 由后续 `S005-2` 定义，所有接口遵循 `snake_case` 字段、`ErrorEnvelope` 错误结构及客户端身份不可声明约束：

| 接口族 | 提供模块 / 消费方 | 核心动作与典型状态码 |
|---|---|---|
| `/api/v1/harness/profiles`、`/profiles/{id}/clone`、`/profiles/{id}/publish`、`/profiles/{id}/rollback` | `CP24` / `J09` | 目录查询、草稿保存（`If-Match` 409）、离线门禁阻断发布（422）、`Canary` 回滚（409 非法状态） |
| `/api/v1/harness/hooks`、`/hooks/audit`、`/sandboxes/runs/{job_id}/reclaim` | `CP24` / `J10`、`J11`、`RunService` | 6 挂载点规则维护（开发者改企业强制规则返回 403；冲突 AST 返回 422）、不可变审计查询、沙箱强制回收 |
| `/api/v1/harness/trajectories`、`/trajectories/{id}/replay`、`/eval/rules`、`/eval/candidates/{id}/decision` | `CP24` / `J12`、`J13` | 轨迹只读展开、触发无写入 `REPLAY`、抽样规则预算配置、脱敏样本批准生成 `EvaluationDataset` 新草稿（未脱敏拒批 422） |
| `/api/v1/ontology/types`、`/ontology/packs/export`、`/ontology/packs/import`、`/ontology/markings`、`/ontology/markings/simulate` | `CP25` / `N17`、`N18` | 强类型定义检验（缺单位/主键 422）、包导出（零凭据）、导入映射检查（422 `SOURCE_MAPPING_MISSING`）、安全标记配置与只读越权试算 |
| `/api/v1/ontology/lineage`、`/lineage/revalidate`、`/ontology/proposals`、`/proposals/{id}/decision`、`/proposals/{id}/query-action` | `CP25` / `N19`、`N20`、`W01` | 5 列血缘查询、破坏性变更影响标红与复验解除、暂存提案列表（跨组织返回 403/404 统一语义）、批准写回/必填依据退回、超时 `Unknown` 只读核查 |
| `/api/v1/plugins/market`、`/plugins/packages`、`/packages/{id}/scan`、`/packages/{id}/approve` | `CP26` / `T15`、`T16` | 分级市场查询（业务角色过滤未审核包）、打包扫描（`ScanFailed` 禁审 422）、独立签核（提交人自审返回 403） |
| `/api/v1/plugins/installations`、`/plugins/emergency-disable`、`/plugins/mcp-drifts`、`/plugins/credentials`、`/plugins/metrics` | `CP26` / `T17`、`T18`、`T19` | 按组织安装灰度回滚、二次确认 + 必填原因全域停用（`If-Match` 409）、MCP 漂移 Diff 重审或吊销（普通开发返回 403）、OAuth 凭据只写不回显绑定与观测查询 |

## 5. 核心流式调度与运行时治理时序

### 5.1 6 挂载点 Hook、本体暂存写回与 MCP 防漂移阻断时序

下图展示完整受控执行循环，除正常链路外显式标出 **Hook 拒绝、本体安全标记越权截断、源版本失配/超时 `Unknown` 只读核查、MCP 漂移阻断及 OAuth 换票失败** 全部关键保护分支：

```mermaid
sequenceDiagram
    participant U as "业务员工 / 审批人"
    participant R as "RunAPI & CP24 Hook 引擎"
    participant O as "CP25 本体与暂存服务"
    participant M as "CP01 模型出口"
    participant G as "CP26 & CP03 安全网关"
    participant S as "外部 MCP / ERP / WMS"

    U->>R: "发起任务（固定 HarnessProfile 修订）"
    R->>R: "Hook 1: InputAdmission（身份/配额/插件状态/血缘有效）"
    alt "插件处于 EmergencyDisabled 或未通过合规规则"
        R-->>U: "立即拒绝并持久化 HookDecisionRecord（Deny），无模型发送"
    else "准入通过 Allow"
        R->>O: "Explore 工具: query_ontology_graph / traverse_ontology_links"
        O->>O: "下推 SecurityMarking 过滤受限属性与跨组织多跳"
        alt "触及越权多跳关系"
            O-->>R: "截断路径并标记 ONTOLOGY_SCOPE_DENIED（403 / 缺口说明）"
        else "返回授权范围事实与源版本号"
            R->>R: "Hook 2: BeforeModelSend 校验区域与预算"
            R->>M: "发送组装前缀后的结构化上下文（max_model_retries=0）"
            M-->>R: "输出动作计划并调用 stage_ontology_action"
            R->>O: "创建 ActionProposal（锁定 staged_ver 与参数摘要）"
            O->>U: "进入持久 ApprovalPending，释放 Worker 席位"
            U->>O: "提交批准（或必填依据退回）"
            O->>O: "复验 current_ver == staged_ver"
            alt "源对象版本已漂移"
                O-->>U: "转 Failed 并阻断出站写回（需重暂存）"
            else "版本一致，唤醒执行步"
                R->>R: "Hook 3: PreToolUse（企业强制安全底线 > 应用模板）"
                R->>G: "请求执行受控 MCP/外部动作（附带唯一业务键）"
                G->>S: "校验远端 MCP 快照哈希 + 服务端 OAuth OBO 换票"
                alt "MCP 能力漂移或描述篡改 / OAuth 换票失败"
                    G->>G: "写 McpDriftRecord 置 DriftBlocked 或记 401/403 委托失败"
                    G-->>R: "即时阻断出站（不重发，待管理员重审/员工授权）"
                else "网关校验全部通过"
                    G->>S: "按唯一业务键出站提交写入"
                    alt "源回执明确"
                        S-->>G: "返回单据号与新版本"
                        G->>R: "Hook 5: PostToolUse 校验回执 Schema 与单位"
                        R->>R: "Hook 6: BeforeAdoption 确认并固化 TrajectorySnapshot"
                    else "网络超时或源结果未明"
                        G-->>R: "置 ActionProposal=Unknown，禁止重发，开放只读 query_action 核查"
                    end
                end
            end
        end
    end
```

*(注：`Hook 4: BeforeLocalInput` 在 HeySenly 桌面端触发本地输入动作前执行，与 `CP21` 协同核验设备锁屏、OS 会话及换班状态，条件不满足立即撤租并阻断输入。)*

### 5.2 轨迹确定性回放（REPLAY）与在线抽样脱敏回流时序

```mermaid
sequenceDiagram
    participant Dev as "开发者 / 质量负责人"
    participant H as "CP24 回放引擎 (J12)"
    participant E as "OnlineEvalWorker (事务外异步)"
    participant C as "CP01 模型出口"
    participant Q as "人工审核台 (J13)"
    participant DS as "CP07 评估集仓库"

    Dev->>H: "选择历史 TrajectorySnapshot + 目标新 HarnessProfile"
    H->>H: "固定输入前缀与历史工具观察结果（开启确定性模式）"
    H->>C: "以 REPLAY 标记重放推理步（禁用所有 CP03 外部写入工具）"
    C-->>H: "返回新步骤决策与 Token 消耗（仅记评估测试账）"
    H-->>Dev: "生成步骤级 Diff 对比报告（零生产业务库写入）"

    Note over E,DS: "以下为生产终态后的异步在线抽样与脱敏回流闭环"
    E->>E: "消费 Run 终态事件，检查 OnlineEvalRule 抽样率与今日 Token 硬上限"
    alt "今日预算已达硬上限"
        E->>E: "自动跳过抽样并置规则预算熔断提醒，不影响线上 Run"
    else "预算充足且命中抽样"
        E->>C: "执行确定性 Schema/Hook 检查与受控评判"
        alt "评分低于阈值或存在异常拦截"
            E->>E: "执行 PII / 密钥 / 令牌结构化脱敏流水线"
            E->>DS: "写入 GoldenSampleCandidate（Status=SanitizedCandidate）"
            Dev->>Q: "打开 J13 预览脱敏前后摘要并修改期望标准行为"
            Q->>DS: "显式批准（ApprovedForDataset）→ 生成数据集新草稿修订"
        end
    end
```

## 6. 数据流向、记忆与缓存生命周期

### 6.1 多端通信与事件流扩展

Web 工作台与 HeySenly 客户端继续复用 `shared.schema.json` 中定义的 `StreamEvent`、`RunSnapshot` 与 `Last-Event-ID` 断点续传协议，不新建并行流式协议：
- **状态同步**：所有受控操作写入均返回最新聚合版本号与资源指针；`ActionProposal` 状态变化通过 `action.updated` 推送至 `N20` 与员工 `H01` / `W01` 队列；`HookDecisionRecord` 通过 `audit.updated` 事件增量投影，禁止通过推送通道暴露明文密钥或未脱敏敏感正文。
- **7 类治理埋点联动**：`harness.hook.evaluated`、`harness.trajectory.recorded`、`harness.eval.loop_synced`、`ontology.lineage.impact_blocked`、`ontology.action_proposal.transitioned`、`plugin.mcp.drift_detected`、`plugin.emergency_disabled` 全部在事务提交后由 Outbox 投递至 OpenTelemetry 采集器（`OSS06`）与平台审计投影，严格执行字段白名单过滤。

### 6.2 三域核心对象所有权与生命周期

| 域 | 核心对象 | 权威写入方与存储位置 | 读取消费者 | 不可变/清理与终态约束 |
|---|---|---|---|---|
| `CP24` | `HarnessProfile` / `HookPolicy` / `SandboxProfile` | `senly/harness`，PostgreSQL `harness` schema | `RunService`、`CP01`、`CP03`、`J09—J11` | `Published/Active/Disabled` 版本不可原地修改；在途 Run 锁定启动时修订 |
| `CP24` | `HookDecisionRecord` / `SandboxExecutionRecord` / `TrajectorySnapshot` | `senly/harness` 提交事务与沙箱回收器；大摘要入对象存储 | `J10—J12`、审计中心、`OnlineEvalWorker` | 追加不可变记录；沙箱结束核验目录与临时凭证清理回执；`TrajectorySnapshot` 不存明文 Secret |
| `CP24` | `OnlineEvalRule` / `GoldenSampleCandidate` | `senly/harness` + `senly/quality` 异步评估队列 | `J13`、离线回归门禁 | 每日 Token 硬上限控制；候选样本仅在脱敏且质量负责人批复后生成新数据集草稿，禁止覆盖旧集 |
| `CP25` | `ObjectType` / `LinkType` / `Interface` / `ActionType` / `SecurityMarking` | `senly/ontology`，PostgreSQL `ontology` schema（保留 `0142` 兼容视图） | `Explore`/`Plan` 工具、`ContextBuilder`、`N17—N18` | 强类型字段/单位/主键强制校验；`SecurityMarking` 在检索、多跳与上下文组装三处同步生效 |
| `CP25` | `LineageEdge` / `OntologyPack` | `senly/ontology` | `N17`、`N19`、插件与发布门禁 | 环路依赖拒绝（409）；破坏性变更自动标红下游 `REVALIDATION_REQUIRED`；导出包零凭据 |
| `CP25` | `ActionProposal` | `senly/ontology` 暂存 + `CP03` 写回更新 | `N20`、`W01`、`H01`、原审批系统 | 终态（`Verified`/`Rejected`/`Expired`/`Failed`）不可重开；`Unknown` 仅开放只读 `query_action` 核查 |
| `CP26` | `PluginPackage` / `PluginInstallation` / `McpDriftRecord` / `CredentialBrokerBinding` | `senly/plugins`，PostgreSQL `plugins` schema + 签名包对象存储 + KMS 引用 | `T15—T19`、`RunService`、连接器 Worker | 扫描失败阻断审核、提交人禁自审；`DriftBlocked`/`EmergencyDisabled` 即时阻断新调用；Secret 只写不回显 |

### 6.3 缓存边界与秒级停用失效策略

1. **不可变制品缓存**：已发布且固化 SHA-256 摘要的 `HarnessProfile` 文本、`PluginPackage` 清单文件与 `OntologyPack` Schema 允许在应用进程内存中按摘要不可变缓存。
2. **授权与熔断禁止长 TTL 放行**：当前生效的 `PluginInstallation` 状态（是否 `EmergencyDisabled` / `DriftBlocked`）、`SecurityMarking` 权限规则以及 `HarnessProfile` 生效指针严禁依赖无失效通知的静态 TTL 缓存放行。每次新 Step 准入（`InputAdmission`）与工具出站前（`PreToolUse`），运行与连接器节点必须在事务库核验轻量版本位，并结合 PostgreSQL `LISTEN/NOTIFY` + Outbox 主动广播推送状态失效，以在多实例场景下满足 `NFR19`（`P95 <= 5s` 传播且提交后 0 次越权放行）。
3. **上下文与垃圾回收复用**：长链路多步运行产生的冗余强类型查询结果在保存完整证据引用至 `TrajectorySnapshot` 后，允许从下一轮模型消息窗口清理，并严格遵循 [HLD V1.1.0 §6.3](HLD.md#63-知识记忆与垃圾回收) 的保留与删除传播规则。

## 7. 算力调度、容灾与发布基建

### 7.1 增量资源池与异步隔离

V1.8.0 延续 [HLD V1.1.0 §7.1](HLD.md#71-容量与资源池) 的资源池分层，针对新增高成本或受控边界操作实行队列与连接池物理隔离：
- **在线主链路池**：承载 `InputAdmission`、内存 AST Hook 判定与实时强类型本体读取，严禁被在线大模型评审、批量血缘重建或全量 MCP 巡检占用线程。
- **异步评估与漂移巡检池**：`OnlineEvalWorker` 消费异步评估队列并严格扣减每规则独立每日预算池；`McpDriftMonitorWorker` 独立限流轮询外部 MCP 端点发现快照，避免远端服务抖动拖垮主服务连接池。
- **隔离沙箱池（`OSS07`）**：仅当运行非可信代码片段或隔离文档/浏览器步骤时按镜像摘要拉起一次性容器，执行超时或非零退出即时失败并强制追踪清理核查状态。

### 7.2 增量故障域与异常应对策略（覆盖 `E7—E12` 与 `RISK16—RISK20`）

| 故障或异常场景 | 即时架构行为（禁止隐藏或自愈伪装） | 恢复与人工干预路径 |
|---|---|---|
| 空配置 / 损坏 `PluginPackage` / `OntologyPack` 缺映射（`E7`） | 准入与导入端点直接返回结构化 `HTTP 422 ErrorEnvelope`，保持 `Draft` 并明确指出缺失项 | 开发者补齐字段/映射/签名文件后重新提交校验；不回退未授权默认配置 |
| 声明式 Hook 冲突或试图降级企业底线（`E8` / `RISK16`） | 静态校验拦截环路或无效 AST 表达式；运行期始终按企业强制规则最高优先执行 | 管理员在 `J10` 修订规则并用 `If-Match` 提交；开发者尝试更改强制项直接返回 403 |
| 远端 MCP 能力漂移或超时不可达（`E9` / `RISK18`） | 调用前对比快照不一致或发现超时一律阻断出站，记 `McpDriftRecord` 并置 `DriftBlocked` | 安全管理员在 `T18` 核查字段级 Diff 后显式签核新基线，或吊销该服务同步停用安装实例 |
| OAuth 2.1 换票失败、令牌过期或员工撤权（`E10` / `RISK20`） | 网关在出站前立即拒绝并返回 401/403 委托失败错误码，审计记录归属该员工；真实 IdP/MCP/Linux `runsc` 未具备前采用 `SIMULATED` 适配器 | 员工重新授权或调整岗位权限后由新步骤发起，禁止回退高权限共享静态账号；生产环境随 `HLD-U07—U09` 准入 |
| 血缘含环或写回前源版本漂移 / 超时 `Unknown`（`E11` / `RISK17`） | 血缘含环返回 409；版本失配拦截写回转 `Failed`；写入超时保持 `Unknown` 锁定唯一键 | 业务人员在 `N20` 核查 `query_action` 或按新源版本重新暂存提案；`0142` 脏文本保持只读归档 |
| 全域紧急停用与在途 Run 并发竞态（`E12`） | 事务提交 `EmergencyDisabled` 后所有未发送步骤 100% 拒绝；已发出但未确认外部请求保留 `Unknown` 核查链路 | 管理员在 `T17` 查看全域停用原因与影响实例；已结束运行与审计快照永久保留可读 |
| 在线评估费用溢出或脱敏遗漏（`RISK19`） | 达到规则每日 Token 硬上限即时暂停抽样；评估超限只记评估任务失败，不影响业务 Run | 运维调高配额或质量负责人更新脱敏正则表达式并在 `J13` 人工复核确认后批复入库 |

### 7.3 开源单仓库迁移与 `StarterPack` 复建基建

1. **数据库迁移连续性**：Alembic 迁移从现有 `0144_approval_application_title` 起按版本顺序追加 `0145+`（依次覆盖 `harness`、`ontology`、`plugins` 三域 schema 表结构、唯一键、复合外键及 PostgreSQL `RLS` 策略），支持空库全量初始化与 `0142` / `0144` 存量平滑升版。
2. **兼容只读保护**：对 `0142` 既有的文本式本体表记录建立显式兼容性映射与只读展示视图，确保既有历史业务与测试不被破坏，同时所有新建与升级定义强制进入强类型表结构。
3. **开源一键 `SIMULATED` 闭环**：仓库提供标准本地演示启动与引导脚本（零外部云账号或商用密钥依赖），自动注入模拟 OAuth IdP、模拟受控 MCP 服务、大药业“库存异常处置” `StarterPack`（含 6—8 个强类型对象、`PLG-INV-STARTER` 与 `HP-INV-V2`），直接支撑 `V10` 垂直样板与本地 CI 端到端回归。

### 7.4 增量验证清单（`HLD-V14—HLD-V17`）与下游交接矩阵

| 检查 ID | 入口、角色与核心动作 | 预期可观察断言 | 当前状态 |
|---|---|---|---|
| `HLD-V14` | `J09—J13`，治理管理员/开发者/质量负责人：发布受门禁保护的 `HarnessProfile`、配置 6 挂载点企业强制 `Deny`、执行 `REPLAY` 与在线脱敏回流 | 历史在途 Run 版本零漂移；强制 Hook 不可被下层覆写且审计 1:1 留痕；`REPLAY` 零业务库写入；脱敏样本需人工批复才入新草稿 | `NOT_RUN`（依赖 `S005` / `S008` 实现） |
| `HLD-V15` | `N17—N20` / `W01`，架构师/安全员/业务审批人：导入 `OntologyPack`、验证 `0142` 兼容、三级 `SecurityMarking` 试算、触发血缘阻断与 `ActionProposal` 写回 | 缺单位/映射包被拒（422）；越权属性与跨区多跳 100% 截断；破坏性变更阻断下游发布；源版本漂移阻断写回，`Unknown` 仅允许只读 `query_action` | `NOT_RUN`（依赖 `S005` / `S008` 实现） |
| `HLD-V16` | `T15—T19`，开发者/安全审核员/治理管理员：打包扫描、提交人自审阻断、组织安装灰度、触发 MCP 漂移阻断、OAuth 换票与全域紧急停用竞态 | 注入与宽松 Schema 触发 `ScanFailed`；自审返回 403；MCP 字段级漂移立即阻断为 `DriftBlocked`；Secret 零回显；全域停用后新 Step 100% 拒绝 | `NOT_RUN`（依赖 `S005` / `S008` 实现） |
| `HLD-V17` | `V10` 垂直样板与 `NFR21` 开源一键复建：在干净 PostgreSQL 18 + `SIMULATED` 环境执行建库、从 `0144` 升级、导入大药业 `StarterPack` 并跑通 30 个模拟任务 | 全部成功与异常路径（越权、版本冲突、MCP 漂移、写回超时 `Unknown`、紧急停用竞态）完整闭环且零重复建单、零明文外泄 | `NOT_RUN`（依赖 `M-U1` 工程实现） |

**下游交接责任表**：

| 接收规范 / 阶段 | 本 HLD V1.2.0 交付输入 | 下游必须返回的设计与验证产物 |
|---|---|---|
| **S005-1（`LLD-DATA` 升级）** | `CP24/25/26` 三域 PostgreSQL 独立 schema 边界、`0145+` 迁移顺序、`0142` 只读兼容视图、递归 CTE 血缘与 `RLS` 隔离边界（`ADR-012`） | 完整 DDL、复合约束/唯一键、索引策略、敏感分类与保留规则、`StarterPack` 数据字典及校验通过证据 |
| **S005-2（`LLD-BACK` 升级）** | `/api/v1/harness/*`、`/api/v1/ontology/*`、`/api/v1/plugins/*` 接口族、`T08—T11` 事务及 `Outbox/LISTEN` 停用传播、AST 编译与扫描错误码 | 精确 OpenAPI 与 `shared.schema.json` 增量定义、`If-Match` 409 并发守卫、OAuth 2.1 OBO 换票与 MCP 漂移网关状态流 |
| **S005-3（`LLD-AGENT` 升级）** | 6 挂载点受控 JSON-AST 裁决链、3 个本体标准工具权限注入、`SecurityMarking` 上下文装配、确定性 `REPLAY` 与异步 `OnlineEvalWorker` | 工具 JSON Schema（`additionalProperties=false`）、`Explore/Plan/Execute/Verify` 节点提示词模板与离线/在线评估执行规范 |
| **S005-4（`LLD-FRONT` 升级）** | [V1.8.0 原型规范](ui/new/Senly_AIplatform_v10/governance-upgrade-v11-spec.md)、[V1.8.0 页面映射](prd-prototype-map-v1.8.0.csv)、LogicFlow/CodeMirror 消费边界 | `J09—J13`、`N17—N20`、`T15—T19` 共 14 页 1:1 React 组件映射、类型生成规则、受控表单/抽屉与全状态交互验收规范 |
| **S006 / S007 / S009—S012** | `AC11—AC13`、`HLD-V14—V17`、跨模块一致性基线与开源自托管部署模型 | TRB 跨规范审阅、正式迭代工单 DAG、全量 `SIMULATED` 验收与安全对抗（`S010`）及开源复建运维指南（`S011` / `S012`） |

## 8. 安全控制与合规防线

### 8.1 身份委托、职责分离与纵深防御

1. **不可伪造的主体链路**：Web、HeySenly 桌面端与开放 CLI 的员工身份由可信网关认证注入，任何模型输出、工具参数或前端表单不可声明或提升主体权限；运行时将员工身份与设备会话同步注入本体工具 `query_ontology_graph`、`traverse_ontology_links` 及 `CredentialBrokerBinding`。
2. **严格职责分离（SoD）**：插件提交开发者不得自审上架（403 `SELF_APPROVAL_DENIED`）；普通开发者不得降低或关闭企业强制安全 Hook（403）或自行放行 MCP 漂移事件；低分在线样本不得未经质量负责人复核直接改写 `Golden Set`。
3. **数据库与秘密纵深隔离**：PostgreSQL 运行服务账号严格遵循 `NOSUPERUSER`、`NOBYPASSRLS`，三域新表全量启用 `RLS` 并绑定 `environment_id` 与 `organization_id` 事务会话变量；`CredentialBrokerBinding` 中的 Client Secret 仅通过 KMS 密文托管引用，浏览器接口、普通审计日志、`TrajectorySnapshot` 与模型输入永远只写不回显。

### 8.2 增量威胁模型与残余风险

| 增量威胁场景 | 架构强制控制点 | 残余风险与持续验证负责人 |
|---|---|---|
| **MCP 远端能力漂移与 Tool Poisoning** | 上架前静态扫描阻断宽松 Schema 与指令注入文案；网关定时与每次调用前校验 `tools/list` / `resources/list` 规范化哈希，不匹配立即置 `DriftBlocked` | 远端在功能描述等价下修改语义文本可能产生误阻断告警，由安全审核员在 `T18` 核对 Diff 处置（`S010` / `S011` 维护） |
| **Hook 规则表达式注入或越权篡改** | 禁用任意脚本执行，采用无副作用白名单 JSON-AST 求值与深度限制；企业强制底线优先序高于应用层且仅产生 `Allow/Ask/Deny` | AST 操作符扩展或规则优先级配置失误需在 `S009` / `S010` 对抗用例中覆盖（`senly/harness` 负责人） |
| **本体多跳关系横向越权与敏字段外泄** | `SecurityMarking` 在属性级与关系级同时下推至图谱查询、`traverse_ontology_links` 跳数遍历及 `ContextBuilder`，越权路径截断并记录缺口 | 新增第三方数据源或复杂关联接口时可能遗漏标记继承规则，需随 `N18` 越权试算与 `S010` 矩阵验证更新（`senly/ontology` 负责人） |
| **OAuth 委托凭据与上游令牌泄露** | Secret 只写不回显；服务端 OBO 短时令牌仅在受控内存使用，禁止传入模型上下文、错误摘要与轨迹快照；员工撤权即刻拒绝出站 | 上游 IdP 撤权缓存同步若存在延迟将留存短窗残余风险，须由 `HLD-U07` 在生产联调前实测确认并收窄有效期 |
| **评估样本回流泄漏 PII 与沙箱清理残余** | 在线低分轨迹经结构化正则脱敏后转入人工批复队列（`J13`）再写入新草稿；`OSS07` 任务强制追踪目录与凭证销毁回执（`J11`） | 正则对非标准自由文本中的隐式隐私识别存在残余漏报可能，须依赖 `J13` 质量负责人二次把关及定期脱敏字典更新 |

### 8.3 设计检查与证据边界

本文件为 `S004` 阶段交付的架构增量设计文档（`DESIGN`），定义三域治理控制面、模块边界、`ADR-011—ADR-013` 与向下游 `S005-1/2/3/4` 交接输入。所有工程验证断言（`HLD-V14—HLD-V17`）与 `NFR18—NFR21` 指标在代码实施前保持 `NOT_RUN`；[HLD V1.1.0](HLD.md) 基线校验关系保持完整未改动。结构、链接、编号覆盖、Mermaid 语法与用词核查结果见 `.research_work/check_hld_v12.py` 运行输出。
