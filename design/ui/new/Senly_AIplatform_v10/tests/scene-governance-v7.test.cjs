'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const {createApp}=require('./dom-harness.cjs');

(async()=>{
  const app=await createApp(),E=app.evaluate,w=app.w,d=w.document,results=[];
  const read=expression=>JSON.parse(E('JSON.stringify('+expression+')'));
  const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
  const node=selector=>{const found=d.querySelector(selector);assert(found,'Missing '+selector);return found;};
  const role=async value=>{E('SenlyExperienceV3.switchRole('+JSON.stringify(value)+')');await tick();};
  const go=async route=>{await app.goto(route);assert.equal(E('active.screen_id'),route.split('?')[0]);};
  const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
  const clickRoute=async selector=>{const el=node(selector),target=el.getAttribute('href');assert(target);el.click();await tick();await tick();assert.equal(w.location.hash,target);return target;};
  const submit=async selector=>{node(selector).requestSubmit();await tick();await tick();};
  const source=()=>E('JSON.stringify({scenes:SenlyScenarioV4.state().scenes,evidence:DEMO.datasets.evidence.rows,acceptance:DEMO.datasets.acceptance.rows,assertions:STUDIO_CONFIG.B25,cohort:SenlyBusinessV2.state().cohort,requests:SenlyWorkspaceV7.state().requests,calls:SenlyBusinessV2.allCalls(),ledger:SenlyPeopleV4.ledger()})');
  const baseline=source();let addedEvidence,addedAcceptance,inventoryAcceptance;

  await test('B28在目录、byId、PAGE_DATA注册，旧场景与REQ各自有根',()=>{
    assert.equal(E('typeof SenlySceneGovernanceV7'),'object');assert(E('!!byId.B28&&!!PAGE_DATA.B28'));assert.equal(E('catalog.filter(p=>p.screen_id==="B28").length'),1);
    for(const id of ['B03','B04','B06','B11','B15'])assert.equal(E('byId.'+id+'.parent'),'B28');assert.equal(E('byId.B02.parent'),'B01');assert.equal(E('byId.B27.parent'),'B01');
    assert.deepEqual(read('SenlySceneGovernanceV7.scenes().map(s=>s.id)'),['SCENE-REPORT','SCENE-INVENTORY','SCENE-PHARMACY','SCENE-MEMBER','SCENE-SUPPLIER']);
  });
  await test('场景建设只对管理角色开放，直接方法同样检查角色',async()=>{
    for(const who of ['employee','developer']){await role(who);await go('B28');assert.match(node('main h1').textContent,/管理岗位/);assert(!d.querySelector('[data-scene7-form]'));assert.throws(()=>E('SenlySceneGovernanceV7.contracts.addEvidence({sceneId:"SCENE-INVENTORY"})'),/当前角色/);}
  });
  await test('场景目录复用全部五个原业务场景，能实际点击进入库存对象',async()=>{
    await role('governance');await go('B28');assert.equal(d.querySelectorAll('main tbody tr').length,5);await clickRoute('a[href="#B03?scene=SCENE-INVENTORY"]');assert.equal(node('main h1').textContent,'库存异常助手');assert.match(node('main').textContent,/广东 48 家门店 \/ 2 个中心仓/);assert.match(node('main').textContent,/64 \/ 64/);assert.doesNotMatch(node('main').textContent,/118 \/ 120/);
  });
  await test('无scene时选择对象，空或无效scene不回退首场景',async()=>{
    await go('B03');assert.equal(node('main h1').textContent,'选择建设场景');for(const value of ['', 'NOT-A-SCENE']){await go('B03?scene='+value);assert.match(node('main h1').textContent,/不可用/);assert(!d.querySelector('[data-scene7-select]'));}
  });
  await test('场景二级导航与面包屑携带同一scene，对象同级页保留单一返回',async()=>{
    await go('B04?scene=SCENE-MEMBER');assert.equal(E('SenlyNavigationV7.activeNav()'),'B28');const crumbs=read('SenlySceneGovernanceV7.breadcrumbs("B04")');assert.equal(crumbs[0].id,'B28');assert.equal(crumbs[1].label,'会员服务助手');assert.match(crumbs[1].href,/SCENE-MEMBER/);assert(!crumbs.some(c=>c.id==='B01'));
    for(const item of read('SenlySceneGovernanceV7.navigation("B04")'))assert.match(item.href,/scene=SCENE-MEMBER/);assert.equal(d.querySelectorAll('.nav7-back').length,1);assert.equal(d.querySelector('.nav7-back').getAttribute('href'),'#B28');assert.equal(node('.page-breadcrumb a[href="#B03?scene=SCENE-MEMBER"]').getAttribute('href'),'#B03?scene=SCENE-MEMBER');
  });
  await test('场景切换重定向同一级，不保留前一场景对象或表单值',async()=>{
    await go('B05?scene=SCENE-INVENTORY');const select=node('[data-scene7-select]');select.value='SCENE-SUPPLIER';select.dispatchEvent(new w.Event('change',{bubbles:true}));await tick();await tick();assert.equal(w.location.hash,'#B05?scene=SCENE-SUPPLIER');assert.match(node('main').textContent,/供应商资质核查/);assert.match(node('main').textContent,/79/);assert.equal(node('[name="valueScore"]').value,'');
  });
  await test('B04登记证据是正确弹窗，保存后只进入原场景证据目录',async()=>{
    await go('B04?scene=SCENE-INVENTORY');node('[data-scene7-action="evidence-new"]').click();const form=node('[data-scene7-form="evidence"]');assert.equal(form.elements.sceneId.value,'SCENE-INVENTORY');Object.entries({title:'批次冻结核查补充材料',source:'ERP / INV-V4-4104',version:'v1.2',locator:'复核附件第 2 页',checkedAt:'2026-11-08',status:'待核查',note:'补齐冻结批次与审批单位的原始材料，等待责任人复核。'}).forEach(([key,value])=>form.elements[key].value=value);await submit('[data-scene7-form="evidence"]');assert.equal(w.location.hash,'#B04?scene=SCENE-INVENTORY');addedEvidence=read('SenlySceneGovernanceV7.state().evidence.at(-1)');assert.equal(addedEvidence.sceneId,'SCENE-INVENTORY');assert.equal(addedEvidence.status,'待核查');assert(E('Object.isFrozen(SenlySceneGovernanceV7.state().evidence.at(-1))'));assert.match(node('main').textContent,/批次冻结核查补充材料/);
  });
  await test('新证据不泄露到其他场景，原未绑定资料保留在全局目录',async()=>{
    await go('B04?scene=SCENE-MEMBER');assert.doesNotMatch(node('main').textContent,/批次冻结核查补充材料|包装整数变化/);assert.match(node('main').textContent,/渠道延迟回执/);await go('B04');assert.equal(E('SenlySceneGovernanceV7.evidenceRecords().length'),E('DEMO.datasets.evidence.rows.length')+1);assert.match(node('main').textContent,/尚未关联建设场景/);
  });
  await test('证据契约拒绝无效场景、无效日期和未填写依据',()=>{
    const fields={sceneId:'SCENE-INVENTORY',title:'test',source:'ERP',version:'v1',locator:'body',checkedAt:'2026-11-08',status:'待核查',note:'依据'};
    assert.throws(()=>E('SenlySceneGovernanceV7.contracts.addEvidence('+JSON.stringify({...fields,sceneId:'missing'})+')'),/场景编号/);
    assert.throws(()=>E('SenlySceneGovernanceV7.contracts.addEvidence('+JSON.stringify({...fields,checkedAt:'2026-02-31'})+')'),/日期/);
    assert.throws(()=>E('SenlySceneGovernanceV7.contracts.addEvidence('+JSON.stringify({...fields,note:''})+')'),/完整填写/);
  });
  await test('评分表填写后追加固定核查记录，不修改原就绪评分或自动进入REQ',async()=>{
    await go('B05?scene=SCENE-INVENTORY');const form=node('[data-scene7-form="review"]');Object.entries({valueScore:'28',dataScore:'24',frequencyScore:'20',deliveryScore:'18',evidence:addedEvidence.id,reason:'逐项对照库存冻结样本，补充回执核查。'}).forEach(([key,value])=>form.elements[key].value=value);form.elements.verified.checked=true;await submit('[data-scene7-form="review"]');assert.equal(w.location.hash,'#B05?scene=SCENE-INVENTORY');const review=read('SenlySceneGovernanceV7.state().reviews.at(-1)');assert.equal(review.sceneId,'SCENE-INVENTORY');assert.equal(review.sourceVersion,'v1.8.2');assert.equal(review.actor,'陈嘉宁');assert.equal(E('SenlySceneGovernanceV7.scenes().find(s=>s.id==="SCENE-INVENTORY").score'),86);assert(E('Object.isFrozen(SenlySceneGovernanceV7.state().reviews.at(-1).fields)'));await go('B05?scene=SCENE-REPORT');assert.doesNotMatch(node('main').textContent,/逐项对照库存冻结样本/);
  });
  await test('评分方法拒绝超限数值及未确认结论',()=>{
    const fields={valueScore:'31',dataScore:'20',frequencyScore:'20',deliveryScore:'20',evidence:'EVI-INV-v2.3',reason:'复核依据',verified:true};assert.throws(()=>E('SenlySceneGovernanceV7.contracts.saveReview("B05","SCENE-INVENTORY",null,'+JSON.stringify(fields)+')'),/有效范围/);assert.throws(()=>E('SenlySceneGovernanceV7.contracts.saveReview("B05","SCENE-INVENTORY",null,'+JSON.stringify({...fields,valueScore:'20',verified:false})+')'),/确认/);
  });
  await test('原验收目录与48条固定断言集各有稳定ID，没有将未绑定项目默认归入日报',()=>{
    assert.equal(E('SenlySceneGovernanceV7.acceptances().length'),E('DEMO.datasets.acceptance.rows.length')+1);const list=read('SenlySceneGovernanceV7.acceptances()');assert.equal(new Set(list.map(r=>r.id)).size,list.length);assert.equal(list.find(r=>r.title==='任务恢复验收').sceneId,null);assert.equal(list.find(r=>r.id==='ACCEPT-20261108-v1').assertions.length,48);inventoryAcceptance=list.find(r=>r.title==='库存异常 v1.8.2');assert.equal(inventoryAcceptance.sceneId,'SCENE-INVENTORY');
  });
  await test('验收详情携带正确对象范围，错误scene或acceptance被拒绝',async()=>{
    await go('B13?scene=SCENE-INVENTORY&acceptance='+inventoryAcceptance.id);assert.match(node('main').textContent,/审批 \/ 回执 \/ 分批履约/);assert.match(node('main').textContent,/7 项待业务验收/);assert.doesNotMatch(node('main').textContent,/118 项通过/);for(const route of ['B13?scene=SCENE-MEMBER&acceptance='+inventoryAcceptance.id,'B13?acceptance=','B13?acceptance=missing']){await go(route);assert.match(node('main h1').textContent,/不可用/);assert(!d.querySelector('[data-scene7-form="review"]'));}
  });
  await test('只传明确验收ID可恢复所属场景，面包屑与地址一致',async()=>{
    await go('B13?acceptance='+inventoryAcceptance.id);assert.equal(new URLSearchParams(w.location.hash.split('?')[1]).get('scene'),'SCENE-INVENTORY');assert(read('SenlySceneGovernanceV7.breadcrumbs("B13")').some(c=>c.label==='库存异常助手'));
  });
  await test('新建验收任务集真实提交后为待执行，样本数不冒充完成数',async()=>{
    await go('B12?scene=SCENE-INVENTORY');const form=node('[data-scene7-form="acceptance"]');Object.entries({title:'冻结批次复核任务集 v1.0',scope:'广州 8 家门店 / 冻结库存',owner:'陈嘉宁',sourceVersion:'v1.8.2',sampleCount:'24',environment:'验收环境',source:'质量样本目录 / INV-FROZEN-24，限内部核查',criteria:'包含正常可售、冻结、跨仓和未知回执四类分支。'}).forEach(([key,value])=>form.elements[key].value=value);form.elements.verified.checked=true;await submit('[data-scene7-form="acceptance"]');addedAcceptance=read('SenlySceneGovernanceV7.state().acceptances.at(-1)');assert.equal(addedAcceptance.status,'待执行');assert.equal(addedAcceptance.sampleCount,24);assert.match(w.location.hash,new RegExp('acceptance='+addedAcceptance.id));assert.match(node('main').textContent,/待执行/);assert.equal(addedAcceptance.assertions,undefined);
  });
  await test('原验收结果的核查记录不改变原完成数或运行状态',async()=>{
    await go('B13?scene=SCENE-INVENTORY&acceptance='+inventoryAcceptance.id);const form=node('[data-scene7-form="review"]');form.elements.decision.value='补充执行证据';form.elements.result.value='7 项待验收，保留原请求编号并补齐执行回执。';form.elements.evidence.value='EVI-INV-v2.3';form.elements.reason.value='原有终态和未完成项保持，等待原系统资料。';form.elements.verified.checked=true;await submit('[data-scene7-form="review"]');assert.equal(read('SenlySceneGovernanceV7.acceptances().find(r=>r.id==='+JSON.stringify(inventoryAcceptance.id)+')').status,'7 项待业务验收');assert.equal(read('SenlySceneGovernanceV7.state().reviews.at(-1)').acceptanceId,inventoryAcceptance.id);
  });
  await test('B25固定48断言可筛选和分页，原结果待执行保持',async()=>{
    await go('B25?scene=SCENE-REPORT&acceptance=ACCEPT-20261108-v1');assert.equal(d.querySelectorAll('main .metric').length,4);assert.match(node('main').textContent,/48/);assert.equal(d.querySelectorAll('[data-scene7-action="assertion-note"]').length,12);await clickRoute('a.metric[href*="status=%E5%BE%85%E6%89%A7%E8%A1%8C"]');assert.equal(d.querySelectorAll('[data-scene7-action="assertion-note"]').length,6);assert(!d.querySelector('[data-action="studio-add-row"]'));
  });
  await test('逐条备注追加独立核查记录，不改原断言结果',async()=>{
    node('[data-scene7-action="assertion-note"]').click();const form=node('[data-scene7-form="assertion"]');form.elements.status.value='需补证据';form.elements.note.value='请补齐 AC-001 的原始输入与执行环境凭证。';await submit('[data-scene7-form="assertion"]');const note=read('SenlySceneGovernanceV7.state().annotations.at(-1)');assert.equal(note.assertionId,'AC-001');assert.equal(note.original[5],'待执行');assert.equal(E('STUDIO_CONFIG.B25.rows[0][5]'),'待执行');assert.match(node('main').textContent,/请补齐 AC-001/);await go('B13?scene=SCENE-REPORT&acceptance=ACCEPT-20261108-v1');assert.match(node('main').textContent,/请补齐 AC-001/);
  });
  await test('全组合业务统计不冒充当前场景数据，五类明细与同一台账计数一致',async()=>{
    await go('B15?scene=SCENE-INVENTORY');assert.match(node('main').textContent,/以下数值仍为全组合统计/);assert.equal(d.querySelectorAll('a.metric').length,4);const all=read('SenlyBusinessV2.state().cohort');const checks={eligible:r=>r.eligible,ai:r=>r.eligible&&r.ai,adopted:r=>r.eligible&&r.ai&&r.adopted,completed:r=>r.eligible&&r.completed,quality:r=>r.eligible&&r.completed&&r.qualityAccepted};for(const [key,filter]of Object.entries(checks)){await go('B16?scene=SCENE-INVENTORY&scope=portfolio&metric='+key);assert.match(node('.work7-filters').textContent,new RegExp(all.filter(filter).length+' 条记录'));assert.equal(E('SenlyNavigationV7.activeNav()'),'B28');}
  });
  await test('业务统计下钻原记录后保留原Run编号，不构造不存在的执行页面',async()=>{
    await go('B16?metric=quality');node('[data-scene7-action="cohort-detail"]').click();assert.match(node('#dialog-content').textContent,/BIZ-202611-0001/);assert.match(node('#dialog-content').textContent,/RUN-COHORT-0001/);assert(!d.querySelector('#dialog-content a[href*="RUN-COHORT-0001"]'));d.querySelector('#dialog').close();
  });
  await test('场景子页链接不再包含B01新需求或B02提交表',async()=>{
    for(const id of ['B03','B04','B05','B06','B07','B08','B09','B10','B11','B12','B15','B16','B17','B18']){await go(id+'?scene=SCENE-INVENTORY');assert(d.querySelector('[data-scene-v7]'));assert(!d.querySelector('[data-scene-v7] a[href^="#B01"],[data-scene-v7] a[href^="#B02"]'),id);assert.equal(read('SenlySceneGovernanceV7.navigation('+JSON.stringify(id)+').filter(n=>n.active)').length,1,id+' active tab');}
    await go('B28?scene=SCENE-INVENTORY');assert.equal(read('SenlySceneGovernanceV7.navigation("B28").find(n=>n.active)').id,'B28');
  });
  await test('建设记录的其他表单使用当前场景字段，提交不会触发旧全局complete',async()=>{
    await go('B08?scene=SCENE-SUPPLIER');const form=node('[data-scene7-form="review"]');assert.equal(form.elements.owner.value,'王静');assert.equal(form.elements.budget.value,'1800');form.elements.maintenance.value='采购集成研发组 / 平台服务组';form.elements.budgetEvidence.value='场景预算核查记录，费用以原采购依据确认';form.elements.reason.value='补充采购材料责任交接';form.elements.verified.checked=true;await submit('[data-scene7-form="review"]');assert.equal(w.location.hash,'#B08?scene=SCENE-SUPPLIER');assert.match(node('main').textContent,/补充采购材料责任交接/);
  });
  await test('新REQ需求页面仍由WorkspaceV7管理，不混入场景',async()=>{
    await go('B01');assert(d.querySelector('[data-workspace-v7]'));assert(!d.querySelector('[data-scene-v7]'));assert(read('SenlyWorkspaceV7.navigation("B01")').every(item=>!['B06','B11','B15','B28'].includes(item.id)));await go('B27?request=REQ-202611-0001');assert.match(node('main').textContent,/日报跨日退款核对/);assert.equal(E('SenlyNavigationV7.activeNav()'),'B01');
  });
  await test('重复setup不新增页面、不重置已保存记录',()=>{
    const before=E('SenlySceneGovernanceV7.state().reviews.length');E('SenlySceneGovernanceV7.setup()');assert.equal(E('SenlySceneGovernanceV7.state().reviews.length'),before);assert.equal(E('catalog.filter(p=>p.screen_id==="B28").length'),1);
  });
  await test('原场景、证据、验收、48断言、REQ、周期账与Call全文保持',()=>assert.equal(source(),baseline));
  await test('场景页面及事件未产生未捕获异常',()=>assert.deepEqual(app.errors,[]));
  const report={suite:'scene-governance-v7',method:'Node/jsdom targeted navigation, forms and source immutability; not a browser visual or backend acceptance test',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,sourceHash:crypto.createHash('sha256').update(baseline).digest('hex'),errors:app.errors,results};
  fs.writeFileSync(path.join(app.root,'tests/scene-governance-v7-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));w.close();if(report.failed||report.errors.length)process.exit(1);
})().catch(error=>{console.error(error);process.exit(1)});
