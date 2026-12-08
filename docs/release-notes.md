# 版本说明

## 2026-12-08 V1.8.0 治理升级、体验优化与安全加固（SIMULATED 交付）

当前源码基于 `b49f6ce` 并包含工作区 V1.8.0 三域治理升级、四项用户体验优化及 S010 安全加固实现。Python 与 JavaScript 工程版本为 `0.1.0`。全部治理功能当前在受限角色 PostgreSQL 18 与本地 `SIMULATED` 外部服务环境下验证通过；企业生产接入（`ENV01—ENV09`）与 `visual_validation` 保持 `NOT_RUN`，`S008-FR16` 独立预测服务保持 `INACTIVE`，任务状态以[实施任务](../planning/implementation-tasks.md)为准。

| 范围 | 当次具体变化与实测数据 |
|---|---|
| 三域治理能力（`S008-C09`、`FR40—FR42`） | 在 288 页基线上新增 14 页治理界面（共 302 页、42 项 FR），完成 Harness 工程治理（`J09—J13`：6 挂载点 AST Hook、OSS07 台账、轨迹回放、双闭环评估）、强类型业务本体（`N17—N20`：安全标记、血缘阻断、`ActionProposal` 暂存与 CP03 写回）与插件市场/MCP 网关（`T15—T19`：签名与注入扫描、OAuth 2.1 OBO 网关、`DriftBlocked` 重审与全域停用）。V10 官方入口（7/7）与 30 任务垂直样板（30/30）合计 37 项通过。 [S009-V07](verification/S009-V07.md) |
| 四项治理体验优化（`V1.8.0 UX`） | 1. **J09**：新增 `GET /api/v1/harness/offline-evaluations?q=...` 与 `GET /api/v1/harness/profiles/{profile_id}/binding-target`，支持评估搜索过滤与直接绑定；<br>2. **N20**：`ActionProposal` 顶部呈现 `proposal_business_summary` 业务后果与动作专属审批按钮，技术字段折叠展示，`Unknown` 态提供 **核查原单据** 只读收敛；<br>3. **T17**：新增 `GET /api/v1/plugins/emergency-disable/impact` 展示组织名与受影响安装数，切换组织时自动重置停用栏状态；<br>4. **T17→T18**：`GET /api/v1/plugins/mcp-drifts` 支持 `?installation_id=` 筛选，T18 双参数同步与多记录切换防止跨安装误操作。Web 单测（358/358）、静态原型 302 页集成检查（1440/420/375px `overflow: 0`）与官方治理 Chrome 巡检（16/16）全部通过。 |
| 安全审计与修复（`S010-UX01`—`S010-UX04`） | 完成 STRIDE 与 OWASP LLM 审计并修复 4 项确认隐患：`S010-UX01`（`/validate` 评估与目标应用读取授权校核，无权 `403 EVALUATION_SCOPE_DENIED`）、`S010-UX02`（`/proposals`、`/proposals/{key}`、`/decision`、`/query-action` 统一按权限递归将受限 `parameters` 脱敏为 `[已按权限脱敏]` 且不改动内部 `params_digest`）、`S010-UX03`（`plugins/security.py` 扩展至 `input_schema`/`output_schema` 描述字段与 `SKILL.md` 正文注入检测，命中阻断码 `TOOL_DESC_INJECTION`）、`S010-UX04`（`ontology_authorize` 收紧为非 `GET/HEAD/OPTIONS` 一律校验 Cookie CSRF）。复验 `tests/security` 112/112、`S008-FR40` 18/18、`S008-FR41` 16/16、`S008-FR42` 20/20、`V10` 37/37、官方浏览器 16/16 均通过；`npm audit --omit=dev` 0 漏洞，Gitleaks 0 新增密钥泄露。 [S010-V02 第 7 节](verification/S010-V02.md#7-v180-治理升级与体验优化安全审计及修复2026-12-08) |

### 数据升级和兼容

- 当前 Alembic head 为 [0149_governance_wiring](../services/platform/migrations/versions/0149_governance_wiring.py)，依次承接 `0145_harness_governance`、`0146_ontology_strong_typing`、`0147_plugin_mcp_gateway` 与 `0148_ontology_governance_runtime`（从 `0144` 累计新增 27 张治理物理表与 1 张只读视图 `ontology.v_legacy_0142_object_readonly`，全表启用 `FORCE ROW LEVEL SECURITY`）。
- 升级后需按 [governance-upgrade.sql](../deploy/roles/governance-upgrade.sql) 同步受限数据库角色（`senly_harness`、`senly_ontology`、`senly_plugins`、`senly_c03_runtime`、`senly_tooling`、`senly_data`、`senly_fr31_assets`），确保均保持 `NOSUPERUSER NOBYPASSRLS`，其中 `senly_harness` 仅对 `catalog.application` / `catalog.application_revision` 等拥有最小列级只读授权。空库、`0144→0149` 与 `0142→0149` 三条迁移路径实测均退出 `0`。[核心数据字典](data-dictionary.md#v180-治理升级数据表01450149)

### 验证范围（2026-12-08）

隔离受限 PostgreSQL 18 与本机 `SIMULATED` 证据保存在 `.research_work/verification/S009-V07/`、`.research_work/verification/V180-ux-opt/` 与 `.research_work/verification/S010-V02-ux/`。生产 `ENV01—ENV09`、`FR16=INACTIVE` 边界与第三方安全扫描保持 `NOT_RUN`。

---

## 2026-11-29 源码交付（历史归档）

适用源码基线为 `efa8658`，包含本机模拟数据、管理权限及外部工具控制。Python 与 JavaScript 工程版本为 `0.1.0`。企业生产接入保持 `NOT_RUN`，独立测试准入和逐任务验收以[实施任务](../planning/implementation-tasks.md)为准。

| 范围 | 当次变化 |
|---|---|
| 本机模拟环境 | 可从空库复建三角色账号、开发项目、应用草稿及业务样本，使用本机模拟模型。知识案例支持员工提交、独立审核和发布后回读。[本机运行](../README.md#快速体验模拟平台) · [审核示例](../deploy/knowledge_example.py) |
| 开发与管理界面 | 项目评估页面更新路由和标签，工作流、智能体运行及多个工作台页面同步更新。[项目目录模块](../apps/web/src/features/catalog/) · [运行模块](../apps/web/src/features/runtime/) |
| 权限与工具 | 人员和角色管理检查当前组织授权，外部 REST 和 MCP 使用批准地址。Web 锁文件更新 Ajv 与 React Router。[安全验证](verification/S010-V02.md) |
| 自有代码与贡献 | 增加 Apache-2.0 许可、贡献指南、第三方说明及私密安全报告入口。公开 PR 检查增加凭据扫描和 Web 构建验证。[许可](../LICENSE) · [贡献指南](../CONTRIBUTING.md) · [PR 检查](../.github/workflows/pull-request.yml) |

### 数据升级和兼容（2026-11-29 历史基线）

- 当前 Alembic head 为 `0144_approval_application_title`，在 `operations.approval_application` 增加可空的 `title` 字段。其前置修订 `0143_admin_rbac` 建立管理员角色、绑定及行级安全策略。[0143](../services/platform/migrations/versions/0143_admin_rbac.py) · [0144](../services/platform/migrations/versions/0144_approval_application_title.py)
- 升级前按运维说明备份并确认目标数据库。升级后核对 `alembic current` 与 `alembic heads`，验证角色授权及原审批读取。生产变更和恢复使用同一发布版本的记录。[企业切换](operations/quickstart-and-switchover.md) · [备份与恢复](operations/engineering.md#备份及独立恢复)

### 验证范围（2026-11-29 历史基线）

本机模拟入口已通过两次空库启动和三角色样本回读。知识案例核对发布状态、原文、来源及 17 个索引分段。原型视觉比较、企业 SSO、真实模型质量和原生设备矩阵按相应任务验收。[模拟环境验证](development/S008-C08.md#可复建的模拟体验数据) · [验收入口](README.md#需求设计与验收)
