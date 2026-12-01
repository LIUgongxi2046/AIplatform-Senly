# Senly

简体中文 | [English](README_EN.md)

Senly 是面向企业的 AI 中台与协同工作台，将企业知识、智能体编排、审批执行与模型计量接入同一套具备权限隔离和运行记录的平台。本仓库以医药零售作为行业示例，覆盖知识查阅、业务审批、库存处理、工作流编排与终端辅助场景。

| 你想做什么 | 使用入口 |
|---|---|
| 查企业知识、使用智能体或处理待办 | 业务工作台 |
| 把模型、工具和人工审批编排成应用，再调试运行 | 开发工作台 |
| 审核知识、管理权限、核对运行和费用 | 管理工作台 |
| 在当前桌面软件与浏览器中获取语音和步骤指导 | HeySenly 桌面助手 |

## 架构概览

```mermaid
flowchart TB
    Web["Web 三大工作台 (React / TypeScript)"] --> Gateway["FastAPI 平台服务与统一入口"]
    Desktop["HeySenly 桌面端 (Electron) / 浏览器扩展"] --> Gateway
    Desktop --> Device["本机设备执行服务 (Unix Socket / Native Messaging)"]
    Gateway --> Identity["组织身份、会话范围与 RBAC"]
    Gateway --> Knowledge["知识治理、分段索引与引用溯源"]
    Gateway --> Runtime["持久运行引擎 (Run / Step / Job / SSE)"]
    Gateway --> CP01["CP01 模型网关与 Token 计量"]
    Gateway --> CP03["CP03 工具审批与 MCP 网关"]
    Identity --> PG["PostgreSQL 18 (RLS + pgvector)"]
    Knowledge --> S3["S3 兼容对象存储"]
    Runtime --> PG
```

## 核心能力与界面预览

- **权限隔离与运行可追溯**：基于 PostgreSQL 18 行级策略（RLS）、会话范围版本与不可变审计记录，支持 Run 快照恢复与人工等待审批（FR12）。
- **知识治理与引用溯源**：文档上传、格式校验、独立审核发布，以及来源撤权向检索索引与个人成果的传播。
- **CP01 模型网关与计量**：统一代理模型调用与原生用量采集，预算预占与独立账单核对。
- **CP03 工具与 MCP 网关**：支持 Allow / Ask / Deny 策略、参数版本校验、业务唯一键去重与原结果对账。
- **HeySenly 桌面助手**：受控窗口采集、语音听写、浏览器扩展桥接与本机独立停止信号。

| 业务工作台 (`H01`) | 工作流编排 (`F02`) |
|---|---|
| ![业务工作台](design/assets/ui-v10/H01.png) | ![工作流编排](design/assets/ui-v10/F02.png) |

| 模型与计量管理 (`M01`) | HeySenly 桌面助手 (`Y01`) |
|---|---|
| ![模型与计量管理](design/assets/ui-v10/M01.png) | ![HeySenly 桌面助手](design/assets/ui-v10/Y01.png) |

## 快速体验（模拟平台）

模拟演示使用本机或容器内的模拟模型与样本数据，无需真实模型 API Key。

### 方式一：Docker Compose 一键运行

适合快速体验（不依赖本机安装 PostgreSQL 18、Python 3.12 或 Node.js 24）：

```bash
git clone https://github.com/LIUgongxi2046/AIplatform-Senly.git
cd AIplatform-Senly
docker compose up --build
```

