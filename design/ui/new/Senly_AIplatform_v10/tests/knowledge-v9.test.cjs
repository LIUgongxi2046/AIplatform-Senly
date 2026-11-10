'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createApp}=require('./dom-harness.cjs');
const baseline=require('./knowledge-v9-baseline.json');
const sha=value=>crypto.createHash('sha256').update(value).digest('hex');

(async()=>{
  const app=await createApp(),w=app.w,d=w.document,E=app.evaluate,results=[];
  const J=code=>JSON.parse(E('JSON.stringify('+code+')')),wait=()=>new Promise(resolve=>setTimeout(resolve,20));
  const q=selector=>{const node=d.querySelector(selector);assert(node,'Missing '+selector);return node;};
  const click=async selector=>{q(selector).click();await wait();};
  const submit=async selector=>{const form=q(selector);assert(form.checkValidity(),'Invalid form '+selector);form.requestSubmit();await wait();};
  const role=async name=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(name)+')');await wait();};
  const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
  const formSelector='[data-k7-form="search"][data-k7-page="K16"]';
  const listIds=()=>[...d.querySelectorAll('.k9-enterprise-table a.table-record')].map(a=>new URLSearchParams(a.getAttribute('href').split('?')[1]).get('document'));
  const filter=async(department='all',category='all',query='')=>{const form=q(formSelector);form.elements.department.value=department;form.elements.category.value=category;form.elements.query.value=query;await submit(formSelector);};
  const checkOriginals=()=>{
    const notes=J('KnowledgeStudio.state().notes');
    for(const source of baseline.sources){const note=notes.find(n=>n.id===source.id);assert(note,source.id);assert.equal(sha(note.body),source.bodyHash,source.id+' source body');const versions=J('SenlyKnowledgeV2.core.ensureDocument('+JSON.stringify(source.id)+').versions');assert.equal(versions.length,source.versions.length,source.id+' version count');for(const expected of source.versions){const version=versions.find(v=>v.id===expected.id);assert(version);assert.equal(sha(version.body),expected.bodyHash);assert.equal(sha(JSON.stringify(version)),expected.snapshotHash,source.id+' full snapshot');}}
    for(const source of baseline.contributions){const record=J('SenlyKnowledgeV7.state().publications.find(p=>p.id==='+JSON.stringify(source.id)+')');assert.equal(record.versions.length,source.versions.length);for(const expected of source.versions){const version=record.versions.find(v=>v.id===expected.id);assert(version);assert.equal(sha(version.body),expected.bodyHash);assert.equal(sha(JSON.stringify(version)),expected.snapshotHash,source.id+' contribution snapshot');}}
    assert.equal(sha(E('JSON.stringify(SenlyBusinessV2.allCalls())')),baseline.callsHash);assert.equal(sha(E('JSON.stringify(SenlyPeopleV4.ledger())')),baseline.ledgerHash);
  };
  let copyId,submissionId,publicationId,submittedSnapshot,submittedMetadata;
  try{
    await test('28 original source bodies, 27 published source snapshots and four contribution snapshots match frozen v8',()=>{
      assert.equal(baseline.sourceCount,28);assert.equal(baseline.publishedSources,27);assert.equal(baseline.contributionCount,4);checkOriginals();
    });
    await test('directory metadata covers every enterprise record without changing its existing business classification',()=>{
      const records=J('SenlyKnowledgeV7.enterpriseRecords()');assert.equal(records.length,31);assert(records.every(r=>r.directoryMeta.department&&r.directoryMeta.confidentialityLabel&&r.category));assert(records.every(r=>r.directoryMeta.confidentiality!=='unclassified'));
      const metrics=records.find(r=>r.noteId==='metrics');assert.equal(metrics.directoryMeta.department,'财务管理部');assert.equal(metrics.category,'经营分析');assert.equal(metrics.meta.scope,'区域财务与运营');
    });
    await test('technical documents retain distinct sensitivity labels and the same authorized engineering scope',()=>{
      for(const [id,level] of [['engineering-code-review','sensitive'],['engineering-api-contract','sensitive'],['engineering-release-runbook','confidential']]){const r=J('SenlyKnowledgeV2.core.ensureDocument('+JSON.stringify(id)+')');assert.equal(r.directoryMeta.department,'AI 平台研发组');assert.equal(r.directoryMeta.confidentiality,level);assert.equal(r.versions[0].meta.scope,'AI 平台研发组');assert.deepEqual(r.versions[0].meta.roles,['应用负责人','知识管理员']);}
    });
    await test('existing import sources use their quality and finance ownership, while unknown sources have explicit defaults',()=>{
      const records=J('SenlyKnowledgeV2.core.allDocuments().filter(r=>r.intake)');assert.equal(records.find(r=>r.sourceId==='SRC-SUPPLIER-ATTACH-1108').directoryMeta.department,'质量管理部');assert.equal(records.find(r=>r.sourceId==='SRC-FINANCE-REFUND-1108').directoryMeta.department,'财务管理部');
      assert.deepEqual(J('SenlyKnowledgeV2.directoryMeta({})'),{department:'归属待确认',confidentiality:'unclassified',confidentialityLabel:'待定级'});assert.equal(E('SenlyKnowledgeV2.directoryMeta({confidentiality:"public"}).confidentiality'),'unclassified');
    });
    await test('all three role access matrices remain identical to v8 regardless of new department labels',async()=>{
      for(const name of ['employee','developer','governance']){await role(name);assert.deepEqual(J('SenlyKnowledgeV7.enterpriseRecords().map(r=>({id:r.id,allowed:r.canRead}))'),baseline.access[name]);}
    });
    await test('department and confidentiality metadata cannot grant access to restricted engineering publications',async()=>{
      await role('employee');const original=J('SenlyKnowledgeV2.core.ensureDocument("engineering-release-runbook").directoryMeta');
      try{E('SenlyKnowledgeV2.core.ensureDocument("engineering-release-runbook").directoryMeta={department:"广东运营中心",confidentiality:"internal"}');assert.equal(E('SenlyKnowledgeV7.accessFor("engineering-release-runbook").allowed'),false);await app.goto('#K19?document=engineering-release-runbook');assert.equal(d.querySelector('[data-k7-enterprise-body]'),null);assert.equal(d.querySelector('[data-k9-confidentiality]'),null);}finally{E('SenlyKnowledgeV2.core.ensureDocument("engineering-release-runbook").directoryMeta='+JSON.stringify(original));}
    });
    await test('enterprise department and category facets only list records the current role can read',async()=>{
      await role('employee');await app.goto('#K16?status=all');const visible=J('SenlyKnowledgeV7.enterpriseRecords().filter(r=>r.canRead)');assert.deepEqual(new Set([...q('#k9-department').options].filter(o=>o.value!=='all').map(o=>o.value)),new Set(visible.map(r=>r.directoryMeta.department)));assert.deepEqual(new Set([...q('#k7-category').options].filter(o=>o.value!=='all').map(o=>o.value)),new Set(visible.map(r=>r.category)));assert(![...q('#k7-category').options].some(o=>o.value==='技术研发'));assert(!listIds().includes('daily-review'));
    });
    await test('department, existing business classification and text query combine through the real form',async()=>{
      await role('developer');await app.goto('#K16?status=all');await filter('AI 平台研发组','技术研发','OpenAPI');assert.deepEqual(listIds(),['engineering-api-contract']);const query=new URLSearchParams(w.location.hash.split('?')[1]);assert.equal(query.get('department'),'AI 平台研发组');assert.equal(query.get('category'),'技术研发');assert.equal(query.get('q'),'OpenAPI');assert.equal(q('.k7-metric .metric-number').textContent,'1');
      const metadata=q('.k9-enterprise-table [data-k9-department]');assert.equal(metadata.dataset.k9Department,'AI 平台研发组');assert.equal(metadata.dataset.k9Confidentiality,'sensitive');assert.match(metadata.textContent,/保密等级：敏感/);
    });
    await test('list to detail, version selection and return preserve the complete original filter',async()=>{
      const original=w.location.hash;await click('.k9-enterprise-table a.table-record');assert.equal(E('active.screen_id'),'K19');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('return'),original);assert(q('[data-k7-enterprise-body]'));assert.equal(q('.k7>[data-k9-department]').dataset.k9Confidentiality,'sensitive');
      await click('.k7-version-links a');assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('return'),original);assert.match(new URLSearchParams(w.location.hash.split('?')[1]).get('version'),/DOC-ENG-API-202611@v1.8/);
      const back=[...d.querySelectorAll('.page-head a')].find(a=>a.textContent.includes('返回'));assert(back);assert.equal(back.getAttribute('href'),original);back.click();await wait();assert.equal(w.location.hash,original);assert.equal(q(formSelector).elements.query.value,'OpenAPI');assert.deepEqual(listIds(),['engineering-api-contract']);
    });
    await test('bookmark metrics and status tabs keep the selected department, classification and query',async()=>{
      await click('.k9-enterprise-table [data-k7-action="bookmark"]');const card=[...d.querySelectorAll('.k7-metric')].find(a=>a.textContent.includes('我的收藏'));assert.equal(card.querySelector('.metric-number').textContent,'1');const target=new URLSearchParams(card.getAttribute('href').split('?')[1]);assert.equal(target.get('department'),'AI 平台研发组');assert.equal(target.get('category'),'技术研发');assert.equal(target.get('q'),'OpenAPI');card.click();await wait();assert.deepEqual(listIds(),['engineering-api-contract']);assert.equal(q('[data-k7-filter="bookmarked"]').getAttribute('aria-pressed'),'true');await click('[data-k7-filter="all"]');assert.equal(q(formSelector).elements.department.value,'AI 平台研发组');
    });
    await test('unmatched combinations keep their selected values and reset clears every filter',async()=>{
      await filter('广东运营中心','技术研发','不存在的资料');assert.deepEqual(listIds(),[]);assert.match(q('.k7-empty').textContent,/当前范围没有记录/);assert.equal(q('.k7-metric .metric-number').textContent,'0');assert.equal(q(formSelector).elements.department.value,'广东运营中心');assert.equal(q(formSelector).elements.category.value,'技术研发');await click('[data-k7-action="reset"]');const form=q(formSelector);assert.equal(form.elements.department.value,'all');assert.equal(form.elements.category.value,'all');assert.equal(form.elements.query.value,'');assert.equal(w.location.hash,'#K16?status=all');assert(listIds().length>0);
    });
    await test('unknown department and category deep links show an empty result without silently reverting to all',async()=>{
      await app.goto('#K16?department='+encodeURIComponent('未登记部门')+'&category='+encodeURIComponent('未登记分类')+'&q='+encodeURIComponent('<script>查找</script>')+'&page=99');assert.equal(q('#k9-department').value,'未登记部门');assert.equal(q('#k7-category').value,'未登记分类');assert.deepEqual(listIds(),[]);assert.equal(q(formSelector).elements.query.value,'<script>查找</script>');assert.equal(d.querySelector('.k7 script'),null);assert(!new URLSearchParams(w.location.hash.split('?')[1]).has('page'));await click('[data-k7-action="reset"]');
    });
    await test('browser history restores prior filter state instead of applying the last in-memory selection',async()=>{
      await app.goto('#K16?status=all');await filter('AI 平台研发组','技术研发','OpenAPI');const first=w.location.hash;await filter('AI 平台研发组','技术研发','REL-20261108-017');const second=w.location.hash;assert.notEqual(first,second);assert.deepEqual(listIds(),['engineering-release-runbook']);w.history.back();await wait();assert.equal(w.location.hash,first);assert.equal(q(formSelector).elements.query.value,'OpenAPI');assert.deepEqual(listIds(),['engineering-api-contract']);w.history.forward();await wait();assert.equal(w.location.hash,second);assert.equal(q(formSelector).elements.query.value,'REL-20261108-017');assert.deepEqual(listIds(),['engineering-release-runbook']);
    });
    await test('pagination is encoded in detail returns and stays on the same records after returning',async()=>{
      await role('governance');await app.goto('#K16?status=all');await click('[data-k7-action="page"][data-k7-id="2"]');const original=w.location.hash,ids=listIds();assert.equal(new URLSearchParams(original.split('?')[1]).get('page'),'2');assert.equal(ids.length,8);await click('.k9-enterprise-table a.table-record');const back=[...d.querySelectorAll('.page-head a')].find(a=>a.textContent.includes('返回'));assert(back);assert.equal(back.getAttribute('href'),original);back.click();await wait();assert.equal(w.location.hash,original);assert.deepEqual(listIds(),ids);
    });
    await test('table labels, enterprise detail and related source, permissions and version views use identical metadata',async()=>{
      await role('governance');for(const id of ['K19','K03','K05','K06','K08','K11']){await app.goto('#'+id+'?document=engineering-release-runbook');const badges=[...d.querySelectorAll('[data-k9-department]')];assert(badges.length,id);assert(badges.some(b=>b.dataset.k9Department==='AI 平台研发组'&&b.dataset.k9Confidentiality==='confidential'),id);assert.match(q('#content').textContent,/保密等级[：\s]*机密/);}
    });
    await test('contributed enterprise records preserve the submitting department and match management review labels',async()=>{
      await role('governance');for(const id of ['SUB-EMP-004-01','SUB-DEV-004-01']){const sub=J('SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(id)+')');await app.goto('#K21?submission='+id);assert.equal(q('.k7>[data-k9-department]').dataset.k9Department,sub.department);assert.equal(q('.k7>[data-k9-confidentiality]').dataset.k9Confidentiality,sub.directoryMeta.confidentiality);await app.goto('#K19?document='+sub.publishedId);assert.equal(q('.k7>[data-k9-department]').dataset.k9Department,sub.department);assert.equal(q('.k7>[data-k9-confidentiality]').dataset.k9Confidentiality,sub.directoryMeta.confidentiality);}
      await app.goto('#K20?status=all');assert(d.querySelectorAll('.k7-table [data-k9-department]').length>0);
    });
    await test('a department filter never exposes another employee personal draft or an unapproved enterprise document',async()=>{
      await role('employee');await app.goto('#K16?status=all&department='+encodeURIComponent('AI 平台研发组'));assert(!listIds().some(id=>id.startsWith('PK-DEV-')||id.startsWith('engineering-')));for(const target of ['#K17?personal=PK-DEV-001','#K18?submission=SUB-DEV-002-01','#K19?document=daily-review']){await app.goto(target);assert.equal(d.querySelector('[data-k7-enterprise-body],[data-k7-form="personal"],[data-k9-department]'),null);}
    });
    await test('copying a classified enterprise version creates a private note with its sensitivity retained',async()=>{
      await role('developer');await app.goto('#K19?document=engineering-release-runbook');await click('[data-k7-action="copy-enterprise"]');copyId=new URLSearchParams(w.location.hash.split('?')[1]).get('personal');assert(copyId);const note=J('SenlyKnowledgeV7.personalRecords().find(n=>n.id==='+JSON.stringify(copyId)+')');assert.equal(note.owner,'赵诚');assert.equal(note.directoryMeta.department,'AI 平台研发组');assert.equal(note.directoryMeta.confidentiality,'confidential');assert.match(note.sourceLocator,/DOC-ENG-OPS-202611@v3.1/);assert.match(q('.k7-access-band').textContent,/仅 赵诚 可编辑/);
    });
    await test('a real submission fixes department and sensitivity independently from later personal revisions',async()=>{
      q('[data-k7-form="personal"]').elements.body.value+='\n\n本次复用补充：只核查已授权的研发服务。';await submit('[data-k7-form="personal"]');await click('[data-k7-action="submit-open"]');const form=q('[data-k7-form="submit"]');form.elements.audience.value='developer';form.elements.purpose.value='研发团队复核发布异常与审批条件';form.elements.confirmed.checked=true;await submit('[data-k7-form="submit"]');submissionId=new URLSearchParams(w.location.hash.split('?')[1]).get('submission');assert(submissionId);submittedSnapshot=E('JSON.stringify(SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(submissionId)+').snapshot)');submittedMetadata=E('JSON.stringify(SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(submissionId)+').directoryMeta)');assert(E('Object.isFrozen(SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(submissionId)+').directoryMeta)'));
      await app.goto('#K17?personal='+copyId);q('[data-k7-form="personal"]').elements.body.value+='\n\n个人后续修订，未提交审核。';await submit('[data-k7-form="personal"]');assert.equal(E('JSON.stringify(SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(submissionId)+').snapshot)'),submittedSnapshot);assert.equal(E('JSON.stringify(SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(submissionId)+').directoryMeta)'),submittedMetadata);
    });
    await test('approved contributions carry the fixed metadata into the enterprise version without broadening audience',async()=>{
      await role('governance');await app.goto('#K21?submission='+submissionId);assert.equal(q('.k7>[data-k9-confidentiality]').dataset.k9Confidentiality,'confidential');const form=q('[data-k7-form="review"]');form.elements.reason.value='已核对固定发布规范、研发范围与本次引用版本。';form.elements.confirmed.checked=true;await submit('[data-k7-form="review"]');publicationId=E('SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(submissionId)+').publishedId');assert(publicationId);
      await role('developer');await app.goto('#K19?document='+publicationId);assert(q('[data-k7-enterprise-body]'));assert.equal(q('.k7>[data-k9-department]').dataset.k9Department,'AI 平台研发组');assert.equal(q('.k7>[data-k9-confidentiality]').dataset.k9Confidentiality,'confidential');assert.doesNotMatch(q('[data-k7-enterprise-body]').textContent,/个人后续修订，未提交审核/);
      await role('employee');await app.goto('#K19?document='+publicationId);assert.equal(d.querySelector('[data-k7-enterprise-body]'),null);assert.equal(d.querySelector('[data-k9-department]'),null);
    });
    await test('unknown new personal sources retain owner department and an explicit unclassified label',async()=>{
      await role('employee');const note=J('SenlyKnowledgeV7.contracts.createPersonal({title:"待归档的工作记录",body:"# 工作记录\\n\\n资料范围待核对。"})');assert.equal(note.directoryMeta.department,'广东运营中心');assert.equal(note.directoryMeta.confidentiality,'unclassified');await app.goto('#K17?personal='+note.id);assert.match(q('[data-k9-confidentiality]').textContent,/待定级/);assert.equal(E('SenlyKnowledgeV7.enterpriseRecords().some(r=>r.noteId==='+JSON.stringify(note.id)+')'),false);
    });
    await test('unknown enterprise imports use explicit metadata defaults and remain outside published enterprise results',async()=>{
      await role('governance');const imported=J('SenlyKnowledgeV2.core.importDraft({title:"新来源登记",fileName:"新来源登记.md",sourceId:"SRC-V9-UNKNOWN",body:"# 新来源登记\\n\\n等待核查来源。",owner:"陈嘉宁"})');assert.equal(imported.directoryMeta.department,'归属待确认');assert.equal(imported.directoryMeta.confidentiality,'unclassified');await app.goto('#K03?document='+imported.noteId);assert.equal(q('[data-k9-department]').dataset.k9Department,'归属待确认');assert.match(q('[data-k9-confidentiality]').textContent,/待定级/);assert.equal(E('SenlyKnowledgeV7.enterpriseRecords().some(r=>r.noteId==='+JSON.stringify(imported.noteId)+')'),false);
    });
    await test('older stored contribution records gain directory metadata without rewriting frozen submissions or versions',async()=>{
      const migrated=await createApp();try{const source=migrated.evaluate('JSON.stringify(SenlyKnowledgeV7.state().submissions.map(s=>s.snapshot))'),published=migrated.evaluate('JSON.stringify(SenlyKnowledgeV7.state().publications.map(p=>p.versions))');migrated.evaluate('(()=>{const s=SenlyKnowledgeV7.state();delete s.directoryVersion;s.personal.forEach(p=>delete p.directoryMeta);s.submissions.forEach(p=>delete p.directoryMeta);s.publications.forEach(p=>delete p.directoryMetadata);SenlyKnowledgeV7.state();})()');assert.equal(migrated.evaluate('JSON.stringify(SenlyKnowledgeV7.state().submissions.map(s=>s.snapshot))'),source);assert.equal(migrated.evaluate('JSON.stringify(SenlyKnowledgeV7.state().publications.map(p=>p.versions))'),published);assert(migrated.evaluate('SenlyKnowledgeV7.state().publications.every(p=>p.directoryMetadata[p.currentVersionId])'));assert.equal(migrated.errors.length,0);}finally{migrated.dom.window.close();}
    });
    await test('original source text, publications, Calls and the period ledger survive all filter and contribution operations',()=>checkOriginals());
    await test('metadata labels use text as well as color and scoped responsive styles without changing brand assets',()=>{
      const css=fs.readFileSync(path.join(app.root,'knowledge-workspace-v7.css'),'utf8');assert(css.includes('.k9-confidentiality.is-confidential'));assert(css.includes('.k9-filter-field'));assert(css.includes('@media(max-width:600px)'));assert(!/url\(/.test(css));assert.equal(d.querySelector('[data-k9-confidentiality]')?.getAttribute('data-k9-confidentiality'),'unclassified');assert.match(q('[data-k9-confidentiality]').textContent,/保密等级：待定级/);
    });
    await test('knowledge metadata and form interactions produce no uncaught DOM errors',()=>assert.deepEqual(app.errors,[]));
  }finally{
    const report={suite:'knowledge-v9',method:'Node/jsdom DOM and real local forms, history navigation, immutable v8 source hashes and role access matrices; no browser visual or production IAM validation',testedAt:new Date().toISOString(),sourceBodies:baseline.sourceCount,publishedSourceSnapshots:baseline.publishedSources,publishedContributionSnapshots:baseline.contributionCount,passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,baselineHashes:{calls:baseline.callsHash,ledger:baseline.ledgerHash},uncaught:app.errors,results};fs.writeFileSync(path.join(app.root,'tests/knowledge-v9-results.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({passed:report.passed,failed:report.failed,uncaught:app.errors}));if(report.failed||app.errors.length)process.exitCode=1;app.dom.window.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
