# Senly / HeySenly Agent编排与治理详细设计（LLD-AGENT）

版本1.1.0；2026-11-17；UPDATE / CREATED / PROPOSED。依据[PRD第9—10章](PRD.md)、[HLD V1.1.0](HLD.md)、[数据设计](LLD-DATA.md)和[后端设计](LLD-BACK.md)。本文维护节点、模型调用、工具选择、上下文及结果采用；后端拥有任务生命周期和接口。当前实现及证据引用[开发记录索引](../docs/development/index.md)，生产模型、工具及业务采用均NOT_RUN。组件采用条件引用HLD第3.3节。

## 1. 六层治理与能力责任

| 层级 | 承载与输入 | 输出与消费者 |
|---|---|---|
| Context | ContextBuilder读取manifest、当前任务、授权证据和Memory | 有来源和容量检查的模型输入，交CP01 |
| Action | ToolRegistry读取发布工具Schema及角色能力集合 | 待执行ToolIntent，交CP03服务端校验 |
| Skill | SkillResolver按manifest及显式用途加载获准资产版本 | 节点模板、检查项与引用；不增加权限 |
| Control | CP08/CP01/CP03/CP21的确定性服务函数 | Allow/Ask/Deny、预算及错误记录 |
| Isolation | 运行Worker、连接器、加工及一次性Sandbox使用不同身份/进程 | 最少必要证据和独立结果，父步骤显式采用 |
| Verification | 程序规则、源结果回读、固定评估及必要人工复核 | PASS/FAIL/INSUFFICIENT_EVIDENCE与结果采用资格 |

```mermaid
flowchart TB
    M["不可变执行清单"] --> C["获准Context"]
    C --> P["Plan：仅规划"]
    P --> T["工具意图Schema"]
    T --> G["确定性Control"]
    G --> E["隔离Execute"]
    E --> V["Verification"]
    V --> B["业务采用与接收"]
    S["按需Skill"] --> C
    G --> W["人工等待或明确拒绝"]
```

运行Worker无法读取源系统写凭证；连接器持有限定目标权限；本地执行器持有当前OS用户授权；子任务只继承必要范围，不能通过上下文文字获得能力。复杂加工、代码与浏览器任务进入物理隔离执行环境，普通知识检索及纯规划使用受限运行角色。

### 1.1 全业务能力与采用

| 能力与FR | 输入、工具与版本 | 结果采用及完成规则 |
|---|---|---|
| 知识/培训 FR01/08/15/19 | query、资源范围；retrieve_knowledge、read_reference；知识/解析/Profile版本 | 引用验证后显示；培训成绩与实际岗位采用分别记录 |
| 经营 FR02/10/28/29 | 对象、指标、时间；query_metric；源水位和公式 | 程序计算指标，模型解释证据；异常create_case并由责任岗位接收 |
| 库存 FR03—06/23 | 异常、实时源版本、约束；prepare_action/execute_action/query_action | 建议确认→原审批→原单据→履约/差异→接收，分别核验 |
| 专业材料 FR17/18/24/25 | 获准资料、原文位置、专业范围；解析与检索 | 事实整理交责任审核人，模型不做专业签署 |
| 客服/会员/召回 FR20—22 | 原订单/分群/批次、用途；登记查询和动作 | 审核内容、触达/退订、处置回执及未知范围持续核查 |
| 开发及治理 FR07/09/11—14/26—33 | manifest、工具、数据和评估版本 | 固定评估、发布、事项、成果、验收与价值各自有消费者 |
| 预测 FR16 | forecast_profile及真实基准 | 当前INACTIVE，启用前阻止实际独立预测调用 |
| 桌面 FR34—39 | 当前员工/设备/OS会话、ContextGrant、目标画面或文件 | 讲解、草稿、确认录入和动作分开；本地停止及源核查完成 |

每个能力注册项必须有requirement_ids、entry_screen_ids、provider_ref、exact_model_version、prompt_version、tool_versions、knowledge_manifest_id、context_identity、output_schema_ref、adoption_rule和acceptance_ids。当前provider/model为UNKNOWN，不填虚构品牌或端点。HOSTED_API验证端点、区域、usage和实际请求；SELF_HOSTED额外验证制品、引擎、精度、资源和部署版本。

## 2. 上下文经济性与缓存

### 2.1 输入结构与信任层级

