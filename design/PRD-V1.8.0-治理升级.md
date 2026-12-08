# Senly / HeySenly AI 中台产品需求规格说明书（V1.8.0 治理升级增量）

## 1. 版本记录与修订

| 日期 | 版本 | 说明 | 编制责任 |
|---|---|---|---|
| 2026-12-02 | V1.8.0 | 开源企业级治理升级增量规格：新增企业 Harness 管理（FR40）、企业本体 Ontology 治理升级（FR41）、企业 AI 插件管理与 MCP 安全网关（FR42），明确行业无关内核与大药业 Starter Pack 分层 | 产品与架构维护 |

- **文档状态**：`DRAFT / IN_REVIEW`；修订模式：`UPDATE`；能力类型：`DESIGN`；业务验收与视觉比较均保持 `NOT_RUN`。
- **与既有基线关系**：本增量文档完整继承 [PRD V1.7.0](PRD.md)（`FR01—FR39`、`CP01—CP23`、`WF01—WF20`、`BR01—BR30`、`NFR01—NFR17`、`AC01—AC10`、288 个页面、428 条页面—功能关联、128 条生产 BDD、47 条 UI BDD 及 `FR16=INACTIVE` 约束）。在选项 A 审阅通过后，随 `S003—S007` 设计推进同步并入主文档基线与校验脚本。

## 2. 文档说明

### 2.1 目的、开源定位与来源

Senly / HeySenly 定位为**开源企业级 AI 中台**。本次 V1.8.0 增量规格旨在把既有分散在运行时、工具网关、资产目录与本体模块中的能力，升级为**行业无关、可自托管复建的通用平台内核**，并将仓库既有的大药业集团零售与库存异常场景定位为**开箱即用的内置行业示例包（Starter Pack）**。平台内核不写入单一行业硬性业务分支，也不绑定单一企业内部采购审批或财务 ROI 门槛；全部新增能力在本地可复建的 `SIMULATED` 环境完成端到端闭环验收，真实生产外部系统、IdP、模型与终端认证继续按 `ENV01—ENV06` 条件独立准入。

| 来源 ID | 资料与定位 | 类型 | 本文使用范围 |
|---|---|---|---|
| SRC20 | 2026-12-02 用户治理升级目标、开源定位确认与 `UPG-D01—D05` 决定 | EXPLICIT / CONFIRMED | 确定三项治理升级范围、三域唯一权威边界、开源内核与 Starter Pack 分层、增量原型策略与验证口径 |
| SRC21 | [业务目标与价值测算](../planning/业务目标与价值测算.md) 第 7 节（`E07—E09`、`G07—G09`、`V07—V10`） | EXPLICIT / CONFIRMED | 继承增量战略目标、非目标红线、阴影路径风控、成本/收益检验条件与验证实验 |
| SRC22 | 2026-12-02 行业开源与商业平台调研（Palantir AIP、Dify/Langflow、Kong/Bifrost/IBM ContextForge、Composio/Arcade、Langfuse/LangSmith/OpenLIT） | INFERRED，限公开资料与方法对标 | 提供架构对照与机会识别，不直接推定既有系统或第三方厂商具备企业生产条件 |

### 2.2 核心名词与对象

| 域 | 核心对象 | 唯一权威归属与定义 |
|---|---|---|
| Harness 域（FR40 / CP24） | `HarnessProfile` | 版本化不可变运行控制配置：定义允许的角色图拓扑、上下文 Token 分配与压缩策略、循环/工具/时长/费用熔断上限、绑定的 `HookPolicy` 列表与 `SandboxProfile` 引用 |
| Harness 域（FR40 / CP24） | `HookPolicy` | 声明式确定性拦截策略：挂载至 6 个固定运行节点（`InputAdmission` / `BeforeModelSend` / `PreToolUse` / `BeforeLocalInput` / `PostToolUse` / `BeforeAdoption`），只产出 `Allow / Ask / Deny` |
| Harness 域（FR40 / CP24） | `HookDecisionRecord` | 每次 Hook 裁决的不可变审计记录：关联 `run_id`、`step_id`、`policy_revision`、命中规则编号、裁决动作与结构化原因，禁止记录明文密钥 |
| Harness 域（FR40 / CP24） | `SandboxProfile` | OSS07 隔离执行配置：固定容器/沙箱镜像摘要、CPU/内存/磁盘/时长配额、网络阻断策略与任务结束后的目录清理核查回执 |
| Harness 域（FR40 / CP24） | `TrajectorySnapshot` | 单次 Run 的不可变执行轨迹快照：按步骤索引保存输入摘要、上下文组装清单、模型调用引用、工具意图、Hook 裁决与源回执摘要，用于确定性回放对比 |
| Harness 域（FR40 / CP24） | `OnlineEvalRule` / `GoldenSampleCandidate` | 线上抽样评估配置及低分/异常轨迹脱敏后生成的候选回归样本，需经责任人审核批准才能写入固定 `Golden Set` |
| Ontology 域（FR41 / CP25） | `ObjectType` / `LinkType` | 强类型业务对象与有向基数关系：包含结构化属性（类型、单位、主键、时态字段、敏感分级）、来源映射及生效区间，取代纯文本建模字段 |
| Ontology 域（FR41 / CP25） | `Interface` | 跨对象共享的多态语义接口（例如“可审批单据”“可追踪批次”），使通用 Skill 与 Agent 可面向抽象语义接口编写与复用 |
| Ontology 域（FR41 / CP25） | `ActionType` / `ActionProposal` | 强类型业务动作定义与暂存写回提案：Agent 提案先形成绑定源对象版本与参数摘要的 `ActionProposal`，经前置规则校验与原审批确认后由 `CP03` 受控写回 |
| Ontology 域（FR41 / CP25） | `SecurityMarking` | 对象级、属性级与关系级安全标记：绑定组织、门店、法人、密级或资质范围，在检索、多跳遍历及上下文组装时下推生效 |
| Ontology 域（FR41 / CP25） | `LineageEdge` / `OntologyPack` | 从数据源、数据产品、对象/关系/接口/规则到下游插件、Skill、Workflow 与应用的有向血缘边；`OntologyPack` 为可导入导出、行业无关的本体包交付格式 |
| Plugin 域（FR42 / CP26） | `PluginManifest` / `PluginPackage` | 组合式企业 AI 插件包清单与不可变归档：打包 `Skill`、受控 `MCP Server / REST Tool`、`ContextProfile`、`HookPolicy` 模板、依赖 `Ontology` 版本与自测样本，附带 RFC8785 摘要与发布签名 |
| Plugin 域（FR42 / CP26） | `PluginInstallation` | 插件在指定环境、组织、岗位或应用中的安装实例：记录固定版本、灰度范围、启停状态、绑定的 `CredentialBrokerBinding` 与回滚指针 |
| Plugin 域（FR42 / CP26） | `McpDriftRecord` | 远端 MCP 能力发现快照比对记录：记录工具增删、参数 Schema 变化或描述篡改差异，触发调用阻断与管理员重审 |
| Plugin 域（FR42 / CP26） | `CredentialBrokerBinding` / `StarterPack` | 服务端托管的 OAuth 2.1 / OIDC 按当前员工委托（On-Behalf-Of）凭据交换配置；`StarterPack` 为包含示例本体包、插件包与评估样本的开箱即用业务包 |

## 3. 项目背景与目标

### 3.1 业务背景与开源定位

Senly / HeySenly 已在 V1.7.0 形成完整的模块化运行与治理基线，但面对开源用户自托管与企业多部门扩展需求时，仍存在三项关键演进缺口：
1. **运行控制尚未资产化与闭环**：`Harness` 控制参数与 6 个 Hook 挂载点分散在服务代码中，无法像软件发布物一样版本化管理、灰度对比与回放验证；离线评估门禁与生产线上抽样评估尚未形成样本回流闭环。
2. **本体治理仍停留于文本级目录**：当前 `senly/ontology/models.py` 中对象字段、关系端点与权限以纯文本保存，缺少强类型 Schema、多态 `Interface`、自动下推的 `SecurityMarking`、破坏性变更血缘阻断及与 `CP03` 对接的动作暂存写回。
3. **能力生态呈现碎片化**：REST 工具、MCP 服务、`SkillPackage` 与 `ContextProfile` 各自独立登记，缺少统一插件打包分发中心、远端 MCP 能力漂移（Tool Poisoning / Rug Pull）防线及员工委托鉴权网关。

V1.8.0 采用**通用平台内核 + 可选行业示例包（Starter Pack）**的开源分层：平台内核只实现强类型协议、安全边界、插件网关与评估控制面；既有大药业“库存异常处置”作为内置 `StarterPack` 验证三域闭环，供开源社区与企业开发者直接克隆、运行并替换成自身行业对象与插件。

### 3.2 增量目标与成功指标

本表继承 [完成目标](../planning/完成目标.md) 的 `GOAL01—GOAL10` 及 [业务目标与价值测算](../planning/业务目标与价值测算.md) 的 `G01—G06`，补充 V1.8.0 三项增量目标：

| 目标 ID | 对应 FR / CP | 目标角色 | 核心可观察结果 | 成功指标与当前状态 |
|---|---|---|---|---|
| G07 | FR40 / CP24（增强 C06、FR11、FR12、FR13） | 平台治理员、应用开发者、质量负责人 | 使用版本化 `HarnessProfile`、声明式 Hook 策略中心、沙箱台账、轨迹回放与双闭环评估门禁治理全部多步 Agent | 变更发布前 100% 经固定样本回归门禁核验；每次 Hook 裁决留痕可查；超限与无进展调用确定性终止（阈值 `PROPOSED`，业务验收 `NOT_RUN`） |
| G08 | FR41 / CP25（增强 FR10、FR28、FR29） | 数据架构师、领域专家、业务审批人 | 通过强类型 `ObjectType / LinkType / Interface / ActionType`、`SecurityMarking` 下推、血缘阻断与 `ActionProposal` 暂存写回供给 AI 消费 | 行业无关内核支持任意导入导出 `OntologyPack`；内置大药业 Starter Pack 首批 6—8 个核心对象实现强类型复用；破坏性变更 100% 阻断未复验下游发布（`NOT_RUN`） |
| G09 | FR42 / CP26（增强 FR09、FR31、FR11） | 插件开发者、安全审核员、组织管理员 | 通过企业私有插件注册中心与统一 MCP/Tool 安全网关完成插件打包签名、安全扫描、组织/岗位安装、漂移拦截与紧急停用 | 能力接入按签名 `PluginPackage` 交付；远端 MCP 工具增删或 Schema/描述篡改 100% 阻断；全域停用后新步骤准入即时拒绝（`NOT_RUN`） |

### 3.3 三域唯一权威边界与非目标红线

- **Ontology 唯一权威**：只维护业务对象、关系、多态接口、指标口径、安全标记、血缘依赖与动作暂存提案语义；不承载传输协议、限流重试或令牌托管。
- **Plugin 唯一权威**：只维护组合打包清单、签名审核、私有注册中心分发、安装灰度、MCP 漂移防护与委托凭据代理；不定义业务语义或覆盖运行裁决。
- **Harness 唯一权威**：只维护 `HarnessProfile`、6 挂载点声明式 Hook 最终裁决（企业底线优先级高于插件模板）、OSS07 沙箱台账、轨迹回放与离线+在线评估门禁。

**非目标红线（6 条）**：
1. 不脱离高频业务动作进行全集团静态实体穷举建模。
2. 不取代 ERP/POS/WMS/CRM/OA 的原交易权威、原审批权威与结算职责；本体写回必须经过暂存提案、原审批与 `CP03`。
3. 不引入第二套任务运行状态权威或重写 `runtime.run / step / job`；四类状态继续独立维护。
4. 不允许 Hook 在模型与工具之间隐含改写业务参数或开启隐含自动重试（维持 `max_model_retries=0` 与严格 `Allow / Ask / Deny`）。
5. 不开放无审核公共外部 MCP 市场直连，不向模型、Agent 或浏览器暴露源凭据与上游令牌。
6. 不在未取得 `ENV01—ENV06` 条件前宣告生产接入或真实 ROI；`FR16` 继续保持 `INACTIVE`。

### 3.4 跨组织与开源多租户职责地图

