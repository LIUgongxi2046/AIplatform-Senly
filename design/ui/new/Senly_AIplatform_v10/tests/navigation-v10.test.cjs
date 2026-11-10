'use strict';
const {createApp}=require('./dom-harness.cjs');
const {attachLayoutCss,styleReader}=require('./style-contracts-v9.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
 const app=await createApp(),{w,evaluate:E}=app,d=w.document,results=[],surface=[],edges=[],journeys=[];
 const read=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const pages=read('catalog.map(p=>({id:p.screen_id,name:p.name,parent:p.parent}))'),ids=new Set(pages.map(p=>p.id));
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
 const role=async who=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(who)+')');await app.goto('H01');};
 const params=value=>new URLSearchParams((value||w.location.hash).split('?')[1]||'');
 const canonical=value=>{const q=params(value);q.delete('return');q.sort();return value.split('?')[0]+(q.toString()?'?'+q:'');};
 const controls=()=>[...d.querySelectorAll('main .nav7-back,main .page-head a,main .page-head button[data-action="back"],main .form-actions a,main .form-actions button[data-action="back"],main .back-link')].filter(n=>n.matches('.nav7-back,.back-link,[data-action="back"]')||/^返回(?:\s|[^\x00-\x7f]|$)/.test(n.textContent.trim()));
 const noBack=()=>assert.equal(controls().length,0,w.location.hash);
 const oneBack=expected=>{const list=controls();assert.equal(list.length,1,w.location.hash);assert(list[0].matches('.nav7-back'));const target=list[0].getAttribute('href');assert.notEqual(canonical(target),canonical(w.location.hash),'Return must leave the current detail');if(expected)assert.equal(target,expected);return list[0];};
 const click=async node=>{assert(node,'Missing clickable entry');node.click();await new Promise(resolve=>setTimeout(resolve,15));};
 const tab=id=>[...d.querySelectorAll('.nav7-secondary a,.dev7-subnav a')].find(a=>a.hash.split('?')[0]==='#'+id);
 const visit=async value=>{await app.goto(value);journeys.push({role:E('SenlyBusinessV2.context().workbench'),href:w.location.hash,back:d.querySelector('.nav7-back')?.getAttribute('href')||null});};
 const filtered=(id,values)=>'#'+id+'?'+new URLSearchParams(values);
 const open=(id,key,value,source,extra={})=>id+'?'+new URLSearchParams({[key]:value,...extra,...(source?{return:source}:{})});

 await test('编排首次进入时全局导航和节点库均展开',async()=>{
  await role('developer');await visit('F02?project=inventory');assert.equal(d.body.classList.contains('compact'),false);assert.equal(d.querySelector('#menu').getAttribute('aria-expanded'),'true');assert(d.querySelector('.node-library'));assert(d.body.classList.contains('workspace-side-visible'));assert.equal(d.querySelector('[data-action="workspace-side"]').getAttribute('aria-expanded'),'true');
 });
 await test('全局菜单由用户控制并持久保存，编排和角色切换不覆盖偏好',async()=>{
  await click(d.querySelector('#menu'));assert(d.body.classList.contains('compact'));assert.equal(E('JSON.parse(localStorage.getItem(storageKey)).desktopUi.sidebarCollapsed'),true);
  for(const route of ['D02?project=inventory','F09?project=inventory','F02?project=inventory']){await visit(route);assert(d.body.classList.contains('compact'));assert.equal(d.querySelector('#menu').getAttribute('aria-expanded'),'false');}
  await role('governance');assert(d.body.classList.contains('compact'));await role('developer');await click(d.querySelector('#menu'));await visit('F02?project=code-review');assert.equal(d.body.classList.contains('compact'),false);assert.equal(E('JSON.parse(localStorage.getItem(storageKey)).desktopUi.sidebarCollapsed'),false);
  d.body.classList.add('compact');E('WorkspaceRefinement.syncSidebarPreference()');assert.equal(d.body.classList.contains('compact'),false,'Restoring saved expanded preference');
 });
 await test('节点库的手动收起独立保存，不收起全局菜单',async()=>{
  await click(d.querySelector('[data-action="workspace-side"]'));assert.equal(d.body.classList.contains('workspace-side-visible'),false);assert.equal(d.body.classList.contains('compact'),false);assert.equal(E('JSON.parse(localStorage.getItem(storageKey)).desktopUi.side.F02'),false);
  await visit('D03?project=code-review');await visit('F02?project=code-review');assert.equal(d.querySelector('[data-action="workspace-side"]').getAttribute('aria-expanded'),'false');await click(d.querySelector('[data-action="workspace-side"]'));assert.equal(E('saved.desktopUi.side.F02'),true);
  await click(d.querySelector('[data-action="workspace-focus"]'));assert.equal(d.body.classList.contains('compact'),false);await click(d.querySelector('[data-action="workspace-focus"]'));assert(d.body.classList.contains('workspace-side-visible'));
 });
 await test('移动菜单展开是临时状态，不改桌面收起偏好',async()=>{
  await click(d.querySelector('#menu'));assert.equal(E('saved.desktopUi.sidebarCollapsed'),true);Object.defineProperty(w,'innerWidth',{value:760,writable:true,configurable:true});E('WorkspaceRefinement.syncSidebarPreference()');await click(d.querySelector('#menu'));assert(d.body.classList.contains('mobile-open'));assert.equal(d.querySelector('#menu').getAttribute('aria-expanded'),'true');assert.equal(E('saved.desktopUi.sidebarCollapsed'),true);await visit('D02?project=inventory');assert.equal(d.body.classList.contains('mobile-open'),false);assert.equal(E('saved.desktopUi.sidebarCollapsed'),true);w.innerWidth=1440;E('WorkspaceRefinement.syncSidebarPreference()');assert(d.body.classList.contains('compact'));await click(d.querySelector('#menu'));
 });
 await test('1440/1100/760/390宽度下节点库遵循显式开关，窄屏画布可收缩',async()=>{
  await visit('F02?project=inventory');for(const width of [1440,1100,760,390]){const style=attachLayoutCss(app,width),readStyle=styleReader(app),grid=d.querySelector('.workflow-workspace'),library=d.querySelector('.node-library');assert.equal(readStyle(library).display,'block');assert.match(readStyle(grid).gridTemplateColumns,/minmax\(0,\s*1fr\)/);if(width<=800)assert.equal(readStyle(grid).gridTemplateColumns,'minmax(0,1fr)');else if(width<=1200)assert.equal(readStyle(grid).gridTemplateColumns,'170px minmax(0,1fr)');for(const child of grid.children)assert.equal(readStyle(child).minWidth,'0');style.remove();}
  await click(d.querySelector('[data-action="workspace-side"]'));const style=attachLayoutCss(app,390);assert.equal(styleReader(app)(d.querySelector('.node-library')).display,'none');style.remove();await click(d.querySelector('[data-action="workspace-side"]'));
 });
 await test('工作台公开范围只包含同层业务栏目，切换岗位回对应首页',async()=>{
  assert.deepEqual(read("SenlyNavigationV7.workspaceTabs('employee').map(x=>x.id)"),['H01','W01','W06','W12','W10']);for(const who of ['developer','governance'])assert.deepEqual(read('SenlyNavigationV7.workspaceTabs('+JSON.stringify(who)+')'),[]);for(const id of ['H02','H03','W07','W08','W09','W11','W13','D01','R02'])assert.equal(E('SenlyNavigationV7.workspaceSection('+JSON.stringify(id)+',"employee")'),null);
  for(const target of ['developer','governance']){await role('employee');await visit('W06');E('SenlyExperienceV3.switchRole('+JSON.stringify(target)+')');assert.equal(w.location.hash,'#H01');assert.equal(E('SenlyBusinessV2.context().workbench'),target);}
 });
 await test('项目七栏目及构建子栏目始终返回原筛选目录',async()=>{
  await role('developer');const source=filtered('D01',{domain:'零售运营',stage:'blocked',view:'list',q:'库存'});await visit(open('D02','project','inventory',source));
  for(const id of ['F02','D03','J01','D08','D05','D09','D02']){await click(tab(id));assert.equal(params().get('project'),'inventory');oneBack(source);assert.equal(params().get('return'),source);}
  await click(tab('F02'));for(const id of ['D07','D10','D11','F09','F08','F10','F11','F12','F13','F14']){await click(tab(id));oneBack(source);assert.equal(params().get('project'),'inventory');}
  await click(oneBack(source));assert.equal(w.location.hash,source);assert.equal(d.querySelector('[name=q]').value,'库存');assert.equal(d.querySelector('[name=view]').value,'list');
 });
 await test('每个模型的验证/版本/授权/凭证页签保留单一来源返回',async()=>{
  const models=read('SenlyCapabilityV4.models()');for(const model of models){const source=filtered('M01',{q:model.name,status:model.status});await visit(open('M04','model',model.id,source));for(const id of ['M03','M05','M12','M08','M04']){await click(tab(id));oneBack(source);assert.equal(params().get('model'),model.id);for(const a of d.querySelectorAll('.nav7-secondary a,.nav7-breadcrumb a')){const q=params(a.hash);if(q.has('model'))assert.equal(q.get('model'),model.id);}}}
 });
 await test('Skill/工具/数据源/数据定义/公共流程的同层页签保留对象与来源',async()=>{
  const skill=read('SenlyProductV3.skills().find(s=>s.category==="技术研发")||SenlyProductV3.skills()[0]'),flow=read('SenlyDeveloperV7.flows().find(f=>!f.projectId)'),definition=read('SenlyCapabilityV4.definitions()[0][0]');
  const cases=[['S02','skill',skill.slug,['S03','S04','S05','S06'],'S01',{version:skill.version}],['T02','tool','TOOL-GIT-DIFF',['T03','T04'],'T01',{}],['N02','source','SRC-ERP-SALES',['N03','N06'],'N01',{}],['N08','definition',definition,['N10','N11','N13','N14'],'N07',{}],['F02','flow',flow.id,['F06','F08','F09','F10','F11','F12','F07'],'F01',{}]];
  for(const [root,key,value,tabs,list,extra]of cases){const source=filtered(list,{q:value});await visit(open(root,key,value,source,extra));oneBack(source);for(const id of tabs){await click(tab(id));oneBack(source);assert.equal(params().get(key),value);if(extra.version)assert.equal(params().get('version'),extra.version);}}
 });
 await test('接口跨详情/文档/授权/版本保留筛选目录及文档环境',async()=>{
  const source=filtered('T11',{category:'技术研发',project:'code-review',q:'运行接口'});await visit(open('T12','api','API-AGENT-code-review',source,{environment:'测试环境'}));for(const id of ['T13','T14','T10','T12']){await click(tab(id));oneBack(source);assert.equal(params().get('api'),'API-AGENT-code-review');assert.equal(params().get('environment'),'测试环境');}await click(oneBack(source));assert.equal(w.location.hash,source);assert.equal(d.querySelector('[name=category]').value,'技术研发');assert.equal(d.querySelector('[name=project]').value,'code-review');
 });
 await test('从工具下钻接口，返回链先回该工具再回原工具目录',async()=>{
  const source=filtered('T01',{category:'技术研发',q:'代码'});await visit(open('T02','tool','TOOL-GIT-DIFF',source));const toolRoute=w.location.hash;await click(tab('T13'));oneBack(toolRoute);for(const id of ['T14','T10','T12']){await click(tab(id));oneBack(toolRoute);assert.equal(params().get('api'),'API-TOOL-TOOL-GIT-DIFF');}await click(oneBack(toolRoute));assert.equal(params().get('tool'),'TOOL-GIT-DIFF');oneBack(source);
 });
 await test('项目比较和流程节点等真正下一级详情返回对象内父页',async()=>{
  await visit('D15?project=inventory');oneBack('#D07?project=inventory');await visit('D06?project=inventory');oneBack('#D05?project=inventory');await visit('F03?project=inventory');oneBack('#F02?project=inventory');
  const run=read('SenlyDeveloperV7.runRows().find(r=>r.kind==="debug"&&r.projectId==="inventory")'),source=filtered('R01',{kind:'debug',project:'inventory'});assert(run);await visit(open('R09','devrun',run.id,source,{project:'inventory'}));const detail=w.location.hash;oneBack(source);const nodes=[...d.querySelectorAll('a[href^="#R09?"]')].filter(a=>params(a.hash).has('node'));assert(nodes.length>1);await click(nodes[0]);oneBack(detail);const another=[...d.querySelectorAll('a[href^="#R09?"]')].find(a=>params(a.hash).get('node')!==params().get('node')&&params(a.hash).has('node'));await click(another);oneBack(detail);await click(oneBack(detail));oneBack(source);
 });
 await test('服务链路/节点返回保留同一Run和筛选来源',async()=>{
  const source=filtered('V02',{system:'ERP',status:'error'});await visit(open('R05','run','RUN-1107-0842',source));const trace=w.location.hash;oneBack(source);const node=d.querySelector('a[href^="#R06?"]');assert(node);await click(node);oneBack(trace);assert.equal(params().get('run'),'RUN-1107-0842');assert(params().get('span'));const nodeRoute=w.location.hash,nodeSpan=params().get('span'),audit=d.querySelector('a[href^="#R07?"]');assert(audit);await click(audit);oneBack(nodeRoute);assert.equal(params().get('span'),nodeSpan);await click(oneBack(nodeRoute));oneBack(trace);for(const a of d.querySelectorAll('.nav7-breadcrumb a')){const q=params(a.hash);if(q.has('run'))assert.equal(q.get('run'),'RUN-1107-0842');}await click(oneBack(trace));oneBack(source);
 });
 await test('业务任务详情的操作和链路维持原工作台筛选',async()=>{
  await role('employee');const source='#W01?state=pending';await visit(source);await click(d.querySelector('tbody a[href^="#R02?"]'));const run=params().get('run');oneBack(source);for(const id of ['R03','R04','R05']){await visit(open(id,'run',run,source));oneBack(source);assert.equal(params().get('run'),run);}await click(oneBack(source));assert.equal(w.location.hash,source);
 });
 await test('智能体本地页签不会丢返回，默认目录链接不增加冗余来源',async()=>{
  await role('developer');await visit('A01');await click(d.querySelector('[data-product-action="open-agent"][data-id="code-review"]'));assert.equal(params().get('agent'),'code-review');assert.equal(params().has('return'),false);oneBack('#A01');for(const button of [...d.querySelectorAll('.product-tabs [data-product-action]')]){await click(d.querySelector('.product-tabs [data-value="'+button.dataset.value+'"]'));oneBack('#A01');assert.equal(params().get('agent'),'code-review');}
  await visit('K01');assert([...d.querySelectorAll('a[href^="#K17?"]')].every(a=>!params(a.hash).has('return')));
 });
 await test('企业知识与个人知识详情分别回各自原权限范围和筛选',async()=>{
  const record=read('SenlyKnowledgeV7.enterpriseRecords().find(r=>r.noteId==="engineering-code-review")');assert(record?.canRead);await visit(filtered('K16',{department:record.directoryMeta.department,category:record.category,q:'代码'}));const source=w.location.hash;const link=[...d.querySelectorAll('a[href^="#K19?"]')].find(a=>params(a.hash).get('document')===record.noteId);assert(link);await click(link);oneBack(source);assert.equal(params().get('document'),record.noteId);assert.equal(d.querySelector('main h1').textContent,record.title);await click(oneBack(source));assert.equal(w.location.hash,source);
  await visit('K01?status=all');const personal=d.querySelector('a[href^="#K17?"]');assert(personal);const sourcePersonal=w.location.hash;await click(personal);oneBack(sourcePersonal);
 });
 await test('管理授权全局列表不显示返回，指定对象后显示单一返回',async()=>{
  await role('governance');for(const id of ['M12','T14','K20','Y22','U08','B28']){await visit(id);noBack();}
  for(const [id,key,value,list]of [['M12','model','MDL-GENERAL-01','M01'],['T14','api','API-AGENT-code-review','T11'],['Y23','session','HEY-20261107-0001','Y22'],['U09','employee','EMP-1001','U08'],['B04','scene','SCENE-MEMBER','B28']]){await visit(open(id,key,value));oneBack('#'+list);}
 });
 await test('普通模块二级栏目即使带return也不显示对象返回',async()=>{
  const cases={employee:['H01','W01','W06','W12','W10','K01','K15','K16','B01','B02','B26'],developer:['D01','F01','S01','T01','T07','T08','T11','T14','M01','M12','N01','N04','N07','N12','N15','J01','J08','R01','V01','V02','V03'],governance:['U01','U02','U03','U05','U06','G01','G02','G04','G05','G08','Z01','Z08','Z03','K20','K16','X01','X02','X03','B28','B04','B06','B11','B15']};for(const [who,list]of Object.entries(cases)){await role(who);for(const id of list){await visit(id+'?return=%23H01');noBack();}}
 });
 await test('同层对象return去循环，拒绝另一个对象及越权/外部来源',async()=>{
  await role('developer');const models=read('SenlyCapabilityV4.models()'),model=models[0].id,other=models[1].id,source=filtered('M01',{q:models[0].name});
  for(const value of ['#M05?model='+model,'#M04?model='+model,'#M04?model='+other,'#M04?model='+model+'&return='+encodeURIComponent('#M05?model='+model),'https://example.com','javascript:alert(1)','#M09','#NOT-A-PAGE']){await visit(open('M05','model',model,value));oneBack('#M01');assert.equal(E('SenlyNavigationV7.safeReturn()'),null);}
  const nested='#M04?model='+model+'&return='+encodeURIComponent(source);await visit(open('M05','model',model,nested));oneBack(source);
  await role('employee');await visit('B27?request=REQ-202611-0002&return=%23Y22');oneBack('#B01');assert.equal(E('SenlyNavigationV7.safeReturn()'),null);
 });
 await test('空/未知对象不修补成上一次对象，返回与面包屑不串对象',async()=>{
  await role('developer');for(const value of ['', 'NO-SUCH-PROJECT']){await visit('D03?project='+value);assert.match(d.querySelector('main h1').textContent,/不可用/);assert.equal(params().get('project'),value);oneBack('#D01');for(const a of d.querySelectorAll('.nav7-secondary a,.nav7-breadcrumb a')){const q=params(a.hash);if(a.hash.startsWith('#D02'))assert(q.has('project'),'Object breadcrumb must keep an explicit invalid identity');if(q.has('project'))assert.equal(q.get('project'),value);}}
  for(const [id,key,value,list]of [['M04','model','NO-MODEL','M01'],['T03','tool','NO-TOOL','T01'],['N03','source','NO-SOURCE','N01'],['S03','skill','NO-SKILL','S01'],['T13','api','NO-API','T11'],['F02','flow','NO-FLOW','F01']]){await visit(open(id,key,value));assert.match(d.querySelector('main h1').textContent,/不可用/);oneBack('#'+list);assert.equal(params().get(key),value);assert(d.querySelector('.nav7-breadcrumb [aria-current=page]'));for(const a of d.querySelectorAll('.nav7-secondary a')){if(params(a.hash).has(key))assert.equal(params(a.hash).get(key),value);}}
  await visit('R09');assert.match(d.querySelector('main h1').textContent,/详情/);assert.equal(params().has('run'),false);assert.equal(params().has('devrun'),false);oneBack('#R01');
 });
 await test('三角色全部可见页面的导航/对象返回/面包屑和内部目标完整',async()=>{
  for(const who of ['employee','developer','governance']){await role(who);for(const page of pages){if(!E('SenlyNavigationV7.discoverable('+JSON.stringify(page.id)+','+JSON.stringify(who)+')'))continue;try{
   await app.goto(page.id);const main=d.querySelector('main'),heading=main.querySelector('h1');assert(heading?.textContent.trim());assert.equal(main.dataset.page,page.id);assert.equal(main.querySelectorAll('.page-breadcrumb').length,page.id==='H01'?0:1);assert(main.querySelectorAll('.nav7-secondary').length<=1);assert.equal(main.querySelectorAll('.back-link').length,0);assert.equal(main.querySelectorAll('.section-nav:not(.nav7-secondary):not(.product-tabs)').length,0);
   const back=controls(),context=E('SenlyNavigationV7.objectContext()');assert(back.length<=1);if(context)oneBack();else if(E('SenlyNavigationV7.isSecondaryPage()'))noBack();
   for(const nav of main.querySelectorAll('.nav7-secondary'))assert.equal(nav.querySelectorAll('[aria-current="page"]').length,1);
   for(const anchor of d.querySelectorAll('main a[href^="#"],#sidebar a[href^="#"]')){const href=anchor.getAttribute('href'),target=href.slice(1).split('?')[0];if(!target||target==='content')continue;assert(ids.has(target),href);assert(!['M09','M10','M11'].includes(target));edges.push({role:who,from:page.id,to:target,href});}
   surface.push({role:who,id:page.id,heading:heading.textContent.trim(),secondaryTabs:main.querySelectorAll('.nav7-secondary a').length,objectFamily:context?.type||null,back:back[0]?.getAttribute('href')||null,status:'PASS'});
  }catch(error){surface.push({role:who,id:page.id,status:'FAIL',error:error.message});}}}
  assert.equal(surface.filter(r=>r.status==='FAIL').length,0,JSON.stringify(surface.filter(r=>r.status==='FAIL').slice(0,30)));
 });
 await test('退休时序路径不在导航/搜索中，角色权限未放宽且无DOM异常',async()=>{
  for(const who of ['employee','developer','governance'])for(const id of ['M09','M10','M11'])assert.equal(E('SenlyNavigationV7.discoverable('+JSON.stringify(id)+','+JSON.stringify(who)+')'),false);for(const id of ['Y22','Y23','K20','K21','U08','U09'])assert.equal(E('SenlyNavigationV7.discoverable('+JSON.stringify(id)+',"employee")'),false);assert.deepEqual(app.errors,[]);
 });
 const unique=[...new Map(edges.map(edge=>[[edge.role,edge.from,edge.href].join('|'),edge])).values()];
 const report={suite:'navigation-v10',method:'Node/jsdom DOM clicks, route/source/identity checks and CSSOM rules at explicit widths; no browser pixel, geometry or screenshot verification',testedAt:new Date().toISOString(),registeredPages:pages.length,rolePageStates:surface.length,anchorRelations:unique.length,parameterizedRelations:unique.filter(x=>x.href.includes('?')).length,targetedStates:journeys.length,passed:results.filter(x=>x.status==='PASS').length,failed:results.filter(x=>x.status==='FAIL').length,surfaceFailures:surface.filter(x=>x.status==='FAIL'),uncaught:app.errors,results};
 fs.writeFileSync(path.join(app.root,'tests/navigation-v10-results.json'),JSON.stringify(report,null,2));fs.writeFileSync(path.join(app.root,'tests/navigation-v10-coverage.json'),JSON.stringify({pages,surface,edges:unique,journeys},null,2));console.log(JSON.stringify({...report,results:results.filter(x=>x.status==='FAIL')},null,2));w.close();if(report.failed||app.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
