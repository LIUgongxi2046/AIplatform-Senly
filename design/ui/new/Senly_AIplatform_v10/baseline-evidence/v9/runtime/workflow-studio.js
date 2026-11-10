'use strict';
/* Local preview runner: executes only declared fixture operations, never arbitrary code or external services. */
const WorkflowContracts={
  serial:0,
  clone(value){return JSON.parse(JSON.stringify(value));},
  canonical(value){if(Array.isArray(value))return '['+value.map(v=>this.canonical(v)).join(',')+']';if(value&&typeof value==='object')return '{'+Object.keys(value).sort().map(k=>JSON.stringify(k)+':'+this.canonical(value[k])).join(',')+'}';return JSON.stringify(value);},
  fingerprint(value){let hash=2166136261;for(const c of this.canonical(value)){hash^=c.charCodeAt(0);hash=Math.imul(hash,16777619);}return 'rev-'+(hash>>>0).toString(16).padStart(8,'0');},
  uid(prefix){this.serial+=1;return prefix+'-'+Date.now().toString(36)+'-'+this.serial;},
  label(node){return typeof node.text==='string'?node.text:node.text?.value||node.id;},
  edgeLabel(edge){return String(typeof edge.text==='string'?edge.text:edge.text?.value||'完成').trim();},
  kind(node){return node.properties?.kind;},
  isEntry(node){return ['start','datasource'].includes(this.kind(node))||String(this.kind(node)).startsWith('trigger-');},
  isTerminal(status){return ['调试完成','已退回','已停止','已超时','调试失败'].includes(status);},
  defaultVariables(){return [
    {name:'store_id',scope:'输入变量',type:'string',value:'GZ-TH-0248',required:true,description:'授权门店编号'},
    {name:'report_date',scope:'输入变量',type:'string',value:'2026-11-07',required:true,description:'门店当地业务日期'},
    {name:'query',scope:'输入变量',type:'string',value:'生成门店经营日报',required:false,description:'本次业务问题'},
    {name:'stock',scope:'输入变量',type:'integer',value:24,required:false,description:'分支调试使用的可用库存'},
    {name:'api_credential',scope:'环境变量',type:'secret',credential_ref:'ERP-READ',required:true,description:'只保存凭证引用'},
    {name:'report',scope:'会话变量',type:'object',value:{},required:false,description:'当前对话内的报告'},
    {name:'sys.user_id',scope:'系统变量',type:'string',value:'EMP-10248',required:true,description:'服务端身份上下文'}
  ];},
  dependencies(graph){
    const refs=[];const add=(type,id,version)=>{if(id&&!refs.some(r=>r.type===type&&r.id===id))refs.push({type,id:String(id),version:version||'待绑定',status:version?'已绑定':'待绑定'});};
    for(const n of graph.nodes){const c=n.properties?.config||{};if(c.工具)add('tool',c.工具,c.工具版本||'v1.6');if(c.模型)add('model',c.模型,c.模型版本||'2026.10');if(c.知识集合||c.知识空间)add('knowledge',c.知识集合||c.知识空间,c.知识版本||'v3.2');if(c.凭证)add('credential',String(c.凭证).replace(/^凭证引用\s*/,''),'引用');if(c.Skills)add('skill',c.Skills,c.Skill版本||'v2.4');}
    return refs;
  },
  validate(graph,variables=this.defaultVariables()){
    const errors=[],warnings=[];if(!graph||!Array.isArray(graph.nodes)||!Array.isArray(graph.edges))return {valid:false,errors:['缺少节点或连接数据'],warnings,order:[],entries:[]};
    const {nodes,edges}=graph;if(!nodes.length||nodes.length>500||edges.length>2000)return {valid:false,errors:['节点数需为 1–500，连接数不超过 2,000'],warnings,order:[],entries:[]};
    const map=new Map();for(const n of nodes){if(!/^[A-Za-z0-9_:-]{1,120}$/.test(n.id||''))errors.push('节点编号含非法字符：'+String(n.id).slice(0,30));if(!n.id||map.has(n.id))errors.push('节点编号缺失或重复：'+(n.id||'未命名'));map.set(n.id,n);if(!WORKFLOW_NODES.some(k=>k[0]===this.kind(n)))errors.push('未登记的节点类型：'+this.kind(n));}
    const edgeIds=new Set(),incoming=new Map(nodes.map(n=>[n.id,[]])),outgoing=new Map(nodes.map(n=>[n.id,[]]));
    for(const e of edges){if(!/^[A-Za-z0-9_:-]{1,120}$/.test(e.id||''))errors.push('连接编号含非法字符');if(!e.id||edgeIds.has(e.id))errors.push('连接编号缺失或重复：'+e.id);edgeIds.add(e.id);if(!map.has(e.sourceNodeId)||!map.has(e.targetNodeId)){errors.push('连接指向不存在的节点：'+e.id);continue;}incoming.get(e.targetNodeId).push(e);outgoing.get(e.sourceNodeId).push(e);if(e.sourceNodeId===e.targetNodeId)errors.push('节点不能连接自身：'+e.sourceNodeId);}
    const entries=nodes.filter(n=>this.isEntry(n)&&!n.properties?.parentNode);
    if(entries.length!==1)errors.push('每个流程需要一个入口，当前为 '+entries.length+' 个；其他触发方式可在触发器中登记');
    for(const n of entries)if(incoming.get(n.id)?.length)errors.push('入口节点不能有上游连接：'+this.label(n));
    const degree=new Map(nodes.map(n=>[n.id,incoming.get(n.id).length]));const queue=nodes.filter(n=>degree.get(n.id)===0).map(n=>n.id),order=[];
    while(queue.length){const id=queue.shift();order.push(id);for(const e of outgoing.get(id)||[]){degree.set(e.targetNodeId,degree.get(e.targetNodeId)-1);if(degree.get(e.targetNodeId)===0)queue.push(e.targetNodeId);}}
    if(order.length!==nodes.length)errors.push('检测到回路；循环请使用有最大次数的循环 / 迭代容器');
    const reachable=new Set(),walk=id=>{if(reachable.has(id))return;reachable.add(id);for(const e of outgoing.get(id)||[])walk(e.targetNodeId);for(const child of nodes.filter(n=>n.properties?.parentNode===id))walk(child.id);};entries.forEach(n=>walk(n.id));
    for(const n of nodes){const kind=this.kind(n),parent=n.properties?.parentNode,c=n.properties?.config||{};
      if(!reachable.has(n.id))errors.push('节点尚未连接到入口：'+this.label(n));
      if(parent&&(!map.has(parent)||!['loop','iteration'].includes(this.kind(map.get(parent)))))errors.push('循环容器无效：'+this.label(n));
      if(kind==='loop'&&(!Number.isInteger(Number(c.最大次数))||Number(c.最大次数)<1||Number(c.最大次数)>100))errors.push('循环最大次数需为 1–100：'+this.label(n));
      if(kind==='iteration'&&(!Number.isInteger(Number(c.并发数量))||Number(c.并发数量)<1||Number(c.并发数量)>20))errors.push('迭代并发需为 1–20：'+this.label(n));
      if(kind==='if-else'){const labels=(outgoing.get(n.id)||[]).map(e=>this.edgeLabel(e).toUpperCase());if(!labels.includes('IF')||!labels.includes('ELSE')||labels.length!==2)errors.push('条件分支需要分别标记 IF 与 ELSE 的两条连接：'+this.label(n));}
      if(kind==='question-classifier'){const labels=(outgoing.get(n.id)||[]).map(e=>this.edgeLabel(e));const categories=String(c.分类||'').split(/[,，]/).map(s=>s.trim()).filter(Boolean);if(categories.some(v=>!labels.includes(v)))errors.push('分类结果缺少对应连接：'+this.label(n));}
      if(!(outgoing.get(n.id)||[]).length&&!['end','answer','knowledge-index'].includes(kind)&&!parent)errors.push('节点没有后续路径或输出：'+this.label(n));
      if(['code','http-request','agent','agent-v2','iteration','loop','datasource','document-extractor','knowledge-index'].includes(kind))warnings.push(this.label(n)+' 的真实执行需要对应服务；本地调试将停在服务交接处');
      const ancestor=new Set();const up=id=>{for(const e of incoming.get(id)||[]){if(ancestor.has(e.sourceNodeId))continue;ancestor.add(e.sourceNodeId);up(e.sourceNodeId);}};up(n.id);
      const inputNames=new Set(variables.filter(v=>v.scope==='输入变量').map(v=>v.name));
      for(const match of JSON.stringify(c).matchAll(/\{\{\s*([\w.-]+)\s*\}\}/g)){const ref=match[1],prefix=ref.split('.')[0];if(['sys','env','conversation','item','loop'].includes(prefix)||inputNames.has(ref))continue;const source=prefix==='start'?entries[0]?.id:prefix;if(!map.has(source))errors.push('变量来源不存在：'+ref+'（'+this.label(n)+'）');else if(!ancestor.has(source)&&source!==n.id)errors.push('变量来源不在上游路径：'+ref+'（'+this.label(n)+'）');}
    }
    return {valid:!errors.length,errors:[...new Set(errors)],warnings:[...new Set(warnings)],order,entries:entries.map(n=>n.id)};
  },
  value(ref,context){const parts=String(ref).replace(/^\{\{\s*|\s*\}\}$/g,'').trim().split('.');let value=context;for(const part of parts){if(value==null||!Object.prototype.hasOwnProperty.call(Object(value),part))return undefined;value=value[part];}return value;},
  interpolate(value,context){if(typeof value!=='string')return this.clone(value);const full=value.match(/^\{\{\s*([\w.-]+)\s*\}\}$/);if(full){const result=this.value(full[1],context);if(result===undefined)throw new Error('缺少变量 '+full[1]);return result;}return value.replace(/\{\{\s*([\w.-]+)\s*\}\}/g,(_,r)=>{const v=this.value(r,context);if(v===undefined)throw new Error('缺少变量 '+r);return typeof v==='object'?JSON.stringify(v):String(v);});},
  compare(left,operator,right){if(left===undefined)throw new Error('条件变量没有值');const numeric=['小于','大于','小于等于','大于等于','<','>','<=','>='];if(numeric.includes(operator)){if(!Number.isFinite(Number(left))||!Number.isFinite(Number(right)))throw new Error('数值比较需要两个数值');left=Number(left);right=Number(right);}switch(operator){case '小于':case '<':return left<right;case '大于':case '>':return left>right;case '小于等于':case '<=':return left<=right;case '大于等于':case '>=':return left>=right;case '不等于':case '!=':return String(left)!==String(right);case '包含':return String(left).includes(String(right));case '等于':case '==':case '=':return String(left)===String(right);default:throw new Error('未支持的比较方式：'+operator);}},
  makeRun(graph,input,options={}){
    const validation=this.validate(graph,options.variables);if(!validation.valid)throw new Error(validation.errors.join('；'));
    const id=this.uid('RUN'),entry=validation.entries[0],context={...this.clone(input),start:this.clone(input),sys:{user_id:'EMP-10248',files:[]},env:{},conversation:{}};
    for(const variable of options.variables||this.defaultVariables()){if(variable.scope==='环境变量')context.env[variable.name]=variable.type==='secret'?{credential_ref:variable.credential_ref}:variable.value;if(variable.scope==='会话变量')context.conversation[variable.name]=this.clone(variable.value);}
    context[entry]=this.clone(input);
    const run={id,documentId:options.documentId||'',parentRunId:options.parentRunId||null,businessKey:options.businessKey||this.uid('CASE'),time:new Date().toLocaleString('zh-CN'),startedAt:new Date().toISOString(),status:'运行中',environment:'本地调试',graph:this.clone(graph),graphRevision:this.fingerprint(graph),order:validation.order,entry,input:this.clone(input),context,edgeState:Object.fromEntries(graph.edges.map(e=>[e.id,'pending'])),records:graph.nodes.map(n=>({node:n.id,name:this.label(n),kind:this.kind(n),status:'等待上游',input:null,output:null,elapsed:'—',attempts:0})),humanTasks:[],artifacts:[],events:[],variables:this.clone(options.variables||this.defaultVariables())};
    this.advance(run);return run;
  },
  route(run,node,outcome){for(const e of run.graph.edges.filter(e=>e.sourceNodeId===node.id)){const label=this.edgeLabel(e);run.edgeState[e.id]=outcome==null||label===outcome||label.toLowerCase()===String(outcome).toLowerCase()?'taken':'skipped';}},
  executeNode(run,node,record){
    const c=node.properties?.config||{},kind=this.kind(node),ctx=run.context;record.attempts+=1;record.input={...this.clone(run.input),bindings:{}};
    for(const [k,v] of Object.entries(c)){if(typeof v==='string'&&v.includes('{{')&&!['代码','System','表单','模板','回复模板'].includes(k))record.input.bindings[k]=this.interpolate(v,ctx);}
    record.elapsed=(55+record.attempts*21)+' ms';
    if(kind.startsWith('human-input')){
      const artifact={id:this.uid('ART'),version:1,runId:run.id,nodeId:node.id,body:String(ctx.summary?.text||Object.values(ctx).filter(v=>v&&typeof v==='object'&&v.text).map(v=>v.text).pop()||'请复核当前流程输入与上游产物。'),sourceRevision:run.graphRevision};run.artifacts.push(artifact);
      const task={id:this.uid('HUMAN'),runId:run.id,nodeId:node.id,artifactId:artifact.id,artifactVersion:artifact.version,status:'待处理',assignee:c.接收人||'运营主管',createdAt:new Date().toISOString(),expiresAt:new Date(Date.now()+Number(c.等待小时||72)*3600000).toISOString(),history:[]};run.humanTasks.push(task);record.output={human_task_id:task.id,artifact_id:artifact.id,artifact_version:artifact.version};record.status='等待人工输入';return;
    }
    if(node.properties?.developerProjectId && (kind==='tool' || kind==='llm' || kind.startsWith('knowledge-retrieval'))){record.status='等待执行服务';record.output={handoff_id:this.uid('HANDOFF'),project_id:node.properties.developerProjectId,reason:'按本项目的工具、知识和模型配置执行，等待授权服务返回结果',node_kind:kind,configuration:this.clone(c),graph_revision:run.graphRevision};return;}
    if(['code','http-request','agent','agent-v2','iteration','loop','datasource','document-extractor','knowledge-index'].includes(kind)){record.status='等待执行服务';record.output={handoff_id:this.uid('HANDOFF'),reason:'此节点需由授权执行服务接管，输入与配置已固定',node_kind:kind,graph_revision:run.graphRevision};return;}
    let output;
    if(this.isEntry(node))output=this.clone(run.input);
    else if(kind==='tool'){
      if(/创建|提交|发送|补货草稿|写入/.test(c.工具||'')){record.status='等待执行服务';record.output={reason:'写入工具需要携带业务对象版本、审批凭据与幂等键，由业务网关校验',idempotency_key:run.businessKey+':'+node.id};return;}
      output={store_id:run.input.store_id,report_date:run.input.report_date,sales:86420,orders:1100,stock:Number(run.input.stock??24),available:Number(run.input.stock??24),records:12,source:'ERP-REPORT-v1.6',source_snapshot:'SNAP-'+run.input.report_date,simulated:true};
    }
    else if(kind.startsWith('knowledge-retrieval'))output={result:[{document_id:c.来源文档||'operations',version:c.知识版本||'v3.2',chunk_id:(c.来源文档||'operations')+':'+(c.知识版本||'v3.2')+':日报核查',locator:'日报核查',scope:'广东运营中心'}],text:'每日核对销售、退货、客流与库存。',simulated:true};
    else if(kind==='llm')output={text:'门店 '+run.input.store_id+'，业务日期 '+run.input.report_date+'。经营日报已按当前输入整理，请复核后交付。',citations:Object.values(ctx).find(v=>v&&Array.isArray(v.result))?.result||[],simulated:true};
    else if(kind==='if-else'){const variable=this.value(c.变量,ctx),take=this.compare(variable,c.运算符,c.比较值);output={value:variable,operator:c.运算符,compare_to:c.比较值,branch:take?'IF':'ELSE'};record.output=output;record.status='完成';ctx[node.id]=output;this.route(run,node,output.branch);return;}
    else if(kind==='question-classifier'){const categories=String(c.分类||'').split(/[,，]/).map(s=>s.trim()),text=String(this.interpolate(c.输入||'{{start.query}}',ctx));const selected=categories.find(v=>text.includes(v.slice(0,2)))||categories[0];output={category:selected,simulated:true};record.output=output;record.status='完成';ctx[node.id]=output;this.route(run,node,selected);return;}
    else if(kind==='parameter-extractor')output={store_id:run.input.store_id,quantity:run.input.quantity||null,simulated:true};
    else if(['variable-assigner','assigner'].includes(kind)){const ref=String(c.目标变量||''),value=this.interpolate(c.值,ctx);if(!ref.startsWith('conversation.'))throw new Error('只允许写入已声明的会话变量');const name=ref.slice(13);if(!run.variables.some(v=>v.scope==='会话变量'&&v.name===name))throw new Error('会话变量未声明：'+name);ctx.conversation[name]=c.赋值方式==='追加'?[...(Array.isArray(ctx.conversation[name])?ctx.conversation[name]:[]),value]:value;output={value:this.clone(ctx.conversation[name])};}
    else if(kind==='template-transform'||kind==='answer')output={text:this.interpolate(c.模板||c.回复模板||'',ctx)};
    else if(kind==='end'){const bindings=String(c.输出变量||'').split(',').map(s=>s.trim());output={};for(const binding of bindings){const [name,...rest]=binding.split('=');if(rest.length)output[name.trim()]=this.interpolate(rest.join('=').trim(),ctx);}}
    else if(kind==='variable-aggregator')output={values:String(c.输入||'').split(',').map(v=>this.interpolate(v.trim(),ctx))};
    else if(kind==='list-operator'){const source=this.interpolate(c.输入,ctx);if(!Array.isArray(source))throw new Error('列表处理输入必须是数组');output={items:source.slice(0,Math.max(0,Number(c.取前数量||10)))};}
    else throw new Error('节点没有本地调试器：'+kind);
    record.output=output;record.status='完成';ctx[node.id]=this.clone(output);this.route(run,node);
  },
  advance(run){
    if(this.isTerminal(run.status))return run;
    const byNode=new Map(run.graph.nodes.map(n=>[n.id,n])),byRecord=new Map(run.records.map(r=>[r.node,r]));let progress=true;
    while(progress){progress=false;for(const id of run.order){const record=byRecord.get(id),node=byNode.get(id);if(record.status!=='等待上游')continue;const incoming=run.graph.edges.filter(e=>e.targetNodeId===id);if(id!==run.entry&&(!incoming.length||incoming.some(e=>run.edgeState[e.id]==='pending')))continue;
      if(id!==run.entry&&!incoming.some(e=>run.edgeState[e.id]==='taken')){record.status='未选择此分支';record.elapsed='—';run.graph.edges.filter(e=>e.sourceNodeId===id).forEach(e=>run.edgeState[e.id]='skipped');progress=true;continue;}
      try{this.executeNode(run,node,record);}catch(error){record.output={error:error.message};record.status='失败';const strategy=node.properties?.errorStrategy;if(strategy==='返回默认值'){try{record.output=JSON.parse(node.properties.defaultValue||'{}');record.status='使用默认输出';run.context[id]=record.output;this.route(run,node);}catch(_){record.output={error:'默认输出不是有效 JSON'};}}
        else if(strategy==='进入异常分支'&&run.graph.edges.some(e=>e.sourceNodeId===id&&['ERROR','异常'].includes(this.edgeLabel(e)))){record.status='进入异常分支';this.route(run,node,run.graph.edges.some(e=>e.sourceNodeId===id&&this.edgeLabel(e)==='ERROR')?'ERROR':'异常');}
        else run.graph.edges.filter(e=>e.sourceNodeId===id).forEach(e=>run.edgeState[e.id]='skipped');
      }progress=true;
    }}
    run.status=run.records.some(r=>r.status==='失败')?'调试失败':run.records.some(r=>r.status==='等待人工输入')?'等待人工输入':run.records.some(r=>r.status==='等待执行服务')?'等待执行服务':run.records.some(r=>r.status==='等待上游')?'等待上游':'调试完成';
    if(this.isTerminal(run.status))run.finishedAt=new Date().toISOString();return run;
  },
  expireTasks(run,now=Date.now()){
    if(!run?.humanTasks||this.isTerminal(run.status))return false;let changed=false;
    for(const task of run.humanTasks.filter(t=>t.status==='待处理'&&now>=Date.parse(t.expiresAt))){
      changed=true;task.status='已超时';task.history.push({decision:'超时',reason:'超过任务有效期',from:task.assignee,to:task.assignee,at:new Date(now).toISOString(),artifactId:task.artifactId,artifactVersion:task.artifactVersion});
      const node=run.graph.nodes.find(n=>n.id===task.nodeId),policy=String(node.properties?.config?.超时分支||''),record=run.records.find(r=>r.node===task.nodeId);
      if(policy.startsWith('转交')&&!task.timeoutReplacement){const replacement={...this.clone(task),id:this.uid('HUMAN'),status:'待处理',assignee:policy.replace(/^转交/,'').trim()||'运营负责人',previousTaskId:task.id,timeoutReplacement:true,createdAt:new Date(now).toISOString(),expiresAt:new Date(now+24*3600000).toISOString(),history:[]};run.humanTasks.push(replacement);record.output={human_task_id:replacement.id,artifact_id:replacement.artifactId,artifact_version:replacement.artifactVersion,transferred_from:task.id};run.status='等待人工输入';}
      else {run.status='已超时';run.finishedAt=new Date(now).toISOString();record.status='已超时';run.records.forEach(r=>{if(['等待上游','等待人工输入','等待执行服务'].includes(r.status))r.status='已取消';});run.humanTasks.forEach(t=>{if(t.status==='待处理')t.status='已取消';});break;}
    }return changed;
  },
  resolveHuman(run,taskId,values,now=Date.now()){
    if(this.isTerminal(run.status))return {ok:false,message:'该 Run 已结束，不能重新打开；请创建关联的新 Run'};
    const task=run.humanTasks.find(t=>t.id===taskId);if(!task||task.runId!==run.id)return {ok:false,message:'人工任务与当前 Run 不匹配'};
    if(task.status!=='待处理')return {ok:false,message:'该人工任务已经处理，不能重复提交'};
    if(now>=Date.parse(task.expiresAt)){this.expireTasks(run,now);return {ok:false,message:run.status==='已超时'?'人工任务已超时，原记录已保留，请重新发起关联 Run':'人工任务已超时，已按配置转交给新的接收任务'};}
    const artifact=run.artifacts.find(a=>a.id===task.artifactId);if(!artifact||String(values.artifactVersion)!==String(task.artifactVersion)||artifact.version!==task.artifactVersion)return {ok:false,message:'产物版本发生变化，请重新核对后处理'};
    if(!String(values.reason||'').trim())return {ok:false,message:'请填写处理意见'};
    const decision=values.decision;if(!['批准','修改后批准','退回','转交'].includes(decision))return {ok:false,message:'请选择有效处理决定'};
    if(decision==='转交'&&(!values.assignee||values.assignee===task.assignee))return {ok:false,message:'请指定不同的接收人'};
    task.history.push({decision,reason:values.reason,from:task.assignee,to:decision==='转交'?values.assignee:task.assignee,at:new Date(now).toISOString(),artifactId:artifact.id,artifactVersion:artifact.version});
    if(decision==='转交'){task.assignee=values.assignee;return {ok:true,message:'已转交给 '+task.assignee+'，原 Run 继续等待该任务'};}
    const record=run.records.find(r=>r.node===task.nodeId),node=run.graph.nodes.find(n=>n.id===task.nodeId);
    if(decision==='修改后批准'){artifact.previousVersions??=[];artifact.previousVersions.push({version:artifact.version,body:artifact.body});artifact.version+=1;artifact.body=String(values.content||'');task.artifactVersion=artifact.version;}
    task.status=decision;task.completedAt=new Date(now).toISOString();record.status=decision==='退回'?'已退回':'完成';record.output={decision,reason:values.reason,content:artifact.body,artifact_id:artifact.id,artifact_version:artifact.version,human_task_id:task.id};run.context[node.id]=this.clone(record.output);
    const labels=run.graph.edges.filter(e=>e.sourceNodeId===node.id).map(e=>this.edgeLabel(e));
    if(decision==='退回'&&!labels.some(l=>['退回','reject'].includes(l))){run.status='已退回';run.finishedAt=new Date(now).toISOString();for(const r of run.records)if(r.status==='等待上游')r.status='已取消';for(const other of run.humanTasks)if(other.status==='待处理')other.status='已取消';return {ok:true,message:'已退回，未执行下游交付'};}
    const outcome=decision==='退回'?(labels.includes('退回')?'退回':'reject'):labels.some(l=>['批准','approve'].includes(l))?(labels.includes('批准')?'批准':'approve'):null;
    this.route(run,node,outcome);this.advance(run);return {ok:true,message:decision+'，已按当前节点的后续连接继续'};
  },
  cancel(run){if(!run||this.isTerminal(run.status))return false;run.status='已停止';run.finishedAt=new Date().toISOString();run.records.forEach(r=>{if(['等待上游','等待人工输入','等待执行服务'].includes(r.status))r.status='已取消';});run.humanTasks.forEach(t=>{if(t.status==='待处理')t.status='已取消';});return true;},
  validatePackage(value){
    const errors=[];if(value?.kind!=='senly-workflow'||!['1.0','2.0'].includes(String(value.version)))errors.push('需要 senly-workflow 1.0 / 2.0 应用包');
    if(['__proto__','prototype','constructor'].includes(value?.app?.name))errors.push('应用名称为保留字段');if(!value?.app?.name||!['Workflow','Chatflow'].includes(value?.app?.mode))errors.push('应用名称或类型无效');
    const groups=value?.workflow||{},variables=[...(groups.input_variables||[]),...(groups.environment_variables||[]),...(groups.conversation_variables||[]),...(groups.system_variables||[])];
    if(String(value?.version)==='2.0'&&variables.some(v=>!v.name||!v.scope||!v.type))errors.push('变量缺少名称、作用域或类型');
    const seen=new Set();for(const variable of variables){const key=variable.scope+':'+variable.name;if(seen.has(key))errors.push('变量重复：'+variable.name);seen.add(key);if(variable.type==='secret'&&(!variable.credential_ref||Object.prototype.hasOwnProperty.call(variable,'value')))errors.push('凭证变量只能携带 credential_ref，不能包含密文或明文值');}
    if(value?.workflow?.graph){const validation=this.validate(value.workflow.graph,variables.length?variables:this.defaultVariables());errors.push(...validation.errors);}else errors.push('DSL 缺少 workflow.graph');
    if(JSON.stringify(value).length>2000000)errors.push('应用包超过本地预览的 2 MB 限制');
    return {valid:!errors.length,errors,variables:variables.length?variables:this.defaultVariables()};
  }
};
const WorkflowStudio={
  editor:null,selected:'metrics',librarySearch:'',category:'全部',codeEditor:null,nodeCodeEditor:null,
  state(){
    const name=saved.selection.F02?.[0]||'门店经营日报';saved.workflowDocuments??={};if(this.documentName!==name){if(this.documentName)saved.workflowDocuments[this.documentName]=saved.workflowStudio;this.documentName=name;if(saved.workflowCurrentName!==name)saved.workflowStudio=saved.workflowDocuments[name];saved.workflowCurrentName=name;}
    saved.workflowStudio??={graph:{nodes:[
      {id:'input',type:'rect',x:130,y:100,text:'用户输入',properties:{kind:'start',config:{...WORKFLOW_NODES[0][3]}}},
      {id:'metrics',type:'rect',x:370,y:100,text:'查询经营指标',properties:{kind:'tool',config:{工具:'查询门店经营指标',凭证:'ERP-READ',参数:'{"store_id":"{{start.store_id}}"}'}}},
      {id:'knowledge',type:'rect',x:370,y:270,text:'检索运营资料',properties:{kind:'knowledge-retrieval',config:{...WORKFLOW_NODES.find(n=>n[0]==='knowledge-retrieval')[3]}}},
      {id:'summary',type:'rect',x:610,y:100,text:'生成经营摘要',properties:{kind:'llm',config:{...WORKFLOW_NODES.find(n=>n[0]==='llm')[3]}}},
      {id:'human',type:'rect',x:610,y:270,text:'运营主管复核',properties:{kind:'human-input',config:{...WORKFLOW_NODES.find(n=>n[0]==='human-input')[3]}}},
      {id:'output',type:'rect',x:850,y:270,text:'交付经营日报',properties:{kind:'end',config:{输出变量:'report={{summary.text}}'}}}
    ],edges:[['input','metrics'],['input','knowledge'],['metrics','summary'],['knowledge','summary'],['summary','human'],['human','output']].map(([sourceNodeId,targetNodeId],i)=>({id:'edge-'+i,type:'polyline',sourceNodeId,targetNodeId}))},versions:[],runs:[],notes:[],mode:'Workflow',status:'草稿'};
    const state=saved.workflowStudio;
    state.documentId??='WF-'+WorkflowContracts.fingerprint(name).slice(4);state.name=name;state.variables??=WorkflowContracts.defaultVariables();state.dependencies??=WorkflowContracts.dependencies(state.graph);state.triggers??=[];state.observability??={};state.revision??=1;
    state.versions??=[];state.runs??=[];state.notes??=[];let expired=false;for(const run of state.runs)expired=WorkflowContracts.expireTasks(run)||expired;if(expired)persist();return state;
  },
  changed(reason='流程配置已更新',state=this.state()){state.revision+=1;state.status='草稿已更新';state.dependencies=WorkflowContracts.dependencies(state.graph);if(typeof SenlyRelease!=='undefined')SenlyRelease.invalidate(reason,state.documentId);persist();},
  variables(){return this.state().variables;},
  selectedRun(){const state=this.state();return state.runs.find(r=>r.id===state.selectedRunId)||state.runs[0];},
  selectedTask(){const run=this.selectedRun();return run?.humanTasks?.find(t=>t.id===this.state().selectedTaskId)||run?.humanTasks?.find(t=>t.status==='待处理')||run?.humanTasks?.[0];},

  render(){
    const state=this.state();
    return head(state.name,`${btn('保存草稿','wf-save')}${btn('运行调试','wf-run',true)}${link('F07','发布','button primary')}`)+`<nav class="studio-tabs">${[['F02','编排'],['F09','变量'],['F08','触发器'],['F12','功能'],['F06','版本'],['F10','日志'],['F11','DSL'],['F14','观测']].map(([id,title])=>link(id,title,id==='F02'?'selected':'')).join('')}</nav><div class="workflow-workspace"><aside class="node-library"><div class="vault-heading"><strong>节点库</strong><span>${WORKFLOW_NODES.length}</span></div><input id="wf-search" aria-label="搜索节点" placeholder="搜索节点" value="${esc(this.librarySearch)}"><select id="wf-category" aria-label="节点分类">${['全部',...new Set(WORKFLOW_NODES.map(n=>n[2]))].map(c=>`<option ${this.category===c?'selected':''}>${c}</option>`).join('')}</select><div id="wf-library">${this.library()}</div></aside><section class="flow-work-area"><div class="flow-toolbar"><select id="wf-mode" aria-label="应用编排类型"><option ${state.mode==='Workflow'?'selected':''}>Workflow</option><option ${state.mode==='Chatflow'?'selected':''}>Chatflow</option></select>${btn('撤销','wf-undo')}${btn('重做','wf-redo')}${btn('缩小','wf-zoom-out')}${btn('放大','wf-zoom-in')}${btn('适应','wf-fit')}${btn('注释','wf-comment')}<span id="wf-status">${state.status}</span></div><div id="workflow-canvas" aria-label="Workflow 节点画布"></div><div class="flow-map" id="wf-minimap"></div><div id="wf-notes" class="workflow-notes">${state.notes.map(n=>`<div>${esc(n)}</div>`).join('')}</div><div class="workflow-debug"><div class="panel-head"><h2>调试</h2>${btn('查看当前节点','wf-step')}${btn('停止','wf-stop')}</div>${typeof SenlyDevV4!=='undefined' && SenlyDevV4.workflowDebugForm?.(this.state()) || typeof SenlyTechnicalV8!=='undefined' && SenlyTechnicalV8.workflowDebugForm(this.state()) || `<div class="form-grid"><label class="field">门店编号<input id="wf-store" value="GZ-TH-0248"></label><label class="field">业务日期<input id="wf-date" type="date" value="2026-11-07"></label><label class="field">本次问题<input id="wf-query" value="生成门店经营日报"></label><label class="field">可用库存（调试）<input id="wf-stock" type="number" min="0" value="24"></label></div>`}<div id="wf-debug-output" role="status">本地样例调试。按实际连接和分支推进，人工处理与外部服务交接会暂停对应路径。</div></div></section><aside class="node-inspector"><div class="panel-head"><h2>节点配置</h2>${btn('复制','wf-copy')}${btn('删除','wf-delete')}</div><div id="wf-inspector"></div></aside></div>`;
  },
  library(){return WORKFLOW_NODES.filter(n=>(this.category==='全部'||n[2]===this.category)&&(n[1]+n[0]).toLowerCase().includes(this.librarySearch.toLowerCase())).map(n=>`<button class="node-library-item" data-wf-add="${n[0]}"><span class="node-type-icon">${n[2]==='逻辑'?'◇':n[2]==='入口'?'↗':n[2]==='输出'?'↳':'▣'}</span><span>${n[1]}<small>${n[0]}</small></span><span>＋</span></button>`).join('');},
  mount(){
    this.editorState=this.state();
    this.editor=SenlyEditors.diagram(document.querySelector('#workflow-canvas'),this.state().graph,node=>{this.selected=node.id;this.inspect();},history=>{this.capture();const undo=document.querySelector('[data-action="wf-undo"]'),redo=document.querySelector('[data-action="wf-redo"]');if(undo)undo.disabled=!history.undoAble;if(redo)redo.disabled=!history.redoAble;});
    this.editor.graph.fitView(50,40);this.inspect();this.minimap();
    document.querySelector('[data-action="wf-undo"]').disabled=true;document.querySelector('[data-action="wf-redo"]').disabled=true;
  },
  capture(){if(!this.editor)return;const state=this.editorState||this.state(),graph=this.editor.getValue(),prior=WorkflowContracts.fingerprint(state.graph);state.graph=graph;if(prior!==WorkflowContracts.fingerprint(graph))this.changed('流程图已变更，发布核查需要重新执行',state);state.status='草稿已自动保存';persist();const status=document.querySelector('#wf-status');if(status)status.textContent=state.status;this.minimap();},
  minimap(){const map=document.querySelector('#wf-minimap');if(!map)return;map.innerHTML=this.state().graph.nodes.map(n=>`<button data-wf-select="${n.id}">${esc(typeof n.text==='string'?n.text:n.text.value)}</button>`).join('');},
  node(){const node=this.state().graph.nodes.find(n=>n.id===this.selected);if(!node)throw new Error('当前节点不存在');return node;},
  inspect(){
    if(this.nodeCodeEditor){this.nodeCodeEditor.destroy();this.nodeCodeEditor=null;}
    const nodes=this.state().graph.nodes;if(!nodes.some(n=>n.id===this.selected))this.selected=nodes[0].id;
    const node=this.node(),properties=node.properties,kind=WORKFLOW_NODES.find(n=>n[0]===properties.kind);if(!kind)throw new Error('节点类型未登记');
    const config={...kind[3],...properties.config};if(config.工具)config.工具版本??='v1.6';if(config.模型)config.模型版本??='2026.10';if(config.知识集合||config.知识空间){config.来源文档??='operations';config.知识版本??='v3.2';}if(config.Skills)config.Skill版本??='v2.4';const edges=this.state().graph.edges.filter(e=>e.sourceNodeId===node.id);
    document.querySelector('#wf-inspector').innerHTML=`<div class="node-kind">${kind[1]}<code>${kind[0]}</code></div><form id="wf-node-config" data-studio-form><label class="field">节点名称<input name="title" required value="${esc(typeof node.text==='string'?node.text:node.text.value)}"></label>${Object.entries(config).map(([key,value])=>`<label class="field">${esc(key)}${String(value).length>70||/代码|模板|System|表单|请求体|结构/.test(key)?`<textarea name="${esc(key)}" rows="4">${esc(value)}</textarea>`:`<input name="${esc(key)}" value="${esc(value)}">`}</label>`).join('')}<details open><summary>错误处理与重试</summary><label class="field">处理方式<select name="errorStrategy">${['终止运行','返回默认值','进入异常分支'].map(v=>`<option ${properties.errorStrategy===v?'selected':''}>${v}</option>`).join('')}</select></label><label class="field">重试次数<input type="number" name="retry" min="0" max="10" value="${properties.retry??3}"></label><label class="field">超时秒数<input type="number" name="timeout" min="1" value="${properties.timeout??30}"></label><label class="field">默认输出<textarea name="defaultValue">${esc(properties.defaultValue??'{}')}</textarea></label></details><label class="field">所属循环或迭代<select name="parentNode"><option value="">主流程</option>${nodes.filter(n=>['loop','iteration'].includes(n.properties.kind)&&n.id!==node.id).map(n=>`<option value="${n.id}" ${properties.parentNode===n.id?'selected':''}>${esc(typeof n.text==='string'?n.text:n.text.value)}</option>`).join('')}</select></label><button class="button primary" type="submit">应用配置</button></form><h3>下游连接</h3>${edges.map(edge=>`<div class="studio-row"><span>${esc(edge.text?.value||edge.text||'完成')} → ${esc(edge.targetNodeId)}</span><button class="text-button" data-wf-edge-delete="${edge.id}">移除</button></div>`).join('')}<form id="wf-connect-form" data-studio-form><label class="field">目标节点<select name="target">${nodes.filter(n=>n.id!==node.id).map(n=>`<option value="${n.id}">${esc(typeof n.text==='string'?n.text:n.text.value)}</option>`).join('')}</select></label><label class="field">分支条件<input name="condition" value="完成" required></label><button type="submit" class="button">添加连接</button></form>`;
    document.querySelector('#wf-node-config select[name="parentNode"]').name='containerNode';
    const codeField=document.querySelector('#wf-node-config textarea[name="代码"]');
    if(codeField){const host=document.createElement('div');host.className='node-code-editor';codeField.after(host);codeField.hidden=true;this.nodeCodeEditor=SenlyEditors.code(host,codeField.value,'javascript',value=>{codeField.value=value;});}
  },
  add(kindId){const kind=WORKFLOW_NODES.find(n=>n[0]===kindId);if(!kind)throw new Error('未知节点类型');const id='node-'+Date.now(),count=this.state().graph.nodes.length;this.editor.graph.addNode({id,type:kindId==='if-else'?'diamond':'rect',x:130+(count%4)*220,y:100+Math.floor(count/4)*170,text:kind[1],properties:{kind:kindId,config:{...kind[3]}}});this.selected=id;this.capture();this.inspect();this.editor.graph.fitView(50,40);document.querySelector('.node-inspector').scrollIntoView({block:'start'});},
  run(single=false){
    this.capture();const state=this.state(),projectInput=document.querySelector('#wf-project-input');let input;
    if(projectInput){
      try{input=JSON.parse(projectInput.value);if(!input || typeof input!=='object' || Array.isArray(input))throw new Error('调试输入必须是 JSON 对象。');}
      catch(error){document.querySelector('#wf-debug-output').innerHTML='<p class="error-message">'+esc(error instanceof SyntaxError?'JSON 格式无效，请检查引号、逗号和括号。':error.message)+'</p>';return;}
    }else{
      input={store_id:document.querySelector('#wf-store').value.trim(),report_date:document.querySelector('#wf-date').value,query:document.querySelector('#wf-query').value,stock:Number(document.querySelector('#wf-stock').value)};
      if(!input.store_id||!input.report_date){document.querySelector('#wf-debug-output').innerHTML='<p class="error-message">请填写门店编号与业务日期。</p>';return;}
    }
    const validation=WorkflowContracts.validate(state.graph,state.variables);
    if(!validation.valid){document.querySelector('#wf-debug-output').innerHTML=`<div class="error-message"><strong>流程校验未通过</strong><ul>${validation.errors.map(e=>`<li>${esc(e)}</li>`).join('')}</ul></div>`;return;}
    if(single){const node=this.node(),run=this.selectedRun();if(!run||run.graphRevision!==WorkflowContracts.fingerprint(state.graph)){document.querySelector('#wf-debug-output').innerHTML='<p>请先运行一次当前完整草稿，再查看选中节点的输入与输出。单节点操作不重复执行写入或人工审批。</p>';return;}const record=run.records.find(r=>r.node===node.id);document.querySelector('#wf-debug-output').innerHTML=`<h3>${esc(record.name)}</h3>${pill(record.status)}<pre>${esc(JSON.stringify({run_id:run.id,input:record.input,output:record.output,attempts:record.attempts},null,2))}</pre>`;return;}
    try{const run=WorkflowContracts.makeRun(state.graph,input,{variables:state.variables,documentId:state.documentId});state.runs.unshift(run);state.selectedRunId=run.id;state.selectedTaskId=run.humanTasks[0]?.id||null;persist();this.showRun(run);}catch(error){document.querySelector('#wf-debug-output').innerHTML=`<p class="error-message">${esc(error.message)}</p>`;}
  },
  runDetails(run){return `<div class="studio-row"><strong>${esc(run.id)}</strong>${pill(run.status)}<span>本地调试 · ${esc(run.graphRevision||'旧记录')}</span>${run.humanTasks?.length?link('F13','处理人工任务','text-button'):''}</div>${run.records.map(item=>`<details class="trace-node"><summary>${esc(item.name)} · ${esc(item.elapsed)} ${pill(item.status)}</summary><div class="grid-two"><div><strong>输入变量</strong><pre>${esc(JSON.stringify(item.input,null,2))}</pre></div><div><strong>输出变量</strong><pre>${esc(JSON.stringify(item.output,null,2))}</pre></div></div><small>执行次数 ${item.attempts??'未记录'} · 节点 ${esc(item.node)}</small></details>`).join('')}${run.graph?`<details><summary>本次路径与未执行分支</summary>${run.graph.edges.map(e=>`<div class="studio-row"><span>${esc(e.sourceNodeId)} → ${esc(e.targetNodeId)} · ${esc(WorkflowContracts.edgeLabel(e))}</span>${pill({taken:'已选中',skipped:'未选中',pending:'等待上游'}[run.edgeState[e.id]])}</div>`).join('')}</details>`:''}`;},
  showRun(run){const node=document.querySelector('#wf-debug-output');if(node)node.innerHTML=this.runDetails(run);},
  versions(){return head('流程版本',btn('保存命名版本','wf-version',true))+sections()+`<div class="panel panel-pad">${this.state().versions.length?this.state().versions.map((v,i)=>`<div class="version-card"><div><strong>${esc(v.name)}</strong><p>${esc(v.time)} · ${v.graph.nodes.length} 个节点</p><p>${esc(v.description)}</p></div>${pill(v.published?'已发布':'已保存')}<button class="button" data-wf-version-compare="${i}">比较差异</button><button class="button" data-wf-version-restore="${i}">恢复至草稿</button><button class="button" data-wf-version-export="${i}">导出 DSL</button></div>`).join(''):'<div class="empty"><h3>当前草稿</h3><p>保存命名版本后可以比较、恢复和导出。</p></div>'}</div>`;},
  history(){const state=this.state(),runs=state.runs,selected=this.selectedRun();return head('运行历史与日志',link('F02','运行调试','button primary'))+sections()+`<section class="panel"><div class="table-wrap"><table><thead><tr><th>Run</th><th>开始时间</th><th>状态</th><th>节点</th><th>操作</th></tr></thead><tbody>${runs.map(r=>`<tr><td>${esc(r.id)}</td><td>${esc(r.time)}</td><td>${pill(r.status)}</td><td>${r.records.length}</td><td><button class="text-button" data-wf-run-select="${esc(r.id)}">查看本次记录</button>${r.humanTasks?.some(t=>t.status==='待处理')?`<button class="text-button" data-wf-run-human="${esc(r.id)}">处理人工任务</button>`:''}</td></tr>`).join('')}</tbody></table></div>${runs.length?'':'<div class="empty"><h3>暂无运行记录</h3><p>从编排页发起本地调试。</p></div>'}</section>${selected?`<section class="panel panel-pad section-space">${this.runDetails(selected)}${WorkflowContracts.isTerminal(selected.status)&&selected.graph?`<div class="form-actions"><button class="button" data-wf-run-continue="${esc(selected.id)}">创建关联的新 Run</button><small>原 Run 保持终态，业务幂等键继续保留。</small></div>`:''}</section>`:''}`;},
  mountVersions(){document.querySelectorAll('.version-card').forEach((card,i)=>{const actions=document.createElement('div');actions.className='actions';actions.innerHTML=`<button class="button" data-wf-version-edit="${i}" ${this.state().versions[i].published?'disabled':''}>编辑说明</button><button class="button" data-wf-version-delete="${i}" ${this.state().versions[i].published?'disabled':''}>删除版本</button>`;card.append(actions);});},
  dsl(){return head('流程模板与 DSL',`${btn('导出 DSL','wf-export')}${btn('导入 DSL','wf-import',true)}`)+sections()+`<div class="grid-two"><section class="panel panel-pad"><h2>应用包 YAML</h2><div id="wf-dsl-editor"></div><div id="wf-dsl-status" role="status"></div></section>${panel('流程模板',`<div class="template-list">${['门店经营日报','知识问答 Chatflow','库存审批流程','文档处理流水线'].map((title,i)=>`<button data-wf-template="${i}" class="template-card"><strong>${title}</strong><span>${[6,4,5,3][i]} 个节点 · 使用模板</span></button>`).join('')}</div>`)}</div>`;},
  package(graph=this.state().graph,version=null){
    const state=this.state(),snapshot=version?.snapshot,variables=WorkflowContracts.clone(snapshot?.variables||state.variables).map(v=>{if(v.type==='secret'){delete v.value;v.credential_ref||='待映射';}return v;});
    return {kind:'senly-workflow',version:'2.0',app:{id:state.documentId,name:state.name,mode:snapshot?.mode||state.mode},workflow:{graph:WorkflowContracts.clone(graph),input_variables:variables.filter(v=>v.scope==='输入变量'),environment_variables:variables.filter(v=>v.scope==='环境变量'),conversation_variables:variables.filter(v=>v.scope==='会话变量'),system_variables:variables.filter(v=>v.scope==='系统变量'),dependencies:WorkflowContracts.clone(snapshot?.dependencies||state.dependencies),triggers:WorkflowContracts.clone(snapshot?.triggers||state.triggers),observability:WorkflowContracts.clone(snapshot?.observability||state.observability),features:WorkflowContracts.clone(snapshot?.features||state.features||{}),settings:WorkflowContracts.clone(snapshot?.settings||state.settings||{})}};
  },
  human(){
    const state=this.state(),runs=state.runs.filter(r=>r.humanTasks?.length),run=this.selectedRun(),task=this.selectedTask(),artifact=run?.artifacts?.find(a=>a.id===task?.artifactId),expired=task&&Date.now()>=Date.parse(task.expiresAt),pending=task?.status==='待处理'&&!expired&&!WorkflowContracts.isTerminal(run.status);
    const taskList=runs.flatMap(r=>r.humanTasks.map(t=>({run:r,task:t})));
    return head('人工输入任务',link('F02','返回流程'))+sections()+`<div class="state-strip"><strong>每次处理绑定 Run、节点、人工任务与产物版本</strong>${link('F10','查看运行历史','text-button')}</div><section class="panel panel-pad section-space"><h2>任务队列</h2>${taskList.length?taskList.map(({run:r,task:t})=>`<div class="studio-row"><span>${esc(t.id)} · ${esc(t.assignee)}<small> · ${esc(r.id)} / ${esc(t.nodeId)}</small></span>${pill(t.status)}<button class="button" data-wf-task-select="${esc(t.id)}" data-wf-task-run="${esc(r.id)}">${task?.id===t.id?'当前任务':'查看'}</button></div>`).join(''):'<p>当前没有人工任务，请先在编排中发起调试。</p>'}</section>${!task?'':`<div class="grid-two section-space">${panel('当前任务产物',`<article class="markdown-prose"><h3>${esc(run.input.store_id)} · ${esc(run.input.report_date)}</h3><p>${esc(artifact?.body||'产物不可用')}</p></article>${pending?`<form data-studio-form id="wf-human-form"><input type="hidden" name="runId" value="${esc(run.id)}"><input type="hidden" name="taskId" value="${esc(task.id)}"><input type="hidden" name="artifactVersion" value="${task.artifactVersion}"><label class="field">修订内容<textarea name="content" rows="4">${esc(artifact?.body||'')}</textarea></label><label class="field">处理决定<select name="decision"><option>批准</option><option>修改后批准</option><option>退回</option><option>转交</option></select></label><label class="field">转交接收人<select name="assignee"><option value="">转交时请选择</option>${['陈嘉宁','赵诚','运营负责人','质量负责人'].filter(v=>v!==task.assignee).map(v=>`<option>${v}</option>`).join('')}</select></label><label class="field">处理意见<textarea required name="reason" rows="3"></textarea></label><button type="submit" class="button primary">确认处理</button><p id="wf-human-status" role="status"></p></form>`:`<div class="state-strip">${pill(expired&&task.status==='待处理'?'已超时':task.status)}<span>该任务当前不可提交。已完成的审批与原 Run 记录保留。</span></div>`}`)}${panel('任务信息',facts({Run:run.id,节点:task.nodeId,人工任务:task.id,产物:task.artifactId,产物版本:task.artifactVersion,接收人:task.assignee,有效期:new Date(task.expiresAt).toLocaleString('zh-CN'),业务幂等键:run.businessKey})+`<h3>处理记录</h3>${task.history.length?task.history.map(h=>`<div class="studio-row"><span>${esc(h.decision)} · ${esc(h.reason)}</span><small>${esc(h.from)} → ${esc(h.to)} · v${h.artifactVersion}</small></div>`).join(''):'<p>尚未处理</p>'}`)}</div>`}`;
  },
  importPreview(){
    let value;try{value=SenlyEditors.parseYaml(this.codeEditor.getText());}catch(error){document.querySelector('#wf-dsl-status').textContent='YAML 读取失败：'+error.message;return;}
    const validation=WorkflowContracts.validatePackage(value);if(!validation.valid){document.querySelector('#wf-dsl-status').textContent='导入未通过：'+validation.errors.join('；');return;}
    this.pendingImport=WorkflowContracts.clone(value);const credentials=validation.variables.filter(v=>v.type==='secret');
    modal('检查流程应用包',`<p>${esc(value.app.name)} · ${value.workflow.graph.nodes.length} 个节点 · ${validation.variables.length} 个变量 · ${value.workflow.dependencies?.length||0} 项依赖</p><form id="wf-import-confirm-form" data-studio-form><label class="field">导入方式<select name="mode"><option value="copy">创建独立副本</option><option value="replace">替换当前草稿</option></select></label><label class="field">副本名称（替换时保留当前流程名称）<input name="name" required value="${esc(value.app.name+' · 导入副本')}"></label>${credentials.map((v,i)=>`<label class="field">凭证映射 · ${esc(v.name)}<input name="credential-${i}" required value="${esc(v.credential_ref)}" placeholder="企业凭证引用，不填密钥"></label>`).join('')}<label class="review-checks"><input type="checkbox" required> 已检查输入变量、依赖版本和凭证引用，替换操作只修改草稿</label><button type="submit" class="button primary">确认导入</button></form>`);
  },
  applyImport(values){
    const value=this.pendingImport,validation=WorkflowContracts.validatePackage(value);if(!validation.valid)throw new Error(validation.errors.join('；'));let index=0;
    for(const v of validation.variables)if(v.type==='secret'){v.credential_ref=String(values['credential-'+index++]||'').trim();if(!/^[A-Za-z][A-Za-z0-9._:/-]{1,100}$/.test(v.credential_ref))throw new Error('凭证引用需为登记标识，不能填写密钥');}
    const prior=this.state(),name=values.mode==='replace'?prior.name:String(values.name||'').trim();if(!name||['__proto__','prototype','constructor'].includes(name))throw new Error('请填写有效的流程名称');
    if(values.mode==='copy'&&(name===prior.name||Object.prototype.hasOwnProperty.call(saved.workflowDocuments,name)))throw new Error('该流程名称已存在，请使用其他名称');
    const target=values.mode==='replace'?prior:{documentId:WorkflowContracts.uid('WF'),versions:[],runs:[],notes:[],revision:0};
    Object.assign(target,{name,graph:WorkflowContracts.clone(value.workflow.graph),variables:validation.variables,mode:value.app.mode,dependencies:WorkflowContracts.clone(value.workflow.dependencies||WorkflowContracts.dependencies(value.workflow.graph)),triggers:WorkflowContracts.clone(value.workflow.triggers||[]),observability:WorkflowContracts.clone(value.workflow.observability||{}),features:WorkflowContracts.clone(value.workflow.features||{}),settings:WorkflowContracts.clone(value.workflow.settings||{}),status:'导入草稿'});
    saved.workflowDocuments[prior.name]=prior;saved.workflowDocuments[name]=target;saved.selection.F02=[name,'草稿','李晓晴','尚未运行','草稿'];saved.workflowCurrentName=name;saved.workflowStudio=target;this.documentName=name;this.changed('导入应用包后需要重新核查');
    if(typeof DEMO!=='undefined'&&!DEMO.datasets.workflows.rows.some(r=>r[0]===name))DEMO.datasets.workflows.rows.unshift([name,'草稿','李晓晴','尚未运行','草稿']);persist();this.pendingImport=null;dialog.close();go('F02');toast('应用包已导入，凭证仅保留引用');
  },
  action(action){
    if(action==='wf-save'){this.capture();toast('流程草稿已保存');}
    if(action==='wf-run')this.run();if(action==='wf-step')this.run(true);
    if(action==='wf-stop'){const run=this.selectedRun();if(WorkflowContracts.cancel(run)){persist();this.showRun(run);}else toast('当前 Run 已结束');}
    if(action==='wf-undo')this.editor.graph.undo();if(action==='wf-redo')this.editor.graph.redo();
    if(action==='wf-zoom-in')this.editor.graph.zoom(true);if(action==='wf-zoom-out')this.editor.graph.zoom(false);if(action==='wf-fit')this.editor.graph.fitView(50,40);
    if(action==='wf-copy'){const node=structuredClone(this.node());node.id='node-'+Date.now();node.x+=80;node.y+=80;this.editor.graph.addNode(node);this.selected=node.id;this.capture();this.inspect();}
    if(action==='wf-delete'){if(this.state().graph.nodes.length===1){toast('流程至少需要保留一个节点');return;}this.editor.graph.deleteNode(this.selected);this.capture();this.selected=this.state().graph.nodes[0].id;this.inspect();}
    if(action==='wf-comment')modal('添加画布注释','<form id="wf-comment-form" data-studio-form><label class="field">注释<textarea name="note" required></textarea></label><button type="submit" class="button primary">保存注释</button></form>');
    if(action==='wf-version')modal('保存流程版本','<form id="wf-version-form" data-studio-form><label class="field">版本名称<input name="name" required value="v2.5.0"></label><label class="field">版本说明<textarea name="description" required>经营日报与人工复核</textarea></label><button type="submit" class="button primary">保存版本</button></form>');
    if(action==='wf-export')SenlyStudio.download('Senly-workflow.yaml',SenlyEditors.stringifyYaml(this.package()),'application/yaml');
    if(action==='wf-import')this.importPreview();
  },
  dispose(){if(this.nodeCodeEditor){this.nodeCodeEditor.destroy();this.nodeCodeEditor=null;}if(this.editor){this.capture();this.editor.destroy();this.editor=null;this.editorState=null;}if(this.codeEditor){this.codeEditor.destroy();this.codeEditor=null;}}
};
document.addEventListener('click',event=>{
  const t=event.target.closest('button');if(!t)return;
  if(t.dataset.action?.startsWith('wf-')){try{WorkflowStudio.action(t.dataset.action);}catch(error){toast(error.message);}}
  if(t.dataset.wfAdd)WorkflowStudio.add(t.dataset.wfAdd);
  if(t.dataset.wfSelect){WorkflowStudio.selected=t.dataset.wfSelect;WorkflowStudio.inspect();}
  if(t.dataset.wfEdgeDelete){WorkflowStudio.editor.graph.deleteEdge(t.dataset.wfEdgeDelete);WorkflowStudio.capture();WorkflowStudio.inspect();}
  if(t.dataset.wfVersionRestore!==undefined){const version=WorkflowStudio.state().versions[Number(t.dataset.wfVersionRestore)];WorkflowStudio.state().graph=structuredClone(version.graph);if(version.snapshot)Object.assign(WorkflowStudio.state(),WorkflowContracts.clone(version.snapshot));WorkflowStudio.changed('恢复历史草稿后需要重新核查');go('F02');}
  if(t.dataset.wfVersionExport!==undefined)SenlyStudio.download('Senly-version.yaml',SenlyEditors.stringifyYaml(WorkflowStudio.package(WorkflowStudio.state().versions[Number(t.dataset.wfVersionExport)].graph,WorkflowStudio.state().versions[Number(t.dataset.wfVersionExport)])),'application/yaml');
  if(t.dataset.wfVersionEdit!==undefined){const index=Number(t.dataset.wfVersionEdit),version=WorkflowStudio.state().versions[index];if(version.published){toast('已发布版本信息保持不变');return;}modal('版本信息',`<form id="wf-version-edit-form" data-studio-form data-version="${index}"><label class="field">名称<input name="name" value="${esc(version.name)}" required></label><label class="field">说明<textarea name="description" required>${esc(version.description)}</textarea></label><button type="submit" class="button primary">保存信息</button></form>`);}
  if(t.dataset.wfVersionDelete!==undefined){const index=Number(t.dataset.wfVersionDelete);if(WorkflowStudio.state().versions[index].published)throw new Error('已发布版本需要保留');WorkflowStudio.state().versions.splice(index,1);persist();render();}
  if(t.dataset.wfVersionCompare!==undefined){const prior=WorkflowStudio.state().versions[Number(t.dataset.wfVersionCompare)].graph,current=WorkflowStudio.state().graph;modal('版本比较',`<div class="grid-two"><div><h3>已保存版本</h3><pre>${esc(JSON.stringify(prior,null,2))}</pre></div><div><h3>当前草稿</h3><pre>${esc(JSON.stringify(current,null,2))}</pre></div></div>`);}
  if(t.dataset.wfTemplate!==undefined){const types=[['start','tool','knowledge-retrieval','llm','human-input','end'],['start','knowledge-retrieval','llm','answer'],['start','tool','if-else','human-input','end'],['datasource','document-extractor','knowledge-index']][Number(t.dataset.wfTemplate)];const nodes=types.map((kind,i)=>({id:'tpl-'+i,type:kind==='if-else'?'diamond':'rect',x:130+(i%3)*230,y:100+Math.floor(i/3)*170,text:WORKFLOW_NODES.find(n=>n[0]===kind)[1],properties:{kind,config:{...WORKFLOW_NODES.find(n=>n[0]===kind)[3]}}}));const edges=nodes.slice(1).map((n,i)=>({id:'tpl-edge-'+i,type:'polyline',sourceNodeId:nodes[i].id,targetNodeId:n.id}));const branch=nodes.find(n=>n.properties.kind==='if-else');if(branch){branch.properties.config.变量='{{start.stock}}';edges.find(e=>e.sourceNodeId===branch.id).text='IF';edges.push({id:'tpl-else',type:'polyline',sourceNodeId:branch.id,targetNodeId:nodes[nodes.length-1].id,text:'ELSE'});nodes[nodes.length-1].properties.config.输出变量='stock={{start.stock}}';}for(const n of nodes){if(n.properties.kind==='end'&&!branch)n.properties.config.输出变量='report={{tpl-3.text}}';if(n.properties.kind==='answer')n.properties.config.回复模板='{{tpl-2.text}}';if(n.properties.kind==='llm')n.properties.config.User='门店 {{store_id}}，日期 {{report_date}}';if(n.properties.kind==='human-input')n.properties.config.表单='请核对本次输入与上游产物。';}WorkflowStudio.state().graph={nodes,edges};WorkflowStudio.changed('已应用新模板');go('F02');}
});
document.addEventListener('input',event=>{if(event.target.id==='wf-search'){WorkflowStudio.librarySearch=event.target.value;document.querySelector('#wf-library').innerHTML=WorkflowStudio.library();}});
document.addEventListener('change',event=>{if(event.target.id==='wf-category'){WorkflowStudio.category=event.target.value;document.querySelector('#wf-library').innerHTML=WorkflowStudio.library();}if(event.target.id==='wf-mode'){WorkflowStudio.state().mode=event.target.value;WorkflowStudio.changed('应用类型已更改');}});
document.addEventListener('submit',event=>{
  const form=event.target;if(!form.id.startsWith('wf-'))return;event.preventDefault();const values=Object.fromEntries(new FormData(form));
  if(form.id==='wf-node-config'){const {title,errorStrategy,retry,timeout,defaultValue,containerNode,...config}=values;WorkflowStudio.editor.graph.updateText(WorkflowStudio.selected,title);WorkflowStudio.editor.graph.setProperties(WorkflowStudio.selected,{config,errorStrategy,retry:Number(retry),timeout:Number(timeout),defaultValue,parentNode:containerNode});WorkflowStudio.capture();toast('节点配置已保存');}
  if(form.id==='wf-connect-form'){WorkflowStudio.editor.graph.addEdge({id:'edge-'+Date.now(),type:'polyline',sourceNodeId:WorkflowStudio.selected,targetNodeId:values.target,text:values.condition});WorkflowStudio.capture();WorkflowStudio.inspect();}
  if(form.id==='wf-comment-form'){WorkflowStudio.state().notes.push(values.note);persist();dialog.close();render();}
  if(form.id==='wf-version-form'){const state=WorkflowStudio.state();if(state.versions.some(v=>v.name===values.name)){toast('版本名称已存在，请使用新版本号');return;}state.versions.unshift({...values,id:WorkflowContracts.uid('WFVER'),time:new Date().toLocaleString('zh-CN'),graph:structuredClone(state.graph),snapshot:{mode:state.mode,variables:WorkflowContracts.clone(state.variables),dependencies:WorkflowContracts.clone(state.dependencies),triggers:WorkflowContracts.clone(state.triggers),observability:WorkflowContracts.clone(state.observability),features:WorkflowContracts.clone(state.features||{}),settings:WorkflowContracts.clone(state.settings||{})},published:false});persist();dialog.close();render();}
  if(form.id==='wf-version-edit-form'){if(WorkflowStudio.state().versions[Number(form.dataset.version)].published){toast('已发布版本信息保持不变');return;}Object.assign(WorkflowStudio.state().versions[Number(form.dataset.version)],values);persist();dialog.close();render();}
  if(form.id==='wf-human-form'){
    const run=WorkflowStudio.state().runs.find(r=>r.id===values.runId);if(!run){toast('当前 Run 不存在');return;}const result=WorkflowContracts.resolveHuman(run,values.taskId,values);persist();
    if(!result.ok){document.querySelector('#wf-human-status').textContent=result.message;return;}toast(result.message);if(values.decision==='转交')render();else go('F10');
  }
  if(form.id==='wf-import-confirm-form'){try{WorkflowStudio.applyImport(values);}catch(error){toast(error.message);}}

});

document.addEventListener('click',event=>{
  const t=event.target.closest('button');if(!t)return;const state=()=>WorkflowStudio.state();
  if(t.dataset.wfRunSelect){state().selectedRunId=t.dataset.wfRunSelect;persist();render();}
  if(t.dataset.wfRunHuman){state().selectedRunId=t.dataset.wfRunHuman;state().selectedTaskId=null;persist();go('F13');}
  if(t.dataset.wfTaskSelect){state().selectedRunId=t.dataset.wfTaskRun;state().selectedTaskId=t.dataset.wfTaskSelect;persist();render();}
  if(t.dataset.wfRunContinue){const prior=state().runs.find(r=>r.id===t.dataset.wfRunContinue);if(!prior||!WorkflowContracts.isTerminal(prior.status))return;try{const next=WorkflowContracts.makeRun(prior.graph,prior.input,{variables:prior.variables,documentId:prior.documentId,parentRunId:prior.id,businessKey:prior.businessKey});state().runs.unshift(next);state().selectedRunId=next.id;persist();render();toast('已创建关联的新 Run，原记录保持终态');}catch(error){toast(error.message);}}
});
