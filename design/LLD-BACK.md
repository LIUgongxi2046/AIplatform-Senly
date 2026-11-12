# Senly / HeySenly 后端详细设计（LLD-BACK）

版本1.0.0；2026-11-10；DESIGN / CREATED / PROPOSED。依据[PRD](PRD.md)、[HLD](HLD.md)、[数据设计](LLD-DATA.md)及v10页面映射。Python/FastAPI/Pydantic/SQLAlchemy/Alembic为设计基线；当前仓库未提供正式后端服务，本文接口属于目标规范，业务联调NOT_RUN。

## 1. 上游资产与服务责任

管理API、运行API、模型出口、调度Worker、加工Worker、连接器及设备通道共用领域模块，分别部署进程和凭证。入口采用企业TLS反向代理，BFF职责放在管理/运行API适配层。领域模块禁止通过其他模块Repository写数据。

| 模块接口 | 主责FR / 页面 | 产出与实际消费者 |
|---|---|---|
| identity、access | FR14；G/L/X、M12、T14 | 当前主体、资源授权、凭证引用；所有读取和执行 |
| catalog、release | FR11/31；A/D/F/S | 项目、配置版本、manifest和发布指针；Run接入 |
| runtime、personal | FR12/38；R/W/H | Run、Step、等待、计划、记忆、通知；员工/Agent/终端 |
| model_gateway、metering | FR07/13；M/U/V | ModelCall、usage、原子预占；执行和独立核对 |
| knowledge、parsing | FR01/08/15/17/19；K/W/P/O | 原文、解析、审核、索引和引用；任务和专业岗位 |
| integration、semantic、data | FR02—06/09/10/16/18/20—25/28/29；E/I/N/T/C/Q/P | 确定性查询、动作、源回执；业务事项与执行 |
| delivery、cases | FR26/27/30/32/33；B/C/W | 用例、就绪、事项、逐项验收、接收及价值；责任岗位 |
| desktop、fleet | FR34—39；Y/Z | 当前设备会话、授权、命令、指导及安装回执；本地服务 |

服务启动验证数据库迁移版本、Schema注册表、必要密钥引用、环境身份、模型/工具登记和网络限制。缺少必要配置立即启动失败，不提供演示响应。`/health/live`仅表示进程存活；`/health/ready`检查必要存储及配置；业务可用性按能力探测独立统计。

## 2. 安全、输入与并发

### 2.1 身份与请求边界

Web使用企业OIDC登录后的同源HttpOnly/Secure会话Cookie，写接口校验CSRF与Origin；渠道和设备使用短期受众受限令牌。每次请求解析issuer、audience、期限和当前主体，服务身份需显式委托范围。组织/环境切换必须经过服务端授权，客户端字段只作为选择输入。

Pydantic模型禁止未知字段，校验字符串长度、枚举、UUID、期限、数值和文件规模。统一请求正文上限建议2 MiB，文件通过独立上传会话进入对象存储；原文件大小/页数上限按已发布来源策略配置，缺失即拒绝上传。HTML、Markdown和工具输出保持非可信数据身份。

### 2.2 幂等与版本

所有产生状态的POST及写入命令使用`Idempotency-Key`（1—128字符）与请求摘要。作用域为environment_id+organization_id+principal_id+operation_id+key；Run创建额外绑定application_id。相同键和摘要返回原对象及当前可见状态；相同键不同摘要返回409 `IDEMPOTENCY_CONFLICT`。权限在重复请求上仍重新检查。

资源更新使用`If-Match`对应version，缺失返回428、冲突返回409。确认/审批绑定wait_id、对象及参数版本，接口成功后必须GET回读。取消接口幂等：已终态返回当前终态与`changed=false`，不改写结果。原交易唯一业务键跨Run继续有效，不能通过新Idempotency-Key创建同义交易。

事务必须短时完成；网络I/O不在数据库事务内。预算按固定scope_id顺序锁定全部适用预算，避免不同请求相反顺序争用；Row lock或CAS冲突返回明确状态，不以进程内锁协调多个实例。服务异常在请求/Worker边界记录错误，不吞掉错误或改写为成功。

## 3. 存储与事务执行

### 3.1 核心计量和动作DDL

运行、知识、关系DDL由LLD-DATA维护；以下为后端独占的发送和预占结构，与数据语义同源。

