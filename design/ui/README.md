# 大药业 AI 界面规范与生图提示词

- [Senly v10 页面](new/Senly_AIplatform_v10/index.html) / [使用说明](new/Senly_AIplatform_v10/README.md) / [单文件稿](new/Senly_AIplatform_v10_2026-11-08.html)：288个页面，业务、开发、管理三个工作台，企业名称为大药业集团。
- [PRD V1.7.0](../PRD.md) / [页面与功能](../prd-prototype-map.csv) / [截图记录](../ui-v10-capture.json) / [产品功能说明书](../../docs/Senly_产品功能说明书.html)：当前页面、角色、对象地址、295张截图及企业系统验收条件。
- [首页参考图](assets/reference/overview-reference.png)：用户提供的原始参考图片，用于界面风格与IP形象参考。
- [分批生成清单](分批生成清单.md)：206个页面按优先级安排为23批，每批6—12页，附独立批次提示词与状态生成次序。
- [第01批完整提示词](batches/batch-01.md)：工作台、员工工作空间、对话、独立助手、应用中心、任务中心。
- [页面生成顺序CSV](generation-order.csv) / [状态生成顺序CSV](state-generation-order.csv)：批次、优先级及顺序以此清单为准。
- [核心主页面提示词](核心主页面提示词.md)：优先生成的12个页面，包含完整可复制提示词。
- [页面提示词分类](页面提示词分类.md) / [分类CSV](prompt-classification.csv)：七类功能与全部206个页面的生成顺序。
- [详情与操作页面分类](详情与操作页面分类.md) / [详细分类CSV](detail-classification.csv)：180个页面按主要操作分为14类，保留父页面与状态链接。
- [设计规范](design-system.md) / [规范PDF](设计规范.pdf) / [Token](tokens.json)
- [全部页面索引](全部页面提示词索引.md)：按编号、模块和一级至九级找到页面。
- [全部页面独立提示词](全部页面独立提示词.md)：206项，每项可独立复制使用。
- [页面映射](screen-design-map.csv) / [状态映射](state-design-map.csv)：父子关系、需求来源与实际文档路径。
- [需求覆盖](requirement-coverage.csv) / [流程覆盖](flow-coverage.csv)：39项功能及20条核心流程。
- [IP素材提示词](asset-prompts.md) / [来源与待核验事项](assumptions-and-open-questions.md) / [检查报告](ui-audit.md)

使用生图提示词时，附上用户提供的同一参考图片。页面提示词与状态提示词均已包含共同视觉规则，直接复制完整条目即可；每次生成单个页面的单个状态。业务资料缺失时使用明确空态，不补写经营数值或专业结论。

提示词文档以page-specs.csv、state-specs.json和design-system.md为维护来源，build_delivery.py导出页面与状态文档、覆盖表和PDF，运行证据见validation.json和structure-audit.json。当前HTML位于new/Senly_AIplatform_v10目录，页面截图位于../assets/ui-v10，当前需求与界面关系由PRD及逐页对应清单维护。

核心页面选择维护于core-selection.csv；classify_prompts.py依据当前页面文件生成分类和核心提示词合集。页面提示词更新后重新运行该脚本，检查记录见classification-validation.json。

详情页面的类别、归类依据和代表页面维护于detail-categories.json，同一分类脚本检查全部180个详情页面均有归类且没有重复。

批次安排维护于generation-batches.json；同一分类脚本同步各分类页面、CSV和batches目录，检查206个页面唯一覆盖、父页面顺序及全部状态引用。核心与其他主页面、详情页面属于页面分组；实际制图采用批次优先级P0—P3和批内顺序。
