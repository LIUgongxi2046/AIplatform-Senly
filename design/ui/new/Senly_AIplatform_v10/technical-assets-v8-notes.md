# 技术研发资产补充与核查记录

本次为智能体中心和相应可复用资产增加「技术研发」分类。页面沿用现有卡片、筛选、详情、版本、弹窗和品牌视觉，没有更换 IP、颜色体系或全局导航组件。

## 交付内容

| 资产 | 本次增加 | 结构与内容 |
| --- | ---: | --- |
| 智能体 | 3 | 代码审查、接口联调、发布排障；智能体中心合计 12 项，原有 9 项身份和顺序保留 |
| Skill | 3 | 每项 6 个处理步骤、完整输入输出定义、3 个固定依赖、上下文范围、知识引用、结果模板、输入输出样例和 5 文件导出包；Skills 合计 11 项，原有 8 项保留 |
| Skill 版本及试运行证据 | 6 个版本、9 条试运行 | 每项分别保留原始问题、缺字段阻断和修订后复核记录，修订结果不会覆盖原始证据 |
| 工具 | 3 | 每项具有独立只读操作、JSON Schema、凭证引用、资源范围、7 条边界核查和对应接口文档；工具目录合计 15 项 |
| 公共流程 | 3 | 合计 24 个节点、6 个版本快照、6 条初始执行证据；每条流程包含证据读取、知识规则、分析、分支、人工复核和输出 |
| 开发项目及项目流程 | 3 | 与开发工作台共同接入；每项目 3 条独立调试记录、项目详情与构建/评估/发布入口；这 3 个项目没有生产发布版本 |
| 接口 | 6 | 3 个项目运行接口与 3 个独立工具证据接口，在接口中心按技术研发统一筛选 |
| 企业知识 | 3 | 固定到已发布文档版本，开发与管理角色按知识权限读取；由知识模块负责人接入 |
| 会话内容 | 3 个技术场景 | 自然语言分流、结构化结果和 8 步处理过程；会话模块接入对应多轮历史 |

流程目录中的技术研发分类共 6 项：3 条公共流程和 3 条项目流程。各分类与搜索条件共同作用，智能体、Skill、工具、流程、接口的数量及相应下钻保持同一范围。接口还可以继续按平台提供/企业接入、项目和登记状态筛选。

## 固定对象及路由

| 场景 | 智能体 / 项目 | Skill | 工具 | 公共流程 |
| --- | --- | --- | --- | --- |
| 代码审查 | `code-review` | `code-change-review@v1.4.2` | `TOOL-GIT-DIFF@v1.2.0` | `FLOW-rev-ae57100e` |
| 接口联调 | `api-integration` | `api-contract-check@v1.2.1` | `TOOL-API-CONTRACT@v1.3.1` | `FLOW-rev-d4adbdae` |
| 发布排障 | `release-triage` | `release-incident-triage@v1.3.0` | `TOOL-RELEASE-TRACE@v1.1.0` | `FLOW-rev-1aaf2c19` |

入口规则：

- 智能体详情：`#A02?agent={agentId}`。
- 开发项目：`#D02?project={agentId}`。项目运行详情使用 `#R09?project={agentId}&devrun={runId}`。
- Skill 说明、上下文、示例、输出模板及版本页使用 `#S02` 至 `#S06`，保留 `skill` 和可选 `version` 参数。
- 工具定义、权限、验证页使用 `#T02`、`#T03`、`#T04`，保留 `tool` 参数。
- 接口详情/文档：`#T12?api={apiId}`、`#T13?api={apiId}`。工具接口 ID 为 `API-TOOL-{toolId}`，项目运行接口 ID 为 `API-AGENT-{agentId}`。
- 公共流程使用 `#F02?flow={flowId}`；版本 `#F06`、执行记录 `#F10` 继续保留 `flow`。打开公共流程不会切换到无关项目的流程。
- 企业知识使用 `#K19?document={key}&version={version}`；项目引用可附加 `project`。对应文档分别为 `engineering-code-review@v2.3`、`engineering-api-contract@v1.8`、`engineering-release-runbook@v3.1`。

### 接口路径

| 工具接口 | 方法 | 路径 |
| --- | --- | --- |
| 仓库变更与 CI 证据读取 | GET | `/internal/v1/repositories/{repository_id}/merge-requests/{merge_request}/evidence` |
| 接口契约证据查询 | GET | `/internal/v1/contracts/{service_id}/evidence` |
| 发布链路证据查询 | GET | `/internal/v1/releases/{release_id}/trace-window` |

目录、详情、文档、输入校验和 OpenAPI 3.1 导出使用同一份契约。路径参数与查询参数保留正确位置；不会沿用门店或补货接口的 `business_id` 字段。

## 数据场景

