# Senly AI 中台 · 第九稿

版本日期：2026-11-08。在已交付第八稿上调整工作台共享头部、编排默认侧栏、企业知识部门和保密标识、对象详情返回，以及全页卡片间距。模式：IMPLEMENT。

## 打开

- 下载 `Senly_AIplatform_v9_2026-11-08.html` 后直接用浏览器打开，脚本、样式、图标和IP已内嵌。
- 源码包完整解压后打开 `index.html`；也可运行 `python3 -m http.server 4173 --bind 127.0.0.1`，访问 `http://127.0.0.1:4173/`。

第九稿使用独立工作记录键 `senly-html-v9-20261108`。原 Senly Logo、IP、配色、基础样式和已确认业务内容保持。

## 本轮变化

| 范围 | 行为 |
| --- | --- |
| 工作台头部 | 既有工作台二级栏目共享角色首页标题与IP，栏目内容在下方切换；详情保持对象标题 |
| 编排构建 | 全局菜单、节点能力库默认展开，尊重手动展开/收起偏好 |
| 企业知识 | 部门、业务分类和搜索可组合，列表及详情显示一致的部门与保密等级 |
| 详情返回 | 进入具体对象后，同一对象栏目持续保留一个返回，原来源与筛选条件不丢失 |
| 卡片间距 | 纵向区块、网格与卡片内间距分层统一，清除零间距和网格外边距叠加 |

完整改动与体验路径见 [revision-notes-v9.md](revision-notes-v9.md)。上一稿新增技术研发资产、开发待办、个人知识上报、员工排名及HeySenly四个工作区继续保留。

## 交付资料

- [revision-feedback-v9.csv](revision-feedback-v9.csv)：5项反馈与实现对应。
- [information-architecture-v9.md](information-architecture-v9.md)：工作台与对象导航规则。
- [workspace-shell-v9-notes.md](workspace-shell-v9-notes.md)、[navigation-v9-notes.md](navigation-v9-notes.md)、[knowledge-v9-notes.md](knowledge-v9-notes.md)、[layout-v9-notes.md](layout-v9-notes.md)：模块说明。
- [page-coverage-v9.csv](page-coverage-v9.csv)、[route-design-map.csv](route-design-map.csv)、[screen-design-map.csv](screen-design-map.csv)：当前页面覆盖与映射。
- [VALIDATION.md](VALIDATION.md)、[ui-audit.md](ui-audit.md)：有效验证结果、方法与边界。
- [design-system.md](design-system.md)、[tokens.json](tokens.json)、[asset-manifest.csv](asset-manifest.csv)：继承的设计与素材规范。

原仓库基线 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`。前期研究、PRD和竞品材料继续沿用；部分模块文件名保留原版本以维持接口。历史报告不等于本轮执行结果，当前证据以 `VALIDATION.md` 为准。

## 验证与构建

```bash
npm ci
npm test
npm run test:v9
npm run test:retained
npm run test:assets
npm run test:regression
npm run test:dom
python3 scripts/audit_ui_delivery.py .
npm run build
npm run test:portable
```

正式构建输出 `dist/Senly_AIplatform_v9_2026-11-08.html`。验证使用Node/VM/jsdom及CSSOM；真实浏览器视觉路径受当前会话既有策略限制，未执行截图、跨设备像素、真实语音、原生软件和外部服务联调。
