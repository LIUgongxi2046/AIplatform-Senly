'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const scenarios = {
  Y16:{app:'WPS',title:'日报',purpose:'核对日报',steps:[['A'],['B'],['C'],['D']]},
  Y17:{app:'ERP',title:'补货申请',purpose:'核对补货草稿',steps:[['A'],['B'],['C'],['D']]},
  Y18:{app:'剪映',title:'视频',purpose:'校对视频',steps:[['A'],['B'],['C'],['D']]},
  Y19:{app:'税务',title:'核查记录',purpose:'核对材料',steps:[['A'],['B'],['C'],['D']]}
};
let writes = 0;
const environment = {
  saved:{}, persist(){writes++;}, SenlyFeatures:{lab:{}},
  DESKTOP_SCENARIOS:scenarios, active:{screen_id:'Y16',layout:'desktop-test'},
  Date, setTimeout, clearTimeout, structuredClone
};
vm.createContext(environment);
vm.runInContext(fs.readFileSync(path.join(__dirname,'desktop-contracts.js'),'utf8') +
  '\nthis.Contract=SenlyDesktopContract;this.Desktop=SenlyDesktopV2;', environment);
const C = environment.Contract, D = environment.Desktop;
const now = 2000000000000;
const context = {taskId:'TASK-A',windowId:'WINDOW-A',employeeId:'EMP-A',deviceId:'DEV-A',osSessionId:'OS-A',mode:'guide',purpose:'本次核查',scopeKey:'当前窗口|'};
const cases = [];
function test(name, fn) { fn(); cases.push(name); }

test('pause resumes the same valid grant without extending its lifetime', () => {
  const grant = C.createGrant(context,'G-A',now,30000);
  const paused = C.transition(grant,'pause',context,now+1000);
  assert.equal(paused.ok,true);
  assert.equal(paused.grant.status,'paused');
  assert.equal(grant.status,'active','transition must not mutate its input snapshot');
  const resumed = C.transition(paused.grant,'resume',context,now+5000);
  assert.equal(resumed.ok,true);
  assert.equal(resumed.grant.id,'G-A');
  assert.equal(resumed.grant.expiresAt,grant.expiresAt);
});

test('revoked grants cannot be resumed; authorization creates a new identity', () => {
  const grant = C.createGrant(context,'G-A',now);
  const revoked = C.transition(grant,'revoke',context,now+1000).grant;
  assert.equal(C.transition(revoked,'resume',context,now+2000).ok,false);
  const replacement = C.createGrant(context,'G-B',now+3000);
  assert.notEqual(replacement.id,revoked.id);
  assert.equal(C.status(revoked,context,now+4000),'revoked');
});

test('expiry and each context boundary require a new authorization', () => {
  const grant = C.createGrant(context,'G-A',now,30000);
  assert.equal(C.status(grant,context,now+30000),'expired');
  const paused = C.transition(grant,'pause',context,now+5000).grant;
  assert.equal(C.transition(paused,'resume',context,now+30001).ok,false);
  for (const key of ['taskId','windowId','employeeId','deviceId','osSessionId','mode','purpose','scopeKey']) {
    assert.equal(C.status(grant,{...context,[key]:context[key]+'-changed'},now+1000),'scope_changed',key);
    assert.equal(C.transition(paused,'resume',{...context,[key]:context[key]+'-changed'},now+6000).ok,false,key);
  }
});

test('guidance grants cannot take an input lease and action leases are exclusive', () => {
  const guide = C.createGrant(context,'G-GUIDE',now);
  assert.equal(C.acquireLease(null,guide,context,now+1000).ok,false);
  const actionContext = {...context,mode:'action'}, action = C.createGrant(actionContext,'G-ACTION',now);
  const first = C.acquireLease(null,action,actionContext,now+1000);
  assert.equal(first.ok,true);
  assert.equal(C.acquireLease(first.lease,action,actionContext,now+2000).ok,false);
  const released = {...first.lease,status:'released'};
  assert.equal(C.acquireLease(released,action,actionContext,now+2000).ok,true);
});

test('first test window stays usable while a second window requires confirmation', () => {
  const first = D.activateScenario('Y16');
  assert.equal(first.authorized,true);
  const second = D.activateScenario('Y17');
  assert.equal(second.authorized,false);
  assert.equal(second.authStatus,'pending');
  D.authorize('Y17');
  assert.equal(D.labState('Y17').authorized,true);
  assert.notEqual(D.grantFor('Y17').id,D.grantFor('Y16').id);
});

