# Senly HTML 页面

当前导航、头像、页面融合与 HeySenly 的交互规范见《工作空间交互更新.md》。二级导航按所属一级菜单固定展示，当前栏目唯一选中，按钮间距为 16px；标题后显示层级路径。对话、知识和 Workflow 使用无外层边框布局；Agent 操作过程默认折叠。HeySenly 指导默认启用，指导面板直接展示语音输入和输出，Ctrl + S + H 在页面内唤起。

页面目录包含 269 个页面：page-specs.csv 提供 206 个页面，additional-pages.json 提供 12 个页面，studio-pages.json 提供 51 个页面。页面覆盖一级至九级，使用 hash 路由。工作入口直接提供“开始新对话”，模块导航与全局搜索提供详情、配置、复核、执行记录和系统页面入口。

在项目根目录运行：

```bash
python3 -m http.server 4173 --bind 127.0.0.1 --directory design/ui/p0-html
```

浏览器访问 http://127.0.0.1:4173/#H01。页面目录通过 HTTP 读取。图片、图标、图表、编辑器和接口文档组件均使用随目录提供的资源。主要入口：Y16—Y19 桌面指导，K11 知识工作空间，F02 Workflow，T05 接口文档，T09 MCP 调试，B25 验收工作台，Z08 终端兼容矩阵。

## 页面与数据

工作台、工作空间、对话、应用中心、经营分析、库存供应链、应用开发、模型服务、知识管理、费用与桌面助手采用独立布局。其余页面依据各自业务字段使用列表、表单、资料正文、复核、编辑器、流程画布、报告、执行记录和确认布局。

fixtures.js 与 ui-data.js 保存用户明确授权的模拟业务数据，固定业务日期为 2026-11-07。应用 36 条、任务 48 条、库存 36 条、模型 24 条、知识集合 36 条，其他业务列表各至少 32 条；会话 16 条、知识分段 32 条、实验样本 120 条。员工、门店、供应商、业务编号、指标与费用均用于界面展示，不应作为实际经营、医疗、财务或授权依据。模型名称仅用于模型登记界面的样例字段，价格与能力没有作为供应商事实发布。

前端交互包括模块导航、全局搜索分页、状态筛选、8/16/32 条分页及跳页、收藏、会话历史、富文本格式、代码编辑、流程画布、节点属性、撤销重做、复核确认、库存参数传递、CSV 导出和资产 JSON 导入导出。操作记录保存在当前浏览器 localStorage 的 daslin-business-ui-v2 中。浏览器自动检查使用独立 Context 隔离操作数据。

WPS、ERP、剪映、税务网页 test 场景默认开始指导，提供编号、目标边框、指向箭头、说明卡片、员工完成确认、停止与继续。标注随目标位置及窗口尺寸更新。HeySenly 提供语音输入和朗读控制；Y20 提供目标确认；Y21 保留跨应用工作进度。

K04、K11 提供文件目录、Markdown 编辑与阅读、双链、反向链接、目录、属性、版本、导入导出和回收站。knowledge-library.js 与 studio-data.js 提供 25 份预置业务资料、9 个文件夹，包含日报表格、交接记录、补货复核、客服跟进、培训计划与知识验收等内容，业务日期覆盖 2026-11-03 至 11-08。资料均为用户授权的界面示例。版本化补充保留用户编辑和回收站内容；文件搜索覆盖正文、标签和责任人。课程、Skills、成果和材料页面保留业务操作，并提供 Markdown 工作空间入口。F02 提供 29 种节点、专属字段、连接、分支、循环归属、错误策略、撤销重做、调试与人工等待。F06—F14 提供版本、发布、触发器、变量、日志、DSL、Chatflow 功能、人工处理及观测配置。具体范围见 Workflow功能映射.md。

T02 提供 OpenAPI 编辑；T05 使用 Swagger UI 展示参数、Schema、认证和响应；T06 提供成功、参数错误、权限拒绝、限流与上游异常响应；T07—T09 提供 MCP 服务、Tools、Resources、Prompts、输入 Schema、JSON-RPC 调试与调用记录。

本目录为高保真 HTML 交互设计。没有连接 ERP、WMS、CRM、IAM、模型网关或桌面执行服务；登录、审批、调用、发送、计费和终端操作均没有真实业务效果。对话内容采用预设的业务示例，附件只选择文件与显示名称，不上传或解析文件。企业正式服务条款尚未提供，相关页面保留正式文本待提供状态。

## 素材与规范

Logo 使用用户提供的 design/ui/assets/brand/senly/senly-pixel-wordmark.png，保留透明背景与原始比例。侧栏组合 46px IP 头部容器与 138px logo，角色使用同一透明 Master。产品文字使用 Senly。标准图标使用 Lucide，图表使用 Chart.js，编辑器使用 Quill、CodeMirror 与 LogicFlow；Markdown 使用 markdown-it，内容清理使用 DOMPurify，YAML 使用 yaml，Schema 校验使用 Ajv，接口文档使用 Swagger UI。具体版本见 editor-dependencies.json。

design-system.md、design-system.pdf、tokens.json 记录当前 HTML 的组件参数。screen-design-map.csv 覆盖全部页面；asset-manifest.csv 与 page-asset-map.csv 记录资源及引用。上级设计资料保留 PRD、全量页面与状态提示词。

## 检查与维护

build_catalog.py 合并页面 CSV 与新增页面，导出 catalog.json、页面映射与素材引用，并复制本地 Chart.js。prepare_assets.py 导出既有 IP、Logo 和图标资产。build_editors.mjs 使用 esbuild 构建 editor-runtime.js，依赖位于项目根目录 .ui-work/browser/node_modules。运行 HTML 使用已附带的构建文件。

verify-workspace.js 检查全部页面在 1440、960、390 像素宽度下的 DOM、路由、导航唯一选中、栏目稳定性、间距与横向布局，并检查工作入口跳转及浏览器前进后退、知识搜索与引用、正文保存与版本、Workflow 对象、语音控件、指导步骤和快捷键。实际运行结果写入 workspace-validation.json 与 browser-validation.json。

verify-knowledge-persistence.js 检查资料数量、完整正文、重命名、编辑、文件夹变更、刷新保存和回收站。结果记录于 browser-validation.json 的 knowledge_persistence。

《功能覆盖核查.md》记录 FR01—FR39 对应界面和业务联调条件。《竞品功能比较.md》记录官方能力与当前页面。《Workflow功能映射.md》登记编排功能、节点和本地交互范围。

没有执行截图视觉审查。浏览器检查与资源审计不代表全部业务状态或真实后端验收通过。上级 2,765 个状态提示词继续作为后续工程需求来源，当前 HTML 没有宣称逐项实现这些状态。

打包脚本 finalize_delivery.py 读取通过的浏览器结果，输出 ../html-designs.zip 并验证压缩包完整性。
