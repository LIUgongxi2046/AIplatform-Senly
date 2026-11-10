const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
(async()=>{
 const app=await createApp(),w=app.w,d=w.document,E=app.evaluate,results=[];
 const read=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const hash=value=>crypto.createHash('sha256').update(value).digest('hex');
 const original={calls:E('JSON.stringify(SenlyBusinessV2.allCalls())'),ledger:E('JSON.stringify(SenlyPeopleV4.ledger())'),cases:E('JSON.stringify(SenlyBusinessV2.state().cases)')};
 const q=s=>{const el=d.querySelector(s);assert(el,'Missing '+s);return el;};
 const click=async el=>{const target=el.getAttribute('href');if(!target){el.click();await new Promise(r=>setTimeout(r,0));return;}await new Promise((resolve,reject)=>{const done=()=>{if(w.location.hash===target&&E('active.screen_id')===target.slice(1).split('?')[0]){clearTimeout(timer);w.removeEventListener('hashchange',done);resolve();}};const timer=setTimeout(()=>{w.removeEventListener('hashchange',done);reject(new Error('Click did not reach '+target));},2500);w.addEventListener('hashchange',done);el.click();done();});};
 const setRole=async role=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(role)+')');await app.goto('H01');};
 const submit=(form,value)=>{const button=[...form.querySelectorAll('button[type="submit"]')].find(x=>x.value===value)||form.querySelector('button[type="submit"]');form.dispatchEvent(new w.SubmitEvent('submit',{bubbles:true,cancelable:true,submitter:button}));};
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(e){results.push({name,status:'FAIL',error:e.stack});console.error(name+'\n'+e.stack);}};
 await test('业务侧栏只保留一个工作入口，任务/计划/成果在同层切换',async()=>{
  await setRole('employee');const side=[...d.querySelectorAll('.nav-scroll a')];assert.equal(side.filter(x=>x.getAttribute('href')==='#H01').length,1);assert(!side.some(x=>x.getAttribute('href')==='#W01'));
  const tabs=[...d.querySelectorAll('.nav7-secondary a')].map(x=>x.getAttribute('href'));for(const id of ['H01','W01','W06','W12','W10'])assert(tabs.includes('#'+id));
  await click(q('.nav7-secondary a[href="#W01"]'));assert.equal(q('h1').textContent,'业务工作台');assert.equal(q('.work9-section-title').tagName,'H2');assert.equal(q('.work9-section-title').textContent,'我的任务');assert.equal(d.querySelectorAll('.personal-welcome').length,0);
 });
 await test('业务首页四个数字均可点击，任务与待办明细只包含本人原Run',async()=>{
  await app.goto('H01');const links=[...d.querySelectorAll('.metric-grid a.work7-metric')].map(x=>x.getAttribute('href'));assert.equal(links.length,4);
  const owned=read('SenlyExperienceV3.ownedRuns()');
  await click(q('.work7-metric[href="#H02?metric=myTasks"]'));assert.equal(q('[data-work7-value]').textContent,owned.length+' 项');
  const runs=[...d.querySelectorAll('table a[href^="#R02?"]')].map(x=>new URLSearchParams(x.getAttribute('href').split('?')[1]).get('run'));assert(runs.length);assert(runs.every(id=>owned.some(r=>r.id===id)));
  await click(q('table a[href^="#R02?"]'));const run=new URLSearchParams(w.location.hash.split('?')[1]).get('run');assert(owned.some(r=>r.id===run));assert(q('.nav7-back').href.includes('H02'));await click(q('.nav7-back'));assert(w.location.hash.includes('myTasks'));
  await app.goto('H02?metric=myPending');const count=owned.filter(r=>!['已完成','已取消'].includes(r.runtime)||/待|差异|异常/.test(r.business||'')).length;assert.equal(q('[data-work7-value]').textContent,count+' 项');
 });
 await test('业务费用与成果使用同一任务范围，无回执费用不被归零',async()=>{
  const list=read('SenlyExperienceV3.ownedRuns()'),calls=list.flatMap(r=>r.calls),sum=calls.filter(c=>c.confirmed).reduce((n,c)=>n+(c.amount||0),0);
  await app.goto('H02?metric=myCost');assert.equal(q('[data-work7-value]').textContent,'¥'+sum.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}));
  assert.equal(d.querySelectorAll('table a[href^="#U04?"]').length,calls.length);await click(q('table a[href^="#U04?"]'));assert.match(w.location.hash,/call=CALL-/);
  await app.goto('H02?metric=myArtifacts');assert.equal(q('[data-work7-value]').textContent,list.flatMap(r=>r.artifacts).length+' 份');assert(d.querySelectorAll('table a[href^="#W13?"]').length>0);
 });
 await test('本人调用详情保留业务层级，不暴露管理费用菜单或其他人的调用',async()=>{
  const mine=read('SenlyExperienceV3.ownedRuns().flatMap(r=>r.calls)'),other=read('SenlyBusinessV2.allCalls()').find(c=>!mine.some(m=>m.id===c.id));assert(other);
  await app.goto('U04?call='+mine[0].id);assert.match(q('.page-breadcrumb').textContent,/业务工作台\/任务费用明细\//);assert.equal(q('main').dataset.navRoot,'H01');assert.equal(d.querySelectorAll('.nav7-secondary').length,0);assert(!q('main').textContent.includes('预算控制'));
  await app.goto('U04?call='+other.id);assert.match(q('h1').textContent,/不可用/);assert(!q('main').textContent.includes(other.id));
 });
 await test('业务不能从统计地址读取管理周期账或跨角色明细',async()=>{
  for(const metric of ['usageCost','quality','agents','not-exist']){await app.goto('H02?metric='+metric);assert.match(q('h1').textContent,/不可用/);assert.equal(d.querySelectorAll('table tbody tr').length,0);}
 });
 await test('需求菜单只保留提交、进度与本人验收，旧规划不混入业务页签',async()=>{
  await app.goto('B01');assert.equal(q('h1').textContent,'我的需求');const labels=[...d.querySelectorAll('.nav7-secondary a')].map(x=>x.textContent);assert.deepEqual(labels,['我的需求','提交需求','待我验收']);assert(!q('main').textContent.includes('推进路线'));assert(!q('main').textContent.includes('建设计划'));
  await click(q('table a[href^="#B27?"]'));assert(q('.work7-progress'));assert.match(q('.page-breadcrumb').textContent,/我的需求/);
 });
 let created;
 await test('提交业务需求后生成独立编号与可返回的进度，信息不丢失',async()=>{
  await app.goto('B02');const form=q('#work7-request-form');Object.assign(form.elements.title,{value:'盘点差异三方核查'});form.elements.scope.value='广州 16 家门店、仓库与运营岗位';form.elements.goal.value='按门店、商品与批次核对账面、盘点和在途数量。';form.elements.acceptance.value='覆盖冻结、短少、单位变化和延迟回执四类异常。';form.elements.attachments.value='盘点样例-v2.xlsx；岗位范围-v1.md';submit(form,'submit');
  await new Promise(r=>setTimeout(r,20));created=new URLSearchParams(w.location.hash.split('?')[1]).get('request');assert(created?.startsWith('REQ-NEW-'));assert.match(q('main').textContent,/盘点差异三方核查/);const record=read('SenlyWorkspaceV7.state().requests.find(r=>r.id==='+JSON.stringify(created)+')');assert.equal(record.owner,'李晓晴');assert.equal(record.status,'评估中');assert.equal(record.attachments.length,2);assert.equal(record.timeline.length,1);
 });
 await test('开发角色无法查看或通过表单修改业务人员的个人需求',async()=>{
  await setRole('developer');await app.goto('B27?request='+created);assert.match(q('h1').textContent,/不可用/);await app.goto('B02?request='+created);assert.match(q('h1').textContent,/不可用/);assert.equal(d.querySelectorAll('#work7-request-form').length,0);
  await setRole('employee');await app.goto('B27?request='+created);assert.match(q('main').textContent,/盘点差异三方核查/);
 });
 await test('业务验收要求逐项核对，提交后原需求保留处理记录',async()=>{
  await app.goto('B26?request=REQ-202611-0001');const form=q('#work7-acceptance-form');form.elements.note.value='已核对正常与跨日退款样本，来源可以定位。';submit(form,'accept');assert.equal(E('SenlyWorkspaceV7.state().requests.find(r=>r.id==="REQ-202611-0001").status'),'待我验收');assert.match(q('#toast').textContent,/逐项/);
  form.querySelectorAll('input[type="checkbox"]').forEach(x=>x.checked=true);submit(form,'accept');await new Promise(r=>setTimeout(r,20));const result=read('SenlyWorkspaceV7.state().requests.find(r=>r.id==="REQ-202611-0001")');assert.equal(result.status,'已交付');assert.equal(result.timeline.at(-1).title,'业务验收通过');assert.equal(result.criteria.filter(x=>x.checked).length,4);
 });
 await test('管理首页四项统计全部下钻，价值漏斗分别保留阶段范围',async()=>{
  await setRole('governance');assert.equal(d.querySelectorAll('.metric-grid a.work7-metric').length,4);const expected={eligible:1480,ai:1186,adopted:1024,quality:956};
  for(const [key,value] of Object.entries(expected)){await app.goto('H01');await click(q('.experience-funnel a[href="#H02?metric='+key+'"]'));assert.equal(q('[data-work7-value]').textContent,value+' 项');assert.equal(d.querySelectorAll('table tbody tr').length,12);}
  await click(q('table a[href^="#H03?"]'));assert.match(q('h1').textContent,/业务成效记录/);assert.match(q('main').textContent,/业务认可/);
 });
 await test('管理需求列表按提交人显示操作，待我验收只包含本人需求',async()=>{
  await app.goto('B01');const foreign=read('SenlyWorkspaceV7.state().requests.find(r=>r.owner!==SenlyExperienceV3.role().person&&r.status==="待补充")');assert(foreign);
  const row=[...d.querySelectorAll('table tbody tr')].find(tr=>tr.textContent.includes(foreign.id));assert(row);assert(!row.querySelector('a[href^="#B02?"]'));assert(row.querySelector('a[href^="#B27?"]'));
  await app.goto('B26');const own=read('SenlyWorkspaceV7.state().requests.filter(r=>r.owner===SenlyExperienceV3.role().person&&r.status==="待我验收")');const actions=[...d.querySelectorAll('table a[href^="#B26?"]')];assert.equal(actions.length,own.length);assert(actions.every(a=>own.some(r=>a.getAttribute('href').includes(r.id))));
 });
 await test('管理费用下钻使用周期账，总额与员工排名一致',async()=>{
  await app.goto('H01');await click(q('.work7-metric[href="#H02?metric=usageCost"]'));assert.equal(q('[data-work7-value]').textContent,'¥5,381.60');assert.match(q('main').textContent,/归集记录/);assert.match(q('main').textContent,/2,211|2211/);
  assert.equal(d.querySelectorAll('table a[data-work7-person]').length,12);
 });
 await test('员工日期卡片下钻保持员工和日期范围，返回保留来源',async()=>{
  await app.goto('U09?employee=EMP-1001');const card=[...d.querySelectorAll('.work7-metric')].find(x=>x.textContent.includes('活跃天数'));assert(card);await click(card);assert.equal(q('[data-work7-value]').textContent,'7 天');assert.equal(d.querySelectorAll('table tbody tr').length,7);await click(q('table a[href^="#H02?"]'));assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('employee'),'EMP-1001');assert.match(q('main').textContent,/当前员工|2026-11/);
 });
 await test('员工编号搜索后的调用统计下钻保留同一人员范围',async()=>{
  await app.goto('U08');const input=q('#people-search');input.value='EMP-002846';input.dispatchEvent(new w.Event('change',{bubbles:true}));
  const card=[...d.querySelectorAll('.work7-metric')].find(x=>x.textContent.includes('调用次数'));assert(card);assert.match(card.textContent,/357/);await click(card);
  assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('peopleQuery'),'EMP-002846');assert.equal(q('[data-work7-value]').textContent,'357 次');assert(d.querySelectorAll('table tbody tr').length>0);
 });
 await test('员工详情深链恢复指定日期并正确解析HR编号，统计不沿用旧范围',async()=>{
  await app.goto('U09?employee=EMP-002846&rangeFrom=2026-11-02&rangeTo=2026-11-03');assert.match(q('h1').textContent,/李晓晴/);assert.match(q('main').textContent,/2026-11-02 至 2026-11-03/);
  const card=[...d.querySelectorAll('.work7-metric')].find(x=>x.textContent.includes('活跃天数'));assert(card);await click(card);const p=new URLSearchParams(w.location.hash.split('?')[1]);assert.equal(p.get('employee'),'EMP-1001');assert.equal(p.get('rangeFrom'),'2026-11-02');assert.equal(p.get('rangeTo'),'2026-11-03');assert.equal(q('[data-work7-value]').textContent,'2 天');
  await app.goto('U09?employee=EMP-1001&rangeFrom=2026-11-03&rangeTo=2026-11-02');assert.match(q('h1').textContent,/不可用/);
 });
 await test('管理侧栏独立展示HeySenly记录，统计筛选与会话行一致',async()=>{
  await app.goto('H01');assert(q('.nav-scroll a[href="#Y22"]'));await click(q('.nav-scroll a[href="#Y22"]'));assert.equal(q('h1').textContent,'HeySenly 记录');assert.equal(d.querySelectorAll('#hey-launcher').length,0);
  const count=E('SenlyWorkspaceV7.allHey().length');assert(q('main').textContent.includes(count+' 条记录'));await click(q('.work7-metric[href="#Y22?status='+encodeURIComponent('已中止')+'"]'));const expected=E('SenlyWorkspaceV7.allHey().filter(r=>r.status==="已中止").length');assert.equal(d.querySelectorAll('table tbody tr').length,expected);assert([...d.querySelectorAll('table .pill')].some(x=>x.textContent==='已中止'));
 });
 await test('HeySenly草稿统计包含已结束的保存会话，不按状态漏算',async()=>{
  await app.goto('Y22?draft=saved');const expected=E('SenlyWorkspaceV7.allHey().filter(r=>r.draftId).length');assert.equal(d.querySelectorAll('table tbody tr').length,Math.min(12,expected));
 });
 await test('HeySenly草稿下钻后再次筛选不会丢失草稿范围',async()=>{
  await app.goto('Y22?draft=saved');const expected=E('SenlyWorkspaceV7.allHey().filter(r=>r.draftId).length');submit(q('#work7-hey-filter'));await new Promise(r=>setTimeout(r,20));
  assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('draft'),'saved');assert.equal(d.querySelectorAll('table tbody tr').length,Math.min(12,expected));assert.match(q('#work7-hey-filter').textContent,/仅保存过草稿/);
 });
 await test('HeySenly导出与筛选和文本搜索后的当前范围一致',async()=>{
  await app.goto('Y22');const form=q('[data-work7-search]');form.elements.q.value='HEY-20261107-0001';submit(form);assert.equal(d.querySelectorAll('table tbody tr').length,1);
  E('window.__work7Download=SenlyStudio.download;SenlyStudio.download=(name,body,type)=>{window.__work7Export={name,body,type}}');q('[data-work7-action="export-hey"]').click();const exported=JSON.parse(E('window.__work7Export.body'));assert.equal(exported.length,1);assert.equal(exported[0].id,'HEY-20261107-0001');E('SenlyStudio.download=window.__work7Download');
  q('[data-work7-search]').elements.q.value='';submit(q('[data-work7-search]'));
 });
 await test('HeySenly复核意见单独保存，原问题、时间线与草稿不被改写',async()=>{
  await app.goto('Y22');const first=q('table a[href^="#Y23?"]');const id=new URLSearchParams(first.getAttribute('href').split('?')[1]).get('session'),before=E('JSON.stringify(SenlyWorkspaceV7.allHey().find(r=>r.id==='+JSON.stringify(id)+'))');await click(first);assert(q('.work7-question'));assert(q('.work7-timeline'));const form=q('#work7-hey-review');form.elements.status.value='需跟进';form.elements.note.value='核查原请求回执与用户停止位置，交由对应业务负责人跟进。';submit(form);assert.equal(E('SenlyWorkspaceV7.state().reviews['+JSON.stringify(id)+'].status'),'需跟进');assert.equal(E('JSON.stringify(SenlyWorkspaceV7.allHey().find(r=>r.id==='+JSON.stringify(id)+'))'),before);
 });
 await test('业务和开发不能通过记录深链读取其他员工HeySenly记录',async()=>{
  for(const value of ['employee','developer']){await setRole(value);await app.goto('Y22');assert.match(q('h1').textContent,/仅管理角色/);assert.equal(d.querySelectorAll('table').length,0);await app.goto('Y23?session=HEY-20261107-0001');assert.match(q('h1').textContent,/仅管理角色/);assert.equal(d.querySelectorAll('#hey-launcher').length,0);}
 });
 await test('非法统计与会话编号没有回退到第一条记录',async()=>{
  await setRole('governance');await app.goto('Y23?session=NOT-FOUND');assert.match(q('h1').textContent,/不存在/);assert.equal(d.querySelectorAll('#work7-hey-review').length,0);await app.goto('H03?business=NOT-FOUND');assert.match(q('h1').textContent,/不存在/);
 });
 await test('实际HeySenly追问与答复完整出现在管理记录的时间线',async()=>{
  await setRole('employee');await app.goto('Y01');q('[data-hey-v3="case"][data-scene="Y16"]').click();const form=q('.hey-v3-case-dialog [data-hey-text-form]');form.querySelector('textarea').value='公式是怎么计算的？';form.requestSubmit();
  const id=E('SenlyHeyV3.state().case.activityId'),record=read('SenlyHeyV3.recentActivity().find(r=>r.id==='+JSON.stringify(id)+')');const answer=record.timeline.findLast(t=>t.type==='answer');assert(answer?.text);
  await setRole('governance');await app.goto('Y23?session='+encodeURIComponent(id));assert(q('.work7-timeline').textContent.includes(answer.text));assert(q('main').textContent.includes('公式是怎么计算的？'));
 });
 await test('工作台与记录浏览不改写原Call、周期账、库存审批和回执',()=>{
  for(const [key,expr] of Object.entries({calls:'SenlyBusinessV2.allCalls()',ledger:'SenlyPeopleV4.ledger()',cases:'SenlyBusinessV2.state().cases'}))assert.equal(hash(E('JSON.stringify('+expr+')')),hash(original[key]),key);
 });
 await test('所有本轮交互没有未捕获DOM错误',()=>assert.deepEqual(app.errors,[]));
 const report={suite:'workspace-v7',method:'Node/jsdom actual anchors, local state and access guards; no browser rendering or external services',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,uncaught:app.errors,results};fs.writeFileSync(path.join(app.root,'tests/workspace-v7-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({...report,results:results.filter(r=>r.status==='FAIL')},null,2));w.close();if(report.failed||app.errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1)});
