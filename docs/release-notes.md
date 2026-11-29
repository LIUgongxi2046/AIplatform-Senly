# 版本说明

## 2026-11-29 源码交付

适用源码基线为 `efa8658`，包含本机模拟数据、管理权限及外部工具控制。Python 与 JavaScript 工程版本为 `0.1.0`。企业生产接入保持 `NOT_RUN`，独立测试准入和逐任务验收以[实施任务](../planning/implementation-tasks.md)为准。

| 范围 | 当次变化 |
|---|---|
| 本机模拟环境 | 可从空库复建三角色账号、开发项目、应用草稿及业务样本，使用本机模拟模型。知识案例支持员工提交、独立审核和发布后回读。[本机运行](../README.md#运行模拟平台) · [审核示例](../deploy/knowledge_example.py) |
| 开发与管理界面 | 项目评估页面更新路由和标签，工作流、智能体运行及多个工作台页面同步更新。[项目目录模块](../apps/web/src/features/catalog/) · [运行模块](../apps/web/src/features/runtime/) |
| 权限与工具 | 人员和角色管理检查当前组织授权，外部 REST 和 MCP 使用批准地址。Web 锁文件更新 Ajv 与 React Router。[安全验证](verification/S010-V02.md) |
| 自有代码与贡献 | 增加 Apache-2.0 许可、贡献指南、第三方说明及私密安全报告入口。公开 PR 检查增加凭据扫描和 Web 构建验证。[许可](../LICENSE) · [贡献指南](../CONTRIBUTING.md) · [PR 检查](../.github/workflows/pull-request.yml) |

### 数据升级和兼容

- 当前 Alembic head 为 `0144_approval_application_title`，在 `operations.approval_application` 增加可空的 `title` 字段。其前置修订 `0143_admin_rbac` 建立管理员角色、绑定及行级安全策略。[0143](../services/platform/migrations/versions/0143_admin_rbac.py) · [0144](../services/platform/migrations/versions/0144_approval_application_title.py)
- 升级前按运维说明备份并确认目标数据库。升级后核对 `alembic current` 与 `alembic heads`，验证角色授权及原审批读取。生产变更和恢复使用同一发布版本的记录。[企业切换](operations/quickstart-and-switchover.md) · [备份与恢复](operations/engineering.md#备份及独立恢复)

### 验证范围

本机模拟入口已通过两次空库启动和三角色样本回读。知识案例核对发布状态、原文、来源及 17 个索引分段。原型视觉比较、企业 SSO、真实模型质量和原生设备矩阵按相应任务验收。[模拟环境验证](development/S008-C08.md#可复建的模拟体验数据) · [验收入口](README.md#需求设计与验收)
