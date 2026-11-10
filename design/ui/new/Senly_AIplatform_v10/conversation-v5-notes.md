# 第五稿 · 新对话与历史上下文收口

## 已修复的可复现问题

| 第四稿复现 | 原因 | 第五稿行为 |
|---|---|---|
| 全局新对话输入“请核对财务结算差异”，消息保存为 `kind: sales` | app.js 旧提交逻辑只分库存、知识和经营三类 | 全部 chat-form 由 ProductV3 单一入口分发，自动匹配 9 个已登记 Agent |
| 选择“知识查询”后输入“帮我处理一下”，仍返回经营结果 | 能力下拉未参与提交 | 下拉含自动匹配及 9 个 Agent；明确选择优先，保存到当前会话 |
| 未识别请求直接展示经营数字 | 通用销售答复作为默认兜底 | 未知需求先澄清；多个业务意图先选处理范围；澄清不创建 Run |
| 历史只复制 messages；已选择的 Agent、输入、未发送草稿和附件丢失 | 会话记录没有上下文快照 | 逐会话保存能力、每个 Agent 的输入快照、最近 Agent、草稿、附件与原结果；缺少旧 context 时按最近 Agent 恢复 |
| 李晓晴的财务 Agent 和同一 18 条历史在切换赵诚后仍可见 | saved.messages / conversations / chatContext 全局共用 | 按现有 actor 分区保存；切换身份保存当前状态并加载该身份自己的状态；他人历史 ID 不能打开 |
| 切换角色后未发送文字被 Agent 默认提示覆盖 | 默认提示在每次挂载时重新写入 | 草稿输入仅从所属会话恢复，默认提示仅在从 Agent 入口创建新会话时写入 |
| 附件只显示文件名，实际结果完全不使用附件 | 文件选择没有进入计算及历史 | JSON 可本地读取并校验后作为真实输入；未支持的文件保留元数据、要求补充字段，阻止假结果 |
| Agent 管理详情进入“应用开发”后可能打开其他项目 | 深链没有带 project；URLSearchParams.size 在当前测试环境缺失 | A02 → D02 带当前 Agent 的 project；query 以 toString() 是否非空判断 |

## 实现范围

修改 `features.js`、`product-assets-v3.js`、`product-assets-v3.css`。无新增运行脚本、无新增样式文件，无需 index.html 集成。

- 仍使用既有 9 Agent、8 个完整 Skill、evaluateSkill、templateResult、messageHtml 与共享 SenlyBusinessV2 Run。
- 正常结果创建唯一 Run 和成果，保留 Agent/Skill 版本、输入快照、会话 ID、附件元数据。模型调用数组仍为空、计量保持“待回执”，没有虚构供应商调用或回执。
- Agent 能力自动匹配为本地确定性规则；它不是新接入的意图模型。明确选择优先，复杂跨域需求先澄清；“继续”等简短追问只继承本会话的最近能力。
- 使用 ProductV3 已有 capture-phase submit 委托截获所有 chat-form，阻止继续落入 app.js 旧三类答复；未编辑 app.js。
- 明确选择、自动匹配、从 Agent 详情使用智能体、从澄清卡片选能力都走同一提交路径。
- 顶部搜索栏右侧的新对话入口不变；新会话清空当前选择与资料，之前的纯草稿会话仍可恢复。
- 主界面只增加沿用原样式的小型附件状态、澄清选择和当前资料摘要；原品牌/IP/绿色视觉、v4 对话宽度修正及 HeySenly 页面不变。
- 老历史消息保持可读，不虚构历史 Run。未标注 owner 的旧记录只迁移到当前既有身份；已经带 owner 的他人记录不重新归属。

## 根模块接口

根代理已在 `SenlyExperienceV3.switchRole` 集成：

1. 修改 workbench 前：`SenlyFeatures.beforeConversationRoleChange?.()`。
2. 修改 workbench 后：`SenlyFeatures.afterConversationRoleChange?.()`。

Features 的 `ensureConversationOwner()` 同时在渲染、保存及打开历史时兜底，直接更改角色上下文的调用路径也隔离。

ProductV3 新导出用于会话协作与验证的接口：

- `exportConversationContext()`：导出当前会话的克隆快照。
- `restoreConversationContext(value)`：恢复所属身份的快照；不接受他人 owner。
- `captureConversationDraft()`：仅捕获当前身份、当前会话表单。
- `routeQuestion(question, context)`：返回确定性候选 Agent，不执行任何业务。

## 附件的实际能力与边界

- 使用浏览器 FileReader 读取本地 `.json` / application/json，限 1 MB；对象字段经当前 Skill 的既有输入契约验证。
- 合格 JSON 输入实际参与计算。例如测试文件的业务合计 225 元、结算合计 215 元产生差额 10 元；不会继续套用原 100 元的财务样例。
- 无效 JSON、字段不符、超限文件不会创建 Run。PDF、XLSX、DOCX、图片等没有新增解析器，仅保存名称、类型、大小等元数据，界面要求补充可读取业务字段。
- 文件名和状态可随历史/草稿恢复；File 对象及文件路径没有伪装成长期上传凭证。已读取 JSON 的输入值保存在本地上下文和 Run 快照中。
- 异步读取完成时只更新原身份、原会话、原附件 ID；不会把延迟结果写进用户刚切换的新会话。
- 不上传文件，不连接外部业务系统，不自动提交订单、不发送客服回复、不发布资产。

## 验证

运行方式：

```bash
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/conversation-v5.test.cjs
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/product-assets-v3.test.cjs
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/experience-v3.test.cjs
```

| 检查 | 结果 |
|---|---:|
| 第五稿对话专项 DOM / 本地业务规则 | 34 / 34 PASS |
| 原 ProductV3 回归（含 8 Skill 内容、规则、版本、导入导出） | 31 / 31 PASS |
| 原角色菜单与全局入口回归 | 9 / 9 PASS |
| 未捕获 DOM 错误 | 0 |
| product-assets-v3.js / features.js 语法检查 | PASS |

专用报告：`tests/conversation-v5-results.json`。既有两组测试按其原脚本更新相应结果 JSON。

34 项专项包含 9 个 Agent 的逐一自动匹配、显式能力优先、跨域/未知澄清、后续追问、唯一 Run 和成果深链、混合会话恢复、纯草稿、附件拒绝/实际 JSON 计算、名称转义、三身份隔离、绕过角色按钮的上下文切换、延迟附件回写隔离、重复提交、已归属历史迁移和 A02 深链。

NOT_RUN：真实浏览器视觉/几何检查、浏览器原生文件选择器、真实模型、语音、后台身份鉴权、外部系统调用。验证使用既有 Node/jsdom DOM harness 和编辑器/图表适配器；未使用或绕过浏览器访问限制。前端 actor 分区是高保真交互状态隔离，不等同于后端权限系统。