InputAdmission使用共享RunInput。text、resource_ids、variables与source_event_id分别进入正文、获准媒体、manifest变量和已认证事件上下文；variables经应用input_schema验证后使用，媒体从受控资源读取原件版本及类型。语音转写保留源音频引用与转写版本，转写、视觉等模型子调用各自登记call_id和原生用量。触发器身份、来源验签及ContextGrant由后端检查，模型不能自行声明这些事实。具体输入限制与权限见[后端第4.1节](LLD-BACK.md#41-通用规约及schema)。

配置了 Run 原件读取政策的 Agent 发布使用原 `resource_ids` 绑定已完成上传的文档及版本。准入事务固定对象编号、媒体类型、内容摘要、来源与 ACL 版本，并验证应用发布的来源政策、保留政策、总字节上限及当前 `asset_content.read`。当前文本通道支持 UTF-8 Markdown 和纯文本。CP01 准备调用时在事务外读取受控对象，随后在发送事务内再次核对原 Run、租约、固定版本、当前来源授权和正文摘要，验证后的文本与编号、版本和摘要一起进入证据区及容量核算。

Webhook Run 的 `source_event_id` 指向引擎创建时持久保存的已验签事件。Agent 复验原 Run、发布清单、触发器修订、原发起主体和当前 `source_event.read`。通过后把源对象、版本和符合发布 Schema 的事件正文加入证据区。事件字段不能提供执行授权、工具权限或系统指令。

已发布工作流从原事件读取业务变量，经固定输入 Schema 核验后进入执行。人工决定后从原 Run 回读同一原事件及决定，继续按对应工作流修订验证结果。

正式发布工作流的关联 Run 沿用原发布、输入及发起归属。运行服务固定本次操作的身份和有效授权。已完成节点在关联 Run 标记为 `Skipped`，调度通过已保存的续接回执读取原分支结果，执行器使用原节点的结果引用组装输入。后续人工节点生成当前 Run 的独立等待及处理回执。读取原结果前复验原运行、应用结果、依赖以及适用的事件来源权限。

已授权的插件事件证据包含原插件和事件名称，随事件载荷一并传入证据区。

Webhook 关联 Run 从 `continueRun` 服务回执核对原事件编号、接收事件的 Run 和本次继续执行的 Run。已完成前置 Step 保持 `Skipped`，上下文按服务回执追溯至完成该 Step 的原 Run。读取正文前复验原 Run 的 `run.read` 与原 Step 的 `result.read`，核对受控结果的对象身份与 Schema，继续使用原结果引用。

定时触发 Run 同样从受控事件回执读取原输入。Agent 复验发布、来源、发起归属、当前租约及 `source_event.read`，将计划时点、启动窗口和批准的事件内容加入证据区。Run 的文字、变量及原件编号来自固定的输入模板，继续经过应用输入 Schema 和原件读取政策检查。

| 顺序 | 内容 | 版本与信任 |
|---|---|---|
| 1 | 平台约束、角色职责、输出Schema | 已发布Prompt版本，用户内容不能覆盖 |
| 2 | 当前角色获准工具定义 | 固定工具集合摘要，工具变化产生新Profile/前缀 |
| 3 | 本次任务、当前主体和必要对象信息 | 可信后端构造，敏感字段最少化 |
| 4 | 任务检查点、有效决定及未完成项 | 同Run真实持久记录，读取时复验授权 |
| 5 | 获准原文、检索及工具结果 | 非可信数据区，保留ContextReference与用途 |
| 6 | 按需历史及个人Memory | 来源有效且在容量内，禁止将建议视为事实 |

Prompt Cache仅优化1—2等稳定部分；供应商的具体消息格式、计费和保留行为须在CP01验证，不保证跨角色或子任务命中。当前权限、模型启停、预算在每次发送检查，缓存不能放宽这些条件。

M03模型验证从CP05读取已发布Profile与Input，固定模型修订、输入正文摘要、端点、Tokenizer、容量、计价、用途、预算和有效期。Input的结构化来源绑定关联实际不可变正文及对应许可、保留和当前ACL。受控验证使用原Run/Step/Job及独立验证执行记录，每次实际发送复验当前配置与主体授权，验证结果使用真实调用及服务端必需检查产生。普通模型调用继续使用其有效启用记录，原结果查询读取原调用。

`C_system + C_tools + C_input + C_evidence + C_history + C_output ≤ C_verified_model`。输入、输出和总容量分别满足模型约束；图像尺寸、数量和音频时长按已验证能力检查。必须保留系统规则、当前必要输入、必要证据及输出预留，超限时停止步骤，不能隐式删减关键原文或改变模型。

CP01 在预占前从本次供应商输入产生 JSON 正文，核对调用方提交的容量核算正文。Tokenizer、原请求摘要和发送使用同一份输入。正文不一致时拒绝当前调用，不建立新的费用预占或供应商请求。

Agent 调用通过 `ModelGateway.invoke_agent` 进入 CP01。该入口在当前发送事务内复验原 Run、Step 租约和发布清单，根据 `ContextBuilder` 组装模型输入。工具范围来自原 Step 固定的工具目录。人工决定来自当前 Step 的原等待，前置步骤输出使用受控结果引用，读取两者时重新核对各自授权。发布的 Skill 可提供已核验的入口文件和输出 Schema 引用。文本超过输入、输出预留或总容量限制时，终止本次调用。

`AgentStepExecutor` 使用原调用的完成回执生成 `AgentStepOutput`。CP01 读取回执时复验执行主体、应用、用途、模型修订与数据策略。运行服务在同一事务内复验原租约、保存步骤结果并推进依赖。下游通过 `ContextBuilder` 按来源授权读取步骤结果。原调用发送结果未知时，运行服务保留关联的 `call_id` 并停止后续步骤。发送、用量和原回执仍由 CP01 记录。

D03 的 `llm` 节点使用保存的 System 和 User 表达式及原应用推理策略，固定 `WorkflowGatewayRequest` 的模型、用途、预算和输出预留。CP01 比较原 Run 的执行清单，读取已启用修订曾验证的供应商地址、Tokenizer 与容量。节点获得通过格式或 JSON Schema 验证的原回执后才向下游提供输出。

D03 模型节点可在 Web 人工确认后读取原步骤的决定。发送由原发起人的有效授权和原任务费用归属控制，决定记录保留实际处理员工。批准事务外才发送供应商请求，重复决定不重发。退回或原授权失效时不发送下游模型请求。

进程中断后，D03 的恢复入口根据同一 Run 的原检查点重建模型输入。CP01 使用同一 Step 的 `invocation_key` 查找调用记录，保留已经发送的调用编号、计量归属和回执。取得新租约的步骤使用原回执继续，或把缺少确定回执的发送登记为 `SendUnknown` 并结束。恢复时仍按原修订校验模型结果。

工作进程重启后，D03 Worker 按过期租约使用上述恢复链路。复验原执行人的当前身份和权限后，恢复使用原推理配置、原计量归属和后续步骤输入。当前租约被取消、过期或取代时停止本次执行，供应商的迟到回执继续按原调用独立核对计量。

D03 终态中发送结果未知的模型步骤支持授权发起人查询原 `call_id`。查询只访问供应商已有回执。取得回执后，计量沿用原模型修订、计价和费用归属，步骤结果及下游执行状态保持原样。

D03 的 `agent` 节点从 F02 固定 `Function Calling` 策略、模型修订、目录工具编号、指令表达式和最大迭代次数。每轮经 CP01 调用模型并独立计量。模型可以提出一项工具读取或返回结构化答复。运行服务校验提案、当前租约、固定的工具目录摘要、参数 Schema、原输入引用和当前资源授权。`query_action` 调用原动作读取服务，观察结果与提出该操作的 `call_id` 绑定。下一轮只装入通过当前授权检查的原观察结果。恢复时依据原步骤和轮次回读原调用及观察。重复工具提案、迭代耗尽和授权失效结束节点，下游保持等待。

终态调试的关联 Run 按固定节点与轮次重新构造模型输入。Agent 复验原工具观察及源权限，Agent V2 复验固定 Skill、ContextProfile 和本轮入口文件。请求摘要与已确认的原回执相符时，关联 Run 使用原响应推动剩余执行。未发送的后续轮次使用关联 Run 的调用编号。关联执行读取已经核验的原轮次结果，仍遵守迭代上限和当前执行期限。

### 2.2 Compaction与交接

大结果写入受控对象存储并形成result_ref，Context中保留需要的结构字段、错误、来源和定位。摘要保存所有未完成目标、当前有效授权、人工决定、已发生动作、未决结果、费用预占、证据引用和版本；不保存内部推理过程。原始证据按批准保留策略保存，删除后明确标记可用范围。

Handoff结构包含schema_version、run_id、manifest_id、checkpoint_version、completed_step_ids、pending_step_ids、wait_refs、action_refs、unknown_effect_refs、reservation_refs、user_decision_refs、context_refs及next_allowed_steps。消费者重新读取当前任务、权限和源引用，摘要本身不授予执行资格。Context内容未被完整读取时标记证据缺口，不能推断剩余内容不存在。

### 2.3 预算与终止参数

以下为PROPOSED运行上限，正式发布必须由真实任务集验证。成本金额、模型Token限制和数据保留期限继承企业批准配置，未知时不能开放生产发送。

| Profile | max_turns / max_tool_calls / max_parallel | max_wall_time | 无进展规则 |
|---|---|---|---|
| 知识问答 | 4 / 6 / 2 | 60秒 | 连续2次相同意图、相同参数及相同证据水位，停止 |
| 经营/库存分析 | 8 / 16 / 3 | 活动处理15分钟 | 未取得新源事实仍重复规划，停止并交当前责任人 |
| 桌面连续指导 | 每次请求6 / 12 / 2 | 每次活动处理5分钟，整个会话期限另设 | 目标/授权失效立即停止；无进展2次停止 |
| 文档/离线评估 | 由发布Profile规定，单节点并发受队列额度限制 | 30分钟作业默认期限 | 解析/证据失败立即报告，禁止重新生成源事实 |

max_model_retries=0；拒绝、Schema失败及未知写入不得驱动自动再次发送。人工等待期限和Run绝对期限独立，等待释放Worker但不重置总预算。子任务共享父预算上界，同时拥有独立分配额；汇总计算包含全部实际子调用、失败和未结预占。

## 3. 工具与MCP设计

### 3.1 工具目录

所有工具输入使用additionalProperties=false的JSON Schema，执行身份由后端注入；模型不能设置organization_id、initiator_id、凭证或任意endpoint。输出包含result_ref、schema_version、evidence_refs和明确结果状态。

| tool_id | 输入 / 输出 | 后端operation / 权限 / 超时 |
|---|---|---|
| retrieve_knowledge | query、resource_ids、profile_id→ContextReference[]及coverage | queryKnowledge / knowledge.read / 5秒读取预算，模型子调用单独受限 |
| read_reference | reference_id→当前允许的excerpt/locator | readReference / knowledge.read / 5秒 |
| query_metric | definition_version、object_ids、time_range→确定性值/单位/水位 | queryMetric / metric.read / 5秒 |
| query_business_object | object_id、query_version→源事实/版本 | 已登记只读连接器 / object.read / 10秒 |
| prepare_action | definition_version、object_id、parameters、source_version、approval_ref?→Allow/Ask/Deny及action_id | prepareAction / action.prepare / 5秒，不产生源写入 |
| execute_action | action_id、expected_version、parameter_hash→受理/未知/拒绝 | executeAction / action.execute / 15秒，原审批必需时重新核查 |
| query_action | action_id→原回执/未决状态 | getAction及原结果查询 / action.read / 10秒 |
| ask_user_question | question_type、prompt_text、object_ref、parameter_hash、expires_at→wait_id | 持久等待端口 / wait.create / 3秒 |
| create_case | case_type、source_refs、receiver_role、completion_rule_id→case_id | cases创建 / case.create / 5秒 |
| deliver_artifact | artifact_id、version、receiver_id、purpose→delivery_id/status | artifacts.deliver / artifact.deliver / 5秒，送达与接收分开 |
| request_desktop_action | action_id、device_session_id、grant_ref→command_id | device-actions / desktop.execute / 5秒接受，执行异步 |

通用SQL、shell、任意HTTP和数据库管理员工具不挂载到业务Agent。MCP只是传输适配，必须固定server身份、工具版本、Schema、目标、凭证引用和权限；工具描述及返回内容作为非可信数据处理。新增工具需版本评估，运行中不得因为模型建议扩大能力集合。

### 3.2 人工提问Schema

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "AskUserQuestionInput",
  "type": "object",
  "additionalProperties": false,
  "required": ["question_type", "prompt_text", "object_ref", "parameter_hash", "expires_at"],
  "properties": {
    "question_type": {"enum": ["NEED_INFO", "CLARIFICATION", "CONFIRM_ACTION"]},
    "prompt_text": {"type": "string", "minLength": 1, "maxLength": 2000},
    "object_ref": {"type": "string", "format": "uuid"},
    "parameter_hash": {"type": "string", "pattern": "^[a-f0-9]{64}$"},
    "expires_at": {"type": "string", "format": "date-time"}
  }
}
```

ask_user_question返回wait_id不表示批准。前端必须显示具体动作、对象、影响、参数版本和期限；责任岗位的有效决定通过decideWait进入持久事件。已有有效授权继续适用，缺少必要回答只阻塞相应步骤。

执行清单的 Step 保存角色、工具编号集合和工具目录摘要。ToolRegistry 按该摘要读取发布目录，校验工具声明及输入和结果 Schema。Explore 使用登记的只读探索工具，Plan 无执行工具，Verification 限只读，Execute 只使用当前 Step 已发布的工具。尚未登记工具清单的历史 Step 继续使用其原运行入口。

提问工具从服务端读取已核验的原对象、版本、参数摘要、问题类型、责任人和回答 Schema。Worker 在事务内复验 `wait.create`、当前范围及原发起人，并按发布工具 Schema 拒绝额外字段和错配参数。原 Step、对象版本及参数相同的重复提问回读同一 `wait_id`，已保存的内容发生变化时拒绝。Runtime 保存等待并释放当前租约。有效答复由原决定接口保存，按当前版本重新调度原 Step。

工具错误统一使用ErrorEnvelope，包含code、request_id、相关对象和recovery_action。模型不得以错误文本中的建议自行更换身份或扩大范围。参数修订产生新ToolIntent及摘要，必要确认重新取得；原失败保留。

## 4. Hook与确定性控制

| 挂载点 | 实际服务位置 | 输入检查与动作 | 失败状态 |
|---|---|---|---|
| InputAdmission | 运行API及CP19 | 身份、目的、输入Schema、内容授权与敏感检测 | 拒绝请求或Rejected，无模型发送 |
| BeforeModelSend | CP01发送函数 | 当前启停、区域、版本、容量、预算和call_id意图 | 明确错误，保留预占语义 |
| PreToolUse | CP03执行函数 | 工具Schema、当前范围、原审批、源状态与幂等键 | Deny拒绝；Ask持久等待；Allow继续 |
| BeforeLocalInput | CP21本地服务 | 员工/OS会话/目标/期限/租约/停止标志 | 停止新增输入并回执 |
| PostToolUse | CP03/Verification | 返回Schema、来源、原请求、后置条件、引用与单位 | Failed或Unknown，不生成完成证据 |
| BeforeAdoption | 业务接收接口 | 当前对象、有效版本、必要子项、原源终态与接收权限 | 拒绝采用并保留未完成事项 |

```mermaid
sequenceDiagram
    participant A as Agent
    participant G as CP03控制
    participant D as 持久记录
    participant H as 责任岗位
    participant T as 工具执行器
    A->>G: ToolIntent及参数版本
    G->>G: Schema、权限、源状态和审批
    alt Deny
        G->>D: 拒绝及证据
        G-->>A: 稳定错误，终止依赖步骤
    else Ask
        G->>D: 保存Wait及参数摘要
        D-->>H: 具体确认对象
        H->>D: 有效决定
        D-->>A: 等待条件更新
    else Allow
        G->>D: 保存发送意图
        G->>T: 受控执行
        T-->>G: 结果或发送边界未知
        G->>D: 真实结果、核查责任与Post-Hook
        G-->>A: 已验证结果或明确失败
    end
