'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createApp}=require('./dom-harness.cjs');
const BASELINE={
 'daily-report':'5843944b8f1373fd14e4dc033b26827f6f6389681e60dc55222a3d5eb8741dc5',
 inventory:'71d87635b14539b40d797bbaa5cc7d69faf1c8f99421e1028197a840cc64c8d4',
 knowledge:'0abb2e3fb70becc243a3947aa682c3812ab3af43c7b6eae0a38b4b4b1acb6745',
 pharmacy:'141f4fe0f78e593a3a4e25b72a72fd54e15ab86c20327ab375889cbe51897822',
 'member-service':'db3b6860e50a55328fc5c257c669ef05f27dd6b5c9ba1df714b6d0c850b6bbba',
 'supplier-check':'24e32007e19fb33f21bec16cac4380c1bc77758cee9fb7a7ecf58f4f208f65c5',
 replenishment:'ed7a7ae97b4af0f496e7dc9415db4676b87a5cd014edf86b0cc702996d19c4d9',
 'staff-training':'6d29e63b68a7407e22981b84c7bcbab53b915bb3219f5eda887f7eb28ef3544a',
 reconciliation:'628495c1daba368e4adc2ce800ec286ef5b5d3974a0b94758236ac6133f5c252'
};
const ROUTES=['D02','D03','D04','D05','D06','D07','D08','D09','D10','D11','D12','D13','D14','D15','F02','F03','F04','F05','F06','F07','F08','F09','F10','F11','F12','F13','F14','J01','J02','J03','J04','J05','J06','J07','J08'];
(async()=>{
 const app=await createApp(),{w,evaluate:e}=app,results=[];
 const q=s=>w.document.querySelector(s),main=()=>q('#content'),plain=code=>JSON.parse(JSON.stringify(e(code))),go=r=>app.goto(r),tick=()=>new Promise(r=>setTimeout(r,8));
 const submit=async node=>{assert.ok(node,'Form must exist');node.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await tick();};
 const change=async(node,value)=>{assert.ok(node,'Input must exist');node.value=value;node.dispatchEvent(new w.Event('change',{bubbles:true}));await tick();};
 const check=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.message});throw error;}};
 const digest=value=>crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex');
 e("SenlyBusinessV2.context().workbench='developer'");
 const initial=plain('SenlyDevV4.projects()'),tech=initial.filter(p=>p.domain==='技术研发');
 const protectedState={calls:e('JSON.stringify(SenlyBusinessV2.allCalls())'),runs:e('JSON.stringify(SenlyBusinessV2.state().runs)'),ledger:e('JSON.stringify(SenlyPeopleV4.ledger())')};
 await check('原9项目完整JSON与v7冻结基线逐字节一致，3个技术项目独立追加',()=>{
  assert.equal(initial.length,12);assert.deepEqual(tech.map(p=>p.id),['code-review','api-integration','release-triage']);
  for(const [id,hash]of Object.entries(BASELINE))assert.equal(digest(initial.find(p=>p.id===id)),hash,id);
 });
 await check('首页移除当前项目选择区，保留品牌IP与完整6列开发待办',async()=>{
  await go('H01');assert.equal(main().querySelector('.dev4-context'),null);assert.equal(main().querySelector('[data-dev-select=project]'),null);assert.ok(!main().textContent.includes('当前项目'));
  const hero=q('.hero-character');assert.ok(hero);assert.ok(hero.src.includes('assets/master/ip-welcome.png'));
  assert.equal(q('.dev8-todo-table thead tr').children.length,6);assert.equal(q('.dev8-todo-table').closest('.panel').parentElement.classList.contains('dev8-home'),true);
  assert.equal(main().querySelectorAll('[data-dev8-todo]').length,11);assert.equal(main().querySelectorAll('.metric[href]').length,4);
  for(const row of main().querySelectorAll('[data-dev8-todo]')){assert.equal(row.children.length,6);assert.ok(row.querySelector('.dev8-todo-action'));assert.ok(row.children[3].querySelector('small').textContent.includes('2026-11-'));}
 });
 await check('待办来自实际项目证据且行动入口带准确项目/节点/环境',async()=>{
  const rows=plain('SenlyDeveloperV7.todos()');assert.equal(new Set(rows.map(t=>t.id)).size,rows.length);
  for(const t of rows){const p=initial.find(p=>p.id===t.projectId);assert.ok(p);assert.ok(t.owner&&t.priority&&t.stage&&t.evidence);const link=q('[data-dev8-todo="'+t.id+'"] .dev8-todo-action');const params=new w.URLSearchParams(link.hash.split('?')[1]);assert.equal(params.get('project'),p.id);assert.ok(ROUTES.includes(t.route));
   if(t.kind==='build')assert.ok(p.builds.some(b=>b.id===t.evidence&&!b.ok));if(t.kind==='environment')assert.ok(p.environments.some(n=>n.name===t.params.environment));if(['run','review'].includes(t.kind))assert.ok(p.runs.some(r=>r.id===t.evidence));if(t.kind.startsWith('evaluation'))assert.ok(p.evaluations.some(v=>v.id===t.evidence));}
  for(const t of rows.filter(t=>['environment','run','build'].includes(t.kind))){await go(t.route+'?'+new URLSearchParams(t.params));assert.equal(e('SenlyDevV4.inspect().selected'),t.projectId);if(t.kind==='environment')assert.equal(e('SenlyDevV4.inspect().environment'),t.params.environment);if(t.kind==='run')assert.ok(main().textContent.includes(t.evidence));}
 });
 await check('首页待办范围使用真实处理人和阻断优先级',async()=>{
  await go('H01');await change(q('[data-dev7-todo-filter]'),'mine');const mine=plain('SenlyDeveloperV7.todos().filter(t=>t.owner===SenlyBusinessV2.actor())');assert.equal(main().querySelectorAll('[data-dev8-todo]').length,mine.length);assert.equal(new w.URLSearchParams(w.location.hash.split('?')[1]).get('todo'),'mine');
  await change(q('[data-dev7-todo-filter]'),'blocked');assert.equal(main().querySelectorAll('[data-dev8-todo]').length,e("SenlyDeveloperV7.todos().filter(t=>t.priority==='P1').length"));
 });
 await check('D01分类、类型、负责人、阶段、搜索组合后只呈现匹配项目',async()=>{
  await go('D01');const f=q('[data-dev7-form=project-filter]');Object.assign(f.elements.q,{value:'代码'});f.elements.domain.value='技术研发';f.elements.type.value='代码 Agent';f.elements.owner.value='许浩然';f.elements.stage.value='待业务复核';await submit(f);
  assert.deepEqual([...main().querySelectorAll('[data-dev8-project]')].map(x=>x.dataset.dev8Project),['code-review']);assert.equal(new w.URLSearchParams(w.location.hash.split('?')[1]).get('owner'),'许浩然');assert.equal(q('[data-dev7-form=project-filter] [name=q]').value,'代码');
 });
 await check('D01卡片/列表切换和对象返回保留原筛选范围',async()=>{
  const switcher=[...main().querySelectorAll('.dev8-view-switch a')].find(x=>x.textContent==='列表');await go(switcher.hash);assert.equal(main().querySelectorAll('.dev8-project-directory tbody tr').length,1);assert.equal(q('[name=view]').value,'list');
  const entry=main().querySelector('.dev8-project-directory tbody a[href^="#D02"]'),source=w.location.hash;assert.equal(new w.URLSearchParams(entry.hash.split('?')[1]).get('return'),source);await go(entry.hash);
  const back=[...main().querySelectorAll('a')].find(x=>x.textContent.trim()==='返回');assert.ok(back);assert.equal(back.hash,source);await go(back.hash);assert.equal(q('[name=view]').value,'list');
 });
 await check('D01零匹配状态可清除并恢复全部12项目',async()=>{
  await go('D01?q=missing-v8-project');assert.ok(main().textContent.includes('没有符合条件的项目'));assert.equal(main().querySelectorAll('[data-dev8-project]').length,0);const clear=[...main().querySelectorAll('a')].find(x=>x.textContent==='清除筛选');await go(clear.hash);assert.equal(main().querySelectorAll('[data-dev8-project]').length,12);
 });
 await check('12个种子项目的35个开发子页面均保持对象、可用内容与合法项目入口',async()=>{
  for(const p of initial)for(const route of ROUTES){await go(route+'?project='+p.id);assert.equal(e('SenlyDevV4.inspect().selected'),p.id,route+' '+p.id);assert.ok(main().textContent.includes(p.name),route+' '+p.id);assert.ok(main().textContent.length>90);assert.ok(!main().querySelector('[data-dev7-unavailable]'),route+' '+p.id);assert.ok(!/undefined|NaN/.test(main().textContent),route+' '+p.id);
   for(const link of main().querySelectorAll('a[href^="#D"],a[href^="#F"],a[href^="#J"]')){const target=link.hash.slice(1).split('?')[0];if(ROUTES.includes(target))assert.equal(new w.URLSearchParams(link.hash.split('?')[1]).get('project'),p.id,route+' -> '+link.hash);}}
 });
 await check('项目构建标签包含文件产物、Chatflow、人工任务与观测配置',async()=>{
  await go('D10?project=code-review');for(const route of ['D11','F12','F13','F14'])assert.ok(main().querySelector('.dev7-subnav a[href="#'+route+'?project=code-review"]'));const lifecycle=main().querySelector('.dev4-lifecycle');assert.equal(lifecycle,null);
  await go('D11?project=code-review');const file=[...main().querySelectorAll('a')].find(a=>a.hash.includes('file=agent.py'));assert.ok(file);await go(file.hash);assert.ok(q('#dev4-code-editor textarea').value.includes('code-change-review'));
 });
 await check('技术项目保留复杂场景与对应固定知识版本',()=>{
  const documents={'code-review':['engineering-code-review','v2.3'],'api-integration':['engineering-api-contract','v1.8'],'release-triage':['engineering-release-runbook','v3.1']};
  for(const p of tech){const r=plain('SenlyDeveloperV7.knowledgeReference('+JSON.stringify(p.id)+')');assert.equal(r.noteId,documents[p.id][0]);assert.equal(r.requestedVersion,documents[p.id][1]);assert.equal(r.matched,true);assert.equal(p.versions.length,3);assert.equal(new Set(p.versions.map(v=>v.signature)).size,3);assert.ok(p.versions.every(v=>v.kind==='研发验证快照'&&!v.active&&v.environment==='测试环境'));assert.equal(p.liveVersion,null);}
  assert.equal(tech[0].sample.changed_files.length,5);assert.equal(tech[1].sample.cases.length,24);assert.equal(tech[1].evaluations[0].total,24);assert.equal(tech[1].evaluations[0].passed,22);assert.equal(tech[1].evaluations[0].rows.filter(r=>!r.passed).length,2);assert.equal(tech[2].sample.traces.length,8);
 });
 await check('研发项目Prompt、代码、模型与接口授权均使用研发范围',async()=>{
  for(const p of tech){assert.equal(p.prompt.variables.organization,p.team);assert.ok(!p.prompt.user.includes('业务请求'));assert.ok(!p.codeFiles['agent.py'].includes('read_business_object'));assert.ok(p.codeFiles['agent.py'].includes(p.skill.slug));assert.ok(p.codeFiles['tools.py'].includes(p.tools[0].operation));assert.ok(p.codeFiles['tools.py'].includes(p.tools[0].credential));const build=plain('SenlyDevV4.contracts.validateCode('+JSON.stringify(p)+')');assert.equal(build.ok,true);assert.equal(build.execution,'not_run');
   for(const kind of ['model','api']){const g=plain('SenlyDeveloperV7.grants('+JSON.stringify(kind)+').find(g=>g.projectId==='+JSON.stringify(p.id)+')');assert.equal(g.status,'待审批');assert.equal(g.environment,'测试环境');assert.equal(g.credentialRef,null);assert.ok(g.resourceScope.includes(p.team));assert.ok(!/广东|门店|业务侧栏/.test(g.resourceScope+g.reason));}
   await go('D08?project='+p.id+'&environment='+encodeURIComponent('测试环境'));assert.equal(JSON.parse(q('[data-dev-form=request] [name=body]').value).context.organization,p.team);}
 });
 await check('从技术项目或工具接口申请授权时默认绑定对应研发项目',async()=>{
  for(const [api,project]of [['API-AGENT-api-integration','api-integration'],['API-TOOL-TOOL-GIT-DIFF','code-review']]){await go('T14?api='+api);q('[data-dev7-action=grant-request]').click();const form=q('[data-dev7-form=grant-request]');assert.equal(form.elements.apiId.value,api);assert.equal(form.elements.projectId.value,project);assert.ok(!form.elements.consumer.value.includes('ERP'));e('dialog.close()');}
 });
 await check('D08环境切换同时更新URL、请求版本、路径和文档环境',async()=>{
  await go('D08?project=api-integration&environment='+encodeURIComponent('测试环境'));await change(q('[data-dev-integration-environment]'),'开发环境');const p=plain("SenlyDevV4.project('api-integration')"),body=JSON.parse(q('[data-dev-form=request] [name=body]').value);assert.equal(new w.URLSearchParams(w.location.hash.split('?')[1]).get('environment'),'开发环境');assert.equal(body.version,p.environments[0].version);assert.ok(main().textContent.includes(p.environments[0].endpoint));
  await go('T13?api=API-AGENT-api-integration&environment='+encodeURIComponent('开发环境'));assert.equal(JSON.parse(q('[name=body]').value).version,body.version);
 });
 await check('接口中心技术分类包含独立工具接口，指标下钻保持分类与方法路径',async()=>{
  await go('T11?category='+encodeURIComponent('技术研发'));assert.equal(main().querySelectorAll('tbody tr').length,6);const cards=[...main().querySelectorAll('.metric[href]')];assert.deepEqual(cards.map(x=>Number(x.querySelector('.metric-number').textContent)),[6,3,3,3]);for(const card of cards){assert.equal(new w.URLSearchParams(card.hash.split('?')[1]).get('category'),'技术研发');}
  await go(cards[2].hash);const apis=plain("SenlyDeveloperV7.apis().filter(a=>a.category==='技术研发'&&a.direction==='企业接入')");assert.equal(main().querySelectorAll('tbody tr').length,3);for(const api of apis){const spec=plain('SenlyTechnicalV8.apiSpec('+JSON.stringify(api.toolId)+')');assert.equal(api.method,spec.method);assert.equal(api.path,spec.path);assert.ok(main().textContent.includes(api.path));}
 });
 await check('工具GET证据文档展示200响应和固定证据而非异步任务事件',async()=>{
  for(const id of ['TOOL-GIT-DIFF','TOOL-API-CONTRACT','TOOL-RELEASE-TRACE']){await go('T12?api=API-TOOL-'+id);assert.ok(main().textContent.includes('返回固定对象与版本证据'));await go('T13?api=API-TOOL-'+id);assert.ok(main().textContent.includes('响应证据'));assert.ok(!main().textContent.includes('run.started'));const body=JSON.parse(q('[name=body]').value);assert.equal(e('SenlyDeveloperV7.checkApiContract('+JSON.stringify('API-TOOL-'+id)+',"测试环境",'+JSON.stringify(body)+').ok'),true);}
 });
 await check('流程/Skill/工具指标证据与技术分类当前范围一致',async()=>{
  await go('F01?category='+encodeURIComponent('技术研发'));assert.equal(main().querySelectorAll('tbody tr').length,6);assert.equal(q('.metric-number').textContent,'6');
  await go('S01');main().querySelector('[data-product-action=skill-category][data-value="技术研发"]').click();assert.equal(plain("SenlyDeveloperV7.metricEvidence('S01',0).rows").length,3);
  await go('T01');const f=q('[data-c4-filter=tool]');f.elements.category.value='技术研发';await submit(f);assert.equal(plain("SenlyDeveloperV7.metricEvidence('T01',0).rows").length,3);assert.equal(q('.metric-number').textContent,'3');
 });
 await check('无效模板、类型或项目名在创建前原子拒绝',()=>{
  const before=e('SenlyDevV4.projects().length');for(const fields of [{name:'坏模板',template:'missing'},{name:'坏类型',template:'inventory',type:'未知'},{name:'',template:'inventory'},{name:'长'.repeat(61),template:'inventory'}])assert.equal(e('SenlyDevV4.contracts.createProject('+JSON.stringify(fields)+').ok'),false);assert.equal(e('SenlyDevV4.projects().length'),before);
 });
 let created;
 await check('创建弹窗切换技术模板后生成独立项目并直接进入自身配置',async()=>{
  await go('D01');q('[data-dev-action=create]').click();const f=q('[data-dev-form=create]');f.elements.name.value='研发入口闭环验收';await change(f.elements.template,'code-review');assert.equal(f.elements.name.value,'研发入口闭环验收');assert.equal(f.elements.type.value,'代码 Agent');assert.equal(f.elements.domain.value,'技术研发');assert.equal(f.elements.team.value,'研发效能组');await submit(f);
  created=e('SenlyDevV4.inspect().selected');const p=plain('SenlyDevV4.project('+JSON.stringify(created)+')');assert.equal(p.name,'研发入口闭环验收');assert.equal(p.domain,'技术研发');assert.equal(p.revision,1);assert.equal(p.liveVersion,null);for(const key of ['versions','runs','evaluations','builds','sessions','attachments'])assert.equal(p[key].length,0,key);assert.ok(p.environments.every(x=>x.name==='开发环境'?x.version==='草稿 r1':x.version==='尚未发布'));assert.ok(p.environments.every(x=>x.endpoint.includes(created)));assert.equal(JSON.parse(p.codeFiles['agent.json']).name,created);assert.ok(q('[data-dev-form=config]'));
 });
 await check('新建项目空版本、空比较、未发布渠道与停用页面均有明确下一步',async()=>{
  for(const [route,text,target]of [['D05','当前项目尚未保存版本','D03'],['D15','当前项目尚无运行记录','D03'],['D13','先保存项目版本','D05'],['D06','当前项目尚未发布到生产环境','D05']]){await go(route+'?project='+created);assert.ok(main().textContent.includes(text));assert.ok([...main().querySelectorAll('a')].some(a=>a.hash==='#'+target+'?project='+created));}
  assert.equal(q('[data-dev7-form=project-retire]'),null);
 });
 await check('新建项目保存首个草稿快照后渠道可绑定该版本并保留对象',async()=>{
  await go('D05?project='+created);q('[data-dev-action=save-version]').click();await tick();assert.equal(e('SenlyDevV4.project('+JSON.stringify(created)+').versions.length'),1);await go('D13?project='+created);const f=q('[data-dev7-form=project-channel]');assert.ok(f);assert.equal(f.elements.version.value,'草稿 r1');assert.ok(main().textContent.includes('草稿 r1'));f.elements.channel.value='Service API';await submit(f);assert.equal(q('[data-dev7-form=project-channel] [name=channel]').value,'Service API');assert.equal(e('SenlyDevV4.project('+JSON.stringify(created)+').liveVersion'),null);
 });
 await check('新项目两次调试后比较页使用本项目固定运行，错误跨项目编号被拒绝',async()=>{
  await go('D03?project='+created);const first=plain('SenlyDevV4.contracts.debugRun({input:SenlyDevV4.project().sample,mode:"contract"})');assert.equal(first.ok,true);const second=plain('SenlyDevV4.contracts.debugRun({input:SenlyDevV4.project().sample,mode:"contract",scenario:"timeout"})');assert.equal(second.ok,true);assert.equal(second.run.status,'failed');
  await go('D15?project='+created+'&left='+first.run.id+'&right='+second.run.id);assert.equal(q('[name=left]').value,first.run.id);assert.equal(q('[name=right]').value,second.run.id);assert.ok(main().textContent.includes('TOOL_TIMEOUT'));const before=e('JSON.stringify(SenlyDevV4.project().runs)');await go('D15?project='+created+'&left=DEV-20261107-0101');assert.ok(main().querySelector('[data-dev7-unavailable]'));assert.equal(e('JSON.stringify(SenlyDevV4.project().runs)'),before);
 });
 await check('新项目完整35页无模板对象回退或遗漏入口',async()=>{
  for(const route of ROUTES){await go(route+'?project='+created);assert.equal(e('SenlyDevV4.inspect().selected'),created);assert.ok(main().textContent.includes('研发入口闭环验收'),route);assert.ok(!main().querySelector('[data-dev7-unavailable]'),route);assert.ok(!/undefined|NaN/.test(main().textContent),route);}
 });
 await check('D01超过12项目后的分页与排序正确，边界页号会收敛',async()=>{
  await go('D01?sort=name&view=list');assert.equal(main().querySelectorAll('.dev8-project-directory tbody tr').length,12);const next=[...main().querySelectorAll('a')].find(a=>a.textContent==='下一页');assert.ok(next);assert.equal(new w.URLSearchParams(next.hash.split('?')[1]).get('sort'),'name');await go(next.hash);assert.equal(main().querySelectorAll('.dev8-project-directory tbody tr').length,1);
  await go('D01?page=999');assert.equal(plain('SenlyDeveloperV7.projectDirectory()').q.page,2);assert.equal(main().querySelectorAll('[data-dev8-project]').length,1);await go('D01?page=-2');assert.equal(plain('SenlyDeveloperV7.projectDirectory()').q.page,1);
 });
 await check('新建项目自动登记草稿接口且开发页面导航不改原运行/版本/用量',async()=>{
  await go('T11?project='+created);const api=plain('SenlyDeveloperV7.apis().find(a=>a.projectId==='+JSON.stringify(created)+')');assert.equal(api.category,'技术研发');assert.equal(api.stage,'草稿');assert.equal(api.version,'草稿 r1');
  for(const original of initial){const p=plain('SenlyDevV4.project('+JSON.stringify(original.id)+')');for(const key of ['runs','versions','evaluations'])assert.deepEqual(p[key],original[key],original.id+' '+key);}
  for(const [key,code]of Object.entries({calls:'JSON.stringify(SenlyBusinessV2.allCalls())',runs:'JSON.stringify(SenlyBusinessV2.state().runs)',ledger:'JSON.stringify(SenlyPeopleV4.ledger())'}))assert.equal(e(code),protectedState[key],key);
 });
 await check('开发页面文案无展示标识/本地限制提示且不再含时序预测入口',async()=>{
  for(const route of ['H01','D01','D02?project=code-review','D08?project=api-integration','T11','M01']){await go(route);assert.ok(!/设计验证|浏览器限制了本地保存|本次操作在当前页面有效|时序预测/.test(main().textContent),route);}const source=fs.readFileSync(path.join(app.root,'developer-experience-v7.js'),'utf8');assert.ok(!/M09|M10|M11|时序预测/.test(source));
 });
 await check('所有开发专项交互无脚本错误',()=>assert.deepEqual(app.errors,[]));
 const report={status:'passed',passed:results.length,failed:0,projectRouteChecks:ROUTES.length*(initial.length+1),initialData:{projects:12,developmentTodos:11,developmentRuns:36,serviceRuns:57,technicalProjects:3,technicalAPIs:6},preservedProjectHashes:BASELINE,scope:'Node/jsdom project/task/directory/route/state/asset/authorization checks; CSS structure only, no browser layout, network model/tool execution or production deployment',results,errors:app.errors};
 fs.writeFileSync(path.join(__dirname,'developer-v8-results.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({passed:results.length,failed:0,projectRouteChecks:report.projectRouteChecks}));w.close();
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
