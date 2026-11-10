'use strict';
/* Agent and node observability. All record links share the platform's Run identity. */
const SenlyObserveV3 = (() => {
  const pages = new Set(['V01','V02','V03','V04','R05','R06']);
  const statusNames = {success:'已完成',failed:'失败',running:'运行中',waiting:'等待处理',pending:'等待上游',skipped:'已跳过',cancelled:'已取消',unknown:'结果待确认'};
  const kindNames = {input:'任务入口',guard:'权限与范围',model:'模型',tool:'工具',retrieval:'知识检索',condition:'条件分支',human:'人工处理',write:'业务写入',artifact:'成果',rule:'规则计算'};
  const kindIcons = {input:'inbox',guard:'shield-check',model:'layers',tool:'code-xml',retrieval:'book-open',condition:'workflow',human:'users',write:'database',artifact:'file-text',rule:'workflow'};
  const agentNames = ['门店经营日报','库存异常助手','门店知识助手','药师资料助手','会员服务助手','采购资料核查','补货预测','岗位培训助手','财务核对助手'];
  const knownSystems = ['ERP','WMS','CRM','资料中心','学习平台','财务系统','Senly 工作台'];
  const when = () => new Date().toLocaleString('sv-SE',{timeZone:'Asia/Shanghai'});
  const duration = n => !Number.isFinite(n) ? '未记录' : n < 1000 ? `${Math.round(n)} ms` : n < 60000 ? `${(n/1000).toFixed(2)} s` : `${Math.floor(n/60000)} 分 ${Math.floor(n%60000/1000)} 秒`;
  const sum = (items,fn) => items.reduce((n,item)=>n+fn(item),0);
  const e = v => esc(v);
  function state() {
    saved.observeV3 ??= {version:1,filters:{agent:'全部',system:'全部',from:'2026-11-07',to:'2026-11-08',state:'全部',query:''},alertFilter:'未结案',page:1,alertPage:1,selected:{runId:null,nodeId:null,alertId:null},records:{}};
    return saved.observeV3;
  }
  function agentName(run) {
    if(run.agentId)return run.app;
    if(run.domain==='库存供应链'&&/预测/.test(run.title))return '补货预测';
    if(run.domain==='库存供应链'&&/供应商|采购资料/.test(run.title))return '采购资料核查';
    return run.app;
  }
  function systemFor(run) {
    if(run.sourceSystem)return run.sourceSystem;
    if(agentName(run)==='补货预测')return 'WMS';
    return {'经营分析':'ERP','库存供应链':'ERP','客户服务':'CRM','药事服务':'资料中心','门店运营':'学习平台','数据接入':'ERP','业务场景':'财务系统'}[run.domain]||'Senly 工作台';
  }
  function caseFor(run) {
    const all=SenlyBusinessV2.state().cases;
    return all[run.caseId] || Object.values(all).find(c=>c.runId===run.id) || (run.id==='RUN-1107-0841'?all['INV-0248']:null);
  }
  function redact(value,key='') {
    if(/^(authorization|cookie|password|secret|api[_-]?key|access[_-]?token|refresh[_-]?token)$/i.test(key))return '••••••';
    if(/^(phone|mobile|telephone)$/i.test(key)&&typeof value==='string')return value.replace(/(\d{3})\d{4}(\d{4})/g,'$1****$2');
    if(Array.isArray(value))return value.map(v=>redact(v));
    if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,redact(v,k)]));
    return value;
  }
  function traceFor(run) {
    const agent=agentName(run),system=systemFor(run),c=caseFor(run),request=c?SenlyDomain.request(c):null;
    const stock=agent==='库存异常助手',report=agent==='门店经营日报',member=agent==='会员服务助手',training=agent==='岗位培训助手',source=run.domain==='数据接入';
    const store=c?.store||(/店\s*·/.test(run.title)?run.title.split(' · ')[0]:'广东运营中心');
    if(run.conversationProcess?.kind==='skill-rules'&&run.conversationProcess.nodes?.length){
      const steps=run.conversationProcess.nodes,states={done:'success',review:'waiting',waiting:'waiting',blocked:'waiting',skipped:'skipped',unknown:'unknown'},kinds={输入:'input',范围:'guard',校验:'guard',资产:'guard',分支:'condition',人工:'human',成果:'artifact',产物:'artifact'};
      const nodes=steps.map((step,index)=>({id:`SPAN-${run.id}-${step.id}`,key:step.id,name:step.title,kind:kinds[step.kind]||'rule',service:run.skill?.id||agent,status:states[step.status]||'pending',durationMs:null,startMs:null,waitMs:0,retries:0,attempts:[],inputs:step.input,outputs:step.output,note:step.note,owner:run.owner,dependencies:index?[`SPAN-${run.id}-${steps[index-1].id}`]:[],error:null,amount:null,costStatus:'未计量',callIds:[],tokens:null,recordedProcess:true}));
      return {id:`TRACE-${run.id}`,runId:run.id,run,agent,system,channel:run.sourceChannel||'中台对话',scope:run.inputSnapshot?.organization||run.inputSnapshot?.store_name||store,startedAt:run.createdAt,version:run.appVersion,caseId:c?.id||null,requestId:request?.id||null,nodes,durationMs:null,timingRecorded:false,meteringRecorded:false,failed:[],issues:[],confirmedCost:0,pendingCost:false,runtime:run.runtime,business:run.business};
    }
    const routeModel='企业通用语言模型',vectorModel='知识检索向量模型';
    const readName=source?'读取来源批次':stock?'查询库存快照':member?'读取订单与会员事实':report?'读取经营指标':training?'读取学习与答卷记录':agent==='采购资料核查'?'读取供应商资料':agent==='补货预测'?'读取销量与在途库存':agent==='财务核对助手'?'读取账期与原始凭证':'读取授权资料';
    const queryInput=stock?(c?{store_id:c.storeId,product_id:c.productId,snapshot:c.sourceVersion,operation:'read'}:{scope:store,query:'库存异常清单',operation:'read'}):member?{order_id:'ORD-'+run.id.replace(/^RUN-/,''),member_id:'MEM-****'+run.id.slice(-4),phone:'139****'+run.id.slice(-4),fields:['订单状态','已授权政策范围']}:{scope:store,period:run.createdAt.slice(0,10),source_version:source?'ERP-SALES-v1.6':'2026.11',operation:'read'};
    const queryOutput=stock?(c?{product:c.product,available:c.available,unit:c.unit,source_version:c.sourceVersion}:{scope:store,anomalies:4,source_version:'STOCK-'+run.id}):member?{order_status:'已签收',policy_version:'MEMBER-POLICY-v3.2',identity:'已匹配授权范围'}:report?{net_sales:86420,orders:1100,unit:'CNY',watermark:'2026-11-07 10:25'}:source?{batch_id:'SYNC-'+run.id,accepted:241,rejected:5}:training?{courses:8,answers:36,grading_version:'v2.1'}:{records:12,source_version:'2026.11',scope:store};
    const blueprint=[
      ['receive','接收任务','input',system,42,{source:run.sourceChannel||'业务系统嵌入入口',business_key:run.businessKey},{run_id:run.id,app_version:run.appVersion}],
      ['scope','核对身份与数据范围','guard','组织权限',95,{owner:run.owner,scope:store},{allowed:true,scope:store}],
      ['route','理解任务与选择能力','model',routeModel,620,{task:run.title,available_capabilities:[agent]},{agent,route:'当前发布版本',version:run.appVersion}],
      ['read',readName,'tool',system,920,queryInput,queryOutput],
      ['embedding','转换检索问题','model',vectorModel,115,{query:stock?'补货约束与复核条件':run.title},{dimensions:1024,model_version:'2026.09'}],
      ['retrieve',stock?'检索补货规则':member?'检索有效服务政策':'检索任务依据','retrieval','知识检索服务',380,{query:run.title,scope:store,top_k:5},{matches:3,document_version:stock?'REPLENISH-v2.3':'POLICY-v3.2',citations:['CHUNK-01','CHUNK-04','CHUNK-07']}],
      ['branch',stock?'核对处置条件':'核对事实与依据','condition','规则引擎',46,{facts:'read.output',evidence:'retrieve.output'},{branch:'进入结果生成',missing_fields:[]}],
      ['compose',stock?'生成库存处置建议':report?'整理经营结论':member?'生成答复草稿':'整理工作结果','model',routeModel,1650,{facts:'read.output',evidence:'retrieve.output',skill:agent+' / '+run.appVersion},{result:stock?'建议生成补货申请并提交负责人复核':report?'经营指标与来源已整理':member?'答复草稿与政策依据已生成':'结果及依据已整理',citations:3}],
      ['review',stock?'负责人复核处置建议':'交付责任岗位复核','human','岗位协作',75,{responsible:run.owner,scope:store,artifact_version:'v1.0'},{handoff:'已交付责任岗位',review:'业务接收单独记录'}]
    ];
    if(stock)blueprint.push(
      ['approval','核验审批与参数版本','guard','审批服务',58,{request_id:request?.id||null,revision:request?.revision||null},{approval_id:c?.approvals?.at(-1)?.id||null,request_revision:request?.revision||null}],
      ['write','提交业务单据','write','ERP',580,{request_id:request?.id||null,idempotency_key:request?.idempotencyKey||null,revision:request?.revision||null},{receipt_id:request?.receipt?.id||null,business_id:request?.receipt?.businessId||null}]
    );
    blueprint.push(['deliver',stock?'归档处置记录':'生成并交付成果','artifact','成果中心',260,{run_id:run.id,version:'v1.0'},{artifacts:run.artifacts.map(a=>({id:a.id,title:a.title,version:a.version,status:a.status})),business_state:run.business}]);
    const nodes=blueprint.map(([key,name,kind,service,baseDuration,inputs,outputs],i)=>({id:`SPAN-${run.id}-${key}`,key,name,kind,service,status:'success',durationMs:baseDuration,startMs:0,waitMs:0,retries:0,attempts:[],inputs,outputs,owner:kind==='human'?run.owner:kind==='model'?'孙睿':kind==='retrieval'?'周敏':'赵诚',dependencies:i?[`SPAN-${run.id}-${blueprint[i-1][0]}`]:[],error:null,amount:0,costStatus:'无计费',callIds:[],tokens:null}));
    const n=key=>nodes.find(node=>node.key===key);
    const stopAt=(key,status,error=null)=>{
      const at=nodes.findIndex(x=>x.key===key);
      nodes.forEach((node,i)=>{if(i===at){node.status=status;node.error=error;}else if(i>at){node.status=status==='failed'||status==='cancelled'?'skipped':'pending';node.durationMs=0;node.outputs=null;}});
    };
    if(run.runtime==='失败'){
      let key='read',code='ERP_READ_TIMEOUT',message='库存接口在 3 次读取后仍未返回。',suggestion='核查 ERP 连接和响应时间，再创建关联任务复验。';
      if(member){key='retrieve';code='KB_RETRIEVAL_TIMEOUT';message='授权范围内的政策检索超过 5 秒。';suggestion='检查知识索引与检索服务，恢复后复验当前问题。';}
      else if(training){key='compose';code='MODEL_RATE_LIMIT';message='模型网关达到当前并发限制。';suggestion='核查模型配额与路由，恢复后创建关联任务。';}
      else if(source){code='SOURCE_SCHEMA_MISMATCH';message='来源批次中 5 条记录缺少字段 effective_to。';suggestion='由数据负责人补齐字段并核对来源版本。';}
      else if(!stock){code='SOURCE_READ_TIMEOUT';message='上游资料读取超时。';suggestion='核查上游连接与当前授权范围。';}
      stopAt(key,'failed',{code,message,suggestion,severity:'重要'});
      n(key).durationMs=code.includes('TIMEOUT')?5000:code==='MODEL_RATE_LIMIT'?840:360;
      n(key).retries=code.includes('TIMEOUT')?2:code==='MODEL_RATE_LIMIT'?1:0;
    }else if(run.runtime==='已取消'){
      stopAt('compose','cancelled');n('compose').outputs=null;
    }else if(run.runtime==='排队中'){
      const key=run.cost>0?'read':'route';stopAt(key,'waiting');n(key).durationMs=0;n(key).outputs=null;n(key).waitMs=14000;
    }else if(['待审核','待处理','已暂停','等待输入'].includes(run.runtime)){
      stopAt('review','waiting');n('review').durationMs=0;n('review').outputs=null;n('review').waitMs=run.id==='RUN-1107-0841'?1710000:240000;
      if(run.id==='RUN-1107-0841')n('review').error={code:'REVIEW_SLA_PENDING',message:'处置建议等待负责人复核已超过 15 分钟。',suggestion:'联系当前责任岗位；批准参数前不提交业务单据。',severity:'提醒'};
    }else if(run.runtime==='运行中'){
      const resumed=run.events.some(ev=>ev.name==='恢复原任务');
      stopAt(resumed?'deliver':'compose','running');n(resumed?'deliver':'compose').outputs=null;n(resumed?'deliver':'compose').durationMs=resumed?850:2340;
    }
    if(stock){
      if(!request){
        n('approval').status='skipped';n('approval').durationMs=0;n('approval').outputs={reason:'本次任务尚未发起业务申请'};
        n('write').status='skipped';n('write').durationMs=0;n('write').outputs={reason:'本次任务未提交业务单据'};
        if(run.runtime==='已完成')n('deliver').status='success';
      }else if(!['失败','已取消','排队中'].includes(run.runtime)&&['pending','deferred','superseded','rejected'].includes(request.status)){
        stopAt('review','waiting');n('review').durationMs=0;n('review').outputs={request_id:request.id,decision:request.status};
        if(request.status==='rejected'||request.status==='superseded'){n('review').error=null;n('review').name=request.status==='rejected'?'退回补充材料':'等待新版本申请';}
      }else if(!['失败','已取消','排队中'].includes(run.runtime)&&request.status==='approved'){
        nodes.forEach(node=>{if(node.key!=='deliver')node.status='success';});
        n('review').error=null;n('review').waitMs=0;stopAt('write','waiting');n('write').durationMs=0;n('write').outputs=null;
      }else if(!['失败','已取消','排队中'].includes(run.runtime)&&request.status==='unknown'){
        nodes.forEach(node=>{node.status='success';node.error=null;node.waitMs=0;});
        stopAt('write','unknown',{code:'ERP_RECEIPT_UNKNOWN',message:'原请求已发送，业务回执尚未明确。',suggestion:'使用原请求编号查询回执，确认前不重复提交。',severity:'重要'});
        n('write').retries=0;n('write').durationMs=5000;n('write').outputs={request_id:request.id,receipt:'待确认',write_attempts:request.writeAttempts};
      }else if(!['失败','已取消','排队中'].includes(run.runtime)&&['accepted','partial','completed'].includes(request.status)){
        nodes.forEach(node=>{node.status='success';node.error=null;node.waitMs=0;});
        n('write').outputs={request_id:request.id,receipt_id:request.receipt?.id,business_id:request.receipt?.businessId,write_attempts:request.writeAttempts};
      }
    }
    const calls=run.calls||[],billable=n('route');
    if(calls.length&&!['pending','skipped','cancelled'].includes(billable.status)&&billable.durationMs>0){
      billable.callIds=calls.map(call=>call.id);billable.costStatus=calls.every(call=>call.confirmed)?'已确认':'待回执';
      billable.amount=billable.costStatus==='已确认'?sum(calls,call=>Number(call.amount)||0):null;
      billable.tokens={input:sum(calls,call=>call.inputTokens||0),output:sum(calls,call=>call.outputTokens||0),cache:sum(calls,call=>call.cacheReadTokens||0)};
    }
    nodes.forEach(node=>{
      if(node.kind==='model'&&node.key!=='route'&&node.status==='success'){node.costStatus='包含于任务计量';node.amount=null;}
      if(['pending','waiting','skipped','cancelled'].includes(node.status)&&node.durationMs===0){node.costStatus='未计量';node.amount=null;}
      if(node.status==='failed')node.outputs={error_code:node.error.code,retriable:!node.error.code.includes('SCHEMA'),downstream:'已停止'};
      node.attempts=Array.from({length:node.durationMs>0?node.retries+1:0},(_,i)=>({attempt:i+1,status:i<node.retries?'重试等待':statusNames[node.status],durationMs:Math.round(node.durationMs/(node.retries+1)),code:node.error?.code||null}));
    });
    let offset=0;nodes.forEach(node=>{node.startMs=offset;offset+=node.durationMs;});
    const failed=nodes.filter(node=>node.status==='failed'),issues=nodes.filter(node=>node.error);
    return {id:`TRACE-${run.id}`,runId:run.id,run,agent,system,channel:run.sourceChannel||'业务系统嵌入',scope:store,startedAt:run.createdAt,version:run.appVersion,caseId:c?.id||null,requestId:request?.id||null,nodes,durationMs:offset,failed,issues,confirmedCost:sum(calls.filter(call=>call.confirmed),call=>Number(call.amount)||0),pendingCost:calls.some(call=>!call.confirmed),runtime:run.runtime,business:run.business};
  }
  function allTraces(){return Object.values(SenlyBusinessV2.state().runs).map(traceFor).sort((a,b)=>b.startedAt.replace('T',' ').localeCompare(a.startedAt.replace('T',' '))||b.runId.localeCompare(a.runId));}
  function filterTraces(items,filters=state().filters){
    const query=(filters.query||'').trim().toLowerCase();
    return items.filter(t=>(filters.agent==='全部'||t.agent===filters.agent)&&(filters.system==='全部'||t.system===filters.system)&&(!filters.from||t.startedAt.slice(0,10)>=filters.from)&&(!filters.to||t.startedAt.slice(0,10)<=filters.to)&&(filters.state==='全部'||(filters.state==='异常节点'?t.issues.length>0:filters.state==='等待处理'?['排队中','待处理','待审核','已暂停','等待输入'].includes(t.runtime):t.runtime===filters.state))&&(!query||[t.runId,t.id,t.agent,t.run.title,t.run.owner,t.system,...t.nodes.map(n=>n.error?.code||'')].join(' ').toLowerCase().includes(query)));
  }
  function traces(options={}){const rows=allTraces();return options.all?rows:filterTraces(rows,options.filters||state().filters);}
  function alerts(options={}){
    const records=state().records;
    return traces(options).flatMap(trace=>trace.issues.map(node=>{
      const id=`ALERT-${trace.runId}-${node.key}-${node.error.code}`,record=records[id]||{};
      return {id,runId:trace.runId,nodeId:node.id,agent:trace.agent,system:trace.system,trace,node,severity:node.error.severity,title:node.error.message,code:node.error.code,status:record.status||'待处理',owner:record.owner||node.owner,history:record.history||[],evidence:record.evidence||'',recoveryRunId:record.recoveryRunId||null,createdAt:trace.startedAt};
    })).sort((a,b)=>(a.severity==='重要'?0:1)-(b.severity==='重要'?0:1)||b.createdAt.localeCompare(a.createdAt));
  }
  function dashboardSummary(options={}){
    const rows=traces(options),issues=alerts(options),ended=rows.filter(t=>['已完成','失败','已取消'].includes(t.runtime));
    const errorKinds={};rows.flatMap(t=>t.issues).forEach(n=>{errorKinds[kindNames[n.kind]]=(errorKinds[kindNames[n.kind]]||0)+1;});
    const completed=rows.filter(t=>t.runtime==='已完成').length;
    return {runs:rows.length,completed,failed:rows.filter(t=>t.runtime==='失败').length,active:rows.filter(t=>t.runtime==='运行中').length,waiting:rows.filter(t=>['排队中','待处理','待审核','已暂停','等待输入'].includes(t.runtime)).length,ended:ended.length,successRate:ended.length?completed/ended.length:null,openAlerts:issues.filter(a=>a.status!=='已解决').length,failedNodes:sum(rows,t=>t.failed.length),unknownWrites:sum(rows,t=>t.nodes.filter(n=>n.status==='unknown').length),errorKinds,agents:new Set(rows.map(t=>t.agent)).size};
  }
  function badge(status,label){return `<span class="obs-status obs-${e(status)}"><i></i>${e(label||statusNames[status]||status)}</span>`;}
  function button(label,action,extra='',primary=false){return `<button type="button" class="button${primary?' primary':''}" data-observe-action="${action}" ${extra}>${e(label)}</button>`;}
  function route(page,runId,nodeId,alertId){const q=new URLSearchParams();if(runId)q.set('run',runId);if(nodeId)q.set('span',nodeId);if(alertId)q.set('alert',alertId);const query=q.toString();return '#'+page+(query?'?'+query:'');}
  function anchor(page,label,runId,nodeId,alertId,cls='button'){return `<a class="${cls}" href="${route(page,runId,nodeId,alertId)}">${e(label)}</a>`;}
  function tabs(id){const selected=['R05','R06'].includes(id)?'V02':id==='V04'?'V03':id;return `<nav class="section-nav" aria-label="运行观测">${[['V01','总览'],['V02','运行记录'],['V03','告警中心']].map(([page,label])=>`<a href="#${page}" class="section-link ${page===selected?'selected':''}">${label}</a>`).join('')}</nav>`;}
  function select(label,name,values,selected){return `<label class="field">${label}<select name="${name}">${values.map(value=>`<option value="${e(value)}"${value===selected?' selected':''}>${e(value)}</option>`).join('')}</select></label>`;}
  function filters(){const f=state().filters,all=allTraces();return `<form id="obs-filter-form" data-contract-form class="obs-filters">${select('智能体','agent',[...new Set(['全部',...agentNames,...all.map(t=>t.agent),f.agent])],f.agent)}${select('接入系统','system',[...new Set(['全部',...knownSystems,...all.map(t=>t.system),f.system])],f.system)}<label class="field">开始日期<input name="from" type="date" value="${e(f.from)}" required></label><label class="field">结束日期<input name="to" type="date" value="${e(f.to)}" required></label><button class="button primary" type="submit">查询</button>${button('重置','reset-filters')}</form>`;}
  function emptyState(title,detail){return `<div class="empty"><h3>${e(title)}</h3><p>${e(detail)}</p>${button('清除筛选','reset-filters')}</div>`;}
  function agentRows(rows){
    const groups={};rows.forEach(t=>{groups[t.agent]??=[];groups[t.agent].push(t);});
    return Object.entries(groups).map(([name,items])=>{const ended=items.filter(t=>['已完成','失败','已取消'].includes(t.runtime)),done=items.filter(t=>t.runtime==='已完成').length,issues=sum(items,t=>t.issues.length);return `<tr><td><button class="table-record" data-observe-action="agent-runs" data-agent="${e(name)}">${e(name)}</button><small class="caption block">${e([...new Set(items.map(t=>t.system))].join(' / '))}</small></td><td>${items.length}</td><td>${ended.length?(done/ended.length*100).toFixed(1)+'%':'—'}<small class="caption block">${done} / ${ended.length} 已结束任务</small></td><td>${issues?badge('failed',issues+' 个异常节点'):badge('success','无异常节点')}</td><td>${button('查看运行','agent-runs',`data-agent="${e(name)}"`)}</td></tr>`;}).join('');
  }
  function models(rows){
    const map={};rows.flatMap(t=>t.nodes).filter(n=>n.kind==='model'&&n.durationMs>0).forEach(n=>{map[n.service]??=[];map[n.service].push(n);});
    return Object.entries(map).map(([name,nodes])=>{const ended=nodes.filter(n=>['success','failed'].includes(n.status)),bad=ended.filter(n=>n.status==='failed').length,ordered=nodes.map(n=>n.durationMs).sort((a,b)=>a-b),p95=ordered[Math.min(ordered.length-1,Math.ceil(ordered.length*.95)-1)];return `<div class="obs-model"><div><strong>${e(name)}</strong><small>${nodes.length} 次节点调用</small></div><div><span>${ended.length?((ended.length-bad)/ended.length*100).toFixed(1)+'%':'—'}</span><small>已结束调用成功率</small></div><div><span>${duration(p95)}</span><small>P95 响应</small></div>${bad?badge('failed',bad+' 次异常'):badge('success','正常')}</div>`;}).join('')||'<p class="caption">当前范围尚无模型节点调用。</p>';
  }
  function overview(){
    const rows=traces(),stats=dashboardSummary(),issues=alerts().filter(a=>a.status!=='已解决'),kindEntries=Object.entries(stats.errorKinds),max=Math.max(1,...kindEntries.map(([,count])=>count));
    return head('运行观测',button('刷新数据','refresh'))+tabs('V01')+filters()+metrics([['可追踪运行',String(stats.runs)],['执行完成率',stats.successRate===null?'—':(stats.successRate*100).toFixed(1)+'%',`${stats.completed} / ${stats.ended} 已结束任务`],['异常节点',String(stats.failedNodes+stats.unknownWrites)],['待处理告警',String(stats.openAlerts)]])+`<div class="obs-overview section-space"><section>${panel('Agent 健康',rows.length?`<div class="table-wrap"><table><thead><tr><th>智能体 / 系统</th><th>运行数</th><th>执行完成率</th><th>节点健康</th><th></th></tr></thead><tbody>${agentRows(rows)}</tbody></table></div>`:emptyState('当前范围暂无运行','调整智能体、系统或日期后查询。'))}${panel('模型服务',models(rows),anchor('M01','模型配置',null,null,null,'text-button'))}</section><aside>${panel('故障所在环节',kindEntries.length?`<div class="obs-breakdown">${kindEntries.map(([kind,count])=>`<button data-observe-action="error-kind" data-kind="${e(kind)}"><span>${e(kind)}</span><span class="obs-count-track"><i style="width:${count/max*100}%"></i></span><b>${count}</b></button>`).join('')}</div>`:'<p class="caption">当前范围未发现异常节点。</p>')}${panel('正在等待',`<div class="obs-waiting"><strong>${stats.waiting}</strong><span>等待资源、输入或岗位处理的任务</span></div><p class="caption">执行中的任务 ${stats.active} 项，业务接收结果在任务详情单独查看。</p>${button('查看待处理任务','waiting-runs')}`)}</aside></div><section class="panel section-space"><div class="panel-head panel-pad"><h2>需要关注的运行</h2>${anchor('V03','查看全部告警',null,null,null,'text-button')}</div>${alertTable(issues.slice(0,5))}</section><p class="caption obs-footnote">筛选范围内的原始 Run 与节点记录参与统计；排队与人工等待不进入已结束任务的分母。${state().queriedAt?' · 查询于 '+e(state().queriedAt):''}</p>`;
  }
  function traceTable(rows){return `<div class="table-wrap"><table class="obs-run-table"><thead><tr><th>任务 / 智能体</th><th>接入系统</th><th>执行状态</th><th>关注节点</th><th>执行耗时</th><th>费用回执</th><th></th></tr></thead><tbody>${rows.map(t=>`<tr><td><a class="table-record" href="${route('R05',t.runId)}">${e(t.run.title)}</a><small class="caption block">${e(t.runId)} · ${e(t.agent)}</small><small class="caption block">${e(t.startedAt.replace('T',' ').slice(0,19))}</small></td><td>${e(t.system)}</td><td>${pill(t.runtime)}</td><td>${t.issues.length?t.issues.map(n=>`<a class="obs-error-link" href="${route('R06',t.runId,n.id)}">${e(n.name)}<small>${e(n.error.code)}</small></a>`).join(''):t.nodes.some(n=>n.status==='waiting')?'等待前置条件':'—'}</td><td>${duration(t.durationMs)}</td><td>${t.meteringRecorded===false?'未计量':t.pendingCost?'待回执':'¥'+t.confirmedCost.toFixed(2)}</td><td>${anchor('R05','节点链路',t.runId)}</td></tr>`).join('')}</tbody></table></div>`;}
  function pager(total,page,kind){const pages=Math.max(1,Math.ceil(total/8));return `<div class="table-footer"><span>共 ${total} 条</span><div>${button('上一页','page',`data-kind="${kind}" data-page-number="${page-1}"${page<=1?' disabled':''}`)}<span>${page} / ${pages}</span>${button('下一页','page',`data-kind="${kind}" data-page-number="${page+1}"${page>=pages?' disabled':''}`)}</div></div>`;}
  function runsPage(){
    const s=state(),rows=traces();s.page=Math.min(Math.max(1,s.page),Math.max(1,Math.ceil(rows.length/8)));
    return head('运行记录',button('导出当前结果','export'))+tabs('V02')+filters()+`<div class="toolbar"><div class="obs-state-tabs" role="group" aria-label="执行状态">${['全部','异常节点','运行中','等待处理','排队中','已完成','失败'].map(value=>button(value,'state-filter',`data-state="${value}" aria-pressed="${s.filters.state===value}"`)).join('')}</div><form id="obs-search-form" data-contract-form class="obs-search"><label class="search-field">${icon('search')}<input name="query" type="search" value="${e(s.filters.query)}" placeholder="任务、负责人或错误码" aria-label="搜索运行记录"></label><button class="button" type="submit">搜索</button></form></div><section class="panel">${rows.length?traceTable(rows.slice((s.page-1)*8,s.page*8))+pager(rows.length,s.page,'runs'):emptyState('没有找到相关运行','保留当前筛选范围，可修改条件后重试。')}</section>`;
  }
  function alertTable(rows){return rows.length?`<div class="table-wrap"><table class="obs-alert-table"><thead><tr><th>告警 / 节点</th><th>智能体</th><th>级别</th><th>负责人</th><th>处理状态</th><th></th></tr></thead><tbody>${rows.map(a=>`<tr><td><a class="table-record" href="${route('V04',a.runId,a.nodeId,a.id)}">${e(a.title)}</a><small class="caption block">${e(a.node.name)} · ${e(a.code)}</small></td><td>${e(a.agent)}<small class="caption block">${e(a.runId)}</small></td><td>${pill(a.severity)}</td><td>${e(a.owner)}</td><td>${pill(a.status)}</td><td>${anchor('V04','处理',a.runId,a.nodeId,a.id)}</td></tr>`).join('')}</tbody></table></div>`:'<div class="empty"><p>当前范围没有符合条件的告警。</p></div>';}
  function alertsPage(){
    const s=state();let rows=alerts().filter(a=>s.alertFilter==='全部'||(s.alertFilter==='未结案'?a.status!=='已解决':a.status===s.alertFilter));
    if(s.errorKind)rows=rows.filter(a=>kindNames[a.node.kind]===s.errorKind);
    s.alertPage=Math.min(Math.max(1,s.alertPage),Math.max(1,Math.ceil(rows.length/8)));
    return head('告警中心')+tabs('V03')+filters()+`<div class="toolbar"><div class="obs-state-tabs" role="group" aria-label="告警状态">${['未结案','待处理','处理中','待复验','已解决','全部'].map(value=>button(value,'alert-filter',`data-state="${value}" aria-pressed="${s.alertFilter===value}"`)).join('')}</div>${s.errorKind?button(s.errorKind+' ×','clear-error-kind'):''}</div><section class="panel">${alertTable(rows.slice((s.alertPage-1)*8,s.alertPage*8))}${pager(rows.length,s.alertPage,'alerts')}</section>`;
  }
  function readRoute(){
    const hash=location.hash;if(api._routeRead===hash)return;api._routeRead=hash;
    const params=new URLSearchParams(hash.split('?')[1]||''),s=state();
    for(const key of ['agent','system','from','to'])if(params.has(key))s.filters[key]=params.get(key);
    if(params.has('span'))s.selected.nodeId=params.get('span');
    if(params.has('alert'))s.selected.alertId=params.get('alert');
    if(params.has('run'))s.selected.runId=params.get('run');
    s.page=1;
  }
  function currentTrace(){return traceFor(SenlyBusinessV2.run());}
  function selectedNode(trace){const selected=state().selected;if(selected.runId!==trace.runId){selected.runId=trace.runId;selected.nodeId=null;}const node=trace.nodes.find(n=>n.id===selected.nodeId)||trace.nodes.find(n=>n.error)||trace.nodes.find(n=>['running','waiting','unknown'].includes(n.status))||trace.nodes[0];selected.nodeId=node.id;return node;}
  function nodeCode(node){return `<details class="obs-code" open><summary>输入 · 已脱敏</summary><pre>${e(JSON.stringify(redact(node.inputs),null,2))}</pre></details><details class="obs-code"${node.status==='failed'||node.status==='unknown'?' open':''}><summary>输出与回执</summary><pre>${e(JSON.stringify(redact(node.outputs??{status:statusNames[node.status],result:'等待节点结果'}),null,2))}</pre></details>`;}
  function costText(node){return node.costStatus==='已确认'?'¥'+node.amount.toFixed(2):node.costStatus;}
  function nodeSummary(trace,node,full=false){
    const alert=alerts({all:true}).find(a=>a.nodeId===node.id),upstream=node.dependencies.map(id=>trace.nodes.find(n=>n.id===id)?.name||id).join('、')||'任务入口';
    return `<div class="obs-node-heading"><span class="obs-kind">${icon(kindIcons[node.kind])}${kindNames[node.kind]}</span>${badge(node.status)}</div><h2>${e(node.name)}</h2><p class="caption">${e(node.service)} · ${e(node.id)}</p>${node.note?'<p>'+e(node.note)+'</p>':''}${node.error?`<div class="obs-node-error"><strong>${e(node.error.code)}</strong><p>${e(node.error.message)}</p><p>${e(node.error.suggestion)}</p>${alert?anchor('V04','查看关联告警',trace.runId,node.id,alert.id,'text-button'):''}</div>`:''}${facts({节点耗时:duration(node.durationMs),重试次数:node.retries,责任人:node.owner,费用:costText(node),前置节点:upstream,...(node.waitMs?{等待时长:duration(node.waitMs)}:{})})}${full?nodeCode(node):`<details class="obs-code"><summary>输入输出摘要</summary>${nodeCode(node)}</details>`}<div class="form-actions">${!full?anchor('R06','展开节点详情',trace.runId,node.id):anchor('R05','返回完整链路',trace.runId,node.id)}${node.kind==='write'&&node.status==='unknown'&&trace.caseId?`<a class="button primary" href="#I08?case=${encodeURIComponent(trace.caseId)}">查询原请求</a>`:''}${node.status==='waiting'&&node.kind==='human'?anchor('R03','处理人工任务',trace.runId):''}</div>`;
  }
  function traceHeader(trace){return `<section class="panel panel-pad obs-trace-head"><div><span class="caption">${e(trace.agent)} · ${e(trace.version)} · ${e(trace.system)}</span><h2>${e(trace.run.title)}</h2><p>${e(trace.runId)} <span>·</span> ${e(trace.scope)}</p></div><div>${pill(trace.runtime)}<p class="caption">${e(trace.startedAt.replace('T',' ').slice(0,19))}</p></div></section>${SenlyBusinessV2.stateStrip(trace.run)}`;}
  function tracePage(){
    const trace=currentTrace(),node=selectedNode(trace),total=Math.max(1,trace.durationMs);
    return head('任务执行过程',anchor('R02','任务详情',trace.runId)+anchor('V02','运行记录'))+traceHeader(trace)+`<div class="obs-trace-layout section-space"><section class="panel"><div class="panel-head panel-pad"><h2>节点链路</h2><span class="caption">${trace.nodes.length} 个节点 · ${trace.timingRecorded===false?'耗时未记录':'执行 '+duration(total)}</span></div><div class="obs-trace-scale"><span>节点</span><span>${trace.timingRecorded===false?'步骤记录':'耗时分布'}</span><span>状态</span></div><div class="obs-nodes">${trace.nodes.map((n,i)=>`<button class="obs-node-row${n.id===node.id?' selected':''}" data-observe-action="select-node" data-run="${e(trace.runId)}" data-span="${e(n.id)}" aria-pressed="${n.id===node.id}"><span class="obs-node-label"><span class="obs-node-number">${String(i+1).padStart(2,'0')}</span><span>${e(n.name)}<small>${kindNames[n.kind]} · ${e(n.service)}</small></span></span><span class="obs-waterfall">${n.recordedProcess?'<small>耗时未记录</small>':`<span class="obs-waterfall-track"><i class="obs-bar-${n.status}" style="left:${Math.min(94,n.startMs/total*100)}%;width:${Math.min(100-Math.min(94,n.startMs/total*100),Math.max(4,n.durationMs/total*100))}%"></i></span><small>${n.waitMs?'等待 '+duration(n.waitMs):n.durationMs?duration(n.durationMs):'—'}${n.retries?' · 重试 '+n.retries+' 次':''}</small>`}</span><span class="obs-node-state">${badge(n.status)}</span></button>`).join('')}</div></section><aside class="panel panel-pad obs-node-inspector" aria-label="选中节点详情">${nodeSummary(trace,node)}</aside></div>`;
  }
  function nodePage(){
    const trace=currentTrace(),node=selectedNode(trace),calls=(trace.run.calls||[]).filter(c=>node.callIds.includes(c.id));
    return head('节点详情',anchor('R05','返回完整链路',trace.runId,node.id))+traceHeader(trace)+`<div class="obs-node-detail section-space"><section class="panel panel-pad">${nodeSummary(trace,node,true)}</section><aside>${panel('执行尝试',node.attempts.length?`<ol class="obs-attempts">${node.attempts.map(a=>`<li><strong>第 ${a.attempt} 次</strong><span>${e(a.status)}</span><small>${duration(a.durationMs)}${a.code?' · '+e(a.code):''}</small></li>`).join('')}</ol>`:node.recordedProcess?'<p class="caption">当前步骤未记录独立调用尝试。</p>':'<p class="caption">节点尚未开始执行。</p>')}${panel('关联记录',facts({Trace:trace.id,Run:trace.runId,业务标识:trace.run.businessKey,原请求:trace.requestId||'无写入请求',节点版本:trace.version})+anchor('R07','审计证据',trace.runId))}${calls.length?panel('计量回执',calls.map(call=>`<div class="obs-call"><strong>${e(call.id)}</strong><p class="caption">输入 ${call.inputTokens} / 输出 ${call.outputTokens} Token</p>${button('查看调用费用','call',`data-call="${e(call.id)}" data-run="${e(trace.runId)}"`)}</div>`).join('')):''}</aside></div>`;
  }
  function currentAlert(){const all=alerts({all:true}),params=new URLSearchParams(location.hash.split('?')[1]||''),id=params.has('alert')?params.get('alert'):state().selected.alertId;if(params.has('alert'))return all.find(a=>a.id===id);if(params.has('run'))return all.find(a=>a.runId===params.get('run')&&(!params.has('span')||a.nodeId===params.get('span')));return id?all.find(a=>a.id===id):all.find(a=>a.status!=='已解决')||all[0];}
  function alertPage(){
    const a=currentAlert();if(!a)return head('告警详情',anchor('V03','返回告警中心'))+panel('告警记录不存在','<p>当前链接没有对应的告警，请从告警中心选择记录。</p>');
    const owners=[...new Set([a.owner,'孙睿','赵诚','周敏','陈嘉宁','李晓晴','刘欣','王静'])];
    return head('告警处置',anchor('V03','返回告警中心')+anchor('R05','查看节点链路',a.runId,a.nodeId))+`<section class="panel panel-pad obs-alert-banner"><div>${pill(a.severity)} ${pill(a.status)}<h2>${e(a.title)}</h2><p class="caption">${e(a.agent)} · ${e(a.node.name)} · ${e(a.code)}</p></div>${a.status==='待处理'?button('认领处理','claim',`data-alert="${e(a.id)}"`,true):''}</section><div class="obs-node-detail section-space"><section>${panel('影响与定位',facts({智能体:a.agent,接入系统:a.system,关联任务:a.runId,故障节点:a.node.name,执行状态:a.trace.runtime,业务状态:a.trace.business,责任人:a.owner,发生时间:a.createdAt})+`<div class="obs-node-error"><p>${e(a.node.error.suggestion)}</p></div><div class="form-actions">${anchor('R06','查看节点输入输出',a.runId,a.nodeId)}${a.code==='ERP_RECEIPT_UNKNOWN'&&a.trace.caseId?`<a class="button primary" href="#I08?case=${encodeURIComponent(a.trace.caseId)}">查询原请求回执</a>`:SenlyDomain.terminal.has(a.trace.runtime)?a.recoveryRunId?anchor('R05','查看关联复验任务',a.recoveryRunId):button('创建关联复验任务','recovery-preview',`data-alert="${e(a.id)}"`):a.node.kind==='human'?anchor('R03','处理人工任务',a.runId):''}</div>`)}${panel('处理记录',a.history.length?`<ol class="obs-history">${a.history.slice().reverse().map(h=>`<li><div><strong>${e(h.status)}</strong><time>${e(h.at)}</time></div><p>${e(h.note)}</p><small>${e(h.actor)} · 责任人 ${e(h.owner)}${h.evidence?' · 复验记录 '+e(h.evidence):''}</small></li>`).join('')}</ol>`:'<p class="caption">尚未登记处置记录。</p>')}</section><aside>${panel('更新处置',`<form id="obs-alert-form" data-contract-form><input type="hidden" name="alert" value="${e(a.id)}">${select('处理状态','status',['处理中','待复验','已解决'],a.status==='待处理'?'处理中':a.status)}${select('责任人','owner',owners,a.owner)}<label class="field">处理记录<textarea name="note" rows="4" required placeholder="填写定位结果、修复措施或转交事项"></textarea></label><label class="field">复验记录<input name="evidence" value="${e(a.evidence)}" placeholder="关联复验任务或验收记录编号"></label><label class="obs-review-check"><input type="checkbox" name="verified"> 已核对修复与复验结果</label><p class="caption">结案保留原任务的异常节点与执行结果。</p><button class="button primary" type="submit">保存处理记录</button></form>`)}</aside></div>`;
  }
  function open(page,runId,nodeId,alertId){
    if(runId){SenlyBusinessV2.setRun(runId);state().selected.runId=runId;}
    if(nodeId)state().selected.nodeId=nodeId;
    if(alertId)state().selected.alertId=alertId;
    persist();const hash=route(page,runId,nodeId,alertId);if(location.hash===hash)render();else location.hash=hash;
  }
  function recordAlert(id,fields){
    const a=alerts({all:true}).find(row=>row.id===id);if(!a)throw new Error('当前告警不存在');
    if(!['处理中','待复验','已解决'].includes(fields.status))throw new Error('请选择有效处理状态');
    if(!String(fields.owner||'').trim()||!String(fields.note||'').trim())throw new Error('请填写责任人与处理记录');
    if(fields.status==='已解决'&&(!String(fields.evidence||'').trim()||!fields.verified))throw new Error('结案前请填写复验记录，并确认已核对结果');
    const s=state(),record=s.records[id]??={history:[]};record.status=fields.status;record.owner=fields.owner;record.evidence=fields.evidence||'';
    record.history.push({status:fields.status,owner:fields.owner,note:fields.note.trim(),evidence:fields.evidence||'',actor:SenlyBusinessV2.actor(),at:when()});persist();return record;
  }
  function recoveryPreview(id){
    const a=alerts({all:true}).find(row=>row.id===id);if(!a)throw new Error('当前告警不存在');
    if(a.node.kind==='write'||!SenlyDomain.terminal.has(a.trace.runtime))throw new Error('请先核对原请求或处理当前等待点');
    modal('创建关联复验任务',`<p>原任务 ${e(a.runId)} 保持“${e(a.trace.runtime)}”。新任务关联原业务标识，从检查点核对恢复条件。</p>${facts({智能体:a.agent,故障节点:a.node.name,业务标识:a.trace.run.businessKey})}<form id="obs-recovery-form" data-contract-form><input type="hidden" name="alert" value="${e(a.id)}"><label class="field">复验依据<textarea name="note" rows="3" required placeholder="记录已完成的修复与准备核查的内容"></textarea></label><div class="form-actions"><button class="button primary" type="submit">创建待调度任务</button></div></form>`);
  }
  function createRecovery(id,note){
    const a=alerts({all:true}).find(row=>row.id===id);if(!a||!String(note||'').trim())throw new Error('请填写复验依据');
    if(a.node.kind==='write'||!SenlyDomain.terminal.has(a.trace.runtime))throw new Error('原任务不支持直接创建复验任务');
    const record=state().records[id]??={history:[]};
    if(record.recoveryRunId)return SenlyBusinessV2.state().runs[record.recoveryRunId];
    const run=SenlyDomain.runAction(SenlyBusinessV2.state(),a.runId,'continue',note);
    record.recoveryRunId=run.id;record.status='待复验';record.owner=a.owner;record.history.push({status:'待复验',owner:a.owner,note:note.trim(),evidence:run.id,actor:SenlyBusinessV2.actor(),at:when()});persist();return run;
  }
  function download(){const rows=traces().map(t=>({traceId:t.id,runId:t.runId,agent:t.agent,system:t.system,startedAt:t.startedAt,runtime:t.runtime,business:t.business,nodes:t.nodes.map(n=>({...n,inputs:redact(n.inputs),outputs:redact(n.outputs)}))})),url=URL.createObjectURL(new Blob([JSON.stringify({filters:state().filters,records:rows},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='Senly-Run-Traces.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}
  const api={
    state,agentName,systemFor,traceFor,traces,alerts,dashboardSummary,redact,recordAlert,createRecovery,
    render(id){if(!pages.has(id))return null;readRoute();if(['R05','R06'].includes(id)){const p=new URLSearchParams(location.hash.split('?')[1]||'');if(p.has('run')&&!SenlyBusinessV2.state().runs[p.get('run')])return head('运行记录不存在',anchor('V02','返回运行记录'))+panel('未找到当前任务','<p>该运行编号没有对应记录，请核对链接。</p>');if(p.has('span')&&!currentTrace().nodes.some(n=>n.id===p.get('span')))return head('节点记录不存在',anchor('R05','返回当前任务链路',SenlyBusinessV2.run().id))+panel('节点不属于当前任务','<p>请从当前任务链路选择节点。</p>');}if(id==='V04'){const p=new URLSearchParams(location.hash.split('?')[1]||''),a=currentAlert();if(a&&((p.has('run')&&p.get('run')!==a.runId)||(p.has('span')&&p.get('span')!==a.nodeId)))return head('告警关联对象不匹配',anchor('V03','返回告警中心'))+panel('请核对告警链接','<p>告警、Run 和节点必须属于同一条执行记录。</p>');}return {V01:overview,V02:runsPage,V03:alertsPage,V04:alertPage,R05:tracePage,R06:nodePage}[id]();},
    mount(){},dispose(){},
    handle(action,el){
      const s=state();
      if(action==='refresh'){s.queriedAt=when();persist();render();toast('已更新当前筛选结果');}
      else if(action==='reset-filters'){s.filters={agent:'全部',system:'全部',from:'2026-11-07',to:'2026-11-08',state:'全部',query:''};s.errorKind=null;s.page=1;persist();render();}
      else if(action==='agent-runs'){s.filters.agent=el.dataset.agent;s.filters.state='全部';s.filters.query='';s.page=1;persist();go('V02');}
      else if(action==='waiting-runs'){s.filters.state='等待处理';s.page=1;persist();go('V02');}
      else if(action==='error-kind'){s.errorKind=el.dataset.kind;s.alertFilter='全部';s.alertPage=1;persist();go('V03');}
      else if(action==='clear-error-kind'){s.errorKind=null;persist();render();}
      else if(action==='state-filter'){s.filters.state=el.dataset.state;s.page=1;persist();render();}
      else if(action==='alert-filter'){s.alertFilter=el.dataset.state;s.alertPage=1;persist();render();}
      else if(action==='page'){s[el.dataset.kind==='alerts'?'alertPage':'page']=Math.max(1,Number(el.dataset.pageNumber));persist();render();}
      else if(action==='select-node'){SenlyBusinessV2.setRun(el.dataset.run);s.selected={...s.selected,runId:el.dataset.run,nodeId:el.dataset.span};history.replaceState(null,'',route('R05',el.dataset.run,el.dataset.span));api._routeRead=location.hash;persist();render();}
      else if(action==='call'){SenlyBusinessV2.setRun(el.dataset.run);SenlyBusinessV2.context().callId=el.dataset.call;SenlyBusinessV2.context().aggregate=null;persist();go('U04');}
      else if(action==='claim'){recordAlert(el.dataset.alert,{status:'处理中',owner:SenlyBusinessV2.actor(),note:'已认领，开始核查节点与上游依赖。'});render();toast('已认领该告警');}
      else if(action==='recovery-preview')recoveryPreview(el.dataset.alert);
      else if(action==='export')download();
    },
    submit(form){const fields=Object.fromEntries(new FormData(form)),s=state();
      if(form.id==='obs-filter-form'){if(fields.from>fields.to)throw new Error('结束日期应不早于开始日期');Object.assign(s.filters,fields);s.page=1;s.alertPage=1;s.queriedAt=when();persist();render();}
      else if(form.id==='obs-search-form'){s.filters.query=fields.query;s.page=1;persist();render();}
      else if(form.id==='obs-alert-form'){recordAlert(fields.alert,{...fields,verified:fields.verified==='on'});render();toast('处置记录已保存');}
      else if(form.id==='obs-recovery-form'){const run=createRecovery(fields.alert,fields.note);dialog.close();open('R05',run.id);toast('已创建关联任务，等待调度');}
    }
  };
  document.addEventListener('click',event=>{const el=event.target.closest('[data-observe-action]');if(!el)return;event.preventDefault();event.stopImmediatePropagation();try{api.handle(el.dataset.observeAction,el);}catch(error){toast(error.message);}},true);
  document.addEventListener('submit',event=>{if(!event.target.id?.startsWith('obs-'))return;event.preventDefault();event.stopImmediatePropagation();try{api.submit(event.target);}catch(error){toast(error.message);}},true);
  return api;
})();
