# 知识审核与 Agent 运维

## 知识上报与审核

1. 从 L01 登录业务工作台，进入 K01 本人知识。选择需共享的个人草稿，核对正文、版本与来源后提交。
2. 由另一名具备审核权限的人员进入 K20 企业知识审核，查看提交范围、快照、来源和生效期限，填写结论及依据。提交人员审核本人记录时会收到 `KNOWLEDGE_SELF_REVIEW`。
3. 审核后使用原记录返回的企业知识编号核对发布与索引。员工在 K16 企业知识重新打开目标记录，比对正文、来源及版本，确认状态为 `Published`、索引为 `Ready`。

本机双角色案例、账号文件和启动方法见[仓库首页](../../README.md#运行一个知识审核案例)。完整验收和知识撤权、删除、下游传播事项见[FR08 开发记录](../development/S008-FR08.md)。

## 调试 Agent 和工作流

1. 在 D01 选择项目，在 D02 核对应用的当前草稿及所用模型、工具、Skill 和 ContextProfile 的具体修订。需要调整流程时，从 F02 保存节点参数与连接，再重新读取草稿核对变更。
2. 在 D03 使用当前测试权限执行调试。进入 R09，根据原 Run 编号核对实际执行的修订、步骤输入及输出。涉及模型时，从原 Step 进入调用与用量记录，核对调用编号、模型版本、预算与用量状态。
3. 流程进入人工等待时，由负责岗位从运行待办进入 R03，核对原 Run 与 Wait 后提交决定。回到 R09 读取同一 Run 及后续结果。业务行动结果为未知时，使用原请求回执查询入口核对状态。
4. 发布前按目标环境核对断言、权限与业务接收条件。应用发布、角色、配置和下游实际消费的验收依据见[FR11 项目与发布](../development/S008-FR11.md)、[FR12 运行与恢复](../development/S008-FR12.md)和[FR07 模型与计量](../development/S008-FR07.md)。

## V1.8.0 治理域管理员 SOP

### Harness 离线评估检索与直接绑定（J09）

1. 以具备 `harness.profile.read` / `harness.profile.write` 权限的账号打开管理或开发工作台 `J09`。
2. 在门禁操作面板输入关键字检索可用离线评估（接口 `GET /api/v1/harness/offline-evaluations?q=...`）；列表仅显示调用方同时拥有 `evaluation.read` 与目标应用 `application.read` 的记录，搜索失败可点击面板重试。
3. 选定评估记录提交门禁验证（`POST /api/v1/harness/profiles/{profile_id}/validate`），通过独立审核签核（`publish`，`reviewed_by <> created_by`）后，直接读取绑定目标（`GET /api/v1/harness/profiles/{profile_id}/binding-target`）确认待绑定应用并完成绑定。

### 本体动作提案审批与 Unknown 只读核查（N20）

1. 由 `ActionProposal.approver_id` 指定的业务审批人进入 `N20`（非本人审批会返回 `403 ONTOLOGY_SCOPE_DENIED`）。
2. 先在卡片顶部核对 `business_summary` 业务后果摘要与待执行动作名称；审批人确认与草稿版本一致后，点击动作专属批准或拒批按钮（携带 `If-Match`、`expected_version` 与 `Idempotency-Key`）。受当前 `SecurityMarking` 与门店范围限制的字段在 `parameters` 与回执中显示为 `[已按权限脱敏]`，不影响内部 `params_digest` 一致性。
3. 需核对 `run_id`、`step_id`、`params_digest` 或原版本号时再展开技术信息折叠面板；若提案处于 `Unknown` 状态，点击 **核查原单据**（`POST /api/v1/ontology/proposals/{key}/query-action`）只读收敛原 `cp03_action_id` 终态，禁止重发原写入请求。

### 插件组织停用影响核对与 MCP 漂移重审（T17 → T18）

1. 打开 `T17` 插件安装治理页：组织管理员触发组织级紧急停用前，先在停用栏核对 `GET /api/v1/plugins/emergency-disable/impact` 返回的当前组织名称、组织生效安装数量与平台全域生效数；若在表单打开后切换当前组织或环境范围，页面自动重置输入并重新读取影响范围。
2. 当安装呈现 `DriftBlocked`（MCP 能力发生 `TOOL_ADDED_REMOVED`、`SCHEMA_CHANGED`、`DESCRIPTION_TAMPERED` 或 `DISCOVERY_UNAVAILABLE`）时，从 `T17` 对应安装行跳转 `T18`（携带 `installation_id` 与 `record` 参数），按安装范围核对实时发现基线差异或切换多条待审漂移记录，确认原因后执行批准基线更新或吊销服务。

## 常见问题

| 现象 | 核对方式 |
|---|---|
| 启动脚本报告 Unix socket 路径过长 | 为 `SENLY_DEMO_SOCKET_DIR` 指定较短的本机专用路径。确认父目录由运行用户管理 |
| 本机 Web 端口无法监听 | 知识案例使用端口 5199。检查当前监听者，使用通用启动手册配置其他实例 |
| 等待平台启动超时 | 检查本次运行目录的 `platform.log`、`migrations.log` 与 `postgres.log`，核对后台进程、依赖和本机资源，再启动新的独立实例 |
| 浏览器或 HTTPS 客户端提示证书不受信任 | 核对地址为本机 `https://localhost:5199`，验证当次运行生成的 `runtime/private/localhost-cert.pem` 后设置本机信任。命令行客户端可直接指定该证书作为信任来源，见[知识审核脚本](../../deploy/knowledge_example.py) |
| 上报成功后员工无法读取 | 核对独立审核结论、发布后的知识编号、可见组织、生效期限、索引状态与当前权限 |
| 会话返回 HTTP 401 或写入返回权限错误 | 核对当前登录、组织及岗位。浏览器写入检查请求来源、会话 Cookie 和 `X-CSRF-Token` |
| Run 停在人工等待或 SSE 断开 | 读取同一 Run 的快照与 Wait 状态，按原记录提交决定或根据服务端游标恢复事件 |
| 模型调用受限或费用处于未知状态 | 使用原 `call_id` 查看 CP01 预算、配置版本、供应方回执与计量状态 |
| `J09` 门禁验证返回 `403 EVALUATION_SCOPE_DENIED` | 确认当前账号同时具备目标离线评估与对应应用的读取权限，且未在跨组织或已撤权范围提交他人评估编号 |
| `N20` 提案参数显示 `[已按权限脱敏]` 或状态为 `Unknown` | `[已按权限脱敏]` 属于 `SecurityMarking` 与门店范围强制裁剪结果（财务审计角色按策略可读）；`Unknown` 须通过 **核查原单据** 只读对账 `cp03_action_id`，禁止重新提交原写回 |
| `T16` 插件扫描返回 `TOOL_DESC_INJECTION` 阻断发布 | 检查插件包工具 `description`、`input_schema`/`output_schema` 的 `description`/`title`/`examples`/`default`/`const` 以及 `SKILL.md` 正文是否包含越权指令负载，修正后重新扫描（同一人提交禁止自审签核） |
| `T18` 显示不可处理或无漂移操作按钮 | 核对 URL 中的 `installation_id` 与 `record` 是否属于同一组织下的同一次插件安装且处于可重审状态 |

数据库、部署、备份和恢复操作见[工程运维](engineering.md)。企业来源、正式模型、终端与业务接入检查见[企业生产切换清单](quickstart-and-switchover.md)。
