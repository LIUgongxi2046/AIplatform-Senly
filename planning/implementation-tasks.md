# Senly / HeySenly 实施任务

日期2026-12-04（Asia/Shanghai），模式 INCREMENTAL_UPGRADE / CONTINUOUS_DELIVERY。任务状态唯一来源为本项目目录中的第2节。依据 PRD V1.7.0 + V1.8.0治理升级增量、HLD V1.1.0/V1.2.0、四份 LLD V1.1.0/V1.2.0 与 TRB 条件 C01—C10。第3节登记工作目录、开发阶段收口与治理升级批次顺序，第7节指定资源责任、并行写入边界和证据接收方式。

2026-11-11当前用户授权全部使用模拟接口和模拟数据。本轮开发与S009测试的环境范围为SIMULATED，包含ENV01—ENV06的身份、存储、模型、业务接口、资料、设备状态和接收角色。全部任务、需求、页面及异常流程继续保留。模拟服务通过正式接口进入业务流程，保存可重新读取的记录，支持配置版本、失败、取消、未知、重复请求、撤权及恢复。外部接口使用独立模拟适配器，环境配置明确选择模拟能力；错误正常报告。任务验收注明SIMULATED范围，生产环境的账号、许可、签名、真实调用和业务接收证据单独保留NOT_RUN。生产资料缺失不阻止本轮开发与测试。S009继续等待S008开发完成后启动。

## 1. 输入、状态与共用工单字段

完成开发同时满足高保真原型1:1还原及完整业务真实可用，精确定义引用[完成目标第3节](完成目标.md)。逐页原型还原、正式接口实际消费、持久重读、模型/工具实际调用及后续业务接收共同构成完成条件。SIMULATED检查按其环境接收，缺少对应真实接入证据的能力继续待验收。全部51项S008（47项基线与4项V1.8.0治理升级）保留原DoD、当前适用BDD及页面，S009按完整开发交付启动条件执行。

必读`@AGENTS.md`、`@planning/完成目标.md`、`@planning/验收映射.md`、`@design/PRD.md`、`@design/PRD-V1.8.0-治理升级.md`、`@design/HLD.md`、`@design/HLD-V1.2.0-治理升级.md`、`@design/LLD-DATA.md`、`@design/LLD-BACK.md`、`@design/LLD-AGENT.md`、`@design/LLD-FRONT.md`、`@design/LLD-DATA-V1.2.0-治理升级.md`、`@design/LLD-BACK-V1.2.0-治理升级.md`、`@design/LLD-AGENT-V1.2.0-治理升级.md`、`@design/LLD-FRONT-V1.2.0-治理升级.md`、`@design/lld/shared.schema.json`、`@design/lld/governance-upgrade-v1.8.0.schema.json`、`@design/TRB评审报告.md`、`@design/TRB评审报告-V1.2.0-治理升级.md`及`@docs/development/index.md`。各工单补充章节、对象和前置产物；这些实际路径共同构成每项工单的必需上下文，不能仅阅读任务标题后编码。

前端必读`@design/prd-prototype-map.csv`、`@design/prd-prototype-map-v1.8.0.csv`、`@design/ui/new/Senly_AIplatform_v10/index.html`、`@design/ui/new/Senly_AIplatform_v10/tokens.json`、`@design/ui/new/Senly_AIplatform_v10/design-system.md`、`@design/ui/new/Senly_AIplatform_v10/workspace-shell-v9.css`、`@design/ui/new/Senly_AIplatform_v10/layout-v9.css`、`@design/ui/new/Senly_AIplatform_v10/governance-upgrade-v11-spec.md`、`@design/ui/new/Senly_AIplatform_v10/governance-upgrade-v11.js`、`@design/ui/new/Senly_AIplatform_v10/governance-upgrade-v11.css`及CSV登记的source_files。基础288页原型参考图位于`design/assets/ui-v10/`，按本功能关联行的screenshot定位，工单另给一个代表路径；V1.8.0新增14页按`prd-prototype-map-v1.8.0.csv`登记的Senly v10源码、DOM与规范核验，visual_validation保持NOT_RUN。基础视口1440×1000、助手420×720；验证600/760/960/1100/1280px适用断点、键盘和缩放。当前禁止主动视觉操作，原图比较保持NOT_RUN，源码和行为检查正常执行。

| 共用字段 | 每项工单的明确规则 |
|---|---|
| 需求来源 | 当前用户规划要求；PRD对应FR、WP、全部BDD和AC；HLD/LLD及TRB当前条件 |
| acceptance_ids | 功能任务使用AX-FRxx，精确成员由验收映射表登记；共享任务使用AC-Cxx；企业准备使用AC-ENVxx；独立验证使用AC-Vxx |
| 相关开发记录 | 51项 S008 各有唯一指定路径。已有交接按开发记录索引查询，V1.8.0新增4项工单在实施开始时创建同名主记录。 |
| depends_on | 总表列出必须先完成独立交付检查并达到ACCEPTED的前置任务；组合验收及生产观察另列。已开始的局部工作保留，完整接收等待必要产物；必要产物分别登记SATISFIED/PENDING，不根据局部通过提升整个前置任务状态 |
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
| S008-C03 | 数据迁移、持久调度与事务事件 | S008-C02,S008-C04 | ENV01 | 12 | 18 | ACCEPTED | docs/development/S008-C03.md |
| S008-C04 | 请求身份、资源授权及秘密引用基础 | S008-C02 | ENV01 | 8 | 12 | ACCEPTED | docs/development/S008-C04.md |
| S008-C05 | Web外壳、表单、缓存与事件客户端 | S008-C02 | NONE | 12 | 18 | IMPLEMENTED | docs/development/S008-C05.md |
| S008-C06 | Agent治理与隔离执行基础 | S008-C03,S008-FR07 | ENV03,ENV04,ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-C06.md |
| S008-C07 | Electron、扩展与本地执行协议基础 | S008-C02,S008-C04 | ENV05 | 18 | 28 | ACCEPTED | docs/development/S008-C07.md |
| S008-C08 | CI、真实证据采集及部署基础 | S008-C01 | ENV01 | 8 | 12 | ACCEPTED | docs/development/S008-C08.md |
| S008-C09 | V1.8.0治理升级共享底座（Schema、0145—0149迁移、工具目录与14页正式路由） | S008-C02,S008-C03,S008-C04,S008-C05,S008-C06 | ENV01,ENV09 | 10 | 16 | IMPLEMENTED | docs/development/S008-C09.md |

### 2.2 功能工单

每行S008-FRxx的acceptance_ids为同编号AX-FRxx；开发记录路径为显式登记值。功能工单在第5节给出五项实施步骤和可观察DoD。全部关联页面和协同操作纳入验收映射，不以代表页面替代完整集合。

| task_id | FR | WP | module | depends_on | ENV | 人日下限 | 人日上限 | state | development_record |
|---|---|---|---|---|---|---:|---:|---|---|
| S008-FR01 | FR01 | WP03 | conversation | S008-FR08,S008-C06,S008-FR30,S008-C05 | ENV01,ENV03,ENV04,ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR01.md |
| S008-FR02 | FR02 | WP06 | analysis | S008-FR10,S008-C06,S008-FR30,S008-FR11 | ENV02,ENV03,ENV06 | 10 | 16 | IMPLEMENTED | docs/development/S008-FR02.md |
| S008-FR03 | FR03 | WP06 | inventory | S008-FR10,S008-FR29,S008-C06,S008-FR30,S008-FR11 | ENV02,ENV03,ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR03.md |
| S008-FR04 | FR04 | WP06 | inventory | S008-FR03,S008-FR09 | ENV02,ENV06 | 8 | 12 | IMPLEMENTED | docs/development/S008-FR04.md |
| S008-FR05 | FR05 | WP06 | inventory | S008-FR04 | ENV02,ENV06 | 10 | 16 | IMPLEMENTED | docs/development/S008-FR05.md |
| S008-FR06 | FR06 | WP06 | inventory | S008-FR05,S008-FR30 | ENV02,ENV06 | 10 | 16 | IMPLEMENTED | docs/development/S008-FR06.md |
| S008-FR07 | FR07 | WP02 | model_gateway | S008-C03,S008-C04,S008-C05 | ENV01,ENV03 | 18 | 28 | IMPLEMENTED | docs/development/S008-FR07.md |
| S008-FR08 | FR08 | WP03 | knowledge | S008-FR15,S008-C04,S008-C05 | ENV03,ENV04,ENV06 | 18 | 28 | IMPLEMENTED | docs/development/S008-FR08.md |
| S008-FR09 | FR09 | WP04 | integration | S008-C03,S008-C04,S008-C05 | ENV02 | 14 | 22 | IMPLEMENTED | docs/development/S008-FR09.md |
| S008-FR10 | FR10 | WP04 | semantic | S008-FR28,S008-FR29 | ENV02,ENV06 | 10 | 16 | IMPLEMENTED | docs/development/S008-FR10.md |
| S008-FR11 | FR11 | WP05 | catalog | S008-C06,S008-FR09,S008-FR13,S008-FR31,S008-FR08,S008-FR10,S008-C05 | ENV01,ENV02,ENV03,ENV06 | 24 | 36 | IMPLEMENTED | docs/development/S008-FR11.md |
| S008-FR12 | FR12 | WP02 | runtime | S008-C03,S008-C05 | ENV01 | 16 | 24 | IMPLEMENTED | docs/development/S008-FR12.md |
| S008-FR13 | FR13 | WP02 | observability | S008-C03,S008-FR07,S008-C06,S008-C05,S008-C08 | ENV01,ENV03,ENV06 | 22 | 34 | IMPLEMENTED | docs/development/S008-FR13.md |
| S008-FR14 | FR14 | WP01 | identity | S008-C04,S008-C05 | ENV01 | 14 | 22 | IMPLEMENTED | docs/development/S008-FR14.md |
| S008-FR15 | FR15 | WP03 | parsing | S008-C03,S008-FR07,S008-C05 | ENV03,ENV04,ENV06 | 18 | 28 | IMPLEMENTED | docs/development/S008-FR15.md |
| S008-FR16 | FR16 | WP11 | forecast | S008-C02,S008-C05 | NONE | 3 | 5 | IMPLEMENTED | docs/development/S008-FR16.md |
| S008-FR17 | FR17 | WP09 | pharmacy | S008-FR01,S008-FR11,S008-FR30 | ENV02,ENV03,ENV04,ENV06 | 10 | 16 | IMPLEMENTED | docs/development/S008-FR17.md |
| S008-FR18 | FR18 | WP09 | suppliers | S008-FR15,S008-FR09,S008-FR11,S008-FR30 | ENV02,ENV04,ENV06 | 10 | 16 | IMPLEMENTED | docs/development/S008-FR18.md |
| S008-FR19 | FR19 | WP09 | training | S008-FR08,S008-FR11,S008-FR31 | ENV03,ENV04,ENV06 | 10 | 16 | IMPLEMENTED | docs/development/S008-FR19.md |
| S008-FR20 | FR20 | WP10 | support | S008-FR09,S008-FR11,S008-FR30,S008-FR31 | ENV02,ENV03,ENV04,ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR20.md |
| S008-FR21 | FR21 | WP10 | membership | S008-FR20,S008-FR29 | ENV02,ENV04,ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR21.md |
| S008-FR22 | FR22 | WP10 | recall | S008-FR29,S008-FR09,S008-FR30,S008-FR11 | ENV02,ENV04,ENV06 | 12 | 20 | IMPLEMENTED | docs/development/S008-FR22.md |
| S008-FR23 | FR23 | WP11 | replenishment | S008-FR06,S008-FR10,S008-FR29,S008-FR11,S008-FR33 | ENV02,ENV03,ENV06 | 18 | 28 | IMPLEMENTED | docs/development/S008-FR23.md |
| S008-FR24 | FR24 | WP12 | followup | S008-FR17,S008-FR09,S008-FR30,S008-FR11 | ENV02,ENV04,ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR24.md |
| S008-FR25 | FR25 | WP12 | prescription | S008-FR17,S008-FR15,S008-FR09,S008-FR30 | ENV02,ENV04,ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR25.md |
| S008-FR26 | FR26 | WP07 | opportunities | S008-C03,S008-C04,S008-C05 | ENV06 | 10 | 16 | IMPLEMENTED | docs/development/S008-FR26.md |
| S008-FR27 | FR27 | WP07 | readiness | S008-FR26,S008-FR30 | ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR27.md |
| S008-FR28 | FR28 | WP04 | data | S008-C03,S008-C04,S008-C05 | ENV02,ENV04 | 16 | 24 | IMPLEMENTED | docs/development/S008-FR28.md |
| S008-FR29 | FR29 | WP04 | ontology | S008-FR28,S008-FR09 | ENV02,ENV06 | 14 | 22 | IMPLEMENTED | docs/development/S008-FR29.md |
| S008-FR30 | FR30 | WP07 | cases | S008-C03,S008-C04,S008-C05 | ENV01,ENV02,ENV06 | 16 | 24 | IMPLEMENTED | docs/development/S008-FR30.md |
| S008-FR31 | FR31 | WP05 | assets | S008-C03,S008-C04,S008-C05 | ENV03,ENV04,ENV06 | 14 | 22 | IMPLEMENTED | docs/development/S008-FR31.md |
| S008-FR32 | FR32 | WP07 | acceptance | S008-FR13,S008-FR27,S008-FR31,S008-C08 | ENV01,ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR32.md |
| S008-FR33 | FR33 | WP07 | adoption | S008-FR32 | ENV06 | 12 | 18 | IMPLEMENTED | docs/development/S008-FR33.md |
| S008-FR34 | FR34 | WP08 | desktop | S008-C07,S008-FR12,S008-FR39 | ENV01,ENV05,ENV06 | 18 | 28 | IMPLEMENTED | docs/development/S008-FR34.md |
| S008-FR35 | FR35 | WP08 | context | S008-FR34,S008-FR15,S008-FR07 | ENV03,ENV04,ENV05 | 20 | 30 | IMPLEMENTED | docs/development/S008-FR35.md |
| S008-FR36 | FR36 | WP08 | guidance | S008-FR35,S008-C06 | ENV03,ENV05,ENV06 | 22 | 34 | IMPLEMENTED | docs/development/S008-FR36.md |
| S008-FR37 | FR37 | WP08 | device_actions | S008-FR35,S008-FR09,S008-C06 | ENV02,ENV05,ENV06 | 24 | 36 | IMPLEMENTED | docs/development/S008-FR37.md |
| S008-FR38 | FR38 | WP08 | personal | S008-FR12,S008-FR31,S008-FR30,S008-C06,S008-FR34 | ENV01,ENV03,ENV04,ENV05,ENV06 | 22 | 32 | IMPLEMENTED | docs/development/S008-FR38.md |
| S008-FR39 | FR39 | WP08 | fleet | S008-C07,S008-FR14,S008-C05,S008-C08 | ENV01,ENV05 | 20 | 30 | IMPLEMENTED | docs/development/S008-FR39.md |
| S008-FR40 | FR40 | WP13 | harness | S008-C09,S008-FR07,S008-FR11,S008-FR12,S008-FR13,S008-FR14 | ENV01,ENV03,ENV06,ENV09 | 20 | 32 | IMPLEMENTED | docs/development/S008-FR40.md |
| S008-FR41 | FR41 | WP13 | ontology | S008-C09,S008-FR09,S008-FR10,S008-FR28,S008-FR29 | ENV02,ENV06 | 22 | 34 | IMPLEMENTED | docs/development/S008-FR41.md |
| S008-FR42 | FR42 | WP13 | plugins | S008-C09,S008-FR09,S008-FR11,S008-FR14,S008-FR31 | ENV01,ENV07,ENV08 | 22 | 34 | IMPLEMENTED | docs/development/S008-FR42.md |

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
| ENV07 | AC-ENV07 | HLD-U07 / TRB C08；身份安全与CP26负责人 | 生产外部OAuth 2.1 / OIDC On-Behalf-Of IdP端点、客户端登记、Scope矩阵与实时撤权同步配置；连通与撤权阻断证据 | NONE | TODO | docs/readiness/ENV07.md |
| ENV08 | AC-ENV08 | HLD-U08 / TRB C09；集成与安全审核团队 | 生产外部MCP服务端清单、协议版本、外联域名白名单及能力漂移重审责任人；基线快照与漂移告警演练证据 | NONE | TODO | docs/readiness/ENV08.md |
| ENV09 | AC-ENV09 | HLD-U09 / TRB C10；运维、质量与领域团队 | 生产Linux gVisor/runsc隔离宿主节点、认证镜像摘要清单、NFR18—NFR21生产压测资源及行业StarterPack真实样本集 | NONE | TODO | docs/readiness/ENV09.md |

### 2.4 独立验证任务

各验证任务按不可变 release_manifest 保存结果。表中列出专属输入。S009统一等待51项S008适用开发、集成检查和记录齐备，固定待测版本并结束对应写入。M4提供P0开发证据供全量测试接收；M-U3提供V1.8.0三域治理升级与V10垂直样板开发证据。

完成依赖独立于开始验证的条件：V01—V04及V07最终ACCEPTED要求ALL-S008当前适用实现与对应检查全部满足；ALL-S008精确指第2.1/2.2节51项任务。V05的发布完成依赖V01—V04与V07当前manifest范围全部通过；V06依赖ALL-S008及V01—V05、V07。允许按批次逐项验证，但不能使用一次局部检查关闭父任务。生产发布必须同时具备业务成功、安全、性能、恢复和运行支持证据。