| 组织或租户主体 | 业务与平台职责 | 权威记录位置 | 共享范围与授权来源 | 失败处理责任 |
|---|---|---|---|---|
| 平台治理与运维组织 | 维护 `HarnessProfile` 企业默认基线、强制安全 Hook、沙箱配额与全局紧急停用 | `CP24` / `CP07` / `CP08` 治理库 | 平台全局及下属环境；由平台管理员角色授权 | 负责强制拦截生效、告警升级、沙箱清理与回滚 |
| 安全与质量审核组织 | 执行 `PluginPackage` 安全审核、`McpDriftRecord` 重审、`GoldenSampleCandidate` 批复 | `CP26` / `CP07` 审核记录 | 受审组织与目标安装范围；须满足职责分离（提交者不可自审） | 拒绝带高危模式插件上架，阻断漂移服务调用 |
| 领域数据与本体维护团队 | 维护强类型 `OntologyPack`、安全标记规则、血缘影响评估与动作前置校验规则 | `CP25` / `CP04` / `CP12` 本体库 | 指定组织/业务域；跨组织共享须经原数据所有者批准 | 处理破坏性变更影响清单，组织受影响应用复验 |
| 应用与插件开发团队 | 封装并提交 `PluginPackage`、配置应用 `HarnessProfile`、提交离线评估门禁 | `CP26` / `CP05` / `CP24` 工作空间 | 所属工作空间及获批安装范围；不可越权读取其他团队凭据 | 修复扫描失败、漂移不兼容与评估未通过项 |
| 业务使用与原审批组织 | 消费受控本体知识与动作建议，在原审批或 `R03` 确认 `ActionProposal` 写回 | `CP14` / `CP03` / 外部业务系统 | 本人所属组织、门店与授权业务范围 | 确认或退回提案，核查 `Unknown` 写回状态并接收业务终态 |

## 4. 应用与数据架构图 (Mermaid)

### 4.1 四层融合治理架构

```mermaid
flowchart TD
    subgraph L1["用户、管理与开源接入层"]
        W1["业务与审批工作台（Web / HeySenly）"]
        W2["开发与本体工作台（N17—N20 / J09—J13 / T15—T19）"]
        W3["管理与安全工作台（注册中心审核 / 强制 Hook / 紧急熔断）"]
        W4["开源 CLI / Starter Pack 导入入口"]
    end

    subgraph L2["三域治理控制面（V1.8.0 新增 CP24—CP26）"]
        CP24["CP24 企业 Harness 控制面（HarnessProfile / 声明式 Hook / 沙箱 / 轨迹与双闭环 Eval）"]
        CP25["CP25 企业本体治理面（强类型对象关系接口 / SecurityMarking / 血缘阻断 / 动作暂存）"]
        CP26["CP26 企业 AI 插件管理面（PluginBundle 打包签名 / 私有注册中心 / MCP 漂移网关 / 委托鉴权）"]
    end

    subgraph L3["运行执行与确定性边界层（既有 CP01—CP08 增强）"]
        CP08["CP08 可信身份与委托授权"]
        CP01["CP01 唯一模型出口与容量预算"]
        CP03["CP03 动作审批、幂等与 MCP 安全执行网关"]
        CP06["CP06 持久 Run / Step / Job（租约与 fence）"]
        CP05["CP05 不可变资产与清单存储"]
        OSS07["OSS07 隔离沙箱执行器"]
    end

    subgraph L4["数据权威与外部生态层"]
        DB["PostgreSQL 18（业务权威 + RLS + Outbox）"]
        OBJ["版本化对象存储（插件包 / 轨迹快照 / 样本）"]
        SP["内置行业示例包（大药业 Starter Pack）"]
        EXT["外部 MCP Server / REST API / ERP / WMS / OAuth IdP"]
    end

    W1 & W2 & W3 & W4 --> CP24 & CP25 & CP26
    CP25 -->|"绑定动作定义与安全标记"| CP26
    CP26 -->|"提供固定修订插件清单"| CP24
    CP24 -->|"BeforeModelSend / 容量检查"| CP01
    CP24 -->|"PreToolUse / PostToolUse 裁决"| CP03
    CP24 -->|"隔离任务配额与清理"| OSS07
    CP25 -->|"ActionProposal 进入原审批"| CP03
    CP26 -->|"MCP 漂移核验与 OAuth 委托"| CP03
    CP24 & CP25 & CP26 --> CP05 & CP06 & CP08
    CP05 & CP06 & CP08 --> DB & OBJ
    CP03 --> EXT
    SP -.->|"可选导入示范数据与包"| CP24 & CP25 & CP26
```

### 4.2 数据权威与边界约束

| 域或对象 | 唯一写入权威服务 | 读取消费者 | 严禁越界行为 |
|---|---|---|---|
| `HarnessProfile` / `HookPolicy` | Harness 管理服务（复用 `CP05` 版本机制） | `RunService`、`CP01`、`CP03`、`CP21`、评估门禁 | 禁止应用或插件在运行态动态降级企业强制 Hook |
| `TrajectorySnapshot` / `HookDecisionRecord` | 运行提交事务与 Hook 拦截服务 | 轨迹回放器、在线评估 Worker、审计中心 | 禁止写入后覆写历史轨迹；禁止存储明文令牌与未授权敏感正文 |
| `ObjectType` / `LinkType` / `Interface` / `ActionType` / `LineageEdge` | 本体治理服务（`senly.ontology`） | `PluginPackage`、Agent 只读/暂存工具、指标与数据应用 | 禁止绕过血缘阻断强行发布存在未复验依赖的下游资产 |
| `ActionProposal` | 本体暂存服务 + `CP03` 动作服务 | 原审批系统、业务工作台、运行回读 | 禁止模型输出直接将 `ActionProposal` 置为 `Approved` 或跳过原审批写回 |
| `PluginPackage` / `PluginInstallation` / `McpDriftRecord` | 插件注册中心与 MCP 安全网关 | `RunService`、ToolRegistry、管理工作台 | 禁止未签名或扫描失败的插件安装；禁止漂移状态的 MCP 工具继续执行 |

## 5. 业务流程与状态流转 (Mermaid)

### 5.1 跨角色端到端业务流程（Starter Pack 库存异常垂直样板）

```mermaid
sequenceDiagram
    participant U as 业务员工/店长
    participant H as Harness控制面(CP24)
    participant O as 本体服务(CP25)
    participant P as 插件与MCP网关(CP26/CP03)
    participant A as 原审批与源系统
    participant E as 双闭环评估(CP07)

    U->>H: 发起任务（绑定 HarnessProfile 修订）
    H->>H: 执行 InputAdmission Hook（校验身份/配额/插件生效态）
    alt Hook 判定 Deny 或绑定插件已紧急停用
        H-->>U: 记录 HookDecisionRecord 并返回 403/422 拒绝（无模型发送）
    else Allow 继续
        H->>O: 调用 query_ontology_graph / traverse_ontology_links（注入员工身份）
        O->>O: 校验 SecurityMarking 过滤跨组织与受限属性
        O-->>H: 返回受控对象事实与版本引用
        H->>O: 调用 stage_ontology_action 生成 ActionProposal（绑定源版本与参数摘要）
        O->>A: 登记人工确认/原审批等待（Ask 持久 Wait，释放 Worker）
        A-->>H: 责任岗位提交批准决定（或拒绝/超时）
        H->>P: 执行 PreToolUse Hook 并请求受控写回工具
        P->>P: 核验 PluginInstallation 状态、MCP 能力快照摘要与 OAuth 委托换票
        alt 检测到远端 MCP 能力漂移或描述注入
            P->>P: 写入 McpDriftRecord 并置安装为 DriftBlocked
            P-->>H: 阻断出站并报错（不重发，待管理员重审）
        else 校验通过
            P->>A: 按业务唯一键出站写回并等待源回执
            alt 源回执确认成功
                P->>H: PostToolUse Hook 校验结果并提交 Step
            else 写入超时/结果未知
                P->>H: 保留 Unknown 状态与原请求核查任务（禁止重发）
            end
        end
        H->>H: 持久化 TrajectorySnapshot（脱敏凭据）
        H-->>U: 呈现可追溯结果与源业务编号
        H->>E: 触发在线抽样评估（OnlineEvalRule）
        E->>E: 若低于阈值则脱敏入库 GoldenSampleCandidate 待人工批复
    end
```

### 5.2 核心对象状态机

#### 5.2.1 `HarnessProfile` 与 `HookPolicy` 状态机

| 状态 | 进入条件 | 允许动作 | 退出条件 | 用户反馈 | 异常恢复 |
|---|---|---|---|---|---|
| `Draft` | 创建草稿或基于已发布修订克隆 | 编辑配置、增删挂载点规则、绑定沙箱配额 | 提交校验 | 显示草稿版本号与未保存差异 | `If-Match` 冲突返回 409，提示刷新最新草稿 |
| `Validating` | 提交静态规则语法与依赖完整性校验 | 读取校验进度 | 校验通过或失败 | 显示校验中状态与执行编号 | 规则循环冲突或引用失效转回 `Draft` 并返回具体行错误 |
| `ReviewPending` | 静态校验与离线回归门禁（针对 Profile）均通过 | 独立安全/质量审核员批准或退回 | 审核通过或退回 | 显示待审队列与离线报告摘要 | 提交人尝试自审返回 403 |
| `Published` | 审核通过并固化不可变 SHA-256 摘要 | 灰度绑定（`Canary`）或全量激活（`Active`）、克隆新草稿 | 启用或停用 | 展示固定修订编号与依赖摘要 | 发布配置不可原地修改 |
| `Canary` | 指定组织/应用/流量比例开启灰度生效 | 观察轨迹与在线评估对比、全量转正或回滚 | 扩量至 `Active` 或回退 | 显示灰度范围、样本对比结果 | 指标恶化时一键回滚至上一 `Active` 修订 |
| `Active` | 成为指定环境/组织的生效默认配置 | 运行态装配消费、紧急停用 | 新版本替代或停用 | 标明“当前生效”及绑定应用数 | 在途历史 Run 继续使用启动时修订，不受新版本替换影响 |
| `Disabled` | 管理员执行停用（含可选应急替换指针） | 只读查询、轨迹关联回溯 | 永久只读归档 | 提示已停用，禁止新应用绑定 | 关联新发起请求返回 409，需选择有效版本 |

#### 5.2.2 `ActionProposal` 暂存写回状态机

| 状态 | 进入条件 | 允许动作 | 退出条件 | 用户反馈 | 异常恢复 |
|---|---|---|---|---|---|
| `Staged` | Agent 调用 `stage_ontology_action` 成功写入 | 前置规则校验、取消提案 | 规则核验完成 | 显示对象版本、参数摘要与待核验标记 | 重复同键提交返回原 `proposal_id`，参数变更返回 409 |
| `RuleValidated` | 强类型字段、单位与业务前置规则全部通过 | 提交原审批等待 | 发起审批 | 显示规则核验通过依据 | 前置规则不满足直接流转 `Failed` 并提示缺失条件 |
| `ApprovalPending` | 已创建持久人工等待或关联外部原审批单 | 审批人批准、拒绝或取消 | 收到批准/拒绝/过期事件 | 显示责任审批人、截止期限与影响对象 | 超过期限转 `Expired`，释放等待不自动重试 |
| `Approved` | 取得有效批准决定且源版本未变化 | 进入 `CP03` 出站执行 | 发起写回 | 显示批准人与批准摘要 | 执行前复验源对象版本；若版本已变更则拒绝执行转 `Failed` |
| `Dispatching` | `CP03` 同事务锁定业务唯一键并出站 | 等待源系统回执 | 收到明确回执或超时 | 显示“外部处理中”与原业务键 | 禁止二次发送相同业务请求 |
| `Verified` | 源系统返回成功回执并通过 `PostToolUse` 后置核查 | 只读审计与业务接收 | 终态 | 显示源系统单据编号与确认状态 | 终态不可重新触发写回 |
| `Unknown` | 出站超时或网络中断，源结果未明 | 触发只读 `query_action` 核查原请求 | 查明成功或失败 | 明确提示“结果未明，核查中” | 查明前严格禁止重发或新建同键提案 |
| `Rejected` / `Failed` / `Expired` | 审批退回、前置校验/写回失败或等待过期 | 只读归档、重新发起新提案 | 终态 | 展示结构化错误与恢复建议 | 新提案生成独立 `proposal_id` 与新版本绑定 |

#### 5.2.3 `PluginPackage` 与 `PluginInstallation` 状态机

