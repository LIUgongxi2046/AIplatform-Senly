# Senly / HeySenly 数据与知识检索详细设计（LLD-DATA）

版本1.1.0；2026-11-17；UPDATE / CREATED / PROPOSED。需求依据为[PRD V1.7.0](PRD.md)，架构依据为[HLD V1.1.0](HLD.md)。本文维护数据语义、所有权、类型、查询及生命周期；[后端](LLD-BACK.md)维护接口和事务执行，[Agent](LLD-AGENT.md)及[前端](LLD-FRONT.md)引用同一字段。工程状态与证据引用[开发记录索引](../docs/development/index.md)，企业业务数据验证保持NOT_RUN。开源组件决定引用HLD第3.3节。

## 1. 架构上下文与前置资产映射

覆盖FR01—FR39、CP01—CP23，继承HLD ADR-001/004/005/006。关系、向量、关键词、关系图四类职责由PostgreSQL事务实例和独立检索实例承载。对象存储保存较大内容。模型实际用量、原系统交易、平台运行和业务接收各有权威记录，不从原型浏览器数据生成生产事实。

### 1.1 类型与身份规范

| 类型 | PostgreSQL / JSON | 语义及校验 |
|---|---|---|
| 稳定身份 | uuid / UUID字符串 | 内部使用UUID；外部ID使用带source_system_id的varchar(256)，不按名称关联 |
| 范围 | environment_id、organization_id、resource_id，均uuid | 由可信身份上下文及资源归属取得；跨模块引用必须携带范围 |
| 对象版本 | bigint / 十进制字符串 | 从1递增；JSON避免超过JavaScript安全整数；ETag引用版本 |
| 时间 | timestamptz / RFC3339字符串 | 保存UTC时点及必要源时区；展示Asia/Shanghai；业务日另存date |
| 金额与数量 | numeric(24,8) / 十进制字符串 | 金额同时存currency char(3)，数量同时存unit varchar(32)；不使用浮点累计费用 |
| 未知数值 | NULL / null及独立status | 未知usage、费用和源结果不填零；不适用附reason |
| 内容摘要 | char(64) / SHA-256十六进制字符串 | 对原始文件字节或已指定规范化序列计算，保留hash_algorithm与处理版本 |
| 有效区间 | valid_from/valid_until timestamptz | 左闭右开；valid_until为空表示由其他有效性条件限制，不能绕过撤权 |
| 结构内容 | jsonb / 经JSON Schema验证的对象 | 只用于已版本化配置和原始外部依据；金额、状态、关联主键使用显式列 |

所有可更新记录具有created_at、created_by、updated_at、version；不可变发布/证据记录只追加版本。来源、许可、敏感分类、保留策略和来源关系由资源元数据维护。ORM使用SQLAlchemy UUID、DateTime(timezone=True)、Numeric、JSONB，DTO使用UUID/datetime/Decimal；序列化保留金额和bigint字符串。

### 1.2 模块所有权与完整实体目录

表中字段补充统一身份及审计字段，`?`表示允许NULL，其余必填；长度沿用上述类型或明确列出。跨域关联通过稳定ID和范围检查，不由其他模块写入所属表。

