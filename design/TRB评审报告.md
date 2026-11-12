# Senly / HeySenly 文档与架构评审报告

日期2026-11-10；模式DESIGN_REVIEW / CONTINUOUS_DELIVERY；能力类型DESIGN。需求依据为PRD V1.7.0，架构依据为HLD V1.0.0，详细设计依据为四份LLD及共享Schema。输入版本与验证命令见[验证记录](LLD验证记录.md)，文件摘要由项目校验脚本输出。

## 1. 前端与后端接口审查

| 审查对象与依据 | 当前设计约束 | 证据与结果 |
|---|---|---|
| PRD第7.2节、F08/F09/F12、W02/W03及FR34—39输入 | RunInput接受文本、受控资源、manifest变量或已认证事件；至少一种有效输入；普通员工不得声明事件来源 | shared.schema.json的RunInput/CreateRunRequest；BACK第4.1节、AGENT第2.1节、FRONT第4节，设计一致；实际输入服务NOT_RUN |
| 10种Run状态与页面状态 | RunState保持PRD枚举；连接恢复、消息完成、业务接收、费用核对独立表示 | PRD第5.2节、共享RunState/RunView、FRONT第4/6节，结构检查PASS；28条守卫运行验证NOT_RUN |
| 事件类型与资源 | 9类资源事件固定映射到step/message/reference/action/usage/audit，step.updated读取不可变StepResult后更新步骤版本，message.updated保存中断消息及累计正文关联；run事件携带RunView，delta携带消息增量 | 共享StreamEvent.allOf、BACK第4.3节、FRONT第6.1节，映射结构PASS |
| 初始读取、序号缺口及410 | RunSnapshot在同一水位提供Run和不可变资源引用，消息带累计正文与next_part_index；按快照完整重建 | BACK第4.3节、共享RunSnapshot/MessageResult、FRONT第6.1节，设计闭合；真实并发恢复NOT_RUN |
| 恢复游标及身份变化 | 每个事件提供受控cursor；只保存已应用位置；validateStreamCursor检查后恢复；401/403停止；切换主体清理正文 | BACK第4.3节、FRONT第6.2节，设计明确；撤权期间实际推送NOT_RUN |
| 异常、重复与取消 | 409读取当前版本；422显示缺失条件；429/503停止对应调用；Unknown核查原动作；取消不重开终态 | BACK第2/5节、FRONT恢复矩阵，设计一致；生产行为NOT_RUN |

MessageResult.Completed要求verified=true和最终summary；Streaming/Interrupted保留未完成状态。引用和全文均按当前权限读取，resource_changed先读取指定结果版本，再应用事件并推进cursor。流式接收使用标准EventSource，恢复计时由RunStreamContainer唯一管理；自动重连不产生新的Run、模型请求或业务写入。

字段传播责任如下；正式ORM、OpenAPI及生成类型的运行一致性仍需实现验证。

| 字段 | 生产者与持久记录 | 接口与消费者 | 语义检查责任 |
|---|---|---|---|
| input.resource_ids / variables | 上传登记、应用manifest及任务输入 | RunInput→InputAdmission→ContextBuilder | 后端检查资源版本、变量Schema和用途；前端读取同一限制 |
| run_id / step_id | runtime.run / runtime.step | ModelCall、ActionIntent、RunView及页面 | 复合外键保证同一环境、组织及Run；后端当前权限检查 |
| execution_state | runtime.run.status | RunView→任务页面 | 服务端按PRD守卫转换；前端只显示服务事实 |
| metering_state | ModelCall.usage_state与reservation | RunView / usage.updated→费用页面 | Unknown优先；Known映射Pending；核对完成才Reconciled |
| business_state | 原系统回执或平台事项 | BusinessState→业务页面 | authority和空值规则；完成需权威状态、版本和证据 |
| sequence / cursor | 持久事件投影 | StreamEvent / RunSnapshot→RunStreamContainer | 同一水位、当前主体、严格顺序及已应用位置 |
| reference_id / locator | 文档版本及chunk | ContextReference→Agent→引用面板 | 原件、定位范围、摘要及当前授权逐项检查 |