```sql
CREATE SCHEMA metering;
CREATE TABLE metering.budget_scope (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  scope_id uuid NOT NULL,
  currency char(3) NOT NULL,
  limit_amount numeric(24,8) NOT NULL CHECK (limit_amount >= 0),
  confirmed_amount numeric(24,8) NOT NULL DEFAULT 0,
  reserved_amount numeric(24,8) NOT NULL DEFAULT 0,
  version bigint NOT NULL DEFAULT 1,
  PRIMARY KEY (environment_id, organization_id, scope_id),
  CHECK (reserved_amount >= 0)
);
CREATE TABLE metering.model_call (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  call_id uuid NOT NULL,
  run_id uuid NOT NULL,
  step_id uuid NOT NULL,
  initiator_id uuid NOT NULL,
  organization_snapshot_ref uuid NOT NULL,
  model_version varchar(200) NOT NULL,
  pricing_version uuid NOT NULL,
  provider_request_id varchar(256),
  send_state varchar(24) NOT NULL CHECK (send_state IN
    ('Prepared','Sending','Sent','NotSent','SendUnknown')),
  usage_state varchar(24) NOT NULL CHECK (usage_state IN
    ('Pending','Known','Unknown','Reconciled')),
  input_units numeric(24,8),
  output_units numeric(24,8),
  native_unit varchar(32) NOT NULL,
  actual_amount numeric(24,8),
  currency char(3) NOT NULL,
  raw_usage_ref uuid,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (environment_id, organization_id, call_id),
  FOREIGN KEY (environment_id, organization_id, run_id)
    REFERENCES runtime.run (environment_id, organization_id, run_id),
  FOREIGN KEY (environment_id, organization_id, step_id)
    REFERENCES runtime.step (environment_id, organization_id, step_id)
);
CREATE INDEX model_call_owner ON metering.model_call
  (environment_id, organization_id, initiator_id, created_at, call_id);
CREATE TABLE metering.reservation (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  call_id uuid NOT NULL,
  scope_id uuid NOT NULL,
  amount numeric(24,8) NOT NULL CHECK (amount >= 0),
  status varchar(24) NOT NULL CHECK (status IN ('Open','Settled','Released')),
  version bigint NOT NULL DEFAULT 1,
  PRIMARY KEY (environment_id, organization_id, call_id, scope_id),
  FOREIGN KEY (environment_id, organization_id, call_id)
    REFERENCES metering.model_call (environment_id, organization_id, call_id),
  FOREIGN KEY (environment_id, organization_id, scope_id)
    REFERENCES metering.budget_scope (environment_id, organization_id, scope_id)
);
CREATE SCHEMA integration;
CREATE TABLE integration.action_intent (
  environment_id uuid NOT NULL,
  organization_id uuid NOT NULL,
  action_id uuid NOT NULL,
  source_system_id uuid NOT NULL,
  business_key varchar(256) NOT NULL,
  run_id uuid NOT NULL,
  step_id uuid NOT NULL,
  definition_version uuid NOT NULL,
  parameter_hash char(64) NOT NULL,
  approval_ref uuid,
  source_request_id varchar(256),
  status varchar(24) NOT NULL CHECK (status IN
    ('Prepared','Dispatching','Accepted','Verified','Rejected','Unknown','NotExecuted')),
  version bigint NOT NULL DEFAULT 1,
  PRIMARY KEY (environment_id, organization_id, action_id),
  UNIQUE (environment_id, organization_id, source_system_id, business_key),
  FOREIGN KEY (environment_id, organization_id, run_id)
    REFERENCES runtime.run (environment_id, organization_id, run_id)
);
```

ModelCall和ActionIntent的step_id必须属于同一run_id，数据库使用下列复合约束，Repository同时按当前范围查询。usage原件和更正采用追加记录，每条更正含call_id、correction_version、reason、evidence_ref和actor_id，unique(call_id,correction_version)。已发生费用超过预占时如实结算并停止新增消耗，不能依赖预算CHECK拒绝保存真实账单。

```sql
ALTER TABLE runtime.step ADD CONSTRAINT step_run_identity
  UNIQUE (environment_id, organization_id, run_id, step_id);
ALTER TABLE metering.model_call ADD CONSTRAINT call_step_run
  FOREIGN KEY (environment_id, organization_id, run_id, step_id)
  REFERENCES runtime.step (environment_id, organization_id, run_id, step_id);
ALTER TABLE integration.action_intent ADD CONSTRAINT action_step_run
  FOREIGN KEY (environment_id, organization_id, run_id, step_id)
  REFERENCES runtime.step (environment_id, organization_id, run_id, step_id);
```

### 3.2 领取、事件及发送边界

```sql
WITH selected AS (
  SELECT job_id FROM runtime.job
  WHERE queue = $1 AND status = 'Ready' AND available_at <= now()
  ORDER BY available_at, job_id
  FOR UPDATE SKIP LOCKED LIMIT $2
)
UPDATE runtime.job j
SET status = 'Leased', lease_owner = $3,
    lease_until = now() + $4::interval, fence = fence + 1
FROM selected s WHERE j.job_id = s.job_id
RETURNING j.*;
```

此查询由受限调度器执行，queue映射到允许环境与资源池；业务查询不得使用跳过锁定记录的语义。Job完成条件更新需匹配lease_owner、fence和有效期限；Step及Run同时匹配version。旧Worker不能提交，已经发出的外部请求继续核查。

发送前将Prepared条件更新为Sending/Dispatching并持久提交；执行资格只有一个拥有者。进程在该记录之后崩溃时，发送边界视为未知，接管者只核查原请求。外部网络请求和本地提交之间不存在原子事务，不以发送标志宣称恰好一次。

Outbox与领域状态同事务，投递至少一次；Inbox消费记录与投影更新同事务。确认丢失允许重新投递同一event_id。事件过期不能删除尚未完成的业务核查或预算责任。

### 3.3 检索与大文件

CP02查询独立检索实例，接口结果返回ContextReference；PostgreSQL事务域保存有效清单、ACL和引用关系。索引不可用返回503 `RETRIEVAL_UNAVAILABLE`，必要证据不足返回422 `INSUFFICIENT_EVIDENCE`。上传先创建UploadSession、写对象并核验checksum，随后创建DocumentVersion及解析Job；未完成对象只进入隔离区域，清理不能删除已引用成果。

## 4. REST、SSE与外部协议

### 4.1 通用规约及Schema

前缀`/api/v1`；JSON UTF-8；时间RFC3339；金额和bigint字符串。分页输入`cursor`、`limit`（1—100，默认20），按稳定排序键签发不透明游标并绑定主体/过滤条件。列表输出`items,next_cursor,as_of`，不保证未经授权的总记录数。成功创建持久任务返回202，普通资源创建201，读取200，无权限403，验证失败422。

