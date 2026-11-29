# API 与集成指南

## OpenAPI 与事件

FastAPI 后端在自身 HTTP 监听地址提供 `/openapi.json` 和 `/docs`。以启动日志中的 `backend_origin` 获取当前进程生成的规范。预览 Web 入口只代理业务 API 与指定本机认证路径，因此从后端地址读取规范。

| 内容 | 机器规范 | 服务器入口 |
|---|---|---|
| 会话、登录、岗位范围、登出 | [Core OpenAPI 3.1](../services/platform/openapi/core.openapi.json) | [identity/application.py](../services/platform/src/senly/identity/application.py) |
| Run、快照、流程决定、SSE | [Runs OpenAPI 3.1](../services/platform/openapi/runs.openapi.json)、[共享事件 Schema](../design/lld/shared.schema.json) | [runtime/api.py](../services/platform/src/senly/runtime/api.py) |
| 模型验证人工复核 | [Model Verification OpenAPI 3.1](../services/platform/openapi/model-verification.openapi.json) | [model_gateway](../services/platform/src/senly/model_gateway/) |
| 知识、目录、授权、计量等 | [资源描述](../services/platform/openapi/)、[领域 Schema](../design/LLD索引.md) | [正式平台路由](../services/platform/src/senly/) |

`*.resources.json` 提供项目生成工具的领域描述。使用当前进程的 OpenAPI 查看已登记的路由和请求类型。FastAPI 自动生成的 Run 事件响应标注为 `application/json`，客户端应使用 Runs OpenAPI 中的 `text/event-stream` 及共享事件 Schema 处理该端点。写入权限和错误处理依据对应路由。

## 浏览器与服务身份

1. 浏览器从 `GET /api/v1/auth/login` 开始，完成身份提供方回调后通过 `GET /api/v1/session` 读取会话。尚未选定工作范围时，使用 `POST /api/v1/session/scope` 提交当前环境、组织、任职、岗位、用途及版本。
2. 浏览器写请求携带会话 Cookie、当前页面 `Origin`，并把同会话的 `senly_csrf` 值送入 `X-CSRF-Token`。具体写接口声明 `Idempotency-Key` 时，重读同一业务请求沿用原键和原输入。
3. 服务身份使用受控入口提供的 Bearer 令牌，调用方具备登记的作用范围与授权。从响应读取错误 `code`、`request_id` 和 `recovery_action`。收到认证、权限或版本错误时，核对当前会话与目标记录后按响应指示处理。

## 知识审核示例

从同一个 SIMULATED HTTPS 入口建立两个独立会话，分别由员工和审核人员操作。下表路径均以 `/api/v1/knowledge` 开头。

| 角色 | 请求 | 成功结果及后续读取 |
|---|---|---|
| 员工 | `POST /documents` | HTTP 201。保存个人知识草稿，读取 `doc_id`、`doc_version` |
| 员工 | `POST /documents/{id}/submit` | HTTP 202。按原版本提交，读取 `submission_id`、`snapshot_version` |
| 审核人员 | `POST /submissions/{id}/review` | HTTP 200。审批请求携带 `snapshot_version`、决定、理由和证据引用。批准后示例读取 `published_doc_id` |
| 员工 | `GET /documents/{id}`、`GET /documents/{id}/index` | HTTP 200。按发布后的知识编号回读正文、来源、发布状态及索引清单 |

写操作的幂等键长度为 1—128。回读请求依据当前权限处理。可执行示例和处理方式见[知识审核脚本](../deploy/knowledge_example.py)与[运维手册](operations/knowledge-and-agent.md)。

## Run、SSE 与 Webhook

- `POST /api/v1/runs` 返回 HTTP 202 和原 Run 的 `run_id`、`cursor`。客户端通过 `GET /api/v1/runs/{run_id}/snapshot` 读取现状，再用 `GET /api/v1/runs/{run_id}/events` 订阅 `text/event-stream`。
- 恢复事件时可传服务端发出的 `cursor` 或事件标识对应的 `Last-Event-ID`。同时发送时两者须指向同一位置。位置过期时根据错误回读快照。人工决定使用原 Run 和 Wait 资源，按同一 `run_id` 核对后续状态及结果。
- 入站签名事件使用 `POST /api/v1/triggers/{trigger_id}/events`，GitHub Push 有独立的 `/github` 入口。发布方配置、签名凭证引用、身份、验签和原回执读取见[工程运维中的触发器说明](operations/engineering.md)。
