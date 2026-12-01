# 工程目录与开发命令

## 运行版本与依赖

Python固定3.12.7，Node固定24.13.0，npm使用11系列。Python全部依赖由根目录uv.lock固定，JavaScript全部依赖由根目录package-lock.json固定。安装命令在项目根目录执行，`TMPDIR`使用项目内已经忽略的专用目录。

```bash
mkdir -p .research_work/engineering/temp
export TMPDIR="$PWD/.research_work/engineering/temp"
export UV_SYSTEM_CERTS=true
export UV_CACHE_DIR="$PWD/.research_work/uv-cache"
export npm_config_cache="$PWD/.research_work/npm-cache"
export ELECTRON_CACHE="$PWD/.research_work/electron-cache"
uv sync --frozen
npm ci
```

Vite要求Node 20.19或22.12以上，当前使用24系列。Electron主进程使用ESM，启用sandbox的preload遵循其独立模块限制。TypeScript使用与typescript-eslint声明范围兼容的5.9系列。[Vite官方说明](https://vite.dev/guide/)、[Electron官方说明](https://www.electronjs.org/docs/latest/tutorial/esm)、[typescript-eslint官方说明](https://typescript-eslint.io/users/dependency-versions/)

上传格式检查使用python-magic0.4.27及libmagic，当前macOS验证环境加载libmagic5.48。PDF使用pypdf[crypto]7.0.1，DOCX使用python-docx1.2.0，XLSX使用openpyxl3.1.5及defusedxml0.7.1，lxml、et-xmlfile和开发类型由uv.lock固定。注：下文提及的 `.research_work/verification/...` 路径均为本地验证后生成的中间产物目录，已加入 `.gitignore`，不随公开仓库提交。当前原生库版本、实际库文件摘要、项目PDF严格读取和两类Office保存重读结果见.research_work/verification/S008-C01/document-formats/functional-20261112-2/results.json。该结果验证依赖及格式消费，完整上传、来源政策和业务接收由FR31维护。[python-magic官方资料](https://pypi.org/project/python-magic/)、[pypdf官方资料](https://pypi.org/project/pypdf/)、[python-docx官方资料](https://python-docx.readthedocs.io/en/latest/user/documents.html)、[openpyxl官方资料](https://openpyxl.readthedocs.io/en/stable/tutorial.html)

Office加密识别使用msoffcrypto-tool6.1.0和olefile0.47。原116项包版本与制品元数据保持一致，实际依赖检查通过。明确SIMULATED的DOCX及XLSX经过实际加密、密码及完整性核验，解密正文摘要与原件一致，证据位于.research_work/verification/S008-C01/office-encryption/results.json。DOCX页数环境的程序、字体和配置摘要及实际渲染结果位于.research_work/verification/S008-C01/office-rendering-20261112-2/。来源政策绑定当前环境版本，生产渲染接入保持NOT_RUN。[msoffcrypto-tool官方资料](https://msoffcrypto-tool.readthedocs.io/en/latest/)

`pyproject.toml` 中的 HTTP 客户端依赖分工：`httpx2` 为主运行依赖（供 Authlib 1.9 与模型网关出站请求使用），`httpx`（配合 `httpx-sse`）保留在 `dev` 依赖组用于集成测试与 SSE 校验，修改依赖时请勿混淆两者。

## 目录与责任

| 目录 | 职责 |
|---|---|
| [services/platform/](../services/platform/) | FastAPI 领域服务、正式平台装配入口（`senly.app:create_platform_app`）、身份校验、持久执行、迁移与 OpenAPI |
| [apps/web/](../apps/web/) | React 工作台、业务路由、数据状态与 SSE 消费 |
| [apps/desktop/](../apps/desktop/) | HeySenly Electron 主进程、preload 与固定 IPC |
| [apps/browser-extension/](../apps/browser-extension/) | 浏览器扩展与 Native Messaging |
| [services/device-executor/](../services/device-executor/) | 本地受控设备执行 |
| [packages/contracts/](../packages/contracts/) | 基于共享 Schema 生成的 TypeScript 类型 |
| [tests/](../tests/) | 工程、集成、设备、安全与逐功能业务检查 |
| [deploy/](../deploy/) | 本机组合、部署检查、备份与证据归档（`deploy/real_model_adapter.py` 为 `senly.model_gateway.real_adapter` 兼容导出层） |

领域模块通过所属服务接口消费其他领域，禁止跨领域Repository写入。管理、运行、Worker和设备执行具有各自运行身份，业务状态和持久任务只由正式服务维护。

## 工程检查

```bash
uv run --frozen ruff check --select E9,B services/platform/src services/device-executor tests/engineering tests/device
uv run --frozen pyright services/platform/src/senly/app.py services/platform/src/senly/context/service.py tests/engineering/test_platform_app.py
uv run --frozen python -m pytest -q tests/engineering
uv run --frozen python -m pytest -q tests/device/test_coordinator.py tests/device/test_execution_observation.py tests/device/test_independent_stop.py tests/device/test_protocol.py
uv build --out-dir .research_work/engineering/python-dist
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```

源码格式调整使用文件编辑工具。锁文件与构建制品由包管理器和编译器维护。Python 构建制品保存在项目专用目录，JavaScript 构建制品保存在各 workspace 的 `dist/`。Web 行为测试使用 `npm run test --workspace @senly/web`。业务用例由各领域主管理，在隔离数据库中按工单目录单独运行，详细参数见[开发记录](development/index.md)。

PRD、页面及说明书的引用校验使用 `beautifulsoup4`、`Markdown` 和 `Pillow`。这些依赖可通过独立 uv 环境运行。

```bash
uv run --no-project --python 3.12.7 --with beautifulsoup4 --with Markdown --with Pillow python design/validate_prd_traceability.py
uv run --frozen python design/validate_design_documents.py
uv run --frozen python planning/validate_plan.py
```

## 真实存储连接

PostgreSQL使用18系列，事务与检索分别建立独立实例和服务角色。由ENV01提供获准开发数据库，按C03迁移版本启动正式进程。对象存储使用批准区域的S3兼容服务，开启版本保存，由ENV01提供bucket与访问身份。当前没有自行创建企业IAM、bucket或业务环境。

运行环境必须注入以下变量，秘密值不得写入版本文件或命令参数。

| 变量名 | 来源与含义 |
|---|---|
| SENLY_ENVIRONMENT_ID | ENV01登记的环境UUID |
| SENLY_DATABASE_URL | ENV01提供的SQLAlchemy PostgreSQL连接，使用postgresql+psycopg协议 |
| SENLY_OBJECT_ENDPOINT | 获准S3兼容HTTPS端点 |
| SENLY_OBJECT_REGION | 已批准区域 |
| SENLY_OBJECT_BUCKET | 已登记bucket |
| AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY / AWS_SESSION_TOKEN | 企业秘密注入或boto3受控凭据提供方 |

```bash
uv run --frozen python -m senly.preflight
```

入口读取必要配置、连接 PostgreSQL 并核验 18 系列、执行 `SELECT 1`，然后调用 S3 HeadBucket。任一条件失败会终止。完整服务还需按目标环境准备迁移及身份配置，企业真实连接验收见 ENV01。本机独立演示使用[知识案例](../README.md#运行一个知识审核案例)，逐项配置使用[启动与切换清单](operations/quickstart-and-switchover.md)。