| task_id | acceptance_ids | depends_on | ENV | 人日下限 | 人日上限 | state | 修改范围与记录 |
|---|---|---|---|---:|---:|---|---|
| S009-V01 | AC-V01 | S008-FR12,S008-FR13,S008-FR32 | ENV01,ENV02,ENV03,ENV04,ENV05,ENV06 | 30 | 45 | TODO | tests/acceptance/、docs/verification/S009-V01.md |
| S010-V02 | AC-V02 | S008-FR14,S008-FR09,S008-FR35,S008-FR37 | ENV01,ENV02,ENV04,ENV05 | 15 | 25 | IN_PROGRESS | tests/security/、docs/verification/S010-V02.md |
| S009-V03 | AC-V03 | S008-FR13,S008-FR36,S008-FR39 | ENV01,ENV03,ENV05,ENV06 | 12 | 20 | TODO | tests/performance/、docs/verification/S009-V03.md |
| S011-V04 | AC-V04 | S008-C08,S008-FR12,S008-FR13,S008-FR28,S008-FR39 | ENV01,ENV02,ENV03,ENV04,ENV05 | 12 | 20 | TODO | deploy/、tests/recovery/、docs/verification/S011-V04.md |
| S011-V05 | AC-V05 | S010-V02,S009-V03,S011-V04,S008-FR32,S008-FR39 | ENV01,ENV05,ENV06 | 10 | 16 | TODO | deploy/、docs/operations/、docs/verification/S011-V05.md |
| S009-V06 | AC-V06 | S009-V01,S011-V05,S008-FR11,S008-FR31,S008-FR32,S008-FR33 | ENV01,ENV02,ENV03,ENV04,ENV05,ENV06 | 15 | 25 | TODO | docs/acceptance/、docs/operations/、docs/verification/S009-V06.md |
| S009-V07 | AC-V07 | S008-C09,S008-FR40,S008-FR41,S008-FR42 | ENV01,ENV02,ENV03,ENV06,ENV07,ENV08,ENV09 | 14 | 22 | IMPLEMENTED | tests/acceptance/V10-governance-upgrade/、docs/verification/S009-V07.md |

## 3. 依赖、批次与资源

```mermaid
flowchart TD
    C01 --> C02 --> C04 --> C03
    C01 --> C08
    C02 --> C05
    C03 --> FR12
    C05 --> FR12
    C03 --> FR07
    C04 --> FR07
    C05 --> FR07
    FR07 --> C06
    FR07 --> FR15 --> FR08 --> FR01
    C06 --> FR13 --> FR11
    C04 --> FR14
    C05 --> FR14 --> FR39 --> FR34
    FR12 --> FR34 --> FR35 --> FR36
    FR35 --> FR37
    FR34 --> FR38
    C02 --> C09
    C03 --> C09
    C04 --> C09
    C05 --> C09
    C06 --> C09
    C09 --> FR40 --> V07
    C09 --> FR41 --> V07
    C09 --> FR42 --> V07
```

图表示主要产物关系，精确依赖以第2节task_id表为准。FR26可以创建机会并保存证据，其采用完整性检查须在FR27/FR33可用后验证；FR32可以实现固定验收机制，具体业务接收等待被验收任务真实完成。这些是验证前置，不形成反向代码依赖。

| 批次 | 执行范围与出口 | 负责人和等待条件 |
|---|---|---|
| M0 | 当前设计与本计划版本固定；变更继续追溯 | S007/S006；现有设计检查可复验 |
| M1 | C01—C08适用基础，FR14、FR07、FR12及FR13运行证据能力 | 平台、数据、Agent、前端、终端；各自ENV条件 |
| M2 | FR15/08/01知识完整任务；FR39/34/35/36通用指导完整任务；其共享事项和身份产物 | 两条业务路径分别验收；客户端指导不依赖目标软件提供业务API |
| M3 | FR09/28/29/10、FR31/11、FR02—06；FR26/27/30；FR37/38；全部对应异常 | 领域负责人、集成、终端；源写入和原审批条件分别满足 |
| M4 | 全部29项P0、FR32/33、FR16停用约束及V01—V06对应的P0开发证据 | 固定首周期集合、独立维护、值班与真实采用窗口，交接给全量独立验证 |
| M5 | FR17—FR22，复用共享能力并执行各域全部BDD | 专业、采购、培训、客服、会员及质量负责人 |
| M6 | FR23—FR25；全部活动功能复验和完整移交 | 历史数据、专业资格、真实基准及完整成本；FR16独立启用另行判定 |
| M-U0 | V1.8.0/V1.2.0增量PRD、原型、HLD、四域LLD、TRB联合评审及S007工单规划定版（已完成至S007） | S006/S007；TRB-U01—U07闭环核查 |
| M-U1 | S008-C09共享底座与0145—0147迁移；FR40/41/42内核能力与大药业库存异常StarterPack（V10垂直样板先行） | 架构、数据、后端、Agent；ENV01—03模拟适配 |
| M-U2 | 三域完整治理服务（私有市场灰度、全链路血缘阻断、OSS07沙箱台账）及14个Senly v10新增页面1:1还原与浏览器联调 | Web前端、三域后端、设计保真核验 |
| M-U3 | 轨迹回放与双闭环评估、S010安全对抗与S009-V07（V10 30任务+AC11—AC13+NFR18—21）收口，并保持39项基线0回归 | 质量、安全、运维、S009-V07与ENV07—ENV09 |

人员容量建议为PROPOSED：架构1、后端3、数据2、Agent2、Web2、终端2、质量2、运维1，共15个技术岗位；业务产品负责人、安全及各领域专家按实际参与量另计。姓名和投入比例UNKNOWN。数据、原生支持、浏览器扩展、解析、专家复核与运营均已作为独立责任，不沿用原10人情境。

人日按第2节相加；日历排期使用“各任务工作量÷所属岗位每周有效容量”，再按精确依赖和真实等待取最长路径。有效容量计算采用每人每周5日×已确认投入比例，不能将全部岗位容量互换。估算不包含整月可用性、至少四周基线及业务采用观察窗口；这些窗口必须单独进入完成日期。资源未确认前只承诺依赖和验收出口，不填写具体交付日期。

| 估算范围 | PROPOSED人日 | 说明 |
|---|---:|---|
| 共享工程9项 | 93—142 | 基线8项83—126 + V1.8.0共享底座S008-C09（10—16） |
| P0功能32项 | 512—786 | 基线29项448—686 + V1.8.0三域治理FR40—42（64—100） |
| P1功能6项 | 66—104 | 各领域独立来源、专业条件和业务接收 |
| P2功能3项 | 42—64 | 补货业务、随访及处方材料；不含FR16独立服务启用 |
| FR16停用约束 | 3—5 | 当前有效范围检查及入口归属 |
| 独立验证7项 | 108—173 | 基线6项94—151 + V1.8.0三域与V10垂直样板S009-V07（14—22） |
| 当前工程与验证总计 | 824—1274 | 其中V1.7.0基线736—1136 + V1.8.0治理升级88—138，不含企业准备等待和观察窗口 |

估算基于当前设计和现有原型复用，尚无正式工程速度基线。范围、接口数量、设备组合、专业复核量或实际验证结果变化时，S007按未完成任务重新估算；不得通过删减功能或验收满足人日上限。

### 3.1 工作目录、授权与进度

规划维护会话为 `01a1f3fa-58c2-7c61-b583-d9fff083d4c8`。开发协调与总集成责任沿用 `01a1ea07-44c0-7f22-a8e3-e18f1350e705`。当前在主目录接续已授权开发和集成，S009 等待全部 S008 工单交付。

| 用途 | 目录与版本 | 续接时如何使用 |
|---|---|---|
| 任务表、主目录已有开发产物 | `<workspace-root>`，Alembic 源码 head 为 `0149_governance_wiring` | 工单接收条件以本文件为准。当前独立环境迁移及业务证据详见对应开发记录。 |
| 已登记的开发与同源联调目录 | `<isolated-worktree-integration>`，相同 HEAD 加不同未提交内容。已验证迁移至0086，0087为模型复核草稿；下文11月18日晚的相对证据路径均从此目录读取 | 继续使用该目录保留的页面、服务、数据库和测试。迁移负责人核对两处 revision、父关系、表和消费字段后确定接收方案，分别检查空库、历史升级与原数据。禁止按编号直接合并或跨目录沿用通过结论 |

第2节共67项（59项基线 + 8项V1.8.0治理升级新增）。5项共享任务已接收（ACCEPTED：`S008-C01`、`S008-C03`、`S008-C04`、`S008-C07`、`S008-C08`）。47项已实施（IMPLEMENTED：`S008-C02`、`S008-C05`、`S008-C06`、`S008-C09`、`S008-FR01`—`S008-FR42` 与 `S009-V07`）。`S008-FR16` 独立预测服务保持 `INACTIVE`。14项为 TODO（`ENV01`—`ENV09`、`S009-V01`、`S009-V03`、`S011-V04`、`S011-V05`、`S009-V06`）。`S010-V02` 为 IN_PROGRESS。`S008-FR40`、`S008-FR41`、`S008-FR42` 与 `S009-V07` 已完成第3轮 `SIMULATED` 官方入口及 V10 30 任务全链路闭环验收（37/37 通过）；`ENV01—ENV09` 生产接入与 `visual_validation` 保持 `NOT_RUN`。范围为302页（基础288 + 升级14）、428条基础关联及14页升级关联、140条业务 BDD（128 + 12）和53条界面 BDD（47 + 6）。

### 3.2 恢复后的功能顺序与开发记录

已开始的功能集合（FR01—FR15、FR17—FR39）与 `S008-FR16` 停用范围控制已在第四阶段顺序完成后端服务、三大工作台、HeySenly 桌面端联通及 288 页前端 UI 高保真 1:1 源码与 DOM 保真核验。C05 与 FR12 的正式 Run 入口、人工等待、决定、恢复和结果回读继续纳入回归验证。C02、C03、C04、C06 和 C08 提供该流程所需的输入与接收检查。

| 顺序与原工单 | 依赖的操作及开发入口 | 接收条件与后续使用 |
|---|---|---|
| 1．C05交付公共页面能力，FR12接收 | C02的接口类型、C03的Run及事件、C04的当前Session均有基础交付。恢复后从 L04 空结果文案和现有通知回执开始，检查 `tests/web/runtime-notifications.test.tsx`、`tests/web/notification-prototype.check.mjs` 中受影响断言 | C05独立核验公共外壳、状态和共用恢复行为。FR12沿 H01、R01、R02、待办和通知正常入口处理同一任务，验证等待、决定、取消、断线恢复、撤权与终态，检查原Run、Step、Job、成果和下游回读。全数接收 AX-FR12 的 A/B/C/D/UI01/UI02、28个关联页面和第5节全部守卫后交接 |
| 2．FR07模型与预算，交付 C06 与 FR15 | C03、C04、C05及已发布的 CP05 验证输入。恢复现有 M03 原调用、原结果查询及人工复核，接收 C02 生成类型、C03 复核迁移和 C08 正式组合 | models 负责 AX-FR07 全部9条 BDD 和13个关联页面，完成预算、调用归属、用量、取消与未知结果、审核后配置实际生效；协调负责人从正式入口核验并交付使用方 |
| 3．FR14、FR09、FR31、FR30、FR26及后续功能 | 按第2节逐项选择前置已接收的在途功能。FR14从受控管理操作进入，FR09使用当前资源授权，FR31从已发布资产进入，FR30处理事项及交接，FR26提交机会证据 | 各负责人完成第5节原工单和各自 AX 集合。对 FR07 或 FR12 所需的身份、额度、资产或事项，只交付该依赖的专属检查；回到请求方验证其实际消费 |
| 知识、经营与履约 | FR01接收原Run、附件和FR30转交；FR08接收FR15解析、索引与来源撤权；FR02—FR06使用指标来源、原审批及源交易。既有产物见 evidence-fr08、evidence-operations/current 和各开发记录 | 逐功能验证引用、建议进入原审批、同键唯一写入、Unknown查询、部分履约和差异处理，回读源结果，保留各自全部页面与BDD |
| 语义、领域与终端 | FR10、FR17—FR20、FR28/29及FR32—FR35已有部分服务与页面；FR26评分依据由S002/S005复核，C02发布给消费者 | 每域分别核验授权来源、正式组合、受限角色读写、实际页面和下游接收。FR34/35保留设备与当前OS会话检查，FR32/33分别保留独立移交与采用观察 |
| 全部后续批次 | 第2节保留其余工单和ENV准备任务。按M1—M6及精确依赖接续 | 保留各工单的数据、接口、业务Agent、页面与集成验收。必要输入缺失时记录受影响操作、责任人、恢复条件及首项检查，继续已有输入且具备接收人的工作 |
| V1.8.0 M-U1 共享底座优先 | 先行执行 `S008-C09`（`governance-upgrade-v1.8.0.schema.json`、DTO生成、`tool-catalog.json` 11→14、`0145—0147` 迁移与 `0142` 只读兼容视图、引号 `If-Match` 中间件及14页路由外壳） | 交付空库与 `0144→0147` 升级、RLS受限角色及DTO编译证据后，并行解锁 `S008-FR40`、`S008-FR41`、`S008-FR42` |
| V1.8.0 M-U1 垂直样板与 M-U2/M-U3 | 按目录隔离并行实施 `S008-FR40`、`S008-FR41`、`S008-FR42`：M-U1先打通大药业库存异常 `StarterPack` 垂直样板；M-U2完成14个Senly v10治理页面1:1还原与浏览器联调；M-U3完成双闭环评估与 `S009-V07`（V10 30任务）独立验收 | `UPG-T01—T11` 全数收敛，TRB `C08—C10` 闭环，39项既有基线回归0缺陷 |

全部 47 项 S008 任务（含此前缺失的 FR16、FR17、FR25、FR34—FR37 与 FR39）已在 `docs/development/` 补齐独立主记录并同步更新至[开发记录索引](../docs/development/index.md)。在另一个工作目录保留的历史记录与当前主目录产物一并纳入后续 `S009`—`S011` 企业实测移交核对。

### 3.3 当前集成证据与剩余断言

2026-11-27，完成第四阶段清零收尾与本地实机拉起验证（`SIMULATED` 范围）：
- 进程重启恢复与认证运行回归：修复 `deploy/simulation.py` 在 `--resume` 与 `--preview-accounts` 恢复路径仅当 `valid_until <= now` 时递增 `policy_version`，并修复 `seed_domains()` 在 `--preview-accounts` 下先选定会话范围再播种机会请求；复验 `tests/operations/test_simulation.py::test_simulation_resumes_original_session_and_run_after_process_exit[False-False-False-False]` **1/1** 通过（144.44s），`tests/security --identity-store=postgres` **107/107** 通过（30.06s），`tests/acceptance/S008-FR12/test_run_recovery.py` **32/32** 通过（152.85s）。
- 验收失败与错误清零：补齐 `senly_chat_fr01:55458` 专库及 `senly_c08_identity` 权限并同步 `FR01` 两处历史断言至真实 `RESOURCE_ACCESS_DENIED` 与完整 `_locator_label` 格式，`tests/acceptance/FR01` **14/14** 通过；补齐 `SENLY_FR29_DATABASE_URL`、`SENLY_MODEL_SOURCE_*`、`SENLY_RUNTIME_DATABASE_URL`，修复 `services/platform/src/senly/tooling/service.py` 中 `tooling.internal` 路由识别及 `tests/acceptance/FR08/test_knowledge_lifecycle.py` 解析字段绑定后，受限角色全集（`FR08`、`S008-FR07`、`S008-FR09`、`S008-FR11`、`S008-FR12`、`S008-FR31`，`--identity-store=postgres`）**284/284** 全部通过（0 失败，0 错误）。
- 本地实机全链路拉起与追溯校验：按[一键启动与企业生产切换清单](../docs/operations/quickstart-and-switchover.md)完成 PostgreSQL 18 空库迁移（`0142_data_product_revisions (head)`，285 表）、后端 8780（`--preview-accounts`）、Web Vite 5173（HTTP 200）、Device Executor（`.s/executor.sock` UDS 200）与 HeySenly Electron 桌面端实机拉起验证（6/6 通过），验证 FR16 返回 `service_status="INACTIVE"`；执行 `planning/validate_plan.py` 输出 `PASS`。最新证据与报告见 [S009 测试报告](../docs/verification/S009-test-report.md) 与 `.research_work/verification/phase4-final-20261127/`。

2026-11-27，完成第四阶段步骤 4（全量 288 页前端 UI 高保真 1:1 源码与 DOM 核对，共 5 组）与步骤 5（空库迁移、全量回归、安全及仓库收口核查）：
- 前端与桌面端构建及回归：`apps/desktop`（`tsc --noEmit && tsc`）与 `apps/web`（`tsc --noEmit && vite build && vite build --config vite.app.config.ts`）均通过；`npm --prefix apps/web test` **350/350** 通过（覆盖公共外壳、`employee`、`developer`、`governance`、`heysenly` 五组原型保真与业务交互用例），视觉截图比对依据现行授权保持 `NOT_RUN`。
- 全新空 PostgreSQL 18 迁移与基础套件回归：从零初始化 PostgreSQL 18 空库并执行 `alembic upgrade head` 迁移至最新 `0142_data_product_revisions (head)`（共 **285** 张业务与治理表）；`tests/acceptance/S008-FR23/test_replenishment.py` **4/4** 通过（复验 FR16 返回 `service_status="INACTIVE"` 与 `409 FORECAST_SERVICE_INACTIVE`）；`tests/engineering` **662/662** 通过；`tests/device` **41/41** 通过；`tests/integration/storage` **99/99** 通过；其余领域验收套件累计 410 通过。
- 安全与交付收口：密钥扫描（`.env.example`、`apps/web`、`apps/desktop`、`docs/`）`secret_leak_hits=0`；补齐 [.env.example](../.env.example)、[一键启动与企业生产切换清单](../docs/operations/quickstart-and-switchover.md)及全部 47 份 `docs/development/` 主记录；`ENV01`—`ENV06` 及企业生产验证 `S009`—`S011` 如实保持 `TODO` / `NOT_RUN`。原始日志存于 `.research_work/verification/phase4-step5-20261127/`。