| 模块 / FR | 实体、关键字段与约束 | 查询索引 / 消费方 |
|---|---|---|
| CP08 / FR14 | principal(id, external_subject varchar(256), kind varchar(16), status varchar(24))；membership(principal_id, organization_id, valid_from, valid_until?)；resource_grant(resource_id, subject_id, action varchar(64), purpose varchar(128), policy_version bigint) | unique(identity_provider,external_subject)；主体/资源/动作索引；全部资源服务 |
| CP05 / FR11 | project(id,name varchar(200),owner_id)；application(id,project_id)；application_revision(definition,workflow_revision_ref uuid?)；asset_revision(asset_id,revision bigint,kind varchar(32),schema_version varchar(32),content_ref uuid)；release_manifest(id,application_id,dependency_digest char(64),approved_evaluation_id uuid)；release_pointer(application_id,environment_id,manifest_id) | unique(asset_id,revision)、unique(application_id,environment_id)；工作流引用使用环境、组织与资产修订复合外键；接入及发布 |
| CP06 / FR12 | run、step、step_attempt、job、wait_object、outbox、inbox；DDL见下文；wait_object含kind、object_id、parameter_hash、expires_at、decision_ref? | 状态/期限、Run/步骤、消费者/事件唯一索引；运行与所有页面 |
| CP01 / FR07 | model_config(id,provider varchar(100),model_version varchar(200),region varchar(100),credential_ref uuid,status varchar(24),pricing_version uuid)；model_call、usage_record、budget_scope、reservation | 模型状态、call_id、request_id、历史发起人/时间；CP07核对 |
| CP03 / FR09 | tool_version(tool_id,version,input_schema_ref uuid,output_schema_ref uuid,endpoint_ref uuid,side_effect varchar(24),timeout_ms int)；action_intent、action_receipt(action_id,source_event_id varchar(256),source_version varchar(256),source_state varchar(256),received_at timestamptz,payload_ref uuid) | 工具版本唯一；同范围和动作内源事件唯一；原业务键查询；回执保存接收时的来源状态 |
| CP04/12/13 / FR10/28/29 | source_connection(id,credential_ref uuid,read_scope_ref uuid)；sync_checkpoint(connection_id,partition_key varchar(256),cursor_ref uuid)；data_product(id,source_id,watermark timestamptz,quality_state varchar(24))；semantic_definition(id,unit,formula_ref uuid)；business_object(id,source_id,external_id)；object_relation；rule_version；action_definition | unique(source_id,external_id)；水位、关系起终点、规则消费者；经营和库存 |
| CP02/09 / FR08/15 | source_registry、document_version、knowledge_submission、review_decision、active_knowledge、chunk、index_manifest、lineage_edge、deletion_tombstone | 来源/版本、提交快照、有效清单、chunk定位及派生关系；知识、文件理解 |
| CP14 / FR03—06/17—25/30 | business_case(id,authority varchar(24),external_case_id?,owner_id,status varchar(32),completion_rule_id uuid)；work_item(case_id,required bool,result_ref?)；handoff(case_id,sender_id,receiver_id,received_at?,decision_ref?)；case_run(case_id,run_id) | 外部权威唯一键；责任人/状态/期限；业务接收和本人任务 |
| CP11 / FR26/27 | opportunity(id,domain varchar(64),source_ref uuid)；use_case(id,opportunity_id,owner_id)；readiness_revision(use_case_id,revision,evidence_ref uuid,decision varchar(24)) | 领域/负责人/当前版本；准入及路线维护 |
| CP15 / FR31 | skill_package、context_profile、artifact_version(artifact_id,version,object_ref uuid,source_run_id uuid)、delivery_receipt(artifact_id,receiver_id,status varchar(24),received_at?) | 资产版本/消费者、成果/接收人；发布与交付 |
| CP07 / FR13 | evaluation_run(id,dataset_version uuid,evaluator_version uuid,manifest_id uuid,status varchar(24))；evaluation_result(run_id,sample_id,metric varchar(64),score numeric?,reason_ref uuid)；audit_event；integrity_check；usage_correction；incident | 固定样本唯一、call_id更正版本唯一、trace_id与事件水位；治理 |
| CP16/17 / FR32/33 | acceptance_scope(id,version,approved_by)；acceptance_item(scope_id,item_id,required bool,result varchar(32),evidence_ref?)；handover；adoption_event；value_record(task_cohort_id uuid,cost_ref uuid,finance_decision_ref?) | 固定验收项、任务队列/观察窗口；接收及财务 |
| CP18/19/20/21/23 / FR34—37/39 | device、desktop_session、context_grant、execution_lease、device_command、capture_record、guidance_step、endpoint_certification、client_release、install_receipt | 设备/员工/OS会话、action_id唯一、租约期限、认证组合；端云执行 |
| CP22 / FR38 | schedule(id,owner_id,timezone varchar(64),rule_ref uuid,version,status)；schedule_occurrence(schedule_id,schedule_version,scheduled_at,run_id?,disposition)；personal_memory(id,owner_id,source_ref uuid,purpose,expires_at?)；notification(id,receiver_id,channel,delivery_status,receipt_ref?) | unique(schedule_id,schedule_version,scheduled_at)；本人/状态；运行与提醒 |
| CP10 / FR16/23 | forecast_profile(id,status)、forecast_run(id,profile_version,data_snapshot,baseline_ref,constraint_ref,result_ref) | 当前INACTIVE；获准后读有效数据，结果交业务确认，不创建交易 |

FR01/02/19使用知识、确定性指标、课程及任务证据；供应商、订单、会员、召回、随访和处方使用原系统对象引用加各自Case/Artifact，不复制原系统交易权威。领域扩展字段由对应Schema定义，并引用稳定业务对象和来源版本。

`data.source_connection` 将可展示的来源标识 `source_id` 与稳定 `resource_id uuid` 分别保存。环境、组织及两个来源标识由同一记录固定，来源配置和检查点继续沿用原关联。动作定义使用该来源的 `resource_id`。早期命令回执在回读时附加同范围来源的稳定编号，原回执记录继续保存。

FR06 的 `fulfillment_event.occurred_at` 保存来源事件发生时点，`recorded_at` 保存平台登记时点。新事件的登记时点由数据库生成，历史记录未知的登记时点保留 NULL。时间线先保留历史记录的来源顺序，再按平台登记顺序显示新事件。履约当前状态继续以来源版本决定，迟到事件保留原发生时点和应用判定。

