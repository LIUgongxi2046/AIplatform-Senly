'use strict';
/* Business identity, state and cross-page interactions for the revised HTML. */
const SenlyBusinessV2 = {
  state() {
    if (!saved.v2 || saved.v2.schemaVersion !== 3) saved.v2=SenlyDomain.seed(DEMO);
    const s=saved.v2;
    s.fulfillments ??= [
      {id:'DO-1107-00428',caseId:'INV-0248',product:'维生素C片',productId:'SKU-100248',batch:'LOT-261005',store:'广州天河体育西店',warehouse:'广州中心仓',unit:'盒',ordered:56,shipped:56,received:0,status:'运输中',requestId:'REQ-HISTORY-0248',differences:[]},
      {id:'DO-1107-00416',caseId:'INV-0247',product:'医用外科口罩',productId:'SKU-100247',batch:'LOT-260912',store:'广州越秀中山店',warehouse:'广州中心仓',unit:'盒',ordered:120,shipped:120,received:120,status:'已签收',requestId:'REQ-HISTORY-0247',differences:[]},
      {id:'DO-1106-00392',caseId:'INV-0246',product:'电子体温计',productId:'SKU-100246',batch:'LOT-261006',store:'佛山禅城祖庙店',warehouse:'佛山中心仓',unit:'支',ordered:30,shipped:30,received:28,status:'存在差异',requestId:'REQ-HISTORY-0246',differences:[{id:'DIF-00392-01',quantity:2,reason:'门店收货核对记录',at:'2026-11-07 09:30'}]}
    ];
    return s;
  },
  context(){return this.state().context;},
  ensureCaseRun(c=this.case()){
    const s=this.state();c.runId??=(c.id==='INV-0248'&&s.runs['RUN-1107-0841']?'RUN-1107-0841':'RUN-'+c.id);
    if(!s.runs[c.runId])s.runs[c.runId]=SenlyDomain.makeRun([c.runId,c.product+' · '+c.store+'库存异常处理','库存供应链',c.owner,'待处理','10:24','¥0.00']);
    const r=s.runs[c.runId];r.caseId=c.id;r.businessKey=c.id;return r;
  },
  syncCaseRun(c=this.case()){
    const r=this.ensureCaseRun(c),req=SenlyDomain.request(c);const states={pending:['待审核','待审批'],approved:['待处理','待原系统提交'],rejected:['待处理','已退回补充'],deferred:['已暂停','等待复核'],superseded:['待处理','参数变更待送审'],unknown:['运行中','提交结果未知'],accepted:['已完成','履约中'],partial:['已完成','部分签收'],completed:['已完成','业务已完成']};
    if(req&&states[req.status]){const [execution,business]=states[req.status];if(!SenlyDomain.terminal.has(r.runtime))r.runtime=execution;r.business=business;}
    r.events.push(...c.events.slice(r.caseEventCount||0).map(e=>SenlyDomain.clone(e)));r.caseEventCount=c.events.length;
    return r;
  },
  case(){const s=this.state();return s.cases[s.context.caseId]||Object.values(s.cases)[0];},
  run(){const s=this.state();return s.runs[s.context.runId]||Object.values(s.runs)[0];},
  setRun(id){const ctx=this.context();if(ctx.runId!==id){ctx.artifactId=null;ctx.callId=null;ctx.aggregate=null;ctx.handoffId=null;}ctx.runId=id;},
  actor(){return {employee:'李晓晴',developer:'赵诚',governance:'陈嘉宁'}[this.context().workbench]||'李晓晴';},
  allArtifacts(){return Object.values(this.state().runs).flatMap(r=>r.artifacts);},
  artifact(){return this.run().artifacts.find(a=>a.id===this.context().artifactId)||this.run().artifacts[0]||null;},
  allCalls(){return Object.values(this.state().runs).flatMap(r=>r.calls);},
  fulfillment(){const ctx=this.context();return this.state().fulfillments.find(f=>f.id===ctx.fulfillmentId)||Object.values(this.state().cases).map(c=>c.fulfillment).find(f=>f?.id===ctx.fulfillmentId)||this.case().fulfillment;},
  allFulfillments(){return [...this.state().fulfillments,...Object.values(this.state().cases).map(c=>c.fulfillment).filter(Boolean)];},
  desktopContext(){const c=this.case(),r=SenlyDomain.request(c),check=SenlyDomain.approvalCheck(c);return {caseId:c.id,requestId:r?.id||null,revision:r?.revision||null,product:c.product,productId:c.productId,store:c.store,storeId:c.storeId,unit:c.unit,quantity:c.proposal.quantity,amount:SenlyDomain.money(c.proposal.quantity*c.price),approvalId:check.approval?.id||null,approvalRevision:check.approval?.requestRevision||null,approvalValid:check.ok};},
  href(id){
    const ctx=this.context(),p=new URLSearchParams();
    if(/^I(0[3-9]|1[12678])$/.test(id))p.set('case',ctx.caseId);
    if(['I11','I12'].includes(id)&&ctx.fulfillmentId)p.set('fulfillment',ctx.fulfillmentId);
    if(/^R0[2-8]$/.test(id)||['W05','C13'].includes(id)||/^L(0[89]|1[0-8])$/.test(id))p.set('run',ctx.runId);
    if(id==='C13'&&ctx.handoffId)p.set('handoff',ctx.handoffId);
    if(id==='W13'&&ctx.artifactId)p.set('artifact',ctx.artifactId);
    if(id==='U04'&&ctx.callId)p.set('call',ctx.callId);
    if(id==='E02'&&ctx.report.store)p.set('store',ctx.report.store);
    const query=p.toString();return '#'+id+(query?'?'+query:'');
  },
  routeError(id){
    const inventory=/^I(0[3-9]|1[12678])$/.test(id),runtime=/^R0[2-8]$/.test(id)||id==='V04'||['W05','C13','W13','U04'].includes(id)||/^L(0[89]|1[0-8])$/.test(id);
    if(!inventory&&!runtime)return null;
    const params=new URLSearchParams(typeof location==='undefined'?'':location.hash.split('?')[1]||''),s=this.state(),ctx=this.context();
    const unavailable=(title,back,label,detail)=>`<div data-business-route-error>${head(title,link(back,label))}${panel('请重新选择对应记录','<p>'+esc(detail||'当前链接没有可用记录，请从列表打开对应对象。')+'</p>')}</div>`;
    const run=params.has('run')?s.runs[params.get('run')]:null,c=params.has('case')?s.cases[params.get('case')]:null;
    if(params.has('run')&&!run)return unavailable('运行记录不存在','R01','返回任务中心');
    if(params.has('case')&&!c)return unavailable('业务对象不存在','I01','返回库存异常');
    if(c&&run&&run.caseId&&run.caseId!==c.id)return unavailable('业务对象与任务不匹配','R01','返回任务中心','链接中的业务对象与 Run 不属于同一任务。');
    if(inventory&&run?.caseId&&!params.has('case'))ctx.caseId=run.caseId;
    if(params.has('artifact')){
      const artifact=this.allArtifacts().find(item=>item.id===params.get('artifact'));
      if(!artifact)return unavailable('成果记录不存在','W12','返回工作成果');
      if(run&&artifact.runId!==run.id)return unavailable('成果与任务不匹配','W12','返回工作成果','请从所属任务打开该成果。');
    }
    if(params.has('call')){
      const call=this.allCalls().find(item=>item.id===params.get('call'));
      if(!call)return unavailable('调用记录不存在','U01','返回使用统计');
      if(run&&call.runId!==run.id)return unavailable('调用与任务不匹配','U01','返回使用统计','请从所属任务打开该调用。');
    }
    if(params.has('fulfillment')){
      const fulfillment=this.allFulfillments().find(item=>item.id===params.get('fulfillment'));
      if(!fulfillment)return unavailable('履约记录不存在','I10','返回履约记录');
      if(c&&fulfillment.caseId&&fulfillment.caseId!==c.id)return unavailable('履约单与业务对象不匹配','I10','返回履约记录','请从履约记录打开对应业务对象。');
    }
    if(params.has('handoff')){
      const handoff=s.handoffs.find(item=>item.id===params.get('handoff'));
      if(!handoff)return unavailable('交接记录不存在','W05','返回工作交接');
      if(run&&handoff.runId!==run.id)return unavailable('交接与任务不匹配','W05','返回工作交接','请从所属任务打开该交接记录。');
    }
    return null;
  },
  parseRoute(hash){
    const [id,query='']=(hash||'#H01').replace(/^#/,'').split('?'),p=new URLSearchParams(query),ctx=this.context(),s=this.state();
    if(p.has('case')&&s.cases[p.get('case')]){if(ctx.caseId!==p.get('case'))ctx.fulfillmentId=null;ctx.caseId=p.get('case');}
    if(p.has('run')&&s.runs[p.get('run')])this.setRun(p.get('run'));
    if(p.has('artifact')){const a=this.allArtifacts().find(x=>x.id===p.get('artifact'));if(a){ctx.artifactId=a.id;ctx.runId=a.runId;}}
    if(p.has('call')){const c=this.allCalls().find(x=>x.id===p.get('call'));if(c){ctx.callId=c.id;ctx.runId=c.runId;ctx.aggregate=null;}}
    if(p.has('fulfillment')){const f=this.allFulfillments().find(x=>x.id===p.get('fulfillment'));if(f){ctx.fulfillmentId=f.id;ctx.caseId=f.caseId||ctx.caseId;}}
    if(p.has('handoff')){const h=s.handoffs.find(x=>x.id===p.get('handoff'));if(h){this.setRun(h.runId);ctx.handoffId=h.id;}}
    if(p.has('store'))ctx.report.store=p.get('store');
    return id||'H01';
  },
  selectRecord(target,row,source){
    const s=this.state(),ctx=s.context;
    if(target==='I03'&&s.cases[row[0]]){ctx.caseId=row[0];ctx.fulfillmentId=null;this.setRun(this.ensureCaseRun(s.cases[row[0]]).id);}
    if(target==='R02'){const id=row.find(v=>/^RUN-/.test(String(v)));if(id&&s.runs[id]){this.setRun(id);}}
    if(target==='R05'&&s.runs[row[1]])this.setRun(row[1]);
    if(target==='I11'){const f=this.allFulfillments().find(f=>f.id===row[0]);if(f){ctx.fulfillmentId=f.id;ctx.caseId=f.caseId;}}
    if(target==='W13'){const a=this.allArtifacts().find(a=>a.id===row[0]||a.title===row[0]);if(a){ctx.artifactId=a.id;ctx.runId=a.runId;}}
    if(target==='U04'){ctx.callId=null;ctx.aggregate={type:source==='U03'?'employee':'app',value:row[0]};}
    if(target==='E02')ctx.report.store=row[0];
    if(target==='O03')ctx.course=row[0];
    if(target==='K04'&&typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.selectCollection(row);
    if(target==='C13'){const h=s.handoffs.find(h=>h.id===row[0]);if(h){this.setRun(h.runId);ctx.handoffId=h.id;}}
    saved.selection[target]=row;persist();
  },
  objectKey(id){const selected=saved.selection[id];return `${id}:${selected?JSON.stringify(selected):'default'}`;},
  genericFields(id){return this.state().records?.[this.objectKey(id)]||(saved.selection[id]?{}:saved.forms[id])||{};},
  saveGeneric(id,fields){const s=this.state();s.records??={};const key=this.objectKey(id);s.records[key]={...s.records[key],...fields};},
  reviewDecision(fields){
    const value=String(fields.决定||fields.处理决定||'');if(!value)return null;
    if(/退回|拒绝|不通过|驳回/.test(value))return 'rejected';if(/暂缓|待补|稍后/.test(value))return 'deferred';return 'approved';
  },
  recordReview(id,fields){
    const decision=this.reviewDecision(fields);if(!decision)return null;
    const s=this.state(),key=this.objectKey(id);s.reviews[key]??=[];
    s.reviews[key].push({id:`REVIEW-${id}-${s.reviews[key].length+1}`,decision,fields:SenlyDomain.clone(fields),actor:this.actor(),at:new Date().toISOString()});
    persist();return decision;
  },
  dataset(id){
    if(['I01','I02'].includes(id)){const cases=Object.values(this.state().cases);return {headers:['商品','门店','异常类型','当前库存','安全库存','状态'],rows:cases.map(c=>[c.product,c.store,c.exception,c.available+' '+c.unit,c.safety+' '+c.unit,SenlyDomain.request(c)?this.requestLabel(SenlyDomain.request(c).status):'待处理']),raw:cases.map(c=>[c.id,c.product,c.store,c.exception,c.available+' '+c.unit,c.safety+' '+c.unit,c.owner,'待处理']),target:'I03'};} 
    if(['W01','R01'].includes(id)){const runs=Object.values(this.state().runs).filter(r=>id!=='W01'||r.owner===this.actor());return {headers:['任务','业务域','责任人','运行状态','更新时间','费用'],rows:runs.map(r=>[r.title,r.domain,r.owner,r.runtime,r.createdAt.slice(-5),r.metering==='待回执'?'待核对':`¥${r.cost.toFixed(2)}`]),raw:runs.map(r=>[r.id,r.title,r.domain,r.owner,r.runtime,r.createdAt.slice(-5),r.cost]),target:'R02'};}
    return null;
  },
  action(label,action,primary=false,extra=''){return `<button type="button" class="button${primary?' primary':''}" data-biz-action="${action}" ${extra}>${esc(label)}</button>`;},
  field(label,name,value='',type='text',extra=''){return `<label class="field">${esc(label)}<input name="${name}" type="${type}" value="${esc(value)}" ${extra}></label>`;},
  select(label,name,options,value){return `<label class="field">${esc(label)}<select name="${name}">${options.map(x=>{const [v,t]=Array.isArray(x)?x:[x,x];return `<option value="${esc(v)}" ${value===v?'selected':''}>${esc(t)}</option>`;}).join('')}</select></label>`;},
  reason(label='处理依据',value=''){return `<label class="field full">${label}<textarea name="reason" rows="3" required placeholder="填写核对结果、资料来源或需补充的事项">${esc(value)}</textarea></label>`;},
  form(id,body,button,extra=''){return `<form id="${id}" data-contract-form><div class="form-grid">${body}</div><div class="form-actions">${extra}<button type="submit" class="button primary">${button}</button></div></form>`;},
  events(events){return events?.length?`<ol class="timeline">${events.slice().reverse().map((e,i)=>`<li><span class="timeline-dot">${events.length-i}</span><div><div class="timeline-title"><strong>${esc(e.name)}</strong><time>${esc(e.at.replace('T',' ').slice(0,19))}</time></div><p>${esc(e.detail)}</p><small class="caption">${esc(e.id)}</small></div></li>`).join('')}</ol>`:'<div class="empty"><p>当前记录暂无处理事件。</p></div>';},
  stateStrip(r=this.run()){return `<div class="state-strip" aria-label="任务四项状态">${[`执行：${r.runtime}`,`业务：${r.business}`,`计量：${r.metering}`,`审计：${r.audit}`].map(pill).join('')}${link('R08','核查状态','text-button')}</div>`;},
  objectBar(c){return `<section class="panel panel-pad object-context"><div><span class="caption">${esc(c.id)} · ${esc(c.productId)}</span><h2>${esc(c.product)} <span class="caption">${esc(c.unit)}</span></h2><p>${esc(c.store)} · ${esc(c.batch)}</p></div><div>${pill(c.exception)}<p class="caption">${esc(c.sourceVersion)}</p></div></section>`;},
  flowSteps(id){const items=[['I03','异常'],['I04','建议'],['I05','申请'],['I06','审批'],['I07','提交'],['I08','回执'],['I11','履约']];return `<nav class="contract-steps" aria-label="业务处理步骤">${items.map(([page,name],i)=>link(page,`${i+1} ${name}`,`button ${page===id?'selected':''}`)).join('')}</nav>`;},
  approvalHistory(c){return c.approvals.length?`<div class="table-wrap"><table><thead><tr><th>审批记录</th><th>申请版本</th><th>决定</th><th>批准参数快照</th><th>依据</th></tr></thead><tbody>${c.approvals.slice().reverse().map(a=>`<tr><td>${esc(a.id)}<small class="caption block">${esc(a.actor)}</small></td><td>${esc(a.requestId)}</td><td>${pill({approve:'已批准',reject:'已退回',defer:'已暂缓'}[a.decision])}</td><td>${a.payload.quantity} ${esc(a.payload.unit)} / ¥${a.payload.amount.toFixed(2)}</td><td>${esc(a.reason)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="caption">尚无审批决定。</p>';},
  inventoryPage(id){
    const c=this.case(),r=SenlyDomain.request(c),check=SenlyDomain.approvalCheck(c),proposal=c.proposal;this.setRun(this.ensureCaseRun(c).id);
    const base=head(active.name,link('I01','返回异常列表'))+this.objectBar(c)+this.flowSteps(id);
    const brief=()=>facts({业务对象:c.id,商品:`${c.product} / ${c.productId}`,门店:c.store,批次:c.batch,单位:c.unit,建议版本:`v${proposal.version}`,来源版本:c.sourceVersion});
    if(id==='I03')return base+`<div class="grid-two section-space">${panel('库存异常',facts({当前库存:`${c.available} ${c.unit}`,安全库存:`${c.safety} ${c.unit}`,异常类型:c.exception,责任人:c.owner,数据来源:c.source,数据时点:c.sourceAt.replace('T',' ').slice(0,19)}))}${panel('处置建议',`<h2 class="metric-number">${proposal.quantity?proposal.quantity+' '+esc(c.unit):'待人工核查'}</h2><p>${esc(proposal.reason)}</p><p class="caption">建议仅供复核；批准参数与原系统回执分别记录。</p>${link('I04','复核处置建议','button primary')}`)}</div>`;
    if(['I04','I17'].includes(id)){const forecasting=id==='I17';const inTransit=c.product==='维生素C片'?4:0,demand=c.safety+inTransit;
      return base+`<div class="configuration section-space"><section>${panel(forecasting?'补货方案复核':'建议复核',brief()+this.form('biz-proposal',this.field('建议数量（'+c.unit+'）','quantity',proposal.quantity||1,'number','min="1" step="1" required')+this.reason('调整依据',proposal.reason),'保存建议版本',link('I05','查看当前申请')))}</section><aside>${panel('计算依据',facts(forecasting?{预测需求:`${demand} ${c.unit}`,可用库存:`${c.available} ${c.unit}`,在途可用:`${inTransit} ${c.unit}`,计算:`${demand} − ${c.available} − ${inTransit} = ${Math.max(0,c.safety-c.available)} ${c.unit}`,约束:'包装整数、预算、供应能力需逐项复核',预测版本:'FORECAST-DEMO-v1.1'}:{目标库存:`${c.safety} ${c.unit}`,当前可用:`${c.available} ${c.unit}`,计算:`max(0, ${c.safety} − ${c.available})`,单价:`¥${c.price.toFixed(2)} / ${c.unit}`,预计金额:`¥${SenlyDomain.money(proposal.quantity*c.price).toFixed(2)}`}))}${panel('审批影响',`<p>${r?.status==='superseded'?'当前参数已变化，历史审批不能用于提交。':'调整数量会生成新建议版本，原审批保留为历史记录。'}</p>${link('I06','查看审批记录')}`)}</aside></div>`;}
    if(id==='I05')return base+`<div class="configuration section-space">${panel('提交申请',brief()+facts({申请数量:`${proposal.quantity} ${c.unit}`,申请金额:`¥${(proposal.quantity*c.price).toFixed(2)}`,业务责任人:c.owner,当前申请:r?.id||'尚未送审',当前状态:r?this.requestLabel(r.status):'草稿'})+this.form('biz-create-request','<p class="field full">提交后锁定本次商品、门店、批次、数量与来源版本。修改任何参数需要重新审批。</p>','提交当前版本复核'))}${panel('历史与责任',this.approvalHistory(c))}</div>`;
    if(id==='I06')return base+`<div class="review-layout section-space"><section>${panel('当前申请',brief()+facts({申请编号:r?.id||'尚未送审',申请版本:r?.revision||'—',申请人:r?.createdBy||'—',数量:r?`${r.payload.quantity} ${r.payload.unit}`:'—',金额:r?`¥${r.payload.amount.toFixed(2)}`:'—',状态:r?this.requestLabel(r.status):'草稿'}))}${panel('历史审批 · 参数不可回写',this.approvalHistory(c))}</section><section>${panel('审批处理',r&&['pending','deferred'].includes(r.status)?this.form('biz-approval',facts({当前复核人:this.actor(),当前视图:this.context().workbench==='governance'?'治理工作台':'请切换治理工作台进行独立复核'})+this.select('处理决定','decision',[['approve','同意当前申请'],['reject','退回补充材料'],['defer','暂缓处理']],'approve')+this.reason(),'保存审批决定'):`<p>${r?.status==='approved'?'当前版本已批准，可进入提交前核验。':r?.status==='rejected'?'申请已退回，请调整建议并重新送审。':r?.status==='superseded'?'当前建议与原申请不一致，请提交新申请版本。':r?'本次申请已进入后续处理。':'尚无待审核申请，请先提交申请。'}</p>${link(r?.status==='approved'?'I07':r?'I04':'I05',r?.status==='approved'?'提交前核验':'返回处理','button primary')}`)}</section></div>`;
    if(id==='I07')return base+`<div class="configuration section-space">${panel('提交前核验',`<div class="contract-checks">${check.checks.map(([name,ok,detail])=>`<div><strong>${esc(name)}</strong>${pill(ok?'通过':'待处理')}<p>${esc(detail)}</p></div>`).join('')}</div>`)}${panel('原系统提交',facts({请求编号:r?.id||'尚未创建',幂等标识:r?.idempotencyKey||'—',已提交次数:r?.writeAttempts||0})+(check.ok?this.form('biz-submit',this.select('回执场景','response',[['accepted','原系统已接收'],['unknown','等待确认，结果未知'],['rejected','原系统拒绝']],'accepted'),'确认提交'):r?.status==='unknown'?`${link('I08','查询原请求回执','button primary')}`:`<p>核验通过后才能提交。</p>${link('I06','处理审批','button primary')}`))}</div>`;
    if(['I08','I09'].includes(id))return base+`<div class="grid-two section-space">${panel('请求与业务回执',facts({请求编号:r?.id||'尚未提交',请求状态:r?this.requestLabel(r.status):'草稿',幂等标识:r?.idempotencyKey||'—',提交次数:r?.writeAttempts||0,原系统回执:r?.receipt?.id||'待回执',原业务单据:r?.receipt?.businessId||'尚无确认单据',业务状态:c.fulfillment?.status||'未进入履约'})+(r?.status==='unknown'?this.form('biz-query-receipt',this.select('查询回执','response',[['accepted','查询到已接收'],['unknown','仍未返回明确结果'],['rejected','查询到原系统拒绝']],'accepted'),'查询原请求'):c.fulfillment?link('I11','查看履约进度','button primary'):link('I07','返回提交前核验')))}${panel('完整事件链',this.events(c.events))}</div>`;
    if(['I11','I12'].includes(id))return this.fulfillmentPage(id);
    if(id==='I16')return base+panel('预测与约束',facts({商品:c.product,门店:c.store,单位:c.unit,库存时点:c.sourceAt,预测周期:'未来 7 天',预测服务:'销量预测服务 · 待企业验证',来源版本:c.sourceVersion})+this.form('biz-forecast',this.field('预算（元）','budget',Math.max(2000,proposal.quantity*c.price),'number','min="1" required')+this.select('交期','leadTime',['2 天','3 天','7 天'],'2 天'),'查看方案复核'));
    if(id==='I18')return base+panel('业务效果跟踪',facts({关联申请:r?.id||'尚未创建',履约单据:c.fulfillment?.id||'尚未确认',履约状态:c.fulfillment?.status||'未进入履约',效果状态:'待完整观察周期与业务核对',验证周期:'签收后 7 天',核对指标:'缺货率、库存周转、履约差异、完整费用',费用口径:'模型、检索、人工复核与履约费用分别归集'})+link('I11','查看原单履约'));
    return null;
  },
  requestLabel(s){return {pending:'待审批',approved:'已批准',rejected:'已退回',deferred:'已暂缓',superseded:'参数变更，需重新审批',unknown:'结果未知',accepted:'原系统已接收',partial:'部分履约',completed:'业务已完成',cancelled:'已取消'}[s]||s;},
  fulfillmentPage(id){
    const f=this.fulfillment();if(!f)return head(active.name)+panel('履约记录','<p>当前业务尚未获得原系统单据。</p>'+link('I08','核查提交回执'));
    const data={履约单号:f.id,原请求:f.requestId,商品:`${f.product} / ${f.productId}`,门店:f.store,批次:f.batch,申请数量:`${f.ordered} ${f.unit}`,发运数量:`${f.shipped} ${f.unit}`,实收数量:`${f.received} ${f.unit}`,业务状态:f.status};
    return head(active.name,link('I10','履约列表'))+`<div class="grid-two">${panel('原业务单据',facts(data))}${panel(id==='I12'?'签收与差异处理':'履约结果',id==='I12'?this.form('biz-fulfillment',this.field('本次累计实收（'+f.unit+'）','received',f.received,'number',`min="0" max="${f.ordered}" step="1" required`)+this.reason('签收或差异依据',f.differences?.at(-1)?.reason||''),'保存收货核对'):facts({差异数量:`${f.ordered-f.received} ${f.unit}`,差异记录:f.differences?.length||0,处理依据:f.differences?.at(-1)?.reason||'等待门店核对'})+link('I12','记录签收或差异','button primary'))}</div>`;
  },
  runPage(id){
    const r=this.run();const actions=link('R01','返回任务列表')+link('R03','处理任务');
    const base=head(r.title,actions)+this.stateStrip(r)+`<div class="object-line"><strong>${esc(r.id)}</strong><span>${esc(r.app)} ${esc(r.appVersion)} · ${esc(r.owner)}</span>${r.parentRun?`<span>继续自 ${esc(r.parentRun)}</span>`:''}</div>`;
    const fields={任务编号:r.id,业务标识:r.businessKey,应用:r.app,应用版本:r.appVersion,责任人:r.owner,运行状态:r.runtime,业务状态:r.business,计量状态:r.metering,审计状态:r.audit};
    if(['R02','R08'].includes(id))return base+`<div class="grid-two section-space">${panel(id==='R08'?'四项状态依据':'任务信息',facts(fields)+`<p class="caption">业务接收、费用回执和审计证据分别确认，不随模型执行自动完成。</p>`)}${panel('关联成果',r.artifacts.length?r.artifacts.map(a=>`<div class="insight-row"><span class="icon-tile">${icon('file-text')}</span><div><h3>${esc(a.title)}</h3><p>${esc(a.id)} · ${esc(a.version)} · ${esc(a.status)}</p>${this.action('查看当前成果','artifact',false,`data-id="${a.id}"`)}</div></div>`).join(''):'<p>当前任务尚未生成可交付成果。</p>')}</div><div class="grid-two section-space">${panel('处理进度',this.events(r.events))}${panel('关联记录',`${link('R05','查看调用与 Trace')}${link('R07','查看审计证据')}${link('W05','转交当前任务')}${link('L10','核对业务结果')}`)}</div>`;
    if(['R03','R04'].includes(id))return base+`<div class="configuration section-space">${panel('任务处理',facts(fields)+this.form('biz-run-action',this.select('处理方式','operation',SenlyDomain.terminal.has(r.runtime)?[['continue','创建关联新任务，保留原终态']]:[['continue','从当前检查点继续'],['cancel','取消后续执行']],'continue')+this.reason(),'确认处理'))}${panel('恢复规则',`<p>${SenlyDomain.terminal.has(r.runtime)?'当前任务已经结束，原状态与产物保持不变。继续处理会创建关联的新任务。':'恢复等待中的任务会沿用原 Run 和检查点。已发生的外部效果需先查询确认。'}</p><p class="caption">业务标识：${esc(r.businessKey)}</p>${link('L17','核查未知提交结果')}`)}</div>`;
    if(['R05','R06'].includes(id))return base+`<div class="grid-two section-space">${panel('当前任务时间线',this.events(r.events))}${panel('调用与费用',r.calls.length?r.calls.map(c=>`<div class="insight-row"><div><h3>${esc(c.id)}</h3><p>${esc(c.app)} · ${esc(c.nativeUnit)} · ${c.confirmed?'¥'+c.amount.toFixed(2):'等待计量回执'}</p>${this.action('查看该次调用','call',false,`data-id="${c.id}"`)}</div></div>`).join(''):'<p>尚无调用记录。</p>')}</div>`;
    if(id==='R07')return base+panel('审计事件',this.events(r.events)+facts({业务标识:r.businessKey,运行版本:r.appVersion,成果版本:r.artifacts.map(a=>`${a.id} ${a.version}`).join('；')||'尚无成果',审计状态:r.audit}));
    return null;
  },
  artifactPage(id){
    if(id==='W12'){const items=this.allArtifacts();return head('成果文件')+metrics([['全部成果',String(items.length)],['待接收',String(items.filter(a=>a.status==='待接收').length)],['已接收',String(items.filter(a=>a.status==='已接收').length)]])+`<div class="panel section-space">${table(['成果名称','版本','来源任务','责任人','交付状态'],items.map(a=>[a.title,a.version,a.runId,a.owner,a.status]),'W13',items.map(a=>[a.id,a.title,a.runId,a.version,a.status]))}</div>`;}
    const a=this.artifact();if(!a)return head('成果文件')+panel('尚无交付成果','<p>当前任务仍在处理中。</p>'+link('R02','返回任务'));
    return head(a.title,`${link('R02','来源任务')}${this.action('Markdown 工作空间','open-artifact')}`)+`<div class="configuration">${panel('成果正文',`<article class="document-paper">${typeof SenlyEditors!=='undefined'?SenlyEditors.renderMarkdown(a.body):`<pre>${esc(a.body)}</pre>`}</article>`)}${panel('交付与版本',facts({成果编号:a.id,来源任务:a.runId,版本:a.version,责任人:a.owner,交付状态:a.status})+this.form('biz-artifact-accept','<p class="field full">核对当前成果版本后确认接收。编辑形成独立草稿，原交付版本保留。</p>','确认接收当前成果'))}</div>`;
  },
  openArtifact(){
    const a=this.artifact();if(!a)throw new Error('当前任务尚无成果');
    const id=`artifact-${a.id}-${a.version}`,k=KnowledgeStudio.state();
    if(!k.notes.some(n=>n.id===id))k.notes.push({id,title:a.title,folder:'工作文档',tags:'任务成果',body:a.body,owner:a.owner,version:a.version,artifactId:a.id,sourceRun:a.runId,scope:this.context().workspace});
    SenlyKnowledgeV2.selectDocument(id);persist();go('K11');
  },
  handoffPage(id){
    const s=this.state(),r=this.run(),h=s.handoffs.find(x=>x.id===s.context.handoffId);
    if(id==='W05')return head('转交当前任务',link('R02','查看来源任务'))+`<div class="configuration">${panel('工作交接',facts({来源任务:r.id,工作事项:r.title,当前状态:r.runtime,已完成内容:r.events.at(-1)?.detail||'尚未执行',成果:r.artifacts.map(a=>a.id).join('、')||'尚无成果'})+this.form('biz-handoff',this.select('接收岗位','recipient',['数据管理 · 赵诚','库存供应链 · 陈嘉宁','客户服务 · 刘欣','药事服务 · 王静'],r.domain==='客户服务'?'客户服务 · 刘欣':'数据管理 · 赵诚')+this.reason('需要接收人处理的事项'),'创建交接事项'))}${panel('交接边界','<p>交接包含当前任务、业务标识、已完成步骤与成果版本。接收人确认后进入处理；权限与敏感材料按原授权核查。</p>')}</div>`;
    return head('事项处理记录',link('W05','新建交接'))+(h?`<div class="grid-two">${panel(h.title,facts({交接编号:h.id,来源任务:h.runId,业务标识:h.businessKey,发起人:h.sender,接收岗位:h.recipient,交接内容:h.reason,处理状态:h.status,处理结果:h.resolution||'待接收人处理'}))}${panel('接收与回执',h.status==='待接收'?this.action('确认接收此事项','accept-handoff',true):h.status==='处理中'?this.form('biz-resolve-handoff',this.reason('处理结果与证据'),'完成交接事项'):'<p>当前事项已完成，来源任务和交接证据保留。</p>')}</div>`:panel('尚无当前交接事项','<p>从任务详情创建交接后，这里将展示同一事项的接收人与处理回执。</p>'+link('W05','转交当前任务')))+panel('交接列表',s.handoffs.length?s.handoffs.map(h=>`<div class="insight-row"><div><h3>${esc(h.id)} · ${esc(h.title)}</h3><p>${esc(h.recipient)} · ${esc(h.status)}</p>${this.action('查看事项','handoff',false,`data-id="${h.id}"`)}</div></div>`).join(''):'<p>暂无交接记录。</p>');
  },
  billingPage(id){
    const calls=this.allCalls(),confirmed=calls.filter(c=>c.confirmed),total=confirmed.reduce((s,c)=>s+c.amount,0),pending=calls.length-confirmed.length;
    if(id==='U04'){
      const ctx=this.context(),call=calls.find(c=>c.id===ctx.callId);
      if(call)return head('调用费用明细',this.action('返回费用汇总','billing-back'))+`<div class="grid-two">${panel(call.id,facts({调用编号:call.id,来源任务:call.runId,应用:`${call.app} ${call.appVersion}`,员工:`${call.employee} / ${call.employeeId}`,发生时组织:call.orgAtCall,发生时成本中心:call.costCenter,计量状态:call.confirmed?'已确认':'待供应商回执',币种:call.currency,确认费用:call.confirmed?`¥${call.amount.toFixed(2)}`:'未知，不计为零',估算费用:`¥${call.estimatedAmount.toFixed(2)}`,价格版本:call.priceVersion,计量回执:call.providerReceipt||'待回执'}))}${panel('原生用量',facts({输入Token:call.inputTokens,其中缓存读取:call.cacheReadTokens,输出Token:call.outputTokens,原生单位:call.nativeUnit,原生用量:call.nativeQuantity,费用口径:'以确认回执为准；缓存包含于输入，不重复相加'})+link('R02','查看本次 Run'))}</div>`;
      const ag=ctx.aggregate,rows=ag?calls.filter(c=>ag.type==='employee'?c.employee===ag.value:c.app===ag.value):calls;
      return head(ag?ag.value+' · 调用列表':'调用列表',link('U02','应用汇总'))+`<p class="caption">选择具体调用后查看费用、计量与发生时身份快照。</p><div class="panel">${this.callTable(rows)}</div>`;
    }
    const isEmployee=id==='U03',groups={};calls.forEach(c=>{const k=isEmployee?c.employee:c.app;groups[k]??={key:k,count:0,confirmed:0,pending:0,input:0,output:0,cached:0,amount:0};const g=groups[k];g.count++;g.input+=c.inputTokens;g.output+=c.outputTokens;g.cached+=c.cacheReadTokens;if(c.confirmed){g.confirmed++;g.amount+=c.amount;}else g.pending++;});
    return head(id==='U01'?'Token 与成本':isEmployee?'员工费用汇总':'应用费用汇总',`${link('U02','按应用')}${link('U03','按员工')}${link('U06','对账记录')}`)+metrics([['确认费用',`¥${total.toFixed(2)}`],['调用数量',String(calls.length)],['待回执',String(pending)],['调整记录',String(this.state().adjustments.length)]])+`<p class="caption section-space">2026-11-07 · 广东运营中心 · CNY · 确认费用与估算费用分别显示。原始计量记录保留。</p><div class="panel">${table(isEmployee?['员工','发生时组织','成本中心','调用数','确认费用','待回执']:['应用','输入 Token','输出 Token','缓存读取（输入内）','确认费用','待回执'],Object.values(groups).map(g=>isEmployee?[g.key,'广东运营中心','GD-OPS-01',g.count,'¥'+g.amount.toFixed(2),g.pending]:[g.key,g.input,g.output,g.cached,'¥'+g.amount.toFixed(2),g.pending]),'U04')}</div>`;
  },
  callTable(rows){return `<div class="table-wrap"><table><thead><tr><th>调用</th><th>应用 / 员工</th><th>来源任务</th><th>用量</th><th>确认费用</th><th>操作</th></tr></thead><tbody>${rows.map(c=>`<tr><td>${esc(c.id)}</td><td>${esc(c.app)}<small class="caption block">${esc(c.employee)}</small></td><td>${esc(c.runId)}</td><td>${c.nativeQuantity} ${esc(c.nativeUnit)}</td><td>${c.confirmed?'¥'+c.amount.toFixed(2):pill('待回执')}</td><td>${this.action('明细','call',false,`data-id="${c.id}"`)}</td></tr>`).join('')}</tbody></table></div>`;},
  metricRecords(){const stores=['广州天河体育西店','广州越秀中山店','佛山禅城祖庙店','东莞南城鸿福店'],sales=[86420,74680,62180,58460],orders=[1100,1032,911,768];return stores.flatMap((store,i)=>Array.from({length:14},(_,d)=>({store,group:i<2?'广州天河运营组':'广东其他门店',date:`2026-${d<7?'10':'11'}-${String(d<7?25+d:d-6).padStart(2,'0')}`,sales:Math.round(sales[i]*(0.88+d*0.009230769)),orders:Math.round(orders[i]*(0.88+d*0.009230769)),source:'ERP 销售结算',sourceVersion:'ERP-SALES-20261107-1025',watermark:'2026-11-07 10:25:00'})));},
  metricQuery(){const q=this.context().report;return this.metricRecords().filter(r=>r.date>=q.from&&r.date<=q.to&&(q.scope==='广东运营中心'||r.group===q.scope)&&(!q.store||r.store===q.store));},
  metricsPage(id){
    const q=this.context().report,rows=this.metricQuery(),sum=k=>rows.reduce((n,r)=>n+r[k],0),sales=sum('sales'),orders=sum('orders');
    if(id==='E02')return head((q.store||q.scope)+' · 净销售额',link('E01','返回经营分析'))+metrics([['净销售额','¥'+sales.toLocaleString('zh-CN')],['成交订单',orders.toLocaleString('zh-CN')],['客单价',orders?'¥'+(sales/orders).toFixed(2):'—']])+`<div class="grid-two section-space">${panel('查询口径',facts({指标:'net_sales v1.6',公式:'销售实收金额 − 已完成退款金额',单位:'CNY',组织:q.scope,门店:q.store||'全部',开始日期:q.from,结束日期:q.to,源数据时点:'2026-11-07 10:25:00',查询时间:q.queriedAt||'尚未刷新',源记录数:rows.length}))}${panel('数据依据',rows.length?`<div class="table-wrap"><table><thead><tr><th>日期</th><th>门店</th><th>净销售额</th><th>订单</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${r.date}</td><td>${esc(r.store)}</td><td>¥${r.sales.toLocaleString('zh-CN')}</td><td>${r.orders}</td></tr>`).join('')}</tbody></table></div>`:'<p>所选范围暂无来源记录；未用其他时间段数据填充。</p>')}</div>`;
    const grouped={};rows.forEach(r=>{grouped[r.store]??={sales:0,orders:0};grouped[r.store].sales+=r.sales;grouped[r.store].orders+=r.orders;});
    return head('经营分析',`${this.action('查询指标','query-metrics',true)}${btn('导出报告','export')}`)+`<form id="biz-metrics-query" data-contract-form class="query-bar">${this.select('组织','scope',['广东运营中心','广州天河运营组'],q.scope)}${this.select('门店','store',[['','全部门店'],...this.metricRecords().map(r=>r.store).filter((v,i,a)=>a.indexOf(v)===i)],q.store||'')}${this.field('开始日期','from',q.from,'date','required')}${this.field('结束日期','to',q.to,'date','required')}</form>`+metrics([['净销售额','¥'+sales.toLocaleString('zh-CN')],['成交订单',orders.toLocaleString('zh-CN')],['客单价',orders?'¥'+(sales/orders).toFixed(2):'—'],['来源记录',String(rows.length)]])+`<p class="caption section-space">源数据时点 2026-11-07 10:25:00 · ${q.queriedAt?'查询于 '+esc(q.queriedAt):'当前为已保存查询'} · ${esc(q.from)} 至 ${esc(q.to)}</p><div class="panel">${rows.length?table(['门店','净销售额','订单','客单价','来源版本'],Object.entries(grouped).map(([name,v])=>[name,'¥'+v.sales.toLocaleString('zh-CN'),v.orders,'¥'+(v.sales/v.orders).toFixed(2),'ERP-SALES-20261107-1025']),'E02'):'<div class="empty"><h3>该范围暂无数据</h3><p>修改日期或门店后重新查询。</p></div>'}</div>`;
  },
  cohortPage(id){const s=this.state(),a=SenlyDomain.cohortSummary(s.cohort);const percentage=x=>x===null?'—':(x*100).toFixed(1)+'%';
    if(id==='B16'){const filter=s.cohortFilter||'全部',rows=s.cohort.filter(r=>filter==='全部'||r.status===filter),page=Math.max(1,s.cohortPage||1),size=20;return head('业务结果与证据',link('B15','效果汇总'))+`<div class="query-bar">${this.select('业务状态','cohort-filter',['全部','质量通过','质量待改进','业务待完成','执行失败','已取消','人工处理'],filter)}<span>固定同期范围：${a.eligible} 项 · 当前 ${rows.length} 项</span></div><div class="panel"><div class="table-wrap"><table><thead><tr><th>业务任务</th><th>AI 参与</th><th>采用</th><th>业务完成</th><th>质量验收</th><th>证据</th></tr></thead><tbody>${rows.slice((page-1)*size,page*size).map(r=>`<tr><td>${r.id}</td><td>${r.ai?'是':'否'}</td><td>${r.adopted?'已采用':'未采用'}</td><td>${r.completed?'已完成':esc(r.status)}</td><td>${r.qualityAccepted?'通过':'待确认 / 未通过'}</td><td>${this.action('查看口径与记录','cohort-evidence',false,`data-id="${r.id}"`)}</td></tr>`).join('')}</tbody></table></div><div class="table-footer"><span>第 ${page} / ${Math.max(1,Math.ceil(rows.length/size))} 页</span><div>${this.action('上一页','cohort-prev',false,page===1?'disabled':'')}${this.action('下一页','cohort-next',false,page*size>=rows.length?'disabled':'')}</div></div></div>`;}
    return head('业务效果跟踪',link('B16','查看任务证据','button primary'))+metrics([['业务达成率',percentage(a.northStar),'质量通过 / 全部适用任务'],['AI 采用率',percentage(a.adoption),'已采用 / AI 任务'],['业务完成',String(a.completed)],['完整分母',String(a.eligible)]])+`<div class="grid-two section-space">${panel('同一批业务任务',`<div class="contract-funnel">${[['符合范围',a.eligible],['AI 参与',a.ai],['业务采用',a.adopted],['业务完成',a.completed],['质量通过',a.quality]].map(([name,n])=>`<div><span>${name}</span><progress max="${a.eligible}" value="${n}"></progress><strong>${n.toLocaleString('zh-CN')}</strong></div>`).join('')}</div><p class="caption">2026-11-01 至 2026-11-07 · 广东 128 家门店 · 失败、取消与人工处理保留在分母中。</p>`)}${panel('计量与归因',facts({采用率公式:'1,024 ÷ 1,186 = 86.3%',业务达成率公式:`${a.quality} ÷ ${a.eligible} = ${percentage(a.northStar)}`,口径版本:'VALUE-202611-v1',完整费用:'模型 + 检索 + 人工复核 + 返工 + 运行维护',对照方式:'同一范围 / 同期对照，缺少证据时不推断收益',业务确认:'每项结果关联业务任务与质量记录'})+link('U01','费用与回执'))}</div>`;
  },
  trainingPage(id){
    const s=this.state(),course=this.context().course||'门店开闭店操作',quiz=SenlyDomain.quizFor(course),attempt=s.attempts.filter(a=>a.course===course).at(-1);
    if(!quiz)return head('岗位考核')+panel(course,'<p>当前课程尚未关联已审核题库，暂不评分。</p>'+link('O03','返回当前课程'));
    if(id==='O04')return head('岗位考核',link('O03','返回课程'))+`<div class="configuration">${panel(course,this.form('biz-exam',facts({课程:course,考核版本:'v2.1',题目:quiz.question})+this.select('选择答案','answer',[['','请选择答案'],...quiz.options],'')+this.field('答题依据','evidence',quiz.evidence,'text','readonly'),'提交答卷'))}${panel('考核记录',`<p>按当前答案评分，未通过时进入复训。每次提交保留独立答卷与题库版本。</p><p>已完成 ${s.attempts.filter(a=>a.course===course).length} 次作答。</p>${attempt?link('O05','查看最近答卷'):''}`)}</div>`;
    if(!attempt)return head('考核结果')+panel('尚未提交答卷','<p>完成当前课程考核后，将显示本次得分与复训建议。</p>'+link('O04','开始考核','button primary'));
    return head('考核结果',link('O04',attempt.passed?'再次练习':'复训后重试'))+metrics([['本次得分',`${attempt.score} / 100`],['结果',attempt.status],['作答次数',String(attempt.attempt)]])+`<div class="grid-two section-space">${panel('答卷与依据',facts({答卷编号:attempt.id,课程:attempt.course,题库版本:attempt.quizVersion,作答答案:attempt.answer,正确答案:attempt.correctAnswer,评分依据:attempt.evidence,提交时间:attempt.at}))}${panel('学习建议',`<p>${attempt.passed?'本题已通过。课程整体完成仍需满足章节学习与其他考核条件。':'请回看本题引用的课程章节，核对责任、授权或业务处理依据，再重新作答。'}</p>${link('O03','回看课程内容')}`)}</div>`;
  },
  recoveryPage(id){
    const s=this.state(),r=this.run(),c=r.caseId?s.cases[r.caseId]:null,req=c?SenlyDomain.request(c):null,meta=RECOVERY_STATES[id],savedRecord=s.recovery.filter(x=>x.page===id&&x.runId===r.id&&x.caseId===(c?.id||null)).at(-1);
    const title=meta?.[0]||active.name;
    const text={L08:'申请访问不会自动扩展当前权限。处理结果返回后继续原任务。',L09:'保留本地草稿和已发布版本，先核对冲突，再在编辑器完成合并。',L10:'核对原系统与接收人记录，单独确认业务结果。',L11:'离线期间仅保留处理草稿，重新连接后核查原请求状态。',L12:'保留已签收部分，对未完成部分记录差异。',L13:'取消后续执行，已发生的原系统效果需继续核对。',L14:'补充引用进入待核验状态，不能直接视为完整审计证据。',L15:'从原检查点恢复；终态任务创建关联的新 Run。',L16:'索引就绪后才能用于检索，发布资料不会自动重建旧分段。',L17:'结果未知时只查询原请求，避免再次发起写入。',L18:'用业务幂等标识查询已有请求，不生成第二笔申请。'}[id];
    const button={L08:'登记访问申请',L09:'保留草稿并回到编辑',L10:'确认业务接收',L11:'保存离线处理草稿',L12:'前往原单差异处理',L13:'取消后续执行',L14:'登记待核验证据',L15:'恢复或创建关联任务',L16:'查看知识索引版本',L17:'查询原请求回执',L18:'核查重复请求'}[id];
    return head(title,link('R02','返回当前任务'))+`<div class="recovery-layout"><section class="panel panel-pad"><h2>${esc(title)}</h2><p>${esc(text)}</p>${facts({来源任务:r.id,业务标识:r.businessKey,业务对象:c?.id||r.businessKey,当前申请:req?.id||'尚未创建',申请状态:req?this.requestLabel(req.status):'无提交',建议版本:c?'v'+c.proposal.version:'不适用',幂等标识:req?.idempotencyKey||'尚未创建'})}${this.form('biz-recovery',`<input type="hidden" name="page" value="${id}">`+this.reason('处理依据',savedRecord?.reason||''),button)}${savedRecord?`<div class="saved-status" role="status">${esc(savedRecord.result)}</div>`:''}</section><aside>${panel('任务当前状态',facts({执行:r.runtime,业务:r.business,计量:r.metering,审计:r.audit}))}${panel('关联证据',`${link('R07','任务审计记录')}${link('I08','原请求回执')}${link('I11','履约与差异')}`)}</aside></div>`;
  },
  render(id){
    const routeError=this.routeError(id);if(routeError)return routeError;
    if(/^I(0[3-9]|1[12678])$/.test(id))return this.inventoryPage(id);
    if(id==='I10')return head('履约记录')+`<div class="panel">${table(['履约单号','商品','接收门店','发运 / 实收','状态'],this.allFulfillments().map(f=>[f.id,f.product,f.store,`${f.shipped} / ${f.received} ${f.unit}`,f.status]),'I11')}</div>`;
    if(/^R0[2-8]$/.test(id))return this.runPage(id);
    if(id==='R01'){const runs=Object.values(this.state().runs),completed=runs.filter(r=>r.runtime==='已完成').length;return head('任务中心')+metrics([['全部任务',String(runs.length)],['执行完成',String(completed)],['业务完成',String(runs.filter(r=>r.business==='业务已完成').length)],['执行完成率',runs.length?(completed/runs.length*100).toFixed(1)+'%':'—']])+toolbar('R01')+`<div id="record-results">${records('R01')}</div>`;}
    if(['W12','W13'].includes(id))return this.artifactPage(id);
    if(['W05','C13'].includes(id))return this.handoffPage(id);
    if(['U01','U02','U03','U04'].includes(id))return this.billingPage(id);
    if(['E01','E02'].includes(id))return this.metricsPage(id);
    if(['B15','B16'].includes(id))return this.cohortPage(id);
    if(['O04','O05'].includes(id))return this.trainingPage(id);
    if(/^L(0[89]|1[0-8])$/.test(id))return this.recoveryPage(id);
    return null;
  },
  mount(id){
    if(content.querySelector('[data-business-route-error]'))return;
    const ctx=this.context(),workbench=document.querySelector('#workbench-view');if(workbench)workbench.value=ctx.workbench;
    const role=document.querySelector('#context-role');if(role)role.textContent={employee:'业务工作台',developer:'开发工作台',governance:'管理工作台'}[ctx.workbench];
    const account=document.querySelector('#account');if(account){account.textContent=this.actor()[0];account.setAttribute('aria-label',this.actor()+'的账户');}
    if(id==='H01'&&typeof SenlyExperienceV3==='undefined'){
      const a=SenlyDomain.cohortSummary(this.state().cohort),hero=content.querySelector('.home-hero');
      hero?.insertAdjacentHTML('afterend',`<section class="panel panel-pad business-outcome-strip"><div><strong>业务达成</strong><span>${(a.northStar*100).toFixed(1)}% <small>${a.quality} / ${a.eligible} 项适用任务</small></span></div><div><strong>AI 采用</strong><span>${(a.adoption*100).toFixed(1)}% <small>${a.adopted} / ${a.ai} 项 AI 任务</small></span></div>${link('B15','查看业务效果 →','text-button')}</section>`);
    }
  },
  submit(form){
    const f=Object.fromEntries(new FormData(form)),s=this.state(),c=this.case(),r=this.run();let target=null,message='已保存当前记录';
    if(form.id==='biz-proposal'){SenlyDomain.editProposal(c,f.quantity,f.reason);target='I05';message='建议已保存；申请与审批按当前版本核查';}
    else if(form.id==='biz-create-request'){if(this.context().workbench==='governance')throw new Error('请切换员工或开发工作台发起申请，随后由治理岗位独立复核');SenlyDomain.createRequest(c,this.actor());target='I06';message='当前申请已送审';}
    else if(form.id==='biz-approval'){if(this.context().workbench!=='governance')throw new Error('请在顶部切换到治理工作台，再由独立复核岗位处理');SenlyDomain.decide(c,f.decision,f.reason,this.actor());target=f.decision==='approve'?'I07':null;message={approve:'申请已批准',reject:'申请已退回，未执行后续提交',defer:'申请已暂缓，等待补充处理'}[f.decision];}
    else if(form.id==='biz-submit'){const out=SenlyDomain.submit(c,f.response);if(c.fulfillment)s.context.fulfillmentId=c.fulfillment.id;target='I08';message=out.duplicate?'已定位原请求，没有重复提交':f.response==='unknown'?'结果未知，请查询原请求回执':'提交结果已登记';}
    else if(form.id==='biz-query-receipt'){SenlyDomain.queryReceipt(c,f.response);if(c.fulfillment)s.context.fulfillmentId=c.fulfillment.id;target='I08';message='已查询原请求，没有再次提交';}
    else if(form.id==='biz-fulfillment'){const record=this.fulfillment(),received=Number(f.received);if(!record)throw new Error('没有关联履约单');if(!Number.isInteger(received)||received<0||received>record.ordered)throw new Error('实收数量超出原单据范围');if(record===c.fulfillment)SenlyDomain.receive(c,received,f.reason);else{record.received=received;record.status=received===record.ordered?'已签收':'部分签收';record.differences.push({id:`DIF-${record.id}-${record.differences.length+1}`,quantity:record.ordered-received,reason:f.reason,at:new Date().toISOString()});}target='I11';}
    else if(form.id==='biz-forecast'){s.forecasts??={};s.forecasts[c.id]={...f,caseId:c.id,sourceVersion:c.sourceVersion};target='I17';}
    else if(form.id==='biz-run-action'){const result=SenlyDomain.runAction(s,r.id,f.operation,f.reason);this.setRun(result.id);target='R02';message=result.id===r.id?'原任务状态已更新':'已创建关联新任务，原终态保持不变';}
    else if(form.id==='biz-artifact-accept'){const a=this.artifact();if(!a)throw new Error('没有当前成果');a.status='已接收';SenlyDomain.event(s.runs[a.runId],'成果接收',`${a.id} ${a.version} · ${this.actor()}`);}
    else if(form.id==='biz-handoff'){const h={id:`HANDOFF-${++s.sequence}`,runId:r.id,businessKey:r.businessKey,title:r.title,sender:this.actor(),recipient:f.recipient,reason:f.reason,status:'待接收',artifactVersions:r.artifacts.map(a=>`${a.id} ${a.version}`),at:new Date().toISOString()};s.handoffs.push(h);s.context.handoffId=h.id;SenlyDomain.event(r,'事项已转交',`${h.id} → ${h.recipient}`);target='C13';}
    else if(form.id==='biz-resolve-handoff'){const h=s.handoffs.find(h=>h.id===s.context.handoffId);if(!h||h.status!=='处理中')throw new Error('请先接收当前事项');h.status='已完成';h.resolution=f.reason;SenlyDomain.event(s.runs[h.runId],'交接事项已完成',`${h.id} · ${f.reason}`);}
    else if(form.id==='biz-exam'){const course=s.context.course||'门店开闭店操作',attempt=SenlyDomain.grade(f.answer,SenlyDomain.quizFor(course)?.id,s.attempts.filter(a=>a.course===course).length+1,SenlyDomain.quizFor(course));attempt.course=course;s.attempts.push(attempt);target='O05';message=attempt.passed?'本次考核通过':'本次考核未通过，已提供复训依据';}
    else if(form.id==='biz-metrics-query'){if(f.from>f.to)throw new Error('结束日期不能早于开始日期');if(!f.from||!f.to)throw new Error('请选择完整日期范围');s.context.report={...s.context.report,...f,queriedAt:new Date().toLocaleString('zh-CN')};target='E01';}
    else if(form.id==='biz-recovery'){
      let result='处理记录已保存，等待相应责任岗位核查';
      if(f.page==='L13'){SenlyDomain.runAction(s,r.id,'cancel',f.reason);result='后续执行已取消，原业务效果仍需核查';}
      if(f.page==='L15'){const next=SenlyDomain.runAction(s,r.id,'continue',f.reason);s.context.runId=next.id;target='R02';result=`继续处理关联 ${next.id}`;}
      if(f.page==='L10'){SenlyDomain.runAction(s,r.id,'accept',f.reason);result='当前任务业务结果已确认';}
      if(['L17','L18'].includes(f.page)){const boundCase=r.caseId?s.cases[r.caseId]:null;const req=boundCase?SenlyDomain.request(boundCase):null;if(!req)throw new Error('当前任务未关联原提交请求，请从库存申请或源业务请求进入');if(req.status==='unknown'){SenlyDomain.queryReceipt(boundCase,'unknown');result='原请求仍无明确回执，未触发重发';}else result=`已定位原请求 ${req.id}，提交次数 ${req.writeAttempts}，未创建重复请求`;}
      if(f.page==='L12'){if(!this.fulfillment())throw new Error('当前业务尚无履约单据');target='I12';}
      if(f.page==='L09'){result='冲突说明已保留，请在原文档草稿中核对合并';target='K11';}
      if(f.page==='L16')target='K04';
      if(f.page==='L14'){r.audit='待证据核验';SenlyDomain.event(r,'登记待核验证据',f.reason);result='补充材料已登记，审计仍待核验';}
      s.recovery.push({page:f.page,runId:r.id,caseId:r.caseId||null,reason:f.reason,result,at:new Date().toISOString()});message=result;
    } else return false;
    if(['biz-proposal','biz-create-request','biz-approval','biz-submit','biz-query-receipt','biz-fulfillment'].includes(form.id)){this.syncCaseRun(c);}
    persist();if(target&&target!==active.screen_id)go(target);else render();toast(message);return true;
  },
  handleAction(el){
    const a=el.dataset.bizAction,s=this.state(),ctx=s.context;
    if(a==='artifact'){ctx.artifactId=el.dataset.id;const file=this.artifact();ctx.runId=file.runId;persist();go('W13');}
    else if(a==='call'){ctx.callId=el.dataset.id;ctx.aggregate=null;const c=this.allCalls().find(c=>c.id===ctx.callId);if(!c)throw new Error('调用记录不存在');ctx.runId=c.runId;persist();go('U04');}
    else if(a==='open-artifact')this.openArtifact();
    else if(a==='billing-back'){ctx.callId=null;ctx.aggregate=null;persist();go('U02');}
    else if(a==='query-metrics')document.querySelector('#biz-metrics-query').requestSubmit();
    else if(a==='handoff'){const h=s.handoffs.find(x=>x.id===el.dataset.id);if(!h)throw new Error('交接记录不存在');this.setRun(h.runId);ctx.handoffId=h.id;persist();go('C13');}
    else if(a==='accept-handoff'){const h=s.handoffs.find(h=>h.id===ctx.handoffId);if(h){h.status='处理中';h.acceptedAt=new Date().toISOString();SenlyDomain.event(s.runs[h.runId],'交接事项已接收',h.id);persist();render();}}
    else if(a==='cohort-prev'||a==='cohort-next'){s.cohortPage=Math.max(1,(s.cohortPage||1)+(a==='cohort-next'?1:-1));render();}
    else if(a==='cohort-evidence'){const row=s.cohort.find(r=>r.id===el.dataset.id);modal('业务任务证据',facts({业务任务:row.id,所属范围:row.scope,周期:row.period,纳入分母:row.eligible?'是':'否',AI参与:row.ai?'是':'否',关联Run:row.runId||'人工任务',业务采用:row.adopted?'已采用':'未采用',业务完成:row.completed?'已完成':'未完成',质量验收:row.qualityAccepted?'通过':'未确认 / 未通过',结果:row.status,口径版本:'VALUE-202611-v1'}));}
    return true;
  }
};
document.addEventListener('submit',event=>{if(!event.target.hasAttribute('data-contract-form')||!event.target.id.startsWith('biz-'))return;event.preventDefault();event.stopImmediatePropagation();try{SenlyBusinessV2.submit(event.target);}catch(error){toast(error.message);}},true);
document.addEventListener('click',event=>{const el=event.target.closest('[data-biz-action]');if(!el)return;event.preventDefault();event.stopImmediatePropagation();try{SenlyBusinessV2.handleAction(el);}catch(error){toast(error.message);}},true);
document.addEventListener('change',event=>{
  if(event.target.name==='cohort-filter'){const s=SenlyBusinessV2.state();s.cohortFilter=event.target.value;s.cohortPage=1;persist();render();}
  if(event.target.id==='workbench-view')SenlyExperienceV3.switchRole(event.target.value);
});
