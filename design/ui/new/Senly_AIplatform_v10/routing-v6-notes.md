# v6 下钻路由核查与修复

核查日期：2026-11-08。范围为当前 `senly-v6`，以真实列表、卡片、会话结果、节点和返回入口为主。此报告对应 Node/jsdom DOM 事件与状态检查；真实浏览器视觉、外部接口和实际服务执行为 **NOT_RUN**。

## 结果

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 对象下钻专项 | 67 项通过，0 失败 | `tests/routing-v6-results.json` |
| 能力目录实际行操作 | 88 次；目标页面、URL 对象 ID、当前选中对象一致 | 同上 `capabilityClicks` |
| 16 个多轮会话下钻 | 64 次结果与节点弹窗链接点击；Case / Run / 工单 / 供应商 / 质量通知 / Agent / Skill / 知识资料一致 | 同上 `conversationClicks` |
| 员工使用排名 | 10 名员工实际行点击；另验证原始 Call 和 Run 及范围返回 | 同上 `peopleClicks` |
| 全页路由图 | 271 个登记页面；273 个角色与页面组合（首页包含 3 角色） | `tests/routing-v6-graph.json` |
| 导航关系 | 3,051 个呈现或声明的导航出现；去重后 1,912 条边 | 同上 `edges` |
| 带对象参数的边 | 589 条；包含 22 种实际出现的参数名 | 同上 `parameterKeys` |
| 图中未注册目标、未知对象参数、不可达页面、DOM 异常 | 均为 0 | 同上 `issues` / `unreachableCatalogPages` / `uncaught` |
| 原业务契约 | 21 项通过 | `tests/business-contracts-results.json` |
| 原知识契约 | 32 项通过 | `tests/knowledge-contracts-results.json` |
| 原观测契约与 DOM 交互 | 14 + 8 项通过 | `tests/agent-observability-v3-results.json`、`tests/observability-dom-v3-results.json` |

“1,912 条边”含菜单、页面锚点、明确目的页的行操作、配置弹窗和已实际点击验证的全局搜索结果，不等于 1,912 次独立业务提交。专项实际点击按上表单独记录。审批、费用、发布和外部写入没有为了导航检查而执行。

## 已复现并修复的问题

### 1. Run、节点和业务参数在生成链接时丢失

`SenlyBusinessV2.href()` 与运行观测的 `route()` 使用 `URLSearchParams.size` 判断是否附加查询串。在不提供该属性的实现里，实际生成的链接退化为 `#R05`、`#R06`、`#V04`，从列表进入后会沿用其他当前对象。

两处改为对 `toString()` 的结果判空。链接保留明确的 Run、Span、Alert，以及业务 Case、Call、Artifact 等参数。业务 I 系列默认只带 Case，Run 页面默认只带 Run，不将另一个当前 Run 自动附到会话的 Case 链接中。

### 2. 能力资产详情只依赖当前选择，旧地址会打开别的对象

实际复现：在 M01 打开“复杂任务推理模型”，地址只有 `#M04`；切换至另一个模型后重新打开旧地址，页面变成另一模型。无效模型 ID 也会显示当前资产。来源、同步批次、工具、业务定义和预测任务存在同类问题。

六类能力资产均加入稳定参数。列表操作、详情、关联配置、验证和返回地址沿用原对象 ID；重新打开旧地址恢复对应对象。批次进入来源时使用该批次所属来源。REST / MCP 调试确认工具支持的操作，显式不支持的工具不会打开另一工具的调试器。无效显式 ID 返回记录不可用页，不展示其他资产的操作表单；无参数的正常菜单仍能打开有效默认上下文。

### 3. 知识文档跨编辑、权限和生命周期页面丢失身份

K03–K14 使用 `document` 参数，接受知识条目 ID 或已登记的文档 ID。编辑器树、资料选择器、审核、历史版本、索引与检索页面保持同一资料。旧 `note` 参数兼容读取并规范为 `document`。明确不存在的资料不会回退到另一文档。

