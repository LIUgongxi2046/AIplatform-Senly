# Senly 第三稿 · 验证记录

验证日期：2026-11-08（北京时间）。在第二稿基础上按六项使用反馈修订；原始仓库基线为 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`。

## 本轮执行结果

| 检查 | 通过 | 证据 |
|---|---:|---|
| 原业务状态契约 | 21 / 21 | tests/business-contracts-results.json |
| 原工作流、工具与发布契约 | 44 / 44 | workflow-contract-validation.json |
| 原知识版本与评估契约 | 32 / 32 | tests/knowledge-contracts-results.json |
| 原桌面授权与输入控制契约 | 19 / 19 | tests/desktop-contracts-results.json |
| 新节点观测状态与身份契约 | 14 / 14 | tests/agent-observability-v3-results.json |
| 原关键业务交互回归 | 12 / 12 | tests/dom-journeys-results.json |
| 三类角色、菜单与新对话 | 9 / 9 | tests/experience-v3-results.json |
| 智能体与 Skills 规则、交互 | 31 / 31 | tests/product-assets-v3-results.json |
| 节点链路与告警交互 | 8 / 8 | tests/observability-dom-v3-results.json |
| HeySenly 弹窗与语音状态交互 | 21 / 21 | tests/hey-v3-dom-results.json |
| 原页面地址与路由 | 269 / 269 | tests/dom-routes-results.json |
| 页面标识清理与图片引用 | 269 / 269 | tests/v3-surface-audit.json |
| 原品牌素材和基础样式 | 71 / 71 | tests/brand-preservation.json |
| 入口脚本语法 | 23 / 23 | tests/syntax-results.json |
| 单文件内嵌脚本语法 | 24 / 24 | tests/portable-validation.json |

共 130 项领域契约和 81 项规则/DOM 交互检查通过。269 个原页面地址仍可访问，其中 Y16—Y19 现在呈现主界面与对应案例弹窗；地址数不等于独立屏幕数量。未捕获 DOM 错误为 0，检查到的设计说明标识为 0，缺失图片引用为 0。

便携 HTML 包含 23 份入口脚本、1 份资源映射脚本和 10 份样式；HTML 解析未发现外部脚本、外部样式或静态图片地址。原 Logo、IP、图标及基础 CSS/Token 通过文件对照，未生成替代品牌素材。

## 本轮重点验证

- 业务、开发、管理的菜单集合、主页和搜索入口不同；角色切换会离开不属于当前角色的构建页，同时保留可处理的审批对象。
- 顶部仅保留一个新对话按钮；新会话清理原 Agent 上下文，历史会话继续保留。
- 业务角色既看不到技术配置按钮，也无法通过构造表单提交来保存接入或 Skill 草稿。
- 9 个智能体的周期统计、运行入口与系统接入记录保持关联；平台内对话生成对应 Agent 结果和共享 Run。
- 8 个 Skill 可阅读完整说明，查看 5 个配套文件；草稿、发布版本、试运行、导入副本和下载内容分别验证。
- 节点链路、节点详情与告警使用同一 Run / span；无效或不属于当前任务的节点不会显示另一任务内容。
- 失败任务复验创建关联任务；未知业务写入仅查询原请求，不增加业务提交次数。
- HeySenly 四个案例均可在当前页打开；停止、关闭、换人和换页会中止声音状态并拒绝迟到回调。
- 讲解结束不等于保存业务结果；ERP 保存待复核草稿，剪映保存导出配置，税务记录保留财务复核状态。

## 验证方法

领域检查使用 Node.js。页面及事件检查使用 jsdom，代码编辑器、流程画布、图表、布局几何和部分浏览器能力使用适配器；语音识别与朗读回调采用受控对象验证状态。它们检验状态、路由、DOM 与事件连接，不代替真实渲染。

## 未执行的环境验证

- 真实浏览器视觉、响应式截图及跨浏览器声音验收：此前新版预览被浏览器安全策略阻止，本轮没有改用其他浏览器方式绕过。
- 真实麦克风、系统语音、全局快捷键、屏幕采集与原生输入控制。
- 企业 IAM、ERP/WMS/CRM、远程模型、MCP/A2A 服务与生产部署。

这些边界记录在交付说明中，未作为提示条放入产品界面。浏览器具备语音能力时可由使用者主动授权；不可用时界面提供文字输入。

## 复现

```bash
npm test
npm ci
npm run test:dom
python3 scripts/build-portable.py
```

历史第二稿验证位于 `baseline-evidence/v2/`，未当作本轮浏览器验证。
