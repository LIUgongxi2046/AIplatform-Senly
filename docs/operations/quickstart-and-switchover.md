# Senly / HeySenly 一键启动与企业生产切换清单

本文档提供当前 SIMULATED 环境的本地一键启动说明，以及面向 ENV01—ENV09 企业真实环境切换时的核查清单。项目环境变量模板位于 [环境变量示例](../../.env.example)。

## 1. 运行环境前提

| 组件 | 固定版本 / 要求 | 说明 |
|---|---|---|
| Python | 3.12.7 | 通过项目根目录 `.venv` 运行，依赖由 `uv.lock` 固定 |
| Node.js | 24.13.0 | 覆盖 Web、Electron 桌面端与浏览器扩展编译与测试 |
| PostgreSQL | 18 系列 | 本机验证启用 Unix Socket（禁用 TCP 暴露）及行级隔离与租约触发器 |
| 包管理器 | `uv` / `npm` | 所有依赖、锁文件与脚本严格从项目根目录维护 |

## 2. 本地 SIMULATED 环境

执行 `bash deploy/simulation-demo.sh` 可从空库复建模拟账号、运行与业务数据。入口使用本机 PostgreSQL Unix socket、后端回环地址和 HTTPS 端口 5199（支持通过 `SENLY_DEMO_DB_PORT`、`SENLY_DEMO_WEB_PORT`、`SENLY_DEMO_WEB_HOST`、`SENLY_DEMO_BIND_HOST` 与 `SENLY_DEMO_SOCKET_DIR` 覆盖）。脚本只向子进程传递本次配置，并禁用供应商模型配置读取。生成的账号文件、数据目录与证书保存在 `.research_work/simulation-demo.*`。后台就绪默认等待 600 秒，可通过 `SENLY_DEMO_STARTUP_TIMEOUT_SECONDS` 设置。