**代码审查**固定在 `senly/retail-inventory-service` 的 `PR-2841`，基线 `6acb98f`、审查提交 `8fe4c2d`、CI 批次 `CI-2841-1638`。5 个变更文件包含 3 条行级问题，其中 2 条高风险；检查结果保留 SQL 条件拼接、缺少总超时、敏感请求头日志、单元测试与接口回归缺口。修订试运行采用新的提交及 CI 编号，原始审查保持可追溯。

**接口联调**固定在 `inventory-query`，提供方 `v2.9-rc1`、消费方 `v2.8.0`。完整保留 24 个回归用例及各自 Trace，22 个通过，`API-CASE-016` 和 `API-CASE-020` 未通过。2 个兼容性变化分别是请求新增必填 `region_code` 和响应 `available` 类型变化。重复用例 ID 会阻断校验，避免改变分母；修订后试运行使用 `v2.9-rc2`，保留新的结论。

**发布排障**固定在 `REL-20261108-017`，服务 `inventory-agent-service`，候选 `v1.9.0-rc2`、稳定版 `v1.8.2`，生产灰度 10%，观察窗为 2026-11-08 09:45—10:15（UTC+08:00）。前后请求数、错误率和 P95 使用相同口径；8 个链路样本中有 4 个失败、1 个等待人工，异常归属于 2 个节点。时间上的关联单独标为待验证线索，恢复建议保留负责人和审批条件。

三个技术场景的执行结果均绑定原始对象和版本。新开发项目的调试、会话和流程证据不会作为已完成的生产调用计入已有统计账。

## 模块接入契约

`technical-assets-v8.js` 加载在 `product-assets-v3.js` 之后、`conversation-scenarios-v6.js` 之前。应用启动在 `SenlyPeopleV4.seed()` 之前调用一次 `SenlyTechnicalV8.setup()`。重复调用不会重复加入资产、版本、试运行或流程；不需要额外 render/mount/afterRender 钩子。

关键 helper：

- `agents()`、`skills()`、`toolSeeds()`、`flowSeeds()`：返回数据副本。
- `evaluateSkill(skill, input)`：返回 `{ status, errors, output }`；非技术 Skill 返回 `null`，由原有求值器继续处理。
- `toolSchema(toolId)`、`apiSpec(toolId)`：非技术工具返回 `null`。`apiSpec` 包含 `method`、`path`、`inputFields`、`body`、`response` 和 `schema`。
- `workflowDebugForm(workflowState)`：返回所属技术流程的正确输入表单；不适用时返回空串，允许原调试表单继续处理。
- `conversationDetails(agentId, input, output)`：返回 `{ sections, sources, next, nextLinks }`，每个 section 为 `{ title, paragraphs, headers, rows }`。
- `processNodes(message)`：技术正常结果返回 `goal/scope/asset/input/evaluate/branch/artifact/handoff` 共 8 节点；`input.output.requiredFields` 存在，`evaluate.output` 与本轮结果一致。输入不足时只生成阻断前的节点。发布场景以 `release_id` 作为处理对象，不被 `service` 覆盖。
- `assetPanel`、`agentRunRows`、`outcomeHtml`、`toolRegressions`：使智能体、工具和结果页面使用自己的对象、证据及路由。受限研发资产入口按当前角色收敛。

样式增加在现有 `product-assets-v3.css` 中，仅针对 `.tech8-*` 局部内容，不新增导航样式或品牌资产。

## 核查证据

专用测试：`tests/technical-assets-v8.test.cjs`，结果保存在 `tests/technical-assets-v8-results.json`。共 38 项检查，覆盖分类组合、数量、对象路由、技术输入、三类求值器、边界校验、工具文档、接口目录/契约/OpenAPI、固定版本、流程调试、角色入口、会话结果和原始数据不变性。

原资产回归：`tests/product-assets-v3.test.cjs`，31 项通过。仅把总数调整为新增后的 12 智能体、11 Skills，同时保留对原 9 智能体和原 8 Skills 的独立检查。

核查方式为 Node/jsdom DOM 与实际页面表单事件。此记录不宣称经过浏览器视觉检查或真实外部服务执行。

| 保持不变的证据 | 值 |
| --- | --- |
| 原 Calls SHA-256 | `8d58e50e88be55dcf49755207ffb18c7e1194d2a04e59b149ebbc5ba84793b11` |
| 原周期账条数 | `2211` |
| 原周期账 SHA-256 | `d61154361184d209f04c6c0a8724adb1fec5e876c1fd38a54af354a390623888` |

新资产交互前后，原 Calls、周期账、业务 case 及原 8 项 Skill 的序列化内容保持一致。公共流程初始记录明确区分缺少必填输入与等待执行服务；没有生成外部系统执行成功或业务写入回执。
