'use strict';
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const assert=require('node:assert/strict');

const root=path.resolve(__dirname,'..');
const checks=[];
function environment() {
  const listeners={};
  const context=vm.createContext({structuredClone,Date,Intl,console,URL,URLSearchParams,Blob,Set,Map,Math,JSON,document:{addEventListener:(type,callback)=>(listeners[type]??=[]).push(callback),querySelector:()=>null},localStorage:{getItem:()=>null,setItem:()=>{}},setTimeout,clearTimeout});
  vm.runInContext(`const saved={forms:{},events:[],favorites:[],messages:[],selection:{},created:[]};function persist(){};const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));const icon=name=>'<img alt="">';const pill=value=>'<span>'+esc(value)+'</span>';const facts=value=>'<dl>'+esc(JSON.stringify(value))+'</dl>';const head=(name,actions='')=>'<h1>'+esc(name)+'</h1>'+actions;const sections=()=>'<nav></nav>';const panel=(title,body)=>'<section><h2>'+esc(title)+'</h2>'+body+'</section>';const link=(id,label)=>'<a href="#'+id+'">'+esc(label)+'</a>';const metrics=items=>'<div>'+esc(JSON.stringify(items))+'</div>';const btn=(label,name)=>'<button data-action="'+name+'">'+esc(label)+'</button>';const SenlyEditors={renderMarkdown:value=>'<p>'+esc(value)+'</p>'};let active={screen_id:'K05',name:'知识测试'};`,context);
  for (const file of ['fixtures.js','ui-data.js','studio-data.js','knowledge-library.js','knowledge-studio.js','knowledge-contracts.js']) vm.runInContext(fs.readFileSync(path.join(root,file),'utf8'),context,{filename:file});
  const api=vm.runInContext('SenlyKnowledgeV2',context);
  return {context,api,core:api.core,run:code=>vm.runInContext(code,context)};
}
function test(label,callback) {
  callback();checks.push(label);console.log('PASS '+label);
}

test('original 25 knowledge documents and three technical publications remain available',()=>{
  const env=environment(),documents=env.core.allDocuments();assert.equal(documents.length,28);assert.equal(documents.filter(d=>!d.noteId.startsWith('engineering-')).length,25);for(const id of ['engineering-code-review','engineering-api-contract','engineering-release-runbook'])assert(documents.some(d=>d.noteId===id&&d.versions.length===1));
});

test('knowledge listing keeps all original rows and reflects published changes',()=>{
  const {api,core,run}=environment();const rows=run('structuredClone(DEMO.knowledge)');assert.equal(api.listingRows(rows).length,36);
  const record=core.ensureDocument('operations');core.updateDraft('operations',{body:record.draft.body+'\n新的资料核查要求。'});core.requestReview('operations');core.decideReview('operations','approve','当前草稿核查通过。','陈嘉宁');core.publish('operations');
  let row=api.listingRows(rows).find(item=>item[0]==='门店运营手册');assert.equal(row[4],'v3.3');assert.equal(row[5],'已发布');
  core.withdraw('operations','版本停用核查。');row=api.listingRows(rows).find(item=>item[0]==='门店运营手册');assert.equal(row[5],'已停用');
});

test('selecting an unrelated collection never opens the operations document',()=>{
  const {api,core}=environment();const record=api.selectCollection(['商品资料库','药事资料','王静','32','v6.1','已发布','2026-11-07']);
  assert.equal(record.draft.title,'商品资料库');assert.notEqual(record.noteId,'operations');assert.equal(core.published(record),null);assert.equal(record.intake.status,'pending_parse');assert.equal(record.draft.body.includes('体育西店'),false);
  assert.equal(api.selectCollection(['商品资料库','药事资料','王静','32','v6.1','已发布','2026-11-07']).id,record.id);
});

