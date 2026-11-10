const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
(async()=>{
 const a=await createApp(),w=a.w,d=w.document,E=a.evaluate,results=[];
 const tick=()=>new Promise(r=>setTimeout(r,5));
 const clickRoute=(node,target)=>new Promise((resolve,reject)=>{
  assert(node);const finish=()=>{if(E('active.screen_id')===target&&w.location.hash.slice(1).split('?')[0]===target){clearTimeout(timer);w.removeEventListener('hashchange',finish);resolve();}};
  const timer=setTimeout(()=>{w.removeEventListener('hashchange',finish);reject(new Error('Click did not complete route '+target+'; active='+E('active.screen_id')+'; hash='+w.location.hash));},3000);
  w.addEventListener('hashchange',finish);node.click();finish();
 });
 const role=async value=>{E(`SenlyExperienceV3.switchRole(${JSON.stringify(value)})`);await tick();};
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(e){results.push({name,status:'FAIL',error:e.message});}};
 const nav=()=>[...d.querySelectorAll('#sidebar .nav-scroll a')].map(n=>n.hash.slice(1).split('?')[0]);
 await test('前稿页面仅移除本轮要求的3个时序预测页，其余注册完整且无重复',()=>{const previous=JSON.parse(fs.readFileSync(path.join(a.root,'baseline-evidence/v6/v6-surface-audit.json'),'utf8')).results.map(r=>r.id),retired=['M09','M10','M11'];assert(previous.length===271);for(const id of previous)assert.equal(E('!!byId['+JSON.stringify(id)+']'),!retired.includes(id),id);assert.equal(E('catalog.length'),288);assert.equal(E('new Set(catalog.map(p=>p.screen_id)).size'),E('catalog.length'));assert.equal(E('byId.U09.parent'),'U08');assert.equal(E('byId.U08.parent'),'');});
 await test('三类首页保留原IP并缩短卡片，保留头部浮出与阴影',async()=>{
  for(const r of ['employee','developer','governance']){await role(r);await a.goto('H01');const img=d.querySelector('.home-hero .hero-character');assert(img);assert.equal(img.getAttribute('src'),'assets/master/ip-welcome.png');assert(!img.hasAttribute('style'));}
  const css=fs.readFileSync(path.join(a.root,'experience-v4.css'),'utf8');assert.match(css,/#content\[data-page="H01"\] \.home-hero\{[^}]*overflow:visible/);assert.match(css,/height:168px;min-height:168px;margin:28px 0 24px/);assert.match(css,/width:208px;height:208px/);assert.match(css,/object-fit:contain/);assert.match(css,/filter:drop-shadow/);
  const original=path.resolve(a.root,'../senly-v3/assets/master/ip-welcome.png');if(fs.existsSync(original)){const sha=p=>crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');assert.equal(sha(original),sha(path.join(a.root,'assets/master/ip-welcome.png')));}
 });
 await test('新对话保留历史与输入框，使用整宽主区和明确的窄外边距',async()=>{
  await role('employee');await clickRoute(d.querySelector('#top-new-chat'),'W02');assert.equal(E('active.screen_id'),'W02');assert(d.querySelector('.conversation-history'));assert(d.querySelector('#chat-form textarea'));assert(d.querySelector('.conversation-welcome'));
  const css=fs.readFileSync(path.join(a.root,'experience-v4.css'),'utf8');assert.match(css,/max-width:none;width:100%;padding:16px 20px 20px 12px/);assert.match(css,/grid-template-columns:190px minmax\(0,1fr\);gap:16px/);assert.match(css,/\.conversation-main\{\s*width:100%;max-width:none;padding:0/);assert.match(css,/\.product-embedded-result/);
 });
 await test('管理首页有前五名与完整排名入口；菜单仅向管理工作台显示',async()=>{
  await role('governance');await a.goto('H01');assert.equal(d.querySelectorAll('.people-home-list [data-people-id]').length,5);assert(d.querySelector('.people-home-panel a[href^="#U08"]'));assert(nav().includes('U08'));
  for(const r of ['employee','developer']){await role(r);assert(!nav().includes('U08'));assert(!E("SenlyExperienceV3.discoverable('U08')"));}
 });
 await test('排名与详情均使用独立主菜单选中态，不混入费用二级导航',async()=>{
  await role('governance');await a.goto('U08');assert.equal(E('SenlyExperienceV3.activeNav()'),'U08');assert.equal(d.querySelectorAll('.persistent-secondary').length,0);assert(d.querySelector('.people-rank-table'));
  await a.goto('U09?employee=EMP-1001');assert.equal(E('SenlyExperienceV3.activeNav()'),'U08');assert.match(d.querySelector('h1').textContent,/李晓晴/);
 });
 await test('72 人目录的 HR 编号与执行身份各自唯一，组织列表共享同一目录',()=>{
  assert.equal(E('SenlyPeopleV4.employees().length'),72);assert.equal(E('new Set(SenlyPeopleV4.employees().map(p=>p.id)).size'),72);assert.equal(E('new Set(SenlyPeopleV4.employees().map(p=>p.hrId)).size'),72);assert.equal(E('new Set(SenlyPeopleV4.employees().map(p=>p.name)).size'),72);assert.equal(E("dataset('G02').rows.length"),72);assert.equal(E("dataset('G02').rows[0][1]"),'EMP-002846');
 });
 await test('2,211组员工周期账与12个智能体逐一对账，3个新研发智能体没有生产用量',()=>{
  assert.equal(E('SenlyPeopleV4.ledger().length'),2211);assert(E('SenlyPeopleV4.reconciliation().length===12&&SenlyPeopleV4.reconciliation().every(r=>r.matched)'));assert(E("SenlyPeopleV4.reconciliation().filter(r=>['代码审查助手','接口联调助手','发布排障助手'].includes(r.agent)).every(r=>r.calls===0&&r.adopted===0&&r.cost===0)"));assert(E('SenlyPeopleV4.ledger().every(r=>r.calls===r.success+r.failures&&r.adopted<=r.success&&r.costCents>=0&&Number.isInteger(r.costCents))'));
 });
 await test('未激活、入职时间、离职时间均影响周期活跃数据',()=>{
  assert(E("SenlyPeopleV4.ledger().every(r=>!SenlyPeopleV4.employees().find(p=>p.id===r.employeeId&&p.status==='待激活'))"));assert(E("SenlyPeopleV4.ledger().filter(r=>r.employeeId==='EMP-1061').every(r=>r.date>='2026-11-03')"));assert(E("SenlyPeopleV4.ledger().filter(r=>r.employeeId==='EMP-1067').every(r=>r.date<='2026-11-04')"));
 });
 await test('调岗前后保留发生时部门，不把历史费用改到新部门',()=>{
  assert(E("(()=>{const p=SenlyPeopleV4.employees().find(p=>p.id==='EMP-1021'),r=SenlyPeopleV4.ledger().filter(x=>x.employeeId===p.id);return r.some(x=>x.date<'2026-11-05'&&x.departmentAtCall===p.previousDepartment)&&r.some(x=>x.date>='2026-11-05'&&x.departmentAtCall===p.department)})()"));
 });
 await test('榜单按已采用次数排序，可切换费用排序和翻页',async()=>{
  await a.goto('U08');const rows=E('SenlyPeopleV4.summaryRows()');assert(rows.every((p,i)=>!i||rows[i-1].adopted>=p.adopted));d.querySelector('[data-people-sort="cost"]').click();assert.equal(E('SenlyPeopleV4.state().filters.sort'),'cost');const sorted=E('SenlyPeopleV4.summaryRows()');assert(sorted.every((p,i)=>!i||sorted[i-1].cost>=p.cost));d.querySelector('[data-people-page="2"]').click();assert.equal(E('SenlyPeopleV4.state().page'),2);assert.equal(d.querySelectorAll('.people-rank-table tbody tr').length,10);
 });
 await test('部门、日期、地区与智能体组合筛选同步影响排名和汇总',async()=>{
  const f=d.querySelector('#people-filter-form');f.elements.department.value='运营管理中心';f.elements.region.value='广州';f.elements.from.value='2026-11-03';f.elements.to.value='2026-11-05';f.elements.agent.value=E('SenlyProductV3.agents()[0].id');f.requestSubmit();const rows=E('SenlyPeopleV4.filtered()');assert(rows.length);assert(rows.every(r=>r.departmentAtCall==='运营管理中心'&&r.region==='广州'&&r.date>='2026-11-03'&&r.date<='2026-11-05'));assert.equal(E('SenlyPeopleV4.state().page'),1);
 });
 await test('无效日期不覆盖已选择范围',async()=>{const old=E('JSON.stringify(SenlyPeopleV4.state().filters)'),f=d.querySelector('#people-filter-form');f.elements.from.value='2026-11-07';f.elements.to.value='2026-11-01';f.requestSubmit();assert.equal(E('JSON.stringify(SenlyPeopleV4.state().filters)'),old);assert.match(d.querySelector('#toast').textContent,/不能晚于/);});
 await test('搜索和空结果恢复有实际交互；可以查看全部 72 位员工',async()=>{
  d.querySelector('[data-people-action="reset"]').click();const input=d.querySelector('#people-search');input.value='不存在的员工';input.dispatchEvent(new w.Event('change',{bubbles:true}));assert.match(d.querySelector('.people-ranking').textContent,/没有使用记录/);d.querySelector('[data-people-action="reset"]').click();const f=d.querySelector('#people-filter-form');f.elements.scope.value='all';f.requestSubmit();assert.equal(E('SenlyPeopleV4.summaryRows().length'),72);
 });
 await test('员工详情展示身份、按日归集、具体智能体与原始任务链接',async()=>{
  E("SenlyPeopleV4.goPerson('EMP-1001')");await tick();assert.match(w.location.hash,/U09\?employee=EMP-1001/);const text=d.querySelector('main').textContent;assert.match(text,/EMP-002846/);assert.match(text,/EMP-1001/);assert.match(text,/每日使用明细/);assert(d.querySelectorAll('[data-people-agent]').length>1);assert(d.querySelectorAll('a[href^="#R05?run="]').length>0);
 });
 await test('首页全组织榜单跳转显式恢复同一范围，不沿用先前部门或智能体筛选',async()=>{
  E("SenlyPeopleV4.state().filters.department='药事管理中心';SenlyPeopleV4.state().filters.agent='NOT-A-MATCH'");await a.goto('H01');const button=d.querySelector('.people-home-list [data-people-id]'),person=button.dataset.peopleId,expected=Number(button.querySelector('.people-home-value strong').textContent);await clickRoute(button,'U09');assert.equal(E('SenlyPeopleV4.state().filters.department'),'全部');assert.equal(E('SenlyPeopleV4.state().filters.agent'),'全部');assert.equal(E(`SenlyPeopleV4.totals(SenlyPeopleV4.filtered().filter(r=>r.employeeId===${JSON.stringify(person)})).adopted`),expected);assert.match(d.querySelector('.people-profile').textContent,/全部智能体/);
  E("SenlyPeopleV4.state().filters.department='药事管理中心'");await a.goto('H01');await clickRoute(d.querySelector('.people-home-panel a[href^="#U08"]'),'U08');assert.equal(E('SenlyPeopleV4.state().filters.department'),'全部');assert.equal(E('active.screen_id'),'U08');
 });
 await test('员工编号无效时不展示其他人的记录',async()=>{await a.goto('U09?employee=NOT-A-PERSON');assert.match(d.querySelector('main').textContent,/员工记录未找到|员工记录不存在/);assert(!d.querySelector('.people-profile'));});
 await test('业务或开发角色不能通过直接地址查看员工排名数据',async()=>{
  for(const r of ['employee','developer']){await role(r);await a.goto('U08');assert(!d.querySelector('.people-rank-table'));assert.match(d.querySelector('main').textContent,/管理工作台/);}
 });
 await test('导出排名与员工明细含完整数据和明确统计字段',async()=>{
  await role('governance');await a.goto('U08');E("SenlyStudio.download=(name,text,type)=>{globalThis.__peopleExport={name,text,type}};");d.querySelector('[data-people-action="export"]').click();let file=E('__peopleExport');assert.match(file.name,/员工使用排名/);assert.match(file.text,/采用率/);assert(file.text.split('\r\n').length>60);await a.goto('U09?employee=EMP-1001');d.querySelector('[data-people-action="export-person"]').click();file=E('__peopleExport');assert.match(file.name,/李晓晴/);assert.match(file.text,/发生时部门/);assert.match(file.text,/EMP-002846/);
 });
 await test('新页面无设计验证、演示或模拟说明标识',async()=>{for(const id of ['H01','U08','U09']){await a.goto(id);assert(!/设计验证|演示|模拟/.test(d.querySelector('main').textContent));}});
 const report={suite:'v7-layout-contracts-and-employee-usage',type:'jsdom DOM/state and static CSS contracts; no visual browser verification',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,uncaught:a.errors,results};
 fs.writeFileSync(a.root+'/tests/experience-v7-results.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));w.close();if(report.failed||a.errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1)});