## 2. 后端与Agent边界审查

| 审查对象与依据 | 当前设计约束 | 结果及责任 |
|---|---|---|
| 工具身份与调用 | Agent提交ToolIntent，后端注入主体、组织和环境；PreToolUse校验Schema、权限、参数版本和原审批 | BACK第2/4节、AGENT第3/4节；设计一致，S008/S010验证直接调用与越权拒绝 |
| 模型调用与费用 | CP01唯一出口；每次模型/转写/视觉调用独立call_id；预占按确定顺序锁定；未知usage保留预占 | HLD ADR-006/008、BACK第3节、AGENT第2节；SQL语法PASS，真实并发预算NOT_RUN |
| 发送边界与幂等 | 先持久发送意图，再执行网络调用；发送边界不明查询原请求；源交易business_key跨Run有效 | BACK第2/3/4.4节；DDL具有唯一键和复合外键，实际发送及原结果查询NOT_RUN |
| 长任务与租约 | 持久任务202返回，人工等待释放Worker；Job租约60秒、续租20秒为PROPOSED；fence拒绝过期执行者写入 | BACK第3/5节、AGENT第5节；生命周期设计一致，Worker恢复NOT_RUN |
| 时限与预算 | 步骤截止取Run剩余期限、Profile及依赖上限最小值；模型自动重试0；子任务共享父预算 | BACK第4.4节、AGENT第2.3节；设计一致，真实任务时延NOT_RUN |
| 结果验证与采用 | Verification检查来源、Schema、单位、对象版本及后置条件；接收接口再次检查当前权限 | AGENT第7节、BACK动作目录；文件生成、送达、接收分别记录，业务采用NOT_RUN |
| 本地停止 | CP21本地服务废止ExecutionLease并停止新增输入，独立报告云端送达；换班、锁屏和目标变化使授权失效 | HLD第5节、FRONT第5节；设计一致，真实设备及停止时延NOT_RUN |

Explore、Plan、Execute、Verification拥有独立权限范围和终止条件，角色名称不授予能力。未知业务效果、未知费用和审计缺口分别维护；任务终态不能关闭尚待核查的原动作或费用事项。FR16独立预测服务保持INACTIVE，FR23按需求保留预测补货流程。

## 3. Agent与数据来源审查

| 审查对象与依据 | 当前设计约束 | 证据与结果 |
|---|---|---|
| 文档版本与引用身份 | ContextReference保留环境、组织、文档/版本、chunk、来源、章节、locator、内容摘要和ACL版本 | DATA第4/6节、共享ContextReference、AGENT第7节、FRONT第4节；字段引用PASS |
| 文本与PDF定位 | 文本为规范化正文Unicode码点左闭右开区间；PDF坐标使用左上原点及明确顺序，页码和坐标依据原件校验 | DATA第6节；Schema范围检查与跨字段语义检查分别定义；真实复杂PDF定位NOT_RUN |
| 数据更新与授权 | 知识发布清单固定文档和索引版本；查询前后授权检查；引用读取再次授权；撤权不继续消费缓存正文 | DATA第3/5节、BACK第6节、AGENT第2节、FRONT第6节；设计一致，生产删除传播NOT_RUN |
| 检索与质量 | 全文、向量、关系及重排保留来源和版本；score允许null，不表示事实正确概率；必要分支失败报告失败 | DATA第5节、AGENT第7节；设计明确，企业召回与专业质量NOT_RUN |
| 真实样本与许可 | 两条本地HLD原文具有来源、版本、处理许可范围和SHA-256；独立企业Golden Set要求真实任务及审核 | sample_dataset.json、sample.schema.json；原文匹配和SQLite写入后回读PASS，企业Golden Set为BLOCKED |

引用采用必须同时满足类型检查、原件定位、内容摘要、版本及当前授权。Context压缩保留未完成目标、有效决定、未知动作、费用预占和来源引用；摘要不能增加执行权限。Prompt Cache仅处理已声明稳定部分，业务事实及授权变化仍按当前服务检查。

