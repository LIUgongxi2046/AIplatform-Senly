# Senly / HeySenly：dsh 开发交接

编制日期：2026-11-12，Asia/Shanghai。接收方使用用户所称的 dsh；具体产品、模型、运行位置及工具能力尚未确认，本文不预设其具有 Codex 专用工具。

本文提供交接入口和恢复执行依据。任务状态只在 [implementation-tasks.md](../planning/implementation-tasks.md) 维护。本文中的数量和实现说明是编制时的核查结果，续接时重新读取该任务来源及当前代码。

## 1. 当前授权和接收状态

- 项目已授权持续开发。开发工具、模型及推理设置由实际环境和任务需要确定，dsh 可读取交接后接收已有范围。
- 当前采用主窗口协调和三个dsh开发会话，全部会话归属“AI中台”项目。任务来源中的continuation.mode为AUTHORIZED_BACKLOG，实际会话编号及生效时间见实施任务第7.1节。
- 接收者在任务来源第 7、8 节登记接收范围、生效时间及唯一执行者，核验当前代码、证据和环境后继续已授权开发。
- 原聊天保持当前非运行状态，接收者统一管理文件与服务责任，防止同时写入共享内容。
- 第 10 节提供可直接发送给 dsh 的执行指令。

## 2. 工作目录与必须保留的文件

当前项目目录：`/Users/liuhaoxian/Downloads/我的/AI项目/AI中台`。

当前 Git HEAD：`2e0364623d8e1fa69d1b7bbd1f3061949fdcb7b6`。该提交不能代表当前完整实现：services、apps、deploy、tests、依赖文件及大量设计和开发记录尚未纳入 Git，README.md 和 .gitignore 也有本地修改。以当前工作目录内容为接收依据，禁止通过 Git 恢复文件或清除未跟踪文件。

| 内容 | 接收要求 |
|---|---|
| 项目源码、design、planning、docs、根配置和锁文件 | 保留用户当前文件，包括未提交及未跟踪内容；仅克隆 Git 仓库无法取得本次完整实现 |
| `.research_work/coordination/` | 保留各模块交接及请求；该目录被 Git 忽略 |
| `.research_work/verification/` | 保留原始命令、日志、results.json、输入摘要及制品回执；证据引用需要可读取 |
| `.research_work/` 下数据库及服务资料 | 本机接手保留原目录；迁移机器时按受控备份、恢复和权限检查接收，不能直接假定数据库目录可跨环境使用 |
| `.s/` | 本地 socket 目录，被 Git 忽略；启动时按当前服务配置重建 |
| `.venv/`、node_modules、dist | 属于本机环境及构建产物；其他机器按固定锁文件重新安装和构建 |
| 私有会话、TLS、数据库和签名资料 | 保留受控访问；禁止写入聊天、公开交接包、普通日志或版本库，不能直接把整个 `.research_work/` 上传外部服务 |

原完整工程验证 worktree 为 `/Users/liuhaoxian/.codex/worktrees/c08/AI中台`，用途是固定版本验证。后续开发继续使用原项目目录。必要 v7 证据已复制回原项目；复用该 worktree 前核验其内容与版本，不能将其当作当前最新源码。

## 3. 读取顺序与事实来源

1. 完整读取 [AGENTS.md](../AGENTS.md)、[完成目标](../planning/完成目标.md) 和 [实施任务](../planning/implementation-tasks.md)，重点读取任务总表、第 7 节责任与依赖、第 8 节续接。
2. 读取 [PRD](../design/PRD.md)、[HLD](../design/HLD.md)、[LLD 索引](../design/LLD索引.md)、[TRB 评审](../design/TRB评审报告.md)、[验收映射](../planning/验收映射.md) 及当前任务对应的全部章节。
3. 从 [开发记录索引](development/index.md) 进入当前 task_id 及前置任务记录，随后检查实际源码、Schema、迁移和测试。
4. 读取以下停止交接，较早的模型切换交接只作责任和环境补充；当前文件、最新停止交接及有效证据优先。

