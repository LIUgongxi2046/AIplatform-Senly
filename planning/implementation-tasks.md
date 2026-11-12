# Senly / HeySenly 实施任务

日期2026-11-11；模式BACKLOG；本文件为任务状态唯一来源。当前用户已授权按规划持续开发，开发阶段完成后执行S009测试。另一窗口规划已完成，正式工程从S008-C01开始执行。本计划包含8项共享工程任务、39项功能工单、6项企业准备任务及6项独立验证任务。开发记录路径已分配，S008在开始实施对应任务时创建正文。

2026-11-11当前用户授权全部使用模拟接口和模拟数据。本轮开发与S009测试的环境范围为SIMULATED，包含ENV01—ENV06的身份、存储、模型、业务接口、资料、设备状态和接收角色。全部任务、需求、页面及异常流程继续保留。模拟服务通过正式接口进入业务流程，保存可重新读取的记录，支持配置版本、失败、取消、未知、重复请求、撤权及恢复。外部接口使用独立模拟适配器，环境配置明确选择模拟能力；错误正常报告。任务验收注明SIMULATED范围，生产环境的账号、许可、签名、真实调用和业务接收证据单独保留NOT_RUN。生产资料缺失不阻止本轮开发与测试。S009继续等待S008开发完成后启动。

## 1. 输入、状态与共用工单字段

必读`@AGENTS.md`、`@planning/完成目标.md`、`@planning/验收映射.md`、`@design/PRD.md`、`@design/HLD.md`、`@design/LLD-DATA.md`、`@design/LLD-BACK.md`、`@design/LLD-AGENT.md`、`@design/LLD-FRONT.md`、`@design/lld/shared.schema.json`、`@design/TRB评审报告.md`及`@docs/development/index.md`。各工单补充章节、对象和前置产物；这些实际路径共同构成每项工单的必需上下文，不能仅阅读任务标题后编码。

前端必读`@design/prd-prototype-map.csv`、`@design/ui/new/Senly_AIplatform_v10/index.html`、`@design/ui/new/Senly_AIplatform_v10/tokens.json`、`@design/ui/new/Senly_AIplatform_v10/design-system.md`、`@design/ui/new/Senly_AIplatform_v10/workspace-shell-v9.css`、`@design/ui/new/Senly_AIplatform_v10/layout-v9.css`及CSV登记的source_files。原型参考图位于`design/assets/ui-v10/`，按本功能关联行的screenshot定位，工单另给一个代表路径。基础视口1440×1000、助手420×720；验证600/760/960/1100/1280px适用断点、键盘和缩放。当前禁止主动视觉操作，原图比较保持NOT_RUN，源码和行为检查正常执行。

| 共用字段 | 每项工单的明确规则 |
|---|---|
| 需求来源 | 当前用户规划要求；PRD对应FR、WP、全部BDD和AC；HLD/LLD及TRB当前条件 |
| acceptance_ids | 功能任务使用AX-FRxx，精确成员由验收映射表登记；共享任务使用AC-Cxx；企业准备使用AC-ENVxx；独立验证使用AC-Vxx |
| 相关开发记录 | 本次检索planning/及docs/，未发现已有逐任务开发记录；首项实施创建所分配主记录，后续检索并引用前置任务的真实记录 |
| depends_on | 总表列出实现前置任务；取其本工单明确需要的Schema、接口、代码和通过的针对性检查，不要求提前完成其跨月业务观察；必要产物分别登记SATISFIED/PENDING |
| 运行与发布前置 | ENV列仅限制相应真实调用、数据、设备或发布；不能一律阻止内部实现。缺少必要业务语义时仅暂停依赖该语义的实现 |
| 状态 | 任务状态以第2节总表为唯一来源；验收及工程产物按实际证据登记。每个步骤后维护实际结果，不能由父任务标题推断完成 |
| 工程步骤 | Data→Backend→Agent→Frontend→Integration；只依赖明确前置产物。纯展示组件可在类型和Token稳定后实施，真实绑定等待服务；不适用步骤在工单说明 |
| 修改范围 | 功能总表module对应services/platform/src/senly/{module}/、apps/web/src/features/{module}/、tests/acceptance/{task_id}/及唯一开发记录；迁移由C03指定顺序。终端任务追加apps/desktop/、apps/browser-extension/、services/device-executor/的所属模块 |
| 共享文件 | C01维护依赖和锁文件、工程配置；C02维护Schema/OpenAPI/生成类型；C03维护迁移及运行基础；C04维护请求授权基础；C05维护路由和共用UI；C07维护IPC；C08维护CI和部署基础。功能任务通过同一执行者协调更新，不复制规范 |
| 业务衔接 | 每张工单明确生产者、使用方、触发时点和完成证据；配置必须被实际使用，记录必须持久重读，专业/业务结果必须由对应权威接收 |
| 风险与恢复 | Schema采用兼容扩展、获准数据迁移、逐项核验、消费者切换；失败停止切换。外部写入核查原请求，撤权始终生效；代码恢复仅使用文件编辑工具 |
| 验收入口 | 实施前编写对应BDD，登记实际命令和环境；命令约定见第8节。任何计划命令当前均未作为业务通过证据 |
| 文档完成 | 唯一development_record、索引、当前实现、影响的设计和知识说明必须更新；检查未完成项和证据版本后才可ACCEPTED |
| 人日估算 | 总表为PROPOSED工程人日区间，包含编码、迁移、功能BDD、评审与逐任务资料；不含采购/企业等待、独立验证和观察窗口，不能直接当作日历天数 |

## 2. 任务总表与实际依赖

### 2.1 共享工程任务

| task_id | 交付对象 | depends_on | ENV | 人日下限 | 人日上限 | state | development_record |
|---|---|---|---|---:|---:|---|---|
| S008-C01 | 工程目录、依赖与命令 | NONE | NONE | 5 | 8 | ACCEPTED | docs/development/S008-C01.md |
| S008-C02 | 完整类型、API与发布Schema | S008-C01 | NONE | 8 | 12 | IMPLEMENTED | docs/development/S008-C02.md |
| S008-C03 | 数据迁移、持久调度与事务事件 | S008-C02,S008-C04 | ENV01 | 12 | 18 | IMPLEMENTED | docs/development/S008-C03.md |
| S008-C04 | 请求身份、资源授权及秘密引用基础 | S008-C02 | ENV01 | 8 | 12 | IMPLEMENTED | docs/development/S008-C04.md |
| S008-C05 | Web外壳、表单、缓存与事件客户端 | S008-C02 | NONE | 12 | 18 | IMPLEMENTED | docs/development/S008-C05.md |
| S008-C06 | Agent治理与隔离执行基础 | S008-C03,S008-FR07 | ENV03,ENV04,ENV06 | 12 | 18 | TODO | docs/development/S008-C06.md |
| S008-C07 | Electron、扩展与本地执行协议基础 | S008-C02,S008-C04 | ENV05 | 18 | 28 | IMPLEMENTED | docs/development/S008-C07.md |
| S008-C08 | CI、真实证据采集及部署基础 | S008-C01 | ENV01 | 8 | 12 | IN_PROGRESS | docs/development/S008-C08.md |

### 2.2 功能工单

每行S008-FRxx的acceptance_ids为同编号AX-FRxx；开发记录路径为显式登记值。功能工单在第5节给出五项实施步骤和可观察DoD。全部关联页面和协同操作纳入验收映射，不以代表页面替代完整集合。