test('new imports retain their own source record and cannot skip extraction review',()=>{
  const {core}=environment();
  const first=core.importDraft({title:'区域采购核查',fileName:'区域采购核查.md',sourceId:'SOURCE-REGION-01',body:'# 区域采购核查\n\n核查对应采购单据的版本。',owner:'周敏'});
  const second=core.importDraft({title:'门店交接制度',fileName:'门店交接制度.md',sourceId:'SOURCE-REGION-02',body:'# 门店交接制度\n\n交接完成后由接收岗位签收。',owner:'林悦'});
  assert.notEqual(first.id,second.id);assert.equal(first.draft.meta.sourceId,'SOURCE-REGION-01');assert.equal(second.draft.meta.sourceId,'SOURCE-REGION-02');
  assert.throws(()=>core.requestReview(first.noteId),/导入/);
  core.reviewImport(first.noteId,{body:first.draft.body,decision:'approve',reason:'正文与源文件一致。',sourceLocator:'全文'});
  assert.equal(core.requestReview(first.noteId).status,'pending');assert.equal(second.intake.status,'pending_review');assert.equal(core.published(second),null);
});

test('non-text imports wait for parsing and keep manual source locators explicit',()=>{
  const {core}=environment();const record=core.importDraft({title:'门店政策',fileName:'门店政策.pdf',sourceId:'SOURCE-PDF',body:'',owner:'周敏'});
  assert.equal(record.intake.status,'pending_parse');
  assert.throws(()=>core.reviewImport(record.noteId,{body:'# 门店政策',decision:'approve',reason:'确认。'}),/尚未提取/);
  core.reviewImport(record.noteId,{body:'# 门店政策\n\n例行核查由值班主管完成。',decision:'approve',reason:'已人工核对原文件。',sourceLocator:'第 12 页第 3 节'});
  core.requestReview(record.noteId);core.decideReview(record.noteId,'approve','原文位置与提取结果一致。','陈嘉宁');core.publish(record.noteId);const index=core.rebuildIndex(record.noteId);
  assert.ok(index.chunks[0].locator.includes('第 12 页第 3 节'));assert.ok(index.chunks[0].locator.includes('提取文本'));assert.equal(core.published(record).meta.extractionMethod,'人工提取');
});

test('editing a published document changes only its draft',()=>{
  const {core}=environment();const record=core.ensureDocument('operations');const original=JSON.stringify(core.published(record));
  core.updateDraft('operations',{body:'# 改进草稿\n\n日报须核对来源版本。'});
  assert.equal(JSON.stringify(core.published(record)),original);
  assert.equal(record.draft.status,'draft');assert.notEqual(record.draft.body,core.published(record).body);
});

test('a new edit invalidates the exact previous approval',()=>{
  const {core}=environment();const record=core.ensureDocument('operations');core.updateDraft('operations',{body:record.draft.body+'\n\n新增复核记录。'});
  const review=core.requestReview('operations');core.decideReview('operations','approve','已核对当前正文与权限。','陈嘉宁');
  core.updateDraft('operations',{body:record.draft.body+'\n\n再次修改。'});
  assert.equal(record.review,null);assert.equal(record.reviewHistory.at(-1).id,review.id);
  assert.throws(()=>core.publish('operations'),/旧审核/);
});

test('returned or held review cannot publish',()=>{
  for (const decision of ['return','hold']) {
    const {core}=environment();const record=core.ensureDocument('operations');const original=record.publishedVersionId;
    core.updateDraft('operations',{body:record.draft.body+'\n补充内容。'});core.requestReview('operations');core.decideReview('operations',decision,'请补充来源依据。','陈嘉宁');
    assert.throws(()=>core.publish('operations'),/发布前须完成/);assert.equal(record.publishedVersionId,original);
  }
});

test('author cannot approve their own submitted knowledge revision',()=>{
  const {core}=environment();const record=core.ensureDocument('operations');core.updateDraft('operations',{body:record.draft.body+'\n补充内容。'});core.requestReview('operations');
  assert.throws(()=>core.decideReview('operations','approve','核查通过。','李晓晴'),/不同/);
});

test('publishing changes the published ID but does not claim an updated index',()=>{
  const {core}=environment();const record=core.ensureDocument('operations');const oldVersion=record.publishedVersionId,oldIndex=JSON.stringify(record.index);
  core.updateDraft('operations',{body:record.draft.body+'\n\n## 新要求\n新要求由区域运营主管复核。'});core.requestReview('operations');core.decideReview('operations','approve','新要求已核对。','陈嘉宁');core.publish('operations');
  assert.notEqual(record.publishedVersionId,oldVersion);assert.equal(record.index.versionId,oldVersion);assert.equal(record.index.status,'stale');
  const result=core.retrieve({noteId:'operations',question:'新要求',scope:'广东运营中心',role:'运营主管',at:'2026-11-08'});
  assert.equal(result.status,'index_stale');assert.equal(result.results.length,0);assert.ok(oldIndex.includes(oldVersion));
});

