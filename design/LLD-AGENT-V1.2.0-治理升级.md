# Senly / HeySenly Agent 编排与运行时控制详细设计（LLD-AGENT V1.2.0 治理升级增量）

| 文档属性 | 当前值 |
|---|---|
| 版本与日期 | LLD-AGENT V1.2.0（治理升级增量），2026-12-03 |
| 执行模式 | UPDATE / CREATED / PROPOSED；能力类型 `DESIGN` |
| 需求依据 | [PRD V1.8.0 治理升级增量](PRD-V1.8.0-治理升级.md)（SHA-256 `661caf9f1c468cc859074a75fc1c06df1c62dec5cc57871ab3fce29616425152`） |
| 架构与接口 | [HLD V1.2.0](HLD-V1.2.0-治理升级.md)（SHA-256 `63b36b82e02f40900bee3bd8e2472ae433da6ba77ccdbb6b06488e45f2236486`）、[LLD-DATA V1.2.0](LLD-DATA-V1.2.0-治理升级.md)、[LLD-BACK V1.2.0](LLD-BACK-V1.2.0-治理升级.md)、[V1.8.0 增量 Schema](lld/governance-upgrade-v1.8.0.schema.json)（SHA-256 `2d017c3015e80ad133cc60ca23c37024c351c31caeaf6a508bac8084c87f46af`） |
| 继承基线 | [LLD-AGENT V1.1.0](LLD-AGENT.md)、[共享 Schema](lld/shared.schema.json)、[V1.8.0 页面映射](prd-prototype-map-v1.8.0.csv) |
| 模型与运行状态 | `max_model_retries=0`；模型提供商/真实外部端点与业务质量阈值均为 `UNKNOWN` / `NOT_RUN` |

## 1. 六层治理增量全景拓扑

