**中国企业 AI 中台与开源平台调研报告**

调研日期：2026 年 11 月 6 日｜地域：中国市场为主｜对象：企业级 AI 应用开发、运行、知识与治理平台｜用途：产品设计与技术选型

配套资料：[搭建准备与技术分析](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/research/搭建准备与技术分析.md>)、[公开资料下载目录](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/research/资料目录.md>)、[资料阅读说明](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/research/README.md>)。

**一、范围与证据口径**

本报告覆盖阿里云、腾讯云、字节跳动／火山引擎、百度智能云、华为云、科大讯飞、京东、用友、金蝶九家企业的相关方案，以及八个公开源码平台和两个观测评估项目。开源部分同时纳入采用附加许可证条件的公开源码项目，分别标注许可证性质。样本依据与企业 AI 中台的关联程度选择，不代表国内全部厂商。

资料来自官方产品页面、官方文档和项目官方仓库。调研完成了资料检索、功能归类、许可证核对与交叉检查；没有进行厂商访谈、采购询价、部署测试或性能压测。产品功能均属于官方说明，企业环境中的可用性需要通过验收验证。

比较以具体产品和组件为单位。同一厂商的公有云、专属版、私有部署和开源版分别判断。模型可私有部署，不能直接证明 Agent 平台整体可私有部署；界面能够安装，也不能直接证明所有外部依赖能够离线运行。

表格中的“UNKNOWN”表示本次证据不足，“NOT_COMPARABLE”表示口径不同。GitHub 默认分支内容代表调研时读取的源码资料；正式采用时需要固定 release、commit 和镜像摘要。报告不采用 GitHub Stars、宣传准确率或者演示效果进行综合排名。

**二、国内主要企业方案**

**2.1 云服务与通用 Agent 平台**

