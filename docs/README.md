# Senly 文档目录

## 体验产品

- [本机模拟平台](../README.md#快速体验模拟平台)和[知识审核案例](../README.md#运行一个知识审核案例)适合第一次运行 Senly。
- [产品功能说明书](Senly_产品功能说明书.html)可下载后离线阅读。[静态原型](../design/ui/new/Senly_AIplatform_v10_2026-11-08.html)可在浏览器中直接查看界面。原型源码和验证命令见[界面设计](../design/ui/README.md)。

## 开发与集成

| 要查找的内容 | 入口 |
|---|---|
| 安装、构建、测试、提交 | [工程说明](engineering.md)、[贡献指南](../CONTRIBUTING.md)、[开发规则](../AGENTS.md) |
| 系统边界、模块职责和数据流 | [概要设计](../design/HLD.md)、[详细设计索引](../design/LLD索引.md) |
| 调用接口、处理事件、了解核心数据表 | [API 与集成](api-integration.md)、[核心数据字典](data-dictionary.md) |
| 接手功能、查找实现与验证记录 | [实施任务](../planning/implementation-tasks.md)、[逐项开发记录](development/index.md) |

## 运行与故障排查

- [启动与企业环境切换](operations/quickstart-and-switchover.md)、[环境变量模板](../.env.example)。
- [知识审核与 Agent 运维](operations/knowledge-and-agent.md)、[健康检查、备份和恢复](operations/engineering.md)。
- [版本说明与数据库升级](release-notes.md)、[安全问题报告](../SECURITY.md)。

## 需求、设计与验收

| 要查找的内容 | 入口 |
|---|---|
| 业务目标、场景和需求 | [完成目标](../planning/完成目标.md)、[PRD](../design/PRD.md)、[V1.8.0 治理升级 PRD](../design/PRD-V1.8.0-治理升级.md)、[治理体验优化任务](../planning/V1.8.0-新增治理功能体验优化任务.md)、[建设规划](../planning/大药业AI中台规划.md)、[业务价值测算](../planning/业务目标与价值测算.md) |
| 架构与治理设计 | [HLD](../design/HLD.md)、[V1.2.0 治理升级 HLD](../design/HLD-V1.2.0-治理升级.md)、[LLD 索引](../design/LLD索引.md)、[V1.2.0 联合 TRB 评审](../design/TRB评审报告-V1.2.0-治理升级.md) |
| 页面、设计基线和评审 | [页面映射](../design/prd-prototype-map.csv)、[V1.8.0 页面映射](../design/prd-prototype-map-v1.8.0.csv)、[原型基线](../design/prd-prototype-baseline.json)、[截图登记](../design/ui-v10-capture.json)、[页面核查](../design/PRD-原型对齐记录.md)、[TRB 评审](../design/TRB评审报告.md) |
| 验收范围与测试 | [验收映射](../planning/验收映射.md)、[测试设计](verification/S009-test-design.md)、[开发验证](verification/S009-test-report.md)、[V1.8.0 治理升级验证](verification/S009-V07.md)、[安全验证](verification/S010-V02.md) |
| 文档与实施计划校验 | [HLD 核查](../design/HLD验证记录.md)、[LLD 核查](../design/LLD验证记录.md)、[实施计划核查](../planning/规划验证记录.md)、[文档核查（2026-11-29）](verification/S012-docs-20261129.md)、[文档核查（2026-12-08）](verification/S012-docs-20261208.md) |
| 外部来源与许可 | [研究资料](../research/README.md)、[第三方说明](../THIRD_PARTY.md) |

任务状态以[实施任务第 2 节](../planning/implementation-tasks.md#2-任务总表与实际依赖)为准。测试报告的结果适用于报告登记的代码和环境。
