# Senly / HeySenly 前端与终端详细设计（LLD-FRONT）

版本1.1.0；2026-11-17；UPDATE / CREATED / PROPOSED。依据[PRD](PRD.md)、[HLD V1.1.0](HLD.md)、[数据](LLD-DATA.md)、[后端](LLD-BACK.md)、[Agent](LLD-AGENT.md)和[288页映射](prd-prototype-map.csv)。界面依据为原生HTML/JavaScript原型，正式工程使用React/TypeScript/Vite及Electron。当前实现与证据引用[开发记录索引](../docs/development/index.md)，本文维护完整页面与交互目标。组件选择引用HLD第3.3节。

## 1. 上游映射与路由

开发项目与独立评估目录共用 J01 至 J08。项目入口传递 `evalFrom=D01`、`project` 和已选 `application`，评估目录中的对象入口传递 `evalFrom=J01`。侧栏、页内导航和返回链接使用当前地址恢复来源。项目内各栏目保持同一项目，评估数据按该项目查询。旧链接沿用已有的项目参数与返回地址识别来源。

同一有效会话内，栏目切换复用已读取的对应对象和版本。项目配置、样本集和评分规则目录的有效期为 15 秒。业务写入使相关读取失效。权限策略、岗位、组织、环境或会话变化时清除原范围数据。标签导航在业务读取期间保持可用，读取失败时保留返回与重新读取入口。

[index.html](ui/new/Senly_AIplatform_v10/index.html)提供sidebar、topbar、content、dialog及toast；业务、开发、管理通过workbench-view选择。页面和对象导航读取现有hash及参数，详情必须保留对象/版本/环境上下文。生产React Router使用HashRouter保持现有链接形式，参数使用成熟URLSearchParams解析，路由配置以逐页映射为唯一页面分母。

| 路由族与现有页面 | Container / 对象上下文 | 后端资源 / 需求 |
|---|---|---|
| H/W；H01、W01—W14 | Workbench、Conversation、PersonalWorkspace；本人、session/run/schedule/artifact | session/runs/schedules/memories/artifacts/notifications；FR01/12/31/38 |
| A/D/F/S | ApplicationCenter、ProjectWorkspace、WorkflowEditor、SkillWorkspace；project/application/revision/environment | projects/applications/asset-revisions/releases/skills；FR11/31 |
| K；K17—K21及K01/K10/K13 | PersonalKnowledge、SubmissionDetail、EnterpriseKnowledge、ReviewQueue | knowledge/knowledge-submissions/retrievals；FR08/15 |
| E/I/N | Metrics、Inventory、DataWorkspace；指标、业务对象、源版本 | metrics/query/actions/data-products/objects/rules；FR02—06/10/16/18/23/28/29 |
| P/O/C/Q | Professional、Training、Customer、Recall；专业/订单/批次/事项 | knowledge/cases/actions/artifacts；FR17/19—25/30 |
| B；B01/B25/B28 | Opportunity、UseCase、Acceptance；机会/用例/固定验收范围 | opportunities/use-cases/readiness/acceptances/handovers/adoption；FR26/27/32/33 |
| T/M；T11—T14、M12 | ToolCatalog、ApiDocs、ModelAccess；工具/模型/权限范围 | tools/access-grants/models/model-access；FR07/09/14 |

T14 使用接口目录的资源编号和修订绑定访问授权。申请从当前组织和环境读取服务身份、任职角色和已发布额度政策，显示政策中的额度和范围。创建草稿后使用当前版本提交，并回读同一授权。审批、核查、启用、停用和收回分别使用当前会话权限及授权版本。批准、待核查和等待消费方应用分别显示，消费方实际完成应用后计入已授权。详情继续提供版本、原依据和当前获准读取的审计。
| J/R/V/U；R09、U08/U09 | Evaluation、RunDetail、Observability、Usage；项目/Run/员工/时间 | evaluations/runs/audit/usage/incidents；FR12/13 |
| G/L/X | Identity、SystemSettings、SharedStates；当前资源与策略版本 | session/access-grants及对应资源接口；FR14及共享异常 |
| Y/Z；Y01/Y22/Y23、Z01—Z08 | HeySenly、GuidanceSession、Fleet；员工/设备/OS会话/动作 | devices/context-grants/device-actions/client-releases；FR34—39 |

