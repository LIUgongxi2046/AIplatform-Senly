'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const {createApp}=require('./dom-harness.cjs');

(async()=>{
 const a=await createApp(),w=a.w,d=w.document,E=a.evaluate,results=[];
 const read=expr=>JSON.parse(E('JSON.stringify('+expr+')'));
 const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
 const query=selector=>{const node=d.querySelector(selector);assert(node,'Missing '+selector);return node;};
 const sha=value=>crypto.createHash('sha256').update(value).digest('hex');
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
 const role=async value=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(value)+')');await tick();};
 const navigate=async hash=>{await a.goto(hash);assert.equal(E('active.screen_id'),hash.split('?')[0]);};
 const clickRoute=async(selector,expected)=>{
  const node=query(selector),target=node.getAttribute('href');assert(target,'Expected anchor');
  await new Promise((resolve,reject)=>{const done=()=>{if(w.location.hash===target && E('active.screen_id')===expected){clearTimeout(timer);w.removeEventListener('hashchange',done);resolve();}};const timer=setTimeout(()=>{w.removeEventListener('hashchange',done);reject(new Error('Route not completed: '+target));},3000);w.addEventListener('hashchange',done);node.click();done();});
 };
 const submit=async selector=>{query(selector).requestSubmit();await tick();};
 const editorSave=async(id,suffix)=>{await navigate('K17?personal='+id);const form=query('[data-k7-form="personal"]');form.elements.body.value+=suffix;await submit('[data-k7-form="personal"]');};
 const published=()=>E('JSON.stringify(SenlyKnowledgeV2.core.allDocuments().filter(r=>r.versions.length).map(r=>({id:r.id,noteId:r.noteId,versions:r.versions,publishedVersionId:r.publishedVersionId,withdrawn:r.withdrawn})))');
 const baseline={published:published(),calls:E('JSON.stringify(SenlyBusinessV2.allCalls())'),ledger:E('JSON.stringify(SenlyPeopleV4.ledger())')};
 let employeeSubmission,newVersionSubmission,developerSubmission,employeePublication,firstPublishedSnapshot,projectSearch;

 await test('七个新增知识页面登记完整，个人、上报和发布记录分别保存',()=>{
  assert.equal(E('typeof SenlyKnowledgeV7'),'object');
  for(const id of ['K15','K16','K17','K18','K19','K20','K21']){assert(E('!!byId['+JSON.stringify(id)+']'));assert(E('!!PAGE_DATA['+JSON.stringify(id)+']'));}
  assert.equal(E('SenlyKnowledgeV7.state().personal.length'),16);assert.equal(E('SenlyKnowledgeV7.state().submissions.length'),11);assert.equal(E('SenlyKnowledgeV7.state().publications.length'),4);
  assert.equal(new Set(read('SenlyKnowledgeV7.state().personal.map(d=>d.id)')).size,16);
 });
 await test('业务知识菜单分为我的知识、我的上报、企业知识，标题及权限可见',async()=>{
  await role('employee');await navigate('K01');assert.equal(d.querySelectorAll('.k7-table tbody tr').length,8);assert.match(d.querySelector('main').textContent,/个人知识仅本人编辑/);assert.match(d.querySelector('main').textContent,/企业知识按授权查阅/);
  assert.deepEqual(read('SenlyKnowledgeV7.navigation("K01").map(x=>x.id)'),['K01','K15','K16']);assert.equal(E('SenlyKnowledgeV7.breadcrumbs("K01")[0].label'),'知识空间');
 });
 await test('我的知识每张统计卡有明确列表和筛选下钻',async()=>{
  await navigate('K01');const cards=[...d.querySelectorAll('.k7-metric')];assert.equal(cards.length,4);for(const card of cards)assert.match(card.getAttribute('href'),/^#K(01|15)\?status=/);
  await clickRoute('.k7-metric[href="#K15?status=pending"]','K15');assert.equal(d.querySelectorAll('.k7-table tbody tr').length,2);assert(d.querySelector('[data-k7-filter="pending"]').getAttribute('aria-pressed')==='true');
 });
 await test('开发角色只显示本人的8份知识及5次上报',async()=>{
  await role('developer');await navigate('K01');assert.equal(d.querySelectorAll('.k7-table tbody tr').length,8);assert.match(d.querySelector('main').textContent,/Agent 发布变更清单/);assert.doesNotMatch(d.querySelector('.k7-table').textContent,/经营日报人工补录要点/);
  await navigate('K15?status=all');assert.equal(d.querySelectorAll('.k7-table tbody tr').length,5);assert(E('SenlyKnowledgeV7.personalRecords().every(d=>d.owner==="赵诚")'));
 });
 await test('业务与开发都不能通过个人ID或上报ID读取另一人的资料',async()=>{
  await role('employee');await navigate('K17?personal=PK-DEV-001');assert.match(d.querySelector('main').textContent,/当前账户无法访问/);assert(!d.querySelector('[data-k7-form="personal"]'));
  await navigate('K18?submission=SUB-DEV-002-01');assert.match(d.querySelector('main').textContent,/当前账户无法访问/);assert.doesNotMatch(d.querySelector('main').textContent,/MCP 工具幂等响应排查记录/);
  await role('developer');await navigate('K17?personal=PK-EMP-001');assert(!d.querySelector('[data-k7-form="personal"]'));assert.throws(()=>E('SenlyKnowledgeV7.contracts.savePersonal("PK-EMP-001",{body:"changed"})'),/无法访问/);
 });
 await test('显式无效或空对象参数不会回退到第一份资料',async()=>{
  await role('employee');for(const hash of ['K17?personal=missing','K17?personal=','K18?submission=','K18?submission=missing','K19?document=','K19?document=missing','K19?document=operations&version=missing','K19?document=operations&version=']){await navigate(hash);assert.match(d.querySelector('main h1').textContent,/不可用/);assert(!d.querySelector('[data-k7-enterprise-body],[data-k7-form="personal"]'),hash);}
 });
 await test('个人列表实际点击打开同一份编辑稿，保存不改变企业发布正文',async()=>{
  await navigate('K01');query('[data-k7-action="reset"]').click();await tick();await clickRoute('a.table-record[href="#K17?personal=PK-EMP-001"]','K17');
  const before=E('SenlyKnowledgeV7.personalRecords().find(d=>d.id==="PK-EMP-001").revision');const form=query('[data-k7-form="personal"]');form.elements.body.value+='\n\n本轮补充：附上人工补录的原始批次和复核意见。';await submit('[data-k7-form="personal"]');
  assert.equal(E('SenlyKnowledgeV7.personalRecords().find(d=>d.id==="PK-EMP-001").revision'),before+1);assert.equal(published(),baseline.published);assert.equal(w.location.hash,'#K17?personal=PK-EMP-001');
 });
 await test('未保存内容上报先提示保存，避免提交旧正文',async()=>{
  const form=query('[data-k7-form="personal"]'),original=form.elements.body.value;form.elements.body.value+='未保存内容';query('[data-k7-action="submit-open"]').click();await tick();assert.match(d.querySelector('#toast').textContent,/先保存个人修订/);assert(!d.querySelector('[data-k7-form="submit"]'));form.elements.body.value=original;
 });
 await test('个人知识实际表单上报保存固定版本、范围和用途',async()=>{
  query('[data-k7-action="submit-open"]').click();const form=query('[data-k7-form="submit"]');form.elements.purpose.value='用于区域运营复核当日报表与补录依据。';form.elements.audience.value='business';form.elements.confirmed.checked=true;await submit('[data-k7-form="submit"]');await tick();
  employeeSubmission=E('SenlyKnowledgeV7.submissionRecords().find(s=>s.personalId==="PK-EMP-001").id');assert(employeeSubmission);assert.equal(E('SenlyKnowledgeV7.submissionRecords().find(s=>s.id==='+JSON.stringify(employeeSubmission)+').status'),'pending');assert.match(w.location.hash,new RegExp(employeeSubmission));assert.equal(E('SenlyKnowledgeV7.state().publications.length'),4);
 });
 await test('提交后继续编辑个人稿，不改审核人看到的正文快照',async()=>{
  const before=E('JSON.stringify(SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(employeeSubmission)+').snapshot)');await editorSave('PK-EMP-001','\n\n本次个人新增：等待补充下一批来源附件。');
  assert.equal(E('JSON.stringify(SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(employeeSubmission)+').snapshot)'),before);assert(E('Object.isFrozen(SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(employeeSubmission)+').snapshot)'));assert.throws(()=>E('SenlyKnowledgeV7.contracts.submitPersonal("PK-EMP-001",{confirmed:true})'),/已有待审核版本/);
 });
 await test('普通业务/开发身份没有审核表单，操作方法也拒绝审核',async()=>{
  for(const r of ['employee','developer']){await role(r);await navigate('K21?submission='+employeeSubmission);assert(!d.querySelector('[data-k7-form="review"]'));assert.throws(()=>E('SenlyKnowledgeV7.contracts.reviewSubmission('+JSON.stringify(employeeSubmission)+',{decision:"approve",reason:"test",confirmed:true})'),/无法访问/);}
 });
 await test('管理角色按指定上报审核，入库正文来自固定提交版本',async()=>{
  await role('governance');await navigate('K21?submission='+employeeSubmission);assert.match(d.querySelector('.k7-document').textContent,/本轮补充/);assert.doesNotMatch(d.querySelector('.k7-document').textContent,/本次个人新增/);
  const form=query('[data-k7-form="review"]');form.elements.reason.value='已核对原始批次、适用岗位、金额来源和复核字段。';form.elements.confirmed.checked=true;await submit('[data-k7-form="review"]');
  const sub=read('SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(employeeSubmission)+')');assert.equal(sub.status,'approved');assert.equal(sub.decision.reviewer,'陈嘉宁');employeePublication=sub.publishedId;assert(employeePublication);firstPublishedSnapshot=E('JSON.stringify(SenlyKnowledgeV7.state().publications.find(p=>p.id==='+JSON.stringify(employeePublication)+').versions[0])');assert.equal(published(),baseline.published);
 });
 await test('重复处理已完成审核不会再入库或改写原决定',()=>{
  const count=E('SenlyKnowledgeV7.state().publications.find(p=>p.id==='+JSON.stringify(employeePublication)+').versions.length');assert.throws(()=>E('SenlyKnowledgeV7.contracts.reviewSubmission('+JSON.stringify(employeeSubmission)+',{decision:"return",reason:"another",confirmed:true})'),/已经处理/);assert.equal(E('SenlyKnowledgeV7.state().publications.find(p=>p.id==='+JSON.stringify(employeePublication)+').versions.length'),count);
 });
 await test('入库版本的部门查阅范围生效，开发角色不能读取业务专属正文',async()=>{
  await role('employee');await navigate('K19?document='+employeePublication);assert(d.querySelector('[data-k7-enterprise-body]'));assert.doesNotMatch(d.querySelector('[data-k7-enterprise-body]').textContent,/本次个人新增/);
  await role('developer');await navigate('K19?document='+employeePublication);assert(!d.querySelector('[data-k7-enterprise-body]'));assert.match(d.querySelector('main').textContent,/不在这份资料的查阅范围/);
 });
 await test('新修订再次上报另建记录并发布新版本，历史发布快照保留',async()=>{
  await role('employee');newVersionSubmission=E('SenlyKnowledgeV7.contracts.submitPersonal("PK-EMP-001",{audience:"business",effectiveAt:"2026-11-08",expiresAt:"2027-11-07",purpose:"补充下一批资料的复核步骤",confirmed:true}).id');assert.notEqual(newVersionSubmission,employeeSubmission);
  await role('governance');E('SenlyKnowledgeV7.contracts.reviewSubmission('+JSON.stringify(newVersionSubmission)+',{decision:"approve",reason:"新增复核步骤已核对",confirmed:true})');
  const record=read('SenlyKnowledgeV7.state().publications.find(p=>p.id==='+JSON.stringify(employeePublication)+')');assert.equal(record.versions.length,2);assert.equal(record.versions[1].version,'v1.1');assert.equal(JSON.stringify(record.versions[0]),firstPublishedSnapshot);
  await role('employee');await navigate('K19?document='+employeePublication+'&version=v1.0');assert.doesNotMatch(d.querySelector('[data-k7-enterprise-body]').textContent,/本次个人新增/);await navigate('K19?document='+employeePublication+'&version=v1.1');assert.match(d.querySelector('[data-k7-enterprise-body]').textContent,/本次个人新增/);
 });
 await test('撤回仅影响本次审核状态，提交正文与个人资料保留',async()=>{
  await role('employee');const snapshot=E('JSON.stringify(SenlyKnowledgeV7.state().submissions.find(s=>s.id==="SUB-EMP-002-01").snapshot)');await navigate('K18?submission=SUB-EMP-002-01');query('[data-k7-action="withdraw-open"]').click();query('[data-k7-form="withdraw"]').elements.reason.value='需要补充途中温控记录后重新提交';await submit('[data-k7-form="withdraw"]');
  assert.equal(E('SenlyKnowledgeV7.state().submissions.find(s=>s.id==="SUB-EMP-002-01").status'),'withdrawn');assert.equal(E('JSON.stringify(SenlyKnowledgeV7.state().submissions.find(s=>s.id==="SUB-EMP-002-01").snapshot)'),snapshot);assert(E('SenlyKnowledgeV7.personalRecords().some(d=>d.id==="PK-EMP-002")'));
 });
 await test('退回修改保留原意见，修订后重提新记录并关联原上报',async()=>{
  await role('developer');developerSubmission=E('SenlyKnowledgeV7.contracts.submitPersonal("PK-DEV-001",{audience:"developer",effectiveAt:"2026-11-08",expiresAt:"2027-11-07",purpose:"研发发布复核",confirmed:true}).id');
  await role('governance');E('SenlyKnowledgeV7.contracts.reviewSubmission('+JSON.stringify(developerSubmission)+',{decision:"return",reason:"补充测试环境凭证引用清单",confirmed:true})');
  await role('developer');assert.throws(()=>E('SenlyKnowledgeV7.contracts.submitPersonal("PK-DEV-001",{audience:"developer",effectiveAt:"2026-11-08",expiresAt:"2027-11-07",purpose:"研发发布复核",confirmed:true})'),/上次上报一致/);
  await editorSave('PK-DEV-001','\n\n补充：测试环境凭证引用清单已整理，逐项目核对。');const next=read('SenlyKnowledgeV7.contracts.submitPersonal("PK-DEV-001",{audience:"developer",effectiveAt:"2026-11-08",expiresAt:"2027-11-07",purpose:"研发发布复核",confirmed:true})');assert.equal(next.previousSubmissionId,developerSubmission);assert.notEqual(next.id,developerSubmission);assert.equal(E('SenlyKnowledgeV7.state().submissions.find(s=>s.id==='+JSON.stringify(developerSubmission)+').decision.reason'),'补充测试环境凭证引用清单');
 });
 await test('审核人不能通过方法审核自己的提交',async()=>{
  await role('governance');const id=E('SenlyKnowledgeV7.contracts.createPersonal('+JSON.stringify({title:'审核职责交接笔记',body:'# 审核职责\n\n需要另一位审核人复核。'})+').id');const sub=E('SenlyKnowledgeV7.contracts.submitPersonal('+JSON.stringify(id)+',{audience:"company",effectiveAt:"2026-11-08",expiresAt:"2027-11-07",purpose:"交接复核职责",confirmed:true}).id');assert.throws(()=>E('SenlyKnowledgeV7.contracts.reviewSubmission('+JSON.stringify(sub)+',{decision:"approve",reason:"本人复核",confirmed:true})'),/另一位知识审核人/);
 });
 await test('企业目录只读取已发布版本，不呈现未审核企业草稿',async()=>{
  await role('employee');await navigate('K16');assert.doesNotMatch(d.querySelector('.k7-table').textContent,/供应商资质补充材料|体育西店经营日报 · 11月7日/);assert(E('SenlyKnowledgeV7.enterpriseRecords().filter(r=>r.canRead).every(r=>!!r.versionId)'));
  await navigate('K19?document=operations');assert.match(d.querySelector('main').textContent,/当前版本/);assert(!d.querySelector('#note-editor,[data-action="note-save"],#k2-permissions-form,#k2-review-form'));
 });
 await test('已发布企业资料的正文写入、审核、发布、停用均有角色guard',async()=>{
  for(const r of ['employee','developer']){await role(r);for(const expression of ['SenlyKnowledgeV2.updateDraft("operations",{body:"changed"})','SenlyKnowledgeV2.core.updateDraft("operations",{body:"changed"})','SenlyKnowledgeV2.core.requestReview("operations")','SenlyKnowledgeV2.core.publish("operations")','SenlyKnowledgeV2.withdraw("operations","remove")','SenlyKnowledgeV2.core.rebuildIndex("operations")'])assert.throws(()=>E(expression),/企业知识|当前账户/);}
  assert.equal(published(),baseline.published);
 });
 await test('旧企业编辑、审核、权限路由对业务/开发不露出写入表单',async()=>{
  for(const r of ['employee','developer']){await role(r);for(const id of ['K02','K03','K05','K06','K07','K09','K12','K14']){await navigate(id+'?document=operations');assert(d.querySelector('[data-knowledge-v7]'));assert(!d.querySelector('#note-editor,#k2-import-form,#k2-permissions-form,#k2-review-form,#k2-withdraw-form,#k2-pipeline-form'));}}
 });
 await test('旧知识正文深链保留原资料并以只读方式呈现',async()=>{
  await role('employee');await navigate('K04?document=inventory');assert.match(d.querySelector('h1').textContent,/库存异常处理/);assert(d.querySelector('[data-k7-enterprise-body]'));await navigate('K11?document=operations');assert.match(d.querySelector('h1').textContent,/门店运营手册/);assert(!d.querySelector('#note-editor'));
 });
 await test('工作成果文档不误用企业知识修改guard',async()=>{
  await role('developer');E('KnowledgeStudio.state().notes.push({id:"work-v7-test",title:"个人任务成果",folder:"工作文档",tags:"工作成果",body:"# 原始成果",owner:"赵诚"});SenlyKnowledgeV2.core.ensureDocument("work-v7-test")');E('SenlyKnowledgeV2.updateDraft("work-v7-test",{body:"# 已补充个人成果"})');assert.equal(E('SenlyKnowledgeV2.core.ensureDocument("work-v7-test").draft.body'),'# 已补充个人成果');assert.equal(E('SenlyKnowledgeV7.isEnterpriseObject("work-v7-test")'),false);
 });
 await test('企业资料存为个人笔记创建独立对象，引用原版本且不回写企业正文',async()=>{
  await role('developer');await navigate('K19?document=operations');query('[data-k7-action="copy-enterprise"]').click();await tick();const id=new URLSearchParams(w.location.hash.split('?')[1]).get('personal');assert(id);const doc=read('SenlyKnowledgeV7.personalRecords().find(d=>d.id==='+JSON.stringify(id)+')');assert.equal(doc.owner,'赵诚');assert.equal(doc.sourceVersion,'v3.2');assert.match(doc.sourceLocator,/DOC-OPS-202611@v3.2/);assert.equal(published(),baseline.published);
 });
 await test('个人、上报、企业目录的搜索及返回状态分别保留',async()=>{
  await role('employee');await navigate('K01');query('[data-k7-action="reset"]').click();await tick();const form=query('[data-k7-form="search"]');form.elements.query.value='补货包装';await submit('[data-k7-form="search"]');assert.equal(d.querySelectorAll('.k7-table tbody tr').length,1);await clickRoute('.k7-table a.table-record','K17');await clickRoute('.page-head a[href="#K01"]','K01');assert.equal(query('[data-k7-form="search"]').elements.query.value,'补货包装');assert.equal(d.querySelectorAll('.k7-table tbody tr').length,1);
  await role('developer');await navigate('K01');assert.equal(query('[data-k7-form="search"]').elements.query.value,'');
 });
 await test('收藏属于当前身份，列表卡片与收藏明细一致',async()=>{
  await role('employee');await navigate('K19?document=operations');query('[data-k7-action="bookmark"]').click();await tick();await navigate('K16?status=bookmarked');assert.match(d.querySelector('.k7-table').textContent,/门店运营手册/);assert.equal(d.querySelectorAll('.k7-table tbody tr').length,1);
  await role('developer');await navigate('K16?status=bookmarked');assert.match(d.querySelector('.k7-table').textContent,/当前范围没有记录/);
 });
 await test('我的贡献统计下钻到同一员工已审核入库资料，收藏筛选互不覆盖',async()=>{
  await role('employee');await navigate('K16?status=all');const expected=E('SenlyKnowledgeV7.enterpriseRecords().filter(r=>r.canRead && !r.legacy && r.owner==="李晓晴").length');assert.equal(expected,3);
  const card=query('.k7-metric[href="#K16?status=contributed"]');assert.match(card.textContent,new RegExp(String(expected)));await clickRoute('.k7-metric[href="#K16?status=contributed"]','K16');assert.equal(d.querySelectorAll('.k7-table tbody tr').length,expected);assert.match(d.querySelector('.k7-table').textContent,/经营日报人工补录要点/);assert.doesNotMatch(d.querySelector('.k7-table').textContent,/检索引用核查记录/);
 });
 await test('上报确认与日期约束在方法层验证',async()=>{
  await role('employee');const base='{audience:"business",effectiveAt:"2026-11-08",expiresAt:"2027-11-07",purpose:"复核",confirmed:true}';assert.throws(()=>E('SenlyKnowledgeV7.contracts.submitPersonal("PK-EMP-005",{...'+base+',confirmed:false})'),/确认/);assert.throws(()=>E('SenlyKnowledgeV7.contracts.submitPersonal("PK-EMP-005",{...'+base+',effectiveAt:"2027-11-08"})'),/有效的生效日期/);assert.throws(()=>E('SenlyKnowledgeV7.contracts.submitPersonal("PK-EMP-005",{...'+base+',effectiveAt:"2026-02-31"})'),/有效的生效日期/);assert.throws(()=>E('SenlyKnowledgeV7.contracts.submitPersonal("PK-EMP-005",{...'+base+',audience:"public"})'),/企业内/);
 });
 await test('企业正文权限基于组织、岗位和有效期，未授权文档不显示内容',async()=>{
  await role('employee');assert.equal(E('SenlyKnowledgeV7.accessFor("skill").allowed'),false);await navigate('K19?document=skill');assert(!d.querySelector('[data-k7-enterprise-body]'));
  await role('developer');assert.equal(E('SenlyKnowledgeV7.accessFor("skill").allowed'),true);await navigate('K19?document=skill');assert(d.querySelector('[data-k7-enterprise-body]'));
 });
 await test('有效开发项目在知识页保留项目导航与面包屑',async()=>{
  await role('developer');await navigate('K19?project=inventory&document=operations');const chain=read('SenlyKnowledgeV7.breadcrumbs("K19")');assert.equal(chain[0].id,'D01');assert.match(chain[1].href,/project=inventory/);assert.equal(E('SenlyKnowledgeV7.activeNav("K19")'),'D01');assert.match(d.querySelector('main').textContent,/项目固定 v3.2/);
 });
 await test('项目固定版本不匹配或知识未关联时阻断检索，不借用其他资料',async()=>{
  for(const hash of ['K10?project=daily-report&document=metrics&version=v1.8','K10?project=inventory&document=operations&version=v99','K10?project=inventory&document=operations&version=','K10?project=inventory&document=metrics','K10?project=inventory&document=']){await navigate(hash);assert(query('[data-k7-form="retrieval"] button[type="submit"]').disabled,hash);assert(!d.querySelector('.k7-retrieval-result'));}
  assert.throws(()=>E('SenlyKnowledgeV7.contracts.runProjectRetrieval("daily-report","metrics","v1.8",{question:"经营口径"})'),/版本与项目固定版本不一致/);
 });
 await test('有效项目检索实际执行本地检索规则，并固定授权岗位和版本',async()=>{
  await navigate('K10?project=inventory&document=operations&version=v3.2');const form=query('[data-k7-form="retrieval"]');assert.equal(form.querySelector('button[type="submit"]').disabled,false);assert(!form.elements.role && !form.elements.scope);form.elements.question.value='经营日报核查，退款和统计日期';form.elements.topK.value='3';await submit('[data-k7-form="retrieval"]');
  projectSearch=read('SenlyKnowledgeV7.state().retrievalRuns[0]');assert.equal(projectSearch.projectId,'inventory');assert.equal(projectSearch.actor,'赵诚');assert.equal(projectSearch.noteId,'operations');assert.equal(projectSearch.requestedVersionId,'DOC-OPS-202611@v3.2');assert.equal(projectSearch.role,'运营岗位');assert.equal(projectSearch.scope,'广东运营中心');assert.equal(projectSearch.status,'ready');assert(projectSearch.results.length>0 && projectSearch.results.length<=3);assert(d.querySelector('.k7-retrieval-result'));
 });
 await test('项目检索轨迹能定位同一原文版本，不能跨项目或账户查看记录',async()=>{
  await navigate('K13?project=inventory&document=operations&retrieval='+projectSearch.id);assert.match(d.querySelector('main').textContent,new RegExp(projectSearch.id));assert(d.querySelector('.k7-retrieval-result'));await clickRoute('.k7-retrieval-result a','K19');assert.match(w.location.hash,/project=inventory/);assert.match(w.location.hash,/version=DOC-OPS-202611%40v3.2/);
  await navigate('K13?project=knowledge&document=operations&retrieval='+projectSearch.id);assert.match(d.querySelector('h1').textContent,/不可用/);assert(!d.querySelector('.k7-retrieval-result'));
  await role('employee');await navigate('K13?project=inventory&retrieval='+projectSearch.id);assert(!d.querySelector('.k7-retrieval-result'));assert.throws(()=>E('SenlyKnowledgeV7.contracts.runProjectRetrieval("inventory","operations","v3.2",{question:"核查"})'),/当前角色不能/);
 });
 await test('无效开发项目深链不退回其他项目',async()=>{
  await role('developer');for(const hash of ['K19?project=missing&document=operations','K10?project=missing&document=operations','K13?project=missing','K19?project=&document=operations']){await navigate(hash);assert.match(d.querySelector('main h1').textContent,/不可用/);assert(!d.querySelector('[data-k7-form="retrieval"],[data-k7-enterprise-body]'));}
 });
 await test('个人正文预览不执行HTML脚本或事件属性',async()=>{
  await role('employee');await navigate('K17?personal=PK-EMP-005');query('[data-k7-form="personal"]').elements.body.value='<script>window.unsafeExecuted=true</script>\n<img src="x" onerror="window.unsafeExecuted=true">';query('[data-k7-action="preview-personal"]').click();assert(d.querySelector('#dialog').open);assert(!d.querySelector('#dialog script,#dialog [onerror],#dialog [onclick]'));assert.equal(w.unsafeExecuted,undefined);d.querySelector('#dialog').close();
 });
 await test('审核前后的原企业版本、原Call和员工周期账保持',()=>{
  assert.equal(published(),baseline.published);assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls())'),baseline.calls);assert.equal(E('JSON.stringify(SenlyPeopleV4.ledger())'),baseline.ledger);
 });
 await test('知识新页面及事件未产生未捕获DOM异常',()=>assert.deepEqual(a.errors,[]));
 const report={suite:'knowledge-v7',type:'Node/jsdom events, ownership, immutable submissions, enterprise read-only permissions and project-scoped retrieval; not a browser or production IAM validation',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,initialPersonalRecords:16,initialSubmissions:11,newRegisteredPages:7,baselineHashes:Object.fromEntries(Object.entries(baseline).map(([key,value])=>[key,sha(value)])),uncaught:a.errors,results};
 fs.writeFileSync(path.join(a.root,'tests/knowledge-v7-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));a.w.close();if(report.failed || report.uncaught.length)process.exit(1);
})().catch(error=>{console.error(error);process.exit(1)});
