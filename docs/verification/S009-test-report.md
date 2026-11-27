# Senly / HeySenly 测试记录（SIMULATED 范围收尾清零）

日期：2026-11-27（Asia/Shanghai）。本报告记录在当前 `SIMULATED` 授权范围内完成的第四阶段清零复验结果、本地全链路实机拉起验证结论及仍保留 `NOT_RUN` 的企业生产接入边界。用例依据 PRD V1.7.0、HLD/LLD V1.1.0 与 Senly v10 原型规范。

> [!IMPORTANT]
> 本轮全部自动化与实机拉起验证均运行于 `SIMULATED` 环境；企业生产前置条件 `ENV01`—`ENV06`、真实生产发布验证 `S009-V01`—`S009-V06` / `S010-V02` / `S011-V04`—`V05` 与视觉截图像素比对继续如实保留 `NOT_RUN`，`S008-FR16` 独立预测服务保持 `INACTIVE`。工单状态唯一来源为 [实施任务](../../planning/implementation-tasks.md)。

## 1. SIMULATED 范围总览结果

| 检查域 | 执行范围与约束 | 本轮实测结果 | 状态 |
|---|---|---|---|
| 空库迁移与受限角色 | 从零初始化 PostgreSQL 18 执行 `alembic upgrade head` 迁移至 `0142_data_product_revisions (head)`（285 表），加载全部受限数据库角色（`NOSUPERUSER NOBYPASSRLS`） | 迁移退出码 0，285 表完整创建 | `PASS` |
| 进程重启与会话范围恢复 | `tests/operations/test_simulation.py::test_simulation_resumes_original_session_and_run_after_process_exit[False-False-False-False]`（修复 `--resume` 仅在真实过期时更新 `policy_version`） | **1/1** 通过（144.44s），重启后 `/api/v1/session` 原 `current_scope` 与运行游标完整保持 | `PASS` |
| 认证与安全基线 | `tests/security --identity-store=postgres`（受限角色 `senly_c08_identity`） | **107/107** 通过（30.06s） | `PASS` |
| 运行恢复主流程（FR12） | `tests/acceptance/S008-FR12/test_run_recovery.py`（`--identity-store=postgres`） | **32/32** 通过（152.85s） | `PASS` |
| 会话与知识引用专库（FR01） | 补齐 `senly_chat_fr01:55458` 专库与 `senly_c08_identity` 权限，同步两处历史测试断言至真实权限码 `RESOURCE_ACCESS_DENIED` 与完整 `_locator_label` 格式 | **14/14** 通过（72.06s） | `PASS` |
| 受限角色领域验收全集 | 补齐 `SENLY_FR29_DATABASE_URL`、`SENLY_MODEL_SOURCE_*`、`SENLY_RUNTIME_DATABASE_URL`，修复 `ApplicationTransport` 对 `tooling.internal` 的内部路由判定及 FR08 导入字段核查用例；运行 `FR08`、`S008-FR07`、`S008-FR09`、`S008-FR11`、`S008-FR12`、`S008-FR31`（`--identity-store=postgres`） | **284/284** 通过（1768.94s，清零此前 14 项失败与 3 项错误） | `PASS` |
| 其余验收、工程、设备与存储套件 | 前序 `phase4-step5-20261127` 在同一代码基线下的 `tests/engineering`（662/662）、`tests/device`（41/41）、`tests/integration/storage`（99/99）、`tests/acceptance/S008-FR23/test_replenishment.py`（4/4，复验 FR16 返回 `service_status="INACTIVE"` 与 `409 FORECAST_SERVICE_INACTIVE`）及全领域验收其余套件（共 410 通过中扣除本轮已全量复测覆盖的受限角色子集，其余功能域均在受限/隔离测试环境下通过） | 0 失败 | `PASS` |
| 前端与桌面端构建及保真测试 | `apps/desktop`（`tsc --noEmit && tsc`）、`apps/web`（`tsc --noEmit && vite build && vite build --config vite.app.config.ts`）及 `npm --prefix apps/web test`（覆盖外壳、`employee`、`developer`、`governance`、`heysenly` 五组原型保真与交互） | 构建退出码 0；**350/350** 通过 | `PASS` |
| 本地实机全链路拉起验证 | 按 [一键启动与企业生产切换清单](../operations/quickstart-and-switchover.md) 从零初始化 PostgreSQL 18（port 55455，285 表），拉起 `deploy.simulation`（8780、`--preview-accounts`）、Web Vite（5173）、Device Executor（`.s/executor.sock`）与 HeySenly Electron 桌面端 | **6/6** 检查全部通过：未认证 401、登录 302、会话 200、FR16 `INACTIVE`、预览账号 `0600` 文件就绪、Web 200、设备 UDS 200、Electron 存活 | `PASS` |
| 规划追溯校验 | `.venv/bin/python planning/validate_plan.py` | 退出码 0，`"status": "PASS"`（59 任务、47 开发记录、39 FR、128 生产 BDD、47 UI BDD、288 页面、428 关联） | `PASS` |
| 视觉截图比对 | 按现行授权规则，不主动执行视觉比较 | — | `NOT_RUN` |
| 生产接入与企业环境验证（ENV01—ENV06） | 真实企业 OIDC/SSO、生产数据库角色、S3 KMS、真实业务系统写入（ERP/POS/WMS/CRM/OA）、正式 CP01 模型许可与财务对账、企业签名终端、生产发布门禁（`S009-V01`—`V06`/`S010-V02`/`S011-V04`—`V05`） | 等待企业前置条件输入后启动 | `NOT_RUN` |