每个screen_id沿用映射CSV的primary_fr、supporting_frs、checked_role及BDD。相同页面的不同对象通过参数区分，角色选择只改变可访问视图，不赋予权限。无效对象/版本、无权限、缺少必要参数和空集合各有明确状态，不使用其他对象填充内容。FR16独立服务保持INACTIVE，界面遵守PRD当前适用范围。

## 2. 前端安全与状态责任

React负责渲染，TanStack Query管理服务端数据，Zustand管理当前身份快照、界面选择与流投影，React Hook Form配合Schema校验管理表单。后端数据属于服务端权威，禁止多个Store维护同一业务事实。页面命令只能调用LLD-BACK登记operation。

模型/用户Markdown使用成熟Markdown解析器，禁用原始HTML并以成熟sanitizer处理允许HTML；链接仅允许获准协议和目标，外部链接明确导航行为，下载经过当前授权。禁止eval、任意脚本和以模型结果创建IPC调用。控制台、错误遥测及分析事件只保存必要标识、错误代码和时点，不保存密码、Cookie、完整输入、屏幕或语音。

浏览器不持久保存业务正文、访问令牌、原始语音和屏幕内容；非敏感布局设置可按用户命名空间保存。退出、换班、组织或环境切换取消请求、关闭流并清除对应缓存。服务端错误通过typed ErrorEnvelope显示明确错误，不以预设数据或替代答案补充成功界面；程序错误在发生位置报告，由应用路由错误入口呈现，禁止空白界面或静默忽略。

浏览器根地址读取 `SessionView`。认证缺失时进入 L01，认证成功但未选定当前范围时进入 L02。L01 复用 Senly v10 登录卡片，企业账号链接调用 `GET /api/v1/auth/login`。身份提供方回调只返回配置的同源站点。L02 写入当前授权范围并回读 `SessionView` 后进入工作空间。X04 退出成功后清理当前身份及范围缓存，返回 L01。L05 在尚无会话范围时显示正式条款待发布说明，具有当前范围时按原权限读取该范围的条款。

### 2.1 表单与操作状态

M03 以 `model` 定位模型，以 `verification` 保留选中的验证记录及复核意见。选择记录时保留其他页面参数，并清空上一条记录的未提交意见。页面只在当前模型返回的验证列表中找到相同编号后读取复核，核对环境、组织、模型修订和原 Run。当前范围无法读取所选验证时提示原因并阻止复核提交。

表单状态为pristine、dirty、validating、submitting、saved、conflict、error。保存按钮提交期间禁止重复触发，同一用户动作复用Idempotency-Key；成功后使用服务端版本更新并回读。409展示当前版本与本地未提交编辑，用户明确选择如何合并；禁止自动覆盖。离开dirty页面提供保留本地本次编辑或放弃的明确操作，敏感草稿不得默认持久保存。

K15 与 K20 按 Senly v10 每页八条展示本人上报和审核记录，读取服务端 `total_count` 与 `next_cursor`。设置筛选或重置会从第一页读取，原游标失效时提供重新读取第一页入口。详情使用该行固定提交编号进入 K18 或 K21。

O03 展示服务返回的已完成章节，保存时提交本次章节选择及学习意图，保存后回读进度。当前学习状态为 Retraining 时提供重新学习入口并读取重置后的进度。O03 和 O04 使用本员工、本课程的 `latest_attempt_id` 进入 O05。

O04 提交前显示第一道未回答题目并保留已选答案。提交期间禁用提交按钮，对同一答卷复用提交键，课程或题库版本变化时重新初始化答卷。O05 使用服务返回的答卷标识回读成绩和原题逐项依据，保留课程与答卷参数供导航和刷新。

审批、业务提交、发布和撤权不做乐观成功更新。提交回执只表示相应阶段，必要的源结果和接收继续展示。通知送达、阅读和任务完成分别呈现。

工作台以当前会话的 `scope_id` 和 `scope_version` 打开通知流，切换后关闭旧连接并按新范围建立连接。通知送达确认沿用实际收到的原发送尝试标识。迟到的旧连接不能用于接收新范围通知。

D11 结构化运行产物使用路由 `run` 和 `result` 记录所选运行及原结果引用。刷新后读取同一运行的产物清单，确认引用属于当前运行并核对结果类型和版本后展示正文。切换运行清除原结果引用及预览，保留项目、返回位置和其余参数。旧预览读取随选中对象退出而终止。

