# 交付检查

日期：2026-11-07。模式：PRD与参考原型混合；DESIGN。检查对象为设计规范、页面生图提示词及状态生图提示词。

## 范围与数量

PRD基线为FR01—FR39与WF01—WF20。页面组织采用交互推导：206个页面或独立交互界面，包括完整页面、确认弹窗及独立桌面面板；其中工作台有用户参考画面，其他205项为目标设计推导。数量不代表已有路由数量。

| 层级 | 界面数量 |
|---|---:|
| 一级 | 25 |
| 二级 | 76 |
| 三级 | 69 |
| 四级 | 20 |
| 五级 | 12 |
| 六级 | 1 |
| 七级 | 1 |
| 八级 | 1 |
| 九级 | 1 |

全部206项均有独立页面提示词及相应状态文件。FR覆盖39/39；WF清单20/20。页面分母为本次目标设计清单，业务功能分母为当前PRD；两者分别统计。状态数量与实际生成记录见validation.json。

## 检查方式

- build_delivery.py读取CSV与JSON，检查字段、唯一ID、父页面存在性、连续层级、FR范围、提示词文件引用及PDF可读取性。
- Markdown使用markdown-it-py解析，PDF使用ReportLab生成与pypdf检查文字；CSV使用标准库读取。
- 技能audit_ui_delivery.py按design模式检查规范、Token与页面清单结构；执行输出保存在structure-audit.json。
- flow-coverage.csv记录20条核心流程、返回及异常处理；跨页面操作复用原任务、单据和审批编号。
- design-system.md为规范唯一维护位置；tokens.json供后续界面开发使用。page-specs.csv维护页面内容，生成脚本输出逐页文档及整本提示词，避免多个来源分别维护。

## 交付状态

| 内容 | 状态 | 证据 |
|---|---|---|
| 设计规范及Token | CREATED | design-system.md、tokens.json |
| 页面与状态提示词 | CREATED | screens、states、两份映射CSV |
| 需求及流程映射 | CREATED | requirement-coverage.csv、flow-coverage.csv |
| PDF文本与结构 | VERIFIED | validation.json；仅限可读取性 |
| 图片生成与切图 | NOT_RUN | 用户本次要求提示词，实际生成数为0 |
| 角色Master | NOT_RUN | 目前只有参考图，asset-prompts.md提供素材提示词 |
| PDF视觉及页面视觉检查 | NOT_RUN | 遵守视觉功能限制 |
| 前端实现与业务交互验证 | NOT_RUN | 当前任务为设计文档与提示词 |
| Figma可编辑稿 | NOT_APPLICABLE | 用户本次未要求 |

结构检查通过仅证明设计文档及引用完整。生成图片、切图、响应式运行、键盘交互、真实服务、颜色对比度以及角色一致性需要在对应产物产生后分别验证。