[shared.schema.json](lld/shared.schema.json)是核心线格式唯一位置。`CreateRunRequest`不含可伪造initiator_id，服务端补全主体；`RunView`分别包含execution_state、business_state、metering_state、audit_state。业务状态使用authority、object_id、state、version与evidence_refs，不把源系统枚举强制映射成执行状态。

`RunInput`固定携带text、resource_ids、variables，至少存在有效文本、一个资源、一个业务变量或source_event_id。variables必须再通过manifest绑定的input_schema验证，未知变量拒绝；纯空白文本按空内容处理。附件、图像、音频通过已完成上传及安全检查的resource_id提交，读取服务端登记的媒体类型、版本、用途及ContextGrant，不接受客户端提供任意文件地址。source_event_id只引用已验签并持久保存的事件，由获准触发器身份使用，普通员工提交该字段返回403。触发器去重键绑定源事件和触发器版本；定时任务绑定计划版本和计划时点。全部输入受同一正文上限及应用限制约束；没有有效业务输入返回422。

BusinessState.authority为NOT_APPLICABLE时，object_id/state/version均为null、evidence_refs为空、not_applicable_reason非空；其余authority的not_applicable_reason为null。适用业务中尚未取得的对象、状态或版本允许null，并显示“尚未取得”；不得据此认定源业务完成。业务完成必须同时具备权威状态、对象版本及可核查证据。

RunView.metering_state由当前Run及全部子Run的ModelCall和reservation计算。任何usage_state=Unknown或send_state=SendUnknown且尚无确定回执时为Unknown；否则存在Pending、Known、Open预占或尚未证明计量活动已结束时为Pending；计量活动已结束、调用集合非空、全部调用均Reconciled且预占均Settled/Released时为Reconciled。NotApplicable用于计量活动已结束且调用及预占集合均为空的范围。Known表示用量已取得、费用尚未完成核对，映射为Pending；确定未发送的ModelCall也须依据发送证据完成零费用核对。判定顺序Unknown→Pending→Reconciled→NotApplicable；Unknown调用的后续确定回执必须同时更新发送与用量状态。计量变化独立发布usage.updated，不修改Run执行终态。

| operation_id | 方法与路径 | 输入→输出 / 权限 |
|---|---|---|
| getSession | GET `/session` | 当前令牌→principal、memberships、capabilities、policy_version；本人 |
| selectSessionScope | POST `/session/scope` | SessionScopeSelectionInput→SessionView；Cookie、Origin、CSRF、幂等键及当前任职复验，CAS保存组织、岗位和用途选择；session.select_scope |
| startBrowserLogin | GET `/auth/login` | 公开入口；一次性state、浏览器关联、nonce及S256 PKCE；302跳转固定身份提供方，设置Secure/HttpOnly/SameSite=Lax的senly_oidc |
| completeBrowserLogin | GET `/auth/callback` | 公开回调；验证state、浏览器关联、nonce、PKCE、签名、issuer、audience、时间和员工映射；303跳转固定web_origin，设置会话及CSRF Cookie并删除senly_oidc |
| endBrowserSession | POST `/auth/logout` | 当前Cookie会话及Origin、X-CSRF-Token；撤销当前会话，204并删除会话及CSRF Cookie；session.end |
| createRun | POST `/runs` | CreateRunRequest→RunView；resumed_from_run_id可选择原终态Run并创建关联新Run，parent_run_id保持父子关系；application.run，Idempotency-Key |
| getRun / listRuns | GET `/runs/{run_id}`、`/runs` | 对象或游标→RunView/列表；run.read当前范围 |
| getRunSnapshot | GET `/runs/{run_id}/snapshot` | 当前范围→RunSnapshot；run.read，包含同一水位的资源版本及恢复cursor |
| validateStreamCursor | GET `/runs/{run_id}/events/cursor` | cursor→204有效；401/403权限失败、410过期；run.read，不推进水位 |
| cancelRun | POST `/runs/{run_id}/cancel` | reason、expected_version→RunView及changed；run.cancel |
| streamRun | GET `/runs/{run_id}/events` | cursor/Last-Event-ID→StreamEvent；run.read |
| decideWait | POST `/waits/{wait_id}/decisions` | decision、parameter_hash、expected_version、evidence_refs→decision_id/version；wait.decide当前责任 |
| queryKnowledge | POST `/retrievals` | query、resource_ids、profile_id、run_id/step_id→ContextReference[]及证据覆盖；knowledge.read |
| readReference | GET `/references/{reference_id}` | 引用编号→当前允许的ContextReference及原文访问入口；knowledge.read并复验来源权限 |
| readResult | GET `/results/{result_ref}` | 受控结果引用→按schema_version验证的结果；关联Run和资源范围均有权 |
| createUpload | POST `/uploads` | name、media_type、size、checksum、purpose→upload_id/受限写入地址/期限；content.create |
| writeUpload | PUT `/uploads/{id}/content` | 原上传人及当前来源政策→隔离对象；content.create，Cookie写入复验CSRF与Origin，媒体类型、大小及摘要必须与会话一致 |
| reconcileUpload | POST `/uploads/{id}/reconcile` | 原上传人及当前来源政策→核查原写入对象；content.create，未知结果只查询原对象，不重新发送 |
| completeUpload | POST `/uploads/{id}/complete` | checksum→document_id/version/job_id；原上传人 |
| queryMetric | POST `/metrics/query` | definition_version、object_ids、time_range→values/units/watermark/source_refs；metric.read |
| prepareAction | POST `/actions` | definition_version、object_id、parameters、source_version、approval_ref→action_id/decision/wait_id?；action.prepare |
| executeAction | POST `/actions/{id}/execute` | expected_version、parameter_hash→action状态；服务执行身份及当前授权 |
| getAction | GET `/actions/{id}` | action_id→源状态、回执及核查任务；action.read |
| publishRelease | POST `/releases` | application_id、revision、evaluation_id、dependency_versions→manifest_id；release.publish |
| startEvaluation | POST `/evaluations` | manifest_id、dataset_version、evaluator_version→evaluation_id/run_id；evaluation.run |
| createContextGrant | POST `/context-grants` | device_session_id、types、targets、purpose、expires_at→grant_id/version；本人且设备有效 |
| stopDeviceAction | POST `/device-actions/{id}/stop` | expected_version/reason→云端停止请求及送达状态；本人/获准管理员 |
| getUsage | GET `/usage` | 时间、组织、员工及游标→原生用量/金额/未知项；usage.read字段范围 |

