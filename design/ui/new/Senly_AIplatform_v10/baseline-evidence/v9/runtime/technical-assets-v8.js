'use strict';
/* Technical research assets are additive and keep production usage separate from development evidence. */
const SenlyTechnicalV8 = (() => {
  const clone=value=>JSON.parse(JSON.stringify(value));
  const day='2026-11-08';
  const zeros=()=>Array(7).fill(0);
  const field=(name,type,description,required=true)=>({name,type,description,required});
  const dependency=(kind,name,version,page,params,access='读取')=>({kind,name,version,page,params,access});
  const common={domain:'技术研发',channel:'研发工作台 / Service API',calls:zeros(),failures:zeros(),adopted:zeros(),cost:zeros(),technical:true};
  const agents=[
    {...common,id:'code-review',name:'代码审查助手',owner:'许浩然',version:'v1.4.2',icon:'code-xml',description:'围绕同一 PR 和提交版本，核对变更、静态检查与测试证据，整理可定位到文件行号的修复清单。',systems:['GitLab','CI 流水线','研发门户'],entry:'Merge Request 详情 · 变更审查',target:'D02',targetParams:{project:'code-review'},skill:'code-change-review',prompt:'审查 PR-2841 的代码变更，结合 CI 失败和覆盖率检查，按优先级列出需要修改的位置与复核条件。',latency:4.8,status:'联调中',contextMapping:'repository_id / merge_request / base_commit / head_commit / pipeline_id',resultMode:'返回审查结论与行级问题；合并由代码负责人确认',project:{type:'代码 Agent',team:'AI 平台研发组',developer:'许浩然',stage:'联调阻断',toolId:'TOOL-GIT-DIFF',knowledge:'代码评审与仓库变更规范',knowledgeVersion:'v2.3'}},
    {...common,id:'api-integration',name:'接口联调助手',owner:'赵诚',version:'v1.2.1',icon:'workflow',description:'对照提供方与消费方固定契约，定位字段、鉴权、幂等和状态码差异，生成逐用例联调报告。',systems:['API 网关','接口契约库','CI 流水线'],entry:'接口详情 · 契约变更与联调',target:'D02',targetParams:{project:'api-integration'},skill:'api-contract-check',prompt:'核查库存查询接口 v2.8 到 v2.9-rc1 的兼容变化，汇总 24 项回归结果，指出阻断上线的差异及负责人。',latency:3.6,status:'待验收',contextMapping:'service_id / environment / provider_version / consumer_version / contract_revision',resultMode:'返回兼容差异和回归证据；不自动改写接口或授权',project:{type:'工作流 Agent',team:'业务平台研发',developer:'赵诚',stage:'待业务复核',toolId:'TOOL-API-CONTRACT',knowledge:'接口契约与联调规范',knowledgeVersion:'v1.8'}},
    {...common,id:'release-triage',name:'发布排障助手',owner:'陈思远',version:'v1.3.0',icon:'shield-check',description:'关联发布批次、指标变化与异常 Trace，区分已确认问题和待验证原因，形成带审批条件的恢复建议。',systems:['发布平台','链路观测','告警中心'],entry:'发布批次详情 · 异常定位',target:'D02',targetParams:{project:'release-triage'},skill:'release-incident-triage',prompt:'分析 REL-20261108-017 发布后 09:45—10:15 的异常，定位失败节点与受影响服务，给出验证步骤和回滚条件。',latency:5.2,status:'灰度验证',contextMapping:'release_id / service_id / environment / window_start / window_end / trace_id',resultMode:'返回异常证据与处置建议；恢复和回滚使用独立审批',project:{type:'多 Agent',team:'AI 平台研发组',developer:'陈思远',stage:'评估阻断',toolId:'TOOL-RELEASE-TRACE',knowledge:'发布与故障处置手册',knowledgeVersion:'v3.1'}}
  ];
  const projectProfiles=[['代码 Agent','许浩然','研发效能组','待业务复核'],['工作流','赵诚','研发效能组','联调阻断'],['对话 Agent','陈思远','AI 平台研发','灰度验证']];
  agents.forEach((a,i)=>Object.assign(a,{projectType:projectProfiles[i][0],developer:projectProfiles[i][1],team:projectProfiles[i][2],projectStage:projectProfiles[i][3],toolIds:[a.project.toolId,'TOOL-RETRIEVE']}));
  const codeInput={repository:'senly/retail-inventory-service',merge_request:'PR-2841',base_commit:'6acb98f',head_commit:'8fe4c2d',pipeline_id:'CI-2841-1638',changed_files:[
    {path:'src/inventory/repository.py',language:'Python',owner:'许浩然',additions:46,deletions:19,coverage_before:91.2,coverage_after:82.4,findings:[{line:118,severity:'高',rule:'DB-PARAM-001',title:'查询条件拼接了请求参数',evidence:'where_clause = "store_id = " + store_id',suggestion:'改用绑定参数，并补充特殊字符与组织范围用例。'}]},
    {path:'src/gateway/client.py',language:'Python',owner:'赵诚',additions:28,deletions:9,coverage_before:88.6,coverage_after:87.1,findings:[{line:74,severity:'中',rule:'HTTP-TIMEOUT-002',title:'外部读取没有显式总超时',evidence:'await client.get(resource_url)',suggestion:'设置连接、读取和总超时；重试只覆盖可重放的读取。'}]},
    {path:'src/auth/request_context.py',language:'Python',owner:'陈思远',additions:17,deletions:3,coverage_before:95.6,coverage_after:95.6,findings:[{line:52,severity:'高',rule:'LOG-REDACT-003',title:'日志包含完整请求头',evidence:'logger.debug("headers=%s", request.headers)',suggestion:'移除 Authorization 和 Cookie 字段，只记录请求编号与脱敏身份。'}]},
    {path:'tests/test_inventory_scope.py',language:'Python',owner:'许浩然',additions:63,deletions:5,coverage_before:89.3,coverage_after:90.8,findings:[]},
    {path:'docs/inventory-api.md',language:'Markdown',owner:'赵诚',additions:22,deletions:8,coverage_before:null,coverage_after:null,findings:[]}
  ],ci_checks:[
    {id:'CHECK-2841-01',name:'单元测试',status:'failed',passed:183,total:186,evidence:'test_inventory_scope.py::test_cross_region_rejected',owner:'许浩然'},
    {id:'CHECK-2841-02',name:'静态检查',status:'passed',passed:46,total:46,evidence:'ruff-2841-8fe4c2d.json',owner:'许浩然'},
    {id:'CHECK-2841-03',name:'依赖审计',status:'passed',passed:38,total:38,evidence:'dependency-lock@8fe4c2d',owner:'陈思远'},
    {id:'CHECK-2841-04',name:'接口回归',status:'failed',passed:22,total:24,evidence:'CONTRACT-INVENTORY-v2.9-rc1',owner:'赵诚'}
  ],coverage_floor:85};
  const caseNames=['授权范围内查询','未授权门店拒绝','凭证过期','缺少商品编号','空批次参数','多商品分页','下一页游标','最大页大小','空库存结果','冻结库存排除','在途量字段','单位字段','金额精度','来源快照','同幂等键重放','同键不同参数','上游超时','限流退避','消费方旧版本','新增必填字段','数组元素类型','关联 Trace','字段空值','跨组织资源'];
  const apiCases=caseNames.map((name,i)=>({id:'API-CASE-'+String(i+1).padStart(3,'0'),name,method:'POST',path:'/v1/inventory/query',expected_status:[200,403,401,422,422,200,200,422,200,200,200,200,200,200,200,409,504,429,200,200,422,200,200,403][i],actual_status:i===15?200:i===19?422:[200,403,401,422,422,200,200,422,200,200,200,200,200,200,200,409,504,429,200,200,422,200,200,403][i],duration_ms:i===16?5000:114+(i*37)%260,trace_id:'TRACE-API-1108-'+String(i+1).padStart(3,'0'),owner:i%2?'赵诚':'许浩然',evidence:i===15?'相同幂等键携带不同 quantity，旧消费方收到 200':i===19?'region_code 从选填变必填，旧请求收到 422':'请求、响应与固定用例断言一致'}));
  const apiInput={service:'inventory-query',environment:'测试环境',provider_version:'v2.9-rc1',consumer_version:'v2.8.0',contract_revision:'CONTRACT-INVENTORY-v2.9-rc1',changes:[
    {field:'request.region_code',location:'request',from_type:'string',to_type:'string',required_before:false,required_after:true,removed:false,consumers:['库存异常助手','移动门店端'],owner:'赵诚'},
    {field:'response.available',location:'response',from_type:'integer',to_type:'number',required_before:true,required_after:true,removed:false,consumers:['补货计划服务'],owner:'许浩然'},
    {field:'response.source_snapshot',location:'response',from_type:'string',to_type:'string',required_before:true,required_after:true,removed:false,consumers:['库存异常助手'],owner:'赵诚'},
    {field:'response.trace_id',location:'response',from_type:null,to_type:'string',required_before:false,required_after:false,removed:false,consumers:['链路观测'],owner:'陈思远'}
  ],cases:apiCases};
  const releaseInput={service:'inventory-agent-service',environment:'生产环境 · 灰度 10%',release_id:'REL-20261108-017',release_version:'v1.9.0-rc2',previous_version:'v1.8.2',window_start:'2026-11-08T09:45:00+08:00',window_end:'2026-11-08T10:15:00+08:00',metrics_before:{requests:1240,error_rate:0.8,p95_ms:940},metrics_after:{requests:1316,error_rate:6.4,p95_ms:3460},changes:[{id:'CHANGE-017-01',component:'inventory-query',detail:'只读查询增加跨区域聚合字段',owner:'赵诚',at:'2026-11-08T09:46:10+08:00'},{id:'CHANGE-017-02',component:'model-router',detail:'灰度路由请求超时由 12 秒调整为 8 秒',owner:'陈思远',at:'2026-11-08T09:46:32+08:00'}],traces:[
    {trace_id:'TRACE-REL-017-001',node:'inventory-query',status:'failed',error:'UPSTREAM_TIMEOUT',duration_ms:5008,at:'2026-11-08T09:49:04+08:00',attempt:1,service:'ERP-read-gateway',version:'v2.9-rc1'},
    {trace_id:'TRACE-REL-017-002',node:'model-router',status:'failed',error:'DEADLINE_EXCEEDED',duration_ms:8011,at:'2026-11-08T09:50:17+08:00',attempt:1,service:'reasoning-gateway',version:'2026.11-rc2'},
    {trace_id:'TRACE-REL-017-003',node:'inventory-query',status:'failed',error:'SCHEMA_MISMATCH',duration_ms:214,at:'2026-11-08T09:51:25+08:00',attempt:1,service:'ERP-read-gateway',version:'v2.9-rc1'},
    {trace_id:'TRACE-REL-017-004',node:'knowledge-retrieval',status:'completed',error:null,duration_ms:186,at:'2026-11-08T09:52:10+08:00',attempt:1,service:'knowledge-index',version:'v3.2'},
    {trace_id:'TRACE-REL-017-005',node:'inventory-query',status:'failed',error:'UPSTREAM_TIMEOUT',duration_ms:5002,at:'2026-11-08T09:54:03+08:00',attempt:2,service:'ERP-read-gateway',version:'v2.9-rc1'},
    {trace_id:'TRACE-REL-017-006',node:'human-review',status:'waiting',error:null,duration_ms:0,at:'2026-11-08T10:01:32+08:00',attempt:1,service:'review-queue',version:'v1.8.2'},
    {trace_id:'TRACE-REL-017-007',node:'output',status:'completed',error:null,duration_ms:24,at:'2026-11-08T10:06:44+08:00',attempt:1,service:'artifact-service',version:'v1.8.2'},
    {trace_id:'TRACE-REL-017-008',node:'model-router',status:'completed',error:null,duration_ms:6240,at:'2026-11-08T10:09:18+08:00',attempt:2,service:'reasoning-gateway',version:'2026.10'}
  ],rollback_policy:{error_rate_threshold:3,p95_threshold_ms:2500,approval_owner:'陈思远',observed_minutes:30}};
  const skills=[
    {slug:'code-change-review',name:'代码变更与合并检查',description:'按固定提交和变更文件整理代码问题、CI 证据与测试缺口，给出可逐项复核的合并检查单。',category:'技术研发',owner:'许浩然',version:'v1.4.2',icon:'code-xml',agents:['code-review'],
      triggers:['Merge Request 新增提交后重新审查','代码负责人核查高风险变更与合并条件'],
      inputs:[field('repository','string','授权仓库路径'),field('merge_request','string','PR 或 MR 固定编号'),field('base_commit','string','比较基线提交 SHA'),field('head_commit','string','本次审查提交 SHA'),field('pipeline_id','string','对应提交的 CI 批次'),field('changed_files','array','变更文件、行级检查证据与覆盖率'),field('ci_checks','array','用例分母、通过数与状态'),field('coverage_floor','number','覆盖率最低要求，百分数')],
      outputs:[field('review_summary','object','变更规模、风险与合并门槛'),field('findings','array','文件、行号、规则、修复建议与责任人'),field('test_gaps','array','失败用例和覆盖率缺口'),field('citations','array','提交、流水线和原检查来源')],
      dependencies:[dependency('工具','read_merge_request_diff','v1.2.0','T02',{tool:'TOOL-GIT-DIFF'}),dependency('知识','代码评审与仓库变更规范','v2.3','K19',{document:'engineering-code-review',version:'v2.3'}),dependency('流程','代码变更评审与修复复核','v1.4.2','F02',{flow:'FLOW-'+((typeof WorkflowContracts!=='undefined')?WorkflowContracts.fingerprint('代码变更评审与修复复核'):'rev-technical-code')})],
      steps:[['固定变更范围','确认仓库、PR、基线和本次提交；所有问题均引用这个 head_commit。'],['归集检查证据','读取文件变更、静态检查、单元测试和契约测试；保留原始结果编号。'],['分级并定位','按高、中、低风险整理已发现的问题，附文件与行号；没有证据的位置列为待核查。'],['核对测试覆盖','检查失败用例、覆盖率门槛与新分支；分别列出测试失败和未覆盖。'],['形成修复清单','为每项问题给出负责人、修复建议与重新验证条件，保留同一 PR。'],['复核合并条件','高风险、失败用例或覆盖率缺口未处理时阻断建议；合并操作由代码负责人执行。']],
      constraints:['仅分析授权仓库与固定提交；不读取密钥、客户原始数据或无关仓库。','新提交产生新的审查结果；不覆盖旧提交的结论。','生成评审意见不会自动合并代码或修改仓库。'],
      references:[{name:'代码评审与仓库变更规范',version:'v2.3',locator:'§2 提交范围；§4 合并门槛',body:'检查项绑定仓库、PR、base_commit、head_commit 与 CI 批次。高风险问题、失败用例及覆盖率缺口需要先处理，再由代码负责人确认。'}],
      context:{scope:'AI 平台研发组 · 授权仓库',roles:['研发工程师','应用负责人'],budget:2.5,sourcePolicy:'使用同一提交的变更和检查证据；不把其他分支结果混入本次审查',retention:'审查记录保留 180 天，引用固定提交与流水线编号'},example:{input:codeInput,expected:{merge_request:'PR-2841',review_status:'需修复后复核',high_risk:2}},
      template:'# {{merge_request}} 代码审查\n\n仓库：{{repository}}\n提交：{{base_commit}} → {{head_commit}}\nCI：{{pipeline_id}}\n\n## 检查结论\n{{review_summary}}\n\n## 行级问题\n{{findings}}\n\n## 测试缺口\n{{test_gaps}}\n\n## 证据\n{{citations}}\n\n代码负责人：________ 复核提交：________'
    },
    {slug:'api-contract-check',name:'接口兼容与联调核查',description:'比较固定接口契约和消费方版本，整理兼容变化、逐用例回归与上线阻断项。',category:'技术研发',owner:'赵诚',version:'v1.2.1',icon:'workflow',agents:['api-integration'],
      triggers:['接口提供方准备发布新契约','消费方联调失败或需要核对旧版本兼容性'],
      inputs:[field('service','string','服务标识'),field('environment','string','联调环境'),field('provider_version','string','提供方候选版本'),field('consumer_version','string','消费方当前版本'),field('contract_revision','string','固定 OpenAPI 契约版本'),field('changes','array','请求与响应字段变更'),field('cases','array','完整回归用例、状态码与 Trace')],
      outputs:[field('compatibility','object','版本、变更数和兼容判断'),field('breaking_changes','array','破坏兼容的字段、消费方和责任人'),field('regressions','array','逐用例预期、实际和证据'),field('release_gate','string','通过复核或阻断待处理')],
      dependencies:[dependency('工具','read_api_contract_evidence','v1.3.1','T02',{tool:'TOOL-API-CONTRACT'}),dependency('知识','接口契约与联调规范','v1.8','K19',{document:'engineering-api-contract',version:'v1.8'}),dependency('接口','接口契约证据查询','v1.3.1','T13',{api:'API-TOOL-TOOL-API-CONTRACT',environment:'测试环境'})],
      steps:[['锁定契约与环境','固定提供方、消费方、契约版本和环境，区分候选契约与已发布契约。'],['核对兼容变化','识别删除字段、类型变化和新增请求必填字段；列出受影响消费方。'],['核对身份与参数','按服务身份、Scope、组织范围、方法和字段定义执行契约检查。'],['汇总逐用例证据','保留全部用例分母，逐条显示预期状态码、实际状态码、耗时与 Trace。'],['区分失败原因','区分契约不兼容、授权不匹配、参数错误、超时和幂等冲突。'],['提交联调结论','未通过用例与破坏兼容变化均形成阻断项；修复后使用新批次重新验证。']],
      constraints:['不使用真实密钥作为样例，不把生产数据带入测试请求。','状态未知的写入先核查原请求；不直接重发。','修改契约草稿不改变已发布版本与既有消费方授权。'],
      references:[{name:'接口契约与联调规范',version:'v1.8',locator:'§3 兼容变化；§5 幂等与回归',body:'契约变化按方向检查；新增请求必填、删除字段和类型变化需确认消费方。保留固定用例分母、错误码、Trace 和幂等证据。'}],
      context:{scope:'业务平台研发 · 授权测试环境',roles:['研发工程师','应用负责人'],budget:1.5,sourcePolicy:'对照同一环境的提供方候选版本、消费方当前版本与固定回归批次',retention:'契约及回归批次保留 180 天，已发布版本持续可追溯'},example:{input:apiInput,expected:{cases:24,passed:22,breaking_changes:2,release_gate:'阻断待处理'}},
      template:'# {{service}} 联调核查\n\n环境：{{environment}}\n提供方：{{provider_version}} · 消费方：{{consumer_version}}\n契约：{{contract_revision}}\n\n## 兼容判断\n{{compatibility}}\n\n## 破坏兼容变化\n{{breaking_changes}}\n\n## 逐用例结果\n{{regressions}}\n\n## 上线门槛\n{{release_gate}}\n\n接口负责人：________ 复核批次：________'
    },
    {slug:'release-incident-triage',name:'发布异常与节点排查',description:'按发布批次和时间窗关联指标、变更与节点证据，输出影响面、待验证原因及恢复条件。',category:'技术研发',owner:'陈思远',version:'v1.3.0',icon:'shield-check',agents:['release-triage'],
      triggers:['灰度发布后错误率或 P95 超过阈值','告警处理需要定位到具体服务、节点和版本'],
      inputs:[field('service','string','受影响应用服务'),field('environment','string','发布环境与灰度比例'),field('release_id','string','发布批次'),field('release_version','string','本次候选版本'),field('previous_version','string','上一稳定版本'),field('window_start','string','统计窗口开始时间'),field('window_end','string','统计窗口结束时间'),field('metrics_before','object','发布前同口径请求数、错误率与 P95'),field('metrics_after','object','发布后同口径指标'),field('changes','array','变更项、组件、负责人和时间'),field('traces','array','同一时间窗的节点与 Attempt 证据'),field('rollback_policy','object','阈值、观察期和审批负责人')],
      outputs:[field('impact','object','指标变化、样本和异常节点'),field('node_findings','array','节点、错误、版本与 Trace'),field('timeline','array','发布与异常时序'),field('recovery_plan','array','下一步验证与审批条件')],
      dependencies:[dependency('工具','read_release_trace_window','v1.1.0','T02',{tool:'TOOL-RELEASE-TRACE'}),dependency('知识','发布与故障处置手册','v3.1','K19',{document:'engineering-release-runbook',version:'v3.1'}),dependency('接口','发布链路证据查询','v1.1.0','T13',{api:'API-TOOL-TOOL-RELEASE-TRACE',environment:'测试环境'})],
      steps:[['固定发布与窗口','确认发布批次、环境、灰度比例和统计时间窗，区分前后版本。'],['核对指标变化','比较同口径错误率与 P95，保留请求数与阈值；避免把少量样本推广为全量故障。'],['逐节点查证','按 Trace、节点、Attempt 和服务版本整理失败；人工等待与执行失败分别记录。'],['关联变更证据','在时间窗内对照发生变更的组件；时间相关性只作为待验证线索。'],['制定验证顺序','先查只读依赖、契约和授权，再验证恢复路径，禁止重复执行状态未知的写入。'],['生成处置建议','按阈值提出暂停放量或回滚待审批建议，保留原运行状态与下一步负责人。']],
      constraints:['只读取指定时间窗的脱敏指标和链路，不读取请求中的敏感业务正文。','关联变更不能单独证明故障原因，结论需对应节点证据。','暂停放量、恢复和回滚均保留审批，分析结果不直接执行生产变更。'],
      references:[{name:'发布与故障处置手册',version:'v3.1',locator:'§4 灰度观察；§6 恢复与回滚',body:'发布问题按批次、时间窗和 Trace 定位。错误率和 P95 超出阈值时暂停放量；回滚由发布负责人复核，终态 Run 和未知业务回执保持原记录。'}],
      context:{scope:'AI 平台研发组 · 应用运行只读范围',roles:['研发工程师','应用负责人'],budget:3,sourcePolicy:'只使用指定发布批次、时间窗和节点证据；结论区分事实与待验证原因',retention:'故障与处置记录保留 365 天，关联发布和固定配置版本'},example:{input:releaseInput,expected:{release_id:'REL-20261108-017',failed_traces:4,review_status:'暂停放量建议待审批'}},
      template:'# {{release_id}} 发布异常排查\n\n服务：{{service}} · {{environment}}\n版本：{{previous_version}} → {{release_version}}\n窗口：{{window_start}} — {{window_end}}\n\n## 影响范围\n{{impact}}\n\n## 节点证据\n{{node_findings}}\n\n## 处理时序\n{{timeline}}\n\n## 恢复建议\n{{recovery_plan}}\n\n发布负责人：________ 审批记录：________'
    }
  ];
  const tools=[
    {id:'TOOL-GIT-DIFF',name:'仓库变更与 CI 证据读取',protocol:'REST',system:'GitLab / CI',mode:'读取',version:'v1.2.0',scope:'repository:read / pipeline:read',resourceScope:'senly/retail-* · 固定 PR 与 commit',credential:'GITLAB-REVIEW-READ',status:'正常',operation:'read_merge_request_diff',calls:0,p95:0.42,category:'技术研发'},
    {id:'TOOL-API-CONTRACT',name:'接口契约证据查询',protocol:'REST',system:'API 契约库',mode:'读取',version:'v1.3.1',scope:'contract:read / test:read',resourceScope:'授权 service_id · 测试环境固定批次',credential:'CONTRACT-READ-TEST',status:'正常',operation:'read_api_contract_evidence',calls:0,p95:0.28,category:'技术研发'},
    {id:'TOOL-RELEASE-TRACE',name:'发布链路证据查询',protocol:'REST',system:'发布平台 / Trace',mode:'读取',version:'v1.1.0',scope:'release:read / trace:read',resourceScope:'授权应用 · 脱敏 Trace · 30 分钟窗口',credential:'OBSERVABILITY-READ',status:'正常',operation:'read_release_trace_window',calls:0,p95:0.63,category:'技术研发'}
  ];
  const toolSpecs={
    'TOOL-GIT-DIFF':{method:'GET',path:'/internal/v1/repositories/{repository_id}/merge-requests/{merge_request}/evidence',inputFields:[field('repository_id','string','授权仓库路径'),field('merge_request','string','固定 PR 编号'),field('base_commit','string','基线提交 SHA'),field('head_commit','string','审查提交 SHA')],body:{repository_id:codeInput.repository,merge_request:'PR-2841',base_commit:codeInput.base_commit,head_commit:codeInput.head_commit},response:{request_id:'REQ-GIT-2841-01',repository_id:codeInput.repository,merge_request:'PR-2841',base_commit:codeInput.base_commit,head_commit:codeInput.head_commit,pipeline_id:codeInput.pipeline_id,changed_files:codeInput.changed_files,ci_checks:codeInput.ci_checks}},
    'TOOL-API-CONTRACT':{method:'GET',path:'/internal/v1/contracts/{service_id}/evidence',inputFields:[field('service_id','string','接口服务标识'),field('environment','string','已授权环境'),field('provider_version','string','提供方版本'),field('consumer_version','string','消费方版本')],body:{service_id:apiInput.service,environment:'测试环境',provider_version:apiInput.provider_version,consumer_version:apiInput.consumer_version},response:{request_id:'REQ-CONTRACT-1108-014',...clone(apiInput)}},
    'TOOL-RELEASE-TRACE':{method:'GET',path:'/internal/v1/releases/{release_id}/trace-window',inputFields:[field('release_id','string','发布批次'),field('service_id','string','授权服务'),field('window_start','string','开始时间 ISO 8601'),field('window_end','string','结束时间 ISO 8601')],body:{release_id:releaseInput.release_id,service_id:releaseInput.service,window_start:releaseInput.window_start,window_end:releaseInput.window_end},response:{request_id:'REQ-TRACE-017-01',...clone(releaseInput)}}
  };
  const flowSeeds=[
    {name:'代码变更评审与修复复核',agent:'code-review',skill:'code-change-review',tool:'TOOL-GIT-DIFF',document:'engineering-code-review',documentTitle:'代码评审与仓库变更规范',documentVersion:'v2.3',version:'v1.4.2',owner:'许浩然',event:'merge_request.updated',trigger:'PR-2841 新增提交'},
    {name:'接口契约回归与上线核查',agent:'api-integration',skill:'api-contract-check',tool:'TOOL-API-CONTRACT',document:'engineering-api-contract',documentTitle:'接口契约与联调规范',documentVersion:'v1.8',version:'v1.2.1',owner:'赵诚',event:'contract.candidate.created',trigger:'inventory-query 候选契约登记'},
    {name:'灰度发布异常与恢复复核',agent:'release-triage',skill:'release-incident-triage',tool:'TOOL-RELEASE-TRACE',document:'engineering-release-runbook',documentTitle:'发布与故障处置手册',documentVersion:'v3.1',version:'v1.3.0',owner:'陈思远',event:'release.alert.triggered',trigger:'REL-20261108-017 观察期告警'}
  ];
  function invalid(errors){return {status:'需要补充',errors,output:null};}
  function evaluateSkill(skill,input){
    const errors=[];
    if(skill.slug==='code-change-review'){
      if(!input.changed_files.length)errors.push('changed_files：请提供当前提交的变更文件');
      if(!input.ci_checks.length)errors.push('ci_checks：请提供当前提交的检查批次');
      if(input.base_commit===input.head_commit)errors.push('base_commit 与 head_commit 不能相同');
      if(input.coverage_floor>100)errors.push('coverage_floor：覆盖率需为 0–100');
      for(const f of input.changed_files)if(!f||typeof f.path!=='string'||!Number.isInteger(f.additions)||!Number.isInteger(f.deletions)||!Array.isArray(f.findings)||f.findings.some(x=>!x||!Number.isInteger(x.line)||x.line<1||!['高','中','低'].includes(x.severity)||!x.evidence||!x.rule))errors.push('变更文件需要路径、有效行数和可定位的规则证据');
      for(const c of input.ci_checks)if(!c||!c.id||!['passed','failed','running','pending'].includes(c.status)||!Number.isInteger(c.total)||!Number.isInteger(c.passed)||c.total<0||c.passed<0||c.passed>c.total)errors.push('CI 检查需要固定编号、状态和有效用例分母');
      if(errors.length)return invalid([...new Set(errors)]);
      const findings=input.changed_files.flatMap(f=>f.findings.map(x=>({...clone(x),file:f.path,owner:f.owner,commit:input.head_commit}))),test_gaps=input.ci_checks.filter(c=>c.status!=='passed'||c.passed!==c.total).map(c=>({kind:'CI',name:c.name,passed:c.passed,total:c.total,status:c.status,evidence:c.evidence,owner:c.owner}));
      for(const f of input.changed_files)if(Number.isFinite(f.coverage_after)&&f.coverage_after<input.coverage_floor)test_gaps.push({kind:'覆盖率',file:f.path,before:f.coverage_before,after:f.coverage_after,required:input.coverage_floor,owner:f.owner});
      const high=findings.filter(x=>x.severity==='高').length,output={repository:input.repository,merge_request:input.merge_request,base_commit:input.base_commit,head_commit:input.head_commit,pipeline_id:input.pipeline_id,review_summary:{files:input.changed_files.length,additions:input.changed_files.reduce((n,f)=>n+f.additions,0),deletions:input.changed_files.reduce((n,f)=>n+f.deletions,0),high_risk:high,medium_risk:findings.filter(x=>x.severity==='中').length,test_gaps:test_gaps.length,merge_gate:high||test_gaps.length?'阻断待处理':'待代码负责人复核'},findings,test_gaps,citations:[{source:input.repository,version:input.head_commit,location:input.merge_request},{source:input.pipeline_id,version:input.head_commit,location:'CI 检查批次'}],review_status:high||test_gaps.length?'需修复后复核':'待代码负责人复核',write_requested:false};
      return {status:'已生成结果',errors:[],output};
    }
    if(skill.slug==='api-contract-check'){
      if(!input.cases.length)errors.push('cases：请提供固定回归用例集');
      if(new Set(input.cases.map(c=>c?.id)).size!==input.cases.length)errors.push('用例编号重复，无法确定固定分母');
      for(const c of input.cases)if(!c?.id||!c.trace_id||!Number.isInteger(c.expected_status)||!Number.isInteger(c.actual_status)||!Number.isFinite(c.duration_ms)||c.duration_ms<0)errors.push('回归用例须包含编号、预期/实际状态码、耗时与 Trace');
      for(const c of input.changes)if(!c?.field||!['request','response'].includes(c.location)||typeof c.required_before!=='boolean'||typeof c.required_after!=='boolean'||!Array.isArray(c.consumers))errors.push('字段变化须包含方向、必填状态与消费方');
      if(errors.length)return invalid([...new Set(errors)]);
      const breaking_changes=input.changes.filter(c=>c.removed||c.from_type&&c.from_type!==c.to_type||c.location==='request'&&!c.required_before&&c.required_after).map(c=>({...clone(c),reason:c.removed?'字段删除':c.from_type&&c.from_type!==c.to_type?'字段类型发生变化':'请求新增必填要求'}));
      const regressions=input.cases.map(c=>({...clone(c),passed:c.expected_status===c.actual_status})),passed=regressions.filter(c=>c.passed).length,release_gate=breaking_changes.length||passed!==regressions.length?'阻断待处理':'待接口负责人复核';
      return {status:'已生成结果',errors:[],output:{service:input.service,environment:input.environment,provider_version:input.provider_version,consumer_version:input.consumer_version,contract_revision:input.contract_revision,compatibility:{changes:input.changes.length,breaking:breaking_changes.length,cases:regressions.length,passed,failed:regressions.length-passed,pass_rate:(passed/regressions.length*100).toFixed(1)+'%'},breaking_changes,regressions,release_gate,review_status:release_gate,write_requested:false}};
    }
    if(skill.slug==='release-incident-triage'){
      const start=Date.parse(input.window_start),end=Date.parse(input.window_end);
      if(!Number.isFinite(start)||!Number.isFinite(end)||end<=start)errors.push('观察窗口需要有效的开始与结束时间');
      for(const value of [input.metrics_before,input.metrics_after])if(!value||!Number.isFinite(value.requests)||!Number.isFinite(value.error_rate)||!Number.isFinite(value.p95_ms)||value.requests<1||value.error_rate<0||value.error_rate>100||value.p95_ms<0)errors.push('前后指标需要请求数、错误率和 P95');
      if(!input.rollback_policy?.approval_owner||!Number.isFinite(input.rollback_policy.error_rate_threshold)||!Number.isFinite(input.rollback_policy.p95_threshold_ms))errors.push('恢复策略需要阈值与审批负责人');
      for(const c of input.changes)if(!c?.id||!c.component||!c.detail||!c.owner||!Number.isFinite(Date.parse(c.at)))errors.push('变更记录需要编号、组件、说明、负责人和时间');
      for(const t of input.traces)if(!t?.trace_id||!t.node||!['completed','failed','waiting'].includes(t.status)||!Number.isFinite(t.duration_ms)||t.duration_ms<0||!Number.isInteger(t.attempt)||t.attempt<1||t.status==='failed'&&!t.error||!Number.isFinite(Date.parse(t.at))||Date.parse(t.at)<start||Date.parse(t.at)>end)errors.push('Trace 需要有效节点、状态及观察窗内的时间');
      if(errors.length)return invalid([...new Set(errors)]);
      const failures=input.traces.filter(t=>t.status==='failed'),nodeNames=[...new Set(failures.map(t=>t.node))],node_findings=nodeNames.map(name=>{const rows=failures.filter(t=>t.node===name);return {node:name,failed:rows.length,errors:[...new Set(rows.map(t=>t.error))],services:[...new Set(rows.map(t=>t.service))],versions:[...new Set(rows.map(t=>t.version))],trace_ids:rows.map(t=>t.trace_id),related_changes:input.changes.filter(c=>c.component===name).map(c=>c.id),conclusion:'节点异常已记录，变更关联仍待验证'};});
      const breached=input.metrics_after.error_rate>input.rollback_policy.error_rate_threshold||input.metrics_after.p95_ms>input.rollback_policy.p95_threshold_ms;
      return {status:'已生成结果',errors:[],output:{release_id:input.release_id,service:input.service,environment:input.environment,release_version:input.release_version,window_start:input.window_start,window_end:input.window_end,impact:{requests:input.metrics_after.requests,error_rate:input.metrics_after.error_rate,error_rate_change_pp:Math.round((input.metrics_after.error_rate-input.metrics_before.error_rate)*10)/10,p95_ms:input.metrics_after.p95_ms,p95_change_ms:input.metrics_after.p95_ms-input.metrics_before.p95_ms,trace_samples:input.traces.length,failed_traces:failures.length,waiting_nodes:input.traces.filter(t=>t.status==='waiting').length,threshold_exceeded:breached},node_findings,timeline:[...input.changes.map(c=>({at:c.at,event:'发布变更',id:c.id,detail:c.component+' · '+c.detail})),...input.traces.map(t=>({at:t.at,event:t.status==='failed'?'节点异常':t.status==='waiting'?'等待人工':'节点完成',id:t.trace_id,detail:t.node+(t.error?' · '+t.error:'')}))].sort((a,b)=>a.at.localeCompare(b.at)),recovery_plan:[{step:1,action:breached?'暂停继续放量，提交发布负责人确认':'继续观察固定时间窗',owner:input.rollback_policy.approval_owner,status:'待确认'},{step:2,action:'按异常节点核对只读依赖、契约和授权，保留原 Trace 与 Attempt',owner:'接口与平台值班研发',status:'待执行'},{step:3,action:'验证上一稳定版本 '+input.previous_version+' 的恢复条件，审批后决定是否回滚',owner:input.rollback_policy.approval_owner,status:'待审批'}],review_status:breached?'暂停放量建议待审批':'继续观察待复核',write_requested:false}};
    }
    return null;
  }
  function apiSpec(id){const spec=toolSpecs[id];if(!spec)return null;const result=clone(spec);result.schema={type:'object',properties:Object.fromEntries(result.inputFields.map(f=>[f.name,{type:f.type,description:f.description,minLength:f.type==='string'?1:undefined}])),required:result.inputFields.filter(f=>f.required).map(f=>f.name),additionalProperties:false};return result;}
  function toolSchema(id){return apiSpec(id)?.schema||null;}
  function flowId(name){return 'FLOW-'+WorkflowContracts.fingerprint(name);}
  function flowGraph(flow){
    const s=skills.find(s=>s.slug===flow.skill),t=tools.find(t=>t.id===flow.tool),spec=apiSpec(t.id),node=(id,kind,title,x,y,config)=>({id,type:kind==='if-else'?'diamond':'rect',x,y,text:title,properties:{kind,config,technicalAsset:true}});
    const nodes=[node('input','start','固定任务与版本',120,160,{输入变量:s.inputs.map(v=>v.name+':'+v.type).join(', '),必填变量:s.inputs.filter(v=>v.required).map(v=>v.name).join(', ')}),node('evidence','http-request',t.name,360,90,{方法:'GET',URL:spec.path.replace(/\{(\w+)\}/g,(_,key)=>'{{start.'+({repository_id:'repository',service_id:'service'}[key]||key)+'}}'),认证:'凭证引用 '+t.credential,工具:t.operation,工具版本:t.version,请求体:JSON.stringify(spec.body),超时秒数:'5'}),node('policy','http-request','读取 '+flow.documentTitle,360,310,{方法:'GET',URL:'/knowledge/published/'+flow.document,认证:'凭证引用 KNOWLEDGE-READ',知识集合:flow.documentTitle,来源文档:flow.document,知识版本:flow.documentVersion,超时秒数:'5'}),node('analysis','agent-v2',s.name,620,160,{策略:'证据检查与结果整理',模型:'企业通用语言模型',模型版本:'2026.10',Skills:s.slug,Skill版本:s.version,工具:t.operation,工具版本:t.version,最大迭代:'6',指令:s.description,输出格式:'JSON Schema'}),node('gate','if-else','是否需要人工确认',860,160,{变量:'{{analysis.review_required}}',运算符:'等于',比较值:'true',其他分支:'ELSE'}),node('review','human-input',flow.owner+' · 复核',1080,90,{接收人:flow.owner,表单:'请核对固定输入、证据和处理建议。',输入字段:'意见:paragraph,决定:select',处理动作:'批准:approve,退回:reject',等待小时:'72',超时分支:'转交项目负责人'}),node('report','template-transform','整理技术核查报告',1080,310,{模板:'{{analysis.output}}',输出类型:'string'}),node('output','end','交付核查结果',1320,220,{输出变量:'report={{report.text}}',输出类型:'object'})];
    const edges=[['input','evidence'],['input','policy'],['evidence','analysis'],['policy','analysis'],['analysis','gate'],['gate','review','IF'],['gate','report','ELSE'],['review','report'],['report','output']].map(([sourceNodeId,targetNodeId,text],i)=>({id:'edge-tech-'+i,type:'polyline',sourceNodeId,targetNodeId,...(text?{text}:{})}));
    return {nodes,edges};
  }
  function seedFlows(){
    const data=DEMO.datasets[LIST_DATA.F01];if(!data)return;
    saved.workflowDocuments??={};
    for(const f of flowSeeds){
      if(!data.rows.some(row=>row[0]===f.name)){const row=[f.name,f.version,f.owner,day+' 11:20','联调中'];row.category='技术研发';data.rows.push(row);if(data.raw&&data.raw!==data.rows)data.raw.push(row);}
      const old=data.rows.find(row=>row[0]===f.name);old.category='技术研发';
      if(saved.workflowDocuments[f.name])continue;
      const skill=skills.find(s=>s.slug===f.skill),graph=flowGraph(f),variables=skill.inputs.map(v=>({name:v.name,scope:'输入变量',type:v.type,value:clone(skill.example.input[v.name]),required:v.required,description:v.description}));
      variables.push({name:'api_credential',scope:'环境变量',type:'secret',credential_ref:tools.find(t=>t.id===f.tool).credential,required:true,description:'只读研发工具身份引用'});
      const state={documentId:'WF-'+WorkflowContracts.fingerprint(f.name).slice(4),name:f.name,category:'技术研发',graph,variables,dependencies:WorkflowContracts.dependencies(graph),triggers:[{id:'TRIGGER-'+f.agent,type:'Webhook',name:f.trigger,event:f.event,enabled:true,auth:'HMAC-SHA256',dedup:'event_id + source_revision'}],observability:{traces:true,retainDays:180,sampling:100,redaction:'request_headers / source_code_secrets'},versions:[],runs:[],notes:['同一版本的输入、知识、工具和输出保持关联。'],mode:'Workflow',status:'草稿',revision:3,settings:{technicalAsset:{agent:f.agent,skill:f.skill,tool:f.tool}}};
      for(let i=0;i<2;i++)state.versions.push({id:'WFVER-TECH-'+f.agent+'-'+i,name:i===0?'v1.0.0':f.version,description:i===0?'固定技术核查步骤、输入输出与复核责任':'补齐错误处理、版本关联和逐项证据',time:'2026/11/0'+(i===0?'5':'8')+' 10:30:00',graph:clone(graph),snapshot:{mode:state.mode,variables:clone(variables),dependencies:clone(state.dependencies),triggers:clone(state.triggers),observability:clone(state.observability),features:{},settings:clone(state.settings)},published:false});
      for(let i=0;i<2;i++){
        const input=clone(skill.example.input);if(i===1)delete input[skill.inputs.find(v=>v.required).name];
        const run=WorkflowContracts.makeRun(graph,input,{variables,documentId:state.documentId,businessKey:'TECH-'+f.agent+'-1108-'+(i+1)});run.id='RUN-TECH-'+f.agent.toUpperCase()+'-00'+(i+1);run.time='2026/11/08 '+(i?'10:34:00':'10:42:00');run.startedAt='2026-11-08T'+(i?'10:34:00':'10:42:00')+'+08:00';run.environment='研发联调';state.runs.push(run);
      }
      state.selectedRunId=state.runs[0].id;saved.workflowDocuments[f.name]=state;
    }
  }
  function seedTrials(){
    for(const seed of skills){const r=SenlyProductV3.record(seed.slug);if(r.technicalTrialsV8)continue;
      const values=[clone(seed.example.input),clone(seed.example.input),clone(seed.example.input)];delete values[1][seed.inputs[0].name];
      if(seed.slug==='code-change-review'){values[2].changed_files.forEach(f=>{f.findings=[];if(f.coverage_after!==null)f.coverage_after=94.2;});values[2].ci_checks.forEach(c=>{c.status='passed';c.passed=c.total;});values[2].head_commit='b28e71a';values[2].pipeline_id='CI-2841-1712';}
      if(seed.slug==='api-contract-check'){values[2].changes=values[2].changes.filter(c=>!c.from_type||c.from_type===c.to_type&&!(!c.required_before&&c.required_after));values[2].cases.forEach(c=>c.actual_status=c.expected_status);values[2].provider_version='v2.9-rc2';values[2].contract_revision='CONTRACT-INVENTORY-v2.9-rc2';}
      if(seed.slug==='release-incident-triage'){values[2].metrics_after={requests:1328,error_rate:0.9,p95_ms:1060};values[2].traces=values[2].traces.map(t=>({...t,status:t.status==='failed'?'completed':t.status,error:null}));}
      r.trialHistory=values.map((input,i)=>({id:'TRIAL-TECH-'+seed.slug+'-'+(i+1),slug:seed.slug,version:seed.version,at:'2026-11-08 '+['10:42:00','10:35:00','10:18:00'][i],input,...SenlyProductV3.evaluateSkill(seed,input)}));r.technicalTrialsV8=true;
    }
  }
  function setup(){
    SenlyProductV3.registerAssets({agents,skills});
    seedTrials();seedFlows();persist();
  }
  function workflowDebugForm(state){const slug=state?.settings?.technicalAsset?.skill,skill=skills.find(s=>s.slug===slug);return skill?`<label class="field">技术任务输入<textarea id="wf-project-input" rows="10" spellcheck="false" aria-label="技术流程调试输入">${esc(JSON.stringify(skill.example.input,null,2))}</textarea></label>`:'';}
  function assetPanel(agent){
    if(!agent.technical||!['developer','governance'].includes(SenlyBusinessV2.context().workbench))return '';
    const f=flowSeeds.find(f=>f.agent===agent.id),s=skills.find(s=>s.slug===agent.skill),t=tools.find(t=>t.id===f.tool),url=(id,p)=>'#'+id+'?'+new URLSearchParams(p).toString();
    return panel('关联研发资产',`<div class="tech8-asset-links">${[['D02','开发项目',agent.name,{project:agent.id}],['S02','Skill',s.name,{skill:s.slug,version:s.version}],['F02','公共流程',f.name,{flow:flowId(f.name)}],['T02','工具',t.name,{tool:t.id}],['T13','接口文档',t.name,{api:'API-TOOL-'+t.id}],['K19','企业知识',f.documentTitle,{document:f.document,version:f.documentVersion}]].map(([id,label,title,p])=>`<a href="${esc(url(id,p))}"><span>${esc(label)}</span><strong>${esc(title)}</strong><small>查看固定对象 →</small></a>`).join('')}</div>`);
  }
  function agentRunRows(agent){
    if(!agent.technical)return null;
    const p=typeof SenlyDevV4!=='undefined'?SenlyDevV4.projects().find(p=>p.id===agent.id):null,rows=p?.runs||[];
    if(!rows.length)return '<p class="caption">研发项目正在准备首轮调试。</p>';
    return `<div class="table-wrap"><table><thead><tr><th>研发调试 / Run</th><th>环境 / 版本</th><th>状态</th><th>节点</th><th>操作</th></tr></thead><tbody>${rows.map(r=>`<tr><td><strong>${esc(r.id)}</strong><small class="caption block">${esc(r.createdAt)}</small></td><td>${esc(r.environment)}<small class="caption block">${esc(r.skillSnapshot?.version||p.skill.version)} · 草稿 r${r.revision}</small></td><td>${pill({completed:'已完成',failed:'失败',review:'待复核',paused:'断点暂停',waiting:'等待服务',cancelled:'已停止'}[r.status]||r.status)}</td><td>${r.nodes.length} 个</td><td>${['developer','governance'].includes(SenlyBusinessV2.context().workbench)?`<a class="text-button" href="#R09?project=${encodeURIComponent(agent.id)}&amp;devrun=${encodeURIComponent(r.id)}">查看节点 →</a>`:`<button class="text-button" data-tech8-run="${esc(r.id)}" data-tech8-project="${esc(p.id)}">查看核查结果 →</button>`}</td></tr>`).join('')}</tbody></table></div><p class="caption">上述为项目调试记录；生产运行与费用按接入后的调用回执统计。</p>`;
  }
  function outcomeHtml(agent,o){
    if(!agent.technical||!o)return null;
    if(agent.id==='code-review')return `<h3>${esc(o.merge_request)} · ${esc(o.review_status)}</h3>${facts({变更文件:o.review_summary.files+' 个',高风险:o.review_summary.high_risk+' 项',测试缺口:o.test_gaps.length+' 项',固定提交:o.head_commit})}<div class="tech8-results">${o.findings.slice(0,4).map(f=>`<article>${pill(f.severity+'风险')}<strong>${esc(f.title)}</strong><code>${esc(f.file)}:${f.line}</code><p>${esc(f.suggestion)}</p></article>`).join('')}</div>`;
    if(agent.id==='api-integration')return `<h3>${esc(o.service)} · ${esc(o.release_gate)}</h3>${facts({回归用例:o.compatibility.cases+' 项',通过:o.compatibility.passed+' 项',未通过:o.compatibility.failed+' 项',兼容变化:o.breaking_changes.length+' 项'})}<div class="tech8-results">${o.breaking_changes.map(c=>`<article><strong>${esc(c.field)}</strong><p>${esc(c.reason)} · ${esc(c.owner)}</p><small>影响 ${esc(c.consumers.join('、'))}</small></article>`).join('')}</div>`;
    return `<h3>${esc(o.release_id)} · ${esc(o.review_status)}</h3>${facts({错误率:o.impact.error_rate+'%',P95:o.impact.p95_ms+' ms',异常链路:o.impact.failed_traces+' / '+o.impact.trace_samples,等待人工:o.impact.waiting_nodes+' 项'})}<div class="tech8-results">${o.node_findings.map(n=>`<article><strong>${esc(n.node)}</strong><p>${esc(n.errors.join(' / '))}</p><small>${esc(n.conclusion)}</small></article>`).join('')}</div>`;
  }
  function toolRegressions(id){const t=tools.find(t=>t.id===id);if(!t)return null;const spec=apiSpec(id),keys=Object.keys(spec.body);return [
    ['TECH-001','授权对象读取',JSON.stringify(spec.body),'200','返回固定对象、版本与证据','通过'],
    ['TECH-002','跨资源范围','repository/service 不在授权清单','403','拒绝跨仓库或跨服务读取','通过'],
    ['TECH-003','缺少必填字段',keys[0]+'=空','422','返回字段路径；不调用上游','通过'],
    ['TECH-004','旧凭证失效',t.credential+'@old','401','要求重新核查只读身份','通过'],
    ['TECH-005','来源版本失配',id==='TOOL-GIT-DIFF'?'head_commit 已变化':id==='TOOL-API-CONTRACT'?'contract_revision 已更新':'release_id 与 service_id 不匹配','409','拒绝混用版本，保留原证据','通过'],
    ['TECH-006','返回内容脱敏','Authorization / token / 原始业务正文','200','只返回脱敏证据和资源引用','通过'],
    ['TECH-007','上游读取超时','5 秒未返回','504','保持待核查，按只读策略重试','待复核']
  ];}
  function conversationDetails(id,input,output){
    const a=agents.find(a=>a.id===id);if(!a||!output)return null;
    const sections=[],sources=[],section=(title,paragraphs=[],headers=null,rows=null)=>({title,paragraphs,headers,rows});let next;
    if(id==='code-review'){
      sections.push(section('本次审查范围',[],['仓库','PR','基线提交','审查提交','CI 批次'],[[input.repository,input.merge_request,input.base_commit,input.head_commit,input.pipeline_id]]));
      sections.push(section('文件与规则证据',[],['文件 / 行号','优先级','问题','修复建议','责任人'],output.findings.map(f=>[f.file+':'+f.line,f.severity,f.rule+' · '+f.title,f.suggestion,f.owner])));
      sections.push(section('测试与合并条件',[],['检查项','当前结果','要求','责任人'],output.test_gaps.map(g=>g.kind==='CI'?[g.name,g.passed+' / '+g.total+' · '+g.status,'固定批次全部通过',g.owner]:[g.file,g.after+'%','≥ '+g.required+'%',g.owner])));
      if(!output.findings.length&&!output.test_gaps.length)sections.push(section('本轮复核结果',['本轮提交的已提供检查项均满足当前规则；由代码负责人结合变更语义确认合并。']));
      sources.push({name:input.repository,version:input.head_commit,location:input.merge_request},{name:'CI 检查批次',version:input.pipeline_id,location:'同一提交的测试与规则证据'});
      next=output.review_summary.merge_gate==='阻断待处理'?'按文件与行号修复问题，补充失败用例后重新审查新提交；本轮结论保留。':'由代码负责人复核 '+input.head_commit+'，确认后在原 PR 处理合并。';
    }else if(id==='api-integration'){
      sections.push(section('固定契约与回归范围',[],['服务','环境','提供方','消费方','用例分母'],[[input.service,input.environment,input.provider_version,input.consumer_version,output.compatibility.cases+' 项']]));
      sections.push(section('兼容变更',[],['字段','方向','原因','受影响消费方','负责人'],output.breaking_changes.map(c=>[c.field,c.location,c.reason,c.consumers.join('、'),c.owner])));
      sections.push(section('逐项回归结果',[],['用例','预期 / 实际','耗时','Trace','结论'],output.regressions.map(c=>[c.id+' · '+c.name,c.expected_status+' / '+c.actual_status,c.duration_ms+' ms',c.trace_id,c.passed?'通过':'未通过'])));
      sources.push({name:'接口契约',version:input.contract_revision,location:input.service+' / '+input.environment},{name:'固定回归批次',version:input.provider_version,location:output.compatibility.cases+' 项用例及对应 Trace'});
      next=output.release_gate==='阻断待处理'?'先处理破坏兼容变化与失败用例，提供方修订候选版本后重新执行同一组回归。':'接口负责人复核消费方兼容性与授权范围，再进入项目发布检查。';
    }else{
      sections.push(section('发布观察窗',[],['服务','发布批次','候选 / 稳定版本','观察窗口'],[[input.service,input.release_id,input.release_version+' / '+input.previous_version,input.window_start+' — '+input.window_end]]));
      sections.push(section('异常节点证据',[],['节点','失败数','错误','版本','Trace'],output.node_findings.map(n=>[n.node,n.failed,n.errors.join(' / '),n.versions.join(' / '),n.trace_ids.join('、')])));
      sections.push(section('变更与异常时序',[],['时间','事件','编号','说明'],output.timeline.map(t=>[t.at,t.event,t.id,t.detail])));
      sections.push(section('恢复与审批',[],['顺序','处理事项','负责人','状态'],output.recovery_plan.map(p=>[p.step,p.action,p.owner,p.status])));
      sources.push({name:'发布批次',version:input.release_version,location:input.release_id},{name:'运行指标与链路样本',version:input.window_start+' — '+input.window_end,location:output.impact.trace_samples+' 个 Trace 样本，包含 '+output.impact.failed_traces+' 个失败样本'});
      next=output.impact.threshold_exceeded?'将暂停放量建议交发布负责人审批，先核对异常节点及旧版恢复条件；不重放状态未知的写入。':'保留当前观察窗证据，由发布负责人决定是否继续放量。';
    }
    return {sections,sources,next,nextLinks:[{label:'查看 '+a.name,page:'A02',params:{agent:a.id},kind:'text-button'},{label:'查看技能资产',page:'S02',params:{skill:a.skill},kind:'text-button'}]};
  }
  function processNodes(message){
    const a=agents.find(a=>a.id===message.agentId);if(!a)return null;
    const s=skills.find(s=>s.slug===a.skill),input=message.input||{},output=message.result?.output,errors=message.result?.errors||[],source=input.head_commit||input.contract_revision||input.release_version||'待提供版本',businessObject=input.merge_request||input.release_id||input.service||null;
    const node=(id,title,kind,status,input,output,note,links=[])=>({id,title,kind,status,input:clone(input??{}),output:clone(output??{}),note,links});
    const nodes=[
      node('goal','接收研发任务','输入','done',{question:message.question,capability:message.capability||a.id},{agent:a.name,agentVersion:message.agentVersion||a.version},'任务目标、当前能力与原始问题一起保留。',[{label:'智能体详情',page:'A02',params:{agent:a.id}}]),
      node('scope','固定研发对象与版本','范围','done',{scope:s.context.scope,repository:input.repository,environment:input.environment,window_start:input.window_start,window_end:input.window_end},{object:businessObject,source_version:source,owner:message.owner||s.owner},'仓库提交、接口契约或发布批次保持原始身份，不切换到其他默认对象。'),
      node('asset','绑定研发 Skill','资产','done',{agent:a.id},{skill:s.slug,version:message.skillVersion||s.version,dependencies:s.dependencies.map(d=>({kind:d.kind,name:d.name,version:d.version}))},'使用固定的技能、知识与工具版本。',[{label:'查看 Skill',page:'S02',params:{skill:s.slug,version:message.skillVersion||s.version}}]),
      node('input','核对结构与证据范围','校验',output?'done':'blocked',{fields:Object.keys(input),source},{requiredFields:s.inputs.filter(f=>f.required).map(f=>f.name),errors},output?'输入满足本次技术核查字段要求。':errors.join('；'))
    ];
    if(!output){nodes.push(node('evaluate','等待补充研发证据','规则','skipped',{},null,'资料未通过检查，未产生审查或处置结论。'));return nodes;}
    const detail=conversationDetails(a.id,input,output),issueCount=output.review_summary?output.review_summary.high_risk+output.test_gaps.length:output.compatibility?output.compatibility.failed+output.breaking_changes.length:output.impact.failed_traces;
    nodes.push(node('evaluate',a.id==='code-review'?'整理行级问题与测试缺口':a.id==='api-integration'?'核对兼容变化与逐用例结果':'关联指标与异常节点','规则','done',input,output,'只依据本轮输入执行固定检查，输出保留原始编号与版本。'));
    nodes.push(node('branch','核对阻断与复核条件','分支','review',{issueCount,review_status:output.review_status},{nextAction:detail.next,externalWrite:false},'技术核查结果交对应负责人复核，代码合并与生产变更单独确认。'));
    nodes.push(node('artifact','生成技术核查记录','产物','done',{source,skill:s.slug},{runId:message.runId||null,artifactId:message.runId?'ART-'+message.runId+'-01':null,referenceCount:detail.sources.length},'产物保留输入、规则版本和具体检查证据。'));
    nodes.push(node('handoff',a.id==='code-review'?'代码负责人复核':a.id==='api-integration'?'接口负责人复核':'发布负责人审批','人工','waiting',{owner:s.owner},{status:output.review_status,receipt:null},detail.next));
    return nodes;
  }
  document.addEventListener('click',event=>{const b=event.target.closest('[data-tech8-run]');if(!b)return;event.preventDefault();const p=SenlyDevV4.projects().find(p=>p.id===b.dataset.tech8Project),run=p?.runs.find(r=>r.id===b.dataset.tech8Run);if(!run)return;const a=agents.find(a=>a.id===p.id);modal(p.name+' · 核查结果',`<div class="product-v3">${facts({运行编号:run.id,技能版本:p.skill.version,环境:run.environment,执行人:run.creator})}${run.output?outcomeHtml(a,run.output):`<p>${esc(run.errors?.join('；')||'当前运行尚无最终产物')}</p>`}</div>`);});
  return {setup,agents:()=>clone(agents),skills:()=>clone(skills),toolSeeds:()=>clone(tools),flowSeeds:()=>clone(flowSeeds),evaluateSkill,apiSpec,toolSchema,workflowDebugForm,assetPanel,agentRunRows,outcomeHtml,toolRegressions,conversationDetails,processNodes};
})();