| task_id | FR | WP | module | depends_on | ENV | 人日下限 | 人日上限 | state | development_record |
|---|---|---|---|---|---|---:|---:|---|---|
| S008-FR01 | FR01 | WP03 | conversation | S008-FR08,S008-C06,S008-FR30,S008-C05 | ENV01,ENV03,ENV04,ENV06 | 12 | 18 | TODO | docs/development/S008-FR01.md |
| S008-FR02 | FR02 | WP06 | analysis | S008-FR10,S008-C06,S008-FR30,S008-FR11 | ENV02,ENV03,ENV06 | 10 | 16 | TODO | docs/development/S008-FR02.md |
| S008-FR03 | FR03 | WP06 | inventory | S008-FR10,S008-FR29,S008-C06,S008-FR30,S008-FR11 | ENV02,ENV03,ENV06 | 12 | 18 | TODO | docs/development/S008-FR03.md |
| S008-FR04 | FR04 | WP06 | inventory | S008-FR03,S008-FR09 | ENV02,ENV06 | 8 | 12 | TODO | docs/development/S008-FR04.md |
| S008-FR05 | FR05 | WP06 | inventory | S008-FR04 | ENV02,ENV06 | 10 | 16 | TODO | docs/development/S008-FR05.md |
| S008-FR06 | FR06 | WP06 | inventory | S008-FR05,S008-FR30 | ENV02,ENV06 | 10 | 16 | TODO | docs/development/S008-FR06.md |
| S008-FR07 | FR07 | WP02 | model_gateway | S008-C03,S008-C04,S008-C05 | ENV01,ENV03 | 18 | 28 | IN_PROGRESS | docs/development/S008-FR07.md |
| S008-FR08 | FR08 | WP03 | knowledge | S008-FR15,S008-C04,S008-C05 | ENV03,ENV04,ENV06 | 18 | 28 | TODO | docs/development/S008-FR08.md |
| S008-FR09 | FR09 | WP04 | integration | S008-C03,S008-C04,S008-C05 | ENV02 | 14 | 22 | TODO | docs/development/S008-FR09.md |
| S008-FR10 | FR10 | WP04 | semantic | S008-FR28,S008-FR29 | ENV02,ENV06 | 10 | 16 | TODO | docs/development/S008-FR10.md |
| S008-FR11 | FR11 | WP05 | catalog | S008-C06,S008-FR09,S008-FR13,S008-FR31,S008-FR08,S008-FR10,S008-C05 | ENV01,ENV02,ENV03,ENV06 | 24 | 36 | TODO | docs/development/S008-FR11.md |
| S008-FR12 | FR12 | WP02 | runtime | S008-C03,S008-C05 | ENV01 | 16 | 24 | IN_PROGRESS | docs/development/S008-FR12.md |
| S008-FR13 | FR13 | WP02 | observability | S008-C03,S008-FR07,S008-C06,S008-C05,S008-C08 | ENV01,ENV03,ENV06 | 22 | 34 | TODO | docs/development/S008-FR13.md |
| S008-FR14 | FR14 | WP01 | identity | S008-C04,S008-C05 | ENV01 | 14 | 22 | IN_PROGRESS | docs/development/S008-FR14.md |
| S008-FR15 | FR15 | WP03 | parsing | S008-C03,S008-FR07,S008-C05 | ENV03,ENV04,ENV06 | 18 | 28 | TODO | docs/development/S008-FR15.md |
| S008-FR16 | FR16 | WP11 | forecast | S008-C02,S008-C05 | NONE | 3 | 5 | TODO | docs/development/S008-FR16.md |
| S008-FR17 | FR17 | WP09 | pharmacy | S008-FR01,S008-FR11,S008-FR30 | ENV02,ENV03,ENV04,ENV06 | 10 | 16 | TODO | docs/development/S008-FR17.md |
| S008-FR18 | FR18 | WP09 | suppliers | S008-FR15,S008-FR09,S008-FR11,S008-FR30 | ENV02,ENV04,ENV06 | 10 | 16 | TODO | docs/development/S008-FR18.md |
| S008-FR19 | FR19 | WP09 | training | S008-FR08,S008-FR11,S008-FR31 | ENV03,ENV04,ENV06 | 10 | 16 | TODO | docs/development/S008-FR19.md |
| S008-FR20 | FR20 | WP10 | support | S008-FR09,S008-FR11,S008-FR30,S008-FR31 | ENV02,ENV03,ENV04,ENV06 | 12 | 18 | TODO | docs/development/S008-FR20.md |
| S008-FR21 | FR21 | WP10 | membership | S008-FR20,S008-FR29 | ENV02,ENV04,ENV06 | 12 | 18 | TODO | docs/development/S008-FR21.md |
| S008-FR22 | FR22 | WP10 | recall | S008-FR29,S008-FR09,S008-FR30,S008-FR11 | ENV02,ENV04,ENV06 | 12 | 20 | TODO | docs/development/S008-FR22.md |
| S008-FR23 | FR23 | WP11 | replenishment | S008-FR06,S008-FR10,S008-FR29,S008-FR11,S008-FR33 | ENV02,ENV03,ENV06 | 18 | 28 | TODO | docs/development/S008-FR23.md |
| S008-FR24 | FR24 | WP12 | followup | S008-FR17,S008-FR09,S008-FR30,S008-FR11 | ENV02,ENV04,ENV06 | 12 | 18 | TODO | docs/development/S008-FR24.md |
| S008-FR25 | FR25 | WP12 | prescription | S008-FR17,S008-FR15,S008-FR09,S008-FR30 | ENV02,ENV04,ENV06 | 12 | 18 | TODO | docs/development/S008-FR25.md |
| S008-FR26 | FR26 | WP07 | opportunities | S008-C03,S008-C04,S008-C05 | ENV06 | 10 | 16 | TODO | docs/development/S008-FR26.md |
| S008-FR27 | FR27 | WP07 | readiness | S008-FR26,S008-FR30 | ENV06 | 12 | 18 | TODO | docs/development/S008-FR27.md |
| S008-FR28 | FR28 | WP04 | data | S008-C03,S008-C04,S008-C05 | ENV02,ENV04 | 16 | 24 | TODO | docs/development/S008-FR28.md |
| S008-FR29 | FR29 | WP04 | ontology | S008-FR28,S008-FR09 | ENV02,ENV06 | 14 | 22 | TODO | docs/development/S008-FR29.md |
| S008-FR30 | FR30 | WP07 | cases | S008-C03,S008-C04,S008-C05 | ENV01,ENV02,ENV06 | 16 | 24 | TODO | docs/development/S008-FR30.md |
| S008-FR31 | FR31 | WP05 | assets | S008-C03,S008-C04,S008-C05 | ENV03,ENV04,ENV06 | 14 | 22 | TODO | docs/development/S008-FR31.md |
| S008-FR32 | FR32 | WP07 | acceptance | S008-FR13,S008-FR27,S008-FR31,S008-C08 | ENV01,ENV06 | 12 | 18 | TODO | docs/development/S008-FR32.md |
| S008-FR33 | FR33 | WP07 | adoption | S008-FR32 | ENV06 | 12 | 18 | TODO | docs/development/S008-FR33.md |
| S008-FR34 | FR34 | WP08 | desktop | S008-C07,S008-FR12,S008-FR39 | ENV01,ENV05,ENV06 | 18 | 28 | TODO | docs/development/S008-FR34.md |
| S008-FR35 | FR35 | WP08 | context | S008-FR34,S008-FR15,S008-FR07 | ENV03,ENV04,ENV05 | 20 | 30 | TODO | docs/development/S008-FR35.md |
| S008-FR36 | FR36 | WP08 | guidance | S008-FR35,S008-C06 | ENV03,ENV05,ENV06 | 22 | 34 | TODO | docs/development/S008-FR36.md |
| S008-FR37 | FR37 | WP08 | device_actions | S008-FR35,S008-FR09,S008-C06 | ENV02,ENV05,ENV06 | 24 | 36 | TODO | docs/development/S008-FR37.md |
| S008-FR38 | FR38 | WP08 | personal | S008-FR12,S008-FR31,S008-FR30,S008-C06,S008-FR34 | ENV01,ENV03,ENV04,ENV05,ENV06 | 22 | 32 | TODO | docs/development/S008-FR38.md |
| S008-FR39 | FR39 | WP08 | fleet | S008-C07,S008-FR14,S008-C05,S008-C08 | ENV01,ENV05 | 20 | 30 | TODO | docs/development/S008-FR39.md |

### 2.3 企业准备任务

企业任务由相应岗位提供真实信息，当前执行者核验并登记；本次没有向任何岗位发送消息。姓名、承诺日期及企业答复均UNKNOWN。准备任务可以独立推进，不作为全部工程任务的统一实现前置。

| task_id | acceptance_ids | 来源与责任 | 具体交付及解除条件 | depends_on | state | 记录路径 |
|---|---|---|---|---|---|---|
| ENV01 | AC-ENV01 | HLD-U01 / TRB C01；基础设施、安全 | 获准网络、IAM协议与真实测试账号、组织和服务身份、证书、秘密引用及开发/验证/生产隔离；实际连接证据 | NONE | TODO | docs/readiness/ENV01.md |
| ENV02 | AC-ENV02 | HLD-U02 / TRB C02；业务系统负责人 | 每个源系统读写Schema、审批责任、业务唯一键、原结果查询、回调认证、限流及获准测试记录；逐动作登记 | NONE | TODO | docs/readiness/ENV02.md |
| ENV03 | AC-ENV03 | HLD-U03 / TRB C03；模型与预算 | 获准模型版本、端点、处理区域、许可、usage/账单、价格及预算；真实调用和核对证据 | NONE | TODO | docs/readiness/ENV03.md |
| ENV04 | AC-ENV04 | HLD-U04 / TRB C04；安全及资料所有者 | 真实资料许可、用途、敏感分类、原文保存与删除策略、外部处理条件及MinerU制品许可；按资料类别确认 | NONE | TODO | docs/readiness/ENV04.md |
| ENV05 | AC-ENV05 | HLD-U05 / TRB C05；终端负责人 | OS/浏览器/VDI/软件及安全产品矩阵、获准设备、系统API、签名设施、安装权限和支持责任 | NONE | TODO | docs/readiness/ENV05.md |
| ENV06 | AC-ENV06 | HLD-U06 / TRB C06；业务、质量、财务及运维 | 全部启用领域的真实任务集合、专业阈值、资源和接收人、观察窗口、容量、成本和支持安排；执行前固定版本 | NONE | TODO | docs/readiness/ENV06.md |

### 2.4 独立验证任务

各验证任务按不可变release_manifest保存批次结果，当前完整任务范围保持全部适用要求。M4可取得P0批次结果；父验证任务只有完整当前范围满足才ACCEPTED。列出的depends_on为进入验证工作的工程前置；每个被测功能还必须具备自己的实现与ENV条件。

完成依赖独立于开始验证的条件：V01—V04最终ACCEPTED要求ALL-S008当前适用实现与对应检查全部满足；ALL-S008精确指第2.1/2.2节47项任务。V05的发布完成依赖V01—V04当前manifest范围全部通过；V06依赖ALL-S008及V01—V05。允许按批次逐项验证，但不能使用一次局部检查关闭父任务。生产发布必须同时具备业务成功、安全、性能、恢复和运行支持证据。

| task_id | acceptance_ids | depends_on | ENV | 人日下限 | 人日上限 | state | 修改范围与记录 |
|---|---|---|---|---:|---:|---|---|
| S009-V01 | AC-V01 | S008-FR12,S008-FR13,S008-FR32 | ENV01,ENV02,ENV03,ENV04,ENV05,ENV06 | 30 | 45 | TODO | tests/acceptance/、docs/verification/S009-V01.md |
| S010-V02 | AC-V02 | S008-FR14,S008-FR09,S008-FR35,S008-FR37 | ENV01,ENV02,ENV04,ENV05 | 15 | 25 | TODO | tests/security/、docs/verification/S010-V02.md |
| S009-V03 | AC-V03 | S008-FR13,S008-FR36,S008-FR39 | ENV01,ENV03,ENV05,ENV06 | 12 | 20 | TODO | tests/performance/、docs/verification/S009-V03.md |
| S011-V04 | AC-V04 | S008-C08,S008-FR12,S008-FR13,S008-FR28,S008-FR39 | ENV01,ENV02,ENV03,ENV04,ENV05 | 12 | 20 | TODO | deploy/、tests/recovery/、docs/verification/S011-V04.md |
| S011-V05 | AC-V05 | S010-V02,S009-V03,S011-V04,S008-FR32,S008-FR39 | ENV01,ENV05,ENV06 | 10 | 16 | TODO | deploy/、docs/operations/、docs/verification/S011-V05.md |
| S009-V06 | AC-V06 | S009-V01,S011-V05,S008-FR11,S008-FR31,S008-FR32,S008-FR33 | ENV01,ENV02,ENV03,ENV04,ENV05,ENV06 | 15 | 25 | TODO | docs/acceptance/、docs/operations/、docs/verification/S009-V06.md |

## 3. 依赖、批次与资源