2026-11-26，第四阶段步骤 1 第二组通过正式预览核对 FR02 对 FR10 生效定义的读取，经营指标可回读原查询并经 CP01 完成解释；过期查询拒绝生成当前结论。FR26 场景引用同一当前 FR27 就绪决定，FR32 由独立岗位验收及移交，FR33 按同一获准范围使用原移交回执。FR28 数据产品登记、修订与已核验来源检查点的重读通过；产品转换、质量样本、发布及生产连接继续按 FR28 接收条件执行。FR29 规则的核验、发布及版本回读通过。独立空 PostgreSQL 迁移到 `0142_data_product_revisions` 后正式组合检查通过。原始结果见 `.research_work/phase4-group2-20261126/` 和[开发记录索引](../docs/development/index.md)。

第二组共 95 项领域专项通过。FR31 正式预览回读原 Skill 和 Context，撤权后重提原登记仍拒绝读取。FR10 切换发布定义后，新查询消费新版本，旧查询保持原快照。4 项补货保护性回归通过，包含 FR16 保持 `INACTIVE`。第二组从正式预览收口后停在用户确认点，FR28 完整接收保留产品执行、质量及发布验证。生产接入继续保持 `NOT_RUN`。

2026-11-26，第四阶段步骤 1 第一组 FR18—FR24 完成当前后端接口、持久化及原记录回读检查。独立 PostgreSQL 从空库迁移到 `0140_followup_model_attribution`，正式组合检查通过。七项功能在受限角色下通过列表与详情回读，补货通过原审批等待、按原 Run 恢复、模拟建单与履约回读。培训、客服、会员、召回、补货和随访通过 CP01 使用真实 DeepSeek 并核验原生用量。第一组后端专项 46 项通过，FR16 继续拒绝启用。生产接入及各功能完整页面、业务验收保留原准入条件，状态以第 2 节为准。原始检查见 `.research_work/phase4-group1-20261126/` 及对应开发记录。

同轮保护性回归中，FR04、FR07、FR11、FR12 和 FR17 共 47 项通过。FR08 共 25 项通过，1 项在导入字段核查返回 409，继续从解析字段和核查请求检查转入知识库的原版本绑定。[FR08 开发记录](../docs/development/S008-FR08.md)

2026-11-21 按《GitHub工单实现路径》接收第 3.3 节的同一批 10 张工单。当前主目录以 `d8ecdfa512cec8913a82274292bd3e465fc2ca9c` 和已有未提交内容为基础，独立 SIMULATED PostgreSQL 空库升级至 `0098_access_grant_change_reason` 后运行各项检查。T14 联调写入、独立数据库和浏览器由本地执行者顺序维护。完整工单接收沿用第 2 节和第 5 节。

| 工单 | 本轮有效证据 | 仍需接收 |
|---|---|---|
| S008-C05 | Web 类型与制品构建通过。R02 与 R03 的决定及共用浏览器断线、取消、撤权和事件恢复复验通过 | 同一正式 Run 从应用入口到最终结果的浏览器联调，批准原型逐页检查 |
| S008-FR11 | D01 按模板创建项目和应用草稿，依当前授权显示调试次数并支持排序和分页。D02 保存推理策略与依赖并回读输入输出 Schema。D03 执行已保存的工作流，支持开始、模板转换、IF/ELSE、路径汇合、列表处理、CP01 模型节点、流程输出及 Chatflow 回复。F09 新增、编辑及移除变量并回读应用草稿，显示运行边界、草稿版本并进入同项目和应用的 F10。服务端提供系统变量只读目录，D03 从原 Run 读取身份、组织、应用、会话和运行编号。D03 读取固定修订的输入、环境和会话默认值，校验输入类型及必填条件，拒绝在表达式读取凭证。F02 配置覆盖及追加，D03 保存会话更新并供下游和同会话后续 Run 读取。恢复使用原会话快照，旧版本写入记录冲突。变量聚合读取已完成的原 Step 结果，保留跳过及缺失来源，下游消费已校验结果。问题分类通过固定模型选择已登记分支，参数提取验证必需字段及类型，下游读取原参数，D03 可回读分支和参数。Agent 按 F02 固定的策略、模型、工具、指令和迭代次数运行，已接入原动作查询并持久保存模型轮次与工具观察。迭代用尽或工具撤权时结束节点，下游保持等待。Agent V2 固定已发布 Skill 与 ContextProfile，并通过 CP01 分轮完成规划及执行，D03 可回读模型调用及 Skill 修订编号。每轮新发送续租受原 Run 期限约束，Agent 第二轮发送前、发送中及 Agent V2 原回执已确认后的进程中断沿用原调用与工具观察，到期停止执行。模型使用已启用修订及获批预算，支持原回执校验、处理中回读和未知发送停止。原模型租约过期后，后台 Worker 和 D03 受控入口均可按同一作业恢复。后台复验原会话及原授权，失效时保留作业至 Run 期限。到期后后台归集未确认发送，D03 可查供应商原回执并按原计价结算预占，原 Run 保留终态。R03 批准后按原修订与原发起人权限恢复原 Run，模型读取已保存的决定并保留原费用归属。退回、重复决定及原发起人撤权时不新增模型请求。Agent 运行服务通过 CP01 保存原 Step 结果并验证下一 Agent 节点按权限读取。F02 保存节点配置、连接、注释与编排类型，CodeMirror 代码按应用修订回读 | D01 接入系统和质量汇总，发布环境绑定及工具凭证消费，D03 模型记忆和视觉配置、取消与原授权失效后的原调用计量专项验证、Agent V2 会话记忆及 Skill 工具和资料适配、异常分支、结构化人工补充、岗位派发、转交及其他渠道、断点与附件，F11 应用包、应用评估与复核、正式发布清单、环境发布指针及 F08 配置消费 |
| S008-FR12 | 正常创建接口同事务登记初始 Job。通过网页发起的固定发布工作流进入人工等待，F10 打开原 Run 的人工任务并回读原决定。从同一 Job 恢复后经 F10 和 R09 回读最终结果。已取消的正式发布 Run 从 F10 经 R04 创建关联 Run，沿用原发布和前置结果，再完成后续人工决定及交付。已取消的工作流调试从 F10 创建关联 Run，复用原修订、会话与前置结果，新决定后回读最终输出。历史工作流缺少固定执行依据时，R04 显示原因并提供原记录入口。普通模型在发送前取消时，关联 Run 取得新决定后登记新调用。Agent 和 Agent V2 从 D03、F10 和 R04 查询原回执及继续执行，关联 Run 回读原两轮调用、工具观察或固定 Skill 及最终输出，原费用归属原 Run。确认尚未发送的轮次可登记新调用。普通模型独立中断检查与两类 Agent 的进程恢复组合均通过。F08 回读三类发布声明和当前草稿。SIMULATED 组合可从受控配置登记定时任务及签名入口。目录 Webhook 和插件平台事件按生效发布验签。企业微信普通消息与审批完成通知、飞书接收消息及 GitHub `push` 通过整套常驻部署接收和重投。关联 Run 保留各自的发布、来源事件和前置结果。GitHub 页面验证 R04 直达关联任务、重启后批准、读取最终结果及来源撤权。确定回执完成原建单、未知写入登记原等待已通过对应检查。L04 受控导出通过下载、原任务恢复、范围隔离及来源撤权检查。R01 技术目录和 R09 原步骤结果通过原记录回读、范围隔离、独立授权及撤权检查 | 生产服务配置及投递、其余供应方通知事件、其余 CP03 写入渠道、R06 原 Span 关联及剩余运行页面 |
| S008-FR07 | CP01 额度拒绝、同模型获准调用、已绑定模型紧急停用及原费用回读通过，后端回归 63 项通过 | M03 正常页面至 Worker 与人工复核，配置生效与全部关联页面 |
| S008-C06 | Agent 从原 Step 组装文本、工具范围、原人工决定和获准的前置结果。Run 文本原件、Skill 配套文本、Webhook 及定时事件从固定记录取得。Webhook 续接消费原事件和步骤结果，撤权后拒绝读取。定时任务通过受限网关读取计划时点、窗口及输入 | Memory 读取，音频和图像等媒体处理，业务应用和角色图调度，其余工具、父子预算、C08 Linux 隔离设施 |
| S008-FR15 | 项目 PDF 媒体与页数检查通过，原页和页内行号、来源字段保护及核查回读通过，后端 6 项和 K03 3 项 | 获准 MinerU 制品、复杂资料的隔离解析、坐标和 FR08 消费 |
| S008-FR14 | L01 及同风格账号表单在 SIMULATED 环境验证桌面和移动视口、错误密码、有效账号和岗位选择。后端回归 40 项，范围扩大拒绝 5 个场景，T14 两个独立会话的登录及审批回读通过 | 生产 SSO、角色、撤权、导出、恢复和 25 页全部验收 |
| S008-FR09 | 建单出站前同事务登记动作意图和原审批。`getAction` 回读建单原动作、已确认回执及未知时的原核查任务，按当前授权和组织隔离。后端相关回归 65 项通过 | 通用动作准备和执行，持续 Worker、其他工具消费方、SDK 连接器及其他来源查询 |
| S008-FR31 | 岗位资产登记、发布内容回读和停用后的历史版本共 10 项通过 | 正式岗位任务消费指定修订，成果交付和人员接收 |
| S008-FR30 | 事项完成条件、岗位接收及交接 54 项通过 | 五类工作模式及通知、接收、超时和撤权的正常页面与服务联调 |
| S008-FR26 | 提报、流转、证据、路线、退出及权限拒绝 7 项通过 | 就绪、价值、退出的下游接收，补齐全部关联页面验收 |

原始回执位于 `.research_work/verification/batch-10-20261121-*`。命令、时点及适用断言见[开发记录索引](../docs/development/index.md)所指的各工单主记录。

2026-11-21，FR29 可用同一规则编号建立新修订并分别回读两次发布回执。已核验共用发布键并发重提、改写发布依据、过期版本拒绝及历史修订隔离。FR28 提供稳定来源编号，FR29 可创建和修改带来源和工具修订的结构化动作草稿，并拒绝越域来源或失效修订。通用动作发布仍需原审批、前置规则及实际参数和源结果验证，再由 FR09 消费。当前证据见 [FR29 开发记录](../docs/development/S008-FR29.md)。

FR31 已提供绑定当前规则修订及样本资产的发布验证配置。规则变更及样本停用后不再返回旧配置作为当前输入。2026-11-22，FR29 独立验证任务已受理并由获准服务身份领取。工具绑定检查、缺少原审批的失败回执、终态及同一 Step 的实际输出可从原请求回读。任务到期取消原 Job，原回执保留到期原因，可用新请求登记新 Run。FR29 与 FR31 后端针对性检查 9 项通过。原样本、原审批、前置条件及发布消费继续验收。见 [FR31 开发记录](../docs/development/S008-FR31.md)及 [FR29 开发记录](../docs/development/S008-FR29.md)。

2026-11-22，FR14 的 L01 和其后的 SIMULATED 账号密码页使用 Senly v10 登录卡片样式，沿用既有认证入口及 OIDC 回跳。同源浏览器通过错误密码提示、正确账号登录、岗位选择、工作台、任务和知识列表回读、退出及原会话拒绝。1440×1000 和 420×720 的 DOM 与计算样式检查通过，视觉比较和生产 SSO 保持 `NOT_RUN`。证据见 [FR14 开发记录](../docs/development/S008-FR14.md)。

同日，C05 与 FR12 在正式 Web 产物通过 R02 至 R03 的批准和拒绝、双击去重、原决定回读与原 Run 返回。FR12 在决定事务复验授权，入口之后撤权时保持原等待与 Run。运行页面、API 和恢复检查 47 项通过。正常发布应用创建、进入等待、Worker 恢复与最终结果回读仍需使用同一正式 Run 完成，输入与责任见 [FR12 开发记录](../docs/development/S008-FR12.md)。

同日，`POST /runs` 与初始 Job 在同一授权及持久事务提交。当前接口用例覆盖原 Run 的 Agent 提问、人工答复、原步骤续租及下游读取，联合 FR12 与同源浏览器复验 113 项通过。正式网页发布入口、自动完成下游步骤和最终业务结果的组合接收继续由 FR11、C06、FR12 与 C05 核验。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，C06 人工确认 Worker 通过独立服务身份和原员工委托读取发布配置。正式接口创建的 Run 在批准后由原 Step 的新租约提交原决定成果，并回读 `Succeeded`、原结果正文和唯一完成 Job。撤权、拒绝、取消及终态重提通过，接口复验 15 项、运行与同源浏览器联合回归 118 项通过。FR11 网页发布入口、C06 常驻调度及 C05 同一 Run 的浏览器成果回读继续联调。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，FR11 正式提审固定应用修订、配置摘要和依赖，目录详情与状态筛选回读原待审记录，新草稿可独立提交。FR13 可从原资产入口登记评估集、评估器与反馈规则的项目版本，跨项目替换及撤销项目授权后回读均被拒绝。后端、Schema 与同源 D01 联合复验 92 项通过。FR13 接收固定样本、真实执行与评估回执，FR11 接收独立签核、环境发布与网页应用入口。[FR11 开发记录](../docs/development/S008-FR11.md)与[FR13 开发记录](../docs/development/S008-FR13.md)

同日，FR13 评估集发布固定原样本集合与输入来源，新集合草稿保留原发布的完整样本。来源许可撤销后拒绝读取已发布正文，历史状态继续可回读。真实数据库、资产、CP01 与 Schema 联合复验 92 项通过。评估执行、逐项结果与原回执继续接入 FR11 独立签核。[FR13 开发记录](../docs/development/S008-FR13.md)

同日，FR11 提审保存稳定的候选编号，FR13 正式评估接口在同一事务登记原 Run、初始 Job、依赖快照及完整分母。并发重提回读原编号，新草稿保留原快照，撤销来源许可后拒绝读取。后端回归 107 项通过，当前 Web 的目录与评估受理复验 2 项通过。FR13 继续接入评估执行与结果，FR11 继续接入独立签核与发布。[FR13 开发记录](../docs/development/S008-FR13.md)

同日，FR13 的独立服务通过委托领取原 Schema 回归 Job，按发布规则运行全部三条样本，持久保存原报告和逐项观察。正式结果接口按当前权限提供结论、完整分母及固定版本的样本分页。后端与历史游标签名密钥联合复验 92 项通过。[FR13 开发记录](../docs/development/S008-FR13.md)

同日，FR13 接通 SIMULATED 评估常驻调度。独立服务从当前委托查找原 Job，撤销委托后保留待执行记录，两个领取者竞争时只提交一份结果。服务进程重启后恢复原身份。FR13 与 C06 继续接收实际应用任务评估，FR11 继续接收独立签核和环境发布。[FR13 开发记录](../docs/development/S008-FR13.md)

同日，FR13 的候选工作流输出评估从正常入口运行固定样本，保存三个关联原评估的子 Run。报告区分运行失败和实际输出不符，并复验原分母、候选修订及输出摘要。受限 PostgreSQL 联合复验 90 项通过。模型、人工步骤和原件输入继续接入评估执行，FR11 继续接收独立签核、环境发布及网页应用入口。[FR13 开发记录](../docs/development/S008-FR13.md)

2026-11-23，FR11 实现独立员工对原候选签核。正式接口保存原评估及结果回执，详情、目录和历史修订读取同一决定。定向验证覆盖独立验收三条样本通过、同键并发、原提交人拒绝、待执行评估、旧候选及来源撤权。后端联合复验 91 项通过。当前优先流程所需输入为同一已签核候选的有效环境发布清单及指针，由 FR11 提供，随后由 C05 和 FR12 从 A01/A02 发起原 Run。D04 界面继续验收。[FR11 开发记录](../docs/development/S008-FR11.md)

同日，FR38 通过空库升级及实际进程恢复验证，人工等待通知消费与工作台送达保留原事件、原通知和原 Job。恢复后从原确认核查送达，无新增发送尝试。FR12 接收通知作为原等待入口，网页发起到同一 Run 的完整流程继续验收。[FR38 开发记录](../docs/development/S008-FR38.md)

同日，FR12 正式接口复验同一 Run 的等待、决定、原步骤恢复和最终结果回读，批准、拒绝、取消和撤权共 4 项通过。下一条端到端断言为从 A01/A02 使用 FR11 的有效发布指针发起正式 Run，随后由 C05 与 FR12 核验同一编号的完整网页交互。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，FR11 从原签核候选发布工作流清单，目录和应用详情回读生效环境指针。新草稿保留原指针，发布时重新核对评估与来源。联合复验 91 项及空库进程恢复通过。下一条优先断言由 FR11、C06 与 FR12 验证发布版本的运行准入和原 Job 调度，带人工步骤的候选仍需取得实际评估证据。C05 在 A01/A02 消费生效指针后接续验收同一正式 Run。[FR11 开发记录](../docs/development/S008-FR11.md)

同日，FR12 从生效发布指针发起确定性工作流，按同一 Run 完成原 Job 并从正式结果接口回读原输出。并发重提、后续草稿及权限拒绝通过，定向联调和运行 API 共 16 项通过。下一条优先断言由 FR11、FR13 和 C06 接入带人工步骤的候选评估及常驻执行，FR12 和 C05 继续接收 A01/A02 发起、等待、决定和原结果回读。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，FR13 已从正式评估入口运行带人工确认节点的候选。责任人在原等待提交批准或退回，作业继续使用原样本 Run 及固定分母并保存报告。评估复验 4 项通过，覆盖来源停用、权限拒绝和重复决定。下一条优先断言是对全部样本通过的同一人工候选完成独立签核，发布后由常驻执行服务处理原 Run，C05 从 A01/A02 核验等待、决定和结果回读。[FR13 开发记录](../docs/development/S008-FR13.md)

同日，FR11 与 FR12 验证带人工节点的独立评估、签核、环境发布、原 Run 等待、人工决定及后台恢复。18 项运行接口与评估回归通过，覆盖并发领取、撤权、退回及读取原输出。当前优先验收 A01/A02 显示生效发布，从 W02 使用发布版本的输入 Schema 发起同一正式 Run，进入 R03 提交决定并回读该 Run 的最终结果。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，FR11 验证后续草稿存在时发布目录与详情仍按生效指针返回原修订及输入 Schema 引用。目录、发布运行和接口检查共 63 项通过。A01/A02 和 W02 从当前生效版本读取接口接续。[FR11 开发记录](../docs/development/S008-FR11.md)