| 对象 | 状态 | 进入条件与允许动作 | 退出与阻断行为 |
|---|---|---|---|
| `PluginPackage` | `Draft` → `Scanning` → `ScanFailed` / `ReviewPending` → `Published` → `Revoked` | `Draft` 允许编辑 Manifest；提交后进入 `Scanning`（校验签名、Schema、禁止工具与描述注入）；`ScanFailed` 阻断流转并展示风险位置；`ReviewPending` 由独立安全管理员签核至 `Published`；`Revoked` 永久吊销 | `Revoked` 触发所有关联 `PluginInstallation` 同步失效并即时阻断新步骤调用；历史审计与运行快照保持可读 |
| `PluginInstallation` | `Installing` → `Active` ↔ `DriftBlocked` / `EmergencyDisabled` → `Uninstalled` | 安装时绑定环境、组织/岗位、固定插件修订与 `CredentialBrokerBinding`；运行中发生 MCP 能力漂移自动转 `DriftBlocked`；管理员可秒级切换 `EmergencyDisabled` | `DriftBlocked` 与 `EmergencyDisabled` 下 `PreToolUse` 与 `InputAdmission` 100% 拒绝执行；管理员完成漂移 Diff 重审或更换版本后方可恢复 `Active` |

#### 5.2.4 `OnlineEvalTask` 与 `GoldenSampleCandidate` 回流状态机

| 状态 | 进入条件 | 允许动作 | 退出与防污染守卫 |
|---|---|---|---|
| `Sampled` | 已终态 Run 命中 `OnlineEvalRule` 抽样条件 | 异步排队调度评估模型 | 仅在事务外异步执行，不阻塞原业务返回 |
| `Scoring` | 评估 Worker 领取并调用 `CP01`（独立预算）评分 | 计算确定性规则项与模型评判项 | 模型超时或超预算转评估失败记录，不影响原 Run 终态 |
| `Passed` / `BelowThreshold` | 评分完成并与阈值比较 | 计入线上质量看板；低分项触发脱敏提取 | 禁止自动修改线上 Prompt、插件或评估集 |
| `SanitizedCandidate` | 脱敏流水线剥离密钥、令牌、个人身份信息后生成候选样本 | 质量负责人预览 Diff、编辑期望答案并批准/驳回 | 未脱敏或含明文敏感正文禁止进入候选池 |
| `ApprovedForDataset` / `Rejected` | 质量负责人手工确认或驳回 | 追加写入指定 `EvaluationDataset` 新草稿版本 | 必须生成数据集新版本，严禁覆盖既有已发布版本 |

### 5.3 增量工作流清单

| 工作流 ID | 名称 | 触发与核心节点 | 产出与完成依据 |
|---|---|---|---|
| WF21 | Harness 发布、拦截与双闭环评估流 | `HarnessProfile` 配置 → 离线回归门禁（`J13`）→ 审核发布/灰度 → 运行态 6 挂载点 Hook 拦截（`J10`）→ 轨迹保存与回放对比（`J12`）→ 在线抽样评估与样本脱敏回流（`J13`） | 不可变 `HarnessProfile` 修订、`HookDecisionRecord`、离线/在线评估报告与新增 `EvaluationDataset` 修订 |
| WF22 | 强类型本体治理、血缘阻断与暂存写回流 | 导入 `OntologyPack` 或创建强类型对象/关系/接口（`N17`）→ 配置 `SecurityMarking`（`N18`）→ 血缘影响分析与上游变更阻断（`N19`）→ Agent 查询并暂存 `ActionProposal`（`N20`）→ 原审批与 `CP03` 受控写回 | 强类型本体修订、阻断清单、`ActionProposal` 终态与源系统单据回读证据 |
| WF23 | 企业 AI 插件打包、安装、防漂移与熔断流 | `PluginManifest` 打包签名 → 静态安全扫描（`T16`）→ 审核上架私有注册中心（`T15`）→ 按组织/岗位安装灰度与绑定 `CredentialBrokerBinding`（`T17/T19`）→ 运行前 MCP 漂移比对（`T18`）→ 漂移阻断或全域紧急停用 | 签名 `PluginPackage`、`PluginInstallation` 生效回执、`McpDriftRecord` 与停用阻断审计 |

## 6. 竞品分析 (Competitor Analysis)

基于 2026-12-02 公开架构资料检索（`SRC22`），将主流企业 AI 平台与治理组件按同类赛道与我们的升级方向进行客观对标：

| 序号 | 对标产品/方案 | 定位与技术模式 | 核心优势 | 局限与未覆盖问题 | Senly V1.8.0 开源内核的机会点 |
|---|---|---|---|---|---|
| 1 | **Palantir AIP** | 闭源垂直一体企业控制面（Ontology + Agent + App） | 语义层与动能层深度统一，原生行/列/对象级安全标记、暂存写回与完整血缘审计 | 闭源商业绑定、实施与许可门槛极高，难以自托管扩展开源 MCP 生态 | 以开源 PostgreSQL 18 + JSON Schema 实现轻量强类型本体、Security Marking 与暂存写回，提供行业无关内核与可插拔 Starter Pack |
| 2 | **Dify / Langflow** | 开源可视化 AI 应用与 Workflow 编排平台 | 低代码编排生态丰富、上手快、支持基础 MCP 客户端与知识库 | 缺少企业级强类型本体动能层、声明式运行 Hook 强制网关、插件签名与 MCP 漂移防线 | 保留既有工作流编排与 Asset 修订能力，补齐三域治理控制面与强制安全门禁，而非只做画布编排 |
| 3 | **Kong AI Gateway / Bifrost / IBM ContextForge** | LLM 与 MCP 安全治理网关 | 统一流量路由、虚拟密钥、OAuth 2.1 鉴权、工具白名单与 OpenTelemetry 观测 | 专注网络传输与协议代理层，不掌握企业业务本体语义、动作暂存审批与长任务轨迹回放 | 将 MCP 网关与漂移防线内聚到既有 `CP03` 动作边界与 `CP08` 可信身份，打通“员工身份 → 本体权限 → MCP 调用 → 原审批写回”全链路 |
| 4 | **Composio / Arcade** | 面向 Agent 的工具与 OAuth 托管集成市场 | 预置海量 SaaS 连接器，解决按用户 OAuth 令牌刷新与会话隔离痛点 | 侧重云端托管 SaaS 连接，缺少内网 ERP/WMS 原审批语义、强类型业务对象模型与私有审计闭环 | 吸收其按员工委托（On-Behalf-Of）凭据代理理念，但坚持凭据私有托管、内网受控与 `PluginBundle` 一体化交付 |
| 5 | **Langfuse / LangSmith / OpenLIT** | AI 可观测、Tracing 与 Eval 平台 | 多步轨迹追踪、Prompt 版本管理、离线数据集与线上评估指标体系成熟 | 独立于运行时控制与业务权限之外，不负责 Hook 强制阻断、插件停用或业务写回校验 | 将离线门禁、轨迹确定性回放、在线抽样评估与低分脱敏回流直接嵌入平台发布门禁与 `CP07` 审计体系 |

## 7. 功能说明概览与增量页面规划

### 7.1 增量共享能力目录（`CP24—CP26`）

| CP 编号 | 能力名称 | 定位与职责 | 关联既有 CP | 主责 FR |
|---|---|---|---|---|
| CP24 | 企业 Harness 控制面 | 承载版本化 `HarnessProfile`、6 挂载点声明式 Hook 策略引擎、OSS07 沙箱配额与回收台账、轨迹快照回放及离线+在线双闭环评估门禁 | `CP01`、`CP03`、`CP05`、`CP06`、`CP07`、`CP21` | `FR40` |
| CP25 | 企业本体治理面 | 承载强类型 `ObjectType / LinkType / Interface / ActionType`、行业无关 `OntologyPack`、安全标记下推、全链路血缘阻断与 `ActionProposal` 暂存写回 | `CP03`、`CP04`、`CP08`、`CP12`、`CP13` | `FR41` |
| CP26 | 企业 AI 插件与 MCP 安全网关 | 承载 `PluginPackage` 组合打包与签名、静态安全扫描、私有注册中心分发、按组织/岗位安装灰度、MCP 能力漂移阻断、委托凭据代理与全域紧急停用 | `CP03`、`CP05`、`CP08`、`CP15` | `FR42` |

### 7.2 功能概览表

| 编号 | 所属工作台与模块 | 功能名称 | 核心升级描述 | 对既有功能的兼容增强 | 优先级 |
|---|---|---|---|---|---|
| FR40 | 开发工作台 · Harness 控制 / 管理工作台 · 安全治理 | 企业 Harness 管理与双闭环评估 | 版本化 `HarnessProfile`、声明式 Hook 引擎、OSS07 沙箱台账、轨迹回放对比、离线发布门禁与在线抽样评估回流 | 增强 `S008-C06`、`FR11` 发布门禁、`FR12` 轨迹快照、`FR13` 质量评估闭环 | P0 |
| FR41 | 开发工作台 · 数据与本体 / 业务工作台 · 审批提案 | 企业本体 Ontology 治理升级与暂存写回 | 强类型对象/关系/多态接口、`OntologyPack` 导入导出、Security Marking 下推、全链路血缘阻断、`ActionProposal` 暂存写回 | 升级 `FR29` 文本建模至强类型，协同 `FR10` 口径与 `FR28` 数据血缘、`FR03—FR06` 动作写回 | P0 |
| FR42 | 开发工作台 · 插件与工具 / 管理工作台 · 插件市场 | 企业 AI 插件管理、私有注册中心与 MCP 安全网关 | `PluginPackage` 打包签名、安全扫描审核、按组织/岗位安装灰度、MCP 漂移阻断、OAuth 2.1 员工委托代理与全域紧急停用 | 整合升级 `FR09` 工具/MCP、`FR31` Skill/Context 资产、`FR11` 应用发布依赖 | P0 |

### 7.3 增量页面规划清单（供 S003 原型扩展承接）

按 `UPG-D04`，以下 14 个页面已纳入 [Senly 工作台](ui/new/Senly_AIplatform_v10/index.html)。[基础页面映射](prd-prototype-map.csv) 记录 288 页，[V1.8.0 页面映射](prd-prototype-map-v1.8.0.csv) 记录新增页面。

| 规划页面 ID | 页面名称 | 所属工作台与栏目 | 主责 FR | 协同 FR | 核心界面职责 |
|---|---|---|---|---|---|
| `J09` | Harness Profile 目录与灰度 | 开发工作台 · 质量与控制 | `FR40` | `FR11`、`FR13` | `HarnessProfile` 列表、草稿编辑、Token 配额与循环熔断配置、版本对比与灰度切流 |
| `J10` | Hook 策略中心与拦截审计 | 管理工作台 · 安全治理 | `FR40` | `FR12`、`FR14` | 6 挂载点声明式 Hook 规则配置、企业强制底线标识、实时拦截审计流水与证据回查 |
| `J11` | 隔离沙箱配置与回收台账 | 管理工作台 · 运行治理 | `FR40` | `FR12`、`FR15` | OSS07 镜像摘要、资源配额 Profile、运行中沙箱实例状态与销毁清理核查记录 |
| `J12` | 轨迹快照与确定性回放 | 开发工作台 · 质量评估 | `FR40` | `FR12`、`FR13` | `TrajectorySnapshot` 步进查看、固定输入+工具观察回放触发、双版本输出 Diff 对比 |
| `J13` | 双闭环评估与回流看板 | 开发工作台 · 质量评估 | `FR40` | `FR13`、`FR11` | 离线发布门禁状态、`OnlineEvalRule` 抽样配置、低分异常样本脱敏预览与批复入库 |
| `N17` | 强类型接口与本体包管理 | 开发工作台 · 数据接入 | `FR41` | `FR10`、`FR28` | 强类型属性/单位/主键编辑器、多态 `Interface` 绑定、`OntologyPack` 导入导出与兼容校验 |
| `N18` | 本体安全标记权限矩阵 | 管理工作台 · 数据安全 | `FR41` | `FR14`、`FR29` | 对象/属性/关系级 `SecurityMarking` 规则矩阵、组织/门店/密级模拟预览与越权验证 |
| `N19` | 全链路血缘与变更阻断画布 | 开发工作台 · 数据接入 | `FR41` | `FR28`、`FR11`、`FR42` | 基于 LogicFlow 的“数据源→对象→规则→插件→应用”血缘图谱、破坏性变更影响高亮与阻断列表 |
| `N20` | 动作暂存提案与写回回执 | 业务工作台 · 审批与待办 | `FR41` | `FR04`、`FR05`、`FR09` | `ActionProposal` 列表与详情、源对象版本比对、前置规则核验单、原审批与 `CP03` 写回追踪 |
| `T15` | 企业私有插件市场 | 开发/管理工作台 · 插件中心 | `FR42` | `FR09`、`FR31` | 已审核 `PluginPackage` 分级目录（全集团/组织/岗位）、版本说明、依赖本体与安全评分摘要 |
| `T16` | 插件打包签名与安全扫描 | 开发工作台 · 插件中心 | `FR42` | `FR31`、`FR11` | `PluginManifest` 组装打包、SHA-256 与签名校验、静态安全扫描报告（含注入检测与白名单核查） |
| `T17` | 插件安装灰度与紧急熔断 | 管理工作台 · 插件治理 | `FR42` | `FR14`、`FR11` | 按组织/岗位/应用安装插件固定版本、灰度升级、回滚指针及一键全域紧急停用控制台 |
| `T18` | MCP 能力漂移比对与重审 | 管理工作台 · 工具与MCP | `FR42` | `FR09`、`FR14` | 远端 MCP 发现快照与基线字段级 Diff、漂移阻断告警队列、安全管理员重审放行或吊销 |
| `T19` | 插件委托凭据与运行观测 | 开发/管理工作台 · 插件治理 | `FR42` | `FR09`、`FR13` | `CredentialBrokerBinding`（OAuth 2.1/OIDC 脱敏配置）、按插件统计的调用量/P95/错误率/熔断状态 |

