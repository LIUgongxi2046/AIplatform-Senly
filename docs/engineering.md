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

上传格式检查使用python-magic0.4.27及libmagic，当前macOS验证环境加载libmagic5.48。PDF使用pypdf[crypto]7.0.1，DOCX使用python-docx1.2.0，XLSX使用openpyxl3.1.5及defusedxml0.7.1，lxml、et-xmlfile和开发类型由uv.lock固定。当前原生库版本、实际库文件摘要、项目PDF严格读取和两类Office保存重读结果见.research_work/verification/S008-C01/document-formats/functional-20261112-2/results.json。该结果验证依赖及格式消费，完整上传、来源政策和业务接收由FR31维护。[python-magic官方资料](https://pypi.org/project/python-magic/)、[pypdf官方资料](https://pypi.org/project/pypdf/)、[python-docx官方资料](https://python-docx.readthedocs.io/en/latest/user/documents.html)、[openpyxl官方资料](https://openpyxl.readthedocs.io/en/stable/tutorial.html)

Office加密识别使用msoffcrypto-tool6.1.0和olefile0.47。原116项包版本与制品元数据保持一致，实际依赖检查通过。明确SIMULATED的DOCX及XLSX经过实际加密、密码及完整性核验，解密正文摘要与原件一致，证据位于.research_work/verification/S008-C01/office-encryption/results.json。DOCX页数环境的程序、字体和配置摘要及实际渲染结果位于.research_work/verification/S008-C01/office-rendering-20261112-2/。来源政策绑定当前环境版本，生产渲染接入保持NOT_RUN。[msoffcrypto-tool官方资料](https://msoffcrypto-tool.readthedocs.io/en/latest/)

## 目录与责任

| 目录 | 当前职责及后续使用方 |
|---|---|
| services/platform/src/senly/ | Python正式模块，C02/C03/C04扩展类型、持久执行与授权 |
| apps/web/ | React库构建入口，C05建立真实路由、服务状态和页面 |
| apps/desktop/ | Electron类型与窗口安全配置，C07建立主进程、preload及IPC |
| apps/browser-extension/ | 扩展编译工程，C07建立Native Messaging及白名单 |
| services/device-executor/ | 本地执行服务责任目录，C07/FR37/FR39维护 |
| packages/contracts/ | C02维护共享接口类型，引用design/lld/shared.schema.json |
| tests/engineering/ | AC-C01工程检查，后续业务验收使用tests/acceptance/ |

领域模块通过所属服务接口消费其他领域，禁止跨领域Repository写入。管理、运行、Worker和设备执行具有各自运行身份，业务状态和持久任务只由正式服务维护。

## 工程检查

```bash
uv run --frozen ruff check services/platform tests
uv run --frozen ruff format --check services/platform tests
uv run --frozen pyright
uv run --frozen pytest
uv build --out-dir .research_work/engineering/python-dist
npm run format:check
npm run lint
npm run typecheck
npm test
npm run build
```

源码格式调整必须使用文件编辑工具。锁文件与构建制品由对应包管理器和编译器维护。Python构建制品保存在项目专用目录，JavaScript构建制品保存在各workspace的dist/。本阶段工程构建检查不包含业务或设备验收。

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

入口读取必要配置、连接PostgreSQL并核验18系列、执行SELECT 1，然后调用S3 HeadBucket。任何条件失败立即抛出错误并终止。当前没有业务演示服务，正式服务启动还需要C02/C03/C04要求的Schema、迁移与身份配置。真实连接验收依赖ENV01。
