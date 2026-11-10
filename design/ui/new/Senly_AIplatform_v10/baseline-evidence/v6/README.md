# Senly AI 中台 · 第六稿

版本日期：2026-11-08。基于第五稿，针对首页IP、对话留白与复杂度、HeySenly浮动入口与四个软件弹窗、页面下钻与返回进行调整。原Logo、IP、配色、字体、圆角和三角色菜单继续保留。

## 打开方式

- **单文件版**：下载并用浏览器打开`Senly_AIplatform_v6_2026-11-08.html`，无需先安装依赖。
- **源码版**：完整解压后打开`index.html`；也可运行`python3 -m http.server 4173 --bind 127.0.0.1`，访问`http://127.0.0.1:4173/`。

单文件已内嵌脚本、样式、图标和原IP。本稿使用独立记录键`senly-html-v6-20261108`，前稿文件和工作记录保留。

## 本稿重点

| 范围 | 当前行为 |
| --- | --- |
| 三角色首页 | 168px卡片、208px原IP、36px浮出；小屏缩放并避让文字 |
| 对话宽度 | 左外边距12px，历史栏内边距6px，正文使用剩余宽度 |
| 对话内容 | 16组64轮119步骤，覆盖9个Agent；证据、分支、节点详情与原对象下钻 |
| HeySenly入口 | 只在自身页面显示，离开路由即移除；主页面仍围绕语音输入输出 |
| 四个场景 | WPS多表与公式、ERP审批与回执、剪映多轨与字幕、税务账期与凭证 |
| 页面路由 | 精确对象链接、无效对象页、列表返回保留筛选/搜索/分页；补回7个上下文入口 |

## 建议体验顺序

1. 依次切换业务、开发、管理首页，查看IP高度与文字区域。
2. 业务工作台顶部“新对话” → 历史“十月结算差异”或“批次冻结” → 多轮内容 → 处理节点 → 原业务对象。
3. 新对话明确选择一个Agent并发送任务，查看当前Run与其节点输入输出；切换角色确认各自历史、草稿和搜索分别保留。
4. HeySenly依次打开四个场景，切工作表/页签、修改字幕或账期、查看依据、保存草稿；再离开模块检查右下角入口消失。
5. 在业务列表筛选、搜索并翻页，进入详情再返回；从模型、工具、知识文档等目录进入详情，检查地址与对象一致。

开发工作台、评估发布、管理首页Top5、独立员工排名、8个完整Skill和复杂业务场景继续保留。之前的官方竞品映射见`developer-workspace-v4-review.md`。

## 资料与验证

- [revision-notes-v6.md](revision-notes-v6.md)：本稿变更、体验路径与交付边界。
- [VALIDATION.md](VALIDATION.md)：本轮154项专项、85项第五稿回归、领域与全页检查、单文件验证。
- [page-coverage-v6.csv](page-coverage-v6.csv)：271页逐页核查。
- [revision-feedback-v6.csv](revision-feedback-v6.csv)：五项反馈与实现/证据对应。
- [conversation-v6-notes.md](conversation-v6-notes.md)、[heysenly-v6-notes.md](heysenly-v6-notes.md)、[routing-v6-notes.md](routing-v6-notes.md)：场景、快照与路由规则。
- [ui-audit.md](ui-audit.md)、[design-system.md](design-system.md)：视觉继承、组件规则及本稿核查。

交付为可交互的高保真HTML；页面业务数据用于设计体验。真实浏览器访问受当前策略限制，实际视觉、声音、原生软件与外部服务未联调。Node/jsdom、状态契约和CSS静态规则检查不替代这些验收。

源码继续沿用部分`*-v3`、`*-v4`文件名以保持接口兼容，交付版本为第六稿。旧报告保留作对照；当前有效证据以`VALIDATION.md`列出的文件为准。

## 复现与构建

```bash
npm ci
npm test
npm run test:dom
npm run test:v5
npm run test:v6
node tests/routing-v6-graph.cjs
python3 scripts/audit_ui_delivery.py .
python3 scripts/build-portable.py
node tests/portable-v6-smoke.cjs
```

输出：`dist/Senly_AIplatform_v6_2026-11-08.html`。
