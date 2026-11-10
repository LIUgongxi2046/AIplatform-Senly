# Senly 第六稿 · 验证记录

验证日期：2026-11-08。基于已交付第五稿；原仓库基线 `98bc5b36ec0f28ba77d8e18a688f9571926b8810`。本稿未新增登记页面，继续覆盖271页。以下为第六稿实际执行结果；保留旧模块/测试名称用于兼容与对照。

## 本轮专项

| 范围 | 通过 | 证据 |
| --- | ---: | --- |
| 工作台与 HeySenly 浮动入口 | 8 / 8 | `tests/workspace-v6-results.json` |
| 复杂会话、历史与 Agent 处理记录 | 49 / 49 | `tests/conversation-v6-results.json` |
| HeySenly 四个软件工作区 | 30 / 30 | `tests/heysenly-v6-results.json` |
| 对象下钻、返回与入口修复 | 67 / 67 | `tests/routing-v6-results.json` |

四组共 **154 项**，失败与未捕获DOM异常均为0。另有19项布局规则、顶部入口和员工排名回归。CSS盒模型复核独立检查桌面IP浮出空间、旧样式优先级及小屏文字避让，不把它计为真实屏幕测量。

## 第五稿功能回归

| 范围 | 通过 | 证据 |
| --- | ---: | --- |
| 第五稿会话与身份隔离 | 34 / 34 | `tests/conversation-v5-results.json` |
| 第五稿项目开发闭环 | 15 / 15 | `tests/developer-v5-results.json` |
| 第五稿员工、费用与业务对象 | 22 / 22 | `tests/data-consistency-v5-results.json` |
| 第五稿项目质量与发布证据 | 14 / 14 | `tests/quality-v5-results.json` |

四组85项全部在当前第六稿重新运行，不使用第五稿旧结果代替。

## 既有业务与交互回归

| 范围 | 通过 | 证据 |
| --- | ---: | --- |
| 业务状态契约 | 21 / 21 | `tests/business-contracts-results.json` |
| 工作流、工具和发布契约 | 44 / 44 | `workflow-contract-validation.json` |
| 知识版本与评估契约 | 32 / 32 | `tests/knowledge-contracts-results.json` |
| 桌面授权与输入控制契约 | 19 / 19 | `tests/desktop-contracts-results.json` |
| 节点观测状态与身份契约 | 14 / 14 | `tests/agent-observability-v3-results.json` |
| 关键业务交互 | 12 / 12 | `tests/dom-journeys-results.json` |
| 角色菜单与全局入口 | 9 / 9 | `tests/experience-v3-results.json` |
| Agent 与 Skills | 31 / 31 | `tests/product-assets-v3-results.json` |
| 节点链路与告警 | 8 / 8 | `tests/observability-dom-v3-results.json` |
| HeySenly 既有语音与弹窗状态 | 21 / 21 | `tests/hey-v3-dom-results.json` |
| 本稿布局规则与既有员工排名 | 19 / 19 | `tests/experience-v6-results.json` |
| 开发工作台 | 44 / 44 | `tests/developer-v4-results.json` |
| 复杂业务场景 | 23 / 23 | `tests/business-scenarios-v4-results.json` |

前五组为130项领域契约。`test-desktop-contracts.cjs`输出JSON到标准输出，本记录保存的是本轮完整`npm test`中的实际输出；其他报告由各脚本写入。

## 路由图、实际点击与覆盖边界

- 271个登记页面；273个角色与页面组合，首页分别覆盖业务、开发、管理角色。
- 1,912条去重导航边，其中589条携带对象参数。它们包括菜单、页面锚点、明确目标的行操作、配置弹窗和经点击验证的搜索入口，不能解释成1,912次独立业务提交。
- 实际点击另验：88条能力目录行、16组会话中的64个结果/节点对象入口、10名员工行及其原Call/Run。
- 40个页面在初始扫描中没有页面直链，分别属于条件步骤、表单结果、独立功能地址和保留页面；现有全局搜索全部实际点击可达。没有因此新增重复的二级导航。
- 图审中的未注册目标、未知对象链接、不可达页面和DOM异常均为0。它证明登记页面的可达性及被测对象路径一致，不表示所有业务状态组合都已执行。

详细口径见`routing-v6-notes.md`、`tests/routing-v6-graph.json`和`tests/routing-v6-results.json`。

## 全页面、素材与单文件

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 页面注册与渲染 | 271 / 271 | `tests/dom-routes-results.json` |
| 按角色逐页内容、图片、链接和浮动入口 | 271 / 271；缺图、无效链接、全局说明性标识、按钮范围错误、未捕获DOM错误均为0 | `tests/v6-surface-audit.json` |
| AI能力域 | 93页、15组数据与边界检查 | `tests/capability-scenarios-v4-report.json` |
| 既有业务等领域 | 140页覆盖保留并回归 | `tests/business-scenarios-v4-coverage.json` |
| 系统与恢复页 | 18页、5组检查 | `tests/l-pages-v4-report.json` |
| 原品牌素材、设计令牌与基础样式 | 71 / 71与第五稿逐字节一致 | `tests/brand-preservation.json` |
| 源文件JavaScript语法 | 29 / 29 | `tests/syntax-results.json` |
| CSS语法 | 15份通过、1份原厂商CSS因解析器限制未执行 | `tests/css-syntax-results.json` |
| 单文件脚本与静态资源 | 30段脚本通过、16份内联样式、外部静态资源0 | `tests/portable-validation.json` |
| 单文件DOM/JavaScript抽查 | 9 / 9 | `tests/portable-dom-v6-results.json` |

30段单文件脚本包含29份源码脚本及1段资产映射。原`assets/vendor/editors.css`使用当前解析器不支持的`@container`，字节与第五稿相同，单独标记`NOT_RUN`。

单文件抽查覆盖冷启动与原IP、排名与周期账、员工深链、开发调试、知识/流程/业务/观测/语音页面、多轮历史恢复、节点弹窗、视频工作区及嵌入素材。不是仅对源目录做检查。

## 原数据保持

第五稿保存的初始状态哈希与本轮新初始化状态一致：原57条Call、2,211组员工周期账、已完成工单CS-1107-0066。证据为`tests/data-preservation-v6.json`；每项指向原报告与当前会话专项的真实快照哈希。

本轮会话与场景测试另比较操作前后的原Call、周期账、全部库存审批/请求/履约和已完成工单。扩充历史不增加共享Run或计费记录：初始仍57个Run、57条Call；周期账仍10,205次调用、9,348次采用、确认费用¥5,381.60。未知回执保持未知，查询继续使用原请求，不借场景草稿重写原记录。

## 验证方法与未执行项

状态契约使用Node；页面、事件、路由及本地规则使用jsdom。图表、代码/富文本编辑器、画布几何、原生对话框和语音回调采用受控适配器；单文件DOM抽查移除样式。以上均不构成实际浏览器像素、字体、响应式或声音验收。

真实浏览器访问受既有策略限制，状态为 **VISUAL_VERIFICATION_BLOCKED / NOT_RUN**；未使用替代浏览器路径。真实麦克风、系统语音、原生WPS/ERP/剪映/税务软件、企业IAM、模型/MCP/A2A调用、生产发布与企业业务写入均未联调。交付为高保真HTML和本地交互规则，外部服务的等待状态没有被当作成功。

## 复现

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

完整页面表为`page-coverage-v6.csv`；逐条反馈映射为`revision-feedback-v6.csv`。入口HTML使用独立的第六稿本地工作记录键，不覆盖前稿文件或记录。
