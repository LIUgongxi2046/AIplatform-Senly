'use strict';

// Loads the packaged inline scripts through the existing Node/jsdom harness.
// This suite does not launch a browser, parse application styles, or use audio.
const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');

(async()=>{
 const htmlPath=process.argv[2]||path.resolve(__dirname,'../dist/Senly_AIplatform_v10_2026-11-08.html');
 assert(fs.existsSync(htmlPath),'Build the formal v10 standalone HTML before running this suite: '+htmlPath);
 const raw=fs.readFileSync(htmlPath,'utf8');
 const a=await createApp({htmlPath}),w=a.w,d=w.document,E=a.evaluate,results=[];
 const read=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const q=selector=>{const node=d.querySelector(selector);assert(node,'Missing '+selector);return node;};
 const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
 const waitFor=async(predicate,label)=>{const start=Date.now();while(!predicate()){if(Date.now()-start>3000)throw new Error('Timed out: '+label);await new Promise(resolve=>setTimeout(resolve,10));}};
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

 await test('正式单文件内嵌 v10 模块，冷启动业务首页与原 IP 正常',()=>{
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
  await clickRoute([...d.querySelectorAll('a[href^="#B04?"]')].find(n=>new URLSearchParams(n.getAttribute('href').split('?')[1]).get('scene')==='SCENE-INVENTORY'));
  q('[data-scene7-action="evidence-new"]').click();
  const form=q('#dialog[open] form[data-scene7-form="evidence"]');
  assert.equal(form.elements.sceneId.value,'SCENE-INVENTORY');
  for(const name of ['title','source','version','locator','checkedAt','status','note'])assert(form.elements[name],name);
  assert.equal(d.querySelectorAll('#work7-request-form').length,0);q('#dialog').close();
 });

 await test('既有模块与菜单分组在单文件中完整，时序预测已移除',async()=>{
  assert(raw.includes('data-source="technical-assets-v8.js"'));
  await setRole('developer');
  const groups=read('SenlyNavigationV7.groups("developer")');
  assert.deepEqual(groups.find(g=>g[0]==='开发与知识')[1].map(x=>x[0]),['D01','F01','S01','K01','T01','T11']);
  assert.deepEqual(groups.find(g=>g[0]==='数据与模型')[1].map(x=>x[0]),['N01','M01']);
  assert(!E('catalog.some(p=>["M09","M10","M11"].includes(p.screen_id))'));
  await a.goto('M10?forecast=old');assert.equal(E('active.screen_id'),'M01');assert.equal(w.location.hash,'#M01');
 });

 await test('开发首页待办为完整表格，没有当前项目区块或环境说明条',async()=>{
  await a.goto('H01');assert(q('.dev8-home'));assert(d.querySelectorAll('[data-dev8-todo]').length>=8);
  assert.doesNotMatch(q('main').textContent,/当前项目|浏览器限制了本地保存|本次操作在当前页面有效/);
  for(const row of d.querySelectorAll('[data-dev8-todo]')){assert(row.querySelector('a[href^="#"]'));assert(row.querySelectorAll('td').length>=6);}
 });

 await test('项目目录分类和项目内同级切换保持对象且不出现多余返回',async()=>{
  await a.goto('D01?domain='+encodeURIComponent('技术研发'));assert.equal(d.querySelectorAll('[data-dev8-project]').length,3);
  const first=q('[data-dev8-project="code-review"] a[href^="#D02?"]');await clickRoute(first);
  assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('project'),'code-review');assert(q('.nav7-back'));
  const back=q('.nav7-back').getAttribute('href');
  await clickRoute('.nav7-secondary a[href^="#D03?"]');assert.equal(d.querySelectorAll('.nav7-back').length,1);assert.equal(q('.nav7-back').getAttribute('href'),back);
  assert.equal(q('[data-dev-select="project"]').value,'code-review');
 });

 await test('技术研发的智能体、Skills、流程、接口与知识分类在单文件中一致',async()=>{
  await a.goto('A01');q('[data-product-action="agent-domain"][data-value="技术研发"]').click();await tick();assert.equal(d.querySelectorAll('.product-agent-card').length,3);
  await a.goto('S01');q('[data-product-action="skill-category"][data-value="技术研发"]').click();await tick();assert.equal(d.querySelectorAll('.product-skill-card').length,3);
  await a.goto('F01?category='+encodeURIComponent('技术研发')+'&scope=shared');assert.equal(d.querySelectorAll('tbody tr').length,3);
  await a.goto('T11?category='+encodeURIComponent('技术研发'));assert.equal(d.querySelectorAll('tbody tr').length,6);
  await a.goto('K16?category='+encodeURIComponent('技术研发'));assert.equal(d.querySelectorAll('.k7-table tbody tr').length,3);
 });

 await test('三个研发历史分别恢复四轮内容及原研发对象的八步过程',async()=>{
  await a.goto('W02');
  for(const [slug,id]of [['code-review-pr','code-review'],['api-contract-review','api-integration'],['release-incident-review','release-triage']]){
   E('SenlyConversationV6.openScene('+JSON.stringify(slug)+')');await tick();
   assert.equal(d.querySelectorAll('.conversation6-story').length,4);assert.equal(q('#chat-form').elements.capability.value,id);
   assert.equal(q('.conversation6-process').querySelectorAll('.conversation6-node').length,8);
   const scope=read('saved.messages[0].story.nodes.find(n=>n.id==="scope")');assert(scope.output.object);assert.doesNotMatch(JSON.stringify(scope.input),/广东运营中心/);
   assert.equal(new Set(read('saved.messages.map(m=>JSON.stringify(m.story.sections))')).size,4);
  }
 });

 await test('工作台二级栏目复用完整标题和IP，三角色首页身份独立',async()=>{
  await setRole('employee');const hero=q('.home-hero'),ip=hero.querySelector('.hero-character');
  for(const id of ['W01','W06','W12','W10','H01']){await clickRoute('.nav7-secondary a[href="#'+id+'"]');assert.equal(q('.home-hero'),hero);assert.equal(q('.hero-character'),ip);assert.equal(d.querySelectorAll('main h1').length,1);assert.equal(q('main h1').textContent,'业务工作台');if(id!=='H01')assert(q('[data-workspace-section-title-v9]'));}
  for(const [who,title]of [['developer','开发工作台'],['governance','管理工作台']]){await setRole(who);assert.equal(q('main h1').textContent,title);assert.equal(d.querySelectorAll('.home-hero').length,1);assert(q('.hero-character').src.startsWith('data:image/png'));}
  assert(raw.includes('data-source="workspace-shell-v9.js"'));assert(raw.includes('data-source="workspace-shell-v9.css"'));
 });

 await test('编排初始展开全局菜单和节点库，手动收起偏好跨页面保留',async()=>{
  await setRole('developer');await a.goto('F02?project=inventory');assert(!d.body.classList.contains('compact'));assert(q('.node-library'));assert(d.body.classList.contains('workspace-side-visible'));
  q('#menu').click();assert(d.body.classList.contains('compact'));await a.goto('D02?project=inventory');await a.goto('F02?project=inventory');assert(d.body.classList.contains('compact'));
  q('#menu').click();assert(!d.body.classList.contains('compact'));await a.goto('H01');await a.goto('F02?project=inventory');assert(!d.body.classList.contains('compact'));assert(d.body.classList.contains('workspace-side-visible'));
 });

 await test('企业知识组合部门分类搜索，详情标识与返回后的范围一致',async()=>{
  await setRole('developer');await a.goto('K16');const form=q('[data-k7-form="search"][data-k7-page="K16"]');
  form.elements.department.value='AI 平台研发组';form.elements.category.value='技术研发';form.elements.query.value='OpenAPI';submit(form);await tick();
  const source=w.location.hash;assert.equal(new URLSearchParams(source.split('?')[1]).get('department'),'AI 平台研发组');assert.equal(d.querySelectorAll('.k9-enterprise-table tbody tr').length,1);
  assert(q('.k9-enterprise-table').textContent.includes('接口契约与联调规范'));assert(q('.k9-enterprise-table [data-k9-confidentiality="sensitive"]'));
  await clickRoute('.k9-enterprise-table a[href^="#K19?"]');assert(q('[data-k9-department="AI 平台研发组"]'));assert(q('[data-k9-confidentiality="sensitive"]'));assert.equal(q('.nav7-back').getAttribute('href'),source);
  const version=d.querySelector('.k7-version-links a');if(version){await clickRoute(version);assert.equal(q('.nav7-back').getAttribute('href'),source);assert(q('[data-k9-confidentiality="sensitive"]'));}
  await clickRoute('.nav7-back');assert.equal(w.location.hash,source);assert.equal(q('#k9-department').value,'AI 平台研发组');assert.equal(q('[name="query"]').value,'OpenAPI');assert.equal(d.querySelectorAll('.k9-enterprise-table tbody tr').length,1);
 });

 await test('模型详情同层切换持续保留一个返回，目录栏目不增加返回',async()=>{
  const model=E('SenlyCapabilityV4.models()[0].id');await a.goto('M04?model='+encodeURIComponent(model));
  const tabs=[...d.querySelectorAll('.nav7-secondary a')].filter(n=>/^#M(04|05|06|12)\?/.test(n.getAttribute('href'))).map(n=>n.getAttribute('href'));assert(tabs.length>=3);
  for(const target of tabs){await a.goto(target.slice(1));assert.equal(d.querySelectorAll('.nav7-back').length,1);assert.equal(q('.nav7-back').getAttribute('href'),'#M01');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('model'),model);}
  await clickRoute('.nav7-back');assert.equal(E('active.screen_id'),'M01');assert.equal(d.querySelectorAll('.nav7-back').length,0);
 });

 await test('正式单文件包含统一卡片间距和小屏规则',()=>{
  const sheet=raw.match(/<style\b[^>]*data-source="layout-v9.css"[^>]*>([\s\S]*?)<\/style>/)?.[1];assert(sheet);assert(sheet.includes('--layout-section-gap:24px'));assert(sheet.includes('--layout-card-gap:20px'));assert(sheet.includes('--layout-dense-gap:16px'));assert(sheet.includes('@media(max-width:760px)'));assert(sheet.includes('margin-bottom:0'));assert(raw.includes('data-source="workspace-shell-v9.css"'));
 });

 await test('经营指标REST页头进入同一接口文档，技术标识和来源返回不丢失',async()=>{
  await setRole('developer');await a.goto('T01');
  q('[data-c4-id="TOOL-METRICS"][data-c4-target="T02"]').click();await waitFor(()=>E('active.screen_id')==='T02'&&new URLSearchParams(w.location.hash.split('?')[1]).get('tool')==='TOOL-METRICS','metrics tool detail');
  await clickRoute('.nav7-secondary a[href^="#T06?"]');const source=w.location.hash;
  const docs=[...d.querySelectorAll('main .page-head a')].find(n=>n.textContent.trim()==='接口文档');assert(docs);await clickRoute(docs);
  assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('api'),'API-TOOL-TOOL-METRICS');
  const contract=read('SenlyDeveloperV7.apiContract("API-TOOL-TOOL-METRICS","测试环境")');
  assert.equal(q('[data-dev7-form="api-check"] [name="apiId"]').value,'API-TOOL-TOOL-METRICS');
  assert.deepEqual(JSON.parse(q('[data-dev7-form="api-check"] [name="body"]').value),contract.body);
  assert(q('main').textContent.includes('/v1/stores/{store_id}/metrics'));
  assert.equal(q('.nav7-back').getAttribute('href'),source);await clickRoute('.nav7-back');assert.equal(q('#api-operation').value,'metrics');
  await a.goto('T13?api=API-TOOL-TOOL-GIT-DIFF');const repository=JSON.parse(q('[data-dev7-form="api-check"] [name="body"]').value).repository_id;assert.equal(repository,E('SenlyDeveloperV7.apiContract("API-TOOL-TOOL-GIT-DIFF","测试环境").body.repository_id'));assert.match(repository,/^senly\//);
  await a.goto('T13?api=API-TOOL-TOOL-API-CONTRACT');assert(q('main').textContent.includes('contract:read / test:read'));
  await a.goto('T13?api=API-TOOL-TOOL-METRICS&tool=TOOL-INVENTORY');assert(q('[data-dev7-unavailable]'));assert.equal(d.querySelector('[data-dev7-form="api-check"]'),null);
 });

 await test('评估的中央与项目入口、运行报告、历史样本和人工复核在单文件中保留身份',async()=>{
  await setRole('developer');await a.goto('J01');
  const params=()=>new URLSearchParams(w.location.hash.split('?')[1]);
  const evalClick=async node=>{if(typeof node==='string')node=q(node);const target=node.getAttribute('href'),id=target.slice(1).split('?')[0],wanted=new URLSearchParams(target.split('?')[1]);node.click();await waitFor(()=>E('active.screen_id')===id&&[...wanted].every(([key,value])=>params().get(key)===value),'evaluation '+target);};
  await evalClick('main table a[href^="#J01?project=inventory"]');assert.equal(E('SenlyNavigationV7.activeNav()'),'J01');assert.equal(params().get('evalFrom'),'J01');
  await evalClick('.nav7-secondary a[href^="#J03?"]');const form=q('#k2-evaluation-form');for(const input of form.querySelectorAll('input[type="checkbox"]'))input.checked=true;submit(form);
  await waitFor(()=>E('active.screen_id')==='J04'&&!!d.querySelector('[data-dev7-evaluation-select]'),'new evaluation report');
  const experiment=params().get('experiment');assert(experiment);assert.equal(q('[data-dev7-evaluation-select]').value,experiment);assert.equal(params().get('project'),'inventory');
  const report=read('SenlyKnowledgeV2.core.store().evaluations.find(r=>r.id==='+JSON.stringify(experiment)+')');assert.equal(report.projectId,'inventory');
  await evalClick('.nav7-secondary a[href^="#J02?"]');assert.equal(params().get('experiment'),experiment);assert.equal(q('#k2-dataset-form').dataset.datasetId,report.datasetId);assert(q('#k2-dataset-form fieldset').disabled);
  await evalClick('.nav7-secondary a[href^="#J06?"]');assert.equal(params().get('evaluatorVersion'),report.evaluatorVersion);assert(q('#k2-evaluator-form fieldset').disabled);
  await evalClick('.nav7-secondary a[href^="#J04?"]');q('[data-dev7-action="eval-sample"]').click();const review=q('dialog[open] a[href^="#J07?"]'),sample=new URLSearchParams(review.getAttribute('href').split('?')[1]).get('sample');
  await evalClick(review);assert.equal(params().get('experiment'),experiment);assert.equal(q('#k2-annotation-form').dataset.sampleId,sample);assert.equal(E('SenlyNavigationV7.activeNav()'),'J01');assert.equal(d.querySelectorAll('main .nav7-back').length,1);
  await a.goto('D02?project=inventory');const source=q('.nav7-back').getAttribute('href');assert.equal(source,'#D01');await evalClick('.nav7-secondary a[href^="#J01?"]');assert.equal(E('SenlyNavigationV7.activeNav()'),'D01');assert.equal(params().get('evalFrom'),'D01');assert.equal(q('.nav7-back').getAttribute('href'),source);
  await a.goto('J02?project=code-review&dataset=DATASET-inventory');assert(q('[data-dev7-unavailable]'));assert.equal(d.querySelector('#k2-dataset-form'),null);
 });

 await test('WPS蓝色主题随单文件交付，Chrome税务底稿、校验、预览与确认形成连贯路径',async()=>{
  await setRole('employee');await a.goto('Y16');
  const sheet=raw.match(/<style\b[^>]*data-source="heysenly-v3.css"[^>]*>([\s\S]*?)<\/style>/)?.[1];assert(sheet);assert.match(sheet,/\.hey7-app-wps\{--hey7-app-accent:#2867c7/);
  assert.equal(q('[aria-label="汇总金额"]').value,'601,480.00');q('[data-hey-v3="close-case"]').click();
  await a.goto('Y19');assert(q('[data-hey10-browser]'));assert.match(q('[data-hey10-address]').textContent,/etax\.guangdong\.chinatax\.gov\.cn/);
  assert.equal(E('SenlyHeyV3.state().case.info.steps.length'),7);assert.equal(d.querySelectorAll('.hey6-receipt-table tbody tr').length,9);
  const visible=selector=>{const el=[...d.querySelectorAll(selector)].find(n=>!n.closest('[hidden]'));assert(el,'Visible '+selector);return el;};
  q('#tax-period [data-hey6-action="tax-prefill"]').click();assert.match(q('.hey10-tax-modal').textContent,/覆盖当前四张报表/);
  q('[data-hey6-action="tax-package-apply"]').click();assert.equal(E('SenlyHeyV3.state().case.values["申报底稿编号"]'),'VAT-WP-202609-02');
  q('#tax-fill [data-hey6-action="tax-validate"]').click();assert.equal(E('SenlyHeyV3.state().case.ui.tax.validation.passed'),14);
  visible('[data-hey6-action="tax-page"][data-page="preview"]').click();assert.match(visible('[data-hey10-preview]').textContent,/450\.00/);
  visible('[data-hey6-action="tax-page"][data-page="review"]').click();
  const checked=q('[aria-label="申报字段已核对"]');checked.checked=true;checked.dispatchEvent(new w.Event('input',{bubbles:true}));
  q('[data-hey6-action="tax-review"]').click();q('[data-hey-v3="confirm-save"]').click();
  const draft=read('SenlyHeyV3.drafts().Y19');assert.equal(draft.taxDeclaration.sourcePackage.id,'VAT-WP-202609-02');assert.equal(draft.taxDeclaration.fields['本期应补退税额'].amountCents,45000);assert.equal(draft.taxDeclaration.submitted,false);assert.equal(draft.taxDeclaration.filingReceipt,null);
  q('[data-hey6-action="tax-submit-review"]').click();assert.equal(q('#hey10-tax-modal-title').textContent,'提交申报确认');assert(q('[data-hey6-action="tax-filing-confirm"]').disabled);
  q('.hey10-tax-modal [data-hey6-action="tax-modal-close"]').click();assert.equal(d.querySelector('.hey10-tax-modal'),null);
  q('[data-hey6-action="tax-payment"]').click();assert.match(q('.hey10-payment-wait').textContent,/等待申报回执/);q('[data-hey6-action="tax-modal-preview"]').click();
  assert(visible('[data-hey10-preview]'));q('[data-hey-v3="close-case"]').click();
 });

 await test('三角色可打开客户端下载，两平台实际导出安装说明且不伪造安装包',async()=>{
  const originalBlob=w.Blob,originalUrl=w.URL.createObjectURL,originalRevoke=w.URL.revokeObjectURL,originalClick=w.HTMLAnchorElement.prototype.click,blobs=[],files=[];
  w.Blob=Blob;w.URL.createObjectURL=blob=>{blobs.push(blob);return 'blob:senly-portable-guide-'+blobs.length;};w.URL.revokeObjectURL=()=>{};
  w.HTMLAnchorElement.prototype.click=function(){if(this.hasAttribute('download')){files.push(this.download);return;}return originalClick.call(this);};
  try{
   for(const role of ['employee','developer','governance']){
    await setRole(role);await a.goto('Y01');const activity=E('JSON.stringify(SenlyHeyV3.recentActivity())');
    q('[data-hey-v3="download-desktop"]').click();assert(q('.hey10-download-dialog').open);assert.equal(E('active.screen_id'),'Y01');
    for(const [id,name]of [['windows','Windows'],['macos','macOS']]){
     q('[data-hey-v3="download-platform"][data-platform="'+id+'"]').click();assert(q('[data-hey-client-package]').disabled);assert.match(q('.hey10-client-release').textContent,/安装包待发布/);
     q('[data-hey-v3="download-guide"]').click();assert.equal(files.at(-1),'HeySenly_'+name+'_安装说明.md');assert.match(await blobs.at(-1).text(),new RegExp('# HeySenly '+name+' 客户端安装说明'));assert.match(await blobs.at(-1).text(),/不是客户端安装程序/);
    }
    q('[data-hey-v3="close-download"]').click();assert.equal(d.querySelector('.hey10-download-dialog'),null);assert.equal(E('JSON.stringify(SenlyHeyV3.recentActivity())'),activity);
   }
   assert.equal(files.length,6);for(const release of Object.values(read('SenlyHeyV3.clientDownloads()'))){assert.equal(release.url,null);assert.equal(release.version,null);assert.equal(release.checksum,null);}
  }finally{w.Blob=originalBlob;w.URL.createObjectURL=originalUrl;w.URL.revokeObjectURL=originalRevoke;w.HTMLAnchorElement.prototype.click=originalClick;}
 });

 await test('角色隔离、原始业务账与内嵌资源没有因打包发生变化',async()=>{
  await setRole('employee');await a.goto('Y23?session='+liveHeyId);
  assert.match(q('h1').textContent,/仅管理角色/);assert.equal(d.querySelectorAll('#work7-hey-review').length,0);
  await a.goto('B28');assert(q('[data-scene-v7]'));assert.equal(d.querySelectorAll('[data-scene7-action="evidence-new"]').length,0);
  for(const [key,expr]of Object.entries({calls:'SenlyBusinessV2.allCalls()',ledger:'SenlyPeopleV4.ledger()',cases:'SenlyBusinessV2.state().cases'}))assert.equal(E('JSON.stringify('+expr+')'),original[key],key);
  const external=[...d.querySelectorAll('img[src]')].map(n=>n.getAttribute('src')).filter(src=>!src.startsWith('data:'));
  assert.deepEqual(external,[]);assert.deepEqual(a.errors,[]);
 });

 const report={suite:'portable-v10-smoke',type:'Standalone inline HTML DOM/JavaScript smoke; local editor/chart/dialog/geometry adapters; styles removed by harness',testedAt:new Date().toISOString(),source:path.basename(htmlPath),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,browserVisual:'NOT_RUN',applicationStyles:'NOT_RUN',realMicrophone:'NOT_RUN',realSpeechOutput:'NOT_RUN',externalSystemWrites:'NOT_RUN',results,uncaught:a.errors};
 fs.writeFileSync(path.join(a.root,'tests/portable-dom-v10-results.json'),JSON.stringify(report,null,2));
 console.log(JSON.stringify({...report,results:results.filter(r=>r.status==='FAIL')},null,2));w.close();
 if(report.failed||a.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exitCode=1;});
