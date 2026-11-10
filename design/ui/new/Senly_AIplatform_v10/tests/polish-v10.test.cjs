'use strict';
const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');

(async()=>{
 const app=await createApp(),w=app.w,d=w.document,E=app.evaluate,results=[];
 const tick=()=>new Promise(r=>setTimeout(r,0));
 const q=s=>{const el=d.querySelector(s);assert(el,'Missing '+s);return el;};
 const role=async value=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(value)+')');await app.goto('H01');};
 const sha=s=>crypto.createHash('sha256').update(s).digest('hex');
 const original={calls:E('JSON.stringify(SenlyBusinessV2.allCalls())'),ledger:E('JSON.stringify(SenlyPeopleV4.ledger())')};
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
 const docs=[['engineering-code-review','v2.3','代码评审与仓库变更规范','PR-2841'],['engineering-api-contract','v1.8','接口契约与联调规范','24'],['engineering-release-runbook','v3.1','发布与故障处置手册','REL-20261108-017']];

 await test('第十稿使用独立工作记录，不覆盖前稿保存内容',()=>assert.equal(E('storageKey'),'senly-html-v10-20261108'));
 await test('移除时序预测登记页面与主次操作路由',()=>{
  for(const id of ['M09','M10','M11']){assert(!E('!!byId['+JSON.stringify(id)+']'));assert(!E('catalog.some(p=>p.screen_id==='+JSON.stringify(id)+')'));}
  for(const map of ['primaryRoutes','nextRoutes'])for(const [from,to]of Object.entries(E(map))){assert(!['M09','M10','M11'].includes(from));assert(!['M09','M10','M11'].includes(to));}
 });
 await test('三角色菜单和全局搜索不出现已移除的时序预测',async()=>{
  for(const who of ['employee','developer','governance']){await role(who);assert(!q('#sidebar').textContent.includes('时序预测'));d.querySelector('#search-open').click();const input=q('#dialog-search');input.value='时序预测';input.dispatchEvent(new w.Event('input',{bubbles:true}));assert.equal(d.querySelectorAll('#search-results a[href^="#M09"],#search-results a[href^="#M10"],#search-results a[href^="#M11"]').length,0);q('#dialog').close();}
 });
 await test('旧预测书签安全回到模型目录，不形成失效页面',async()=>{
  await role('developer');for(const id of ['M09','M10?forecast=FC-1','M11?forecast=FC-1']){await app.goto(id);assert.equal(E('active.screen_id'),'M01');assert.equal(w.location.hash,'#M01');assert(!q('main').textContent.includes('页面未找到'));}
 });
 await test('存储写入被限制时保持页面操作，不插入环境说明条',async()=>{
  E('window.__originalStorageWrite=Storage.prototype.setItem;Storage.prototype.setItem=function(){throw new DOMException("blocked","SecurityError")};persist();');
  assert.equal(E('saved.volatileStorage'),true);
  for(const who of ['employee','developer','governance']){await role(who);assert.equal(d.querySelectorAll('.volatile-storage-note').length,0);assert.doesNotMatch(q('main').textContent,/浏览器限制了本地保存|关闭页面后可能无法保留|本次操作在当前页面有效/);}
 });
 await test('存储受限时个人知识编辑仍更新当前工作记录且不显示限制提示',async()=>{
  await role('developer');await app.goto('K17?personal=PK-DEV-001');const form=q('[data-k7-form="personal"]');form.elements.body.value+='\n\n## 发布前补充\n核对变更单与同版本评估报告。';form.requestSubmit();await tick();assert(E('SenlyKnowledgeV7.personalRecords().find(d=>d.id==="PK-DEV-001").body.includes("核对变更单与同版本评估报告")'));assert.doesNotMatch(q('main').textContent,/本地保存|关闭页面后可能无法保留/);E('Storage.prototype.setItem=window.__originalStorageWrite;delete window.__originalStorageWrite;persist();');
 });
 for(const [id,version,title,evidence]of docs)await test('研发资料固定版本可查阅：'+title,async()=>{
  await role('developer');const record=E('SenlyKnowledgeV2.core.ensureDocument('+JSON.stringify(id)+')');assert.equal(E('SenlyKnowledgeV2.core.published(SenlyKnowledgeV2.core.ensureDocument('+JSON.stringify(id)+')).version'),version);assert(record.versions.length);
  await app.goto('K19?document='+id+'&version='+version);assert(q('[data-k7-enterprise-body]').textContent.includes(evidence));assert(q('h1').textContent.includes(title));assert(!d.querySelector('[data-k7-form="personal"],[data-k7-form="review"]'));assert(q('main').textContent.includes('AI 平台研发组'));
 });
 await test('企业知识可按技术研发分类筛选，分类计数与正文一致',async()=>{
  await role('developer');await app.goto('K16?category='+encodeURIComponent('技术研发'));
  const links=[...d.querySelectorAll('.k7-table tbody a[href^="#K19?"]')].map(a=>a.getAttribute('href'));
  for(const [id]of docs)assert(links.some(h=>new URLSearchParams(h.split('?')[1]).get('document')===id),id);
  assert.equal(d.querySelectorAll('.k7-table tbody tr').length,3);
 });
 await test('业务角色不能读取研发限定知识；管理角色可以复核同一发布版本',async()=>{
  for(const who of ['employee','governance']){await role(who);for(const [id,version]of docs){await app.goto('K19?document='+id+'&version='+version);if(who==='employee'){assert(!d.querySelector('[data-k7-enterprise-body]'));assert.match(q('main').textContent,/范围|权限|不可用/);}else assert(q('[data-k7-enterprise-body]'));}}
 });
 await test('原Call与周期账初始哈希仍与已交付第七稿一致',()=>{
  const baseline=JSON.parse(fs.readFileSync(path.join(app.root,'baseline-evidence/v7/data-preservation-v7.json'),'utf8')).results;
  assert.equal(sha(original.calls),baseline.find(x=>x.name==='calls').v7Sha256);assert.equal(sha(original.ledger),baseline.find(x=>x.name==='usageLedger').v7Sha256);
 });
 await test('知识查阅和页面调整不改写原Call与周期账',()=>{assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls())'),original.calls);assert.equal(E('JSON.stringify(SenlyPeopleV4.ledger())'),original.ledger);});
 await test('整个专项无未捕获DOM异常',()=>assert.deepEqual(app.errors,[]));
 const report={suite:'polish-v10',method:'Node/jsdom operations, access scope and immutable ledger checks; no browser rendering',testedAt:new Date().toISOString(),passed:results.filter(x=>x.status==='PASS').length,failed:results.filter(x=>x.status==='FAIL').length,results,uncaught:app.errors};
 fs.writeFileSync(path.join(app.root,'tests/polish-v10-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({...report,results:results.filter(x=>x.status==='FAIL')},null,2));w.close();if(report.failed||app.errors.length)process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
