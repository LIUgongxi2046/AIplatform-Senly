# Senly · 企业 AI 工作台

Senly面向大药业集团，按业务、开发、管理三个工作台组织智能体、个人工作、知识、开发项目、资源授权、运行与费用。HeySenly提供当前软件中的上下文理解、语音交互、步骤指导及授权操作设计。

## 运行一个知识审核案例

从公开仓库克隆代码。Web 案例使用 Python 3.12.7、Node.js 24.13.0、npm 11.6.2、uv、PostgreSQL 18 的命令行工具及 libmagic。请在支持 Bash 与 Unix socket 的本机环境中运行。

```bash
git clone https://github.com/LIUgongxi2046/AIplatform-Senly.git
cd AIplatform-Senly
mkdir -p .research_work/install-temp
export TMPDIR="$PWD/.research_work/install-temp"
uv sync --frozen
ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci
npm run build --workspace @senly/web
bash deploy/knowledge-demo.sh
```

脚本在独立 PostgreSQL 数据库中运行 SIMULATED 平台，并显示本机 HTTPS 入口、受限账号文件的位置和本次示例命令。保持该终端运行，在另一个终端进入同一仓库，使用启动时显示的实际命令。若仓库路径超过 PostgreSQL 的 Unix socket 路径限制，可通过环境变量 `SENLY_DEMO_SOCKET_DIR` 指定本机较短的专用目录。

```bash
.venv/bin/python -m deploy.knowledge_example .research_work/knowledge-demo.XXXXXX/runtime
```

示例读取本仓库的 Apache-2.0 正文，由员工提交知识，使用另一名审核人员的身份发布，随后以员工身份重新读取正文、来源与索引。成功时输出 `Published / Ready` 和分段数。在本机 Web 入口登录后，可从“企业知识”查看《Senly 自有代码许可证》。每次启动创建独立数据目录，Ctrl+C 结束本次服务。数据库和本机账号文件保存在本次运行目录中。

| 体验内容 | 使用入口 | 验证范围 |
|---|---|---|
| 员工提交知识、管理员审核、员工查阅 | 上述案例，K16 企业知识、K20 企业知识审核 | 本机 SIMULATED 身份、数据库及正式知识接口 |
| 浏览业务、开发、管理工作台与 HeySenly 交互设计 | 下文的静态原型与产品说明书 | 交互设计与页面覆盖 |
| 运行记录、人工审批、模型用量及桌面操作 | [实施任务](planning/implementation-tasks.md)中相应功能及验收证据 | 各项按已记录环境核查，企业生产接入为 NOT_RUN |

自有代码采用 [Apache-2.0](LICENSE)。第三方组件、研究资料和文档的使用范围见[第三方说明](THIRD_PARTY.md)。参与开发请阅读[贡献指南](CONTRIBUTING.md)，安全问题请使用[私密报告入口](SECURITY.md)。

## 当前入口

| 内容 | 文件 |
|---|---|
| 产品功能说明书 | [HTML说明书](docs/Senly_产品功能说明书.html) |
| 产品需求 | [PRD V1.7.0](design/PRD.md) |
| 架构设计 | [HLD与ADR](design/HLD.md) · [设计验证记录](design/HLD验证记录.md) |
| 详细设计 | [数据、后端、Agent、前端与终端LLD](design/LLD索引.md) · [验证记录](design/LLD验证记录.md) |
| 架构评审 | [TRB文档与架构评审](design/TRB评审报告.md) |
| 完成目标与实施任务 | [完成目标](planning/完成目标.md) · [59项任务](planning/implementation-tasks.md) · [验收映射](planning/验收映射.md) · [规划验证](planning/规划验证记录.md) |
| 开发规则与记录 | [AGENTS.md](AGENTS.md) · [逐任务开发记录索引](docs/development/index.md) |
| 新版UI | [Senly v10源码入口](design/ui/new/Senly_AIplatform_v10/index.html) |
| 单文件UI | [Senly v10 HTML](design/ui/new/Senly_AIplatform_v10_2026-11-08.html) |
| 页面、角色与截图 | [截图记录](design/ui-v10-capture.json) |
| 页面与需求 | [逐页对应清单](design/prd-prototype-map.csv) |
| 版本与校验值 | [当前基线](design/prd-prototype-baseline.json) |
| 当前核查记录 | [PRD页面核对记录](design/PRD-原型对齐记录.md) |
| 设计资料 | [UI资料入口](design/ui/README.md) |
| 建设规划 | [大药业AI中台规划](大药业AI中台规划.md) |
| 业务目标 | [业务目标与价值测算](planning/业务目标与价值测算.md) |
| 研究资料 | [竞品比较](competitive-benchmark.md) · [资料目录](research/) |
| 部署与切换 | [环境变量模板](.env.example) · [一键启动与企业生产切换清单](docs/operations/quickstart-and-switchover.md) |

## 浏览静态原型

在项目根目录启动服务。

```bash
python3 -m http.server 4173 --bind 127.0.0.1 --directory design/ui/new/Senly_AIplatform_v10
```

打开本机地址 `http://127.0.0.1:4173/`。顶栏可选择业务、开发或管理工作台，详情页面使用对象、版本和环境参数定位。[产品功能说明书](docs/Senly_产品功能说明书.html)可从本地直接打开。

单文件UI可直接使用浏览器打开。说明书内嵌78张页面截图和9张架构与流程图，可使用单个HTML文件离线阅读，提供目录、图片放大、原始尺寸及打印功能。

## 页面与功能

当前v10包含288个登记页面和34个目录分类。PRD保留FR01—FR39，FR16记录独立预测服务的当前停用范围。288个页面通过428条关系关联主责与协同功能。

PRD第8章的39个功能章节均插入对应截图，共439处截图引用。截图目录包含288个页面和7个补充场景，覆盖三角色首页、客户端下载面板及四个软件指导窗口。产品说明书的27个功能小节使用78张页面截图，并保留9张架构与流程图。

| 入口 | 内容 |
|---|---|
| H01 | 业务、开发、管理工作台 |
| A01 | 智能体中心 |
| D01 | 开发项目 |
| K01 / K16 / K20 | 本人知识、企业知识、管理审核 |
| T11—T14 | 接口目录、详情、文档及访问授权 |
| M12 | 模型调用授权 |
| J01—J08 | 项目测试、实验、报告、比较与复核 |
| R01 / R09 | 技术运行目录及项目运行详情 |
| B01 / B28 / B25 | 需求管理、场景建设及逐项验收 |
| U08 / U09 | 员工使用排名与明细 |
| Y01 / Y22 / Y23 | HeySenly、管理记录及会话详情 |

## 文档与界面核查

需要Python 3以及 `beautifulsoup4`、`Markdown` 和 `Pillow`。

```bash
python3 design/validate_prd_traceability.py
```

检查包含页面与FR覆盖、128条业务BDD、源码校验值、295张截图、PRD截图引用及说明书图片链接。截图、页面交互及文档检查分别记录。企业系统、正式模型、原生客户端安装、真实语音及业务结果按对应PRD验收。

企业名称统一为大药业集团，产品名称为Senly和HeySenly。页面变化同步维护PRD、逐页清单、截图记录、基线和说明书。