## 8. 详细功能描述与 BDD 验收

### 8.0 增量共用业务规则（`BR31—BR42`）与异常验收矩阵（`E7—E12`）

#### 8.0.1 增量业务规则（`BR31—BR42`）

| BR 编号 | 规则内容 | 来源与状态 |
|---|---|---|
| BR31 | 应用发布必须绑定固定修订的 `HarnessProfile`，且该修订关联的离线回归门禁必须为通过状态；历史在途 Run 始终沿用启动时固定的修订，不受后续发布或灰度切换影响 | SRC20 `UPG-D02`、SRC21 `G07`，EXPLICIT / CONFIRMED |
| BR32 | 6 个确定性 Hook 挂载点（`InputAdmission`、`BeforeModelSend`、`PreToolUse`、`BeforeLocalInput`、`PostToolUse`、`BeforeAdoption`）统一执行 `Allow / Ask / Deny`；企业强制安全 Hook 的优先级高于插件或应用级 Hook 模板，任何层不得绕过或隐含改写参数 | SRC20 `UPG-D02`、`AGENTS.md`，EXPLICIT / CONFIRMED |
| BR33 | 每次 Hook 裁决生成不可变 `HookDecisionRecord`，沙箱启动与回收生成 `SandboxExecutionRecord`，Run 终态生成 `TrajectorySnapshot`；三者与 `run_id / step_id` 强绑定，禁止记录明文密钥、OAuth 令牌与未授权敏感正文 | SRC20 `UPG-D02`、NFR04/NFR10，EXPLICIT / CONFIRMED |
| BR34 | 在线抽样评估（`OnlineEvalRule`）仅在异步隔离通道运行，不影响原业务 Run 延迟与终态；低分或失败轨迹必须经脱敏流水线去除 PII/凭据并由质量责任人显式批准后，才能形成 `EvaluationDataset` 新修订，严禁覆盖既有基线 | SRC21 `V09`、BR11，EXPLICIT / CONFIRMED |
| BR35 | 强类型 `ObjectType`、`LinkType`、`Interface`、`ActionType` 发布时必须校验属性类型、单位换算引用、主键、时态字段与来源映射；既有 `senly/ontology` 文本字段通过显式兼容迁移规则保留只读追溯，新增或升版定义必须使用强类型结构 | SRC20 `UPG-D02`、FR29，EXPLICIT / CONFIRMED |
| BR36 | 对象级、属性级与关系级 `SecurityMarking` 在图谱检索、多跳关系遍历与 `ContextBuilder` 上下文组装前后强制校验；越权对象或路径直接拒绝，受限属性按策略剔除并标明脱敏缺口 | SRC21 `7.5`、BR01，EXPLICIT / CONFIRMED |
| BR37 | 当血缘依赖图（`LineageEdge`）检测到上游数据源、数据产品、强类型本体对象/接口或规则存在破坏性变更时，必须自动将全部直接与间接下游消费者（`Plugin / Skill / Workflow / Application`）标记为 `REVALIDATION_REQUIRED` 并阻止未经复验的新发布 | SRC21 `G08`、NFR12，EXPLICIT / CONFIRMED |
| BR38 | 本体写回必须通过 `stage_ontology_action` 生成绑定当前源对象版本与参数摘要的 `ActionProposal`；经过前置规则验证、原审批确认后，由 `CP03` 携带同一业务唯一键出站写回并回读核验；审批后源对象版本变更时拒绝执行 | SRC20 `UPG-D02`、BR04—BR06，EXPLICIT / CONFIRMED |
| BR39 | `PluginPackage` 复用 `CP05` 不可变修订与 RFC8785 规范化摘要签名，提交上架前必须通过静态安全扫描（校验工具输入 `additionalProperties=false`、禁止任意 shell/SQL/任意 HTTP 工具、扫描 Tool Description 中的指令注入模式、核验外联白名单）并经过独立安全审核（提交人不可自审） | SRC20 `UPG-D02`、LLD-AGENT §3.1，EXPLICIT / CONFIRMED |
| BR40 | `PluginInstallation` 按环境、组织、岗位或应用显式绑定固定修订；管理员触发全域紧急停用或包吊销时，在同一事务记录停用版本并经 Outbox 广播，所有新 Step 准入与工具调用即时返回拒绝，历史记录保持可读 | SRC21 `G09`、BR07，EXPLICIT / CONFIRMED |
| BR41 | MCP 安全网关在能力同步与每次 `tools/call` 前比对远端发现快照摘要与已审核基线；只要检测到工具列表增删、输入输出 Schema 变动或工具描述文本变更，立即阻断调用并写入 `McpDriftRecord`，直至安全管理员核查 Diff 并重新签核后方能恢复 | SRC21 `7.5`、FR09，EXPLICIT / CONFIRMED |
| BR42 | 插件对外部系统的认证访问统一经服务端托管的 `CredentialBrokerBinding` 执行 OAuth 2.1 / OIDC 按当前员工委托（On-Behalf-Of）换票；短时访问令牌仅保留在服务端受控执行内存，禁止回传给模型、Agent、前端页面或写入轨迹快照 | SRC20 `UPG-D02`、NFR04，EXPLICIT / CONFIRMED |

#### 8.0.2 增量异常验收矩阵（`E7—E12`）

| 异常 ID | 异常场景 | 强制服务端与页面行为 | 禁止事项 |
|---|---|---|---|
| `E7` | 空配置或损坏插件包（缺少 `HarnessProfile`、本体查询范围为空、插件包无 `SKILL.md` 或签名/摘要不匹配） | 在提交或准入入口立即返回结构化 `ErrorEnvelope`（HTTP 422），明确指出缺失字段或校验失败项 | 禁止静默回退到未授权默认配置，禁止进入待审或安装态 |
| `E8` | 声明式 Hook 规则冲突或企图覆写企业安全底线 | 静态校验阶段拒绝规则保存并提示冲突规则编号；运行态始终按企业强制 Hook 最高优先级执行 | 禁止插件或应用级规则覆盖、跳过或静默忽略企业安全 Hook |
| `E9` | MCP 远端能力漂移或工具描述夹带注入指令 | 扫描阶段或调用前立即阻断并生成 `McpDriftRecord`，安装实例置为 `DriftBlocked` | 禁止自动更新基线放行调用，禁止由模型决定是否忽略 Schema 差异 |
| `E10` | OAuth 2.1/OIDC 委托换票失败、令牌过期或员工离职/转岗撤权 | 拒绝出站调用，返回 401/403 委托失败错误码并提示重新授权或撤权阻断 | 禁止回退使用高权限共享静态账号，禁止把上游错误信息中的敏感令牌回显 |
| `E11` | 本体血缘存在循环引用或动作写回前源对象版本已漂移 | 血缘保存阶段拒绝循环依赖（409）；动作执行前检测到源版本变化立即终止写回并标记提案需重新核验 | 禁止忽略版本冲突强行写回原系统，禁止跳过前置规则直接提交 |
| `E12` | 插件全域紧急停用与在途 Run 并发竞态 | 事务内已锁定停用的插件，任何正在推进的新 Step 在 `PreToolUse` / `InputAdmission` 即时拒绝；已发送的外部写回继续保留 `Unknown` 核查链路 | 禁止在停用生效后发出新的外部插件调用，禁止销毁已完成或未知写回的审计追踪 |

---

### 8.40 FR40 企业 Harness 管理与双闭环评估

| 维度 | 内容 |
|---|---|
| 功能与场景 | `CP24`，平台治理、研发与质量团队将 Agent 运行控制策略抽象为版本化 `HarnessProfile`，通过 6 个挂载点的声明式 Hook、OSS07 隔离沙箱台账、轨迹快照确定性回放及“离线门禁 + 在线抽样评估回流”保障合规与质量 |
| 触发与前置 | 开发者创建或修订应用工作流、更新模型/Prompt/插件版本、安全团队调整全局 Hook 底线，或已终态 Run 命中线上抽样规则；依赖 `CP05` 不可变版本、`CP06` Run/Step、`CP07` 评估及 `CP08` 身份 |
| 输入与输出 | 输入 `HarnessProfile` 定义、`HookPolicy` 规则、`SandboxProfile` 配额、`RunSnapshot`、评估集与 `OnlineEvalRule`；输出不可变配置修订、`HookDecisionRecord`、`SandboxExecutionRecord`、`TrajectorySnapshot` 及离线/在线评估回执 |
| 状态与完成 | 配置与规则经校验及独立审核发布，支持灰度对照与一键回滚；运行中所有拦截留存不可变审计；在线低分样本经脱敏及人工批准后才生成新版评估集；在途历史 Run 始终沿用启动时版本 |
| 职责与交接 | 平台安全团队维护企业强制 Hook 底线；应用开发者维护应用 `HarnessProfile` 与离线回归；质量团队审核回流样本；`RunService`、`CP01`、`CP03`、`CP21` 在各自调用点消费当前生效策略 |
| 验收与证据 | 执行 `BDD-FR40-A/B/C/D/UI01/UI02`、`E7—E8`、`BR31—BR34` 及 `AC11`；保留 Hook 拦截记录、沙箱清理核查、回放 Diff 与样本脱敏人工审批证据 |
| 业务逻辑 | 1. **配置资产化**：`HarnessProfile` 声明角色图允许动作、上下文 Token 配额与压缩阈值、`max_turns`/`max_tool_calls`/`max_wall_time`/无进展终止次数、成本上限及 `HookPolicy` 引用。<br>2. **声明式 Hook 裁决链**：统一按“企业强制底线 → 组织/应用策略 → 插件建议模板”顺序执行，企业强制拒绝不可被下层覆盖，裁决结果严格限于 `Allow / Ask / Deny`，禁止改写参数。<br>3. **隔离沙箱台账**：提交至 OSS07 的代码、浏览器或解析任务登记镜像摘要、资源上限与唯一租约，任务结束或超时后记录目录销毁与凭证清理回执。<br>4. **确定性轨迹回放**：`TrajectorySnapshot` 保存固定输入、上下文装配清单、模型调用引用与工具观察；支持在测试态固定历史工具观察，仅替换新版 `HarnessProfile`/Prompt/模型进行重放 Diff。<br>5. **双闭环评估门禁**：离线门禁未通过禁止绑定应用发布；在线评估按 `OnlineEvalRule` 异步抽样，低分样本经脱敏去掉敏感字段后转入 `GoldenSampleCandidate` 队列等待人工审核入库。 |
| 交互细节 | `J09` 管理 `HarnessProfile` 目录、配额参数与灰度切流；`J10` 编辑 6 挂载点 Hook 规则并实时筛选查看拦截审计；`J11` 监控沙箱配额与清理状态；`J12` 步进展开轨迹并执行双版本回放 Diff；`J13` 查看离线门禁与在线抽样看板并审核脱敏样本。支持加载态骨架、空状态引导、409 版本冲突保留编辑及 403 越权只读限制。 |
| 异常处理 | 规则配置存在矛盾或循环依赖时阻止发布；沙箱清理失败触发运维告警并标记实例异常；在线评估模型超额或超时仅记评估失败，绝不回滚或污染原业务 Run 状态；未脱敏样本严禁进入候选数据集。 |

