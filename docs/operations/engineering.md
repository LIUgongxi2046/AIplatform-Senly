# Senly工程检查与运行资料

## 责任及环境

task_id为S008-C08，开发记录为[主记录](../development/S008-C08.md)，任务状态由[实施任务](../../planning/implementation-tasks.md)维护。当前开发及测试使用ENV01—ENV06的SIMULATED身份、接口和数据。生产发布与S011-V04/V05独立验收分别取得实际证据。

完整工程执行器使用deploy/verify.py，制品读取使用deploy/artifacts.py，两份文件由主窗口维护。node-build先于web-behavior及web-browser执行，页面检查读取同批构建产物。deploy/evidence.py保存实际命令、源码及配置摘要、输出摘要和执行时点，并通过Ed25519及RFC8785形成SIMULATED签名证据。签名秘密通过现有SecretProvider读取，签名包保留公开密钥和版本引用。该开发身份不具备企业发布批准含义。

完整检查使用全新执行目录及明确SIMULATED数据版本，结束后核验公开归档。执行前由主窗口完成源码、环境、进程及共享构建目录的责任交接。

```bash
uv run --frozen python -m deploy.verify --output .research_work/verification/S008-C08/engineering-reception-20261111 --data-version SIMULATED-C08-development-20261111
uv run --frozen python -m deploy.archive --output .research_work/verification/S008-C08/engineering-reception-20261111
```

开发、验证、生产清单由[部署模板](../../deploy/deployment.template.json)登记，使用不同服务身份、数据库、对象范围、秘密命名空间、模型预算及设备登记。密钥服务本身可以共享设施，每个环境使用各自受控引用与命名空间。未知引用、容量及实际验证保存null或NOT_RUN。模板的结构检查使用以下命令。

```bash
PATH="$PWD/.venv/bin:$PATH" python -m deploy.manifest deploy/deployment.template.json
```

指定`--require-ready DEVELOPMENT`、`VERIFICATION`或`PRODUCTION`时检查当前发布依据和目标环境必要引用。API、Worker及连接器检查批准容量、探针及关闭政策，Web、桌面与扩展检查其实际制品、目标和兼容依据。部署清单不能自行授予权限。

database_ref登记事务PostgreSQL，retrieval_database_ref登记独立检索实例，全文和pgvector由该实例提供。对象内容保存在受控对象存储。Job、租约、fence和Outbox继续使用原事务权威，网络调用位于事务之外。模型凭证仅由CP01消费，应用及终端使用平台引用。

```mermaid
flowchart LR
    Web["Web"] --> API["受控API"]
    Desktop["桌面与扩展"] --> Local["本地受控服务"]
    Local --> API
    API --> DB["事务PostgreSQL"]
    Worker["持久Worker"] --> DB
    Worker --> Gateway["CP01模型出口"]
    Gateway --> Models["获准模型及区域"]
    Gateway --> DB
    API --> Objects["受控对象存储"]
    Worker --> Objects
    Worker --> Retrieval["独立PostgreSQL检索实例"]
    Connector["受控连接器"] --> Sources["原业务系统"]
    Worker --> Connector
```

## CI运行条件

[工程workflow](../../.github/workflows/engineering.yml)采用GitHub Actions，人工触发工作流后执行固定依赖安装及相同工程入口。Runner标签为senly-simulated，每次使用包含run_id及run_attempt的新源码目录和SIMULATED数据环境，预先具备项目要求的Python、Node、npm、uv、PostgreSQL、Chrome及actionlint。当前依赖版本由根配置、锁文件及deploy/tool-versions.json维护，工具缺失时对应命令立即失败。Runner运行用户具备自己的数据库目录权限，不能使用root运行initdb。

tiktoken由根依赖固定为0.14.0。CI明确设置TIKTOKEN_CACHE_DIR至本次源码目录的.research_work/tiktoken-cache，依赖安装后执行deploy.tokenizer准备cl100k_base及o200k_base公共编码。该入口复用tiktoken的缓存读取和官方摘要校验，实际执行Unicode往返，回执保存来源、实际摘要、字节数、库版本及测量时点。当前准备命令如下，TIKTOKEN_CACHE_DIR须由当前环境明确配置到项目专用目录。