test('rebuilding indexes uses the approved published version',()=>{
  const {core}=environment();const record=core.ensureDocument('operations');
  core.updateDraft('operations',{body:'# 新手册\n\n## 班次规则\n晚班交接应由林悦核对来源批次。'});core.requestReview('operations');core.decideReview('operations','approve','已确认班次规则。','陈嘉宁');core.publish('operations');core.rebuildIndex('operations');
  const result=core.retrieve({noteId:'operations',question:'晚班交接',scope:'广东运营中心',role:'运营主管',at:'2026-11-08'});
  assert.equal(result.status,'ready');assert.ok(result.results.every(item=>item.versionId===record.publishedVersionId));assert.ok(result.results.some(item=>item.text.includes('林悦')));
});

test('historical references resolve the original version after a new publication',()=>{
  const {core}=environment();const record=core.ensureDocument('operations');const before=core.retrieve({noteId:'operations',question:'经营日报',scope:'广东运营中心',role:'运营主管',at:'2026-11-08'});const reference=before.results[0];const original=core.resolveReference(reference).chunk.text;
  core.updateDraft('operations',{body:'# 替代版本\n\n完全不同的新资料。'});core.requestReview('operations');core.decideReview('operations','approve','已审核。','陈嘉宁');core.publish('operations');core.rebuildIndex('operations');
  assert.equal(core.resolveReference(reference).chunk.text,original);assert.notEqual(reference.versionId,record.publishedVersionId);
});

test('retrieval remains within the selected document and version',()=>{
  const {core}=environment();const record=core.ensureDocument('inventory');const snapshot=core.published(record);
  const result=core.retrieve({noteId:'inventory',question:'库存异常',scope:snapshot.meta.scope,role:snapshot.meta.roles[0],at:'2026-11-08'});
  assert.equal(result.status,'ready');assert.ok(result.results.length>0);assert.ok(result.results.every(item=>item.documentId===record.id && item.versionId===snapshot.id));assert.ok(result.results.every(item=>core.resolveReference(item)));
});

test('retrieval denies wrong organization or role without leaking snippets',()=>{
  const {core}=environment();
  for (const context of [{scope:'其他组织',role:'运营主管'},{scope:'广东运营中心',role:'其他岗位'}]) {
    const result=core.retrieve({noteId:'operations',question:'经营日报',at:'2026-11-08',...context});assert.equal(result.status,'access_denied');assert.equal(result.results.length,0);
  }
});

test('expiry and revocation remove content from new retrieval',()=>{
  const {core}=environment();
  const expired=core.retrieve({noteId:'operations',question:'经营日报',scope:'广东运营中心',role:'运营主管',at:'2028-01-01'});assert.equal(expired.status,'expired');assert.equal(expired.results.length,0);
  core.withdraw('operations','来源文件撤回。');
  const revoked=core.retrieve({noteId:'operations',question:'经营日报',scope:'广东运营中心',role:'运营主管',at:'2026-11-08'});assert.equal(revoked.status,'revoked');assert.equal(revoked.results.length,0);
});

test('unrelated questions produce no-evidence state',()=>{
  const {core}=environment();const result=core.retrieve({noteId:'operations',question:'quuxxyzquantumflorb',scope:'广东运营中心',role:'运营主管',at:'2026-11-08'});assert.equal(result.status,'no_evidence');assert.equal(result.results.length,0);
});

test('source APIs return a published snapshot, never the edited draft',()=>{
  const {api,core}=environment();const before=api.getPublishedVersion('operations','v3.2');core.updateDraft('operations',{body:'# 秘密草稿\n尚未发布。'});const after=api.getPublishedVersion('operations','v3.2');
  assert.equal(after.body,before.body);assert.equal(after.body.includes('秘密草稿'),false);assert.equal(api.getPublishedVersion('operations','v99.0'),null);
  after.body='outside mutation';assert.equal(api.getPublishedVersion('operations','v3.2').body,before.body);
});