```mermaid
flowchart TD
    C01["C01工程与C08证据环境"] --> C02["C02类型与API"]
    C02 --> C04["C04身份基础"]
    C04 --> C03["C03持久运行"]
    C02 --> C05["C05 Web外壳"]
    C04 --> C07["C07原生协议"]
    C03 --> F07["FR07模型与预算"]
    F07 --> C06["C06 Agent治理"]
    F07 --> K["FR15解析、FR08知识、FR01查询"]
    C03 --> D["FR09工具、FR28来源、FR29规则、FR10指标"]
    C03 --> B["FR30事项、FR26机会、FR27就绪、FR31资产"]
    C06 --> A["FR13评估与FR11发布"]
    D --> A
    B --> A
    A --> I["FR02经营、FR03—06库存"]
    C07 --> T["FR39终端、FR34入口、FR35上下文"]
    T --> G["FR36指导、FR37动作、FR38个人工作"]
    C06 --> G
    I --> V["批次验证、FR32移交、FR33采用"]
    G --> V
    V --> E["FR17—22领域、FR23—25专业扩展"]
```

图表示主要产物关系，精确依赖以第2节task_id表为准。FR26可以创建机会并保存证据，其采用完整性检查须在FR27/FR33可用后验证；FR32可以实现固定验收机制，具体业务接收等待被验收任务真实完成。这些是验证前置，不形成反向代码依赖。

| 批次 | 执行范围与出口 | 负责人和等待条件 |
|---|---|---|
| M0 | 当前设计与本计划版本固定；变更继续追溯 | S007/S006；现有设计检查可复验 |
| M1 | C01—C08适用基础，FR14、FR07、FR12及FR13运行证据能力 | 平台、数据、Agent、前端、终端；各自ENV条件 |
| M2 | FR15/08/01知识完整任务；FR39/34/35/36通用指导完整任务；其共享事项和身份产物 | 两条业务路径分别验收；客户端指导不依赖目标软件提供业务API |
| M3 | FR09/28/29/10、FR31/11、FR02—06；FR26/27/30；FR37/38；全部对应异常 | 领域负责人、集成、终端；源写入和原审批条件分别满足 |
| M4 | 全部29项P0、FR32/33、FR16停用约束及V01—V06的P0范围 | 首周期固定集合、独立维护、值班及真实采用窗口；P1/P2仍待完成 |
| M5 | FR17—FR22，复用共享能力并执行各域全部BDD | 专业、采购、培训、客服、会员及质量负责人 |
| M6 | FR23—FR25；全部活动功能复验和完整移交 | 历史数据、专业资格、真实基准及完整成本；FR16独立启用另行判定 |

人员容量建议为PROPOSED：架构1、后端3、数据2、Agent2、Web2、终端2、质量2、运维1，共15个技术岗位；业务产品负责人、安全及各领域专家按实际参与量另计。姓名和投入比例UNKNOWN。数据、原生支持、浏览器扩展、解析、专家复核与运营均已作为独立责任，不沿用原10人情境。

人日按第2节相加；日历排期使用“各任务工作量÷所属岗位每周有效容量”，再按精确依赖和真实等待取最长路径。有效容量计算采用每人每周5日×已确认投入比例，不能将全部岗位容量互换。估算不包含整月可用性、至少四周基线及业务采用观察窗口；这些窗口必须单独进入完成日期。资源未确认前只承诺依赖和验收出口，不填写具体交付日期。

| 估算范围 | PROPOSED人日 | 说明 |
|---|---:|---|
| 共享工程8项 | 83—126 | 环境、类型、持久调度、身份、Web、Agent、端侧及证据基础 |
| P0功能29项 | 448—686 | 含解析、CP11—CP17及FR34—FR39完整首周期能力 |
| P1功能6项 | 66—104 | 各领域独立来源、专业条件和业务接收 |
| P2功能3项 | 42—64 | 补货业务、随访及处方材料；不含FR16独立服务启用 |
| FR16停用约束 | 3—5 | 当前有效范围检查及入口归属 |
| 独立验证6项 | 94—151 | 全部当前范围的业务、安全、容量、恢复、发布及移交 |
| 当前工程与验证总计 | 736—1136 | 不含企业准备等待和观察窗口；实际排期按岗位容量与依赖计算 |

估算基于当前设计和现有原型复用，尚无正式工程速度基线。范围、接口数量、设备组合、专业复核量或实际验证结果变化时，S007按未完成任务重新估算；不得通过删减功能或验收满足人日上限。

## 4. 共享工程工单

### S008-C01 工程与开发命令

acceptance_ids：AC-C01。上下文：HLD第3/4/7节、四份LLD当前技术、根目录AGENTS；代码检索确认当前为文档及HTML原型。允许修改项目根依赖文件、services/platform/、apps/web/、apps/desktop/、apps/browser-extension/、services/device-executor/、packages/、tests/和开发工具配置；保护既有原型和用户未提交文件。

1. 定义目录、模块导入边界、实际Python/Node支持版本和成熟依赖，核查官方兼容信息并登记锁定版本。
2. 建立格式、lint、类型、构建及测试命令；开发配置只登记变量名，不复制秘密值。
3. 建立真实PostgreSQL/对象存储开发启动说明，缺少环境明确失败；没有业务配置时不提供演示服务。
4. DoD：从依赖锁文件能够重建工程，实际执行格式、类型、构建命令；登记版本与环境。业务验收不属于C01通过范围。

### S008-C02 类型、API与Schema注册

acceptance_ids：AC-C02。上下文：共享Schema、BACK第4节、DATA第1/6节、AGENT工具目录、FRONT第4/6节。允许修改design/lld/、packages/contracts/、services/platform/openapi/、services/platform/src/senly/contracts/、tests/engineering/及类型消费者的导入位置。接口定义变化时维护BACK第4节及开发记录中的实际使用关系。

1. 完整定义当前资源、工具、等待、结果、原生消息和错误Schema；明确operation_id、权限、状态码、分页、幂等及版本。
2. 将RunInput、MessageResult、RunSnapshot、事件类型映射和原件语义验证分别绑定到生产者/消费者。
3. 建立版本兼容和发布依赖检查；未知源字段保留待确认，不填造字段含义。
4. DoD：全部已登记operation及工具有输入/输出Schema，引用可解析，类型消费者编译通过；缺少必要Schema的发布被拒绝。真实接口验收由各功能任务负责。

### S008-C03 事务与持久执行

acceptance_ids：AC-C03。上下文：DATA第4节DDL、BACK第3/5节、PRD第5.2节及C02/C04产物。允许修改services/platform/migrations/、runtime基础、存储适配和tests/integration/。

1. 实现真实数据库迁移、复合外键、版本约束、Outbox/Inbox、索引与迁移核验。
2. 实现Job领取、租约、续租、fence、Step尝试及短事务，网络调用置于事务之外。
3. 实现同水位资源投影、不可变结果引用、快照与事件cursor持久记录；检查旧执行者及重复事件。
4. DoD：真实数据库迁移后重连查询一致；受控终止Worker再启动时不重复完成Step，过期fence写入被拒绝，Outbox重投不重复消费。外部写入验证留给FR09及业务任务。

### S008-C04 可信请求基础

acceptance_ids：AC-C04。上下文：BACK第2节、DATA身份模型、HLD第8节与ENV01。允许修改identity基础、请求中间件、秘密引用和tests/security/基础。

1. 实现OIDC受众、期限及主体解析、组织/环境授权、CSRF/Origin和资源scope。
2. 实现服务委托、秘密引用、当前策略读取及错误传播；必要权限服务不可用时停止消费。
3. DoD：本轮使用获准ENV01模拟账号及接口验证成功访问、无权及撤权后的同一资源拒绝、服务身份不能覆盖原发起人和日志不包含凭据；生产账号及接入证据单独保持NOT_RUN。

### S008-C05 Web共用交互

acceptance_ids：AC-C05。上下文：FRONT全文、C02产物、当前Token/CSS与CSV，代表路径design/assets/ui-v10/H01.png。允许修改apps/web/src/app/、components/、lib/及共用路由。

1. 建立HashRouter、角色和对象上下文、Token映射、表单状态及当前权限提示；完整保留登记路由和参数。
2. 建立标准SSE客户端、Schema检查、sequence/cursor、快照重建、结果读取、缓存失效、IME及无障碍操作。
3. 组件按真实服务状态展示加载、空、错误、拒绝、等待、取消与恢复，不填入固定业务数据。
4. DoD：类型与构建通过；连接真实FR12服务后验证重复、缺口、410、切换身份及取消；共用组件检查可先完成，端到端证据等待真实服务。视觉验收保持NOT_RUN。

### S008-C06 Agent治理

acceptance_ids：AC-C06。上下文：AGENT第1—7节、BACK内部端口、FR07正式出口与HLD隔离边界。允许修改services/platform/src/senly/agent/、隔离Worker及tests/evals/基础。

1. 实现ContextBuilder、工具注册、SkillResolver、确定性Hook及独立Verification。
2. 按既有持久调度提供Explore/Plan/Execute/Verification角色、预算、次数、时限、取消和Handoff；不新增另一套Run权威。
3. 复杂加工及代码执行使用获准隔离环境，限制身份、网络、目录和期限，验证清理结果。
4. DoD：通过真实模型及获准资料检查call_id归属、工具权限、上下文上限、无进展终止、父子预算及实际结果采用；缺少ENV03/04/06不宣称Agent质量通过。

### S008-C07 端云与原生协议

acceptance_ids：AC-C07。上下文：FRONT第5节、HLD ADR-007、C02设备Schema与ENV05。允许修改apps/desktop/基础、apps/browser-extension/基础、services/device-executor/及协议测试。

1. 建立Electron隔离renderer/preload、固定IPC与Native Messaging白名单；本地服务负责当前OS会话和动作去重。
2. 实现ExecutionLease验证、输入互斥和独立停止通道，云端不可达仍能停止新增输入。
3. DoD：真实获准设备完成消息认证、过期/伪造来源拒绝、本地停止与退出清理；发布及设备管理由FR39完成，目标业务动作由FR37验收。

### S008-C08 证据与部署基础

acceptance_ids：AC-C08。上下文：HLD第7/8节、各LLD验收编号、现有设计校验脚本与ENV01。允许修改CI配置、deploy/、tests/共用运行配置和docs/operations/。

1. 配置实际构建、类型、Schema、迁移及测试执行链，秘密仅通过受控引用使用。
2. 定义开发、验证、生产环境身份及证据采集：代码/配置/数据摘要、真实命令、退出码、输出、时点和使用方检查。
3. 建立服务健康、监测、备份和部署清单模板，真实环境依赖缺失立即报告。
4. DoD：在获准开发环境实际运行一条完整工程检查链，产物与输入摘要可复核；部署、恢复和生产验收由V04/V05独立验证。

## 5. 功能工单实施步骤

