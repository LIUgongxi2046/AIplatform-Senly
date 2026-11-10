# Senly 第五稿 · 验证记录

验证日期：2026-11-08。基于第四稿，原仓库基线为 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`。本稿没有新增菜单页面；修复已复现的对话、项目、评估与数据衔接问题。

## 本轮专项

| 检查范围 | 通过 | 证据 |
| --- | ---: | --- |
| 对话与身份隔离 | 34 / 34 | `tests/conversation-v5-results.json` |
| 项目开发闭环 | 15 / 15 | `tests/developer-v5-results.json` |
| 员工、费用与业务对象 | 22 / 22 | `tests/data-consistency-v5-results.json` |
| 项目质量与发布证据 | 14 / 14 | `tests/quality-v5-results.json` |

四组共 **85 项**针对本轮缺陷的检查。另有一次开发专项对项目质量证据逻辑的独立只读复核，未发现阻止交付的具体缺陷；不把该复核累加为自动化测试数量。

## 继承功能回归

以下均在第五稿源文件上重新运行；旧测试文件名用于保持对照，不表示沿用旧结果。

| 检查范围 | 通过 | 证据 |
| --- | ---: | --- |
| 原业务状态契约 | 21 / 21 | `tests/business-contracts-results.json` |
| 原工作流、工具和发布契约 | 44 / 44 | `workflow-contract-validation.json` |
| 原知识版本与评估契约 | 32 / 32 | `tests/knowledge-contracts-results.json` |
| 原桌面授权与输入控制契约 | 19 / 19 | `tests/desktop-contracts-results.json` |
| 节点观测状态与身份契约 | 14 / 14 | `tests/agent-observability-v3-results.json` |
| 关键业务交互 | 12 / 12 | `tests/dom-journeys-results.json` |
| 角色菜单与全局入口 | 9 / 9 | `tests/experience-v3-results.json` |
| Agent 与 Skills | 31 / 31 | `tests/product-assets-v3-results.json` |
| 节点链路与告警 | 8 / 8 | `tests/observability-dom-v3-results.json` |
| HeySenly 弹窗与语音状态 | 21 / 21 | `tests/hey-v3-dom-results.json` |
| 第四稿布局契约与员工排名 | 19 / 19 | `tests/experience-v4-results.json` |
| 第四稿开发工作台 | 44 / 44 | `tests/developer-v4-results.json` |
| 第四稿复杂业务场景 | 23 / 23 | `tests/business-scenarios-v4-results.json` |

前五组为 **130 项领域契约**。未将重复逐页检查累加为独立功能数量。

## 全页面、素材与单文件

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 页面路由 | 271 / 271 通过 | `tests/dom-routes-results.json` |
| 按角色逐页内容、标识、图片和内部链接 | 271 / 271；缺图、无效链接、说明性标识、未捕获DOM错误均为0 | `tests/v5-surface-audit.json` |
| AI能力域 | 93页；15组数据与边界检查通过 | `tests/capability-scenarios-v4-report.json` |
| 业务/工作/管理/桌面等领域 | 140页覆盖保留并回归 | `tests/business-scenarios-v4-coverage.json` |
| 系统与恢复页 | 18页核查通过 | `tests/l-pages-v4-report.json` |
| 原品牌素材与基础样式 | 71 / 71 与第四稿逐字节一致 | `tests/brand-preservation.json` |
| 入口JavaScript语法 | 28 / 28 通过 | `tests/syntax-results.json` |
| CSS语法 | 14份通过；原厂商样式1份为解析器限制 | `tests/css-syntax-results.json` |
| 单文件脚本与静态资源 | 29 / 29脚本通过，15份内联样式，外部静态资源0 | `tests/portable-validation.json` |
| 单文件DOM/JavaScript抽查 | 6组通过 | `tests/portable-dom-v5-results.json` |

完整页面清单见 `page-coverage-v5.csv`。登录、搜索初态、404等保留其原用途；未用无关表格填充系统页面。原 `assets/vendor/editors.css` 中 `@container` 不被当前测试解析器支持，字节与基线一致，单独标记 `NOT_RUN`。

## 数据未被回写的证据

分别初始化第四稿和第五稿，比较序列化后的原始数据：

- 原 **57 条 Call** 完全一致，其中48条确认费用共 **¥47.92**；9条待回执，独立估算共 **¥8.96**。
- 原 **2,211 组使用明细** 完全一致：**10,205 次调用、9,348 次采用、确认费用 ¥5,381.60**。
- 已完成客服工单 **CS-1107-0066** 的原正文、状态、请求和回执完全一致。

三项 JSON 的 SHA-256 对比均相同，见 `tests/data-consistency-v5-immutability.json`。期间汇总与有限的可追踪调用样本属于不同数据口径，未混合相加。员工目录仍为72人；六个原生成姓名替换为既有任务负责人，历史共享执行标识保持原样并显式映射。

## 验证方法与未执行项

状态契约使用Node；页面与事件使用jsdom。图表、富文本/代码编辑器、画布几何、原生对话框和语音回调通过受控适配器检查。单文件抽查移除样式后验证脚本、数据与页面结构，不构成视觉验收。

真实浏览器访问受既有策略限制，状态为 **VISUAL_VERIFICATION_BLOCKED / NOT_RUN**。没有使用替代浏览器路径绕过。实际浏览器像素/响应式布局、真实麦克风/系统语音、原生桌面输入、企业IAM、ERP/WMS/CRM、远程模型/MCP/A2A、Python运行环境和生产发布均未验证。

本项目交付为高保真HTML和本地交互规则；外部服务等待状态不等于真实执行成功。边界写在交付文档中，界面未增加全局“设计验证”“演示”“模拟”标识。

## 复现

```bash
npm ci
npm test
npm run test:dom
npm run test:v5
python3 scripts/build-portable.py
node tests/portable-v5-smoke.cjs
```