#### 8.40.1 页面元素与规则（规划页面 `J09—J13`）

| 规划页面 | 所属工作台与标题 | 核心区域、栏目及关键控件 | 操作与交互约束 |
|---|---|---|---|
| `J09` | 开发工作台，Harness Profile 目录与灰度 | 配置列表（名称、修订、关联应用数、门禁状态、灰度比例）、详情表单（`max_turns`、`max_tool_calls`、`max_wall_time`、无进展阈值、上下文预算分布、沙箱引用）、版本对比抽屉 | 新建草稿、提交校验、绑定灰度范围、回滚上一修订；数字输入 `min=1`；未通过离线门禁禁用发布开关 |
| `J10` | 管理工作台，Hook 策略中心与拦截审计 | 6 挂载点分组切换、策略列表（优先级、作用域、条件规则表达式、动作 `Allow/Ask/Deny`、是否企业强制）、拦截流水表格（`run_id`、`step_id`、命中策略、裁决、原因码） | 创建策略、发布/停用（受 `If-Match` 保护）、点击 `run_id` 跳转 `R05/R08`；企业强制标识不可由普通开发者取消勾选 |
| `J11` | 管理工作台，隔离沙箱配置与回收台账 | `SandboxProfile` 列表（镜像摘要、CPU/内存/时长上限、网络策略）、执行回收台账（任务编号、启动/终止时点、退出状态、目录清理回执状态） | 登记新镜像 Profile、停用旧 Profile、查看清理失败告警并关联处理 |
| `J12` | 开发工作台，轨迹快照与确定性回放 | `TrajectorySnapshot` 时间线（输入摘要、Context 清单、Hook 判决徽标、工具意图与观察、源回执）、回放配置面板（选择基线快照 + 目标新 Profile/模型）、Diff 对比视图 | 触发确定性回放、切换“仅工具观察固定模式”、逐步骤对比输出与 Token 消耗差异；回放结果标记 `REPLAY` 不计入生产业务单据 |
| `J13` | 开发工作台，双闭环评估与回流看板 | 离线门禁记录表（绑定修订、通过率、阻断项）、`OnlineEvalRule` 配置表（抽样率、评估器修订、预算上限）、脱敏候选样本审核抽屉（脱敏前后摘要比对、期望答案编辑、批准/驳回） | 启停在线抽样规则、审核 `SanitizedCandidate` 并提交至指定 `EvaluationDataset` 新草稿；严禁跨项目或未脱敏入库 |

#### 8.40.2 BDD 用户故事与验收标准

作为平台治理与质量负责人，我希望通过版本化 Harness 配置、声明式 Hook、轨迹回放与双闭环评估统一控制所有 Agent 运行与发布，以确保每一次变更都安全可审计且质量可回归。

- **BDD-FR40-A / AC11**：Given 开发者创建新修订 `HarnessProfile` 并设置 `max_turns=6`、`max_wall_time=300s`，且针对某应用配置 10% `Canary` 灰度，When 同时存在历史已启动的旧版 Run 与新版灰度命中的新 Run，Then 新 Run 严格按 `max_turns=6` 执行并在超限后确定性终止，历史 Run 仍按其启动时固定的旧版修订完成；执行回滚后后续新建 Run 立即恢复至原 `Active` 修订。
- **BDD-FR40-B / AC04、AC11**：Given 管理员在 `PreToolUse` 挂载点配置一条企业强制 `Deny` 规则禁止非授权写工具调用，而某插件或应用模板声明了同节点 `Allow` 规则，When 运行中 Agent 提出该写工具意图，Then 声明式 Hook 引擎按最高优先级执行 `Deny`，立即阻断工具调用、持久化一条绑定 `run_id` 与 `step_id` 的 `HookDecisionRecord`，且不自动改写参数或发起模型重试。
- **BDD-FR40-C / AC05、AC11**：Given 应用新版本待发布且绑定了新版 `HarnessProfile`，When 离线回归门禁使用固定 `Golden Set` 或历史 `TrajectorySnapshot` 回放对比发现阻断级回归失败，Then 发布接口拒绝该修订发布并返回失败样本与 Diff 摘要；补齐修复后重新回放全部通过，方允许提交审核并发布。
- **BDD-FR40-D / AC05、AC11**：Given 已启用 `OnlineEvalRule` 对某生产应用按 10% 抽样评分，When 某次运行得分低于阈值且原始上下文包含员工账号或门店电话，Then 在线评估在异步队列完成且不改变原 Run 终态，低分轨迹经脱敏流水线剥离敏感字段后进入 `SanitizedCandidate`；质量负责人审核批准后生成 `EvaluationDataset` 新草稿版本，原已发布数据集版本保持不可变。
- **BDD-FR40-UI01 / J09、J10、J11**：Given 具备相应权限的管理员与开发者进入 `J09—J11`，When 分别执行编辑 `HarnessProfile` 草稿、查看企业强制 Hook 拦截流水、核查 OSS07 沙箱清理状态以及以普通员工身份尝试访问时，Then 控件约束、409 并发冲突保留编辑、企业强制不可降级标识及越权 403 拒绝页面状态均正确呈现。
- **BDD-FR40-UI02 / J12、J13**：Given 开发者或质量负责人打开 `J12` 与 `J13`，When 选择原 `TrajectorySnapshot` 发起回放 Diff 对比，或在 `J13` 打开 `SanitizedCandidate` 审核并批复入库时，Then 界面准确展示步骤级差异、脱敏确认提示及回流后生成的数据集新草稿链接，刷新后状态持久一致。

---

### 8.41 FR41 企业本体 Ontology 治理升级与动作暂存写回

| 维度 | 内容 |
|---|---|
| 功能与场景 | `CP25`，数据架构师与业务专家以行业无关的强类型语义定义业务对象、关系、多态接口与动作规则，利用 `SecurityMarking` 控制多跳检索与上下文边界，通过全链路血缘阻断破坏性变更，并经 `ActionProposal` 暂存写回实现受控业务变更；同时支持导入导出 `OntologyPack`（含大药业 Starter Pack） |
| 触发与前置 | 接入新业务域、导入 `OntologyPack`、升级对象/指标/规则版本、上游数据源字段变更，或 Agent 需查询对象图谱及暂存业务写回动作；依赖 `FR10`、`FR28`、`FR29`、`FR09` 及 `CP03`/`CP08` |
| 输入与输出 | 输入 `ObjectTypeDefinition`、`LinkTypeDefinition`、`InterfaceDefinition`、`ActionTypeDefinition`、`SecurityMarking` 及外部 `OntologyPack`；输出强类型本体修订、血缘依赖图、受控图谱查询结果、`ActionProposal` 暂存提案及经 `CP03` 写回的源回执 |
| 状态与完成 | 强类型定义通过结构与血缘校验后发布不可变版本；破坏性变更自动冻结受影响下游；写回提案经过前置规则校验、原审批与 `CP03` 写回后依据源系统回执确认终态 |
| 职责与交接 | 本体架构师定义强类型对象与接口；安全与业务负责人审批 `SecurityMarking` 与动作规则；Agent 只通过标准受控工具查询与暂存提案；`PluginPackage` 绑定所需本体修订；原审批与 ERP/WMS 等源系统保有最终写回权威 |
| 验收与证据 | 执行 `BDD-FR41-A/B/C/D/UI01/UI02`、`E7`、`E11`、`BR35—BR38` 及 `AC12`；保留强类型校验、历史文本向后兼容迁移、多跳越权拒绝、血缘阻断清单及动作暂存写回完整回读证据 |
| 业务逻辑 | 1. **强类型化与向后兼容**：对象必须定义强类型属性（类型、单位、主键、时态字段、敏感标记）及来源字段映射；关系定义两端对象修订与基数约束；引入 `Interface` 支持通用技能跨对象复用；旧版纯文本记录可通过迁移与只读视图兼容读取。<br>2. **行业包导入导出**：支持将一组强类型对象、关系、接口、计算规则与动作定义打包为标准 `OntologyPack` 导入导出，导入时按目标环境映射数据源连接而不泄露源系统凭证。<br>3. **SecurityMarking 自动下推**：每次图谱检索、多跳关系遍历与 `ContextBuilder` 组装上下文时，结合当前员工组织、门店、法人与密级策略执行行/列/关系过滤。<br>4. **全链路血缘阻断**：维护数据源→数据产品→本体对象/接口/规则→插件/Skill/应用的有向血缘；检测到字段删除、类型不兼容或口径改变时自动标记下游 `REVALIDATION_REQUIRED`。<br>5. **动作暂存写回**：Agent 提案形成 `ActionProposal` 并锁定当时源对象版本号与参数摘要；确认与原审批通过后交 `CP03` 写回，若期间源对象版本发生变动则拒绝出站并退回重算。 |
| 交互细节 | 升级既有 `N07—N11`、`N13—N14` 并新增 `N17—N20`：`N17` 提供结构化属性表格、多态接口选择器与 `OntologyPack` 导入导出向导；`N18` 配置行/列/关系安全标记并提供角色越权试算预览；`N19` 基于 LogicFlow 呈现全链路血缘图谱并高亮阻断节点；`N20` 供业务人员查看 `ActionProposal` 原对象版本、参数摘要与写回追踪。 |
| 异常处理 | 关系配置出现自环或非法基数时阻止发布；导入包缺少目标数据源映射时保持 `Draft` 阻断激活；多跳遍历触及未授权对象节点时立即截断路径或返回 403；源系统写回超时进入 `Unknown` 只读核查，禁止重复出站。 |

#### 8.41.1 页面元素与规则（规划页面 `N17—N20`，协同 `N09—N11/N13—N14`）

| 规划页面 | 所属工作台与标题 | 核心区域、栏目及关键控件 | 操作与交互约束 |
|---|---|---|---|
| `N17` | 开发工作台，强类型接口与本体包管理 | 强类型 `ObjectType` 属性表（字段名、数据类型、单位、主键标识、时态字段、敏感级别、来源列）、`Interface` 定义与实现对象映射表、`OntologyPack` 导入导出面板 | 新增/编辑结构化属性、绑定 `Interface`、导出标准 JSON 包、上传并校验导入包；导入前需绑定当前环境数据源，缺少单位或主键禁止提交发布 |
| `N18` | 管理工作台，本体安全标记权限矩阵 | `SecurityMarking` 规则表（标记编号、作用域对象/属性/关系、允许组织/岗位条件、越权策略：拒绝或字段剔除）、权限试算模拟器（选择员工身份与目标对象） | 新增/编辑安全标记、执行只读试算验证可见属性与关系路径；试算仅预览结果，不产生业务写入 |
| `N19` | 开发工作台，全链路血缘与变更阻断画布 | LogicFlow 交互血缘画布（上游数据源 → 数据产品 → 本体对象/规则 → 插件 → 应用）、破坏性变更对比抽屉、受影响下游阻断清单（标记 `REVALIDATION_REQUIRED`） | 点击节点查看修订与依赖关系、触发影响面扫描、一键通知下游负责人或标记复验通过；未复验下游禁用发布按钮 |
| `N20` | 业务工作台，动作暂存提案与写回回执 | `ActionProposal` 队列（提案编号、动作类型、绑定对象及源版本、参数摘要、前置规则结果、状态）、详情比对面板（提案时快照 vs 源系统当前版本）、审批与 `CP03` 回执追踪区 | 查看详情、发起原审批、批准/退回（需填写依据）、发起只读 `query_action` 核查 `Unknown` 写回；源版本失配时禁用“确认执行”并提示刷新重算 |

#### 8.41.2 BDD 用户故事与验收标准

作为数据架构师与业务审批负责人，我希望通过强类型本体、安全标记下推、血缘变更阻断与动作暂存写回机制管理企业核心语义，使不同团队与 Agent 能够在严格边界内安全复用业务对象并执行受控操作。

