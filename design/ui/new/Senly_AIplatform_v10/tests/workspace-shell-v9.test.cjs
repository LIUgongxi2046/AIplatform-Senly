'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createApp}=require('./dom-harness.cjs');
const CSSOM=require('rrweb-cssom');
const ROLES={employee:['业务工作台','李晓晴'],developer:['开发工作台','赵诚'],governance:['管理工作台','陈嘉宁']};
const TABS=['H01','W01','W06','W12','W10'];
(async()=>{
 const app=await createApp(),{w,evaluate:E}=app,d=w.document,results=[],boundaries=[];
 const read=code=>JSON.parse(JSON.stringify(E(code))),q=selector=>{const node=d.querySelector(selector);assert.ok(node,'Missing '+selector);return node;},main=()=>q('#content');
 const pause=()=>new Promise(resolve=>setTimeout(resolve,12));
 const click=async node=>{assert.ok(node);node.click();await pause();};
 const submit=async node=>{node.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await pause();};
 const role=async who=>{const select=q('#workbench-view');select.value=who;select.dispatchEvent(new w.Event('change',{bubbles:true}));await pause();};
 const home=async who=>{await role(who);await app.goto('H01');};
 const check=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
 const protectedData=Object.fromEntries(Object.entries({calls:'SenlyBusinessV2.allCalls()',ledger:'SenlyPeopleV4.ledger()',cases:'SenlyBusinessV2.state().cases',runs:'SenlyBusinessV2.state().runs',requests:'SenlyWorkspaceV7.state().requests',cohort:'SenlyBusinessV2.state().cohort',projects:'SenlyDevV4.projects()'}).map(([key,expr])=>[key,E('JSON.stringify('+expr+')')]));
 const hero=()=>main().querySelector('[data-workspace-hero-v9]');
 const cleanHero=node=>{const copy=node.cloneNode(true);copy.removeAttribute('data-workspace-hero-v9');for(const title of copy.querySelectorAll('[data-workspace-title-v9]')){title.removeAttribute('data-workspace-title-v9');title.removeAttribute('id');}return copy.outerHTML;};
 const originalHero=who=>{const template=d.createElement('template');template.innerHTML=E(who==='developer'?'SenlyDeveloperV7.home()':"SenlyWorkspaceV7.render('H01')");return template.content.querySelector('.home-hero');};
 const checkWorkspace=(id,who='employee')=>{
  const root=main();assert.equal(root.dataset.page,id);assert.equal(root.dataset.workspaceShellV9,who);assert.equal(root.dataset.workspaceSectionV9,id);
  assert.equal(root.querySelectorAll('.home-hero').length,1);assert.equal(root.querySelectorAll('h1').length,1);assert.equal(root.querySelector('h1').textContent,ROLES[who][0]);assert.ok(hero().textContent.includes(ROLES[who][1]));
  assert.equal(root.getAttribute('aria-labelledby'),root.querySelector('h1').id);assert.equal(root.querySelectorAll('.home-hero .page-breadcrumb').length,0);assert.equal(root.querySelectorAll('.home-hero .hero-character').length,1);
  if(who==='employee'){const rail=hero().nextElementSibling;assert.ok(rail.classList.contains('nav7-secondary'));assert.equal(rail.querySelectorAll('a').length,5);assert.equal(rail.querySelector('[aria-current=page]').hash.split('?')[0],'#'+id);}
  if(id!=='H01'){assert.equal(root.querySelectorAll('[data-workspace-section-title-v9]').length,1);assert.equal(root.querySelector('[data-workspace-section-title-v9]').tagName,'H2');assert.ok(root.querySelector('.work9-section-head .page-breadcrumb'));assert.equal(root.querySelectorAll('.nav7-back').length,0);assert.ok(Boolean(hero().compareDocumentPosition(root.querySelector('.work9-section-head'))&w.Node.DOCUMENT_POSITION_FOLLOWING));}
 };
 await check('共享工作台声明只覆盖实际五个业务栏目和三角色首页',()=>{
  assert.deepEqual(read("SenlyNavigationV7.workspaceTabs('employee').map(x=>x.id)"),TABS);
  for(const who of ['developer','governance'])assert.deepEqual(read('SenlyNavigationV7.workspaceTabs('+JSON.stringify(who)+')'),[]);
  for(const who of Object.keys(ROLES)){assert.ok(E('SenlyWorkspaceShellV9.section("H01",'+JSON.stringify(who)+')'));for(const id of ['W01','W06','W12','W10'])assert.equal(!!E('SenlyWorkspaceShellV9.section('+JSON.stringify(id)+','+JSON.stringify(who)+')'),who==='employee');}
  for(const id of ['H02','H03','W07','W08','W09','W11','W13','W14','R02','U04','K01','D01','U08'])assert.equal(E('SenlyWorkspaceShellV9.section('+JSON.stringify(id)+',"employee")'),null,id);
 });
 const roleHeroes={};
 await check('三角色首页完整复用原有标题、问候、IP、图层与操作',async()=>{
  for(const who of Object.keys(ROLES)){await home(who);checkWorkspace('H01',who);assert.equal(cleanHero(hero()),originalHero(who).outerHTML,who);assert.equal(hero().querySelector('.hero-character').getAttribute('src'),'assets/master/ip-welcome.png');roleHeroes[who]=hero();}
  assert.equal(new Set(Object.values(roleHeroes)).size,3);assert.equal(d.querySelectorAll('[data-workspace-hero-v9]').length,1);
 });
 await check('实际点击四个业务栏目时保留同一个hero及同一个IP节点',async()=>{
  await home('employee');const start=hero(),image=start.querySelector('.hero-character'),snapshot=start.outerHTML;
  for(const id of ['W01','W06','W12','W10','H01','W12','W01']){await click(q('.nav7-secondary a[href="#'+id+'"]'));checkWorkspace(id);assert.strictEqual(hero(),start,id);assert.strictEqual(hero().querySelector('.hero-character'),image,id);assert.equal(hero().outerHTML,snapshot,id);}
 });
 await check('栏目标题降级为h2，面包屑跟随栏目正文且导航位于头部下方',async()=>{
  const headings={W01:'我的任务',W06:'个人计划',W12:'成果文件',W10:'个人记忆'};
  for(const [id,text]of Object.entries(headings)){await app.goto(id);checkWorkspace(id);const heading=q('.work9-section-head');assert.equal(heading.querySelector('h2').textContent,text);assert.ok(heading.querySelector('.page-breadcrumb').textContent.includes(text));assert.equal(q('.nav7-secondary').nextElementSibling,heading);assert.ok(d.title.includes('业务工作台'));assert.ok(!hero().querySelector('.nav7-back'));}
 });
 await check('同栏目状态筛选和搜索重新渲染后头部节点保持，任务结果仍正确',async()=>{
  await app.goto('W01');const start=hero();await click(q('.work7-filter-links a[href="#W01?state=pending"]'));checkWorkspace('W01');assert.strictEqual(hero(),start);const expected=E('SenlyExperienceV3.ownedRuns().filter(SenlyWorkspaceV7.pending).length');assert.equal(main().querySelectorAll('tbody tr').length,Math.min(12,expected));
  const form=q('[data-work7-search]');form.elements.q.value='没有这项工作-v9';await submit(form);assert.strictEqual(hero(),start);assert.ok(main().textContent.includes('0 条记录'));assert.equal(q('.work9-section-title').textContent,'我的任务');const clear=q('[data-work7-search]');clear.elements.q.value='';await submit(clear);assert.strictEqual(hero(),start);
 });
 await check('栏目操作保留：创建计划和添加记忆进入真实下级页后返回栏目',async()=>{
  for(const [list,detail,label]of [['W06','W07','创建计划'],['W10','W11','添加记忆']]){await app.goto(list);const start=hero(),button=[...main().querySelectorAll('.page-head .actions a')].find(a=>a.textContent===label);await click(button);assert.equal(main().dataset.page,detail);assert.equal(hero(),null);assert.equal(main().dataset.workspaceShellV9,undefined);assert.ok(main().querySelector('.page-head h1'));const back=q('.nav7-back');assert.equal(back.hash,'#'+list);await click(back);checkWorkspace(list);assert.strictEqual(hero(),start);}
 });
 await check('任务对象详情保留原Run和来源筛选，返回后恢复持续工作台头部',async()=>{
  await app.goto('W01?state=pending');const start=hero(),link=main().querySelector('tbody a[href^="#R02?"]');assert.ok(link);const params=new w.URLSearchParams(link.hash.split('?')[1]),run=params.get('run');await click(link);assert.equal(main().dataset.page,'R02');assert.equal(hero(),null);assert.equal(main().querySelectorAll('[data-workspace-title-v9]').length,0);assert.equal(new w.URLSearchParams(w.location.hash.split('?')[1]).get('run'),run);assert.equal(q('.nav7-back').hash,'#W01?state=pending');await click(q('.nav7-back'));checkWorkspace('W01');assert.strictEqual(hero(),start);assert.equal(new w.URLSearchParams(w.location.hash.split('?')[1]).get('state'),'pending');
 });
 await check('成果对象详情不继承首页头部，返回成果列表保留原hero',async()=>{
  await app.goto('W12');const start=hero(),entry=q('tbody [data-target=W13]');await click(entry);assert.equal(main().dataset.page,'W13');assert.equal(hero(),null);assert.ok(main().querySelector('.page-head h1'));assert.ok(main().textContent.includes('工作成果'));const back=q('.nav7-back');assert.equal(back.hash,'#W12');await click(back);checkWorkspace('W12');assert.strictEqual(hero(),start);
 });
 await check('统计下钻使用自身标题和单一返回，不冒充工作台二级栏目',async()=>{
  for(const who of ['employee','governance']){await home(who);const start=hero(),card=main().querySelector('a[href^="#H02?"]');assert.ok(card);await click(card);assert.equal(main().dataset.page,'H02');assert.equal(hero(),null);assert.ok(main().querySelector('.page-head h1'));assert.equal(main().querySelectorAll('.nav7-back').length,1);assert.equal(q('.nav7-back').hash,'#H01');await click(q('.nav7-back'));checkWorkspace('H01',who);assert.strictEqual(hero(),start);}
 });
 await check('从业务栏目通过工作台选择器切换开发/管理时回到各自H01',async()=>{
  for(const source of ['W01','W06','W12','W10'])for(const target of ['developer','governance']){await home('employee');await app.goto(source);await role(target);assert.equal(w.location.hash,'#H01',source+' -> '+target);checkWorkspace('H01',target);assert.ok(!hero().textContent.includes('李晓晴'));assert.equal(main().querySelectorAll('[data-workspace-section-title-v9]').length,0);}
 });
 await check('返回业务角色与其栏目时恢复业务头部，不混入开发/管理信息',async()=>{
  await home('developer');const developerHero=hero();await role('governance');checkWorkspace('H01','governance');assert.notStrictEqual(hero(),developerHero);await role('employee');checkWorkspace('H01');const employeeHero=hero();await click(q('.nav7-secondary a[href="#W10"]'));checkWorkspace('W10');assert.strictEqual(hero(),employeeHero);assert.ok(!hero().textContent.includes('陈嘉宁'));assert.ok(!hero().textContent.includes('赵诚'));
 });
 await check('开发首页保留创建项目操作，持续头部没有复制原操作或绑定两次',async()=>{
  await home('developer');await app.goto('H01');assert.equal(main().querySelectorAll('.home-hero [data-dev-action=create]').length,1);await click(q('.home-hero [data-dev-action=create]'));assert.equal(q('#dialog').open,true);assert.equal(d.querySelectorAll('[data-dev-form=create]').length,1);q('#dialog').close();
 });
 await check('初始深链进入任一业务二级栏目无需先访问首页',async()=>{
  for(const id of ['W01','W06','W12','W10']){const cold=await createApp({url:'http://senly.local/#'+id});try{const root=cold.w.document.querySelector('#content'),first=root.querySelector('[data-workspace-hero-v9]');assert.equal(root.dataset.page,id);assert.equal(root.dataset.workspaceShellV9,'employee');assert.equal(root.querySelectorAll('h1').length,1);assert.equal(root.querySelector('h1').textContent,'业务工作台');assert.ok(first.textContent.includes('李晓晴'));assert.equal(root.querySelectorAll('.home-hero').length,1);assert.equal(root.querySelector('.nav7-secondary [aria-current=page]').hash,'#'+id);await cold.goto('H01');assert.strictEqual(root.querySelector('[data-workspace-hero-v9]'),first);assert.deepEqual(cold.errors,[]);}finally{cold.w.close();}}
 });
 await check('初始深链进入任务详情不生成工作台hero或改变对象身份',async()=>{
  const cold=await createApp({url:'http://senly.local/#R02?run=RUN-1107-0842&return=%23W01'});try{const root=cold.w.document.querySelector('#content');assert.equal(root.dataset.page,'R02');assert.equal(root.dataset.workspaceShellV9,undefined);assert.equal(root.querySelector('[data-workspace-hero-v9]'),null);assert.ok(root.querySelector('.page-head h1').textContent.includes('门店经营日报'));assert.equal(root.querySelector('.nav7-back').hash,'#W01');assert.equal(new cold.w.URLSearchParams(cold.w.location.hash.split('?')[1]).get('run'),'RUN-1107-0842');assert.deepEqual(cold.errors,[]);}finally{cold.w.close();}
 });
 await check('所有工作台下级和独立模块边界保持自己的标题，不被activeNav=H01误命中',async()=>{
  const samples={employee:['H02?metric=myTasks','W07','W08','W09','W11','W13?artifact=ART-RUN-1107-0842-01','W14','R02?run=RUN-1107-0842','R05?run=RUN-1107-0842','W02','A01','A02?agent=inventory','K01','K15','K16','B01','Y01'],developer:['D01','D02?project=inventory','F01','S01','K01','T11','M01','J01','R01','V01','W06'],governance:['H02?metric=eligible','H03?business=NOT-FOUND','U08','U01','Y22','B28','K20','G01','W06']};
  for(const [who,urls]of Object.entries(samples)){await home(who);for(const url of urls){await app.goto(url);const root=main();assert.equal(root.dataset.workspaceShellV9,undefined,who+' '+url);assert.equal(root.querySelectorAll('[data-workspace-hero-v9]').length,0,who+' '+url);assert.equal(root.querySelectorAll('[data-workspace-title-v9]').length,0);assert.equal(root.querySelectorAll('[data-workspace-section-title-v9]').length,0);assert.ok(root.querySelector('h1'),who+' '+url);assert.ok(!(root.getAttribute('aria-labelledby')||'').startsWith('workspace-title-v9-'));boundaries.push({role:who,route:url,page:root.dataset.page,status:'PASS'});}}
 });
 await check('重复执行共享头部和导航同步不会累积hero、h1、栏目标题或导航',async()=>{
  await home('employee');for(const id of TABS){await app.goto(id);const start=hero();E('SenlyWorkspaceShellV9.afterRender(active.screen_id);SenlyWorkspaceShellV9.afterRender(active.screen_id)');checkWorkspace(id);assert.strictEqual(hero(),start);assert.equal(main().querySelectorAll('.nav7-secondary').length,1);}
  await app.goto('W06');E('SenlyNavigationV7.afterRender(active.screen_id);SenlyWorkspaceShellV9.afterRender(active.screen_id)');checkWorkspace('W06');assert.equal(main().querySelectorAll('.page-breadcrumb').length,1);assert.equal(main().querySelectorAll('.nav7-secondary').length,1);assert.equal(cleanHero(hero()),originalHero('employee').outerHTML);
 });
 await check('共享样式逐条保留原H01头部的桌面与三个窄屏断点参数',()=>{
  const parse=(file,needle)=>{const out=new Map(),walk=(rules,media='')=>{for(const rule of rules){if(rule.cssRules){walk(rule.cssRules,media+String(rule.conditionText||rule.media?.mediaText||''));continue;}if(!rule.selectorText?.includes(needle))continue;const styles=Object.fromEntries(Array.from({length:rule.style.length},(_,i)=>[rule.style[i],rule.style.getPropertyValue(rule.style[i])])),selector=rule.selectorText.replaceAll(needle,'#WORKSPACE');out.set(media+'|'+selector,styles);}};walk(CSSOM.parse(fs.readFileSync(path.join(app.root,file),'utf8')).cssRules);return out;};
  const original=parse('experience-v4.css','#content[data-page="H01"]'),shared=parse('workspace-shell-v9.css','#content[data-workspace-shell-v9]');assert.ok(original.size>=20);for(const [key,style]of original){assert.ok(shared.has(key),key);assert.deepEqual(shared.get(key),style,key);}
  assert.equal(shared.get('|#WORKSPACE .home-hero').height,'168px');assert.equal(shared.get('|#WORKSPACE .home-hero').overflow,'visible');assert.equal(shared.get('|#WORKSPACE .home-hero .hero-character').width,'208px');assert.equal(shared.get('|#WORKSPACE .home-hero .hero-character')['object-fit'],'contain');
  const appSource=fs.readFileSync(path.join(app.root,'app.js'),'utf8');assert.ok(appSource.indexOf('SenlyWorkspaceShellV9.afterRender')>appSource.indexOf('SenlyNavigationV7.afterRender'));
 });
 await check('仅使用角色头部标记扩展样式，保持原源码/品牌IP与业务记录',()=>{
  const css=fs.readFileSync(path.join(app.root,'workspace-shell-v9.css'),'utf8');assert.ok(!css.includes('url('));assert.ok(!/position\s*:\s*fixed/.test(css));assert.ok(!/overflow\s*:\s*hidden/.test(css));
  for(const [key,expr]of Object.entries({calls:'SenlyBusinessV2.allCalls()',ledger:'SenlyPeopleV4.ledger()',cases:'SenlyBusinessV2.state().cases',runs:'SenlyBusinessV2.state().runs',requests:'SenlyWorkspaceV7.state().requests',cohort:'SenlyBusinessV2.state().cohort',projects:'SenlyDevV4.projects()'}))assert.equal(E('JSON.stringify('+expr+')'),protectedData[key],key);
 });
 await check('所有共享工作台交互无未捕获DOM错误',()=>assert.deepEqual(app.errors,[]));
 const report={suite:'workspace-shell-v9',method:'Node/jsdom actual anchor/form/role interactions, cold deep links, DOM identity, CSSOM declaration parity and immutable source records; no browser or pixel validation',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,scope:{employee:TABS,developer:['H01'],governance:['H01']},coldEntries:5,excludedBoundaryChecks:boundaries.length,protectedDataHashes:Object.fromEntries(Object.entries(protectedData).map(([key,value])=>[key,crypto.createHash('sha256').update(value).digest('hex')])),boundaries,results,uncaught:app.errors};
 fs.writeFileSync(path.join(app.root,'tests/workspace-shell-v9-results.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({passed:report.passed,failed:report.failed,boundaryChecks:boundaries.length,errors:app.errors,failures:results.filter(r=>r.status==='FAIL')},null,2));w.close();if(report.failed||app.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