文档上下文补入“权限与生效”“历史版本与引用”“停用与删除”入口，均带当前文档参数。通过编辑器树切换文档时地址同步更新，不用旧地址参数重新覆盖当前编辑对象。

### 4. 无效业务对象与跨对象组合仍显示操作表单

对显式传入的 Case、Run、Artifact、Call、Fulfillment、Handoff 校验存在性；组合参数必须属于同一业务任务。错误页面提供返回目录入口，不呈现另一对象的审批、费用或恢复表单。仅带有效 Case 或 Run 的链接仍正常；有效 Case + Run 组合亦有专项验证。

R05、R06 校验 Span 归属；V04 校验 Alert、Run、Span 的一致性。点击 R05 节点后地址记录该 Span，展开节点详情及“返回完整链路”保留同一 Run 与节点。回执未知告警进入原 I08 请求，不创建或改绑申请。

### 5. 返回通用列表丢失状态

复现 C01“待回复”筛选 → 工单 → 返回后变为“全部”。根代理在 `app.js` 修复通用列表视图缓存，按角色与页面保存筛选、搜索、页码和每页条数。

本专项验证 C01 状态返回，以及真实多页 I01 的搜索“店” → 第 2 页 → 详情 → 返回，另检查管理与业务角色之间的列表状态隔离。能力目录和员工排名各自的范围也保持。

### 6. 部分既有功能在精简导航后没有上下文入口

仅在原工作位置补回现有功能：

| 原页面 | 入口与目的页 |
| --- | --- |
| F02 流程编排 | 一个“流程配置”按钮打开弹窗，再进入 F09 变量与凭证引用、F08 计划与事件触发器、F12 对话输入与输出功能 |
| N09 业务对象 | “查看对象关系” → N13 |
| W08 计划启用 | “查看计划执行记录” → W09 |
| G05 服务身份 | “查看凭证引用” → G06 |
| E02 经营分析详情 | “登记经营问题” → E03，并沿用当前门店或组织及查询日期范围 |

此外，模型详情补回 M07 紧急停用入口；来源配置补回 N03 质量规则与 N06 来源依赖入口。这些操作页仍使用原有处理逻辑和同一对象参数。

### 7. 新会话的规则执行记录套用通用模型链路

新会话产生的 Run 已保存 `conversationProcess`。旧 `traceFor()` 会给它补上固定模型、检索、工具、耗时和样例数据，导致聊天结果与 R05 节点内容不一致。

观测新增对 `conversationProcess.kind === 'skill-rules'` 的读取分支，直接映射保存的步骤、输入、输出与说明。节点地址为 `SPAN-${run.id}-${step.id}`。未记录的耗时为 `null`，Token 为 `null`，Call 列表为空，费用显示“未计量”。R05 显示步骤记录，R06 展示同一快照。原有业务 Run 继续使用原观测记录路径。会话代理另验证了 9 个 Agent 的实际新任务 → R05 → R06 规则节点输入输出一致性。

## 路由图中“没有初始页面直链”的解释

图审保留 `pagesWithoutInitialPageLink` 明细，共 40 页。这里统计的是默认状态扫描中没有呈现的入链，不能直接等同于缺页。全部 40 页均通过现有全局搜索的真实打开、输入、结果点击和路由完成事件验证，可以打开相应页面。

这些页面包括以下情形：

