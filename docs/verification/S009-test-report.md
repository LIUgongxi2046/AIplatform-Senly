# Senly / HeySenly 测试记录

2026-11-20，Asia/Shanghai。使用当前工作目录、Chrome 157.0.8103.79、既有本机 `SIMULATED` 预览和独立 PostgreSQL 18.4 验证实例。用例依据 PRD V1.7.0 与 Senly v10。当前发布结论为 `NO_GO`。全功能冒烟入口检查失败后，按用户要求停止执行。

| 检查 | 当前证据 | 结果 |
|---|---|---|
| 用例矩阵 | 保存后重读 128 条业务 BDD、47 条 UI BDD、288 个页面检查。FR16-A/B 停用 | 已生成 |
| 全功能冒烟入口 | Chrome 从本机预览载入实际应用页面注册表并核对 288 个批准页面。13 项功能缺少至少一个入口，共 114 个页面。25 项功能的主责入口已登记，FR16 无主责页面 | `FAIL` |
| TypeScript 类型及工程构建 | `npm run typecheck`、`npm run build` 退出 0 | `PASS` |
| Node 工程测试 | `npm test` 共 21 项，19 项通过，2 项 Schema 生成一致性失败 | `FAIL` |
| Web 定向复验 | B12、L05、X02、Y02 共 7 项，1 项通过，6 项仍失败 | `FAIL` |
| PostgreSQL 迁移 | 隔离 PostgreSQL 18.4 中执行 `alembic upgrade head`，退出 0。完整 Python 套件在停止前仍在运行 | 迁移 `PASS`，套件中断 |
| 供应商连接 | DeepSeek 和豆包模型目录均为 HTTP 200。提供合成测试输入，两家推理均为 HTTP 200，返回预期文本，分别记录 16 和 57 Token | 连接 `PASS` |
| 平台模型与账号 | Senly 平台模型配置、语音合成、三个测试账号验证及新环境的数据验收均未完成 | `NOT_RUN` |

冒烟入口缺失的功能为 FR09、FR11、FR13、FR21—FR25、FR27、FR36—FR39。入口检查记录可达范围，业务流程、状态和持久回读仍需逐项执行。完整 BDD、视觉、生产接入、RAG 评分、Agent 评测及观测窗口保持 `NOT_RUN`。工单状态见 [实施任务](../../planning/implementation-tasks.md)。

原始输出位于项目内 `.research_work/s009-20261120/`。入口冒烟对应 `smoke-entrypoints.log`，工程对应 `npm-typecheck.log`、`npm-build.log`、`npm-test.log` 与 `engineering-2/migration.json`，Web 复验对应 `web-targeted-recheck.log`，模型连接对应 `provider-completions.log`。供应商凭据保留在用户提供的受限本地文件中。