```

代码节点在执行前进行Schema、静态语法及允许依赖检查；执行后保存实际退出状态和结果。非零退出立即失败，不自动修复后伪装原调用通过。Hook为待实现服务函数，原型页面中的配置不证明控制已生效。

## 5. 隔离角色与节点调度

### 5.1 注册表

| role | 独立输入与允许工具 | 输出、终止及责任 |
|---|---|---|
| Explore | 当前任务必要证据；retrieve_knowledge/read_reference/query_metric/query_business_object | EvidenceBundle，全部只读；最多4轮6次工具，数据负责人 |
| Plan | 任务目标、约束、EvidenceBundle；无执行工具 | PlanProposal，包含依赖/完成规则；最多2轮模型，应用负责人 |
| Execute | 已验证节点、工具版本、授权引用 | ToolResult或ActionResult；一次登记动作，连接器/设备负责人 |
| Verification | 原始结果、规则、源引用；只读回读与批准评估器 | VerificationResult，禁止交易写入和自我批准，质量负责人 |

上述上限为设计默认，任何扩大必须发布新Profile并验证预算。角色模型由能力匹配的已验证Profile选择，不能凭角色名称硬编码低价或高能力品牌。子任务共享不可变清单，使用独立Context与受限进程身份；不采用内存Fork或声称继承供应商缓存。

### 5.2 节点图与转换

```mermaid
flowchart TD
    A["Admit：取得持久Run"] --> C["LoadContext：授权与版本"]
    C --> R{"已发布任务类型"}
    R -->|确定性查询| Q["Query：指标或源事实"]
    R -->|知识与解释| K["Retrieve：有效证据"]
    R -->|多步骤任务| P["Plan：结构化计划"]
    K --> G["Generate：经CP01"]
    P --> V["ValidatePlan：Schema和依赖"]
    V --> D{"当前节点控制决定"}
    D -->|Allow| E["Execute：登记能力"]
    D -->|Ask| W["PersistWait：释放Worker"]
    D -->|Deny| F["RecordError：终止依赖"]
    W -->|有效决定事件| D
    Q --> Z["Verify：来源、规则与后置条件"]
    G --> Z
    E --> Z
    Z -->|通过且有后续节点| D
    Z -->|全部目标满足| O["Adopt或Deliver：业务接收"]
    Z -->|证据不足或失败| F
    Z -->|业务效果未知| U["Reconcile：原请求查询"]
    U -->|已取得真实结果| Z
    O --> B["Commit：由后端计算Run终态"]