D11 每条结构化产物的操作进入生成该产物的 R09。R09 读取同一 Run 的原始输入和固定结果，返回 D11 时保留该条产物及原页面参数。正式项目 UUID 用于复验原记录的项目范围。原型导航标识保存在 D11 返回地址。带入其他运行的产物引用时，显示范围错误并停止请求该结果正文。

开发与管理工作台的 R01 技术目录使用 `project`、`kind`、`status`、`q` 和 `cursor` 保存当前查询。筛选及项目汇总从服务端读取。打开调试记录使用 `devrun`，打开已发布运行使用 `run`，均携带原项目编号及内部返回地址。R09 使用同一 Run 的固定版本，返回时恢复原查询、分页与工作台视图。业务工作台的原任务继续进入 R02。

R09 的节点选择使用 `step` 保存原 Step UUID。已有 `node` 链接仅在当前 Run 存在唯一匹配时恢复选择。界面核对原结果所属 Run、Step 及固定引用后，经 `readRunStepOutput` 读取节点输入和输出。无原输入的历史结果显示记录缺失。独立结果授权被拒绝时移除节点正文并保留当前获准读取的运行摘要。会话或原 Run 授权失效仍由全局权限流程处理。

R05 和 R09 从原 Run 查询已保存的模型调用链路。R06 保留 `run`、`step` 和原 `span`，并限制来源返回地址为同一运行和同一步骤的 R05 或 R09。若步骤缺少已采集的 Span，使用原 Step 入口并标示缺少 Trace。R06 按 Senly v10 的节点详情、执行尝试和关联记录布局显示当前结果。工具原请求、人工任务、用量明细和审计证据指向原对象，分别复验权限。R07 审计保留原 Run、Step 和 Span 筛选，返回同一节点。

## 3. UI Token与布局继承

Token来源为[tokens.json](ui/new/Senly_AIplatform_v10/tokens.json)、[design-system.md](ui/new/Senly_AIplatform_v10/design-system.md)及当前入口实际加载的workspace-shell-v9.css、layout-v9.css。基础Token与场景覆盖共同构成当前规则；不从较早说明覆盖已加载的布局。生产代码使用CSS语义变量，禁止在组件中散布颜色常量。

| Semantic Token | 当前Light值 | Dark | 使用位置 |
|---|---|---|---|
| color.brand.primary | #075D45 | 未定义，不新增主题 | 品牌与导航 |
| color.action.primary / hover / pressed | #08704F / #065E42 / #044B35 | 未定义 | 主按钮和操作反馈 |
| color.surface.base / selected | #FFFFFF / #DCEEE5 | 未定义 | 内容表面与选中态 |
| color.text.primary / secondary | #18211E / #65716B | 未定义 | 正文和辅助信息 |
| color.feedback.error / warning | #B42318 / #805500 | 未定义 | 错误与待处理，同时显示文本 |
| space.1 / space.4 / space.5 | 4 / 16 / 24px | 同布局规范 | 控件、区域间距 |
| radius.sm / md / lg | 6 / 8 / 12px | 同布局规范 | 控件、面板、弹层 |
| motion.fast / normal / reduced | 100 / 180 / 0ms | 同交互规范 | 可关闭的过渡 |
| typography.body / caption | 14/22、12/18px | 同字体规范 | 正文、说明 |
| layout.section-gap / card-gap / dense-gap | 24 / 20 / 16px | 同布局规范 | layout-v9区域；≤760px为20/16/12 |
| workspace.hero.height / ip | 168px / 208×208px | 同布局规范 | workspace-shell-v9；小屏按已有媒体规则变化 |

断点基础600/960/1280px与场景760/1100px覆盖分别保留。HeySenly软件弹窗最大1560px，指导区326px并按窗口缩减，≤760px位于软件区域下方；采用最新场景样式规则。首页IP保留原图与比例，不重新生成素材。本文未使用视觉功能，像素、对比度和真实设备效果待验收。

## 4. 类型、状态与身份连续性

线格式以[shared.schema.json](lld/shared.schema.json)为唯一来源，TypeScript类型在生产构建由成熟Schema工具生成。下列声明是本文件消费接口；字段保持snake_case，不做隐式名称转换。