所有错误响应共用ErrorEnvelope。浏览器认证接口登记400/401/403/503，公开登录与回调不要求既有会话，成功跳转及204没有JSON正文。浏览器退出使用当前会话的撤销语义。其余核心写接口使用上节幂等和版本规则；没有外部副作用的只读POST仍执行权限和预算检查，检索中的Embedding另计ModelCall。

### 4.2 全域资源与动作目录

下表资源均提供范围化GET列表/详情，配置资源提供POST创建与PATCH草稿（If-Match）；列出的命令使用`POST /{resource}/{id}/{command}`，固定typed输入，禁止通用`execute-anything`入口。GET不得改变状态。审批、发布、撤权、发送和接收分别拥有独立permission action。

FR14的organizations、identity-mappings、workspaces及credential-references目录导出使用POST `/{resource}/export`，分别登记exportOrganizations、exportIdentityMappings、exportWorkspaces及exportCredentialReferences。IdentityDirectoryExportInput保存当前筛选、selected_ids、用途及expected_scope_version，空selected_ids表示当前获准筛选集合。服务端核验当前会话范围和独立导出权限，在一致性读取中生成实际集合与字段政策快照，返回GovernanceExportResult；文件生成及下载分别复验当前权限。目录命令通过ResourceDefinition.collection_commands登记，不要求单条记录的If-Match，保持幂等键、Cookie写入CSRF及来源检查。history附属读取复用AuditPage，审计目录支持object_ref和event_type过滤，敏感证据通过独立受控引用读取。

L02通过selectSessionScope选择当前会话范围。MembershipView的membership_id、position_id及role_ids为兼容字段，旧记录允许省略或null；SessionView.current_scope可省略或为null。选择输入必须包含实际可信任职与岗位编号，不能从未知字段生成授权。服务端复验当前员工、环境、组织、岗位、用途、有效期与policy_version，再比较expected_scope_version并保存会话scope_id及递增scope_version。未选择时expected_scope_version为null。当前选择到期、岗位失效、撤权、策略变化或退出后失效，需要范围的列表请求明确拒绝。多组织身份禁止默认取第一项membership。单Run接口从原记录读取组织及用途后执行当前权限检查。切换成功后，前端关闭原事件流并清理原范围缓存，之后消费服务端返回的current_scope。

个人记忆内容和提醒设置的PATCH形成新的内容或设置revision，使用update权限并验证当前范围及明确保存意愿。计划PATCH使用update_draft权限，resume绑定当前revision并保存启用授权。个人资源提供固定的附属分页GET，`/schedules/{id}/occurrences`、`/memories/{id}/revisions`、`/notifications/{id}/receipts`分别返回实际执行记录、修改历史及提醒回执，每项具有独立operation_id、权限和输出Schema，继续使用cursor与limit并复验当前父资源范围。具体字段与权限登记于personal.schema.json及personal.resources.json。

本人任务通过GET `/personal-tasks`及`/personal-tasks/{id}`读取，operation_id为listPersonalTasks和getPersonalTask，权限personal_task.read。id始终使用原Run编号，PersonalTaskView保留原Run及四类状态、父子Run和父Step、计划发生记录、云端及设备步骤、事项、成果及含全部子Run调用的分币种费用。请求不接受initiator_id，主体由可信入口确定。服务端在同一as_of水位取得汇总，逐资源复验当前范围，不能因关联而授予内容权限。列表支持execution_state、execution_location、schedule_id与created_after，并使用绑定当前主体及全部过滤条件的cursor分页。金额未知为null，原调用集合快照支持费用回查；个人聚合不创建独立任务状态或重复执行入口。

GET `/sync-batches`及`/sync-batches/{id}`提供跨来源同步批次分页与详情，operation_id为listDataSyncBatches和getDataSyncBatch，权限data_sync.read。id使用原sync_job_id。DataSyncBatchView保存当前范围、原连接、资源版本和完整DataSyncResult，列表支持connection_id、resource_id、status、quality_state及started_after。服务端验证外层与结果内的环境、组织及同步编号一致，来源权限逐项复验；读取不会创建同步或重放业务动作。