| 内容 | 本地入口 |
|---|---|
| 主窗口停止交接 | [main-handoff-20261112.md](../.research_work/coordination/main-handoff-20261112.md) |
| 资产、上传、规范和后续机会业务 | [S008-FR31-handoff-20261112.md](../.research_work/coordination/S008-FR31-handoff-20261112.md) |
| 身份与 Web 当前交接 | [model-handoff-agent-2.md](../.research_work/coordination/model-handoff-agent-2.md)、[S008-FR14-requests.md](../.research_work/coordination/S008-FR14-requests.md) |
| 模型、预算及运行当前交接 | [S008-FR07-requests.md](../.research_work/coordination/S008-FR07-requests.md)、[S008-C03-requests.md](../.research_work/coordination/S008-C03-requests.md) |
| 工程环境与实际命令说明 | [engineering.md](engineering.md)、package.json、pyproject.toml、deploy/verify.py |

原聊天编号仅用于查阅历史，不要求 dsh 能够调用聊天工具：主窗口 `01a1c632-04e8-7951-8e53-b7c58fbede98`；资产窗口 `01a1c9b4-9139-7881-b08e-6a9d6bc4fc48`；身份窗口 `01a1c9b4-ecf7-71b0-97ea-f691fa979540`；模型窗口 `01a1c9b5-6abe-72b2-b451-71cc75345ffe`。

## 4. 完整范围与当前实现

全部范围保留 8 项共享工程、39 项 FR、288 个页面、428 条页面与功能关系、128 条生产 BDD 和 47 条 UI BDD，以及相应非功能要求、准备和独立验证任务。FR16 独立服务保持 INACTIVE，其停用约束仍需验收。ENV01—ENV06 当前允许使用明确标识的 SIMULATED 身份、接口、数据、模型及设备状态；生产接入和真实业务验收保持 NOT_RUN。S009 等待全部开发完成后启动。

核查时，基础工程 C01、C02、C03、C04、C05、C07、C08 已在任务来源登记 ACCEPTED；C06 待实施。FR07、FR12、FR14、FR26、FR30、FR31 为 IN_PROGRESS，尚无完整 FR 验收通过。FR26 已有协议和开发记录，业务实现尚待继续。原型页面、Schema 数量和局部测试通过均不能证明完整功能完成。

| 业务 | 已有实现和局部证据 | 仍需完成 |
|---|---|---|
| FR07 模型与预算 | 模型登记、版本及状态守卫、列表搜索、M01/M04、计量事务、预算创建调整和独立审批、资产同事务读取 | 统一 CP01 的当前身份、ModelAccess、应用、manifest 与 JobLease 检查，实际发送组合、未知查询和取消，快照导出、完整预算审计与 HTTP、全部 13 页面 |
| FR12 运行生命周期 | 持久 Run/Step/Job、租约与 fence、等待取消、原结果、事件和部分同源页面接收 | 全部 28 个页面、完整生命周期和业务/计量来源集成及全部异常接收 |
| FR14 身份管理 | 七类目录读取、组织 Pending 创建与更新、同事务审计、当前登录关联及撤权锁、L02 和部分目录页面 | 七类资源完整管理、角色与职责分离、申请批准撤销、凭据生命周期、全部 25 页面及业务消费者 |
| FR31 资产与上传 | 发布资产读取及依赖锁，来源与 ACL，S3 上传、原对象查询，DOCX 检查及文档/解析任务同事务，XLSX 独立格式检查 | 可信登录关联同事务消费、XLSX 完整上传与解析组合、完整 Skill/Context/Artifact 业务、交付接收及全部 15 页面 |
| FR30 事项与协作 | 九类核心存储、RLS、完成条件、当前 Bearer 身份与授权下同事务写入 | 完整领域服务、HTTP、幂等并发、通知和审计、五类工作模式、页面、源系统结果及最终接收 |
| FR26 机会与证据 | 共享协议、类型、需求和验收记录 | 正式持久化、业务服务、全部页面及 FR27/FR33 等消费者接收 |

其余所有任务继续以任务总表为完整待办来源。不得因本文集中描述在途任务而省略后续知识、数据、工具、应用、经营、库存、专业领域或桌面功能。

## 5. 接手后的执行顺序

接收者按第 1 节登记责任后执行以下动作。