test('pause, revoke and reauthorization preserve confirmed steps but not old grants', () => {
  D.activateScenario('Y16');
  assert.equal(D.next('Y16').ok,true);
  const before = D.labState('Y16'), oldId = before.grantId;
  assert.equal(before.step,1);
  assert.equal(D.transition('Y16','pause').ok,true);
  assert.equal(D.labState('Y16').authStatus,'paused');
  assert.equal(D.next('Y16').ok,false);
  assert.equal(D.transition('Y16','resume').ok,true);
  assert.equal(D.labState('Y16').grantId,oldId);
  D.transition('Y16','revoke');
  assert.equal(D.transition('Y16','resume').ok,false);
  D.authorize('Y16');
  assert.notEqual(D.labState('Y16').grantId,oldId);
  assert.equal(D.labState('Y16').step,1);
  assert.equal(D.state().grants[oldId].status,'revoked');
});

test('completion ends the grant; moving to another window does not reopen it', () => {
  D.next('Y16');D.next('Y16');D.next('Y16');
  assert.equal(D.labState('Y16').done,true);
  assert.equal(D.grantFor('Y16').status,'completed');
  assert.equal(D.next('Y16').ok,false);
  D.activateScenario('Y18');
  assert.equal(D.labState('Y18').authStatus,'pending');
  assert.equal(D.labState('Y16').done,true);
});

test('offline stop releases local input immediately without claiming cloud delivery', () => {
  const s = D.state();
  D.authorize('Y17');
  s.inputLease = {id:'LEASE-TEST',status:'active',expiresAt:Date.now()+30000};
  s.device.online = false;
  D.stopAll('网络中断');
  assert.equal(s.inputLease.status,'released');
  assert.equal(D.grantFor('Y17').status,'revoked');
  assert.equal(s.revocationQueue.some(item=>item.status==='待联网送达'),true);
  assert.equal(s.revocationQueue.some(item=>/已送达|已确认/.test(item.status)),false);
  assert.equal(D.authorize('Y17').ok,false);
  s.device.online = true;
});

test('pausing expired sessions does not erase the grant record', () => {
  D.authorize('Y17');
  const grant = D.grantFor('Y17');
  grant.expiresAt = Date.now()-1;
  D.pauseAll('页面暂离');
  assert.ok(D.state().grants[grant.id]);
  assert.equal(D.state().grants[grant.id].status,'expired');
});

test('voice modes have bounded and distinct listening behavior', () => {
  const short = C.voiceOptions('dictation'), conversation = C.voiceOptions('conversation');
  assert.equal(short.continuous,false);
  assert.equal(short.maxDurationMs,30000);
  assert.equal(conversation.continuous,true);
  assert.equal(conversation.maxDurationMs,120000);
  assert.equal(D.state().voice.autoRead,false);
});

test('unknown provider usage and charges stay unknown rather than zero', () => {
  const record = C.usageRecord({id:'VOICE-1',taskId:'TASK-A',employeeId:'EMP-A',mode:'dictation',startedAt:now},now+1500,'员工停止');
  assert.equal(record.localDurationMs,1500);
  assert.equal(record.providerUsage,null);
  assert.equal(record.providerCost,null);
  assert.equal(record.providerUnit,null);
  assert.equal(record.taskId,'TASK-A');
  assert.equal(record.employeeId,'EMP-A');
});

test('voice quantities, amounts and business object fields are validated', () => {
  assert.equal(C.validateVoice({quantity:'-2',amount:'abc'}).ok,false);
  assert.equal(C.validateVoice({quantity:'0'}).ok,false);
  assert.equal(C.validateVoice({recipient:'  '}).ok,false);
  assert.equal(C.validateVoice({product:'维生素C片',quantity:'56',amount:'672',recipient:'陈嘉宁'}).ok,true);
});

test('a change to any approved action parameter changes the immutable signature', () => {
  const object = {caseId:'CASE-A',requestId:'REQ-A',revision:2,product:'商品A',store:'门店A',unit:'盒',quantity:56,amount:672,approvalId:'APP-A',approvalRevision:2,approvalValid:true};
  const original = C.actionSignature(object);
  for (const key of Object.keys(object)) assert.notEqual(C.actionSignature({...object,[key]:'changed'}),original,key);
});

test('changing a completed action creates a linked new plan and keeps the old result', () => {
  let current = {caseId:'CASE-A',requestId:'REQ-A',revision:2,product:'商品A',store:'门店A',unit:'盒',quantity:56,amount:672,approvalId:'APP-A',approvalRevision:2,approvalValid:true};
  environment.SenlyBusinessV2 = {desktopContext:()=>current};
  D.state().action = null;
  const original = D.plan();
  original.status = 'completed';original.businessStatus = '示例已接收';
  current = {...current,quantity:60,revision:3,approvalValid:false};
  const next = D.plan();
  assert.notEqual(next.id,original.id);
  assert.equal(next.previousPlanId,original.id);
  assert.equal(next.context.quantity,60);
  assert.equal(next.status,'prepared');
  assert.equal(D.state().actionHistory[0].status,'completed');
  assert.equal(D.state().actionHistory[0].context.quantity,56);
  assert.equal(D.authorizeAction().ok,false);
});

