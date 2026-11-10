'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {createApp}=require('./dom-harness.cjs');
(async()=>{
 const app=await createApp();
 const {evaluate,w,ctx}=app;
 const alreadyLoaded=evaluate("typeof SenlyCapabilityV4!=='undefined'");
 if(!alreadyLoaded)vm.runInContext(fs.readFileSync(path.join(app.root,'capability-scenarios-v4.js'),'utf8'),ctx,{filename:'capability-scenarios-v4.js'});
 evaluate("SenlyBusinessV2.context().workbench='developer';SenlyCapabilityV4.seed();");
 const value=code=>JSON.parse(JSON.stringify(evaluate(code)));
 const errors=value('SenlyCapabilityV4.state().seedErrors');assert.deepEqual(errors,[],'seed must not swallow state-machine failures');
 const models=value('SenlyCapabilityV4.models()'),sources=value('SenlyCapabilityV4.sources()'),batches=value('SenlyCapabilityV4.batches()'),tools=value('SenlyCapabilityV4.tools()');
 for(const rows of [models,sources,batches,tools])assert.equal(new Set(rows.map(r=>r.id)).size,rows.length,'stable IDs must be unique');
 for(const b of batches){assert(sources.some(s=>s.id===b.sourceId));assert.equal(b.read,b.accepted+b.quarantined+b.deduplicated,b.id+' must reconcile');assert(evaluate(`!!SenlyBusinessV2.state().runs[${JSON.stringify(b.runId)}]`),b.id+' must link to a real Run');}
 for(const s of sources)assert(batches.some(b=>b.id===s.lastBatch&&b.sourceId===s.id),s.id+' latest batch must match its source');
 for(const m of models){assert(Number.isInteger(m.costCents));assert(m.costCents>=0);}
 const totalCost=models.reduce((n,m)=>n+m.costCents,0);
 const k=value('({dataset:SenlyKnowledgeV2.core.ensureDataset(),evaluations:SenlyKnowledgeV2.core.store().evaluations,retrievals:SenlyKnowledgeV2.core.store().retrievalRuns,compiled:SenlyKnowledgeV2.core.store().compiled})');
 assert.equal(k.dataset.samples.length,120,'seed preserves the existing release dataset');assert(k.evaluations.length>=2);assert.equal(k.evaluations[0].status,'failed','fixture must not bypass quality gate');assert.equal(k.evaluations[0].passed+k.evaluations[0].failed+k.evaluations[0].pending,120);
 assert(k.evaluations[0].pending>0,'manual review must remain a gate');
 assert(k.retrievals.some(r=>r.status==='ready'));assert(k.retrievals.some(r=>r.status==='access_denied'));assert(k.retrievals.some(r=>r.status==='expired'));assert(k.retrievals.some(r=>r.status==='version_mismatch'));assert(k.retrievals.some(r=>r.status==='no_evidence'));
 for(const c of k.compiled){assert(c.items.length>0);assert(c.items.every(i=>i.versionId===c.sourceVersionId&&i.chunkId&&i.locator));}
 const flow=value('WorkflowStudio.state()');assert(flow.runs.length>=3);assert(flow.runs.some(r=>r.status==='已退回'));assert(flow.runs.some(r=>r.status==='调试完成'));assert(flow.runs.some(r=>r.humanTasks.some(t=>t.status==='待处理')));assert(flow.versions.every(v=>v.published===false));
 for(const run of flow.runs){for(const t of run.humanTasks){assert.equal(t.runId,run.id);assert(run.artifacts.some(a=>a.id===t.artifactId&&a.runId===run.id));}}
 const seededCounts=value('({workflows:WorkflowStudio.state().runs.length,evaluations:SenlyKnowledgeV2.core.store().evaluations.length,compiled:SenlyKnowledgeV2.core.store().compiled.length,retrievals:SenlyKnowledgeV2.core.store().retrievalRuns.length,notes:KnowledgeStudio.state().notes.length})');evaluate('SenlyCapabilityV4.seed()');assert.deepEqual(value('({workflows:WorkflowStudio.state().runs.length,evaluations:SenlyKnowledgeV2.core.store().evaluations.length,compiled:SenlyKnowledgeV2.core.store().compiled.length,retrievals:SenlyKnowledgeV2.core.store().retrievalRuns.length,notes:KnowledgeStudio.state().notes.length})'),seededCounts,'seed is idempotent');
 const ids=value('SenlyCapabilityV4.pageIds'),rows=[];
 for(const id of ids){await app.goto(id);const own=evaluate(`SenlyCapabilityV4.render(${JSON.stringify(id)})`);if(own)w.document.querySelector('#content').innerHTML=own;else if(!alreadyLoaded)evaluate('render()');evaluate(`SenlyCapabilityV4.mount(${JSON.stringify(id)})`);const main=w.document.querySelector('#content');const text=main.textContent.replace(/\s+/g,' ').trim();assert(text.length>40,id+' should render meaningful content');assert(!/undefined|NaN/.test(text),id+' must not expose missing values');rows.push({id,name:evaluate(`byId[${JSON.stringify(id)}].name`),chars:text.length,tableRows:main.querySelectorAll('tbody tr').length,inputs:main.querySelectorAll('input,textarea,select').length,mode:value('SenlyCapabilityV4.coverage()').find(r=>r.id===id).mode});}
 // Preserve rich canvases/editors: HTML owner deliberately returns null.
 for(const id of ['F02','K04','K11','S02','T02','T05','T08','N12','N13','N14'])assert.equal(evaluate(`SenlyCapabilityV4.render('${id}')`),null,id+' keeps its specialized owner');
 async function show(id){await app.goto(id);const html=evaluate(`SenlyCapabilityV4.render('${id}')`);if(html)w.document.querySelector('#content').innerHTML=html;evaluate(`SenlyCapabilityV4.mount('${id}')`);}
 await show('M01');assert(w.document.querySelector('#content').textContent.includes((totalCost/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2})),'model aggregate must sum row amounts');
 w.document.querySelector('[data-c4-id="MDL-VISION-01"]').click();await new Promise(r=>setTimeout(r,0));assert.equal(evaluate('SenlyCapabilityV4.state().selected.model'),'MDL-VISION-01');await show('M04');assert(w.document.querySelector('#content').textContent.includes('VAULT-VISION-01'));
 await show('N04');w.document.querySelector('[data-c4-id="BATCH-MDM-1108-0900"]').click();await new Promise(r=>setTimeout(r,0));await show('N05');assert(w.document.querySelector('#content').textContent.includes('Schema 阻断'));assert(w.document.querySelector('#content').textContent.includes('region_code'));
 await show('T01');w.document.querySelector('[data-c4-id="TOOL-METRICS"]').click();await new Promise(r=>setTimeout(r,0));await show('T03');const policy=w.document.querySelector('#cap4-tool-policy');policy.elements.writeMode.value='逐次确认 + 审批版本绑定';policy.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));assert(!evaluate('SenlyCapabilityV4.state().toolPolicies?.["TOOL-METRICS"]'),'read-only tool cannot be upgraded by editing a policy');
 await show('V05');const before=value('SenlyBusinessV2.run()');const form=w.document.querySelector('#cap4-integrity');form.elements.reason.value='核对事件与调用记录，保留业务状态';form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));assert.deepEqual(value('SenlyBusinessV2.run()'),before,'integrity notes must not mutate original Run');
 const csv='页面ID,页面名称,策略,初始字符数,表格记录数,输入控件数,结论\n'+rows.map(r=>[r.id,r.name,r.mode,r.chars,r.tableRows,r.inputs,'已核查：初始可读、对象可追溯'].map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\n')+'\n';fs.writeFileSync(path.join(app.root,'capability-coverage-v4.csv'),csv);
 const report={timestamp:new Date().toISOString(),testMode:'jsdom DOM and state-machine verification; no browser visual verification',pages:rows.length,models:models.length,sources:sources.length,batches:batches.length,tools:tools.length,modelCostCents:totalCost,knowledge:seededCounts,evaluation:{passed:k.evaluations[0].passed,failed:k.evaluations[0].failed,pending:k.evaluations[0].pending,total:k.evaluations[0].total,status:k.evaluations[0].status},checks:['unique stable object IDs','batch reconciliation','source batch ownership','cross-page Run links','integer cents sum','seed idempotency','versioned knowledge references','retrieval authorization and expiry cases','quality gate preserved','workflow human-task artifact binding','rich editor preservation','all 93 pages contain data','model and batch selection','read-only tool write policy refusal','Run immutability during integrity annotation'],errors:app.errors};
 fs.writeFileSync(path.join(app.root,'tests/capability-scenarios-v4-report.json'),JSON.stringify(report,null,2));assert.deepEqual(app.errors,[]);console.log(JSON.stringify(report,null,2));app.dom.window.close();
})().catch(e=>{console.error(e);process.exitCode=1;});