```typescript
export type RunState =
  | 'Created' | 'Running' | 'WaitingHuman' | 'WaitingDevice' | 'Unknown'
  | 'Succeeded' | 'Failed' | 'Rejected' | 'Expired' | 'Cancelled';
export type StreamState =
  | 'idle' | 'connecting' | 'streaming' | 'reconnecting'
  | 'completed' | 'interrupted' | 'error';
export interface ViewContext {
  principal_id: string;
  environment_id: string;
  organization_id: string;
  policy_version: string;
  screen_id: string;
  object_id: string | null;
  object_version: string | null;
  session_id: string | null;
  request_epoch: number;
}
export interface AgenticMessage {
  message_id: string;
  run_id: string;
  role: 'user' | 'assistant';
  text: string;
  stream_state: StreamState;
  verified: boolean;
  reference_ids: string[];
  last_part_index: number;
}
export interface StreamProjection {
  context: ViewContext;
  run_id: string;
  last_sequence: string;
  seen_event_ids: Set<string>;
  messages: Record<string, AgenticMessage>;
  dispatch_event: (event: unknown, request_epoch: number) => void;
  clear: () => void;
}
```

`ContextReference`直接由共享Schema生成，保留全部source/locator/版本/权限字段，不缩减为docId+confidence。RunState是服务端事实，StreamState只表示连接与展示；reconnecting不能把Running改为Failed，文本完成不能把Run改为Succeeded。

CreateRunRequest.input使用RunInput，按应用manifest的input_schema显示variables表单。文本、已完成上传的附件/图像/音频及应用业务变量分别校验，允许符合应用规则的无正文资源任务；全部为空时禁止提交。普通员工界面不生成source_event_id。媒体类型、大小、数量及正文上限读取服务端发布限制，缺少必要限制时禁用对应输入。业务authority为NOT_APPLICABLE时显示原因；适用业务的null字段显示“尚未取得”。metering_state直接采用服务端聚合结果，客户端不把已取得usage当作已完成费用核对。

| 状态来源 | 所有者 / 设置与清除 | 身份及恢复规则 |
|---|---|---|
| session/权限 | SessionContainer，GET session | 主体切换增加request_epoch并清除旧范围缓存 |
| URL对象与版本 | Router，CSV页面配置 | 跳转携带对象/环境/版本；缺少字段显示明确入口 |
| 服务端资源 | QueryClient | query key含主体、环境、组织、policy_version、资源、对象、版本与过滤 |
| 表单草稿 | FormContainer | 绑定对象版本；切换先处理未保存状态，旧响应不能更新新表单 |
| 流投影 | RunStreamContainer | 绑定run_id/session_id/request_epoch，过期或重复事件拒绝 |
| 桌面本地权限 | 原生主进程和执行服务 | renderer只显示确认回执，不能自行置授权成功 |

异步返回必须同时匹配发起时的principal、environment、organization、object、session和request_epoch；取消请求无法保证服务端已停止，因此仍需忽略旧上下文返回。类型校验失败明确报告，不按预期结构强制断言。

## 5. 组件拓扑与端侧进程

```mermaid
graph TD
    App["AppShell：现有导航与布局"] --> Session["SessionContainer"]
    App --> Router["RouteContainer：screen与对象"]
    Router --> Work["WorkbenchContainer"]
    Router --> Chat["ConversationContainer"]
    Router --> Project["ProjectContainer"]
    Router --> Knowledge["KnowledgeContainer"]
    Router --> Govern["GovernanceContainer"]
    Router --> Desktop["HeySenlyContainer"]
    Chat --> Stream["RunStreamContainer"]
    Stream --> Message["MessageList与MarkdownView"]
    Stream --> Reference["ReferencePanel"]
    Stream --> States["FourStatePanel"]
    Project --> Form["VersionedForm与WorkflowCanvas"]
    Knowledge --> Review["DocumentView与ReviewPanel"]
    Govern --> Table["ResourceTable与EvidencePanel"]
    Desktop --> Guide["GuidancePanel与LocalControl"]
```

| 组件 | 类型 / Props | Events与副作用归属 |
|---|---|---|
| ConversationContainer | Container；ViewContext、session_id | createRun、streamRun、cancelRun、引用读取 |
| MarkdownView | 展示；text、verified、reference_ids | on_reference_open；不调用网络，不展示内部推理 |
| FourStatePanel | 展示；RunView四类状态 | on_open_evidence；状态仅来自服务端 |
| VersionedForm | Container；resource_id/version/schema | submit、conflict、dirty_leave；写入与回读由请求层管理 |
| ReviewPanel | 展示；固定快照、权限、决策表单状态 | on_decide；Container执行decideWait或review |
| WorkflowCanvas | Container；revision、node_schema_refs | 编辑生成草稿，调试创建真实Run，发布独立操作 |
| ResourceTable | 展示；items、cursor、sort、loading | on_page/on_select/on_sort；保留稳定row key |
| ReferencePanel | Container；reference_id和ViewContext | 当前授权读取、来源定位、失效提示 |
| GuidancePanel | 展示；当前讲解、目标、语音状态 | confirm_step、stop_speech、stop_capture分别发事件 |
| LocalControl | 原生适配Container；device_session/action | 本地停止直接调用固定IPC，云端通知异步 |