FR12 的 `runtime.cron_schedule` 按环境、组织、触发器和修订保存发布摘要、Cron、时区和持久调度时点。`runtime.cron_occurrence` 保存同一发布的唯一计划 UTC 时点、启动窗口、处置及关联 Run。触发发生记录不可修改，`CREATED` 必须关联同环境与组织的原 Run。成功的发生记录编号同时用作 `runtime.trigger_event` 的事件编号，关联受控输入模板及事件内容。F08 读取可见来源 Run 固定修订的调度时点和最近触发处置。

FR11 的 `catalog.project` 和 `catalog.application` 按环境、组织和资源编号维护当前草稿版本，应用通过复合外键关联原项目。`catalog.project_revision` 和 `catalog.application_revision` 保存不可变名称、负责人、配置、建立者及登记时点。版本指针必须引用同一资源的修订，`catalog.command` 按执行主体、操作和幂等键登记原修订与请求摘要。目录从首读时点可见的固化修订读取，资源权限和项目归属使用当前信息核对。

## 2. 真实数据寻源与采集矩阵

| 来源 | 当前许可及实际范围 | 采集与版本 | 质量、更新与责任 |
|---|---|---|---|
| [项目HLD](HLD.md) | 用户已授权项目设计处理；不声明公开分发许可 | 本地UTF-8 Markdown；SHA-256；本次样本引用两段真实原文 | S004维护，文件变更触发重新校验；仅验证文档引用数据格式 |
| [PRD及页面映射](prd-prototype-map.csv) | 项目设计依据；原型业务数值不作为真实交易 | Markdown/CSV，使用成熟解析库，记录版本与摘要 | 需求维护者；逐FR、页面、角色和源路径核对 |
| 企业制度、培训与岗位资料 | UNKNOWN，需内容所有者授权 | 获准文件/API，保存原件、发布者和生效期 | 内容负责人；变更事件或批准周期，发布前审核 |
| ERP/POS/WMS/CRM/OA与BI | UNKNOWN，按HLD-U02登记读范围和用途 | 优先正式API/CDC；游标、源版本、业务日、单位和水位 | 源系统负责人；PRD NFR03时效和实时提交前复核 |
| 药学、供应商、随访与处方材料 | UNKNOWN，专业用途、许可和保留依据必要 | 获准原件及源对象；不自动抓取患者资料或商业指南 | 专业责任人逐字段复核；原文和专业判断分别保存 |
| HR/IAM、设备与原生回执 | UNKNOWN，企业联调后取得 | 身份事件、签名设备消息、OS会话和原动作编号 | 身份/终端负责人；换班撤权即时处理 |
| 模型响应、usage及账单 | UNKNOWN，供应商及服务条款未确认 | CP01出站记录及实际原生响应，保留计价版本 | 模型/预算负责人；逐请求及账期核对 |

本次不新增医学语料采集。真实企业Golden Set、复杂PDF与实际格式噪声样本保持BLOCKED，原因分别为数据和许可未提供。已交付本地真实设计资料样本，不能用其证明医学、经营或桌面质量。

## 3. 数据清洗与加工流水线

```mermaid
flowchart LR
    S["获准来源与原件"] --> G["许可、用途、类型、大小检查"]
    G --> V["版本及内容摘要"]
    V --> P["成熟解析器与敏感检测"]
    P --> R["必要字段与原文复核"]
    R --> C["标题、表格及语义分块"]
    C --> M["元数据与关系权威"]
    C --> I["全文、向量及关系投影"]
    I --> Q["召回、引用、权限验证"]
    Q --> A["原子发布可消费清单"]
    G --> E["明确错误与隔离记录"]
    P --> E
    Q --> E
```

| 阶段 | 输入→输出与幂等键 | 失败及重放规则 |
|---|---|---|
| 接收 | source_id+source_version+sha256→原件引用；同来源版本重复返回原记录 | 未授权/不支持格式拒绝；不创建可发布版本 |
| 探查 | 原件→媒体类型、大小、页数、加密状态 | 类型与内容不符、加密无法读取或展开超限时隔离 |
| 解析 | 原件+parser_version→块、表格、坐标、页码 | 错误明确标记Failed；不使用另一解析结果伪装本次成功 |
| 保护 | 块+masking_policy_version→受控正文及独立映射 | 正则、NER与必要人工复核联合检查；无法判断时阻止外部模型发送 |
| 标准化 | 块→Unicode规范化文本、单位与源值并存 | 不改变药品数量/单位/日期等关键含义；保留原文定位 |
| 去重与分块 | doc_version+parser_version+chunker_version+locator→chunk_id | 相同正文但权限/版本不同不合并授权；版本内稳定ID |
| 富化 | chunk+已发布Profile→实体候选/嵌入/重排依据 | 所有模型调用经CP01；模型提取关系先存候选，审核后发布 |
| 构建与发布 | index_manifest+chunk集合→可消费版本 | 部分构建失败不修改有效清单；不能启用已撤权旧版本 |
| 删除 | source/resource+deletion_version→清理作业及逐消费者回执 | 先阻止消费；原件、派生、记忆、缓存、导出与备份恢复分别核查 |