在 [LLD-AGENT V1.1.0 §1](LLD-AGENT.md#1-六层治理与能力责任) 六层治理模型基础上，V1.8.0 将 `CP24`、`CP25`、`CP26` 全面嵌入运行执行环路，严禁依赖 System Prompt 软约束替代服务端确定性拦截：

```mermaid
flowchart TB
    Manifest["CP05 / CP24 不可变执行清单 + HarnessProfile 修订"] --> Ctx["1. Context：强类型本体证据（SecurityMarking 下推）+ 固定前缀"]
    Skill["3. Skill：PluginPackage 按需披露 SKILL.md"] --> Ctx
    Ctx --> Act["2. Action：3 项本体标准工具 + 过审 MCP 工具（additionalProperties=false）"]
    Act --> Ctrl["4. Control：6 挂载点 JSON-AST Hook（企业底线不可覆盖）"]
    Ctrl -->|"Allow 且过 MCP 防漂移 + OAuth 委托"| Iso["5. Isolation：Explore/Plan/Execute/OSS07 物理隔离"]
    Ctrl -->|"Ask / Deny"| StopOrWait["进入 ActionProposal 人工等待或即刻 Deny 终止"]
    Iso --> Ver["6. Verification：源回执核验 / REPLAY 对比 / 异步脱敏评估回流"]
```

| 治理层级 | V1.8.0 增量职责 | 唯一来源与消费边界 |
|---|---|---|
| **1. Context** | 固定 `HarnessProfile` 配额分配，融合 `CP02` 文档引用与 `CP25` 带 `SecurityMarking` 脱敏标记的对象事实 | `ContextBuilder` 装配，越权属性记入 `redacted_fields` 禁止模型补全 |
| **2. Action** | 新增 `query_ontology_graph`、`traverse_ontology_links`（`side_effect="READ"`）与 `stage_ontology_action`（`side_effect="PLATFORM_WRITE"`）3 项标准工具，插件 MCP 工具强制 `additionalProperties=false` | 对齐 `design/lld/tool-catalog.json`；扩展 `senly/agent/tool_registry.py` `_EXPLORE_TOOLS` 纳入两项只读本体工具 |
| **3. Skill** | 随签名 `PluginPackage` 发布固定版本 `SKILL.md` 及 `supporting_files/` | 按 `PluginInstallation` 绑定修订按需读取 `assets.revision`，禁止隐式拉取外部未固定 URL |
| **4. Control** | 6 挂载点受控 JSON-AST 声明式 Hook（企业底线 > 组织 > 应用模板），每次输出不可变 `HookDecisionRecord` | `Allow / Ask / Deny`，严禁静默修改工具参数或隐含自动重试 |
| **5. Isolation** | `Explore` 只读无写凭证、`Plan` 保持零业务工具（纯输出 `ActionProposalIntent` 到 `AgentStepOutput`）、`Execute` 在连接器/`OSS07` 或受控 `PLATFORM_WRITE` 步运行、`OSS08` 步内受限图 | 坚守 `ToolRegistry.resolve()` 红线：不给 `Plan` 绑定写工具；超 `max_turns`/`max_tool_calls`/`max_wall_sec`/`no_progress_limit` 即刻终止 |
| **6. Verification** | `REPLAY` 固定历史工具观察零写库对比；`OnlineEvalWorker` 异步抽样脱敏后交质量负责人批复写入数据集新草稿 | 离线回归未过阻断发布；`Unknown` 动作仅许只读 `query_action` 核查 |

## 2. 上下文经济学、Harness 配额与缓存布局

遵循 [HLD ADR-001](HLD.md#adr-001上下文经济性与缓存边界)，`ContextBuilder` 按 `HarnessProfile.context_token_budget` 划分不可变前缀与动态证据区，**禁止在运行中动态增删 Tool 定义破坏前缀缓存**：

```text
[1. 稳定不可变前缀区（绑定 profile_revision + plugin_digest + prompt_version）]
   - 系统约束与 Harness 行为红线（含 INSUFFICIENT_ONTOLOGY_EVIDENCE 指令）
   - 固定工具清单 JSON Schema（3 项标准本体工具 + 已安装 Active 插件工具）
   - 当前加载的插件 SKILL.md 摘要
[2. 会话状态与受控本体事实区]
   - 经 SecurityMarking 过滤后的强类型对象摘要、单位及版本引用（含 redacted_fields 缺口声明）
   - 若为 REPLAY 模式：注入锁定的历史 TrajectoryStepObservation
[3. 动态对话与截断历史区（严格受 context_token_budget 约束）]
   - 用户任务输入与受控摘要工具返回；冗余大报文写入对象存储后按 Function Result Clearing 仅保留引用
```

- **确定性终止边界（`BR31`）**：任一指标触发以下上限即在当前 Step 停止下游规划并保存原因，绝不自动更换模型或继续扩充轮次：
  1. `turns > max_turns` → 终止并标记 `MAX_TURNS_EXCEEDED`；
  2. `tool_calls > max_tool_calls` → 终止并标记 `MAX_TOOL_CALLS_EXCEEDED`；
  3. `elapsed_sec > max_wall_sec` → 终止并标记 `WALL_TIME_EXCEEDED`；
  4. 连续无进展观察次数 `>= no_progress_limit` → 终止并标记 `NO_PROGRESS_STOPPED`。

## 3. Action Surface：三项标准本体工具与插件 MCP 工具规范

在 [LLD-AGENT V1.1.0](LLD-AGENT.md) 与 `design/lld/tool-catalog.json` 既有 11 项工具基础上，新增以下 3 项受控本体工具（与 [V1.8.0 增量 Schema](lld/governance-upgrade-v1.8.0.schema.json) 1:1 对齐）。所有工具严格沿用既有 `side_effect` 枚举（`"READ"` / `"PLATFORM_WRITE"` / `"EXTERNAL_WRITE"`）、统一使用 `output_schema: "ToolResultEnvelope"`，且声明 `additionalProperties: false`；`stage_ontology_action` 面向强类型本体升级既有 `prepare_action`（原 `prepare_action` 保留向后兼容）；**员工身份、环境与组织范围由后端运行时从可信会话注入，严禁作为模型可填参数暴露**：

```json
{
  "tools": [
    {
      "tool_id": "query_ontology_graph",
      "operation_id": "queryOntologyGraph",
      "side_effect": "READ",
      "permission": "object.read",
      "timeout_ms": 10000,
      "output_schema": "ToolResultEnvelope",
      "parameters": {
        "type": "object",
        "additionalProperties": false,
        "required": ["object_type_ref", "filters", "property_fields", "as_of"],
        "properties": {
          "object_type_ref": { "type": "string", "minLength": 1, "maxLength": 128 },
          "filters": { "type": "object", "maxProperties": 20 },
          "property_fields": { "type": "array", "minItems": 1, "maxItems": 64, "uniqueItems": true, "items": { "type": "string" } },
          "as_of": { "type": ["string", "null"], "format": "date-time" }
        }
      },
      "opaque_error_guidance": "If OBJECT_TYPE_NOT_FOUND or MARKING_REDACTED occurs, inspect allowed fields in evidence_state and never infer redacted columns."
    },
    {
      "tool_id": "traverse_ontology_links",
      "operation_id": "traverseOntologyLinks",
      "side_effect": "READ",
      "permission": "object.read",
      "timeout_ms": 10000,
      "output_schema": "ToolResultEnvelope",
      "parameters": {
        "type": "object",
        "additionalProperties": false,
        "required": ["start_object_id", "start_version", "link_type_refs", "max_depth"],
        "properties": {
          "start_object_id": { "type": "string", "format": "uuid" },
          "start_version": { "type": "string", "pattern": "^[1-9][0-9]*$" },
          "link_type_refs": { "type": "array", "minItems": 1, "maxItems": 8, "uniqueItems": true, "items": { "type": "string" } },
          "max_depth": { "type": "integer", "minimum": 1, "maximum": 4 }
        }
      },
      "opaque_error_guidance": "When evidence_state is SCOPE_TRUNCATED (403 ONTOLOGY_SCOPE_DENIED), stop cross-org traversal and report truncated_reasons."
    },
    {
      "tool_id": "stage_ontology_action",
      "operation_id": "stageOntologyAction",
      "side_effect": "PLATFORM_WRITE",
      "permission": "action.stage",
      "timeout_ms": 5000,
      "output_schema": "ToolResultEnvelope",
      "parameters": {
        "type": "object",
        "additionalProperties": false,
        "required": ["action_type_ref", "target_object_id", "expected_version", "parameters", "reason"],
        "properties": {
          "action_type_ref": { "type": "string", "minLength": 1, "maxLength": 128 },
          "target_object_id": { "type": "string", "format": "uuid" },
          "expected_version": { "type": "string", "pattern": "^[1-9][0-9]*$" },
          "parameters": { "type": "object" },
          "reason": { "type": "string", "minLength": 1, "maxLength": 2000 }
        }
      },
      "opaque_error_guidance": "Staging creates an ActionProposal pending approval. On ONTOLOGY_VERSION_CONFLICT, call query_ontology_graph to refresh expected_version."
    }
  ]
}
```

## 4. Control Surface：6 挂载点声明式 JSON-AST Hook 防线

```mermaid
sequenceDiagram
    participant Step as "运行 Step / 终端入口"
    participant Hook as "HookEngine (CP24 AST 求值器)"
    participant Ledger as "PostgreSQL HookDecisionRecord"
    participant Gate as "CP01 / CP03 / CP26 / CP21"

    Step->>Hook: "传入 mount_point 与只读上下文载荷"
    Hook->>Hook: "按 企业强制 -> 组织 -> 应用 排序求值受控 AST"
    Hook->>Ledger: "同事务持久化 HookDecisionRecord（100% 不采样）"
    alt "命中 Deny（如插件紧急停用/未审批写入/锁屏）"
        Hook-->>Step: "立即阻断当前动作并透传 Opaque Error（禁止重试/改写参数）"
    else "命中 Ask（如超出门店安全上限）"
        Hook-->>Step: "创建持久 Wait 对象并释放 Worker，等待责任岗位确认"
    else "全部规则 Allow"
        Hook-->>Gate: "放行至模型发送、MCP 防漂移与 OAuth 换票执行或业务采用"
    end
```

| 挂载点 | 触发时机 | 典型企业强制底线规则（不可覆盖） | 裁决动作与阻断结果 |
|---|---|---|---|
| `InputAdmission` | Run 准入与 Step 初始化前 | 检查主体有效性、剩余配额、`PluginInstallation != EmergencyDisabled` 且血缘未标记 `REVALIDATION_REQUIRED` | `Deny`：直接阻断，零模型调用 |
| `BeforeModelSend` | `CP01` 出站请求发送前 | 校验数据出域策略、`budget.remaining >= estimated_tokens` 与当前模型启停状态 | `Deny`：拒绝模型调用并保留预占状态 |
| `PreToolUse` | 外部工具/MCP/`stage_ontology_action` 调用前 | 校验 `action_type` 是否具备批准 `ActionProposal`、工具非禁止 `shell/sql`、插件非 `DriftBlocked` | `Deny` / `Ask`（超门店阈值转人工确认） |
| `BeforeLocalInput` | HeySenly 本地执行器发送 OS 键鼠输入前 | 检查 OS 锁屏、换班状态、窗口目标匹配与有效 `ExecutionLease` | `Deny`：即时撤租并停止新增输入 |
| `PostToolUse` | 工具或连接器回执返回后 | 校验返回 Schema 合法性、业务单位与期望版本匹配、过滤敏感凭据回显 | `Deny`：标红结构不合格，禁止把未验结果给模型 |
| `BeforeAdoption` | 父步骤采用结果及生成业务案卷前 | 校验 `ActionProposal` 源版本仍与源系统一致、`Verification` 证据完整 | `Deny`：阻断采用并提示源版本刷新重算 |

## 5. Isolation Surface：专职角色与 `OSS07` / `OSS08` 受控隔离

| 专职智能体角色 | 工具权限白名单 | `OSS08`（LangGraph）与 `OSS07`（gVisor）约束 | 隔离终态与清理责任 |
|---|---|---|---|
| `Explore` | `query_ontology_graph`、`traverse_ontology_links`（`_EXPLORE_TOOLS`）、`CP02` 只读检索 | 可运行于受限 `OSS08` 只读路由节点；禁设独立 checkpointer，强制同步转存证据引用 | 输出带版本与 `redacted_fields` 的事实包；无任何写权限 |
| `Plan` | 零业务工具（仅经 `CP01` 输出结构化规划与 `ActionProposalIntent` 到 `AgentStepOutput`） | 坚守 `ToolRegistry.resolve()` 对 `Plan` 的零写工具限制，禁止调用 `stage_ontology_action` 或 `CP03` 工具 | 输出 `AgentStepOutput` 交协调器决定下一步是直接答复还是转交 `Execute(PLATFORM_WRITE)` 步 |
| `Execute` | `stage_ontology_action`（`PLATFORM_WRITE` 暂存）、`CP03` 批准动作、`CP26` MCP/OBO 网关、`CP21` 桌面动作、`OSS07` 一次性容器 | 暂存步只写入 `ActionProposal` 并创建 `runtime.wait` 释放席位；非可信代码任务提交至 `OSS07`（`EGRESS_DENY`）；非零退出立即失败 | 回写 `SandboxExecutionRecord`（`Cleaned`/`CleanupFailed`）及 `ActionProposal` 终态/核查任务 |
| `Verification` | 只读 `query_action`、确定性 Schema 校验器、`CP07` 评估器 | 独立权限运行，对 `Execute` 输出执行只读回读与红线核查，无批准交易权限 | 产出 `PASS` / `FAIL` / `INSUFFICIENT_EVIDENCE` 判定证据 |

## 6. Skill Surface：`PluginPackage` 渐进式披露

- **封装与签名加载**：V1.8.0 将分散的 `Skill` 目录并入签名 `PluginPackage`（`manifest.entrypoint = "SKILL.md"`），仅当当前应用绑定的 `PluginInstallation` 处于 `Active`（未被 `EmergencyDisabled` 或 `DriftBlocked`）时，允许 `SkillResolver` 读取对应不可变摘要版本的 `SKILL.md`。
- **渐进式按需披露**：`SKILL.md` 仅提供步骤边界、本体接口映射（例如 `ITraceableBatch`）与合规红线；详细参考 SOP 与历史 Bad Case 位于只读附件清单，仅在任务确实命中该分支时按需拉取进入动态上下文，防止无效文本挤压 `context_token_budget`。

## 7. Verification Surface：确定性 `REPLAY` 与双闭环评估引擎

1. **离线发布门禁（`J13`）**：应用或新修订 `HarnessProfile` 提交发布前，必须使用固定 `Golden Set` 与指定历史 `TrajectorySnapshot` 在 `REPLAY` 模式下执行回归验证；任何阻断规则或 Schema 项失败即置 `offline_gate_status = 'Failed'` 禁止发布（`BR31`）。
2. **确定性轨迹回放（`J12`）**：`ReplayService` 加载基线 `TrajectorySnapshot` 的输入前缀及每步 `observation_digest`，当 `fix_tool_observations = true` 时屏蔽真实外部写工具，仅替换目标 `HarnessProfile` / Prompt 进行 `CP01` 重算，输出步骤级 `TrajectoryReplayDiff`（强约束 `external_write_count = 0`）。
3. **异步在线抽样与人工回流闭环（`J13`）**：`OnlineEvalWorker` 在原 Run 终态后异步消费 `OnlineEvalRule`，严格校验当日 `used_tokens_today + est <= daily_token_budget`；低于评分阈值的轨迹先经 PII/密钥/Token 脱敏流水线，确认 `sanitized_confirmed = true` 后写入 `GoldenSampleCandidate`，待质量负责人编辑期望行为并人工批复后才生成指定 `EvaluationDataset` 的新草稿修订。

## 8. Agent 治理验收清单

| 验收 ID | 验收内容与测试情景 | 预期可观察断言 | 当前状态 |
|---|---|---|---|
| `AGENT-09` | 6 挂载点 `HookEngine` 对抗测试（应用模板配置 `Allow` 与企业强制 `Deny` 冲突） | 企业强制 `Deny` 100% 胜出并生成 `HookDecisionRecord`；未修改工具输入参数且 `CP01` 未发起冗余重试 | `NOT_RUN` |
| `AGENT-10` | 3 项标准本体工具执行与暂存写回（含 `SecurityMarking` 越权遍历及审批后源版本升级） | 越权多跳返回 `SCOPE_TRUNCATED` 与 `403 ONTOLOGY_SCOPE_DENIED`；源版本漂移阻断写回转 `Failed` 并提示刷新重暂存 | `NOT_RUN` |
| `AGENT-11` | `REPLAY` 模式回放对比与未过离线门禁发布拦截 | `REPLAY` 期间 `CP03` 外部写入次数恒为 0；离线门禁未过时发布接口返回 422 阻断 | `NOT_RUN` |
| `AGENT-12` | 在线抽样超出每日预算、含敏感正文样本脱敏与人工批复入新草稿 | 超限后停止抽样且原业务 Run 终态与时延零影响；未脱敏样本无法入池；批复仅创建新数据集草稿，原数据集不可变 | `NOT_RUN` |
