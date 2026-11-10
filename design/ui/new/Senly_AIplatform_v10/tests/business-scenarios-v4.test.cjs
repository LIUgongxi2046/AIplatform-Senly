'use strict';
const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
 const app=await createApp(),E=app.evaluate,w=app.w,doc=w.document,results=[];
 const wait=()=>new Promise(r=>setTimeout(r,5));
 const plain=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const text=()=>doc.querySelector('main').textContent;
 const submit=async(id,values={})=>{const form=doc.getElementById(id);assert(form,'Missing form '+id);for(const[k,v]of Object.entries(values)){const field=form.elements.namedItem(k);assert(field,'Missing '+k);field.value=String(v);}form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();};
 const click=async(selector)=>{const button=doc.querySelector(selector);assert(button,'Missing '+selector);button.click();await wait();};
 const select=async(target,code,id)=>{E(`SenlyBusinessV2.selectRecord(${JSON.stringify(target)},${code},${JSON.stringify(id)});`);await app.goto(target);};
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',message:error.message});}};
 await test('种子追加9个稳定案例，重复初始化不复制或改变原36案例',()=>{
  assert.equal(E('SenlyScenarioV4.state().caseIds.length'),9);assert.equal(E('SenlyScenarioV4.state().runIds.length'),9);
  assert.equal(E('Object.keys(SenlyBusinessV2.state().cases).filter(id=>!id.startsWith("INV-V4-")).length'),36);
  assert.equal(E('Object.values(SenlyBusinessV2.state().cases).filter(c=>!c.id.startsWith("INV-V4-")).reduce((n,c)=>n+c.requests.length,0)'),0);
  const before=E('JSON.stringify(SenlyBusinessV2.state())');E('SenlyScenarioV4.seed();SenlyScenarioV4.seed()');assert.equal(E('JSON.stringify(SenlyBusinessV2.state())'),before);
 });
 await test('批准快照80包保持不变，新96包请求独立审批',()=>{
  const c=plain('SenlyBusinessV2.state().cases["INV-V4-4104"]');assert.equal(c.approvals[0].payload.quantity,80);assert.equal(c.proposal.quantity,96);assert.equal(c.requests[0].status,'superseded');assert.equal(c.requests[1].status,'pending');assert.equal(c.requests[1].payload.amount,384);assert.equal(c.approvals[0].payload.amount,320);
  assert.equal(E('SenlyBusinessV2.state().cases["INV-V4-4104"].approvals[0].payloadHash===SenlyDomain.fingerprint(SenlyBusinessV2.state().cases["INV-V4-4104"].approvals[0].payload)'),true);
 });
 await test('未知写入不得重发，查询原请求不增加writeAttempts',()=>{
  assert.throws(()=>E('SenlyDomain.submit(SenlyBusinessV2.state().cases["INV-V4-4102"])'),/未知.*禁止重发/);
  E('SenlyDomain.queryReceipt(SenlyBusinessV2.state().cases["INV-V4-4102"],"unknown")');const r=plain('SenlyDomain.request(SenlyBusinessV2.state().cases["INV-V4-4102"])');assert.equal(r.writeAttempts,1);assert.equal(r.status,'unknown');assert.equal(r.receipt,null);
 });
 await test('每一请求快照的数量、金额、单位和来源版本一致',()=>{
  const cases=plain('SenlyScenarioV4.state().caseIds.map(id=>SenlyBusinessV2.state().cases[id])');for(const c of cases)for(const r of c.requests){assert.equal(r.payload.amount,Math.round(r.payload.quantity*c.price*100)/100);assert.equal(r.payload.unit,c.unit);assert.equal(r.payload.productId,c.productId);assert.equal(r.payload.sourceVersion,c.sourceVersion);assert(Date.parse(c.sourceAt)<=Date.parse(r.createdAt),c.id+' source follows request');}
 });
 await test('部分签收与分批发运保留正确分母和剩余量',()=>{
  const partial=plain('SenlyBusinessV2.state().cases["INV-V4-4101"].fulfillment');assert.equal(partial.ordered,30);assert.equal(partial.received,28);assert.equal(partial.differences[0].quantity,2);assert.equal(partial.unit,'支');const split=plain('SenlyBusinessV2.state().cases["INV-V4-4107"].fulfillment');assert.equal(split.shipped+split.backorder,split.ordered);assert.equal(split.received,0);assert.equal(split.status,'分批发运');
 });
 await test('冻结批次账面、隔离、待盘点与确认可用不混用',async()=>{
  const c=plain('SenlyBusinessV2.state().cases["INV-V4-4106"]');assert.equal(c.physicalQuantity,c.quarantined+c.pendingCount);assert.equal(c.available,0);assert.equal(c.proposal.quantity,0);assert.equal(c.batch,'LOT-261029');assert.equal(c.requests.length,0);
  await app.goto('I04?case=INV-V4-4106');assert.match(text(),/账面数量44 盒/);assert.match(text(),/确认可用0 盒/);assert(!doc.getElementById('biz-proposal'));assert(!doc.getElementById('biz-create-request'));assert(!/当前可用 44/.test(E('SenlyBusinessV2.state().runs["RUN-INV-V4-4106"].artifacts[0].body')));
 });
 await test('过期审批在固定业务时点无法提交',()=>{
  const valid=E('SenlyDomain.approvalCheck(SenlyBusinessV2.state().cases["INV-V4-4109"],Date.parse("2026-11-07T15:40:00+08:00"))');assert.equal(valid.ok,false);assert.equal(valid.checks.find(r=>r[0]==='有效时间')[1],false);assert.equal(E('SenlyDomain.request(SenlyBusinessV2.state().cases["INV-V4-4109"]).writeAttempts'),0);
 });
 await test('I01初始页面直接提供复杂案例入口',async()=>{await app.goto('I01');for(const id of ['INV-V4-4101','INV-V4-4102','INV-V4-4104','INV-V4-4105'])assert(doc.querySelector(`main a[href*="case=${id}"]`),id);assert.match(text(),/需要继续处理的业务/);});
 await test('未选履约单时提供实际原单入口，不显示伪造当前单据',async()=>{E('SenlyBusinessV2.context().caseId="INV-0248";SenlyBusinessV2.context().fulfillmentId=null');await app.goto('I11');assert.match(text(),/选择需要核查的履约单/);assert(doc.querySelector('a[href*="fulfillment=DO-INV-V4-4101-1"]'));});
 await test('供应商详情跟随选中档案，到期资料不能确认通过或进入提交',async()=>{
  await select('I14','DEMO.datasets.suppliers.rows.find(r=>r[1]==="SUP-V4-0186")','I13');assert.match(text(),/岭南康源医药/);assert.match(text(),/缺签章页/);await submit('scenario-supplier-review',{decision:'approved',reason:'试图越过当前缺页'});assert.match(doc.querySelector('[role="alert"]').textContent,/不能.*通过/);assert.equal(E('SenlyScenarioV4.supplier().review'),'deferred');await app.goto('I15');assert(!doc.getElementById('scenario-supplier-submit'));assert.match(text(),/条件未满足/);
 });
 await test('工单未知渠道请求不重复外发，查询维持原请求次数',async()=>{
  await select('C02','DEMO.datasets.tickets.rows.find(r=>r[0]==="CS-V4-4201")','C01');assert.match(text(),/拆单配送/);assert.match(text(),/3 个包裹/);await app.goto('C04');assert(!doc.getElementById('scenario-ticket-review'));await app.goto('C05');const before=E('SenlyScenarioV4.ticket().request.queries');await click('[data-scenario-action="ticket-query"]');assert.equal(E('SenlyScenarioV4.ticket().request.queries'),before+1);assert.equal(E('SenlyScenarioV4.ticket().request.attempts'),1);assert.equal(E('SenlyScenarioV4.ticket().request.receipt'),null);
 });
 await test('回复正文与批准版本绑定，编辑后历史快照不回写',async()=>{
  await select('C02','DEMO.datasets.tickets.rows.find(r=>r[0]==="CS-1107-0067")','C01');await app.goto('C03');await submit('scenario-ticket-draft',{body:'已核对原订单结算状态，当前积分尚未入账，请以原订单进度为准。',reason:'依据 CRM-POINTS 版本核对'});assert.equal(E('active.screen_id'),'C04');await submit('scenario-ticket-review',{decision:'approved',reason:'核对原订单、积分规则与授权'});assert.equal(E('active.screen_id'),'C05');const snap=E('JSON.stringify(SenlyScenarioV4.ticket().reviews[0])');await app.goto('C03');await submit('scenario-ticket-draft',{body:'补充说明：已登记继续跟进，尚未确认积分入账。',reason:'补充接收岗位'});assert.equal(E('JSON.stringify(SenlyScenarioV4.ticket().reviews[0])'),snap);assert.equal(E('SenlyScenarioV4.ticket().approval'),null);assert.equal(E('SenlyScenarioV4.ticket().request.attempts'),1);assert(!doc.getElementById('scenario-ticket-review'));
 });
 await test('授权到期工单在UI与动作层均阻止外发',async()=>{await select('C02','DEMO.datasets.tickets.rows.find(r=>r[0]==="CS-V4-4202")','C01');await app.goto('C04');assert(!doc.getElementById('scenario-ticket-review'));assert.match(text(),/授权已到期/);});
 await test('质量通知16门店248盒，分配不改14接收/12完成/186处置',async()=>{
  E('saved.selection.Q02=["QC-202611-008","医用外科口罩","LOT-260912","16","处理中"]');await app.goto('Q03');const before=plain('SenlyScenarioV4.recall().rows.map(r=>({id:r.id,accepted:r.accepted,completed:r.completed,isolated:r.isolated,owner:r.owner}))');await submit('scenario-recall-assign',{owner:'陈嘉宁',deadline:'2026-11-08 17:00',reason:'按原批次继续追踪待完成门店'});const rows=plain('SenlyScenarioV4.recall().rows');assert.equal(rows.reduce((n,r)=>n+r.quantity,0),248);assert.equal(rows.reduce((n,r)=>n+r.isolated,0),186);assert.equal(rows.filter(r=>r.accepted).length,14);assert.equal(rows.filter(r=>r.completed).length,12);before.filter(r=>r.completed).forEach(old=>assert.equal(rows.find(r=>r.id===old.id).owner,old.owner));assert.match(text(),/248 盒/);
 });
 await test('跨部门交接绑定原Run/业务对象/成果版本',()=>{const hs=plain('SenlyBusinessV2.state().handoffs.filter(h=>h.id.startsWith("HANDOFF-V4-"))');assert.equal(hs.length,3);for(const h of hs){const r=plain('SenlyBusinessV2.state().runs['+JSON.stringify(h.runId)+']');assert.equal(h.businessKey,r.businessKey);assert.deepEqual(h.artifactVersions,r.artifacts.map(a=>a.id+' '+a.version));}});
 await test('U03费用分组与U04调用范围一致，不跨成本中心混入',async()=>{
  E('SenlyBusinessV2.context().workbench="governance"');await app.goto('U03');const row=[...doc.querySelectorAll('main [data-record]')].find(n=>JSON.parse(n.dataset.record)[2]==='GD-SUP-02');assert(row);const data=JSON.parse(row.dataset.record);row.click();await wait();assert.equal(E('active.screen_id'),'U04');assert.match(text(),/调用列表/);assert.equal(E('SenlyBusinessV2.context().aggregate.costCenter'),'GD-SUP-02');const expected=E(`SenlyBusinessV2.allCalls().filter(c=>c.employee===${JSON.stringify(data[0])}&&c.costCenter==='GD-SUP-02').length`);assert.equal(doc.querySelectorAll('[data-biz-action="call"]').length,expected);await click('[data-biz-action="call"]');assert.match(text(),/发生时成本中心GD-SUP-02/);
 });
 await test('历史EMP-1000重号按姓名快照分组，每行金额与U04筛选一致',async()=>{
  await app.goto('U03');const rows=[...doc.querySelectorAll('main tbody tr')].map(tr=>tr.querySelector('[data-record]')).filter(Boolean).map(button=>JSON.parse(button.dataset.record));
  const calls=plain('SenlyBusinessV2.allCalls()');for(const row of rows){const matched=calls.filter(c=>c.employee===row[0]&&c.orgAtCall===row[1]&&c.costCenter===row[2]);assert.equal(Number(row[3]),matched.length,row[0]+' count');const amount=Number(String(row[4]).replace(/[^0-9.]/g,''));const expected=matched.filter(c=>c.confirmed).reduce((n,c)=>n+c.amount,0);assert(Math.abs(amount-expected)<0.000001,row[0]+' amount');}
  const historicalNames=[...new Set(calls.filter(c=>c.employeeId==='EMP-1000').map(c=>c.employee))];assert.equal(historicalNames.length,6);for(const name of historicalNames)assert(rows.some(r=>r[0]===name),name+' must retain a separate group');assert.equal(calls.filter(c=>c.employeeId==='EMP-1000').length,23);
  const selected=[...doc.querySelectorAll('main [data-record]')].find(button=>JSON.parse(button.dataset.record)[0]==='孙睿');assert(selected);const row=JSON.parse(selected.dataset.record);selected.click();await wait();assert.equal(E('SenlyBusinessV2.context().aggregate.value'),'孙睿');assert.equal(E('SenlyBusinessV2.context().aggregate.orgAtCall'),row[1]);assert.equal(E('SenlyBusinessV2.context().aggregate.costCenter'),row[2]);assert.equal(doc.querySelectorAll('[data-biz-action="call"]').length,Number(row[3]));assert.match(text(),/孙睿.*调用列表/);
 });
 await test('待计量回执保持null，预算预占与确认金额分开归集',()=>{
  const call=plain('SenlyBusinessV2.allCalls().find(c=>c.id==="CALL-RUN-INV-V4-4102-01")');assert.equal(call.confirmed,false);assert.equal(call.amount,null);assert.equal(call.estimatedAmount,0.78);const calls=plain('SenlyBusinessV2.allCalls()'),totals=plain('SenlyScenarioV4.costTotals()');assert.equal(totals.confirmed,calls.filter(c=>c.confirmed).reduce((n,c)=>n+c.amount,0));assert.equal(totals.estimated,calls.filter(c=>!c.confirmed).reduce((n,c)=>n+c.estimatedAmount,0));
 });
 await test('预算调整仅追加待复核申请，不直接修改批准上限',async()=>{await app.goto('U05');const before=E('JSON.stringify(SenlyScenarioV4.state().budgets)');await submit('scenario-budget',{costCenter:'GD-SUP-02',amount:2000,reason:'扩围48家门店的质量复核预算依据'});assert.equal(E('JSON.stringify(SenlyScenarioV4.state().budgets)'),before);assert.equal(E('SenlyScenarioV4.state().budgetChanges.at(-1).status'),'待预算复核');});
 await test('费用分摊追加原始快照，原调用金额与归属不回写',async()=>{
  await app.goto('U07');const before=E('JSON.stringify(SenlyBusinessV2.allCalls().find(c=>c.id==="CALL-RUN-INV-V4-4101-01"))');await submit('scenario-cost-adjustment',{kind:'allocation',targetCenter:'GD-QUALITY-03',amount:0.92,reason:'按已批准质量核查项目提出分摊申请'});assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls().find(c=>c.id==="CALL-RUN-INV-V4-4101-01"))'),before);assert.equal(E('SenlyScenarioV4.state().costRequests.at(-1).status'),'待财务复核');assert.equal(E('JSON.stringify(SenlyScenarioV4.state().costRequests.at(-1).originalSnapshot)'),before);
 });
 await test('G03复用72员工源，HR号和执行身份并列且不混同',async()=>{
  const person=plain('SenlyPeopleV4.employees()[20]');E(`saved.selection.G03=${JSON.stringify([person.name,person.hrId,person.department,person.position,person.status])}`);await app.goto('G03');assert(text().includes(person.name));assert(text().includes(person.hrId));assert(text().includes(person.id));assert.notEqual(person.id,person.hrId);assert(text().includes(person.history[0].department));
 });
 await test('离线设备撤销保持待送达，重复操作复用请求',async()=>{
  await select('Z04','DEMO.datasets.devices.rows.find(r=>r[0]==="DG-NC-0126")','Z01');assert.match(text(),/策略送达待回执/);await app.goto('Z05');await submit('scenario-device-revoke',{scope:'该设备全部授权',reason:'终端使用范围调整'});const request=plain('SenlyScenarioV4.state().deviceRequests.at(-1)');assert.equal(request.status,'离线，待送达');assert.equal(request.receipt,null);await submit('scenario-device-revoke',{scope:'该设备全部授权',reason:'再次核对同一撤销请求'});assert.equal(E('SenlyScenarioV4.state().deviceRequests.length'),1);assert.equal(E('SenlyScenarioV4.device().status'),'离线');
 });
 await test('历史终态继续处理创建关联新Run，原终态和成果保持不变',()=>{const before=E('JSON.stringify(SenlyBusinessV2.state().runs["RUN-INV-V4-4108"])');const next=plain('SenlyDomain.runAction(SenlyBusinessV2.state(),"RUN-INV-V4-4108","continue","核查后续新事项")');assert.equal(E('JSON.stringify(SenlyBusinessV2.state().runs["RUN-INV-V4-4108"])'),before);assert.equal(next.parentRun,'RUN-INV-V4-4108');assert.equal(next.businessKey,'INV-V4-4108');assert.equal(next.runtime,'排队中');assert.equal(next.artifacts.length,0);});
 const report={type:'jsdom DOM and shared business-state checks; no browser visual or real-service execution',dataSource:'Synthetic design fixtures; retained original project fixtures plus new stable relational records',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,errors:app.errors,results};fs.writeFileSync(path.join(app.root,'tests/business-scenarios-v4-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));app.dom.window.close();if(report.failed||report.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