复杂PDF解析采用隔离的MinerU处理路径，输出layout、表格与公式及原文位置，必须校验页序、行列和单元格归属。精确版本、模型权重及部署许可未确认，发布前固定制品摘要并完成真实复杂资料验证。当前官方仓库说明其许可含附加条件，不能直接视为无条件Apache许可；本轮未安装或调用MinerU。[MinerU官方仓库](https://github.com/opendatalab/MinerU)

Markdown使用MarkdownIt，CSV使用标准csv库，Office/PDF使用成熟解析库。脱敏结果不宣称自动达到全部隐私零残留；采集、脱敏、外部发送及长期保存分别记录许可。解析进程没有源交易写凭证。

文本 PDF 的导入矩阵使用 pypdf 读取原件，记录页码及该页提取文本的行号。字段名称、位置和提取值在复核时与导入记录核对，审核值和依据独立保存。K03 对不同位置的同名字段分别提交复核值。

### 3.1 组件输入、规范正文及派生数据

HLD OSS03、OSS04、OSS05、OSS07、OSS10分别关联正文编辑、源码编辑、分词、隔离运行及复杂PDF解析。Quill Delta与经过成熟sanitizer处理的规范正文共同绑定同一不可变修订，保留编辑组件版本、转换规则版本和正文摘要。正文转换及Markdown解析使用成熟库，禁止自行编写格式解析器。审核、索引和引用使用该修订的规范正文；Delta仅供编辑重建。转换前后需要核查标题、列表、链接、表格及中文字符，无法保证语义往返时拒绝发布。CodeMirror保存原始UTF-8源文、语言及Schema版本，编辑器高亮和诊断不改变源文，也不证明服务端校验通过。

MinerU输出layout、表格、页码和坐标，按第6节转换为ContextReference的原件位置，保留parser版本、模型及处理Profile、输入摘要和输出摘要。模型化解析经CP01登记每次调用，隔离Worker仅取得当前任务获准原件和结果写入位置。CPU、GPU、Office渲染及浏览器程序分别使用认证的执行Profile；gVisor兼容性不能从其中一种程序推导至其他程序。模型权重与依赖许可、真实复杂资料及页序/单元格/坐标验收未满足时，复杂PDF能力保持待验证。许可采用条件统一见HLD OSS10及其官方来源。

LangGraph的图输入和输出引用现有Step不可变结果、manifest与当前范围；持久存储由runtime模块维护。UI-TARS的截屏、模型原始输出、动作提案和执行回执使用获准资源引用及各自保留规则，普通Trace只记录标识和状态。OpenTelemetry导出的Trace及指标属于可观测派生记录，审计与费用由原事务记录提供。本文不建立组件私有的业务事实来源。

发布manifest的组件依赖元数据需要表达包版本/commit、镜像digest、词典/模型/转换规则摘要、许可证及NOTICE、平台与Schema兼容范围，明确配置产出人和读取者。公共字段由C02在既有资产及发布Schema中统一登记后生成DTO和前端类型，本轮设计文字不作为新增接口字段。配置不可变，停用和撤权沿原资源规则传播；旧组件版本结果保留来源，后续使用重新检查当前权限。

## 4. 四类存储、Schema与分块

### 4.1 关系事务及核心DDL

以下SQL为PostgreSQL设计定义，未对生产数据库执行。环境/组织复合引用防止跨范围关联；实际业务服务角色、RLS与迁移执行归S005-2/S011。

```sql
CREATE SCHEMA runtime;
CREATE TABLE runtime.run (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  run_id uuid NOT NULL,
  initiator_id uuid NOT NULL,
  executor_id uuid NOT NULL,
  application_id uuid NOT NULL,
  manifest_id uuid NOT NULL,
  client_key varchar(128) NOT NULL,
  request_hash char(64) NOT NULL,
  status varchar(24) NOT NULL CHECK (status IN
    ('Created','Running','WaitingHuman','WaitingDevice','Unknown',
     'Succeeded','Failed','Rejected','Expired','Cancelled')),
  version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
  deadline_at timestamptz NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  PRIMARY KEY (environment_id, organization_id, run_id),
  UNIQUE (environment_id, organization_id, initiator_id, application_id, client_key)
);
CREATE INDEX run_owner_time ON runtime.run
  (environment_id, organization_id, initiator_id, created_at DESC, run_id);
CREATE TABLE runtime.step (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  run_id uuid NOT NULL,
  step_id uuid NOT NULL,
  node_key varchar(128) NOT NULL,
  activation_no integer NOT NULL CHECK (activation_no >= 0),
  status varchar(24) NOT NULL CHECK (status IN
    ('Ready','Running','Waiting','Succeeded','Failed','Skipped','Cancelled')),
  result_ref uuid,
  version bigint NOT NULL DEFAULT 1 CHECK (version > 0),
  PRIMARY KEY (environment_id, organization_id, step_id),
  UNIQUE (environment_id, organization_id, run_id, node_key, activation_no),
  FOREIGN KEY (environment_id, organization_id, run_id)
    REFERENCES runtime.run (environment_id, organization_id, run_id)
);
CREATE TABLE runtime.job (
  job_id uuid PRIMARY KEY,
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  step_id uuid NOT NULL,
  queue varchar(32) NOT NULL,
  available_at timestamptz NOT NULL,
  lease_owner uuid,
  lease_until timestamptz,
  fence bigint NOT NULL DEFAULT 0,
  status varchar(24) NOT NULL CHECK (status IN
    ('Ready','Leased','Completed','Failed','Cancelled')),
  UNIQUE (environment_id, organization_id, step_id, queue),
  FOREIGN KEY (environment_id, organization_id, step_id)
    REFERENCES runtime.step (environment_id, organization_id, step_id)
);
CREATE INDEX job_ready ON runtime.job (queue, available_at, job_id)
  WHERE status = 'Ready';
CREATE INDEX job_lease ON runtime.job (lease_until) WHERE status = 'Leased';
CREATE TABLE runtime.outbox (
  event_id uuid PRIMARY KEY,
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  aggregate_id uuid NOT NULL,
  aggregate_version bigint NOT NULL,
  event_type varchar(100) NOT NULL,
  schema_version varchar(32) NOT NULL,
  payload_ref uuid NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  delivered_at timestamptz,
  UNIQUE (environment_id, organization_id, aggregate_id, aggregate_version, event_type)
);
CREATE TABLE runtime.inbox (
  consumer varchar(100) NOT NULL,
  event_id uuid NOT NULL,
  processed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (consumer, event_id)
);
CREATE SCHEMA knowledge;
CREATE TABLE knowledge.document_version (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  doc_id uuid NOT NULL,
  doc_version bigint NOT NULL CHECK (doc_version > 0),
  source_id uuid NOT NULL,
  source_version varchar(256) NOT NULL,
  original_object_ref uuid NOT NULL,
  checksum char(64) NOT NULL,
  license_ref uuid NOT NULL,
  retention_policy_id uuid NOT NULL,
  acl_version bigint NOT NULL,
  status varchar(24) NOT NULL CHECK (status IN
    ('Draft','Submitted','Approved','Indexing','Published','Rejected','Revoked','Deleted','Failed')),
  valid_from timestamptz,
  valid_until timestamptz,
  PRIMARY KEY (environment_id, organization_id, doc_id, doc_version),
  UNIQUE (environment_id, organization_id, source_id, source_version, checksum)
);
CREATE TABLE knowledge.chunk (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  chunk_id uuid NOT NULL,
  doc_id uuid NOT NULL,
  doc_version bigint NOT NULL,
  ordinal integer NOT NULL CHECK (ordinal >= 0),
  section_path text[] NOT NULL,
  locator jsonb NOT NULL,
  text_ref uuid NOT NULL,
  checksum char(64) NOT NULL,
  parser_version varchar(100) NOT NULL,
  chunker_version varchar(100) NOT NULL,
  PRIMARY KEY (environment_id, organization_id, chunk_id),
  UNIQUE (environment_id, organization_id, doc_id, doc_version, chunker_version, ordinal),
  FOREIGN KEY (environment_id, organization_id, doc_id, doc_version)
    REFERENCES knowledge.document_version (environment_id, organization_id, doc_id, doc_version)
);
CREATE TABLE knowledge.object_relation (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  relation_id uuid NOT NULL,
  subject_id uuid NOT NULL,
  predicate varchar(100) NOT NULL,
  object_id uuid NOT NULL,
  evidence_chunk_id uuid NOT NULL,
  version bigint NOT NULL,
  valid_from timestamptz NOT NULL,
  valid_until timestamptz,
  PRIMARY KEY (environment_id, organization_id, relation_id, version),
  CHECK (valid_until IS NULL OR valid_until > valid_from),
  FOREIGN KEY (environment_id, organization_id, evidence_chunk_id)
    REFERENCES knowledge.chunk (environment_id, organization_id, chunk_id)
);
CREATE INDEX relation_subject ON knowledge.object_relation
  (environment_id, organization_id, subject_id, predicate);
CREATE INDEX relation_object ON knowledge.object_relation
  (environment_id, organization_id, object_id, predicate);
```

Run状态转换使用PRD第5.2节全部28条守卫；SQL枚举约束仅约束值域，无法替代业务状态机。job重领更新同一记录及fence，step_attempt单独追加记录每次执行尝试。外部重发资格由ModelCall/ActionIntent判定，不能由attempt编号推导。

runtime.result保存不可变步骤投影和节点受控输出。步骤投影使用resource_type=step和StepResult Schema，节点JSON输出使用内部resource_type=step_output，object_id固定为所属step_id，保存完整环境、组织及run_id。两类记录分别维护version，唯一资源版本范围包含resource_type。runtime.step.result_ref及StepResult.result_ref引用节点输出，事件和快照的步骤引用指向StepResult投影。输出记录绑定发布依赖中的schema_id和schema_version，当前Run与资源权限在读取时复验。原记录和原引用保持不可变，新增内部类型通过前向迁移扩展允许值。

`runtime.workflow_tool_observation` 按环境、组织、登记观察的 Run、Step 和模型轮次保存 Agent 工具观察。记录包含独立观察编号、发起提案的 `call_id`、工具编号、经校验的参数和源回执。Step 和 ModelCall 各自使用完整环境和组织外键。同环境和组织的单次模型调用只登记一条工具观察。运行角色仅可登记与读取，模型角色无法读取该表。恢复或关联继续时，按经过核验的 `call_id` 读取原观察，比较原轮次、工具及提案参数，并复验当前授权。

`runtime.workflow_session_variables` 以环境、组织、应用、会话、原发起人、原执行人和用途作为联合主键，保存已提交的变量对象、递增会话版本、创建人和时点。首次成功赋值从版本 1 开始。`runtime.workflow_session_snapshot` 以环境、组织与原 Run 为联合外键，保存运行读取的变量及会话版本。快照中的版本 0 表示开始执行时会话尚无已提交值。运行角色可以读取和登记这两张表，仅更新值、当前版本及更新时点。两张表均启用强制行级访问规则，模型角色没有读取权限。

`personal.notification_export` 以环境、组织和导出编号标识一次导出。原请求键在同一员工和会话范围版本内唯一。记录关联原会话主体及同一 Run、Step、Job。`personal.notification_export_item` 保存当时的通知版本和可导出字段，并以复合外键核对原接收人。封存后禁止增删快照条目。就绪记录只可引用同一 Run 的结果及其摘要。两张表均使用强制 RLS，通知运行角色可登记快照并更新受控结果状态。

### 4.2 向量与分块

检索实例的`chunk_projection`保存environment_id、organization_id、chunk_id、doc_id、doc_version、index_manifest_id、acl_version、source_ref、section_path、locator和lexemes tsvector。`embedding`保存chunk_id、embedding_profile_id、dimension integer、vector及模型/处理摘要；同一Profile固定维度、距离与归一化策略，禁止不同表示空间混合查询。向量维度当前UNKNOWN，真实服务验证前不得写入任意维度的演示向量。

语义分块以标题、列表、表格和完整条款边界为准，实验候选为400/800/1200 Token、重叠0/80/150 Token；这些仅为评估配置，不构成生产参数。完整短表格单独保存，长表格按行组保留表头和原单元格位置，跨页表格保存源页映射。字符、Token和原文位置分别记录。

HNSW用于已验证Profile的向量索引；环境/组织和有效manifest建立B-tree索引，全文使用GIN。pgvector近似索引上的过滤可能在扫描后执行，因此SQL范围条件不等于召回数量保证；启用有界iterative scan或在已发布Profile中明确使用精确检索，并测量过滤后Recall@K和耗时。不得因候选不足扩大权限范围。[pgvector官方说明](https://github.com/pgvector/pgvector)

### 4.3 关键词职责

中文采用HLD OSS05的jieba及企业审核词典，写入tsvector；索引与查询使用同一包版本、词典摘要、搜索模式、停用词及规范化Profile。药品名、批号、单位、SKU和业务编号增加规范化精确匹配列。词典发布者为内容/数据负责人，检索Worker在固定index_manifest中读取，查询使用对应版本；词典变化构建新索引清单并验证中文召回后切换，旧清单按当前ACL及保留规则处理。分词结果仅用于检索，引用码点位置仍对应原件规范正文。PostgreSQL全文排名使用`ts_rank_cd`，本设计不把该分数称为BM25。词法相关性和向量相似度仅供候选排序，不能表示答案可信概率。

### 4.4 关系图职责

对象关系保存subject_id、predicate、object_id、有效区间、版本和evidence_chunk_id，业务对象事实仍来自源系统。递归CTE在已授权关系子集上查询，默认最大深度2为PROPOSED参数；记录访问节点集合防止循环，并限制候选数量。每个路径节点及每条关系均复验权限和有效期。Cypher不适用：当前HLD使用关系表与SQL，未选择Neo4j。疾病或药物关系必须有获准专业证据，模型推断只保存候选，不能直接成为专业规则。

### 4.5 索引、分区与迁移

| 查询 | 索引与一致性 | 迁移及验证 |
|---|---|---|
| 本人运行分页 | environment/organization/initiator/created_at/run_id；游标分页 | 逐键比较身份、状态、时间，回读API确认排序 |
| 可领取任务 | Ready部分索引；短事务行锁 | 备份Job/Step，保留fence；不能用迁移触发业务重放 |
| 费用明细 | 环境/组织/发起人/调用时间及call_id | 金额逐项Decimal核对、历史组织及更正链保持 |
| 引用回查 | chunk主键、复合文档版本外键 | 原件checksum、locator、ACL及派生映射逐项核验 |
| 审计与事件 | 时间分区，分区外单独保存全局唯一去重键 | 删除分区前完成保留/核查；唯一性不能只在各分区内成立 |
| Embedding变更 | 每Profile独立索引manifest | 全量重建新表示空间、真实Golden Set验证后原子切换 |

迁移按新增兼容结构→处理获准数据→校验主键/外键/摘要/金额/权限→业务接口回读→切换消费者→保留批准恢复窗口→清理旧结构执行。失败保留当前有效版本与错误，不自动恢复已失效内容。备份恢复先应用当前授权及deletion_tombstone。实际规模未知，当前不分库分片；EXPLAIN ANALYZE必须基于获准真实数据，查询计划和性能检查均NOT_RUN。

## 5. 混合检索与关系融合

```mermaid
graph TD
    Q["查询、主体、用途与manifest"] --> A["当前授权及有效知识清单"]
    A --> D["Dense：已验证Embedding Profile"]
    A --> L["关键词及精确业务词"]
    A --> G["已发布关系的有界遍历"]
    D --> F["按chunk_id及版本去重并RRF融合"]
    L --> F
    G --> F
    F --> R["按Profile启用重排"]
    R --> C["复验权限、引用和必要证据"]
    C --> O["ContextReference交Agent"]
    C --> E["证据不足或权限失效，停止相关结论"]
```

检索请求由后端建立可信scope，模型仅提供query与获准resource_ids。各路候选上限与总预算来自RetrievalProfile；实验候选Dense 15、词法10、关系深度2、RRF常数60均标为PROPOSED。RRF对实际出现的排名计算`sum(weight/(k+rank))`，权重和候选上限固定版本，空结果不补造文档。检索分支是预先声明的能力链，必要分支失败直接报告失败，不自动改变检索方式。

重排通过CP01调用获准模型，保留原生score和model_version，不把score映射为置信概率。必要证据覆盖、引用有效性与专业复核独立判定。最终上下文只消费下节ContextReference；图关系引用必须追溯具体原文，查询端不返回未经授权的关系名称或计数。

## 6. 数据集与共享Schema交付

[共享Schema](lld/shared.schema.json)维护`RunState`、`ContextReference`、`CreateRunRequest`、`RunView`、`StreamEvent`与`ErrorEnvelope`。后端、Agent、前端都引用这些定义；接口字段统一snake_case，前端不重复发明引用类型。

`ContextReference`必含environment_id、organization_id、reference_id、doc_id、doc_version、chunk_id、source_ref、section_path、locator、content_hash、acl_version、excerpt、retrieved_at、score。locator区分页码/坐标和文本字符范围，text_start/text_end为指定文档版本规范化正文的Unicode码点左闭右开区间；必须满足0≤text_start<text_end≤正文码点数。PDF bbox顺序为[x_min,y_min,x_max,y_max]，以页面左上角为原点，按宽高归一化，要求x_min<x_max、y_min<y_max且page不超过原件页数。规范化规则随parser_version固定，禁止浏览器按UTF-16下标直接截取；前端使用服务端定位片段和原件访问入口。

JSON Schema验证基础类型和数值范围，解析完成、引用持久化及readReference分别执行上述跨字段/原件语义校验；失败返回422 REFERENCE_LOCATOR_INVALID并阻止采用该引用。content_hash计算该版本规范化chunk正文的UTF-8 SHA-256，原文件摘要由document_version单独维护。score允许null，不表示事实正确率；访问来源时再次授权。

RunSnapshot、ResourcePointer、MessageResult与RunInput同样由共享Schema维护。Run事件水位、消息累计正文和资源版本以同一持久投影生成，读取过程遵循[后端第4.3节](LLD-BACK.md#43-sse与事件身份)。BusinessState的来源条件及ModelCall到RunView的计量映射由后端第4.1节维护；费用、业务和执行状态各自保留当前事实。

[真实本地样本](lld/sample_dataset.json)摘录HLD原文，字段许可说明限定本次项目设计处理。[样本Schema](lld/sample.schema.json)用于格式校验。样本没有Embedding、模型响应、患者信息或业务交易，不将其记为企业Golden Set。导入验证读取实际样本、源文件与摘要，使用SQLite真实写入并重新读取本地验证副本；该证据只证明文件处理与引用一致，PostgreSQL、向量和企业业务联调保持NOT_RUN。

### 6.1 生产Golden Set规范

每条真实任务需有sample_id、source_ref、license_ref、source_version、input_ref、expected_evidence_ids、expected_business_rule、actor_scope、risk_class、annotator_id、reviewer_id、evaluation_version。按知识、经营、库存、专业、桌面与权限边界分层；异常样本来自实际获准失败或真实格式问题，不人为伪造内容。训练/调参集合和独立验收集合按来源及时间隔离，去重时检查同文不同版本泄漏。固定分母包含拒答、失败、证据不足和未执行。

评估输入使用 `EVALUATION_SAMPLE_INPUT` 受控正文保存，引用当前项目、来源及版本、许可和保留政策。`EVALUATION_SAMPLE_SET` 保存原 `GoldenTaskSample` 全集及用途、范围、时间分组和防泄漏检查引用。每个样本的 `input_ref` 固定原正文编号，样本编号在同一集合中唯一。读取复验项目和原件访问授权、当前来源、许可、保留政策及 ACL。评估集通过 `source_set_ref` 标识原集合资产修订，其发布依赖固定同一资产编号及修订，两个版本的项目、用途和政策引用必须一致。

`catalog.application_submission` 分配当前环境和组织内唯一的 `evaluation_manifest_id`，对应提交时的应用修订。`quality.evaluation` 固定评估请求、Run、Step、Job、配置快照、依赖摘要和完整的样本列表。评估记录与原应用提审、原 Job 通过完整范围及复合外键关联。快照 `original_denominator` 来自原集合长度。

`EVALUATION_SCHEMA_RULE` 固定同一项目中每个样本的 Schema 校验预期。`quality.evaluation_result` 以环境、组织及评估编号唯一保存报告、逐项观察和 Runtime 回执编号。报告保留原分母、必需项、通过门槛、完成时点和独立服务委托。观察保存实际有效性、问题路径及校验关键字。普通 Runtime 成果仅保存评估编号和报告摘要，报告及观察由质量服务复核后读取。样本页游标签名绑定初始或已完成快照及当前筛选条件。

`EVALUATION_WORKFLOW_RULE` 固定每条样本的预期 JSON 对象。工作流评估的依赖快照同时保存候选工作流修订及摘要、两份 Schema 摘要、规则摘要和逐项输入摘要。观察关联原评估的子 Run、子 Run 终态及原结果编号，保存预期与实际输出摘要。子 Run 的步骤及最终正文保留在 Runtime，质量回执按同一环境、组织、父 Run 和候选标识复验对应结果。

`catalog.application_review` 保存候选修订关联的签核决定、员工、说明、评估及原结果回执。按环境、组织、应用和修订唯一，按环境、组织、签核员工和请求键校验重提。记录提交后保持不可修改。目录角色只读取签核表，签核事务使用可同时复核质量证据的受限运行角色。

`catalog.release_manifest` 固定原应用修订、配置正文与摘要、依赖及其摘要、批准评估与签核、发布员工和时点。按环境、组织、应用及修订唯一。`catalog.release_pointer` 按同一范围、应用及递增版本追加记录，以最新有效记录定位当前发布，目录分页以首读时点选择指针。两表通过完整范围与应用外键绑定，并与发布状态在同一事务写入。目录角色具有读取权限。

Runtime 从 `catalog.lock_launch_release` 核查当前发布，按环境、组织、应用和清单编号绑定原评估的配置与依赖。准入将原指针的 `manifest_id` 保存为 Run 的发布编号，并在 `published_workflow` 保存固定工作流及输入输出 Schema 摘要。执行读取同一 Run 的节点及 Job，写入原 Step 的持久结果。已有 Run 的同键读取继续绑定原清单和原执行主体。

## 7. 数据质量与验收

| 检查 | 断言 / 消费方 | 当前证据状态 |
|---|---|---|
| DATA-01来源与许可 | 所有生产资料具备来源、用途、版本、许可及保留策略 | 本地设计样本可检查；企业资料BLOCKED |
| DATA-02类型与引用 | JSON Schema、DDL语法、引用字段跨层一致 | 本轮静态检查，见[验证记录](LLD验证记录.md) |
| DATA-03样本导入 | 源文匹配、checksum一致、真实写入后回读内容一致 | 本轮本地验证；生产存储NOT_RUN |
| DATA-04权限与删除 | 当前ACL前后复验、跨组织拒绝、来源删除传播全部消费者 | NOT_RUN，HLD-U01/U04 |
| DATA-05质量与召回 | Recall@K、引用位置、表格行列、数值单位、证据覆盖及拒答 | NOT_RUN，HLD-U03/U06 |
| DATA-06同步与迁移 | 水位、源版本、逐键金额/内容一致，补录不触发交易 | NOT_RUN，HLD-U02 |
| DATA-07隐私与解析 | 真实敏感样本及复杂PDF按许可检查，关键字段人工复核 | BLOCKED，真实样本及MinerU制品/许可未确认 |
| DATA-08组件数据消费 | Quill正文及CodeMirror源码保存重读、中文词典同版本召回、MinerU坐标语义、组件元数据和来源撤权传播 | NOT_RUN，OSS03/04/05/07/10按固定制品与全部消费者验证 |

数据质量规则包含rule_id、scope、expression_ref、threshold_source、severity、owner、action、evidence_ref。许可/身份/来源错误阻止处理；关键单位或表格无法确认转责任岗位；非关键展示问题保留标记。规则登记和规则实际运行分别验收。S007按数据、接口、Agent、页面消费者建立任务，S009从合法输入一直验证到业务采用。