### 5.1 Electron与浏览器桥接

renderer只渲染本地受信任应用资源，关闭nodeIntegration，启用contextIsolation与sandbox。preload暴露固定方法：getSessionStatus、requestCapture、stopCapture、requestDictation、stopSpeech、stopInput、subscribeDeviceEvents；不暴露通用IPC发送、文件路径读取或任意shell。

主进程处理全局快捷键、窗口、系统许可和更新；独立本地服务处理输入互斥、ExecutionLease、action_id去重及停止信号。浏览器扩展通过登记Native Messaging通道访问限定动作，网页内容不能调用原生能力。每个消息包含protocol_version、message_id、device_session_id、action_id及deadline；schema、来源与当前OS会话均验证。

本地停止先在执行服务废止租约并阻止新增输入，再向renderer和云端报告。关闭窗口不代表取消Run；停止采集、停止播报、停止输入和取消Run提供不同控件。锁屏、换班、目标账号或窗口变化立即失效相关授权。更新包签名和版本兼容检查在本地动作安全停止后进行。真实OS/VDI组合、原生实现语言与系统API版本由认证清单固定，未认证能力禁止启用。

### 5.2 编辑器与正式资产消费

采用HLD OSS02、OSS03、OSS04，沿用原型中的LogicFlow、Quill和CodeMirror，并按原型Token、DOM结构、布局和全部控件交互集成至React。组件版本及扩展包在工程引入时锁定，不能以组件默认主题替代原型。加载、只读、空白、失败、版本冲突、未保存及权限状态均使用当前页面定义。

LogicFlow只编辑工作流资产，节点库来自已发布节点及参数Schema。前端通过成熟组件读取与导出图数据，保持节点ID、类型、边条件、属性及固定依赖版本。保存经资产服务追加修订，发布由后端校验完整图和权限。浏览器内试运行只展示明确标识的调试行为，正式运行调用原Run接口，节点日志和等待内容读取服务端Step。非法图、未知节点和失效依赖显示对应服务错误。流程画布事件、键盘、缩放、属性和往返按全部F/D关联页面验证。

F02 使用 v10 附带的 LogicFlow 资源和节点配置面板。D02 和 D03 将项目与当前应用带入画布，F02 按应用修订读取图和摘要。保存经应用工作流接口在同一事务追加资产修订与应用草稿。保存请求使用原修订及幂等键，失败时保留当前编辑内容，成功后以服务端回执更新版本。

D03 的节点执行面板使用原型的节点列表与输入输出详情。选择通过路由中的 `devrun` 和 `node` 定位，切换 Run 时清除前一 Run 的节点选择。节点状态、耗时、输入和输出使用服务端调试回执。当前 Run 缺少节点选择时优先显示失败节点，其次显示首个节点。刷新按当前访问范围回读同一 Run，并恢复有效的节点选择。

F09 的运行边界区显示当前草稿引用、应用修订和运行约束，并携带 `project` 与 `application` 打开 F10。F10 仅查询该项目和应用的运行。应用调试记录使用 `devrun` 定位原 Run，读取认定的图修订、节点输入输出和各连接状态。一般运行使用 `run` 定位，展示原运行和节点引用，并从 R09 查看原证据。存在人工等待时携带原 Run、等待编号与来源记录打开 R03。决定保存后可返回原项目、应用及 Run 的 F10。正式运行记录显示服务端的决定回执与处理时点，链接到同一等待的只读详情。可继续的运行使用 R04 的授权与关联继续执行流程。调试续接保留原项目和应用，关联回执链接到 F10 的新 `devrun`。

D03 运行结果的操作区域可恢复仍在执行的原 Run。请求沿用当前 `run_id`，等待回执期间禁用恢复入口。回执返回后刷新原运行和节点历史，展示已完成结果、仍在执行的状态或发送结果未知的原调用编号。