1. **登记接收责任。** 原Codex开发窗口保持停止，检查当前git status、文件及端口。当前用户授权主窗口协调三个dsh开发会话，分别接收规范资产与上传、身份管理与Web、模型预算与运行的原责任。主窗口继续负责共享配置、依赖、根测试、任务来源、事项领域及集成验收。共享文件、迁移编号、环境及进程继续保持唯一写入者。
2. **完成当前身份与角色权限接收。** 阅读 0024_identity_credential_locks、C04 当前授权入口及 FR14 最新字段清单，更新实际角色创建入口和相关消费者，验证当前身份、合法成功、撤权等待、撤权后拒绝及禁止字段读取。
3. **核验数据库和正式服务组合。** 当前源码包含 0024；主组合数据库停止时为 0022。检查现有实例版本，按迁移顺序升级并核验角色权限，再使用正式组合入口启动。会话与私有配置重新生成，旧 Cookie 和过期配置不能继续使用。
4. **继续 next_task_id S008-FR07。** 按任务来源推进统一 CP01 和完整预算、模型业务；前置资产或身份消费尚缺时，完成相应依赖动作，保留全部验收条件。
5. **继续其余在途任务。** 完成 FR31 上传组合及全部资产业务、FR14 管理及页面、FR12 生命周期和页面、FR30 完整业务；FR31 之后继续 FR26。按任务依赖推进 C06 和其余所有 FR。
6. **按有效输入接收结果。** 修改期间执行相关行为、类型和消费者检查，交接时完成全部必需验证；全部开发完成后进入 S009 及其他适用独立验证，生产条件未具备的部分继续 NOT_RUN。

### 当前必须处理的具体事项

- `require_current_authorization(..., restricted_locks=True)` 要求提供 C04.authenticate 返回的 AuthenticatedIdentity。调用方不能仅提供客户端声明的主体或自行拼装有效身份。
- 业务角色需要 identity.principal、external_identity、membership、resource_grant 的 SELECT；identity.session 仅接收 environment_id、session_digest、principal_id、authentication_version、expires_at、revoked_at；identity.revoked_token 仅接收 environment_id、issuer、token_digest。准确范围以当前实现和 FR14 请求记录为准。
- 四个受控函数为 identity.lock_principal、lock_external_identity、lock_session、lock_token_revocation；需要明确 EXECUTE 授权。执行 revoke_token 的身份角色也需要相应令牌锁权限。
- `deploy/roles/fr30-cases.sql`已经收窄为session六列及revoked_token三列，实际csrf_digest和完整session读取拒绝、合法认证及事项写入通过当前26项核心检查，证据为S008-FR30/storage-20261112-5/results.json。其他领域角色按各自实际消费者接收。
- C08 的 create_runtime_roles 及 `deploy/database.py` 按当前迁移和角色权限接收；FR31 需要在上传事务消费同一可信身份及当前锁。0022 的服务组合证据不证明 0024 行为已经生效。
- FR31 的 XLSX HTTP、对象服务和解析事务组合尚待实际执行；不能把独立格式检查写成上传完整验收通过。
- 模型目录中的 SIMULATED 对象保持 Draft、verification_state=NOT_RUN、active_configuration=null。相关引用尚不能作为模型启用和实际发送的依据。
- 模型固定分页与导出还需要完整版本历史、服务端签名快照、当前权限复验和受控结果读取，不能按应用时间猜测原集合。

## 6. 环境与进程恢复

| 对象 | 停止交接记录 | 恢复检查 |
|---|---|---|
| 主后端 | 8768 已停止 | 当前配置、Schema、角色、迁移和真实 HTTP 消费 |
| Web 同源服务 | 5178 已停止，入口 tests/web/runtime-server.mjs | 当前后端及私有配置，L02、主体切换和当前页面接口 |
| 主数据库 | 55438，socket `.s/pg-c03`，数据库 senly_c03_fresh，停止时 0022 | 保留 `.research_work/postgres-c03/data`，检查后升级；TCP 保持关闭 |
| 模型与运行数据库 | 55439，socket `.s/pg-fr12`，已停止 | 当前角色、0024 及实际消费者；具体启动资料见 C03 请求记录 |
| 身份数据库 | 55441，socket `.s/pg-fr14`，已停止 | 停止记录为 0024；检查文件、权限及当前实例事实 |
| 资产数据库 | 55442，socket `.s/pg-fr31`，已停止 | 已有数据、来源政策、当前身份权限及上传组合 |
| S3 模拟服务 | 已停止 | 原配置、存储目录、HTTPS、PUT/GET/HEAD 和持久回读 |

