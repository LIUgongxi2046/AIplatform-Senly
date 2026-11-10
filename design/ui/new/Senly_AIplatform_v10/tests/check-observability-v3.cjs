'use strict';
const {createApp}=require('./dom-harness.cjs');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const a=await createApp(),w=a.w,d=w.document,E=a.evaluate,results=[];
 const wait=()=>new Promise(resolve=>setTimeout(resolve,8));
 const q=selector=>{const node=d.querySelector(selector);assert.ok(node,'Missing '+selector);return node;};
 const click=async selector=>{q(selector).click();await wait();};
 const submit=async(id,fields)=>{const form=q('#'+id);for(const[key,value]of Object.entries(fields)){const el=form.elements.namedItem(key);assert(el,'Missing field '+key);if(el.type==='checkbox')el.checked=!!value;else el.value=value;}form.requestSubmit();await wait();};
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.message});}};
 E("SenlyBusinessV2.context().workbench='developer'");
 await test('Agent and model health are visible in the same observation overview',async()=>{
  await a.goto('V01');const text=q('main').textContent;assert(text.includes('Agent 健康'));assert(text.includes('模型服务'));assert(text.includes('故障所在环节'));assert(text.includes('可追踪运行'));
 });
 await test('Agent, source and date controls change the displayed record cohort',async()=>{
  await submit('obs-filter-form',{agent:'会员服务助手',system:'CRM',from:'2026-11-07',to:'2026-11-07'});
  assert(E("SenlyObserveV3.traces().length>0&&SenlyObserveV3.traces().every(t=>t.agent==='会员服务助手'&&t.system==='CRM')"));
  await submit('obs-filter-form',{from:'2026-11-08',to:'2026-11-08'});assert.equal(E('SenlyObserveV3.traces().length'),0);assert(q('main').textContent.includes('当前范围暂无运行'));
  await click('[data-observe-action="reset-filters"]');
 });
 await test('a failed Run opens the correct failing node and retains identity across node details',async()=>{
  await a.goto('R05?run=RUN-1107-0860');assert(q('main').textContent.includes('ERP_READ_TIMEOUT'));assert(q('.obs-node-inspector h2').textContent.includes('查询库存快照'));
  await click('.obs-node-row[data-span="SPAN-RUN-1107-0860-route"]');assert.equal(q('.obs-node-inspector h2').textContent,'理解任务与选择能力');
  await click('.obs-node-inspector a[href^="#R06"]');assert.equal(E('active.screen_id'),'R06');assert.equal(E('SenlyBusinessV2.run().id'),'RUN-1107-0860');assert(q('main').textContent.includes('SPAN-RUN-1107-0860-route'));
  await a.goto('R06?run=RUN-1107-0839&span=SPAN-RUN-1107-0839-compose');assert(q('main').textContent.includes('会员咨询智能回复'));assert(!q('main').textContent.includes('ERP_READ_TIMEOUT'));
 });
 await test('node alerts can be claimed and closed only with a review record, without rewriting the failed Run',async()=>{
  const item=E("SenlyObserveV3.alerts({all:true}).find(a=>a.runId==='RUN-1107-0860')");
  await a.goto('V04?run='+item.runId+'&span='+item.nodeId+'&alert='+item.id);await click('[data-observe-action="claim"]');
  assert.equal(E(`SenlyObserveV3.state().records[${JSON.stringify(item.id)}].owner`),'赵诚');
  const before=E("JSON.stringify(SenlyBusinessV2.state().runs['RUN-1107-0860'])");
  await submit('obs-alert-form',{status:'已解决',owner:'赵诚',note:'完成上游连接修复',evidence:'',verified:false});assert(q('#toast').textContent.includes('复验'));
  assert.notEqual(E(`SenlyObserveV3.state().records[${JSON.stringify(item.id)}].status`),'已解决');
  await submit('obs-alert-form',{status:'已解决',owner:'赵诚',note:'连接和响应复验通过',evidence:'VERIFY-1108-001',verified:true});
  assert.equal(E(`SenlyObserveV3.state().records[${JSON.stringify(item.id)}].status`),'已解决');assert.equal(E("JSON.stringify(SenlyBusinessV2.state().runs['RUN-1107-0860'])"),before);
 });
 await test('recovery creates a linked queued Run while the original failure and write state are retained',async()=>{
  const item=E("SenlyObserveV3.alerts({all:true}).find(a=>a.runId==='RUN-1107-0835')");
  await a.goto('V04?run='+item.runId+'&span='+item.nodeId+'&alert='+item.id);const before=E("JSON.stringify(SenlyBusinessV2.state().runs['RUN-1107-0835'])");
  await click('[data-observe-action="recovery-preview"]');assert(q('#dialog').open);await submit('obs-recovery-form',{note:'补齐来源字段，核对同一批次的检查点'});
  assert.equal(E('SenlyBusinessV2.run().parentRun'),'RUN-1107-0835');assert.equal(E('SenlyBusinessV2.run().runtime'),'排队中');assert.equal(E("JSON.stringify(SenlyBusinessV2.state().runs['RUN-1107-0835'])"),before);
 });
 await test('unknown write alert points to the same request query and never offers resubmission',async()=>{
  E("const obsCase=SenlyBusinessV2.state().cases['INV-0248'];SenlyDomain.createRequest(obsCase,'李晓晴');SenlyDomain.decide(obsCase,'approve','核对数量','陈嘉宁');SenlyDomain.submit(obsCase,'unknown');SenlyBusinessV2.syncCaseRun(obsCase)");
  const items=E("SenlyObserveV3.alerts({all:true}).filter(a=>a.code==='ERP_RECEIPT_UNKNOWN')");assert(items.some(item=>item.runId===E('obsCase.runId')));
  for(const item of items){
   const caseId=E(`SenlyBusinessV2.state().runs[${JSON.stringify(item.runId)}].caseId`);assert(caseId);
   const original=E(`({id:SenlyDomain.request(SenlyBusinessV2.state().cases[${JSON.stringify(caseId)}]).id,attempts:SenlyDomain.request(SenlyBusinessV2.state().cases[${JSON.stringify(caseId)}]).writeAttempts})`);
   await a.goto('V04?run='+item.runId+'&span='+item.nodeId+'&alert='+item.id);
   const link=q('a[href^="#I08?case="]');assert(link.href.includes(caseId));assert.equal(d.querySelector('[data-observe-action="recovery-preview"]'),null);
   link.click();await wait();assert.equal(E('active.screen_id'),'I08');assert.equal(E('SenlyDomain.request(SenlyBusinessV2.case()).id'),original.id);assert.equal(E('SenlyDomain.request(SenlyBusinessV2.case()).writeAttempts'),original.attempts);
  }
  assert.equal(E('SenlyDomain.request(obsCase).writeAttempts'),1);
 });
 await test('missing Run and foreign span deep links show a record error instead of another task',async()=>{
  await a.goto('R06?run=RUN-1107-0839&span=SPAN-RUN-1107-0860-read');assert(q('main').textContent.includes('节点不属于当前任务'));assert(!q('main').textContent.includes('ERP_READ_TIMEOUT'));
  await a.goto('R05?run=RUN-NOT-FOUND');assert(q('main').textContent.includes('运行记录不存在'));assert(!d.querySelector('.obs-node-row'));
 });
 await test('all waiting categories drill down from the overview using the same count',async()=>{
  await a.goto('V01');await click('[data-observe-action="reset-filters"]');const waiting=E('SenlyObserveV3.dashboardSummary().waiting');
  await click('[data-observe-action="waiting-runs"]');assert.equal(E('active.screen_id'),'V02');assert.equal(E('SenlyObserveV3.traces().length'),waiting);
 });
 const report={type:'jsdom DOM event integration with existing chart/editor/geometry adapters; not browser visual or service integration',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,uncaught:a.errors,results};
 fs.writeFileSync(a.root+'/tests/observability-dom-v3-results.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));a.dom.window.close();if(report.failed||report.uncaught.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