- **BDD-FR41-A / AC05、AC12**：Given 架构师在 `N17` 创建或通过 `OntologyPack` 导入强类型 `ObjectType`（含属性类型、单位、主键及来源映射）、`LinkType` 与 `Interface`，When 执行校验与发布并同时保留历史 `0142` 遗留文本定义，Then 新定义按强类型 JSON Schema 校验通过并可供下游消费，缺乏必填单位或主键的草稿被拒绝发布，历史文本定义继续通过兼容只读接口正常回读。
- **BDD-FR41-B / AC04、AC12**：Given `ObjectType` 的某敏感属性（如采购成本）及一条跨门店关系配置了 `SecurityMarking` 限制仅华南区供应链经理可读，When 华东店长或普通店员通过受控本体工具 `query_ontology_graph` / `traverse_ontology_links` 查询或展开上下文，Then 返回结果严格过滤受限属性并拒绝跨区域多跳关系遍历，越权直接读取该标记资源返回 403。
- **BDD-FR41-C / AC05、AC12**：Given 某强类型对象已通过 `LineageEdge` 被一个已发布 `PluginPackage` 与两个应用依赖，When 数据架构师删除该对象关键属性或修改计算规则输出类型形成破坏性变更并发布新版，Then 系统自动识别全部下游消费者并将其状态标记为 `REVALIDATION_REQUIRED`，在下游完成适配与复验前阻止新应用版本发布。
- **BDD-FR41-D / AC03、AC06、AC12**：Given Agent 调用 `stage_ontology_action` 对某库存批次生成 `ActionProposal`（绑定源版本 `v1`），When 情景一源版本保持 `v1` 且责任人批准后交 `CP03` 写回，Then 源系统成功建单且提案流转 `Verified` 并回读源单号；情景二审批期间源对象升版至 `v2` 或出站写回超时，Then 版本失配立即阻止出站写回并转 `Failed`，超时则保留 `Unknown` 并允许只读 `query_action` 核查而绝不重发。
- **BDD-FR41-UI01 / N17、N18**：Given 授权角色访问 `N17` 与 `N18`，When 编辑强类型字段约束、导入 `OntologyPack` 并执行安全标记越权试算时，Then 表单类型检验、导入数据源映射缺失提示及试算结果中的受限字段剔除展示均正确响应。
- **BDD-FR41-UI02 / N19、N20**：Given 开发者访问 `N19` 与审批人访问 `N20`，When 在血缘画布点击发生破坏性变更的对象节点查看阻断列表，以及在 `N20` 核对 `ActionProposal` 源版本差异并提交决定时，Then 画布准确高亮受影响下游，`N20` 在源版本失配时禁用执行按钮并保留拒绝理由。

---

### 8.42 FR42 企业 AI 插件管理、私有注册中心与 MCP 安全网关

| 维度 | 内容 |
|---|---|
| 功能与场景 | `CP26`，开发者将 `Skill`、`MCP Server / REST Tool`、`ContextProfile`、`HookPolicy` 模板与本体依赖打包为带签名的 `PluginPackage` 上架企业私有注册中心；安全团队审核后按组织/岗位灰度安装，运行时由统一网关执行 MCP 能力漂移拦截、OAuth 2.1 员工委托令牌代理与秒级全域紧急停用 |
| 触发与前置 | 研发团队封装可复用业务插件包、导入社区/内置 `StarterPack`、安全管理员审核或停用插件、Agent 运行中调用插件工具或 MCP 服务；依赖 `FR09`、`FR11`、`FR14`、`FR31` 及 `CP03`/`CP05`/`CP08` |
| 输入与输出 | 输入 `PluginManifest`、配套文件、MCP 端点与协议配置、OAuth 委托配置；输出签名 `PluginPackage`、静态扫描报告、`PluginInstallation`、`McpDriftRecord`、委托代理执行回执与停用审计 |
| 状态与完成 | 插件包经扫描与独立安全审核后发布；安装绑定固定修订并校验依赖本体版本；每次调用前通过 MCP 漂移比对与当前员工委托换票；停用指令在事务提交与 Outbox 传播后即时阻断全部新步骤调用 |
| 职责与交接 | 插件开发者打包与提交；安全审核员执行独立审核及处理 MCP 漂移告警；组织管理员管理安装、灰度与熔断；`RunService` 与 `ToolRegistry` 在清单组装及 `PreToolUse` 消费生效安装状态与 MCP 网关 |
| 验收与证据 | 执行 `BDD-FR42-A/B/C/D/UI01/UI02`、`E7`、`E9—E10`、`E12`、`BR39—BR42` 及 `AC13`；保留扫描拦截、独立审核、组织安装隔离、MCP 漂移阻断、委托令牌隔离及全域停用竞态验收证据 |
| 业务逻辑 | 1. **组合打包与签名**：`PluginManifest` 采用 RFC8785 规范化摘要与发布签名固定全部组成资产修订与依赖本体修订；禁止运行时隐式拉取未锁定版本的远端文件。<br>2. **静态安全扫描**：提交上架前自动检查：`SKILL.md` 存在性、所有工具输入 `additionalProperties=false`、禁止任意 shell/SQL/未注册 HTTP 工具、Tool Description 指令注入特征扫描、外联域名白名单核查。<br>3. **私有注册中心与安装灰度**：支持按全平台/指定组织/指定岗位控制市场可见性；安装记录固定绑定版本与 `CredentialBrokerBinding`，支持双版本灰度与一键回滚。<br>4. **MCP 能力漂移防线**：网关定时及在调用前核验远端 `tools/list` / `resources/list` / `prompts/list` 快照摘要，一旦发现增删改或描述篡改立即将安装置为 `DriftBlocked` 并阻断调用。<br>5. **OAuth 2.1 / OIDC 委托代理与紧急熔断**：网关在服务端根据当前员工身份换取最小权限短时令牌调用外部系统；管理员触发全域停用时，新步骤准入与工具调用 100% 拒绝。 |
| 交互细节 | 整合既有 `T01—T14` 与 `S01—S06`，新增 `T15—T19`：`T15` 展示分级私有插件市场与依赖关系；`T16` 展示打包清单与逐项扫描安全报告；`T17` 管理组织/岗位安装、灰度升级与全域紧急停用；`T18` 并排对比 MCP 基线快照与漂移快照字段 Diff；`T19` 脱敏配置 OAuth 委托参数（密钥只写不回显）并展示插件级 P95、错误率与熔断面板。 |
| 异常处理 | 扫描检出危险工具或描述注入时强制转为 `ScanFailed` 阻断审核；提交人自行审核返回 403；远端 MCP 发现超时不放行未验证工具调用；委托换票失败或员工撤权立即拒绝出站且不泄露上游 Token。 |

#### 8.42.1 页面元素与规则（规划页面 `T15—T19`，协同 `T07—T09/S01—S06`）

| 规划页面 | 所属工作台与标题 | 核心区域、栏目及关键控件 | 操作与交互约束 |
|---|---|---|---|
| `T15` | 开发/管理工作台，企业私有插件市场 | 分类筛选（全部 / 内置 Starter Pack / 组织私有 / 待审核）、插件卡片与列表（名称、最新版本、签名状态、依赖本体修订、可见范围、安装数）、插件详情抽屉（含组成的 Skill / MCP / Hook 模板清单） | 搜索、按组织/岗位过滤、进入安装配置或下载审计摘要；未审核或已吊销插件不对普通业务团队展示安装按钮 |
| `T16` | 开发工作台，插件打包签名与安全扫描 | Manifest 组装器（选择固定修订的 Skill、Tool/MCP、ContextProfile、Hook 模板、本体绑定）、签名摘要与证书状态、静态安全扫描结果列表（规则项、风险等级、命中路径、详情） | 生成包并触发扫描、修复问题后重扫、提交独立审核；`ScanFailed` 状态下“提交审核”按钮禁用 |
| `T17` | 管理工作台，插件安装灰度与紧急熔断 | 安装实例表（环境、组织/岗位、当前版本、灰度比例、运行状态 `Active/DriftBlocked/EmergencyDisabled`）、全域紧急停用控制区（确认弹窗 + 强制填写原因） | 安装新版本、调整灰度范围、回滚至上一版本、触发单组织停用或全域紧急停用；全域停用需二次确认与停用依据，提交受 `If-Match` 保护 |
| `T18` | 管理工作台，MCP 能力漂移比对与重审 | 漂移事件队列（MCP 服务名、关联插件、发现时间、漂移类型：工具增删/Schema 变更/描述篡改、状态）、基线与远端快照字段级 Diff 对比面板、重审操作栏 | 展开字段 Diff、触发重新拉取远端校验、提交“确认新基线并恢复”或“维持阻断并吊销”；普通开发者无权直接放行漂移事件 |
| `T19` | 开发/管理工作台，插件委托凭据与运行观测 | `CredentialBrokerBinding` 表单（IdP 授权端点、Token 端点、Scope、委托模式 On-Behalf-Of、Secret 引用——密钥只写不回显）、观测指标卡（调用总量、P95 时延、错误率、Hook 拦截率、委托失败数、关联模型费用） | 保存凭据绑定、执行受控连通测试、查看熔断阈值与告警记录；任何页面、导出与日志禁止明文显示 Client Secret 或访问令牌 |

#### 8.42.2 BDD 用户故事与验收标准

作为企业插件开发者与安全管理员，我希望将 Skill、工具/MCP、上下文与本体依赖打包为可审核、可按组织安装的插件，并由运行时网关防护 MCP 漂移、隔离员工凭据与支持秒级全域停用，从而消除影子工具与权限失控风险。

- **BDD-FR42-A / AC04、AC09、AC13**：Given 开发者提交一份包含 `Skill`、MCP 工具、依赖 `Ontology` 修订及有效签名的 `PluginPackage`，When 情景一某工具未声明 `additionalProperties=false` 或 Tool Description 包含越权指令注入，Then 静态安全扫描置为 `ScanFailed` 阻止提交审核；情景二扫描全部通过且开发者尝试自行审核，Then 返回 403 拒绝自审；由独立安全管理员签核后状态转为 `Published` 并写入 SHA-256 摘要。
- **BDD-FR42-B / AC06、AC09、AC13**：Given 已发布插件仅对华南区组织安装为 `Active`（版本 `1.0.0`），When 场景一华东区未安装组织的应用请求执行该插件能力，Then 被准入与工具校验拒绝；场景二管理员对该插件执行全域紧急停用后，任何在途 Run 的后续新步骤或新 Run 均立即拒绝调用该插件（100% 阻断），已结束的历史记录与轨迹继续保持只读可查。
- **BDD-FR42-C / AC04、AC06、AC13**：Given 某已安装插件关联的远端 MCP 服务端在运行时悄悄新增未登记工具或修改现有工具参数 Schema/描述文本，When Agent 发起工具调用或网关执行定时同步，Then MCP 安全网关检测到快照摘要与已审核基线不匹配，立即阻断本次调用、生成 `McpDriftRecord` 并将安装置为 `DriftBlocked`，直至安全管理员审阅 Diff 并签核新基线后才恢复 `Active`。
- **BDD-FR42-D / AC04、AC05、AC13**：Given 插件配置了 OAuth 2.1 / OIDC `CredentialBrokerBinding`（On-Behalf-Of 模式），When 具备对应业务权限的员工 A 经 Agent 调用外部系统，Then 服务端仅在受控内存中使用员工 A 的委托令牌完成调用并在审计中归属员工 A，模型输入、工具返回、浏览器网络响应与 `TrajectorySnapshot` 均不包含明文密钥或令牌；当员工 A 权限被撤销或无权访问目标门店时，网关在换票或出站前直接返回 403。
- **BDD-FR42-UI01 / T15、T16、T17**：Given 管理员或开发者进入 `T15—T17`，When 查看分级插件市场、检查 `ScanFailed` 详细扫描命中项、配置组织灰度安装并触发带二次确认与原因填写的全域紧急停用时，Then 各页面权限边界、按钮禁用状态、停用后安装状态变更及刷新持久重读均符合规范。
- **BDD-FR42-UI02 / T18、T19**：Given 安全管理员打开 `T18` 与 `T19`，When 查看 `McpDriftRecord` 工具增删与参数 Schema 字段级 Diff 并执行重审决定，以及在 `T19` 更新 `CredentialBrokerBinding` 密钥并刷新页面时，Then Diff 高亮准确呈现变化字段，密钥字段始终掩码且不从后端明文回传，插件调用观测指标与熔断状态同步更新。

---

