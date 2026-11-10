'use strict';

// Loads the packaged inline scripts through the existing Node/jsdom harness.
// This suite does not launch a browser, parse application styles, or use audio.
const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');

(async()=>{
 const htmlPath=process.argv[2]||path.resolve(__dirname,'../dist/Senly_AIplatform_v7_2026-11-08.html');
 assert(fs.existsSync(htmlPath),'Build the formal v7 standalone HTML before running this suite: '+htmlPath);
 const raw=fs.readFileSync(htmlPath,'utf8');
 const a=await createApp({htmlPath}),w=a.w,d=w.document,E=a.evaluate,results=[];
 const read=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const q=selector=>{const node=d.querySelector(selector);assert(node,'Missing '+selector);return node;};
 const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});console.log('PASS '+name);}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error('FAIL '+name+'\n'+error.stack);}};
 const setRole=async value=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(value)+')');await a.goto('H01');assert.equal(E('SenlyBusinessV2.context().workbench'),value);};
 const clickRoute=async node=>{
  if(typeof node==='string')node=q(node);
  const target=node.getAttribute('href');assert(target?.startsWith('#'),'Expected a real internal anchor');
  const id=target.slice(1).split('?')[0];
  await new Promise((resolve,reject)=>{
   const done=()=>{if(w.location.hash===target&&E('active.screen_id')===id){clearTimeout(timer);w.removeEventListener('hashchange',done);resolve();}};
   const timer=setTimeout(()=>{w.removeEventListener('hashchange',done);reject(new Error('Packaged anchor did not reach '+target));},3000);
   w.addEventListener('hashchange',done);node.click();done();
  });
 };
 const submit=form=>form.dispatchEvent(new w.SubmitEvent('submit',{bubbles:true,cancelable:true,submitter:form.querySelector('button[type="submit"]')}));
 const original={calls:E('JSON.stringify(SenlyBusinessV2.allCalls())'),ledger:E('JSON.stringify(SenlyPeopleV4.ledger())'),cases:E('JSON.stringify(SenlyBusinessV2.state().cases)')};
 let liveHeyId,liveQuestion,liveReply;

 await test('正式单文件内嵌 v7 模块，冷启动业务首页与原 IP 正常',()=>{
  for(const name of ['workspace-v7.js','navigation-v7.js','knowledge-workspace-v7.js','developer-experience-v7.js','scene-governance-v7.js','heysenly-v3.js'])assert(raw.includes('data-source="'+name+'"'),'Missing bundled module '+name);
  assert(!/<script\b[^>]*\bsrc\s*=/i.test(raw),'Standalone scripts must be embedded');
  assert.match(q('h1').textContent,/业务工作台/);
  assert(q('.hero-character').src.startsWith('data:image/png'));
  assert.equal(d.querySelectorAll('#hey-launcher').length,0);
 });

 await test('业务统计从首页下钻本人任务并返回原明细',async()=>{
  await setRole('employee');
  const mine=read('SenlyExperienceV3.ownedRuns()');assert(mine.length>0);
  await clickRoute('.work7-metric[href="#H02?metric=myTasks"]');
  assert.equal(q('[data-work7-value]').textContent,mine.length+' 项');
  const first=q('table a[href^="#R02?"]'),run=new URLSearchParams(first.getAttribute('href').split('?')[1]).get('run');
  assert(mine.some(r=>r.id===run));await clickRoute(first);
  assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('run'),run);
  assert.equal(q('.nav7-back').getAttribute('href'),'#H02?metric=myTasks');
  await clickRoute('.nav7-back');assert.equal(q('[data-work7-value]').textContent,mine.length+' 项');
 });

 await test('知识三层入口、个人编辑、固定上报与企业只读正文保留',async()=>{
  await a.goto('K01');
  assert.deepEqual([...d.querySelectorAll('.nav7-secondary a')].map(n=>n.textContent),['我的知识','我的上报','企业知识']);
  assert(q('.k7-table tbody a[href^="#K17?personal="]'));
  await clickRoute('.k7-table tbody a[href^="#K17?personal="]');
  const personal=new URLSearchParams(w.location.hash.split('?')[1]).get('personal');
  assert.equal(q('[data-k7-form="personal"]').dataset.k7Id,personal);
  assert.match(q('.k7-access-band').textContent,/仅.*可编辑/);
  await a.goto('K15?status=all');
  await clickRoute('.k7-table tbody a[href^="#K18?submission="]');
  assert.match(q('.k7-access-band').textContent,/固定 r\d/);
  assert(q('.k7-document').textContent.trim().length>50);
  await a.goto('K16');await clickRoute('.k7-table tbody a[href^="#K19?document="]');
  assert(q('[data-k7-enterprise-body]').textContent.trim().length>50);
  assert.equal(d.querySelectorAll('[data-k7-form="personal"], [data-k7-form="review"]').length,0);
 });

 await test('单文件恢复多轮会话、执行过程与节点详情',async()=>{
  await a.goto('W02');const history=q('.conversation-history [data-conversation]');
  await new Promise((resolve,reject)=>{
   const done=()=>{if(d.querySelectorAll('.message-assistant').length>=4&&d.querySelector('.conversation6-process')){clearTimeout(timer);w.removeEventListener('hashchange',done);resolve();}};
   const timer=setTimeout(()=>{w.removeEventListener('hashchange',done);reject(new Error('Packaged conversation did not restore four turns'));},3000);
   w.addEventListener('hashchange',done);history.click();done();
  });
  q('.conversation6-node').click();assert(q('#dialog[open] .conversation6-io-grid'));q('#dialog').close();
 });

 await test('开发调试工作区保持明确项目与七个项目栏目',async()=>{
  await setRole('developer');await a.goto('D03?project=inventory');
  assert(q('[data-dev-form="debug"]'));assert(q('.dev4-debug-main'));
  assert.equal(q('[data-dev-select="project"]').value,'inventory');
  assert.equal(E('SenlyDevV4.inspect().selected'),'inventory');
  const tabs=[...d.querySelectorAll('.nav7-secondary a')];assert.equal(tabs.length,7);
  assert(tabs.every(n=>new URLSearchParams(n.getAttribute('href').split('?')[1]).get('project')==='inventory'));
 });

 await test('接口目录进入同一接口文档和环境契约',async()=>{
  await a.goto('T11');assert.match(q('h1').textContent,/接口/);
  const detail=q('table a[href^="#T12?api="]'),apiId=new URLSearchParams(detail.getAttribute('href').split('?')[1]).get('api');
  const api=read('SenlyDeveloperV7.apis().find(x=>x.id==='+JSON.stringify(apiId)+')');assert(api);
  await clickRoute(detail);assert(q('main').textContent.includes(apiId));
  await clickRoute([...d.querySelectorAll('a[href^="#T13?"]')].find(n=>new URLSearchParams(n.getAttribute('href').split('?')[1]).get('api')===apiId));
  assert.equal(q('h1').textContent,'接口文档');
  assert.equal(q('[data-dev7-form="api-check"] input[name="apiId"]').value,apiId);
  assert(q('main').textContent.includes('请求结构'));assert(q('main').textContent.includes('响应示例'));
  assert.equal(new URLSearchParams(q('.nav7-secondary a[href^="#T12?"]').getAttribute('href').split('?')[1]).get('api'),apiId);
 });

 await test('模型调用授权保留当前资源且开发不能审批',async()=>{
  const grant=read('SenlyDeveloperV7.grants("model").find(g=>g.projectId==="inventory")');assert(grant);
  await a.goto('M12?'+new URLSearchParams({project:grant.projectId,model:grant.modelId,grant:grant.id}));
  assert.equal(q('h1').textContent,'模型调用授权');assert(q('main').textContent.includes(grant.id));
  assert(q('[data-dev7-action="grant-request"]'));
  assert.equal(d.querySelectorAll('[data-dev7-action="grant-review"], [data-dev7-action="grant-revoke"]').length,0);
  assert(q('main').textContent.includes(grant.environment));
 });

 await test('R01 是技术运行列表，调试详情与返回保持原项目',async()=>{
  await a.goto('R01?kind=debug&project=inventory');
  assert.equal(q('h1').textContent,'运行记录');assert(q('[data-dev7-form="run-filter"]'));
  const link=q('table a[href^="#R09?"]'),params=new URLSearchParams(link.getAttribute('href').split('?')[1]);
  assert.equal(params.get('project'),'inventory');assert(params.get('devrun'));assert.equal(params.get('run'),null);
  await clickRoute(link);assert.equal(q('h1').textContent,'技术运行详情');
  assert(q('main').textContent.includes(params.get('devrun')));assert(q('main').textContent.includes('执行节点'));assert(q('main').textContent.includes('输入'));
  assert.equal(q('.nav7-back').getAttribute('href'),'#R01?kind=debug&project=inventory');
  await clickRoute('.nav7-back');assert(q('[data-dev7-form="run-filter"]'));
 });

 await test('原知识检索、流程、业务、观测和语音路由仍可加载',async()=>{
  for(const route of ['K13?project=inventory','F10?project=inventory','I01','V02','Y01']){
   await a.goto(route);assert(q('main h1'));assert.doesNotMatch(q('main').textContent,/页面初始化未完成/);
  }
 });

 await test('HeySenly 视频保留六段素材、框内讲解、右侧问题与原 IP 头像',async()=>{
  await setRole('employee');await a.goto('Y01');assert(q('#hey-launcher'));
  q('[data-hey-v3="case"][data-scene="Y18"]').click();
  assert.equal(E('SenlyHeyV3.state().case.id'),'Y18');
  assert(d.querySelectorAll('.hey-v3-case-dialog [data-hey6-action="clip"]').length>=6);
  assert(q('.hey7-app-video'));assert(q('.hey-v3-case-dialog img[src^="data:image/png"]'));
  const c=read('SenlyHeyV3.state().case'),note=q('[data-hey7-inline-explanation]');
  assert.equal(note.querySelector('p').textContent,c.info.steps[c.step][1]);
  assert(note.parentElement.contains(q('#'+c.info.steps[c.step][2])));
  liveHeyId=c.activityId;liveQuestion=c.question;
  assert.equal(q('.hey-v3-guide [data-hey7-question]').textContent,liveQuestion);
  const src=q('[data-hey7-ip-cursor] img').getAttribute('src');assert(src.startsWith('data:image/png;base64,'));
  const sha=crypto.createHash('sha256').update(Buffer.from(src.split(',')[1],'base64')).digest('hex');
  assert.equal(sha,'418cea91eaa70b7aee1b2acf2bab41e56ddb2dda70a9542e99c933c51811e958');
  const form=q('.hey-v3-case-dialog [data-hey-text-form]');form.querySelector('textarea').value='请帮我检查每一段字幕';submit(form);await tick();
  const record=read('SenlyHeyV3.recentActivity().find(r=>r.id==='+JSON.stringify(liveHeyId)+')');
  assert.equal(record.questions.at(-1).text,'请帮我检查每一段字幕');
  liveReply=record.timeline.filter(t=>t.type==='answer').at(-1)?.text;assert(liveReply);
  q('[data-hey-v3="close-case"]').click();assert.equal(E('SenlyHeyV3.state().case'),null);
  assert(read('SenlyHeyV3.recentActivity().find(r=>r.id==='+JSON.stringify(liveHeyId)+')').endedAt);
 });

 await test('员工排名、详情和周期账在单文件中保持对账',async()=>{
  await setRole('governance');await a.goto('U08');
  assert.equal(d.querySelectorAll('.people-rank-table tbody tr').length,10);
  assert(E('SenlyPeopleV4.reconciliation().every(r=>r.matched)'));
  await a.goto('U09?employee=EMP-1001');assert.match(q('h1').textContent,/李晓晴/);
  assert(d.querySelectorAll('[data-people-agent]').length>1);
 });

 await test('管理统计继续下钻同周期费用，员工编号搜索口径一致',async()=>{
  await a.goto('H01');await clickRoute('.work7-metric[href="#H02?metric=usageCost"]');
  const total=E('SenlyPeopleV4.totals(SenlyPeopleV4.ledger()).costCents/100');
  assert.equal(q('[data-work7-value]').textContent,'¥'+total.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}));
  const person=read('SenlyPeopleV4.employees().find(p=>p.id==="EMP-1001")');
  E('SenlyPeopleV4.state().filters.query='+JSON.stringify(person.hrId));await a.goto('U08');
  const card=[...d.querySelectorAll('.work7-metric')].find(n=>n.textContent.includes('调用次数'));assert(card);
  const shown=card.querySelector('.metric-number').textContent.trim();await clickRoute(card);
  assert.equal(q('[data-work7-value]').textContent,shown+' 次');
 });

 await test('管理 HeySenly 列表可打开刚结束的真实本地会话及答复',async()=>{
  assert(liveHeyId,'Previous scene must produce a stable activity ID');
  await a.goto('Y22');assert.equal(q('h1').textContent,'HeySenly 记录');
  assert(q('.nav-scroll a[href="#Y22"]'));assert.equal(d.querySelectorAll('#hey-launcher').length,0);
  const link=[...d.querySelectorAll('table a[href^="#Y23?"]')].find(n=>new URLSearchParams(n.getAttribute('href').split('?')[1]).get('session')===liveHeyId);assert(link);
  await clickRoute(link);assert.equal(q('.work7-question').textContent,liveQuestion);
  assert(q('main').textContent.includes('请帮我检查每一段字幕'));
  const answer=[...d.querySelectorAll('.work7-timeline li')].find(n=>n.querySelector('strong')?.textContent==='Senly答复');assert(answer);
  assert(answer.querySelector('p').textContent.includes(liveReply));
  assert.equal(q('.nav7-back').getAttribute('href'),'#Y22');assert(q('#work7-hey-review'));
 });

 await test('场景建设独立于员工需求，库存证据入口不会打开需求表单',async()=>{
  await a.goto('H01');assert(q('.nav-scroll a[href="#B01"]'));assert(q('.nav-scroll a[href="#B28"]'));
  await clickRoute('.nav-scroll a[href="#B28"]');assert.equal(q('h1').textContent,'场景建设');assert(q('[data-scene-v7]'));
  await clickRoute('.table-wrap a[href="#B03?scene=SCENE-INVENTORY"]');
  assert.match(q('h1').textContent,/库存异常助手/);assert(q('.page-breadcrumb a[href="#B28"]'));
  await clickRoute('a[href="#B04?scene=SCENE-INVENTORY"]');
  q('[data-scene7-action="evidence-new"]').click();
  const form=q('#dialog[open] form[data-scene7-form="evidence"]');
  assert.equal(form.elements.sceneId.value,'SCENE-INVENTORY');
  for(const name of ['title','source','version','locator','checkedAt','status','note'])assert(form.elements[name],name);
  assert.equal(d.querySelectorAll('#work7-request-form').length,0);q('#dialog').close();
 });

 await test('角色隔离、原始业务账与内嵌资源没有因打包发生变化',async()=>{
  await setRole('employee');await a.goto('Y23?session='+liveHeyId);
  assert.match(q('h1').textContent,/仅管理角色/);assert.equal(d.querySelectorAll('#work7-hey-review').length,0);
  await a.goto('B28');assert(q('[data-scene-v7]'));assert.equal(d.querySelectorAll('[data-scene7-action="evidence-new"]').length,0);
  for(const [key,expr]of Object.entries({calls:'SenlyBusinessV2.allCalls()',ledger:'SenlyPeopleV4.ledger()',cases:'SenlyBusinessV2.state().cases'}))assert.equal(E('JSON.stringify('+expr+')'),original[key],key);
  const external=[...d.querySelectorAll('img[src]')].map(n=>n.getAttribute('src')).filter(src=>!src.startsWith('data:'));
  assert.deepEqual(external,[]);assert.deepEqual(a.errors,[]);
 });

 const report={suite:'portable-v7-smoke',type:'Standalone inline HTML DOM/JavaScript smoke; local editor/chart/dialog/geometry adapters; styles removed by harness',testedAt:new Date().toISOString(),source:path.basename(htmlPath),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,browserVisual:'NOT_RUN',applicationStyles:'NOT_RUN',realMicrophone:'NOT_RUN',realSpeechOutput:'NOT_RUN',externalSystemWrites:'NOT_RUN',results,uncaught:a.errors};
 fs.writeFileSync(path.join(a.root,'tests/portable-dom-v7-results.json'),JSON.stringify(report,null,2));
 console.log(JSON.stringify({...report,results:results.filter(r=>r.status==='FAIL')},null,2));w.close();
 if(report.failed||a.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exitCode=1;});