## 2. 本轮缺陷清零说明

1. **进程重启会话范围丢失 & FR11 独立部署 403**：`deploy/simulation.py` 在 `--resume` 与 `--preview-accounts` 恢复身份时将 `valid_until < now + policy_validity` 误判为需要刷新，导致每次重启都递增 `policy_version` 使原有 `session_scope` 失效。已改为仅当 `valid_until <= now`（真实过期）时才刷新与递增版本，复验重启恢复与 FR11 独立部署用例全绿。
2. **FR09 MCP 内部路由 503**：`services/platform/src/senly/tooling/service.py` 中 `ApplicationTransport` 将 `http://tooling.internal/api/v1/mcp/store` 误走外网传输导致 `503 MCP_SERVER_UNAVAILABLE`。已新增 `_is_external_http_url()` 排除 `tooling.internal`，使内部路由正确走 ASGI 传输，用例全绿。
3. **FR08 导入字段核查 409 & FR01 专库两项过时断言**：保留知识服务 `409 KNOWLEDGE_EXTRACTION_SOURCE_CHANGED` 防伪校验，修正 `tests/acceptance/FR08/test_knowledge_lifecycle.py` 提交真实解析字段；补齐 `senly_chat_fr01` 权限并同步 `tests/acceptance/FR01/test_reference_revocation.py` 与 `test_retrieval_trace.py` 断言与当前 `IdentityService` 权限码及 `_locator_label` 章节前缀一致。
4. **本地一键启动实机顺序与目录隔离**：修正 `deploy/simulation.py` 中 `seed_domains()` 在 `--preview-accounts` 模式下须先调用 `select_seed_scope()` 再执行机会请求播种，并同步更新 [一键启动与企业生产切换清单](../operations/quickstart-and-switchover.md) 使本地库目录与 `--output` 目录分离并补充 `create_runtime_roles` 初始化步骤。

## 3. 原始验证证据位置

- 本轮收尾清零与实机拉起日志：`.research_work/verification/phase4-final-20261127/`（含 `simulation_resume.log`、`simulation_resume_final.log`、`security_pg.log`、`recovery_fr12.log`、`acceptance_fr01.log`、`acceptance_targeted.log`、`acceptance_pg_roles.log`、`local_smoke.log`）。
- 第四阶段全量构建与基础套件日志：`.research_work/verification/phase4-step5-20261127/`。
- 规划追溯机器输出：`.research_work/planning-validation/result.json`。
