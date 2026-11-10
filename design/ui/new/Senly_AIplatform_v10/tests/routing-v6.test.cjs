'use strict';
const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
 const a=await createApp(),E=a.evaluate,w=a.w,d=w.document,results=[],capabilityClicks=[],conversationClicks=[],peopleClicks=[];
 const plain=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const wait=()=>new Promise(resolve=>setTimeout(resolve,8));
 const text=()=>d.querySelector('main').textContent;
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',message:error.message});console.error('FAIL '+name+': '+error.message);}};
 const click=async element=>{
  assert(element,'click target missing');const href=element.getAttribute('href'),target=href?.startsWith('#')?href.slice(1).split('?')[0]:null;
  if(target&&href!==w.location.hash){
   await new Promise((resolve,reject)=>{const changed=()=>{if(E('active.screen_id')===target){clearTimeout(timer);w.removeEventListener('hashchange',changed);resolve();}};const timer=setTimeout(()=>{w.removeEventListener('hashchange',changed);reject(new Error('clicked route did not complete: '+href+'; actual '+w.location.hash+' / '+E('active.screen_id')));},2000);w.addEventListener('hashchange',changed);element.click();});
  }else{element.click();await wait();}
 };
 const link=prefix=>[...d.querySelectorAll('main a[href]')].find(node=>node.getAttribute('href').startsWith(prefix));
 const originalCalls=plain('SenlyBusinessV2.allCalls()'),originalApprovals=plain('Object.values(SenlyBusinessV2.state().cases).map(c=>({id:c.id,requests:c.requests,approvals:c.approvals}))');
 E("SenlyBusinessV2.context().workbench='developer'");

 for(const list of ['M01','N01','N04','T01','N07','M09']){
  await test(list+' every asset row opens the matching object with a stable address',async()=>{
   await a.goto(list);const entries=[...new Map([...d.querySelectorAll('main [data-c4-select]')].map(node=>{const item={kind:node.dataset.c4Select,id:node.dataset.c4Id,target:node.dataset.c4Target};return [JSON.stringify(item),item];})).values()];assert(entries.length>0);
   for(const item of entries){
    await a.goto(list);const target=[...d.querySelectorAll('main [data-c4-select]')].find(node=>node.dataset.c4Select===item.kind&&node.dataset.c4Id===item.id&&node.dataset.c4Target===item.target);await click(target);
    assert.equal(E('active.screen_id'),item.target);assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get(item.kind),item.id);assert.equal(E('SenlyCapabilityV4.state().selected['+JSON.stringify(item.kind)+']'),item.id);assert(!d.querySelector('[data-cap4-route-error]'));
    capabilityClicks.push({source:list,...item,href:w.location.hash,status:'PASS'});
   }
  });
 }
 for(const item of [
  {kind:'model',list:'M01',page:'M04',first:'MDL-GENERAL-02',second:'MDL-GENERAL-01',next:'M05'},
  {kind:'source',list:'N01',page:'N02',first:'SRC-ERP-SALES',second:'SRC-ERP-INV',next:'N03'},
  {kind:'batch',list:'N04',page:'N05',first:'BATCH-SALES-1108-1005',second:'BATCH-INV-1108-1010'},
  {kind:'tool',list:'T01',page:'T03',first:'TOOL-INVENTORY',second:'TOOL-REPLENISH',next:'T04'},
  {kind:'definition',list:'N07',page:'N09',first:'OBJ-STOCK',second:'OBJ-STORE',next:'N14'},
  {kind:'forecast',list:'M09',page:'M11',first:'FORECAST-0248',second:'FORECAST-0032',next:'M10'}
 ]){
  await test(item.kind+' detail, related operation and previous address retain the selected object',async()=>{
   const rows=plain(item.kind==='definition'?'SenlyCapabilityV4.definitions().map(row=>({id:row[0]}))':item.kind==='forecast'?'SenlyCapabilityV4.forecasts().map(row=>({id:row[0]}))':item.kind==='source'?'SenlyCapabilityV4.sources()':item.kind==='batch'?'SenlyCapabilityV4.batches()':item.kind==='tool'?'SenlyCapabilityV4.tools()':'SenlyCapabilityV4.models()');
   if(!rows.some(row=>row.id===item.second))item.second=rows.find(row=>row.id!==item.first).id;
   await a.goto(item.page+'?'+item.kind+'='+item.first);const old=w.location.hash;
   if(item.next){const next=link('#'+item.next+'?')||d.querySelector('[data-c4-select="'+item.kind+'"][data-c4-target="'+item.next+'"]');assert(next,'related operation missing: '+item.next);if(next.hasAttribute('href'))assert.equal(new URLSearchParams(next.getAttribute('href').split('?')[1]).get(item.kind),item.first);else assert.equal(next.dataset.c4Id,item.first);await click(next);assert.equal(E('active.screen_id'),item.next);assert.equal(E('SenlyCapabilityV4.state().selected['+JSON.stringify(item.kind)+']'),item.first);}
   await a.goto(item.page+'?'+item.kind+'='+item.second);assert.equal(E('SenlyCapabilityV4.state().selected['+JSON.stringify(item.kind)+']'),item.second);
   await a.goto(old);assert.equal(E('SenlyCapabilityV4.state().selected['+JSON.stringify(item.kind)+']'),item.first);assert(!d.querySelector('[data-cap4-route-error]'));
  });
  await test(item.kind+' invalid address never shows another asset or its form',async()=>{
   const before=E('JSON.stringify(SenlyCapabilityV4.state().selected)');await a.goto(item.page+'?'+item.kind+'=MISSING');assert(d.querySelector('[data-cap4-route-error]'));assert.equal(d.querySelectorAll('main form').length,0);assert.equal(E('JSON.stringify(SenlyCapabilityV4.state().selected)'),before);
  });
 }
 await test('returning from model detail preserves the submitted list filter',async()=>{
  await a.goto('M01');const form=d.querySelector('[data-c4-filter="model"]');assert(form);form.elements.query.value='复杂';form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();assert.equal(d.querySelector('main .cap4-table').querySelectorAll('tbody tr').length,1);
  await click(d.querySelector('[data-c4-select="model"]'));await click(link('#M01'));assert.equal(d.querySelector('[data-c4-filter="model"]').elements.query.value,'复杂');assert.equal(d.querySelector('main .cap4-table').querySelectorAll('tbody tr').length,1);
  E('delete SenlyCapabilityV4.state().filters.model');
 });
 await test('batch source navigation selects the source owned by that batch',async()=>{
  await a.goto('N05?batch=BATCH-SALES-1108-1005');assert.equal(E('SenlyCapabilityV4.state().selected.source'),'SRC-ERP-SALES');const source=d.querySelector('[data-c4-select="source"][data-c4-target="N02"]')||link('#N02?');assert(source);assert.equal(source.dataset.c4Id||new URLSearchParams(source.getAttribute('href').split('?')[1]).get('source'),'SRC-ERP-SALES');await click(source);assert(text().includes('SRC-ERP-SALES'));
 });
 await test('inventory tool REST debugging uses its own operation',async()=>{
  await a.goto('T03?tool=TOOL-INVENTORY');await click(link('#T06?'));assert.equal(E('ToolsStudio.apiOperation'),'inventory');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('tool'),'TOOL-INVENTORY');assert(!d.querySelector('[data-cap4-route-error]'));
 });
 await test('unsupported explicit REST tool does not open a different tool debugger',async()=>{
  await a.goto('T06?tool=TOOL-REPLENISH');assert(d.querySelector('[data-cap4-route-error]'));assert.equal(d.querySelectorAll('main form').length,0);
  await a.goto('T06');assert(!d.querySelector('[data-cap4-route-error]'));assert(d.querySelector('main form'));
 });

 await test('knowledge collection opens its own document and lifecycle links',async()=>{
  await a.goto('K01');const row=[...d.querySelectorAll('[data-record][data-target="K04"]')].find(node=>JSON.parse(node.dataset.record)[0]==='会员服务政策');assert(row);await click(row);const id=E('KnowledgeStudio.selected');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('document'),id);
  const permission=link('#K05?');assert(permission);await click(permission);assert.equal(E('SenlyKnowledgeV2.core.store().selectedDocumentId'),id);assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('document'),id);
 });
 await test('knowledge tree, history address and lifecycle pages preserve document identity',async()=>{
  await a.goto('K11?document=inventory');await click(d.querySelector('[data-note-id="operations"]'));assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('document'),'operations');
  const operations=w.location.hash;await a.goto('K04?document=member');assert.equal(E('KnowledgeStudio.selected'),'member');await a.goto(operations);assert.equal(E('KnowledgeStudio.selected'),'operations');
  await click(link('#K06?'));assert.equal(E('SenlyKnowledgeV2.core.store().selectedDocumentId'),'operations');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('document'),'operations');
 });
 await test('knowledge permission document switch updates the address without reverting',async()=>{
  await a.goto('K05?document=inventory');const select=d.querySelector('#k2-document-select');assert(select);select.value='member';select.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();assert.equal(E('SenlyKnowledgeV2.core.store().selectedDocumentId'),'member');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('document'),'member');assert(d.querySelector('#k2-document-select').value==='member');
 });
 await test('legacy note parameter resolves and canonicalizes to the same document',async()=>{
  await a.goto('K05?document=member');await a.goto('K05?note=operations');assert.equal(E('SenlyKnowledgeV2.core.store().selectedDocumentId'),'operations');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('document'),'operations');assert(!new URLSearchParams(w.location.hash.split('?')[1]).has('note'));
  await a.goto('K05?note=MISSING');assert(d.querySelector('[data-knowledge-route-error]'));assert.equal(d.querySelectorAll('main form').length,0);
 });
 await test('invalid document addresses never fall back to another document editor',async()=>{
  for(const page of ['K03','K04','K05','K06','K08','K09','K10','K11','K12','K13','K14']){await a.goto(page+'?document=MISSING');assert(d.querySelector('[data-knowledge-route-error]'),page);assert.equal(d.querySelectorAll('main form').length,0,page);assert.equal(d.querySelectorAll('#note-editor').length,0,page);}
 });
 E("SenlyBusinessV2.context().workbench='governance'");
 await test('run list to trace to selected node retains Run and Span in each address',async()=>{
  await a.goto('V02');const first=link('#R05?');assert(first);const run=new URLSearchParams(first.getAttribute('href').split('?')[1]).get('run');assert(run);await click(first);assert.equal(E('SenlyBusinessV2.run().id'),run);assert(text().includes(run));
  const node=[...d.querySelectorAll('[data-observe-action="select-node"]')].find(node=>node.dataset.span);await click(node);const span=node.dataset.span;assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('span'),span);const detail=link('#R06?');assert(detail);await click(detail);assert.equal(E('SenlyBusinessV2.run().id'),run);assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('span'),span);assert(text().includes(span));await click([...d.querySelectorAll('main a[href^="#R05?"]')].find(node=>node.textContent==='返回完整链路'));assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('span'),span);
 });
 await test('every visible alert opens its own Run, node and editable alert record',async()=>{
  E("SenlyObserveV3.state().filters={agent:'全部',system:'全部',from:'2026-11-07',to:'2026-11-08',state:'全部',query:''};SenlyObserveV3.state().errorKind=null;SenlyObserveV3.state().alertFilter='全部'");await a.goto('V03');const links=[...new Set([...d.querySelectorAll('a[href^="#V04?"]')].map(node=>node.getAttribute('href')))];assert(links.length>1);
  for(const hash of links){await a.goto('V03');await click([...d.querySelectorAll('main a[href]')].find(node=>node.getAttribute('href')===hash));const p=new URLSearchParams(hash.split('?')[1]);assert.equal(E('SenlyBusinessV2.run().id'),p.get('run'));assert.equal(d.querySelector('#obs-alert-form [name="alert"]').value,p.get('alert'));assert(text().includes(p.get('run')));const node=link('#R06?');assert(node);assert.equal(new URLSearchParams(node.getAttribute('href').split('?')[1]).get('span'),p.get('span'));}
 });
 await test('unknown-write alert links to the same original case and request',async()=>{
  const alert=plain("SenlyObserveV3.alerts({all:true}).find(a=>a.code==='ERP_RECEIPT_UNKNOWN')");assert(alert);await a.goto('V04?'+new URLSearchParams({run:alert.runId,span:alert.nodeId,alert:alert.id}));const request=link('#I08?');assert(request);assert.equal(new URLSearchParams(request.getAttribute('href').split('?')[1]).get('case'),alert.trace.caseId);await click(request);assert.equal(E('SenlyBusinessV2.case().id'),alert.trace.caseId);assert.equal(E('SenlyDomain.request(SenlyBusinessV2.case()).id'),alert.trace.requestId);
 });
 await test('a node from another Run cannot open as the current Run node',async()=>{
  const traces=plain('SenlyObserveV3.traces({all:true})'),one=traces[0],two=traces.find(t=>t.runId!==one.runId);assert(two);
  for(const page of ['R05','R06']){await a.goto(page+'?'+new URLSearchParams({run:one.runId,span:two.nodes[0].id}));assert.match(text(),/节点记录不存在|节点不属于/);assert.equal(d.querySelectorAll('main form').length,0);}
 });
 await test('an alert cannot be combined with another existing Run',async()=>{
  const alerts=plain('SenlyObserveV3.alerts({all:true})'),one=alerts[0],two=alerts.find(item=>item.runId!==one.runId);assert(two);await a.goto('V04?'+new URLSearchParams({run:two.runId,span:one.nodeId,alert:one.id}));assert.match(text(),/告警关联对象不匹配/);assert.equal(d.querySelectorAll('main form').length,0);
 });
 for(const [page,key] of [['I04','case'],['I11','fulfillment'],['R03','run'],['L17','run'],['W13','artifact'],['U04','call'],['C13','handoff']]){
  await test(page+' rejects an unknown '+key+' without showing a previous record form',async()=>{await a.goto(page+'?'+key+'=MISSING');assert(d.querySelector('[data-business-route-error]'),page);assert.equal(d.querySelectorAll('main form').length,0,page);});
 }
 await test('explicit mismatched case and Run cannot open an approval form',async()=>{
  const cases=plain('Object.values(SenlyBusinessV2.state().cases).filter(c=>c.runId)'),runs=plain('Object.values(SenlyBusinessV2.state().runs).filter(r=>r.caseId)');assert(runs.length>1);const first=runs[0],other=runs.find(r=>r.caseId!==first.caseId);await a.goto('I06?'+new URLSearchParams({case:first.caseId,run:other.id}));assert.match(text(),/业务对象与任务不匹配/);assert.equal(d.querySelectorAll('main form').length,0);
 });
 await test('explicit mismatched call and Run cannot display another billing record',async()=>{
  const calls=plain('SenlyBusinessV2.allCalls()'),first=calls[0],other=calls.find(c=>c.runId!==first.runId);await a.goto('U04?'+new URLSearchParams({call:first.id,run:other.runId}));assert.match(text(),/调用与任务不匹配/);assert.equal(d.querySelectorAll('main form').length,0);
 });
 await test('valid explicit case and Run pairs keep their original approval context',async()=>{
  const runs=plain('Object.values(SenlyBusinessV2.state().runs).filter(r=>r.caseId)');assert(runs.length>1);
  for(const run of runs.slice(0,3)){await a.goto('I06?'+new URLSearchParams({case:run.caseId,run:run.id}));assert(!d.querySelector('[data-business-route-error]'));assert.equal(E('SenlyBusinessV2.case().id'),run.caseId);assert.equal(E('SenlyBusinessV2.run().id'),run.id);}
 });
 await test('plain menus retain valid default context after an invalid object address',async()=>{
  for(const [page,key,marker] of [['I04','case','data-business-route-error'],['R03','run','data-business-route-error'],['M04','model','data-cap4-route-error'],['K05','document','data-knowledge-route-error']]){await a.goto(page+'?'+key+'=MISSING');assert(d.querySelector('['+marker+']'));await a.goto(page);assert(!d.querySelector('['+marker+']'),page);assert(d.querySelector('main').textContent.trim().length>100,page);}
 });
 await test('employee ranking rows, original calls and Run drilldowns preserve employee identity',async()=>{
  E("SenlyBusinessV2.context().workbench='governance'");await a.goto('U08');const ids=[...d.querySelectorAll('main [data-people-id]')].map(node=>node.dataset.peopleId);assert(ids.length>1);
  for(const id of ids){await a.goto('U08');await click([...d.querySelectorAll('main [data-people-id]')].find(node=>node.dataset.peopleId===id));assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('employee'),id);assert.equal(E('SenlyPeopleV4.state().employeeId'),id);const person=plain('SenlyPeopleV4.employees().find(p=>p.id==='+JSON.stringify(id)+')');assert(d.querySelector('main h1').textContent.includes(person.name));peopleClicks.push({employee:id,href:w.location.hash,status:'PASS'});}
  const employee=plain('SenlyPeopleV4.employees().find(p=>SenlyPeopleV4.traceableCalls(p).length)');assert(employee);await a.goto('U09?employee='+employee.id);const source=link('#U04?');assert(source);const call=new URLSearchParams(source.getAttribute('href').split('?')[1]).get('call');await click(source);assert.equal(E('SenlyBusinessV2.context().callId'),call);const run=E('SenlyBusinessV2.allCalls().find(c=>c.id==='+JSON.stringify(call)+').runId');assert.equal(E('SenlyBusinessV2.run().id'),run);assert(text().includes(call));
  await a.goto('U09?employee='+employee.id);const runLink=link('#R05?');assert(runLink);const runId=new URLSearchParams(runLink.getAttribute('href').split('?')[1]).get('run');await click(runLink);assert.equal(E('SenlyBusinessV2.run().id'),runId);assert(text().includes(runId));
 });
 await test('employee return preserves submitted scope and unknown employees show no unrelated profile',async()=>{
  await a.goto('U08');const form=d.querySelector('#people-filter-form');form.elements.department.value='运营部';if(!form.elements.department.value)form.elements.department.selectedIndex=1;form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();const scope=E('JSON.stringify(SenlyPeopleV4.state().filters)');await click(d.querySelector('main [data-people-id]'));await click(link('#U08'));assert.equal(E('JSON.stringify(SenlyPeopleV4.state().filters)'),scope);assert.equal(d.querySelector('#people-filter-form').elements.department.value,JSON.parse(scope).department);
  await a.goto('U09?employee=MISSING');assert(text().includes('员工记录未找到'));assert(!d.querySelector('.people-profile'));await a.goto('U08');await click(d.querySelector('[data-people-action="reset"]'));
 });
 E("SenlyBusinessV2.context().workbench='employee'");
 await test('customer list return keeps its chosen status filter',async()=>{
  await a.goto('C01');await click(d.querySelector('[data-filter="待回复"]'));const before=E('filter');assert.equal(before,'待回复');await click(d.querySelector('[data-record][data-target="C02"]'));assert.equal(E('SenlyScenarioV4.ticket().status'),'待回复');await click(link('#C01'));assert.equal(E('filter'),before);assert(d.querySelector('[data-filter="待回复"]').classList.contains('active'));
 });
 await test('inventory list search, page and page size survive detail return and remain separated by workbench',async()=>{
  await a.goto('I01');await click(d.querySelector('[data-filter="全部"]'));const search=d.querySelector('#record-search');search.value='店';search.dispatchEvent(new w.Event('input',{bubbles:true}));await wait();await click(d.querySelector('button[data-page="2"]:not([disabled])'));assert.equal(E('pageNumber'),2);const before=E('JSON.stringify({filter,query,pageNumber,pageSize})');await click(d.querySelector('[data-record][data-target="I03"]'));await click(link('#I01'));assert.equal(E('JSON.stringify({filter,query,pageNumber,pageSize})'),before);assert.equal(d.querySelector('#record-search').value,'店');
  E("SenlyBusinessV2.context().workbench='governance'");await a.goto('I01');assert.equal(E('query'),'');assert.equal(E('pageNumber'),1);const size=d.querySelector('#page-size');size.value='16';size.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();assert.equal(E('pageSize'),16);E("SenlyBusinessV2.context().workbench='employee'");await a.goto('I01');assert.equal(E('JSON.stringify({filter,query,pageNumber,pageSize})'),before);E("SenlyBusinessV2.context().workbench='governance'");await a.goto('I01');assert.equal(E('pageSize'),16);E("SenlyBusinessV2.context().workbench='employee'");await a.goto('I01');
 });
 await test('unknown Agent, Skill and explicit Skill version never show another asset',async()=>{
  for(const route of ['A02?agent=MISSING','S02?skill=MISSING','S04?skill=MISSING','S02?skill=source-grounded-answer&version=MISSING']){await a.goto(route);assert(d.querySelector('[data-product-route-error]'),route);assert.equal(d.querySelectorAll('main form').length,0,route);}
  await a.goto('A02');assert(!d.querySelector('[data-product-route-error]'));await a.goto('S02');assert(!d.querySelector('[data-product-route-error]'));
 });
 await test('existing contextual functions remain reachable after secondary navigation cleanup',async()=>{
  for(const [source,target]of [['W08','W09'],['G05','G06'],['E02','E03'],['N09','N13']]){E('SenlyBusinessV2.context().workbench='+JSON.stringify(source[0]==='G'?'governance':source[0]==='N'?'developer':'employee'));await a.goto(source);await click(link('#'+target));assert.equal(E('active.screen_id'),target);assert(d.querySelector('main').textContent.trim().length>100);}
  E("SenlyBusinessV2.context().workbench='developer'");const workflow=E('WorkflowStudio.state().documentId');for(const target of ['F09','F08','F12']){await a.goto('F02');await click(d.querySelector('[data-c4-workflow-settings]'));assert(d.querySelector('dialog[open]'));await click(d.querySelector('dialog[open] a[href="#'+target+'"]'));assert.equal(E('active.screen_id'),target);assert.equal(E('WorkflowStudio.state().documentId'),workflow);assert(text().includes(workflow));}
  E("SenlyBusinessV2.context().workbench='employee'");
 });
 const openHistory=async id=>{
  await a.goto('W02');let button=d.querySelector('[data-conversation="'+id+'"]');
  for(let attempt=0;!button&&attempt<5;attempt++){const next=d.querySelector('[aria-label="下一页会话"]:not([disabled])')||d.querySelector('[aria-label="上一页会话"]:not([disabled])');assert(next,'history record is missing: '+id);await click(next);button=d.querySelector('[data-conversation="'+id+'"]');}
  await click(button);assert.equal(E('saved.currentConversation'),id);assert.equal(d.querySelectorAll('#messages [data-conversation6-turn]').length,4);assert(d.querySelector('#messages .conversation6-process'));
 };
 const verifyConversationDestination=href=>{
  const [page,search='']=href.slice(1).split('?'),params=new URLSearchParams(search);assert.equal(E('active.screen_id'),page);assert(!d.querySelector('[data-business-route-error],[data-cap4-route-error],[data-knowledge-route-error],[data-product-route-error]'),href);assert(!d.querySelector('dialog[open]'),href);
  for(const [key,id] of params){
   if(key==='case')assert.equal(E('SenlyBusinessV2.case().id'),id,href);
   else if(key==='run')assert.equal(E('SenlyBusinessV2.run().id'),id,href);
   else if(['ticket','supplier','recall'].includes(key)){assert.equal(E('SenlyScenarioV4.'+key+'().id'),id,href);assert(text().includes(id),href);}
   else if(key==='agent'&&page==='A02'){assert.equal(E('SenlyProductV3.state().agentId'),id,href);assert(d.querySelector('main h1').textContent.includes(E('SenlyProductV3.agents().find(x=>x.id==='+JSON.stringify(id)+').name')),href);}
   else if(key==='skill'){assert.equal(E('SenlyProductV3.state().skillId'),id,href);assert(text().includes(id),href);}
   else if(key==='version')assert.equal(E('SenlyProductV3.snapshot().version'),id,href);
   else if(key==='note'||key==='document'){assert.equal(E('SenlyKnowledgeV2.core.store().selectedDocumentId'),id,href);assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('document'),id,href);}
  }
 };
 await a.goto('W02');const conversations=plain("saved.conversations.filter(c=>c.origin==='conversation-v6'&&c.owner===SenlyFeatures.conversationOwner()).map(c=>({id:c.id,slug:c.slug,title:c.title}))");assert.equal(conversations.length,16);
 for(const scene of conversations){await test('conversation '+scene.slug+' result and node links open their own objects',async()=>{
  await openHistory(scene.id);const links=[...new Set([...d.querySelectorAll('#messages .conversation6-links a[href^="#"]')].map(node=>node.getAttribute('href')))];assert(links.length>0,scene.slug);
  for(const href of links){await openHistory(scene.id);await click([...d.querySelectorAll('#messages .conversation6-links a[href]')].find(node=>node.getAttribute('href')===href));verifyConversationDestination(href);conversationClicks.push({scene:scene.slug,kind:'result',href,status:'PASS'});}
  await openHistory(scene.id);const candidates=[...d.querySelectorAll('[data-conversation6-node]')];let modalLinks=[];let selected=null;
  for(const node of candidates){await click(node);modalLinks=[...new Set([...d.querySelectorAll('dialog[open] a[href^="#"]')].map(anchor=>anchor.getAttribute('href')))];if(modalLinks.length){selected={node:node.dataset.conversation6Node,message:node.dataset.conversation6Message};break;}d.querySelector('dialog[open]')?.close();}
  assert(selected,'node has no downstream object link: '+scene.slug);
  for(const href of modalLinks){await openHistory(scene.id);await click(d.querySelector('[data-conversation6-node="'+selected.node+'"][data-conversation6-message="'+selected.message+'"]'));await click([...d.querySelectorAll('dialog[open] a[href]')].find(node=>node.getAttribute('href')===href));verifyConversationDestination(href);conversationClicks.push({scene:scene.slug,kind:'node',href,status:'PASS'});}
 });}
 await test('original approval, request and call snapshots are not rewritten by navigation',()=>{
  const currentCalls=plain('SenlyBusinessV2.allCalls()');for(const call of originalCalls)assert.deepEqual(currentCalls.find(item=>item.id===call.id),call);
  const current=plain('Object.values(SenlyBusinessV2.state().cases).map(c=>({id:c.id,requests:c.requests,approvals:c.approvals}))');for(const row of originalApprovals)assert.deepEqual(current.find(item=>item.id===row.id),row);
 });
 await test('no uncaught DOM or script errors occur during route journeys',()=>assert.deepEqual(a.errors,[]));
 const report={suite:'v6-object-routing',type:'Node/jsdom actual-click and deep-link navigation; no browser rendering or external services',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,capabilityRowClicks:capabilityClicks.length,conversationObjectClicks:conversationClicks.length,employeeRowClicks:peopleClicks.length,capabilityClicks,conversationClicks,peopleClicks,errors:a.errors,results};
 fs.writeFileSync(path.join(a.root,'tests/routing-v6-results.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({...report,capabilityClicks:undefined,conversationClicks:undefined,peopleClicks:undefined,results:results.filter(r=>r.status==='FAIL')},null,2));w.close();if(report.failed||a.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