test('MCP snapshot helper denies unknown roles and accepts authorized metadata',()=>{
  const {api}=environment();const snapshot=api.getPublishedVersion('operations','v3.2');
  assert.equal(api.isPublishedVersionAccessible(snapshot,{scope:'广东运营中心',role:'运营主管',at:'2026-11-08'}).allowed,true);
  assert.equal(api.isPublishedVersionAccessible(snapshot,{scope:'广东运营中心',role:'开发者',at:'2026-11-08'}).allowed,false);
});

test('an array of references alone cannot count as citation accuracy',()=>{
  const {core}=environment();const sample=structuredClone(core.ensureDataset().samples[0]);sample.references=[{documentId:'unknown',versionId:'unknown',chunkId:'unknown'}];
  const result=core.evaluateSample(sample);assert.equal(result.checks.referencePresent,true);assert.equal(result.status,'failed');assert.equal(result.score,0);
});

test('literal source matching passes, unsupported paraphrase awaits a reviewer',()=>{
  const {core}=environment();const samples=core.ensureDataset().samples;
  assert.equal(core.evaluateSample(samples[0]).status,'passed');
  const paraphrase=samples.find(item=>item.needsHuman);assert.equal(core.evaluateSample(paraphrase).status,'pending');assert.equal(core.evaluateSample(paraphrase).score,null);
});

test('annotations are scoped to one sample fingerprint and dataset version',()=>{
  const {core}=environment();const dataset=core.ensureDataset(),first=dataset.samples[118],second=dataset.samples[119];
  core.annotate(first.id,{support:'supported',completeness:5,risk:'无显著风险',reviewer:'陈嘉宁',reason:'核对本样本引用原文后确认。',sampleFingerprint:core.sampleFingerprint(first)});
  assert.equal(core.evaluateSample(first).status,'passed');assert.equal(core.evaluateSample(second).status,'pending');
  const changed=structuredClone(first);changed.answer+=' 后续新增结论。';assert.equal(core.evaluateSample(changed).status,'pending');
});

test('sample revisions create a new dataset version and preserve the old sample',()=>{
  const {core}=environment();const dataset=core.ensureDataset(),sample=dataset.samples[114],oldSample=JSON.stringify(sample),oldVersion=dataset.version,record=core.ensureDocument('operations'),chunk=record.index.chunks[1];
  core.reviseSample(sample.id,{noteId:'operations',chunkId:chunk.id,question:'核查日报依据',answer:chunk.text,reason:'补充缺失的准确来源。',sampleFingerprint:core.sampleFingerprint(sample)});
  assert.notEqual(dataset.version,oldVersion);assert.equal(dataset.samples.length,120);assert.equal(JSON.stringify(core.store().sampleHistory[0].sample),oldSample);assert.equal(core.evaluateSample(sample).status,'passed');
});

test('changed evaluator versions require fresh human labels',()=>{
  const {core}=environment();const sample=core.ensureDataset().samples[118];core.annotate(sample.id,{support:'supported',completeness:5,risk:'无显著风险',reviewer:'陈嘉宁',reason:'按当前评估规范核查。'});
  assert.equal(core.evaluateSample(sample).status,'passed');core.store().evaluator.version='v2.1';assert.equal(core.evaluateSample(sample).status,'pending');
});

test('custom forms opt out of the legacy generic submit handler',()=>{
  const {api,run}=environment();
  for (const id of ['K02','K03','K05','K06','K07','K10','K12','K14','J02','J03','J06','J07','J08']) {
    run(`active={screen_id:${JSON.stringify(id)},name:${JSON.stringify(id)}}`);
    const forms=[...api.render(id).matchAll(/<form\b[^>]*>/g)].map(match=>match[0]);
    assert.ok(forms.every(form=>form.includes('data-contract-form')),id+' form must not reach app.complete');
  }
});

test('the evaluation denominator retains failures and pending samples',()=>{
  const {core}=environment();const run=core.executeEvaluation();
  assert.equal(run.total,120);assert.equal(run.passed+run.failed+run.pending,120);assert.equal(run.failed,4);assert.equal(run.pending,2);assert.equal(run.passed,114);assert.equal(run.status,'failed');
});

