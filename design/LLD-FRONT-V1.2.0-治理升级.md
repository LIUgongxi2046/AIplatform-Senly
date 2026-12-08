# Senly / HeySenly 前端与终端详细设计（LLD-FRONT V1.2.0 治理升级增量）

| 文档属性 | 当前值 |
|---|---|
| 版本与日期 | LLD-FRONT V1.2.0（治理升级增量），2026-12-03 |
| 执行模式 | UPDATE / CREATED / PROPOSED；能力类型 `DESIGN` |
| 需求依据 | [PRD V1.8.0 治理升级增量](PRD-V1.8.0-治理升级.md)（SHA-256 `661caf9f1c468cc859074a75fc1c06df1c62dec5cc57871ab3fce29616425152`） |
| 架构与上游设计 | [HLD V1.2.0](HLD-V1.2.0-治理升级.md)（SHA-256 `63b36b82e02f40900bee3bd8e2472ae433da6ba77ccdbb6b06488e45f2236486`）、[LLD-BACK V1.2.0](LLD-BACK-V1.2.0-治理升级.md)、[LLD-AGENT V1.2.0](LLD-AGENT-V1.2.0-治理升级.md)、[V1.8.0 增量 Schema](lld/governance-upgrade-v1.8.0.schema.json)（SHA-256 `2d017c3015e80ad133cc60ca23c37024c351c31caeaf6a508bac8084c87f46af`） |
| 原型与映射依据 | [Senly v10 工作台](ui/new/Senly_AIplatform_v10/index.html)、[V1.8.0 原型规范](ui/new/Senly_AIplatform_v10/governance-upgrade-v11-spec.md)、[V1.8.0 增量样式](ui/new/Senly_AIplatform_v10/governance-upgrade-v11.css)、[V1.8.0 页面映射](prd-prototype-map-v1.8.0.csv)（SHA-256 `6ab688759000fb00eda8ef67c2451e22bff9079340474abb22f0a54a2983e828`） |
| 继承基线与状态 | [LLD-FRONT V1.1.0](LLD-FRONT.md)、[设计 Token](ui/new/Senly_AIplatform_v10/tokens.json)；React 1:1 正式开发与视觉比对均为 `NOT_RUN` |

## 1. 上游映射、14 页路由矩阵与工作台融合

V1.8.0 新增的 14 个治理页面直接融入既有多文件工作台（`HashRouter` 共 302 页分母，复用 `#sidebar`、`#topbar`、`nav7-secondary` 与全局搜索），React 工程化实施严格遵循 [AGENTS.md](../AGENTS.md) 1:1 原型还原强制规范：

| `screen_id` | PRD 页面名称 | 工作台栏目标签 | 所属父入口（按角色） | 主责 FR | 准入角色（其余返回 403） | 6 态与专属关键交互 |
|---|---|---|---|---|---|---|
| `J09` | Harness Profile 目录与灰度 | 运行配置与灰度 | `J01`（开发/管理） | `FR40` | `developer`, `governance` | `Active`/`Disabled` 不可原地改；`Canary` 调灰度/回滚；409 编辑 Diff |
| `J10` | Hook 策略中心与拦截审计 | 拦截规则与审计 | `J01`（开发/管理） | `FR40` | `governance`, `developer` | 6 挂载点切换；企业强制底线不可由开发停用；`runId` 深链 `J12?record=` |
| `J11` | 隔离沙箱配置与回收台账 | 隔离沙箱台账 | `J01`（开发/管理） | `FR40` | `governance`, `developer` | OSS07 镜像摘要与 `CleanupFailed` 强制回收核验 |
| `J12` | 轨迹快照与确定性回放 | 执行轨迹与回放 | `J01`（开发/管理） | `FR40` | `developer`, `governance` | `TrajectorySnapshot` 时间线、支持 `?record=`、固定观察 `REPLAY` Diff |
| `J13` | 双闭环评估与回流看板 | 评估与样本审核 | `J01`（开发/管理） | `FR40` | `developer`, `governance` | 动态门禁 KPI、`OnlineEvalRule`、脱敏样本修改期望行为批复草稿弹窗 |
| `N17` | 强类型接口与本体包管理 | 对象与本体包 | `N01`/`N07`（开发）、`G01`（管理） | `FR41` | `developer`, `governance` | 强类型属性单位主键表、`0142` 只读记录、`OntologyPack` 导出与 `422` 缺失映射阻断 |
| `N18` | 本体安全标记权限矩阵 | 数据访问权限 | `N07`（开发）、`G01`（管理） | `FR41` | `governance`, `developer` | `SecurityMarking` 规则矩阵 + 三级身份（5→4→3 字段）越权试算 |
| `N19` | 全链路血缘与变更阻断画布 | 数据依赖与变更影响 | `N07`（开发）、`G01`（管理） | `FR41` | `developer`, `governance` | LogicFlow 5 列血缘拓扑、上游变更标红 `REVALIDATION_REQUIRED` |
| `N20` | 动作暂存提案与写回回执 | 业务提案审批与回执 | `H01`/`W01`（业务）、`G01`（管理） | `FR41` | `employee`, `governance` | 源版本核验、必填依据退回弹窗、重新暂存、`Unknown` 只读 `query_action` 与 `W01` 联动 |
| `T15` | 企业私有插件市场 | 私有插件市场 | `T01`（开发）、`T14`（管理）、`A01`（业务） | `FR42` | `developer`, `governance`, `employee` | 分级市场 + 右侧 Manifest 抽屉；`employee` 隐藏「待审核」与管理安装按钮 |
| `T16` | 插件打包签名与安全扫描 | 打包签名与安全扫描 | `T01`（开发）、`T14`（管理） | `FR42` | `developer`, `governance` | `ScanFailed` 阻断修复重扫；开发者自审 403；管理员签核收敛为 `Published` |
| `T17` | 插件安装灰度与紧急熔断 | 安装范围与紧急停用 | `T01`（开发）、`T14`（管理） | `FR42` | `governance`, `developer` | 按组织安装、单组织调整灰度/回滚/停用、二次确认 + 必填原因全域紧急停用 |
| `T18` | MCP 能力漂移比对与重审 | MCP 能力变更审核 | `T01`（开发）、`T14`（管理） | `FR42` | `governance`, `developer` | 基线/远端快照字段 Diff；开发禁放行；吊销同步 `INST-02` 停用并锁终态 |
| `T19` | 插件委托凭据与运行观测 | 委托凭据与运行观测 | `T01`（开发）、`T14`（管理） | `FR42` | `developer`, `governance` | OAuth 2.1 密钥只写不回显（掩码展示）、换票连通测试、全域停用熔断联动 |