评估实例由核心`POST /evaluations`创建并启动，operation_id保持startEvaluation。实例命令`POST /evaluations/{id}/start`登记startEvaluationInstance，核验原配置和Run，终态不能重新执行。评估集、评估器及反馈规则通过asset-revisions维护不可变版本，kind分别为EVALUATION_DATASET、EVALUATOR、EVALUATION_FEEDBACK_RULE，内容按QualityVersionContent验证；列表支持kind与project_id过滤，读取复验CP07当前项目权限。实例附属GET提供samples、snapshot、annotations和comparison，snapshot返回单份固定配置，其余使用cursor与limit，comparison必填baseline_id。验收与移交分别提供固定任务集合及决定、回执读取，保留原分母和证据版本。具体字段及独立权限登记于quality.schema.json和quality.resources.json。

| 资源 | 命令及必要附加字段 | 结果与消费者 |
|---|---|---|
| organizations | verify/disable/export；来源、类型、当前版本和决定 | 组织映射及来源核查；G01/G02 |
| identity-mappings | verify/correct/disable/export；HR/IAM源记录、替代关联、原决定及证据 | 稳定员工身份、时效任职、认证和策略版本；G01—G03 |
| authorization-roles | approve/disable；权限集合版本、职责分离及可授予范围 | 原决定及当前策略；G04 |
| service-identities | verify/delegate/revoke；用途、部门、责任人、成本中心、预算及期限 | 服务主体与原员工委托；G05及后台任务 |
| workspaces | verify/disable/export；成员时效、共享及变更政策 | 工作空间与独立资源授权；G08 |
| resource-authorizations | approve/verify/enable/disable/revoke；主体、资源版本、动作、范围、用途、期限和原决定 | 申请、批准、生效、撤权及消费者回执；G04/G07/L08 |
| credential-references | rotate/verify/recover/revoke/export；凭证及版本引用、核查和恢复依据 | 凭证元数据与逐消费者实际结果；G06/M08 |
| projects、applications | submit/review/publish/disable；revision、reason、evaluation_ref | 不可变manifest及当前指针；开发、运行 |
| asset-revisions | validate/submit/review/publish/disable；revision、当前If-Match、实际校验、审核及固定依赖 | 不可变正文版本；content读取已发布正文及来源摘要；身份、模型及岗位资产消费 |
| asset-contents | NONE；类别、Schema版本及正文 | 受控正文登记、服务端摘要和不可变读取；CP05 |
| knowledge、knowledge-submissions | submit/review/publish/revoke/delete；snapshot_version、scope、decision、policy_ref | 原文、审核、索引就绪分别记录；K和检索 |
| tools、access-grants、models、model-access | verify/enable/disable/request/approve/revoke；version、scope、expiry | 权限和当前启停生效；T11—T14、M12及每次出站 |
| budget-scopes | request；当前范围版本、申请总额度、期限及依据 | 批准额度、已结算及未结预占分别读取；U05/L13 |
| budget-adjustments | approve；申请版本、预算范围版本、独立决定及证据 | 原申请及可信批准人，原子生效预算版本；U05 |
| model-calls、pricing-versions、bill-lines、usage-reconciliations | NONE；call_id、固定配置、原生口径、来源及核对依据 | 原发送、用量、账单、资源分摊和更正分别读取；U04/U06 |
| source-connections、data-products、objects、rules | sync/validate/publish/disable；cursor_ref、source_version、consumer_set | 水位/质量/关系版本；N/E/I |
| cases、work-items、handoffs | assign/accept/return/complete/reopen；receiver、result_refs、reason | 原权威状态或平台事项状态；C/B/W |
| opportunities、use-cases、readiness | review/approve/exit；evidence_refs、owner、scope | 就绪和路线决定；B |
| skills、context-profiles、artifacts | publish/export/deliver/receive；revision、receiver、purpose | 发布或接收回执；S/W/D |
| evaluations、acceptances、handovers | start/review/record/receive；固定集合、逐项证据、接收人 | 质量及独立维护证据；J/B |
| adoption、value-records、support-items | record/verify/confirm；task_cohort、cost_ref、finance_ref | 采用与财务认可；B/I |
| schedules、memories、notifications | pause/resume/delete/acknowledge；version、source_ref、reason | 未来触发、来源删除、送达/阅读分别处理；W |
| devices | enroll/revoke/certify/deploy；device_key_ref、认证组合、包摘要 | 设备信任及实际安装回执；Z/Y |
| desktop-sessions | revoke/review/export；当前设备、OS会话及复核依据 | 员工身份与设备状态分别记录；Y/Z |
| client-releases | certify/deploy/revoke；签名、兼容组合、设备集合快照 | 安装及能力验证回执；Z/Y |
| context-grants | revoke；当前会话、内容类型、目标及用途 | 当前内容访问与采集停止回执；Y |
| execution-leases | revoke/reconcile；当前会话、action_id、参数摘要 | 授权失效及原请求核查；Y |
| device-actions | revoke/stop/reconcile；当前会话、action_id、参数摘要 | 本地停止与云端送达分别确认，stop沿用核心接口；Y |
| audit | export/correct；当前范围、字段政策、更正依据 | 受控导出与追加更正；R/L |
| incidents | acknowledge/resolve；响应计划、恢复及复验依据 | 当前责任与未完成事项；V |
| usage-corrections | correct/verify；原call_id、账单、计价版本及核查依据 | 追加更正、独立核查与费用回查；U |
| personal-tasks | NONE；原run_id及当前过滤条件 | 本人Run、步骤、事项、成果及费用汇总；W/H |
| sync-batches | NONE；原sync_job_id、来源及质量状态 | 跨来源同步批次与原结果；N |