D03 模型节点的原输出记录发送结果未知时，在节点详情提供「查询原调用」。先读取当前计量版本，仍为 `SendUnknown` 时携带该版本和幂等键查询供应商回执。详情展示已取得、确认未发送或尚未取得回执，以及确认费用或待核对状态。回执查询期间禁用按钮，切换 Run 或节点后按当前调用读取。原运行状态和节点输出继续显示本次执行记录。

F02 的 Agent 节点沿用现有的策略、模型、工具、最大迭代和指令控件。工具配置使用已登记的目录编号，D03 使用保存的应用修订。节点详情展示原模型轮次及工具观察编号。重新打开原 Run 和节点时读取已保存的结果，发送结果未知的模型轮次可继续使用原调用查询入口。

条件节点详情显示本次 IF 或 ELSE 决定。未激活节点使用同一节点列表的未选中状态，并保留空输入、空输出和未计时状态。

D03 启动含人工确认的工作流时读取固定草稿修订，以已保存的等待时长计算 Run 期限。运行结果进入待人工复核后，处理入口使用原 `run_id` 和 `wait_id` 打开 R03。工作台按有效访问范围更新原 Run，回读批准后的输出或退回状态。

F02 的编排类型控件与当前图一起保存，刷新以服务端应用修订恢复。代码节点配置使用 v10 附带的 CodeMirror JavaScript 编辑器，应用配置时保留原始代码、缩进及换行。切换节点或卸载时销毁编辑器，只读草稿展示原文。

Quill编辑当前正文修订，Delta和规范正文的保存、转换和审核规则引用DATA第3.1节。粘贴及显示使用成熟sanitizer，拒绝脚本和未授权外链/附件，正文变化形成dirty状态。CodeMirror负责Prompt、JSON、代码文本及语言服务，保持完整原文、换行、中文输入和撤销重做；JSON/代码诊断结果仅用于编辑反馈，后端仍校验Schema、语法、依赖和权限。任何编辑成功反馈必须来自实际保存版本及回读，409保留当前本地编辑并展示服务端版本。

编辑器实例按资源ID、revision和权限范围创建，切换主体、撤权或卸载时销毁实例、事件、观察器及敏感草稿。读写控件的身份与资源参数保持原页面映射。中文IME、键盘焦点、长正文/大图、异常服务、重复保存及无权限均属于FRONT-09。

### 5.3 UI-TARS受控单步适配

HLD OSS09条件用于CP20目标推断及成熟动作解析。当前画面经ContextGrant采集并提交获准资源引用，由CP01执行视觉模型调用；CP20取得原模型结果，Electron受信任适配进程使用固定动作解析组件转换为平台DeviceCommand提案。renderer只显示已验证的目标、解释、待确认动作及结果，供应商凭证保存在CP01。公共命令字段继续引用native.schema.json，新增图像或坐标语义必须先由C02维护统一规范。

坐标转换绑定采集时点、原图尺寸、缩放/裁剪、显示器及DPI、窗口与目标版本。点击或录入前CP21重新检查当前员工、OS会话、目标、参数摘要、原审批、ExecutionLease及停止信号。截图变化、目标移动、锁屏、换班、撤权或坐标无效时拒绝新增输入。动作类型只允许登记集合，文本输入逐字段确认，跨应用动作按原审批执行。每次动作保留action_id和原请求，未知结果只核查原动作。

UI-TARS完整GUIAgent默认流程涉及内部循环、重试及正文日志，工程适配需以实际选定版本验证单步调用、错误传播、零隐含重发和日志白名单。SDK模型适配只允许访问CP01受控入口；成熟动作解析可独立使用，Operator必须调用本地CP21固定接口。AbortSignal与SDK状态仅提供协作终止，独立停止由本地服务直接阻止新增输入并核查当前动作。模型权重、OS驱动及Operator许可分别登记，源码主许可证不能替代设备组合认证。

## 6. 流式交互与缓存

### 6.1 SSE接入与增量渲染

浏览器同源使用原生EventSource解析UTF-8和SSE事件；其标准解析能力处理跨字节及跨行事件，禁止手写解析器。Electron需要Bearer请求时采用成熟SSE客户端并固定版本。EventSource.close与fetch AbortController分别关闭订阅与读取，只有cancelRun命令能取消业务执行。

