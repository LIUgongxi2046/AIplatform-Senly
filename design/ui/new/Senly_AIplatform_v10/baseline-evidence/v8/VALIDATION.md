# Senly 第八稿 · 验证记录

日期：2026-11-08。基于已交付第七稿，原仓库基线为 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`。按要求移除 M09–M11 三个时序预测页面，登记页面由291个变为 **288个**。本文件列出的报告是本稿有效证据；未列出的早期报告只作历史对照。

## 1. 本轮四组专项

| 检查范围 | 通过 | 报告 |
| --- | ---: | --- |
| 高保真文案、旧预测书签、研发知识权限及原账保持 | 14 / 14 | `tests/polish-v8-results.json` |
| 三角色菜单、标签视觉规则、同级返回、面包屑及内部目标 | 16 / 16 | `tests/navigation-v8-results.json` |
| 开发待办、项目目录、创建与空状态、研发授权及项目隔离 | 26 / 26 | `tests/developer-v8-results.json` |
| 研发智能体、Skill、工具、公共流程、版本、输入与输出 | 38 / 38 | `tests/technical-assets-v8-results.json` |

四组共 **94项**，失败及未捕获错误均为0。开发专项内含 **13个项目 × 35个子页面 = 455次对象路由检查**：12个初始项目，加上实际通过创建表单产生的1个项目。此矩阵是专项内部覆盖，不另外计入94项。

技术专项核对3个智能体、3个Skill、3个工具和3个公共流程。每个公共流程有8个节点、2个版本和2条历史运行；3个Skill合计6份发布快照与9条初始试用记录。分别检查输入校验、执行、缺少必填项、失败分支和结果字段。

## 2. 全页面、导航与设计交付

| 检查 | 结果 | 报告 |
| --- | --- | --- |
| 登记页面、标题、内容、图片、内部链接与全局标识 | 288 / 288，失败0 | `tests/v8-surface-audit.json` |
| 角色与页面组合 | 626组，无页面错误 | `tests/navigation-v8-coverage.json` |
| 首页IP、对话布局规则、员工目录、筛选及周期对账 | 19 / 19 | `tests/experience-v7-results.json` |
| 页面与素材交付结构 | 288页、48项素材登记、584条页面素材关系；错误及警告0 | `tests/ui-delivery-v8-audit.json` |

导航扫描登记 **13,723条去重的角色 / 来源页 / 内部锚点关系**，其中3,726条带参数，目标均已登记。另检查主操作、后续操作、控件声明目标、父级存在性和循环。该数字是内部引用数量，不是独立点击次数，也不表示穷尽所有业务状态。

关键入口使用实际DOM点击或表单提交。全页覆盖包括默认对象、对象选择器和合法边界状态；L06按原有页面恢复用途核查。二级及同级栏目无返回按钮；列表进入对象或下级记录最多保留一个返回。显式无效对象不回退到其他对象，有效内部来源及查询条件继续保留。

## 3. 上一稿业务能力回归

| 范围 | 通过 | 报告 |
| --- | ---: | --- |
| 工作台统计、本人范围、需求提交验收及助手记录 | 25 / 25 | `tests/workspace-v7-results.json` |
| 个人知识、固定上报、企业权限与项目检索 | 37 / 37 | `tests/knowledge-v7-results.json` |
| 项目、公共资产、接口、授权、运行与数据对象 | 41 / 41 | `tests/developer-v7-results.json` |
| 评估隔离、签名失效、导出、历史及来源权限 | 14 / 14 | `tests/developer-v7-quality-results.json` |
| 场景建设、证据、验收与原周期台账 | 26 / 26 | `tests/scene-governance-v7-results.json` |
| HeySenly四工作区、框内讲解、问答与记录 | 25 / 25 | `tests/heysenly-v7-results.json` |

六组共 **168项**，均在第八稿代码上运行，无失败和未捕获错误。同场景二级页签取消返回，因此场景专项改为核对正确对象面包屑；没有放宽场景身份、证据或权限检查。

## 4. 领域契约

| 范围 | 通过 | 报告 |
| --- | ---: | --- |
| 业务状态、审批、幂等、回执与费用 | 21 / 21 | `tests/business-contracts-results.json` |
| 工作流、工具、外部Agent与发布门禁 | 44 / 44 | `workflow-contract-validation.json` |
| 知识版本、检索与评估 | 32 / 32 | `tests/knowledge-contracts-results.json` |
| 桌面授权、输入控制、停止与恢复 | 19 / 19 | `tests/desktop-contracts-results.json` |
| 节点运行与观测状态 | 14 / 14 | `tests/agent-observability-v3-results.json` |

五组共 **130项**。新增企业资料使目录由25份增加至28份，明确检查新增3份发布文档和原25份保留；原列表、访问限制及版本约束继续检查。桌面报告保存本轮实际执行的19个用例；文案调整没有修改授权、输入租约、待确认结果或停止逻辑。

## 5. 既有交互回归

| 范围 | 通过 | 报告 |
| --- | ---: | --- |
| 会话上下文、自动匹配、附件与角色隔离 | 37 / 37 | `tests/conversation-v5-results.json` |
| 19组四轮会话、过程节点及业务对象 | 55 / 55 | `tests/conversation-v6-results.json` |
| 员工、费用、客服、供应商与终态保持 | 22 / 22 | `tests/data-consistency-v5-results.json` |
| 开发工作台既有能力 | 44 / 44 | `tests/developer-v4-results.json` |
| 项目配置、构建、调试与接入 | 15 / 15 | `tests/developer-v5-results.json` |
| 智能体、Skill、版本、试用和导出 | 31 / 31 | `tests/product-assets-v3-results.json` |
| 库存至履约、交接、费用、培训与发布门禁 | 12 / 12 | `tests/dom-journeys-results.json` |
| 节点链路与告警交互 | 8 / 8 | `tests/observability-dom-v3-results.json` |
| HeySenly既有交互 | 21 / 21 | `tests/hey-v3-dom-results.json` |
| 四个复杂软件工作区 | 30 / 30 | `tests/heysenly-v6-results.json` |

十组共 **275项**。固定数量按新增内容更新：12个智能体、11个Skill、19组共76轮会话和12个初始项目。原8个Skill、9个业务智能体及9个开发项目保留。新研发智能体没有生产调用或已确认费用；周期账继续逐项对账。

自动匹配特别检查“库存接口兼容”进入接口联调助手。研发会话的4轮分别呈现范围、证据、复核和交接；新任务提供自己的输入、结果和8节点过程。浏览预置历史不增加Call或生产费用。

旧 `quality-v5` 的未登记虚拟项目与旧DOM断言继续作历史对照，不计入通过数；当前质量证据由 `developer-v7-quality` 提供。

## 6. 品牌、语法与正式单文件

| 检查 | 结果 | 报告 |
| --- | --- | --- |
| 原品牌素材、设计令牌和基础样式 | 71 / 71与已交付第七稿字节一致 | `tests/brand-preservation.json` |
| 源JavaScript语法 | 35 / 35 | `tests/syntax-results.json` |
| CSS语法 | 19份通过；1份原厂商样式因解析器不支持单列NOT_RUN | `tests/css-syntax-results.json` |
| 打包脚本与资源 | 36段脚本语法通过、20份内联样式、外部静态资源引用0 | `tests/portable-validation.json` |
| 完整单文件关键交互 | 20 / 20，未捕获DOM错误0 | `tests/portable-dom-v8-results.json` |

36段脚本包含35份源码及1段资产映射。原 `assets/vendor/editors.css` 使用当前解析器不支持的 `@container`，单列NOT_RUN。CSS语法通过不等于像素布局通过。

单文件直接加载最终打包HTML，核查业务下钻、知识三层、接口文档、授权、运行、员工费用、会话节点、HeySenly和管理记录，并增加本轮菜单、待办、项目分类、研发资产及四轮会话。文件大小与SHA-256见 `tests/portable-validation.json`。

## 7. 原数据和新增内容

原 **57个Run / 57条Call、2,211组周期账**保持，仍归集 **10,205次调用、9,348次采用和¥5,381.60已确认费用**。Call、周期账、业务Case及完成工单哈希保持；原9个开发项目完整初始JSON与第七稿逐字节一致。证据见 `tests/data-preservation-v8.json` 和开发专项。

新增独立研发对象：3个项目、3个智能体、3个Skill、3个公共流程及3个项目流程、3个工具、6个接口、3份固定企业知识和3组四轮会话。初始全平台有12个项目、36条开发运行、20个接口和11项开发待办。开发运行与原服务运行、已确认调用分别记录。

原16份个人知识、11条初始上报、4条企业贡献版本保留。场景证据、验收、库存审批与回执、客服终态和员工账不被研发样本改写。研发资料、Skill及会话使用同组PR、接口版本、发布批次、测试数量和异常节点。

## 8. 方法及未执行项

状态契约使用Node与VM；页面、表单、真实内部锚点及本地规则使用jsdom。图表、编辑器、画布几何、原生对话框和语音回调使用受控适配器；单文件DOM检查移除了样式。

真实浏览器访问受当前会话既有策略限制，状态为 **VISUAL_VERIFICATION_BLOCKED / NOT_RUN**，未使用替代浏览器、CUA、Playwright或headless路径。字体、真实屏幕截图、麦克风与系统语音、原生WPS/ERP/剪辑/税务软件、企业IAM、模型/API/MCP/A2A和生产写入未进行外部联调。

交付是可操作高保真HTML与本地交互契约，没有把待外部结果改成实际执行成功。实施说明放在交付资料中，产品页面使用相应操作、权限与业务状态文案。

## 复现

```bash
npm ci
npm test
npm run test:v8
npm run test:retained
npm run test:regression
npm run test:dom
python3 scripts/audit_ui_delivery.py .
npm run build
npm run test:portable
```

完整映射见 `page-coverage-v8.csv`、`route-design-map.csv` 和 `screen-design-map.csv`；反馈见 `revision-feedback-v8.csv`。报告哈希与汇总见 `tests/v8-validation-summary.json`。
