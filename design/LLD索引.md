# Senly / HeySenly详细设计索引

| 资料 | 维护范围 |
|---|---|
| [LLD-DATA](LLD-DATA.md) | 数据来源、实体、类型、存储、ETL、检索、引用、保留及迁移 |
| [LLD-BACK](LLD-BACK.md) | 进程责任、接口、事务、幂等、事件、发送边界、超时及运行 |
| [LLD-AGENT](LLD-AGENT.md) | 六层治理、模型、工具、节点、Context、隔离及业务采用 |
| [LLD-FRONT](LLD-FRONT.md) | 路由、Token、类型、组件、SSE、身份、Electron及端侧控制 |
| [共享Schema](lld/shared.schema.json) | 四份设计共同使用的Run、引用、请求、流事件及错误类型，包含message.updated与不可变消息正文关联 |
| [核心接口Schema](lld/core.schema.json)与[工具Schema](lld/tools.schema.json) | 会话、决定、结果、费用及11项工具的固定输入输出 |
| [原生Schema](lld/native.schema.json)与[运行结果Schema](lld/runtime.schema.json) | 固定IPC、设备许可、Step与等待结果 |
| [事项Schema](lld/cases.schema.json)与[资源接口描述](../services/platform/openapi/cases.resources.json) | cases、work-items、handoffs的类型及24项接口 |
| [机会与就绪Schema](lld/opportunities.schema.json)与[资源接口描述](../services/platform/openapi/opportunities.resources.json) | opportunities、use-cases、readiness的类型及21项接口 |
| [资产Schema](lld/assets.schema.json)与[资源接口描述](../services/platform/openapi/assets.resources.json) | skills、context-profiles、artifacts的类型及23项接口 |
| [项目与发布Schema](lld/catalog.schema.json)与[资源接口描述](../services/platform/openapi/catalog.resources.json) | projects、applications、asset-revisions及asset-contents的类型和28项接口，实际校验与发布正文消费 |
| [知识Schema](lld/knowledge.schema.json)与[资源接口描述](../services/platform/openapi/knowledge.resources.json) | knowledge、knowledge-submissions的类型及17项接口，历史版本与删除传播 |
| [工具模型与授权Schema](lld/capabilities.schema.json)与[资源接口描述](../services/platform/openapi/capabilities.resources.json) | tools、access-grants、models、model-access的类型及38项接口，版本验证与独立授权 |
| [身份管理Schema](lld/identity.schema.json)与[资源接口描述](../services/platform/openapi/identity.resources.json) | 组织、员工映射、角色、服务身份、工作空间、一般资源授权、凭证引用，时效任职、授权历史及目录导出 |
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

日期2026-11-10；PRD V1.7.0；HLD V1.0.0；界面Senly v10。设计模式DESIGN / CONTINUOUS_DELIVERY，产物状态CREATED / PROPOSED，能力类型DESIGN。完整业务范围和FR/CP/WF/AC映射继续引用[PRD](PRD.md)及[HLD第2.3节](HLD.md#23-全量功能归属与业务终态)。

| 输入 | SHA-256 |
|---|---|
| PRD.md | f52c3a263d6eb7a5f738117df8bce51fd35ec335c4ff3e0574e51d6b46ed5fce |
| HLD.md | b9096224b69ef7361fef00981a53a4dd6a3a1f5348d0f1018ea469cd43a21fbb |
| prd-prototype-map.csv | 3299ab94c658a621f685db47ae4f4fc2bbd7e91255fadc140b4a83e3e7a03ad1 |

## 依赖与决定

| 决定 | 来源、状态及负责人 | 影响与复验条件 |
|---|---|---|
| LLD-D01：共用Schema与snake_case | HLD数据/接口边界；INFERRED / PROPOSED；S005-1/2 | 四份设计引用同一类型；字段变更复验序列化、查询、Agent引用和所有页面 |
| LLD-D02：四类检索由现有数据库承载 | HLD ADR-005；INFERRED / PROPOSED；S005-1 | 中文召回、图关系及向量Profile；真实规模或查询证据改变时评估 |
| LLD-D03：调用失败停止与原结果核查 | 用户工程规则、HLD ADR-008；INFERRED / PROPOSED；S005-2/3 | 模型/工具不自动再次发送；安全查询不重放业务；策略变化需新版本 |
| LLD-D04：React状态与原生职责 | HLD ADR-007、实际v10源码；INFERRED / PROPOSED；S005-4 | TanStack Query/Zustand/表单与Electron固定IPC；设备或业务权限变化时复验 |
| LLD-D05：真实样本证据范围 | 本地HLD原件及用户设计授权；EXPLICIT，限资料存在与处理范围 | 样本仅验证设计文档处理；企业Golden Set仍需真实来源、许可和审核 |

数据逻辑→后端接口→Agent节点→前端消费的设计依赖已具备。生产身份、业务接口、模型、保留策略、终端及真实质量样本分别受HLD-U01—U06限制；这些依赖保持PENDING，不改变设计交付状态。FR16独立预测服务仍为INACTIVE。

## 下游交接

S007使用PRD WP01—WP12与四份LLD验收编号建立实施任务；S008实现当前设计；S009执行真实数据与服务的业务验收；S010验证权限和端侧边界；S011验证部署与恢复；S012维护版本与操作资料。当前正式工程产物与验证依据引用[开发记录索引](../docs/development/index.md)，任务状态引用[实施任务](../planning/implementation-tasks.md)。ORM迁移、运行服务、原生执行器及业务接收按所属工单分别验证。
