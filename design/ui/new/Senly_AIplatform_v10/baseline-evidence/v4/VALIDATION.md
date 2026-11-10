# Senly 第四稿 · 验证记录

验证日期：2026-11-08。基于第三稿，原仓库基线为 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`。本轮新增五个业务模块文件组；原品牌素材与基础样式保留。

## 状态与交互检查

| 检查 | 通过 | 证据 |
|---|---:|---|
| 原业务状态契约 | 21 / 21 | `tests/business-contracts-results.json` |
| 原工作流、工具与发布契约 | 44 / 44 | `workflow-contract-validation.json` |
| 原知识版本与评估契约 | 32 / 32 | `tests/knowledge-contracts-results.json` |
| 原桌面授权与输入控制契约 | 19 / 19 | `tests/desktop-contracts-results.json` |
| 节点观测状态与身份契约 | 14 / 14 | `tests/agent-observability-v3-results.json` |
| 原关键业务交互回归 | 12 / 12 | `tests/dom-journeys-results.json` |
| 原角色、菜单与全局入口回归 | 9 / 9 | `tests/experience-v3-results.json` |
| 智能体与Skills规则/交互 | 31 / 31 | `tests/product-assets-v3-results.json` |
| 节点链路与告警交互 | 8 / 8 | `tests/observability-dom-v3-results.json` |
| HeySenly弹窗与语音状态交互 | 21 / 21 | `tests/hey-v3-dom-results.json` |
| 第四稿布局契约与员工排名 | 19 / 19 | `tests/experience-v4-results.json` |
| 第四稿开发工作台 | 44 / 44 | `tests/developer-v4-results.json` |
| 第四稿复杂业务场景 | 23 / 23 | `tests/business-scenarios-v4-results.json` |

上述前五组共 **130 项领域契约**；后续交互检查按各自报告计数，未把重复的逐页巡检相加为独立功能数量。故意保留的失败评估、到期资质、未知回执等均为预期业务场景，不是自动化检查失败。

## 页面、数据与交付包检查

| 检查 | 结果 | 证据 |
|---|---|---|
| 全页面路由与内部地址 | 271 / 271 通过 | `tests/dom-routes-results.json` |
| 按角色逐页内容、标识、图片和链接 | 271 / 271；缺失图片0、无效链接0、说明性标识0、DOM错误0 | `tests/v4-surface-audit.json` |
| 业务/工作/管理/终端/桌面域 | 140页；26专用页面、48追加证据、66保留有效渲染 | `tests/business-scenarios-v4-coverage.json` |
| AI能力域 | 93页；15组数据/边界检查通过 | `tests/capability-scenarios-v4-report.json` |
| 系统与恢复页 | 18页；11页按实际对象核查 | `tests/l-pages-v4-report.json` |
| 开发相关覆盖 | H01开发角色 + D01—D15 | `developer-coverage-v4.csv` |
| 原品牌素材与基础样式 | 71 / 71 文件与前稿一致 | `tests/brand-preservation.json` |
| 入口JavaScript语法 | 28 / 28 通过 | `tests/syntax-results.json` |
| 应用CSS语法 | 14份通过；原厂商样式单独保留 | `tests/css-syntax-results.json` |
| 单文件脚本语法与静态资源封装 | 29 / 29；15份内联样式；外部静态资源0 | `tests/portable-validation.json` |
| 单文件DOM/JavaScript抽查 | 6组通过，覆盖初始化、排名、详情、开发、关键模块及资源解析 | `tests/portable-dom-v4-results.json` |

完整271页数据覆盖见 `page-coverage-v4.csv`。登录、404、搜索初始态等按其功能保留，未用无关表格填充。正式企业服务条款未由企业提供，因此L05不伪造法律正文。

原 `assets/vendor/editors.css` 含 CSS `@container`；当前测试解析器不支持该语法。其字节与原仓库一致，保留原文件，报告中标为解析器限制，未将它计为已通过的应用CSS语法检查。

## 数据一致性与回归中的修复

- 员工数据含72人、8个部门、4个地区、2,211组按日归集记录，与9个Agent的同周期调用、失败、采用和分单位费用逐一对账。
- 管理首页榜单进入员工详情时，显式使用首页的完整周期范围；从筛选榜单进入详情则保留并展示其筛选条件，避免数字跳变。
- HR员工编号与任务执行身份分别展示；入职、离职、未激活和调岗影响相应日期的数据归属。
- 新增9个业务案例通过原状态契约建立；未知回执保持原请求与写入次数；包装修改保留80包批准快照并生成96包的新申请；冻结批次区分账面44、隔离30、待盘点14与确认可用0。
- 节点观测回归同时检查原案例和新案例的未知回执告警，逐条比对其case、Run、请求号和写入次数，不依赖列表顺序。
- 无原请求的恢复页不显示其他候选的请求号，也不提供隐式跳转默认库存请求的按钮；明确选中业务对象后才进入对应请求核查。
- 开发快照覆盖模型、知识、Skill、工具、Prompt、环境和代码文件；改草稿不覆盖旧版本；本地规则检查不能替代固定样本评估与独立发布签核。
- 当前120条知识/流程评估样本保留114通过、4失败、2待人工确认的状态，发布门禁没有被初始数据填充绕过。

## 验证方法与未执行项

状态契约使用Node.js；页面与事件使用jsdom。图表、代码编辑器、流程画布、布局几何、原生对话框和语音回调使用受控适配器。单文件抽查移除样式后验证HTML中的脚本和数据连接，因此不构成视觉验收。

真实浏览器预览此前被访问策略阻止，状态为 **VISUAL_VERIFICATION_BLOCKED / NOT_RUN**。未通过其他浏览器、自动化或控制通道绕过限制。以下项目未执行：真实浏览器像素对照与响应式截图、真实麦克风/系统语音、原生屏幕与输入控制、企业IAM、ERP/WMS/CRM、远程模型/MCP/A2A、Python运行环境及生产发布。

这些边界写在交付文档中，未增加全局设计提示条。历史第二、第三稿证据保存在 `baseline-evidence/`，没有被当作本轮浏览器验收。

## 复现

```bash
npm ci
npm test
npm run test:dom
python3 scripts/build-portable.py
node tests/portable-v4-smoke.cjs
```