同日，Chrome 从 A01 搜索、打开 A02 并进入 W02，使用原发布输入 Schema 提交后回读同一 Run 的受理回执。目录分页和发布联调 2 项通过，Chrome 核对桌面和移动视口的适用布局。下一条断言由 FR12 与 C04 验证当前授权的员工直接读取 W02 创建的新 Run，从 R03 提交决定，再回读原 Run 的最终输出。FR11 保留接入详情、费用及采用数据的原验收范围。[FR11 开发记录](../docs/development/S008-FR11.md)

同日，FR12、C04 和 C05 从 A01/A02 经 W02、R02 和 R03 验证同一发布 Run 的发起、等待、批准、后台恢复及结果回读。刷新继续显示原结果引用，验证同岗未分配员工的操作拒绝与结果权限撤销。发布、浏览器及运行接口共 17 项通过，独立空库的组合进程恢复检查通过。当前优先断言为同一发布任务在等待与决定后经历进程中断，从原 Job、Wait 和 Run 恢复并回读最终结果。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，正式网页提交的同一发布任务通过后台执行进程两次中断的恢复验证。保留原 Run、Wait、Step、Job 及决定，重新领取后只生成一份结果。Chrome 和确定性发布回归共 2 项通过。FR11 与 FR12 当前接续 F08 的发布触发器，核验原事件、固定发布版本、同一 Run 及结果回读。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，F08 通过当前应用和项目授权读取生效清单中的定时、Webhook 和插件配置。保存下一版草稿后，Chrome 验证可分别查看原发布配置和编辑当前草稿，刷新仍回读原插件事件，缺少项目授权的请求被拒绝。FR11 与 FR12 接续定时触发的服务身份、输入模板与预算登记，核验原计划事件、同一正式 Run 及结果回读。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，具备可信服务配置的目录定时调度从生效清单核验计划和预算，并复验服务委托。SIMULATED 验证原计划事件仅创建一个 Run，后台按原发布工作流生成结果，原委托员工可从当前会话回读，来源撤权及同岗员工越权读取被拒绝。当前继续验证服务配置重启后的接收及 Webhook 和插件入口按发布清单执行。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，受限运行角色从数据库恢复已登记的定时发布。两个新进程使用原计划和下次执行时点，终态只保留一份原事件与 Run。已停用服务主体的恢复记录为授权拒绝，跨组织读取绑定配置被拒绝。当前继续核验目录 Webhook 和插件事件从生效版本创建同一正式 Run。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，目录 Webhook 从正式入口验证原清单的路径与凭证引用，接受有效签名，并从原事件读取业务字段。并发重提保留同一事件及 Run，后续草稿不改变生效配置，停用后的新事件被拒绝。下一条验收是插件来源按生效发布验证事件及原 Run。定时与 Webhook 的服务配置仍需接收正式环境资料。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，企业微信、飞书及 GitHub 的签名平台事件通过目录发布验证，按各自事件生成同一 Run 的结果。名称不符、错误凭证、普通 Webhook 正文以及已停用订阅未创建新的 Run。接续核验正式服务配置的登记与读取，以及供应方回调的接入。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，SIMULATED 启动配置接入 F08 定时和签名入口，按环境和组织读取原私密目录。配置复读后定时计划仍使用原持久登记，Webhook 及插件事件回读原回执。下一条验收覆盖供应方原始回调及其已登记来源身份，生产服务配置继续待接收。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，GitHub `push` 原始投递使用独立签名凭证及登记仓库进入原发布工作流。验证签名正文的提交日期映射、同正文跨接收服务重读原 Run，以及错误签名、错误仓库和事件名称拒绝。供应方的其余原始事件、企业微信、飞书及生产配置继续验收。[FR12 开发记录](../docs/development/S008-FR12.md)