governance.schema.json及governance.resources.json将审计事件、告警和费用更正分别登记为独立只读资源与固定命令。审计export创建受控导出任务，correct追加关联原事件的更正。告警acknowledge记录当前确认人及响应计划，resolve要求恢复证据、复验及未完成事项快照。费用correct追加原call_id及correction_version的更正，verify由独立核查权限确认、拒绝或要求补充证据。三类资源没有PATCH，原始事件与用量保持可追溯。费用未知金额保持null，Verified需要核查记录和确定金额，Resolved要求实际恢复、复验且没有未完成事项。当前命令归属按各资源的业务责任执行，表格共同列出的命令集合完整保留。

首次费用更正使用POST `/usage-corrections`，operation_id为createUsageCorrection，201返回追加记录，输入的expected_version匹配原call_id当前版本。已有更正通过correct继续追加后续correction_version，路径对象、输入call_id及原调用关联必须一致。两个入口均执行当前权限、幂等和唯一更正版本检查，已有证据继续保留。

metering.schema.json及metering.resources.json登记六类资源十五项操作。预算创建生成Draft及首份Pending调整申请，limit_amount保持null，申请总额度与已批准额度分别保存。request追加调整，approve核对申请及范围两个版本，并由具备独立权限的当前主体批准或拒绝。服务端验证申请人不能批准本人申请、父子范围与币种一致、期限和范围包含关系、无循环父关系，并固定scope_id顺序锁定全部适用预算。每个call_id在多个范围反映同一费用，不能跨父子范围累加为新增消费。已发生金额允许超过额度，继续保存真实金额并限制新增消费。

ModelCallView保存可信历史归属、固定模型及计价配置、原供应商请求、Run/Step、Trace、发送和计量独立状态、受控原件、预占及核对更正关联。读取按当前资源及字段权限复验，列表查询不能改变历史归属。MeteringNativeUsageEntry固定source_field、native_unit、category、accounting_role、included_in及依据。SUBSET列出已包含的原字段，TOTAL、SUBSET与独立原生单位不能简单相加；服务端核验分类关系不存在自身引用或循环，字段及单位与口径版本一致。Known有真实数量与依据，Unknown保留null及原因，NotApplicable保留null和不适用依据。core.NativeUsageEntry继续读取历史Known/Unknown格式，新增分类可明确保存，不适用必须包含完整依据。

PricingVersionView固定计价版本、币种、原生单位、单价、计价单位数量及有效依据。BillLineView保存原始账单行、来源版本及可核对的call_id；未匹配行保留Unmatched，不能任意归入员工。PROVIDER_USAGE与RESOURCE_ALLOCATION分别保存，资源分摊需要批准规则和资源账单依据。UsageReconciliationView固定原调用版本、原生用量和费用来源，费用更正继续追加usage-corrections。相同call_id只核对一次原费用，追加更正保留原件及版本，不能重发模型请求取得用量。

fleet.resources.json为六类终端资源登记固定读取和命令，context-grants创建与device-actions停止继续使用核心接口。设备创建及enroll验证设备密钥引用、证明和管理政策；桌面会话创建从可信入口确定员工，输入仅选择当前设备及OS会话。client-releases注册签名包及固定兼容清单，certify按全局入口、内容指导、口述录入及自动动作分别记录，deploy固定设备集合及安全停止依据。certifications与install-receipts提供独立分页读取，下载、安装与能力验证分别具有证据，Verified要求签名与能力证据。设备连接状态、服务撤权、云端送达、本地停止及清理分别记录；reconcile仅核查原请求，不恢复旧许可或重发动作。Y22/Y23会话复核和导出使用独立权限。

领域特有采购、召回、会员、随访与处方动作由ActionDefinition登记目标接口及专业规则，复用prepare/execute/query协议；发布前须有精确JSON Schema及真实源端点，UNKNOWN阻止该动作启用。FR16预测服务保持INACTIVE。

### 4.3 SSE与事件身份

