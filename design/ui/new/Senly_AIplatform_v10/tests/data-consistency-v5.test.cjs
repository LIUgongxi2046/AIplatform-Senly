'use strict';
const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
 const app=await createApp(),E=app.evaluate,w=app.w,doc=w.document,results=[];
 const plain=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms??8));
 const waitForRoute=target=>new Promise((resolve,reject)=>{
  const id=target.slice(1).split('?')[0];
  const settled=()=>w.location.hash===target&&E('active.screen_id')===id&&doc.querySelector('main')?.dataset.page===id;
  const done=()=>{if(settled()){clearTimeout(timer);w.removeEventListener('hashchange',done);resolve();}};
  const timer=setTimeout(()=>{w.removeEventListener('hashchange',done);reject(new Error('Route did not render '+target+'; observed '+JSON.stringify({hash:w.location.hash,active:E('active.screen_id'),page:doc.querySelector('main')?.dataset.page})));},3000);
  w.addEventListener('hashchange',done);done();
 });
 const text=()=>doc.querySelector('main').textContent;
 const submit=async(id,values)=>{const form=doc.getElementById(id);assert(form,'Missing '+id);for(const[key,value]of Object.entries(values))form.elements.namedItem(key).value=String(value);form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();};
 const click=async selector=>{const node=doc.querySelector(selector);assert(node,'Missing '+selector);node.click();await wait();};
 const assertObjectHash=(hash,route,fields,source)=>{
  const split=hash.indexOf('?'),target=split<0?hash:hash.slice(0,split),params=new w.URLSearchParams(split<0?'':hash.slice(split+1));
  assert.equal(target,'#'+route);assert.deepEqual([...params.keys()].sort(),[...Object.keys(fields),'return'].sort());
  for(const [key,value]of Object.entries({...fields,return:source})){assert.equal(params.getAll(key).length,1,key+' must appear once');assert.equal(params.get(key),value,key);}
 };
 const objectLink=(scope,route,fields,source)=>{
  const matches=[...w.document.querySelectorAll(scope)].filter(node=>{const split=node.hash.indexOf('?'),target=split<0?node.hash:node.hash.slice(0,split),params=new w.URLSearchParams(split<0?'':node.hash.slice(split+1));return target==='#'+route&&Object.entries(fields).every(([key,value])=>params.get(key)===value);});
  assert.equal(matches.length,1,'Expected one '+route+' link for '+JSON.stringify(fields));assertObjectHash(matches[0].hash,route,fields,source);return matches[0];
 };
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',message:error.message});}};
 const originalCalls=E('JSON.stringify(SenlyBusinessV2.allCalls())');
 const completedTicket=E('JSON.stringify(SenlyScenarioV4.state().tickets.find(t=>t.id==="CS-1107-0066"))');
 const originalApprovals=E('JSON.stringify(Object.values(SenlyBusinessV2.state().cases).map(c=>[c.id,c.approvals,c.requests.map(r=>[r.id,r.writeAttempts,r.receipt,r.payload])]))');
 E('SenlyBusinessV2.context().workbench="governance"');

 await test('72人目录包含全部12位原任务负责人，原分配规模与金额不变',()=>{
  const people=plain('SenlyPeopleV4.employees()'),owners=plain('[...new Set(Object.values(SenlyBusinessV2.state().runs).map(r=>r.owner))]');
  assert.equal(people.length,72);assert.equal(new Set(people.map(p=>p.id)).size,72);assert.equal(new Set(people.map(p=>p.name)).size,72);
  for(const owner of owners)assert.equal(people.filter(p=>p.name===owner).length,1,owner);
  assert.equal(E('SenlyPeopleV4.ledger().length'),2211);assert.equal(E('SenlyPeopleV4.totals().calls'),10205);assert.equal(E('SenlyPeopleV4.totals().adopted'),9348);assert.equal(E('SenlyPeopleV4.totals().costCents'),538160);assert(E('SenlyPeopleV4.reconciliation().every(x=>x.matched)'));
 });
 await test('23条共享历史标识通过四字段明确关联六人，不把EMP-1000当唯一员工',()=>{
  const mappings=plain('SenlyPeopleV4.identityMappings()'),calls=plain('SenlyBusinessV2.allCalls()');assert.equal(mappings.length,6);
  const legacy=calls.filter(c=>c.employeeId==='EMP-1000');assert.equal(legacy.length,23);assert.equal(new Set(legacy.map(c=>c.employee)).size,6);
  for(const call of calls){const person=plain('SenlyPeopleV4.resolveCallEmployee('+JSON.stringify(call)+')');assert(person,call.id);assert.equal(person.name,call.employee);if(call.employeeId==='EMP-1000')assert.notEqual(person.id,call.employeeId);}
  const sample=legacy[0];for(const changed of [{...sample,employee:'另一个员工'},{...sample,orgAtCall:'未核对组织'},{...sample,costCenter:'UNKNOWN'},{...sample,employeeId:'EMP-UNKNOWN'}])assert.equal(E('SenlyPeopleV4.resolveCallEmployee('+JSON.stringify(changed)+')'),null);
  const conflict={...calls[0],employee:'张文博'};assert.equal(E('SenlyPeopleV4.resolveCallEmployee('+JSON.stringify(conflict)+')'),null);
  assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls())'),originalCalls);
 });
 await test('员工身份详情展示原标识与实际关联数，精确深链不会错指第一人',async()=>{
  const mappings=plain('SenlyPeopleV4.identityMappings()');
  for(const m of mappings){await app.goto('G03?employee='+m.directoryId);const expected=E('SenlyPeopleV4.callsForEmployee('+JSON.stringify(m.directoryId)+').length');assert(text().includes(m.employee));assert(text().includes(m.directoryId));assert(text().includes('EMP-1000'));assert(text().includes('已关联调用'+expected+' 条'));assert(doc.querySelector('a[href="#U09?employee='+m.directoryId+'"]'));}
  await app.goto('G03?employee=EMP-MISSING');assert.match(text(),/员工记录未找到/);assert(!text().includes('李晓晴'));assert.equal(doc.querySelectorAll('main form').length,0);
  E('saved.selection.G03=["失效员工","HR-MISSING"]');await app.goto('G03');assert.match(text(),/员工记录未找到/);
 });
 await test('员工搜索输入防抖、回车提交且连续输入保留焦点和光标',async()=>{
  E('SenlyPeopleV4.state().filters={from:"2026-11-01",to:"2026-11-07",department:"全部",region:"全部",agent:"全部",query:"",sort:"adopted",scope:"all"}');await app.goto('U08');
  let input=doc.getElementById('people-search');input.focus();input.value='孙';input.setSelectionRange(1,1);input.dispatchEvent(new w.Event('input',{bubbles:true}));await wait(280);
  assert.equal(E('SenlyPeopleV4.state().filters.query'),'孙');input=doc.getElementById('people-search');assert.equal(doc.activeElement,input);assert.equal(input.selectionStart,1);
  input.value='孙睿';input.setSelectionRange(2,2);input.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));await wait();
  input=doc.getElementById('people-search');assert.equal(E('SenlyPeopleV4.state().filters.query'),'孙睿');assert.equal(doc.activeElement,input);assert.equal(input.selectionStart,2);assert.equal(E('SenlyPeopleV4.summaryRows().length'),1);assert.match(text(),/孙睿/);
 });
 await test('中文输入法组合期间不刷新，完成后筛选；离页取消未完成搜索',async()=>{
  await click('[data-people-action="reset"]');let input=doc.getElementById('people-search');input.focus();input.dispatchEvent(new w.CompositionEvent('compositionstart',{bubbles:true}));input.value='lin';input.dispatchEvent(new w.Event('input',{bubbles:true}));await wait(270);assert.equal(E('SenlyPeopleV4.state().filters.query'),'');assert.equal(doc.activeElement,input);
  input.value='林佳';input.setSelectionRange(2,2);input.dispatchEvent(new w.CompositionEvent('compositionend',{bubbles:true,data:'林佳'}));await wait(280);assert.equal(E('SenlyPeopleV4.state().filters.query'),'林佳');assert.equal(doc.activeElement,doc.getElementById('people-search'));
  input=doc.getElementById('people-search');input.value='何洁';input.dispatchEvent(new w.Event('input',{bubbles:true}));await app.goto('H01');await wait(280);assert.equal(E('SenlyPeopleV4.state().filters.query'),'林佳');assert.equal(E('active.screen_id'),'H01');
 });
 await test('详情原始任务遵循日期范围，不将11月7日任务放入11月1至6日',async()=>{
  E('Object.assign(SenlyPeopleV4.state().filters,{from:"2026-11-01",to:"2026-11-06",department:"全部",region:"全部",agent:"全部",query:""})');await app.goto('U09?employee=EMP-1001');assert.match(text(),/当前范围没有可核对的原始任务/);assert.equal(doc.querySelectorAll('.people-trace-table a[href^="#R05?"]').length,0);
  E('SenlyPeopleV4.state().filters.to="2026-11-07"');await app.goto('U09?employee=EMP-1001');assert(doc.querySelectorAll('.people-trace-table a[href^="#R05?"]').length>0);assert.match(text(),/期间汇总另含其他已归集调用/);
 });
 await test('原始任务按应用和历史部门过滤，地区只依据任务自身证据',async()=>{
  E('Object.assign(SenlyPeopleV4.state().filters,{from:"2026-11-07",to:"2026-11-07",department:"供应链管理中心",region:"佛山",agent:"inventory",query:""})');await app.goto('U09?employee=EMP-1001');
  const calls=plain('SenlyPeopleV4.traceableCalls(SenlyPeopleV4.employees()[0])');assert.equal(calls.length,1);assert.equal(calls[0].runId,'RUN-INV-V4-4101');assert.equal(doc.querySelectorAll('.people-trace-table tbody tr').length,1);assert(text().includes('广东供应链中心'));
  E('SenlyPeopleV4.state().filters.agent="daily-report"');await app.goto('U09?employee=EMP-1001');assert.equal(doc.querySelectorAll('.people-trace-table tbody tr').length,0);
 });
 await test('原调用费用未知保持待确认，任务与计量链接命中同一原始身份',async()=>{
  E('Object.assign(SenlyPeopleV4.state().filters,{from:"2026-11-01",to:"2026-11-07",department:"全部",region:"全部",agent:"全部",query:""})');await app.goto('U09?employee=EMP-1002');
  const source=w.location.hash;assert.equal(source,'#U09?employee=EMP-1002');const callFields={call:'CALL-RUN-INV-V4-4102-01'},callLink=objectLink('.people-trace-table a[href]','U04',callFields,source);const row=callLink.closest('tr');assert(row.textContent.includes('待确认'));assert(row.textContent.includes('估算 ¥0.78'));assert(!row.textContent.includes('¥0.00'));assert(row.textContent.includes('EMP-1002'));
  callLink.click();await waitForRoute(callLink.hash);assertObjectHash(w.location.hash,'U04',callFields,source);assert.equal(E('active.screen_id'),'U04');assert.equal(E('SenlyNavigationV7.safeReturn()'),source);assert.equal(E('SenlyBusinessV2.context().callId'),'CALL-RUN-INV-V4-4102-01');assert.match(text(),/GD-SUP-02/);assert.match(text(),/陈嘉宁/);assert.match(text(),/待确认|待回执/);
  const callBack=doc.querySelector('main .nav7-back');assert(callBack);assert.equal(callBack.hash,source);callBack.click();await waitForRoute(source);assert.equal(w.location.hash,source);assert.equal(E('active.screen_id'),'U09');
  const runFields={run:'RUN-INV-V4-4102'},runLink=objectLink('.people-trace-table a[href]','R05',runFields,source);runLink.click();await waitForRoute(runLink.hash);assertObjectHash(w.location.hash,'R05',runFields,source);assert.equal(E('active.screen_id'),'R05');assert.equal(E('SenlyNavigationV7.safeReturn()'),source);assert.equal(E('SenlyBusinessV2.context().runId'),'RUN-INV-V4-4102');const runBack=doc.querySelector('main .nav7-back');assert(runBack);assert.equal(runBack.hash,source);runBack.click();await waitForRoute(source);assert.equal(w.location.hash,source);assert.equal(E('active.screen_id'),'U09');
 });
 await test('历史员工详情的原任务保留EMP-1000且不混入同标识的其他人',async()=>{
  const person=plain('SenlyPeopleV4.employees().find(p=>p.name==="孙睿")');await app.goto('U09?employee='+person.id);const rows=[...doc.querySelectorAll('.people-trace-table tbody tr')];assert.equal(rows.length,4);for(const row of rows){assert(row.textContent.includes('孙睿 / EMP-1000'));assert(!row.textContent.includes('张文博 / EMP-1000'));}
 });
 await test('U03分组到U04包含原执行身份，同名同归属的新旧标识不会合并',async()=>{
  E(`(()=>{const source=Object.values(SenlyBusinessV2.state().runs).find(r=>r.owner==='孙睿'),copy=SenlyDomain.clone(source),id='RUN-IDENTITY-COLLISION-TEST';copy.id=id;copy.calls=copy.calls.map(c=>({...c,id:'CALL-IDENTITY-COLLISION-TEST',runId:id,employeeId:SenlyPeopleV4.employees().find(p=>p.name==='孙睿').id,confirmed:true,amount:7.89}));SenlyBusinessV2.state().runs[id]=copy;})()`);
  try{await app.goto('U03');const entries=[...doc.querySelectorAll('main .table-record[data-record][data-target="U04"]')].filter(b=>JSON.parse(b.dataset.record)[0]==='孙睿');assert.equal(entries.length,2);const legacy=entries.find(b=>JSON.parse(b.dataset.record)[6]==='EMP-1000');assert(legacy);legacy.click();await wait();assert.equal(E('SenlyBusinessV2.context().aggregate.employeeId'),'EMP-1000');assert.equal(doc.querySelectorAll('[data-biz-action="call"]').length,4);assert(!text().includes('CALL-IDENTITY-COLLISION-TEST'));
   await app.goto('U03');const current=[...doc.querySelectorAll('main .table-record[data-record][data-target="U04"]')].find(b=>JSON.parse(b.dataset.record)[0]==='孙睿'&&JSON.parse(b.dataset.record)[6]!=='EMP-1000');assert(current);current.click();await wait();assert.equal(doc.querySelectorAll('[data-biz-action="call"]').length,1);assert.match(text(),/¥7\.89/);
  }finally{E('delete SenlyBusinessV2.state().runs["RUN-IDENTITY-COLLISION-TEST"]');}
  assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls())'),originalCalls);
 });

 for(const config of [
  {label:'供应商',key:'supplier',list:'I13',page:'I14',next:'I15',dataset:'suppliers',column:1,first:'SUP-00246',second:'SUP-V4-0186',field:'supplierId'},
  {label:'客服工单',key:'ticket',list:'C01',page:'C02',next:'C04',dataset:'tickets',column:0,first:'CS-1107-0067',second:'CS-V4-4201',field:'ticketId'},
  {label:'质量通知',key:'recall',list:'Q01',page:'Q02',next:'Q03',dataset:'recalls',column:0,first:'QC-202611-008',second:'QC-V4-011',field:'recallId'},
  {label:'终端设备',key:'device',list:'Z01',page:'Z04',next:'Z05',dataset:'devices',column:0,first:'GZ-TH-0248',second:'DG-NC-0126',field:'deviceId'}
 ]){
  await test(config.label+'列表选择→详情→处理页保持对象ID，切换对象后旧深链仍可恢复',async()=>{
   await app.goto(config.list);let button=[...doc.querySelectorAll('main [data-record]')].find(b=>JSON.parse(b.dataset.record)[config.column]===config.second);assert(button,config.second);button.click();await wait();assert.equal(E('active.screen_id'),config.page);assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get(config.key),config.second);assert(text().includes(config.second));
   const deep=w.location.hash;const next=doc.querySelector('a[href="#'+config.next+'?'+config.key+'='+config.second+'"]');assert(next,config.next+' object link');next.click();await wait();assert(text().includes(config.second));const hidden=doc.querySelector('input[name="'+config.field+'"]');if(hidden)assert.equal(hidden.value,config.second);
   await app.goto(config.page+'?'+config.key+'='+config.first);assert(text().includes(config.first));await app.goto(deep);assert(text().includes(config.second));assert.equal(E('SenlyScenarioV4.state().'+config.field),config.second);
  });
  await test(config.label+'无效深链不回落首条对象或展示可提交表单',async()=>{
   const before=E('JSON.stringify(SenlyScenarioV4.state().'+config.dataset+')');await app.goto(config.next+'?'+config.key+'=MISSING');assert.match(text(),/未找到/);assert.equal(doc.querySelectorAll('main form').length,0);assert.equal(E('JSON.stringify(SenlyScenarioV4.state().'+config.dataset+')'),before);
  });
 }
 await test('已完成客服工单四个详情页只读，原回复和已送达回执不变',async()=>{
  for(const page of ['C02','C03','C04','C05']){await app.goto(page+'?ticket=CS-1107-0066');assert.match(text(),/CRM-ACK-0066/);assert.match(text(),/已归档回复/);assert.equal(doc.querySelectorAll('main form').length,0);assert(doc.querySelector('[data-scenario-action="ticket-followup"]'));}
  assert.equal(E('JSON.stringify(SenlyScenarioV4.state().tickets.find(t=>t.id==="CS-1107-0066"))'),completedTicket);
 });
 await test('已完成工单在动作层阻止重新编辑和批准，伪造表单不改变终态',()=>{
  for(const id of ['scenario-ticket-draft','scenario-ticket-review']){const form=doc.createElement('form');form.id=id;for(const[name,value]of Object.entries({ticketId:'CS-1107-0066',body:'不得覆盖原回复',decision:'approved',reason:'动作层回归'})){const input=doc.createElement('input');input.name=name;input.value=value;form.append(input);}assert.throws(()=>E('(form)=>SenlyScenarioV4.handleForm(form)')(form),/已归档/);}
  assert.equal(E('JSON.stringify(SenlyScenarioV4.state().tickets.find(t=>t.id==="CS-1107-0066"))'),completedTicket);
 });
 await test('后续处理创建独立关联工单和新发送请求，原结案工单/回执不覆盖',async()=>{
  await app.goto('C02?ticket=CS-1107-0066');const before=E('SenlyScenarioV4.state().tickets.length');await click('[data-scenario-action="ticket-followup"]');assert.equal(E('active.screen_id'),'C03');const next=plain('SenlyScenarioV4.ticket()');assert.notEqual(next.id,'CS-1107-0066');assert.equal(next.parentTicketId,'CS-1107-0066');assert.equal(next.deadline,'待责任岗位确认');assert.equal(next.request,null);assert.equal(next.version,1);assert.equal(E('SenlyScenarioV4.state().tickets.length'),before+1);
  await submit('scenario-ticket-draft',{body:'针对新问题核对当前订单和服务授权，不改变原已送达回复。',reason:'新的后续问题'});await submit('scenario-ticket-review',{decision:'approved',reason:'核对新回复、当前授权与接收对象'});const after=plain('SenlyScenarioV4.ticket()');assert.equal(after.request.attempts,1);assert.equal(after.request.receipt,null);assert.notEqual(after.request.id,'MSG-1107-0066');assert.equal(E('JSON.stringify(SenlyScenarioV4.state().tickets.find(t=>t.id==="CS-1107-0066"))'),completedTicket);
  await app.goto('C02?ticket=CS-1107-0066');await click('[data-scenario-action="ticket-followup"]');assert.equal(E('SenlyScenarioV4.ticket().id'),next.id);assert.equal(E('SenlyScenarioV4.state().tickets.length'),before+1);
 });
 await test('未知金额显示待确认，合法零金额保留；历史调用与业务审批快照未被修复回写',()=>{
  assert.equal(E('SenlyScenarioV4.money(null)'),'待确认');assert.equal(E('SenlyScenarioV4.money(undefined)'),'待确认');assert.equal(E('SenlyScenarioV4.money(NaN)'),'待确认');assert.equal(E('SenlyScenarioV4.money(0)'),'¥0.00');
  assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls())'),originalCalls);assert.equal(E('JSON.stringify(Object.values(SenlyBusinessV2.state().cases).map(c=>[c.id,c.approvals,c.requests.map(r=>[r.id,r.writeAttempts,r.receipt,r.payload])]))'),originalApprovals);
 });
 const report={suite:'v5-employee-cost-business-consistency',method:'jsdom DOM and state transitions; no browser or real external services',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,errors:app.errors,results};
 fs.writeFileSync(path.join(app.root,'tests/data-consistency-v5-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));w.close();if(report.failed||report.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