每张工单继承第1节全部字段及第2节显式依赖、修改范围、状态、估算和development_record。Data/Backend/Agent/Frontend/Integration当前均PENDING，明确标注NOT_APPLICABLE的Agent步骤除外；实际执行逐步登记完成证据。原型参考路径只登记来源，当前不调用视觉工具。

### S008-FR01 门店知识查询

acceptance_ids：AX-FR01。Read：PRD第8.1/9.2节、WF01、DATA检索和ContextReference、BACK retrievals/results、AGENT知识答复、FRONT会话。参考：design/assets/ui-v10/W02.png。

1. Data：保存会话、问题、来源版本、引用、反馈及转交关联，沿用知识权威与Run。
2. Backend：提供当前授权检索、引用原文、反馈与转交入口；正文和下载分别授权。
3. Agent：检索后生成有来源回答，证据不足明确说明；验证引用、版本和必要覆盖，使用FR30转交服务。
4. Frontend：完成W02—W05、K10/K13及全部CSV协同入口，展示真实步骤、引用、失败和接收状态。
5. Integration / DoD：获准员工提出真实问题、打开原件、反馈或转交，责任岗位能够读取对应任务并接收；撤权后的正文和缓存均不可继续访问。执行AX-FR01及AC01/04—06/10。

### S008-FR02 经营指标与分析

acceptance_ids：AX-FR02。Read：PRD第8.2/9.3节、WF02、DATA语义对象、BACK queryMetric、AGENT经营能力、FRONT E页面。参考：design/assets/ui-v10/E01.png。

1. Data：保存指标定义、源水位、组织周期、单位及分析证据快照，关联处理事项。
2. Backend：按queryMetric返回确定性数值、来源和时效；对象或周期不一致即拒绝采用。
3. Agent：只解释实际指标和证据，不能自行生成权威金额；必要异常创建FR30事项。
4. Frontend：E01—E03切换组织、指标和周期时更新完整上下文，显示实际水位及未完成处理。
5. Integration / DoD：真实任务与同口径BI逐项一致，解释具有来源或待验证标记，异常被责任岗位接收；过期数据不能用于提交业务动作。

### S008-FR03 库存异常与建议

acceptance_ids：AX-FR03。Read：PRD第8.3/9.4节、WF03、DATA对象规则、BACK工具、AGENT库存、FRONT I01—I04。参考：design/assets/ui-v10/I04.png。

1. Data：关联SKU、批次、门店、库存/在途水位、约束版本及建议快照。
2. Backend：确定性计算异常与可用范围，读取实时源事实，提供建议版本及后续确认引用。
3. Agent：解释异常和候选处置，不授予审批；证据不足的数量或单位阻止采用。
4. Frontend：展示异常来源、建议参数、约束和责任人，切换对象清除旧建议。
5. Integration / DoD：真实异常可追溯到源库存及规则，确认入口使用同一建议版本；源数据变化后重新计算并验证，不沿用旧确认。

### S008-FR04 人工确认与原审批

acceptance_ids：AX-FR04。Read：PRD第8.4节、WF03、BACK Wait/ActionIntent、AGENT Ask、FRONT确认状态。参考：design/assets/ui-v10/I06.png。

1. Data：保存wait_id、建议/参数摘要、源审批引用、责任人和期限。
2. Backend：实现prepareAction、decideWait与原审批核查；确认、原审批和动作执行分别授权。
3. Agent：只在有效确认与审批证据满足时推进节点，过期或参数变化停止。
4. Frontend：I05/I06及L11明确对象、影响、参数版本和期限，不能用按钮点击证明源批准。
5. Integration / DoD：真实审批链能够从建议定位到原审批；重复决定幂等，过期确认和参数变化拒绝，未批准请求不能进入建单。

### S008-FR05 创建业务单据

acceptance_ids：AX-FR05。Read：PRD第8.5节、WF03、BACK发送事务及原查询、AGENT Execute、FRONT动作结果。参考：design/assets/ui-v10/I07.png。

1. Data：固定ActionIntent、原业务唯一键、参数版本、source_request_id和源单据引用。
2. Backend：持久发送意图后出站；未知边界按原请求查询，跨Run继续使用原业务唯一键。
3. Agent：只能使用已登记execute_action，接收Unknown后停止同义写入并交核查。
4. Frontend：I07—I09及关联状态显示准备、受理、拒绝、未知和真实单据，提供原查询记录。
5. Integration / DoD：获准源环境内重复请求、断连及进程终止不生成重复单据；确认提交的结果能够按原编号回读。源端不支持可靠查单时对应动作保持BLOCKED。

### S008-FR06 履约与差异

acceptance_ids：AX-FR06。Read：PRD第8.6节、WF03、DATA business_case/work_item、BACK回执与cases、AGENT采用。参考：design/assets/ui-v10/I10.png。

1. Data：关联源单据、履约子项、收货与差异、接收岗位，保存源事件版本。
2. Backend：认证源回调并去重，按原系统事实更新履约和差异事项；未决子项保持责任。
3. Agent：整理实际差异并提出处理依据，不能将部分履约判为完成。
4. Frontend：I10—I12/I18及关联入口显示逐项状态、源回执和岗位接收。
5. Integration / DoD：真实部分履约、差异处理和最终接收各可回读；重复及乱序事件不覆盖新版本，所有必需子项满足后才显示业务完成。

### S008-FR07 模型服务与预算

acceptance_ids：AX-FR07。Read：PRD第8.7/9.1节、DATA ModelCall、BACK第3节DDL和计量映射、AGENT调用边界。参考：design/assets/ui-v10/M01.png。

1. Data：实现模型版本、区域、凭证引用、价格、调用账、原生usage、预算及预占。
2. Backend：实现CP01唯一出口、发送前启停/权限/区域检查、原子预占与独立核对；Known/Unknown按LLD投影。
3. Agent：所有生成、Embedding、重排、转写、视觉和子任务通过相同出口，各次保留独立call_id。
4. Frontend：模型资源及授权、用量与预算入口展示实际字段，未知费用不显示零，历史归属不可被当前组织覆盖。
5. Integration / DoD：获准实际调用与供应商usage/账单逐项对应，重复上报不重复结算，停用立即阻止新发送，取消/失败费用和未结预占仍可核查。

### S008-FR08 知识全生命周期

acceptance_ids：AX-FR08。Read：PRD第8.8/9.2节、DATA文档版本及索引、BACK知识发布、AGENT来源消费、FRONT K页面。参考：design/assets/ui-v10/K01.png。

1. Data：实现原件、版本、提交快照、审核、有效知识、chunk、索引清单及删除传播关系。
2. Backend：实现上传、审核、原子发布、更新、撤权、删除和逐消费者回执，部分索引失败不切换有效清单。
3. Agent：检索仅消费当前获准版本，历史证据查看仍按当前授权；缓存不扩大使用范围。
4. Frontend：覆盖个人知识、企业知识、审核队列及全部22个关联页面，显示索引与审核的独立状态。
5. Integration / DoD：真实资料从导入到查询引用完整成功；更新、撤权、删除作用于原文、检索、缓存、Memory及下载，回读能确定当前可消费版本。

### S008-FR09 业务工具目录

acceptance_ids：AX-FR09。Read：PRD第8.9节、DATA tool_version/action_intent、BACK动作协议、AGENT工具与Hook。参考：design/assets/ui-v10/T11.png。

1. Data：登记工具及Schema版本、端点、凭证引用、副作用类型、权限、时限和原查询能力。
2. Backend：实现工具/API/MCP登记、授权、启停、prepare/execute/query及认证回调，直接调用也执行相同检查。
3. Agent：ToolRegistry只提供当前manifest获准集合，模型不能传入凭据或任意URL，Ask绑定参数摘要。
4. Frontend：覆盖目录、详情、接口文档、授权申请及测试记录，配置保存与调用生效分别显示。
5. Integration / DoD：获准真实接口成功、无权直接调用拒绝、版本变化使原确认失效、未知写入可查原请求；调用记录完整交FR13核验。

### S008-FR10 指标与对象语义

acceptance_ids：AX-FR10。Read：PRD第8.10/9.3节、DATA semantic_definition/business_object、BACK queryMetric、FRONT E02/N07/N08。参考：design/assets/ui-v10/N08.png。

1. Data：实现源对象映射、指标公式版本、单位、币种、时区及可用水位。
2. Backend：通过确定性查询执行已发布定义，输出值/单位/水位/来源；验证退货、税费和组织口径。
3. Agent：NOT_APPLICABLE于指标计算；对外仅提供只读query_metric能力，解释消费者由FR02负责。
4. Frontend：维护指标定义、对象映射及当前生效版本，影响检查列出登记消费者。
5. Integration / DoD：真实指标与源BI一致；发布新定义后下游读取指定版本，历史结果仍能按原版本解释。

### S008-FR11 应用开发、发布与复用

acceptance_ids：AX-FR11。Read：PRD第8.11节、WF20、DATA asset_revision/release_manifest、BACK发布、AGENT节点和FRONT A/D/F。参考：design/assets/ui-v10/D01.png。

1. Data：实现项目、应用、不可变修订、依赖清单、环境发布指针及渠道关联。
2. Backend：提供配置、调试、评估、审查、发布、停用和历史版本切换；发布验证当前所有依赖及必需评估。
3. Agent：运行只加载manifest绑定Prompt/Skill/工具/模型/知识版本，调试与正式运行分别记录。
4. Frontend：实现全部32个关联页面、Workflow编辑、变量/触发器/人工节点、嵌入与消费方授权，保存后回读。
5. Integration / DoD：两个独立团队实际创建、评估、发布并使用完整业务应用；依赖失效拒绝发布，版本切换不改变进行中Run的原绑定。

### S008-FR12 任务运行、人工处理与恢复

acceptance_ids：AX-FR12。Read：PRD第5.2/8.12节、DATA runtime、BACK生命周期与SSE、AGENT节点、FRONT RunStreamContainer。参考：design/assets/ui-v10/R01.png。

1. Data：在C03上实现Run/Step、Wait、检查点、关联继续执行及四类结果投影。
2. Backend：实现create/get/list/cancel/decideWait/snapshot/cursor/events，执行全部28条转换守卫及blocker优先顺序。
3. Agent：节点通过内部端口提交结果，不直接修改run.status；等待释放Worker，取消传递停止资格。
4. Frontend：覆盖任务、步骤、人工待办和全部运行协同页面；刷新、断连、410及对象切换使用同水位恢复。
5. Integration / DoD：真实任务暂停、确认、拒绝、到期、取消、恢复及迟到结果符合守卫；终态不重开，事件不重放业务动作，所有资源和正文保持正确Run身份。

