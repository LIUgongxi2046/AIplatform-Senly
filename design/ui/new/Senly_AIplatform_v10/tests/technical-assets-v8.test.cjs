'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createApp}=require('./dom-harness.cjs');
const {sameDestination,queryWithSource}=require('./route-targets-v9.cjs');
(async()=>{
  const app=await createApp(),d=app.w.document,w=app.w,results=[];
  const E=app.evaluate,J=code=>JSON.parse(E('JSON.stringify('+code+')')),wait=()=>new Promise(r=>setTimeout(r,8)),sha=text=>crypto.createHash('sha256').update(text).digest('hex');
  const q=selector=>{const el=queryWithSource(d,selector);assert(el,'Missing '+selector);return el;};
  const click=async selector=>{q(selector).click();await wait();};
  const submit=async selector=>{const f=q(selector);assert(f.checkValidity(),'Invalid form '+selector);f.requestSubmit();await wait();};
  const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.message});console.error(name,error.stack);}};
  const ids=['code-review','api-integration','release-triage'],slugs=['code-change-review','api-contract-check','release-incident-triage'],toolIds=['TOOL-GIT-DIFF','TOOL-API-CONTRACT','TOOL-RELEASE-TRACE'];
  const original={calls:E('JSON.stringify(SenlyBusinessV2.allCalls())'),ledger:E('JSON.stringify(SenlyPeopleV4.ledger())'),cases:E('JSON.stringify(SenlyBusinessV2.state().cases)'),oldSkills:E("JSON.stringify(SenlyProductV3.skills().filter(s=>s.category!=='技术研发'))")};
  try{
    await test('three technical agents are appended while the original nine identities and order remain intact',()=>{
      const all=J('SenlyProductV3.agents()');assert.equal(all.length,12);assert.deepEqual(all.filter(a=>a.technical).map(a=>a.id),ids);assert.equal(new Set(all.map(a=>a.id)).size,12);assert(all.slice(0,9).every(a=>!a.technical));assert(all.filter(a=>a.technical).every(a=>a.domain==='技术研发'&&a.systems.length===3&&a.targetParams.project===a.id));
    });
    await test('new projects have no invented confirmed production usage and the original period ledger hashes are unchanged',()=>{
      for(const a of J('SenlyTechnicalV8.agents()'))for(const field of ['calls','failures','adopted','cost'])assert.deepEqual(a[field],Array(7).fill(0));
      assert.equal(E('SenlyPeopleV4.ledger().length'),2211);assert.equal(sha(original.calls),'8d58e50e88be55dcf49755207ffb18c7e1194d2a04e59b149ebbc5ba84793b11');assert.equal(sha(original.ledger),'d61154361184d209f04c6c0a8724adb1fec5e876c1fd38a54af354a390623888');assert(E('SenlyPeopleV4.reconciliation().every(r=>r.matched)'));
    });
    await test('technical registration is idempotent and leaves existing Skill releases unchanged',()=>{
      const before=J('({agents:SenlyProductV3.agents().length,skills:SenlyProductV3.skills().length,flows:SenlyDeveloperV7.flows().length,tools:SenlyCapabilityV4.tools().length})');E('SenlyTechnicalV8.setup()');assert.deepEqual(J('({agents:SenlyProductV3.agents().length,skills:SenlyProductV3.skills().length,flows:SenlyDeveloperV7.flows().length,tools:SenlyCapabilityV4.tools().length})'),before);assert.equal(E("JSON.stringify(SenlyProductV3.skills().filter(s=>s.category!=='技术研发'))"),original.oldSkills);
    });
    await test('agent center filters technical research with three cards and same-scope totals',async()=>{
      E("SenlyBusinessV2.context().workbench='developer'");await app.goto('#A01');await click('[data-product-action="agent-domain"][data-value="技术研发"]');assert.equal(d.querySelectorAll('.product-agent-card').length,3);assert.deepEqual([...d.querySelectorAll('.product-agent-card .product-title-link')].map(el=>el.textContent),['代码审查助手','接口联调助手','发布排障助手']);assert.equal(q('.product-registry-summary strong').textContent,'3');assert.doesNotMatch(q('.product-agent-grid').textContent,/门店经营日报|药师资料助手/);
    });
    await test('technical category and text search combine without leaking another category',async()=>{
      q('#product-agent-search').value='GitLab';q('#product-agent-search').dispatchEvent(new w.Event('input',{bubbles:true}));await wait();assert.equal(d.querySelectorAll('.product-agent-card').length,1);assert.match(q('.product-agent-card').textContent,/代码审查助手/);q('#product-agent-search').value='';q('#product-agent-search').dispatchEvent(new w.Event('input',{bubbles:true}));await wait();await click('[data-product-action="agent-domain"][data-value="全部"]');assert.equal(d.querySelectorAll('.product-agent-card').length,12);
    });
    await test('each technical agent has an object-bound project, Skill, workflow, tool, API and knowledge link',async()=>{
      for(const id of ids){await app.goto('#A02?agent='+id);E("SenlyProductV3.state().agentTab='overview';render()");assert.equal(d.querySelectorAll('.tech8-asset-links a').length,6);const links=[...d.querySelectorAll('.tech8-asset-links a')].map(a=>a.getAttribute('href'));assert(links.some(h=>h.startsWith('#D02?project='+id)));assert(links.some(h=>h.startsWith('#F02?flow=')));assert(links.some(h=>h.startsWith('#T13?api=API-TOOL-')));assert(links.some(h=>h.includes('version=')));
        assert.match(q('.product-v3').textContent,/研发调试记录/);assert.equal(d.querySelectorAll('a[href^="#R09?"]').length,3);
      }
    });
    await test('technical system previews show their own engineering evidence and preserve agent identity',async()=>{
      for(const id of ids){await app.goto('#A02?agent='+id);E("SenlyProductV3.state().agentTab='overview';render()");await click('[data-product-action="preview-system"]');assert(q('#dialog').open);assert(q('.tech8-results'));assert.doesNotMatch(q('.product-embedded-assistant').textContent,/资料来源核查|责任药师|经营日报已/);q('#dialog').close();}
    });
    await test('each Skill has complete instructions, distinct versions, required inputs, references and export files',()=>{
      assert.equal(E('SenlyProductV3.skills().length'),11);for(const slug of slugs){const s=J(`SenlyProductV3.snapshot('${slug}')`),r=J(`SenlyProductV3.record('${slug}')`);assert(s.instructions.length>900);assert(s.inputs.length>=7);assert.equal(s.steps.length,6);assert.equal(s.dependencies.length,3);assert.equal(r.releases.length,2);assert.notEqual(r.releases[0].version,r.releases[1].version);assert.equal(r.trialHistory.length,3);assert(r.trialHistory.some(t=>!t.output));const pkg=J(`SenlyProductV3.packageFor('${slug}')`);assert.equal(Object.keys(pkg.files).length,5);assert(pkg.files['examples/output.json'].length>200);E(`SenlyProductV3.validatePackage(${JSON.stringify(pkg)})`);}
    });
    await test('Skill category counts match the filtered three reusable technical assets',async()=>{
      await app.goto('#S01');await click('[data-product-action="skill-category"][data-value="技术研发"]');assert.equal(d.querySelectorAll('.product-skill-card').length,3);assert.equal(q('.product-skill-summary strong').textContent,'3');assert.deepEqual([...d.querySelectorAll('.product-skill-card code')].map(el=>el.textContent),slugs);
    });
    await test('Skill fixed dependencies keep exact tool, document and interface identities across detail pages',async()=>{
      for(const slug of slugs){await app.goto('#S03?skill='+slug);const s=J(`SenlyProductV3.snapshot('${slug}')`);for(const dep of s.dependencies){const href='#'+dep.page+'?'+new URLSearchParams(dep.params).toString();assert([...d.querySelectorAll('.product-dependencies a')].some(a=>sameDestination(a.getAttribute('href'),href)&&new URLSearchParams(a.getAttribute('href').split('?')[1]).get('return')==='#S03?skill='+slug),slug+' '+href);} }
    });
    await test('code review calculates high-risk findings, CI denominators and coverage gaps from the fixed input',()=>{
      const o=J("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('code-change-review'),SenlyProductV3.snapshot('code-change-review').example.input).output");assert.equal(o.merge_request,'PR-2841');assert.equal(o.review_summary.files,5);assert.equal(o.review_summary.high_risk,2);assert.equal(o.findings.length,3);assert.equal(o.test_gaps.length,3);assert.equal(o.findings[0].file,'src/inventory/repository.py');assert.equal(o.findings[0].line,118);assert.equal(o.write_requested,false);
    });
    await test('corrected code evidence changes the gate while the original commit record is preserved',()=>{
      const r=J("SenlyProductV3.record('code-change-review').trialHistory");assert.equal(r[0].output.review_summary.merge_gate,'阻断待处理');assert.equal(r[2].output.review_summary.merge_gate,'待代码负责人复核');assert.notEqual(r[0].input.head_commit,r[2].input.head_commit);assert.equal(r[0].output.review_summary.high_risk,2);
    });
    await test('malformed code findings or identical commits return actionable validation errors',()=>{
      for(const patch of [{head_commit:'6acb98f'},{changed_files:[{path:'file.py',additions:1,deletions:0,findings:[{line:0,severity:'高'}]}]},{ci_checks:[{id:'X',status:'passed',total:1,passed:2}]}]){const r=J(`SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('code-change-review'),{...SenlyProductV3.snapshot('code-change-review').example.input,...${JSON.stringify(patch)}})`);assert.equal(r.output,null);assert(r.errors.length);}
    });
    await test('API compatibility keeps all 24 cases, two failures and two breaking fields',()=>{
      const o=J("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('api-contract-check'),SenlyProductV3.snapshot('api-contract-check').example.input).output");assert.equal(o.regressions.length,24);assert.equal(o.compatibility.passed,22);assert.equal(o.compatibility.failed,2);assert.equal(o.breaking_changes.length,2);assert.deepEqual(o.regressions.filter(c=>!c.passed).map(c=>c.id),['API-CASE-016','API-CASE-020']);assert.equal(o.release_gate,'阻断待处理');assert.equal(o.write_requested,false);
    });
    await test('duplicate API case IDs are rejected instead of changing the denominator',()=>{
      const r=J("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('api-contract-check'),{...SenlyProductV3.snapshot('api-contract-check').example.input,cases:[SenlyProductV3.snapshot('api-contract-check').example.input.cases[0],SenlyProductV3.snapshot('api-contract-check').example.input.cases[0]]})");assert.equal(r.output,null);assert.match(r.errors[0],/重复/);
    });
    await test('release triage distinguishes failed traces, human waiting and threshold approval',()=>{
      const o=J("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('release-incident-triage'),SenlyProductV3.snapshot('release-incident-triage').example.input).output");assert.equal(o.release_id,'REL-20261108-017');assert.equal(o.impact.trace_samples,8);assert.equal(o.impact.failed_traces,4);assert.equal(o.impact.waiting_nodes,1);assert.equal(o.node_findings.length,2);assert(o.impact.threshold_exceeded);assert.equal(o.review_status,'暂停放量建议待审批');assert(o.recovery_plan.every(p=>/待/.test(p.status)));assert.equal(o.write_requested,false);
    });
    await test('out-of-window traces and invalid metric objects do not produce release conclusions',()=>{
      for(const patch of [{window_end:'2026-11-08T09:40:00+08:00'},{traces:[{trace_id:'X',node:'model',status:'failed',error:'TIMEOUT',duration_ms:1000,attempt:1,at:'2026-11-09T01:00:00+08:00'}]},{metrics_after:{requests:1,error_rate:101,p95_ms:100}},{changes:[null]}]){const r=J(`SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('release-incident-triage'),{...SenlyProductV3.snapshot('release-incident-triage').example.input,...${JSON.stringify(patch)}})`);assert.equal(r.output,null);assert(r.errors.length);}
    });
    await test('technical Skill trial button executes its current version and saves independent evidence',async()=>{
      await app.goto('#S02?skill=api-contract-check&version=v1.2.1');const before=E("SenlyProductV3.record('api-contract-check').trialHistory.length");await click('[data-product-action="trial-skill"]');await submit('#product-trial-form');assert.match(q('.product-trial-output').textContent,/API-CASE-024/);assert.equal(E("SenlyProductV3.record('api-contract-check').trialHistory.length"),before+1);assert.equal(E("SenlyProductV3.record('api-contract-check').trialHistory[0].version"),'v1.2.1');q('#dialog').close();
    });
    await test('tools expose a technical category with three exact definitions and scoped totals',async()=>{
      await app.goto('#T01');q('[data-c4-filter="tool"] [name="category"]').value='技术研发';await submit('[data-c4-filter="tool"]');assert.equal(d.querySelectorAll('.cap4-table tbody tr').length,3);assert.equal(q('.metric-number').textContent,'3');for(const id of toolIds)assert(d.querySelector('[data-c4-id="'+id+'"]'));assert.doesNotMatch(q('.cap4-table').textContent,/创建补货草稿|门店经营指标/);
    });
    await test('tool search, category and status combine and exports use the same subset',async()=>{
      const form=q('[data-c4-filter="tool"]');form.elements.query.value='CI';form.elements.status.value='正常';await submit('[data-c4-filter="tool"]');assert.equal(d.querySelectorAll('.cap4-table tbody tr').length,1);assert.match(q('.cap4-table').textContent,/TOOL-GIT-DIFF/);const exported=[];E("window.__techDownload=[];window.__techOriginalDownload=SenlyStudio.download;SenlyStudio.download=(name,body)=>window.__techDownload.push({name,body});");await click('[data-c4-action="export"][data-c4-kind="tool"]');const data=J('JSON.parse(window.__techDownload[0].body)');assert.equal(data.length,1);assert.equal(data[0].id,'TOOL-GIT-DIFF');E('SenlyStudio.download=window.__techOriginalDownload');await click('[data-c4-action="reset"][data-c4-kind="tool"]');
    });
    await test('tool definitions render proper technical JSON Schema instead of unrelated business_id fields',async()=>{
      for(const id of toolIds){await app.goto('#T02?tool='+id);const text=q('#dev7-tool-editor textarea').value;assert.doesNotMatch(text,/"business_id"/);for(const name of J(`SenlyTechnicalV8.toolSchema('${id}').required`))assert(text.includes(name));assert.match(q('.dev7-context').textContent,new RegExp(id));}
    });
    await test('technical tool validation references engineering boundaries and corresponding APIs',async()=>{
      for(const id of toolIds){await app.goto('#T04?tool='+id);assert.match(q('#content').textContent,/跨资源范围/);assert.match(q('#content').textContent,/TECH-007/);const apiLink=q('a[href="#T13?api=API-TOOL-'+id+'"]');assert.equal(new URLSearchParams(apiLink.getAttribute('href').split('?')[1]).get('return'),'#T04?tool='+id);assert(!d.querySelector('a[href^="#I03"]'));}
    });
    await test('API category contains the three project APIs and three independent evidence APIs with matching totals',async()=>{
      await app.goto('#T11?category='+encodeURIComponent('技术研发'));const rows=[...d.querySelectorAll('.dev7 table tbody tr')];assert.equal(rows.length,6);assert.equal(q('.metric-number').textContent,'6');assert.equal(q('[data-dev7-form="api-filter"] [name="category"]').value,'技术研发');for(const id of ids)assert(rows.some(r=>r.textContent.includes('API-AGENT-'+id)));for(const id of toolIds)assert(rows.some(r=>r.textContent.includes('API-TOOL-'+id)));
      const filters=q('[data-dev7-form="api-filter"]');filters.elements.direction.value='企业接入';await submit('[data-dev7-form="api-filter"]');assert.equal(d.querySelectorAll('.dev7 table tbody tr').length,3);assert([...d.querySelectorAll('.dev7 table tbody tr')].every(r=>r.textContent.includes('API-TOOL-')));
      await app.goto('#T11?category='+encodeURIComponent('技术研发')+'&status=attention');assert.equal(d.querySelectorAll('.dev7 table tbody tr').length,3);assert([...d.querySelectorAll('.dev7 table tbody tr')].every(r=>r.textContent.includes('API-AGENT-')&&r.textContent.includes('草稿')));
    });
    await test('API directory, details and documentation retain identical technical methods and paths',async()=>{
      await app.goto('#T11?category='+encodeURIComponent('技术研发')+'&direction='+encodeURIComponent('企业接入'));for(const id of toolIds){const spec=J(`SenlyTechnicalV8.apiSpec('${id}')`),row=[...d.querySelectorAll('.dev7 table tbody tr')].find(r=>r.textContent.includes('API-TOOL-'+id));assert(row);assert(row.textContent.includes(spec.method+' '+spec.path));}
      for(const id of toolIds){await app.goto('#T12?api=API-TOOL-'+id);const spec=J(`SenlyTechnicalV8.apiSpec('${id}')`);assert(q('#content').textContent.includes(spec.path));assert.match(q('#content').textContent,/技术研发/);}
    });
    await test('technical API contracts provide exact methods, paths, schema and rich evidence responses',async()=>{
      for(const id of toolIds){const api='API-TOOL-'+id,spec=J(`SenlyTechnicalV8.apiSpec('${id}')`),contract=J(`SenlyDeveloperV7.apiContract('${api}','测试环境')`);assert.equal(contract.path,spec.path);assert.equal(contract.method,'GET');assert.deepEqual(contract.body,spec.body);assert.deepEqual(contract.response,spec.response);assert(contract.inputFields.length>=4);await app.goto('#T13?api='+api);assert.match(q('.dev7-context').textContent,new RegExp(id));assert(!d.querySelector('[data-dev7-unavailable]'));}
    });
    await test('API request checking accepts its own sample and rejects missing technical required fields',()=>{
      for(const id of toolIds){const api='API-TOOL-'+id,spec=J(`SenlyTechnicalV8.apiSpec('${id}')`);assert(E(`SenlyDeveloperV7.checkApiContract('${api}','测试环境',${JSON.stringify(spec.body)}).ok`));const bad={...spec.body};delete bad[spec.inputFields[0].name];assert(!E(`SenlyDeveloperV7.checkApiContract('${api}','测试环境',${JSON.stringify(bad)}).ok`));}
    });
    await test('OpenAPI exports preserve path parameters and 24-case regression evidence',()=>{
      for(const id of toolIds){const api='API-TOOL-'+id,spec=J(`SenlyTechnicalV8.apiSpec('${id}')`),doc=J(`SenlyDeveloperV7.openApiDocument('${api}')`);assert.equal(doc.openapi,'3.1.0');const get=doc.paths[spec.path].get;assert(get);for(const f of spec.inputFields)assert(get.parameters.some(p=>p.name===f.name&&p.in===(spec.path.includes('{'+f.name+'}')?'path':'query')));}
    });
    await test('three public technical workflows have eight valid nodes, version snapshots and distinct execution evidence',()=>{
      const flows=J('SenlyTechnicalV8.flowSeeds()');for(const f of flows){const state=J(`saved.workflowDocuments[${JSON.stringify(f.name)}]`);assert.equal(state.graph.nodes.length,8);assert.equal(state.versions.length,2);assert.equal(state.runs.length,2);assert(E(`WorkflowContracts.validate(saved.workflowDocuments[${JSON.stringify(f.name)}].graph,saved.workflowDocuments[${JSON.stringify(f.name)}].variables).valid`));assert.equal(state.category,'技术研发');assert(!state.runs.some(r=>JSON.stringify(r).includes('销售结算')));}
    });
    await test('workflow category shows exactly the three project flows and three public flows',async()=>{
      await app.goto('#F01?category='+encodeURIComponent('技术研发'));const rows=[...d.querySelectorAll('.dev7 table tbody tr')];assert.equal(rows.length,6);assert.equal(q('.metric-number').textContent,'6');assert.equal(rows.filter(r=>r.textContent.includes('公共流程')).length,3);assert.equal(rows.filter(r=>r.textContent.includes('项目流程')).length,3);
    });
    await test('each public workflow opens its own diagram, technical input and fixed version pages',async()=>{
      for(const f of J('SenlyTechnicalV8.flowSeeds()')){const flow=E(`'FLOW-'+WorkflowContracts.fingerprint(${JSON.stringify(f.name)})`);await app.goto('#F02?flow='+flow);assert.equal(E('WorkflowStudio.state().name'),f.name);assert(q('#workflow-canvas'));assert(q('#wf-project-input'));assert.doesNotMatch(q('#wf-project-input').value,/"store_id"/);assert(!d.querySelector('#wf-store'));await app.goto('#F06?flow='+flow);assert.equal(d.querySelectorAll('.version-card').length,2);await app.goto('#F10?flow='+flow);assert.match(q('#content').textContent,/RUN-TECH-/);}
    });
    await test('public workflow debug runs preserve technical inputs and pause at unconnected execution boundaries',async()=>{
      const f=J('SenlyTechnicalV8.flowSeeds()[0]'),flow=E(`'FLOW-'+WorkflowContracts.fingerprint(${JSON.stringify(f.name)})`);await app.goto('#F02?flow='+flow);const before=E('WorkflowStudio.state().runs.length');await click('[data-action="wf-run"]');assert.equal(E('WorkflowStudio.state().runs.length'),before+1);const run=J('WorkflowStudio.state().runs[0]');assert.equal(run.input.merge_request,'PR-2841');assert(run.records.some(r=>r.status==='等待执行服务'));assert(!run.records.some(r=>r.output?.sales));
    });
    await test('technical project knowledge matches its authorized published version',async()=>{
      for(const id of ids){const p=J(`SenlyDevV4.projects().find(p=>p.id==='${id}')`);assert(p);assert.equal(p.domain,'技术研发');assert.equal(p.liveVersion,null);const ref=J(`SenlyDeveloperV7.knowledgeReference('${id}')`);assert(ref.matched,id+' '+JSON.stringify(ref));await app.goto('#K19?project='+id+'&document='+ref.noteId+'&version='+ref.requestedVersion);assert(!d.querySelector('[data-knowledge-v7-denied]'));assert.match(q('#content').textContent,new RegExp(p.knowledge[0].name));}
    });
    await test('business role can view technical agents without exposing restricted engineering assets',async()=>{
      E("SenlyBusinessV2.context().workbench='employee'");for(const id of ids){await app.goto('#A02?agent='+id);E("SenlyProductV3.state().agentTab='overview';render()");assert.equal(d.querySelector('.tech8-asset-links'),null);assert.equal(d.querySelector('a[href^="#D02?project='+id+'"]'),null);assert(q('[data-product-action="run-agent"]'));assert.equal(d.querySelector('a[href^="#K19?document=engineering-"]'),null);}
    });
    await test('technical natural-language routing resolves source-code, API and release tasks separately',()=>{
      for(const [message,id] of [['审查 PR-2841 的库存服务代码','code-review'],['接口契约回归与联调检查','api-integration'],['分析 REL-20261108-017 发布异常','release-triage']])assert.equal(E(`SenlyProductV3.routeQuestion(${JSON.stringify(message)},null).agentId`),id);
      for(const id of ids)assert.equal(E(`SenlyProductV3.routeQuestion(SenlyTechnicalV8.agents().find(a=>a.id==='${id}').prompt,null).agentId`),id);
    });
    await test('technical process helpers expose eight contextual nodes and complete detail sections',()=>{
      for(const id of ids){const a=J(`SenlyTechnicalV8.agents().find(a=>a.id==='${id}')`),s=J(`SenlyProductV3.snapshot('${a.skill}')`),result=J(`SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('${a.skill}'),SenlyProductV3.snapshot('${a.skill}').example.input)`),message={agentId:id,question:a.prompt,input:s.example.input,result};const nodes=J(`SenlyTechnicalV8.processNodes(${JSON.stringify(message)})`);assert.deepEqual(nodes.map(n=>n.id),['goal','scope','asset','input','evaluate','branch','artifact','handoff']);assert.deepEqual(nodes[4].output,result.output);assert.equal(nodes[3].output.requiredFields.length,s.inputs.filter(f=>f.required).length);assert.notEqual(nodes[1].input.scope,'广东运营中心');const details=J(`SenlyTechnicalV8.conversationDetails('${id}',${JSON.stringify(s.example.input)},${JSON.stringify(result.output)})`);assert(details.sections.length>=3);assert(details.sources.length>=2);assert(details.next.length>15);}
    });
    await test('using each technical agent creates its own result without production side effects',async()=>{
      for(const id of ids){E(`SenlyProductV3.runAgent('${id}')`);await wait();const before=E('Object.keys(SenlyBusinessV2.state().runs).length');await submit('#chat-form');assert.equal(E('Object.keys(SenlyBusinessV2.state().runs).length'),before+1);assert(q('.tech8-results'));const m=J('saved.messages.at(-1)'),r=J('SenlyBusinessV2.run()');assert.equal(m.agentId,id);assert.equal(m.result.output.write_requested,false);assert.equal(r.agentId,id);assert.equal(r.calls.length,0);assert.equal(r.metering,'待回执');assert.equal(r.inputSnapshot[ id==='code-review'?'merge_request':id==='api-integration'?'service':'release_id'],id==='code-review'?'PR-2841':id==='api-integration'?'inventory-query':'REL-20261108-017');}
    });
    await test('original Calls, period ledger, cases and original Skill catalog survive all new asset interactions',()=>{
      assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls())'),original.calls);assert.equal(E('JSON.stringify(SenlyPeopleV4.ledger())'),original.ledger);assert.equal(E('JSON.stringify(SenlyBusinessV2.state().cases)'),original.cases);assert.equal(E("JSON.stringify(SenlyProductV3.skills().filter(s=>s.category!=='技术研发'))"),original.oldSkills);
    });
    await test('technical asset icons exist and visible pages contain no presentation banners',async()=>{
      E("SenlyBusinessV2.context().workbench='developer'");for(const hash of ['#A01','#A02?agent=release-triage','#S02?skill=release-incident-triage','#T02?tool=TOOL-RELEASE-TRACE']){await app.goto(hash);assert.doesNotMatch(q('#content').textContent,/设计验证|演示|模拟/);for(const img of d.querySelectorAll('#content img')){const src=img.getAttribute('src');if(src?.startsWith('assets/'))assert(fs.existsSync(path.join(app.root,src)),src);}}
    });
  }finally{
    const report={suite:'technical-assets-v8',method:'Node/jsdom DOM, actual local forms and immutable evidence checks; no browser visual or external service execution',testedAt:new Date().toISOString(),assets:{technicalAgents:3,technicalSkills:3,technicalTools:3,publicFlows:3,skillVersionSnapshots:6,initialSkillTrials:9,publicFlowNodes:24,publicFlowVersions:6,publicFlowRuns:6},passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,baselineHashes:{calls:sha(original.calls),ledger:sha(original.ledger)},uncaught:app.errors,results};fs.writeFileSync(path.join(app.root,'tests/technical-assets-v8-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({passed:report.passed,failed:report.failed,uncaught:app.errors}));if(report.failed||app.errors.length)process.exitCode=1;app.dom.window.close();
  }
})();