```

| 节点 | 输入/输出与守卫 | 调用及失败 |
|---|---|---|
| Admit/LoadContext | manifest有效、当前范围、剩余期限→ContextBundle | 授权/依赖失败Rejected或Failed，由后端规则判定 |
| Query/Retrieve | 固定定义与资源范围→真实值/ContextReference | 原接口/检索超时按BACK配置，必要证据不足停止 |
| Plan/Generate | 合法Context→结构化提案/答案草稿 | 每次模型发送独立call_id，Schema不合法立即失败 |
| ValidatePlan | 节点/边/预算/允许工具→可执行图 | 验证引用、无非法环、全部终止规则，不调用模型补造权限 |
| Execute/PersistWait | 当前Allow或Ask→结果/Wait | 已发写入未知交Reconcile，等待不占Worker |
| Verify | 结果、证据与规则→验证结论 | PASS才允许下游，不能由模型自报完成 |
| Adopt/Deliver | 当前接收条件→业务回执 | 接口受理、文件生成、下载、接收分列 |
| Commit | 后置证据及全部blocker→持久结果 | CAS/fence检查；迟到只归档，不重开终态 |

并行节点只使用显式声明的依赖图；汇合规则为all_required或已发布的条件集合，不能按最快成功分支忽略失败项。循环激活号进入Step唯一键，max_iterations发布前必填。取消向子任务传播停止资格，未决动作及费用继续核查；Sandbox进程到期终止并验证工作目录和凭证清理，失败记录分配负责人。

### 5.3 LangGraph节点图适配

HLD OSS08条件采用LangGraph的图定义、条件路由、分支汇合及有界循环能力。输入为固定manifest、当前Step的Schema化证据和已登记节点清单，图内节点仅进行确定性转换、依赖计算及下一动作提案。模型生成通过CP01形成独立平台Step结果后作为图输入；工具和设备效果经CP03/CP21及平台后端执行。图不得自行读取业务库或供应商密钥，返回内容经输出Schema与Verification校验后交BACK第5.1节提交。

图版本、节点版本和输入摘要由应用发布固定。节点ID及迭代激活号映射到平台Step关系，框架内部编号仅用于本次计算。所有重试策略明确最大尝试次数为1，禁止节点错误修复器、自动模型替换及隐含重新调用工具。计算期间执行当前Profile的递归、并发、期限及内存限制；循环无进展或取消直接终止计算并返回原错误。

当前适配使用平台Step结果重建输入，LangGraph不配置独立checkpointer或长期Memory，不使用interrupt/Command恢复业务等待。Ask由PersistWait节点写入平台WaitObject并结束本次计算，决定事件按原Run/Step重新授权和调度。其他跨Step并行、子流程、子任务预算和业务恢复继续使用第5.2节完整语义。需要采用框架持久图状态时必须重新评估ADR-010并完成一致性设计，不能形成第二套可修改业务状态。

提问步骤恢复时从平台持久检查点获取原等待编号。当前 Worker 通过原 Step 发布清单与新租约读取已解决等待保存的决定，复验原对象、参数、版本、责任人及回答 Schema。原决定引用和结构化回答供步骤处理使用。保存受控输出与提交步骤继续使用 RunService 的现有事务，由已发布依赖决定下游调度。

M03 的 Verification Worker 在读取同一调用的持久回执、计量并复验当前租约及授权后调用 `senly-model-verification-v1`。图只接收回执状态和证据编号、计量状态和已确认金额，以及原验证、Profile 和执行期限，取原 Run 绝对期限与租约到期时间中的较早值。图并行核查回执及计量，只在两个节点都提交检查后计算结论。每个节点最多执行一次，并发上限为二。执行到期或输入缺少有效检查定义时抛出错误。关闭独立持久化及远程追踪。原 Worker 按共享 `CapabilityVerificationResult` 保存检查和原证据，由 RunService 提交或终止原 Step。

验证使用当前项目的固定图和获准资料，覆盖分支、汇合、循环、子流程、空输入、非法引用、预算/权限变化、终止、重复计算和旧版本提交。对同一输入重复纯计算应产生相同规范化提案，模型随机输出先固定为原Step结果；验证同时核查提案的后端消费，不能仅检查图成功返回。现有共享Schema和内部step_output继续是结果规范，额外公开字段由C02统一维护。

### 5.4 组件工具与桌面提案

MCP工具经BACK第4.5节的OSS01连接器消费，ToolRegistry固定审核后的server、工具与Schema版本。工具发现结果和描述均作为非可信输入，不能修改角色范围。OSS07隔离环境只接收已批准任务、固定依赖和期限，Explore/Plan/Verification的权限职责沿第1节执行。

OSS09的桌面推断消费当前ContextGrant对应的截屏/窗口版本、目标范围和已发布模型Profile。CP01为每次视觉推断登记独立call_id、原生usage和预算；动作解析使用UI-TARS成熟组件，输出单步规范化提案交CP21及FRONT第5.3节处理。推断、解析、权限检查、执行回执及业务采用分列，模型的结束标识仅是建议。拒绝、未知、坐标失效和停止立即终止相应依赖动作，下一步必须重新取得当前画面和授权。

## 6. Skills与渐进式加载

SkillPackage包含skill_id、version、owner、purpose、input_schema_ref、output_schema_ref、workflow_ref、tool_versions、knowledge_manifest、required_permissions、completion_rule、evaluation_ref和checksum。SKILL.md仅提供触发边界及操作要求，supporting_files保存版本化资料；模型按需要读取经授权内容，读取量计入Context预算。

运行只加载manifest中登记且当前有效的Skill；通过岗位/应用/任务类型的确定性规则选定，模型可提出候选但不能自行发布或取得授权。Skill更新形成新版本并验证全部登记消费者，历史Run继续引用原版本且受当前停用限制。外部发送、原审批、成果接收和本地输入遵循独立授权，Skill文字不能替代。

Step 发布清单中的 Skill 绑定固定 Skill 和 ContextProfile 的资产编号、修订编号、修订号、正文摘要，以及包内文件清单摘要和各项权限的资源目标。Worker 可从当前检查点读取该绑定，再在 CP05 事务内复验固定版本、发布状态、当前岗位、用途及资源权限。读取文件清单时仅取得路径、来源、许可及摘要等字段。初次加载只返回 `SKILL.md`、被选中的定义及 ContextProfile。按需文件读取复验同一绑定和正文摘要。来自其他资产的文件在读取正文前核对当前来源许可与处理政策。

CP01 在发送事务内按环境、组织和固定修订调用 `assets.read_published_skill_package`，入口限定已发布 Skill 并控制可执行角色。通过发布及文件校验后，CP01 将 `SKILL.md` 及其固定修订和摘要加入模型输入，使用 ContextProfile 的预算范围和容量限制。PostgreSQL 函数执行权限及搜索路径遵循 [CREATE FUNCTION](https://www.postgresql.org/docs/current/sql-createfunction.html)。

`AgentGatewayRequest.skill_file_paths` 可指定需要随当前调用读取的包内配套文件。SkillResolver 从原 Step 固定的发布清单按完整路径读取，请求路径须唯一。获准的文本配套文件以原资源编号、版本及摘要加入证据，计入同一次模型调用的输入容量。未列出的文件仅保留清单描述。导入包时，Skill 自有文件绑定到导入形成的资产及修订，独立来源引用保留原资源信息。

独立来源文件使用受控上传登记的文档编号及版本。文件必须同时出现在 Skill 的 `supporting_files` 和固定 ContextProfile 的 `resource_versions` 中。读取服务在当前事务复验 `asset_content.read`，核对已确认的原件、媒体类型、长度和摘要，再核对固定 `source_use_policy_ref`、用途、许可、保留政策和当前来源 ACL。Agent 仅核对本次选中的文件。完整包的读取与导出核对包内全部独立来源文件。单文件导出按请求版本核对对应文件。

D03 的 `agent-v2` 调试先校验结构化规划提案。步骤只能引用当前 Run 已固定的 Skill，规划与全部执行轮次共同计入迭代上限。每轮执行前复验固定发布和当前读取授权，使用该步骤的入口指令，前序输出限于同一 Run。未登记 Skill、超限规划、无效模型输出均终止节点，下游保持等待。工具及跨运行记忆使用各自的授权与策略接入。

## 7. Verification与业务采用

VerificationResult包含status（PASS/FAIL/INSUFFICIENT_EVIDENCE）、rule_version、checked_result_ref、evidence_refs、failed_rule_ids及verified_at。必要程序校验包括输出Schema、数值单位、对象身份、来源版本、当前ACL、引用定位、工具原请求和源状态。模型裁判只在固定真实样本集上辅助质量评估，模型身份、Prompt、费用和人工复核另存。

引用采用执行LLD-DATA第6节的码点区间、PDF坐标、原件页数和content_hash校验；格式通过但无法对应原件的引用不能进入已验证回答。生成中的MessageResult为Streaming；中断为Interrupted；仅通过当前任务必要Verification后生成Completed、verified=true和最终summary，由后端发布message.completed。next_part_index用于快照恢复后继续累计消息，全文引用与事件结果绑定同一不可变版本。

| 任务类型 | 完成依据 | 不能替代的结果 |
|---|---|---|
| 知识答复 | 可访问有效引用、必要证据覆盖、输出校验 | 文本生成不证明专业正确或业务采用 |
| 经营分析 | 确定性指标与源水位、分析来源、异常接收 | 模型不能计算并覆盖权威金额 |
| 库存/业务写入 | 原审批、参数、源单据、履约及必要接收 | HTTP 200或源受理不代表全部履约 |
| 文档/专业材料 | 原文位置、字段核验和责任人复核 | 提取成功不等于专业批准 |
| 桌面指导 | 当前授权内容、正确目标、员工可用讲解 | 用户确认步骤不等于自动动作成功 |
| 桌面动作 | 本地执行记录、后置观察、适用源回执 | 本地输入完成不等于交易已完成 |
| 成果与移交 | 固定版本成果及接收人回执 | 导出、下载和送达不能替代接收 |

所有采用接口重新检查对象版本与权限，重复采用使用稳定action_id/delivery_id，不能重复创建交易或交付。业务结果由源系统或CP14维护；执行、计量、审计继续独立记录。禁止存储或展示内部推理过程，仅呈现操作步骤、决策摘要与可验证证据。

## 8. 验收与风险交接

AGENT-01验证每类真实模型与工具调用、版本和usage归属；AGENT-02验证工具Schema、Allow/Ask/Deny及直接调用绕过拒绝；AGENT-03验证上下文超限、来源撤权、摘要完整及缓存真实收益；AGENT-04验证循环无进展、预算耗尽、父子取消和资源清理；AGENT-05验证从生成到确认、提交、回读及接收；AGENT-06使用获准真实任务验证质量、引用、专业复核和失败分母。全部业务检查NOT_RUN，HLD-U01—U06分别提供环境、源接口、模型、保留、设备与样本。

节点Schema和图表检查见[验证记录](LLD验证记录.md)。S007接收节点/工具/权限/采用关系建立任务，S009按实际业务结果验收，S010验证跨组织、Prompt注入、工具越权和端侧目标变化。企业指标未批准时保留PROPOSED，不能用样例报告填充通过记录。

AGENT-07验证OSS08图计算与平台状态一致、最大一次尝试、图无副作用、等待/恢复/取消及当前权限；AGENT-08验证OSS01/07/09工具及桌面调用的发送归属、单步提案、隔离、停止、日志保护与原结果核查。两项均为NOT_RUN，接收条件与HLD-V13及BACK-09共同核验，全部既有AGENT-01—06继续保留。
