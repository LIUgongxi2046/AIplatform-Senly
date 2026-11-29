# Senly 文档目录

| 使用场景 | 入口 | 维护依据 |
|---|---|---|
| 体验产品与了解角色 | [运行模拟平台](../README.md#运行模拟平台)、[知识审核案例](../README.md#运行一个知识审核案例)、[产品功能说明书](Senly_产品功能说明书.html)、[原型设计](../design/ui/README.md) | PRD、页面映射及本机演示 |
| 查看目标与页面范围 | [完成目标](../planning/完成目标.md)、[建设规划](../planning/大药业AI中台规划.md)、[PRD](../design/PRD.md)、[页面映射](../design/prd-prototype-map.csv)、[页面核对](../design/PRD-原型对齐记录.md) | FR01—FR39、页面编号、批准原型 |
| 理解架构与业务规则 | [HLD](../design/HLD.md)、[详细设计](../design/LLD索引.md)、[TRB 评审](../design/TRB评审报告.md) | 架构决定、设计 Schema、组件职责 |
| 开发与接手实施 | [开发规则](../AGENTS.md)、[工程说明](engineering.md)、[开发记录](development/index.md)、[11 月 12 日交接资料](dsh开发交接.md) | 源码、锁文件、逐任务记录 |
| 对接接口与理解数据 | [API 与集成](api-integration.md)、[核心数据字典](data-dictionary.md) | FastAPI 路由、OpenAPI、Alembic 迁移、Pydantic 模型 |
| 配置、运行与故障处理 | [启动及企业切换](operations/quickstart-and-switchover.md)、[工程运维](operations/engineering.md)、[知识审核与 Agent 运维](operations/knowledge-and-agent.md)、[环境变量模板](../.env.example) | 启动、备份与监控配置、角色及运行回执 |
| 查询进度、验收与版本 | [实施任务](../planning/implementation-tasks.md)、[验收映射](../planning/验收映射.md)、[测试设计](verification/S009-test-design.md)、[开发验证记录](verification/S009-test-report.md)、[文档核查](verification/S012-docs-20261129.md)、[版本说明](release-notes.md) | 任务总表、固定版本的测试证据及 Git |
| 查询第三方材料 | [研究资料目录](../research/README.md)、[第三方说明](../THIRD_PARTY.md) | 来源清单、文件摘要及各资料许可 |
| 维护公众号资料 | [公众号排版文件和工具](publishing/wechat/README.md) | 无侧栏说明书、草稿素材和发布工具 |

## 设计与核查资料

- [PRD 与原型基线](../design/prd-prototype-baseline.json)、[页面截图登记](../design/ui-v10-capture.json)
- [HLD 核查](../design/HLD验证记录.md)、[LLD 核查](../design/LLD验证记录.md)、[实施计划核查](../planning/规划验证记录.md)
- [业务目标与价值测算](../planning/业务目标与价值测算.md)

任务状态统一查阅实施任务第 2 节。第 3.2、3.3、7、8 节记录继续验收的顺序、已有证据、未完成断言及运行入口。变更验收依据时更新对应任务的独立开发记录。验证目录中的历史报告适用于其中登记的代码与环境。

接口、数据和运维文档核实日期为 2026-11-29，适用源码基线为 `becc88e`。对应工程与业务验收状态查阅实施任务和当次回执。
