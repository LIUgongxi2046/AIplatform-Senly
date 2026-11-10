'use strict';
const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
  const app=await createApp(),w=app.w,d=w.document,E=app.evaluate,results=[],surface=[],edges=[];
  const read=code=>JSON.parse(E('JSON.stringify('+code+')'));
  const pages=read('catalog.map(p=>({id:p.screen_id,name:p.name,parent:p.parent}))'),ids=new Set(pages.map(p=>p.id));
  const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
  const setRole=async role=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(role)+')');await app.goto('H01');};
  const backControls=()=>[...d.querySelectorAll('main .nav7-back,main .page-head .back-link,main .page-head a,main .form-actions a,main .form-actions button[data-action="back"]')].filter(node=>node.matches('.nav7-back,.back-link,[data-action="back"]')||/^返回(?:\s|[^\x00-\x7f]|$)/.test(node.textContent.trim()));
  const noBack=()=>assert.equal(backControls().length,0,w.location.hash+' has redundant return controls');
  const oneBack=expected=>{const list=backControls();assert.equal(list.length,1,w.location.hash+' should have one return');assert(list[0].matches('.nav7-back'));if(expected)assert.equal(list[0].getAttribute('href'),expected);return list[0];};
  const click=async anchor=>{const target=anchor.getAttribute('href');assert(target);await new Promise((resolve,reject)=>{const done=()=>{if(w.location.hash===target&&E('active.screen_id')===target.slice(1).split('?')[0]){clearTimeout(timer);w.removeEventListener('hashchange',done);resolve();}};const timer=setTimeout(()=>{w.removeEventListener('hashchange',done);reject(new Error('Click did not reach '+target));},2500);w.addEventListener('hashchange',done);anchor.click();done();});};

  await test('开发与知识合并为一组，数据接入与模型服务同组，菜单没有重复项',async()=>{
    await setRole('developer');const groups=read('SenlyNavigationV7.groups()');
    assert.deepEqual(groups.map(g=>g[0]),['工作入口','开发与知识','数据与模型','质量与运行']);
    assert.deepEqual(groups.find(g=>g[0]==='开发与知识')[1].map(x=>x[0]),['D01','F01','S01','K01','T01','T11']);
    assert.deepEqual(groups.find(g=>g[0]==='数据与模型')[1].map(x=>x[0]),['N01','M01']);
    const nav=[...d.querySelectorAll('.nav-scroll a')].map(a=>a.getAttribute('href'));assert.equal(new Set(nav).size,nav.length);assert(!nav.some(a=>/^#M(09|10|11)/.test(a)));
  });
  await test('三种角色的目录发现与搜索均排除时序预测',async()=>{
    for(const role of ['employee','developer','governance']){
      await setRole(role);for(const id of ['M09','M10','M11'])assert.equal(E(`SenlyNavigationV7.discoverable(${JSON.stringify(id)},${JSON.stringify(role)})`),false);
      d.querySelector('#search-open').click();const input=d.querySelector('#dialog-search');assert(input);input.value='时序预测';input.dispatchEvent(new w.Event('input',{bubbles:true}));assert.equal(d.querySelectorAll('#search-results a[href^="#M09"],#search-results a[href^="#M10"],#search-results a[href^="#M11"]').length,0);d.querySelector('#dialog').close();
    }
  });
  await test('二级导航恢复v6透明底与底线、浅绿选中规则，并统一项目内页签',()=>{
    const rules=require('rrweb-cssom').parse(fs.readFileSync(path.join(app.root,'navigation-v7.css'),'utf8')).cssRules;
    const rail=[...rules].find(r=>r.selectorText==='.nav7-secondary,.dev7-subnav,.product-tabs,.nav8-local-tabs');assert(rail);assert.equal(rail.style.background,'transparent');assert.equal(rail.style['border-radius'],'0');assert.equal(rail.style['box-shadow'],'none');assert.equal(rail.style['flex-wrap'],'nowrap');assert.equal(rail.style['overflow-x'],'auto');assert.equal(rail.style['border-bottom'],'1px solid var(--line,#e4e9e6)');
    const active=[...rules].find(r=>r.selectorText==='.nav7-secondary .section-link.selected,.dev7-subnav .dev7-subnav-link.active,.product-tabs .section-link.selected,.nav8-local-tabs button.selected');assert(active);assert.equal(active.style.background,'#eef6f1');assert.equal(active.style['box-shadow'],'none');assert.equal(active.style['border-bottom-color'],'var(--green,#08704f)');
    assert(fs.readFileSync(path.join(app.root,'workspace-refinement.css'),'utf8').includes('.persistent-secondary .section-link.selected{background:#eef6f1;font-weight:600}'));
  });
  await test('业务工作台、个人知识与需求的同层栏目不显示返回按钮',async()=>{
    await setRole('employee');for(const id of ['H01','W01','W06','W10','W12','K01','K15','K16','B01','B02','B26']){await app.goto(id);noBack();}
    await app.goto('K01');await click(d.querySelector('.nav7-secondary a[href="#K15"]'));assert.equal(E('active.screen_id'),'K15');noBack();assert(d.querySelector('.nav7-secondary a[aria-current="page"]').getAttribute('href').startsWith('#K15'));
  });
  await test('管理侧费用、权限、终端、知识审核的同层栏目不显示返回按钮',async()=>{
    await setRole('governance');for(const id of ['U01','U02','U03','U05','U06','G01','G02','G04','G05','G08','Z01','Z08','Z03','K20','K16','X01','X02','X03','B28','B04','B06','B11','B15']){await app.goto(id);noBack();}
  });
  await test('开发项目七栏目及构建、发布、评估保留单一返回项目目录',async()=>{
    await setRole('developer');for(const id of ['F02','D03','D05','D09','D07','D10','D08','D04','D12','D13','D14','J01','J02','J06','J03','J07','J05','J08','F09','F08','F10','F11']){await app.goto(id+'?project=inventory');oneBack('#D01');const links=[...d.querySelectorAll('.nav7-secondary a')];assert.equal(links.length,7,id+' lost project navigation');assert(links.every(a=>new URLSearchParams(a.getAttribute('href').split('?')[1]).get('project')==='inventory'));}
  });
  await test('项目入口保留单一返回目录，页签切换后来源筛选仍可恢复',async()=>{
    await setRole('developer');const source='#D01?status='+encodeURIComponent('阻断')+'&q='+encodeURIComponent('库存');await app.goto('D02?project=inventory&return='+encodeURIComponent(source));oneBack(source);
    const debug=[...d.querySelectorAll('.nav7-secondary a')].find(a=>a.getAttribute('href').startsWith('#D03?'));await click(debug);oneBack(source);assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('project'),'inventory');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('return'),source);
    await click([...d.querySelectorAll('.nav7-secondary a')].find(a=>a.getAttribute('href').startsWith('#D02?')));await click(oneBack(source));assert.equal(w.location.hash,source);
  });
  await test('Skill、接口、模型与数据源详情的同级配置栏目持续保留返回',async()=>{
    await setRole('developer');
    const skill=read('SenlyProductV3.skills()[0].slug'),api=read('SenlyDeveloperV7.apis()[0].id'),model=read('SenlyCapabilityV4.models()[0].id'),source=read('SenlyCapabilityV4.sources()[0].id'),tool=read('SenlyCapabilityV4.tools()[0].id');
    for(const [root,tab,key,value,list]of [['S02','S03','skill',skill,'S01'],['T12','T13','api',api,'T11'],['M04','M05','model',model,'M01'],['N02','N03','source',source,'N01'],['T02','T03','tool',tool,'T01']]){
      await app.goto(root+'?'+key+'='+encodeURIComponent(value));oneBack('#'+list);const anchor=[...d.querySelectorAll('.nav7-secondary a')].find(a=>a.getAttribute('href').startsWith('#'+tab+'?'));assert(anchor);await click(anchor);oneBack('#'+list);assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get(key),value);
    }
  });
  await test('公共工作流入口与同级配置、版本、运行的返回层级正确',async()=>{
    await setRole('developer');const flow=read('SenlyDeveloperV7.flows().find(f=>!f.projectId)');assert(flow);await app.goto('F02?flow='+encodeURIComponent(flow.id));oneBack('#F01');
    for(const id of ['F06','F08','F09','F10','F11','F12','F07']){await app.goto(id+'?flow='+encodeURIComponent(flow.id));oneBack('#F01');assert.equal(new URLSearchParams(d.querySelector('.nav7-secondary a').getAttribute('href').split('?')[1]).get('flow'),flow.id);}
  });
  await test('需求详情和有需求对象的补充材料与验收保留返回，空提交栏目不保留',async()=>{
    await setRole('employee');await app.goto('B27?request=REQ-202611-0002');oneBack('#B01');assert.equal(d.querySelectorAll('.page-head .back-link').length,0);
    const editable=read('SenlyWorkspaceV7.state().requests.find(r=>r.owner===SenlyExperienceV3.role().person&&["草稿","待补充"].includes(r.status))');assert(editable);await app.goto('B02?request='+editable.id);assert(oneBack().getAttribute('href').includes(editable.id));
    const pending=read('SenlyWorkspaceV7.state().requests.find(r=>r.owner===SenlyExperienceV3.role().person&&r.status==="待我验收")');assert(pending);await app.goto('B26?request='+pending.id);oneBack('#B27?request='+pending.id);await app.goto('B02');noBack();
  });
  await test('首页统计明细与业务任务详情保留一个来源返回',async()=>{
    await setRole('employee');await app.goto('H02?metric=myTasks');oneBack('#H01');const link=d.querySelector('table a[href^="#R02?"]');assert(link);await click(link);oneBack('#H02?metric=myTasks');await click(oneBack());assert.equal(w.location.hash,'#H02?metric=myTasks');
  });
  await test('管理HeySenly详情与员工详情只有一个返回，目录没有返回',async()=>{
    await setRole('governance');await app.goto('Y23?session=HEY-20261107-0001');oneBack('#Y22');assert.equal(d.querySelectorAll('#hey-launcher').length,0);await click(oneBack());noBack();
    await app.goto('U09?employee=EMP-1001');oneBack('#U08');
  });
  await test('同级页即使带来源参数也不增加返回，真实详情拒绝非法或越权来源',async()=>{
    await setRole('employee');await app.goto('K15?return='+encodeURIComponent('#K01'));noBack();
    for(const value of ['https://example.com','#Y22','javascript:alert(1)','#NOT-A-PAGE','#M09']){await app.goto('B27?request=REQ-202611-0002&return='+encodeURIComponent(value));assert.equal(E('SenlyNavigationV7.safeReturn()'),null);oneBack('#B01');}
  });
  await test('MCP能力的工具、资源与提示词标签保留完整切换交互',async()=>{
    await setRole('developer');await app.goto('T08');assert.equal(d.querySelectorAll('.nav7-secondary').length,1);assert.equal(d.querySelectorAll('.nav8-local-tabs [data-mcp-tab]').length,3);noBack();
    for(const [tab,pattern]of [['Resources',/门店档案|门店.*档案|运营手册/],['Prompts',/经营日报|库存异常核查/],['Tools',/查询经营指标|查询门店库存/]]){d.querySelector('[data-mcp-tab="'+tab+'"]').click();await new Promise(r=>setTimeout(r,0));const selected=d.querySelector('.nav8-local-tabs [aria-selected="true"]');assert.equal(selected?.getAttribute('data-mcp-tab'),tab);assert.match(d.querySelector('.mcp-capabilities').textContent,pattern);assert.equal(d.querySelectorAll('.nav7-secondary').length,1);noBack();}
  });
  await test('三角色全页面导航、面包屑、返回数量与内部目标完整',async()=>{
    for(const role of ['employee','developer','governance']){
      await setRole(role);
      for(const page of pages){
        if(!E('SenlyNavigationV7.discoverable('+JSON.stringify(page.id)+','+JSON.stringify(role)+')'))continue;
        try{
          await app.goto(page.id);const heading=d.querySelector('main h1');assert(heading?.textContent.trim(),page.id+' missing heading');assert.equal(d.querySelector('main').dataset.page,page.id);
          assert.equal(d.querySelectorAll('main .page-breadcrumb').length,page.id==='H01'?0:1,page.id+' breadcrumb count');assert(d.querySelectorAll('main .nav7-secondary').length<=1,page.id+' duplicate module navigation');assert.equal(d.querySelectorAll('main .section-nav:not(.nav7-secondary):not(.product-tabs)').length,0,page.id+' legacy module navigation');
          const backs=backControls();assert(backs.length<=1,page.id+' has duplicate return controls');assert.equal(d.querySelectorAll('main .back-link').length,0,page.id+' legacy return control');
          for(const nav of d.querySelectorAll('main .nav7-secondary')){assert(nav.querySelector('a'));assert.equal(nav.querySelectorAll('[aria-current="page"]').length,1,page.id+' selected module tab');}
          for(const anchor of d.querySelectorAll('main a[href^="#"],#sidebar a[href^="#"]')){const href=anchor.getAttribute('href'),target=href.slice(1).split('?')[0];if(!target||target==='content')continue;assert(ids.has(target),page.id+' unknown target '+href);assert(!['M09','M10','M11'].includes(target),page.id+' retired forecast target '+href);edges.push({role,from:page.id,to:target,href});}
          surface.push({role,id:page.id,heading:heading.textContent.trim(),secondaryTabs:d.querySelectorAll('.nav7-secondary a').length,back:backs[0]?.getAttribute('href')||null,status:'PASS'});
        }catch(error){surface.push({role,id:page.id,status:'FAIL',error:error.message});}
      }
    }
    const failed=surface.filter(r=>r.status==='FAIL');assert.equal(failed.length,0,JSON.stringify(failed.slice(0,40)));
  });
  await test('导航交互未产生未捕获DOM异常',()=>assert.deepEqual(app.errors,[]));
  const unique=[...new Map(edges.map(edge=>[[edge.role,edge.from,edge.href].join('|'),edge])).values()];
  const report={suite:'navigation-v8',method:'Node/jsdom role-page rendering, real DOM anchor clicks and static CSSOM rules; no browser pixel validation',testedAt:new Date().toISOString(),registeredPages:pages.length,rolePageStates:surface.length,anchorRelations:unique.length,parameterizedRelations:unique.filter(x=>x.href.includes('?')).length,passed:results.filter(x=>x.status==='PASS').length,failed:results.filter(x=>x.status==='FAIL').length,surfaceFailures:surface.filter(x=>x.status==='FAIL'),uncaught:app.errors,results};
  fs.writeFileSync(path.join(app.root,'tests/navigation-v8-results.json'),JSON.stringify(report,null,2));fs.writeFileSync(path.join(app.root,'tests/navigation-v8-coverage.json'),JSON.stringify({pages,surface,edges:unique},null,2));console.log(JSON.stringify({...report,results:results.filter(x=>x.status==='FAIL')},null,2));w.close();if(report.failed||app.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