### S008-FR13 质量、观测、费用与恢复验证

acceptance_ids：AX-FR13。Read：PRD第8.13/12章、DATA evaluation/audit/incident、BACK观测、AGENT Verification、FRONT J/R/V/U。参考：design/assets/ui-v10/U08.png。

1. Data：实现固定评估集、结果、Trace、审计完整性、账单更正、告警及独立恢复记录。
2. Backend：归集全部实际步骤和调用，保留完整性缺口、历史身份、未知费用及原始依据；通知送达与人员确认分别记录。
3. Agent：真实Evals使用固定版本及获准任务，程序校验与模型辅助评审分别记录，费用进入CP01。
4. Frontend：覆盖44个关联页面和员工排名/明细，权限限制名称、正文、金额与导出，提供未结差异入口。
5. Integration / DoD：从真实出站调用集合核对调用账及Trace，无遗漏或未解释差异；重复/迟到usage、更正、告警升级及查询权限符合规则，固定评估分母不可缩减。

### S008-FR14 身份、权限与凭证

acceptance_ids：AX-FR14。Read：PRD第8.14/11章、DATA principal/membership/grant、BACK安全、FRONT身份清理。参考：design/assets/ui-v10/G01.png。

1. Data：实现组织、员工/服务身份、时效关系、资源授权、职责分离与秘密引用。
2. Backend：在C04上实现SSO、申请/批准/撤销、当前范围、管理审计和凭据生命周期。
3. Agent：NOT_APPLICABLE于权限决定；所有模型和工具消费者必须接受后端注入身份及当前策略。
4. Frontend：覆盖25个关联页面及共享登录/拒绝状态，切换主体关闭流并清理敏感缓存。
5. Integration / DoD：真实合法、跨组织、加盟、转岗及撤权账号检查通过；直接接口、历史引用、导出、缓存和恢复均遵守当前授权，秘密不进入客户端或日志。

### S008-FR15 文档解析与证据提取

acceptance_ids：AX-FR15。Read：PRD第8.15/9.9节、DATA第3/4/6节、BACK上传作业、AGENT引用校验、FRONT解析复核。参考：design/assets/ui-v10/K03.png。

1. Data：实现原件、parser/chunker版本、块/表格、页码、坐标、码点区间、脱敏映射及摘要。
2. Backend：真实文件处理采用成熟解析器，复杂PDF按获准MinerU制品隔离执行；格式、许可及关键字段不满足时明确失败。
3. Agent：仅使用经授权的字段和原文，模型子调用计量；不能补造不可读关键值。
4. Frontend：解析状态、逐项原文定位、复核、重新提交版本及失败原因在全部关联入口可查。
5. Integration / DoD：真实获准文件的文本、表格和关键字段逐项对应原件；页码/坐标/码点语义有效，复核结果可被FR08及专业流程采用。复杂样本或许可缺失保持BLOCKED。

### S008-FR16 独立预测服务停用约束

acceptance_ids：AX-FR16。Read：PRD第8.16/9.10节、D25、HLD第1.2节、DATA forecast_profile及FRONT适用范围。参考：design/assets/ui-v10/M01.png。

1. Data：保留forecast_profile状态和必要版本关联，当前独立服务INACTIVE。
2. Backend：独立服务调用、发布及调度入口执行停用检查；启用要求真实历史、固定基准及有效范围决定。
3. Agent：NOT_APPLICABLE于当前独立推理，注册表不暴露停用能力；不得因FR23需要业务方案自动启用CP10。
4. Frontend：M01及I16—I18按各自主责FR展示，保留对应类型边界，不创建独立预测菜单。
5. Integration / DoD：停用状态拒绝独立调用，现有模型和补货入口归属正确。BDD-FR16-A/B仅在批准启用后执行，当前不填PASS；启用时另建有真实范围决定的工程工单并补充估算。

### S008-FR17 药师资料助手

acceptance_ids：AX-FR17。Read：PRD第8.17节、WF04、DATA专业来源、BACK引用和cases、AGENT专业复核。参考：design/assets/ui-v10/P02.png。

1. Data：保存获准资料包、来源版本、核查项及专业责任人，原件与专业结论分别存储。
2. Backend：限定专业用途、可访问引用和复核动作，保留证据缺口与期限。
3. Agent：检索整理有依据内容，冲突和不足明确标记，不提供自动专业签署。
4. Frontend：P01—P03提供资料、原文、待核查项、复核与转交状态。
5. Integration / DoD：真实专业任务由获准岗位逐项复核并接收；失效资料或无权来源不能作为当前专业依据。

### S008-FR18 供应商与采购资料

acceptance_ids：AX-FR18。Read：PRD第8.18节、WF05、DATA文档与源对象、BACK动作、AGENT资料校验。参考：design/assets/ui-v10/I14.png。

1. Data：绑定供应商稳定ID、主体信息、附件版本、有效期和审核规则。
2. Backend：查询原档案，形成差异与补件事项，原审批结果由源系统维护。
3. Agent：提取和解释材料差异，关键字段无法确认时停止有效性判断。
4. Frontend：I13—I15及供应链入口呈现逐项原文、补件、复核和原审核关联。
5. Integration / DoD：真实附件核查和原审核回读一致，附件更新使相应旧批准不再覆盖新材料，源提交未知按原请求核查。

### S008-FR19 门店培训

acceptance_ids：AX-FR19。Read：PRD第8.19节、WF06、DATA课程/任务证据、BACK资产和评估、AGENT培训。参考：design/assets/ui-v10/O02.png。

1. Data：实现岗位课程版本、学习任务、实际答卷、判分依据和复训记录。
2. Backend：按岗位权限分配学习并持久记录答题，服务端计算可确定的成绩，版本化专业评分规则。
3. Agent：依据获准课程讲解和反馈，模型生成内容需校验，不能将自报掌握作为成绩。
4. Frontend：O01—O05提供课程、学习、考核、复训和成绩查询，切换人员不泄露原记录。
5. Integration / DoD：真实员工答卷、评分和再次作答可复核；学习完成、考核成绩与实际岗位采用分别交给对应消费者。

### S008-FR20 客服处理

acceptance_ids：AX-FR20。Read：PRD第8.20节、WF07、DATA订单引用与case、BACK渠道动作、AGENT客服。参考：design/assets/ui-v10/C02.png。

1. Data：绑定订单、原消息、问题、草稿版本、审核及发送/处理回执。
2. Backend：读取获准源订单，按原请求发送已审核内容，保留未知渠道结果及原查询能力。
3. Agent：根据真实订单生成草稿，不能将物流缺口补为已送达，修改内容后重新验证必要确认。
4. Frontend：C01—C05与D13显示原事实、草稿、责任人、发送和接收的独立状态。
5. Integration / DoD：真实问题经过内容审核和源处理回执完成，重复发送受控，未知结果保持待核查；客户或岗位接收符合完成规则。

### S008-FR21 会员运营

acceptance_ids：AX-FR21。Read：PRD第8.21节、WF08、DATA分群与用途、BACK渠道授权、AGENT内容审核。参考：design/assets/ui-v10/C06.png。

1. Data：保留分群版本、用途许可、内容版本、名单范围、退订与逐对象回执。
2. Backend：确定性筛选获准分群，校验退订和内容批准；触达唯一键与原回执查询分别维护。
3. Agent：形成有来源且符合批准用途的内容草稿，不决定名单授权。
4. Frontend：C06—C09显示选择条件、审批、触达状态、失败/未知与效果范围。
5. Integration / DoD：真实获准活动可追溯每次触达，撤回许可或退订立即限制后续发送，部分失败不能计为全量成功。

### S008-FR22 质量与召回

acceptance_ids：AX-FR22。Read：PRD第8.22节、WF09、DATA批次关系与事项、BACK动作/交接、AGENT范围核验。参考：design/assets/ui-v10/Q01.png。

1. Data：绑定批次、流向、水位、召回指令、处置子项及责任岗位。
2. Backend：计算获准范围，分配任务，认证源回执，未确认范围和缺少回执持续保留。
3. Agent：整理批次证据和待核查流向，不把未知范围判断为不存在。
4. Frontend：Q01—Q04显示范围、逐项责任、处置、差异和最终接收。
5. Integration / DoD：真实批次流向与源系统一致，全部必需处置子项有合法回执及接收，部分完成和未知范围持续可见。

### S008-FR23 预测补货业务

acceptance_ids：AX-FR23。Read：PRD第8.23/9.10节、WF10、D14、DATA业务预测快照、BACK动作、AGENT方案采用。参考：design/assets/ui-v10/I16.png。

1. Data：保存真实历史快照、事前基准、时间隔离区间、约束、方案版本及效果队列。
2. Backend：执行批准的确定性计算或已验证预测能力，校验库存、在途、交期和预算；采用复用FR04—06。
3. Agent：解释方案与比较依据，不自行启用FR16独立服务或通过预测直接建单。
4. Frontend：I16—I18比较方案、约束、确认、履约及实际效果，显示基准和版本。
5. Integration / DoD：真实时间外评估可重现，业务确认、原审批、唯一建单及履约分别通过；历史重算不触发交易，收益与完整成本由业务及财务核验。

### S008-FR24 随访辅助

acceptance_ids：AX-FR24。Read：PRD第8.24节、WF11、DATA专业记录、BACK服务事项、AGENT事实整理。参考：design/assets/ui-v10/P07.png。

1. Data：关联获准对象、用途、真实随访记录、原文位置、专业复核及处理任务。
2. Backend：按专业资格和用途开放读写，异常交当前责任岗位，源服务状态独立回读。
3. Agent：整理已记录事实并提示证据缺口，专业决定由责任人员完成。
4. Frontend：P07—P10及关联入口展示原文、核查项、复核和服务处理状态。
5. Integration / DoD：真实服务任务具备合法用途与专业复核，异常处理有回执和接收；资料整理完成不能代替专业服务完成。

### S008-FR25 处方材料辅助

acceptance_ids：AX-FR25。Read：PRD第8.25节、WF12、DATA原件定位、BACK原审核关联、AGENT专业复核。参考：design/assets/ui-v10/P04.png。

