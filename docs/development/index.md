# 开发记录索引

任务状态唯一来源：[实施任务](../../planning/implementation-tasks.md)。开发约束：[AGENTS.md](../../AGENTS.md)。需求与验收：[验收映射](../../planning/验收映射.md)。当前上下文：[完成目标](../../planning/完成目标.md)、[LLD索引](../../design/LLD索引.md)、[TRB评审](../../design/TRB评审报告.md)。

2026-11-11检索项目现有planning/及docs/，未发现既有逐任务开发记录。以下为47项S008任务预分配的稳定路径，正文在对应任务开始实施时创建；当前不声明这些文件已经存在或业务已经实现。后续记录创建后保留development_record路径原文，并增加可访问链接列，保留task_id不变。索引不另存完成状态。

| task_id | 业务与检索关键词 | 需求或验收 | development_record | 关联记录 |
|---|---|---|---|---|
| S008-C01 | 工程、依赖、命令、环境 | AC-C01 | docs/development/S008-C01.md | NONE |
| S008-C02 | Schema、OpenAPI、DTO、原生消息、事项与交接、机会与就绪、Skill、Context、资产文件与交付、项目应用与发布、知识审核与删除、工具模型及访问授权、MCP发现、数据同步与质量、对象指标关系与规则、个人计划记忆与提醒、评估验收与移交、历史及回执分页、资源接口、动态版本绑定、发布依赖 | AC-C02 | docs/development/S008-C02.md | S008-C01 |
| S008-C03 | 迁移、Job、fence、Outbox | AC-C03 | docs/development/S008-C03.md | S008-C02,S008-C04 |
| S008-C04 | OIDC、Bearer、Cookie、scope、当前授权、服务委托、可信归属、凭证引用、PostgreSQL身份、AESGCM、单次授权消费 | AC-C04 | docs/development/S008-C04.md | S008-C02,S008-C03 |
| S008-C05 | HashRouter、Token、SSE、缓存 | AC-C05 | docs/development/S008-C05.md | S008-C02 |
| S008-C06 | Context、Hook、Verification、隔离 | AC-C06 | docs/development/S008-C06.md | S008-C03,S008-FR07 |
| S008-C07 | Electron、IPC、ExecutionLease | AC-C07 | docs/development/S008-C07.md | S008-C02,S008-C04 |
| S008-C08 | CI、证据、备份、部署 | AC-C08 | docs/development/S008-C08.md | S008-C01 |
| S008-FR01 | conversation、知识查询、引用 | FR01 / AX-FR01 | docs/development/S008-FR01.md | S008-FR08,S008-FR30 |
| S008-FR02 | analysis、经营指标、问题处理 | FR02 / AX-FR02 | docs/development/S008-FR02.md | S008-FR10,S008-FR30 |
| S008-FR03 | inventory、异常、建议 | FR03 / AX-FR03 | docs/development/S008-FR03.md | S008-FR10,S008-FR29 |
| S008-FR04 | inventory、确认、原审批 | FR04 / AX-FR04 | docs/development/S008-FR04.md | S008-FR03,S008-FR09 |
| S008-FR05 | inventory、建单、原请求 | FR05 / AX-FR05 | docs/development/S008-FR05.md | S008-FR04 |
| S008-FR06 | inventory、履约、差异 | FR06 / AX-FR06 | docs/development/S008-FR06.md | S008-FR05,S008-FR30 |
| S008-FR07 | model_gateway、usage、reservation、CP01、预算、原生用量、调用详情 | FR07 / AX-FR07 | docs/development/S008-FR07.md | S008-C03,S008-C04,S008-C05 |
| S008-FR08 | knowledge、审核、索引、删除 | FR08 / AX-FR08 | docs/development/S008-FR08.md | S008-FR15 |
| S008-FR09 | integration、工具、MCP、动作 | FR09 / AX-FR09 | docs/development/S008-FR09.md | S008-C03,S008-C04 |
| S008-FR10 | semantic、指标、单位、水位 | FR10 / AX-FR10 | docs/development/S008-FR10.md | S008-FR28,S008-FR29 |
| S008-FR11 | catalog、Workflow、manifest | FR11 / AX-FR11 | docs/development/S008-FR11.md | S008-FR13,S008-FR31 |
| S008-FR12 | runtime、Run、Wait、cursor | FR12 / AX-FR12 | docs/development/S008-FR12.md | S008-C03,S008-C05 |
| S008-FR13 | observability、Trace、评估、账单 | FR13 / AX-FR13 | docs/development/S008-FR13.md | S008-FR07,S008-C06 |
| S008-FR14 | identity、SSO、授权、撤权 | FR14 / AX-FR14 | docs/development/S008-FR14.md | S008-C04 |
| S008-FR15 | parsing、MinerU、locator、原文 | FR15 / AX-FR15 | docs/development/S008-FR15.md | S008-FR07 |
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
| S008-FR28 | data、同步、来源、质量 | FR28 / AX-FR28 | docs/development/S008-FR28.md | S008-C03 |
| S008-FR29 | ontology、对象、关系、规则 | FR29 / AX-FR29 | docs/development/S008-FR29.md | S008-FR28,S008-FR09 |
| S008-FR30 | cases、调查、交接、接收 | FR30 / AX-FR30 | docs/development/S008-FR30.md | S008-C03,S008-C04 |
| S008-FR31 | assets、Skill、Context、成果 | FR31 / AX-FR31 | docs/development/S008-FR31.md | S008-C03,S008-C04 |
| S008-FR32 | acceptance、验收、移交 | FR32 / AX-FR32 | docs/development/S008-FR32.md | S008-FR13,S008-FR27 |
| S008-FR33 | adoption、采用、价值、财务 | FR33 / AX-FR33 | docs/development/S008-FR33.md | S008-FR32 |
| S008-FR34 | desktop、入口、会话、换班 | FR34 / AX-FR34 | docs/development/S008-FR34.md | S008-C07,S008-FR39 |
| S008-FR35 | context、内容、授权、保留 | FR35 / AX-FR35 | docs/development/S008-FR35.md | S008-FR34,S008-FR15 |
| S008-FR36 | guidance、指导、标注、口述 | FR36 / AX-FR36 | docs/development/S008-FR36.md | S008-FR35,S008-C06 |
| S008-FR37 | device_actions、停止、接管 | FR37 / AX-FR37 | docs/development/S008-FR37.md | S008-FR35,S008-FR09 |
| S008-FR38 | personal、计划、Memory、提醒 | FR38 / AX-FR38 | docs/development/S008-FR38.md | S008-FR12,S008-FR31 |
| S008-FR39 | fleet、安装、签名、认证 | FR39 / AX-FR39 | docs/development/S008-FR39.md | S008-C07,S008-FR14 |

已经建立的主记录可直接读取[S008-C01工程记录](S008-C01.md)、[S008-C02类型记录](S008-C02.md)、[S008-C03持久执行记录](S008-C03.md)、[S008-C04身份记录](S008-C04.md)、[S008-C05交互记录](S008-C05.md)、[S008-C07原生记录](S008-C07.md)、[S008-C08工程验证记录](S008-C08.md)、[S008-FR07模型与预算记录](S008-FR07.md)、[S008-FR12运行记录](S008-FR12.md)及[S008-FR14身份管理记录](S008-FR14.md)。

每份主记录必须写明：检索结果、需求与验收ID、当前有效实现及identifier、前置产物版本、实际修改文件、数据及权限范围、真实验证命令和证据、未完成项、当前阻塞、关联消费者及下一项工作。正文不复制任务状态权威，不保留撤销方案，不保存秘密或敏感原文。

ENV01—ENV06信息记录位于计划分配的docs/readiness/；独立验证记录位于docs/verification/。这些目录的正文在实际准备或验证启动时创建，任务完成前必须核验引用可读取。维护知识和运行说明时链接当前记录，避免复制另一份不同步的实现说明。