## 2. 前端安全本能、只写凭据与表单并发状态

沿用 [LLD-FRONT V1.1.0 §2](LLD-FRONT.md#2-前端安全与状态责任) 状态机（`pristine` / `dirty` / `validating` / `submitting` / `saved` / `conflict` / `error`），V1.8.0 强化以下强制安全与并发纪律：

1. **凭据只写不回显（`T19`）**：`client_secret` 输入框始终以空值受控输入，页面只渲染后端返回的 `secret_mask`（如 `sec_••••••••••••9a4c`）。严禁把 `client_secret` 写入 Zustand 持久状态、`localStorage`/`sessionStorage`、控制台日志或错误上报上下文。
2. **不可变修订与 `If-Match` 409 Diff 保留（`J09`）**：当 `status` 为 `Active` 或 `Disabled` 时前端只读锁定参数表单并引导克隆草稿；`Canary` 仅开放 `canary_pct` 调整与回滚。任何带 `If-Match` 的保存提交若收到后端 409，**严禁覆盖用户本地编辑区**，必须展示服务端当前值与本地未保存修改的对比表格供用户确认处理。
3. **高危决策必填依据与二次确认（`N20` / `T17`）与原型-生产边界**：`N20` 退回提案与 `T17` 全域紧急停用均强制弹出确认表单并由 Schema 校验非空原因后方允许提交；无权访问页面（如 `employee` 访问 `J09`）隐藏状态预览选择器并显示标准无权拒绝页。`N20` 正式审批提交 `decision: "Approved"` 后，前端仅展示后端返回的 `Approved` / `Dispatching` 受理态，严禁由前端直接把业务状态写为 `Verified`，真实写回由后端 `CP03` 异步推进并通过既有 `StreamEvent(event_type="action.updated", resource_type="action")` 推送结果（`S003` 原型中的直达 `Verified` 仅限静态模拟演示）。
4. **单页路由切换与权限变更清理**：离开页面或切换角色/组织作用域时通过 `AbortController` 取消在途治理 API 请求，清空 TanStack Query 中原组织维度的敏感对象、提案与扫描缓存，防止跨组织越权残影。

## 3. UI Token 与 V1.8.0 增量样式映射

全部增量视觉样式严禁散布未经登记的十六进制硬性常量，统一映射自 [tokens.json](ui/new/Senly_AIplatform_v10/tokens.json) 与 [governance-upgrade-v11.css](ui/new/Senly_AIplatform_v10/governance-upgrade-v11.css)：

| 语义变量 / 样式类 | 继承 Token / 当前数值 | 适用组件与页面 |
|---|---|---|
| `--brand` / `--green` / `--line` / `--ink` / `--muted` | `#075D45` / `#08704F` / `#E4E9E6` / `#18211E` / `#65716B` | 主导航、主按钮、面板边框与正文层级（14/22px，说明 12/18px） |
| `.pill.red` / `.gov-callout-error` | `#FEF3F2` 底、`#B42318` 字、`#FECDCA` 边 | Hook `Deny`、`ScanFailed`、`DriftBlocked`、`EmergencyDisabled`、血缘阻断红框与 403/503 提示 |
| `.gov-diff-add` / `.gov-diff-del` / `.gov-diff-mod` | 绿/红/琥珀三态增删改语义背景 | `J12` 轨迹回放对比与 `T18` MCP 快照字段级 Diff |
| `.gov-lock-badge` / `.gov-lineage-canvas` / `.gov-split` | `#EFF5FC` 信息底 / 5 列 16px 点阵画布 / `1.7fr : 1fr` 栏 | `J10` 企业强制底线锁标识、`N19` 5 列血缘画布、表单与详情并列区 |
| `.gov-manifest-drawer` / 响应式断点 | 抽屉宽 `min(480px, 100%)`；断点 `1440 / 960 / 760 / 600 / 420 / 375px` | `T15` 清单右侧抽屉；`<=960px` 收为单栏、`<=600px` 插件卡片单列与宽表局部横向滚动 |

## 4. TypeScript 实体类型与 Store 边界

生产前端类型通过工具链直接从 [V1.8.0 增量 Schema](lld/governance-upgrade-v1.8.0.schema.json) 生成，所有字段严格保持 `snake_case`。核心查询键由 TanStack Query 管理，界面选区与未保存草稿 Diff 由 Zustand（`useGovernanceUiStore`）按角色/组织作用域维护：

```typescript
export type HarnessProfileStatus =
  | 'Draft' | 'Validating' | 'ReviewPending' | 'Published' | 'Canary' | 'Active' | 'Disabled';
export type HookMountPoint =
  | 'InputAdmission' | 'BeforeModelSend' | 'PreToolUse' | 'BeforeLocalInput' | 'PostToolUse' | 'BeforeAdoption';
export type ActionProposalState =
  | 'Staged' | 'RuleValidated' | 'ApprovalPending' | 'Approved' | 'Dispatching'
  | 'Verified' | 'Unknown' | 'Rejected' | 'Failed' | 'Expired';
export type PluginInstallationState =
  | 'Installing' | 'Active' | 'DriftBlocked' | 'EmergencyDisabled' | 'Uninstalled';

export interface GovernanceRouteScope {
  environment_id: string;
  organization_id: string;
  role_view: 'employee' | 'developer' | 'governance';
  selected_record_id: string | null;
}

export interface CredentialBrokerBindingInput {
  expected_version: string;
  plugin_id: string;
  token_endpoint: string;
  delegated_scopes: string[];
  client_id: string;
  client_secret: string; // 仅提交写入，严禁写入 Store 或日志
}

export interface CredentialBrokerBindingView {
  binding_id: string;
  plugin_id: string;
  token_endpoint: string;
  delegated_scopes: string[];
  client_id: string;
  secret_mask: string;
  kms_key_ref: string;
  version: string;
  updated_at: string;
}
```

| TanStack Query Key | 权威后端接口 | 写入失效触发源 |
|---|---|---|
| `['harness', 'profiles', orgId]` | `GET /api/v1/harness/profiles` | 克隆、保存、发布、回滚 |
| `['harness', 'hooks', orgId, mountPoint]` | `GET /api/v1/harness/hooks` | 新增/启停规则 |
| `['ontology', 'objects', orgId]` / `['ontology', 'lineage', orgId]` | `GET /api/v1/ontology/types` / `/lineage` | 导入包、新增属性、破坏性变更/复验 |
| `['ontology', 'proposals', orgId, persona]` | `GET /api/v1/ontology/proposals` | 批准、必填依据退回、重暂存、`query_action` 或 SSE `action.updated` |
| `['plugins', 'market', orgId, category]` / `['plugins', 'installations', orgId]` | `GET /api/v1/plugins/market` / `/installations` | 修复重扫、安全签核、安装、调灰度、回滚、单组织停用、全域紧急停用、`T18` 吊销 |

## 5. 组件拓扑、Smart/Presentational 分离与编辑器挂载

```mermaid
graph TD
    Shell["SenlyWorkspaceShell (共享顶栏/侧栏/nav7-secondary)"] --> GovRouter["GovernanceRouteContainer (Smart: 鉴权与作用域隔离)"]
    GovRouter --> HarnessView["HarnessConsole (J09-J13 Smart 容器)"]
    GovRouter --> OntoView["OntologyGovernanceConsole (N17-N20 Smart 容器)"]
    GovRouter --> PluginView["PluginGatewayConsole (T15-T19 Smart 容器)"]
    HarnessView --> CodeEd["OSS04 CodeMirrorEditor (受控 Hook/JSON 编辑)"]
    HarnessView --> DiffView["DiffViewer (Presentational: 轨迹回放/409对比)"]
    OntoView --> LFCanvas["OSS02 LogicFlowLineageCanvas (N19 5列血缘只读画布)"]
    OntoView --> ProposalPanel["ActionProposalWorkbench (N20 / W01 联动面板)"]
    PluginView --> ManifestDrawer["PluginManifestDrawer (T15 右侧清单抽屉)"]
    PluginView --> SecretForm["CredentialBrokerForm (T19 只写密钥受控表单)"]
```

- **开源编辑器与拓扑挂载约定**：
  - **`N19` 承接 `OSS02`（LogicFlow）**：在正式 React 化时把 `gov-lineage-canvas` 升级为受控 LogicFlow 只读实例，维持 `0 数据源 → 1 数据产品 → 2 强类型本体 → 3 AI 插件包 → 4 上线应用` 5 列分布及 `REVALIDATION_REQUIRED` 红框高亮与点击详情联动。
  - **`J10` / `N17` / `T16` 承接 `OSS04`（CodeMirror）**：Hook 规则表达式、JSON `OntologyPack` 预览与 `PluginManifest` 摘要面板封装受控只读/编辑态组件，保持客户端语法提示与服务端校验分离（编辑态提示不代替服务端 422 校验）。

## 6. SSE 流式状态融合、缓存失效与 IME 防护

```mermaid
sequenceDiagram
    participant U as "用户 / IME 输入法"
    participant Form as "React Hook Form (J09/N20/T17)"
    participant SSE as "Shared SSE Stream (/runs/events)"
    participant Query as "TanStack Query Cache"

    U->>Form: "输入中文依据（compositionstart / compositionend）"
    Form->>Form: "IME 组合态内拦截 Enter 防误提交"
    SSE-->>Query: "推送 action.updated / audit.updated（含 event_id 与 aggregate_version）"
    Query->>Query: "按 event_id 去重并比对版本号，跳过乱序旧事件"
    Query->>Form: "刷新提案队列与审计流水；若本地表单为 dirty 则触发 409 版本提示而不覆写输入"
```

- **既有流事件无缝映射**：`shared.schema.json` 保持原有 13 类 `event_type` 与 6 类 `resource_type` 不变；`N20` 的 `ActionProposal` 变更通过 `event_type = "action.updated"`（`resource_type = "action"`）推送，而 `J10` 的 `HookDecisionRecord` 与 `T17` 停用投影通过 `event_type = "audit.updated"`（`resource_type = "audit"`）推送。
- **搜索框焦点与中文输入防护**：如 `T15` 市场搜索框、`N20` 退回依据、`T17` 停用原因与 `J13` 候选期望答案输入框，在 `compositionstart` 至 `compositionend` 期间禁止回车触发提交或破坏输入法光标位置；列表局部筛选不得重置未提交弹窗表单。

## 7. 前端与浏览器 E2E 验收清单

| 验收 ID | 目标页面与检查操作 | 预期可观察结果（在 `SIMULATED` 联调时执行） | 当前状态 |
|---|---|---|---|
| `FRONT-11` | `J09—J13`、`N17—N20`、`T15—T19` 全 14 页在 `1440×1000`、`420×720`、`375×720` 视口及 6 种状态切换 | 与 Senly v10 原型样式及 DOM 结构 1:1 对齐，零横向滚动溢出，共享外壳与导航不重构；视觉截图比对保持 `NOT_RUN` | `NOT_RUN`（原型基线脚本已验证通过，React 正式版待检） |
| `FRONT-12` | `J09` 选 `Active`/`Canary` 与 409 Diff、`J10 -> J12` 审计深链、`J13` 批复草稿弹窗 | `Active` 只读禁用保存；`Canary` 可调灰度刷新保持；点击审计 `RUN-1202-019` 准确选中 `TRAJ-20261202-02`；`J13` 预览态不误弹草稿框 | `NOT_RUN` |
| `FRONT-13` | `N17` 缺映射导入、`N18` 三角色试算、`N20` 退回必填依据与 `W01` 队列同步 | `N17` 弹窗报错 `422 SOURCE_MAPPING_MISSING`；`N18` 可见字段按 `SOUTH_SUPPLY`/`EAST_MANAGER`/`CLERK` 呈现 5→4→3；`N20` 空依据退回阻断提交，成功后同步回执与 `W01` 徽标 | `NOT_RUN` |
| `FRONT-14` | `T15` 业务角色裁剪、`T16` 自审 403 与签核收敛、`T18` 吊销联动 `T17`、`T19` 掩码提交 | `employee` 隐藏待审核与安装入口；`T16` 签核后收敛为 `Published` 禁用按钮；`T18` 吊销后 `T17` `INST-02` 变为 `EmergencyDisabled`；`T19` 刷新后无明文 Secret | `NOT_RUN` |