```bash
uv run --frozen python -m deploy.tokenizer --encoding cl100k_base --encoding o200k_base --output .research_work/tokenizer-preparation.json
```

编码资料属于公开依赖，SIMULATED探针只核验资料及编码能力。实际模型的encoding_name、容量、口径版本及缺少资料时的拒绝由FR07维护，预占测量与供应商原生usage分别记录。受限网络环境按有效网络政策准备同版本、同摘要的资料包，运行阶段不能自行改变处理区域或访问未获准来源。

Actions按固定commit读取源码及保存制品，checkout关闭凭证持久保存，清理选项为false。只有本次公开证据归档进入CI制品，私有数据库、浏览器会话、Cookie、证书私钥和测试中间资料保留在受限目录。实际企业保留期限通过有效政策配置。远程workflow执行需要已登记Runner，当前远程运行状态NOT_RUN。Actions输入依据已经核实官方说明。[checkout说明](https://github.com/actions/checkout/blob/3d3c42e5aac5ba805825da76410c181273ba90b1/README.md) [制品说明](https://github.com/actions/upload-artifact/blob/cf430e030ddbb5b0abf93d22962f4752f3646cd9/README.md)

## 独立数据库与健康检查

ManagedPostgres为每次执行建立新的数据目录和项目.s中的Unix socket目录，socket端口55440，TCP关闭，目录身份保存为database-owner.json。只对当前实例执行状态检查和关闭。实际Alembic迁移完成后建立受限runtime、identity及FR07角色，identity与FR07服务不能使用superuser或BYPASSRLS。

FR07角色依据当前授权SQL提供runtime只读、run.version更新及metering/model_gateway SELECT/INSERT/UPDATE，并使用NOINHERIT。任职迁移验收使用senly_fr12_identity，其身份领域DML和序列读取独立授权，保持NOSUPERUSER/NOCREATEDB/NOCREATEROLE/NOINHERIT/NOBYPASSRLS，缺少runtime读取权限。operations在自身独立数据库实际执行任职迁移检查。数据实例归属通过实际current_database复验，重复创建在发生位置报告错误。健康入口核对PostgreSQL 18、实际迁移和当前head，以及runtime、identity、metering、model_gateway全部业务表的强制RLS，并读取实际到期Job和未投递Outbox数量及最老年龄。

```bash
PATH="$PWD/.venv/bin:$PATH" python -m deploy.database health --output .research_work/verification/S008-C08/database-health.json
```

连接通过SENLY_DATABASE_URL提供，登记实例名称通过SENLY_C08_DATABASE_NAME提供，凭证值不能作为命令参数。输出文件必须全新建立。健康结果证明相应观察时点的数据库检查，API合法身份与拒绝路径通过正式组合入口的实际HTTP检查及业务验收验证。

## 正式SIMULATED组合入口

```bash
PATH="$PWD/.venv/bin:$PATH" TMPDIR="$PWD/.research_work/verification/S008-C08/tmp" python -m deploy.simulation --mode SIMULATED --port 8768 --web-origin https://localhost:5178 --output .research_work/verification/S008-C08/joint-reception-20261111
```

每次使用新的output目录。入口仅监听127.0.0.1，web_origin限定HTTPS localhost；runtime连接来自SENLY_TEST_DATABASE_URL，受限身份连接来自SENLY_IDENTITY_DATABASE_URL，数据库须完成当前迁移。入口复用正式IdentityService、PostgresIdentityStore、RunService及MessageWriter，开发数据由tests/security/test_request_identity.py和FR12的scenario提供。执行目录为仓库根目录，直接使用python -m启动，无须添加测试目录至PYTHONPATH。

需要从本地 M03 执行模型验证时，设置 `TIKTOKEN_CACHE_DIR` 指向由 `deploy.tokenizer` 准备并核验的项目内目录，并在启动命令添加 `--model-verification`。该模式使用独立 SIMULATED 模型供应方、固定验证配置及审批后的验证预算。恢复此实例时保留该参数、后端端口、Web 来源和原目录，并使用 `--resume`。Worker 通过 `senly_fr07_gateway` 的列级授权更新原租约、步骤尝试及运行终态。

joint-state.json保存数据版本、来源、当前Run和两名SIMULATED员工编号。private目录权限0700，browser-session.json及证书文件权限0600。C05通过SENLY_C05_SIMULATION_OUTPUT读取该目录，服务端端口通过实际backend origin配置。浏览器写入保留Cookie、Origin和CSRF验证，模拟控制另外要求独立控制秘密；撤销员工身份后，维护恢复使用独立控制秘密且不携带已撤销员工Cookie。

受控操作包含累计增量、批量增量、创建Run、短期cursor、撤权与恢复、员工切换、指定Run步骤领取、传输连接断开和重复或缺少事件。全部操作仅服务于明确SIMULATED的开发检查。ASGI lifespan继续执行原启动及关闭，关闭阶段释放数据库连接并清理会话文件；SIGTERM行为通过实际子进程检查。8768和5178的共享联调进程分别由主窗口及C05维护，运行新批次前交接进程责任。

### F08 定时和签名事件配置

已有模拟环境通过原目录的 `private/trigger-bindings.json` 接收部署侧触发器配置。使用原启动参数和 `--resume` 读取配置。文件由运行用户持有，权限设为 `0600`。根对象填写 `version` 为 `1`、当前环境的 `environment_id`、当前组织的 `organization_id`，以及 `cron` 和 `signed_events` 数组。每项声明绑定当前应用、发布清单、修订、来源、服务主体和事件 Schema。定时项的 `configuration` 保存获准的 Cron、输入模板、时间和预算条件。签名项按 `WEBHOOK` 或 `PLUGIN` 填写发布路径或插件与事件名称，并登记凭证引用和时间限制。字段定义见 [部署配置类型](../../deploy/simulation_triggers.py)。

启用签名事件时，在同一私密目录提供 `trigger-credentials.json`。根对象填写 `version` 为 `1`、接收服务的 `consumer_id` 和 `credentials` 列表。签名密钥只在该受控文件提供，引用与触发器配置及工作流凭证变量一致。签名用途分别为 `webhook.verify` 和 `plugin.verify`。来源服务携带有效服务令牌，将签名平台事件发送到 `POST /api/v1/triggers/{trigger_id}/events`。接收时再次核验当前授权和发布。需要停止已登记的定时任务时，使用 F08 正常启停操作或停止对应发布。

GitHub 原始 `push` 投递使用 `POST /api/v1/triggers/{trigger_id}/github`，插件订阅的事件名称填写 `push`。在该签名项的 `github_push` 中登记仓库编号 `repository_id`、独立验签凭证引用和 `input_fields`。`input_fields` 将工作流变量名映射到 `repository_id`、`ref`、`before`、`after`、`created`、`deleted`、`forced` 或 `head_commit_date`。最后一个字段取提交时点的 UTC 日期。独立凭证使用 `github.verify` 用途。服务核验 `X-Hub-Signature-256` 与原始 JSON 字节、仓库编号及发布授权，并使用原正文摘要重读回执。[GitHub 验签规范](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries)

GitHub 仓库 Webhook 在同一地址使用 `application/json` 投递 `ping`。服务验签并核对登记仓库和正文中的 Webhook 编号，返回 HTTP 204，原运行记录保持原状。[GitHub Webhook 创建规范](https://docs.github.com/en/webhooks/using-webhooks/creating-webhooks)

飞书接收消息使用 `POST /api/v1/triggers/{trigger_id}/feishu`。插件订阅名称填写 `im.message.receive_v1`，在 `feishu_message` 登记 `app_id`、`tenant_key`、`encrypt_key_ref`、`verification_token_ref` 及 `input_fields`。加密密钥和地址校验标识分别使用 `feishu.encrypt`、`feishu.challenge` 用途。消息事件按请求头和加密正文验签，经解密后核对应用与租户。地址校验只返回 `challenge`，消息事件持久接收后返回 HTTP 200。可映射 `message_id`、`chat_id`、`chat_type`、`message_type` 与 `message_date`，日期按消息时点所在的 UTC 日计算。已持久接收的事件以飞书事件编号和解密后正文摘要复验重投。[飞书接收事件规范](https://open.feishu.cn/document/server-docs/event-subscription-guide/event-subscription-configure-/encrypt-key-encryption-configuration-case)

企业微信自建应用使用 `/api/v1/triggers/{trigger_id}/wecom`。插件订阅事件填写 `message`，在 `wecom_message` 登记 `corp_id`、`agent_id`、`encrypt_key_ref`、`token_ref` 与 `input_fields`。加密密钥和签名凭证分别使用 `wecom.encrypt` 与 `wecom.verify` 用途。GET 验证回调地址并返回原校验串。POST 接收文本、图片、语音、视频、位置和链接消息，持久接收后返回空正文。可映射 `message_id`、`agent_id`、`message_type` 与按 UTC 计算的 `message_date`。重投时核对原消息编号和解密后正文摘要。[企业微信回调实现参考](https://github.com/sbzhu/weworkapi_python/blob/master/callback/WXBizMsgCrypt.py)

企业微信审批完成的插件订阅事件填写 `审批完成`。在 `wecom_approval` 登记 `corp_id`、`agent_id`、`template_id`、`encrypt_key_ref`、`token_ref` 与 `input_fields`。审批单状态与变化类型同时为 `2`（最终通过）或同时为 `3`（最终驳回）时发起工作流。可映射 `approval_number`、`template_id`、`approval_status`、`approval_date` 与 `submitted_date`，两个日期均按 UTC 计算。重投时核对原审批编号和解密后正文摘要。[腾讯企业微信审批回调说明](https://ioa.cloud.tencent.com/support/225264635085180928/)

## 备份及独立恢复

[备份模板](../../deploy/backup.template.json)保留数据库、对象版本、ACL、删除决定、版本清单、审计、原回执及密钥恢复依据。备份目的地、加密密钥、保留和删除政策均使用受控引用。当前SIMULATED备份入口只读取项目.s中的独立实例。

```bash
PATH="$PWD/.venv/bin:$PATH" python -m deploy.backup --mode SIMULATED --output .research_work/verification/S008-C08/backup-reception-20261111
```

入口使用SENLY_DATABASE_URL和SENLY_C08_DATABASE_NAME，执行pg_dump的custom归档并以pg_restore --list读取实际目录，记录数据库、迁移版本、开始结束时点、命令、退出码及摘要。备份文件权限0400，输出目录必须全新建立。归档目录核验与恢复运行分别记录，restoration_status保持NOT_RUN，直到独立恢复取得证据。

恢复依次隔离新增写入、恢复密钥及身份、恢复事务和对象版本、应用当前授权和删除决定、核查原业务键及ModelCall、重建索引及投影、验证合法及拒绝路径、恢复已验证能力。原业务动作、模型请求及原生输入不能重放。RTO7200秒和平台状态RPO900秒继续为PROPOSED，实际测量及独立验收引用保留null。真实源交易或费用晚于备份时使用原系统证据核查，缺少依据保持未完成责任。

## 监测及发布接收

[监测模板](../../deploy/monitoring.template.json)保留16项SLI，覆盖API错误、数据库等待、Job和Outbox、完整响应、TTFT、模型错误、未知用量、预占、审计缺口、源水位、撤权拒绝、未知业务动作、未接收事项、本地停止和终端覆盖。数据库当前指标引用实际健康输出，其余采集来源和批准阈值尚待对应功能及企业环境提供。通知送达、人员确认、问题处理和独立复验分别保存。

普通日志不能包含正文、密钥、Cookie、令牌、屏幕或语音内容，权威审计不采样。模型只通过CP01使用获准版本、当前凭证及处理区域；资源额度依据实际测量维护，GPU或私有权重部署由获准模型配置决定。Docker当前不可用，容器构建、生产平滑升级、企业告警通道及独立恢复保持NOT_RUN。

接收时核对固定源码、锁文件、配置和数据摘要，全部计划命令均实际成功，使用方读取本批构建内容，归档签名及摘要可复核。输入变化使相应证据登记STALE，并使用当前稳定版本重新验证。生产切换需要有效发布决定和兼容制品依据，持续任务、租约、fence、未知外部结果及未结费用继续按原记录维护。