```mermaid
sequenceDiagram
    participant U as 员工
    participant C as ConversationContainer
    participant A as 后端API
    participant E as EventSource
    participant S as StreamStore
    participant R as MarkdownView
    U->>C: 非IME提交
    C->>A: createRun及Idempotency-Key
    A-->>C: RunView与snapshot_sequence
    C->>A: getRunSnapshot及当前范围
    A-->>C: 同一水位的Run和资源版本
    C->>A: readResult读取消息及关联结果
    A-->>C: 当前获准内容及next_part_index
    C->>E: 订阅当前Run及游标
    A-->>E: UTF-8 SSE事件
    E->>C: 已解析事件对象
    C->>C: Schema、身份、epoch、run_id、sequence检查
    C->>S: 去重后的事件
    S->>R: 按帧批量更新，最终事件立即刷新
    alt 对象或主体切换
        C->>E: close
        C->>S: 增加epoch并清理旧范围
    else 连接中断
        C->>S: interrupted及已接收内容
        C->>A: 当前授权下显式恢复快照与事件
    else 用户取消
        C->>A: cancelRun
        A-->>C: 当前真实终态或取消状态
    end
```

初次进入使用getRunSnapshot，按resources读取指定版本结果与消息累计正文，完成后从run.cursor继续订阅。水位重建期间显示恢复状态，全部必要资源读取成功才原子替换本地视图；资源不可用或无权限立即显示明确错误，不保留跨范围正文。Streaming/Interrupted消息保持未完成标记；Completed必须verified=true。快照的next_part_index建立每条消息下一增量下标。

事件重复通过event_id去重，sequence仅接受预期下一序号；出现空缺停止应用后续增量并使用getRunSnapshot重建，不直接跨越缺口。逐项验证event_type/resource_type、消息part_index、内嵌Run身份及水位关系；失败终止应用并报告协议错误。resource_changed结果读取完成后才应用该事件，后续事件有界排队，超限关闭连接并重建快照。已应用事件的cursor与sequence一起更新；seen_event_ids有界保存至当前有效流窗口，sequence防止旧事件重新应用。对象版本使用BigInt或字符串比较工具，不能用浮点排序。

连续delta先进入缓冲，使用requestAnimationFrame与最大50毫秒刷新间隔合并更新；最终完成、拒绝和停止事件立即刷新。Markdown解析采用成熟库，对未完成文本保留未完成状态，完成后校验引用；禁止执行原始HTML。长列表使用成熟虚拟列表组件，消息或引用区域变化保持用户当前阅读位置，只有用户位于底部时跟随新增内容。

搜索防抖250毫秒、表单校验防抖150毫秒为PROPOSED交互参数；送出、取消和本地停止不得防抖。IME在compositionstart到compositionend期间及event.isComposing为true时不处理Enter发送；Shift+Enter换行。无障碍live region只播报关键阶段和完成信息，不逐Token播报。

### 6.2 Query缓存与恢复矩阵

