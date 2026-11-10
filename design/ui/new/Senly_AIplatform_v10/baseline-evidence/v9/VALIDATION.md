# Senly 第九稿 · 验证记录

日期：2026-11-08。基于已交付第八稿；原仓库基线 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`。本轮保留288个登记页面，落实工作台共享头部、编排默认展开、知识分类与标识、详情返回和卡片间距5项反馈。下列证据均来自本稿执行；目录中未列出的旧版报告仅供历史对照。

## 1. 本轮专项

| 范围 | 通过 | 证据 |
| --- | ---: | --- |
| 工作台共享头部、原IP节点、角色边界与冷启动 | 19 / 19 | `tests/workspace-shell-v9-results.json` |
| 详情来源、同对象页签、深层返回、侧栏及角色路由 | 22 / 22 | `tests/navigation-v9-results.json` |
| 部门、保密等级、组合筛选、权限、版本及原文保持 | 26 / 26 | `tests/knowledge-v9-results.json` |
| 全页卡片留白、网格外边距及响应式CSS规则 | 8 / 8 | `tests/layout-v9-results.json` |
| 高保真文案、旧预测书签、研发知识权限及原账保持 | 14 / 14 | `tests/polish-v9-results.json` |

五组共89项，失败0。工作台专项含37个非工作台边界、5个冷启动链接及角色切换；不将这些内部组合重复计为独立测试项。业务工作台已有5个栏目，开发和管理首页保持各自身份，没有为其虚增栏目。

## 2. 全页面、导航与间距

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 页面、标题、内容、图片引用、内部链接及全局标识 | 288 / 288；无失败、缺页链接、缺失图片或全局提示标识 | `tests/v9-surface-audit.json` |
| 角色与页面组合 | 626组；无页面错误 | `tests/navigation-v9-coverage.json` |
| 内部引用 | 13,708条去重的角色/来源/锚点关系，其中3,713条带参数 | 同上 |
| 定向导航检查 | 125组对象、来源、同级或深层入口 | 同上 `journeys` |
| 卡片与区块间距 | 991个卡片实例、441处相邻边界；规则问题0 | `tests/layout-v9-results.json`、`tests/layout-v9-coverage.json` |
| 设计交付结构 | 288页、48项素材、588条页面素材关系；错误及警告0 | `tests/ui-delivery-v9-audit.json` |

锚点数量是内部引用覆盖，不是独立点击次数，也不代表穷尽业务状态。关键对象路径实际进行DOM点击与表单提交。普通模块栏目无多余返回；进入对象后保持一个返回，同一对象内切换延续来源，深层节点保留直接上级。

间距检查先定位B04、B15、I11、C02、G03、U06中9处缺少留白的代表性边界，再全页扫描。使用CSSOM在1440、1100、760、390宽度规则下核对；区块24px、网格20px、密集16px，小屏20/16/12px。不把CSS规则核对称为浏览器测量或截图验收。

## 3. 保留能力回归

| 范围 | 通过 | 证据 |
| --- | ---: | --- |
| 开发待办、项目目录和项目内路由 | 26 / 26 | `tests/developer-v8-results.json` |
| 技术研发智能体、Skill、工具、流程、接口及知识 | 38 / 38 | `tests/technical-assets-v8-results.json` |
| 工作台与统计下钻 | 25 / 25 | `tests/workspace-v7-results.json` |
| 个人知识、上报、企业只读及审核 | 37 / 37 | `tests/knowledge-v7-results.json` |
| 开发、接口、模型授权、质量与运行 | 41 / 41 | `tests/developer-v7-results.json` |
| 项目评估、报告归属和发布证据 | 14 / 14 | `tests/developer-v7-quality-results.json` |
| 需求、场景建设与治理 | 26 / 26 | `tests/scene-governance-v7-results.json` |
| HeySenly记录与四个应用工作区 | 25 / 25 | `tests/heysenly-v7-results.json` |
| IP、对话布局规则、员工目录及周期对账 | 19 / 19 | `tests/experience-v7-results.json` |

开发目录测试含12个初始项目和1个通过表单新建的项目，共455次项目子页路径检查，归入26项专项内部。调整旧测试的链接断言时，仍精确核对目标路由和全部业务参数，只接受新增的一个合法返回来源，并补充实际前进和返回点击；未放松对象、金额、权限或快照断言。

## 4. 核心契约与业务链路

| 契约 | 通过 | 证据 |
| --- | ---: | --- |
| 业务状态与审批 | 21 / 21 | `tests/business-contracts-results.json` |
| 工作流图、版本与执行 | 44 / 44 | `workflow-contract-validation.json` |
| 知识版本、检索与评估 | 32 / 32 | `tests/knowledge-contracts-results.json` |
| HeySenly授权、会话与动作边界 | 19 / 19 | `tests/desktop-contracts-results.json` |
| Agent节点观测与恢复 | 14 / 14 | `tests/agent-observability-v3-results.json` |

上述核心契约共130项。另执行275项原业务链路回归：对话v5 37项、对话v6 55项、数据一致性22项、开发v4 44项、开发v5 15项、资产31项、端到端DOM路径12项、观测DOM 8项、HeySenly DOM 21项、HeySenly v6 30项，全部通过。对应报告为 `tests/conversation-v5-results.json`、`conversation-v6-results.json`、`data-consistency-v5-results.json`、`developer-v4-results.json`、`developer-v5-results.json`、`product-assets-v3-results.json`、`dom-journeys-results.json`、`observability-dom-v3-results.json`、`hey-v3-dom-results.json`、`heysenly-v6-results.json`。

## 5. 数据与品牌保持

- 71份品牌相关文件与冻结第八稿SHA-256一致，包括原Logo、IP、设计令牌和基础样式，见 `tests/brand-preservation.json`。
- 独立新启动v8/v9后，原Calls、全部Case、2,211组周期账、12个项目完整对象及已完成工单完全一致。57个Run只有99处初始化时产生的事件时间不同；逐路径确认差异均为 `events[].at` 后仅对这些时间归一化，其余字段完整一致。见 `tests/data-preservation-v9.json`，包含全部归一化路径与原值。
- 28份知识来源正文、27份原发布完整快照及4份上报发布完整快照逐项SHA一致。原《体育西店经营日报 · 11月7日》未发布，因此未人为补出第28份原发布快照。三角色访问矩阵保持，见知识v9专项与基线。
- 部门和保密等级采用独立元信息，不重写原发布正文和指纹。新上报固定提交时元信息，个人后续编辑不改写原提交。

## 6. 最终单文件

构建 `dist/Senly_AIplatform_v9_2026-11-08.html` 后直接载入其中的内嵌代码进行25组DOM交互检查，25/25通过，未捕获错误0。覆盖三角色首页、统计下钻、知识、对话、开发项目、接口文档、模型授权、运行、员工排名、HeySenly及本轮5项变化。证据：`tests/portable-dom-v9-results.json`。

| 静态检查 | 结果 |
| --- | --- |
| 源JavaScript解析 | 36 / 36 |
| 内嵌JavaScript解析 | 37 / 37，含资源映射 |
| 源CSS解析 | 21份通过；1份原vendor样式含解析器不支持的 `@container`，标记NOT_RUN |
| 内嵌CSS | 22份 |
| 外部静态资源依赖 | 0 |

体积、SHA-256和内嵌清单见 `tests/portable-build.json`、`tests/portable-validation.json`。最终汇总见 `tests/v9-validation-summary.json`。本轮计入汇总的分组测试共770项，全部通过；页面状态、引用关系、455条项目路径和数据保持对照不重复计入测试项数。导航v8兼容专项也通过16项，但由v9专项覆盖，不重复计入770项。

## 7. 有效边界

验证环境为Node/VM/jsdom、状态契约、静态解析和CSSOM。DOM用例为图表、代码编辑器、图形画布、对话框、几何和声音能力提供替身；最终单文件DOM测试移除样式，布局规则由独立CSSOM专项检查。

真实浏览器视觉路径受当前会话既有策略限制，**VISUAL_VERIFICATION_BLOCKED / NOT_RUN**。未通过其他浏览器、截图、无头浏览器或替代路径绕过；跨设备像素、字体实际渲染、真实麦克风与语音输出、原生软件、企业外部服务联调均未执行。以上结果不能替代这些验收。