## 4. 评审决议与验证交接

**CONDITIONALLY_APPROVED，限定当前文档和架构设计。** 可依据当前设计建立实施任务；下表条件限制相应生产能力准入。该决议不表示业务实现、业务验收或生产发布通过。

### 4.1 需求覆盖及证据适用性

| 检查范围 | 适用性与结果 | 依据与限制 |
|---|---|---|
| PRD→HLD→四份LLD | APPLICABLE / PASS，限文档归属 | 39项FR、23项CP、17项NFR和AC01—AC10可定位；LLD领域目录承接完整范围 |
| 页面、角色、FR与BDD | APPLICABLE / PASS，限映射和当前文件 | 288个唯一页面、428条关系、128条业务BDD及基线源码摘要由脚本核查；不证明页面接入真实服务 |
| 字段传播及共享能力 | APPLICABLE / PASS，限当前定义 | 本报告第1—3节，共享Schema、四份LLD、SQL语法及引用检查 |
| SDK或生产实现替换 | NOT_APPLICABLE | 本次变更为设计文档、类型定义和文档校验工具，未迁移业务服务 |
| 真实接口、模型、原生客户端及业务结果 | APPLICABLE / INSUFFICIENT_EVIDENCE | 正式服务和企业环境未提供，保持NOT_RUN；当前原型不替代这些证据 |
| 视觉和真实浏览器验收 | NOT_RUN | 本次仅执行文本、结构、语法和真实本地样本检查 |

### 4.2 条件、责任与复核入口

| 条件 | 责任岗位及执行节点 | 所需证据与完成时点 | 对应检查 |
|---|---|---|---|
| C01 / HLD-U01：企业身份与环境 | 企业基础设施、安全；S008/S010/S011 | 相应环境接入前提供获准拓扑、IAM账号、证书、密钥和当前权限检查结果 | BACK身份、FRONT主体切换、DATA-04 |
| C02 / HLD-U02：源接口与原审批 | 业务系统负责人；S008/S009 | 对应动作启用前提供正式字段Schema、原审批、幂等键、真实发送及原请求查询记录 | BACK动作、AGENT-02/05 |
| C03 / HLD-U03：模型及预算 | 模型、预算负责人；S008/S009 | 模型发送启用前提供版本、区域、原生usage、单价与限额；验证预占、未知费用及后续核对 | BACK计量、AGENT-01/04 |
| C04 / HLD-U04：资料与保留 | 安全、业务、记录管理；S008/S010 | 生产资料处理前提供许可、保存期限、删除例外及全部消费者删除验证 | DATA-01/04/07、AGENT-03 |
| C05 / HLD-U05：终端认证 | 终端负责人；S008/S009/S011 | 原生能力启用前提供OS/VDI/软件组合、本地停止、锁屏换班、撤权和签名更新结果 | FRONT-06及HLD NFR14/15 |
| C06 / HLD-U06：质量与容量 | 业务、质量、运维；S009/S011 | 对应业务验收前提供真实固定样本、专业阈值、失败分母、容量及恢复测量 | DATA-05、AGENT-06、HLD-V01—V12 |

### 4.3 实施与复验要求

S007依据PRD WP01—WP12及各LLD验收编号建立任务，保留本报告中的跨层消费者。S008生成OpenAPI、Pydantic类型、前端类型和数据库迁移时引用同一Schema；变量定义、工具Schema及事件结果Schema纳入发布manifest。S009使用真实服务执行合法成功、权限拒绝、断连恢复、原动作核查、费用核对和业务接收；结构检查不能代替这些运行证据。

文档校验使用[validate_design_documents.py](validate_design_documents.py)及[validate_design_mermaid.mjs](validate_design_mermaid.mjs)，原始结果保存在被gitignore覆盖的`.research_work/lld-validation/`。具体实际数量及运行限制以[LLD验证记录](LLD验证记录.md)为准。后续修改PRD、HLD、共享Schema或页面映射时重新运行检查，并复核本报告中受影响的字段传播与责任条件。
