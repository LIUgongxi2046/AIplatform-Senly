# Senly AI 中台 · 第十稿

版本日期为2026-11-08，当前文档与截图日期为2026-11-10。企业名称为大药业集团，产品名称为Senly和HeySenly。当前界面包含三角色工作台、工具与接口、项目评估、知识审核及HeySenly软件指导和客户端下载入口。

## 打开

- 下载 `Senly_AIplatform_v10_2026-11-08.html`，直接用浏览器打开。代码、样式、图标和IP已内嵌。
- 源码包解压后打开 `index.html`；也可运行 `python3 -m http.server 4173 --bind 127.0.0.1` 后访问 `http://127.0.0.1:4173/`。

第十稿使用独立工作记录键 `senly-html-v10-20261108`。各模块沿用原文件名以维持现有接口。当前页面、角色、对象地址与截图见[截图记录](../../../ui-v10-capture.json)，需求见[PRD V1.7.0](../../../PRD.md)，产品介绍见[HTML说明书](../../../../docs/Senly_产品功能说明书.html)。

源码包内含 `baseline-evidence/v9/runtime` 的冻结运行基线，用于复现工具、评估和HeySenly的数据保持检查；无需另外下载旧稿。基线文件与原稿逐文件核对，当前应用入口仍为根目录 `index.html`。

## 本轮范围

| 范围 | 修订重点 |
| --- | --- |
| 工具与MCP | 文档入口绑定同一工具及已登记API；环境、版本、来源返回正确；空/错误/冲突编号不借用其他对象 |
| 测试与评估 | 全局和项目内入口分别保留导航来源；样本、规则、实验、报告、比较、人工复核和反馈保留项目及版本范围 |
| HeySenly WPS | 应用内窗口、功能区、选区与页签改为蓝色 |
| HeySenly税务 | Chrome式浏览器框架中的网页申报操作，保留材料来源，加入填表、校验、预览和确认过程 |
| HeySenly客户端下载 | 首页下载入口、Windows/macOS选择、设备识别及可下载的安装说明；安装包按真实发布配置提供 |

修订说明见 [revision-notes-v10.md](revision-notes-v10.md)。具体技术记录见 [tools-routing-v10-notes.md](tools-routing-v10-notes.md)、[navigation-v10-notes.md](navigation-v10-notes.md)、[heysenly-v10-notes.md](heysenly-v10-notes.md)。税务网页的公开参考见 [heysenly-tax-reference-v10.md](heysenly-tax-reference-v10.md)。

## 设计与验证资料

- [revision-feedback-v10.csv](revision-feedback-v10.csv)：本轮4项反馈与实现对应。
- [page-coverage-v10.csv](page-coverage-v10.csv)、[route-design-map.csv](route-design-map.csv)、[screen-design-map.csv](screen-design-map.csv)：当前页面覆盖与证据。
- [VALIDATION.md](VALIDATION.md)、[ui-audit.md](ui-audit.md)：实际执行结果与验证边界。
- [design-system.md](design-system.md)、[tokens.json](tokens.json)、[asset-manifest.csv](asset-manifest.csv)、[page-asset-map.csv](page-asset-map.csv)：视觉规范与原素材映射。

原仓库基线 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`，当前修改基线为已交付第九稿。旧版本报告用于历史对照，未在本稿验证汇总中列出的结果不计为本轮执行。

## 验证与构建

```bash
npm ci
npm test
npm run test:v10
npm run test:foundation
npm run test:retained
npm run test:assets
npm run test:regression
npm run test:dom
python3 scripts/audit_ui_delivery.py .
npm run build
npm run test:portable
```

构建输出 `dist/Senly_AIplatform_v10_2026-11-08.html`。2026-11-10的文档与截图检查使用真实Chromium页面，记录288个页面和7个补充场景。源码、单文件稿、截图及页面关系由[当前基线](../../../prd-prototype-baseline.json)和[逐页对应清单](../../../prd-prototype-map.csv)核查。真实音频、原生软件和外部系统按PRD相应验收条件验证。
