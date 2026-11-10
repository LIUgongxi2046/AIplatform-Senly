'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const baseline=process.argv.includes('--baseline-v9');
const revisionRoot=path.resolve(__dirname,'..'),targetRoot=baseline?path.join(revisionRoot,'baseline-evidence/v9/runtime'):revisionRoot;
const {createApp}=require(path.join(targetRoot,'tests/dom-harness.cjs'));
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const sha=value=>crypto.createHash('sha256').update(JSON.stringify(value)).digest('hex');

(async()=>{
 const app=await createApp(),{w,evaluate:E}=app,d=w.document,results=[],failures=[],evidence=[];
 const main=()=>d.querySelector('#content'),q=selector=>d.querySelector(selector),read=code=>JSON.parse(JSON.stringify(E(code))),params=()=>new w.URLSearchParams(w.location.hash.split('?')[1]||'');
 const counts={actualClicks:0,toolTabs:0,documentEntries:0,apiTabs:0,invalidRoutes:0,contractChecks:0,permissionChecks:0};
 const route=hash=>String(hash||'').replace(/^#/,'').split('?')[0];
 const snapshot=()=>({hash:w.location.hash,page:E('active.screen_id'),domPage:main().dataset.page,title:main().querySelector('h1')?.textContent||'',tool:E('SenlyCapabilityV4.state().selected.tool'),documentApi:q('[data-dev7-form="api-check"] [name="apiId"]')?.value||null,back:q('main .nav7-back')?.hash||null,error:!!q('[data-dev7-unavailable],[data-cap4-route-error]')});
 const waitFor=async(predicate,label)=>{const end=Date.now()+2500;while(Date.now()<end){if(predicate())return;await sleep(10);}throw new Error('Timed out waiting for '+label+' '+JSON.stringify(snapshot()));};
 const click=async(node,label='DOM click')=>{
  assert.ok(node,label+' target exists');const requested=node.hash?route(node.hash):node.dataset.c4Target,previous=main().firstElementChild,changesRoute=node.hash?node.hash!==w.location.hash:requested&&requested!==E('active.screen_id');
  counts.actualClicks++;node.click();await sleep(0);
  if(requested)await waitFor(()=>main().dataset.page===E('active.screen_id')&&(!changesRoute||main().firstElementChild!==previous)&&(requested==='T05'?['T05','T13'].includes(E('active.screen_id')):E('active.screen_id')===requested),label);
 };
 const visit=async(hash)=>{await app.goto(hash);assert.equal(main().dataset.page,E('active.screen_id'));};
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'passed'});}catch(error){const item={name,status:'failed',message:error.message,state:snapshot()};results.push(item);failures.push(item);console.error('FAIL '+name+'\n'+error.message.slice(0,1400));}};
 const role=async who=>{const select=q('#workbench-view');assert.ok(select);select.value=who;select.dispatchEvent(new w.Event('change',{bubbles:true}));await waitFor(()=>E('SenlyBusinessV2.context().workbench')===who&&main().dataset.page===E('active.screen_id'),'switch role '+who);};
 const panel=title=>[...main().querySelectorAll('.panel')].find(node=>[...node.querySelectorAll('h2,h3')].some(h=>h.textContent.trim()===title));
 const submit=form=>{assert.ok(form);form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));};
 const tab=id=>[...main().querySelectorAll('.nav7-secondary a')].find(a=>route(a.hash)===id);
 const tools=read('SenlyCapabilityV4.tools()'),apis=read('SenlyDeveloperV7.apis()'),toolApis=apis.filter(api=>api.toolId),apiByTool=new Map(toolApis.map(api=>[api.toolId,api]));
 const original=read('({tools:SenlyCapabilityV4.tools(),apis:SenlyDeveloperV7.apis(),mcpTools:MCP_CAPABILITIES.Tools,openapi:OPENAPI_SEED,runs:SenlyBusinessV2.state().runs})');
 const contract=api=>read('SenlyDeveloperV7.apiContract('+JSON.stringify(api.id)+','+JSON.stringify(params().get('environment')||'测试环境')+')');
 const assertApiIdentity=api=>{assert.equal(params().getAll('api').length,1);assert.equal(params().get('api'),api.id);assert.equal(read('SenlyDeveloperV7.apis().find(a=>a.id==='+JSON.stringify(api.id)+')').toolId,api.toolId);assert.ok(main().textContent.includes(api.name));assert.ok(!q('[data-dev7-unavailable],[data-cap4-route-error]'));};
 const assertDocument=api=>{
  assert.ok(['T05','T13'].includes(E('active.screen_id')));assertApiIdentity(api);
  const form=q('[data-dev7-form="api-check"]');assert.ok(form,'a bound interface document must render, not the interface directory');assert.equal(form.elements.apiId.value,api.id);
  const c=contract(api),context=q('.dev7-context');assert.ok(context.textContent.includes(api.name));assert.ok(context.textContent.includes(c.method+' '+c.path));assert.ok(context.textContent.includes(api.version));
  assert.equal(c.api.toolId,api.toolId);assert.equal(c.method,api.method);assert.equal(c.path,api.path);assert.equal(c.p,null);assert.deepEqual(JSON.parse(form.elements.body.value),c.body);
  assert.deepEqual(JSON.parse(panel('请求示例').querySelector('pre').textContent),c.body);assert.deepEqual(JSON.parse(panel('响应示例').querySelector('pre').textContent),c.response);
  const rows=[...panel('请求结构').querySelectorAll('tbody tr')];assert.equal(rows.length,c.inputFields.length);
  for(const field of c.inputFields){const cells=rows.find(row=>row.querySelector('code')?.textContent===field.name)?.querySelectorAll('td');assert.ok(cells,field.name);assert.equal(cells[1].textContent,field.type);assert.equal(cells[2].textContent,field.required?'是':'否');assert.ok(Object.hasOwn(c.body,field.name));}
  assert.ok(!Object.hasOwn(c.body,'agent_id'));assert.equal(form.elements.environment.value,params().get('environment')||'测试环境');
  assert.ok(main().textContent.includes(api.scope));assert.equal(main().querySelector('[data-dev7-form="api-filter"]'),null);
  return c;
 };
 const assertBack=source=>{const backs=main().querySelectorAll('.nav7-back');assert.equal(backs.length,1);assert.equal(backs[0].hash,source);assert.equal(E('SenlyNavigationV7.safeReturn()'),source);return backs[0];};
 const returnTo=async source=>{await click(assertBack(source),'return to original tool');assert.equal(w.location.hash,source);assert.equal(main().dataset.page,route(source));};
 const explicitError=async hash=>{const before=E('SenlyCapabilityV4.state().selected.tool');await visit(hash);counts.invalidRoutes++;assert.ok(q('[data-dev7-unavailable],[data-cap4-route-error]'),'explicit invalid identity must show unavailable');assert.equal(q('#dev7-tool-editor'),null);assert.equal(q('[data-dev7-form="api-check"]'),null);assert.equal(q('[data-dev7-form="api-filter"]'),null);assert.equal(q('[data-dev7-action="grant-request"]'),null);assert.equal(E('SenlyCapabilityV4.state().selected.tool'),before);};

 await role('developer');
 await test('控制路径：目录到查询经营指标的直接接口文档绑定正确工具',async()=>{
  await visit('H01');await click(d.querySelector('aside a[href="#T01"]'),'developer tools menu');
  await click(q('[data-c4-id="TOOL-METRICS"][data-c4-target="T02"]'),'metrics tool');
  const source=w.location.hash;await click(tab('T13'),'metrics direct document');assertDocument(apiByTool.get('TOOL-METRICS'));assertBack(source);evidence.push({scenario:'direct metrics document',...snapshot()});await returnTo(source);
 });
 for(const toolId of ['TOOL-METRICS','TOOL-INVENTORY'])await test(toolId+' REST调试页头文档必须打开同一接口',async()=>{
  await visit('T02?tool='+toolId);await click(tab('T06'),'REST tab');const source=w.location.hash;
  const entry=[...main().querySelectorAll('.page-head a')].find(a=>a.textContent.trim()==='接口文档');assert.ok(entry);const raw=entry.hash;await click(entry,'REST header document');evidence.push({scenario:'REST header document',toolId,clicked:raw,...snapshot()});assertDocument(apiByTool.get(toolId));await returnTo(source);
 });
 await test('显式空tool不会继承上次工具并开放编辑',async()=>{await visit('T02?tool=TOOL-METRICS');await explicitError('T02?tool=');});
 for(const id of ['T05','T10'])await test(id+'未知tool别名不能降为全接口目录',()=>explicitError(id+'?tool=UNKNOWN-TOOL'));
 await test('显式空与未知API均显示不可用',async()=>{await explicitError('T13?api=');await explicitError('T13?api=UNKNOWN-API');});
 await test('tool和api的绑定冲突被拒绝',()=>explicitError('T13?api=API-TOOL-TOOL-METRICS&tool=TOOL-INVENTORY'));
 await test('授权申请沿用当前明确选择的生产环境',async()=>{
  await visit('T13?api=API-TOOL-TOOL-METRICS');await click(tab('T14'),'API grant tab');
  const form=q('[data-dev7-form="grant-filter"]');form.elements.environment.value='生产环境';submit(form);await waitFor(()=>params().get('environment')==='生产环境'&&q('[data-dev7-form="grant-filter"]')!==form,'grant filter');
  await click(q('[data-dev7-action="grant-request"]'),'request selected environment');const request=q('dialog [data-dev7-form="grant-request"]');assert.ok(request);assert.equal(request.elements.apiId.value,'API-TOOL-TOOL-METRICS');evidence.push({scenario:'grant environment',url:w.location.hash,expected:'生产环境',actual:request.elements.environment.value});assert.equal(request.elements.environment.value,'生产环境');q('dialog').close();
 });
 await test('技术接口请求体的仓库ID大小写不会被品牌文字替换',async()=>{
  await visit('T13?api=API-TOOL-TOOL-GIT-DIFF');const api=apiByTool.get('TOOL-GIT-DIFF'),expected=contract(api).body,actual=JSON.parse(q('[data-dev7-form="api-check"] [name="body"]').value);evidence.push({scenario:'literal repository request identity',expected,actual});assert.deepEqual(actual,expected);
 });
 await test('技术接口Scope中的test:read完整保留',async()=>{
  await visit('T13?api=API-TOOL-TOOL-API-CONTRACT');const api=apiByTool.get('TOOL-API-CONTRACT'),actual=panel('鉴权与配额').textContent;evidence.push({scenario:'literal API scope',expected:api.scope,actual});assert.ok(actual.includes(api.scope));
 });

 if(!baseline){
  await test('15工具与8工具接口沿用v9原数据和已发布契约',async()=>{
   assert.equal(tools.length,15);assert.equal(toolApis.length,8);assert.equal(new Set(tools.map(t=>t.id)).size,15);for(const api of toolApis){assert.equal(api.id,'API-TOOL-'+api.toolId);assert.ok(tools.some(t=>t.id===api.toolId));}
   const frozen=await require(path.join(revisionRoot,'baseline-evidence/v9/runtime/tests/dom-harness.cjs')).createApp();try{const previous=JSON.parse(JSON.stringify(frozen.evaluate('({tools:SenlyCapabilityV4.tools(),apis:SenlyDeveloperV7.apis(),mcpTools:MCP_CAPABILITIES.Tools,openapi:OPENAPI_SEED})')));for(const key of ['tools','apis','mcpTools','openapi'])assert.deepEqual(original[key],previous[key],key);}finally{frozen.w.close();}
  });
  for(const tool of tools)await test(tool.id+'目录筛选、全部工具栏目与每个文档入口保持对象并可返回',async()=>{
   await visit('T01');const filter=q('[data-c4-filter="tool"]');filter.elements.query.value=tool.id;filter.elements.category.value=tool.category;filter.elements.status.value=tool.status;submit(filter);
   const rows=[...main().querySelectorAll('.cap4-table tbody tr')];assert.equal(rows.length,1);assert.ok(rows[0].textContent.includes(tool.id));const source=w.location.hash;
   await click(q('[data-c4-id="'+tool.id+'"][data-c4-target="T02"]'),'filtered tool entry');
   assert.equal(params().get('tool'),tool.id);assert.equal(q('[data-dev7-tool]').dataset.dev7Tool,tool.id);assert.ok(q('.dev7-context').textContent.includes(tool.name));const schema=JSON.parse(q('#dev7-tool-editor textarea').value);
   const expectedTabs=['T02','T03','T04',...(['TOOL-METRICS','TOOL-INVENTORY'].includes(tool.id)?['T06']:[]),...(original.mcpTools.some(t=>t.name===tool.operation)?['T09']:[])];
   assert.deepEqual([...main().querySelectorAll('.nav7-secondary a')].map(a=>route(a.hash)).filter(id=>id!=='T13'),expectedTabs);
   for(const id of expectedTabs){
    await click(tab(id),'tool tab '+id);counts.toolTabs++;assert.equal(params().getAll('tool').length,1);assert.equal(params().get('tool'),tool.id);assert.equal(E('SenlyCapabilityV4.state().selected.tool'),tool.id);assert.equal(q('[data-dev7-unavailable],[data-cap4-route-error]'),null);
    if(['T02','T03','T04'].includes(id))assert.ok(main().textContent.includes(tool.name));
    if(id==='T02')assert.deepEqual(JSON.parse(q('#dev7-tool-editor textarea').value),schema);
    if(id==='T06'){assert.equal(q('#api-operation').value,tool.id==='TOOL-METRICS'?'metrics':'inventory');assert.equal(q('#api-method').value,tool.id==='TOOL-METRICS'?'GET':'POST');const payload=JSON.parse(q('#api-request-editor textarea').value);assert.ok(payload.store_id);assert.ok(Object.hasOwn(payload,tool.id==='TOOL-METRICS'?'report_date':'product_id'));}
    if(id==='T09'){assert.equal(q('#mcp-tool').value,tool.operation);assert.deepEqual(JSON.parse(q('#mcp-schema').textContent),original.mcpTools.find(t=>t.name===tool.operation).schema);}
    const docs=()=>[...main().querySelectorAll('a[href]')].filter(a=>['T05','T13'].includes(route(a.hash))&&/文档/.test(a.textContent));const entries=docs().length,api=apiByTool.get(tool.id);
    if(!api){assert.equal(entries,0);continue;}assert.ok(entries>=1);
    for(let index=0;index<entries;index++){
     const origin=w.location.hash;await click(docs()[index],'document entry '+tool.id+' '+id+' '+index);counts.documentEntries++;const c=assertDocument(api);assert.deepEqual(c.inputFields.map(f=>f.name).sort(),Object.keys(schema.properties).sort());assert.deepEqual(c.inputFields.filter(f=>f.required).map(f=>f.name).sort(),[...schema.required].sort());for(const f of c.inputFields)assert.equal(f.type,schema.properties[f.name].type);await returnTo(origin);
    }
   }
   const back=q('main .nav7-back');assert.ok(back);assert.equal(back.hash,source);await click(back,'filtered tool directory');assert.equal(w.location.hash,source);
   const restored=q('[data-c4-filter="tool"]');assert.equal(restored.elements.query.value,tool.id);assert.equal(restored.elements.category.value,tool.category);assert.equal(restored.elements.status.value,tool.status);assert.equal(main().querySelectorAll('.cap4-table tbody tr').length,1);
  });
  for(const api of toolApis)await test(api.id+'文档、环境、授权与版本切换保留原工具并导出同一契约',async()=>{
   await visit('T04?tool='+api.toolId);const source=w.location.hash;await click(tab('T13'),'API lifecycle entry');const c=assertDocument(api);
   const form=q('[data-dev7-form="api-check"]');submit(form);counts.contractChecks++;assert.ok(q('.dev7-alert.success'));assert.equal(read('saved.developerV7.contracts['+JSON.stringify(api.id)+'].details.api'),api.id);
   const bad=structuredClone(c.body),required=c.inputFields.find(f=>f.required);assert.ok(required);delete bad[required.name];q('[data-dev7-form="api-check"] textarea').value=JSON.stringify(bad);submit(q('[data-dev7-form="api-check"]'));counts.contractChecks++;assert.equal(q('.dev7-alert.success'),null);const rejection=read('saved.developerV7.contracts['+JSON.stringify(api.id)+']');assert.equal(rejection.ok,false);assert.ok(rejection.details.includes(required.name+'为必填字段'));assert.ok(panel('请求契约检查').querySelector('pre').textContent.includes(required.name));
   for(const env of ['测试环境','生产环境']){
    await click(tab('T14'),'API access tab');const filter=q('[data-dev7-form="grant-filter"]');filter.elements.environment.value=env;submit(filter);await waitFor(()=>params().get('environment')===env&&q('[data-dev7-form="grant-filter"]')!==filter,'API environment filter');assert.equal(params().get('api'),api.id);assertBack(source);
    await click(q('[data-dev7-action="grant-request"]'),'API request dialog');const request=q('dialog [data-dev7-form="grant-request"]');assert.equal(request.elements.apiId.value,api.id);assert.equal(request.elements.environment.value,env);q('dialog').close();
    for(const id of ['T12','T13','T10','T14']){
     await click(tab(id),'API tab '+id);counts.apiTabs++;assertApiIdentity(api);assert.equal(params().get('environment'),env);assertBack(source);
     if(id==='T12'){assert.ok(main().textContent.includes(api.method));assert.ok(main().textContent.includes(api.path));assert.ok(main().textContent.includes(api.scope));}
     if(id==='T13')assertDocument(api);
     if(id==='T10'){const row=panel('版本记录').querySelector('tbody tr');assert.ok(row.textContent.includes(api.version));assert.ok(row.textContent.includes(api.owner));assert.ok(!row.textContent.includes('API-AGENT-'));}
     if(id==='T14'){assert.equal(q('[data-dev7-form="grant-filter"] [name="environment"]').value,env);assert.equal(main().querySelector('[data-dev7-action="grant-review"]'),null);}
    }
   }
   await click(tab('T13'),'document export');E('window.__toolsRoutingDownloads=[];window.__toolsRoutingOriginalDownload=SenlyStudio.download;SenlyStudio.download=(name,body,type)=>window.__toolsRoutingDownloads.push({name,body,type})');
   try{await click(q('[data-dev7-action="api-export"]'),'export fixed API');const files=read('window.__toolsRoutingDownloads');assert.equal(files.length,1);assert.equal(files[0].name,api.id+'-openapi.json');const spec=JSON.parse(files[0].body);assert.equal(spec['x-senly-api-id'],api.id);assert.equal(spec.info.title,api.name);assert.equal(spec.info.version,api.version);assert.deepEqual(Object.keys(spec.paths),[api.path]);assert.deepEqual(Object.keys(spec.paths[api.path]),[api.method.toLowerCase()]);const op=spec.paths[api.path][api.method.toLowerCase()];if(api.method==='GET'){for(const f of c.inputFields){const p=op.parameters.find(p=>p.name===f.name);assert.ok(p);assert.equal(p.in,api.path.includes('{'+f.name+'}')?'path':'query');assert.equal(p.schema.type,f.type);}}else{assert.deepEqual(op.requestBody.content['application/json'].example,c.body);assert.deepEqual(op.requestBody.content['application/json'].schema,c.schema);}assert.deepEqual(op.responses['200'].content['application/json'].example,c.response);}
   finally{E('SenlyStudio.download=window.__toolsRoutingOriginalDownload');}
   await returnTo(source);assert.equal(params().get('tool'),api.toolId);
  });
  await test('REST工具的旧文档和版本深链解析为唯一绑定API',async()=>{for(const api of toolApis)for(const id of ['T05','T10']){await visit(id+'?tool='+api.toolId+'&return='+encodeURIComponent('#T03?tool='+api.toolId));assertApiIdentity(api);assert.equal(params().has('tool'),false);if(id==='T05')assertDocument(api);else assert.ok(panel('版本记录').textContent.includes(api.version));assertBack('#T03?tool='+api.toolId);}});
  await test('7个非REST工具不借用其他工具接口',async()=>{for(const tool of tools.filter(t=>!apiByTool.has(t.id)))for(const id of ['T05','T10'])await explicitError(id+'?tool='+tool.id);});
  await test('全部工具对象页拒绝空和未知tool且不修改上次选择',async()=>{await visit('T02?tool=TOOL-NOTIFY');for(const id of ['T02','T03','T04','T06','T09'])for(const value of ['','UNKNOWN-TOOL'])await explicitError(id+'?tool='+value);});
  await test('全部接口对象页拒绝空和未知api',async()=>{for(const id of ['T12','T13','T14','T05','T10'])for(const value of ['','UNKNOWN-API'])await explicitError(id+'?api='+value);});
  await test('旧文档和版本别名拒绝空tool',async()=>{for(const id of ['T05','T10'])await explicitError(id+'?tool=');});
  await test('未登记REST或MCP能力不可执行错工具',async()=>{for(const [id,tool]of [['T06','TOOL-REPLENISH'],['T09','TOOL-NOTIFY'],['T06','TOOL-GIT-DIFF'],['T09','TOOL-GIT-DIFF']]){await visit(id+'?tool='+tool);counts.invalidRoutes++;assert.ok(q('[data-dev7-unavailable],[data-cap4-route-error]'));assert.equal(q('#api-request-editor,#mcp-request-editor'),null);assert.equal(params().get('tool'),tool);}});
  await test('REST查询保持工具绑定且未授权身份返回403',async()=>{for(const id of ['TOOL-METRICS','TOOL-INVENTORY']){await visit('T06?tool='+id);q('#api-request-form [name="credential"]').value='未授权身份';await click(q('[data-action="api-send"]'),'unauthorized REST request');assert.ok(q('#api-response').textContent.includes('403'));assert.ok(q('#api-response').textContent.includes('当前身份没有资源权限'));assert.equal(params().get('tool'),id);counts.permissionChecks++;}});
  await test('开发申请只产生当前工具API的待审批记录并禁止自批',async()=>{
   await visit('T13?api=API-TOOL-TOOL-METRICS');const source='#T03?tool=TOOL-METRICS';await visit('T14?api=API-TOOL-TOOL-METRICS&environment='+encodeURIComponent('生产环境')+'&return='+encodeURIComponent(source));
   const before=read('SenlyDeveloperV7.grants("api")');await click(q('[data-dev7-action="grant-request"]'),'submit scoped access');const form=q('dialog [data-dev7-form="grant-request"]');assert.equal(form.elements.apiId.value,'API-TOOL-TOOL-METRICS');assert.equal(form.elements.environment.value,'生产环境');form.elements.consumer.value='ERP Metrics Reader v10';form.elements.reason.value='按授权门店读取固定经营指标，核对接口路由和最小只读范围';form.elements.expiresAt.value=new Date(Date.now()+30*86400000).toISOString().slice(0,10);submit(form);
   await waitFor(()=>params().has('grant')&&main().textContent.includes(params().get('grant'))&&!q('dialog[open]'),'created grant route');const id=params().get('grant'),record=read('SenlyDeveloperV7.grants("api").find(g=>g.id==='+JSON.stringify(id)+')');assert.equal(record.apiId,'API-TOOL-TOOL-METRICS');assert.equal(record.environment,'生产环境');assert.equal(record.scope,'metrics:read');assert.equal(record.status,'待审批');assert.equal(record.credentialRef,null);assert.equal(read('SenlyDeveloperV7.grants("api").length'),before.length+1);assert.equal(q('[data-dev7-action="grant-review"],[data-dev7-action="grant-revoke"]'),null);assert.equal(E('SenlyDeveloperV7.decideAccess("api",'+JSON.stringify(id)+',"approve","自行审批").ok'),false);assert.deepEqual(read('SenlyDeveloperV7.grants("api").find(g=>g.id==='+JSON.stringify(id)+')'),record);for(const old of before)assert.deepEqual(read('SenlyDeveloperV7.grants("api").find(g=>g.id==='+JSON.stringify(old.id)+')'),old);assertBack(source);counts.permissionChecks+=2;
  });
  await test('角色切换退出工具工作区且业务岗位不能申请工具接口授权',async()=>{
   await visit('T03?tool=TOOL-METRICS');await role('employee');await waitFor(()=>E('active.screen_id')==='H01','business home after role switch');assert.equal(q('aside a[href="#T01"]'),null);assert.equal(q('aside a[href="#T11"]'),null);assert.equal(E('SenlyNavigationV7.discoverable("T13","employee")'),false);const before=read('SenlyDeveloperV7.grants("api")');assert.equal(E('SenlyDeveloperV7.requestAccess("api",{apiId:"API-TOOL-TOOL-METRICS",projectId:"daily-report",environment:"生产环境",consumer:"Employee",rpm:60,dailyBudget:100,expiresAt:"2026-12-31",reason:"test"}).ok'),false);assert.deepEqual(read('SenlyDeveloperV7.grants("api")'),before);counts.permissionChecks++;await role('developer');
  });
  await test('外部和开发岗位无权限的return不成为可点击返回目标',async()=>{for(const source of ['https://outside.example/','#G01','#Y22']){await visit('T13?api=API-TOOL-TOOL-METRICS&return='+encodeURIComponent(source));assertDocument(apiByTool.get('TOOL-METRICS'));assert.equal(E('SenlyNavigationV7.safeReturn()'),null);assert.equal(q('main .nav7-back').hash,'#T11');counts.permissionChecks++;}});
  await test('契约检查、返回与授权申请不改写原工具/API/已发布Schema和业务Run',()=>{assert.deepEqual(read('({tools:SenlyCapabilityV4.tools(),apis:SenlyDeveloperV7.apis(),mcpTools:MCP_CAPABILITIES.Tools,openapi:OPENAPI_SEED,runs:SenlyBusinessV2.state().runs})'),original);});
 }
 await test('专项全部DOM交互没有脚本错误',()=>assert.deepEqual(app.errors,[]));
 const report={mode:baseline?'frozen-v9-reproduction':'v10-verification',status:failures.length?'failed':'passed',target:targetRoot,passed:results.length-failures.length,failed:failures.length,counts,fixedContractSha256:sha(Object.fromEntries(['tools','apis','mcpTools','openapi'].map(key=>[key,original[key]]))),runtimeSnapshotBeforeSha256:sha(original.runs),evidence,results,errors:app.errors,limitations:'Node/VM/jsdom actual DOM interactions and state assertions only; no browser, screenshots, live service calls or visual validation.'};
 const out=path.join(__dirname,baseline?'tools-routing-v10-baseline-v9.json':'tools-routing-v10-results.json');fs.writeFileSync(out,JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({report:out,passed:report.passed,failed:report.failed,counts}));w.close();if(failures.length)process.exitCode=1;
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
