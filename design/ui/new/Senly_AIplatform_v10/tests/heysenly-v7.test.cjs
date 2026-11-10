'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createApp}=require('./hey-v3-dom-harness.cjs');

(async()=>{
 const a=await createApp(),w=a.w,d=w.document,E=a.evaluate,results=[];
 const read=code=>JSON.parse(E('JSON.stringify('+code+')'));
 const q=selector=>{const node=d.querySelector(selector);assert(node,'Missing '+selector);return node;};
 const click=selector=>{const node=q(selector);assert(!node.disabled,'Disabled '+selector);node.click();return node;};
 const state=()=>E('SenlyHeyV3.state()');
 const list=options=>read('SenlyHeyV3.recentActivity('+JSON.stringify(options||{})+')');
 const current=()=>list().find(record=>record.id===state().case.activityId);
 const change=(label,value)=>{const node=q('[aria-label="'+label+'"]');if(typeof value==='boolean')node.checked=value;else node.value=value;node.dispatchEvent(new w.Event('input',{bubbles:true}));return node;};
 const send=text=>{const form=q('.hey-v3-case-dialog [data-hey-text-form]');form.querySelector('textarea').value=text;form.requestSubmit();};
 const check=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});console.log('PASS '+name);}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error('FAIL '+name+'\n'+error.stack);}};
 const originalCases=E('JSON.stringify(SenlyBusinessV2.state().cases)'),originalCalls=E('JSON.stringify(SenlyBusinessV2.allCalls())'),originalLedger=E('JSON.stringify(SenlyPeopleV4.ledger())');
 const css=fs.readFileSync(path.join(a.root,'heysenly-v3.css'),'utf8');

 await a.goto('Y01');
 await check('语音首页保持四个入口，不提前打开软件窗口或启动录音朗读',()=>{
  assert.equal(d.querySelectorAll('[data-hey-v3="case"]').length,4);assert.equal(d.querySelectorAll('[data-hey-case-surface]').length,0);assert.equal(state().mic,false);assert.equal(state().speech,false);assert.equal(list().length,0);
 });
 const themes={Y16:'wps',Y17:'erp',Y18:'video',Y19:'tax'};
 let guidedSteps=0;
 for(const [scene,theme] of Object.entries(themes)){
  await a.goto(scene);
  await check(scene+' 具有独立软件主题、原文件标题和右侧完整用户问题',()=>{
   const surface=q('[data-hey-case-surface]');assert.equal(surface.dataset.hey7App,theme);assert(surface.classList.contains('hey7-app-'+theme));
   assert(q('.hey7-window-file').textContent.includes(state().case.info.file));
   const question=q('[data-hey7-question]');assert(question.closest('.hey-v3-guide'));assert(!surface.contains(question));assert(question.textContent.length>=30);
   assert.equal(question.textContent,current().question);assert.equal(current().questionOrigin,'scene-entry');assert.equal(current().scene,scene);assert.equal(current().stepCount,scene==='Y19'?7:4);
   assert(q('.hey-v3-case-input').open);assert.equal(state().mic,false);assert.equal(state().speech,false);
  });
  await check(scene+' 全部讲解步骤均置于被框选区域，原IP头部随目标移动且保留控件',()=>{
   for(let i=0;i<(scene==='Y19'?7:4);i++){
    const c=state().case,target=q('#'+c.info.steps[i][2]),note=q('[data-hey7-inline-explanation]'),ring=q('.hey-v3-target-ring'),cursor=q('[data-hey7-ip-cursor]');
    assert.equal(c.step,i);assert(!target.closest('[hidden]'));assert(!note.hidden);assert(!ring.hidden);
    assert.equal(note.querySelector('p').textContent,c.info.steps[i][1]);assert.equal(note.dataset.targetId,target.id);assert.equal(ring.dataset.targetId,target.id);assert.equal(cursor.dataset.targetId,target.id);
    assert(note.parentElement.contains(target));assert(note.parentElement.classList.contains('hey7-guided-region'));
    assert(target.getAttribute('aria-describedby').split(' ').includes(note.id));assert.equal(d.querySelectorAll('[data-hey7-inline-explanation]').length,1);
    assert.equal(cursor.querySelector('img').getAttribute('src'),'assets/master/ip-head.png');assert.equal(cursor.querySelectorAll('svg').length,0);assert.equal(ring.getAttribute('aria-hidden'),'true');
    assert.equal(ring.querySelector('.hey7-step-badge').textContent,String(i+1));guidedSteps++;
    if(i<(scene==='Y19'?6:3))click('[data-hey-v3="next"]');
   }
  });
 }
 await check('软件颜色仅限弹窗，鼠标标识等比显示且不截获操作，窄屏才将右侧区下移',()=>{
  assert.match(css,/\.hey7-app-wps\{--hey7-app-accent:#2867c7/);assert.match(css,/\.hey7-app-erp\{--hey7-app-accent:#1d62b7/);assert.match(css,/\.hey7-app-video\{--hey7-app-accent:#39d4c1/);assert.match(css,/\.hey7-app-tax\{--hey7-app-accent:#2462a2/);
  assert.match(css,/\.hey7-ip-cursor\{[^}]*pointer-events:none/);assert.match(css,/\.hey7-ip-cursor>img\{[^}]*object-fit:contain/);assert.match(css,/\.hey7-inline-explanation\{[^}]*flex:0 0 100%/);
  assert.match(css,/@media\(max-width:760px\)\{[^\n]*\.hey-v3-case-body\{height:auto;display:flex;flex-direction:column\}/);
  assert.match(css,/@media\(prefers-reduced-motion:reduce\)\{\.hey-v3-target-ring\{transition:none\}/);
  const source=path.join(a.root,'assets/master/ip-head.png'),baseline=JSON.parse(fs.readFileSync(path.join(a.root,'baseline-evidence/v6/brand-preservation.json'),'utf8')).checks.find(item=>item.path==='assets/master/ip-head.png');assert(baseline,'Missing frozen v6 IP-head hash');assert.equal(crypto.createHash('sha256').update(fs.readFileSync(source)).digest('hex'),baseline.sha256);
 });

 await a.goto('Y16');
 await check('切到其他工作表时框选与解释同步隐藏，返回讲解会恢复正确表与文字',()=>{
  click('[data-hey6-action="sheet-issues"]');assert(q('.hey-v3-target-ring').hidden);assert(q('[data-hey7-inline-explanation]').hidden);
  click('[data-hey-v3="next"]');click('[data-hey-v3="next"]');assert(!q('#hey6-sheet-analysis').hidden);assert.equal(q('[data-hey7-inline-explanation]').dataset.targetId,'sheet-chart');assert.match(q('[data-hey7-inline-explanation]').textContent,/门店销售对比/);
 });
 await check('同页重绘保持原场景会话、步骤和表格选择，不增加打开或步骤日志',()=>{
  click('[data-hey6-action="sheet-detail"]');click('[data-hey6-action="sheet-row"][data-record="S3"]');
  const before=current(),count=list().length,step=state().case.step;
  E('render()');E('render()');
  assert.equal(list().length,count);assert.equal(state().case.activityId,before.id);assert.equal(state().case.step,step);assert.equal(current().timeline.length,before.timeline.length);assert.equal(current().status,'进行中');assert.equal(current().endedAt,null);
  assert(q('[data-hey6-sheet-row="S3"]').classList.contains('selected'));assert.equal(state().case.ui.tabs.sheet,'detail');assert(q('.hey-v3-target-ring').hidden);
 });
 await check('框选中的计算与保存按钮仍工作，已保存结果留在同一会话',()=>{
  change('汇总金额','0');click('[data-lab-task="sum"]');assert.equal(q('[aria-label="汇总金额"]').value,'601,480.00');
  click('[data-hey-v3="next"]');const id=current().id;click('#sheet-save');assert(state().case.pending);click('[data-hey-v3="confirm-save"]');assert.equal(current().id,id);assert.equal(current().draftSnapshot.workbook.netCents,60148000);assert.equal(current().status,'已保存草稿');assert.equal(current().draftVersions.length,1);
 });
 await check('关闭窗口只结束本次会话，保留其草稿、结果和时间线',()=>{
  const id=current().id,draftId=current().draftId;click('[data-hey-v3="close-case"]');const record=list().find(item=>item.id===id);
  assert.equal(record.status,'已结束');assert(record.endedAt);assert.equal(record.draftId,draftId);assert.equal(record.outcome,'报告草稿');assert.equal(record.timeline.at(-1).type,'closed');assert(!d.querySelector('.hey-v3-case-dialog'));
 });

 await a.goto('Y01');
 await check('从主页面输入的真实问题进入右侧问题区及相同会话记录',()=>{
  const question='打开 ERP 补货申请，我要核对这笔申请的商品和审批依据';
  const form=q('[data-hey-text-form]');form.querySelector('textarea').value=question;form.requestSubmit();
  assert.equal(state().case.id,'Y17');assert.equal(q('[data-hey7-question]').textContent,question);assert.equal(current().question,question);assert.equal(current().questionOrigin,'user-input');assert.equal(current().questions[0].source,'text');
  assert.equal(current().caseId,state().case.context.caseId);assert.equal(current().requestId,state().case.context.requestId);
 });
 await check('原请求追问在右侧成对展示，并定位到当前业务的审批与回执依据',()=>{
  const id=current().id,text='原请求还没有回执，接下来怎么办？';send(text);
  assert.equal(current().id,id);assert.equal(state().case.step,2);assert.equal(q('[data-hey7-inline-explanation]').dataset.targetId,'erp-approval');assert(!q('#hey6-erp-approval').hidden);
  assert.equal(q('[data-hey7-thread] .user p').textContent,text);assert.equal([...d.querySelectorAll('[data-hey7-thread] .assistant p')].at(-1).textContent,state().case.info.steps[2][1]);assert.equal(current().questions.at(-1).text,text);assert.equal(current().timeline.at(-1).type,'answer');
 });
 await check('两次确认保存形成独立草稿版本，修改新草稿不回写旧版本',()=>{
  const id=current().id,base=Number(state().case.context.quantity);click('.hey6-erp-main [data-group="erp"][data-tab="application"]');
  change('ERP 补货数量',String(base+2));click('[data-lab-task="save"]');click('[data-hey-v3="confirm-save"]');const first=current().draftVersions[0],frozen=JSON.stringify(first);
  change('ERP 补货数量',String(base+4));change('ERP 申请原因','追加核对批次与在途，再交业务岗位复核。');click('[data-lab-task="save"]');click('[data-hey-v3="confirm-save"]');
  const record=current();assert.equal(record.id,id);assert.equal(record.draftVersions.length,2);assert.notEqual(record.draftVersions[0].id,record.draftVersions[1].id);assert.equal(JSON.stringify(record.draftVersions[0]),frozen);
  assert.equal(record.draftSnapshot.values['ERP 补货数量'],String(base+4));assert.equal(record.draftVersions[0].snapshot.values['ERP 补货数量'],String(base+2));assert.equal(record.draftSnapshot.amount,null);assert.equal(record.draftSnapshot.status,'待业务复核');assert.equal(record.draftSnapshot.sessionId,id);assert.equal(record.draftSnapshot.draftId,record.draftId);
 });
 await check('取消保存与重新确认记录各自保留，不将未确认修改当作保存结果',()=>{
  const before=current().draftVersions.length;change('ERP 申请原因','尚待补充的草稿原因');click('[data-lab-task="save"]');click('[data-hey-v3="cancel-save"]');
  assert.equal(current().draftVersions.length,before);assert.equal(current().timeline.at(-1).type,'draft_review_cancelled');assert.notEqual(current().draftSnapshot.values['ERP 申请原因'],'尚待补充的草稿原因');
 });
 await check('离开 HeySenly 路由结束原记录，不把业务任务与调用记录改为已完成',async()=>{
  const id=current().id;await a.goto('H01');const record=list().find(item=>item.id===id);assert.equal(record.status,'已结束');assert(record.endedAt);assert.equal(record.outcome,'待业务复核');assert.equal(state().case,null);
 });

 await a.goto('Y19');click('[data-hey-v3="next"]');click('[data-hey-v3="next"]');
 await check('账期变化后，框内讲解、右侧范围与财务金额同步',()=>{
  change('税务账期','2026-09');assert.match(q('[data-hey7-inline-explanation] p').textContent,/117,320\.00/);assert(!q('[data-hey7-inline-explanation] p').textContent.includes('180'));assert.match(q('[data-hey7-question-context]').textContent,/2026-09/);assert.match(q('#tax-values').textContent,/117,320\.00/);
  const step=current().steps.at(-1);assert.match(step.explanation,/117,320\.00/);assert.equal(step.targetId,'tax-values');
 });
 await check('受控几何下框选包围正文和独立讲解行，IP指针落在同一框内',()=>{
  const surface=q('[data-hey-case-surface]'),target=q('#tax-values'),note=q('[data-hey7-inline-explanation]');
  const rect=(left,top,width,height)=>({left,top,width,height,right:left+width,bottom:top+height,x:left,y:top});
  surface.getBoundingClientRect=()=>rect(100,50,900,1000);target.getBoundingClientRect=()=>rect(120,150,700,440);note.getBoundingClientRect=()=>rect(120,450,700,140);
  w.dispatchEvent(new w.Event('resize'));
  const ring=q('.hey-v3-target-ring'),cursor=q('[data-hey7-ip-cursor]'),left=parseFloat(ring.style.left),top=parseFloat(ring.style.top),width=parseFloat(ring.style.width),height=parseFloat(ring.style.height);
  assert(left<=20&&top<=100);assert(left+width>=720&&top+height>=540);assert(parseFloat(cursor.style.left)>=0&&parseFloat(cursor.style.left)+49<=width);assert(parseFloat(cursor.style.top)>=0&&parseFloat(cursor.style.top)+58<=height);assert.equal(cursor.dataset.targetId,'tax-values');
 });
 await check('只读活动接口返回深拷贝，调用方无法修改会话或草稿',()=>{
  const before=JSON.stringify(list());const copy=E('SenlyHeyV3.recentActivity()');copy[0].question='外部更改';copy[0].timeline.length=0;assert.equal(JSON.stringify(list()),before);
 });
 await check('切换角色结束原窗口，个人记录隔离，管理角色可以汇总已保存记录',async()=>{
  const employee=E('SenlyBusinessV2.actor()'),employeeRecord=current().id;
  E("SenlyExperienceV3.switchRole('developer')");assert.equal(E('active.screen_id'),'Y01');assert.equal(state().case,null);await a.goto('Y01');const developer=E('SenlyBusinessV2.actor()');assert.notEqual(developer,employee);assert.equal(list().length,0);assert(list().every(record=>record.actor===developer));assert.deepEqual(list({allActors:true}),list());assert(!list().some(record=>record.id===employeeRecord));
  const count=list().length;click('[data-hey-v3="case"][data-scene="Y18"]');assert.equal(list().length,count+1);assert(list().every(record=>record.actor===developer));assert(list({allActors:true}).every(record=>record.actor===developer));
  E("SenlyExperienceV3.switchRole('governance')");await a.goto('Y01');const manager=E('SenlyBusinessV2.actor()'),all=list({allActors:true});assert(all.some(record=>record.actor===employee));assert(all.some(record=>record.actor===developer));assert.equal(all.find(record=>record.id===employeeRecord).status,'已结束');assert(all.filter(record=>record.actor===developer).every(record=>record.endedAt));assert(list().every(record=>record.actor===manager));assert(!list().some(record=>record.actor===employee||record.actor===developer));
 });
 await check('新增软件交互与管理记录不改写原库存业务、Call或员工用量账',()=>{
  assert.equal(E('JSON.stringify(SenlyBusinessV2.state().cases)'),originalCases);assert.equal(E('JSON.stringify(SenlyBusinessV2.allCalls())'),originalCalls);assert.equal(E('JSON.stringify(SenlyPeopleV4.ledger())'),originalLedger);
 });
 await check('专项未捕获DOM错误为零',()=>assert.deepEqual(a.errors,[]));
 const report={suite:'HeySenly v7 software fidelity, in-frame guidance and activity history',testedAt:new Date().toISOString(),passed:results.filter(x=>x.status==='PASS').length,failed:results.filter(x=>x.status==='FAIL').length,guidedSceneSteps:guidedSteps,method:'Node/jsdom events, controlled geometry, immutable snapshot and scoped CSS/source checks; not rendered-browser verification',browserVisual:'NOT_RUN',realAudio:'NOT_RUN',externalSystemWrites:'NOT_RUN',originalIpHeadSha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(a.root,'assets/master/ip-head.png'))).digest('hex'),errors:a.errors,results};
 fs.writeFileSync(path.join(a.root,'tests/heysenly-v7-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({passed:report.passed,failed:report.failed,guidedSceneSteps:guidedSteps,errors:a.errors}));w.close();if(report.failed||report.errors.length)process.exit(1);
})().catch(error=>{console.error(error);process.exit(1)});