查询键包含所有影响数据的变量，采用TanStack Query的序列化query key机制；本项目额外加入主体、范围及policy_version。[TanStack Query官方说明](https://tanstack.com/query/latest/docs/framework/react/guides/query-keys)

默认mutation自动重试为0，普通query自动重试为0；用户执行恢复后读取当前事实。SSE断连恢复建议最多3次、1/3/10秒间隔，恢复期间重新检查session，次数耗尽显示连接中断和手动恢复入口。该机制仅重读记录，不能再次发送模型或业务动作。

EventSource的error处理立即close当前实例，由RunStreamContainer单独管理恢复计时，防止浏览器默认重连与应用重连重复运行。恢复前调用validateStreamCursor检查最后已应用事件的cursor；204后创建新EventSource并在查询参数传递原cursor，401/403停止恢复，410调用getRunSnapshot完整重建。检查与订阅分别授权，期间撤权仍终止连接。客户端不得把event_id或sequence拼装成cursor。组件卸载清理全部恢复计时器。

| 条件 | 显示、保留与主操作 | 失效及遥测 |
|---|---|---|
| 401/当前会话失效 | 保留非敏感任务引用，重新认证 | 清理内容缓存/流；记录认证错误码 |
| 403/撤权 | 明确无当前访问权限 | 立即移除对应正文/引用与下载缓存 |
| 409版本冲突 | 保留本次编辑，读取当前版本供明确处理 | 禁止自动覆盖；记录资源版本 |
| 410游标或资源过期 | 显示已过期，提供当前快照/合法上级入口 | 不拼接新旧流 |
| 422证据不足/Schema错误 | 显示具体缺失条件，允许修改输入或交责任岗位 | 已完成证据可按当前权限查看 |
| 429/预算不足 | 显示限额和待核对情况 | 不自动换模型、身份或通道 |
| 503/模型或源故障 | 显示失败及任务引用 | 保留已有结果的未完成标记，停止依赖动作 |
| 业务Unknown | 明确原动作结果待核查，提供核查记录 | 禁止再次提交同一动作 |
| 桌面离线/锁屏 | 当前本地状态与云端送达状态分别显示 | 禁止宣称已清理；新会话重新授权 |
| 空集合 | 当前范围无记录 | 不使用其他角色或对象数据填充 |

L17 从 R02 或 R04 进入，按原 Run 和选定 `wait_id` 读取 `getOriginalWrite`。按 `OriginalWriteView` 显示原请求、对象版本及四项状态，查询仅发送当前 Run 版本、处理依据及本次提交键。提交后回读当前核查摘要；来源仍未知时保留手动查询，确定回执经过独立 `result.read` 授权后显示。撤权时清除页面上的原请求引用和回执。并行等待通过已绑定当前 Run 的业务对象表选择。

发布、权限、知识、业务状态及费用更正事件分别invalidate对应资源键；修改完成后以新版本回读。页面切换清理订阅，组件卸载销毁图表、观察器、音频对象、Object URL和计时器。个人记忆删除需显示服务端传播状态，不能仅从列表移除。

### 6.3 性能、可访问性与构建

路由按工作台和业务模块动态加载，避免一次加载全部288页；共享Schema与SDK单一版本，构建中校验操作和路径映射。可访问控件使用真实button/link/label，弹层获得焦点并在关闭后恢复触发控件，保留键盘关闭及减少动态设置。状态同时提供文字和图标，金额用Decimal格式化，时间明确Asia/Shanghai及原始时点。

长任务渲染观测Long Task、内存、消息数量和平均刷新耗时，目标每次增量主线程工作不超过16毫秒为PROPOSED，真实设备测试后批准。大表格服务端分页、按列查询；不使用一次拉取全部数据解决分页。桌面唤起和本地停止分别按NFR14测量，不以浏览器动画耗时代替。

## 7. 验收与跨层传播

| 检查 | 页面/动作与预期结果 | 当前状态 |
|---|---|---|
| FRONT-01路由和角色 | 全部CSV页面、对象/版本/环境参数、直接链接及当前权限 | 结构覆盖可检查；真实权限NOT_RUN |
| FRONT-02引用与四类状态 | W/R/K/U同一Run显示真实引用、业务、计量及审计 | NOT_RUN，依赖后端 |
| FRONT-03流与身份 | UTF-8、重复、乱序、游标过期、断连及对象切换 | NOT_RUN，需实际流服务，不能用模拟回执验收 |
| FRONT-04表单与采用 | 合法保存、409、重复提交、重新读取及业务接收 | NOT_RUN，实际Schema和源接口 |
| FRONT-05IME与可访问 | 中文输入Enter、键盘、焦点、读屏及长内容 | NOT_RUN，真实浏览器与辅助技术 |
| FRONT-06桌面边界 | 认证、内容授权、指导、录入、动作、停止、换班、更新 | NOT_RUN，真实原生客户端及设备 |
| FRONT-07安全与资源 | Markdown/URL、日志脱敏、退出清理及组件卸载 | NOT_RUN，正式实现 |
| FRONT-08视觉与性能 | 当前UI规则、响应式、增量渲染及端侧目标 | NOT_RUN；本轮未使用视觉功能 |
| FRONT-09编辑组件 | OSS02/03/04的全部关联页面、编辑保存回读、往返、IME、冲突、撤权及销毁 | NOT_RUN，固定组件及正式服务消费后验收 |
| FRONT-10桌面组件 | OSS09单步推断、坐标、当前目标、动作许可、Unknown、独立停止及日志保护 | NOT_RUN，模型与OS/软件组合分别认证 |

数据字段与DTO沿用BACK第8节，ContextReference直接生成类型；业务对象身份贯穿选择、请求、返回、引用、跳转及采用。S007按288页及各共享组件消费者建立任务；S009使用实际DOM语义定位和服务端完成条件进行验证，不能以按钮存在或页面数量代替业务验收。设计静态检查见[验证记录](LLD验证记录.md)。