1. Data：保留获准原件、版本、提取字段、冲突与缺口、责任审核及源记录关联。
2. Backend：提供字段回查、逐项核验、转交与原审核状态查询，材料变化重新核查。
3. Agent：整理有依据的字段和核查事项，不进行自动专业批准。
4. Frontend：P04—P06及关联入口逐项显示原文、差异和责任决定。
5. Integration / DoD：真实材料全部已采用字段可定位原件，专业人员完成必要审核且原流程结果可核验，无法辨认字段保留未确认状态。

### S008-FR26 机会发现与退出

acceptance_ids：AX-FR26。Read：PRD第8.26节、WF19、DATA opportunity/use_case、BACK机会资源、FRONT B页面。参考：design/assets/ui-v10/B01.png。

1. Data：保存研究来源、现场证据、机会、评分依据、路线和退出决定，关联FR27就绪与FR33价值。
2. Backend：实现提报、验证、评审、路线维护及退出；评分不能直接替代准入决定。
3. Agent：可整理获准访谈和研究资料，保留来源；准入和退出由责任岗位决定。
4. Frontend：全部关联页面显示证据、假设、责任人、当前就绪/价值引用和未完成项。
5. Integration / DoD：真实机会从来源验证进入有效路线或退出，决定可追溯；FR27/FR33消费者具备后完成交叉引用验收，退出不删除历史业务证据。

### S008-FR27 用例诊断与就绪

acceptance_ids：AX-FR27。Read：PRD第8.27节、WF19、DATA readiness_revision、BACK use-cases/readiness、FRONT B07—B09。参考：design/assets/ui-v10/B07.png。

1. Data：记录任务五项要素、责任岗位、资源、环境、真实样本及就绪证据版本。
2. Backend：建立项目/用例准入检查，缺少必要条件时限制对应生产动作并明确解除责任。
3. Agent：整理诊断证据与差异，不能补造资源承诺或批准状态。
4. Frontend：展示用例范围、当前条件、分工、资源与项目决定，既有证据变更后重新核验。
5. Integration / DoD：真实用例每项必要条件可核查，项目决定由有权岗位作出，下游发布和任务读取当前有效就绪版本。

### S008-FR28 数据来源与同步

acceptance_ids：AX-FR28。Read：PRD第8.28节、DATA来源/同步/lineage、BACK数据资源、FRONT N页面。参考：design/assets/ui-v10/N01.png。

1. Data：实现source_connection、sync_checkpoint、data_product、质量结果、来源关系及补录标记。
2. Backend：按获准API/CDC执行增量同步、检查点、质量和消费者通知；源格式未知阻止依赖处理。
3. Agent：NOT_APPLICABLE于同步权威；模型可消费带水位数据，不得生成源事实。
4. Frontend：登记来源、范围、同步、质量、来源关系和变更影响，显示失败及真实水位。
5. Integration / DoD：真实源变更可按版本同步并持久重读，断点恢复不重复事实；补录不触发历史交易，质量不合格限制相关消费者。

### S008-FR29 对象、关系、规则与动作

acceptance_ids：AX-FR29。Read：PRD第8.29节、DATA business_object/object_relation/rule_version、BACK动作目录、AGENT确定性控制。参考：design/assets/ui-v10/N09.png。

1. Data：实现稳定源对象映射、有效关系、规则版本、动作定义与消费者索引。
2. Backend：确定性规则计算并保留依据，发布前检查影响和权限，动作通过CP03执行。
3. Agent：模型提取关系保留候选身份，不能直接发布专业规则或增加动作权限。
4. Frontend：对象、关系、生命周期、规则、动作及影响页面显示当前版本和消费记录。
5. Integration / DoD：真实对象及关系可追溯原件或源事实；规则更新后全部登记消费者复验，跨范围关系查询不泄露名称和数量。

### S008-FR30 事项与跨岗位协作

acceptance_ids：AX-FR30。Read：PRD第8.30节、WF02/03/19、DATA business_case/work_item/handoff、BACK cases、AGENT采用。参考：design/assets/ui-v10/C10.png。

1. Data：实现提醒处理、调查分组、资源方案、岗位交接及跨组织协作的必要对象，保存原责任和必需子项。
2. Backend：实现assign/accept/return/complete/reopen、时限与升级，源事项保留原系统权威，平台事项使用自身规则。
3. Agent：生成证据整理和任务建议，实际接收与完成由有权岗位及程序规则控制。
4. Frontend：覆盖B19—B24、C10—C13及协同页面，通知送达、人员接收、部分完成分别显示。
5. Integration / DoD：五类真实工作模式均有可复验任务，交接不丢失原责任，拒收、超时、撤权及组织退出正确，全部必需子项满足才完成。

### S008-FR31 岗位资产与成果

acceptance_ids：AX-FR31。Read：PRD第8.31节、WF20、DATA skill/context/artifact/delivery、BACK资产、AGENT Skills。参考：design/assets/ui-v10/S01.png。

1. Data：实现Skill、Context、模板、不可变成果版本、依赖和接收回执。
2. Backend：提供发布、依赖检查、导出、交付与接收，未知送达结果查询原请求，不重复发送。
3. Agent：按manifest加载当前获准Skill与Context，参数、来源、预算和采用规则均验证。
4. Frontend：全部15个关联页面保留版本、用途、来源、消费者及送达/接收状态。
5. Integration / DoD：真实岗位任务使用指定版本资产并生成可读取成果，接收人实际读取并接收；资产变化使相关消费者和证据进入复验。

### S008-FR32 独立验收与运营移交

acceptance_ids：AX-FR32。Read：PRD第8.32/13章、WF19、DATA acceptance_scope/item/handover、BACK验收目录。参考：design/assets/ui-v10/B25.png。

1. Data：固定批准验收范围、逐项结果、证据、供应商责任、移交条件和支持记录。
2. Backend：保存独立验证和接收决定，未通过项不能删除，证据变化后复核当前有效性。
3. Agent：NOT_APPLICABLE于验收批准；可以检索证据，不能自报通过或批准自身成果。
4. Frontend：验收、供应商范围、维护资料和运营接收页面显示逐项状态及未结责任。
5. Integration / DoD：真实固定范围保留所有失败/未执行项，运营人员使用自身账号独立完成必要维护和恢复；只有证据和支持条件齐备才可接收。

### S008-FR33 采用与价值

acceptance_ids：AX-FR33。Read：PRD第8.33节、AC10及D14/D18、DATA adoption_event/value_record、BACK价值资源。参考：design/assets/ui-v10/B15.png。

1. Data：保存真实使用队列、基线与参照、培训支持、全流程时间、完整成本及财务确认。
2. Backend：按批准定义计算采用和效果，未知金额单列，收益避免重复计量，扩展引用当前就绪与能力差异。
3. Agent：解释实际统计及归因限制，不能生成不存在的使用或收益事实。
4. Frontend：B15—B18及I18展示分母、窗口、失败、未结成本、确认状态和扩展条件。
5. Integration / DoD：批准观察窗口内真实采用及业务收益可复核，财务认可独立记录；没有完整数据时不能输出确定价值结论。

### S008-FR34 独立入口与跨应用会话

acceptance_ids：AX-FR34。Read：PRD第8.34节、WF13、DATA desktop_session、BACK设备会话、FRONT原生进程。参考：design/assets/ui-v10/Y01.png。

1. Data：保存设备信任、员工/OS会话、岗位能力和任务访问关联。
2. Backend：认证当前会话并提供获准任务/能力，换班及撤权使旧访问失效。
3. Agent：只消费当前会话获准上下文，入口唤起本身不授予采集或执行权。
4. Frontend：实现真实系统级快捷键、托盘、独立窗口、任务访问及全部关联页面，不要求业务页面嵌入。
5. Integration / DoD：真实获准设备跨应用唤起成功，共享终端换班后旧内容不可见，通用软件无业务API也可进入获准指导会话；真实时延交V03测量。

### S008-FR35 上下文授权与保护

acceptance_ids：AX-FR35。Read：PRD第8.35节、DATA context_grant/capture、BACK ContextGrant、AGENT InputAdmission、FRONT本地采集。参考：design/assets/ui-v10/Y03.png。

1. Data：保存内容类型、目标、用途、期限、来源和脱敏/保留策略，采集记录绑定当前会话。
2. Backend：验证授权并限制当前内容读取、处理区域及外部发送，撤销许可立即阻止后续消费。
3. Agent：文字、文件、窗口、选区、语音分别接入，所有转写/视觉调用可计量；检测非可信内容不能改变系统权限。
4. Frontend：明确采集范围、开始/停止、授权期限和当前状态；浏览器系统许可与业务用途分别展示。
5. Integration / DoD：真实员工授予限定内容权限后处理成功，停止、换班、目标变化和撤权均生效，敏感内容不进入普通日志或未获准记忆。

### S008-FR36 连续指导与口述录入

acceptance_ids：AX-FR36。Read：PRD第8.36节、WF13、DATA guidance_step、BACK会话结果、AGENT桌面指导、FRONT窗口与语音。参考：design/assets/ui-v10/Y16.png。

1. Data：保留指导步骤、当前观察、来源、确认、语音/草稿版本及连续任务关联。
2. Backend：提供步骤、状态、讲解和草稿接口，目标变化使依赖旧画面的指导失效。
3. Agent：根据真实获准画面解释并生成步骤，口述结果以待确认字段呈现；无法定位时停止相关指示。
4. Frontend：显示真实标注、顺序、讲解、停止/恢复和字段确认，支持多显示器与缩放的认证组合。
5. Integration / DoD：真实目标软件中员工能够按指导完成任务，画面改变和断网不继续旧指示；录入与执行分别遵守FR37，不把“下一步”确认当作交易成功。

### S008-FR37 受控桌面与浏览器动作

acceptance_ids：AX-FR37。Read：PRD第8.37节、WF14、DATA execution_lease/device_command、BACK动作、AGENT PreToolUse、FRONT独立停止。参考：design/assets/ui-v10/Y08.png。

1. Data：保存唯一action_id、目标账号/窗口、参数摘要、原审批、ExecutionLease及后置观察。
2. Backend：验证当前Allow/Ask/Deny、源批准、期限和目标，云端停止请求与本地停止结果分别记录。
3. Agent：只能提出受控动作计划，发送前复验目标，提交未知转原结果核查。
4. Frontend：显示动作对象、影响、确认、执行、中断、人工接管和源结果，提供独立本地停止。
5. Integration / DoD：真实设备正常动作与直接拒绝均通过；并发、锁屏、换班、离线、停止及迟到命令不产生新增越权输入，未知提交不自动重发，原业务结果可核查。

### S008-FR38 个人持续工作