`Content-Type: text/event-stream; charset=utf-8`、`Cache-Control: no-store`，反向代理关闭响应缓冲。每个事件使用稳定event_id作为SSE `id`，`event`为事件类型，`data`为一个StreamEvent JSON；事件块由空行结束。心跳使用注释`: heartbeat`及空行，不把心跳作为业务完成。[WHATWG SSE规范](https://html.spec.whatwg.org/dev/server-sent-events.html)

事件类别为`run.snapshot`、`run.state_changed`、`step.started`、`step.waiting`、`step.updated`、`message.delta`、`message.updated`、`message.completed`、`reference.available`、`action.updated`、`usage.updated`、`audit.updated`、`run.finished`。它们是客户端投影事件，关联PRD中的task_created/task_finished等权威事件，不替换原事件。

`run.*`事件的data.kind为snapshot，携带RunView；`message.delta`使用delta结构；其余事件使用resource_changed结构。step.started/step.waiting/step.updated→step、message.updated/message.completed→message、reference.available→reference、action.updated→action、usage.updated→usage、audit.updated→audit，由共享Schema强制限定。result_ref由readResult读取指定不可变版本并再次授权；不透明标识绑定环境、组织、Run、对象及版本，禁止指向任意外部URL。当前版本变化不能改写已签发结果引用，原件删除返回410。

step.started只在步骤进入Running时发布，step.waiting只在进入Waiting时发布。step.updated覆盖Ready、Running、Waiting、Succeeded、Failed、Skipped及Cancelled的其他版本更新，包括终态、等待解除、输出及证据更新。三个事件均绑定resource_type=step，结果Schema为urn:senly:lld:runtime:1.0.0#/$defs/StepResult，data.object_id与step_id相同，data.version与结果version相同，环境、组织及Run与事件一致。生产者在同一事务保存结果版本与事件。消费者读取不可变结果、验证当前范围及上述关联后更新步骤，再推进cursor；终态步骤不重新执行，迟到证据只追加相应版本和核查记录。

message资源使用MessageResult，包含status、content_ref、reference_ids、verified、summary、next_part_index。content_ref通过readResult读取ControlledResult，schema_id固定为urn:senly:lld:shared:1.0.0#/$defs/MessageContent，schema_version固定为1.0.0。MessageContent保存environment_id、organization_id、run_id、message_id、message_version、text及next_part_index，text为当前资源版本的累计正文，允许尚无文字的空字符串。正文的范围、消息编号、版本及next_part_index必须与同水位MessageResult和ResourcePointer相符。读取和应用前复验当前权限，全部正文读取完成后替换投影并从next_part_index消费后续增量。message.completed只引用Completed且verified=true的结果，content_ref为已验证全文；Streaming/Interrupted保留部分内容且verified=false。reference资源使用ContextReference。readResult及正文读取都必须验证结果范围，message_id/reference_id必须等于事件object_id；其他资源按发布注册表内对应Schema返回，缺少Schema不得发布该事件。

message.updated登记Streaming、Completed或Interrupted的消息资源版本更新。取消、到期或失败时，生产者与终态Run、消息结果、累计正文及Outbox在同一事务保存Interrupted版本并发布message.updated，保留已有正文、next_part_index及verified=false。message.updated本身不增加正文；message.delta继续表示实际文字增量，message.completed继续要求Completed且verified=true。SchemaRegistry.decode_message_event_result读取事件固定引用及content_ref，校验两份ControlledResult的Schema版本，再核对消息编号、正文环境、组织、Run、message_version与data.version，以及两份结果的next_part_index。全部关联校验完成后才返回消息与正文，消费者更新投影后推进cursor。读取期间仍须复验当前权限。

sequence按Run事件流从1递增，以十进制字符串编码；event_id用于重复判定，aggregate_version使用当前Run版本，资源版本由data.version独立表达。message.delta含message_id、delta及part_index；message.completed包含已验证全文content_ref、引用和最终摘要。授权变更终止流并要求重新认证，不能继续推送缓存正文。

getRunSnapshot在一致性读取中返回RunSnapshot：run含snapshot_sequence/cursor，resources枚举该水位全部当前可见的step/message/reference/action/usage/audit版本。消息正文包含截至该水位的完整累计内容及next_part_index，待人工条件由step结果提供wait_id和当前期限。资源清单、正文版本与水位来自同一持久投影，不能混合新旧读取；初次进入、序号缺口和410均通过该接口重建页面。RunView单独读取用于状态摘要。

每个StreamEvent.cursor由服务端签发，绑定当前主体、环境、组织、Run及事件sequence。客户端只在该事件已应用后保存cursor。Last-Event-ID与cursor并存时必须映射到同一事件位置，否则400；游标过期返回410 `CURSOR_EXPIRED`及getRunSnapshot操作提示。validateStreamCursor提供普通HTTP状态检查，事件订阅仍重新授权，检查成功不授予持续权限。保留期限由数据策略配置，未配置不得开放对应生产流。心跳建议15秒、无数据读超时45秒；客户端恢复只重读持久事件，不重新创建Run。

StreamEvent与内嵌RunView的environment_id/organization_id/run_id必须一致；snapshot_sequence等于当前事件sequence，version等于aggregate_version。事件、资源版本及累计消息内容在同一事务提交，出站使用Outbox；这些跨字段及存储约束由服务端语义校验承担，JSON Schema类型通过不能替代该校验。

### 4.4 外部依赖与超时配置

以下为可执行设计默认值PROPOSED，真实服务验证前不得宣称满足NFR01。单步骤截止时间取Run剩余时间、Profile上限和依赖上限的最小值。所有HTTP SDK关闭自动重试，后端不得隐藏其默认重发行为。

| 依赖 | 连接 / 总超时 | 自动再次发送 | 失败行为 |
|---|---|---|---|
| IAM当前授权 | 2秒 / 3秒 | 0 | 503 AUTHORITY_UNAVAILABLE，停止依赖消费 |
| 内部知识/指标读取 | 2秒 / 5秒 | 0 | 明确失败及水位，不换用过期结果 |
| 模型文本请求 | 3秒 / 60秒，流空闲15秒 | 0 | MODEL_TIMEOUT，原call_id核对，部分结果未完成 |
| 语音流 | 3秒 / Profile规定会话上限，空闲15秒 | 0 | 停止本段；新独立调用需新call_id及预算 |
| ERP查询 | 3秒 / 10秒 | 0 | SOURCE_UNAVAILABLE，交原请求核查规则 |
| ERP写入 | 3秒 / 15秒 | 0 | 发送边界不明进入Unknown |
| 原请求查询作业 | 每次10秒；最多3次，30/120/300秒间隔 | 只查询原结果 | 仍未知交人工；不重发交易 |
| 解析/索引 | Job期限30分钟，单文件可在发布策略缩短 | 外部调用0；纯计算重领最多2次 | Failed，保留部分产物隔离，不发布 |
| Job租约 | 60秒，20秒续租 | 按发送记录核查后才重领 | fence拒绝旧写入；长处理不能持有数据库锁 |

单端点连续5次必要依赖错误后熔断30秒为建议值；半开探测只允许无副作用健康查询，不能以业务写入探测。返回503 `DEPENDENCY_CIRCUIT_OPEN`、依赖标识及安全恢复动作，无替代结果。限流按主体/组织/应用及端点配额执行，超额返回429和Retry-After；具体每秒限额来自企业配额与真实测量，发布配置缺失时拒绝启用。

外部回调使用mTLS或登记HMAC算法，校验原始消息字节签名、时间窗口、nonce、source_event_id、源对象及版本。默认容许时钟差5分钟为PROPOSED，防重放记录覆盖有效重投窗口。密钥只通过托管引用，来源回执无法认证时不得更新业务状态。

## 5. 应用生命周期与任务编排承载

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Validating: 固定修订及依赖
    Validating --> ReviewPending: 同版本评估通过
    Validating --> Draft: 生成新的修订
    ReviewPending --> Published: 必要独立复核及发布授权
    ReviewPending --> Draft: 退回并生成新修订
    Published --> Disabled: 当前停用决定
    Disabled --> Validating: 新发布请求重新验证
```

正式发布manifest不可修改，编辑生成新revision；灰度属于release_pointer的获准范围规则，绑定员工/组织集合及版本，不让同一Run中途变化。切换历史已验证manifest需检查当前工具、模型、知识和Schema兼容；当前停用决定优先。

节点及条件图唯一来源为[LLD-AGENT第5节](LLD-AGENT.md#5-隔离角色与节点调度)。后端提供claimStep、persistWait、reserveModelCall、prepareAction、commitStep、appendEvidence和cancelRun内部端口；Agent不得直接更新run.status。无需引入另一个框架持久任务权威；领域状态机用版本化配置与确定性服务执行，模型SDK只负责请求适配。

Run继续使用PRD的10种枚举和28条转换。全部blocker独立保存，Unknown优先于可执行分支；无未知时存在ready/inflight保持Running，之后人工等待优先于设备等待。接受源单据后等待履约属于正常在途。终态Run仅追加迟到证据，新的执行使用关联新Run。源结果核查可作为独立核查Job继续，不产生原Run的新交易步骤。

## 6. 并发、缓存与异步资源

接入请求先持久化，短请求等待与后台查询共享run_id。API与运行/加工/评估/连接器分别设连接池和并发配额。H06仅提供23.15任务/秒峰值及约265席位情境，不能换算为已验证CPU数量。

L1缓存不可变manifest与Schema；检索缓存使用scope、acl_version、knowledge_manifest和query/profile摘要；权威授权、启停、预算不以TTL缓存放行。当前不引入Redis或额外分布式锁。相同不可变配置加载可合并请求，缓存容量和有效期作为可观察配置；过期对象读取权威来源，失败直接返回错误。

异步Job包含队列、owner、lease、fence、期限、attempt和last_error；人工/设备等待不占Worker。取消停止新分发并保留外部效果，Job完成通知来自已提交Outbox。失败队列必须指定负责人、期限和允许操作，人工重放只限已证明安全的处理，不重新发送未知业务请求。

## 7. 观测、计量与运维

OpenTelemetry关联request_id、trace_id、span_id、run_id、step_id、call_id、action_id及源编号，禁止记录秘密和未经授权正文。核心审计保存事务事件，Trace采集故障不能删除发送意图。敏感正文使用受控引用，错误包含稳定代码和可公开说明。

指标覆盖API错误、队列年龄、租约争用、数据库锁等待、完整响应、TTFT、模型usage未知、预算预占、审计缺口、源水位、未接收事项及设备停止。HLD第7.4节告警数值继续为PROPOSED；安全拒绝异常/重复交易/审计不可写立即限制受影响能力，性能连续窗口按已批准目标判断。告警投递、人员确认、修复及独立复验分别记录。

恢复按HLD顺序处理当前授权、模型停用、删除记录、原动作和费用。数据库恢复无法还原外部事实，须根据原源记录补充核查，无法确认时保持证据缺口。

## 8. 后端验收与字段传播

| 字段 | 数据/查询→DTO/API→消费者 | 断言 |
|---|---|---|
| initiator_id | run/model_call→可信上下文→R/U、Agent审计 | 前端无法覆盖；审批/转岗不修改历史归属 |
| run_id/version | runtime.run→RunView→所有Run页面与流 | bigint字符串一致；旧版本不得覆盖新版本 |
| doc_version/chunk_id/locator | knowledge→ContextReference→Agent/引用面板 | 同一版本原文可定位；当前无权限时拒绝 |
| actual_amount/native_unit | model_call/usage→费用DTO→U/M/R | 未知null显示待核对；Decimal无浮点损失 |
| business_key/action_id | action_intent→动作DTO→I/C/Y与源查单 | 重复/恢复/新Run不能生成同义写入 |
| device_session_id/lease | 云端授权+本地记录→命令→执行器 | 当前员工与OS会话匹配，旧租约拒绝 |

BACK-01验证合法创建、幂等重复、摘要冲突与读取；BACK-02验证28条状态守卫、CAS竞争、取消及迟到回执；BACK-03验证预算并发、未知usage和更正；BACK-04验证真实源写入、查单、回调重复和部分履约；BACK-05验证SSE重连、授权撤销、游标过期和事件空缺；BACK-06验证发布配置实际采用；BACK-07验证数据隔离及直接API越权；BACK-08验证真实恢复及接收。全部运行检查NOT_RUN；本轮仅检查Schema、SQL语法和跨文件引用，见[验证记录](LLD验证记录.md)。
