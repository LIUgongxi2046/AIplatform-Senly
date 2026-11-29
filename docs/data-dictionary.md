# 核心数据字典

事务表使用 PostgreSQL。表中列出对接、验收和故障排查常用字段，完整 DDL 与约束以 [Alembic 迁移](../services/platform/migrations/versions/)为准。接口采用 [共享 Schema](../design/lld/shared.schema.json)和各领域响应模型。整数版本在接口按 Schema 序列化，未知费用按原状态保留。

| 物理表 | 字段和类型 | 关联与用途 |
|---|---|---|
| `runtime.run` | `environment_id`、`organization_id`、`run_id`、`application_id`、`manifest_id` 为 UUID。 `status` 为 varchar(24)，`version` 为 bigint，`deadline_at` 为 timestamptz | 环境、组织和 Run 构成主键。请求幂等按范围、发起人、应用与 `client_key` 建唯一约束。快照、步骤及事件按原 Run 查询 |
| `runtime.step` | `run_id`、`step_id` 和可空 `result_ref` 为 UUID，`node_key` 为 varchar(128)，`activation_no` 为 integer | 同一范围关联 `runtime.run`。同一节点的多次激活由 `activation_no` 区分 |
| `runtime.job` | `job_id`、`lease_owner` 为 UUID，`lease_until` 为 timestamptz，`fence` 为 bigint，`status` 为 varchar(24) | 主键为 `job_id`，以环境、组织、Run 和 Step 完整关联到原 Step。租约和 fence 用于工作进程接收 |
| `metering.model_call` | `call_id`、`run_id`、`step_id`、`model_id`、`pricing_version` 为 UUID，`model_revision` 为 bigint，`invocation_key` 为 varchar(128) | 记录实际模型调用，固定原 Run、Step、模型修订及计价版本 |
| `identity.admin_role` | `environment_id`、`role_id` 为 UUID，`code` 为 varchar(64)，`workbenches`、`actions` 为 JSONB 数组 | 环境与角色构成主键，角色代码在同一环境内唯一 |
| `identity.admin_user_binding` | `principal_id` 为 UUID，`subject` 为 text，`role_ids`、`extra_actions` 为 JSONB 数组，`enabled` 为 boolean | 查询按环境与主体执行。同一环境内 `subject` 唯一。管理员角色和成员绑定表均启用强制行级安全 |
| `operations.approval_application` | `title` 为可空 varchar(200) | `0144_approval_application_title` 增加展示字段，已有行可以保留空值 |
| `knowledge.document` | `doc_id` 为 UUID，`scope` 为 varchar(16)，`status` 为 varchar(24)，`index_state` 为 varchar(16)，`current_revision`、`published_revision` 为 bigint | 环境、组织与文档构成主键。支持 `PERSONAL` 和 `ENTERPRISE`，未发布时 `published_revision` 可空 |
| `knowledge.document_revision` | `revision` 为 bigint，`body` 为 text，`source_name`、`source_version` 为 varchar(256)，`source_locator` 为 varchar(512) | 范围、文档和修订组成主键。正文和来源按版本读取 |
| `knowledge.chunk` | `chunk_id`、`doc_id` 为 UUID，`doc_revision` 为 bigint，`ordinal` 为 integer，`section_path`、`locator` 为 JSONB，`checksum` 为 char(64) | 文档分段按范围、文档和修订查询。加入 `chunker_version` 与 `ordinal` 形成同版分段唯一约束 |
| `knowledge.index_manifest` | `manifest_id` 为 UUID，`doc_revision` 为 bigint，`profile_version` 为 varchar(100)，`state` 为 varchar(16)，`chunk_count` 为 integer | 索引版本及状态与原文档修订关联。状态为 `Building`、`Ready` 或 `Failed` |

## 检索元数据与使用方

`ChunkView` 暴露 `chunk_id`、`doc_id`、`doc_version`、`ordinal`、`section_path`、`locator`、`text`、`checksum`、`parser_version` 和 `chunker_version`。响应的 `doc_version` 使用版本字符串，分段正文映射自 `text_content`。引用消费须按当前范围与源授权读取原件及分段。[知识模型](../services/platform/src/senly/knowledge/models.py) · [知识开发记录](development/S008-FR08.md)

[LLD 数据设计](../design/LLD-DATA.md)规定独立检索实例的 `chunk_projection` 及 `embedding`。投影关联环境、组织、文档版本、索引清单、ACL 版本和原件定位，全文字段为 `lexemes tsvector`。向量按 `embedding_profile_id`、维度、距离及归一化配置使用。向量维度与企业检索指标由实际部署和验收确定。本机知识示例验证文档、分段和版本回读，企业检索接入进度查阅[实施任务](../planning/implementation-tasks.md)。
