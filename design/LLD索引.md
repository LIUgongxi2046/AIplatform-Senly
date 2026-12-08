# Senly / HeySenly详细设计索引

| 资料 | 维护范围 |
|---|---|
| [LLD-DATA](LLD-DATA.md) | 数据来源、实体、类型、存储、ETL、检索、引用、保留及迁移 |
| [LLD-BACK](LLD-BACK.md) | 进程责任、接口、事务、幂等、事件、发送边界、超时及运行 |
| [LLD-AGENT](LLD-AGENT.md) | 六层治理、模型、工具、节点、Context、隔离及业务采用 |
| [LLD-FRONT](LLD-FRONT.md) | 路由、Token、类型、组件、SSE、身份、Electron及端侧控制 |
| [共享Schema](lld/shared.schema.json) | 四份设计共同使用的Run、引用、请求、流事件及错误类型，包含message.updated与不可变消息正文关联 |
| [核心接口Schema](lld/core.schema.json)与[工具Schema](lld/tools.schema.json) | 会话、决定、结果、费用及11项工具的固定输入输出 |
| [原生Schema](lld/native.schema.json)与[运行结果Schema](lld/runtime.schema.json) | 固定IPC、设备许可、Step与等待结果，节点受控输出通过独立step_output记录保存，发布Schema绑定及当前范围读取见协议记录 |
| [事项Schema](lld/cases.schema.json)与[资源接口描述](../services/platform/openapi/cases.resources.json) | cases、work-items、handoffs的类型及24项接口 |
| [机会与就绪Schema](lld/opportunities.schema.json)与[资源接口描述](../services/platform/openapi/opportunities.resources.json) | opportunities、use-cases、readiness的类型及21项接口 |
| [资产Schema](lld/assets.schema.json)与[资源接口描述](../services/platform/openapi/assets.resources.json) | skills、context-profiles、artifacts的类型及23项接口 |
| [项目与发布Schema](lld/catalog.schema.json)与[资源接口描述](../services/platform/openapi/catalog.resources.json) | projects、applications、asset-revisions及asset-contents的类型和28项接口，实际校验与发布正文消费 |
| [知识Schema](lld/knowledge.schema.json)与[资源接口描述](../services/platform/openapi/knowledge.resources.json) | knowledge、knowledge-submissions的类型及17项接口，历史版本与删除传播 |
| [工具模型与授权Schema](lld/capabilities.schema.json)与[资源接口描述](../services/platform/openapi/capabilities.resources.json) | tools、access-grants、models、model-access的类型及40项接口，Tool/API持久UUID、模型验证Profile/Input发布内容与许可来源绑定、版本验证及独立授权 |
| [模型验证人工复核接口](../services/platform/openapi/model-verification.openapi.json) | 当前员工对原模型验证追加CONFIRM、RETURN或DEFER，独立决定与依据、父模型版本、原记录读取、审计及领域Outbox事件 |
| [模型目录导出内容Schema](lld/model-export.schema.json) | 模型目录导出结果，包含快照与运行关联、范围版本、水位、固定模型版本及历史来源标记，由models的集合读取与内容下载返回 |
| [身份管理Schema](lld/identity.schema.json)与[资源接口描述](../services/platform/openapi/identity.resources.json) | 组织、员工映射、角色、服务身份、工作空间、一般资源授权、凭证引用，时效任职、授权历史、目录导出及原请求查询、完整可读集合总数 |
| [预算调用与账单Schema](lld/metering.schema.json)与[资源接口描述](../services/platform/openapi/metering.resources.json) | 六类资源十五项接口，预算申请与批准、ModelCall历史归属、原生分类、定价、账单及核对，费用更正复用governance |
| [数据来源对象与规则Schema](lld/data.schema.json)与[资源接口描述](../services/platform/openapi/data.resources.json) | source-connections、data-products、objects、rules的类型及32项接口，检查点、质量、来源关系及版本影响 |
| [个人计划记忆与提醒Schema](lld/personal.schema.json)与[资源接口描述](../services/platform/openapi/personal.resources.json) | schedules、memories、notifications的类型及27项接口，触发归属、预算、来源权限、共享和回执 |
| [评估验收与移交Schema](lld/quality.schema.json)与[资源接口描述](../services/platform/openapi/quality.resources.json) | evaluations、acceptances、handovers的类型及30项接口，固定集合、逐项证据、独立接收和支持责任 |
| [协议字段与发布责任](lld/protocol-decisions.md) | 当前工程定义、生成规范摘要、兼容、权限及业务消费者责任 |
| [审计告警与费用更正Schema](lld/governance.schema.json)与[资源接口描述](../services/platform/openapi/governance.resources.json) | audit、incidents、usage-corrections的类型及13项接口，追加更正、当前核查、恢复复验和受控导出 |
| [采用价值与支持Schema](lld/value.schema.json)与[资源接口描述](../services/platform/openapi/value.resources.json) | adoption、value-records、support-items的19项接口，固定队列、完整时间成本、财务确认与独立复验 |
| [终端资源描述](../services/platform/openapi/fleet.resources.json) | 六类终端资源，当前会话、认证组合、签名发布、安装回执、内容授权及执行许可 |
| [本人任务读取](../services/platform/openapi/personal-tasks.resources.json)与[同步批次读取](../services/platform/openapi/sync-batches.resources.json) | 原Run汇总及跨来源同步批次，分别保留原编号、当前权限和分页 |
| [样本Schema](lld/sample.schema.json)与[真实本地样本](lld/sample_dataset.json) | 项目文档原文、来源许可说明、版本及校验值 |
| [验证记录](LLD验证记录.md) | 文档、Schema、SQL、Mermaid及真实本地样本验证 |
| [TRB评审报告](TRB评审报告.md) | 需求覆盖、跨层字段、流恢复、来源核验及设计准入条件 |

