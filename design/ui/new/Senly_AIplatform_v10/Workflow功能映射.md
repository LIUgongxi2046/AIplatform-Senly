# Workflow 功能与页面映射

基准日期：2026-11-08。范围依据 Dify 官方 Workflow 文档及 main 分支的节点类型定义。当前交付为 HTML 交互界面，节点调试展示获准的业务示例；没有嵌入 Dify 执行服务。

| 能力 | 页面 | 当前交互 |
|---|---|---|
| Workflow / Chatflow | F02 | 切换应用类型、保存草稿 |
| 串行、并行与分支 | F02 | 节点连接、条件标签、下游管理、移除连接 |
| 节点库 | F02 | 29 种节点，按分类与关键词查找，增加、复制、删除 |
| 节点配置 | F02 | 各节点独立字段、变量引用、凭证引用、输出定义 |
| 循环与迭代 | F02 | 输入数组、并发、结束条件、最大次数、所属容器与输出 |
| 画布操作 | F02 | 拖动节点、连接、撤销、重做、缩放、适应、节点导航和注释 |
| 错误处理 | F02 | 终止、默认输出、异常分支、重试与超时配置 |
| 调试 | F02、F10 | 当前节点及全流程入口、连接检查、输入输出、变量、耗时与日志 |
| 人工输入 | F02、F13 | 表单、段落、选择、附件、决定、接收人、渠道、超时及继续处理 |
| 版本管理 | F06 | 命名、说明、图数据比较、恢复草稿、版本导出 |
| 发布 | F07 | Web 应用、API、MCP、工具、模板渠道；版本、访问范围及批量配置 |
| 触发器 | F08 | 定时、Webhook、插件事件，Cron、时区、签名及启停配置 |
| 变量 | F09 | 输入、环境、会话、系统变量；类型、默认值、必填与权限 |
| 应用包 | F11 | YAML 编辑、读取校验、导入导出、四类流程模板 |
| Chatflow 功能 | F12 | 开场白、建议问题、后续问题、语音、附件、引用、内容审核、标注回复与备选答案 |
| 观测 | F14 | Langfuse、LangSmith、Opik、Weave、Arize、Phoenix、OpenTelemetry 配置 |

## 节点目录

| 分类 | 节点 |
|---|---|
| 入口 | 用户输入、定时、Webhook、插件触发 |
| 智能处理 | LLM、知识检索、知识检索 V2、Agent、Agent V2、问题分类、参数提取 |
| 逻辑 | 条件分支、列表迭代、条件循环、变量聚合、变量赋值、会话变量更新 |
| 数据处理 | 列表处理、代码执行、模板转换、文档提取 |
| 工具 | HTTP 请求、工具调用 |
| 人工处理 | 人工输入、人工输入 V2 |
| 输出 | 对话回复、流程输出 |
| 知识流水线 | 数据来源、知识索引 |

官方源码中的 start-placeholder、iteration-start、loop-start、loop-end、datasource-empty 属于容器或占位类型，映射至入口、循环归属与数据来源配置。当前画布使用 LogicFlow 的节点与连接模型；导出的应用包标记 kind: senly-workflow。当前导入功能接受该格式，没有宣称与任意 Dify 版本的 DSL 直接互换。

## 官方依据

- [编排逻辑](https://docs.dify.ai/en/cloud/use-dify/build/orchestrate-node)：节点连接、并行与容器。
- [版本管理](https://docs.dify.ai/en/cloud/use-dify/build/version-control)：草稿、已发布版本、恢复与导出。
- [人工输入](https://docs.dify.ai/en/cloud/use-dify/nodes/human-input)：表单、接收渠道、决定与等待期限。
- [应用功能](https://docs.dify.ai/en/cloud/use-dify/build/additional-features)：语音、附件、引用、审核与标注。
- [节点类型源码](https://raw.githubusercontent.com/langgenius/dify/main/web/app/components/workflow/types.ts)：节点目录与内部类型。

页面目录和字段覆盖用于设计评审。实际节点执行、分支条件运算、循环调度、模型推理、语音、API/MCP 发布、外部观测上报、服务器版本管理与权限执行为 NOT_RUN。用户没有提供这些服务的运行地址和凭证。