test('annotation and rerun create a new result without rewriting an old experiment',()=>{
  const {core}=environment();const first=core.executeEvaluation(),firstSnapshot=JSON.stringify(core.store().evaluations[0]);
  for (const sample of core.ensureDataset().samples.filter(item=>item.needsHuman)) core.annotate(sample.id,{support:'supported',completeness:5,risk:'无显著风险',reviewer:'陈嘉宁',reason:'已核对引用来源与答案。'});
  const second=core.executeEvaluation();assert.notEqual(second.id,first.id);assert.equal(second.pending,0);assert.equal(second.passed,116);assert.equal(second.status,'passed');assert.equal(JSON.stringify(core.store().evaluations[1]),firstSnapshot);
});

test('release evidence becomes stale when a source is revoked',()=>{
  const {core}=environment();for (const sample of core.ensureDataset().samples.filter(item=>item.needsHuman)) core.annotate(sample.id,{support:'supported',completeness:5,risk:'无显著风险',reviewer:'陈嘉宁',reason:'核查通过。'});
  core.executeEvaluation();assert.equal(core.releaseEvidence().status,'passed');assert.equal(core.releaseEvidence().current,true);
  const before=core.releaseEvidence().signature;core.withdraw('operations','测试来源撤回。');assert.equal(core.releaseEvidence().status,'not_run');assert.equal(core.releaseEvidence().current,false);assert.notEqual(core.releaseEvidence().signature,before);
});

test('evaluations bind the exact workflow package and expire after graph changes',()=>{
  const {core,run}=environment();run("let workflowPackage={app:{id:'FLOW-01'},workflow:{graph:{nodes:[{id:'start'}]},variables:[]}};const WorkflowStudio={package:()=>workflowPackage};const WorkflowContracts={fingerprint:value=>JSON.stringify(value)};");
  core.executeEvaluation();const evidence=core.releaseEvidence();assert.ok(evidence.workflowSignature);assert.equal(evidence.current,true);
  run("workflowPackage.workflow.graph.nodes.push({id:'new-node'})");assert.equal(core.releaseEvidence().current,false);assert.equal(core.releaseEvidence().status,'not_run');
});

test('distinct artifact records get distinct Markdown keys',()=>{
  const {api}=environment();const first=api.documentKey('W13',{fields:{文件名称:'日报.pdf',来源任务:'RUN-001',版本:'v1'}}),second=api.documentKey('W13',{fields:{文件名称:'日报.pdf',来源任务:'RUN-002',版本:'v1'}});
  assert.notEqual(first,second);assert.equal(first,api.documentKey('W13',{fields:{文件名称:'日报.pdf',来源任务:'RUN-001',版本:'v1'}}));
});

test('published content cannot be indexed with an unconnected external parser',()=>{
  const {core}=environment();core.store().pipeline.parser='外部 OCR';assert.throws(()=>core.rebuildIndex('operations'),/连接处理服务/);
});

test('compiled artifact keeps document and source version in every item',()=>{
  const {core}=environment();const record=core.ensureDocument('inventory');const artifact=core.compile(record,'PageIndex');
  assert.ok(artifact.items.length>0);assert.ok(artifact.items.every(item=>item.documentId===record.id && item.versionId===record.publishedVersionId && core.resolveReference(item)));
});

test('all assigned pages render their own forms and stable source state',()=>{
  const {api,run}=environment();
  for (const id of ['K02','K03','K05','K06','K07','K08','K09','K10','K12','K13','K14','J02','J03','J04','J05','J06','J07','J08']) {
    run(`active={screen_id:${JSON.stringify(id)},name:${JSON.stringify(id)}}`);const markup=api.render(id);assert.ok(markup.includes('<h1>'));assert.ok(!markup.includes('undefined'));assert.ok(!markup.includes('[object Object]'));
  }
  assert.equal(api.render('H01'),null);
});

const summary={suite:'knowledge-contracts',status:'passed',checks:checks.length,items:checks,executedAt:new Date().toISOString()};
fs.writeFileSync(path.join(root,'tests','knowledge-contracts-results.json'),JSON.stringify(summary,null,2)+'\n');
console.log(JSON.stringify({status:summary.status,checks:summary.checks}));
