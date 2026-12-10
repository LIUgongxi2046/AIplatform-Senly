# 开发记录索引

工作台读取耗时、目录加载与组织名称验证见 [S008-C05](S008-C05.md#工作台读取与组织名称)。

[S010-V02 安全验证](../verification/S010-V02.md)关联 [C01 依赖](S008-C01.md)、[FR09 工具出站](S008-FR09.md)和 [FR14 管理权限](S008-FR14.md)，以及 2026-12-08 V1.8.0 治理与体验优化安全加固（`S010-UX01`—`S010-UX04`）所涉 [FR40](S008-FR40.md)、[FR41](S008-FR41.md) 与 [FR42](S008-FR42.md) 的当前修复与回归证据。

接口、数据、运维与交接入口见[文档目录](../README.md)。知识审核、Run 恢复、模型用量和身份控制的调用顺序见[集成指南](../api-integration.md)，其中的范围与版本通过本页对应主记录追溯。

模拟数据复建、生成的本机账号和模型凭据隔离见 [S008-C08](S008-C08.md#可复建的模拟体验数据)。

V1.8.0 库存异常 Starter Pack 的一键启动、三域回读、员工发布入口接收条件、2026-12-08 治理体验优化及 S010 安全复验回执见 [S009-V07](../verification/S009-V07.md)、[S010-V02](../verification/S010-V02.md) 及 [启动手册](../operations/quickstart-and-switchover.md)。FR12 L17 撤权行为关联 [FR12](S008-FR12.md)，三域交付分别关联 [C09](S008-C09.md)、[FR40](S008-FR40.md)、[FR41](S008-FR41.md) 和 [FR42](S008-FR42.md)。

任务状态唯一来源：[实施任务](../../planning/implementation-tasks.md)。开发约束：[AGENTS.md](../../AGENTS.md)。需求与验收：[验收映射](../../planning/验收映射.md)。当前上下文：[完成目标](../../planning/完成目标.md)、[LLD索引](../../design/LLD索引.md)、[TRB评审](../../design/TRB评审报告.md)、[V1.2.0联合TRB评审](../../design/TRB评审报告-V1.2.0-治理升级.md)。

开发接收责任和两个工作目录的使用范围见实施任务第3.1及7.1节。各记录的证据从其实际执行目录读取。全部 47 项 S008 主记录已于 2026-11-27 补齐，新增并归档 [FR16](S008-FR16.md)、[FR17](S008-FR17.md)、[FR25](S008-FR25.md)、[FR34](S008-FR34.md)、[FR35](S008-FR35.md)、[FR36](S008-FR36.md)、[FR37](S008-FR37.md) 与 [FR39](S008-FR39.md)，阶段四最终回归与空库验证证据位于 `.research_work/verification/phase4-step5-20261127/`，本地启动与生产切换说明见 [一键启动与企业生产切换清单](../operations/quickstart-and-switchover.md)。

[S008-C02类型记录](S008-C02.md)维护IdentityDirectoryExportResult、IdentityDirectoryExportItem、身份目录JSON导出及原请求查询、完整可读集合总数、通知来源版本和关联Run、运行与个人模块的共享生成类型、应用 Schema 资产和工作流包接口证据。

[S008-FR09工具记录](S008-FR09.md)维护Tool/API持久UUID与原字符串编号的当前版本关联、正式详情读取、T14所需访问授权服务及原工具执行范围，关联C02规范、C03迁移、C04身份和C08组合。

T14 的独立登录、工作范围选择、授权状态及同一授权的 `TOOL-METRICS` 源结果使用 `tests/web/t14-authorized.check.mjs`。[FR09 工具与授权记录](S008-FR09.md)登记当前联调范围及证据。

工具并发回读和版本冲突见 [FR09 工具与授权记录](S008-FR09.md)。项目 PDF 页码、提取字段保护和 K03 同名字段复核见 [FR15 解析记录](S008-FR15.md)。

[S008-FR31资产记录](S008-FR31.md)维护CP05模型验证Profile/Input的正式发布、固定输入修订与摘要、许可来源及当前权限消费，以及内容来源和对象进程恢复；M03 Worker和实际调用由[S008-FR07模型记录](S008-FR07.md)与C08接收。

[S008-FR08 知识记录](S008-FR08.md)维护 K15 本人上报与 K20 审核列表的分页、筛选、原提交版本及既有知识域证据。

[S008-FR19 门店培训记录](S008-FR19.md)维护课程访问、进度、答卷与复训的验证证据。

第四阶段第一组的正式接口、模拟业务记录与 CP01 调用依据见 [FR18](S008-FR18.md)、[FR19](S008-FR19.md)、[FR20](S008-FR20.md)、[FR21](S008-FR21.md)、[FR22](S008-FR22.md)、[FR23](S008-FR23.md) 和 [FR24](S008-FR24.md)。任务状态见[实施任务第 2 节](../../planning/implementation-tasks.md#2-任务总表与实际依赖)。

第四阶段第二组依据保存在 [FR02](S008-FR02.md)、[FR10](S008-FR10.md)、[FR26](S008-FR26.md)、[FR27](S008-FR27.md)、[FR28](S008-FR28.md)、[FR29](S008-FR29.md)、[FR31](S008-FR31.md)、[FR32](S008-FR32.md) 和 [FR33](S008-FR33.md)。

[S008-FR12运行记录](S008-FR12.md)与[S008-C05交互记录](S008-C05.md)维护H01/L04当前本人通知、独立阅读回执及原对象导航、R02、RunArtifactsPanel、PageHead、账户及通知导航、正常登录与组织岗位选择、服务端分页、版本链接、刷新重读及对应DOM计算样式检查。

L04 筛选无匹配、清除筛选、原任务导航及持久阅读的浏览器检查入口为 `tests/web/notification-read-real.check.mjs`。当前证据、运行环境和仍需验收的范围见 [FR12 运行记录](S008-FR12.md)与 [C05 交互记录](S008-C05.md)。

L04 导出快照、原任务关联和受限角色由 `tests/integration/storage/test_notification_export_storage.py` 核验。`tests/operations/test_simulation.py` 的 L04 专项复验正式接口、后台结果、进程恢复及撤权。`tests/web/notification-export-real.check.mjs` 使用正式接口核验当前页 CSV、刷新后读取原请求、范围隔离及来源撤权后的提示和通知重读。当前证据见 [FR12 运行记录](S008-FR12.md#bdd-fr12-l04-notification-export)。

R03 同意、拒绝及决定回读采用 `tests/web/runtime-decisions.check.mjs`。L07 的原 Run 恢复和范围隔离使用 `tests/web/runtime.check.mjs`。10个独立用户操作的证据和当前接收范围见 [FR12 运行记录](S008-FR12.md)。

从 A01/A02 和 W02 发起生效工作流，经 F09、F10、R03、R09 和 R02 回读同一 Run 的决定与最终结果，使用 `tests/web/published-agent-launch.check.mjs` 验证。正式及调试 Run 的取消、F10 进入 R04 创建关联任务及结果回读使用同一测试。后台进程恢复由 `tests/acceptance/published_recovery.py` 核验。证据见 [FR12 运行记录](S008-FR12.md)。

R04 关联继续执行由 `tests/web/runtime-continuation.check.mjs` 和 `tests/acceptance/S008-FR12/test_run_continuations.py` 验证。普通模型、Agent 与 Agent V2 的原调用及工具观察由 `tests/operations/test_simulation_model_verification.py` 验证。Agent 和 Agent V2 的浏览器查询与续接使用 `tests/web/project-debug-agent-continuation.check.mjs`。历史调试的续接说明及返回原记录使用 `tests/web/published-agent-launch.check.mjs`。常驻部署的供应方回调和重投使用 `tests/acceptance/published_deployment.py`，GitHub 回调的关联流程配合 `tests/web/runtime-provider-continuation.check.mjs` 验证。当前证据见 [FR12 运行记录](S008-FR12.md)。

D11 结构化产物的刷新、运行切换、进入 R09 回读原输入和正文、返回原产物及跨运行引用拒绝由 `tests/web/runtime-artifacts.check.mjs` 验证。证据及其他文件操作的接收条件见 [FR12 运行记录](S008-FR12.md)。

开发工作台 R01 和 R09 的项目调试、线上运行、原版本、返回筛选和来源撤权通过 `tests/web/technical-run-directory.check.mjs` 核验。同一测试覆盖 R09 的原 Step 与结果、刷新，以及独立结果撤权后继续读取运行快照。证据见 [FR12 技术运行目录](S008-FR12.md#r01-技术运行目录)。

[S008-FR13 审计记录](S008-FR13.md)维护 R07 原运行审计与证据分页，以及 R05 和 R09 经 R06 回读原 Span、执行尝试和调用编号的证据。

[S008-FR12 运行记录](S008-FR12.md)维护 F08 的已发布 Cron、下次执行、最近触发处置、启停原回执、来源 Run、持久历史分页，以及供应方回调的常驻部署、重投和关联继续执行验证。

[FR05 建单记录](S008-FR05.md)、[FR06 履约记录](S008-FR06.md)和[FR12 运行记录](S008-FR12.md)共同记录受限数据库角色建单、原单据与履约回读，以及 L17 关联受不同业务读取权限控制的行为。

[S008-FR38个人工作记录](S008-FR38.md)维护当前通知设置、政策、原事件消费、持久消息及独立阅读回执，保留计划、记忆、任务归属、完整渠道和全部页面验收范围。

[S008-C04身份记录](S008-C04.md)维护后台服务令牌验证、持久Session引用、当前服务主体及SIMULATED身份材料恢复，[S008-C02类型记录](S008-C02.md)维护NotificationConsumptionInput与Result，[S008-C03持久任务记录](S008-C03.md)维护原来源与消费Job关联及未知结果保护。当前后台实际执行及完整进程恢复证据由FR38和C08接收。

下表登记51项S008的唯一记录路径（47项基线主记录及4项V1.8.0治理升级主记录均已建立并归档）。需要接收主记录的在途功能见实施任务第3.2节，检查与组件依据分别见第3.3、7.4、7.5节及验收映射第6、7节。

| task_id | 业务与检索关键词 | 需求或验收 | development_record | 关联记录 |
|---|---|---|---|---|
| S008-C01 | 工程、依赖、命令、环境 | AC-C01 | docs/development/S008-C01.md | NONE |
| S008-C02 | Schema、OpenAPI、DTO、原生消息、事项与交接、机会与就绪、Skill、Context、资产文件与交付、项目应用与发布、知识审核与删除、工具模型及访问授权、MCP发现、数据同步与质量、对象指标关系与规则、个人计划记忆与提醒、评估验收与移交、历史及回执分页、资源接口、动态版本绑定、发布依赖 | AC-C02 | docs/development/S008-C02.md | S008-C01 |
| S008-C03 | 迁移、Job、fence、Outbox | AC-C03 | docs/development/S008-C03.md | S008-C02,S008-C04 |
| S008-C04 | OIDC、Bearer、Cookie、scope、当前授权、SERVICE责任、服务委托、可信归属、凭证引用、PostgreSQL身份、AESGCM、单次授权消费及身份材料恢复 | AC-C04 | docs/development/S008-C04.md | S008-C02,S008-C03 |
| S008-C05 | HashRouter、Token、SSE、缓存 | AC-C05 | docs/development/S008-C05.md | S008-C02 |
| S008-C06 | ContextGrant、Context、Hook、Verification、Step 图计算、工具与 Skill 清单、人工等待、隔离 | AC-C06 | docs/development/S008-C06.md | S008-C03,S008-FR07 |
| S008-C07 | Electron、IPC、ExecutionLease | AC-C07 | docs/development/S008-C07.md | S008-C02,S008-C04 |
| S008-C08 | CI、证据、备份、部署、SIMULATED 进程与游标恢复 | AC-C08 | docs/development/S008-C08.md | S008-C01 |
| S008-FR01 | conversation、知识查询、引用 | FR01 / AX-FR01 | docs/development/S008-FR01.md | S008-FR08,S008-FR30 |
| S008-FR02 | analysis、经营指标、问题处理 | FR02 / AX-FR02 | docs/development/S008-FR02.md | S008-FR10,S008-FR30 |
| S008-FR03 | inventory、异常、建议 | FR03 / AX-FR03 | docs/development/S008-FR03.md | S008-FR10,S008-FR29 |
| S008-FR04 | inventory、确认、原审批 | FR04 / AX-FR04 | docs/development/S008-FR04.md | S008-FR03,S008-FR09 |
| S008-FR05 | inventory、建单、原请求 | FR05 / AX-FR05 | docs/development/S008-FR05.md | S008-FR04 |
| S008-FR06 | inventory、履约、差异 | FR06 / AX-FR06 | docs/development/S008-FR06.md | S008-FR05,S008-FR30 |
| S008-FR07 | model_gateway、CP01、模型修订与预算授权、原生用量、U04 原调用详情、M03 持久 Job、取消、原回执查询与结算、独立复核及原 Run 审计 | FR07 / AX-FR07 | docs/development/S008-FR07.md | S008-C03,S008-C04,S008-C05 |
| S008-FR08 | knowledge、审核、索引、删除 | FR08 / AX-FR08 | docs/development/S008-FR08.md | S008-FR15 |
| S008-FR09 | integration、工具、MCP、动作 | FR09 / AX-FR09 | docs/development/S008-FR09.md | S008-C03,S008-C04 |
| S008-FR10 | semantic、指标、单位、水位 | FR10 / AX-FR10 | docs/development/S008-FR10.md | S008-FR28,S008-FR29 |
| S008-FR11 | catalog、项目、应用、修订、Workflow、manifest | FR11 / AX-FR11 | docs/development/S008-FR11.md | S008-FR12,S008-FR13,S008-FR31 |
| S008-FR12 | runtime、Run、Wait、cursor、原请求核查、迟到回执 | FR12 / AX-FR12 | docs/development/S008-FR12.md | S008-C03,S008-C05 |
| S008-FR13 | observability、R07、Run 审计、Trace、评估、账单 | FR13 / AX-FR13 | docs/development/S008-FR13.md | S008-FR07,S008-C06,S008-FR12 |
| S008-FR14 | identity、SSO、L01 登录卡片、工作范围选择、授权、撤权 | FR14 / AX-FR14 | docs/development/S008-FR14.md | S008-C04 |
| S008-FR15 | parsing、MinerU、locator、原文、Markdown 字段核查 | FR15 / AX-FR15 | docs/development/S008-FR15.md | S008-FR07 |
| S008-FR16 | forecast、INACTIVE、启用检查 | FR16 / AX-FR16 | docs/development/S008-FR16.md | S008-C02 |
| S008-FR17 | pharmacy、药师、专业复核 | FR17 / AX-FR17 | docs/development/S008-FR17.md | S008-FR01,S008-FR30 |
| S008-FR18 | suppliers、供应商、证照 | FR18 / AX-FR18 | docs/development/S008-FR18.md | S008-FR15,S008-FR09 |
| S008-FR19 | training、课程、考核、复训 | FR19 / AX-FR19 | docs/development/S008-FR19.md | S008-FR08,S008-FR31 |
| S008-FR20 | support、客服、订单、渠道 | FR20 / AX-FR20 | docs/development/S008-FR20.md | S008-FR09,S008-FR30 |
| S008-FR21 | membership、分群、触达、退订 | FR21 / AX-FR21 | docs/development/S008-FR21.md | S008-FR20,S008-FR29 |
| S008-FR22 | recall、批次、召回、处置 | FR22 / AX-FR22 | docs/development/S008-FR22.md | S008-FR29,S008-FR30 |
| S008-FR23 | replenishment、预测、补货、效果 | FR23 / AX-FR23 | docs/development/S008-FR23.md | S008-FR06,S008-FR33 |
| S008-FR24 | followup、随访、专业服务 | FR24 / AX-FR24 | docs/development/S008-FR24.md | S008-FR17,S008-FR30 |
| S008-FR25 | prescription、处方材料、原审核 | FR25 / AX-FR25 | docs/development/S008-FR25.md | S008-FR17,S008-FR15 |
| S008-FR26 | opportunities、研究、机会、退出 | FR26 / AX-FR26 | docs/development/S008-FR26.md | S008-FR27,S008-FR33 |
| S008-FR27 | readiness、就绪、责任、资源 | FR27 / AX-FR27 | docs/development/S008-FR27.md | S008-FR26,S008-FR30 |
| S008-FR28 | data、同步、来源、稳定资源编号、质量 | FR28 / AX-FR28 | docs/development/S008-FR28.md | S008-C03,S008-FR29 |
| S008-FR29 | ontology、对象、关系、规则发布、动作草稿、工具修订、独立核验回执 | FR29 / AX-FR29 | docs/development/S008-FR29.md | S008-FR28,S008-FR09,S008-FR12 |
| S008-FR30 | cases、调查、交接、本人接收与退回、CaseReader、CaseLists、CaseWorkItems、WorkItemReceipts | FR30 / AX-FR30 | docs/development/S008-FR30.md | S008-C03,S008-C04 |
| S008-FR31 | assets、Skill、Context、成果、验证配置及样本、许可来源、额度政策与当前批准预算 | FR31 / AX-FR31 | docs/development/S008-FR31.md | S008-C03,S008-C04,S008-FR29 |
| S008-FR32 | acceptance、验收、移交 | FR32 / AX-FR32 | docs/development/S008-FR32.md | S008-FR13,S008-FR27 |
| S008-FR33 | adoption、采用、价值、财务 | FR33 / AX-FR33 | docs/development/S008-FR33.md | S008-FR32 |
| S008-FR34 | desktop、入口、会话、换班 | FR34 / AX-FR34 | docs/development/S008-FR34.md | S008-C07,S008-FR39 |
| S008-FR35 | context、内容、授权、保留 | FR35 / AX-FR35 | docs/development/S008-FR35.md | S008-FR34,S008-FR15 |
| S008-FR36 | guidance、指导、标注、口述 | FR36 / AX-FR36 | docs/development/S008-FR36.md | S008-FR35,S008-C06 |
| S008-FR37 | device_actions、停止、接管 | FR37 / AX-FR37 | docs/development/S008-FR37.md | S008-FR35,S008-FR09 |
| S008-FR38 | personal、计划、Memory、提醒 | FR38 / AX-FR38 | docs/development/S008-FR38.md | S008-FR12,S008-FR31 |
| S008-FR39 | fleet、安装、签名、认证 | FR39 / AX-FR39 | docs/development/S008-FR39.md | S008-C07,S008-FR14 |
| S008-C09 | 治理升级Schema、0145—0149迁移、0142只读视图、tool-catalog扩展、RLS角色、14页路由外壳 | AC-C09 | docs/development/S008-C09.md | S008-C02,S008-C03,S008-C04,S008-C05,S008-C06 |
| S008-FR40 | harness、HarnessProfile、6挂载点AST Hook、OSS07沙箱台账、轨迹回放、双闭环评估、离线评估检索与直接绑定、EVALUATION_SCOPE_DENIED、J09—J13 | FR40 / AX-FR40 | docs/development/S008-FR40.md | S008-C09,S008-FR07,S008-FR11,S008-FR12,S008-FR13 |
| S008-FR41 | ontology、强类型对象关系接口、OntologyPack、安全标记下推、血缘阻断、ActionProposal暂存写回、业务后果摘要、递归字段脱敏、N17—N20 | FR41 / AX-FR41 | docs/development/S008-FR41.md | S008-C09,S008-FR09,S008-FR10,S008-FR28,S008-FR29 |
| S008-FR42 | plugins、PluginPackage签名扫描、Schema与SKILL.md注入扫描、私有市场灰度、组织级停用影响、安装级McpGateway漂移防线、OAuth委托代理、全域停用、T15—T19 | FR42 / AX-FR42 | docs/development/S008-FR42.md | S008-C09,S008-FR09,S008-FR11,S008-FR14,S008-FR31 |

已经建立的主记录可直接读取[S008-C01工程记录](S008-C01.md)、[S008-C02类型记录](S008-C02.md)、[S008-C03持久执行记录](S008-C03.md)、[S008-C04身份记录](S008-C04.md)、[S008-C05交互记录](S008-C05.md)、[S008-C07原生记录](S008-C07.md)、[S008-C08工程验证记录](S008-C08.md)、[S008-C09治理升级工程记录](S008-C09.md)、[S008-FR07模型与预算记录](S008-FR07.md)、[S008-FR12运行记录](S008-FR12.md)、[S008-FR14身份管理记录](S008-FR14.md)、[S008-FR26机会记录](S008-FR26.md)及[S008-FR31资产记录](S008-FR31.md)。

[S008-FR28 同步记录](S008-FR28.md)维护核验检查点、批次及定向重放的业务证据。

[S008-FR33 采用与价值记录](S008-FR33.md)维护观察窗口、业务采用与财务接收的验收证据。

已经建立[S008-FR30事项与协作记录](S008-FR30.md)，覆盖cases、work_item、handoff、五类工作模式、当前责任和最终接收。

知识答复、资料生命周期与解析分别由 [FR01](S008-FR01.md)、[FR08](S008-FR08.md) 和 [FR15](S008-FR15.md) 维护。领域接手顺序、实际产物与验证条件见[实施任务第 3.2 节](../../planning/implementation-tasks.md#32-恢复后的功能顺序与开发记录)。

每份主记录必须写明：检索结果、需求与验收ID、当前有效实现及identifier、前置产物版本、实际修改文件、数据及权限范围、真实验证命令和证据、未完成项、当前阻塞、关联消费者及下一项工作。正文不复制任务状态权威，不保留撤销方案，不保存秘密或敏感原文。

ENV01—ENV09信息记录位于计划分配的docs/readiness/；独立验证记录（含V01—V07）位于docs/verification/。这些目录的正文在实际准备或验证启动时创建，任务完成前必须核验引用可读取。维护知识和运行说明时链接当前记录，避免复制另一份不同步的实现说明。

[S009-V07 治理升级独立验证](../verification/S009-V07.md)关联 C09 和 FR40—FR42 的迁移、域内检查、正式入口准入及回归证据。30 条 V10 用例见[库存异常处置验收用例](../../tests/acceptance/V10-governance-upgrade/cases.md)，接收状态以[实施任务](../../planning/implementation-tasks.md)为准。