acceptance_ids：AX-FR38。Read：PRD第8.38节、WF15、DATA schedule/memory/notification、BACK个人资源、AGENT Handoff、FRONT W/Y。参考：design/assets/ui-v10/W06.png。

1. Data：实现计划版本/时区/时点唯一键、个人记忆来源、成果、通知及委托归属。
2. Backend：调度计划与事件，暂停仅限制未来触发，已有Run独立取消；通知送达和阅读分列。
3. Agent：后台任务保留原员工或部门服务归属，Memory按当前来源权限消费，压缩保留未决动作及预算。
4. Frontend：全部19个关联页面显示计划、持续任务、成果、记忆、提醒、暂停/取消和删除传播状态。
5. Integration / DoD：真实时区和重复事件不重复触发，暂停与取消语义独立；撤权和记忆来源删除传播有效，后台实际费用与本人/部门归属正确。

### S008-FR39 终端部署与维护

acceptance_ids：AX-FR39。Read：PRD第8.39/13.2节、DATA device/client_release/certification/install_receipt、BACK设备管理、FRONT更新。参考：design/assets/ui-v10/Z01.png。

1. Data：保存设备、认证组合、包摘要/签名、兼容矩阵、部署批次、安装回执及支持记录。
2. Backend：实现登记、撤权、认证、分发及更新策略，未认证原生能力不得启用。
3. Agent：NOT_APPLICABLE于安装和信任决定；终端能力只按当前认证及权限提供给任务。
4. Frontend：Z01—Z08及相关入口显示下载、安装、兼容、实际版本、撤权和支持；客户端安全停止后执行签名更新。
5. Integration / DoD：真实获准OS/VDI组合完成安装、独立运行、更新、撤权及恢复，实际安装回执可核验；无法联系设备时保留离线状态，不宣称本地清理完成。

## 6. 独立验证工单与业务接收

### S009-V01 全部适用BDD与页面行为

Read：PRD第8章全部BDD、第5章20条WF、验收映射、47份开发记录及各功能当前实现。使用ENV01—06提供的真实账号、数据、模型、接口和设备。按release_manifest执行固定范围内的合法成功、空集合、加载、错误、拒绝、等待、取消、重复、刷新、身份切换和恢复；写入后重新连接读取，结果验证实际消费者。

DoD：当前范围128条生产BDD及47条UI BDD全部有明确结果；FR16-A/B按INACTIVE条件保留，不填PASS；其余适用项及288个页面行为均满足。各批次结果必须注明范围，未实现功能继续NOT_RUN。修改限tests/acceptance/及对应验证记录，产品错误回到原S008任务处理。

### S010-V02 身份、内容与执行安全

Read：PRD BR01/BR09/BR13—30、AC04全部子项、HLD第8节、TRB及对应开发记录。使用真实合法和无权账号，覆盖检索、原文、缓存、下载、导出、恢复、模型凭证、工具直接调用、Prompt注入、共享终端、Native Messaging和过期租约。

DoD：合法任务成功且所有验收内未授权访问和动作被拒绝，当前撤权传播、日志脱敏及源端权限得到验证；记录真实测试范围和未验证项。不得通过全部拒绝请求满足安全验收。权限事件关联实际使用方和审计。

### S009-V03 性能、容量与可访问

Read：NFR01/02/03/07/14/15/17、PRD AC07及子项、FRONT第6/7节。固定真实请求分布、并发、硬件、模型版本及测量窗口，测量端到端时延、失败、队列、CPU/内存、原生唤起/停止、语音、缩放、多显示器及键盘/读屏。

DoD：按ENV06事前批准目标报告P95、样本、失败和完整窗口，整月可用性需要完整月证据。视觉比较当前NOT_RUN；行为和辅助技术检查可以执行。不能以较少数据或只测成功请求替代指定分母。

### S011-V04 备份、迁移与恢复

Read：HLD第7节、各数据迁移说明、PRD AC06/08及NFR06/12、实际备份与源交易/费用依据。在获准独立环境执行数据库迁移、进程中断、存储恢复、索引重建和终端恢复，验证当前授权、删除标记、业务唯一键和未结预占。

DoD：实际RTO/RPO有时间依据，持久内容和金额逐项核验，恢复不重发源交易/模型调用/原生输入，已撤销内容不重新开放；运营责任人能复现职责范围内恢复。失败保持原有效版本及明确未结责任。

### S011-V05 版本发布与运营就绪

Read：当前manifest、V02/V03/V04结果、PRD第13.2节、FR32/39开发记录。准备不可变构建物、SBOM/依赖许可、配置与秘密引用、签名包、健康检查、告警阈值、值班/备岗、处理时限及支持资料。部署动作仅在相应用户授权和目标明确时执行。

DoD：目标环境的实际部署或安装回执、版本、健康和业务smoke一致；停止新调用、切换有效版本和恢复方法可复验；生产监测及支持岗位能够接收真实告警。没有生产授权时完成可检查制品及说明，生产部署状态保持未执行。

### S009-V06 独立团队、移交与价值

Read：AC09/10全部子项、FR11/26/27/31/32/33、GOAL05/06/10及当前批次记录。组织已获准两个独立团队完成申请、接入、发布、运行和问题定位；运营用自身账号执行必要维护与恢复；业务/财务核对观察窗口、采用、基线、参照和完整成本。

DoD：两个团队的真实任务成功，运营实际接收，未通过项持续可见，业务价值结论具有分母、区间及归因限制。月度、四周基线及专业观察窗口未完成时相应检查继续NOT_RUN；文档交付不能代替使用结果。

## 7. 必要决定与工单责任

| decision_id | 来源类型 / 当前状态 | 当前决定及影响 | 重新核验与责任 |
|---|---|---|---|
| PLAN-D01 | EXPLICIT / CONFIRMED | 用户授权在另一窗口规划完成后按目标、规则和计划持续开发，开发阶段完成后执行S009测试 | 2026-11-11已确认规划窗口completed，S008维护实施和验证证据 |
| PLAN-D02 | INFERRED / PROPOSED | 采用本文件工程目录、任务边界、岗位容量和人日区间；完整业务范围继承PRD | C01核验实际环境后调整工程选择；资源变化重算排期，不缩减需求 |
| PLAN-D03 | EXPLICIT / CONFIRMED | 当前用户授权全部模拟接口和模拟数据用于开发及S009测试；文件编辑方式、视觉功能及Git恢复继续遵守根规则 | 2026-11-11已更新规则与任务范围，验证标明SIMULATED |
| PLAN-D04 | UNKNOWN / NEEDS_INPUT | 企业正式服务、终端、资料、质量及资源条件继承HLD-U01—U06 / TRB C01—C06 | ENV01—06逐条件提供证据，限制对应调用/验收/发布 |
| PLAN-D05 | EXPLICIT / CONFIRMED，来源PRD D25 | FR16独立服务INACTIVE，FR23业务方案独立保留；WF16—18按候选领域准入 | 真实启用决定到达后补充必要任务和验收，不复用停用检查声明算法完成 |
| PLAN-D06 | EXPLICIT / CONFIRMED | 2026-11-11用户授权主窗口分类工作，创建并指导多个gpt-6.1-sol开发窗口 | 主窗口维护共享文件、调度、集成与验收；三个开发窗口按下表独占文件写入；S009等待全部开发完成 |

### 7.1 当前开发窗口与写入责任

| 开发类别 | 负责工单 | 窗口 | 独占写入范围 |
|---|---|---|---|
| 共享文件、环境与总集成 | 总调度及集成验收 | 当前主窗口01a1c632-04e8-7951-8e53-b7c58fbede98 | tests/conftest.py、根依赖与锁文件、根配置、planning、开发索引及主窗口55438数据库和8768后端进程；identity具体开发交由C05窗口 |
| 共享规范与类型 | S008-C02 | C02 共享协议与类型开发，01a1c9b4-9139-7881-b08e-6a9d6bc4fc48 | design/lld、OpenAPI、Python contracts、packages/contracts、tests/engineering、BACK第4节、LLD索引及C02主记录 |
| Web共用交互 | S008-C05 | C05 Web 共用交互开发，01a1c9b4-ecf7-71b0-97ea-f691fa979540 | apps/web共用模块、外壳、路由及FR14页面，tests/web中的C05、FR14与当前FR12同源检查及C05主记录；FR07专属功能目录与针对性页面检查由下列FR07窗口维护 |
| 原生端与本地执行 | S008-C07 | C07 原生端与本地执行开发，01a1c9b5-6abe-72b2-b451-71cc75345ffe | apps/desktop、apps/browser-extension、services/device-executor、tests/device及C07主记录 |
| 数据迁移、持久运行与任务后端 | S008-C03剩余runtime、S008-FR12 | 复用C07 原生端与本地执行开发窗口，01a1c9b5-6abe-72b2-b451-71cc75345ffe | migrations、senly/runtime、tests/integration/storage、tests/acceptance/S008-FR12、C03与FR12主记录；迁移包含身份、等待规则、会话范围、多任职及FR07计量，后续迁移由该窗口唯一写入 |
| 模型出口与计量 | S008-FR07完整业务开发 | 复用C07 原生端与本地执行开发窗口，01a1c9b5-6abe-72b2-b451-71cc75345ffe | senly/model_gateway、senly/metering、apps/web/src/features/model_gateway、FR07针对性页面检查、tests/acceptance/S008-FR07及FR07主记录；迁移责任保持，共享路由与外壳由C05维护 |
| 工程验证与部署基础 | S008-C08 | 复用C02 共享协议与类型开发窗口，01a1c9b4-9139-7881-b08e-6a9d6bc4fc48；主窗口维护完整工程链执行器 | C02窗口维护CI、deploy的数据库/证据/模拟/备份与部署资料、所属operations检查及C08主记录；主窗口独占deploy/verify.py、deploy/artifacts.py及tests/operations/test_verification_plan.py，维护完整计划、执行与制品消费；tests/conftest.py继续由主窗口维护 |
| 身份基础维护、管理与组织选择 | S008-C04维护及S008-FR14完整业务开发 | 复用C05 Web共用交互开发窗口，01a1c9b4-ecf7-71b0-97ea-f691fa979540 | identity、tests/security、tests/integration/identity、tests/acceptance/S008-FR14、C04及FR14主记录、全部FR14关联Web页面及浏览器检查；迁移继续由C03窗口维护 |

