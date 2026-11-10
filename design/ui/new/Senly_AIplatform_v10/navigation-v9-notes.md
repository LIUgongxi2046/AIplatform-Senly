# 第九稿导航修订记录

日期：2026-11-08。范围：编排侧栏偏好、对象详情的返回及来源、工作台栏目声明。品牌与 IP 资产不在本次修改范围。

## 改动

| 文件 | 改动 |
| --- | --- |
| `workspace-refinement.js` | 移除专注模式对全局 `compact` 的自动增删；新增全局菜单偏好同步与手动开关；F02 节点库默认展开、独立保存开合选择；菜单和节点库按钮同步无障碍状态。 |
| `app.js` | 仅将原 `#menu` 切换接入偏好处理，并在启动时恢复偏好。后续版本号和工作台 shell 接入由主任务统一处理。 |
| `navigation-v7.js` | 区分模块栏目与对象栏目；对象家族有单一返回；来源、筛选、固定版本和环境在同对象页签、面包屑及必要的关联入口间保留；处理返回循环、错误对象和无效来源；公开工作台范围接口。 |
| `navigation-v7.css` | 保持原二级导航视觉；补充节点库开关及编排两列/单列响应式规则，子项和画布轨道可收缩。 |
| `tests/navigation-v9.test.cjs` | 新增 22 项专项和完整角色页面覆盖。 |
| `tests/navigation-v8.test.cjs` | 将“对象页签无返回”的旧断言改为“对象页签单一返回”，保留菜单、权限、对象、来源和全页核查。 |
| `tests/scene-governance-v7.test.cjs` | 仅调整有 scene 的 B04 对象同级页应返回 B28 的语义断言。 |

## 可验收行为

1. 初次进入 `F02?project=inventory`，全局菜单和节点库均展开。用户分别收起任一菜单后，离开再返回不覆盖其偏好；移动菜单临时展开不改桌面选择。
2. 从带分类、状态、搜索和视图参数的 `D01` 进入项目，在七栏目及构建子栏目间切换，每页只显示一个返回，返回后恢复原目录。
3. 模型 `M04/M03/M05/M12/M08` 均保留当前 model 和同一来源。全局 `M12` 不显示对象返回。
4. Skill、公共流程、工具、接口、数据源、数据定义和运行家族执行同一规则；Skill 保留 version，接口保留 environment，运行保留 Run/Span。
5. 工具进入其接口文档后，各接口页签返回该工具；工具仍能回原工具目录。`R05→R06→R07` 保留逐层返回，不能换成另一个 Run 或 Span。
6. `D15→D07`、`D06→D05`、`F03→F02` 等真正深入的页面保留父详情返回。技术运行的节点选择保留父运行详情，而不是把另一个节点变为父页。
7. 普通知识、费用、数据、权限等模块栏目无返回；`api/model/request/scene` 等对象参数使同一路由进入详情语义时，显示一个返回。
8. 默认无筛选目录打开对象不增加冗余来源参数。筛选目录或跨目录来源才自动保存；显式合法来源继续优先使用。
9. 自身、同层错误嵌套、不同对象、越权、未知、退休和外部来源不会形成返回循环或串对象。显式空或未知编号不回退到上一次记录。

## 工作台接口

`SenlyNavigationV7.workspaceTabs(role)` 返回 `{id,label}` 数组；业务角色为 H01、W01、W06、W12、W10，开发/管理当前返回空数组。

`workspaceSection(id,role)` 只对上述业务栏目返回 `{root:'H01',activeId,tabs}`，其余返回 null。工作台 shell 对三角色 H01 另行处理。H02/H03、W07–W09、W11/W13 及独立模块不进入持续头部。业务栏目切换到没有该栏目的岗位时进入目标 H01。

## 验证与结果位置

执行：

```sh
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/navigation-v9.test.cjs
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/navigation-v8.test.cjs
NODE_PATH=/workspace/scratch/344facbcd44e/revision-work/qa-deps/node_modules node tests/scene-governance-v7.test.cjs
```

结果分别在 `tests/navigation-v9-results.json`、`tests/navigation-v8-results.json`、`tests/scene-governance-v7-results.json`。最新主专项 **22/22 通过**，覆盖 **288 页面、626 角色页面状态**；页面失败和未捕获 DOM 异常均为 **0**。记录 **13,708 条去重锚点关系**，其中 **3,713 条带参数**，另有 **125 条专项直接入口记录**及页签实点检查。导航兼容回归 **16/16 通过**，场景回归 **26/26 通过**。

`navigation-v9-coverage.json` 保持 `pages/surface/edges` 三个字段，另提供 `journeys` 专项入口记录，供总页面清单合并。`surface` 额外标注 `objectFamily` 和单一 `back`。

CSSOM 按 1440、1100、760、390 宽度检查节点库显示规则、列结构和最小宽度。此类规则检查不能证明真实浏览器几何和像素没有溢出。浏览器/CUA/Playwright 均未运行；没有截图验收或后端上线宣称。
