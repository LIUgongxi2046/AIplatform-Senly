# Senly 第七稿 · 验证记录

验证日期：2026-11-08。基于已交付第六稿；原仓库基线 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`。本稿保留前稿 271 个页面，新增 20 个登记页面，共 **291 页**。当前有效结果以下列证据为准。

## 一、本轮交互专项

| 范围 | 通过 | 证据 |
| --- | ---: | --- |
| 工作台统计、员工范围、需求提交验收与 HeySenly 管理记录 | 25 / 25 | `tests/workspace-v7-results.json` |
| 个人知识、上报快照、企业发布权限与项目检索 | 37 / 37 | `tests/knowledge-v7-results.json` |
| 项目与公共资产、接口、模型授权、技术运行、数据对象和指标依据 | 41 / 41 | `tests/developer-v7-results.json` |
| 评估项目隔离、签名失效、导出、历史与来源权限 | 14 / 14 | `tests/developer-v7-quality-results.json` |
| 场景建设、证据、验收与原周期台账 | 26 / 26 | `tests/scene-governance-v7-results.json` |
| HeySenly 软件风格、框内讲解、右侧问答、记录和快照 | 25 / 25 | `tests/heysenly-v7-results.json` |

六组共 **168 项**，报告均无失败和未捕获 DOM 异常。开发专项包含 35 个项目功能路径、12 组公共流程路径和 36 次同源指标弹窗交互；HeySenly 专项覆盖 4 个场景的 16 个引导步骤。这些是专项内部覆盖，不再重复计入 168 项。

统计卡片和明细采用同一来源。验证了 HR 编号搜索、员工与日期深链、保存过草稿的范围、筛选与文本搜索后的导出，避免“能打开但数字或对象变了”。管理者对他人需求只显示可用操作，“待我验收”只包含本人需求。

## 二、全局导航与登记页面

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 角色菜单、目录父级、面包屑、返回、全局搜索和内部目标 | 9 / 9 组通过 | `tests/navigation-v7-results.json` |
| 角色与页面组合 | 632 组全部可渲染，无 DOM 异常 | `tests/navigation-v7-coverage.json` |
| 登记页面内容、图片、链接、标识及助手入口范围 | 291 / 291 | `tests/v7-surface-audit.json` |
| 首页 IP、对话布局规则、员工排名与既有用量交互 | 19 / 19 | `tests/experience-v7-results.json` |
| 页面、素材和设计映射文件结构 | 291 页、48 项素材登记、590 条页面素材关系；错误与警告 0 | `tests/ui-delivery-v7-audit.json` |

导航扫描登记 **13,731 条去重的角色/来源页/内部锚点关系**，其中 **3,395 条携带参数**。每条引用都指向已登记页面；另外检查了页面控件目标、主操作/后续操作映射、父级存在性和父级循环。面包屑、搜索与专项中的关键入口使用实际 DOM 点击验证。

关系数量不是独立点击次数，也不表示所有业务状态组合均执行。全页检查包括默认对象、对象选择页面及合法边界状态。L06 是原有“页面未找到”恢复页面，按其真实用途核查，不将此恢复页误判为缺失。

角色导航只保留一套模块栏目；A02 的概览、运行记录和系统接入属于实际对象功能切换，继续保留。开发项目内的构建/发布/评估子功能是第三层导航，与模块栏目分开。无效显式对象不回落到其他对象，携带来源的详情优先返回合法内部来源。

## 三、领域契约

| 范围 | 通过 | 证据 |
| --- | ---: | --- |
| 业务状态、审批、幂等、回执与费用 | 21 / 21 | `tests/business-contracts-results.json` |
| 工作流、工具、外部 Agent 与发布 | 44 / 44 | `workflow-contract-validation.json` |
| 知识版本、检索与评估 | 32 / 32 | `tests/knowledge-contracts-results.json` |
| 桌面授权、输入控制与恢复 | 19 / 19 | `tests/desktop-contracts-results.json` |
| 节点运行与观测状态 | 14 / 14 | `tests/agent-observability-v3-results.json` |

五组共 **130 项**。工作流测试仅为新加入的 URL 解析补齐 Node VM 标准全局对象，未删除原断言。桌面契约的实际标准输出已保存为报告，不使用前稿报告代替。

## 四、既有交互回归

| 范围 | 通过 | 证据 |
| --- | ---: | --- |
| 会话上下文与角色隔离 | 34 / 34 | `tests/conversation-v5-results.json` |
| 16 组多轮会话、处理过程与业务对象 | 49 / 49 | `tests/conversation-v6-results.json` |
| 员工、费用、客服、供应商与终态保持 | 22 / 22 | `tests/data-consistency-v5-results.json` |
| 原开发工作台能力 | 44 / 44 | `tests/developer-v4-results.json` |
| 项目配置、构建、调试与接入闭环 | 15 / 15 | `tests/developer-v5-results.json` |
| 智能体、8 个完整 Skill、版本、试用及导出 | 31 / 31 | `tests/product-assets-v3-results.json` |
| 库存至履约、业务交接、费用、培训与发布门禁 | 12 / 12 | `tests/dom-journeys-results.json` |
| 节点链路与告警交互 | 8 / 8 | `tests/observability-dom-v3-results.json` |
| HeySenly 既有交互 | 21 / 21 | `tests/hey-v3-dom-results.json` |
| 四个复杂软件工作区 | 30 / 30 | `tests/heysenly-v6-results.json` |

以上 266 项在第七稿代码上实际运行。旧测试中的菜单数量和知识引用入口按本稿契约更新：现在只保留统一导航；对话资料引用进入 K19 固定企业只读版本；评估以明确登记项目执行。测试没有通过放开个人/企业权限来兼容旧操作。

旧 `quality-v5` 的未登记虚拟项目与旧 DOM 断言不计入通过结果，已由 `developer-v7-quality` 保留全部 14 项实质要求，并采用实际登记项目、明确 URL 与治理岗位停用来源。未列入此文件的旧报告只作历史对照。

## 五、品牌、语法与单文件

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 原品牌素材、设计令牌与基础样式 | 71 / 71 与第六稿字节一致 | `tests/brand-preservation.json` |
| 源 JavaScript 语法 | 34 / 34 | `tests/syntax-results.json` |
| CSS 语法 | 19 份通过；1 份原厂商样式解析器不支持，NOT_RUN | `tests/css-syntax-results.json` |
| 打包脚本、样式与静态资源 | 35 段脚本语法通过、20 份内联样式、外部静态资源引用 0 | `tests/portable-validation.json` |
| 完整单文件关键交互 | 15 / 15；未捕获 DOM 异常 0 | `tests/portable-dom-v7-results.json` |

35 段脚本包括 34 份源码和 1 段嵌入资产映射。原 `assets/vendor/editors.css` 使用当前 CSS 解析器不支持的 `@container`，单列 NOT_RUN；它不是本轮新增样式。

单文件抽查直接加载完整打包 HTML，覆盖业务下钻、知识三层、项目调试、接口文档、模型授权、技术运行、员工周期账、会话节点、HeySenly 问答与 IP、管理记录、场景证据弹窗及原数据保持。不是仅检查源目录。主文件大小和 SHA-256 见 `tests/portable-validation.json`。

## 六、原数据和新增数据

原 57 个 Run / 57 条 Call、2,211 组员工周期账继续保持；该账仍归集 10,205 次调用、9,348 次采用与 ¥5,381.60 已确认费用。初始 Call、周期账和完成工单哈希与第六稿相同，见 `tests/data-preservation-v7.json`。

新增设计数据按独立对象保存：16 份个人知识、11 条初始上报、4 条上报形成的企业贡献版本；12 条员工需求；14 个接口；9 条模型授权及 9 条接口授权；27 条开发调试记录；18 条助手历史及本次新增会话。已有 5 个场景、36 条证据、36 条验收登记和 48 条固定断言保持独立原记录。数量不应混加为真实调用或生产业务完成数。

专项分别比较操作前后的原知识版本、Call、周期账、库存审批/请求/回执、实验、Skill 发布版本及工具契约。新增证据、复核、上报、授权和助手草稿不改写原业务完成状态。

## 七、方法与未执行项

领域状态使用 Node；页面、事件、实际锚点、表单和本地规则使用 jsdom。图表、代码编辑器、画布几何、原生对话框与语音回调使用受控适配器；单文件 DOM 检查移除了样式。CSS 语法通过不等于像素布局通过。

真实浏览器访问受当前会话既有策略限制，状态为 **VISUAL_VERIFICATION_BLOCKED / NOT_RUN**。未使用替代浏览器、CUA、Playwright 或 headless 路径。字体排版、不同屏幕尺寸的实际截图、真实麦克风与系统语音、原生 WPS/ERP/剪辑/税务软件、企业 IAM、模型/API/MCP/A2A 外部调用和生产写入均未联调。

本交付为高保真 HTML 与本地交互契约。未把等待外部结果的状态改为成功，实际服务和运行环境仍需后续接入验证。

## 复现

```bash
npm ci
npm test
npm run test:v7
npm run test:dom
npm run test:regression
python3 scripts/audit_ui_delivery.py .
python3 scripts/build-portable.py
npm run test:portable
```

所有页面映射见 `page-coverage-v7.csv`、`route-design-map.csv` 和 `screen-design-map.csv`；逐项反馈见 `revision-feedback-v7.csv`。