启动完成后查看容器日志获取 `ready_at` 提示与临时账号文件路径（位于容器 `/app/.research_work/` 挂载卷内），在浏览器打开 [本机登录页](https://localhost:5199/#/L01)。可通过 `SENLY_DEMO_WEB_PORT` 调整宿主机映射端口。

### 方式二：本机源码运行

> **平台支持**：原生脚本支持 **macOS** 与 **Linux**（依赖 Bash、Unix socket 与 `fcntl`）。Windows 开发者请使用 **WSL2** 或上面的 **Docker Compose** 方式运行。

准备 Python 3.12.7、Node.js 24.13.0、npm 11.6.2、`uv`、PostgreSQL 18 命令行工具（`initdb`、`pg_ctl`、`createdb` 需在 `PATH` 中）、`libmagic`、`OpenSSL` 和 `curl`。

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

支持通过环境变量自定义演示参数：`SENLY_DEMO_WEB_PORT`（默认 `5199`）、`SENLY_DEMO_DB_PORT`（默认 `55459`）、`SENLY_DEMO_WEB_HOST`、`SENLY_DEMO_BIND_HOST` 与 `SENLY_DEMO_SOCKET_DIR`（若仓库路径较深导致 Unix socket 超过 103 字节，可指定较短的本机专用目录）。

首次启动会迁移数据库并生成演示数据。终端出现 `ready_at` 后，在浏览器打开 [本机登录页](https://localhost:5199/#/L01)，密码在脚本输出的 `test-accounts.json` 中。首次访问的证书提示和启动问题见[本机故障排查](docs/operations/knowledge-and-agent.md#常见问题)。

| 演示账号 | 登录后可以查看 |
|---|---|
| `senly.employee` | 业务工作台、培训课程和企业知识 |
| `senly.developer` | 开发工作台、示例项目和应用草稿 |
| `senly.governance` | 管理工作台、知识审核和库存异常 |

按 `Ctrl+C` 停止服务，本次运行数据保存在 `.research_work/`。手动分终端启动、桌面端联调与企业生产切换清单见[运行手册](docs/operations/quickstart-and-switchover.md)。

## 运行一个知识审核案例

1. 保持模拟平台运行，在另一个终端进入仓库根目录，执行启动脚本输出的知识审核示例命令（`deploy.knowledge_example`）。
2. 示例以员工身份提交仓库许可证，再以独立审核人员身份发布。成功时会输出 `Published / Ready`，并核对原文、来源和索引。
3. 用业务账号打开「企业知识」，可查阅《Senly 自有代码许可证》。手动操作见[知识审核手册](docs/operations/knowledge-and-agent.md#知识上报与审核)。

## 目录结构

| 目录 | 内容 |
|---|---|
| [apps/web/](apps/web/) | React 工作台页面、路由和接口调用 |
| [services/platform/](services/platform/) | FastAPI 领域服务、正式应用装配入口（`senly.app:create_platform_app`）、真实模型适配（`senly.model_gateway.real_adapter`）与 PostgreSQL 迁移 |
| [apps/desktop/](apps/desktop/) · [apps/browser-extension/](apps/browser-extension/) · [services/device-executor/](services/device-executor/) | HeySenly 桌面客户端、浏览器扩展与本机设备执行 |
| [packages/contracts/](packages/contracts/) | 基于共享 Schema 生成的 Web 接口类型 |
| [deploy/](deploy/) · [tests/](tests/) | 本机运行与部署脚本、工程和业务测试 |
| [design/](design/) · [planning/](planning/) | 完整保留的产品需求 [PRD](design/PRD.md)、架构与详细设计（[HLD](design/HLD.md)、[LLD 索引](design/LLD索引.md)）、交互原型（`design/ui/new/Senly_AIplatform_v10/`）、[产品功能说明书](docs/Senly_产品功能说明书.html)与迭代规划 |

## 路线图（Roadmap）

| 阶段 | 状态 | 内容 |
|---|---|---|
| `v0.1.0`（当前） | 已完成 SIMULATED 交付 | 全量业务域服务、288 页工作台 UI、HeySenly 桌面端、容器化演示与公开 PR CI |
| `v0.2.0`（进行中） | 已完成核心解耦与模块化整理 | 新增 `senly.app:create_platform_app` 正式装配入口、真实模型适配器入包、前端样式打包去重、纯 Python 设备测试接入 CI，以及 `tooling` / `cases` / 模型管理与终端治理超长模块整理 |
| 社区共建 | 欢迎贡献 | 企业 ERP / POS / WMS / CRM / OIDC 真实连接器、多语言文档与部署指南 |

## 参与贡献与许可

阅读[贡献指南](CONTRIBUTING.md)与[行为准则](CODE_OF_CONDUCT.md)了解检查命令与提交要求。查询架构、API、数据结构或运维手册时，从[文档目录](docs/README.md)进入。

自有代码采用 [Apache-2.0](LICENSE)。引用或分发第三方资料时请查看[第三方说明](THIRD_PARTY.md)。安全问题可通过[私密渠道](SECURITY.md)报告。