### 8.43 增量总体验收（`AC11—AC13`）与垂直样板验收（`V10`）

| AC / 验证 ID | Given：角色、入口与前置输入 | When：验收动作 | Then：通过条件与下游结果 | 关联 FR / BR / NFR |
|---|---|---|---|---|
| `AC11` | 平台治理、质量与开发团队，固定 `HarnessProfile`、6 挂载点 `HookPolicy` 与 `Golden Set` | 升级配置与规则，在运行中触发 Allow/Ask/Deny、OSS07 沙箱、轨迹回放、离线发布门禁与在线抽样脱敏回流 | 强制 Hook 100% 不可绕过且审计无缺口；回归未通过 100% 阻断发布；回流样本脱敏且经人工批复后才入新版本集；在途历史 Run 版本零漂移 | `FR40` / `BR31—BR34` / `NFR18` / `V09` |
| `AC12` | 数据架构师、安全管理员、业务审批人，导入 `OntologyPack`（含大药业 Starter Pack） | 建模强类型对象/关系/接口、配置 `SecurityMarking`、制造上游破坏性变更、Agent 查询并暂存 `ActionProposal` 写回 | 越权遍历与受限属性 100% 拦截；破坏性变更 100% 阻断未复验下游；`ActionProposal` 严格绑定源版本与原审批经 `CP03` 受控写回，失配与超时绝不重发 | `FR41` / `BR35—BR38` / `NFR20` / `V07` |
| `AC13` | 插件开发者、安全审核员、组织管理员，提交签名 `PluginPackage` 与 MCP 服务配置 | 执行静态扫描与独立审核、组织灰度安装、模拟远端 MCP 漂移投毒、OAuth 委托调用及全域紧急停用 | 扫描失败与自审 100% 拒绝；MCP 漂移 100% 拦截并留存 Diff；委托令牌零泄露；紧急停用即时阻断新步骤 | `FR42` / `BR39—BR42` / `NFR19` / `V08` |
| `V10`（Starter Pack 垂直样板） | 在本地可复建 `SIMULATED` 环境导入大药业“库存异常处置”Starter Pack（含 6—8 个强类型对象、关联插件包与 `HarnessProfile`），至少 30 个模拟异常任务 | 员工发起异常处置 → Agent 经 Ontology 查询受控批次并暂存 `ActionProposal` → 审批后经 Plugin/MCP 防漂移调用出站建单 → 全程受 Hook 监控并生成 `TrajectorySnapshot` 与在线评估回执 | 30 个任务（含正常、越权、源版本冲突、MCP 漂移、写回超时 `Unknown`、紧急停用竞态）全部按设计预期闭环通过；零未授权操作、零重复建单、零明文凭据外泄 | `FR40—FR42`、`FR03—FR06` / `BR31—BR42` / `NFR18—NFR21` |

## 9. AI / 算法模型与治理评估规格

| 评估维度 | 规格定义与数据源 | 验收阈值与当前状态 |
|---|---|---|
| **离线回归门禁数据集** | 由固定 `GoldenTaskSample` 与脱敏批复后的 `TrajectorySnapshot` 组成，按业务域与插件版本分别归档，禁止直接混用未审核生产对话 | 发布前必跑且阻断项通过率需达到 100%（`PROPOSED`；各业务域具体质量分阈值待 `ENV06` 确认，当前 `NOT_RUN`） |
| **在线抽样评估指标** | 1. 确定性校验项：输出 Schema 合法率、引用与源对象版本一致率、Hook 命中与越权阻断准确率、MCP 漂移检出率。<br>2. 模型评判项（仅作辅助证据，不替代确定性校验）：任务事实忠实度、工具选择合理性 | 确定性安全/Schema/漂移项误放行率要求为 0；模型辅助评判阈值由各 `OnlineEvalRule` 按版本配置（当前 `UNKNOWN` / `NOT_RUN`） |
| **Bad Case 脱敏与人工回流兜底** | 在线评分低于阈值、Hook 异常拦截、人工审批退回或出现 `Unknown` 核查的轨迹，经正则 + 结构化字段脱敏剔除 PII/密钥/Token 后生成 `SanitizedCandidate`，必须经质量负责人显式复核批准方可进入数据集新草稿 | 严禁自动化任务直接覆盖已发布评估集；未配置脱敏规则的数据源禁止启用在线回流（`PROPOSED`） |

## 10. 核心算法逻辑与 Agent 搭建思路

### 10.1 Agent 治理闭环处理步骤

1. **步骤 1（准入与 Harness 装载）**：`RunService` 接收任务后冻结当前应用的 `HarnessProfile`、插件安装修订与本体修订至运行清单；触发 `InputAdmission` 声明式 Hook 检查员工身份、预算余量与所有绑定插件的生效状态。
2. **步骤 2（受控本体图谱检索）**：Agent 调用只读本体工具 `query_ontology_graph` 或 `traverse_ontology_links`，服务端先校验当前员工的 `SecurityMarking` 与组织/门店范围，返回强类型对象字段、单位、版本引用与被过滤脱敏的缺口标记。
3. **步骤 3（上下文工程与模型生成）**：`ContextBuilder` 按 `HarnessProfile` 配额组装系统约束、强类型本体事实与插件 `SKILL.md`；调用 `CP01` 前触发 `BeforeModelSend` Hook 复核预算、区域与模型启停状态。
4. **步骤 4（动作暂存提案与原审批）**：当需要改变业务状态时，Agent 严禁直接修改源系统，而是调用 `stage_ontology_action` 生成 `ActionProposal`（含源对象版本与参数摘要），触发前置规则校验后进入持久 `ApprovalPending` 并释放 Worker。
5. **步骤 5（MCP 防漂移网关与委托执行）**：批准后新租约唤醒步骤，触发 `PreToolUse` Hook；请求经 `CP26 / CP03` 网关比对远端 MCP 能力快照摘要、执行 OAuth 2.1 员工委托换票并按业务唯一键出站执行。
6. **步骤 6（确定性验证与轨迹持久化）**：工具返回后触发 `PostToolUse` Hook 与 `Verification` 节点核验 Schema、源回执与后置条件；若发送结果未知则留存 `Unknown` 待只读 `query_action` 核查；Run 终态同步保存脱敏后的 `TrajectorySnapshot`。
7. **步骤 7（在线评估与样本回流）**：独立评估 Worker 按 `OnlineEvalRule` 抽样评估该轨迹，低分样本经脱敏流水线提交至 `GoldenSampleCandidate` 人工审核队列，批复后进入下一次离线回归门禁，形成自驱闭环。

### 10.2 Agent 技术执行流程图 (Mermaid)

```mermaid
flowchart TD
    S["Run 发起：固定 HarnessProfile / Plugin / Ontology 清单"] --> H1["Hook: InputAdmission（身份/配额/插件停用检查）"]
    H1 -->|Deny| X1["记录 HookDecisionRecord 并终止（无模型发送）"]
    H1 -->|Allow| O1["Ontology 只读工具：query_ontology_graph / traverse_ontology_links"]
    O1 --> M1["SecurityMarking 过滤与版本引用装配"]
    M1 --> H2["Hook: BeforeModelSend + CP01 容量与预算检查"]
    H2 -->|Allow| LLM["CP01 模型推理（max_model_retries=0）"]
    LLM -->|"需业务写回"| O2["调用 stage_ontology_action 生成 ActionProposal"]
    O2 --> W1["前置规则校验与 Ask 持久等待（原审批）"]
    W1 -->|"批准且源版本一致"| H3["Hook: PreToolUse（企业强制安全底线裁决）"]
    W1 -->|"拒绝或源版本变化"| X2["记录 Rejected/Failed，不发出站写回"]
    H3 -->|Allow| GW["Plugin & MCP 网关：快照漂移比对 + OAuth 委托换票"]
    GW -->|"发现漂移"| X3["写入 McpDriftRecord 并阻断（DriftBlocked）"]
    GW -->|"校验通过"| EXE["CP03 出站执行 / OSS07 沙箱执行"]
    EXE --> H4["Hook: PostToolUse + Verification 核验"]
    H4 -->|"结果未知"| REC["保留 Unknown，交只读 query_action 核查"]
    H4 -->|"通过"| TRAJ["保存 TrajectorySnapshot（脱敏凭据）"]
    TRAJ --> EVAL["异步 OnlineEvalRule 抽样 → 脱敏审核回流 Golden Set"]
```

### 10.3 Agent 设计六项交付内容