依赖安装、Web 构建及知识审核示例见[仓库首页](../../README.md#快速体验模拟平台)。需要逐项配置服务时按以下步骤操作。

以下命令均在项目根目录执行，临时缓存写入 `.research_work/`。

### 2.1 安装工程依赖并初始化配置

```bash
mkdir -p .research_work/engineering/temp .research_work/local-device .s
export TMPDIR="$PWD/.research_work/engineering/temp"
export TIKTOKEN_CACHE_DIR="$PWD/.research_work/tiktoken-cache"
uv sync --frozen
npm ci
test -e .env || cp .env.example .env
```

按需在 `.env` 中填入本机数据库路径及受控后端模型凭证（仅限后端读取，禁止写入前端构建物）。

### 2.1.1 V1.8.0 库存异常处置 Starter Pack

在仓库根目录运行以下命令，启动独立的 `SIMULATED` 实例。终端输出本机 URL 及私有账号文件位置。

```bash
npm run build --workspace @senly/web
bash deploy/simulation-demo.sh
```

该命令自动执行以下动作：
1. 创建独立 PostgreSQL 18 实例并迁移至 `0149_governance_wiring`（按最小权限顺序建立运行角色）。
2. 启动 `deploy/simulated_external_services.py` 提供本机 TLS Ed25519 OAuth 2.1 OBO IdP 与 JSON-RPC 2.0 Streamable HTTP MCP 服务端，并向 `deploy/simulation.py` 传入 `--tool-mcp-endpoint`、`--plugin-idp-endpoint`、`--external-ca-file`、`--plugin-idp-secret-file`、`--evaluation-worker-subject` 与 `--ontology-dispatch-worker-subject`。
3. 导入库存异常本体包 `starter-pharma-inventory`（`1.0.0`）与 Store A/B `StockBatch` 样本数据、创建并经离线评估和独立审核发布 `"SIMULATED 库存异常处置"` 应用、绑定 Harness `v1`（`Active/Passed`）与 `ENTERPRISE_MANDATORY` `PreToolUse` Hook、发布插件 `1.0.0/Published` 并建立生效安装与 OAuth 2.1 OBO 凭据绑定，版本及对象编号写入运行目录的 `domain-fixture.json`。

使用本次生成的账号登录并选择已授权组织和岗位：可在 N17—N20 查看库存异常本体包（7 种对象、6 种关系、1 个接口及 1 种动作）、安全标记、血缘图谱与动作提案，在 J09—J13 查看 Harness 修订、Hook 与双闭环评估，在 T15—T19 查看已发布插件、生效安装、MCP 基线与委托凭据，在 W02 发起员工运行测试。账号文件位于启动输出所列的私有目录。

在另一个终端设置本次启动输出的 `runtime` 目录，通过同源 HTTPS 入口验证三域官方入口与 V10 30 任务垂直样板（或使用 `.research_work/verification/S009-V07/run_v10_isolated.sh` 隔离运行）：

```bash
export SENLY_V10_RUNTIME_OUTPUT="$PWD/.research_work/simulation-demo.<启动编号>/runtime"
.venv/bin/python -m pytest -q tests/acceptance/V10-governance-upgrade/test_official_entrypoint.py tests/acceptance/V10-governance-upgrade/test_v10_vertical_slice.py
```

当前 `SIMULATED` 接收证据（V10 37/37、官方治理浏览器 16/16、安全 Suite 112/112 及三域 UX/安全复验）见 [S009-V07 独立验证](../verification/S009-V07.md) 与 [S010-V02 安全验证](../verification/S010-V02.md)。生产 `ENV01—ENV09` 和 `visual_validation` 保持 `NOT_RUN`。

### 2.2 从零初始化 PostgreSQL 18 空库并迁移

```bash
export LC_ALL=en_US.UTF-8 LANG=en_US.UTF-8
mkdir -p .s/pg-local
chmod 700 .s .s/pg-local
initdb -D .research_work/local-pgdata --username=senly_owner --auth-local=trust --auth-host=reject --encoding=UTF8 --locale=C
pg_ctl -D .research_work/local-pgdata -l .research_work/local-pg.log -o "-k '$PWD/.s/pg-local' -p 55455 -h ''" -w start
createdb --host="$PWD/.s/pg-local" --port=55455 --username=senly_owner --no-password senly_local

export SENLY_DATABASE_URL="postgresql+psycopg://senly_owner@/senly_local?host=$PWD/.s/pg-local&port=55455"
export SENLY_TEST_DATABASE_URL="$SENLY_DATABASE_URL"
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m alembic current
.venv/bin/python -c 'import os; from sqlalchemy import create_engine; from deploy.database import create_runtime_roles; e = create_engine(os.environ["SENLY_DATABASE_URL"], hide_parameters=True); create_runtime_roles(e, "senly_local"); e.dispose()'
export SENLY_IDENTITY_DATABASE_URL="postgresql+psycopg://senly_c08_identity@/senly_local?host=$PWD/.s/pg-local&port=55455"
```

执行 `.venv/bin/python -m alembic heads`，核对其唯一修订与 `alembic current` 输出一致，并确认受限运行角色具有 `NOSUPERUSER NOBYPASSRLS` 属性。当前修订见[迁移与升级说明](../release-notes.md#数据升级和兼容)。

### 2.3 启动后端平台服务、Web 前端与 HeySenly 桌面端

分别在不同终端执行，确保均已继承上述数据库连接配置与 `TIKTOKEN_CACHE_DIR`。首次启动无需预先创建 `.research_work/local-run`。恢复已有实例时使用该实例的原参数与目录，并加上 `--resume`。

```bash
# 终端 1 启动 SIMULATED 平台服务，端口为 8780
.venv/bin/python -m deploy.tokenizer --encoding cl100k_base --encoding o200k_base --output .research_work/local-tokenizer.json
.venv/bin/python -m deploy.simulation \
  --mode SIMULATED \
  --port 8780 \
  --web-origin https://localhost:5173 \
  --output .research_work/local-run \
  --preview-accounts \
  --model-verification \
  --demo-data

# 终端 2：构建并启动前端三大工作台（默认端口 5173）
npm --prefix apps/web run build
SENLY_C05_SIMULATION_OUTPUT="$PWD/.research_work/local-run" \
SENLY_C05_BACKEND_ORIGIN="http://127.0.0.1:8780" \
SENLY_C05_WEB_BUILD="$PWD/apps/web/dist/app" node deploy/web-proxy.mjs

# 终端 3：启动本地设备执行服务（Device Executor）
SENLY_NATIVE_SOCKET=".s/executor.sock" \
SENLY_NATIVE_DB=".research_work/local-device/device-executor.sqlite3" \
SENLY_NATIVE_ORIGINS='["http://127.0.0.1:8780","senly://desktop"]' \
.venv/bin/python -m senly_device.cli --replace-socket

# 终端 4：构建并启动受控 HeySenly Electron 桌面助手（420×720）
npm --prefix apps/desktop run build
SENLY_PLATFORM_ORIGIN="http://127.0.0.1:8780" \
SENLY_DESKTOP_START_HASH="#/Y01" \
SENLY_NATIVE_SOCKET=".s/executor.sock" \
npm --prefix apps/desktop run start
```

说明：若仅从本机直连已开启静态/同源托管的 8780 端口，可将 Electron 的 `SENLY_PLATFORM_ORIGIN` 指向 `http://127.0.0.1:8780`。在 macOS 首次开启窗口采集（FR35/FR36）或快捷键时，按系统提示在“系统设置 -> 隐私与安全性 -> 录屏与系统录音 / 辅助功能”中放行 Electron 运行宿主。

工具服务启动时可按批准清单重复传入 `--tool-read-endpoint` 和 `--tool-mcp-endpoint`，分别登记外部 REST GET 和 MCP Streamable HTTP 的具体 HTTPS 地址。地址使用固定主机、端口和路径，不含用户信息、查询字符串或片段。REST 调用的业务查询参数由运行时编码。服务在登记及发送前核对地址与协议，禁止重定向。企业网络仍需按批准范围限制出站流量，并核对目标域名解析和原系统权限。

人员及角色管理使用当前组织级授权。新建 SIMULATED 预览时，由启动流程显式登记内置管理员的四项人员和角色读写权限。恢复旧实例时沿用已保存的授权。需要新增权限时由当前授权负责人按人员与权限管理流程登记。

### 2.4 本地回归与前置核验命令

```bash
# 后端迁移与测试套件
.venv/bin/python -m pytest -q --identity-store=postgres tests/security
.venv/bin/python -m pytest -q tests/engineering tests/device
.venv/bin/python -m pytest -q tests/acceptance/S008-FR23/test_replenishment.py

# 前端及桌面端检查、构建与测试
npm --prefix apps/desktop run typecheck && npm --prefix apps/desktop run build
npm --prefix apps/web run typecheck && npm --prefix apps/web run build && npm --prefix apps/web test

# V1.8.0 三域治理专项（隔离 PostgreSQL 18）与原型集成核验
.venv/bin/python -m pytest -q tests/acceptance/S008-FR40 tests/acceptance/S008-FR41
SENLY_FR42_BROWSER=1 .venv/bin/python -m pytest -q tests/acceptance/S008-FR42
node design/ui/new/Senly_AIplatform_v10/tests/governance-v11-integration.cjs

# 规划与追溯核验
.venv/bin/python planning/validate_plan.py
```

若需一键串联隔离库复验安全基线与 FR40—FR42，或启动隔离 V10 与官方治理浏览器（`official-governance.browser.mjs`）巡检，可参见 `.research_work/verification/S010-V02-ux/run_s010_pg.sh` 与 `.research_work/verification/S009-V07/` 下的隔离脚本。

---

## 3. ENV01—ENV09 企业生产切换清单

以下全部企业生产切换条件当前均保持 **NOT_RUN**，须由对应企业负责人按顺序提供正式凭据、网络可达性与书面签收后再行切换，禁止绕过安全边界或复用 SIMULATED 测试数据。

| 编号 | 责任域与接入对象 | 切换前必需核验项 | 当前状态 |
|---|---|---|---|
| `ENV01` | 基础设施、IAM 与受控存储 | 1. 接入企业正式 OIDC/SSO 身份提供方与测试账号，替换 `.env` 中模拟登录入口；<br>2. 注入企业 PostgreSQL 18 生产实例与独立受限数据库角色（执行 `deploy/roles/*.sql`，禁止使用 SUPERUSER/BYPASSRLS）；<br>3. 配置批准区域的 S3 兼容 HTTPS 对象存储与 KMS/IAM 密钥，执行 `.venv/bin/python -m senly.preflight` 返回通过。 | NOT_RUN |
| `ENV02` | 企业业务系统（ERP/POS/WMS/CRM/OA/SRM/财税） | 1. 按系统登记正式读写 Schema、限流阈值、回调验签公钥与审批权威责任；<br>2. 将各领域 `Simulated*Adapter` 切换为企业真实系统适配器，验证业务唯一键去重、`CP03` Ask/Allow/Deny 守卫与原结果对账查询（`Unknown` 禁止自动重发）；<br>3. 完成至少 1 笔受控审批写单回读验收。 | NOT_RUN |
| `ENV03` | CP01 模型服务、预算与定价目录 | 1. 由企业安全与预算负责人批准正式模型端点、版本、处理区域及定价目录版本；<br>2. 仅通过受控环境变量/秘密引用向后端注入 `SENLY_REAL_MODEL_API_KEY`，核验模型网关调用凭证不出现在前端响应、Bundle 与普通日志；<br>3. 核对 Token 计量账单、预算预占与独立财务核对流程。 | NOT_RUN |
| `ENV04` | 企业知识资料与解析制品 | 1. 确认各类文档、制度与培训资料的商用许可、敏感分类与保留/删除期限；<br>2. 验证来源撤权与删除向知识索引、个人记忆及成果引用的即时传播；<br>3. 接入获准 MinerU 制品或复杂文档解析环境并固定解析器版本。 | NOT_RUN |
| `ENV05` | 受控终端与软件兼容矩阵 | 1. 固定企业目标 OS、浏览器、VDI 与安全软件兼容矩阵（Windows/macOS）；<br>2. 使用企业代码签名证书签发 HeySenly 桌面端安装包与浏览器扩展，登记设备准入校验与受控更新通道；<br>3. 在获准受控终端完成锁屏、换班、多显示器 DPI 与独立停止信号实机验收。 | NOT_RUN |
| `ENV06` | 业务验收、观测阈值与运营值班 | 1. 锁定全量 42 项功能（基线 39 项 + FR40—FR42）生产验收任务集、专业复核阈值（药师、财务、质检、法务）与运营接收账号；<br>2. 配置 OpenTelemetry 导出端点、采样白名单、告警阈值与值班备岗机制；<br>3. 开启观察窗口收集完整采用与财务价值基线（S009-V06）。 | NOT_RUN |
| `ENV07` | 外部 OAuth 2.1 / OIDC OBO 身份提供方 | 1. 对接生产外部 OAuth 2.1 / OIDC On-Behalf-Of IdP 端点并完成客户端登记与 Scope 矩阵核对；<br>2. 验证实时撤权同步、委托换票延迟与凭据零明文保存证据（对应 `S008-FR42`）。 | NOT_RUN |
| `ENV08` | 外部 MCP 服务端与漂移防线 | 1. 锁定生产外部 MCP 服务端清单、Streamable HTTP 协议版本、外联域名白名单及能力漂移重审责任人；<br>2. 完成生产基线快照采集与 `DriftBlocked` / 停用广播演练证据（对应 `S008-FR42`）。 | NOT_RUN |
| `ENV09` | 生产隔离宿主与行业真实样本 | 1. 提供生产 Linux gVisor/`runsc` 隔离宿主节点与认证镜像摘要清单（对应 `S008-C09` / `S008-FR40`）；<br>2. 在独立压测环境完成 `NFR18—NFR21` 生产压测与行业 Starter Pack 真实样本闭环（对应 `S009-V07`）。 | NOT_RUN |

## 4. FR16 停用守卫与回滚约束

1. **FR16 独立预测服务保持 INACTIVE**：`GET /api/v1/replenishment/forecast-profile` 固定返回 `service_status = "INACTIVE"`，`POST /api/v1/forecast/invoke` 及启用独立预测服务创建补货计划统一返回 `409 FORECAST_SERVICE_INACTIVE`。未经 TRB 与业务范围正式决策批准，严禁打开该开关。
2. **安全切换与回滚原则**：每次环境切换前必须保留库级物理备份与 `alembic current` 修订记录；外部写操作若出现 `Unknown` 状态或模型超时，严禁重发或回退已登记业务唯一键，仅允许通过原请求记录对账接口收敛终态。
