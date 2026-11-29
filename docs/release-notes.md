# 版本说明

## 2026-11-29 源码交付

适用提交为 `becc88e`，包含 `77620ff` 的应用、运行及管理端变更。Python 与 JavaScript 工程版本仍为 `0.1.0`。企业生产接入保持 `NOT_RUN`，独立测试准入和逐任务验收以[实施任务](../planning/implementation-tasks.md)为准。

| 范围 | 当次变化 |
|---|---|
| 本机知识示例 | 新增独立的 SIMULATED 启动入口。员工提交、独立审核人员批准后，员工可回读许可原文、来源及索引。[启动脚本](../deploy/knowledge-demo.sh) · [审核示例](../deploy/knowledge_example.py) |
| 开发与管理界面 | 项目评估页面更新路由和标签，工作流、智能体运行及多个工作台页面同步更新。[项目目录模块](../apps/web/src/features/catalog/) · [运行模块](../apps/web/src/features/runtime/) |
| 自有代码与贡献 | 增加 Apache-2.0 许可、贡献指南、第三方说明及私密安全报告入口。公开 PR 检查增加凭据扫描和 Web 构建验证。[许可](../LICENSE) · [贡献指南](../CONTRIBUTING.md) · [PR 检查](../.github/workflows/pull-request.yml) |

### 数据升级和兼容

- 当前 Alembic head 为 `0144_approval_application_title`，在 `operations.approval_application` 增加可空的 `title` 字段。其前置修订 `0143_admin_rbac` 建立管理员角色、绑定及行级安全策略。[0143](../services/platform/migrations/versions/0143_admin_rbac.py) · [0144](../services/platform/migrations/versions/0144_approval_application_title.py)
- 升级前按运维说明备份并确认目标数据库。升级后核对 `alembic current` 与 `alembic heads`，验证角色授权及原审批读取。生产变更和恢复使用同一发布版本的记录。[企业切换](operations/quickstart-and-switchover.md) · [备份与恢复](operations/engineering.md#备份及独立恢复)
- 规划文档位于 `planning/`，竞品报告与历史资料包位于 `research/`，公众号排版文件位于 `docs/publishing/wechat/`。[建设规划](../planning/大药业AI中台规划.md) · [调研资料](../research/README.md) · [公众号资料](publishing/wechat/README.md)

### 验证范围

2026-11-29 在隔离的本机 SIMULATED PostgreSQL 数据库执行知识案例，核对发布状态、原文、来源以及 17 个索引分段。FastAPI 运行时返回 OpenAPI 3.1.0，包含本机核对的会话、Run 事件和知识审核入口。原型视觉比较、企业 SSO、真实模型质量和原生设备矩阵继续按相应任务验收。[验证入口](README.md)
