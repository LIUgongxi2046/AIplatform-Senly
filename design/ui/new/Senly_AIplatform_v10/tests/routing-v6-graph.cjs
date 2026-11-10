'use strict';
const {createApp}=require('./dom-harness.cjs');
const fs=require('node:fs'),path=require('node:path');
(async()=>{
 const a=await createApp(),E=a.evaluate,d=a.w.document,edges=[],menus=[],scanned=[],issues=[],searchEntries=[];
 const plain=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const pages=plain('catalog.map(p=>({id:p.screen_id,name:p.name,parent:p.parent,layout:p.layout}))'),ids=new Set(pages.map(p=>p.id));
 const roleFor=id=>/^[UGZXRJV]/.test(id)?'governance':/^[DMNTFSK]/.test(id)?'developer':'employee';
 const edge=(from,role,href,kind,label)=>{
  if(!href||!href.startsWith('#'))return;const [to,query='']=href.slice(1).split('?');if(!to||to==='content')return;
  const params=Object.fromEntries(new URLSearchParams(query));edges.push({from,role,to,href,kind,label:(label||'').trim().slice(0,80),params});
  if(!ids.has(to))issues.push({from,to,href,kind,error:'target page is not registered'});
 };
 const collect=(id,role)=>{
  const root=d.querySelector('main');
  for(const node of root.querySelectorAll('a[href^="#"]'))edge(id,role,node.getAttribute('href'),'anchor',node.textContent);
  for(const node of root.querySelectorAll('[data-target]')){if(/^[A-Z]\d{2}$/.test(node.dataset.target))edge(id,role,'#'+node.dataset.target,'record-action',node.textContent);}
  for(const node of root.querySelectorAll('[data-c4-select][data-c4-target]'))edge(id,role,'#'+node.dataset.c4Target+'?'+new URLSearchParams({[node.dataset.c4Select]:node.dataset.c4Id}),'asset-action',node.textContent);
  for(const node of root.querySelectorAll('[data-people-id]'))edge(id,role,'#U09?'+new URLSearchParams({employee:node.dataset.peopleId}),'employee-action',node.textContent);
  for(const node of root.querySelectorAll('[data-product-action="open-agent"][data-id]'))edge(id,role,'#A02?'+new URLSearchParams({agent:node.dataset.id}),'agent-action',node.textContent);
  for(const node of root.querySelectorAll('[data-product-action="open-skill"][data-id]'))edge(id,role,'#S02?'+new URLSearchParams({skill:node.dataset.id}),'skill-action',node.textContent);
  for(const node of root.querySelectorAll('[data-dev-action="goto"],[data-dev-action="stage"]'))if(ids.has(node.dataset.value))edge(id,role,'#'+node.dataset.value,'developer-action',node.textContent);
  scanned.push({id,role,heading:root.querySelector('h1')?.textContent.trim()||'',outgoing:edges.filter(e=>e.from===id&&e.role===role).length});
 };
 for(const role of ['employee','developer','governance']){
  E('SenlyBusinessV2.context().workbench='+JSON.stringify(role));await a.goto('H01');const links=[...d.querySelectorAll('#sidebar a[href^="#"]')].map(n=>({id:n.getAttribute('href').slice(1),label:n.textContent.trim()}));menus.push({role,items:links});
  for(const link of links)edge('MENU',role,'#'+link.id,'menu',link.label);collect('H01',role);
 }
 for(const page of pages.filter(p=>p.id!=='H01')){
  const role=roleFor(page.id);E('SenlyBusinessV2.context().workbench='+JSON.stringify(role));
  try{await a.goto(page.id);collect(page.id,role);if(page.id==='F02'){const settings=d.querySelector('[data-c4-workflow-settings]');if(!settings)throw new Error('workflow configuration entry is missing');settings.click();for(const link of d.querySelectorAll('dialog[open] a[href^="#"]'))edge(page.id,role,link.getAttribute('href'),'workflow-settings-dialog',link.textContent);d.querySelector('dialog[open]')?.close();}}catch(error){issues.push({from:page.id,error:error.message});}
 }
 const initialIncoming=new Set(edges.map(e=>e.to)),withoutInitialLink=pages.filter(p=>!initialIncoming.has(p.id));
 const clickSearchResult=async(anchor,target)=>{
  if(a.w.location.hash===anchor.getAttribute('href')){anchor.click();return;}
  await new Promise((resolve,reject)=>{const done=()=>{if(E('active.screen_id')===target&&a.w.location.hash.slice(1).split('?')[0]===target){clearTimeout(timer);a.w.removeEventListener('hashchange',done);resolve();}};const timer=setTimeout(()=>{a.w.removeEventListener('hashchange',done);reject(new Error('search result did not navigate to '+target));},2000);a.w.addEventListener('hashchange',done);anchor.click();});
 };
 for(const page of withoutInitialLink){
  const role=roleFor(page.id);E('SenlyBusinessV2.context().workbench='+JSON.stringify(role));await a.goto('H01');
  try{
   d.querySelector('#search-open').click();const input=d.querySelector('#dialog-search');if(!input)throw new Error('global search did not open');input.value=page.name;input.dispatchEvent(new a.w.Event('input',{bubbles:true}));
   let anchor=d.querySelector('dialog[open] a[href="#'+page.id+'"]');for(let i=0;!anchor&&i<10;i++){const next=[...d.querySelectorAll('dialog[open] [data-search-page]')].find(n=>n.textContent==='下一页'&&!n.disabled);if(!next)break;next.click();anchor=d.querySelector('dialog[open] a[href="#'+page.id+'"]');}
   if(!anchor)throw new Error('registered page has no discoverable search entry');edge('GLOBAL_SEARCH',role,anchor.getAttribute('href'),'global-search',anchor.textContent);await clickSearchResult(anchor,page.id);if(!d.querySelector('main')?.textContent.trim())throw new Error('search destination rendered no page');searchEntries.push({id:page.id,name:page.name,role,status:'PASS',entry:'existing global search',href:a.w.location.hash});
  }catch(error){issues.push({from:'GLOBAL_SEARCH',to:page.id,error:error.message});searchEntries.push({id:page.id,role,status:'FAIL',message:error.message});}
 }
 const refs=plain(`({
  case:Object.keys(SenlyBusinessV2.state().cases),run:Object.keys(SenlyBusinessV2.state().runs),artifact:SenlyBusinessV2.allArtifacts().map(x=>x.id),call:SenlyBusinessV2.allCalls().map(x=>x.id),fulfillment:SenlyBusinessV2.allFulfillments().map(x=>x.id),handoff:SenlyBusinessV2.state().handoffs.map(x=>x.id),
  model:SenlyCapabilityV4.models().map(x=>x.id),source:SenlyCapabilityV4.sources().map(x=>x.id),batch:SenlyCapabilityV4.batches().map(x=>x.id),tool:SenlyCapabilityV4.tools().map(x=>x.id),definition:SenlyCapabilityV4.definitions().map(x=>x[0]),forecast:SenlyCapabilityV4.forecasts().map(x=>x[0]),
  document:KnowledgeStudio.state().notes.flatMap(x=>[x.id,SenlyKnowledgeV2.core.store().documents[x.id]?.id].filter(Boolean)),note:KnowledgeStudio.state().notes.map(x=>x.id),
  ticket:SenlyScenarioV4.state().tickets.map(x=>x.id),supplier:SenlyScenarioV4.state().suppliers.map(x=>x.id),recall:SenlyScenarioV4.state().recalls.map(x=>x.id),device:SenlyScenarioV4.state().devices.map(x=>x.id),
  employee:SenlyPeopleV4.employees().flatMap(x=>[x.id,x.hrId]),agent:SenlyProductV3.agents().flatMap(x=>[x.id,x.name]),skill:SenlyProductV3.skills().map(x=>x.slug),span:SenlyObserveV3.traces({all:true}).flatMap(x=>x.nodes.map(n=>n.id)),alert:SenlyObserveV3.alerts({all:true}).map(x=>x.id)
 })`);
 const dictionaries=Object.fromEntries(Object.entries(refs).map(([key,items])=>[key,new Set(items)]));
 const runs=plain('SenlyBusinessV2.state().runs'),calls=plain('SenlyBusinessV2.allCalls()');
 for(const item of edges){
  for(const [key,value]of Object.entries(item.params)){if(dictionaries[key]&&!dictionaries[key].has(value))issues.push({from:item.from,to:item.to,href:item.href,key,value,error:'parameter does not resolve to a known object'});}
  const p=item.params;if(p.case&&p.run&&runs[p.run]?.caseId&&runs[p.run].caseId!==p.case)issues.push({from:item.from,href:item.href,error:'case and Run refer to different tasks'});
  if(p.call&&p.run&&calls.find(c=>c.id===p.call)?.runId!==p.run)issues.push({from:item.from,href:item.href,error:'call and Run refer to different tasks'});
 }
 const unique=[...new Map(edges.map(e=>[JSON.stringify([e.from,e.role,e.href,e.kind]),e])).values()],incoming=new Set(unique.map(e=>e.to)),paramKeys=[...new Set(unique.flatMap(e=>Object.keys(e.params)))].sort();
 const report={suite:'v6-route-graph',type:'Role-aware Node/jsdom route graph and rendered/action-link object parameters, with actual global-search clicks for pages outside initial menus; complement to object-click journey tests',testedAt:new Date().toISOString(),registeredPages:pages.length,renderedRolePageStates:scanned.length,roleMenus:menus.map(m=>({role:m.role,entries:m.items.length,uniqueTargets:new Set(m.items.map(i=>i.id)).size})),renderedRouteOccurrences:edges.length,uniqueRouteEdges:unique.length,parameterizedEdges:unique.filter(e=>Object.keys(e.params).length).length,parameterKeys:paramKeys,objectParameterFamilies:Object.keys(dictionaries),pagesWithoutInitialPageLink:withoutInitialLink,verifiedSearchEntries:searchEntries.length,searchEntries,unreachableCatalogPages:pages.filter(p=>!incoming.has(p.id)),issues,uncaught:a.errors,menus,pages:scanned,edges:unique};
 fs.writeFileSync(path.join(a.root,'tests/routing-v6-graph.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({...report,menus:undefined,pages:undefined,edges:undefined,pagesWithoutInitialPageLink:undefined,searchEntries:undefined},null,2));a.w.close();if(issues.length||a.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
