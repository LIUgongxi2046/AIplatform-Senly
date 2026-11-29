# Senly / HeySenly 后端详细设计（LLD-BACK）

版本1.1.0；2026-11-17；UPDATE / CREATED / PROPOSED。依据[PRD](PRD.md)、[HLD V1.1.0](HLD.md)、[数据设计](LLD-DATA.md)及v10页面映射。Python/FastAPI/Pydantic/SQLAlchemy/Alembic为设计基线；现有正式工程的实现与证据引用[开发记录索引](../docs/development/index.md)，本文维护完整目标设计，生产业务联调NOT_RUN。开源组件决定引用HLD第3.3节。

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

FR05 在同一准备事务内保存原业务请求和提交命令，再向原系统发送。同键请求读取原请求的当前状态和已有回执，变更参数时返回409。收到来源结果后，只更新原提交命令及其关联请求，单据和回执证据同事务写入。I07 和 I08 在已登记提交及结果未知时提供原请求查询。

执行步骤可在调用方事务内登记等待。同一事务保存动作结果、等待条件、步骤状态及事件，并结束原作业租约。提交事务前须复验当前 Run 版本及租约，事务终止时保留原状态。

Outbox与领域状态同事务，投递至少一次；Inbox消费记录与投影更新同事务。确认丢失允许重新投递同一event_id。事件过期不能删除尚未完成的业务核查或预算责任。

### 3.3 检索与大文件

CP02查询独立检索实例，接口结果返回ContextReference；PostgreSQL事务域保存有效清单、ACL和引用关系。索引不可用返回503 `RETRIEVAL_UNAVAILABLE`，必要证据不足返回422 `INSUFFICIENT_EVIDENCE`。上传先创建UploadSession、写对象并核验checksum，随后创建DocumentVersion及解析Job；未完成对象只进入隔离区域，清理不能删除已引用成果。

## 4. REST、SSE与外部协议

### 4.1 通用规约及Schema

W02 通过 `POST /api/v1/conversation/threads/first-turn` 提交新会话首问。输入和输出沿用 `TurnInput` 与 `TurnResult`，会话创建与提问分别使用原服务的幂等记录。服务核验会话写入和知识读取权限，首问返回的线程编号用于后续提问与历史查询。

A01 通过 `GET /api/v1/runtime/application-activity` 查询指定周期内当前岗位可见的运行次数、成功次数和无需计量的次数。员工提交已发布工作流后，W02 使用原提交编号和发布清单读取 `GET /api/v1/applications/{application_id}/submissions/{submission_id}/steps`。该接口核验原发起人、执行人、岗位和应用执行权限，返回节点编号、名称标识和状态。运行记录、节点结果及用量明细分别使用各自的读取权限。

前缀`/api/v1`；JSON UTF-8；时间RFC3339；金额和bigint字符串。分页输入`cursor`、`limit`（1—100，默认20），按稳定排序键签发不透明游标并绑定主体/过滤条件。列表输出`items,next_cursor,as_of`，不保证未经授权的总记录数。成功创建持久任务返回202，普通资源创建201，读取200，无权限403，验证失败422。

[shared.schema.json](lld/shared.schema.json)是核心线格式唯一位置。`CreateRunRequest`不含可伪造initiator_id，服务端补全主体；`RunView`分别包含execution_state、business_state、metering_state、audit_state。业务状态使用authority、object_id、state、version与evidence_refs，不把源系统枚举强制映射成执行状态。

`RunInput`固定携带text、resource_ids、variables，至少存在有效文本、一个资源、一个业务变量或source_event_id。variables必须再通过manifest绑定的input_schema验证，未知变量拒绝；纯空白文本按空内容处理。附件、图像、音频通过已完成上传及安全检查的resource_id提交，读取服务端登记的媒体类型、版本、用途及ContextGrant，不接受客户端提供任意文件地址。source_event_id只引用已验签并持久保存的事件，由获准触发器身份使用，普通员工提交该字段返回403。触发器去重键绑定源事件和触发器版本；定时任务绑定计划版本和计划时点。全部输入受同一正文上限及应用限制约束；没有有效业务输入返回422。

Agent 原件准入以发布清单中的 `original_policy` 为依据。通过准入的 `original_inputs` 在创建 Run 的同一事务写入原清单，保存原件元数据。重复请求沿用原 Run，关联继续执行按当前授权复验同一份固定清单。对象读取与提交发送分开执行。读取后来源停用、版本变化、权限撤销或摘要不一致会阻止本次发送。

已配置的 Webhook HTTP 入口要求发布绑定的服务令牌和 `X-Senly-Signature`。验签使用原始 JSON 正文，正文包含触发器及修订、来源系统、事件编号、随机标识、签发时间和源对象版本。触发器启停和事件接收使用同一事务锁。受控 `runtime.trigger_event` 以触发器及修订和原事件编号去重，并检查同一来源的随机标识。通过验签及当前应用授权后，回执、原 Run 与初始调度在同一事务提交。重提原正文返回同一回执，停用仅限制后续事件创建。

Webhook 发布可绑定已有服务委托。验签后按发布的应用、用途和委托复验服务及员工权限，Run 记录原员工为发起人。Webhook Run 的继续执行及回执读取均需要原发起人当前的 `run.read`、`application.run` 和 `source_event.read`。服务端沿用原发布版本和已验签输入，在继续执行回执中登记原事件及其初始 Run。普通创建 Run 入口拒绝外部声明的事件编号和缺少原事件的 Webhook 续接请求。

F08 的目录 Webhook 接入将服务配置中的名称、路径及修订与生效清单比较。验签凭证引用必须匹配该修订的环境凭证变量。Run 输入保存原事件引用；工作流从该引用读取验签后的业务字段，并按发布输入 Schema 检查。人工等待恢复使用同一事件。重提原正文沿用原已登记回执，触发器停用后停止创建新的 Run。

F08 插件来源服务使用同一入口提交平台事件，签名正文同时包含 `plugin` 和 `event`。入口将插件和事件与可信服务配置及原发布声明核对，使用 `plugin.verify` 用途的凭证引用完成验签。原始平台事件连同插件和事件名称一并保存。工作流只消费已验签且通过发布输入 Schema 的业务字段。