上表来自停止交接，恢复前重新查询实际进程与端口。旧 PID 不能作为当前终止对象。已有数据库不得再次执行只适用于新目录的初始化脚本。

环境版本为 Python 3.12.7、Node 24.13.0、npm >=11.6.2 且 <12、PostgreSQL 18 系列。依赖以 uv.lock 和 package-lock.json 为准。现有本机环境可核验后复用；跨机器接收需要重新安装，并执行实际原生库和制品消费检查。

Office 格式依赖 libmagic、pypdf、python-docx、openpyxl、msoffcrypto-tool 等锁定库。SIMULATED 渲染使用已登记的 LibreOfficeDev 26.8.0.0.alpha0、字体及 sandbox-exec 网络禁止配置。XLSX 页数按固定 Calc 打印分页且 SinglePageSheets=false，尊重工作簿打印设置。更换 OS、渲染程序或字体后必须重新核验来源政策和证据，不能默认跨平台等价。

## 7. 命令和验证入口

以下命令供接收后使用，本次文档整理没有执行安装、迁移、服务启动或测试。

```bash
cd '/Users/liuhaoxian/Downloads/我的/AI项目/AI中台'
git status --short
mkdir -p .research_work/engineering/temp
export TMPDIR="$PWD/.research_work/engineering/temp"
export UV_SYSTEM_CERTS=true
export UV_CACHE_DIR="$PWD/.research_work/uv-cache"
export npm_config_cache="$PWD/.research_work/npm-cache"
export ELECTRON_CACHE="$PWD/.research_work/electron-cache"
```

确实需要重建环境时，按锁定输入执行 `uv sync --frozen` 与 `npm ci`。源码、配置和依赖版本固定后再开启验证批次。

| 检查类别 | 当前入口与注意事项 |
|---|---|
| Python 静态检查 | uv run --frozen ruff check、ruff format --check；范围覆盖实际改动与使用方，格式修改使用文件编辑工具；严格类型入口 uv run --frozen pyright |
| Web 工程 | 根 package.json 提供 npm run typecheck、npm run lint、npm run format:check、npm test、npm run build |
| 完整工程 | deploy/verify.py；最近通过批次命令为 uv run --frozen python -m deploy.verify --output .research_work/verification/S008-C08/fixed-input-20261112-v7 --data-version SIMULATED-C08-20261112-v7。该路径仅标识历史证据，重新执行必须使用新的批次目录和版本 |
| 业务测试 | 按任务记录及实际 tests/acceptance、tests/integration、tests/web 入口运行；绑定正确数据库、身份、当前配置及前置服务 |
| 迁移与角色 | 先读取 alembic.ini、迁移及 deploy/database.py，确认目标实例后执行对应任务已验证的命令，不对未核验的默认数据库直接升级 |

