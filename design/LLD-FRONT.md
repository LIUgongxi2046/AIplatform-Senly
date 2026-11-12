# Senly / HeySenly 前端与终端详细设计（LLD-FRONT）

版本1.0.0；2026-11-10；DESIGN / CREATED / PROPOSED。依据[PRD](PRD.md)、[HLD](HLD.md)、[数据](LLD-DATA.md)、[后端](LLD-BACK.md)、[Agent](LLD-AGENT.md)和[288页映射](prd-prototype-map.csv)。当前界面是原生HTML/JavaScript原型；React/TypeScript/Vite及Electron为HLD定义的生产设计。本文未修改原型或声明真实后端已经接入。

## 1. 上游映射与路由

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
| J/R/V/U；R09、U08/U09 | Evaluation、RunDetail、Observability、Usage；项目/Run/员工/时间 | evaluations/runs/audit/usage/incidents；FR12/13 |
| G/L/X | Identity、SystemSettings、SharedStates；当前资源与策略版本 | session/access-grants及对应资源接口；FR14及共享异常 |
| Y/Z；Y01/Y22/Y23、Z01—Z08 | HeySenly、GuidanceSession、Fleet；员工/设备/OS会话/动作 | devices/context-grants/device-actions/client-releases；FR34—39 |

每个screen_id沿用映射CSV的primary_fr、supporting_frs、checked_role及BDD。相同页面的不同对象通过参数区分，角色选择只改变可访问视图，不赋予权限。无效对象/版本、无权限、缺少必要参数和空集合各有明确状态，不使用其他对象填充内容。FR16独立服务保持INACTIVE，界面遵守PRD当前适用范围。

## 2. 前端安全与状态责任

React负责渲染，TanStack Query管理服务端数据，Zustand管理当前身份快照、界面选择与流投影，React Hook Form配合Schema校验管理表单。后端数据属于服务端权威，禁止多个Store维护同一业务事实。页面命令只能调用LLD-BACK登记operation。

模型/用户Markdown使用成熟Markdown解析器，禁用原始HTML并以成熟sanitizer处理允许HTML；链接仅允许获准协议和目标，外部链接明确导航行为，下载经过当前授权。禁止eval、任意脚本和以模型结果创建IPC调用。控制台、错误遥测及分析事件只保存必要标识、错误代码和时点，不保存密码、Cookie、完整输入、屏幕或语音。

浏览器不持久保存业务正文、访问令牌、原始语音和屏幕内容；非敏感布局设置可按用户命名空间保存。退出、换班、组织或环境切换取消请求、关闭流并清除对应缓存。服务端错误通过typed ErrorEnvelope显示明确错误，不以预设数据或替代答案补充成功界面；程序错误在发生位置报告，由应用路由错误入口呈现，禁止空白界面或静默忽略。

### 2.1 表单与操作状态

表单状态为pristine、dirty、validating、submitting、saved、conflict、error。保存按钮提交期间禁止重复触发，同一用户动作复用Idempotency-Key；成功后使用服务端版本更新并回读。409展示当前版本与本地未提交编辑，用户明确选择如何合并；禁止自动覆盖。离开dirty页面提供保留本地本次编辑或放弃的明确操作，敏感草稿不得默认持久保存。

审批、业务提交、发布和撤权不做乐观成功更新。提交回执只表示相应阶段，必要的源结果和接收继续展示。通知送达、阅读和任务完成分别呈现。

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

数据字段与DTO沿用BACK第8节，ContextReference直接生成类型；业务对象身份贯穿选择、请求、返回、引用、跳转及采用。S007按288页及各共享组件消费者建立任务；S009使用实际DOM语义定位和服务端完成条件进行验证，不能以按钮存在或页面数量代替业务验收。设计静态检查见[验证记录](LLD验证记录.md)。
