# Senly

Senly 是面向企业的 AI 工作台，将企业知识、智能体和业务工具接入同一个有权限管理和运行记录的平台。本仓库以医药零售为示例，提供知识查阅、业务审批、库存处理和工作流开发等场景。

| 你想做什么 | 使用入口 |
|---|---|
| 查企业知识、使用智能体或处理待办 | 业务工作台 |
| 把模型、工具和人工审批编排成应用，再调试运行 | 开发工作台 |
| 审核知识、管理权限、核对运行和费用 | 管理工作台 |

HeySenly 是配套桌面助手，供员工在当前软件中获得语音和步骤指导。下面的本机演示使用 Web 工作台和模拟数据。

## 运行模拟平台

准备 Python 3.12.7、Node.js 24.13.0、npm 11.6.2、`uv`、PostgreSQL 18 命令行工具、libmagic、OpenSSL 和 curl。终端需要支持 Bash 与 Unix socket，`initdb`、`pg_ctl` 和 `createdb` 需在 `PATH` 中。演示使用本机模拟模型，无需真实模型 Key。

在终端克隆仓库、安装锁定的依赖并启动服务。已克隆项目时，从仓库根目录执行 `mkdir` 开始的命令。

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

首次启动会迁移数据库并生成演示数据。终端出现 `ready_at` 后，在浏览器打开 [本机登录页](https://localhost:5199/#/L01)。密码在脚本显示的 `test-accounts.json` 中。首次访问的证书提示和启动问题见[本机故障排查](docs/operations/knowledge-and-agent.md#常见问题)。

| 演示账号 | 登录后可以查看 |
|---|---|
| `senly.employee` | 业务工作台、培训课程和企业知识 |
| `senly.developer` | 开发工作台、示例项目和应用草稿 |
| `senly.governance` | 管理工作台、知识审核和库存异常 |

脚本为每次运行创建独立的 PostgreSQL 数据库和密码。按 Ctrl+C 停止服务，本次数据保存在 `.research_work/`。启动选项、数据目录和企业环境说明见[运行手册](docs/operations/quickstart-and-switchover.md)。

## 运行一个知识审核案例

1. 保持模拟平台运行，在另一个终端进入仓库根目录，执行启动脚本显示的知识审核示例命令。
2. 示例以员工身份提交仓库许可证，再以独立审核人员身份发布。成功时会输出 `Published / Ready`，并核对原文、来源和索引。
3. 用业务账号打开「企业知识」，可查阅《Senly 自有代码许可证》。手动操作见[知识审核手册](docs/operations/knowledge-and-agent.md#知识上报与审核)。

## 开始开发

| 目录 | 内容 |
|---|---|
| [apps/web/](apps/web/) | React 工作台页面、路由和接口调用 |
| [services/platform/](services/platform/) | FastAPI 服务、业务规则和 PostgreSQL 迁移 |
| [apps/desktop/](apps/desktop/) · [apps/browser-extension/](apps/browser-extension/) · [services/device-executor/](services/device-executor/) | HeySenly 桌面客户端、浏览器扩展与本机设备执行 |
| [packages/contracts/](packages/contracts/) | 基于共享 Schema 生成的 Web 接口类型 |
| [deploy/](deploy/) · [tests/](tests/) | 本机运行与部署脚本、工程和业务测试 |

阅读[贡献指南](CONTRIBUTING.md)了解检查命令与提交要求。查询原型、架构、API、数据结构或运维手册时，从[文档目录](docs/README.md)进入。

自有代码采用 [Apache-2.0](LICENSE)。引用或分发第三方资料时请查看[第三方说明](THIRD_PARTY.md)。安全问题可通过[私密渠道](SECURITY.md)报告。
