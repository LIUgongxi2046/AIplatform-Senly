const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path');
const {createApp}=require('./dom-harness.cjs');
const results=[];
async function check(name,fn){try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.message});throw error;}}
const plain=value=>JSON.parse(JSON.stringify(value));
(async()=>{
 const a=await createApp(),{evaluate:e,w}=a;
 const tick=()=>new Promise(resolve=>setTimeout(resolve,2));
 const open=async(project,route='D02')=>{e(`SenlyDevV4.openProject(${JSON.stringify(project)},${JSON.stringify(route)})`);await a.goto(route);};
 const submit=name=>w.document.querySelector(`[data-dev-form="${name}"]`).dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
 const change=(node,value)=>{node.value=value;node.dispatchEvent(new w.Event('change',{bubbles:true}));};
 e("SenlyBusinessV2.state().context.workbench='developer'");
 const baseline=e('JSON.stringify({graph:WorkflowStudio.state().graph,runs:WorkflowStudio.state().runs,versions:WorkflowStudio.state().versions})');
 await check('Opening the existing daily workflow preserves its graph and historical evidence',async()=>{
  await open('daily-report','F02');
  assert.equal(e('JSON.stringify({graph:WorkflowStudio.state().graph,runs:WorkflowStudio.state().runs,versions:WorkflowStudio.state().versions})'),baseline);
  assert.equal(w.document.querySelector('#wf-project-input'),null);
 });
 await check('A fresh inventory workflow uses its project tools, Skill, model and inputs',async()=>{
  await open('inventory','F02');
  const data=e("({project:SenlyDevV4.project(),workflow:WorkflowStudio.state(),validation:WorkflowContracts.validate(WorkflowStudio.state().graph,WorkflowStudio.variables())})");
  assert.equal(data.workflow.settings.developerBinding.projectId,'inventory');
  assert.equal(data.workflow.graph.nodes.find(n=>n.id==='metrics').properties.config.工具,data.project.tools[0].name);
  assert.equal(data.workflow.graph.nodes.find(n=>n.id==='summary').properties.config.Skills,data.project.skill.slug);
  assert.equal(data.workflow.graph.nodes.find(n=>n.id==='summary').properties.config.模型,data.project.config.model);
  assert.equal(data.validation.valid,true,data.validation.errors.join('; '));
  const input=JSON.parse(w.document.querySelector('#wf-project-input').value);
  for(const [key,value] of Object.entries(plain(data.project.sample)))assert.deepEqual(input[key],value);
  assert.equal(input.request,data.project.prompt.variables.request);
 });
 await check('Switching from a project configuration to release/version menus cannot retain the prior project',async()=>{
  e("WorkflowStudio.state().versions.push({id:'INVENTORY-ONLY',name:'独立草稿',graph:structuredClone(WorkflowStudio.state().graph)})");
  await open('pharmacy','D02');await a.goto('D04');
  const manifest=e('SenlyRelease.manifest()');
  assert.equal(manifest.app.name,e('SenlyDevV4.project().name'));
  assert.equal(manifest.workflow.workflow.settings.developerProject.id,'pharmacy');
  assert.equal(manifest.workflow.app.name,e('SenlyDevV4.project().name'));
  await a.goto('F06');assert.equal(e("WorkflowStudio.state().versions.some(v=>v.id==='INVENTORY-ONLY')"),false);
  await open('inventory','F06');assert.equal(e("WorkflowStudio.state().versions.some(v=>v.id==='INVENTORY-ONLY')"),true);
 });
 await check('Saving a project strategy updates its bound node without resetting manual graph work',async()=>{
  await open('inventory','F02');
  e("WorkflowStudio.editor.graph.updateText('human','采购主管复核');WorkflowStudio.editor.graph.addNode({id:'manual-check',type:'rect',x:370,y:440,text:'手工补充检查',properties:{kind:'template-transform',config:{模板:'确认业务范围',变量:'request={{start.request}}'}}});WorkflowStudio.editor.graph.addEdge({id:'manual-in',type:'polyline',sourceNodeId:'input',targetNodeId:'manual-check'});WorkflowStudio.editor.graph.addEdge({id:'manual-out',type:'polyline',sourceNodeId:'manual-check',targetNodeId:'summary'});WorkflowStudio.capture()");
  const otherBefore=e("JSON.stringify(saved.workflowDocuments['药师资料助手'])");
  await a.goto('D02');w.document.querySelector('[data-dev-form="config"] [name="temperature"]').value='0.7';submit('config');
  assert.equal(e("WorkflowStudio.state().graph.nodes.find(n=>n.id==='summary').properties.config.温度"),'0.7');
  assert.equal(e("WorkflowStudio.state().graph.nodes.find(n=>n.id==='human').text"),'采购主管复核');
  assert.equal(e("WorkflowStudio.state().graph.nodes.some(n=>n.id==='manual-check')"),true);
  assert.equal(e("WorkflowStudio.state().graph.edges.some(n=>n.id==='manual-out')"),true);
  assert.equal(e("JSON.stringify(saved.workflowDocuments['药师资料助手'])"),otherBefore);
  const graph=e('JSON.stringify(WorkflowStudio.state().graph)');
  e('SenlyDevV4.contracts.bindWorkflow();SenlyDevV4.contracts.bindWorkflow()');
  assert.equal(e('JSON.stringify(WorkflowStudio.state().graph)'),graph);
 });
 await check('F02 submits the edited project JSON and rejects malformed input without creating a run',async()=>{
  await open('inventory','F02');const input=w.document.querySelector('#wf-project-input');
  const body=JSON.parse(input.value);body.request='核查华南三店药品库存与在途';body.available=27;input.value=JSON.stringify(body);
  e('WorkflowStudio.run()');
  assert.deepEqual(plain(e('WorkflowStudio.state().runs[0].input')),body);
  assert.equal(e('WorkflowStudio.state().runs[0].documentId'),e('WorkflowStudio.state().documentId'));
  const source=e("WorkflowStudio.state().runs[0].records.find(record=>record.node==='metrics')");
  assert.equal(source.status,'等待执行服务');assert.equal(source.output.project_id,'inventory');
  assert.equal(source.output.configuration.工具,e('SenlyDevV4.project().tools[0].name'));
  assert.ok(!Object.hasOwn(source.output,'sales'));assert.ok(!JSON.stringify(source.output).includes('ERP-REPORT-v1.6'));
  const count=e('WorkflowStudio.state().runs.length');
  for(const value of ['{bad','null','[]','"text"']){input.value=value;e('WorkflowStudio.run()');assert.equal(e('WorkflowStudio.state().runs.length'),count);assert.ok(w.document.querySelector('#wf-debug-output .error-message'));}
 });
 await check('Node continuation uses the credential fixed at run creation after an environment edit',async()=>{
  await open('daily-report','D03');const run=e("SenlyDevV4.contracts.debugRun({input:SenlyDevV4.project().sample,breakpoint:'scope',mode:'contract'}).run");
  const snapshot=JSON.stringify(plain(run.snapshot));assert.equal(run.status,'paused');
  await a.goto('D09');w.document.querySelector('[data-dev-form="environment"] [name="credential"]').value='NEXT-ERP-READ';submit('environment');
  await a.goto('D03');const resumed=e(`SenlyDevV4.contracts.resumeRun(${JSON.stringify(run.id)}).run`);
  assert.equal(resumed.nodes.find(n=>n.id==='scope').output.credential_ref,'TEST-ERP-READ');
  assert.equal(JSON.stringify(plain(resumed.snapshot)),snapshot);
  assert.equal(resumed.status,'completed');
  assert.equal(e('SenlyDevV4.project().environments[1].credential'),'NEXT-ERP-READ');
 });
 await check('Sessions and retry parents from another project are rejected atomically',async()=>{
  await open('pharmacy','D03');const before=e('SenlyDevV4.project().runs.length'),sessions=e('SenlyDevV4.project().sessions.length');
  assert.equal(e("SenlyDevV4.contracts.debugRun({input:SenlyDevV4.project().sample,sessionId:SenlyDevV4.project('daily-report').sessions[0].id}).ok"),false);
  assert.equal(e("SenlyDevV4.contracts.debugRun({input:SenlyDevV4.project().sample,parentRun:SenlyDevV4.project('daily-report').runs[0].id}).ok"),false);
  assert.equal(e('SenlyDevV4.project().runs.length'),before);assert.equal(e('SenlyDevV4.project().sessions.length'),sessions);
 });
 await check('Switching projects saves the editor to its original owner and preserves the other project',async()=>{
  await open('reconciliation','D10');const inventoryBefore=e("SenlyDevV4.project('inventory').codeFiles['agent.py']"),revision=e('SenlyDevV4.project().revision');
  w.document.querySelector('#dev4-code-editor textarea').value+='\n# reconciliation-only change\n';
  change(w.document.querySelector('[data-dev-select="project"]'),'inventory');await tick();
  assert.ok(e("SenlyDevV4.project('reconciliation').codeFiles['agent.py']").includes('reconciliation-only change'));
  assert.equal(e("SenlyDevV4.project('reconciliation').revision"),revision+1);
  assert.equal(e("SenlyDevV4.project('inventory').codeFiles['agent.py']"),inventoryBefore);
  w.document.querySelector('#dev4-code-editor textarea').value+='\n# inventory-only change\n';
  await a.goto('D08');assert.ok(e("SenlyDevV4.project('inventory').codeFiles['agent.py']").includes('inventory-only change'));
  assert.ok(!e("SenlyDevV4.project('reconciliation').codeFiles['agent.py']").includes('inventory-only change'));
 });
 await check('Debug input and environment selections return with their project instead of leaking across projects',async()=>{
  await open('pharmacy','D03');const input=w.document.querySelector('[data-dev-form="debug"] [name="input"]');input.value=JSON.stringify({...e('SenlyDevV4.project().sample'),request_note:'药师项目输入草稿'});input.dispatchEvent(new w.Event('input',{bubbles:true}));
  await a.goto('D09');w.document.querySelector('[data-dev-action="environment"][data-value="生产环境"]').click();
  await open('inventory','D09');assert.equal(e('SenlyDevV4.inspect().environment'),'测试环境');
  await open('pharmacy','D03');assert.equal(e('SenlyDevV4.inspect().environment'),'生产环境');
  assert.ok(w.document.querySelector('[data-dev-form="debug"] [name="input"]').value.includes('药师项目输入草稿'));
  assert.equal(e('SenlyDevV4.inspect().debug.scenario'),'normal');
 });
 await check('Restoring a different Skill also restores usable sample input without rewriting historical versions',async()=>{
  await open('daily-report','D02');const versions=e('JSON.stringify(SenlyDevV4.project().versions)'),version=e('SenlyDevV4.project().versions[0].id');
  w.document.querySelector('[data-dev-action="dependencies"]').click();const form=w.document.querySelector('[data-dev-form="dependencies"]');form.elements.skill.value='replenishment-review';submit('dependencies');
  assert.equal(e('SenlyDevV4.project().skill.slug'),'replenishment-review');e(`SenlyDevV4.contracts.restoreVersion(${JSON.stringify(version)})`);
  assert.equal(e('JSON.stringify(SenlyDevV4.project().versions)'),versions);
  assert.equal(e('SenlyDevV4.contracts.debugRun({input:SenlyDevV4.project().sample}).run.status'),'completed');
 });
 await check('Created project code manifest, API endpoint and release context use the new project ID',async()=>{
  const result=e("SenlyDevV4.contracts.createProject({name:'华南业务联调项目',template:'daily-report',type:'工作流'})");assert.equal(result.ok,true);
  await open(result.id,'D08');const project=e('SenlyDevV4.project()');
  assert.equal(JSON.parse(project.codeFiles['agent.json']).name,result.id);
  assert.ok(project.environments.every(env=>env.endpoint.includes('/agents/'+result.id+'/runs')));
  assert.equal(JSON.parse(w.document.querySelector('[data-dev-form="request"] [name="body"]').value).agent_id,result.id);
  e('SenlyDevV4.contracts.runEvaluation()');await a.goto('D04');
  assert.equal(e('SenlyRelease.manifest().workflow.workflow.settings.developerProject.id'),result.id);
  assert.equal(e('SenlyRelease.submit().ok'),false);
 });
 await check('The Agent detail development link selects that project and rejects unavailable project IDs',async()=>{
  await a.goto('A02?agent=inventory');w.document.querySelector('[data-product-action="agent-tab"][data-value="integration"]').click();
  const entry=[...w.document.querySelectorAll('a')].find(link=>link.textContent==='应用开发 →');assert.ok(entry.getAttribute('href').includes('project=inventory'));
  entry.click();await new Promise(resolve=>setTimeout(resolve,10));assert.equal(e('SenlyDevV4.project().id'),'inventory');
  assert.equal(e('WorkflowStudio.state().settings.developerProject.id'),'inventory');
  assert.ok(w.document.querySelector('.dev4-context').textContent.includes('库存异常助手'));
  await a.goto('D02?project=does-not-exist');assert.equal(e('SenlyDevV4.project().id'),'inventory');
  assert.ok(w.document.querySelector('#content').textContent.includes('开发项目不可用'));
  assert.equal(w.document.querySelector('[data-dev-form="config"]'),null);
  assert.equal(w.document.querySelector('.dev4-context'),null);
 });
 await check('All twelve seeded project workflows remain structurally valid with independent project identities',async()=>{
  const projects=e("SenlyDevV4.projects().filter(project=>project.source==='existing').map(project=>({id:project.id,name:project.name}))"),ids=new Set();
  for(const project of projects){await open(project.id,'F02');const value=e('({id:WorkflowStudio.state().documentId,project:WorkflowStudio.state().settings.developerProject.id,result:WorkflowContracts.validate(WorkflowStudio.state().graph,WorkflowStudio.variables())})');assert.equal(value.project,project.id);assert.equal(value.result.valid,true,project.id+': '+value.result.errors.join('; '));ids.add(value.id);}
  assert.equal(ids.size,projects.length);
 });
 await check('Unbound manually edited workflow graph is never replaced when entering the matching project',async()=>{
  await open('staff-training','F02');e("WorkflowStudio.state().settings.developerBinding=null;WorkflowStudio.state().graph.nodes.find(n=>n.id==='human').text='保留自定义培训复核';WorkflowStudio.state().notes.push('人工编排记录')");
  const before=e('JSON.stringify(WorkflowStudio.state().graph)');e('SenlyDevV4.contracts.bindWorkflow()');assert.equal(e('JSON.stringify(WorkflowStudio.state().graph)'),before);
 });
 await check('No DOM runtime errors occurred',()=>assert.deepEqual(a.errors,[]));
 const report={at:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,scope:'Node/jsdom project selection, editor ownership, frozen run context and workflow bindings',notRun:['real browser layout','external model/tool execution','Python runtime','production deployment'],results};
 fs.writeFileSync(path.join(a.root,'tests/developer-v5-results.json'),JSON.stringify(report,null,2));
 console.log(JSON.stringify({passed:report.passed,failed:report.failed},null,2));a.dom.window.close();
})().catch(error=>{console.error(error.stack);console.error(results);process.exitCode=1;});
