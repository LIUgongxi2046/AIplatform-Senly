'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const {createApp}=require('./dom-harness.cjs');
const {queryWithSource,sameDestination}=require('./route-targets-v9.cjs');

(async()=>{
 const a=await createApp(),w=a.w,d=w.document,E=a.evaluate,results=[];
 const read=expression=>JSON.parse(E('JSON.stringify('+expression+')'));
 const wait=(ms=15)=>new Promise(resolve=>setTimeout(resolve,ms));
 const q=selector=>{const n=queryWithSource(d,selector);assert(n,'Missing '+selector);return n;};
 const click=async selector=>{q(selector).click();await wait();};
 const msg=()=>read('saved.messages.at(-1)');
 const runCount=()=>E('Object.keys(SenlyBusinessV2.state().runs).length');
 const sha=value=>crypto.createHash('sha256').update(value).digest('hex');
 const fresh=async()=>{E('SenlyFeatures.newConversation()');await wait();};
 const scene=async slug=>{await a.goto('W02');assert(E('SenlyConversationV6.openScene('+JSON.stringify(slug)+')'));await wait();};
 const choose=async id=>{const field=q('#chat-form').elements.capability;field.value=id;field.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();};
 const send=async text=>{const form=q('#chat-form');form.elements.message.value=text;form.requestSubmit();await wait();return msg();};
 const role=async value=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(value)+')');await wait();await a.goto('W02');};
 const close=async()=>{await click('#dialog [data-action="close"]');assert.equal(q('#dialog').open,false);};
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
 const originals={calls:E('JSON.stringify(SenlyBusinessV2.allCalls())'),ledger:E('JSON.stringify(SenlyPeopleV4.ledger())'),cases:E('JSON.stringify(SenlyBusinessV2.state().cases)'),terminal:E('JSON.stringify(SenlyScenarioV4.state().tickets.find(t=>t.id==="CS-1107-0066"))')};
 const templates=read('SenlyConversationV6.templates()');
 const initialRuns=runCount();

 await test('首次迁移形成 19 组四轮记录，覆盖原9个与新增3个 Agent，并保留一次性版本标记',()=>{
  assert.equal(templates.length,19);assert.equal(new Set(templates.map(t=>t.agentId)).size,12);assert.equal(E('saved.conversations.length'),19);
  assert(E('saved.conversationV6.seeded&&saved.conversationV6.schemaVersion===1'));
  for(const t of templates){assert.equal(t.messages.length,4);assert.equal(new Set(t.messages.map(m=>m.question)).size,4);assert(t.messages.some(m=>m.story.nodes?.length>=7),t.slug);assert(t.messages.every(m=>m.agentId===t.agentId));}
  assert(E('saved.conversations.every(c=>c.owner==="李晓晴"&&c.messages.every(m=>m.owner==="李晓晴"))'));
  const before=E('JSON.stringify(saved.conversations)');E('SenlyConversationV6.seed()');assert.equal(E('JSON.stringify(saved.conversations)'),before);
 });
 await test('初始化及重复 seed 不增加业务 Run、原调用或周期用量',()=>{
  assert.equal(initialRuns,57);assert.equal(E('SenlyBusinessV2.allCalls().length'),57);assert.equal(E('SenlyPeopleV4.ledger().length'),2211);
  assert.equal(E('SenlyPeopleV4.totals().calls'),10205);assert.equal(E('SenlyPeopleV4.totals().adopted'),9348);assert.equal(E('SenlyPeopleV4.totals().costCents'),538160);
  assert.equal(sha(originals.calls),'8d58e50e88be55dcf49755207ffb18c7e1194d2a04e59b149ebbc5ba84793b11');assert.equal(sha(originals.ledger),'d61154361184d209f04c6c0a8724adb1fec5e876c1fd38a54af354a390623888');
 });
 await a.goto('W02');
 await test('会话搜索按任务标题、摘要和 Agent 名匹配，分页与空结果可恢复',async()=>{
  assert.equal(d.querySelectorAll('.conversation-history [data-conversation]').length,8);
  await click('[data-conversation6-page="2"]');assert.equal(E('SenlyFeatures.historyPage'),2);assert.equal(d.querySelectorAll('.conversation-history [data-conversation]').length,8);
  let field=q('[data-conversation6-search]');field.value='药师资料助手';field.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true}));await wait();
  assert.equal(d.querySelectorAll('.conversation-history [data-conversation]').length,1);assert.match(q('.conversation-history .history-item').textContent,/药事资料包/);assert.equal(E('SenlyFeatures.historyPage'),1);
  field=q('[data-conversation6-search]');field.value='不存在的业务对象';field.dispatchEvent(new w.Event('input',{bubbles:true}));await wait(220);assert.equal(d.querySelectorAll('.conversation-history [data-conversation]').length,0);assert(q('.conversation6-history-empty'));
  field=q('[data-conversation6-search]');field.value='';field.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true}));await wait();assert.equal(d.querySelectorAll('.conversation-history [data-conversation]').length,8);
 });
 await test('中文组合输入过程中不重绘，完成后保留焦点并筛选正确对象',async()=>{
  const field=q('[data-conversation6-search]');field.focus();field.dispatchEvent(new w.CompositionEvent('compositionstart',{bubbles:true}));field.value='回执';field.dispatchEvent(new w.Event('input',{bubbles:true}));await wait(220);assert.equal(q('[data-conversation6-search]'),field);
  field.dispatchEvent(new w.CompositionEvent('compositionend',{bubbles:true}));await wait(220);assert.equal(d.activeElement,q('[data-conversation6-search]'));assert.match(q('.conversation-history').textContent,/回执/);
  const next=q('[data-conversation6-search]');next.value='';next.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true}));await wait();
 });

 for(const template of templates)await test('历史进入完整内容与节点详情：'+template.title,async()=>{
  await scene(template.slug);
  assert.equal(d.querySelectorAll('.conversation6-story').length,4);assert.equal(read('SenlyProductV3.exportConversationContext()').agentId,template.agentId);assert.equal(q('#chat-form').elements.capability.value,template.agentId);
  const savedRecord=read('saved.conversations.find(c=>c.id===saved.currentConversation)');assert.equal(savedRecord.title,template.title);assert.equal(savedRecord.messages.length,4);
  for(const m of read('saved.messages')){assert(q('[data-conversation6-turn="'+m.id+'"]'));assert.equal(m.agentId,template.agentId);}
  const process=q('.conversation6-process');assert(process.hasAttribute('open'));process.open=false;assert.equal(process.open,false);process.open=true;
  const node=q('[data-conversation6-node]'),id=node.dataset.conversation6Message,nodeId=node.dataset.conversation6Node;
  const expected=read('saved.messages.find(m=>m.id==='+JSON.stringify(id)+').story.nodes.find(n=>n.id==='+JSON.stringify(nodeId)+')');node.click();await wait();
  assert(q('#dialog').open);assert.equal(q('#dialog h2').textContent,expected.title);assert.match(q('#dialog').textContent,/输入与依据/);assert.match(q('#dialog').textContent,/输出与状态/);
  assert.equal(q('#dialog .conversation6-io-grid pre').textContent,JSON.stringify(expected.input,null,2));await close();
  await click('[data-conversation6-trace]');assert(q('#dialog').open);assert.equal(d.querySelectorAll('#dialog .conversation6-trace-row').length,read('saved.messages.find(m=>m.id==='+JSON.stringify(id)+').story.nodes.length'));await close();
  assert.equal(q('#content').dataset.page,'W02');
 });
 await test('财务差异由实际八对八输入计算，缺单和独立调整不互相抵消',async()=>{
  await scene('finance-close');const input=read('saved.messages[2].input');const o=read('SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot("reconciliation-review"),'+JSON.stringify(input)+').output');
  assert.equal(o.difference_count,4);assert.equal(o.business_total,157458);assert.equal(o.settlement_total,156890);assert.equal(o.difference,568);assert.deepEqual(o.differences.map(x=>x.id),['SO-1002','SO-1005','SO-1007','SET-ADJ-009']);
  const n=read('saved.messages[2].story.nodes.find(n=>n.id==="evaluate")');assert.deepEqual(n.output,o);for(const id of o.differences.map(x=>x.id))assert(q('#messages').textContent.includes(id));
 });
 await test('日报包含八店来源并仅汇总六店，排除项与下降门店有独立后续',async()=>{
  await scene('regional-report');const input=read('saved.messages[2].input');assert.equal(input.net_sales,449410);assert.equal(input.orders,5943);assert.equal(input.source_version,'ERP-CLOSE-20261107-R2');
  const text=q('#messages').textContent;assert.match(text,/未闭店/);assert.match(text,/来源待更新/);assert.match(text,/广州越秀中山店/);assert.match(text,/佛山禅城祖庙店/);assert.match(text,/不计入已结算合计/);
 });
 await test('复训保留两次答案与评分，恢复会话沿用第二次输入而非错误答案',async()=>{
  await scene('staff-retraining');assert.equal(read('saved.messages[1].input').answer,'任意访客');assert.equal(read('saved.messages[2].input').answer,'门店负责人');assert.equal(read('SenlyProductV3.exportConversationContext()').input.answer,'门店负责人');
  assert.match(q('#messages').textContent,/0 分/);assert.match(q('#messages').textContent,/100 分/);const next=await send('继续');assert.equal(next.result.output.score,100);assert.equal(next.input.answer,'门店负责人');
 });
 const guarded=[['inventory-freeze','INV-V4-4106','blocked',/44 \/ 30 \/ 14 \/ 0/],['inventory-unknown','INV-V4-4102','unknown',/没有重复提交/],['inventory-completed','INV-V4-4108','done',/原业务已完成/],['inventory-expired','INV-V4-4109','review',/当前申请/],['inventory-partial','INV-V4-4101','review',/30 \/ 30 \/ 28/]];
 for(const[slug,caseId,status,pattern]of guarded)await test('历史继续提问保持原对象和写入边界：'+slug,async()=>{
  await scene(slug);const before=E('JSON.stringify(SenlyBusinessV2.state().cases['+JSON.stringify(caseId)+'])'),beforeRuns=runCount(),m=await send('继续核查这个原任务，先保留当前记录');
  assert.equal(m.input.case_id,caseId);assert.equal(m.story.status,status);assert.match(q('#messages').textContent,pattern);assert.equal(runCount(),beforeRuns);assert.equal(E('JSON.stringify(SenlyBusinessV2.state().cases['+JSON.stringify(caseId)+'])'),before);
  assert(q('a[href="#R05?run=RUN-'+caseId+'"]'));assert.equal(m.runId,undefined);
 });
 await test('库存场景保留预算、版本、履约与审批的不同分支和数值',async()=>{
  const expectations=[['inventory-budget',/1080元|1,080\.00/,/640/],['inventory-revision',/80 包 \/ ¥320.00/,/96 包 \/ ¥384.00/],['inventory-split',/48 盒/,/8 盒/],['inventory-expired',/审批已过期/,/0 次/]];
  for(const[slug,one,two]of expectations){await scene(slug);assert.match(q('#messages').textContent,one);assert.match(q('#messages').textContent,two);}
 });
 await test('拆单工单的草稿 r3 与原发送 r2 分开，继续查询不改渠道请求或新建运行',async()=>{
  await scene('member-split');assert.match(q('#messages').textContent,/r3，尚未发送/);assert.match(q('#messages').textContent,/原发送版本r2/);assert.match(q('#messages').textContent,/2026-11-07 15:30/);
  const before=E('JSON.stringify(SenlyScenarioV4.state().tickets.find(t=>t.id==="CS-V4-4201"))'),count=runCount(),m=await send('继续查询原请求，不要重复发送');assert.equal(m.story.recordId,'TICKET-CS-V4-4201');assert.equal(m.story.status,'unknown');assert.equal(runCount(),count);assert.equal(E('JSON.stringify(SenlyScenarioV4.state().tickets.find(t=>t.id==="CS-V4-4201"))'),before);assert.match(q('#messages').textContent,/MSG-V4-4201-r2/);
 });
 await test('知识任务继续沿用原问题与引用范围，不将“继续”当成新的未知问题',async()=>{
  await scene('knowledge-evidence');const original=read('SenlyProductV3.exportConversationContext()').input.question,m=await send('继续');assert.equal(m.input.question,original);assert(m.result.output.citations.length>0);
 });
 await test('历史库存链接实际进入该 Case 及 Run；返回对话仍是原会话',async()=>{
  await scene('inventory-unknown');const conversation=E('saved.currentConversation');await click('a[href="#I08?case=INV-V4-4102&run=RUN-INV-V4-4102"]');
  assert.equal(q('#content').dataset.page,'I08');assert.equal(E('SenlyBusinessV2.case().id'),'INV-V4-4102');assert(q('#content').textContent.includes('INV-V4-4102'));
  await a.goto('W02');assert.equal(E('saved.currentConversation'),conversation);await click('a[href="#R05?run=RUN-INV-V4-4102"]');assert.equal(q('#content').dataset.page,'R05');assert.equal(E('SenlyBusinessV2.run().id'),'RUN-INV-V4-4102');assert(q('#content').textContent.includes('RUN-INV-V4-4102'));
 });
 await test('客服、供应商与知识引用携带实际对象标识，未伪造 Run 或 Span',async()=>{
  for(const [slug,href,objectId]of[['member-split','#C02?ticket=CS-V4-4201','CS-V4-4201'],['supplier-renewal','#I14?supplier=SUP-V4-0186','SUP-V4-0186'],['knowledge-evidence','#K19?document=operations&version=v3.2','门店运营手册']]){
   await scene(slug);const link=q('a[href="'+href+'"]');link.click();await wait();assert(q('#content').textContent.includes(objectId),href);assert(sameDestination(w.location.hash,href));if(href.startsWith('#K19')){assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('return'),'#W02');assert.equal(q('.nav7-back').getAttribute('href'),'#W02');q('.nav7-back').click();await wait();assert.equal(q('#content').dataset.page,'W02');assert.equal(read('saved.messages')[0].agentId,'knowledge');}
  }
  for(const t of templates)for(const m of t.messages)for(const l of [...(m.story.links||[]),...(m.story.nodes||[]).flatMap(n=>n.links||[])]){assert(E('!!byId['+JSON.stringify(l.page)+']'),l.page);assert.notEqual(l.page,'R06');if(l.page==='R05')assert(E('!!SenlyBusinessV2.state().runs['+JSON.stringify(l.params.run)+']'));if(l.params.case&&l.params.run)assert.equal(E('SenlyBusinessV2.state().runs['+JSON.stringify(l.params.run)+'].caseId'),l.params.case);}
 });
 await test('初始会话、搜索与节点详情按三类身份隔离；显式使用模板才建立本人的会话',async()=>{
  await role('employee');await scene('finance-close');const employeeId=E('saved.currentConversation'),m=read('saved.messages[2]');E("SenlyFeatures.historyQuery='十月结算';SenlyFeatures.saveConversationAccount()");
  await role('developer');assert.equal(E('saved.conversations.length'),0);assert.equal(E('saved.messages.length'),0);assert.equal(q('[data-conversation6-search]').value,'');assert.equal(E('SenlyFeatures.openConversation('+JSON.stringify(employeeId)+')'),false);assert.equal(E('SenlyConversationV6.showNode('+JSON.stringify(m.id)+',"evaluate")'),false);
  assert.equal(q('#dialog').open,false);const before=runCount();await click('[data-conversation6-scene="finance-close"]');assert.equal(E('saved.conversations.length'),1);assert.equal(E('saved.conversations[0].owner'),'赵诚');assert.notEqual(E('saved.currentConversation'),employeeId);assert.equal(runCount(),before);
  await role('governance');assert.equal(E('saved.messages.length'),0);assert.equal(E('saved.conversations.length'),0);await role('employee');assert.equal(E('saved.currentConversation'),employeeId);assert.equal(q('[data-conversation6-search]').value,'十月结算');E("SenlyFeatures.historyQuery='';render()");
 });
 await test('十二个任务入口点击后分别恢复对应 Agent 与四轮内容，不新增共享业务运行',async()=>{
  for(const id of read('SenlyProductV3.agents().map(a=>a.id)')){await fresh();assert.equal(d.querySelectorAll('[data-conversation6-scene]').length,12);const template=templates.find(t=>t.agentId===id),before=runCount();await click('[data-conversation6-scene="'+template.slug+'"]');assert.equal(q('#chat-form').elements.capability.value,id);assert.equal(read('saved.messages')[0].agentId,id);assert.equal(runCount(),before);}
 });
 for(const agent of read('SenlyProductV3.agents()'))await test('新 '+agent.name+' 结果含匹配 Skill 的详细数据、八步记录与同一 Run',async()=>{
  await fresh();await choose(agent.id);const before=runCount(),m=await send(agent.prompt);assert.equal(m.agentId,agent.id);assert(m.result.output);assert.equal(runCount(),before+1);assert.equal(m.process.nodes.length,8);assert(d.querySelectorAll('.conversation6-section').length>0);assert.equal(d.querySelectorAll('.conversation6-node').length,8);
  const r=read('SenlyBusinessV2.state().runs['+JSON.stringify(m.runId)+']');assert.equal(r.agentId,agent.id);assert.equal(r.skill.id,agent.skill);assert.deepEqual(r.inputSnapshot,m.input);assert.deepEqual(r.conversationProcess,m.process);assert.equal(r.calls.length,0);assert.equal(r.metering,'待回执');assert.equal(r.events.length,8);assert.deepEqual(m.process.nodes.find(n=>n.id==='evaluate').output,m.result.output);
  assert(m.process.nodes.find(n=>n.id==='input').output.requiredFields.length>0);assert.equal(d.querySelectorAll('#messages [data-product-action="open-business"]').length,0);
  await click('a[href="#R02?run='+m.runId+'"]');assert.equal(q('#content').dataset.page,'R02');assert.equal(E('SenlyBusinessV2.run().id'),m.runId);assert(q('#content').textContent.includes(m.runId));await a.goto('W02');
  await click('[data-conversation6-node="evaluate"]');assert(q('#dialog').textContent.includes(JSON.stringify(m.result.output,null,2)));assert(q('#dialog').textContent.includes(m.runId));await close();
  const trace=read('SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['+JSON.stringify(m.runId)+'])');assert.equal(trace.runId,m.runId);assert.equal(trace.nodes.length,8);assert.deepEqual(trace.nodes.find(n=>n.key==='evaluate').outputs,m.result.output);assert(trace.nodes.every(n=>n.kind!=='model'&&n.tokens===null&&n.callIds.length===0&&n.durationMs===null));
  await click('a[href="#R05?run='+m.runId+'"]');assert.equal(q('#content').dataset.page,'R05');assert.match(q('#content').textContent,/步骤记录/);assert.equal(d.querySelectorAll('.obs-waterfall-track').length,0);
  await a.goto('R06?run='+m.runId+'&span=SPAN-'+m.runId+'-evaluate');assert.equal(q('#content').dataset.page,'R06');assert(q('#content').textContent.includes(JSON.stringify(m.result.output,null,2)));assert(q('#content').textContent.includes('SPAN-'+m.runId+'-evaluate'));
  await a.goto('W02');assert.equal(msg().id,m.id);
 });
 await test('资料校验失败展示被阻断的输入和未执行节点，不创建 Run',async()=>{
  await fresh();await choose('reconciliation');const file=q('#chat-file');Object.defineProperty(file,'files',{configurable:true,value:[new w.File(['pdf'],'业务账单.pdf',{type:'application/pdf'})]});file.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();const before=runCount(),m=await send('核查这份账单');assert.equal(m.result.output,null);assert.equal(runCount(),before);assert.equal(m.process.nodes.find(n=>n.id==='input').status,'blocked');assert.equal(m.process.nodes.find(n=>n.id==='evaluate').status,'skipped');
 });
 await test('保存后的过程为输入和版本快照，后续 Skill 草稿不会改写原消息或 Run',async()=>{
  await fresh();await choose('reconciliation');const m=await send('核查财务差异'),process=JSON.stringify(m.process),before=E('JSON.stringify(SenlyBusinessV2.state().runs['+JSON.stringify(m.runId)+'].conversationProcess)');
  E('SenlyProductV3.saveDraft("reconciliation-review",{instructions:SenlyProductV3.snapshot("reconciliation-review").instructions+"\\n\\n## 补充说明\\n新的草稿说明，尚未发布"})');E('render()');assert.equal(JSON.stringify(msg().process),process);assert.equal(E('JSON.stringify(SenlyBusinessV2.state().runs['+JSON.stringify(m.runId)+'].conversationProcess)'),before);assert.match(q('#messages').textContent,/Skill/);
 });
 await test('显式无效 Agent、Skill 和版本显示不可用态，无另一资产或可编辑表单',async()=>{
  await role('developer');for(const url of ['A02?agent=MISSING','S02?skill=MISSING','S04?skill=MISSING','S03?skill=reconciliation-review&version=MISSING']){await a.goto(url);assert(q('[data-product-route-error]'),url);assert.match(q('#content').textContent,/不可用/);assert.equal(d.querySelectorAll('#content form').length,0);}
  await a.goto('S02?skill=reconciliation-review');assert.equal(d.querySelector('[data-product-route-error]'),null);assert.match(q('#content').textContent,/财务核对|对账核查/);await a.goto('A02?agent=knowledge');assert.match(q('#content').textContent,/门店知识助手/);
 });
 await test('会话浏览、继续和新计算不改原 57 Call、周期账、审批请求、终态客服与业务记录',()=>{
  assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls())'),originals.calls);assert.equal(E('JSON.stringify(SenlyPeopleV4.ledger())'),originals.ledger);assert.equal(E('JSON.stringify(SenlyBusinessV2.state().cases)'),originals.cases);assert.equal(E('JSON.stringify(SenlyScenarioV4.state().tickets.find(t=>t.id==="CS-1107-0066"))'),originals.terminal);assert(E('SenlyPeopleV4.reconciliation().every(r=>r.matched)'));
 });
 await test('新增内容没有提示性设计标签或未捕获 DOM 错误',async()=>{
  await role('employee');for(const t of templates){await scene(t.slug);assert.doesNotMatch(q('#content').textContent,/设计验证|模拟|演示/);assert(!q('#content').innerHTML.includes('undefined'));}assert.deepEqual(a.errors,[]);
 });
 const report={suite:'conversation-v6',type:'Node/jsdom DOM and local rule integration; no browser or external service validation',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,initialHistory:templates.length,historyTurns:templates.reduce((n,t)=>n+t.messages.length,0),agents:new Set(templates.map(t=>t.agentId)).size,baselineHashes:Object.fromEntries(Object.entries(originals).map(([k,v])=>[k,sha(v)])),uncaught:a.errors,results};
 fs.writeFileSync(path.join(a.root,'tests/conversation-v6-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({passed:report.passed,failed:report.failed,uncaught:report.uncaught}));if(report.failed||report.uncaught.length)process.exitCode=1;w.close();
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