GitHub `push` 原始入口使用独立的 `github.verify` 验签凭证。签名通过后验证仓库编号，并按已登记字段映射创建平台插件事件。来源对象版本取签名正文的提交编号，接收时点由服务器记录。同一原始正文的 SHA-256 在同一订阅内绑定原回执。[GitHub 投递字段](https://docs.github.com/en/webhooks/webhook-events-and-payloads#push)

定时触发由已配置的后台调度读取当前发布。发布固定五段 Cron、IANA 时区、启用区间、启动窗口、运行时限、并发策略、输入模板和预算范围，可绑定已有服务委托。对同一触发器及修订，按计划 UTC 时点生成稳定触发编号。调度和 F08 启停使用同一应用与节点事务锁，调度复验当前身份、授权、所属预算及上级预算。超过启动窗口登记 `MISSED`，暂停时登记 `CANCELLED`，并发达到上限按发布等待或登记 `SKIPPED_OVERLAP`。成功时在同一事务保存触发发生记录、输入回执、Run 与初始调度，并推进下次执行时点。已建 Run 的期限、终态及取消按运行服务独立处理。

F08 目录定时调度从可信服务配置取得来源、执行主体、服务委托和输入模板。登记与触发分别核对当前有效发布、触发器名称、发布修订、预算范围、Cron 及时区。触发器编号按应用和名称稳定生成，每个名称使用独立的运行启停记录。入队和后台领取分别核验授权，原事件引用绑定同一 Run，执行沿用发布评估中的工作流和 Schema。

`runtime.catalog_cron_binding` 按环境、组织、触发器和发布修订保存不可变的服务配置，与定时登记同事务写入。调度进程启动时只读取当前分区中已经到达时点且仍在生效发布下的登记，比较原摘要，并通过可信身份服务取得当前执行身份。绑定配置仅记录服务主体和来源标识、输入模板及审批范围，服务令牌由身份入口签发。原计划处置与下次执行时点仍由 `runtime.cron_schedule` 和 `runtime.cron_occurrence` 保存。

SIMULATED 部署启动时从既有私密目录读取版本化触发器配置。配置按环境和组织核验，定时项登记到原运行存储，签名项使用独立私密凭证配置装配接收入口。服务恢复重读配置，签名事件及原 Run 保持数据库持久记录。

BusinessState.authority为NOT_APPLICABLE时，object_id/state/version均为null、evidence_refs为空、not_applicable_reason非空；其余authority的not_applicable_reason为null。适用业务中尚未取得的对象、状态或版本允许null，并显示“尚未取得”；不得据此认定源业务完成。业务完成必须同时具备权威状态、对象版本及可核查证据。

RunView.metering_state由当前Run及全部子Run的ModelCall和reservation计算。任何usage_state=Unknown或send_state=SendUnknown且尚无确定回执时为Unknown；否则存在Pending、Known、Open预占或尚未证明计量活动已结束时为Pending；计量活动已结束、调用集合非空、全部调用均Reconciled且预占均Settled/Released时为Reconciled。NotApplicable用于计量活动已结束且调用及预占集合均为空的范围。Known表示用量已取得、费用尚未完成核对，映射为Pending；确定未发送的ModelCall也须依据发送证据完成零费用核对。判定顺序Unknown→Pending→Reconciled→NotApplicable；Unknown调用的后续确定回执必须同时更新发送与用量状态。计量变化独立发布usage.updated，不修改Run执行终态。

| operation_id | 方法与路径 | 输入→输出 / 权限 |
|---|---|---|
| getSession | GET `/session` | 当前令牌→principal、memberships、capabilities、policy_version；本人 |
| selectSessionScope | POST `/session/scope` | SessionScopeSelectionInput→SessionView；Cookie、Origin、CSRF、幂等键及当前任职复验，CAS保存组织、岗位和用途选择；session.select_scope |
| startBrowserLogin | GET `/auth/login` | 公开入口；一次性state、浏览器关联、nonce及S256 PKCE；302跳转固定身份提供方，设置Secure/HttpOnly/SameSite=Lax的senly_oidc |
| completeBrowserLogin | GET `/auth/callback` | 公开回调；验证state、浏览器关联、nonce、PKCE、签名、issuer、audience、时间和员工映射；303跳转固定web_origin，设置会话及CSRF Cookie并删除senly_oidc |
| endBrowserSession | POST `/auth/logout` | 当前Cookie会话及Origin、X-CSRF-Token；撤销当前会话，204并删除会话及CSRF Cookie；session.end |
| createRun | POST `/runs` | CreateRunRequest→RunView。复验当前 `application.run` 及原任务关联权限，在同一事务保存 Run、初始 Job 和状态事件。相同 `Idempotency-Key` 和输入回读原 Run 当前状态。`resumed_from_run_id` 可选择原终态 Run 并创建关联新 Run，`parent_run_id` 保持父子关系。 |
| getRun / listRuns | GET `/runs/{run_id}`、`/runs` | 对象或游标→RunView/列表；run.read当前范围 |
| getRunSnapshot | GET `/runs/{run_id}/snapshot` | 当前范围→RunSnapshot；run.read，包含同一水位的资源版本及恢复cursor |
| validateStreamCursor | GET `/runs/{run_id}/events/cursor` | cursor→204有效；401/403权限失败、410过期；run.read，不推进水位 |
| cancelRun | POST `/runs/{run_id}/cancel` | reason、expected_version→RunView及changed；run.cancel |
| continueRun / getRunContinuation | POST/GET `/runs/{run_id}/continuations` | 复验原 Run 的 `run.read`。正式任务使用原固定发布的 `application.run`，目录发布另需当前应用的 `result.read`，有来源事件时复验 `source_event.read`。工作流调试复验原发起人和执行人、当前 `application.debug`、固定修订和原资料权限。POST 从 Failed、Expired、Cancelled 继续时核对原版本及处理依据，同一事务保存关联、依据、调度和回执。沿用原输入、批准时长及已验证结果。调试续接沿用原会话及已记录的会话快照。发送结果未知时等待原调用核查，确认后按原节点和轮次复用响应、工具观察及调用编号，费用仍归原调用。每个原 Run 保存一个后续任务。GET 和同键同参数重提回读同一回执，从同一数据库读取取得关联 Run 摘要及事件游标。 |
| getOriginalWrite / reconcileOriginalWrite | GET/POST `/runs/{run_id}/waits/{wait_id}/original-write` | 同时需要原Run的 `run.read` 和指定等待的 `wait.reconcile`。GET 回读原请求及已保存回执。POST 使用 `ContinueRunInput` 提交版本与依据，只向可信来源查询持久的原请求。取得确定回执后复验授权、对象、参数和后置条件。FR05 原请求取得来源回执后，在运行事务内再次复验业务查询权限，并与等待决定或迟到证据一并保存不可变动作结果。在途任务版本变化、等待到期或权限失效时终止本次运行提交。回执摘要使用 `OriginalWriteView`。L17 按原请求编号读取 FR05，核对环境、组织、Run 和参数摘要。读取 FR05 单据和 FR06 履约分别需要 `fulfillment.submission.read` 和 `fulfillment.record.read`，履约同时匹配原单据及请求。 |
| queryBusinessDocument | POST `/fulfillment/submissions/{request_id}/query` | I08 使用 `fulfillment.submission.query` 查询同一业务键。事务内按查询键登记原请求和查询依据，再在事务外读取来源。同键重提回读当前原请求和已保存回执；在途重复请求不再次查询来源，改变原请求或依据返回409。确认单据前核对原业务键、参数摘要、来源事件、来源时点和单据状态。原请求、单据、回执证据与原查询结果同事务保存，I09 按同一请求编号回读。已确定的接收、拒绝和失败回读当前持久结果。L17 核查 FR05 原等待时，还需当前业务查询授权，并核对原请求、环境、组织、Run、参数摘要、版本和实际发送次数。 |
| checkRunStatus | GET `/runs/{run_id}/status-check` | R08 使用当前 `run.read` 读取同一水位的四项状态。执行依据绑定原 Run 和版本，业务依据使用原业务证据引用，计量和审计依据使用对应结果投影。缺少原始依据时引用为 null，正文仍经原结果授权读取。 |
| listRunAuditEvents | GET `/runs/{run_id}/audit` | R07 在当前 Run 同时验证 `run.read` 或登记的原来源权限与 `audit.read`，读取该 Run 的治理审计原记录。按节点查询时核对 Step 属于当前 Run。指定 Span 时必须同时指定 Step。签名游标保留主体、环境、组织、读取水位、Run 及原筛选，按事件时点及标识继续读取。 |
| listTriggers / setTriggerState / listTriggerStateHistory | GET `/triggers`，POST `/triggers/{node_key}/state`，GET `/triggers/{node_key}/history` | F08 读取当前可见 Run 中的触发器。已登记定时发布返回 `schedule`，含 Cron、时区、修订、下次执行及最近触发处置，停用时下次执行返回 null。登记启停同时复验应用运行授权和来源 Run 读取授权，重复命令回读原来源前复验同一权限。历史按应用、节点及可见来源 Run 读取启停命令，翻页沿用首读水位，每次读取复验当前范围。 |
| receiveTriggerEvent | POST `/triggers/{trigger_id}/events` | Webhook 和插件事件入口验证发布服务令牌、原始正文签名、有效时间、来源和事件 Schema。插件事件同时校验插件和事件名称。源事件和触发器修订固定原 Run，重复请求回读原回执。授权、启停、接收及创建 Run 使用同一事务。 |
| receiveGitHubPush | POST `/triggers/{trigger_id}/github` | GitHub 原始投递先验签。`ping` 核对登记仓库和 Webhook 编号后返回 HTTP 204。`push` 核对仓库与发布声明，使用已登记执行服务和字段映射发起 Run，按正文摘要去重。 |
| receiveFeishuMessage | POST `/triggers/{trigger_id}/feishu` | 飞书 `im.message.receive_v1` 原始加密事件。URL 校验凭证独立核对。消息事件校验原始正文签名、有效时间、应用、租户及发布声明，使用配置的消息元数据发起 Run。按事件编号和解密后正文摘要复验重投。 |
| verifyWeComCallback / receiveWeComMessage | GET、POST `/triggers/{trigger_id}/wecom` | 企业微信自建应用的加密回调。GET 校验签名、有效时间及密文接收方后返回原校验串。POST 核对企业、应用及订阅。普通消息按消息编号去重。登记模板的 `sys_approval_change` 仅在审批单最终通过或驳回时创建 Run，按审批编号去重。原正文摘要用于重投复验。 |
| streamRun | GET `/runs/{run_id}/events` | cursor/Last-Event-ID→StreamEvent；run.read |
| listRunWaits | GET `/runs/{run_id}/waits` | 当前 Run 的等待、版本及当前状态；将原 `WaitResult.decision_ref` 返回给获准读取该 Run 的员工，尚无决定时返回 null |
| listRunArtifacts / getRunTechnical | GET `/runs/{run_id}/artifacts`、`/runs/{run_id}/technical` | D11 和 R09 读取原 Run 的产物清单及技术详情。读取事务复验当前 `run.read` 或登记的原来源授权，正文仍通过 `readResult` 核验原结果权限。 |
| readRunStepOutput | GET `/runs/{run_id}/steps/{step_id}/output` | R06 与 R09 使用 `result_ref` 固定原结果。在读取事务中复验原 Run 来源、当前步骤及 `result.read`。多节点调试报告只提取与当前节点及原结果引用均匹配的一条记录。会话输出另外复验消息对象的 `result.read`，核对正文所属运行、消息、版本和累计位置后返回原文。旧结果未保留原输入时，`input_available` 为 `false`，`input` 为 `null`。步骤尚无结果时返回 404，结果引用变化时返回 409，独立结果授权被拒绝时返回 `STEP_OUTPUT_ACCESS_DENIED`。 |
| listRunStepSpans / readRunStepEvidence | GET `/runs/{run_id}/spans`、`/runs/{run_id}/step-evidence` | 复验当前 `run.read` 或登记的原来源权限。程序按环境、组织、用途和 Run 读取 CP01 保存的调用标识。`step_id` 和 `span_id` 至少填写一项，同时提供时必须匹配同一原步骤。执行尝试按原 Job 与租约序号读取，保留开始、结束、状态和失败引用。此处提供原等待编号与状态、原结果引用及调用标识。结果正文、人工决定、审计及调用费用分别使用对应权限。 |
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
| getAction | GET `/actions/{id}` | 按原动作编号回读当前状态、版本、源状态、源版本、回执及原核查任务。读取事务复验当前 `action.read` 及环境和组织。只有结果未知且已登记核查 Job 时才提供该 Job 编号。读取不触发来源调用或状态变更。 |
| publishRelease | POST `/releases` | application_id、revision、evaluation_id、dependency_versions→manifest_id；release.publish |
| startEvaluation | POST `/evaluations` | manifest_id、dataset_version、evaluator_version→evaluation_id/run_id；evaluation.run |
| createContextGrant | POST `/context-grants` | device_session_id、types、targets、purpose、expires_at→grant_id/version；本人且设备有效 |
| stopDeviceAction | POST `/device-actions/{id}/stop` | expected_version/reason→云端停止请求及送达状态；本人/获准管理员 |
| getUsage | GET `/usage` | 时间、组织、员工及游标→原生用量/金额/未知项；usage.read字段范围 |

R01 技术目录使用 `listTechnicalRuns` 读取 `/runtime/technical-runs`。项目、来源和执行状态在原 Run 记录筛选。搜索匹配运行、应用、项目、发起人、业务对象编号及用途。前端使用已获准的项目目录、应用名称和负责人展示名解析 `search_ref`，只参与当前可读记录的匹配。项目范围的全部运行、项目调试、已发布运行和失败汇总与结果列表共用读取水位。分页游标绑定项目、来源、状态、搜索、用途和当前会话范围。运行详情接受原项目编号和来源，读取正文前复验匹配关系。列表和详情都使用当前 `run.read` 或原应用来源授权，结果正文沿用独立权限。

原 Run 读取和应用调试授权均通过后，历史工作流缺少固定执行依据时，`continueRun` 和 `getRunContinuation` 返回 409 及 `DEBUG_CONTINUATION_EVIDENCE_UNAVAILABLE`。原记录与已保存的步骤结果继续按各自授权读取。R04 显示无法继续的原因并保留返回入口。

原调试存在仍待核对的模型调用时，`continueRun` 在提交事务前终止，返回 409 和 `DEBUG_CONTINUATION_RECEIPT_REQUIRED`。R04 提示员工返回原调试查询原调用回执。查到确定响应后可按原版本提交续接。

F08 通过 `GET /applications/{id}?published=true` 读取当前有效发布的触发器声明。接口复验应用和项目读取授权，并核对生效清单中的定义摘要。页面可按只读方式查看发布版本中的 Cron、时区、事件或凭证变量名称。后续草稿使用应用当前修订。定时执行与最近处置继续从 `/triggers` 读取运行侧记录。

`reconcileOriginalWrite` 在查询可信来源前登记幂等命令，绑定原 Run、Wait、预期版本及核查依据。相同命令回读当前原等待，重复请求不再次查询来源。查询在途时回读 `Unknown`。更改原等待、版本或依据后重用幂等键返回冲突。确认结果仍未知时，由员工发起带新幂等键的核查请求。

建单请求关联已发布 `submit-business-document` 节点时，提交前复验该 Run、发起和执行主体、用途及当前授权。来源结果未知时，按原业务请求、步骤、版本和参数摘要读取持久来源记录。将 `ActionResult`、`UNKNOWN_WRITE` 等待、核查 Job 与运行状态在同一运行事务保存。原条件满足后，L17 按原业务键核查，无新写入请求。确认后的原动作结果、等待及核查 Job 在同一运行事务更新。

建单当场收到确定回执后，源回执须与原业务请求和持久源单一致。原执行租约将 `Verified` 的 `ActionResult` 保存为该步骤的结果，并在同一事务提交步骤及运行状态。运行完成规则核验同一环境、组织、Run 及步骤引用。业务状态沿用独立记录。重复提交回读原回执和原步骤结果。

所有错误响应共用ErrorEnvelope。浏览器认证接口登记400/401/403/503，公开登录与回调不要求既有会话，成功跳转及204没有JSON正文。浏览器退出使用当前会话的撤销语义。其余核心写接口使用上节幂等和版本规则；没有外部副作用的只读POST仍执行权限和预算检查，检索中的Embedding另计ModelCall。

FR05 与 FR06 的领域事务设置当前环境和组织范围，范围随事务结束清除。创建单据时，履约角色调用受限数据库函数锁定匹配的原库存事项和原审批，在同一事务读取并核验原审批。履约角色保留对审批表的读取权限，锁定函数只返回其锁定的审批编号。

已发布建单节点保存动作定义版本及来源系统编号。首次出站前，建单请求和 `integration.action_intent` 在同一事务保存，绑定原 Run、Step、审批、稳定业务键和参数摘要；出站请求复用该业务键。来源确认时，同事务保存源事件、来源版本、回执时的来源状态、接收时间及受控回执证据引用，并更新原动作。来源结果未知时保持原动作并继续按原业务键核查。数据权限按环境和组织限制。履约角色仅能更新动作状态与版本，运行角色只能读取 `getAction` 投影所需列。

### 4.2 全域资源与动作目录

下表资源均提供范围化GET列表/详情，配置资源提供POST创建与PATCH草稿（If-Match）；列出的命令使用`POST /{resource}/{id}/{command}`，固定typed输入，禁止通用`execute-anything`入口。GET不得改变状态。审批、发布、撤权、发送和接收分别拥有独立permission action。

访问授权列表需要当前组织的 `access_grant.read`，按资源种类使用当前 `api.read` 或 `tool.read` 限定返回的登记记录。分页游标签名绑定当前会话范围、主体、委托、策略、过滤条件和首读时点。启用授权详情及创建、申请、审批在事务内核验相应动作、原目标版本、消费方及已发布政策。授权开关关闭后，持有当前读取权限的主体可以查看保存的状态。浏览器写入检查 Origin 和 CSRF。申请、审批同时核对路径编号、正文编号和 `If-Match` 版本，缺少 `If-Match` 返回 428。同键同摘要重提记录关联到原授权，并复验当前权限后回读该授权的当前版本。修改同键请求内容返回 409，原命令、审计和决定保留。

`verifyAccessGrant` 使用 `access_grant.verify` 提交核查。服务端复验原批准范围、期限及政策版本，并通过 CP05 读取 `profile_ref` 对应的已发布核查配置。配置匹配原 API 或工具资源、版本、用途和范围。核查命令在同一事务保存待核查授权版本、审计及对应的 Run、Step 和 Job。Run 输入固定原批准决定、授权正文摘要、配置修订及摘要。HTTP 202 对应 `Pending`；授权仍待独立核查结果及后续启用。

授权核查 Worker 使用独立服务身份领取 `access-grant-verify` 队列，核对当前租约及原 Run、Step、Job。已发布的 API 或已启用的工具须与原授权资源和版本一致，Worker 读取当前权限、职责、额度、消费方及配置摘要。通过时同一事务保存核查回执、关联 Run 与 Step 的审计、受控结果及 `Passed` 授权版本，完成原运行。结果记录实际核对的治理依据，授权启用及消费者生效仍需后续操作。

`enableAccessGrant` 使用 `access_grant.enable` 权限，复验当前授权版本、原批准、独立核查的 Run、Step 与 Job，以及当前资源、消费方、政策、额度、期限和配置摘要。命令同一事务更新授权开关，保存 `Pending` 消费方回执、关联审计及 Outbox。消费方实际应用前，授权读取保持 `effective=false`。同键同内容重提读取原授权的当前版本。

`disableAccessGrant` 与 `revokeAccessGrant` 分别复验当前动作权限、原目标读取权限、`If-Match`、原范围和政策编号。停用关闭已启用授权并保留原批准，撤销使草稿、待审批或已批准授权进入 `Revoked`，记录当前撤销主体、时点和审计编号。消费方或资源版本变化后，有当前管理权限的主体仍能停用或撤销。原已批准授权追加待处理消费方回执，原未批准授权保存撤销决定和审计。命令原因、修订、回执、审计和 Outbox 在同一事务保存。

核查待处理期间撤销授权时，当前授权核查状态改为 `NOT_RUN`，原待核查修订继续可查。具备当前租约的 Worker 核对原核查绑定及撤销审计后结束原 Run，Step、Job 和执行尝试进入取消状态，保留原运行事件和撤销关联依据，授权保持未生效。

已登记服务使用 `access_grant.consume` 处理授权变更。Outbox 提供授权编号，消费方锁定当前授权并读取最新待处理回执，核对当前修订后追加 `Applied` 回执及审计。旧事件重复到达时仍读取当前授权。经营指标查询在工具调用与源数据读取时分别核验当前 IAM、资源修订、消费方、启用回执、期限和发布政策。工具还核验参数和门店范围，成功调用记录授权修订及生效回执编号。停用或撤销后的调用依据当前授权拒绝。

FR14的organizations、identity-mappings、workspaces及credential-references目录导出使用POST `/{resource}/export`，分别登记exportOrganizations、exportIdentityMappings、exportWorkspaces及exportCredentialReferences。IdentityDirectoryExportInput保存当前筛选、selected_ids、用途及expected_scope_version，空selected_ids表示当前获准筛选集合。服务端核验当前会话范围和独立导出权限，在一致性读取中生成实际集合与字段政策快照，返回GovernanceExportResult；文件生成及下载分别复验当前权限。目录命令通过ResourceDefinition.collection_commands登记，不要求单条记录的If-Match，保持幂等键、Cookie写入CSRF及来源检查。history附属读取复用AuditPage，审计目录支持object_ref和event_type过滤，敏感证据通过独立受控引用读取。

四类目录的GET `/{resource}/export?request_key=...`只查询当前主体的原导出请求，沿用原目录export权限，返回原GovernanceExportResult；没有原记录时返回404，不创建新Run。GET `/{resource}/export/{id}`读取原状态，GET `/{resource}/export/{id}/content`读取IdentityDirectoryExportResult原JSON。ResourceCollectionRead的lookup_operation_id、lookup_permission和必填lookup_query_parameter共同登记该入口，原请求标识使用IdentityExportRequestKey。每次查询、状态和文件读取均复验当前完整授权范围。

IdentityMappingPage与CredentialReferencePage的total_count为可选nullable IdentityCount。已知数量使用包含零的十进制整数字符串，统计相同事务、筛选、as_of与逐对象当前读取授权下的完整集合，limit及cursor仅控制当前页。前端保留未知总数状态，使用服务端原cursor取得后续页及末页。

FR08 的 `/api/v1/knowledge/submissions` 和 `/api/v1/knowledge/review-queue` 使用 `cursor` 和 `limit` 分页。签名游标绑定当前主体、环境、组织、用途、授权版本与筛选。记录按提交时间降序及提交编号升序查询，后续页沿用首次读取的提交时间上限，审核状态按当前记录读取。`query` 匹配原提交编号、标签、标题、提交人、部门及分类，标点按原文匹配。`total_count` 使用十进制字符串返回当前筛选命中数量，`summary` 返回当前有权读取范围内、提交时间上限以内的各状态数量。本人列表只查询由本人提交的记录，审核队列独立复验审核权限。

FR07模型目录GET `/api/v1/models`的search同时匹配模型名称、provider、model_version及model_id，owner_id与status继续作为独立筛选；分页cursor绑定完整筛选、当前授权范围和as_of，后续页面复验当前权限。POST `/api/v1/models/export`使用独立model.export权限、幂等键、用途、expected_scope_version、当前筛选及目录返回的as_of，服务端固定匹配集合与各模型版本并保存范围快照，返回202和GovernanceExportResult。导出生成及后续结果读取分别复验当前授权与字段政策，撤权或范围变化阻止继续访问；相同幂等键的输入变化返回409。搜索、筛选、分页及导出的实际实现和接收由FR07负责。

ModelVerificationInput中的profile_ref和input_ref引用CP05正式发布的MODEL_VERIFICATION_PROFILE与MODEL_VERIFICATION_INPUT精确asset_revision_id。Profile固定模型修订、完整配置、能力、输入摘要、端点、Tokenizer、容量、计价、预算、有效期及必需检查定义。发布和读取持续验证输入asset_id与内容revision依赖，独立复验当前资产权限、Published状态、用途及政策。Input的JSON Schema由成熟库验证，许可来源固定实际Input content_id，并在实际发送事务复验当前来源、许可、保留及发起和执行主体ACL。公开触发输入沿用已登记ModelVerificationInput，核查结果由原Run、Job及ModelCall产生。

M03的Profile与ModelVerificationInput.scope_ref表示已批准业务范围，当前SIMULATED组合使用organization_id。当前登录选择使用独立SessionScope.scope_id及scope_version，入队保存原认证与完整选择，发送时复验当前任职、用途、policy_version和原选择。新增资源权限之后需要通过正式范围选择入口取得有效SessionScope；业务范围引用保持相同含义。缺少有效会话范围时拒绝发起。

M03费用归属的organization_snapshot_ref及source_ref引用原verification_id对应的不可变verification_authority记录，source_version使用该依据的schema_version。该记录同原Run、Step和Job在入队事务持久保存，包含当时实际认证、执行授权和SessionScope，并验证authority_hash。captured_at使用入队前execution_context.checked_at，原员工任职和岗位取自该SessionScope，未知部门字段保留null。后台执行服务的当前责任与原发起员工归属分别核验，历史费用继续绑定原快照。

U04 可按 `call_id` 读取原员工本人的模型验证费用。原调用、验证依据及 Run 按环境、组织、原 Step、发起员工、模型修订和调用幂等标识匹配。使用原发起员工的当前 SessionScope 和组织 `usage.read`，在原计量读取事务复验用途及当前授权。被授权的单个调用继续由该调用资源的 `usage.read` 入口读取，原供应方正文使用独立结果权限。

M03 必需核查通过后，才能提交 Step 成功并完成原 Run。供应方确认未执行的原回执支持零费用核对及释放对应预占。已取得响应但必需用量缺失时，验证保留 `Unknown`，保存对应核查错误并终止依赖步骤。费用仍为 `null`，未结预占维持 `Open`，后续依据原调用核对。

M03 验证发送资格和取消均锁定同一个原 Run。独立核查服务按原取消事实更新验证状态。未取得发送资格时保存 `NOT_RUN`，已有发送记录时保留对应 `call_id`。迟到供应方回执更新原调用及费用，保持原 Run 终态。整次发送未取得响应时，登记 `SendUnknown`，费用和未结预占保留。进程中断后，仅在原租约到期且仍有未处理的发送记录时恢复记录，继续使用原 `call_id`。

`POST /api/v1/usage/calls/{id}/original-receipt` 允许原验证员工查询已经终止且处于 `SendUnknown` 的模型调用。请求提交当前调用版本和幂等键。CP01 在查单和费用写入事务分别复验当前 SessionScope、原资料访问范围、组织 `usage.read`、模型 `usage_reconciliation.execute` 和当前数据处理政策。供应方请求在事务之外按原 `call_id`、固定端点、原凭证版本和验证有效期读取已保存回执。同键重提回读原调用当前计量。同键输入变化或新键携带旧版本返回 409。获得确定回执后按原计价版本登记原生用量、费用及预占结果，保留原 Run 和验证结论，U04 可读取更新后的计量。仍未取得确定回执时原费用及预占继续待核对。

CP05的内容、版本和依赖操作在调用方事务使用AssetAuthority复验当前主体、资源和动作，依赖逐项取得自身的asset_revision.read授权。当前授权与传入上下文除checked_at以外必须完全一致，身份与会话采用C04受控锁。ACCESS_QUOTA_POLICY版本固定资源及修订、消费方、范围、动作、用途、每分钟请求数量、有效期及每日预算状态。Known预算必须引用实际Active预算并核对批准主体、时点、依据、币种、金额和覆盖期限；Unknown保持null并阻止启用，NotApplicable保留null及原因依据，模型额度要求有效预算。政策读取、当前预算及授权使用同一事务。

L02通过selectSessionScope选择当前会话范围。MembershipView的membership_id、position_id及role_ids为兼容字段，旧记录允许省略或null；SessionView.current_scope可省略或为null。选择输入必须包含实际可信任职与岗位编号，不能从未知字段生成授权。服务端复验当前员工、环境、组织、岗位、用途、有效期与policy_version，再比较expected_scope_version并保存会话scope_id及递增scope_version。未选择时expected_scope_version为null。当前选择到期、岗位失效、撤权、策略变化或退出后失效，需要范围的列表请求明确拒绝。多组织身份禁止默认取第一项membership。单Run接口从原记录读取组织及用途后执行当前权限检查。切换成功后，前端关闭原事件流并清理原范围缓存，之后消费服务端返回的current_scope。

个人记忆内容和提醒设置的PATCH形成新的内容或设置revision，使用update权限并验证当前范围及明确保存意愿。计划PATCH使用update_draft权限，resume绑定当前revision并保存启用授权。个人资源提供固定的附属分页GET，`/schedules/{id}/occurrences`、`/memories/{id}/revisions`、`/notifications/{id}/receipts`分别返回实际执行记录、修改历史及提醒回执，每项具有独立operation_id、权限和输出Schema，继续使用cursor与limit并复验当前父资源范围。具体字段与权限登记于personal.schema.json及personal.resources.json。

工作台通知流建立前核验当前会话范围及通知读取授权。同一范围版本只接受一条连接。当前范围变更后，新连接可以接收当前版本，旧连接结束响应并清理自身发送尝试。释放连接按连接编号核验，旧连接的退出不会释放新连接。已开始的旧范围发送按原尝试和原结果核查，确认仍绑定原会话及范围版本。

通知消费 Run 在 `variables.event_id` 保存权威 Outbox 事件编号。工作台送达 Run 通过 `variables.notification_id` 和 `variables.attempt_id` 关联原通知及原尝试，原通知保留事件编号。消费与送达使用独立的服务权限及内部任务入口。`RunInput.source_event_id` 由已认证触发器入口使用。

L04 使用 `POST /notifications/export` 按当前员工会话、范围版本和 `notification.export` 权限创建受控导出。受理事务固定通知筛选、消息版本、来源和原任务。后台在同一事务领取 Job、复验当前会话及快照的来源授权、保存带摘要的结构化结果并结算原 Job。`GET /notifications/export?request_key=...` 回读原请求，`GET /notifications/export/{id}` 回读状态，`GET /notifications/export/{id}/content` 复验原范围、来源及结果摘要后交付 JSON。下载返回 `Cache-Control: no-store` 并登记审计。

采用队列的任务登记、汇总和明细共同使用 `start_at` 与 `end_at`，起始和结束时点均包含在内。窗口外的新任务记录返回 `TASK_OUTSIDE_OBSERVATION_WINDOW`，已保存的窗口外记录不参与该队列汇总或明细。

本人任务通过GET `/personal-tasks`及`/personal-tasks/{id}`读取，operation_id为listPersonalTasks和getPersonalTask，权限personal_task.read。id始终使用原Run编号，PersonalTaskView保留原Run及四类状态、父子Run和父Step、计划发生记录、云端及设备步骤、事项、成果及含全部子Run调用的分币种费用。请求不接受initiator_id，主体由可信入口确定。服务端在同一as_of水位取得汇总，逐资源复验当前范围，不能因关联而授予内容权限。列表支持execution_state、execution_location、schedule_id与created_after，并使用绑定当前主体及全部过滤条件的cursor分页。金额未知为null，原调用集合快照支持费用回查；个人聚合不创建独立任务状态或重复执行入口。

GET `/sync-batches`及`/sync-batches/{id}`提供跨来源同步批次分页与详情，operation_id为listDataSyncBatches和getDataSyncBatch，权限data_sync.read。id使用原sync_job_id。DataSyncBatchView保存当前范围、原连接、资源版本和完整DataSyncResult，列表支持connection_id、resource_id、status、quality_state及started_after。服务端验证外层与结果内的环境、组织及同步编号一致，来源权限逐项复验；读取不会创建同步或重放业务动作。

N04、N05 使用 `/api/v1/data/batches` 的批次投影。`registerSyncBatch` 登记批次及字段级证据。普通批次在 `SUCCEEDED` 或 `DELAY_RECOVERED` 时更新核验检查点及其版本。其他状态保留现有检查点。定向重放必须引用同一环境、组织和来源的原批次，独立保存重放结果及证据，保留现有检查点和来源汇总。

评估实例由核心`POST /evaluations`创建并启动，operation_id保持startEvaluation。实例命令`POST /evaluations/{id}/start`登记startEvaluationInstance，核验原配置和Run，终态不能重新执行。评估集、评估器及反馈规则通过asset-revisions维护不可变版本，kind分别为EVALUATION_DATASET、EVALUATOR、EVALUATION_FEEDBACK_RULE，内容按QualityVersionContent验证；列表支持kind与project_id过滤，读取复验CP07当前项目权限。实例附属GET提供samples、snapshot、annotations和comparison，snapshot返回单份固定配置，其余使用cursor与limit，comparison必填baseline_id。验收与移交分别提供固定任务集合及决定、回执读取，保留原分母和证据版本。具体字段及独立权限登记于quality.schema.json和quality.resources.json。

评估输入和固定样本集通过 `asset-contents` 登记 `EVALUATION_SAMPLE_INPUT` 与 `EVALUATION_SAMPLE_SET`。评估输入使用共享 `RunInput` 的正文、原件和变量，认证事件由原触发器入口登记。评估集 `source_set_ref` 使用原集合的已发布资产修订编号，依赖清单保留原集合的 `asset_id` 和修订。校验、审核、发布及发布正文读取都复验这一绑定与输入来源授权。

应用提审回执及 `ApplicationView` 提供 `evaluation_manifest_id`。核心 `startEvaluation` 可使用该编号受理评估。事务复验 `evaluation.run`、原项目及应用访问、评估资产和样本来源；评估记录与原 Run、初始 Job 同时提交。快照读取使用 `evaluation.read_snapshot`，并检查同一评估的原配置、依赖和当前授权。发布指针仍由独立评估及签核的原回执控制。

输入 Schema 回归使用已发布的 `EVALUATION_SCHEMA_RULE`。规则必须覆盖原集合的每条样本。独立服务通过原员工委托取得 `evaluation.execute`，复验原候选、委托、输入和来源后领取同一 Job，并在同一事务保存逐项观察、评估报告与原 Step 回执。评估结论保留通过或失败，Run 表示执行是否完成。普通 Run 成果只提供评估编号与结果摘要的核验回执。`GET /evaluations/{id}` 使用 `evaluation.read` 读取结论与汇总，`GET /evaluations/{id}/samples` 使用 `evaluation.read_samples`，支持按状态筛选及按初始或已完成快照分页。每次读取复验当前授权及所用来源。输入 Schema 回归证据用于规范检查；业务验收及发布使用各自要求的任务证据和独立签核。

SIMULATED 组合通过 `--evaluation-worker-subject` 配置专用身份。首次启动登记服务责任归属，评估资源权限和委托由独立授权记录提供。调度只检查该身份当前授权的评估，匹配原发起人、环境、组织、用途和已发布规则。原 Job 可领取时进入 Runtime 的租约及 fence 流程；重复轮询、进程恢复及并发领取使用同一持久 Job。凭证轮换期间继续检查当前身份，恢复组合时保留原服务账号及授权。

工作流输出评估通过发布的 `EVALUATION_WORKFLOW_RULE` 固定样本预期输出。受理和读取复验候选版本的工作流修订、输入输出 Schema、资产来源和全部样本摘要。服务在当前委托下读取原评估 Run，凭原 Job 租约为每条样本创建子 Run，使用同一运行引擎执行并保存步骤与终态结果。实际输出摘要与预期相符且子 Run 成功时计为通过。失败结果保留原分母；父 Run 的报告回执复验每条样本对应的子 Run、候选及持久结果。当前工作流输出规则执行可独立完成的节点，需模型、人工处理或原件的样本由相应能力接入后执行。独立签核保留自身验收条件。

`POST /applications/{id}/review` 使用 `application.review`、`If-Match` 和幂等键。当前员工还需具备应用、项目、评估及其各项来源的读取权限。签核事务锁定当前待审修订，复验同一候选的独立验收评估及实际工作流证据，确认员工与应用负责人、创建人、提交人及评估发起和执行人员相互独立。批准要求评估通过、必需项通过及完整证据。原请求重提复验当前授权和证据后回读原决定。详情、历史版本及目录读取同一签核记录，批准后的应用继续等待发布命令。

`POST /applications/{id}/publish` 使用 `application.publish`、`If-Match` 和幂等键。发布事务核对原签核、当前候选、实际评估回执及固定资产版本，在同一事务保存发布清单和当前环境指针。相同请求复验当前权限与来源后返回原发布。应用详情和目录按当前读时点投影最新指针，新草稿保留该指针及其发布修订。

`POST /runs` 使用已发布工作流时，准入事务锁定当前应用的发布指针并复验执行权限、固定配置、输入输出 Schema、工作流与依赖。Runtime 提交原 Run、执行步骤和首个 Job 后，复验当前授权并领取原 Job，保存同一 Run 的执行结果。相同请求根据原输入摘要和原执行主体查询已登记的 Run。尚未领取的原作业可用同一请求继续执行，已终结的原 Run 可回读。后续草稿和新发布各自保留其版本。

| 资源 | 命令及必要附加字段 | 结果与消费者 |
|---|---|---|
| organizations | verify/disable/export；来源、类型、当前版本和决定 | 组织映射及来源核查；G01/G02 |
| identity-mappings | verify/correct/disable/export；HR/IAM源记录、替代关联、原决定及证据 | 稳定员工身份、时效任职、认证和策略版本；G01—G03 |
| authorization-roles | approve/disable；权限集合版本、职责分离及可授予范围 | 原决定及当前策略；G04 |
| service-identities | verify/delegate/revoke；用途、部门、责任人、成本中心、预算及期限 | 服务主体与原员工委托；G05及后台任务 |
| workspaces | verify/disable/export；成员时效、共享及变更政策 | 工作空间与独立资源授权；G08 |
| resource-authorizations | approve/verify/enable/disable/revoke；主体、资源版本、动作、范围、用途、期限和原决定 | 申请、批准、生效、撤权及消费者回执；G04/G07/L08 |
| credential-references | rotate/verify/recover/revoke/export；凭证及版本引用、核查和恢复依据 | 凭证元数据与逐消费者实际结果；G06/M08 |
| projects | submit/review/publish/disable；revision、reason、evaluation_ref | 不可变manifest及当前指针；开发、运行 |
| applications | submit/review/publish/disable/copy-workflow-package；revision、reason、evaluation_ref、来源修订、目标编号和应用包 | 发布清单、当前指针及独立草稿；开发、运行 |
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
| asset-deliveries | receive；delivery_id、revision、receiver_id、决定和证据 | 独立交付回执的分页与详情读取，路径和正文标识一致，当前接收人读取原成果后接收；S/W/D |
| evaluations、acceptances、handovers | start/review/record/receive；固定集合、逐项证据、接收人 | 质量及独立维护证据；J/B |
| adoption、value-records、support-items | record/verify/confirm；task_cohort、cost_ref、finance_ref | 采用与财务认可；B/I |
| schedules、memories | pause/resume/delete/acknowledge；version、source_ref、reason | 未来触发与来源删除分别处理；W |
| notifications | pause/resume/delete/acknowledge/delivery-receipts；阅读使用当前version，送达追加原attempt、displayed_revision及source_request_ref | 本组织内的本人资源，送达与阅读分别保存；W、H、L |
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

规则定义使用同一 `rule_id`。`PATCH /rules/{id}` 核对 `If-Match` 后建立新草稿修订，清除当前修订的验证状态。已发布修订由发布命令保存，并通过 `GET /rules/{id}?revision=...` 按该修订和当前资源授权读取。发布事务检查规则修订与验证状态，保存原发布回执及原因、兼容依据、影响范围和复核意见。同一发布键绑定完整请求，并发重提只回读原回执。修改草稿不改写已发布修订。

规则创建及草稿修订接受 `ActionDefinition` 作为 `definition`。动作候选读取同时核对工具与来源的当前读取授权和共同范围，以工具 `resource_id`、当前目录修订和对应启用的版本记录，以及已通过配置核验的来源 `resource_id` 确认引用。规则回读保留完整定义。动作的审批、前置条件、请求及结果验证继续作为正式发布和执行的必要条件。现有数据来源列表和详情同时返回来源标识及稳定 `resource_id`，普通配置修改和命令重提使用同一资源编号。

FR19 课程目录按已发布状态、当前组织和岗位返回课程，学习状态筛选只使用当前员工的学习记录。课程详情和题库返回本员工、本课程的 `latest_attempt_id`，答卷读取另行检查授权。组织级答卷读取授权仅能读取本员工答卷，单份答卷需要指向该答卷的独立授权。

通过考核且章节进度达到 100% 时记录课程完成，未通过时记录需复训。当前学习状态与新答卷在同一事务保存，历史答卷、题库版本和原题依据保持可查。旧答卷缺少逐题来源字段时返回 null。提交和回读时间统一使用 UTC。

governance.schema.json及governance.resources.json将审计事件、告警和费用更正分别登记为独立只读资源与固定命令。审计export创建受控导出任务，correct追加关联原事件的更正。告警acknowledge记录当前确认人及响应计划，resolve要求恢复证据、复验及未完成事项快照。费用correct追加原call_id及correction_version的更正，verify由独立核查权限确认、拒绝或要求补充证据。三类资源没有PATCH，原始事件与用量保持可追溯。费用未知金额保持null，Verified需要核查记录和确定金额，Resolved要求实际恢复、复验且没有未完成事项。当前命令归属按各资源的业务责任执行，表格共同列出的命令集合完整保留。

首次费用更正使用POST `/usage-corrections`，operation_id为createUsageCorrection，201返回追加记录，输入的expected_version匹配原call_id当前版本。已有更正通过correct继续追加后续correction_version，路径对象、输入call_id及原调用关联必须一致。两个入口均执行当前权限、幂等和唯一更正版本检查，已有证据继续保留。

metering.schema.json及metering.resources.json登记六类资源十五项操作。预算创建生成Draft及首份Pending调整申请，limit_amount保持null，申请总额度与已批准额度分别保存。request追加调整，approve核对申请及范围两个版本，并由具备独立权限的当前主体批准或拒绝。服务端验证申请人不能批准本人申请、父子范围与币种一致、期限和范围包含关系、无循环父关系，并固定scope_id顺序锁定全部适用预算。每个call_id在多个范围反映同一费用，不能跨父子范围累加为新增消费。已发生金额允许超过额度，继续保存真实金额并限制新增消费。

ModelCallView保存可信历史归属、固定模型及计价配置、原供应商请求、Run/Step、Trace、发送和计量独立状态、受控原件、预占及核对更正关联。读取按当前资源及字段权限复验，列表查询不能改变历史归属。MeteringNativeUsageEntry固定source_field、native_unit、category、accounting_role、included_in及依据。SUBSET列出已包含的原字段，TOTAL、SUBSET与独立原生单位不能简单相加；服务端核验分类关系不存在自身引用或循环，字段及单位与口径版本一致。Known有真实数量与依据，Unknown保留null及原因，NotApplicable保留null和不适用依据。core.NativeUsageEntry继续读取历史Known/Unknown格式，新增分类可明确保存，不适用必须包含完整依据。

PricingVersionView固定计价版本、币种、原生单位、单价、计价单位数量及有效依据。BillLineView保存原始账单行、来源版本及可核对的call_id；未匹配行保留Unmatched，不能任意归入员工。PROVIDER_USAGE与RESOURCE_ALLOCATION分别保存，资源分摊需要批准规则和资源账单依据。UsageReconciliationView固定原调用版本、原生用量和费用来源，费用更正继续追加usage-corrections。相同call_id只核对一次原费用，追加更正保留原件及版本，不能重发模型请求取得用量。

fleet.resources.json为六类终端资源登记固定读取和命令，context-grants创建与device-actions停止继续使用核心接口。设备创建及enroll验证设备密钥引用、证明和管理政策；桌面会话创建从可信入口确定员工，输入仅选择当前设备及OS会话。client-releases注册签名包及固定兼容清单，certify按全局入口、内容指导、口述录入及自动动作分别记录，deploy固定设备集合及安全停止依据。certifications与install-receipts提供独立分页读取，下载、安装与能力验证分别具有证据，Verified要求签名与能力证据。设备连接状态、服务撤权、云端送达、本地停止及清理分别记录；reconcile仅核查原请求，不恢复旧许可或重发动作。Y22/Y23会话复核和导出使用独立权限。

领域特有采购、召回、会员、随访与处方动作由ActionDefinition登记目标接口及专业规则，复用prepare/execute/query协议；发布前须有精确JSON Schema及真实源端点，UNKNOWN阻止该动作启用。FR16预测服务保持INACTIVE。

verifyResourceAuthorization使用202返回ResourceAuthorizationView。verification_run_id、verification_step_id及verification_job_id为可空可选字段，历史记录可省略。新的Pending核查在同一事务创建Run、Step和Job并返回全部关联，后续Passed或Failed保留原关联。核查状态读取继续复验当前授权，恢复及读取原结果沿用原任务。

work_item.return使用ReturnResourceInput、work_item.return权限及当前If-Match，将AwaitingReceipt或InProgress岗位任务转为AwaitingAssignment。当前owner、原期限、原结果及父事项责任保持原记录，重新分配和接收通过各自命令执行。退回理由与依据、不可变修订、统一审计及幂等回执在同一事务保存，重复请求读取原回执。事项、交接、原来源权威及通知分别按所属验收核查。

模型导出Worker通过内部model_gateway.export_authority固定可信认证、完整执行上下文、原SessionScope及各自版本，原export_binding的六项范围与任务编号通过完整复合约束关联。authority_hash同时绑定原请求摘要及固定模型集合。Worker同事务调用validate_current和require_current_authorization，复验当前model.export、集合逐项model.read及SESSION原Scope的当前有效性，Bearer按原认证和当前权限复验。认证关联元数据通过数据库最小列权限读取，公开导出DTO及受控结果线格式保持现有定义。历史Pending缺少身份依据时返回正式Unknown及原错误依据，继续执行需要原认证与授权记录。字段及摘要组成见protocol-decisions，0038前向迁移及实际消费由模型负责人实施验证。

ArtifactCreateInput.source_refs及ArtifactView.source_refs的UUID引用原source_run_id中的不可变runtime.result.result_ref。每项读取验证当前Run及资源权限、固定Schema、内容摘要和完整范围，并将解析后的固定依据保存至CP05的Artifact内容。ContextReference继续验证文档版本、chunk与当前ACL，确定性工具结果验证正式源版本及当前授权。来源失效、撤权或不在原Run时立即拒绝相应采用、交付与下载，原object_ref的上传及原件授权另行持续验证。

### 4.3 SSE与事件身份

模型导出Worker的结果创建继续严格检查原AuthenticatedIdentity和原SessionScope ID及版本。历史run.read、取消和result.read在当前Scope ID或版本变化后，按原员工、环境、组织、任职、岗位及用途相同的业务范围恢复访问，并复验当前身份及源授权。Ready结果保持历史可读，Pending缺少原认证依据时继续执行仍要求原执行资格。

`Content-Type: text/event-stream; charset=utf-8`、`Cache-Control: no-store`，反向代理关闭响应缓冲。每个事件使用稳定event_id作为SSE `id`，`event`为事件类型，`data`为一个StreamEvent JSON；事件块由空行结束。心跳使用注释`: heartbeat`及空行，不把心跳作为业务完成。[WHATWG SSE规范](https://html.spec.whatwg.org/dev/server-sent-events.html)

事件类别为`run.snapshot`、`run.state_changed`、`step.started`、`step.waiting`、`step.updated`、`message.delta`、`message.updated`、`message.completed`、`reference.available`、`action.updated`、`usage.updated`、`audit.updated`、`run.finished`。它们是客户端投影事件，关联PRD中的task_created/task_finished等权威事件，不替换原事件。

`run.*`事件的data.kind为snapshot，携带RunView；`message.delta`使用delta结构；其余事件使用resource_changed结构。step.started/step.waiting/step.updated→step、message.updated/message.completed→message、reference.available→reference、action.updated→action、usage.updated→usage、audit.updated→audit，由共享Schema强制限定。result_ref由readResult读取指定不可变版本并再次授权；不透明标识绑定环境、组织、Run、对象及版本，禁止指向任意外部URL。当前版本变化不能改写已签发结果引用，原件删除返回410。

step.started只在步骤进入Running时发布，step.waiting只在进入Waiting时发布。step.updated覆盖Ready、Running、Waiting、Succeeded、Failed、Skipped及Cancelled的其他版本更新，包括终态、等待解除、输出及证据更新。三个事件均绑定resource_type=step，结果Schema为urn:senly:lld:runtime:1.0.0#/$defs/StepResult，data.object_id与step_id相同，data.version与结果version相同，环境、组织及Run与事件一致。生产者在同一事务保存结果版本与事件。消费者读取不可变结果、验证当前范围及上述关联后更新步骤，再推进cursor；终态步骤不重新执行，迟到证据只追加相应版本和核查记录。

message资源使用MessageResult，包含status、content_ref、reference_ids、verified、summary、next_part_index。content_ref通过readResult读取ControlledResult，schema_id固定为urn:senly:lld:shared:1.0.0#/$defs/MessageContent，schema_version固定为1.0.0。MessageContent保存environment_id、organization_id、run_id、message_id、message_version、text及next_part_index，text为当前资源版本的累计正文，允许尚无文字的空字符串。正文的范围、消息编号、版本及next_part_index必须与同水位MessageResult和ResourcePointer相符。读取和应用前复验当前权限，全部正文读取完成后替换投影并从next_part_index消费后续增量。message.completed只引用Completed且verified=true的结果，content_ref为已验证全文；Streaming/Interrupted保留部分内容且verified=false。reference资源使用ContextReference。readResult及正文读取都必须验证结果范围，message_id/reference_id必须等于事件object_id；其他资源按发布注册表内对应Schema返回，缺少Schema不得发布该事件。

message.updated登记Streaming、Completed或Interrupted的消息资源版本更新。取消、到期或失败时，生产者与终态Run、消息结果、累计正文及Outbox在同一事务保存Interrupted版本并发布message.updated，保留已有正文、next_part_index及verified=false。message.updated本身不增加正文；message.delta继续表示实际文字增量，message.completed继续要求Completed且verified=true。SchemaRegistry.decode_message_event_result读取事件固定引用及content_ref，校验两份ControlledResult的Schema版本，再核对消息编号、正文环境、组织、Run、message_version与data.version，以及两份结果的next_part_index。全部关联校验完成后才返回消息与正文，消费者更新投影后推进cursor。读取期间仍须复验当前权限。

sequence按Run事件流从1递增，以十进制字符串编码；event_id用于重复判定，aggregate_version使用当前Run版本，资源版本由data.version独立表达。message.delta含message_id、delta及part_index；message.completed包含已验证全文content_ref、引用和最终摘要。授权变更终止流并要求重新认证，不能继续推送缓存正文。

getRunSnapshot在一致性读取中返回RunSnapshot：run含snapshot_sequence/cursor，resources枚举该水位全部当前可见的step/message/reference/action/usage/audit版本。消息正文包含截至该水位的完整累计内容及next_part_index，待人工条件由step结果提供wait_id和当前期限。资源清单、正文版本与水位来自同一持久投影，不能混合新旧读取；初次进入、序号缺口和410均通过该接口重建页面。RunView单独读取用于状态摘要。

每个StreamEvent.cursor由服务端签发，绑定当前主体、环境、组织、Run及事件sequence。客户端只在该事件已应用后保存cursor。Last-Event-ID与cursor并存时必须映射到同一事件位置，否则400；游标过期返回410 `CURSOR_EXPIRED`及getRunSnapshot操作提示。validateStreamCursor提供普通HTTP状态检查，事件订阅仍重新授权，检查成功不授予持续权限。保留期限由数据策略配置，未配置不得开放对应生产流。心跳建议15秒、无数据读超时45秒；客户端恢复只重读持久事件，不重新创建Run。

SIMULATED 组合按消费服务标识在私有恢复文件保存各自的游标签名密钥。服务初始化按标识加载密钥，重启保留已签发游标适用的原密钥。恢复时支持八项和九项历史数组，保持历史消费服务与密钥绑定。八项格式仅补充访问授权服务的密钥。原 Run 归属核验通过后，更新私有恢复文件并启动服务。消费服务集合不一致、密钥重复或长度不符合要求时，停止启动。

StreamEvent与内嵌RunView的environment_id/organization_id/run_id必须一致；snapshot_sequence等于当前事件sequence，version等于aggregate_version。事件、资源版本及累计消息内容在同一事务提交，出站使用Outbox；这些跨字段及存储约束由服务端语义校验承担，JSON Schema类型通过不能替代该校验。

节点受控输出通过readResult读取，内部保存使用runtime.result.resource_type=step_output及所属step_id，输出version独立于步骤投影version。StepResult.result_ref绑定该输出的原结果引用，schema_id和schema_version来自发布依赖固定的输出Schema。结果保存和读取均核验环境、组织、Run、Step及当前资源权限，输出内容执行对应Schema校验。step.*事件与RunSnapshot的步骤投影继续使用step及StepResult，内部step_output只参与受控结果保存和读取。公开ControlledResult继续包含result_ref、schema_id、schema_version及content。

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

### 4.5 MCP Python SDK与受控连接器

采用HLD OSS01，SDK在所属源系统连接器进程创建MCP客户端或获准服务端。工具管理员登记server身份、允许传输、目标地址/启动命令、协议版本、工具名及输入输出Schema摘要，发布至既有ToolDefinition和manifest。Streamable HTTP通过当前认证及目标白名单连接；stdio仅运行已登记的固定程序及参数，进程身份、环境变量、目录和网络范围受执行Profile限制。客户端不得根据用户或模型文字启动任意server或跟随未登记重定向。

list_tools发现结果属于待审核定义，Schema或工具版本变化需重新验证和发布。每次call_tool前执行CP03参数、当前授权、用途、原审批、版本、预算和action_id检查，调用使用最小委托身份及剩余期限。SDK结果通过成熟协议实现解码，再校验登记输出Schema和业务状态；协议成功不能替代源业务回执。远端isError、连接失败、取消与超时分别保存原请求结果，发送后无法证明源效果时登记Unknown并查询原请求。外部写入不因MCP重连或HTTP重发而再次发送，必须验证实际SDK和传输层重试关闭。

普通 MCP 调用与 JSON-RPC `tools/call` 共同核验当前登记服务的调用范围。服务为 `ReadOnly` 时，在发起工具调用前拒绝 `Write` 工具，普通调用返回 `403`，JSON-RPC 返回 `MCP_WRITE_SCOPE_DENIED`，并记录服务版本及工具编号。只读工具继续执行自身授权和参数检查。

连接器持有凭证引用，运行Worker与renderer只取得工具身份和受控结果。会话ID限当前环境、组织、server及委托有效期，撤权或server停用后关闭会话并拒绝新调用。协议会话恢复只允许读取原结果；SDK任务状态不得建立新的业务Run。模型调用和MCP中的模型化工具子调用仍经CP01独立计量。准入、发送意图、回执和当前错误按原Step及action_id关联，敏感内容存受控对象。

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

项目和应用草稿通过 `/projects` 与 `/applications` 创建、查询及修改。详情可用 `revision` 回读固化配置。修改请求以当前 `If-Match` 版本为条件，先核对项目范围、配置用途、负责人任职及 Schema，再追加修订并推进当前版本。写入回执标记原修订。列表以当前资源授权、查询条件、首读时点和签名游标分页，读取应用也需要所属项目的当前读取权限。发布仍由本节评估、复核及发布决定控制。

D01 的 `debug_run_count` 由运行服务统计目录首读时点内、当前发起人和执行主体在当前环境、组织及用途登记的调试 Run。读取项需同时具备项目读取、应用读取和应用调试权限。具备可统计应用时返回十进制字符串，无可统计应用时返回 `null`。`DEBUG_RUNS_DESC` 按数值排序，没有统计值的项目显示在最后。游标复验当前可调试应用权限集合。

`POST /projects` 可传入 `template`，固定起始项目和应用的标识及当前修订。服务端核对项目创建、应用创建和两个源资源的当前读取权限，确认源应用归属指定项目，并锁定两个源修订。创建事务保存独立项目和应用草稿及原请求回执。应用草稿保留配置、输入输出 Schema 和依赖的版本引用，渠道登记、发布、评估及运行记录保留原资源归属。项目的业务分类、研发团队和目标保存在项目修订中。

D02 通过 `PATCH /applications/{id}` 保存 `ApplicationDefinition.inference_policy`。主模型和备用模型以资源标识与修订号固定，并分别匹配同一应用定义的依赖清单。写入事务复验应用所属项目及模型读取权限，查询当前环境和组织内的不可变模型修订。策略记录温度、最大输出 Tokens、整体超时秒数和两位小数的 CNY 金额字符串。应用读取 `configuration_checksum` 取当前读取修订定义的 SHA-256。草稿保存后的发布授权、容量和预算检查由发布和运行入口分别执行。

D02 的 `ApplicationDefinition.dependency_bindings` 固定 Skill、企业知识和只读工具，并保存工具登记的凭证引用。三项资源及修订需与应用依赖清单一致。写入事务复验 Skill、知识及工具读取权限，企业知识沿用资料访问政策与有效期，工具引用需匹配当前登记的只读工具修订。实际工具调用仍由 CP03 核验授权。应用草稿可记录当前授权可读取的源草稿，发布须按原发布门禁核验所有依赖状态及使用授权。D02 的 Skill 入口将固定修订传给详情和配套文件读取。

应用的 `input_schema_ref` 和 `output_schema_ref` 指向类别为 `APPLICATION_SCHEMA` 的不可变资产正文。登记时按 JSON Schema 2020-12 元规范校验，正文沿用资产内容摘要及读取授权。通过应用草稿接口替换引用时，事务内核对正文类别、版本、环境、组织及当前读取权限。页面按应用修订读取两个引用，分别展示读取结果与权限状态。已有草稿保持原引用，历史修订可继续查询。

D03 通过 `POST /applications/{id}/debug-runs` 运行 `schema` 或 `workflow` 范围的调试。入口核对应用调试、应用和项目读取及输入资产读取授权，固定当前草稿修订、配置摘要与 Schema 内容摘要。`workflow` 同时校验已保存的工作流图，读取固定输出 Schema，并复验共享工作流的资产修订和正文权限。

当前执行器支持开始、模板转换、条件分支、列表处理、流程输出和对话回复，运行图使用唯一入口和唯一终点。开始节点使用已登记的 JSON Schema 2020-12 验证输入并保存具名变量。模板及输出配置只能引用当前节点的上游，单一引用保留 JSON 值类型，嵌入模板的引用参与文本渲染。流程输出和对话回复使用固定的输出 Schema 校验。

列表节点读取已固定的上游数组，依次应用字段比较、稳定排序、数量限制和字段提取。数值按数值排序，文本按字符排序，相同值保持原顺序。空列表是有效结果。配置无效时在创建 Run 前拒绝。执行中遇到非数组、缺失字段或不同类型的排序值时保留原输入、记录错误字段及原数组位置，等待该结果的节点保持未执行。输出为 `items`，由常规节点结果和历史回执读取。

D03 模型节点从原应用修订固定主模型、预算、计价上限、超时及输出预留。CP01 在发送前复验原步骤租约、启用修订、已发布验证配置、应用授权、处理区域及数据政策，并使用已验证的容量和 Tokenizer 核算输入。D03 提交步骤与处理中回执后调用供应商，收到结果后以同一原租约提交节点结果。输出支持文本、JSON 和节点登记的 JSON Schema。计量、供应商回执及应用结果分别记录并使用 `call_id` 关联。发送结果未知时保存原调用标识，当前节点失败，下游保持未执行。处理中重复请求回读同一 Run。

D03 发起人可调用 `POST /applications/{id}/debug-runs/{run_id}/resume`。服务复验应用、项目、原数据来源、原任职和模型调用授权，读取原 Run 固定的工作流图、Schema、推理策略、输入及步骤检查点。有效租约内和终态请求返回当前回执。只有仍在执行且租约过期的原模型步骤可以增加 `fence` 并继续。原 Step 尚未登记发送时可以发送一次。原 `call_id` 已有确定回执时，使用该回执提交当前 Step。原调用处于 `Sending` 且无确定回执时，登记 `SendUnknown` 并结束该 Step，下游保持等待。

后台 Worker 在本环境及组织范围检查 D03 已过期的模型步骤租约，按同一作业与检查点恢复原 Run。手动恢复和后台领取使用同一范围约束及 `fence`。后台读取专用表登记的原认证身份，复验会话、任职及原授权。继续发送、读取供应商结果和提交步骤前均核对当前权限和租约。原会话或授权失效时保留原作业，至 Run 期限按运行服务结束。仍持有有效租约的执行者继续处理原步骤。

CP01 在新模型请求登记发送的同一事务内复验并续租，租期取当前调用超时加五秒与三十秒中的较大值，并以原 Run 截止时间为上限。续租保留当前 `fence`，回读已登记调用沿用原发送记录。Agent 恢复时按原 Step 和轮次回读调用，以及由原提案绑定的工具观察。动作查询观察使用 `ActionResult` 读取已保存内容并生成与初次发送一致的模型输入。Agent V2 的规划及执行结果使用原调用回执，恢复时继续复验固定 Skill 和当前读取权限。

`GET /applications/{id}/debug-runs/{run_id}/calls/{call_id}/original-receipt` 读取原调试调用的计量，返回 `ModelCallView` 和 `ETag`。当前发起人须拥有原任职、应用调试、项目和原资料读取、模型读取及组织用量读取权限。对同一路径提交 `POST` 时同时复验模型的 `usage_reconciliation.execute`，并校验 `If-Match` 和 `Idempotency-Key`。CP01 从原 Step 绑定的模型启用记录读取已验证的供应商端点与查询期限，通过原凭证版本查询同一 `call_id`。确认回执后按原计价追加用量、更新费用和预算预占。发送状态仍未知时保留未结计量。查询和计量变化不重新激活原 Run，下游保持原执行状态。

后台 Worker 按环境和组织归集已到期或取消的 D03 Run 中仍处于 `Sending` 的调用。选择范围由原应用、原 Step、已登记模型节点及调用键限定。CP01 持有原 Run 的事务锁后复验并将尚未确认的发送登记为 `SendUnknown`，费用保持未知，原预算预占等待证据。迟到的确认回执和人工查询都沿用原 `call_id`、原计价和计量状态更新。D03 节点详情显示中断节点最近一次已登记发送的调用编号和当前状态，当前获准员工可使用原回执查询。D03 保留 Run 和下游步骤在到期或取消时的执行状态。

关联调试执行模型节点时，CP01 核验已保存的 `continueRun` 关系、原修订和原调用的发送状态。普通模型按节点匹配，多轮 Agent 按节点与轮次匹配。已确认的完成响应须与原调用键、请求摘要、模型修订及请求编号相符。复验当前执行租约、模型与预算权限、来源和处理政策后，关联节点引用原 `call_id`、响应及证据，费用仍归原调用。尚未发送的步骤和轮次在关联 Run 登记自身调用。缺少确定响应的已发送轮次等待原回执核查。

D03 在原工作流执行依据中保存 `agent` 节点的固定工具目录摘要及允许编号。模型轮次的调用标识包含原 `step_id` 和轮次。CP01 继续按原模型、预算、权限和租约处理。原动作读取共用 `/actions/{id}` 的领域查询及 `ActionResult` Schema，Agent 另行核对 `action_id` 来自该节点声明的原输入引用。关联 Run 读取已保存的原工具观察，复验工具编号、轮次、参数及当前权限。原调用已确认且尚无工具观察时，关联 Run 按当前授权完成只读查询并绑定原调用。D03 的节点输出返回轮次 `call_id`、工具编号和持久观察编号。调试终态中的未知模型调用可按原调用查询。

`agent-v2` 的调试读取 F02 保存的 Skill 编号、固定模型和迭代上限。应用依赖固定 Skill 与 ContextProfile 的修订，ContextProfile 同时属于 Skill 的发布验证依赖。启动核对发布状态、角色、用途、权限、预算及容量。原 Run 保存两个资产的编号、修订及摘要和 Skill 文件清单摘要。规划读取输入 Schema 校验后的变量和获准 Skill 的 `SKILL.md`，之后的每轮只发送本轮选中的入口文件和同一 Run 的前序执行结果。CP01 分别记录每轮调用和费用，D03 回读调用编号及 Skill 修订编号。会话记忆、Skill 外部工具和资料适配继续由各自的策略和服务负责。

D03 的问题分类和参数提取均通过 CP01 使用固定的模型修订、预算及当前调用授权。问题分类节点把 F02 已登记的分类作为输出 Schema 的枚举。通过校验后，`category` 写入原节点结果并作为该节点的分支决定。参数提取的 `Function Calling` 配置按 `字段:类型` 声明必需字段并生成输出 Schema，拒绝缺失、额外以及类型不符的字段。通过校验的参数写入节点的 `output`，供下游引用。无效输出结束当前节点，保留原调用及错误字段，下游保持等待。D03 历史回读同一结果及分支状态。

条件节点使用已保存的比较运算和上游变量生成 IF 或 ELSE，把比较输入及决定写入同一节点的原结果。调度读取该结果和固定连接，等待所有直接上游确定路径。有已选中连接时调度当前节点，全部连接未选中时保存 `Skipped` 并跳过作业创建。未选中状态沿后续连接传播，汇合节点读取本次已激活路径的原结果。比较值配置无效时拒绝创建 Run，实际输入无法比较时以失败状态结束当前 Run。历史回执保留各连接的 `Selected`、`Skipped` 或 `Pending` 状态。

变量聚合使用 F02 当前修订中的分组、上游变量引用及输出类型，按配置顺序读取原 Step 结果。D03 的节点回执列出每个来源及 `Succeeded`、`Skipped`、`Missing` 或 `Failed` 状态。数组保留已完成来源的取值及原顺序，对象合并各来源的字段且要求字段名唯一，标量需要一个已完成且类型符合的来源。已跳过来源保留于回执。缺失、失败、重名字段或类型不符时结束聚合，下游保持等待。成功结果使用 `output` 供下游引用。

F09 变量声明随工作流草稿修订保存，包含名称、作用域、类型、是否必填、用途和可选默认值。保存显式提供 `variables` 时更新声明，旧版编排请求省略该字段时保留当前修订的声明。D03 执行时读取固定修订，对输入应用默认值和类型校验，并继续使用 D02 输入 Schema。`env` 读取草稿中已登记的环境默认值。`conversation` 读取经类型校验的会话快照，未保存的变量使用草稿默认值。系统变量通过 `sys` 读取原 Run 的身份和范围，D03 不接受客户端设置系统变量。包含点分隔符的名称优先匹配最长的已登记名称，其余字段按对象路径读取。

应用的工作流视图在 `system_variables` 返回服务端维护的只读声明，包含员工、Run、组织、应用及会话编号。该字段从新建应用起即可读取，值由 D03 执行时从原 Run 取得。草稿保存拒绝新声明、改写系统声明及新使用保留节点编号 `sys`。历史上编号为 `sys` 的节点保留原引用，在该图中继续使用该节点作用域。旧草稿中的一致声明可随旧客户端请求提交，新修订使用服务端目录，历史正文及摘要按原记录读取。

凭证变量仅登记环境作用域的受控引用，工作流表达式不能读取凭证变量。环境模型变量登记模型编号及修订，D03 调用前与当前应用的固定推理策略比较。发布环境绑定及工具凭证消费使用相应的准入和权限检查。

D03 的 `variable-assigner` 与 `assigner` 均使用 F02 保存的目标、赋值方式及值。目标须为声明的 `conversation` 变量，追加适用于数组，覆盖及追加均校验目标类型。绑定可使用 JSON 值或经上游检查的表达式。步骤结果以 `value` 保存更新后的值，下游表达式读取当前 Run 中更新后的 `conversation`。

D03 按原 Run 的应用、会话、发起人、执行人和用途读取会话状态，并保存该 Run 的会话快照。继续执行读取原快照。会话更新、快照、原 Step 结果、租约及事件在同一事务提交。更新按快照中的会话版本核对当前版本，冲突时记录字段及版本错误，下游保持等待。原请求的重提仍返回原 Run 结果。

D03 的 Web 应用确认节点固定接收员工、表单与期限。执行到该节点时，将原 Run、节点、参数摘要、责任员工、配置修订及上游过程写入等待和受控结果，释放当前作业并保留下游依赖。R03 使用 `decideWait` 处理原等待，复验决定权限、责任人、参数摘要、等待版本、期限以及发起时登记的应用和来源授权。批准后以原 Run 的固定工作流及输入输出 Schema 继续执行，退回时原 Run 结束为 `Rejected`。重复请求回读同一决定回执。当前 D03 支持单个 Web 确认节点及批准、退回操作。

批准后的模型步骤以原 Run 的图、推理策略、预算和输入输出 Schema 创建执行租约。R03 决定及下一步租约事务提交后，CP01 复验原发起人的认证会话、任职、用途和原依赖授权，再发送请求。模型费用归属原 Run 创建时记录的发起人及任职。原会话凭据摘要与任职快照保存在运行服务专用的 `runtime.workflow_model_identity`，普通运行及技术详情不返回该记录。恢复时应用草稿的更新不改变已固定的执行依据。

Run、Step、作业租约、结果和事件在同一事务写入，成功以固定修订的校验报告为依据。校验与变量引用失败保存字段路径、关键字和失败阶段，等待上游和已取消的节点分别记录。重复请求回读原结果，变更请求内容时拒绝复用原幂等键。`GET /applications/{id}/debug-runs` 按当前环境、组织、应用、访问用途、发起人及执行人读取结果。传入 `run_id` 时按原编号精确查询，与目录使用相同范围。服务复验工作流结果所引用的资产权限后，从原回执读取节点输入和输出。正式应用运行继续经过发布准入。

应用调试目录按创建时间和 Run 编号逆序分页。`next_cursor` 记录首查询时点和已读取位置，并按当前应用、用途及主体范围校验签名。原 Run 精确查询与目录游标互斥。无效及过期签名返回 410，界面可重新读取目录。

工作流图使用 `WORKFLOW` 资产类别及 `WorkflowGraph` Schema。正文登记核对节点类型、唯一标识、连接端点、容器关系和有向回路。资产校验命令核对唯一入口、可达性、终点、条件及异常分支、循环次数和迭代并发。未完成的图可以保存为草稿，仍需通过资产校验及应用发布检查。Workflow 或 Chatflow 应用在草稿修订中通过 `workflow_revision_ref` 固定资产修订。写入事务验证当前权限、组织、版本和类别，历史应用修订继续读取原引用。

项目编排使用 `GET /applications/{id}/workflow` 读取工作流，支持按应用修订查询历史图。通过 `PUT /applications/{id}/workflow` 保存时，应用编辑和读取授权、项目授权及 `If-Match` 在当前事务复验。资产服务以应用标识为该项目工作流的资产标识，追加正文与修订。应用服务同一事务追加草稿和请求回执。同一应用的项目工作流由应用授权控制，共享资产还需对应资产版本与正文读取授权。读取重新计算摘要，且原请求重放读取已记录的应用修订。

工作流保存接收 `ApplicationWorkflowInput`。其中 `mode` 可选，取值为 Workflow 或 Chatflow，缺省时沿用应用当前类型。保存将该类型写入同一应用修订的 `definition.kind`，请求摘要涵盖类型和图。读取按所选应用修订返回类型及对应的工作流资产。

F12 使用 `PATCH /applications/{id}` 将 `ApplicationDefinition.chatflow_features` 写入 Workflow 或 Chatflow 的草稿修订。应用类型使用同一 `definition.kind`。功能配置包括开场白、建议问题、语音输入和输出、文件上传、引用、内容审核和回复设置。服务端核查附件数量及匹配阈值，功能或应用类型变化时生成新的配置编号。应用详情按所选修订返回设置，F12 从当前修订回读。

F08 使用同一草稿接口保存 `ApplicationDefinition.workflow_triggers`。每项记录包含名称、类型、期望状态与类型对应的设置。定时字段由既有 Cron 解析库和 IANA 时区库验证。Webhook 路径在应用内唯一，Webhook 和插件认证使用当前工作流声明的环境凭证变量名。草稿写入及工作流变量变更在同一事务复验对应关系。F08 发布记录继续由运行服务按可见 Run 返回，实际启停由已有运行命令处理。

F11 通过 `GET /applications/{id}/workflow-package` 读取指定修订的 `senly-workflow` 应用包，由 Web 转换为 YAML 下载。下载请求独立复验 `application.export`、`application.read` 和所属项目的读取权限。包内包含工作流图、按作用域分组的变量及固定依赖版本。凭证变量以 `UNBOUND` 表示待映射。`POST /applications/{id}/preview-workflow-package` 无写入，核对包版本、节点、连接及变量。`PUT /applications/{id}/workflow-package` 需要明确确认、当前草稿版本、依赖版本、幂等键及应用编辑授权，复用工作流修订事务。系统变量由运行服务提供。

工作流保存、应用包预览、替换和复制使用 `catalog.schema.json` 校验原始 JSON，字段类型或结构不符合登记时返回 `422 CATALOG_WORKFLOW_SCHEMA_INVALID`，保留当前修订。应用包导出、预览及工作流读取使用各自已登记的输出定义校验响应。LogicFlow 包使用 `WorkflowPackagePreviewInput` 的旧版分支，规范化结果使用 `WorkflowPackagePreview`。

包内 `workflow.features` 随图和变量保存到同一应用修订。确认替换时，省略该字段则沿用目标草稿设置，显式空对象会清除目标设置。创建独立副本仅使用包内设置。LogicFlow 旧版功能字段转换为 `ChatflowFeatures`。同时提供 `features` 和 `settings.F12.fields` 时，两处字段须一致，功能中的应用类型须与包内应用类型一致。

包内 `workflow.triggers` 随图和变量保存到同一应用修订。替换时省略字段则保留目标设置，显式空列表清除设置，独立副本使用包内设置。Webhook 和插件所需凭证由包内声明及目标应用的凭证映射核验。LogicFlow 旧版触发器和 F08 快照需内容一致，事件认证需匹配旧版声明的环境凭证变量。导入时使用变量名重新绑定到目标应用。

凭证映射使用受控目录的记录编号。保存时复验凭证记录读取授权、登记用途、有效期、当前启用版本及目标应用消费者。数据库函数仅返回当前环境与组织的受控引用编号，目录服务角色没有凭证元数据正文读取权限。工作流资产保存经验证的引用编号。重新导出的包再次生成 `UNBOUND` 标记。

F11 的 `POST /applications/{id}/copy-workflow-package` 使用来源应用的 `If-Match`、当前项目和应用读取权限及组织的 `application.create`。副本编号为 UUID v4，凭证映射按该编号核验消费者。副本名称在当前项目核查重名。首份工作流、应用修订及幂等回执同时提交。副本固定经授权读取的输入输出 Schema 和原依赖版本，重新生成配置编号，并保留独立的渠道和发布状态。创建回执返回副本编号，后续打开编排根据副本当前授权执行。

旧版 `senly-workflow` 1.0 和 2.0 通过同一预览入口接收 LogicFlow 图。服务根据节点配置取得节点类别、从画布文字取得名称和分支，保留坐标、容器、迭代限制及超时。输入、环境与会话变量转换成当前 Schema，系统变量取当前登记目录。凭证变量只输出 `UNBOUND`，工具节点的旧凭证引用转换成已声明的环境凭证变量。项目已固定的模型、工具、知识和 Skill 版本作为依赖候选，确认窗口显示旧版名称与目标资源修订。阻塞项存在时不返回可保存的应用包。

节点及条件图唯一来源为[LLD-AGENT第5节](LLD-AGENT.md#5-隔离角色与节点调度)。后端提供claimStep、persistWait、reserveModelCall、prepareAction、commitStep、appendEvidence和cancelRun内部端口；Agent不得直接更新run.status。LangGraph按HLD OSS08条件承担Step内图计算，跨Step状态、持久等待与恢复使用本节端口，领域状态机用版本化配置与确定性服务执行，模型SDK负责请求适配。

Run继续使用PRD的10种枚举和28条转换。全部blocker独立保存，Unknown优先于可执行分支；无未知时存在ready/inflight保持Running，之后人工等待优先于设备等待。接受源单据后等待履约属于正常在途。终态Run仅追加迟到证据，新的执行使用关联新Run。源结果核查可作为独立核查Job继续，不产生原Run的新交易步骤。

### 5.1 图计算与现有任务的接口责任

Worker领取Job后，以当前scope、lease、fence、manifest和Step输入调用图计算适配器。适配器读取固定图与Schema及受限证据，返回规范化的下一节点提案、输入引用和终止依据；模型、工具和设备请求由平台端口另建发送意图并执行。后端在同一事务复验当前授权、Step版本、租约及预算条件后保存step_output及调度结果。计算失败立即传播并记录失败，图输出没有业务状态写权限。

M03 的 Worker 使用已登记的原 `call_id`、正式模型版本和供应方请求编号核对回执。固定核查图只读取验证所需状态、金额和证据引用。原结果继续在现有事务写入 `step_output`，通过原 Run 版本和租约 fence 检查后提交状态。对外协议沿用 `CapabilityVerificationResult`，数据和前端消费者维持当前字段及证据引用语义。

Ask先调用persistWait提交平台WaitObject并释放Worker；有效决定到达后生成原Step关系内的后续Job，从已保存结果和当前授权重建输入。图实例不保留业务等待，也不使用独立thread_id/checkpointer恢复。重领Job核查平台原发送意图、Unknown、终态和fence，已经完成的外部动作只读原结果。Graph及其节点最大尝试次数为1，错误处理不得产生替代成功；子流程、循环和并行语义继续按AGENT第5节及PRD验收。

Agent 提问使用当前 Run 保存的 Step 工具清单和原版本。登记前使用可信身份按 `wait.create` 复验原对象权限，使用发布目录验证工具参数及 `AskUserQuestionResult`。等待继续使用 `runtime.wait`、原 Run 版本和 Job fence。读取、处理及重新领取分别沿用既有 Run 和决定接口，无新增公开字段。

恢复后的 Agent 通过事务内 `AgentQuestions.read_decision` 读取本环境、本组织、原 Run、原 Step 的已解决等待。读取使用当前权限、当前 Run 版本与有效租约，并检查原等待版本、决定引用、已保存的责任人及发布的回答 Schema。受控步骤可在同一事务保存业务输出并提交。资料和业务采用仍遵守各自的当前权限与完成规则。

`ModelGateway.invoke_agent` 使用原 Run 和 Step 的模型绑定及当前租约。CP01 根据 [Agent 输入层级](LLD-AGENT.md#21-输入结构与信任层级)在发送事务内读取任务、已发布工具、原决定和获准的前置步骤结果。调用参数携带模型选择、预算及可选 Skill 编号，正文由 `ContextBuilder` 生成。容量核对通过后才建立调用与预算预占，发送与原请求摘要使用同一份正文。

Skill 模板保存锁定当前资产修订。在草稿上保存时继承原修订；从已发布版保存时形成新的草稿修订，复用当时的 Skill 定义并保存草稿文件清单。原发布文件继续可由固定清单读取。S05 在保存后读取草稿版本及最近的有效发布版本。

### 5.2 gVisor与加工执行

采用HLD OSS07的Linux执行Profile时，由独立执行宿主上的受限启动器按固定镜像digest及runsc版本启动一次性容器。API、运行Worker、Agent及renderer不取得宿主socket或容器管理权限。单次作业只挂载获准只读输入及限额结果目录，使用受限UID、固定依赖、CPU/内存/磁盘/进程数与期限限制，网络只允许登记目标。模型请求通过受控CP01服务身份发送，容器没有供应商或源交易凭证。

启动前检查运行设施和镜像认证，启动失败、兼容失败或政策缺失立即拒绝对应Job。计算期间持续核查租约、取消及期限；结束后终止进程树、验证结果格式/大小/摘要、清理目录和短期身份，再由独立校验者接收产物。超时、非零退出、残留进程、清理失败分别记录，部分结果保持隔离。清理失败阻止该执行实例接收新任务。结果提交继续匹配原Job及fence，网络执行在数据库事务外。

Python、Node、浏览器、LibreOffice和模型化解析按实际镜像分别执行兼容、隔离与恢复验证。GPU可用性、字体、浏览器运行条件和企业Linux宿主未确认时，对应Profile保持待认证。gVisor负责Linux隔离，HeySenly原生输入使用FRONT第5节的当前OS会话和CP21执行许可。

## 6. 并发、缓存与异步资源

接入请求先持久化，短请求等待与后台查询共享run_id。API与运行/加工/评估/连接器分别设连接池和并发配额。H06仅提供23.15任务/秒峰值及约265席位情境，不能换算为已验证CPU数量。

L1缓存不可变manifest与Schema；检索缓存使用scope、acl_version、knowledge_manifest和query/profile摘要；权威授权、启停、预算不以TTL缓存放行。当前不引入Redis或额外分布式锁。相同不可变配置加载可合并请求，缓存容量和有效期作为可观察配置；过期对象读取权威来源，失败直接返回错误。

异步Job包含队列、owner、lease、fence、期限、attempt和last_error；人工/设备等待不占Worker。取消停止新分发并保留外部效果，Job完成通知来自已提交Outbox。失败队列必须指定负责人、期限和允许操作，人工重放只限已证明安全的处理，不重新发送未知业务请求。

## 7. 观测、计量与运维

`GET /api/v1/usage/calls` 接受可选参数 `mine`、`since` 和 `until`。个人用量查询使用 `mine=true`，由服务端取得可信发起人编号，与历史调用的发起人或责任员工匹配。时间范围包含开始时点，不包含结束时点。服务端在排序和数量限制之前应用这些条件，保留原调用币种及未知费用。预算管理目录读取已登记管理维度的预算范围，原执行预算继续参与运行预占和结算。

OpenTelemetry关联request_id、trace_id、span_id、run_id、step_id、call_id、action_id及源编号，禁止记录秘密和未经授权正文。核心审计保存事务事件，Trace采集故障不能删除发送意图。敏感正文使用受控引用，错误包含稳定代码和可公开说明。

指标覆盖API错误、队列年龄、租约争用、数据库锁等待、完整响应、TTFT、模型usage未知、预算预占、审计缺口、源水位、未接收事项及设备停止。HLD第7.4节告警数值继续为PROPOSED；安全拒绝异常/重复交易/审计不可写立即限制受影响能力，性能连续窗口按已批准目标判断。告警投递、人员确认、修复及独立复验分别记录。

恢复按HLD顺序处理当前授权、模型停用、删除记录、原动作和费用。数据库恢复无法还原外部事实，须根据原源记录补充核查，无法确认时保持证据缺口。

### 7.1 OpenTelemetry配置与消费

采用HLD OSS06的Python API/SDK、必要HTTP/数据库instrumentation及OTLP exporter。运维在固定配置中登记exporter版本、OTLP端点、TLS/服务身份、采样规则、批量队列容量、超时、保留及字段白名单。API、Worker、CP01及连接器启动时读取配置摘要；业务启动探测核验必要配置，导出器健康单独监控。调用端只记录当前获准request_id、trace_id、span_id、run_id、step_id、call_id和action_id及状态/时延，入站传播字段验证长度和格式，传播信息不能授予身份。

禁止自动采集Prompt、模型原始回复、SQL参数、HTTP正文、Cookie、令牌、屏幕、语音和文件内容。必要业务证据使用独立受控引用。事务内的审计/调用记录先提交，OTLP导出在事务外，固定版本必须验证隐含重发关闭、超时有界、满队列与服务不可达均有可观察错误。导出失败形成独立观测故障，原Run、费用和审计事实保持原记录，完整性不满足时按既有发布及运行规则处理。重新读取原观测结果不得重发业务动作，进程退出验证队列清理及故障回执。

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

BACK-09覆盖OSS01/06/07/08的配置读取生效、协议版本、当前身份、断连Unknown、取消、无自动重发、图输出提交与旧fence拒绝、Linux程序及网络隔离、清理失败和OTLP故障；合法业务、拒绝、失败及恢复分别保存证据。组件元数据由C02扩展既有发布规范后由全部消费者使用，不能据本节文字自行增加公开API。工程接入与生产验证均为NOT_RUN。
