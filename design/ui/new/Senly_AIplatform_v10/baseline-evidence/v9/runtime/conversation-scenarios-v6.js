'use strict';

/* Conversation records and rule execution views share the existing Skill and business objects. */
const SenlyConversationV6 = (() => {
  const clone=value=>structuredClone(value);
  const e=value=>esc(value??'');
  const now=()=>new Date().toISOString();
  const actor=()=>SenlyFeatures.conversationOwner();
  const currency=value=>value==null?'待确认':'¥'+Number(value).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
  const q=(page,params={})=>{const search=new URLSearchParams(Object.entries(params).filter(([,value])=>value!==null&&value!==undefined&&value!==''));return '#'+page+(search.toString()?'?'+search.toString():'');};
  const agent=id=>SenlyProductV3.agents().find(item=>item.id===id);
  const skill=id=>{const a=agent(id);return a?SenlyProductV3.snapshot(a.skill,SenlyProductV3.record(a.skill).releases.at(-1)?.version):null;};
  const outcome=(id,input)=>SenlyProductV3.evaluateSkill(skill(id),clone(input));
  const cell=value=>value&&typeof value==='object'?JSON.stringify(value):String(value??'—');
  const sum=(items,key)=>items.reduce((total,item)=>total+Number(item[key]||0),0);
  const state=()=>saved.conversationV6??={schemaVersion:1,seeded:false,templates:[],search:''};
  const statusLabel={done:'已完成',waiting:'待确认',blocked:'已阻断',skipped:'未执行',review:'待复核',unknown:'待回执'};
  let searchTimer=null,composing=false;

  function link(label,page,params={},kind='text-button') {return {label,page,params,kind};}
  function linksHtml(items=[]) {return items.filter(item=>typeof byId==='undefined'||byId[item.page]).map(item=>`<a class="${e(item.kind||'text-button')}" href="${q(item.page,item.params)}">${e(item.label)}${icon('arrow-up')}</a>`).join('');}
  function table(headers,rows,caption='') {return rows?.length?`<div class="conversation6-table table-wrap">${caption?`<p class="conversation6-table-caption">${e(caption)}</p>`:''}<table><thead><tr>${headers.map(h=>'<th>'+e(h)+'</th>').join('')}</tr></thead><tbody>${rows.map(row=>'<tr>'+row.map(value=>'<td>'+e(cell(value))+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`:'';}
  function section(title,paragraphs=[],headers=null,rows=null) {return {title,paragraphs,headers,rows};}
  function sectionsHtml(sections=[]) {return sections.map(s=>`<section class="conversation6-section">${s.title?`<h3>${e(s.title)}</h3>`:''}${(s.paragraphs||[]).map(p=>`<p>${e(p)}</p>`).join('')}${s.headers?table(s.headers,s.rows||[]):''}</section>`).join('');}
  function badge(status,label){return `<span class="conversation6-status is-${e(status)}">${e(label||statusLabel[status]||status)}</span>`;}
  function node(id,title,kind,status,input,output,note,links=[]) {return {id,title,kind,status,input:clone(input??{}),output:clone(output??{}),note,links};}
  function redact(value,key='') {if(/authorization|password|api.?key|secret|access.?token/i.test(key))return '••••••';if(Array.isArray(value))return value.map(item=>redact(item));if(value&&typeof value==='object')return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,redact(v,k)]));return value;}

  function ruleNodes(message) {
    const technical=typeof SenlyTechnicalV8!=='undefined'?SenlyTechnicalV8.processNodes(message):null;if(technical)return technical;
    const a=agent(message.agentId),s=a&&skill(a.id);if(!a||!s)return [];
    const input=message.input||{},result=message.result||{},output=result.output;
    const source=input.source_version||input.document_version||input.course_version||input.policy_version||input.period||'本轮输入资料';
    const shape={fields:Object.keys(input),attachments:(message.attachments||[]).map(x=>({name:x.name,status:x.status}))};
    const nodes=[
      node('goal','接收任务与能力','输入','done',{question:message.question,selection:message.capability||a.id},{agent:a.name,agentVersion:message.agentVersion||a.version},'本轮任务、能力与会话身份一并保留。',[link('智能体配置','A02',{agent:a.id})]),
      node('scope','固定业务范围','范围','done',{organization:input.organization||input.store_name||'广东运营中心',period:input.period||input.report_date||input.as_of||null},{owner:message.owner||actor(),businessObject:input.ticket_id||input.request_id||input.product_id||input.course||input.store_name||null},'来源对象与统计范围沿用输入快照。'),
      node('asset','绑定 Skill 版本','资产','done',{agent:a.id},{skill:s.slug,version:message.skillVersion||s.version,dependencyCount:s.dependencies?.length||0},'本轮使用已发布的技能版本；查看资产不会修改运行快照。',[link('打开 Skill','S02',{skill:s.slug,version:message.skillVersion||s.version})]),
      node('input','核验资料字段','校验',output?'done':'blocked',shape,{source,errors:result.errors||[],requiredFields:(s.inputs||[]).filter(field=>field.required).map(field=>field.name)},output?'输入通过当前规则校验。':(result.errors||['请补齐本次输入']).join('；'))
    ];
    if(!output){nodes.push(node('evaluate','执行业务规则','规则','skipped',{},null,'输入未通过，保留错误并等待补充，不生成业务结论。'));return nodes;}
    const data=detailsFor(a.id,input,output);
    nodes.push(node('evaluate',s.steps?.[2]?.[0]||'执行业务规则','规则','done',input,output,s.steps?.[2]?.[1]||'按固定输入执行本轮计算。'));
    const pending=!!(output.retraining_required||output.gaps?.length||output.followups?.length||output.requires_handoff||/待|复核|更新|复训|缺/.test(output.review_status||output.status||output.evidence_status||''));
    nodes.push(node('branch',pending?'分派待办与复核':'检查交付条件','分支',pending?'review':'done',{status:output.review_status||output.status||output.evidence_status,issues:output.difference_count??output.gaps?.length??output.expired??null},{nextAction:data.next,externalWrite:false},pending?'需要对应岗位继续核对，原业务写入单独确认。':'本轮结果已形成，保留来源和版本。'));
    nodes.push(node('artifact','整理结果与引用','产物','done',{source,skill:s.slug},{runId:message.runId||null,artifactId:message.runId?'ART-'+message.runId+'-01':null,referenceCount:output.citations?.length||output.evidence_pack?.length||0},'结果对应本轮输入；引用与后续处理分别展示。'));
    nodes.push(node('handoff','业务接收与处理','人工',pending?'waiting':'done',{owner:output.review_owner||a.owner},{status:output.review_status||output.status||output.evidence_status,receipt:null},data.next));
    return nodes;
  }

  function detailsFor(id,input,o) {
    const technical=typeof SenlyTechnicalV8!=='undefined'?SenlyTechnicalV8.conversationDetails(id,input,o):null;if(technical)return technical;
    const sections=[],sources=[],a=agent(id);let next='由责任岗位核对本轮结果后继续处理。';
    if(id==='daily-report'){
      sections.push(section('计算依据',[],['指标','本期数据','计算口径'],[['净销售额',currency(o.net_sales),'使用本轮已结算来源'],['成交订单',o.orders+' 笔','使用相同门店与业务日期'],['客单价',o.average_order===null?'不可计算':currency(o.average_order),'净销售额 ÷ 成交订单'],['同期变化',o.change_percent===null?'不可计算':o.change_percent+'%','与输入中的可比期金额核对']]));
      for(const c of o.citations||[])sources.push({name:c.name,version:c.version,location:c.location});next=o.followups?.[0]?.action||next;
    }else if(['inventory','replenishment'].includes(id)){
      sections.push(section('数量与约束',[],['项目','当前值'],[['商品',input.product_id+' · '+o.product_name],['可用库存',input.available+' '+o.unit],['有效在途',input.in_transit+' '+o.unit],['目标库存',input.target_stock+' '+o.unit],['本轮建议',o.quantity+' '+o.unit],['单位价格',currency(input.unit_price)],['计算式',o.formula]]));
      sections.push(section('进入业务前的核查',(o.checks||[])));sources.push({name:'库存快照',version:input.source_version,location:input.store_name+' / '+input.product_id});next=o.next_action;
    }else if(id==='knowledge'){
      for(const c of o.citations||[])sources.push({name:c.name,version:c.version,location:c.location});
      sections.push(section('引用范围',[o.citations?.length?'回答已关联当前资料的原文位置，可按引用核对。':'本轮没有可用引用，先补充适用范围或有效资料。',...(o.followups||[]).map(x=>typeof x==='string'?x:JSON.stringify(x))]));next=o.citations?.length?'打开有效资料核对原文，再记录处理结果。':'补充当前岗位可访问的有效资料后继续提问。';
    }else if(id==='member-service'){
      sections.push(section('已核对的工单事实',(o.facts||[])));sections.push(section('交接要求',[],['字段','内容'],[['原工单',o.ticket_id],['关联订单',o.order_id],['接收岗位',o.handoff?.team||'当前客服'],['处理事项',o.handoff?.action||'核对回复'],['发送状态',o.sent?'已有发送记录':'答复草稿，尚未发送']]));sources.push({name:'服务政策',version:input.policy_version,location:'当前工单适用条款'});next='客服核对接收对象与答复内容后，在原工单继续处理。';
    }else if(id==='reconciliation'){
      sections.push(section('逐单差异',[],['原业务编号','业务金额','结算金额','差额','核查事项'],(o.differences||[]).map(x=>[x.id,currency(x.business_amount),currency(x.settlement_amount),currency(x.difference),x.reason])));sections.push(section('核对范围',[],['组织','账期','币种','输入记录'],[[o.organization,o.period,o.currency,`${input.business_rows?.length||0} 条业务 / ${input.settlement_rows?.length||0} 条结算`]]));sources.push({name:'业务与结算原始表',version:input.period,location:'按原业务编号逐单匹配'});next='逐项补齐原始凭证与差异原因，交财务复核后再处理调账。';
    }else if(id==='staff-training'){
      sections.push(section('学习与复训安排',[],['章节','掌握重点','练习'],(o.learning_plan||[]).map(x=>[x.chapter,x.focus,x.practice])));sections.push(section('本次答卷',[],['输入答案','得分','结论'],[[input.answer||'未作答',o.score===null?'未计分':o.score+' 分',o.status]]));sources.push({name:o.course,version:o.course_version,location:o.chapter});next=o.retraining_required?'复习对应章节并提交新的答卷，保留本次作答记录。':'完成本次课程，下一课程继续独立核验。';
    }else if(id==='supplier-check'){
      sections.push(section('材料有效期',[],['原资料编号','材料','有效期','剩余天数','结论'],(o.checks||[]).map(x=>[x.id,x.name,x.valid_until,x.remaining_days,x.status])));sections.push(section('更新事项',[],['材料','责任人','下一步'],(o.followups||[]).map(x=>[x.document,x.owner,x.action])));next=o.expired?'先补齐已到期材料，由采购与质量岗位复核后处理准入。':'继续核对采购周期内的资质覆盖，保留材料版本。';
    }else if(id==='pharmacy'){
      sections.push(section('有效来源',[],['资料','版本','原文位置'],(o.evidence_pack||[]).map(x=>[x.name,x.version,x.location])));sections.push(section('待补齐资料',[],['资料','缺口'],(o.gaps||[]).map(x=>[x.name,x.reason])));sources.push(...(o.evidence_pack||[]));next='由'+o.review_owner+'补齐资料缺口并核对适用范围。';
    }
    return {sections,sources,next,nextLinks:[link('查看 '+a.name,'A02',{agent:a.id}),link('查看技能资产','S02',{skill:a.skill})]};
  }

  function traceHtml(m,nodes,open=false) {
    if(!nodes?.length)return '';
    const done=nodes.filter(n=>n.status==='done').length,waiting=nodes.filter(n=>['waiting','review','unknown','blocked'].includes(n.status)).length;
    return `<details class="conversation6-process" ${open?'open':''}><summary><span class="conversation6-process-icon">${icon('workflow')}</span><span><strong>Agent 处理过程</strong><small>${done} 个步骤已完成${waiting?' · '+waiting+' 项待处理':''} · ${e(m.story?.processCaption||'范围 → 资料 → 规则 → 结果 → 交接')}</small></span><span class="conversation6-process-count">${nodes.length} 步</span></summary><div class="conversation6-process-body"><div class="conversation6-node-grid">${nodes.map((n,index)=>`<button type="button" class="conversation6-node is-${e(n.status)}" data-conversation6-node="${e(n.id)}" data-conversation6-message="${e(m.id)}"><span class="conversation6-node-number">${index+1}</span><span><small>${e(n.kind)}</small><strong>${e(n.title)}</strong>${badge(n.status)}</span>${icon('arrow-up')}</button>`).join('')}</div><div class="conversation6-process-footer"><span>${e(m.story?.recordId||m.runId||'当前会话处理记录')}</span><button type="button" class="text-button" data-conversation6-trace="${e(m.id)}">查看完整记录 ${icon('arrow-up')}</button></div></div></details>`;
  }
  function sourceHtml(sources=[]) {return sources.length?`<div class="conversation6-sources"><strong>${icon('book-open')}本轮依据</strong>${sources.map(s=>`<span><b>${e(s.name)}</b><small>${e(s.version||'')} · ${e(s.location||s.locator||'本次资料记录')}</small></span>`).join('')}</div>`:'';}
  function storyHtml(m) {
    const s=m.story,a=agent(m.agentId);if(!s||!a)return null;
    return `<div class="message-user" data-user-content>${e(m.question)}</div><article class="message-assistant product-agent-message conversation6-story" data-conversation6-turn="${e(m.id)}"><div class="assistant-identity">${ip('message-avatar')}<strong>${e(a.name)}</strong><span class="caption">${e(m.agentVersion||a.version)}</span>${s.status?badge(s.status,s.statusText):''}</div>${s.lead?`<p class="conversation6-lead">${e(s.lead)}</p>`:''}${sectionsHtml(s.sections)}${sourceHtml(s.sources)}${traceHtml(m,s.nodes,!!s.openProcess)}${s.next?`<div class="conversation6-next"><span>${icon('list-todo')}下一步</span><p>${e(s.next)}</p></div>`:''}<div class="conversation6-links">${linksHtml(s.links)}</div><div class="product-message-provenance"><span>Skill · ${e(a.skill)} ${e(m.skillVersion||skill(a.id)?.version||'')}</span><span>${e(m.at||'')}</span></div></article>`;
  }
  function liveSections(m){
    const a=agent(m.agentId),output=m.result?.output;if(!a)return '';
    const nodes=m.process?.nodes||ruleNodes(m),detail=output?detailsFor(a.id,m.input||{},output):null;
    return `${detail?sectionsHtml(detail.sections)+sourceHtml(detail.sources):''}${traceHtml(m,nodes,true)}${detail?`<div class="conversation6-next"><span>${icon('list-todo')}下一步</span><p>${e(detail.next)}</p></div>`:''}`;
  }
  function enrichRun(r,m){
    const nodes=ruleNodes(m);m.process={recordId:'PROCESS-'+m.id,kind:'skill-rules',nodes:clone(nodes)};
    if(r){r.conversationProcess=clone(m.process);r.events=nodes.map((n,i)=>({id:'EVT-'+r.id+'-'+(i+1),name:n.title,detail:n.note,at:r.createdAt,status:n.status,nodeId:n.id}));}
    return m;
  }

  function historicalMessage(scene,index,question,body) {
    const a=agent(scene.agentId),s=skill(scene.agentId);return {id:'MSG-C6-'+scene.slug+'-'+(index+1),kind:'product-agent',owner:null,question,agentId:a.id,agentVersion:a.version,skillVersion:s.version,capability:a.id,input:clone(body.inputSnapshot||scene.input||s.example.input),result:{status:'历史记录',output:null,errors:[]},at:body.recordedAt||'2026-11-08 09:'+String(12+index*4).padStart(2,'0'),story:{recordId:'TASK-C6-'+scene.slug.toUpperCase(),...clone(body)}};
  }
  function makeScene(slug,agentId,title,summary,input,turns,status='待复核') {
    const scene={slug,agentId,title,summary,input:clone(input),status,date:'2026-11-08',messages:[]};scene.messages=turns.map((turn,i)=>historicalMessage(scene,i,turn[0],turn[1]));return scene;
  }
  function sceneTrace(agentId,input,result,{status='review',note='',links=[]}={}) {
    const m={id:'HISTORY',agentId,input,question:'核查当前业务资料',owner:'李晓晴',capability:agentId,result};const nodes=ruleNodes(m);
    if(nodes.length){const last=nodes[nodes.length-1];last.status=status;last.note=note||last.note;last.links=links;}
    return nodes;
  }

  function financeScene(){
    const input={period:'2026-10',organization:'广东运营中心',currency:'CNY',business_rows:[{id:'SO-1001',amount:86420},{id:'SO-1002',amount:26840},{id:'SO-1003',amount:15200},{id:'SO-1004',amount:13480},{id:'SO-1005',amount:6980},{id:'SO-1006',amount:3780},{id:'SO-1007',amount:168},{id:'SO-1008',amount:4590}],settlement_rows:[{id:'SO-1001',amount:86420},{id:'SO-1002',amount:26740},{id:'SO-1003',amount:15200},{id:'SO-1004',amount:13480},{id:'SO-1005',amount:6780},{id:'SO-1006',amount:3780},{id:'SO-1008',amount:4590},{id:'SET-ADJ-009',amount:-100}]},result=outcome('reconciliation',input),o=result.output,detail=detailsFor('reconciliation',input,o);
    return makeScene('finance-close','reconciliation','十月结算差异 · 四项待核对','缺单、金额差异与独立调整项',input,[
      ['帮我核对十月广东运营中心的业务与结算数据。金额不同的单据和缺单分开列，先不要调账。',{lead:'已固定账期 2026-10、广东运营中心和 CNY 币种。先做原业务编号匹配，再核查差额，调整操作留给财务复核。',sections:[section('核对范围',[],['资料','记录数','处理要求'],[['业务单据',8,'保留原业务编号与金额'],['结算记录',8,'负数调整项单独列示'],['本轮处理','逐单核对','不回写业务或结算原表']])],status:'done',statusText:'范围已固定'}],
      ['结算表里 SET-ADJ-009 是一笔 -100 元调整，先不要冲抵订单；SO-1007 还没找到结算凭证。',{lead:'已把独立调整和业务侧缺单分开。SET-ADJ-009 保留为结算侧记录，不摊到任何订单；SO-1007 需要补原结算凭证。',sections:[section('匹配处理',[],['原编号','已知事实','处理分支'],[['SET-ADJ-009','结算金额 -100.00','独立调整待核实'],['SO-1007','业务金额 168.00；结算侧缺记录','业务侧有单、结算侧缺单'],['SO-1002 / SO-1005','双方均有原编号，金额不同','逐单差异核对']])],status:'review',statusText:'4 项异常待核查'}],
      ['继续。给我总额、逐单差异、可能需要的凭证，差异原因没有证据的别直接下结论。',{lead:`业务金额 ${currency(o.business_total)}，结算金额 ${currency(o.settlement_total)}，净差额 ${currency(o.difference)}；共 ${o.difference_count} 项异常。金额可以复算，原因仍按原凭证核实。`,sections:detail.sections.concat(section('补证任务',[],['事项','需要的凭证','责任岗位'],[['SO-1002 · 差额100.00','对应结算明细及退货/优惠凭证','门店运营 / 财务'],['SO-1005 · 差额200.00','渠道费用明细、业务确认单','结算岗位'],['SO-1007 · 缺单','原收款流水及结算批次','支付核查岗位'],['SET-ADJ-009 · 独立调整','调整来源、申请人与批准记录','财务复核岗位']])),sources:detail.sources,nodes:sceneTrace('reconciliation',input,result),openProcess:true,status:'review',statusText:'待财务复核'}],
      ['按这个清单准备交接。把“已算清”和“待补证”分开，后面拿到凭证再继续。',{lead:'核查表已整理为两个部分：金额计算完成；四项原因与凭证待补。当前没有调账记录。',sections:[section('交接清单',[],['交付项','状态','后续动作'],[['八条业务与八条结算逐单核对','已完成','保留输入快照'],['四项差异原因','待补证','对应责任岗位补齐原件'],['财务调整','未执行','凭证齐备后单独复核']])],next:'补充凭证后在本会话继续核对；金额变化会形成新的处理结果。',links:[link('财务核对助手','A02',{agent:'reconciliation'}),link('对账 Skill','S02',{skill:'reconciliation-review'})],status:'waiting',statusText:'交接待补证'}]
    ]);
  }

  function dailyScene(){
    const rows=[['广州天河体育西店',86420,1100,76886.12,'已结算'],['广州越秀中山店',72350,980,74281.31,'已结算'],['佛山禅城祖庙店',61280,846,62914.31,'已结算'],['深圳南山科技园店',97560,1212,90250,'已结算'],['东莞南城鸿福店',83240,1080,80110,'已结算'],['珠海香洲迎宾店',48560,725,45900,'已结算'],['江门蓬江白沙店',39450,530,null,'未闭店'],['清远清城新城店',41280,588,null,'来源待更新']];
    const valid=rows.slice(0,6),input={store_name:'广东运营中心 · 已结算6店',report_date:'2026-11-07',net_sales:valid.reduce((s,r)=>s+r[1],0),orders:valid.reduce((s,r)=>s+r[2],0),comparison_sales:valid.reduce((s,r)=>s+r[3],0),source_version:'ERP-CLOSE-20261107-R2'},result=outcome('daily-report',input),o=result.output;
    return makeScene('regional-report','daily-report','六店经营复核 · 两店暂不纳入','统一结算口径与同期可比范围',input,[
      ['生成昨天的区域经营日报，先把各门店的结算和数据更新时间列出来。',{lead:'本次拿到 8 家门店记录，其中 6 家已结算，1 家尚未闭店，1 家来源待更新。先确认日报采用范围。',sections:[section('门店来源状态',[],['门店','净销售额','订单数','状态'],rows.map(r=>[r[0],currency(r[1]),r[2],r[4]]))],status:'review',statusText:'待确认统计范围'}],
      ['只统计已结算的6家，另外2家单列待办。下降门店可以指出来，但不要直接说是促销或客流问题。',{lead:'已固定 6 家可比门店；江门白沙和清远新城从本轮金额与订单合计中剔除，保留补数待办。下降原因等待相关事实。',sections:[section('排除与后续',[],['门店','本轮处理','待补资料'],[['江门蓬江白沙店','不计入已结算合计','闭店结算完成记录'],['清远清城新城店','不计入已结算合计','当前业务日最新来源版本']])],status:'done',statusText:'范围已更新'}],
      ['把净销售额、订单数、客单价和各店同期变化一起给我，附来源版本。',{lead:`6 店净销售额 ${currency(o.net_sales)}，成交 ${o.orders} 笔，客单价 ${currency(o.average_order)}，较可比期变化 ${o.change_percent}%。`,sections:[section('门店可比结果',[],['门店','净销售额','可比期','变化'],valid.map(r=>[r[0],currency(r[1]),currency(r[3]),((r[1]-r[3])/r[3]*100).toFixed(1)+'%'])),...detailsFor('daily-report',input,o).sections],sources:[{name:'ERP 门店结算汇总',version:input.source_version,location:'已结算6店 · 2026-11-07'}],nodes:sceneTrace('daily-report',input,result),openProcess:true,status:'review',statusText:'待运营主管复核'}],
      ['将越秀中山店和佛山祖庙店列入复核，补数门店明早再看。',{lead:'两个下降门店分别列入指标核查，未将变化直接归因为客流、活动或员工行为。待办与日报结果分开保留。',sections:[section('运营跟进',[],['对象','事项','责任岗位'],[['广州越秀中山店','核对订单、退货和同比口径','门店负责人'],['佛山禅城祖庙店','核对门店来源与可比期范围','门店负责人'],['江门白沙 / 清远新城','补齐有效来源后重新汇总','数据管理岗位']])],next:'来源补齐后重新生成日报版本，保留本轮6店快照。',links:[link('经营日报智能体','A02',{agent:'daily-report'}),link('经营任务列表','E01')],status:'waiting',statusText:'3 组待办'}]
    ]);
  }

  function knowledgeScene(){
    const input={question:'经营日报需要核对什么，由谁确认？',store_name:'广州天河体育西店',role:'门店负责人',document_version:'v3.2'},result=outcome('knowledge',input),s=SenlyKnowledgeV2.core.ensureDocument('operations'),published=SenlyKnowledgeV2.core.published(s);
    return makeScene('knowledge-evidence','knowledge','日报制度查询 · 版本与岗位范围','先确认授权范围，再比较有效与旧资料',input,[
      ['门店经营日报需要核对什么？我手里有旧版流程，能不能沿用？',{lead:'先确认门店、岗位和旧资料版本，再与当前发布内容核对。不同版本的操作要求分别记录。',sections:[section('需要确认',[],['范围','当前记录'],[['门店','广州天河体育西店'],['岗位','门店负责人'],['旧资料','待提供版本或原文位置'],['当前资料','门店运营手册 v3.2']])],status:'waiting',statusText:'待补充范围'}],
      ['我是门店负责人，旧资料是v2.8；这次按当前有效制度处理。顺便告诉我哪些内容不能直接引用。',{lead:'本轮锁定当前已发布 v3.2。旧版 v2.8只用于对照，编辑草稿和其他岗位无权访问的资料不进入回答依据。',sections:[section('候选资料处理',[],['资料','版本/状态','本轮处理'],[['门店运营手册','v3.2 · 已发布','进入引用范围'],['旧版流程','v2.8 · 历史版本','仅作对照，不作为当前要求'],['编辑草稿','待审核','不进入当前依据'],['跨岗位限制资料','未授权','不返回正文']])],status:'done',statusText:'有效范围已固定'}],
      ['继续，给出具体核对项、复核人、原文位置；没有依据的要求不要补进去。',{lead:result.output.answer,sections:[section('操作要求',[],['环节','核对项','责任岗位'],[['汇总前','销售、退货、客流与库存记录','门店经办人'],['复核','来源版本和统计口径一致','运营主管'],['归档','保存日报及复核记录','业务责任岗位']])],sources:[{name:'门店运营手册',version:'v3.2',location:'第12页 · 经营日报复核'}],nodes:sceneTrace('knowledge',input,result,{status:'done'}),openProcess:true,status:'done',statusText:'依据已定位',links:[link('打开当前资料','K19',{document:s.noteId||'operations',version:published?.version||'v3.2'})]}],
      ['如果客流数据没有更新，是先归档还是补数后再生成？',{lead:'当前引用要求核对客流记录，尚未提供允许缺项归档的依据。先保留待补数事项；需要例外处理时由资料责任人确认适用条款。',sections:[section('待补事项',[],['缺口','处理方式','资料关联'],[['客流来源未更新','等待当前业务日记录','经营日报来源快照'],['缺项归档的例外条款','转资料责任人核查','门店运营手册 v3.2']])],next:'补齐客流数据或取得适用条款后，再形成归档结论。',links:[link('查看知识资产','K19',{document:'operations',version:published?.version||'v3.2'}),link('知识助手','A02',{agent:'knowledge'})],status:'waiting',statusText:'待补充证据'}]
    ]);
  }

  function pharmacyScene(){
    const input={request_id:'PH-20261107-0032',purpose:'核查门店服务资料包的发布版本、原文位置与更新缺口',documents:[{name:'门店药事服务流程',version:'v2.1',locator:'第3章 · 服务资料核对',status:'有效'},{name:'资料交付核对表',version:'v1.4',locator:'附件2 · 必填字段',status:'有效'},{name:'门店资料使用范围表',version:'v1.3',locator:'第2节 · 岗位范围',status:'有效'},{name:'说明书更新登记',version:'v2.0',locator:'第4页 · 变更清单',status:'有效'},{name:'历史补充材料',version:'v0.9',locator:'',status:'待更新'},{name:'旧版交付附件',version:'v1.1',locator:'附件1',status:'已停用'},{name:'供应商新增资料',version:'',locator:'第2页',status:'待审核'}]},result=outcome('pharmacy',input),o=result.output;
    return makeScene('pharmacy-evidence','pharmacy','药事资料包 · 三项来源缺口','7份材料的版本、位置与发布状态',input,[
      ['王静要复核这一批门店药事服务资料。先把材料版本和原文位置核对一遍。',{lead:'本次按资料请求 PH-20261107-0032 整理 7 份材料，先区分已发布来源、历史文件和待审核材料。',sections:[section('接收材料',[],['材料','版本','资料状态'],input.documents.map(x=>[x.name,x.version||'未标注',x.status]))],status:'done',statusText:'7 份材料已归集'}],
      ['新增的供应商资料缺版本号，旧版附件已经停用。不要一起打包给门店。',{lead:'已分别标记缺少版本、来源停用与原文无法定位的问题。这些材料保留在待补清单，不进入有效来源表。',sections:[section('排除项',[],['材料','问题','处理'],[['历史补充材料','没有原文位置','补齐可定位的原件'],['旧版交付附件','已停用','查找有效替代版本'],['供应商新增资料','缺版本且待审核','补全版本并完成审核']])],status:'review',statusText:'3 项待补齐'}],
      ['将可用资料和缺口分开给我，并把负责补齐的人写清楚。',{lead:`当前可用来源 ${o.usable} 份，待补齐 ${o.gaps.length} 份，责任药师 ${o.review_owner}。`,sections:detailsFor('pharmacy',input,o).sections,sources:o.evidence_pack,nodes:sceneTrace('pharmacy',input,result),openProcess:true,status:'review',statusText:'待责任药师复核'}],
      ['先交王静复核有效资料，其他三项保留待办，更新后再出新包。',{lead:'有效资料与待补清单已经分开。后续补入新版本时形成新的资料包，保留本次来源快照。',sections:[section('交付安排',[],['内容','接收岗位','状态'],[['4 份有效资料','责任药师 王静','待复核'],['3 项资料缺口','资料责任岗位','待补齐'],['门店分发','复核通过后处理','尚未分发']])],next:'补齐缺口并完成复核后，再记录具体分发与接收结果。',links:[link('药师资料助手','A02',{agent:'pharmacy'}),link('资料核查 Skill','S02',{skill:'evidence-review'})],status:'waiting',statusText:'待复核与补齐'}]
    ]);
  }

  function memberScene(){
    const ticket=SenlyScenarioV4.state().tickets.find(x=>x.id==='CS-V4-4201'),input={ticket_id:ticket.id,customer_request:ticket.title,order_id:ticket.order,order_status:ticket.facts.map(x=>x.join('：')).join('；'),policy_version:ticket.policy},result=outcome('member-service',input);
    return makeScene('member-split','member-service','拆单配送咨询 · 保留原消息请求','订单事实、回复版本与未知渠道回执',input,[
      ['客户说拆单后少收到一个包裹，查下这条工单，先不要再发送消息。',{lead:`已关联工单 ${ticket.id}、订单 ${ticket.order} 和当前回复版本 r${ticket.version}。先核对包裹事实及渠道请求。`,sections:[section('工单事实',[],['字段','当前记录'],[['工单',ticket.id],['订单',ticket.order],...ticket.facts,['服务政策',ticket.policy]])],status:'done',statusText:'对象已锁定'}],
      ['页面里显示3个包裹、签收2个，最后一条回复是不是已经发过了？',{lead:'当前存在原消息请求，渠道回执仍待核对。保持原请求查询，不因暂未收到回执而重复发送同一条答复。',sections:[section('渠道记录',[],['项目','值'],[['当前草稿','r'+ticket.version+'，尚未发送'],['原发送版本','r'+ticket.request.version],['原消息请求',ticket.request.id],['原请求状态',ticket.request.status],['原发送次数',ticket.request.attempts+' 次'],['处理分支','核查原请求回执；不重发']])],status:'unknown',statusText:'渠道回执待确认'}],
      ['给我一版客服可用的说明，并把物流核查和消息回执查询分成两个待办。',{lead:'当前草稿 r3 与已发出的 r2 请求分开保留。原草稿中的反馈时间来自11月7日，发送前应重新确认承诺时间；物流进展和消息送达分别跟进。',sections:[section('待更新的原回复草稿', [ticket.body,'原约定反馈期限：'+ticket.deadline+'。需要核对最新物流进展并更新反馈时间，再由客服确认。']),section('并行跟进',[],['工作','责任岗位','完成凭据'],[['核对第三个包裹轨迹','物流服务岗位','原包裹节点与查询时间'],['查询原消息请求','客服渠道岗位','原请求对应的发送回执'],['确认后更新工单','工单负责人 '+ticket.owner,'新的事实与回复版本']])],nodes:[node('ticket','绑定工单与订单','输入','done',{ticket:ticket.id},{order:ticket.order},'沿用同一客户诉求和订单。'),node('facts','核查包裹事实','工具','done',{source:ticket.sourceVersion},{facts:ticket.facts},'当前包裹记录保留来源版本。'),node('policy','核对适用政策','知识','done',{policy:ticket.policy},{scope:'当前工单渠道'},'回复基于本工单适用政策。'),node('draft','整理回复版本','产物','review',{draftVersion:ticket.version,originalRequestVersion:ticket.request.version},{body:ticket.body,deadline:ticket.deadline,sent:false},'原反馈时间已到，需要核对最新物流进展并更新草稿；原请求r2保持。'),node('branch','检查发送幂等','分支','blocked',{request:'MSG-V4-4201-r2'},{action:'仅查询原请求'},'原回执未知，阻止重复发送。'),node('receipt','查询渠道回执','工具','unknown',{request:'MSG-V4-4201-r2'},null,'等待原消息渠道返回凭据。',[link('核查原请求','C05',{ticket:ticket.id})]),node('logistics','物流事实补充','人工','waiting',{order:ticket.order},{owner:'物流服务岗位'},'回传第三个包裹的原始节点。')],openProcess:true,status:'waiting',statusText:'两项分别跟进'}],
      ['就按原请求继续查。后续有物流更新再改回复，不要重复发。',{lead:'已保留原回复与原请求标识。下一次有新物流事实时先更新草稿版本；原请求的送达状态单独核对。',links:[link('打开这条工单','C02',{ticket:ticket.id}),link('查看原请求回执','C05',{ticket:ticket.id})],next:'等待物流原节点与渠道回执，两项分别回填工单。',status:'unknown',statusText:'原回执待确认'}]
    ]);
  }

  function supplierScene(){
    const supplier=SenlyScenarioV4.state().suppliers.find(x=>x.id==='SUP-V4-0186');const input={supplier:supplier.name,as_of:'2026-11-07',documents:supplier.docs.filter(x=>/^\d{4}-\d{2}-\d{2}$/.test(x[1])).map(x=>({id:x[3],name:x[0],valid_until:x[1]}))},result=outcome('supplier-check',input);
    return makeScene('supplier-renewal','supplier-check','供应商续期 · 缺签章页','到期资料、续期原件与采购暂停',input,[
      ['岭南康源这家供应商提交了续期扫描件，查下能不能继续处理新的采购。',{lead:`已锁定档案 ${supplier.id}、当前版本 ${supplier.version} 和原核查请求 ${supplier.requestId}。续期文件需要核对签章、有效日期及配送范围。`,sections:[section('档案材料',[],['资料','有效期','当前状态','原编号'],supplier.docs)],status:'review',statusText:'续期材料待核查'}],
      ['扫描件少了签章页，而且采购用到温控配送。先把这两个条件检查清楚。',{lead:'温控委托资质已到期；新扫描件缺签章页，当前不能确认有效续期，也不能把常温配送范围替代温控授权。',sections:[section('准入条件',[],['条件','当前情况','结论'],[['有效期','原温控委托资质 11月6日到期','未满足'],['文件完整性','续期文件缺签章页','未满足'],['业务范围','本次涉及温控委托配送','需核对续期覆盖范围']])],status:'blocked',statusText:'继续采购条件未满足'}],
      ['列出缺件和受影响申请，给采购、质量各自一个待办。',{lead:'材料更新由采购联络，原件与适用范围由质量复核。关联采购申请继续保留暂缓状态。',sections:[section('材料有效期结果',[],['资料','到期日','剩余天数','状态'],result.output.checks.map(x=>[x.name,x.valid_until,x.remaining_days,x.status])),section('跨岗待办',[],['岗位','工作','关联对象'],[['采购','补齐续期签章页与完整文件',supplier.requestId],['质量 · '+supplier.owner,'核对有效日期和温控委托范围',supplier.id],['业务经办','等待有效复核后再提交','INV-V4-4105']])],nodes:[...sceneTrace('supplier-check',input,result).slice(0,5),node('scope','核对温控授权范围','分支','blocked',{required:'温控委托配送',document:'续期扫描件'},{missing:supplier.missing},'续期尚未成立，保留原暂缓结论。'),node('quality','独立质量复核','人工','waiting',{owner:supplier.owner},{request:supplier.requestId},'收到完整材料后核对新的有效期。'),node('purchase','采购申请提交','写入','skipped',{case:'INV-V4-4105'},null,'资质未确认前不继续提交采购。')],openProcess:true,links:[link('供应商档案','I14',{supplier:supplier.id}),link('关联库存任务','I03',{case:'INV-V4-4105',run:'RUN-INV-V4-4105'})],status:'waiting',statusText:'待补件与质量复核'}],
      ['收到完整材料之后再复核，现在先保留原申请和暂缓理由。',{lead:'原申请、原资料版本和暂缓理由保持。补齐续期材料后重新记录核查依据，采购提交仍需满足对应条件。',links:[link('进入资料复核','I15',{supplier:supplier.id})],next:'采购补原件 → 质量复核范围和期限 → 对原业务申请继续处理。',status:'waiting',statusText:'采购保持暂缓'}]
    ]);
  }

  function replenishmentScene(){
    const input={store_name:'佛山禅城祖庙店',product_name:'电子体温计',product_id:'SKU-100246',unit:'支',available:8,target_stock:50,in_transit:12,unit_price:30,source_version:'WMS-FSCC0032-20261107-1510'},result=outcome('replenishment',input),o=result.output;
    const comparisons=[['电子体温计',50,8,12,30,'支',900,'待核对供应商交期','佛山禅城祖庙店'],['医用纱布',132,12,0,120,'包',1080,'预算仅640元，待复核','广州越秀中山店'],['维生素C片',80,24,48,8,'盒',96,'原单余量8盒，避免重复计划','东莞南城鸿福店']];
    return makeScene('replenishment-plan','replenishment','补货计划 · 库存与在途抵扣','三商品比较、预算分支与原单余量',input,[
      ['做一份补货计划，先把可用库存、有效在途和目标库存放在一起。不要把原单余量算成新需求。',{lead:'按商品和门店分别核对；已确认在途用于抵扣需求，原单待发余量沿用原履约记录。',sections:[section('计划输入',[],['门店 / 商品','目标','可用','有效在途','未覆盖数量','处理约束'],comparisons.map(r=>[r[8]+' / '+r[0],r[1]+' '+r[5],r[2]+' '+r[5],r[3]+' '+r[5],r[4]+' '+r[5],r[7]]))],status:'done',statusText:'输入范围已锁定'}],
      ['体温计那12支在途已有有效到货时间，可以抵扣；纱布超预算，维C余量沿用原单。',{lead:'体温计按有效在途抵扣后形成独立建议。纱布进入预算复核；维C余量 8 盒仍在原履约单，不新建重复采购。',sections:[section('计划分支',[],['对象','处理','原因'],[['电子体温计','形成待复核建议','在途12支可抵扣'],['医用纱布','预算分支暂停','建议1080元高于640元可用预算'],['维生素C片','跟进原单待发8盒','原申请56盒，首批48盒已发运']])],status:'review',statusText:'三种处理分支'}],
      ['把可以继续的建议单独列出来，另外两项要有明确的下一步。',{lead:`电子体温计建议 ${o.quantity} ${o.unit}，预计 ${currency(o.amount)}；本轮输出为待复核计划。`,sections:[...detailsFor('replenishment',input,o).sections,section('异常项跟进',[],['对象','下一步','关联记录'],[['纱布预算不足','补调拨比较与预算依据，再送审','INV-V4-4103'],['维C余量未发','核对8盒待发与预计到店时间','INV-V4-4107']])],sources:[{name:'WMS 库存与在途快照',version:input.source_version,location:input.store_name+' / '+input.product_id}],nodes:sceneTrace('replenishment',input,result),openProcess:true,links:[link('纱布预算任务','I03',{case:'INV-V4-4103',run:'RUN-INV-V4-4103'}),link('维C原履约单','I09',{case:'INV-V4-4107',run:'RUN-INV-V4-4107'})],status:'review',statusText:'计划待复核'}],
      ['先保留这些约束，不直接提交。负责人确认交期后再继续。',{lead:'当前建议、预算阻断和原单余量分别保留。交期确认后继续核对同一门店、商品、单位、来源版本与批准参数。',next:'体温计交期复核；纱布补预算依据；维C跟进原单余量。',links:[link('补货预测智能体','A02',{agent:'replenishment'}),link('查看补货 Skill','S02',{skill:'replenishment-review'})],status:'waiting',statusText:'等待责任岗位确认'}]
    ]);
  }

  function trainingScene(){
    const input={course:'门店开闭店操作',employee_role:'门店员工',answer:'任意访客',course_version:'v2.1'},first=outcome('staff-training',input),correctInput={...input,answer:'门店负责人'},next=outcome('staff-training',correctInput);
    return makeScene('staff-retraining','staff-training','开闭店复训 · 保留两次答卷','错题定位、章节复训与再次作答',input,[
      ['给我安排门店开闭店操作复训，尤其是营业结束后的数据核对。',{lead:'已固定课程《门店开闭店操作》v2.1，当前岗位为门店员工。先看第四章的责任人和记录要求，再提交答案。',sections:[section('学习路径',[],['顺序','章节','需要掌握'],[['1','第四章 · 营业数据核对','销售、退货、客流与库存记录'],['2','第四章 · 责任人确认','当前课程指定的复核岗位'],['3','课后练习','作答与原章节对应']])],sources:[{name:input.course,version:input.course_version,location:'第四章 · 营业数据核对'}],status:'done',statusText:'课程已定位'}],
      ['我选“任意访客”。',{lead:'本次答案未符合当前课程的评分依据，保留这次答卷并定位复训章节。',sections:[section('第一次作答',[],['课程版本','输入答案','分数','处理'],[[input.course_version,input.answer,first.output.score+' 分',first.output.status]]),section('复训提示',['回到第四章，核对课程中指定的负责岗位；完成复习后再提交新答案。'])],status:'review',statusText:'需要复训'}],
      ['复习后我改选“门店负责人”。请保留原来那次答案，不要直接覆盖。',{inputSnapshot:correctInput,lead:'已按同一课程版本记录第二次作答，原答案保持。两次记录分别对应其输入与评分结果。',sections:[section('答卷对照',[],['次序','答案','分数','状态'],[['第一次','任意访客',first.output.score+' 分','需要复训'],['第二次','门店负责人',next.output.score+' 分',next.output.status]])],sources:[{name:input.course,version:input.course_version,location:next.output.chapter}],nodes:sceneTrace('staff-training',correctInput,next,{status:'done'}),openProcess:true,status:'done',statusText:'本题已掌握'}],
      ['把我的复训完成情况整理一下，下一节仍按原课程版本走。',{inputSnapshot:correctInput,lead:'本题已完成“错误作答 → 对应章节复训 → 新答卷通过”的处理。下一课程继续独立确认版本与评分依据。',sections:[section('本次记录',[],['内容','状态'],[['第一次答卷','保留原答案与0分结果'],['复训章节','门店开闭店操作 v2.1 · 第四章'],['第二次答卷','保留新答案与100分结果'],['其他题目','未由本题结果代替通过']])],links:[link('岗位培训助手','A02',{agent:'staff-training'}),link('课程任务列表','O02')],status:'done',statusText:'复训记录完成'}]
    ],'本题已掌握');
  }

  function inventoryScene(caseId,slug){
    const c=SenlyBusinessV2.state().cases[caseId];if(!c)return null;
    const request=SenlyDomain.request(c),run=SenlyBusinessV2.state().runs[c.runId],fulfillment=c.fulfillment;
    const input={store_name:c.store,product_name:c.product,product_id:c.productId,unit:c.unit,available:c.available,target_stock:c.safety,in_transit:0,unit_price:c.price,source_version:c.sourceVersion,case_id:c.id};
    const caseLinks=[link('打开业务对象','I03',{case:c.id,run:c.runId}),link('查看原运行','R05',{run:c.runId})];
    const branch={
      frozen:{title:'批次冻结 · 44盒账面与实盘差异',summary:'隔离30、待盘点14、可用0',first:'这批口罩账面有44盒，为什么不能按44盒可用继续补货？',second:'已隔离30盒，另外14盒还没盘清。先分清账面、隔离、待盘和可用。',third:'列出需要门店和质量处理的事项，当前不要创建采购申请。',fourth:'保持冻结，等盘点和质量结论回来后再继续。',status:'blocked',statusText:'冻结待核查',next:'门店补齐14盒实盘记录；质量核对指定批次的处理要求。',rows:[['账面数量',c.physicalQuantity+' '+c.unit],['已隔离',c.quarantined+' '+c.unit],['待盘点',c.pendingCount+' '+c.unit],['确认可用',c.available+' '+c.unit],['采购申请','未创建']]},
      unknown:{title:'补货回执延迟 · 原请求继续查询',summary:'已写入1次、已查询2次、未重复提交',first:'鸿福店口罩申请没有回执，是不是再点一次提交？',second:'先不要重发。把原请求号、写入次数、查询记录和计费状态给我。',third:'区分“请求已发出”和“业务已接收”，按原请求继续核对。',fourth:'就查这个请求，等明确结果之后再决定下一步。',status:'unknown',statusText:'原回执未知',next:'按原请求查询回执；没有确定结果前不重复写入。',rows:[['原申请',request?.id],['原数量',request?.payload.quantity+' '+c.unit],['预计金额',currency(request?.payload.amount)],['写入次数',request?.writeAttempts+' 次'],['查询记录','已查询2次，原请求保持'],['业务单号',request?.receipt?.businessId||'待原系统回执']]},
      rejected:{title:'预算不足 · 1080元申请待补依据',summary:'可用预算640，保留原退回记录',first:'纱布补货被退回了，帮我查清具体原因和下一步。',second:'预算只能用640元，先比较跨店调拨与预算追加，不直接重提。',third:'把原申请、退回依据和需补材料列成清单。',fourth:'保留退回快照，等材料齐了再创建新的复核版本。',status:'blocked',statusText:'预算复核未通过',next:'补调拨比较和预算依据；新的申请参数再独立复核。',rows:[['原申请',request?.id],['建议数量',c.proposal.quantity+' '+c.unit],['申请金额',currency(request?.payload.amount)],['可用预算','¥640.00'],['差额','¥440.00'],['原状态','退回修改']]},
      revision:{title:'包装变更 · 80包批准与96包新申请',summary:'原批准保留，r2须独立复核',first:'棉签包装从20包一箱变为24包一箱，原来批了80包，能直接改96包吗？',second:'将原批准与新的包装计算放在一起，新旧参数不要混用。',third:'生成参数差异清单，指出哪一条审批可以用、哪一条不能用。',fourth:'新版本走独立复核，旧批准和旧请求继续保留。',status:'review',statusText:'r2 待独立复核',next:'复核当前96包、384元及r2参数，不能沿用80包的原批准。',rows:[['原请求',c.requests[0]?.id],['原批准参数','80 包 / ¥320.00'],['当前请求',request?.id],['当前申请参数','96 包 / ¥384.00'],['包装变化','20 包/箱 → 24 包/箱'],['原批准处理','保留，不用于新参数']]},
      split:{title:'分批履约 · 首批48盒与余量8盒',summary:'原申请56盒，原履约单继续跟进',first:'维C补了56盒，为什么仓库只有48盒发出？帮我核对余量。',second:'别把剩下8盒重新生成补货。看原单的发运和到店时间。',third:'把申请、首批、余量、预计到店和责任人串起来。',fourth:'继续跟进原履约单，门店签收后再核对最终数量。',status:'waiting',statusText:'余量待发运',next:'跟进原履约单8盒待发与预计到店时间；签收另记实收数量。',rows:[['申请数量',fulfillment?.ordered+' '+c.unit],['已发数量',fulfillment?.shipped+' '+c.unit],['待发余量',fulfillment?.backorder+' '+c.unit],['已收数量',fulfillment?.received+' '+c.unit],['原履约单',fulfillment?.id],['预计到店',fulfillment?.expectedAt]]},
      completed:{title:'签收完成 · 原单与费用归属核对',summary:'申请、发运、实收均24支',first:'这笔体温计已经签收，帮我核对申请、发运和实收是不是一致。',second:'周敏后来调岗了，原任务费用是不是要跟着改部门？',third:'保留历史成本中心，给我完成证据和费用归属说明。',fourth:'归档本次核查，后续补充另留记录，不重新开启这笔履约。',status:'done',statusText:'已完成，原记录保留',next:'保留原签收与计量记录；后续补充独立关联，原单不重开。',rows:[['原申请',request?.id],['申请数量',fulfillment?.ordered+' '+c.unit],['发运数量',fulfillment?.shipped+' '+c.unit],['实收数量',fulfillment?.received+' '+c.unit],['原接收回执',request?.receipt?.id],['费用归属','按调用发生时组织与成本中心保留']]},
      expired:{title:'审批过期 · 参数相同仍需新批准',summary:'36盒936元，原系统尚未写入',first:'手套补货参数没有变化，为什么审批过期后不能直接提交？',second:'帮我对比原批准参数和有效期，确认有没有向ERP写过。',third:'把需要重新复核的项目列出来，保留旧批准记录。',fourth:'等新的有效批准回来再继续，不重复使用过期审批。',status:'blocked',statusText:'审批已过期',next:'重新取得对当前参数有效的批准，再核验同一来源版本。',rows:[['原申请',request?.id],['申请数量',request?.payload.quantity+' '+c.unit],['申请金额',currency(request?.payload.amount)],['原批准有效期',c.approvals.at(-1)?.expiresAt],['写入次数',request?.writeAttempts+' 次'],['处理结论','参数相同，但批准已过期']]},
      partial:{title:'短少到货 · 30支发运与28支实收',summary:'差异2支，保留原收货凭证',first:'体温计到货少了2支，帮我核对申请、发运、签收和差异记录。',second:'先保留实收28支，不要改成应收数量；让仓库核查短少。',third:'整理差异、原单和接收证据，给门店与仓库分别列待办。',fourth:'等短少核查结果再处理，原实收和原单保持。',status:'review',statusText:'短少差异待处理',next:'仓库核对出库与交接，门店补差异证据；原实收保持28支。',rows:[['原履约单',fulfillment?.id],['申请数量',fulfillment?.ordered+' '+c.unit],['已发数量',fulfillment?.shipped+' '+c.unit],['实收数量',fulfillment?.received+' '+c.unit],['差异数量',(Number(fulfillment?.shipped||0)-Number(fulfillment?.received||0))+' '+c.unit],['业务状态',run?.business]]}
    }[c.scenarioKind]||null;if(!branch)return null;
    const nodes=[node('object','锁定门店与商品','输入','done',{case:c.id},{store:c.store,product:c.productId,batch:c.batch,unit:c.unit},'后续处理沿用这一业务对象。',caseLinks),node('snapshot','核对来源快照','工具','done',{version:c.sourceVersion},{available:c.available,target:c.safety},'保留本次来源，不混入其他门店的库存。'),node('facts','核对当前业务记录','核查','done',{run:c.runId},{proposal:c.proposal,request:request?{id:request.id,revision:request.revision,status:request.status,writeAttempts:request.writeAttempts}:null,fulfillment:fulfillment?{id:fulfillment.id,ordered:fulfillment.ordered,shipped:fulfillment.shipped,received:fulfillment.received}:null},c.note),node('branch','选择处理分支','分支',branch.status,{scenario:c.scenarioKind},{decision:branch.next},branch.next),node('guard','校验重复写入与终态','约束','done',{request:request?.id||null},{writeAttempts:request?.writeAttempts||0,terminal:c.scenarioKind==='completed'},c.scenarioKind==='unknown'?'仅查询原请求，不重发。':c.scenarioKind==='completed'?'原终态和原回执保持。':'参数、有效批准与原对象一并核对。'),node('handoff','岗位处理与凭据回传','人工',branch.status==='done'?'done':'waiting',{owner:c.owner},{nextAction:branch.next},branch.next),node('write','继续原系统处理','写入',branch.status==='done'?'done':'skipped',{request:request?.id||null},{receipt:request?.receipt?.id||null},branch.status==='done'?'已有原回执，保留原完成记录。':'本次会话未新增业务写入。')];
    const target=c.scenarioKind==='unknown'?'I08':fulfillment?'I09':'I03';
    return makeScene(slug,'inventory',branch.title,branch.summary,input,[
      [branch.first,{lead:`已定位 ${c.id}，${c.store}的${c.product}，批次 ${c.batch}。当前业务状态为“${run?.business||c.exception}”。`,sections:[section('当前对象',[],['字段','记录'],[['商品',c.productId+' · '+c.product],['单位',c.unit],['来源版本',c.sourceVersion],['业务异常',c.exception],['责任人',c.owner]])],status:'done',statusText:'对象已定位'}],
      [branch.second,{lead:c.note,sections:[section('关键数值与凭据',[],['核对项','当前记录'],branch.rows)],status:branch.status,statusText:branch.statusText}],
      [branch.third,{lead:branch.next,sections:[section('处理清单',[],['工作','当前结论','后续凭据'],[['业务对象与来源','已核对 '+c.id,c.sourceVersion],['异常处理',branch.statusText,branch.next],['原请求与执行','保留原记录',request?.id||'当前未创建请求']])],sources:[{name:'库存与业务原记录',version:c.sourceVersion,location:c.id+' / '+c.batch}],nodes,openProcess:true,links:caseLinks,status:branch.status,statusText:branch.statusText}],
      [branch.fourth,{lead:'本轮核查记录已经与原业务对象关联，未覆盖原请求、审批、实收或计量记录。',next:branch.next,links:[link(c.scenarioKind==='unknown'?'查看原请求回执':fulfillment?'查看原履约单':'进入原业务记录',target,{case:c.id,run:c.runId}),...(c.scenarioKind==='frozen'?[link('质量通知','Q02',{recall:'QC-V4-011'})]:[])],status:branch.status,statusText:branch.statusText}]
    ],branch.statusText);
  }

  function technicalScenes(){
    if(typeof SenlyTechnicalV8==='undefined')return [];
    const specs=[
      ['code-review','code-review-pr','PR-2841 合并前审查','固定提交、风险行号、CI 缺口与负责人复核。',[
        ['审查 PR-2841，先告诉我哪些问题会阻断合并。','已固定本次提交和流水线，按风险与测试证据整理合并检查结果。'],
        ['把高风险问题定位到文件和行号，说明怎么修改。','下面保留每条问题的文件、行号、原检查证据与负责人；建议尚未写入仓库。'],
        ['失败用例和覆盖率不足分别需要补什么？','CI 失败、未覆盖分支和契约回归分别列出，修复后需要对同一提交重新验证。'],
        ['整理给代码负责人的修复清单，保留原提交，不要合并。','修复清单已按本次输入形成；等待代码负责人确认，后续新提交会建立新的审查版本。']]],
      ['api-integration','api-contract-review','库存接口兼容核查','消费方版本、破坏性变化与 24 条回归用例。',[
        ['对比库存查询的提供方和消费方契约，看看能不能发布。','已固定测试环境与双方版本，先核对字段兼容性，再展开联调用例。'],
        ['哪些变化会影响老客户端，分别由谁处理？','字段类型与必填变化已对应到消费方和负责人，保留原始契约版本。'],
        ['把失败用例的预期、实际响应和 Trace 列出来。','本次 24 条回归逐条保留预期、实际结果、耗时及 Trace，失败项继续跟进。'],
        ['生成联调交接清单，等消费方适配和复测通过再发布。','当前结论与未通过用例已整理；接口版本、消费方适配和访问授权分别确认。']]],
      ['release-triage','release-incident-review','灰度发布异常排查','发布批次、指标变化、异常节点与回滚确认。',[
        ['分析 REL-20261108-017 灰度后的错误率和延迟变化。','已固定发布批次与观察时间窗，对照放量前后指标并保留原始链路样本。'],
        ['具体是哪些节点出问题，和本次变更有什么关联？','异常按节点、错误类型、服务版本和 Trace 分组；变更关联仍保留待验证结论。'],
        ['先列出恢复步骤和需要谁批准，不要直接回滚。','暂停放量、核对依赖和回滚前验证分别列出，执行仍等待相应负责人确认。'],
        ['整理一份故障交接记录，保留时间线和需要补充的证据。','已整理观察时间线、异常链路与恢复清单，原告警和业务回执状态保持。']]]
    ];
    return specs.map(([id,slug,title,summary,turns])=>{
      const a=agent(id),asset=skill(id);if(!a||!asset)return null;
      const input=clone(asset.example.input),result=outcome(id,input),detail=detailsFor(id,input,result.output),o=result.output;
      const overview=id==='code-review'?[['固定提交',input.head_commit],['变更文件',o.review_summary.files+' 个'],['高 / 中风险',o.review_summary.high_risk+' / '+o.review_summary.medium_risk],['测试缺口',o.review_summary.test_gaps+' 项'],['合并条件',o.review_summary.merge_gate]]:id==='api-integration'?[['固定契约',input.contract_revision],['字段变化',o.compatibility.changes+' 处'],['兼容影响',o.compatibility.breaking+' 处'],['回归通过',o.compatibility.passed+' / '+o.compatibility.cases],['发布条件',o.release_gate]]:[['发布批次',input.release_id],['错误率',o.impact.error_rate+'%'],['错误率变化',o.impact.error_rate_change_pp+' 个百分点'],['P95',o.impact.p95_ms+' ms'],['异常链路样本',o.impact.failed_traces+' / '+o.impact.trace_samples]];
      const handoff=id==='code-review'?o.findings.map(f=>[f.file+':'+f.line+' · '+f.title,f.owner,'待修复与复核']):id==='api-integration'?o.breaking_changes.map(c=>[c.field+' · '+c.reason,c.owner,'待消费方适配']):o.recovery_plan.map(p=>[p.action,p.owner,p.status]);
      const turnSections=index=>index===0?[section('当前结论',[],['核对项','本次结果'],overview),detail.sections[0]]:index===1?[detail.sections[1]]:index===2?[detail.sections[id==='release-triage'?3:2]]:[section('交接与后续',[detail.next],['处理事项','责任人','状态'],handoff),...(id==='release-triage'?[detail.sections[2]]:[])];
      return makeScene(slug,id,title,summary,input,turns.map(([question,lead],index)=>[question,{
        recordedAt:'2026-11-08 11:'+String(20+index*4).padStart(2,'0'),lead,openProcess:index===0,status:index===3?'waiting':'review',statusText:index===3?'待负责人确认':'待处理',
        inputSnapshot:clone(input),sections:clone(turnSections(index)),sources:clone(detail.sources),
        nodes:sceneTrace(id,input,result,{status:'waiting',note:detail.next}),next:detail.next,
        processCaption:'任务 → 研发范围 → 固定版本 → 证据核查 → 结果 → 负责人确认',
        links:[link('查看'+a.name,'A02',{agent:id}),link('查看技能资产','S02',{skill:a.skill,version:asset.version})]
      }]),'待负责人确认');
    }).filter(Boolean);
  }

  function buildTemplates(){return [financeScene(),dailyScene(),inventoryScene('INV-V4-4106','inventory-freeze'),knowledgeScene(),memberScene(),supplierScene(),replenishmentScene(),pharmacyScene(),trainingScene(),inventoryScene('INV-V4-4102','inventory-unknown'),inventoryScene('INV-V4-4101','inventory-partial'),inventoryScene('INV-V4-4103','inventory-budget'),inventoryScene('INV-V4-4104','inventory-revision'),inventoryScene('INV-V4-4107','inventory-split'),inventoryScene('INV-V4-4108','inventory-completed'),inventoryScene('INV-V4-4109','inventory-expired'),...technicalScenes()].filter(Boolean);}
  function accountScene(template,owner,id){
    const a=agent(template.agentId),record=clone(template);record.id=id;record.owner=owner;record.origin='conversation-v6';record.messages.forEach((m,index)=>{m.id=id+'-turn-'+(index+1);m.owner=owner;for(const step of m.story?.nodes||[])if(step.id==='scope'&&step.output?.owner)step.output.owner=owner;});
    record.context={owner,conversationId:id,scenarioSlug:template.slug,capability:a.id,agentId:a.id,lastAgentId:a.id,input:clone(record.messages.at(-1)?.input||template.input),inputs:{[a.id]:clone(record.messages.at(-1)?.input||template.input)},draft:{text:'',attachments:[]}};
    return record;
  }
  function seed(){
    const s=state();if(s.seeded)return;
    const owner=SenlyFeatures.ensureConversationOwner();s.templates=buildTemplates();
    const old=saved.conversations||[],legacy=old.filter(item=>/^history-\d+$/.test(item.id)&&item.messages?.every(m=>['sales','knowledge','inventory'].includes(m.kind)));
    if(legacy.length){
      const replacement=s.templates.map((template,index)=>accountScene(template,owner,'history-'+index));
      const legacyIds=new Set(legacy.map(item=>item.id));saved.conversations=[...old.filter(item=>!legacyIds.has(item.id)),...replacement];
      const current=replacement.find(item=>item.id===saved.currentConversation);if(current){saved.messages=clone(current.messages);SenlyProductV3.restoreConversationContext(current.context);}
      SenlyFeatures.saveConversationAccount();
    }
    s.seeded=true;s.seededAt=now();persist();
  }
  function templates(){seed();return clone(state().templates);}
  function openScene(slug){
    seed();SenlyFeatures.syncConversation();const owner=actor(),template=state().templates.find(item=>item.slug===slug);if(!template)return false;
    let record=(saved.conversations||[]).find(item=>item.owner===owner&&item.origin==='conversation-v6'&&item.slug===slug);
    if(!record){record=accountScene(template,owner,SenlyFeatures.conversationId());saved.conversations.unshift(record);}
    SenlyFeatures.historyPage=Math.floor(saved.conversations.indexOf(record)/8)+1;
    saved.currentConversation=record.id;saved.messages=clone(record.messages);SenlyProductV3.restoreConversationContext(record.context);SenlyFeatures.saveConversationAccount();persist();if(['W02','W03'].includes(active.screen_id))render();else go('W02');return true;
  }
  function continueTicket(question,ctx,form){
    const t=SenlyScenarioV4.state().tickets.find(item=>item.id===ctx.input?.ticket_id);if(!t)return false;
    const a=agent('member-service'),s=skill(a.id),r=t.request,unknown=r?.status==='回执待确认';
    const lead=unknown?'原发送请求仍待确认，继续查询原请求；当前草稿与原发送版本分开保留。':'继续核对原工单与渠道凭据。当前草稿需要客服确认，发送动作在原工单单独处理。';
    const rows=[['工单 / 订单',t.id+' / '+t.order],['当前草稿','r'+t.version],['原请求',r?.id||'未创建'],['原发送版本',r?'r'+r.version:'—'],['原请求状态',r?.status||'未发送'],['原发送次数',r?.attempts||0],['已查询次数',r?.queries||0],['原约定反馈时间',t.deadline]];
    const nodes=[node('ticket','定位原工单与订单','输入','done',{ticket:t.id},{order:t.order,source:t.sourceVersion},'工单、订单和资料版本保持。'),node('version','区分草稿与发送版本','核查','done',{draftVersion:t.version,requestVersion:r?.version},{request:r?.id,sentAttempts:r?.attempts||0},'当前草稿不覆盖原已发出请求。'),node('receipt','读取原渠道回执','工具',unknown?'unknown':'done',{request:r?.id||null},{status:r?.status||'未发送',receipt:r?.receipt||null,queries:r?.queries||0},lead,[link('查看原请求回执','C05',{ticket:t.id})]),node('next','物流与时效复核','人工','waiting',{deadline:t.deadline,owner:t.owner},{action:'核对最新物流并更新下一次反馈时间'},'物流事实、答复版本与渠道回执分别更新。')];
    const m={id:SenlyFeatures.conversationId()+'-turn',kind:'product-agent',owner:actor(),question,agentId:a.id,agentVersion:a.version,skillVersion:s.version,capability:ctx.capability,input:clone(ctx.input),result:{status:'原工单核查',output:null,errors:[]},at:now(),story:{recordId:'TICKET-'+t.id,status:unknown?'unknown':'review',statusText:unknown?'原回执待确认':'待客服核查',lead,sections:[section('原工单与渠道状态',[],['核对项','当前记录'],rows)],nodes,openProcess:true,next:'回到原工单核对第三个包裹；更新反馈时限，保留原渠道请求。',links:[link('进入这条工单','C02',{ticket:t.id}),link('查看原请求','C05',{ticket:t.id})]}};
    saved.messages.push(m);ctx.draft.text='';form.elements.message.value='';SenlyFeatures.syncConversation();persist();render();const messages=document.querySelector('#messages');if(messages)messages.scrollTop=messages.scrollHeight;return true;
  }
  function continueCase(question,ctx,agentId,form){
    if(!ctx.scenarioSlug||ctx.draft?.attachments?.length||!saved.messages.at(-1)?.story)return false;
    if(ctx.scenarioSlug==='member-split'&&agentId==='member-service')return continueTicket(question,ctx,form);
    if(agentId!=='inventory')return false;
    const id=ctx.input?.case_id,c=id&&SenlyBusinessV2.state().cases[id];if(!c)return false;
    const request=SenlyDomain.request(c),run=SenlyBusinessV2.state().runs[c.runId],a=agent(agentId),s=skill(agentId),requestStates={pending:'待复核',approved:'已批准',rejected:'退回修改',deferred:'暂缓',unknown:'回执未知',accepted:'原系统已接收',completed:'已完成',superseded:'已有新版本'};
    const isUnknown=request?.status==='unknown',isTerminal=request?.status==='completed',frozen=c.scenarioKind==='frozen'&&!request;
    const lead=isUnknown?'当前仍是原请求回执未知，继续按原请求查询；本轮没有重复提交。':isTerminal?'当前原业务已完成，原申请、实收和回执保持；后续补充需要独立关联处理。':frozen?'当前批次仍需盘点与质量确认，已隔离和待盘数量不会被计入确认可用量。':'当前申请继续按保存的参数和批准状态处理。需要改变数量、包装或依据时，进入对应业务对象修订并重新复核。';
    const status=isUnknown?'unknown':isTerminal?'done':frozen?'blocked':'review',target=isUnknown?'I08':c.fulfillment?'I09':'I03';
    const rows=[['业务对象',c.id],['商品与单位',c.product+' / '+c.unit],['来源版本',c.sourceVersion],['当前申请',request?.id||'未创建'],['申请状态',request?requestStates[request.status]||request.status:'等待盘点与质量确认'],['原写入次数',request?.writeAttempts||0],['原回执',request?.receipt?.id||'暂无确认回执']];
    if(frozen)rows.push(['账面 / 隔离 / 待盘 / 可用',`${c.physicalQuantity} / ${c.quarantined} / ${c.pendingCount} / ${c.available} ${c.unit}`]);
    if(c.fulfillment)rows.push(['申请 / 发运 / 实收',`${c.fulfillment.ordered} / ${c.fulfillment.shipped} / ${c.fulfillment.received} ${c.unit}`]);
    const nodes=[node('object','定位原业务对象','输入','done',{case:c.id},{run:c.runId,source:c.sourceVersion},'原业务对象和来源版本保持。'),node('state','读取当前申请状态','核查','done',{request:request?.id||null},{state:request?.status||'未创建',writeAttempts:request?.writeAttempts||0},'本轮读取保存的业务状态，不创建新的业务写入。'),node('guard','核验当前处理分支','分支',status,{scenario:c.scenarioKind},{business:run?.business,receipt:request?.receipt||null},lead),node('next','回到原业务处理','人工',isTerminal?'done':'waiting',{owner:c.owner},{target:q(target,{case:c.id,run:c.runId})},lead,[link('查看原业务记录',target,{case:c.id,run:c.runId})])];
    const m={id:SenlyFeatures.conversationId()+'-turn',kind:'product-agent',owner:actor(),question,agentId,agentVersion:a.version,skillVersion:s.version,capability:ctx.capability,input:clone(ctx.input),result:{status:'原对象核查',output:null,errors:[]},at:now(),story:{recordId:'CASE-'+c.id,status,statusText:request?requestStates[request.status]||request.status:c.exception,lead,sections:[section('当前对象与凭据',[],['核对项','当前记录'],rows)],nodes,openProcess:true,next:lead,links:[link('进入原业务记录',target,{case:c.id,run:c.runId}),link('查看原运行','R05',{run:c.runId})]}};
    saved.messages.push(m);ctx.draft.text='';form.elements.message.value='';SenlyFeatures.syncConversation();persist();render();const messages=document.querySelector('#messages');if(messages)messages.scrollTop=messages.scrollHeight;return true;
  }
  function historyHtml(sessions,page=1){
    const query=(SenlyFeatures.historyQuery||'').trim().toLowerCase(),filtered=query?sessions.filter(item=>[item.title,item.summary,agent(item.agentId)?.name,...(item.messages||[]).map(m=>m.question)].filter(Boolean).join(' ').toLowerCase().includes(query)):sessions;
    const pages=Math.max(1,Math.ceil(filtered.length/8)),current=Math.min(Math.max(1,page),pages),items=filtered.slice((current-1)*8,current*8);SenlyFeatures.historyPage=current;
    return `<div class="conversation6-history-head"><strong>会话记录</strong><span>${sessions.length}</span></div><label class="conversation6-history-search">${icon('search')}<input type="search" data-conversation6-search aria-label="搜索会话记录" placeholder="搜索会话" value="${e(SenlyFeatures.historyQuery||'')}"></label><div class="conversation6-history-list">${items.map(item=>{const a=agent(item.agentId||item.messages?.find(m=>m.agentId)?.agentId),count=item.messages?.length||0;return `<button type="button" class="history-item ${item.id===saved.currentConversation?'selected':''}" data-conversation="${e(item.id)}" title="${e(item.title)}"><span class="conversation6-history-title">${a?icon(a.icon):icon('messages-square')}<strong>${e(item.title)}</strong></span>${item.summary?`<span class="conversation6-history-preview">${e(item.summary)}</span>`:''}<small><span>${e(a?.name||'工作对话')} · ${count} 轮</span><time>${e(item.date?.slice(5)||'')}</time></small></button>`;}).join('')||'<div class="conversation6-history-empty">'+icon('search')+'<strong>没有匹配会话</strong><p>换个关键词，或从右侧开始一项工作。</p></div>'}</div><div class="conversation6-history-footer"><span>${query?'匹配 '+filtered.length+' 个':'最近 '+sessions.length+' 个会话'}</span>${pages>1?`<div><button type="button" class="icon-button" data-conversation6-page="${current-1}" ${current===1?'disabled':''} aria-label="上一页会话">${icon('arrow-up')}</button><span>${current}/${pages}</span><button type="button" class="icon-button" data-conversation6-page="${current+1}" ${current===pages?'disabled':''} aria-label="下一页会话">${icon('arrow-up')}</button></div>`:''}</div>`;
  }
  function welcomeHtml(){
    const records=state().templates,ids=['reconciliation','daily-report','inventory','knowledge','member-service','supplier-check','replenishment','pharmacy','staff-training','code-review','api-integration','release-triage'];
    return `<div class="conversation-welcome conversation6-welcome"><div class="conversation6-welcome-title">${ip('chat-character')}<div><h2>和 Senly 开始一项工作</h2><p>选择任务，查看资料、处理过程与后续事项</p></div></div><div class="conversation6-start-grid">${ids.map(id=>{const a=agent(id),scene=records.find(item=>item.agentId===id);return scene?`<button type="button" class="conversation6-start-card" data-conversation6-scene="${e(scene.slug)}"><span class="conversation6-start-icon">${icon(a.icon)}</span><span><strong>${e(scene.title)}</strong><small>${e(scene.summary)}</small><em>${e(a.name)} · ${scene.messages.length} 轮对话</em></span>${icon('arrow-up')}</button>`:'';}).join('')}</div><p class="conversation6-welcome-foot">也可以直接描述工作目标，或在输入区选择智能体并添加业务资料。</p></div>`;
  }
  function ownedMessage(id){const m=(saved.messages||[]).find(item=>item.id===id);return m&&(!m.owner||m.owner===actor())?m:null;}
  function messageNodes(m){return m.story?.nodes||m.process?.nodes||ruleNodes(m);}
  function showNode(messageId,nodeId){
    const m=ownedMessage(messageId),n=m&&messageNodes(m).find(item=>item.id===nodeId);if(!n)return false;
    const a=agent(m.agentId);modal(n.title,`<div class="conversation6-node-detail"><div class="conversation6-detail-meta"><span>${e(a.name)}</span><span>${e(n.kind)}</span>${badge(n.status)}</div><p>${e(n.note)}</p><div class="conversation6-io-grid"><section><h3>输入与依据</h3><pre data-user-content>${e(JSON.stringify(redact(n.input),null,2))}</pre></section><section><h3>输出与状态</h3><pre data-user-content>${e(JSON.stringify(redact(n.output),null,2))}</pre></section></div><div class="conversation6-links">${linksHtml(n.links)}</div><p class="caption">${e(m.story?.recordId||m.runId||m.id)} · ${e(m.at)}</p></div>`);return true;
  }
  function showTrace(messageId){
    const m=ownedMessage(messageId);if(!m)return false;const nodes=messageNodes(m),a=agent(m.agentId);modal(a.name+' · 处理记录',`<div class="conversation6-trace-detail"><div class="conversation6-detail-meta"><strong>${e(m.story?.recordId||m.runId||m.id)}</strong><span>${nodes.length} 个步骤</span></div><p>${e(m.question)}</p>${nodes.map((n,index)=>`<details class="conversation6-trace-row" ${index===0?'open':''}><summary><span>${index+1}. ${e(n.title)}</span>${badge(n.status)}</summary><p>${e(n.note)}</p><div class="conversation6-io-grid"><section><h4>输入与依据</h4><pre data-user-content>${e(JSON.stringify(redact(n.input),null,2))}</pre></section><section><h4>输出与状态</h4><pre data-user-content>${e(JSON.stringify(redact(n.output),null,2))}</pre></section></div>${linksHtml(n.links)}</details>`).join('')}<div class="conversation6-links">${linksHtml([link('智能体详情','A02',{agent:a.id}),link('Skill 资产','S02',{skill:a.skill})])}${m.runId?`<a class="text-button" href="${q('R05',{run:m.runId})}">原运行记录 ${icon('arrow-up')}</a>`:''}</div></div>`);return true;
  }
  function updateHistorySearch(value,position){
    SenlyFeatures.historyQuery=value;SenlyFeatures.historyPage=1;render();const field=document.querySelector('[data-conversation6-search]');if(field){field.focus();try{field.setSelectionRange(position,position);}catch(_){}}
  }
  function dispose(){if(searchTimer)clearTimeout(searchTimer);searchTimer=null;composing=false;}
  document.addEventListener('click',event=>{const target=event.target.closest('[data-conversation6-scene],[data-conversation6-node],[data-conversation6-trace],[data-conversation6-page]');if(!target)return;event.preventDefault();event.stopPropagation();if(target.dataset.conversation6Scene)openScene(target.dataset.conversation6Scene);else if(target.dataset.conversation6Node)showNode(target.dataset.conversation6Message,target.dataset.conversation6Node);else if(target.dataset.conversation6Trace)showTrace(target.dataset.conversation6Trace);else{SenlyFeatures.historyPage=Number(target.dataset.conversation6Page)||1;render();}});
  document.addEventListener('compositionstart',event=>{if(event.target.matches('[data-conversation6-search]')){composing=true;if(searchTimer)clearTimeout(searchTimer);}});
  document.addEventListener('compositionend',event=>{if(event.target.matches('[data-conversation6-search]')){composing=false;const field=event.target,value=field.value,position=field.selectionStart;searchTimer=setTimeout(()=>{if(document.contains(field))updateHistorySearch(value,position);},180);}});
  document.addEventListener('input',event=>{const field=event.target;if(!field.matches('[data-conversation6-search]')||composing)return;if(searchTimer)clearTimeout(searchTimer);const value=field.value,position=field.selectionStart;searchTimer=setTimeout(()=>{if(document.contains(field))updateHistorySearch(value,position);},180);});
  document.addEventListener('keydown',event=>{const field=event.target;if(field.matches('[data-conversation6-search]')&&event.key==='Enter'&&!composing){event.preventDefault();if(searchTimer)clearTimeout(searchTimer);updateHistorySearch(field.value,field.selectionStart);}});
  return {seed,templates,openScene,continueCase,historyHtml,welcomeHtml,storyHtml,liveSections,enrichRun,showNode,showTrace,ruleNodes,detailsFor,dispose};
})();