`uv run --frozen pytest` 默认 testpaths 仅为 tests/engineering、tests/security、tests/device，不能代表全部集成与业务检查。`npm test` 默认运行 tests/engineering/*.test.mjs，同样不代表完整 Web 行为验收。任务计划第 8 节包含命令约定，接收者必须核对当前实际脚本，不能假定所有 test:e2e、设备或评估命令已经建立。

运行记录必须包含 task_id、acceptance_id、代码及环境版本、模型/数据/配置身份、实际开始结束时间、退出码、断言、原始输出及消费者接收。通过证据只有在输入、环境及使用关系有效时才可复用；STALE 和 NOT_RUN 保留原含义。

## 8. 可定位的证据

以下路径均相对项目根目录；计数仅用于定位已完成检查，不代表完整业务验收。本次整理核查记录及路径，没有重新运行业务测试。

| 对象 | 证据入口及适用范围 |
|---|---|
| C08 固定完整工程 | `.research_work/verification/S008-C08/fixed-input-20261112-v7/`；1881 份输入，Python 753 项及工程、制品消费、独立数据库、健康、备份、签名检查通过；只适用于该固定版本 |
| C08 正式服务组合 | `.research_work/verification/S008-C08/composition-20261112-5/results.json`；四项命令及模型目录、详情、身份切换实际 HTTP 检查；后续身份增量需复验 |
| C07 基础 | `.research_work/verification/S008-C07/current-20261112-2/results.json` 及同任务 foundation-reception-current.json；整批 STALE 与适用输入接收分别核验 |
| C04 当前可信身份 | `.research_work/verification/S008-C04/authenticated-0024-current.log`、authenticated-directory-0024.log；10 项可信登录关联检查及 89 项原身份/目录回归 |
| C03 凭据锁 | `.research_work/verification/S008-FR12/credential-lock-fresh-final.log`；0024 受限权限、会话及令牌撤销事务等待 |
| FR07 当前搜索与预算 | `.research_work/verification/S008-FR07/model-search-verified.log`、budget-decision-v4.log；统一 CP01、完整导出与完整 HTTP/页面继续未完成 |
| FR30 核心 | `.research_work/verification/S008-FR30/storage-20261112-3/results.json`；25 项核心检查及工程检查，不包含全部领域业务和最小列权限断言 |
| FR31 上传与原结果 | `.research_work/verification/S008-FR31/content-migration-20261112-16/results.json`；两种身份模式各 4 项，后续可信身份接收及 XLSX 组合另行验证 |
| FR31 Office 独立检查 | `.research_work/verification/S008-FR31/office-inspection-20261112-4/results.json`、xlsx-inspection-20261112-5/results.json |
| C02 搜索导出规范 | `.research_work/verification/S008-C02/model-export-20261112-2/results.json`；规范、类型和消费者检查，实际业务由 FR07 验收 |

## 9. 持续执行要求

- 每次处理稳定 task_id，使用唯一 development_record；任务状态只修改 planning/implementation-tasks.md，索引只作检索。
- 修改文件只用文件编辑工具；禁用程序批量改写代码、Git 恢复、系统临时目录、主动视觉操作和未经授权的提交、推送、发布。
- 用户已授权明确 SIMULATED 环境，通过正式接口执行真实数据库、对象和服务行为；禁止伪造成功结果或为了通过检查降低预期。
- 完整保留正常、失败、取消、未知、等待、重复、撤权和恢复。错误按项目 fast-fail 要求传播，外部写入不能增加隐含重试。
- 不重新编写已有成熟格式解析器；直接 import 必需依赖，不使用 try-except import 或 fallback。
- 一次只由明确执行者修改共享文件、环境或进程。重复失败需要检查原因及输入，不重复执行无变化的完整工程批次。
- 每批报告新增可操作功能、有效验收、未完成内容、阻塞和证据；无法运行时记录真实原因，不要求用户代替执行已经能够运行的测试。
- 保留用户完整语言和行为规则；本文不替代 AGENTS.md。

## 10. 用户可发送给 dsh 的启动指令

以下文本可直接交给接收者执行。

> 请接手 `/Users/liuhaoxian/Downloads/我的/AI项目/AI中台` 的 Senly / HeySenly 开发。完整读取 `docs/dsh开发交接.md`、`AGENTS.md` 和任务来源及其必需上下文，按当前可用工具、模型及推理设置继续已授权开发。核验现有进程状态和环境，统一接收文件与服务责任。
>
> 按实施任务第7.1节登记的三个dsh会话责任接收所属范围，由主窗口协调共享文件、依赖和集成。保留全部现有源码、未提交文件、设计、39项FR、288页面和验收条件。环境继续使用已授权的SIMULATED接口、身份和数据，生产接入保持NOT_RUN，FR16独立服务保持INACTIVE。
>
> 根据所属责任完成0024身份与最小权限的消费者接收、数据库和正式服务组合核验，继续next_task_id S008-FR07及必要依赖，按任务来源推进全部未完成开发。S009等待全部开发完成。原Codex开发窗口保持停止，当前使用已经登记的三个dsh会话，新增会话及委派由主窗口依据用户授权安排。提交、推送及发布按对应明确授权执行。每批执行必要验证，保存可复查证据和完整未完成内容，持续推进已授权范围。