同日，飞书 `im.message.receive_v1` 的加密地址校验、原始事件验签、应用和租户核对、原事件重投及工作流结果回读在 SIMULATED 通过。新密文和新请求头仍对应同一个 Run，已停用订阅拒绝新事件。独立空库部署的联合回归共 14 项通过。接续验收企业微信原始回调、其他供应方事件及生产投递。[FR12 开发记录](../docs/development/S008-FR12.md#f08-飞书原始接收消息事件)

同日，企业微信自建应用在 SIMULATED 通过回调地址校验、六类普通消息验签与解密、企业和应用复验、原 Run 重投回读及停用后拒绝新消息。独立空库的联合回归 14 项通过，正式组合的原会话和 Run 进程恢复检查通过。接续验收供应方其余通知事件、原始回调的组合进程恢复及生产投递。[FR12 开发记录](../docs/development/S008-FR12.md#f08-企业微信自建应用消息)

同日，企业微信、飞书和 GitHub 的八个原始回调 Run 在 SIMULATED 分别经独立 HTTP 进程接收、新接收进程重投和工作进程执行。原事件、Run 与待执行 Job 在接收进程终止后保持一致，最终从应用接口回读发布结果。独立 PostgreSQL 联合回归 14 项通过。整套部署进程接收、供应方其余通知事件与生产投递继续验收。[FR12 开发记录](../docs/development/S008-FR12.md#f08-供应方原始回调的进程恢复)

同日，常驻 SIMULATED 部署加载完整 LLD Schema。企业微信、飞书和 GitHub 各有一个新事件经正式 HTTP 入口接收，常驻工作进程完成三个原 Run。整套部署重启后重投，事件、Run、Job 和应用结果保持一致。联合回归通过 14 项，运行服务与目录草稿入口补充回归通过八项。接续验收供应方其余通知事件和生产投递。[FR12 开发记录](../docs/development/S008-FR12.md#f08-常驻部署接收与重投)

同日，GitHub 仓库登记 `ping` 在生效 `push` 地址验签并核对仓库及 Webhook 编号，维持原运行记录。全新模拟部署先通过登记校验，再处理原始 `push`，重启后复验登记及原 Run 回执。联合回归五项通过。[FR12 开发记录](../docs/development/S008-FR12.md#f08-github-webhook-登记校验)

同日，F08 企业微信 `审批完成` 从生效发布读取登记模板。最终通过与最终驳回分别触发原工作流，应用接口回读两份结果。整套服务重启后重新加密重投，仍关联原事件、Run、Job 与结果。审批中、撤销和备注仅回执，来源不符和同审批编号的正文冲突均被拒绝。独立 PostgreSQL 联合回归五项通过。FR12 接续从 F10 读取同一项目的正式 Run 并验证人工决定、结果回读及终态关联继续执行。其余供应方通知事件和生产投递保留原验收范围。[FR12 开发记录](../docs/development/S008-FR12.md#f08-企业微信审批完成通知)

同日，F09 进入 F10 后可处理该应用正式 Run 的原人工等待。R03 保存批准后返回原项目、应用与 Run，刷新继续回读原决定。后台进程两次中断后沿用原 Job，Chrome 经 F10、R09 和 R02 回读原结果。发布及进程恢复联合检查通过，验证未分配员工和结果撤权。[FR12 开发记录](../docs/development/S008-FR12.md#f09-到-f10-的流程运行记录)

同日，已取消的正式发布 Run 从 F10 经 R04 创建关联 Run。新 Run 复用原发布、输入和前置结果，Chrome 回读新人工决定和最终输出，原 Run 保持取消状态。接口回归 12 项、浏览器与进程联合检查 1 项通过，覆盖同键重提及结果权限撤销。[FR12 开发记录](../docs/development/S008-FR12.md#f09-到-f10-的流程运行记录)

同日，已取消的工作流调试从 F10 经 R04 创建并打开关联 Run。新 Run 沿用原会话和修订，Chrome 刷新后读到新等待及原前置结果。接口批准新等待后回读最终输出，原终态与版本保持一致。输入 Schema 撤权和持锁回读检查通过。独立接口回归 12 项，发布、调试与 Chrome 联合检查 1 项通过。[FR12 开发记录](../docs/development/S008-FR12.md#f09-到-f10-的流程运行记录)

同日，普通模型的终态调试从正式接口继续执行。发送前取消时，关联 Run 取得新人工决定后登记唯一新调用。发送未知时拒绝关联，原回执确认后复用原响应和调用编号，原 Run 保留费用。独立 SIMULATED 模型专项 1 项、发布与运行接口回归 12 项通过。[FR12 开发记录](../docs/development/S008-FR12.md#f09-到-f10-的流程运行记录)

同日，Agent 与 Agent V2 从正式接口续接。已确认的原轮次回读同一调用，未发送的轮次在关联 Run 登记新调用。Agent 回读原工具观察，Agent V2 回读固定 Skill 修订和最终输出。第一轮已有确认回执时可完成一次尚未登记的只读工具观察。撤销工具权限后停止后续模型发送。三项模型专项、发布与运行接口回归 12 项通过。[FR12 开发记录](../docs/development/S008-FR12.md#agent-多轮调试关联执行)

同日，SIMULATED 常驻部署的五条供应方回调从正式接口创建关联 Run。重启并重投后，五个新 Run 各收到新人工决定并保存最终结果，原事件、前置结果引用和已取消 Run 保持一致。任务列表使用当前会话范围，来源撤权时拒绝创建续接及回读结果。联合回归五项、原会话和 Run 的进程恢复一项通过。[FR12 开发记录](../docs/development/S008-FR12.md#f08-常驻部署接收与重投)

同日，历史工作流缺少固定执行依据时，R04 显示明确原因并保留原记录入口。Chrome 在两个视口验证同一终态和步骤引用、单一标题与栏目导航及正常关联任务路径。运行接口及 OpenAPI 共 14 项，Chrome 联合检查 1 项，页面回归 2 项通过。[FR12 开发记录](../docs/development/S008-FR12.md#历史调试续接准入)

同日，Chrome 从 D03 与 F10 验证 Agent 和 Agent V2 的关联执行。第二轮待核对时，R04 提示返回原调试查询回执。查单确认后继续，刷新回读两轮原调用、固定修订、原工具观察或 Skill 及最终结果。原 Run 保留状态、版本和费用。三项模型专项含两项浏览器检查通过，OpenAPI 两项通过。[FR12 开发记录](../docs/development/S008-FR12.md#agent-多轮调试关联执行)

同日，Chrome 从 R01 经 R02 打开已取消的 GitHub 回调任务。常驻部署重启并重投原事件后，R04 回读同一回执并直接打开关联任务，从 R03 批准新等待，再回到 R02 读取最终结果及引用。撤销来源授权后，R04 和 R02 均拒绝读取。企业微信、飞书及 GitHub 五个关联任务通过接口和持久记录核验，联合检查五项通过。[FR12 开发记录](../docs/development/S008-FR12.md#f08-常驻部署接收与重投)

同日，普通模型独立验证发送前、发送中、回执已确认和撤销原会话四种中断。按原 Run 编号回读终态，确认发送未知不重发、已确认时复用原回执、撤销会话后无第二次领取且无供应商请求。普通模型独立检查和普通模型、Agent、Agent V2 组合各一项通过。组合验证原轮次、到期后原回执和人工决定后的执行。[FR12 开发记录](../docs/development/S008-FR12.md#普通模型进程恢复)

同日，L04 导出迁移完成通知快照、原会话和原 Run、Step、Job 的持久关联。已有和新建运行角色各通过两项独立 PostgreSQL 检查，通知 Schema 专项十五项通过。下一条断言通过正式接口登记原请求并由 Worker 生成结果。[FR12 开发记录](../docs/development/S008-FR12.md)

2026-11-24，L04 的正式导出接口及 Worker 在 SIMULATED 组合通过创建、生成、重复请求、进程恢复后原结果回读及撤权拒绝。通知与 OpenAPI 专项十八项通过。浏览器下载当前页 CSV 并在刷新后查询同一原请求。范围变化后拒绝旧内容。来源撤权时显示拒绝提示并清除原列表，重新读取后排除该来源。[FR12 开发记录](../docs/development/S008-FR12.md#bdd-fr12-l04-notification-export)

同日，开发工作台从 R01 按项目、来源、执行状态及搜索条件查询，通过 R09 回读同一调试 Run 和草稿版本。移动视口刷新后返回原筛选。线上记录独立读取，项目没有对应记录时显示空状态，来源不符及原应用调试权限撤销时拒绝查看原详情。范围变化后旧游标返回 403。D11 经 R09 读取原输入和产物并返回原条目，跨 Run 引用被拒绝。R09 通过固定 Step 和结果引用读取原始节点输入及输出，撤销独立结果授权后保留获准的运行快照。正式浏览器组合一项及 PostgreSQL 接口与 OpenAPI 十一项通过。继续核验 FR13 的 Span 详情关联。[FR12 开发记录](../docs/development/S008-FR12.md#r01-技术运行目录)

同日，Chrome 从 R05 和 R09 打开 R06，回读同一 CP01 调用的原 Span、Trace、Step、调用编号及执行尝试。移动视口刷新与返回保留原记录，关联 Run 读取原 Span 返回 404。R07 按原步骤和 Span 读取获准审计，无独立权限时返回 403。接口与 Schema 十二项及 Agent 和 D11 浏览器组合各一项通过。非模型步骤的 Span 采集、父子关系和关联告警继续验收。运行 Schema 生成差异由 C02 继续核对。[FR13 开发记录](../docs/development/S008-FR13.md#r06-原-span-与步骤记录)

同日，C02 完成运行、个人、共享、资产及评估模块的 Python 与 TypeScript 生成复验。运行、接口和 Schema 67 项通过，R06 原 Span、R03 批准与拒绝及登录浏览器组合通过。评估、资产及应用目录和数据资源登记 111 项检查通过。[C02 开发记录](../docs/development/S008-C02.md#运行接口的生成一致性)

同日，C02 在正式接口读取应用 Schema 资产，按登记定义校验工作流与应用包的原始请求和返回结果。SIMULATED PostgreSQL 的 5 项联合检查通过，覆盖工作流保存、LogicFlow 预览、替换、复制、Agent 原等待恢复、固定评估样本、Skill 修订及业务规则校验结果。Chrome 从 F09 保存后由 D03 执行原修订，F11 导出、预览和替换通过。应用目录接入生成的 Python DTO，完整 Python 生成 19 项、应用目录 TypeScript 生成及 4 项 PostgreSQL 回归通过。[C02 开发记录](../docs/development/S008-C02.md#运行接口的生成一致性)

2026-11-22，FR07 的 CP01 在预占前核对容量计算正文与实际供应商输入一致，同一份输入用于请求摘要、计量相关核查及发送。正文不一致时未发送供应商请求。受限 PostgreSQL 和 SIMULATED 供应商的 FR07 后端回归 63 项通过。C06 的子图、持久 Step 消费及 Linux 隔离仍待接收。证据见 [FR07 开发记录](../docs/development/S008-FR07.md) 与 [C06 开发记录](../docs/development/S008-C06.md)。

2026-11-22，M03 人工复核接入同源应用。独立员工可提交并重读原意见，验证发起人和未授权员工被拒绝。同键重提返回原记录，审计关联原 Run，复核事件保留原编号。M03 刷新读取原选中验证。FR07 后端及复核协议共 67 项、M03/M05 前端 4 项及同源浏览器冒烟通过。完整模型验证调度和 Agent 执行继续联调。证据见 [FR07 开发记录](../docs/development/S008-FR07.md)。

2026-11-22，C08 的 SIMULATED 组合按消费服务恢复原签名密钥，八项历史格式补齐访问授权服务密钥。进程恢复后，原 Run 游标在当前授权范围内继续可用。`0108_model_review_privileges` 的受限数据库组合检查共 11 项通过，另通过独立测试账户重新登录并读取原员工身份。生产接入保持 `NOT_RUN`。证据见 [C08 开发记录](../docs/development/S008-C08.md)。

2026-11-22，FR07 的 CP01 在发送前复验 M12 授权的模型修订及预算范围。SIMULATED HTTP 和同源浏览器分别通过 M03 已发布配置选择、持久 Job 执行、原结果回读及 U04 原调用详情。`0109_verification_worker_roles` 的旧角色升级检查通过。发送前后取消、发送后无回执及实际进程中断恢复均已验证。原供应方查单验证了同一调用补录 `0.01000000` CNY、预占结算、重复查询去重、越权及旧版本拒绝。其余关联页面与 FR07 验收继续执行。证据见 [FR07 开发记录](../docs/development/S008-FR07.md)。

2026-11-21，在途工单 S008-FR28 验证部分失败、质量隔离、Schema 阻断、失败和运行中保留原核验检查点。定向重放回读原批次及证据，来源行数保持原值。受限 PostgreSQL 17 项通过，涵盖并发登记回读、来源验证、数据候选记录和恢复记录的幂等。API/CDC 续读、源删除传播、质量限制及正式页面继续验收。[FR28 开发记录](../docs/development/S008-FR28.md)

2026-11-21，在途工单 S008-FR33 验证采用队列的登记、汇总和明细遵守固定观察窗口。受限 PostgreSQL 11 项通过。FR32 的正式验收资料、业务结果与完整费用来源、财务确认及关联页面继续验收。[FR33 开发记录](../docs/development/S008-FR33.md)

2026-11-20 按第3.2节接收10张工单。执行者维护对应主记录，原始检查位于 `.research_work/verification/batch-10-20261120/`。各工单保持第2节的完整验收条件。

| 顺序及工单 | 本批取得的证据 | 继续条件 |
|---|---|---|
| 1．S008-C05 | Chrome 共用检查 7 项、与 FR12 的同源运行回归 9 项通过；共用渲染 45 项通过；当前全量 Web 339 项通过 | 继续逐页核对共用组件与实际业务入口，接收剩余原型和组合验收 |
| 2．S008-FR12 | 后端运行回归 95 项通过；F08 回读启停记录并按当前授权限制来源 Run；L17 读取同一 Run 的 FR05 原单据、FR06 履约，原回执与签名游标可刷新回读 | 接入 CP03 原业务等待生产路径、已发布 Cron/Webhook/插件配置的实际触发及剩余运行协同页面 |
| 3．S008-FR07 | 后端 63 项通过，包含受控验证结果启用指定修订及 CP01 启用后调用；M01/M03 前端专项通过 | 从 M03 正常入口联调已发布的 Profile/Input、原验证任务调度、人工核对和其余验收 |
| 4．S008-C06 | 已迁移数据库受限 ContextGrant 的授权和撤销4项通过 | 依赖 FR07 的正式出口，继续完整 Agent 治理及隔离交付 |
| 5．S008-FR15 | 原件类型及页数核查、Markdown 正文字段与原行位置，导入回归5项通过 | 补齐复杂 PDF 证据、MinerU 许可与制品、定位及下游接收 |
| 6．S008-FR14 | 身份、目录、会话范围和管理生命周期 40 项通过，L02 范围选择与切换的独立复验通过 | 继续原 25 页验收，生产连接按环境条件登记 |
| 7．S008-FR09 | 工具注册、持久资源编号、原键及版本 4 项通过；授权存储拒绝未登记的权限资产引用 | 使用已发布权限资产及职责资产复验原审批成功、CP03 执行和原结果核查 |
| 8．S008-FR31 | 资产修订及成果 10 项通过，模型来源、修订依赖和共享锁 12 项通过，预算消费独立复验通过 | 继续从正常 M03 入口使用已发布的指定资产版本及岗位独立接收 |
| 9．S008-FR30 | 事项、本人接收、关闭条件及交接54项通过 | 继续五类工作模式页面、通知及独立业务终态联调 |
| 10．S008-FR26 | 受限 PostgreSQL 提报、证据、范围拒绝、就绪和退出7项通过 | 按 FR11、FR27、FR30、FR33 原决定和接收结果复验 |

2026-11-20，S008-FR12 的 L17 原请求核查批次在 ENV01 SIMULATED 环境通过10/10项用户操作验收。可从原任务定位请求、查询并回读来源证据、按确认结果继续步骤或登记迟到回执。过时版本、无效来源及撤权的拒绝路径通过。当前代码、回执、原型检查及待接收项见 [FR12 开发记录](../docs/development/S008-FR12.md)。

2026-11-20，受限角色通过原审批创建 FR05 单据并登记 FR06 履约，L17 可打开同一请求的 I08 和同一单据的 I11。撤销单据读取权限后，L17 保留原等待核查。FR05 与 FR06 的13项后端回归、三项同源浏览器检查及已有角色数据库升级通过。当前证据见 [FR05 开发记录](../docs/development/S008-FR05.md)、[FR06 开发记录](../docs/development/S008-FR06.md)和 [FR12 开发记录](../docs/development/S008-FR12.md)。

2026-11-20，FR05 按原业务键查询后保存原单据与来源回执，I08 和 I09 通过正常浏览器入口查询并刷新回读，L17 打开同一单据与履约。FR05、FR06 后端 14 项和 C05 全量 Web 339 项通过。当前全量回归见 `.research_work/verification/fr12-cp03-current-20261120/web.log`，CP03 执行生成原等待及核查权威继续验收。[FR05 开发记录](../docs/development/S008-FR05.md)

2026-11-20，FR05 在出站前登记唯一提交命令，同键并发回读原请求并保持原单据和回执，I07 和 I08 可从提交中状态进入原请求查询。FR05、FR06 后端 15 项及当前浏览器专项通过。FR12 同一事务保存动作结果与等待，运行恢复和关联继续回归 42 项通过。正式工具执行自动登记及原来源核查继续接收。[FR05 开发记录](../docs/development/S008-FR05.md) · [FR12 开发记录](../docs/development/S008-FR12.md)

2026-11-20，L17 通过正常浏览器入口按原业务键确认 FR05 来源回执及原 Run，撤销业务查询权限返回 403 且没有新出站查询。恢复权限后回读同一份单据和结果，SIMULATED 发布版本按持久回执证据及步骤状态完成原 Run。浏览器 3 项、运行回归 40 项及履约回归 15 项通过。CP03 执行自动登记等待继续验收。[FR12 开发记录](../docs/development/S008-FR12.md)

2026-11-20，FR05 回执对应的运行结果及等待决定在同一事务保存。L17 查询在途撤权后原等待保持 Unknown，恢复权限后完成原 Run，仍只有一次业务写入。运行回归 43 项通过，验证在途 Run 版本变化时拒绝提交且原结果未保存。当前证据及待验收操作见 [FR12 开发记录](../docs/development/S008-FR12.md)。

2026-11-20，FR05 在出站前登记原查询键。并发重提同键只回读业务请求，改变核查依据返回 409。来源确认后，原提交键及旧查询键回读同一单据和证据。FR05、FR06 后端 15 项通过。FR09 的正式动作准备、执行租约和持久核查 Job 按原设计接续，供 FR12 在结果未知时登记原等待。[FR05 开发记录](../docs/development/S008-FR05.md)

2026-11-20，FR09 组合服务接入授权列表、详情、创建、申请与审批。正常 HTTP 入口使用已发布政策和已核验服务消费方，完成申请、独立审批及原决定回读。重提原命令回读当前版本。浏览器验证正常范围读取及拒绝条件，后端回归 6 项通过。授权核查、启用和实际工具消费继续验收。[FR09 开发记录](../docs/development/S008-FR09.md)

2026-11-20，FR09 通过当前批准及已发布配置受理核查，同一事务登记待核查授权、原批准决定与 Run、Step 和 Job。同键重提只生成一组运行关系。[FR09 开发记录](../docs/development/S008-FR09.md)

2026-11-20，FR09 使用独立服务身份领取原核查任务，提交与原 Run、Step 关联的唯一核查回执和审计。过期租约提交被拒绝，重新领取后正常完成。后端 6 项及浏览器 2 项通过。[FR09 开发记录](../docs/development/S008-FR09.md)

2026-11-20，FR09 启用接口核验当前批准、独立核查结果及资源配置，保存开关、待处理消费方回执与审计。消费方应用前保持未生效。同键重提回读原授权。[FR09 开发记录](../docs/development/S008-FR09.md)

2026-11-20，FR09 停用与撤销接口保存独立变更原因、版本、原审计和待处理消费方回执。消费方失效后仍可由当前获准管理者处理。撤销待核查授权时，Worker 按原运行和租约结束核查。消费方实际应用及工具调用继续验收。[FR09 开发记录](../docs/development/S008-FR09.md)

2026-11-20，FR09 已登记服务应用启用、停用和撤销回执，从正常经营指标工具入口取得带版本的模拟源结果。停用和撤销后拒绝同一消费方的调用，迟到通知不能恢复旧授权。T14 管理操作、其他工具及消费方继续验收。[FR09 开发记录](../docs/development/S008-FR09.md)

2026-11-20，S008-FR08 的 K15 与 K20 使用签名游标分页、显示命中条数并按原编号或标签查找提交。真实保存九份模拟上报后，浏览器从两页列表分别打开 K18 和 K21 的原正文。知识域与 Schema 共42项检查、同源浏览器流程及已有角色升级通过。FR15 解析结果的下游消费、剩余页面和引用验证继续按 AX-FR08 接收。[FR08 开发记录](../docs/development/S008-FR08.md)

2026-11-20，S008-FR19 的 O04 显示未答题目并保留已选答案，服务端在评分前拒绝不完整答卷和题库之外的选项。后端12项与共用表单 Web 回归38项通过，继续验收正常应用入口的岗位课程分配、原成绩回读及复训。[FR19 开发记录](../docs/development/S008-FR19.md)

2026-11-20，本地体验版保留原数据库和任务，使用固定 Web 构建及更新后的后端。原地址的浏览器冒烟覆盖登录、选择工作范围、原任务详情和 K15/K20 分页，全部通过。FR19 考核及进度的请求键在回读时核验原提交人，同键并发返回原答卷，不同请求保留独立编号，后端14项通过。完整工单验收继续按第2节和第5节执行。[C08 组合记录](../docs/development/S008-C08.md) · [FR19 开发记录](../docs/development/S008-FR19.md)

2026-11-20，独立 SIMULATED 组合环境从正常应用入口通过 FR19 岗位课程、进度回读、首次考核、复训及第二次考核，保留 50 分与 100 分两份答卷和原评分依据。后端16项及 O03—O05 Web 回归8项通过。课程持续发布、培训 Agent、批准原型逐页核验及 FR33 采用证据消费继续验收。[FR19 开发记录](../docs/development/S008-FR19.md)

2026-11-20，C05 的 Web 回归339项通过，当前通知入口及会话范围专项7项通过。SIMULATED 组合与真实浏览器验证旧范围连接关闭，重新选择范围后收到原等待通知，R02 刷新回读原任务，送达和阅读回执各一条。L04 受控导出与共用页面的其余接收条件继续核验。[C05 开发记录](../docs/development/S008-C05.md)

2026-11-20，FR12 的 D11 至 R09 通过原输入与产物回读、刷新、返回原产物及跨运行拒绝。当前读取事务复验权限，持久身份及运行接口回归 12 项通过。D11、R04、L17、R07 的浏览器联合回归 5 项通过。D11 代码与配置文件继续联调 FR11，原附件及导出继续联调 FR31。[FR12 运行记录](../docs/development/S008-FR12.md)

2026-11-20，S008-FR12 的 R04 关联继续执行批次完成10/10项用户操作验收。正式页面可创建关联任务、回读原提交、保留原终态并验证余项调度。待核查写入、过时版本和撤权分别通过拒绝检查。当前环境、证据与验收边界见 [FR12 开发记录](../docs/development/S008-FR12.md)。

2026-11-19，S008-FR12 和 S008-C05 在独立 SIMULATED 环境完成 R03 两项人工决定操作及 L07 八项运行操作。关联页面、原始命令及证据见 [FR12 开发记录](../docs/development/S008-FR12.md)。本批操作范围为10项，结果为10/10。第2节完整业务工单分母及 FR12 全部验收仍沿用，下一项从 R04 验证原终态创建关联新任务及原结果回读。

2026-11-19，当前项目目录复验 L04 的空结果、清除筛选、打开原 R02 及持久阅读回执。对应用户操作见 [C05 开发记录](../docs/development/S008-C05.md)和 [FR12 开发记录](../docs/development/S008-FR12.md)。当前目录仍需接收受控导出能力，并从原 R02 的人工任务入口继续验证决定、取消、恢复、撤权及终态。全部 AX-FR12 验收与页面范围沿用第3.2节。

| 操作与证据 | 已取得的结果（SIMULATED） | 恢复条件、第一项检查与接收人 |
|---|---|---|
| L04 导出、撤权、阅读与页面恢复 | `.research_work/notification-export-spa-current-green.log` 记录7次导出请求、7次下载、5行CSV及5次成功连接。原批次覆盖 SPA 恢复和来源授权。原型最终检查 `.research_work/c05-notification-prototype-final.log` 记录9行、无登记差异。交接登记七种宽度 | storage_current 核对文案、DOM、计算样式及适用断点；开发主窗口核对空结果、筛选及刷新消费。有数据的导出按原输入摘要与环境判定复用范围，发生变化时由主窗口执行 `tests/web/notification-export-real.check.mjs`。FR12与FR38各保留自身业务断言 |
| M03 发起、刷新与查询原调用 | `.research_work/m03-browser-provider-evidence.log` 记录 Completed 及原生用量，`.research_work/model-service-parent-green.log` 记录父任务专项通过。原查询使用原 call_id；当前仍缺回执完整事务、等待完成和人工复核 | models_current 验证原回执入库、原Wait完成、调用次数保持及授权撤销；C02由主窗口修正 CapabilityVerificationResult 的生成一致性。依据 `.research_work/model-review-typescript-current.log` 复验 TypeScript，在相同版本重验 OpenAPI；42项Schema与Python检查见 `.research_work/model-review-shared-current.log` |
| 模型人工复核与个人通知设置 | 开发目录0087迁移尚待验证，M03复核界面与服务未完成。W14详情与 PATCH 已有实现，新增行为尚未运行 | storage_current 接收复核结构，models_current 验证独立复核人、当前角色、决定及刷新结果；composition_current 从W14检查本人设置写入、版本冲突、暂停、恢复和撤权。分别在 AX-FR07 与 AX-FR38 下保留完整父功能 |
| 服务与来源授权 | C08与FR38记录的 `.research_work/settings-model-unknown-check1-result.log` 对应原批次的发送结果未知、原Job恢复、回执、设置及模型正常流程 | composition_current 在开发恢复后登记实际服务、数据库、数据版本和角色；由实际页面消费者复验受影响动作。原端口、访问期限或进程号不能直接作为当前可用证据 |


## 4. 共享工程工单

### S008-C01 工程与开发命令

acceptance_ids：AC-C01。上下文：HLD第3/4/7节、四份LLD当前技术、根目录AGENTS及C01开发记录；当前已有正式工程与HTML原型。允许修改项目根依赖文件、services/platform/、apps/web/、apps/desktop/、apps/browser-extension/、services/device-executor/、packages/、tests/和开发工具配置；保护既有原型和用户未提交文件。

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
5. 用户当前明确要求全部实际页面按照批准原型1:1还原，现有页面一并执行AGENTS.md的前端强制要求。共用外壳、导航、布局、字体、间距、组件样式、控件及交互逐项核对原型，逐页保存核验依据。C05继续实施原型还原及受影响页面接收，原工程与行为证据保留对应版本的适用范围。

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

### S008-C09 V1.8.0 治理升级共享底座

acceptance_ids：AC-C09。上下文：HLD-V1.2.0全文、LLD-DATA-V1.2.0第2—6节（DATA-09—12）、LLD-BACK-V1.2.0第2/4节、LLD-AGENT-V1.2.0第3节、LLD-FRONT-V1.2.0第2节、governance-upgrade-v1.8.0.schema.json、prd-prototype-map-v1.8.0.csv及TRB评审报告-V1.2.0-治理升级.md（TRB-U01—U07）。允许修改design/lld/governance-upgrade-v1.8.0.schema.json、design/lld/tool-catalog.json（11→14工具扩展）、services/platform/src/senly/contracts/、packages/contracts/、services/platform/migrations/versions/0145—0147、services/platform/deploy/（RLS与受限角色grants）、apps/web/src/app/路由与SSE事件适配，以及新建tests/integration/storage/和tests/engineering/共享检查。

1. Schema与工具目录：将governance-upgrade-v1.8.0.schema.json（59个`$defs`）注册至SchemaRegistry并生成Python Pydantic DTO与TypeScript类型；按TRB-U02扩展tool-catalog.json由11项至14项（`query_ontology_graph`、`traverse_ontology_links`采用`READ`，`stage_ontology_action`采用`PLATFORM_WRITE`），保留ToolRegistry中Plan零工具约束。
2. 数据库迁移与兼容视图：`0144_approval_application_title` 后依次使用 `0145_harness_governance`、`0146_ontology_strong_typing`、`0147_plugin_mcp_gateway`、`0148_ontology_governance_runtime` 与 `0149_governance_wiring`。按 TRB-U01，`ontology.v_legacy_0142_object_readonly` 读取 `ontology.object_definition`，将 `environment_id` 和 `organization_id` 显式转为 UUID，绑定 `legacy_object_id`、`wait_id`、`audit_event_id`、`mcp_service_id`，复用 `assets.revision` 和 `runtime.outbox`。全部新增表启用 `ENABLE/FORCE ROW LEVEL SECURITY` 并为运行角色授予所需权限。
3. 协议与正式路由：按 TRB-U04 新增 `/api/v1/harness/*`、`/api/v1/ontology/*`、`/api/v1/plugins/*`，保留 `/api/v1/objects`、`/rules`、`/tooling/*`、`/evaluations/*`。统一校验带双引号的整型 `If-Match` ETag（`^"[1-9][0-9]*"$`，缺失 428、冲突 409）。主应用注册 `J09—J13`、`N17—N20`、`T15—T19` 的 14 个 HashRouter 业务页面，使用 `StreamEvent(action.updated/audit.updated)` 刷新相关记录。N20 使用异步业务执行（TRB-U06）。
4. DoD：空 PostgreSQL 18、0144 和 0142 升至 0149 通过，287 张基线表与旧对象只读回读通过，受限角色核验通过，Python 与 TypeScript 生成类型及 14 个页面验证通过。正式一键启动后按可信会话读回三域配置及版本，运行 `tests/engineering` 检查基线。

## 5. 功能工单实施步骤

每张工单继承第1节全部字段及第2节显式依赖、修改范围、状态、估算和development_record。Data/Backend/Agent/Frontend/Integration按所属开发记录的具体产物及当前有效证据登记SATISFIED或PENDING，明确标注NOT_APPLICABLE的步骤保留依据；全部适用步骤满足后接收完整功能。原型参考路径登记来源，视觉比较保持NOT_RUN。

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

F11 当前覆盖 YAML 导出、导入预览、确认替换、创建独立副本、凭证映射、历史修订回读及四种模板的流程结构。LogicFlow 1.0 和 2.0 应用包可预览，具备当前版本绑定和运行条件的配置可导入草稿。F08 定时、Webhook 和插件触发器及 F12 的应用功能可保存至草稿修订，随当前和符合字段要求的旧版应用包迁移。F08 发布目录连接与插件实际触发、发布后对话服务消费 F12 配置、观测及其余应用设置随包迁移，以及旧版重试、默认输出、Agent 工具和多 Skill 的独立绑定仍待实施和验收。当前验证入口和范围见 [S008-FR11](../docs/development/S008-FR11.md)。

### S008-FR12 任务运行、人工处理与恢复

acceptance_ids：AX-FR12。Read：PRD第5.2/8.12节、DATA runtime、BACK生命周期与SSE、AGENT节点、FRONT RunStreamContainer。参考：design/assets/ui-v10/R01.png。

1. Data：在C03上实现Run/Step、Wait、检查点、关联继续执行及四类结果投影。
2. Backend：实现create/get/list/cancel/decideWait/snapshot/cursor/events，执行全部28条转换守卫及blocker优先顺序。
3. Agent：节点通过内部端口提交结果，不直接修改run.status；等待释放Worker，取消传递停止资格。
4. Frontend：覆盖任务、步骤、人工待办和全部运行协同页面；刷新、断连、410及对象切换使用同水位恢复。
5. Integration / DoD：真实任务暂停、确认、拒绝、到期、取消、恢复及迟到结果符合守卫；终态不重开，事件不重放业务动作，所有资源和正文保持正确Run身份。 同时核验持久触发器、Cron/Webhook启停历史、D11文件回读及全部28个关联页面。F03节点发布后进入原Run的组合检查由FR11与FR12共同接收，FR12独立运行检查使用C03已有任务与事件。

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

### S008-FR40 企业 Harness 管理与双闭环评估

acceptance_ids：AX-FR40。Read：PRD-V1.8.0第8.40节、WF21、BR31—BR34、E7—E8、AC11、NFR18、HLD-V1.2.0 ADR-011、DATA-09/12、BACK-10、AGENT-10—12、FRONT-11、TRB-U05及prd-prototype-map-v1.8.0.csv（`J09—J13`）与governance-upgrade-v11-spec.md。

1. Data：实现 `harness_profile`、`harness_profile_binding`、`hook_policy`、`hook_decision_record`、`sandbox_execution_record`、`trajectory_snapshot`、`online_eval_rule`、`online_eval_task` 与 `golden_sample_candidate`（隶属 `0145_harness_governance`）；保存不可变摘要、`max_turns`/`max_tool_calls`/`max_wall_time`/无进展阈值、`daily_token_budget` 与脱敏标记 `sanitized_confirmed`，在途历史Run锁定启动时修订（BR31）。
2. Backend：提供 `/api/v1/harness/profiles`、`/hooks`、`/sandboxes`、`/trajectories`、`/online-evals` 与 `/golden-candidates` 接口；实现支持局部 `Canary` 更新的 `HarnessProfilePatchInput`（`minProperties=2`，TRB-U05）与引号 `If-Match` 乐观锁（409保留本地编辑态）；离线回归门禁未通过禁止绑定发布，强制提交人不可自审（403）；在线评估仅通过 `runtime.outbox` 异步执行，超过rule每日Token硬上限自动暂停抽样，不改动原Run终态。
3. Agent：在 `ContextBuilder`、`AgentStepExecutor` 与 `Verification` 注入6个确定性声明式JSON-AST Hook挂载点（`InputAdmission`、`BeforeModelSend`、`PreToolUse`、`BeforeLocalInput`、`PostToolUse`、`BeforeAdoption`），强制校验“企业强制底线 → 组织/应用策略 → 插件建议模板”裁决链（企业强制Deny不可覆盖，TRB-U05允许 `approval`/`schema` 前缀）；绑定OSS07（`gVisor/runsc`）配额与销毁清理回执；支持固定历史工具观察的确定性回放对比（`REPLAY` 态物理关闭写工具，`external_write_count=0`）。
4. Frontend：依据Senly v10原型源码及 `governance-upgrade-v11-spec.md` 1:1构建 `J09—J13` 页面（`apps/web/src/features/harness/`）：`J09` 管理Profile草稿、不可变Published校验、灰度与一键回滚；`J10` 分6挂载点管理Hook策略与企业强制标识及拦截审计（绑定 `audit.updated`）；`J11` 展示OSS07镜像配额与回收台账；`J12` 步进查看轨迹时间线并触发回放Diff；`J13` 管理离线门禁、在线抽样规则与脱敏候选样本预览审批（按1440×1000及600/760/960/1100/1280px核验加载/空/409/403状态，visual_validation保持NOT_RUN）。
5. Integration / DoD：端到端验证AX-FR40（`BDD-FR40-A/B/C/D/UI01/UI02`）、E7—E8、BR31—BR34、AC11与NFR18（Hook P95与100%审计持久化）：在途旧Run零漂移与回滚生效、企业强制Deny不可绕过、离线回归阻断发布、低分轨迹经敏感正则+结构字段脱敏并由质量负责人批复生成新数据集草稿后，才可完成本工单验收。

2026-12-06 第3轮独立环境 `SIMULATED` 证据见 [S008-FR40 开发记录](../docs/development/S008-FR40.md)。已完成离线评估+独立审核+发布绑定、`ENTERPRISE_MANDATORY` `PreToolUse` Hook（`mandatory-deny-shadow-export`）、原 Run 消费固定修订与回滚核验，以及 V10-01..05 轨迹和异步评估回读。生产 `ENV01`/`ENV03`/`ENV06`/`ENV09` 与 `visual_validation` 为 `NOT_RUN`。

### S008-FR41 企业本体 Ontology 治理升级与动作暂存写回

acceptance_ids：AX-FR41。Read：PRD-V1.8.0第8.41节、WF22、BR35—BR38、E7/E11、AC12、NFR20、HLD-V1.2.0 ADR-012、DATA-10、BACK-13、AGENT-10、FRONT-12、TRB-U01/U02/U06及prd-prototype-map-v1.8.0.csv（`N17—N20`）与governance-upgrade-v11-spec.md。

1. Data：实现 `strong_object_type`（含 `legacy_object_id` 对接 `0142` 兼容视图，TRB-U01）、`strong_link_type`、`ontology_interface`、`action_type_definition`、`security_marking`、`lineage_edge`、`action_proposal` 与 `ontology_pack_import`（隶属 `0146_ontology_strong_typing`）；强类型校验属性类型、单位、主键与时态字段，`lineage_edge` 检测有向环（409）。
2. Backend：提供 `/api/v1/ontology/*`（对象/关系/接口建模、`OntologyPack` 导入导出与目标数据源映射、安全标记试算、`lineage_walk` 影响面分析与 `ActionProposal` 审批/写回查询）；保留 `0142` 只读兼容回读与既有 `/api/v1/objects` 路由（TRB-U04）；上游破坏性变更同事务标记全部直接与间接下游为 `REVALIDATION_REQUIRED` 并阻断新应用发布；审批提交 `Approved` 后复验 `current_ver==staged_ver`，经 `CP03` 与 `runtime.wait` 异步出站写回并通过 `action.updated` 推进至 `Verified`/`Unknown`（失配转 `Failed`，`Unknown` 仅支持只读 `query_action` 核查，严禁重发）。
3. Agent：在 `ToolRegistry` 的 `_EXPLORE_TOOLS` 扩展两项只读工具 `query_ontology_graph` 与 `traverse_ontology_links`（`READ` 权限），并在执行器提供 `stage_ontology_action`（`PLATFORM_WRITE`，TRB-U02）；保持 `Plan` 零工具约束（`Plan` 仅输出结构化 `ActionProposalIntent`）；服务端在每次检索、多跳遍历与 `ContextBuilder` 装配阶段下推 `SecurityMarking` 规则（按组织/门店/密级执行属性脱敏或403截断，缺失证据返回 `INSUFFICIENT_ONTOLOGY_EVIDENCE`）。
4. Frontend：依据Senly v10原型源码及 `governance-upgrade-v11-spec.md` 1:1构建 `N17—N20` 页面（`apps/web/src/features/ontology/`）：`N17` 提供强类型字段/单位/主键校验、`Interface` 绑定与 `OntologyPack` 导入环境映射（缺失映射弹出422模态阻断激活）；`N18` 提供安全标记规则矩阵与只读角色越权试算预览；`N19` 基于LogicFlow呈现5列血缘图谱与 `REVALIDATION_REQUIRED` 阻断；`N20` 提供 `ActionProposal` 队列、强制填因退回与生产异步回执追踪（协同 `W01` 待办覆盖，按1440×1000及600/760/960/1100/1280px核验，visual_validation保持NOT_RUN）。
5. Integration / DoD：端到端验证AX-FR41（`BDD-FR41-A/B/C/D/UI01/UI02`）、E7/E11、BR35—BR38、AC12与NFR20：验证强类型校验与 `0142` 只读追溯、多跳越权与受限属性零泄露、血缘破坏性变更阻断下游发布、`ActionProposal` 源版本锁定与 `CP03` 写回（含版本失配拒绝与 `Unknown` 只读核查）。

2026-12-06 第3轮 `SIMULATED` 证据位于 `.research_work/verification/S008-FR41/` 与 `.research_work/verification/S009-V07/logs/round3-v10.log`，命令、结果见 [S008-FR41 开发记录](../docs/development/S008-FR41.md)。已完成 `starter-pharma-inventory`、Store A/B 越权与字段脱敏、原审批、源版本冲突、CP03 写回与 `Unknown` 只读核查，以及 N17—N20 原型 DOM/行为验证。生产 `ENV02`/`ENV06` 与 `visual_validation` 为 `NOT_RUN`。

### S008-FR42 企业 AI 插件管理、私有注册中心与 MCP 安全网关

acceptance_ids：AX-FR42。Read：PRD-V1.8.0第8.42节、WF23、BR39—BR42、E7/E9/E10/E12、AC13、NFR19、HLD-V1.2.0 ADR-013、DATA-11、BACK-11/12、AGENT-09、FRONT-13/14、TRB-U03/U04及prd-prototype-map-v1.8.0.csv（`T15—T19`）与governance-upgrade-v11-spec.md。

1. Data：实现 `plugin_package`（绑定 `assets.revision` 与RFC8785摘要签名）、`plugin_scan_report`、`plugin_installation`（关联组织/岗位/灰度与回滚指针）、`mcp_drift_record`（关联既有 `tooling.mcp_service.service_id`）、`credential_broker_binding`（`client_secret_cipher` 为 `bytea` 加密存储，响应仅保留 `secret_mask`）与 `emergency_disable_receipt`（关联 `audit_event_id`，隶属 `0147_plugin_mcp_gateway`）。
2. Backend：提供 `/api/v1/plugins/*`（打包、静态扫描、独立审核上架、私有市场目录、组织/岗位安装灰度回滚、MCP漂移重审、OAuth委托绑定及全域紧急停用）；包裹复用既有 `senly.tooling.mcp.McpGateway`（TRB-U03）在每次发现同步与 `tools/call` 前比对规范化能力快照，检出增删/Schema/描述篡改立即写入 `McpDriftRecord` 并将安装置为 `DriftBlocked`（绝不自动更新基线）；服务端执行OAuth 2.1 OBO换票（3000ms超时、0重试、撤权即拒且令牌只存内存）；全域紧急停用同事务保存后经 `runtime.outbox` + `LISTEN/NOTIFY` 广播失效（NFR19 P95≤5s）。
3. Agent：按运行清单固定绑定生效的 `PluginPackage` 与组织安装修订，在 `InputAdmission` 与 `PreToolUse` 消费插件启停与 `DriftBlocked` 状态（停用或漂移后100%拒发新步骤调用）；在工具清单校验中强制拒绝未声明 `additionalProperties=false` 或含任意shell/SQL/注入描述的插件工具，并禁止明文凭据进入模型输入、工具返回与轨迹快照。
4. Frontend：依据Senly v10原型源码及 `governance-upgrade-v11-spec.md` 1:1构建 `T15—T19` 页面（`apps/web/src/features/plugins/`）：`T15` 展示按全集团/组织/岗位分级的私有插件市场（普通业务视角隐藏未审/已吊销插件安装操作）；`T16` 展示打包清单与静态扫描命中项（`ScanFailed` 禁用提交审核，`Published` 锁定只读）；`T17` 管理安装灰度、回滚及带二次确认与强制原因的全域紧急停用；`T18` 展示MCP基线与远端字段级Diff并联动吊销安装实例；`T19` 提供密钥只写不回显的委托凭据表单与调用观测面板（按1440×1000及600/760/960/1100/1280px核验，visual_validation保持NOT_RUN）。
5. Integration / DoD：端到端验证AX-FR42（`BDD-FR42-A/B/C/D/UI01/UI02`）、E7/E9/E10/E12、BR39—BR42、AC13、NFR19与TRB `C08/C09`：扫描失败与自审403拒绝、组织隔离、MCP漂移100%阻断与管理员Diff重审、OAuth委托令牌零泄露及撤权401/403、全域紧急停用竞态后新步骤零越权出站与历史审计可读。

2026-12-06 第3轮 `SIMULATED` 证据见 [S008-FR42 开发记录](../docs/development/S008-FR42.md)。已修复 `senly_tooling` 列授权角色顺序并接入本机 TLS Ed25519 OAuth 2.1 OBO IdP 与 Streamable HTTP MCP 服务端，通过官方入口插件安装回读、V10-16..20 漂移阻断重审、V10-26..30 全域停用广播阻断在途出站及明文凭据零外泄检查。生产 `ENV01`/`ENV07`/`ENV08` 与 `visual_validation` 为 `NOT_RUN`。

## 6. 独立验证工单与业务接收

### S009-V01 全部适用BDD与页面行为

Read：PRD第8章全部BDD、第5章20条WF、验收映射、47项开发记录及各功能当前实现。S009使用ENV01—06明确标识的SIMULATED身份、数据和适配器。按release_manifest检查成功、空集合、加载、错误、拒绝、等待、取消、重复、刷新、身份切换和恢复。写入后重新连接读取，验证实际消费者。生产接收依赖获准真实账号、资料、模型、接口和设备。

DoD：当前范围128条生产BDD及47条UI BDD全部有明确结果；FR16-A/B按INACTIVE条件保留，不填PASS；其余适用项及288个页面行为均满足。各批次结果必须注明范围，未实现功能继续NOT_RUN。修改限tests/acceptance/及对应验证记录，产品错误回到原S008任务处理。

### S010-V02 身份、内容与执行安全

Read：PRD BR01/BR09/BR13—30、AC04全部子项、HLD第8节、TRB及对应开发记录。使用真实合法和无权账号，覆盖检索、原文、缓存、下载、导出、恢复、模型凭证、工具直接调用、Prompt注入、共享终端、Native Messaging和过期租约。

2026-11-29，管理端当前权限、工具出站和 Web 运行依赖的修复与证据见 [S010-V02](../docs/verification/S010-V02.md)。生产验收依赖身份、目标系统、资料与终端负责人提供 ENV01、ENV02、ENV04、ENV05 的获准客户端、资料和账号。具备条件后从同一服务的合法访问和撤权后重试开始，按 AC04 继续核对完整范围。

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

### S009-V07 V1.8.0 治理升级三域与 V10 垂直样板独立验收

Read：PRD-V1.8.0第8.40—8.43节（`BDD-FR40—FR42`、`AC11—AC13`、`V10`、`BR31—BR42`、`E7—E12`、`NFR18—NFR21`）、V1.2.0四份LLD与TRB报告（`C08—C10`）、`S008-C09` 及 `S008-FR40—FR42` 开发记录。使用明确标识的 `SIMULATED` 身份、大药业库存异常 `StarterPack` 种子包（含6—8个强类型对象、关联 `PluginPackage` 与 `HarnessProfile`）、本地模拟OAuth 2.1 IdP、本地模拟MCP漂移服务及受限PostgreSQL 18角色执行全链路验证。

DoD：`AX-FR40—AX-FR42`（12条业务BDD + 6条UI BDD）与14个新增治理页面全数通过；`V10` 垂直样板完成至少30个库存异常模拟任务（完整覆盖正常、越权、源版本冲突、MCP漂移、写回超时 `Unknown`、全域紧急停用竞态）；验证空库、`0144→0149` 和 `0142→0149` 升级及 `NFR18—NFR21`、`C08—C10` 闭环；同时回归核验基线39项FR、288页与 `FR16=INACTIVE` 零退化；生产 `ENV01—ENV09` 和 `visual_validation` 保持 `NOT_RUN`。

2026-12-06 第3轮 `SIMULATED` 回执见 [S009-V07](../docs/verification/S009-V07.md) 与 `.research_work/verification/S009-V07/logs/round3-v10.{log,xml}`。隔离启动 `deploy/simulation-demo.sh` 串联执行 `test_official_entrypoint.py`（7/7）与 `test_v10_vertical_slice.py`（30/30），合计 37 项全部通过（退出码 `0`，耗时 `43.53s`），`V10_METRICS` 记录 `unauthorized_operations=0`、`duplicate_documents=0`、`plaintext_secret_leaks=0`、`mcp_call_ms=259.38`、`oauth_obo_ms=342.64`、`plugin_check_ms=99.34`、`circuit_propagation_ms=1074.64`。

S009-V07 的 39 项基线关键回归全部通过，见 `round2-baseline-key-results.tsv`；FR12 L17 与 FR13 R07 共 4 项浏览器检查通过；FR16 保持 `INACTIVE`（两条 `409` 断言通过）。生产 `ENV01—ENV09` 与 `visual_validation` 保持 `NOT_RUN`。

## 7. 必要决定与工单责任

| decision_id | 来源类型 / 当前状态 | 当前决定及影响 | 重新核验与责任 |
|---|---|---|---|
| PLAN-D01 | EXPLICIT / CONFIRMED | 用户授权在另一窗口规划完成后按目标、规则和计划持续开发，开发阶段完成后执行S009测试 | 2026-11-11已确认规划窗口completed，S008维护实施和验证证据 |
| PLAN-D02 | INFERRED / PROPOSED | 采用本文件工程目录、任务边界、岗位容量和人日区间；完整业务范围继承PRD | C01核验实际环境后调整工程选择；资源变化重算排期，不缩减需求 |
| PLAN-D03 | EXPLICIT / CONFIRMED | 当前用户授权全部模拟接口和模拟数据用于开发及S009测试；文件编辑方式、视觉功能及Git恢复继续遵守根规则 | 2026-11-11已更新规则与任务范围，验证标明SIMULATED |
| PLAN-D04 | UNKNOWN / NEEDS_INPUT | 企业正式服务、终端、资料、质量及资源条件继承HLD-U01—U06 / TRB C01—C06 | ENV01—06逐条件提供证据，限制对应调用/验收/发布 |
| PLAN-D05 | EXPLICIT / CONFIRMED，来源PRD D25 | FR16独立服务INACTIVE，FR23业务方案独立保留；WF16—18按候选领域准入 | 真实启用决定到达后补充必要任务和验收，不复用停用检查声明算法完成 |
| PLAN-D06 | EXPLICIT / CONFIRMED | 2026-11-12用户授权按可用开发工具、模型及推理设置接手已有开发范围 | 接收者登记责任后继续已授权任务；协调负责人维护共享文件、调度、集成与验收，S009等待全部开发完成 |
| PLAN-D07 | EXPLICIT / CONFIRMED | 2026-12-02确认 `UPG-D01—D05` 并按 `M-U0—M-U3` 增量升级：单一任务状态继续维护于本表，`M-U1` 先行打通 `S008-C09` 与大药业库存异常 `StarterPack` 垂直样板，`SIMULATED` 闭环验证后推进 `ENV07—ENV09` 生产准入 | `S008-C09` 完成后解锁 `FR40—FR42` 并行实现；保留全部39项基线FR与 `FR16=INACTIVE` 不变 |

### 7.1 资源责任与接收

开发协调负责人和工作目录见第3.1节。下表为开发暂停时已确认的写入责任。当前规划窗口只负责本项目目录的规划文件。其他功能由开发协调负责人保管既有交接，恢复后按完整业务结果确定单一接收人，登记接收时间、文件、环境、原始证据和剩余断言。

| 开发身份 | 独占资源 | 接收责任 |
|---|---|---|
| 开发协调会话的 `/root` | C02共享Schema及生成类型、FR12 Runtime、H01/R01/R02、L04导出与阅读Hook、C04/FR14身份后端及G01/G02/G06、CP05资产读取、开发索引与总集成；55452为原登记端口 | 接收各依赖并负责 AX-FR12 正常业务。批准的原型、CSS、Token、数据及检查版本一并交接 |
| `/root/storage_current` | 开发目录迁移、迁移测试、C03记录、C05外壳/公共组件、L04 NotificationsPage及原型检查；55447、55448及15178为原批次资源 | 向使用方交付迁移及读取结果，向FR12交付页面行为与同状态样式证据 |
| `/root/composition_current` | deploy/simulation.py、deploy/database.py、角色SQL、personal通知服务、组合检查、C08与FR38记录 | 接收实际接口注册、服务身份及数据库角色，核查正式组合、回执、设置与原Job恢复 |
| `/root/models_current` | model_gateway、metering、13个关联页面与FR07专属检查、FR07记录；55445、18785及15185为原批次资源 | 完成模型验证、原回执、人工复核及管理页面，提供C06与FR15所需模型服务 |

恢复开发时由原协调会话核验开发目录和实际监听、现存作业与接收者状态，登记生效时间再写入。会话状态通过 list_threads / wait_threads 读取，子任务状态、消息及作业输出使用原会话的协作入口。有效执行期间按既有15分钟间隔检查，登记 Asia/Shanghai 下次时点。连续两次没有新增可验证结果时核查同一依赖、数据和写入责任，明确一项能改变结果的操作。暂停期间无定时检查。

### 7.2 检查责任、复用与独立接收

| 检查与阶段 | 唯一执行者、必需输入 | 接收或失效条件 |
|---|---|---|
| AC-C05 公共结构和行为 | storage_current 核查 v10 对应 source_files、CSS、Token、公共组件及受影响路由。共享组件复用前检查结构、控件、当前字体、视口、缩放、DPR和数据状态 | 覆盖 CSV 登记的共用外壳与适用状态，已有 Runtime 服务可用于公共恢复检查。领域页面自身的数据写入及后续接收由原FR承担，C05可独立交付 |
| CHECK-UI / CHECK-FR 领域开发 | 每页 primary_fr 负责结构与样式检查、绑定接口后验证、交付时核查；supporting_frs 分别检查其业务动作。第1节视口及断点全部适用 | 同一页面和同一版本的公共检查只执行一次。页面DOM、CSS、字体、数据、权限或接口变化后复验受影响状态与消费者。视觉比较保持 NOT_RUN |
| CHECK-DATA / CHECK-STATIC / CHECK-DESIGN | 原迁移、生成类型及工程负责人分别交付固定输入、命令、实际输出、环境与数据标识；C08接收共用工程证据 | 复用前核查源码、间接依赖、环境和断言。输入变化标记 STALE，保留原回执。仅有相同 HEAD 或相同检查名称不足以复用 |
| AC-V01—AC-V06 独立验证与最终接收 | 全部47项S008适用开发、集成及记录齐备，冻结待测版本并结束对应写入后，由开发协调负责人交给第6节指定角色 | S009从批准BDD独立核对预期并执行；缺陷退回原工单修复，独立复验失败项及受影响项。模拟环境与生产环境分别接收，最终业务接收关联全部适用独立结果 |


### 7.3 固定联调批次与原始证据

每个批次固定协议、源码摘要、锁文件、数据版本、环境、服务负责人和完整检查清单。本节实例、PID、数据库版本和通过结果属于2026-11-12原始证据，当前进程及证据适用性以第3.1节为准。原正式服务实例为.research_work/verification/S008-C08/joint-main-20261112-v17，数据模板版本SIMULATED-joint-20261112-v6，上传资料版本SIMULATED-joint-upload-v1，实例创建时点UTC2026-11-12 12:47:49。原主窗口负责55438数据库及8768后端，PostgreSQL PID80356，使用.s/pg-c03 Unix socket，TCP关闭，数据库senly_c03_fresh为0035_runtime_step_output，后端PID86521。原Run使用senly_c03_runtime角色，上传事务使用senly_fr31_content，NOSUPERUSER及NOBYPASSRLS在启动时核验。模型与内容角色接收身份最小列及四个锁函数，模型另有SessionScope列读取，csrf_digest保持禁止读取。事项角色接收统一审计追加与SessionScope必要列读取权限。

持续开发实例显式配置policy_validity_seconds为28800，默认值保持3600，Cookie会话保持3600。此参数只用于SIMULATED中的身份成员、授权、来源许可与审计政策期限。composition-20261112-21/results.json记录对应版本四项命令全部退出零、192份输入一致及三项组合检查通过128.04秒。当前v17的live-http-results-1.json为PASS，UTC12:50:28—12:50:33实际35项HTTP断言通过，120份消费输入在服务启动及检查期间一致，包含新增岗位任务退回的匿名与当前资源授权拒绝。前端5178由身份窗口接收当前配置。视觉比较与生产接入保持NOT_RUN。

当前模型fac76791-fd20-4a6c-ae64-381d04360519保持Draft、verification_state=NOT_RUN及active_configuration=null，原Run为be98def3-5d17-490f-9aaa-415f6fa1b4ff。实际HTTP覆盖匿名及资源拒绝、当前员工、原Run、模型目录与详情、实际组织岗位选择及七类目录，并复验所选范围中的模型读取。三个事项列表在当前Cookie选择范围后成功返回正式Page，非法UUID及重复筛选返回422。岗位任务正式创建验证匿名401及合法当前员工对未知所属事项404，本人接收与退回分别验证匿名401及当前未授权员工403。身份输入来自正式入口和动态场景的实际导入集合，commands.py及access_requests.py尚未被该入口消费，继续独立开发并在挂载时接收。正常浏览器企业登录使用同源SIMULATED授权入口，正式身份服务继续核验state、nonce、PKCE及签名并建立当前Cookie。5178由C05维护，当前v17配置正在交付接收，完整浏览器业务按实际使用版本验收。

上传正式HTTP行为在v14实例通过，依据为joint-main-20261112-v14/upload-original-job.json，UTC10:23:50—10:24:01。实际匿名创建返回401、错误checksum返回422、来源撤权后原完成请求返回403，创建及完成的幂等回读保持原结果。PostgreSQL核验DocumentVersion、原Run、Step与Job完整关联，仅新增一个解析Run及一个Job。该解析Run为b878e8b9-e9d1-4868-b510-4967cf79c5d4，Job为fffefea5-9c82-4a65-b640-1b3355d972b9。源策略及原件对象使用明确SIMULATED资料，Office执行文件与字体清单显式配置，组合中的Schema注册表按同批已验证输入复用。该报告保留v14适用版本，完整FR31、Office业务及生产接入分别维护各自验收。

升级前最新custom备份为S008-C08/main-receive-0035-1/backup/database.dump，SHA-256为555c11a26f0b6abdd50db90675d3e0786702080200cd79817f7d85ded6be99be，实际恢复NOT_RUN。main-receive-0035-1/receipt.json记录0028至0035前向升级PASS，40份输入一致，17类既有表数量保持一致，包括十二条模型及目录版本、六条目录快照、零条导出、198条Run、194条Step、189条Job、4799条受控结果、309条投影及各四条上传与文档版本。五类新增关系强制RLS、步骤内部输出及公开投影约束、三个触发器均实际回读。两份导出角色SQL单独以同一事务接收，export-role-readback.json核验runtime和模型身份权限及CSRF列拒绝。0036及后续迁移按所属业务稳定证据另批接收，原数据及已应用升级路径保留。登录资料仅在受控private目录读取，会话有效期3600秒，页面检查使用实际有效登录资料。

修改期间执行直接相关的行为、严格类型和接口消费检查，交接时完成全部必需检查。通过证据仅在输入、环境及使用关系仍然有效时复用；变化、失败及尚未解决的问题需要必要复验。完整工程链由C08协调执行，其他窗口保持共享构建目录的唯一写入责任。

完整工程批次由主窗口在独立worktree `<isolated-worktree-c08>`执行。原开发目录的当前代码、配置、设计、规划和记录通过成熟归档工具形成固定输入，逐文件核对原目录与隔离目录的SHA-256，再允许原开发窗口恢复写入。原代码保持原位置，隔离目录仅用于该版本的安装、构建和验证。主窗口独占隔离目录的构建、数据库和输出，各开发窗口按第7.1节维护原目录。结果保存源码归档、输入摘要、实际数据摘要和签名回执，后续原目录改动执行对应复验。验证结束后保留必要证据并归档该worktree。

当前完整批次使用deploy.verify固定入口，执行负责人为主窗口。执行命令为uv run --frozen python -m deploy.verify --output .research_work/verification/S008-C08/fixed-input-20261112-v7 --data-version SIMULATED-C08-20261112-v7。1881份统一输入的snapshot_sha256为ef10be3d15e0e7036df5a7d907411e6bb9978c609ec7a890ca88e7ec96115b17。基础源码包为source-derived-61b00916e141426787d2ecaa624a9e46.tar.gz，SHA-256为46f3d57159edeaa6243c06c12b870fbca82fa8246616de9e39aa629f2c8e3b2e，追加c02-increment-2beb2b8c95964e289845d564af1f9e26.tar.gz及c02-increment-2c90383dfc6f4576b79c2c881edcd64e.tar.gz，其SHA-256分别为84d0dd756ad18241993deac35bc35ecf07ffeb54cc4cb0ac7b899da110e82d99及a90f561f755e100f1da06df64832f0d040bafd2a3cc39e91fe0555ef096d2a81。当前输入覆盖目录资产读取检查、上传写入和原结果查询的29项核心操作，以及数据库租约到期观察。逐文件输入摘要及来源资料包共同定义该版本，输入记录位于隔离目录.research_work/source-context.json。实际命令、检查输出和签名回执保存在该批次目录。离线Python检查明确清理前段存储环境变量，本地传输检查创建受控短路径socket目录；Worker恢复在领取前读取数据库并确认原租约到期，保留原Job、fence递增和旧资格拒绝的完整断言。受限身份、实际构建消费及cursor检查继续保留，原目录后续业务变更按实际影响复验。

每批报告新增可操作功能、已通过业务验收、剩余阻塞及负责人、版本和证据位置，测试数量仅作辅助。某任务连续两轮没有新增代码、有效证据或阻塞解除时，检查重复读取、重复验证及责任分配，调整安排并继续获准工作。重复检查次数本身不能作为失败依据，必要验证和完整要求继续保留。接收者按登记责任继续执行，S009等待全部开发完成，生产接入保持NOT_RUN，FR16独立服务保持INACTIVE。

### 7.4 组件工单增量与TRB条件接收

来源为HLD V1.1.0第3.3节、四份LLD V1.1.0及TRB第4.2节C07/HLD-V13，能力类型DESIGN。本节作为所属原工单的必需实施和验收增量，任务ID、总表、开发记录路径及完整业务验收范围沿用第2节。组件接入运行检查均待执行，主许可证及设计选择引用HLD，工程引入前固定实际包/commit、镜像digest、模型/词典/转换规则摘要、传递依赖、LICENSE/NOTICE、兼容范围、配置产出者及读取者；当前缺少的精确版本保持UNKNOWN。

| check_id与组件 | 责任工单、实际负责人及必需上下文 | 五项技术步骤、配置消费及验收动作 | 依赖与接收 |
|---|---|---|---|
| CHECK-OSS01，MCP Python SDK | FR09执行者由开发协调负责人接收时指定，C02维护共享字段；BACK4.5、AGENT5.4、DATA工具版本、FRONT工具及授权页面 | Data登记server/工具/Schema摘要；Backend完成受控传输和CP03；Agent只读取审核manifest；Frontend保存授权和版本并回读；Integration验证发现审核、协议协商、合法调用、撤权、取消、isError、发送未知、原请求查询及零隐含重发 | FR09原depends_on；新增公共字段经C02交付；AX-FR09、BACK-09、AGENT-08，开发协调负责人接收 |
| CHECK-OSS02，LogicFlow | FR11负责完整功能，FR12负责原Run消费，C05维护共用容器；FRONT5.2、BACK5.1、AGENT5.3及DATA发布清单 | Data固定图和节点依赖修订；Backend校验图与发布；Agent按manifest读取并进入受限Step；Frontend复用原型画布与全部控件；Integration验证节点/连线/属性往返、分支汇合循环、非法图拒绝、调试与正式Run及页面恢复 | FR11原依赖，C06接收OSS08后执行图的正式运行；AX-FR11/12、FRONT-09、AGENT-07，由开发协调负责人接收 |
| CHECK-OSS03，Quill | FR31负责岗位资产，FR08负责知识消费者，C05维护共用编辑组件；DATA3.1、FRONT5.2 | Data保存Delta/规范正文同一修订及转换摘要；Backend执行成熟sanitizer和审核发布；Agent只消费已发布规范正文；Frontend验证中文IME、只读、dirty及409保留编辑；Integration覆盖标题/列表/链接/表格往返、脚本与未授权附件拒绝、索引引用码点、撤权与实例销毁 | FR31当前链，FR08按原依赖接收；AX-FR31/08、DATA-08、FRONT-09，资产与知识分别交付，开发协调负责人接收 |
| CHECK-OSS04，CodeMirror | FR31/FR11完整功能负责人，C05维护共用编辑器；DATA3.1、FRONT5.2、BACK发布接口 | Data保留UTF-8源文、语言/Schema及revision；Backend独立执行Schema/语法/依赖校验；Agent读取发布Prompt和源文版本；Frontend验证原文/换行/中文/撤销重做及诊断；Integration保存后回读、409、重复保存、无权、资源切换销毁及全部关联页面 | C02交付必要公共字段，FR31/11按各自依赖执行；AX-FR31/11、DATA-08、FRONT-09，由开发协调负责人接收 |
| CHECK-OSS05，jieba | FR08负责检索，FR10负责指标语义消费者；DATA4.3及5、BACK检索、AGENT检索引用 | Data固定词典/Profile及索引清单；Backend使导入与查询读取同一版本并支持重建；Agent保留来源与当前引用；Frontend消费原知识/语义接口；Integration验证药品名、编号、单位、混合查询、词典变化重建及权限拒绝 | FR08/10原依赖，复用PostgreSQL全文与pgvector；AX-FR08/10、DATA-08，开发协调负责人接收 |
| CHECK-OSS06，OpenTelemetry | FR13负责观测与全部调用端口消费，C08维护部署配置；BACK7.1、DATA3.1、AGENT原Step/Call关联 | Data保持Trace派生身份及敏感引用；Backend/Worker读取端点/采样/字段白名单并在事务外导出；Agent关联原Run/Step/Call；Frontend使用原观测接口；Integration验证传播、队列已满、出口故障、期限、敏感日志及审计/费用事实独立保存 | FR13原依赖；C08原基础验收不关闭本增量；AX-FR13、BACK-09、AC-C08，由开发协调负责人接收 |
| CHECK-OSS07，gVisor/runsc | C06负责受限启动器，C08负责Linux运行设施，FR11/15分别验证业务消费；BACK5.2、DATA3.1、AGENT5.4 | Data固定输入/结果摘要及镜像Profile；Backend限制身份、目录、网络、资源、期限和fence；Agent只提交获准任务；Frontend显示原任务状态及错误；Integration分别认证Python/Node/浏览器/Office，验证取消、超时、旧资格、结果读取及清理 | C06原依赖及获准Linux节点。Linux设施当前UNKNOWN，仅限制对应认证；其他明确输入的开发继续；AC-C06、BACK-09、AGENT-08及AX-FR11/15，由开发协调负责人接收 |
| CHECK-OSS08，LangGraph | C06实现适配，FR11/12完成运行消费，C02负责公共Schema；AGENT5.3、BACK5.1、DATA3.1 | Data输入来自原Step不可变结果和manifest；Backend提交原step_output、Wait和调度；Agent执行无副作用图计算、最大尝试1次、有界递归与无进展终止；Frontend读取原Run/Step；Integration验证分支/汇合/循环/子流程、空输入、非法引用、重复计算、取消和旧版本提交；Ask保存平台Wait并结束计算 | C03及FR07接收后进入C06；不设置独立checkpointer、长期Memory或interrupt业务恢复；AC-C06、AGENT-07、BACK-09、AX-FR11/12，由开发协调负责人接收 |
| CHECK-OSS09，UI-TARS | FR35/36/37分别负责内容、提案与动作，FR39认证设备，C07维护固定协议；FRONT5.3、AGENT5.4、DATA3.1及BACK CP01/CP21 | Data使用获准画面/模型结果/动作回执引用；Backend经CP01独立计量并由CP21限制输入；Agent输出单步提案；Frontend按原型显示目标、确认、停止及当前结果；Integration验证模型/Operator许可、坐标/DPI/窗口版本、单步和零隐含重发、日志白名单、锁屏换班撤权、独立停止和Unknown原动作查询 | 原终端依赖与有效ContextGrant、模型Profile及认证组合；本次视觉权限不变，相关设备/画面运行检查NOT_RUN；AX-FR35/36/37/39、AGENT-08、FRONT-10，由开发协调负责人接收 |
| CHECK-OSS10，MinerU | FR15负责解析完整结果，FR07提供CP01，C06/C08提供隔离设施，FR08接收知识引用；DATA3.1/6、BACK加工Worker及AGENT来源消费 | Data固定原件、parser、模型Profile、页序/表格/坐标及输出摘要；Backend隔离读取原件和写结果；Agent使用当前授权引用；Frontend回读原件和定位；Integration验证复杂PDF、表格单元格、页码坐标、失败拒绝、取消清理、CP01及许可/制品版本 | FR15原依赖、当前适用许可及对应隔离认证；许可/模型及复杂资料缺少时该能力保留待验证，其他格式按既有条件执行；AX-FR15、DATA-07/08，由开发协调负责人接收 |

TRB条件使用报告原编号C01—C07追踪，C01—C06的责任、产物和解除条件沿ENV01—06及原工单。本节将C07的修复产物映射至十项CHECK-OSS检查和对应开发记录。复核由开发协调负责人组织S006，独立运行复验由S009/S010/S011按第6节执行；每项关闭必须引用当前组件制品、Schema、配置、实际消费者及原始回执，不以本计划登记代替条件关闭。组件决定引用ADR-009/010，生产及许可条件分别处理，已有SIMULATED授权继续有效。

C05共用编辑组件的独立交付检查限定为原型结构、实例生命周期、输入输出类型、编辑与只读状态、错误传播和现有接口适配位置，使用已具备的Schema及组件自身产物执行。资产保存、审核、发布、索引、图运行及结果采用分别由FR31/08/11/12承担适用组合检查。FR12的独立运行检查消费C03既有任务和事件产物，FR11负责Workflow发布后进入FR12的组合路径。前置基础任务的接收条件不要求后续完整功能提前ACCEPTED，全部原业务验收仍由所属功能及独立验证完成。

每项检查在开始时登记源码和测试、直接与间接依赖、构建输入、环境/数据身份、原证据与失效条件。共同依赖/Schema/构建检查由C02/C08唯一执行者提供同版本证据，功能负责人执行自身业务断言。版本、词典、模型、镜像、许可适用范围、配置、权限或实际消费者变化后复核影响并执行必要检查；S009独立执行要求持续保留。所有页面引用原CSV的完整关联集合，按1440×1000、420×720及适用断点核验，浏览器/字体/资源/缩放/DPR和内容状态在检查前固定，结构、行为与视觉分别登记，视觉为NOT_RUN。

### 7.5 V1.8.0 治理升级工单映射、TRB 闭环与并行写入责任

第1轮返工证据见 `.research_work/verification/V180-round1/commands.tsv`。正式入口准入 3/3 和三域版本回读通过，空库、0144、0142 升至 0149 及受限角色检查通过。Harness Starter Pack 配置为 `Draft / Pending`，正式员工入口的应用绑定、离线评估及完整库存异常任务链继续由 FR40—FR42 联调接收。生产 `ENV01—ENV09` 和 `visual_validation` 保持 `NOT_RUN`。

| 工单 | 本轮证据与接收条件 |
|---|---|
| `S008-C09` | `migration-final-scope`、`official-entrypoint-complete`、`browser-complete-serial` 和 `engineering-current`。正式入口准入及版本回读已具备，仍需从发布应用接收配置消费的证据。 |
| `S008-FR40` | `harness-runtime-current` 复核原 Run 准入、SSE 审计、终态轨迹和固定 Hook 回放。继续核验 `BeforeLocalInput`、正式应用完整挂载、固定 Golden Set 门禁、在线评估计量和新版数据集草稿。 |
| `S008-FR41` | `browser-fr41-delivery` 与 `ax40-42-stable` 覆盖已登记页面和域内行为。继续核验数据产品依赖解除与发布 Agent 的 N20、W01、CP03 同一任务。 |
| `S008-FR42` | `mcp-circuit-final` 核对受限角色的基线签核、停用互斥和域内写回。继续核验正式远端发现、CP03 委托出站、MCP 修订回滚、多实例零出站与 T19 剩余指标。 |

下表将 `HLD-V1.2.0` 增量工作单元 `UPG-T01—T11` 与 `TRB V1.2.0` 发现问题 `TRB-U01—U07` 及准入条件 `C08—C10` 映射至本计划唯一工单与验证入口（任务状态唯一来源仍为第2节）。

| 升级工作单元 | 所属批次与主责工单 | 核心增量产物与验收锚点 |
|---|---|---|
| `UPG-T01`（增量PRD/原型规格/HLD/LLD/TRB） | `M-U0` · S001—S007（已定版） | `PRD-V1.8.0`、14页Senly v10原型、`HLD-V1.2.0`、四域`LLD-V1.2.0`、`TRB-V1.2.0` |
| `UPG-T02`（增量Schema与工具目录） | `M-U1` · `S008-C09` | `governance-upgrade-v1.8.0.schema.json`、Python/TS DTO、`tool-catalog.json` 11→14 |
| `UPG-T03`（连续迁移 `0145—0147` 与RLS） | `M-U1` · `S008-C09` | `0145—0147` Alembic脚本、`v_legacy_0142_object_readonly`、受限角色grants |
| `UPG-T04`（HarnessProfile与6挂载点Hook） | `M-U1` · `S008-FR40` | `harness` 服务、JSON-AST Hook引擎、`AuditStore` 审计与灰度回滚 |
| `UPG-T05`（强类型本体与 `ActionProposal`） | `M-U1` · `S008-FR41` | `ontology` 强类型与 `OntologyPack`、安全标记下推、`stage_ontology_action` 与CP03写回 |
| `UPG-T06`（Plugin签名、市场与MCP/OAuth网关） | `M-U1/M-U2` · `S008-FR42` | `plugins` 打包扫描、分级灰度、包裹 `McpGateway` 漂移阻断、OAuth OBO与紧急停用 |
| `UPG-T07`（血缘影响阻断与OSS07沙箱台账） | `M-U2` · `S008-FR41`、`S008-FR40` | 递归CTE血缘图与 `REVALIDATION_REQUIRED` 阻断、OSS07镜像配额与销毁台账 |
| `UPG-T08`（14页Senly v10 前端1:1还原） | `M-U2` · `S008-C09`、`S008-FR40—FR42` | `J09—J13`、`N17—N20`、`T15—T19` React实现、`If-Match` 409保留编辑与SSE流绑定 |
| `UPG-T09`（轨迹确定性回放与双闭环评估） | `M-U3` · `S008-FR40` | `TrajectorySnapshot` `REPLAY` Diff、`OnlineEvalRule` 预算硬上限与脱敏审核入库 |
| `UPG-T10`（大药业StarterPack V10 垂直样板） | `M-U1/M-U3` · `S009-V07` | 30任务库存异常闭环、6—8强类型对象与插件包导入复建、`NFR18—N21` 实测 |
| `UPG-T11`（安全对抗、一键复建与文档收口） | `M-U3` · `S009-V07`、`S010-V02`、`S011-V04/V05` | `E7—E12` 与 `BR31—BR42` 越权对抗、空库与 `0144→0147` 复建及 `S012` 手册更新 |

| 评审项 / 条件 | 责任工单 | 修复或准入产物与复验入口 | 当前处理阶段 |
|---|---|---|---|
| `TRB-U01` | `S008-C09`、`S008-FR41` | `v_legacy_0142_object_readonly`、`legacy_object_id` 与外键关联列，`pglast` 38条与 `CHECK-UPG01` | 设计已修复，待S008迁移验证 |
| `TRB-U02` | `S008-C09`、`S008-FR41` | `READ` / `PLATFORM_WRITE` 枚举与 `Plan` 零工具约束，核查 `tool-catalog.json` 与 `tool_registry.py` | 设计已修复，待S008联调验证 |
| `TRB-U03` | `S008-FR42` | 包裹复用既有 `senly.tooling.mcp.McpGateway` 与 `tooling.mcp_service` | 设计已修复，待S008网关验证 |
| `TRB-U04` | `S008-C09`、`S008-FR40—FR42` | 既有路由与三域新增路由并存及双引号整型 `If-Match` 校验 | 设计已修复，待S008接口验证 |
| `TRB-U05` | `S008-FR40` | `HookAstNode.field` 扩展与 `HarnessProfilePatchInput` 局部灰度更新 | 设计已修复，Schema校验通过，待后端实现 |
| `TRB-U06` | `S008-C09`、`S008-FR41` | `N20` 生产异步 `CP03` 推进及 `action.updated`/`audit.updated` 绑定 | 设计已修复，待前后端联调验证 |
| `TRB-U07` | `S007` 规划统筹 | 已更新 `LLD索引.md`、`完成目标.md`、`验收映射.md`、`docs/development/index.md`、`implementation-tasks.md` 与 `validate_plan.py` | **S007 已闭环合入** |
| `C08 / HLD-U07` | `S008-FR42`、`ENV07` | `SIMULATED` OAuth 2.1 OBO换票与撤权阻断 + 生产IdP端点就绪 | `SIMULATED` 本机 TLS Ed25519 OAuth IdP、V10 官方入口出站消费与凭据零明文外泄已通过（`oauth_obo_ms=342.64`）。`ENV07=NOT_RUN`。 |
| `C09 / HLD-U08` | `S008-FR42`、`ENV08` | 远端MCP能力漂移检测、`DriftBlocked` 与重审/吊销 + 生产MCP清单就绪 | `SIMULATED` 远端 Streamable HTTP MCP 发现、`DriftBlocked`、独立 Diff 重审/吊销与停用广播阻断已在 V10 全链路通过（`circuit_propagation_ms=1074.64`）。`ENV08=NOT_RUN`。 |
| `C10 / HLD-U09` | `S008-C09`、`S009-V07`、`ENV09` | `0145—0149` 迁移、OSS07清理、30任务StarterPack与 `NFR18—21` + 生产隔离宿主 | `SIMULATED` 空库、`0142`、`0144` 升至 `0149`、官方入口 7/7 与 V10 30 任务 30/30 均通过（`round3-v10.log`）。`ENV09=NOT_RUN`。 |

| 并行责任范围 | 唯一写入者与独占目录 | 前置条件与无冲突依据 |
|---|---|---|
| 共享底座优先阶段 | `S008-C09` 唯一写入 `governance-upgrade-v1.8.0.schema.json`、`tool-catalog.json`、`migrations/versions/0145—0147`、`senly/contracts/`、Web共享路由与SSE适配 | 先行顺序执行并完成空库与 `0144→0147` 升级及DTO编译核验后释放共享文件 |
| 域1 Harness 并行线 | `S008-FR40` 独占 `services/platform/src/senly/harness/`、`apps/web/src/features/harness/`、`tests/acceptance/S008-FR40/` | `S008-C09` 完成后可与 `FR41`/`FR42` 并行开发，不直接修改公共迁移和基线路由 |
| 域2 Ontology 并行线 | `S008-FR41` 独占 `services/platform/src/senly/ontology/`、`apps/web/src/features/ontology/`、`tests/acceptance/S008-FR41/` | 保持 `/api/v1/objects` 既有接口约定不变（仅在已定义 `/api/v1/ontology/*` 扩展）并保留基线测试绿灯 |
| 域3 Plugin/MCP 并行线 | `S008-FR42` 独占 `services/platform/src/senly/plugins/`、`apps/web/src/features/plugins/`、`tests/acceptance/S008-FR42/` | 复用既有 `McpGateway` 公开接口而不破坏 `/api/v1/tooling/*` 既有行为 |
| 独立垂直样板验收 | `S009-V07` 独占 `tests/acceptance/V10-governance-upgrade/` 与 `docs/verification/S009-V07.md` | 等待 `S008-C09`、`S008-FR40`、`S008-FR41`、`S008-FR42` 完成各自开发集成后启动 |

## 8. 验证命令、证据与续接

下列命令按当前工程入口登记，只有实际执行的回执可以证明通过。各功能将原BDD ID绑定到测试名称或元数据；尚无测试目录的任务在实施时建立对应检查，所有运行产物进入项目专用目录。

| check_id | 计划命令或实际操作 | 断言与证据 |
|---|---|---|
| CHECK-STATIC | `uv run ruff check services/platform tests`；`uv run pyright`；`npm --prefix apps/web run typecheck` | 代码规范、类型及生成接口消费一致；独立于业务结果 |
| CHECK-DATA | `uv run alembic upgrade head`及`uv run pytest tests/integration/storage`，在登记隔离数据库执行 | 真实迁移、复合约束、金额/时间/版本、重新连接回读及权限 |
| CHECK-FR | `uv run pytest tests/acceptance/S008-FRxx`，xx使用实际工单编号 | 对应AX集合的真实成功、拒绝、状态、源结果及下游采用；失败保留 |
| CHECK-UI | `npm run test --workspace @senly/web`；`node --test tests/web/browser.check.mjs`；同源运行使用C05记录中的runtime-verify.mjs | 功能专属浏览器入口由所属工单登记，覆盖CSV页面、对象、角色、状态及操作；通过正式后端接口消费SIMULATED适配器并核验持久记录和后续使用 |
| CHECK-AGENT | `uv run pytest tests/evals`，使用登记的真实任务集合和模型Profile | 实际模型/工具调用、权限、预算、引用、节点终止及业务采用 |
| CHECK-DEVICE | 使用C07主记录中的实际Electron、tests/device及tests/integration/native_execution入口，并执行ENV05对应原生验收 | 当前已登记固定IPC及本地服务检查；完整设备认证、授权、独立停止、目标变化、安装及升级分别由所属FR及V任务接收 |
| CHECK-DESIGN | `uv run --frozen python design/validate_design_documents.py` | 使用当前锁定工程环境及正式SchemaRegistry；文档、Schema、来源和样本一致 |
| CHECK-UPG01 | `uv run alembic upgrade head`、`uv run pytest tests/integration/storage -k "harness or ontology or plugin"`、`uv run --frozen python .research_work/check_lld_v12.py` | `S008-C09`：`0145—0147` 连续迁移、`0142` 只读视图、RLS权限、Schema与14→工具注册校验 |
| CHECK-UPG02 | `uv run pytest tests/acceptance/S008-FR40`、`npm --prefix apps/web test -- harness` | `S008-FR40`：Profile灰度/回滚、6挂载点Hook、OSS07回收、轨迹回放与双闭环评估 |
| CHECK-UPG03 | `uv run pytest tests/acceptance/S008-FR41`、`npm --prefix apps/web test -- ontology` | `S008-FR41`：强类型对象与StarterPack、安全标记下推、血缘阻断、`ActionProposal` 暂存写回 |
| CHECK-UPG04 | `uv run pytest tests/acceptance/S008-FR42`、`npm --prefix apps/web test -- plugins` | `S008-FR42`：插件签名扫描、独立审核、组织灰度、MCP漂移阻断、OAuth OBO代理与紧急停用 |
| CHECK-V10 | `uv run pytest tests/acceptance/V10-governance-upgrade` | `S009-V07`：大药业库存异常30任务垂直样板、`AC11—AC13`、`NFR18—NFR21` 与全量回归 |

所有业务命令必须绑定task_id、acceptance_id、check_id、代码与环境身份、模型/数据/配置版本、实际开始结束时间、退出码、原始输出、后续消费者及证据路径。临时证据保存在`.research_work/verification/{task_id}/`，正式可分享证据只保留获准摘要和受控引用；敏感原文不提交仓库。开发记录保留可复现路径及摘要，不手写成功回执。

本计划以Markdown为唯一状态来源，不维护第二份可独立修改的JSON状态。规划检查使用成熟Markdown解析器提取表格并校验唯一ID、完整范围及DAG；以后接入任务系统或需要JSON证据校验时，由该唯一来源导出符合S000 Schema的快照并使用validate_delivery.py，禁止把Markdown直接交给JSON校验器。

remaining_task_ids 为第2节所有 state 不等于 ACCEPTED 的62项任务（54项基线待接收 + 8项V1.8.0治理升级新增）。S008-FR12 和 S008-FR13 已验证 R09、R05 和 R06 使用原模型 Span 回读执行尝试并返回原步骤。继续补齐非模型步骤、父子 Span 与关联告警。C02 的应用目录工作流和应用包已通过类型生成及正式接口检查，接收条件继续按 C02 工单核验。S008-FR38 继续验收个人任务、通知设置及相关页面。V1.8.0治理升级在 `S008-C09` 完成后并行推进 `S008-FR40`、`S008-FR41` 与 `S008-FR42`，并由 `S009-V07` 执行V10垂直样板独立验收。S009等待全部51项S008开发和集成完成，生产接入保持 NOT_RUN。

任务开始、关键验证和结束时更新唯一开发记录及索引；索引只承担检索。每次续接重新读取当前文件、相关代码、实际环境和用户最新修改，不能根据历史聊天声明跳过验证。

续接时读取AGENTS.md中的多窗口协作要求及本文件第3.1节、第7.1—7.4节，核实当前窗口、服务、端口、数据版本和证据有效性。保留已确认的完整业务责任及共享文件唯一写入者，先处理已有阻塞与可执行验收，再按必要产物推进后续工单。当前责任交接尚未确认时，不根据历史建议自行改变写入范围。

开发执行工具、模型和推理设置按当前任务需要选择，接手依据为有效代码、证据及明确责任。全部任务、页面、BDD、S009启动条件及生产NOT_RUN沿用当前任务来源。