| 设计项 | 交付规范（遵循 S002 要求，待测阈值或外部模型版本号保持 `UNKNOWN`） |
|---|---|
| **Prompt（提示词）** | **受控本体与插件规划节点系统提示词正文**：「你运行在 Senly 受控 Harness（修订：`{{harness_profile_revision}}`）中。仅允许基于当前已授权的本体对象证据 `{{ontology_evidence_bundle}}` 与已登记工具列表 `{{approved_plugin_tools}}` 进行推理与行动提案。禁止直接编造业务主键、数值换算或跨过 `stage_ontology_action` 修改外部系统状态。若证据缺失、对象存在权限脱敏缺口或前置规则未满足，必须如实返回结构化错误码 `INSUFFICIENT_ONTOLOGY_EVIDENCE` 并列出缺少的对象与字段，禁止猜测填补。输出必须严格匹配 Schema `{{output_schema_ref}}`。」 |
| **Workflow（工作流程）** | 对照第 10.2 节流程图：准入节点固定清单 → 只读本体节点获取带安全标记的对象事实 → 模型规划节点经 `CP01` 输出结构化动作提案 → `ActionProposal` 暂存与原审批人工等待 → `PreToolUse` Hook + MCP 漂移网关 + OAuth 委托执行 → `PostToolUse` 验证与轨迹保存；任何环节被 Hook 拒绝、出现漂移、预算耗尽或连续无进展均立即中止下游步骤。 |
| **Knowledge Base & Ontology** | 知识检索继续由 `CP02` 提供文档原文定位；结构化业务实体、关系、口径与安全标记由 `CP25` 强类型本体实时查询提供；未命中或因 `SecurityMarking` 被过滤时，工具显式返回覆盖状态与缺失原因，禁止模型以历史缓存或猜测替代。 |
| **LLM（大语言模型）** | 规划与评估评判模型通过 `CP01` 统一绑定经验证的模型修订，要求支持严格 JSON Schema 结构化输出与工具调用；具体供应商及模型版本保持 `UNKNOWN`（`SIMULATED` 环境使用可复现模拟模型或获准本地测试模型），严格执行 `max_model_retries=0` 与容量预占上限。 |
| **Tools（工具）** | 在 [LLD-AGENT 第 3.1 节](LLD-AGENT.md#31-工具目录)既有 11 项工具基础上新增 3 项本体标准工具（输入均声明 `additionalProperties=false`，身份由后端注入）：<br>1. `query_ontology_graph(object_type_ref, filters, property_fields, as_of)` → 返回受 `SecurityMarking` 过滤后的对象集与版本引用（只读，`object.read`）；<br>2. `traverse_ontology_links(start_object_id, start_version, link_type_refs, max_depth)` → 返回授权范围内的关联对象与关系路径（只读，`object.read`）；<br>3. `stage_ontology_action(action_type_ref, target_object_id, expected_version, parameters, reason)` → 校验前置规则并生成 `ActionProposal`（只产生平台暂存提案，不直接修改源系统，`action.stage`）。<br>所有插件自定义 MCP/REST 工具均经 `CP26` 注册、漂移比对与 `CP03` 执行。 |
| **Evaluation（评测）** | 关联 `AC11—AC13` 与第 9 节指标：离线测试集覆盖正常完成、Hook 强制拒绝、MCP 漂移阻断、OAuth 撤权、本体越权遍历、源版本失配与写回 `Unknown` 恢复 7 类情景；在线抽样仅在异步通道执行并由人工审核脱敏样本回流，通过阈值按域批准前保留 `PROPOSED` / `UNKNOWN`。 |

## 11. 用户角色与权限矩阵

权限按“**主体—资源—动作—范围—条件**”控制，同名角色在不同组织/租户间不可直接复用权限：

| 角色主体 | Harness 资源（Profile / Hook / 轨迹 / Eval） | Ontology 资源（对象 / 关系 / 标记 / 血缘 / 提案） | Plugin 资源（包 / 扫描 / 安装 / 漂移 / 停用 / 凭据） | 数据隔离与附加条件 |
|---|---|---|---|---|
| **平台治理管理员** | 管理全局基线与企业强制 Hook（创建/启用/停用）；只读轨迹元数据 | 只读对象目录与血缘影响状态 | 全域紧急停用/吊销；处理 `McpDriftRecord`；查看全域安装状态 | 按环境隔离；停用与基线变更写不可变审计；不可读取未授权业务正文或 OAuth 明文秘密 |
| **安全与合规审核员** | 独立审核 `HarnessProfile` / `HookPolicy`；只读 `HookDecisionRecord` | 审核与管理 `SecurityMarking` 规则 | 独立审核上架 `PluginPackage`；审批 MCP 漂移重审恢复 | 严格职责分离（提交人不可自审）；只读脱敏后的配置与扫描结果 |
| **本体架构师** | 只读消费应用绑定的 `HarnessProfile` 状态 | 创建、修订、发布与停用强类型对象/关系/接口/动作及 `OntologyPack`；管理血缘复验 | 只读查看引用本体的插件依赖列表 | 仅限所负责业务域与授权组织；修改跨组织共享对象须经原所有者批准 |
| **插件开发者 / 应用开发者** | 维护所属应用的 `HarnessProfile` 草稿；执行轨迹回放与离线门禁验证 | 只读已发布的强类型本体与血缘依赖 | 组装打包 `PluginPackage`、提交安全扫描与上架申请；配置应用级安装申请 | 仅限所属工作空间与授权组织；不可跳过企业强制 Hook，不可自审上架 |
| **质量与评估负责人** | 配置 `OnlineEvalRule`、审核 `SanitizedCandidate` 并批复入库 `Golden Set` | 只读对象口径与评估样本关联版本 | 查看插件相关评估通过率与异常分布 | 仅可读取已脱敏候选样本，禁止借评估访问未授权源原文 |
| **业务审批人 / 员工** | 无配置权限；仅在自身 `Run` 查看执行结果与受控提示 | 按 `SecurityMarking` 查询获准对象；审阅与批准/退回 `ActionProposal` | 仅可调用所属组织与岗位已安装且处于 `Active` 的插件能力 | 严格按员工所属组织、门店、法人与当前岗位即时过滤；撤权立即失效 |
| **独立验证 / 运行服务身份** | 领取离线/在线评估与沙箱清理检查作业；提交结果回执 | 领取规则核验与血缘扫描作业 | 执行定时 MCP 能力快照核对与安装状态 Outbox 消费 | `NOSUPERUSER`、`NOBYPASSRLS` 受限数据库角色，仅凭显式租约与 `fence` 更新指定列 |

## 12. 数据埋点、非功能需求、风险与决策映射

### 12.1 治理关键埋点

| 事件标识 | 触发位置与口径 | 必含关联字段（严禁明文密钥/敏感正文） |
|---|---|---|
| `harness.hook.evaluated` | 每次 6 挂载点声明式 Hook 执行完毕 | `environment_id`、`organization_id`、`run_id`、`step_id`、`hook_point`、`policy_revision`、`decision`、`rule_id`、`latency_ms` |
| `harness.trajectory.recorded` | Run 进入终态并生成轨迹快照 | `run_id`、`harness_profile_revision`、`step_count`、`hook_denials`、`snapshot_checksum` |
| `harness.eval.loop_synced` | 离线门禁完成或在线低分样本批复入库 | `eval_mode`（`OFFLINE`/`ONLINE`）、`dataset_revision`、`candidate_id`、`verdict`、`reviewer_id` |
| `ontology.lineage.impact_blocked` | 上游变更触发下游消费者状态标记 | `source_revision`、`consumer_kind`、`consumer_id`、`breaking_change_type`、`block_state` |
| `ontology.action_proposal.transitioned` | `ActionProposal` 每次状态跃迁 | `proposal_id`、`action_type_ref`、`source_object_version`、`state`、`cp03_action_id` |
| `plugin.mcp.drift_detected` | 网关比对远端 MCP 快照发现差异 | `plugin_installation_id`、`mcp_service_id`、`baseline_digest`、`remote_digest`、`drift_kind`、`blocked` |
| `plugin.emergency_disabled` | 管理员执行全域停用或包吊销 | `plugin_id`、`plugin_revision`、`scope`、`reason_code`、`propagation_ms` |

### 12.2 增量非功能需求（`NFR18—NFR21`）

| NFR ID | 类别 | 要求与指标 | 测量方法与依据 | 来源与状态 |
|---|---|---|---|---|
| `NFR18` | 性能与控制可靠性 | 声明式 Hook 规则引擎单次判定开销建议 P95 ≤ 50ms（`PROPOSED`，不含人工 `Ask` 等待与外部网络 I/O）；核心 `HookDecisionRecord` 与 `TrajectorySnapshot` 100% 不采样持久化 | 在受控并发负载下采集挂载点前后单调时钟，核对拦截率与审计记录数 1:1 一致 | `SRC20`、`NFR10`，`PROPOSED / NOT_RUN` |
| `NFR19` | 安全阻断时效 | 插件全域紧急停用或 MCP 漂移判定事务提交后，对新 Step 准入与工具调用 100% 即时拒绝；多实例运行节点的本地只读缓存/Outbox 失效传播 P95 建议 ≤ 5s（`PROPOSED`） | 并发发起停用操作与工具调用，验证停用提交后 0 次越权出站并测量跨实例通知延迟 | `SRC21`、`G09`，`PROPOSED / NOT_RUN` |
| `NFR20` | 本体权限隔离 | `SecurityMarking` 下推覆盖 100% 强类型图谱查询、多跳遍历与上下文装配路径；验收范围内越权节点与受限属性泄露数为 0 | 使用多组织/门店受限账号组合执行合法访问与越权遍历矩阵测试 | `SRC21`、`NFR04`，`EXPLICIT / NOT_RUN` |
| `NFR21` | 开源自托管可复建性 | 开源单仓库支持通过标准命令从空 PostgreSQL 18（及从 `0142` 升级）一键完成迁移并导入 `SIMULATED` 示范 `StarterPack`，无外部私有云或商业密钥强依赖 | 在干净环境执行空库迁移、历史升级与一键模拟启动并校验端到端垂直样板链路 | `SRC20` `UPG-D05`，`EXPLICIT / NOT_RUN` |

### 12.3 风险与未决项（`RISK16—RISK20`）及已确认决策映射

| RISK ID | 未知事项或风险 | 处理方案、责任与完成条件 | 当前状态 |
|---|---|---|---|
| `RISK16` | 声明式 Hook 规则表达式复杂度过高可能引入解析漏洞或拖慢高频调用 | 限制规则语言为受控无副作用 AST/JSON 逻辑表达式（禁止任意脚本执行），发布前静态检验复杂度并在 `NFR18` 压测 | `OPEN / DESIGN` |
| `RISK17` | 强类型本体模型与 `0142` 既有纯文本记录兼容迁移存在历史脏数据 | 在迁移脚本提供显式兼容视图与渐进迁移工具，无法自动结构化的历史文本保留只读归档并标记待整理，不阻断既有功能 | `OPEN / DESIGN` |
| `RISK18` | 远端 MCP 服务端频繁发布非破坏性描述微调可能引发过多 `DriftBlocked` 误报告警 | 在 `T18` 提供精准字段级 Diff 与可选“仅描述变更告警/阻断级别策略”（安全强制模式默认阻断），经安全审核快速签核 | `OPEN / DESIGN` |
| `RISK19` | 在线抽样评估（`OnlineEvalRule`）可能显著增加模型 Token 费用与脱敏遗漏风险 | 为每条规则强制设定每日 Token 预算硬上限（超限自动暂停抽样），脱敏管道接入结构化字段掩码 + 人工二次确认 | `OPEN / DESIGN` |
| `RISK20` | 真实企业外部 OAuth 2.1 IdP、外部 MCP 供应商与 Linux `runsc` 宿主环境尚未具备 | 先在 `SIMULATED` 环境以受控本地模拟 IdP、模拟 MCP 服务与容器适配器完成全链路验收，真实环境沿用 `ENV01—ENV06` 保持 `NOT_RUN` | `OPEN / ENV_PENDING` |

**已确认决策映射（`UPG-D01—D05`）**：全面继承 [业务目标与价值测算](../planning/业务目标与价值测算.md) 中已于 2026-12-02 确认的 `UPG-D01`（主线 PRD V1.8.0 / `FR40—FR42`）、`UPG-D02`（三域单一权威边界）、`UPG-D03`（开源通用内核 + 大药业库存异常 Starter Pack 垂直样板先行）、`UPG-D04`（Senly v10 增量原型后 1:1 开发）、`UPG-D05`（`SIMULATED` 端到端闭环验收与 `ENV01—ENV06` 独立准入）。

## 13. 开源发布与分阶段实施计划

### 13.1 增量里程碑与交付批次

| 里程碑 | 范围与出口 | 核心交付物 | 进入下一阶段门禁 |
|---|---|---|---|
| **M-U0：设计定版与 TRB** | S002（本文件审阅）→ S003（14 页原型增量）→ S004（HLD V1.2.0）→ S005-1/2/3/4（四份 LLD 与共享 Schema）→ S006（TRB 评审）→ S007（正式工单登记） | 完整设计包、合并入 `PRD.md` V1.8.0、通过全部设计与规划校验脚本 | TRB 评审结论为 `CONDITIONALLY_APPROVED` 且 `validate_plan.py` / `validate_design_documents.py` PASS |
| **M-U1：内核底座与垂直样板闭环** | 强类型本体迁移与图谱/暂存写回、`PluginManifest` 与 MCP 防漂移/OAuth 委托网关、核心 `HarnessProfile` 与声明式 Hook 引擎；打通大药业库存异常 Starter Pack（`V10`） | `0143+` 迁移、核心后端与 Agent 模块、30 任务 `SIMULATED` 垂直样板全链路通过 | 垂直样板 `V10` 全部成功与异常路径（越权/漂移/源版本冲突/未知/停用）通过 |
| **M-U2：三域完整治理面与前端 1:1 还原** | 私有插件注册中心分级安装与灰度、全链路血缘自动阻断、OSS07 沙箱台账、14 个新页面与升级页面按 Senly v10 1:1 还原 | 全量三域服务、14 个前端页面及全状态浏览器联调通过 | `CHECK-STATIC`、`CHECK-DATA`、`CHECK-UI` 零回归通过 |
| **M-U3：双闭环评估、安全对抗与开源收口** | 轨迹回放对比、在线抽样评估与脱敏人工回流、S010 安全对抗专项（注入/漂移/越权/绕过）、S011/S012 一键复建文档与开发索引收口 | 全量回归、`AC11—AC13` 模拟验收报告、开源快速体验指南 | 全部既有 39 项 FR 与新增 `FR40—FR42` 回归 0 缺陷，文档与开发记录索引完备 |

### 13.2 灰度、监控与回滚策略

- **灰度发布**：`HarnessProfile` 与 `PluginInstallation` 均支持按组织、岗位或应用粒度开启 `Canary` 灰度；灰度期轨迹与在线评估结果支持与基线修订在 `J12` / `J13` 并排对比。
- **实时监控**：观测面重点追踪 Hook 拒绝率异常跃升、MCP `DriftBlocked` 触发数、OAuth 委托失败率、插件 P95 时延及在线评估每日预算水位。
- **快速回滚与熔断**：`HarnessProfile` 异常时一键切回上一 `Active` 修订；插件发生安全或可用性故障时通过 `T17` 触发秒级全域 `EmergencyDisabled`；本体发布前通过血缘阻断拦截不兼容升级，确保生产存量运行稳定。

### 13.3 下游交接说明

1. **当前阶段门禁（选项 A）**：本文件完成并经用户审阅确认后，按顺序启动 `S003-1/2`（在 `Senly_AIplatform_v10` 补充 `J09—J13`、`N17—N20`、`T15—T19` 高保真页面并更新 [prd-prototype-map.csv](prd-prototype-map.csv)）及 `S004`（[HLD.md](HLD.md) V1.2.0）。
2. **主文档合入策略**：待 `S003` 原型与 `S004—S005` 架构细节同步完成后，由 `S006 / S007` 统一将本增量规格合入 [PRD.md](PRD.md) 主文件并同步升级 `validate_prd_traceability.py`、`validate_design_documents.py` 与 `validate_plan.py` 中的基线计数，确保整个研发过程中任意时刻校验链路始终保持一致性。
