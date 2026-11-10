const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
 const app=await createApp(),d=app.w.document,E=app.evaluate,results=[],pages=E('catalog.map(p=>({id:p.screen_id,name:p.name,parent:p.parent}))'),surface=[],edges=[];
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(e){results.push({name,status:'FAIL',error:e.stack});console.error(name+'\n'+e.stack);}};
 const click=async anchor=>{const hash=anchor.getAttribute('href');await new Promise((resolve,reject)=>{const done=()=>{if(app.w.location.hash===hash&&E('active.screen_id')===hash.slice(1).split('?')[0]){clearTimeout(timer);app.w.removeEventListener('hashchange',done);resolve();}};const timer=setTimeout(()=>{app.w.removeEventListener('hashchange',done);reject(new Error('Click did not complete: '+hash));},2500);app.w.addEventListener('hashchange',done);anchor.click();done();});};
 await test('登记页面父级全部存在且无循环',()=>{
  const map=new Map(pages.map(p=>[p.id,p]));assert.equal(map.size,pages.length);
  for(const page of pages){let p=page,visited=new Set();while(p?.parent){assert(!visited.has(p.id),page.id+' parent cycle');visited.add(p.id);assert(map.has(p.parent),page.id+' missing parent '+p.parent);p=map.get(p.parent);}}
  for(const name of ['primaryRoutes','nextRoutes'])for(const [from,to]of Object.entries(E(name))){assert(map.has(from),name+' unknown source '+from);assert(map.has(to),name+' unknown target '+to);}
 });
 await test('三角色菜单符合新边界，接口和授权有可见入口',async()=>{
  const specs={employee:{required:['H01','A01','K01','B01'],absent:['W01','D01','M01','Y22','B28']},developer:{required:['H01','D01','F01','S01','K01','T01','T11','N01','M01','M09','J01','R01','V01'],absent:['Y22','G01','B28']},governance:{required:['H01','U08','Y22','K20','M12','T14','G01','B28'],absent:[]}};
  for(const [role,spec]of Object.entries(specs)){E('SenlyExperienceV3.switchRole('+JSON.stringify(role)+')');await app.goto('H01');const ids=[...d.querySelectorAll('.nav-scroll a')].map(a=>a.getAttribute('href').slice(1));for(const id of spec.required)assert(ids.includes(id),role+' missing '+id);for(const id of spec.absent)assert(!ids.includes(id),role+' unexpected '+id);assert.equal(new Set(ids).size,ids.length);}
 });
 await test('全局搜索使用当前角色菜单名称并实际进入同一页面',async()=>{
  for(const [role,query,id]of [['employee','我的需求','B01'],['developer','接口中心','T11'],['governance','场景建设','B28']]){E('SenlyExperienceV3.switchRole('+JSON.stringify(role)+')');await app.goto('H01');d.querySelector('#search-open').click();const input=d.querySelector('#dialog-search');assert(input);input.value=query;input.dispatchEvent(new app.w.Event('input',{bubbles:true}));const link=d.querySelector('#search-results a[href="#'+id+'"]');assert(link,role+' search '+query);assert(link.textContent.includes(query));await click(link);assert.equal(E('active.screen_id'),id);assert(!d.querySelector('#dialog').open);}
 });
 await test('逐角色逐页核查面包屑、单一模块导航及目标引用',async()=>{
  for(const role of ['employee','developer','governance']){
   E('SenlyExperienceV3.switchRole('+JSON.stringify(role)+')');
   for(const page of pages){
    if(!E('SenlyNavigationV7.discoverable('+JSON.stringify(page.id)+','+JSON.stringify(role)+')'))continue;
    try{
      await app.goto(page.id);const heading=d.querySelector('main h1');assert(heading?.textContent.trim(),page.id+' heading');assert.equal(d.querySelector('main').dataset.page,page.id);
      const crumbs=d.querySelectorAll('main .page-breadcrumb');assert.equal(crumbs.length,page.id==='H01'?0:1,page.id+' breadcrumb count');
      if(crumbs.length){assert.equal(crumbs[0].querySelectorAll('[aria-current="page"]').length,1);assert.equal(crumbs[0].querySelector('a')?.getAttribute('href'),'#H01');assert(crumbs[0].textContent.startsWith({employee:'业务工作台',developer:'开发工作台',governance:'管理工作台'}[role]));}
      assert(d.querySelectorAll('main .nav7-secondary').length<=1,page.id+' repeated module nav');assert.equal(d.querySelectorAll('main .section-nav:not(.nav7-secondary):not(.product-tabs)').length,0,page.id+' legacy module nav');
      for(const tabs of d.querySelectorAll('main .product-tabs'))assert(tabs.querySelector('[data-product-action]'),page.id+' duplicated link tabs');
      for(const anchor of d.querySelectorAll('main a[href^="#"],#sidebar a[href^="#"]')){const href=anchor.getAttribute('href'),id=href.slice(1).split('?')[0];if(id==='content'||!id)continue;assert(pages.some(p=>p.id===id),page.id+' unknown '+href);edges.push({role,from:page.id,to:id,href,label:anchor.textContent.trim().slice(0,80)});}
      for(const attribute of ['data-target','data-c4-target'])for(const control of d.querySelectorAll('main ['+attribute+']')){const id=control.getAttribute(attribute);if(/^[A-Z]\d{2}$/.test(id))assert(pages.some(p=>p.id===id),page.id+' unknown control target '+id);}
      const available=/^Y(0[1-9]|1\d|20|21)$/.test(page.id);assert.equal(!!d.querySelector('#hey-launcher'),available,page.id+' launcher scope');
      surface.push({role,id:page.id,heading:heading.textContent.trim(),breadcrumb:crumbs[0]?.textContent||'',status:'PASS'});
    }catch(e){surface.push({role,id:page.id,status:'FAIL',error:e.message});}
   }
  }
  const failures=surface.filter(r=>r.status==='FAIL');assert.equal(failures.length,0,JSON.stringify(failures.slice(0,20)));
 });
 await test('业务详情面包屑和返回保留原Case、Run、工单、员工参数',async()=>{
  const routes=[
   ['employee','I06?case=INV-V4-4102','I03','case','INV-V4-4102'],
   ['employee','R06?run=RUN-1107-0842','R05','run','RUN-1107-0842'],
   ['employee','C04?ticket=CS-1107-0066','C02','ticket','CS-1107-0066'],
   ['governance','U09?employee=EMP-1001','U08',null,null]
  ];
  for(const [role,route,parent,key,value]of routes){E('SenlyExperienceV3.switchRole('+JSON.stringify(role)+')');await app.goto(route);const link=[...d.querySelectorAll('.page-breadcrumb a')].find(a=>a.getAttribute('href').startsWith('#'+parent));assert(link,route+' missing '+parent);if(key)assert.equal(new URLSearchParams(link.getAttribute('href').split('?')[1]).get(key),value);await click(link);assert.equal(E('active.screen_id'),parent);}
 });
 await test('需求进度的返回与层级不再跳到通用场景详情',async()=>{
  E("SenlyExperienceV3.switchRole('employee')");await app.goto('B27?request=REQ-202611-0002');const links=[...d.querySelectorAll('.page-breadcrumb a')].map(a=>a.getAttribute('href'));assert.deepEqual(links,['#H01','#B01']);assert(!links.includes('#B03'));await click(d.querySelector('.nav7-back'));assert.equal(E('active.screen_id'),'B01');assert.match(d.querySelector('h1').textContent,/我的需求/);
 });
 await test('记录管理页面保持管理层级且没有助手浮动入口',async()=>{
  E("SenlyExperienceV3.switchRole('governance')");await app.goto('Y23?session=HEY-20261107-0001');assert.match(d.querySelector('.page-breadcrumb').textContent,/管理工作台\/HeySenly 记录\/HEY-/);assert.equal(d.querySelectorAll('#hey-launcher').length,0);const back=d.querySelector('.page-breadcrumb a[href="#Y22"]');assert(back);await click(back);assert.equal(E('active.screen_id'),'Y22');
 });
 await test('非法返回地址不能成为外部跳转或越权管理入口',async()=>{
  E("SenlyExperienceV3.switchRole('employee')");for(const value of ['https://example.com','#Y22','javascript:alert(1)','#NOT-A-PAGE']){await app.goto('B27?request=REQ-202611-0002&return='+encodeURIComponent(value));assert.equal(E('SenlyNavigationV7.safeReturn()'),null);const back=d.querySelector('.nav7-back');assert(back);assert.equal(back.getAttribute('href'),'#B01');}
 });
 await test('整轮路由切换无未捕获DOM错误',()=>assert.deepEqual(app.errors,[]));
 const unique=[...new Map(edges.map(e=>[[e.role,e.from,e.href].join('|'),e])).values()];
 const report={suite:'navigation-v7',method:'Role-aware jsdom page renders and actual breadcrumb anchor clicks; no real browser visual test',testedAt:new Date().toISOString(),registeredPages:pages.length,rolePageStates:surface.length,uniqueEdges:unique.length,parameterizedEdges:unique.filter(e=>e.href.includes('?')).length,passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,surfaceFailures:surface.filter(r=>r.status==='FAIL'),uncaught:app.errors,results};
 fs.writeFileSync(path.join(app.root,'tests/navigation-v7-results.json'),JSON.stringify(report,null,2));fs.writeFileSync(path.join(app.root,'tests/navigation-v7-coverage.json'),JSON.stringify({pages,surface,edges:unique},null,2));console.log(JSON.stringify({...report,results:results.filter(r=>r.status==='FAIL')},null,2));app.w.close();if(report.failed||report.uncaught.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1)});