| 情形 | 代表页面 | 核查解释 |
| --- | --- | --- |
| 会话或原业务结果才呈现的入口 | I09、C05 | 新会话对象下钻已实际点击；不只依赖搜索 |
| 提交、导入或检查后进入的步骤 | B14、P06、P10、K03、B20、B24、B25 | 初始页扫描不执行业务提交；保留原状态机与提交门禁 |
| 已有节点编辑或发布功能的独立地址 | F03、F04、F05、S04、R04 | 当前编排、节点详情、发布检查或任务处理已有对应功能；独立地址保持可访问 |
| 全局功能与异常处理页 | L03、L04、L06–L09、L11–L16、L18 | 部分由全局按钮或异常条件进入；各页可用性另经搜索验证 |
| 保留的业务评审与辅助功能 | B04、B05、B08、B09、B10、B17、B18、I18、D06、Z02、D11、D14、Y21 | 这些地址在本次默认状态中没有专属直链，现有全局搜索仍可发现；没有为此建立重复的目录导航 |

因此，“不可达页面为 0”表示登记目标均有可验证入口和可渲染页面，不表示每个保留页面都有独立二级菜单，也不表示其全部业务状态分支均已执行。具体对象一致性由独立的实际点击专项确认。

## 参数和接口边界

| 参数族 | 页面或含义 | 行为 |
| --- | --- | --- |
| `model` | M02–M08 | 固定模型资产 |
| `source` / `batch` | N02 / N03 / N06；N05 | 来源与同步批次；批次解析所属来源 |
| `tool` | T02 / T03 / T04 / T06 / T09 | 固定工具及可支持的调试操作 |
| `definition` | N08 / N09 / N10 / N11 / N14 | 指标、对象、规则、兼容及影响分析 |
| `forecast` | M10 / M11 | 预测配置与报告 |
| `document`，兼容 `note` | K03–K14 | 固定文档、编辑器与生命周期上下文 |
| `case` / `run` | 库存、任务及恢复页 | 独立或成对解析；显式组合须匹配 |
| `artifact` / `call` / `fulfillment` / `handoff` | 成果、调用、履约、交接 | 存在性及所属任务校验 |
| `span` / `alert` | R05 / R06 / V04 | 节点或告警必须属于指定 Run |
| `ticket` / `supplier` / `recall` / `device` / `employee` | 客服、供应商、质量、终端、员工 | 沿用已有实体路由并验证实际落点 |
| `agent` / `skill` / `version` | A02 与 Skill 页面 | 会话代理补充显式未知值不可用态；本专项验证有效深链与无效值 |

新增公开的前端辅助方法只有：

- `SenlyBusinessV2.routeError(page)`：返回无效对象或不匹配组合的错误页面；正常情况返回 `null`。
- `SenlyKnowledgeV2.readDocumentRoute(page)`：读取并校验资料参数。
- `SenlyKnowledgeV2.mountDocumentRoute(page)`：规范资料 URL 并同步相关链接。

能力对象路由函数保持模块内部使用。`SenlyObserveV3.traceFor(run)` 沿用原接口，规则过程分支增加 `timingRecorded` / `meteringRecorded` 标识及节点 `recordedProcess` / `note`，不新增后端 API、外部请求或认证流程。

## 文件与验证方法

本专项修改的源文件：`business-contracts.js`、`business-scenarios-v4.js`、`agent-observability-v3.js`、`capability-scenarios-v4.js`、`knowledge-contracts.js`。员工模块和平台发布模块源文件未修改。`app.js` 的列表缓存和 `product-assets-v3.js` 的 Agent / Skill 参数校验由对应协作代理修改。

运行：

```bash
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/routing-v6.test.cjs
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/routing-v6-graph.cjs
node test-business-contracts.cjs
node tests/knowledge-contracts.test.cjs
node tests/agent-observability-v3.test.cjs
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/check-observability-v3.cjs
```

锚点点击以真实 `hashchange` 完成事件及目标页面为完成条件，2 秒仍未完成即失败；没有通过增加固定延迟、直接设置目标状态或跳过失败对象来替代点击。测试末尾对原始审批、申请和 Call 快照逐项比对，导航未改写这些记录。

真实浏览器布局、跨设备渲染、语音、外部 API、真实 IAM / 模型调用 / ERP 写入仍属本次 DOM 验证之外。此报告不将静态设计状态当成这些服务已经接通。