test('approved local actions bind one request and cannot reuse a released lease', () => {
  let current = {caseId:'CASE-B',requestId:'REQ-B',revision:1,product:'商品B',store:'门店B',unit:'瓶',quantity:12,amount:240,approvalId:'APP-B',approvalRevision:1,approvalValid:true};
  environment.SenlyBusinessV2 = {desktopContext:()=>current};
  D.plan();
  assert.equal(D.authorizeAction().ok,true);
  const lease = D.state().inputLease.id;
  assert.equal(D.authorizeAction().ok,false,'second writer must not acquire the existing lease');
  assert.equal(D.stepAction().ok,true);
  assert.equal(D.stepAction().ok,true);
  assert.equal(D.state().action.previewRequestId,'PREVIEW-REQ-B');
  assert.equal(D.stepAction().ok,true);
  assert.equal(D.state().inputLease.id,lease);
  assert.equal(D.state().inputLease.status,'released');
  assert.equal(D.state().action.status,'completed');
  assert.equal(D.stepAction().ok,false);
});

test('the ERP guide follows the selected business object and invalidates old parameter context', () => {
  let current = {caseId:'CASE-C',requestId:'REQ-C',revision:1,product:'电子体温计',store:'佛山祖庙店',unit:'支',quantity:12,amount:360,approvalId:null,approvalRevision:null,approvalValid:false};
  environment.SenlyBusinessV2 = {desktopContext:()=>current};
  D.activateScenario('Y17'); D.authorize('Y17'); D.next('Y17');
  const originalGrant = D.grantFor('Y17').id;
  assert.match(D.scenario('Y17').steps[1][1],/电子体温计/);
  assert.match(D.scenario('Y17').steps[0][1],/佛山祖庙店/);
  current = {...current,quantity:16,revision:2};
  assert.equal(D.labState('Y17').authStatus,'scope_changed');
  assert.equal(D.labState('Y17').step,0);
  assert.equal(D.next('Y17').ok,false);
  assert.equal(D.grantFor('Y17').id,originalGrant);
  D.authorize('Y17');
  assert.notEqual(D.grantFor('Y17').id,originalGrant);
});

test('spoken quantities and money stay separately confirmable before any action', () => {
  environment.document = {addEventListener(){}};
  environment.window = {addEventListener(){}};
  vm.runInContext(fs.readFileSync(path.join(__dirname,'workspace-refinement.js'),'utf8') +
    '\nthis.Workspace=WorkspaceRefinement;',environment);
  const fields = environment.Workspace.criticalFields('体育西店补货维生素C片五十六盒，金额六百七十二元，发送给陈嘉宁');
  const values = Object.fromEntries(fields.map(item=>[item.key,item.value]));
  assert.equal(values.product,'维生素C片');
  assert.equal(values.quantity,'56');
  assert.equal(values.unit,'盒');
  assert.equal(values.amount,'672');
  assert.equal(values.recipient,'陈嘉宁');
});

test('switching the demo identity ends prior grants, voice drafts and input ownership', () => {
  let actor = '李晓晴';
  environment.SenlyBusinessV2 = {actor:()=>actor,desktopContext:()=>({caseId:'CASE-C',requestId:'REQ-C',revision:2,product:'电子体温计',store:'佛山祖庙店',unit:'支',quantity:16,amount:480,approvalId:null,approvalRevision:null,approvalValid:false})};
  D.state().device.locked = false; D.state().device.online = true;
  D.authorize('Y17');
  const oldGrant = D.grantFor('Y17'), oldTaskId = D.state().task.id, oldSession = D.state().device.osSessionId;
  D.state().inputLease = {status:'active',expiresAt:Date.now()+30000};
  D.storeVoiceDraft('原员工的工作目标',{quantity:'16'},true);
  actor = '陈嘉宁';
  const current = D.state();
  assert.equal(current.task.employee,'陈嘉宁');
  assert.equal(current.task.employeeId,'EMP-DEMO-CJN');
  assert.notEqual(current.task.id,oldTaskId);
  assert.notEqual(current.device.osSessionId,oldSession);
  assert.equal(current.grants[oldGrant.id].status,'revoked');
  assert.equal(current.inputLease.status,'released');
  assert.equal(current.voice.draft,null);
  assert.equal(D.labState('Y17').authorized,false);
  assert.equal(D.labState('Y17').authStatus,'pending');
  assert.equal(current.sessionHistory[0].task.employee,'李晓晴');
});

test('locked sessions intercept every simulated desktop route before showing its surface', () => {
  const original = D.devicePage;
  D.devicePage = id=>'LOCK-SCREEN:' + id;
  D.state().device.locked = true;
  for (const id of ['Y16','Y17','Y18','Y19']) assert.equal(D.render(id),'LOCK-SCREEN:Y12');
  D.state().device.locked = false;
  D.devicePage = original;
});

assert.ok(writes > 0,'state transitions must be persisted');
process.stdout.write(JSON.stringify({status:'VERIFIED',suite:'desktop-contracts',passed:cases.length,cases},null,2)+'\n');