三个开发窗口均使用gpt-6.1-sol及high推理设置。共享依赖、根配置、任务状态和索引由主窗口顺序维护。跨范围需求登记到本窗口所属工单的.research_work/coordination/{task_id}-requests.md，由主窗口转交目标窗口；各请求文件随工单保持唯一写入者，其他窗口读取后在自己的工单文件登记结果。开发窗口执行各自针对性检查，主窗口在代码稳定时组织全工程检查及跨模块运行验证。其余功能任务按既有依赖继续分配，当前分类不改变原有任务与验收范围。

C07独立模拟机制采用公共JCS摘要，34项开发检查及10项工程检查已复核，当前为IMPLEMENTED，必要身份与正式组合入口继续集成。同一窗口随后承接C03剩余runtime及FR12后端，主窗口结束对上述runtime文件的写入。0001—0006迁移已由主窗口完成和核验，后续迁移文件与执行顺序交由C03窗口唯一维护，主窗口提交身份存储的明确结构请求。各窗口使用独立数据库、socket、进程和证据目录。

岗位责任：S008按工单承担实施；数据岗位负责来源与迁移，后端负责领域接口和事务，Agent岗位负责节点和采用，Web负责页面消费者，终端负责本地执行与认证；S009独立验证，S010检查安全，S011维护实际环境，S012维护资料。当前姓名均UNKNOWN，不能记录为人员已承诺。

领域风险由对应工单承担：交易任务依赖原审批及原结果查询；专业任务依赖资质、用途和真实复核；模型任务依赖版本、区域、用量与预算；终端任务依赖当前OS会话、独立停止及认证。数据保护、迁移兼容和恢复遵守根规则及LLD；发现共享字段变化时同步C02和全部消费者。

### 7.2 当前依赖链的集成责任

主窗口集中维护共享文件、依赖、阻塞处理、服务交接和集成验收。后续功能按完整业务结果分配给已有窗口，覆盖全部适用数据、接口、页面与针对性验证。共享规范、迁移、环境、端口及进程继续保持唯一写入者。当前八项同源浏览器批次已经完成，C04与FR14具体开发依据.research_work/coordination/S008-FR14-handoff.md交给C05窗口，本次第7.1节更新起生效，主窗口结束对交接范围源码、测试及主记录的写入。

| 当前对象 | 剩余断言与必要输入 | 负责人及完成条件 |
|---|---|---|
| C02共享规范 | 当前55类资源、379项资源操作及27项核心操作的规范和消费类型已经准备完成；629项Python及18项TypeScript生成检查的九命令批次退出0，输入变化使整体证据为STALE，等待C08统一固定版本接收 | C02维护规范与自身证据，C03和C05维护所属实际消费者，主窗口执行完整工程链并复核验收，领域业务运行由所属FR验证 |
| C03持久运行 | 指定Run领取及普通队列兼容检查已通过，包含当前源码的七命令验证，存储21项及两种身份各70项通过；继续当前同源消费及C08完整工程链 | C03窗口维护runtime、迁移与实际数据库检查，主窗口接收并协调同源消费，证据见S008-FR12/final/results.json |
| C04身份基础 | 当前Cookie、Origin、CSRF及持久身份通过正式SIMULATED组合入口的八项同源场景；继续C08完整工程链 | 主窗口维护当前8768进程和身份接收，C08维护deploy.simulation，C05维护当前浏览器消费证据 |
| C05共用交互 | HTTP结果与正文、中文增量和取消、实际连接中断恢复、撤权拒绝、410重建、第二身份清理、重复事件、序号缺口及读取期间258项排队全部通过，继续当前工程接收 | C05负责5178及浏览器，主窗口负责8768；正式入口八项场景及父级共9项于UTC12时55分38秒结束，退出0且源码摘要保持一致，证据见S008-C05/runtime-browser-2026-11-11T12-53-04-159Z.json |
| FR12任务生命周期 | 当前后端状态、等待、取消、原结果与持久事件检查已经具备，继续完成当前同源批次与全部关联页面接收；执行、计量及业务来源适配按实际必要输入继续集成 | C03维护后端断言，C05维护页面接收，主窗口依据AX-FR12核查完整范围，不能用浏览器局部批次关闭全部FR |
| FR14身份管理 | 组织、岗位与用途选择的后端和上下文检查已通过；七类管理资源及25个关联页面、授权申请批准撤销、秘密生命周期和消费检查继续保留 | C05窗口接收C04基础及FR14后端、主记录和全部页面，迁移与规范由原有唯一执行者维护，主窗口处理共享依赖和最终集成验收 |
| C08工程与部署 | 完整检查链、独立数据库、实际制品、健康与备份、依赖清单、正式SIMULATED启动入口及证据采集 | 各文件遵守第7.1节唯一写入责任，主窗口负责完整链执行及共享构建目录，8768和5178进程交接由当前负责人确认 |

### 7.3 联调批次与工作调整

每个批次固定协议、源码摘要、锁文件、数据版本、环境、服务负责人和完整检查清单。当前正式同源接收使用SIMULATED-joint-20261111-v2及0013_model_registry，8768通过deploy.simulation启动，新输出目录为.research_work/verification/S008-C08/joint-main-20261111T123621Z，5178消费该目录。实际配置摘要为58d07d7b2d9ed2151174561a388d360fa3c99207989e4105bd81ee84ae451b57，完整通过批次为UTC12时53分04秒至12时55分38秒，源码摘要保持一致。后续批次期间暂停无关依赖更新与服务重启，必要变更在结束该批次后登记新版本并复验受影响检查。其他窗口可以在隔离范围继续独立工作。

修改期间执行直接相关的行为、严格类型和接口消费检查，交接时完成全部必需检查。通过证据仅在输入、环境及使用关系仍然有效时复用；变化、失败及尚未解决的问题需要必要复验。完整工程链由C08协调执行，其他窗口保持共享构建目录的唯一写入责任。

完整工程批次由主窗口在独立worktree /Users/liuhaoxian/.codex/worktrees/c08/AI中台执行。原开发目录的当前代码、配置、设计、规划和记录通过成熟归档工具形成固定输入，逐文件核对原目录与隔离目录的SHA-256，再允许原开发窗口恢复写入。原代码保持原位置，隔离目录仅用于该版本的安装、构建和验证。主窗口独占隔离目录的构建、数据库和输出，各开发窗口按第7.1节维护原目录。结果保存源码归档、输入摘要、实际数据摘要和签名回执，后续原目录改动执行对应复验。验证结束后保留必要证据并归档该worktree。

每批报告新增可操作功能、已通过业务验收、剩余阻塞及负责人、版本和证据位置，测试数量仅作辅助。某任务连续两轮没有新增代码、有效证据或阻塞解除时，检查重复读取、重复验证及责任分配，调整安排并继续获准工作。重复检查次数本身不能作为失败依据，必要验证和完整要求继续保留。当前继续使用三个已有开发窗口，S009等待全部开发完成，生产接入保持NOT_RUN，FR16独立服务保持INACTIVE。

## 8. 验证命令、证据与续接

下列正式工程命令为C01需要建立的命令约定，当前文件或测试尚不存在，不能直接登记执行通过。C01根据实际依赖定义命令后，在自己的开发记录中保存最终参数；功能任务沿用同一入口，并把原BDD ID绑定到测试名称或测试元数据。

| check_id | 计划命令或实际操作 | 断言与证据 |
|---|---|---|
| CHECK-STATIC | `uv run ruff check services/platform tests`；`uv run pyright`；`npm --prefix apps/web run typecheck` | 代码规范、类型及生成接口消费一致；独立于业务结果 |
| CHECK-DATA | `uv run alembic upgrade head`及`uv run pytest tests/integration/storage`，在登记隔离数据库执行 | 真实迁移、复合约束、金额/时间/版本、重新连接回读及权限 |
| CHECK-FR | `uv run pytest tests/acceptance/S008-FRxx`，xx使用实际工单编号 | 对应AX集合的真实成功、拒绝、状态、源结果及下游采用；失败保留 |
| CHECK-UI | `npm --prefix apps/web run test:e2e -- --grep S008-FRxx` | 对应CSV页面、对象、角色、状态及操作；通过后端接口连接本轮SIMULATED适配器，检查持久记录、状态及后续使用 |
| CHECK-AGENT | `uv run pytest tests/evals`，使用登记的真实任务集合和模型Profile | 实际模型/工具调用、权限、预算、引用、节点终止及业务采用 |
| CHECK-DEVICE | `npm --prefix apps/desktop run test:integration`及ENV05对应原生验收操作 | 真实设备认证、授权、本地停止、目标变化、安装及升级回执 |
| CHECK-DESIGN | `uv run --frozen python design/validate_design_documents.py` | 使用当前锁定工程环境及正式SchemaRegistry；文档、Schema、来源和样本一致 |

所有业务命令必须绑定task_id、acceptance_id、check_id、代码与环境身份、模型/数据/配置版本、实际开始结束时间、退出码、原始输出、后续消费者及证据路径。临时证据保存在`.research_work/verification/{task_id}/`，正式可分享证据只保留获准摘要和受控引用；敏感原文不提交仓库。开发记录保留可复现路径及摘要，不手写成功回执。

本计划以Markdown为唯一状态来源，不维护第二份可独立修改的JSON状态。规划检查使用成熟Markdown解析器提取表格并校验唯一ID、完整范围及DAG；以后接入任务系统或需要JSON证据校验时，由该唯一来源导出符合S000 Schema的快照并使用validate_delivery.py，禁止把Markdown直接交给JSON校验器。

当前remaining_task_ids为第2节所有state不等于ACCEPTED的任务；next_task_id为S008-FR07；continuation.mode为AUTHORIZED_BACKLOG。当前继续完成第7.2节现有依赖链的验收，C03窗口完成运行基础交接后承接FR07，C08独立工作继续并行。ENV01—06使用当前获准模拟接口、数据及版本。完成一项后根据依赖表和实际前置产物继续下一项已授权任务，保留全部未验收承诺，不重复请求相同范围授权。C02后续扩展继续随功能维护全部消费者。

任务开始、关键验证和结束时更新唯一开发记录及索引；索引只承担检索。每次续接重新读取当前文件、相关代码、实际环境和用户最新修改，不能根据历史聊天声明跳过验证。

续接时读取AGENTS.md中的多窗口协作要求及本文件第7.1—7.3节，核实当前窗口、服务、端口、数据版本和证据有效性。保留已确认的完整业务责任及共享文件唯一写入者，先处理已有阻塞与可执行验收，再按必要产物推进后续工单。当前责任交接尚未确认时，不根据历史建议自行改变写入范围。