## 当前依据

日期2026-11-17；PRD V1.7.0；HLD V1.1.0；四份LLD V1.1.0；界面Senly v10。设计模式UPDATE / CONTINUOUS_DELIVERY，产物状态CREATED / PROPOSED，能力类型DESIGN。完整业务范围和FR/CP/WF/AC映射继续引用[PRD](PRD.md)及[HLD第2.3节](HLD.md#23-全量功能归属与业务终态)。组件采用决定由HLD第3.3节唯一维护，工程任务状态继续引用实施任务。

| 输入 | SHA-256 |
|---|---|
| PRD.md | f52c3a263d6eb7a5f738117df8bce51fd35ec335c4ff3e0574e51d6b46ed5fce |
| HLD.md | 049cb0f7412db2efc58418868731b458027b87dd8eb97c13cb4e27139ddbcf3a |
| prd-prototype-map.csv | 3299ab94c658a621f685db47ae4f4fc2bbd7e91255fadc140b4a83e3e7a03ad1 |

## 依赖与决定

| 决定 | 来源、状态及负责人 | 影响与复验条件 |
|---|---|---|
| LLD-D01：共用Schema与snake_case | HLD数据/接口边界；INFERRED / PROPOSED；S005-1/2 | 四份设计引用同一类型；字段变更复验序列化、查询、Agent引用和所有页面 |
| LLD-D02：四类检索由现有数据库承载 | HLD ADR-005；INFERRED / PROPOSED；S005-1 | 中文召回、图关系及向量Profile；真实规模或查询证据改变时评估 |
| LLD-D03：调用失败停止与原结果核查 | 用户工程规则、HLD ADR-008；INFERRED / PROPOSED；S005-2/3 | 模型/工具不自动再次发送；安全查询不重放业务；策略变化需新版本 |
| LLD-D04：React状态与原生职责 | HLD ADR-007、实际v10源码；INFERRED / PROPOSED；S005-4 | TanStack Query/Zustand/表单与Electron固定IPC；设备或业务权限变化时复验 |
| LLD-D05：真实样本证据范围 | 本地HLD原件及用户设计授权；EXPLICIT，限资料存在与处理范围 | 样本仅验证设计文档处理；企业Golden Set仍需真实来源、许可和审核 |
| ADR-009：组件采用及发布输入 | HLD第3.2/3.3节；用户设计更新授权EXPLICIT，设计职责推断INFERRED，设计决定CONFIRMED；S004/S005 | OSS01—OSS10的组件、许可、责任、固定制品及消费者；升级后按所属断言复验 |
| ADR-010：条件组件的运行控制 | HLD第3.2/3.3节；设计决定CONFIRMED，架构PROPOSED；S005-2/3/4 | LangGraph受限图计算、Linux隔离和桌面单步提案；全部业务等待、CP01、CP03、CP21及持久结果按现有规范消费 |

数据逻辑→后端接口→Agent节点→前端消费的设计依赖已具备。生产身份、业务接口、模型、保留策略、终端及真实质量样本分别受HLD-U01—U06限制；这些依赖保持PENDING，不改变设计交付状态。FR16独立预测服务仍为INACTIVE。

## 下游交接

S007使用PRD WP01—WP12与四份LLD验收编号建立实施任务；S008实现当前设计；S009执行真实数据与服务的业务验收；S010验证权限和端侧边界；S011验证部署与恢复；S012维护版本与操作资料。当前正式工程产物与验证依据引用[开发记录索引](../docs/development/index.md)，任务状态引用[实施任务](../planning/implementation-tasks.md)。ORM迁移、运行服务、原生执行器及业务接收按所属工单分别验证。

### 组件设计接收关系

| 组件范围 | 数据定义 | 后端消费 | Agent消费 | 前端及终端消费 | 后续工单与验收 |
|---|---|---|---|---|---|
| OSS01 MCP | 工具、server及Schema版本沿既有资产 | BACK第4.5节，CP03连接器 | AGENT第5.4节固定审核工具 | 工具及授权页面消费原资源接口 | FR09；BACK-09、AGENT-08 |
| OSS02/03/04编辑 | DATA第3.1节，图/Delta/规范正文/源文修订 | 原资产保存、审核与发布接口 | 已发布图及内容按manifest读取 | FRONT第5.2节，原型控件与全部页面 | C05、FR08/11/31；DATA-08、FRONT-09 |
| OSS05分词 | DATA第4.3节词典、Profile及索引清单 | 检索Worker同版本导入与查询 | 检索结果及当前引用 | 原知识及引用接口 | FR08/10；DATA-08 |
| OSS06观测 | DATA第3.1节派生记录与敏感引用 | BACK第7.1节，SDK、OTLP及故障 | 原Step/Call关联 | 原运行及观测接口 | FR13、C08；BACK-09 |
| OSS07隔离 | 输入原件、结果摘要、镜像/Profile | BACK第5.2节，启动、配额、清理 | AGENT第5.4节受限任务 | 原任务状态及错误 | C06/C08、FR11/15；BACK-09、AGENT-08 |
| OSS08图计算 | 原manifest、Step输入输出 | BACK第5.1节，平台状态与等待 | AGENT第5.3节，受限图计算 | 原流程及Run/Step接口 | C06、FR11/12；BACK-09、AGENT-07 |
| OSS09桌面 | 受控画面、模型输出及动作证据引用 | CP01/CP21与固定原生协议 | AGENT第5.4节单步推断 | FRONT第5.3节解析、坐标、目标、停止 | FR35/36/37/39；AGENT-08、FRONT-10 |
| OSS10解析 | DATA第3.1节原件位置及解析制品 | 加工Worker、CP01及隔离Profile | 原引用和证据采用 | 原件及引用接口 | FR15；DATA-07/08 |

全部组件接入共同引用HLD-V13。具体包版本、镜像、模型权重、词典、许可及运行证据在对应工单固定，公共字段增量由C02维护既有Schema并验证实际使用方。后续实施计划、安全、测试、部署及操作文档由用户安排更新；本次交付提供完整组件责任和接收条件。

## V1.2.0 治理升级增量设计与评审依据

日期2026-12-03；PRD V1.8.0；HLD V1.2.0；四份LLD V1.2.0；TRB V1.2.0联合评审结论为 `CONDITIONALLY_APPROVED`（限定 `DESIGN_REVIEW` 范围，继承基线 `HLD.md` / `PRD.md` 不变）。

| 增量文档与Schema | 维护范围与内容摘要 | SHA-256 |
|---|---|---|
| [PRD-V1.8.0-治理升级](PRD-V1.8.0-治理升级.md) | `FR40—FR42`、`CP24—CP26`、`WF21—WF23`、`BR31—BR42`、`E7—E12`、`NFR18—NFR21`、`AC11—AC13`、`V10` 及18条BDD | `661caf9f1c468cc859074a75fc1c06df1c62dec5cc57871ab3fce29616425152` |
| [V1.8.0页面映射](prd-prototype-map-v1.8.0.csv) | `J09—J13`、`N17—N20`、`T15—T19` 共14个新增治理页面映射，与基础288页共同构成302页目录 | `6ab688759000fb00eda8ef67c2451e22bff9079340474abb22f0a54a2983e828` |
| [HLD-V1.2.0-治理升级](HLD-V1.2.0-治理升级.md) | `ADR-011—ADR-013`、`T08—T11`、三域控制面增量架构、`HLD-U07—U09` 及 `HLD-V14—V17` | `63b36b82e02f40900bee3bd8e2472ae433da6ba77ccdbb6b06488e45f2236486` |
| [LLD-DATA-V1.2.0-治理升级](LLD-DATA-V1.2.0-治理升级.md) | `DATA-09—DATA-12`，Alembic `0145—0147`、`v_legacy_0142_object_readonly` 兼容视图、RLS策略及38条SQL | `2f7fde168d68caba4fea789968351279c0a029e9cc1b49dd228857e5e73780fe` |
| [LLD-BACK-V1.2.0-治理升级](LLD-BACK-V1.2.0-治理升级.md) | `BACK-10—BACK-13`，纯Python 3.12 FastAPI路由、`If-Match`引号ETag、`McpGateway`复用及OAuth OBO | `53ee9eb744f20fb3f91c916d3a3483aa5485425c003a0e248844a8c7f55dc303` |
| [LLD-AGENT-V1.2.0-治理升级](LLD-AGENT-V1.2.0-治理升级.md) | `AGENT-09—AGENT-12`，11→14工具目录扩展、Plan零工具约束、6挂载点AST Hook及双闭环回流 | `2091da2f28a35b84ec29252c4764fa7007fdd083429afe6f5493dcb6e4eddadd` |
| [LLD-FRONT-V1.2.0-治理升级](LLD-FRONT-V1.2.0-治理升级.md) | `FRONT-11—FRONT-14`，Senly v10 14页React 1:1还原、`action.updated`/`audit.updated`流对齐及N20异步约束 | `96600c06ac66da82c7cdbb3773e7509672ee763a91803eac7208864558d5b913` |
| [治理升级增量Schema](lld/governance-upgrade-v1.8.0.schema.json) | 59个 `$defs`，跨文件引用 `shared.schema.json` 与 `core.schema.json` | `d35ea4238a73dcbc09948bc441c9e75ff140e2913397b7b3bc7a8eb85527e309` |
| [V1.2.0联合TRB评审报告](TRB评审报告-V1.2.0-治理升级.md) | `TRB-U01—U06` 闭环修复、`TRB-U07` 交接S007及 `C08—C10` 准入条件 | 见评审报告原文 |

1. 架构决策与闭环：`ADR-011`（`HarnessProfile` 与6挂载点无副作用声明式Hook）、`ADR-012`（强类型本体与`ActionProposal`暂存写回，保留`0142`只读视图兼容）、`ADR-013`（签名插件包与包裹`McpGateway`的防漂移/OAuth委托网关）已完成设计一致性对齐，`TRB-U01—TRB-U06` 已在对应LLD和增量Schema闭环修正。
2. `S007` 承接与条件映射：`TRB-U07` 已由本索引登记及 `planning/validate_plan.py` 双基线校验合入承接；`C08`、`C09`、`C10` 准入条件分别映射至 [实施任务](../planning/implementation-tasks.md) 的 `S008-C09`、`S008-FR40`、`S008-FR41`、`S008-FR42`、`ENV07—ENV09` 与 `S009-V07`。