| 企业与方案 | 已公开能力 | 部署证据与待确认内容 | 对企业选型的意义 |
|---|---|---|---|
| 阿里云：百炼 Agent Studio | Flow Agent、代码开发、Managed Agent、Sandbox、知识与记忆、Trace、评估及版本发布。[官方介绍](https://startup.aliyun.com/info/1093766.html) | 公有云托管能力有公开说明；官方另有百炼专属版交付认证材料，但与当前 Agent Studio 的功能对应关系 UNKNOWN。[专属版交付说明](https://ue.aliyun.com/edu/blrz) | 适合希望统一模型、知识、工具与 Agent 运行服务的企业；采购时需要明确具体交付版本。 |
| 腾讯云：ADP 与 Agent Portal | Agent、Workflow、多智能体及长期任务；门户负责员工使用、协作和分发，平台提供开发与治理。[产品页面](https://adp.cloud.tencent.com/) | 定价页明确公有云、云部署和本地部署。Portal、平台授权、资源和并发额度需要分别核算。[部署与定价](https://adp.tencent.com/pricing/home) | 企业微信等协作渠道与统一员工门户，是需要重点验证的产品组合。 |
| 火山引擎：AgentKit、HiAgent | AgentKit 明确 Runtime、Identity、Gateway、A2A、Session／Memory、Knowledge、Observability 与 Evaluation。[产品文档](https://docs.volcengine.com/docs/agentkit/what-is-agentkit?lang=zh) | AgentKit 文档说明云端托管；HiAgent 的完整交付文档本次无法读取，具体私有部署范围 UNKNOWN。 | 工程团队可参考其运行组件划分；需要区分火山方舟模型服务、AgentKit、HiAgent 和扣子各自职责。 |
| 百度智能云：千帆 Agent 开发平台、AgentWorks | 千帆提供 RAG、Agent、Workflow、UI Builder、搜索和多模态组件；AgentWorks 提供开源 Agent 托管、工具与 Skill 管理、观测评估。[千帆文档](https://cloud.baidu.com/doc/APPBUILDER/index.html)、[AgentWorks](https://cloud.baidu.com/product/agentworks.html) | 已确认云端服务；本次所读资料不足以确认上述产品整套本地部署的功能清单，标记 UNKNOWN。 | 同时覆盖应用开发与开源 Agent 托管，需要明确采用哪一种运行与维护模式。 |
| 华为云：智果 AgentArts | Managed Agents、代码托管运行、网关、知识与记忆、第三方 Agent 观测评估，以及低代码编排。[产品介绍](https://support.huaweicloud.com/productdesc-agentarts/agentarts_03_0002.html) | 开通文档标注公测，付费套餐需要工单咨询；服务能力和商品购买按地域区分。整套离线交付范围 UNKNOWN。[开通说明](https://support.huaweicloud.com/qs-agentarts/agentarts_04_0000.html)、[服务声明](https://www.huaweicloud.com/declaration/agentarts.html) | 华为云既有客户可重点评估身份、网络与运行服务集成，并在购买前固定地域和功能清单。 |
| 科大讯飞：星辰 Agent 平台 | Prompt、Workflow、RAG、工具、模型接入，以及 API、MCP Server、飞书等发布渠道。[平台介绍](https://www.xfyun.cn/doc/spark/Agent01-%E5%B9%B3%E5%8F%B0%E4%BB%8B%E7%BB%8D.html) | 官方 FAQ 明确支持本地化部署；商业平台和 Astron Agent 开源项目的功能对应关系需要逐项确认。[FAQ](https://www.xfyun.cn/doc/spark/Agent06-FAQ.html) | 语音交互、数字人和 RPA 相关业务可进入候选集合；需要区分模型资源、工具资源与平台费用。 |

这些平台在采购中需要提供一份可验证的组件清单：员工入口、开发平台、运行服务、知识服务、工具网关、身份服务、评估服务分别由谁交付，采用什么版本，运行在哪里，如何升级。平台名称相同也可能对应不同版本、资源额度和交付范围。

**2.2 企业业务平台与任务型 Agent**

| 企业与方案 | 已公开能力及资料 | 适合重点评估的需求 | 采购与集成问题 |
|---|---|---|---|
| 用友：BIP 企业 AI、YonWork、YonAIG | 2026-09-29 的 YonWork 介绍强调统一员工入口、任务规划、规则校验、人工审批与业务回写；官网产品中心列出 YonData、YonOnto、YonAIG、YonKnow 等产品。[YonWork](https://www.yonyou.com/subject/YonLinker/news/7090)、[产品中心](https://www.yonyou.com/products) | 财务、人力、采购、供应链等已有用友业务系统的企业。 | 需要核查现有业务版本、开放接口、权限继承、流程状态与附加产品授权；通用平台与行业应用分别报价。 |
| 金蝶：AI 苍穹、灵基 Lingee | 灵基官方页面列出多模型、企业本体与知识、Agent 开发、运行调度、治理及市场能力，并说明与金蝶 SaaS、MCP、API 的连接方式。[灵基](https://www.kingdee.com/products/lingee.html)、[AI 苍穹](https://www.kingdee.com/products/cosmic_platform.html) | 已有金蝶 ERP 或希望让 Agent 参与企业管理流程的企业。 | 灵基采用席位与资源点数的计费思路，具体版本与金额依据正式销售政策；本地部署范围 UNKNOWN。 |
| 京东：JoyAgent 与 JoyAgent-JDGenie | 官方开源仓库提供多智能体任务执行、报告及文件生成、可扩展工具与子 Agent；商业 JoyAgent 门户公开信息显示企业 Agent 管理方向。[官方仓库](https://github.com/jd-opensource/joyagent-jdgenie) | 研究、分析、报告和复杂任务成果交付。 | 商业门户正文未能完整读取，商业版部署与治理功能标记 UNKNOWN；商业版能力不能推定为开源版能力。 |

对这类方案，业务系统连接质量会直接影响收益。选型时应要求厂商使用企业授权提供的实际对象完成演示，例如读取一张采购申请、校验预算、发起审批、写入结果，并展示每个步骤使用的权限和审计记录。

用友和金蝶的价值判断需要考虑既有业务系统。已有系统中的对象定义、指标口径、权限和流程能够复用时，集成成本可能降低；第三方系统较多时，需要验证连接器对查询、写入、审批和异常处理的覆盖程度。这属于本报告的条件性判断，未经过企业环境测试。

**2.3 可以确认的近期变化**

| 时间口径 | 变化 | 对设计的影响 |
|---|---|---|
| 华为云，2026-11-04 更新动态页 | 近期功能覆盖 Managed Agents、第三方 Agent 观测、记忆与评估；功能发布表标注公测。 | 设计需要同时管理平台内编排与外部代码 Agent 的运行和质量。[来源](https://support.huaweicloud.com/wtsnew-agentarts/index.html) |
| 阿里云，2026-10-13 官方介绍 | Agent Studio 将开发、托管运行、知识记忆和评估组织为完整产品能力。 | 应用创建完成后，需要继续管理运行环境、版本和质量。[来源](https://startup.aliyun.com/info/1093766.html) |
| 腾讯云，2026-10-12 套餐公告 | 套餐区分个人开发与企业团队，企业套餐强调成员协作和管理。 | 费用比较需要纳入成员、空间、应用和资源额度。[来源](https://cloud.tencent.com/announce/detail/2476) |
| 用友，2026-09-29 官方文章 | YonWork 将任务执行与业务回写、人工审批结合。 | 工作台需要呈现任务进度、审批和业务结果。[来源](https://www.yonyou.com/subject/YonLinker/news/7090) |
| 火山引擎，2026-07-28 文档更新 | AgentKit 单独定义身份、网关、运行、记忆与评估组件。 | 平台设计需要明确每种运行职责及访问边界。[来源](https://docs.volcengine.com/docs/agentkit/what-is-agentkit?lang=zh) |

没有标注发布日期的产品页面，只能作为调研时可访问的产品说明。访问日期不代表功能发布日期；宣传文章也不能单独证明地域可用性、SLA 或生产验收结果。

**三、开源及公开源码平台**

**3.1 应用开发与工作流平台**

| 项目 | 官方资料确认的能力 | 许可证 | 企业使用需要核查的内容 |
|---|---|---|---|
| Dify | 可视化 Workflow、RAG、Agent、模型接入、应用 API 和观测集成。[README](https://github.com/langgenius/dify/blob/main/README.md) | 修改版 Apache 2.0，包含多租户与前端标识条件。[LICENSE](https://github.com/langgenius/dify/blob/main/LICENSE) | 官方将 SSO、RBAC 和企业支持列入 Enterprise 介绍。需要核实工作空间数量、授权范围与具体功能版本。 |
| Coze Studio | Agent、应用、Workflow、插件、知识库、数据库、Prompt、API 与 Chat SDK；后端 Go，前端 React／TypeScript。[README](https://github.com/coze-dev/coze-studio/blob/main/README.md) | Apache-2.0。[LICENSE](https://github.com/coze-dev/coze-studio/blob/main/LICENSE-APACHE) | 开源功能表与扣子商业服务分别核查；模型、插件与外部服务仍需要配置及授权。 |
| FastGPT | Agent Skill 编排、对话与插件工作流、双向 MCP、混合检索、重排、调用日志及应用评估。[README](https://github.com/labring/FastGPT/blob/main/README.md) | Apache 2.0 加附加条件。[LICENSE](https://github.com/labring/FastGPT/blob/main/LICENSE) | 区分社区自托管与商业版；多租户 SaaS、品牌标识及企业功能范围需要确认。 |
| MaxKB | RAG、Workflow、函数与 MCP 工具、模型接入、多模态和业务系统嵌入；提供容器部署方式。[README](https://github.com/1Panel-dev/MaxKB/blob/main/README.md) | GPLv3。[LICENSE](https://github.com/1Panel-dev/MaxKB/blob/main/LICENSE) | 官方 2026-10-22 公告要求采用 v2.10.8 LTS 或后续修复版本。组织权限、高可用、SSO 和商业交付条件需要单独确认。[安全公告](https://maxkb.cn/blog/maxkb-security-20261022) |
| BISHENG 毕昇 | 任务模式、知识空间、文件权限、Workflow 人工介入、部门用户管理和 API；文档说明部分功能属于商业版。[README](https://github.com/dataelement/bisheng/blob/main/README.md) | 主仓库 Apache-2.0。[LICENSE](https://github.com/dataelement/bisheng/blob/main/LICENSE) | 文件权限和人工处理环节值得重点验证；商业看板、桌面接入、ETL 及其他配套组件分别核查。 |
| Astron Agent | Agentic Workflow、模型管理、MCP、RPA、团队协作；官方说明支持企业部署。[README](https://github.com/iflytek/astron-agent/blob/main/README.md) | Apache-2.0。[LICENSE](https://github.com/iflytek/astron-agent/blob/main/LICENSE) | 当前 README 的 Helm 章节标注开发中；需要核查现有交付方式和高可用部署说明是否满足目标环境。 |

**3.2 知识处理与任务执行平台**

| 项目 | 能力定位 | 许可证 | 企业设计中的职责 |
|---|---|---|---|
| RAGFlow | 文档理解、知识处理、检索、引用、Agentic Retrieval，以及知识编译相关能力。[README](https://github.com/infiniflow/ragflow/blob/main/README.md) | Apache-2.0。[LICENSE](https://github.com/infiniflow/ragflow/blob/main/LICENSE) | 适合作为知识与上下文服务候选。当前 README 涉及 1.0 RC 部署路径，生产采用时应固定已验证版本及升级路径。 |
| JoyAgent-JDGenie | 多智能体规划执行、报告、代码及文件处理；仓库说明多模态知识和 DataAgent 使用独立分支。[README](https://github.com/jd-opensource/joyagent-jdgenie/blob/main/README.md) | 仓库声明 Apache-2.0。[LICENSE](https://github.com/jd-opensource/joyagent-jdgenie/blob/main/LICENSE) | 适合作为复杂任务执行和成果生成候选。组织权限、长期任务恢复、租户隔离与运维保障需要验证。 |

RAGFlow、JoyAgent-JDGenie 与通用应用开发平台存在能力重叠，但在企业设计中可以承担不同职责。是否组合应由实际需求决定：已经满足知识处理要求的平台可以直接使用自身能力；需要更复杂文档处理时，再依据验证结果选择独立知识服务。组合方案需要明确接口、权限传递和版本兼容责任。

**3.3 观测与评估项目**

| 项目 | 官方确认的功能 | 许可证与范围 | 接入注意事项 |
|---|---|---|---|
| Coze Loop | Prompt 调试与版本、评估集、评估器、实验和 Trace 观测；文档列出 Docker Compose 与 Helm 方式。[README](https://github.com/coze-dev/coze-loop/blob/main/README.md) | Apache-2.0。[LICENSE](https://github.com/coze-dev/coze-loop/blob/main/LICENSE) | 与 Coze Studio 分别核算部署、存储、模型调用及运维责任。 |
| Langfuse | OpenTelemetry 观测、Prompt 管理、评估、数据集、成本和性能指标；近期 README 另列 Beta 能力。[README](https://github.com/langfuse/langfuse/blob/main/README.md) | 核心代码 MIT；指定企业功能目录采用独立许可证。[LICENSE](https://github.com/langfuse/langfuse/blob/main/LICENSE) | 保存 Trace 前应执行敏感信息处理，并核查企业版功能范围、日志容量和保留期限。 |

**3.4 许可证对架构与商业模式的影响**

以下记录来自调研时读取的许可证文本，用于说明选型约束，不构成对具体产品交付方式的法律认定。

- Dify 将一个 workspace 作为许可证中的 tenant 定义，并对多租户环境提出书面授权条件。集团多组织、多工作空间方案需要明确授权范围。使用其前端时，标识和版权信息也有专门条件。[Dify LICENSE](https://github.com/langgenius/dify/blob/main/LICENSE)
- FastGPT 的附加条件涉及与其相似的多租户 SaaS 服务，以及控制台标识和版权信息。内部业务使用、产品嵌入和对外平台运营应分别确认。[FastGPT LICENSE](https://github.com/labring/FastGPT/blob/main/LICENSE)
- MaxKB 使用 GPLv3。对外分发修改后的软件时，应核对相应的源码与许可义务；内部运行、网络访问和软件分发需要分别判断。[MaxKB LICENSE](https://github.com/1Panel-dev/MaxKB/blob/main/LICENSE)
- Apache-2.0 或 MIT 主仓库许可证只覆盖其适用代码。插件、模型权重、字体、文档处理组件和企业扩展的条件需要另外确认。
- 自托管平台仍会产生计算、存储、模型调用、备份、监控、升级和人工维护费用。许可证费用只是总体费用的一部分。

**四、如何比较能力与交付范围**

**4.1 开源候选的重点验证方向**

| 场景要求 | 可以进入验证的候选 | 必须完成的验证 |
|---|---|---|
| 业务人员配置应用，开发人员扩展工具 | Dify、Coze Studio、FastGPT | 工作流版本、工具扩展、应用发布、权限、并发及业务系统接口。 |
| 中文企业知识库与内部助手 | MaxKB、FastGPT、BISHENG、RAGFlow | 使用实际文档测试解析、检索、引用、权限撤销和增量更新。 |
| 文档流转需要人工处理与审批 | BISHENG，以及具备对应节点的工作流平台 | 等待人工输入期间保存状态，恢复后保留原始证据与审批记录。 |
| Agent 需要执行桌面或传统系统操作 | Astron Agent 及其 RPA 相关组件 | 操作身份、目标系统权限、异常终止、执行记录和重复操作控制。 |
| 长期研究、分析与文件成果生成 | JoyAgent-JDGenie、BISHENG 任务模式 | 任务状态、运行隔离、成本限制、引用完整性和成果可编辑性。 |
| 多平台统一记录质量与费用 | Coze Loop、Langfuse | Trace 关联、敏感信息处理、评估数据隔离、费用归属和数据导出。 |

这些候选没有经过统一环境测试，表格表示适合验证的方向。最终选择应使用同一套业务输入、验收规则和费用口径。

**4.2 供应商必须填写的交付清单**

| 项目 | 需要获得的证据 |
|---|---|
| 软件范围 | 平台、Portal、运行服务、知识处理、网关、评估和插件的版本及授权。 |
| 部署范围 | 公有云、客户云账号、本地数据中心、断网环境分别支持哪些组件。 |
| 外部依赖 | 模型、Embedding、Reranker、OCR、搜索、授权校验与遥测的访问地址和数据类型。 |
| 组织与权限 | SSO、用户同步、部门、项目、数据源权限、工具授权与服务身份。 |
| 高可用与恢复 | 数据备份、任务状态、数据库恢复、执行环境重建、RTO 与 RPO。 |
| 安全修复 | 支持版本、漏洞响应期限、组件清单和升级维护责任。 |
| 数据迁移 | 文档、元数据、工作流、Prompt、评估集、工具定义、日志与会话的导出形式。 |
| 退出安排 | 授权到期后的访问、数据导出、历史日志保留与服务终止处理。 |

**五、企业 AI 中台的设计建议**

以下内容是根据调研形成的设计判断。适用前提为多个部门共用平台、业务系统继续管理交易和流程、企业希望自行控制权限及运行记录。

**5.1 使用入口、平台管理和执行服务分别承担职责**

| 组成 | 管理内容 | 关键边界 |
|---|---|---|
| 员工工作空间 | 应用发现、任务提交、进度、审批、成果、历史记录 | 使用员工身份；成果和引用仍受原数据权限约束。 |
| 应用开发工作台 | Prompt、Workflow、Agent、知识、工具、调试与评估 | 应用版本绑定模型配置、工具版本、知识版本及评估结果。 |
| 平台管理服务 | 组织、身份、策略、预算、注册目录、发布与审计 | 支持管理来自多个开发平台的应用及运行服务。 |
| Agent 执行服务 | 会话、任务状态、工具执行、隔离环境、事件、任务终止 | 根据授权使用资源；每次执行都能关联应用版本与发起者。 |
| 知识与业务上下文服务 | 文档、业务对象、指标定义、知识引用与记忆 | 在内容进入模型之前检查访问权限，保留来源与更新时间。 |
| 观测与评估服务 | Trace、业务结果、质量评估、成本、运行告警 | 统一标识与费用口径，并按敏感程度控制记录内容。 |

平台需要定义 `application_id`、`version_id`、`run_id`、`user_id`、`project_id`、`trace_id` 等关联字段。不同开发平台可以保留自身配置格式，通过适配接口接入统一身份、任务目录、费用与观测服务。

**5.2 将业务执行作为正式流程管理**

任务状态建议至少包含 `queued`、`running`、`waiting_approval`、`succeeded`、`failed`、`cancelled`。等待审批和服务重启都需要有明确处理规则。用户应能够查看已经完成的业务操作、等待事项及失败原因。

工具执行前检查发起者、Agent 身份、动作范围、目标对象和参数。审批绑定具体参数与版本；参数变化后重新判断授权。采购、支付、客户资料修改等动作应具有业务唯一标识，恢复任务时通过目标系统确认执行结果，防止重复提交。

明确的业务规则交由工作流与业务系统执行；模型承担语义理解、材料分析和候选动作生成。固定流程和自主任务分别设置验收条件、费用上限、最长运行时间及人工处理规则。

**5.3 知识权限与记忆管理需要贯穿数据生命周期**

数据接入时记录来源、所属组织、维护责任人、生效时间、敏感等级与权限。索引、检索结果、缓存和引用均需要遵守访问范围。文档更新或删除时，同步处理派生索引与缓存。引用能够指向原文位置及版本。

业务事实、用户记忆、团队知识和任务状态分别保存。每类数据明确写入依据、共享范围、更新方式与保留期限。模型生成的内容需要经过规定的审核步骤，才能成为正式企业知识。

**5.4 企业资产应具备可迁移形式**

企业应掌握应用与工具目录、业务对象定义、Prompt、评估集、连接器配置、原始知识、权限映射及审计记录。不同平台的 Workflow 格式和执行语义可能不同，迁移预算应包含重新实现与重新验证流程。

每次发布固定应用配置、依赖版本与镜像摘要。平台升级需要验证数据库迁移、工具兼容、知识索引和历史任务可查询性。对外部平台提供的模型能力，还应记录模型名称、版本标识和区域。

**六、可成立的建设路线**

| 路线 | 适用条件 | 采购或建设范围 | 企业需要承担的责任 |
|---|---|---|---|
| 云平台托管 | 企业允许相关数据进入指定云环境，希望减少运行基础设施维护 | 从百炼、ADP、AgentKit、千帆／AgentWorks、AgentArts、星辰中按现有云环境和场景选择 | 身份连接、数据权限、业务工具、评估、预算、地域和数据保存规则。 |
| 企业业务平台扩展 | 核心任务集中于已有用友或金蝶系统 | 结合 YonWork／YonAIG 或灵基与现有业务系统选型 | 业务规则、主数据质量、流程权限、第三方系统连接及应用授权。 |
| 开源平台自主部署 | 企业需要自行管理环境，并具有持续开发与运维能力 | 选择一个应用平台，依据需求增加知识或观测服务 | 部署、升级、容量、备份、执行隔离、权限、许可证和技术支持。 |
| 多运行环境统一管理 | 已有多个 AI 应用平台，部门和数据位置差异明显 | 统一员工入口、应用目录、身份、工具授权、预算与观测，接入多个运行环境 | 定义接口、事件和权限传递规则，明确各平台责任与数据迁移方式。 |

路线选择需要实际企业条件：已有 ERP／OA／CRM、身份系统、主要云环境、数据保存限制、预期业务任务、使用人数、任务并发和维护团队。当前缺少这些信息，因此没有指定唯一供应商或给出金额估算。

**七、成本与商业条件**

**7.1 统一成本公式**

年度总成本 = 平台及企业功能授权 + 计算与存储 + 模型调用或自建推理 + 知识处理与检索 + 工具及外部服务 + 日志与评估 + 集成开发 + 运维与支持 + 必要的数据迁移费用。

成功任务单位成本 = 同一时期上述相关成本 ÷ 按业务验收规则完成的任务数量。

调用失败、人工复核、重复执行和知识更新都应进入成本记录。自建推理还需要计算设备利用率、备用容量及维护投入。没有任务量、并发、上下文长度和数据规模时，报价区间标记 UNKNOWN。

**7.2 报价可比条件**

| 产品类型 | 主要计费对象 | 应要求提供的内容 |
|---|---|---|
| 云端 Agent 平台 | 套餐、成员、空间、资源点数、模型、并发或运行资源 | 点数换算、资源包含项、超额单价、最低承诺、折扣期限、税费与地域。 |
| 企业私有部署 | License、模块、组织／租户、节点、交付与维护 | 全部组件列表、升级权限、续费、扩容、国产设备适配和现场服务。 |
| 业务平台 AI 扩展 | 员工席位、AI 点数、业务模块、接口、连接器 | 现有合同包含项、附加授权、第三方系统集成及业务版本要求。 |
| 开源自主部署 | 资源、企业扩展、商业许可、维护与技术支持 | 实际需要的企业功能、交付方式、分发条件和持续维护成本。 |

腾讯 ADP 公布了套餐和资源计费结构，金蝶灵基公布席位与点数的计费思路；多数私有化项目需要询价。不同资源单位、套餐包含项和交付范围之间标记 NOT_COMPARABLE，不直接排列“最低价格”。[腾讯定价](https://adp.tencent.com/pricing/home)、[金蝶灵基](https://www.kingdee.com/products/lingee.html)

**八、统一验证方案**

验证使用企业授权的真实资料与真实业务任务。选择可以控制影响的测试环境，保留目标系统实际状态，记录任务输入、版本、执行过程、费用及业务结果。

| 验证项目 | 执行方式 | 验收证据 |
|---|---|---|
| 知识问答与引用 | 使用现行制度、历史版本和实际提问，检查回答与证据。 | 来源正确、引用可定位、版本清楚；证据不足时明确表示无法确认。 |
| 权限隔离 | 用实际不同权限身份访问同一文档与业务对象，并执行权限撤销。 | 模型输入、检索、缓存、引用和工具访问均遵守当前权限。 |
| 业务写入 | 在获准环境完成实际申请或业务对象创建。 | 参数正确、执行身份可查、审批有记录、目标系统结果一致。 |
| 长期任务 | 执行真实研究或报告任务，并在获准环境进行服务重启和人工暂停。 | 状态可查询、恢复规则明确、外部动作不会重复、成果完整。 |
| 成本限制 | 对真实任务设置次数、时间与费用限制。 | 达到限制后停止新增执行，展示状态与已产生费用。 |
| 版本升级 | 使用实际业务评估集验证模型、Prompt、插件或平台版本变化。 | 完成率、引用质量、权限、耗时与费用达到事先约定标准。 |
| 数据迁移 | 导出真实应用配置、知识资料、元数据和评估集。 | 文件可读取、字段完整、目标环境能够复用或明确迁移工作量。 |
| 高可用与恢复 | 在获准环境执行备份恢复和运行节点维护。 | 达到约定 RTO／RPO，任务、审计、权限及版本关系完整。 |

任务完成率、人工介入率、引用准确率、P95 完成时间和成功任务成本按业务类型分别统计。试验前由业务负责人明确通过条件；本报告没有实际测得这些指标，也没有预设通用于所有行业的数值。

**九、资料日期与证据限制**

所有链接均于本次调研中检索或读取。主要日期证据包括：阿里云 Agent Studio 介绍为 2026-10-13；腾讯套餐公告为 2026-10-12；YonWork 文章为 2026-09-29；AgentKit 文档标注 2026-07-28。其余未标明发布时间的页面记录为调研日访问内容。

开源项目读取了官方 README 与许可证文件，其中 Coze Studio 与 Coze Loop 核查了许可证标题及 README 声明。许可证核对使用 GitHub 文件内容，Dify 的 LICENSE 文件摘要为 `329ee302875f292fdd11e12e830562d0be9ade1c`，FastGPT 为 `03ba1a33bdb56da2655b1339d09c51ed7a9db414`。这些是文件 blob SHA，不能作为整个仓库的 commit 标识。

| 尚待确认项目 | 对选型的影响 | 所需证据 |
|---|---|---|
| 部分厂商整套私有部署与断网能力 | 影响数据保存条件和采购可行性 | 厂商版本矩阵、部署说明及获准环境验证。 |
| 企业版与公开源码的功能差异 | 影响组织权限、看板、审计和总体费用 | 明确版本的功能清单、许可证与报价。 |
| 长期任务恢复和业务动作幂等性 | 影响重复操作风险与人工处理成本 | 真实任务恢复记录和目标系统结果。 |
| 大规模知识检索与多部门权限 | 影响响应时间、准确性和信息访问 | 企业实际数据规模及权限组合的验证结果。 |
| 国产设备与基础软件适配 | 影响部署资源及维护责任 | 具体 CPU／GPU、操作系统、数据库、驱动和产品版本的适配记录。 |
| 部署价格、SLA 与供应商服务 | 影响预算和运行保障 | 正式报价、服务协议与支持范围。 |

报告中的场景建议与架构建议均为调研推断。正式选型应以具体版本、完整交付清单及上述业务验收记录为依据。
