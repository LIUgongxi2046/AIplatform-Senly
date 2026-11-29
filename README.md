# Senly · 企业 AI 工作台

Senly 面向大药业集团。业务工作台提供智能体、企业知识和个人工作入口，开发工作台用于构建、调试和发布应用，管理工作台用于审核内容、管理资源授权及查看运行与费用。HeySenly 是桌面助手，涵盖上下文理解、语音交互、步骤指导及授权操作。

## 运行模拟平台

需要 Python 3.12.7、Node.js 24.13.0、npm 11.6.2、uv、PostgreSQL 18 的命令行工具、libmagic、OpenSSL、curl 及支持 Unix socket 的 Bash 环境。运行使用本机模拟模型，无需真实模型 Key。

```bash
git clone https://github.com/LIUgongxi2046/AIplatform-Senly.git
cd AIplatform-Senly
mkdir -p .research_work/install-temp
export TMPDIR="$PWD/.research_work/install-temp"
uv sync --frozen
ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci
npm run build --workspace @senly/web
bash deploy/simulation-demo.sh
```

脚本从空库迁移并生成 SIMULATED 业务数据，包括开发项目、应用草稿、运行、会话、知识、需求、库存、审批和培训。出现 `ready_at` 后，打开 `https://localhost:5199/#/L01`。业务、开发和管理账号分别为 `senly.employee`、`senly.developer`、`senly.governance`，密码在脚本显示的本机账号文件中。样本版本和主要对象编号见当次 `runtime/domain-fixture.json`。

每次启动创建独立目录和登录密码。Ctrl+C 停止当次服务，数据库和受限账号文件保存在 `.research_work/`。遇到 Unix socket 长度限制，可通过 `SENLY_DEMO_SOCKET_DIR` 指定较短的本机专用目录。启动配置见[运行手册](docs/operations/quickstart-and-switchover.md)。

## 运行一个知识审核案例

保持模拟平台运行，在另一终端的仓库根目录执行启动脚本显示的知识审核示例命令。

示例读取仓库的 Apache-2.0 正文，由员工提交，另一名审核人员发布，再由员工重新读取正文、来源与索引。成功时输出 `Published / Ready` 和分段数。员工可在 K16 企业知识中查阅《Senly 自有代码许可证》。服务配置、证书和权限问题见[运维手册](docs/operations/knowledge-and-agent.md)。

## 浏览静态原型

在项目根目录启动服务。

```bash
python3 -m http.server 4173 --bind 127.0.0.1 --directory design/ui/new/Senly_AIplatform_v10
```

打开 `http://127.0.0.1:4173/`，从顶栏选择业务、开发或管理工作台。经登记的 288 个 v10 页面、角色、对象与状态参数见[页面映射](design/prd-prototype-map.csv)。[单文件原型](design/ui/new/Senly_AIplatform_v10_2026-11-08.html)和[产品功能说明书](docs/Senly_产品功能说明书.html)可离线浏览。静态原型展示批准的交互设计，业务回读使用实际运行的平台。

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

## 项目目录

| 目录 | 内容 |
|---|---|
| [apps/](apps/) | Web 工作台、HeySenly Electron 客户端和浏览器扩展 |
| [services/](services/) | FastAPI 平台、Alembic 迁移、本地设备执行服务 |
| [packages/contracts/](packages/contracts/) | 生成的共享 TypeScript 类型和接口校验输入 |
| [deploy/](deploy/) · [tests/](tests/) | 本机启动、部署、备份与证据工具，以及工程、安全和业务测试 |
| [design/](design/) · [planning/](planning/) | PRD、HLD、LLD、原型、目标、实施任务和验收映射 |
| [docs/](docs/README.md) | 开发、接口、数据、运维、发布和验收文档 |
| [research/](research/README.md) | 竞品调研、资料目录、来源快照与压缩归档 |

## 开发与验收

- 安装、构建与测试见[工程说明](docs/engineering.md)和[贡献指南](CONTRIBUTING.md)。
- API、SSE、核心数据表和运维指南见[交付文档目录](docs/README.md)。
- 需求和页面范围见 [PRD V1.7.0](design/PRD.md)及[完成目标](planning/完成目标.md)。进度、准入和剩余验收以[实施任务](planning/implementation-tasks.md)为准。FR16 独立预测服务保持 `INACTIVE`，企业生产接入保持 `NOT_RUN`。

自有代码采用 [Apache-2.0](LICENSE)。第三方组件、研究资料与设计文件的使用范围见[第三方说明](THIRD_PARTY.md)。安全问题使用[私密报告渠道](SECURITY.md)。
