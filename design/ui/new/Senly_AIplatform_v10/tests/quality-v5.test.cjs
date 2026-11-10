'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createApp}=require('./dom-harness.cjs');

(async()=>{
 const a=await createApp(),e=a.evaluate,checks=[];
 const v=code=>JSON.parse(JSON.stringify(e(code)));
 const check=async(name,fn)=>{await fn();checks.push(name);console.log('PASS '+name);};
 e(`SenlyExperienceV3.switchRole('developer');
    const qualityPackageOriginal=WorkflowStudio.package;
    let qualityPackage=qualityPackageOriginal.call(WorkflowStudio);
    qualityPackage.app={...qualityPackage.app,id:'WF-QUALITY-A',name:'质量项目 A'};
    WorkflowStudio.package=()=>structuredClone(qualityPackage);
    const qualityGraphA=structuredClone(qualityPackage.workflow.graph);
    for(const sample of SenlyKnowledgeV2.core.ensureDataset().samples.filter(x=>x.needsHuman))
      SenlyKnowledgeV2.core.annotate(sample.id,{support:'supported',completeness:5,risk:'无显著风险',reviewer:SenlyBusinessV2.actor(),reason:'已核对本次样本与引用版本。'});
    const qualityA=SenlyKnowledgeV2.core.executeEvaluation();
    const qualityASnapshot=JSON.stringify(qualityA);`);
 await check('experiment records the project identity and exact package',()=>{
  const r=v('qualityA');assert.equal(r.workflowId,'WF-QUALITY-A');assert.equal(r.workflowName,'质量项目 A');assert.ok(r.workflowSignature);assert.equal(r.status,'passed');
 });
 e(`qualityPackage.app={...qualityPackage.app,id:'WF-QUALITY-B',name:'质量项目 B'};
    const qualityB=SenlyKnowledgeV2.core.executeEvaluation();
    qualityPackage.app={...qualityPackage.app,id:'WF-QUALITY-A',name:'质量项目 A'};`);
 await check('an unrelated newer experiment cannot hide current project evidence',()=>{
  const r=v('SenlyKnowledgeV2.releaseEvidence()');assert.equal(r.runId,e('qualityA.id'));assert.equal(r.current,true);assert.equal(r.status,'passed');
 });
 await check('current project history rejects a selected experiment from another project',()=>{
  assert.equal(e('SenlyKnowledgeV2.core.store().selectedEvaluationId'),e('qualityB.id'));
  assert.equal(e('SenlyKnowledgeV2.core.currentEvaluation().id'),e('qualityA.id'));
  assert.deepEqual(v('SenlyKnowledgeV2.core.projectEvaluations().map(x=>x.id)'),[e('qualityA.id')]);
 });
 await check('report selector contains only this project and renders its result',async()=>{
  await a.goto('J04');const select=a.w.document.querySelector('#k2-evaluation-select');assert.ok(select);assert.equal(select.value,e('qualityA.id'));assert.equal(select.options.length,1);assert.ok(a.w.document.querySelector('main').textContent.includes('质量项目 A'));
 });
 await check('overview and recent result stay within this project',async()=>{
  for(const id of ['J01','J03']){await a.goto(id);const text=a.w.document.querySelector('main').textContent;assert.ok(text.includes(e('qualityA.id')),id);assert.ok(!text.includes(e('qualityB.id')),id);}
 });
 await check('export uses the displayed project rather than global selected id',async()=>{
  await a.goto('J04');e("let qualityDownload=null;const qualityDownloadOriginal=SenlyStudio.download;SenlyStudio.download=(name,body,type)=>{qualityDownload={name,body,type}};");
  const button=a.w.document.querySelector('[data-k2-action="export-evaluation"]');assert.ok(button);button.click();
  assert.equal(e('JSON.parse(qualityDownload.body).id'),e('qualityA.id'));e('SenlyStudio.download=qualityDownloadOriginal');
 });
 e(`qualityPackage.workflow.graph.nodes.push({id:'quality-revision',type:'rect',properties:{kind:'end',config:{}}});`);
 await check('editing the graph expires release evidence while retaining project history',()=>{
  assert.equal(e('SenlyKnowledgeV2.releaseEvidence().current'),false);assert.equal(e('SenlyKnowledgeV2.releaseEvidence().status'),'not_run');assert.equal(e('SenlyKnowledgeV2.core.projectEvaluations().length'),1);assert.equal(e('SenlyKnowledgeV2.core.currentEvaluation().id'),e('qualityA.id'));
 });
 await check('historical results remain immutable after project and graph changes',()=>{
  assert.equal(e('JSON.stringify(SenlyKnowledgeV2.core.store().evaluations.find(x=>x.id===qualityA.id))'),e('qualityASnapshot'));
 });
 e(`qualityPackage.workflow.graph=structuredClone(qualityGraphA);
    for(const sample of SenlyKnowledgeV2.core.ensureDataset().samples.filter(x=>x.needsHuman))
      SenlyKnowledgeV2.core.annotate(sample.id,{support:'insufficient',completeness:3,risk:'需复核',reviewer:SenlyBusinessV2.actor(),reason:'当前证据不足，保留人工复核。'});
    const qualityAFailed=SenlyKnowledgeV2.core.executeEvaluation();`);
 await check('the latest failed experiment cannot fall back to an older passed run',()=>{
  const r=v('SenlyKnowledgeV2.releaseEvidence()');assert.equal(r.runId,e('qualityAFailed.id'));assert.equal(r.current,true);assert.equal(r.status,'failed');assert.ok(r.pending>0);
 });
 await check('comparison options keep both versions of this project and exclude other projects',async()=>{
  await a.goto('J05');for(const id of ['k2-baseline-select','k2-candidate-select']){const select=a.w.document.getElementById(id);assert.ok(select);assert.equal(select.options.length,2);assert.ok([...select.options].every(x=>x.value!==e('qualityB.id')));}
 });
 e("SenlyKnowledgeV2.core.withdraw('operations','当前来源已停用。');");
 await check('revoked sources still invalidate a matching project experiment',()=>{
  assert.equal(e('SenlyKnowledgeV2.releaseEvidence().current'),false);assert.equal(e('SenlyKnowledgeV2.releaseEvidence().status'),'not_run');
 });
 e("qualityPackage.app={...qualityPackage.app,id:'WF-QUALITY-C',name:'质量项目 C'};");
 await check('a project without an experiment shows its own empty state',async()=>{
  assert.equal(e('SenlyKnowledgeV2.releaseEvidence().runId'),null);await a.goto('J04');const text=a.w.document.querySelector('main').textContent;assert.ok(text.includes('当前项目尚无评估结果'));assert.ok(!text.includes(e('qualityA.id')));assert.ok(!a.w.document.querySelector('[data-k2-action="export-evaluation"]'));
 });
 await check('legacy experiments without a project id require an exact signature',()=>{
  e(`const qualityLegacy=structuredClone(qualityB);delete qualityLegacy.workflowId;delete qualityLegacy.workflowName;qualityLegacy.id='EVAL-LEGACY-EXACT';SenlyKnowledgeV2.core.store().evaluations.unshift(qualityLegacy);`);
  assert.equal(e('SenlyKnowledgeV2.core.projectEvaluations().length'),0);
  e("qualityPackage.app={...qualityPackage.app,id:'WF-QUALITY-B',name:'质量项目 B'};");
  assert.ok(v('SenlyKnowledgeV2.core.projectEvaluations().map(x=>x.id)').includes('EVAL-LEGACY-EXACT'));
 });
 await check('no runtime errors occur in project scoped quality pages',()=>assert.deepEqual(a.errors,[]));
 const report={status:'passed',testMode:'Node / jsdom state and DOM; no browser or visual verification',checks:checks.length,results:checks,errors:a.errors};
 fs.writeFileSync(path.join(__dirname,'quality-v5-results.json'),JSON.stringify(report,null,2)+'\n');
 console.log(JSON.stringify({status:report.status,checks:report.checks}));a.dom.window.close();
})().catch(error=>{console.error(error);process.exitCode=1;});
