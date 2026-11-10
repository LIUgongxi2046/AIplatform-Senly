'use strict';
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),results=[];
function environment(){
 const context=vm.createContext({structuredClone,URLSearchParams,Date,Intl,console,setTimeout,clearTimeout,document:{addEventListener(){}},location:{hash:'#V01'}});
 vm.runInContext("const saved={forms:{},events:[],favorites:[],messages:[],selection:{},created:[]};function persist(){};const esc=v=>String(v??'');function toast(){}",context);
 for(const file of ['fixtures.js','ui-data.js','business-model.js','business-contracts.js','agent-observability-v3.js'])vm.runInContext(fs.readFileSync(path.join(root,file),'utf8'),context,{filename:file});
 return code=>vm.runInContext(code,context);
}
function test(name,fn){try{fn(environment());results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.message});}}
test('each traced node and call belongs to its original Run',E=>{
 assert.equal(E('SenlyObserveV3.traces({all:true}).length'),E('Object.keys(SenlyBusinessV2.state().runs).length'));
 assert(E('SenlyObserveV3.traces({all:true}).every(t=>t.nodes.every(n=>n.id.includes(t.runId)&&n.dependencies.every(d=>t.nodes.some(x=>x.id===d)))&&t.nodes.flatMap(n=>n.callIds).every(id=>t.run.calls.some(c=>c.id===id)))'));
});
test('stock, prediction and supplier agents remain separate in filters',E=>{
 assert.equal(E("SenlyObserveV3.agentName(SenlyBusinessV2.state().runs['RUN-1107-0838'])"),'补货预测');
 assert.equal(E("SenlyObserveV3.agentName(SenlyBusinessV2.state().runs['RUN-1107-0836'])"),'采购资料核查');
 assert.equal(E("SenlyObserveV3.agentName(SenlyBusinessV2.state().runs['RUN-1107-0841'])"),'库存异常助手');
});
test('agent, system and date filters affect the underlying records',E=>{
 E("Object.assign(SenlyObserveV3.state().filters,{agent:'会员服务助手',system:'CRM',from:'2026-11-07',to:'2026-11-07'})");
 assert(E("SenlyObserveV3.traces().length>0&&SenlyObserveV3.traces().every(t=>t.agent==='会员服务助手'&&t.system==='CRM')"));
 E("SenlyObserveV3.state().filters.from='2026-11-08';SenlyObserveV3.state().filters.to='2026-11-08'");assert.equal(E('SenlyObserveV3.traces().length'),0);
});
test('failed stock read identifies its node and skips downstream side effects',E=>{
 E("const t=SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0860'])");
 assert.equal(E('t.failed[0].key'),'read');assert.equal(E('t.failed[0].error.code'),'ERP_READ_TIMEOUT');assert.equal(E('t.failed[0].retries'),2);
 assert(E("t.nodes.filter(n=>['compose','write','deliver'].includes(n.key)).every(n=>n.status==='skipped')"));
});
test('retrieval and model errors are different from tool timeouts',E=>{
 assert.equal(E("SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0854']).failed[0].kind"),'retrieval');
 assert.equal(E("SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0872']).failed[0].error.code"),'MODEL_RATE_LIMIT');
 assert.equal(E("SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0835']).failed[0].error.code"),'SOURCE_SCHEMA_MISMATCH');
});
test('running and queued tasks do not acquire completed downstream results',E=>{
 E("const running=SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0839']);const queued=SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0838'])");
 assert(E("running.nodes.some(n=>n.status==='running')&&running.nodes.find(n=>n.key==='deliver').status==='pending'"));
 assert(E("queued.nodes.some(n=>n.status==='waiting')&&queued.nodes.find(n=>n.key==='deliver').outputs===null"));
});
test('human review warning does not count as an execution failure',E=>{
 E("const t=SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0841'])");
 assert.equal(E('t.failed.length'),0);assert.equal(E('t.issues[0].kind'),'human');assert.equal(E('t.issues[0].status'),'waiting');
});
test('dashboard denominators use ended Runs and exclude pending execution',E=>{
 E('const rows=SenlyObserveV3.traces({all:true}),summary=SenlyObserveV3.dashboardSummary({all:true})');
 assert.equal(E('summary.ended'),E("rows.filter(t=>['已完成','失败','已取消'].includes(t.runtime)).length"));
 assert.equal(E('summary.successRate'),E('summary.completed/summary.ended'));assert(E('summary.runs>summary.ended'));
});
test('confirmed call costs are allocated once and pending receipts stay unknown',E=>{
 E("const done=SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0842']);const pending=SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs['RUN-1107-0839'])");
 assert.equal(E("done.nodes.filter(n=>n.costStatus==='已确认').reduce((s,n)=>s+n.amount,0)"),E('done.confirmedCost'));
 assert.equal(E("pending.nodes.find(n=>n.key==='route').amount"),null);assert.equal(E('pending.pendingCost'),true);
});
test('unknown business writes retain original request identity and forbid recovery resubmission',E=>{
 E("const c=SenlyBusinessV2.state().cases['INV-0248'];SenlyDomain.createRequest(c,'李晓晴');SenlyDomain.decide(c,'approve','核对当前数量','陈嘉宁');SenlyDomain.submit(c,'unknown');SenlyBusinessV2.syncCaseRun(c);const t=SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs[c.runId]);const a=SenlyObserveV3.alerts({all:true}).find(a=>a.code==='ERP_RECEIPT_UNKNOWN')");
 assert.equal(E("t.nodes.find(n=>n.key==='write').status"),'unknown');assert.equal(E("t.nodes.find(n=>n.key==='write').inputs.request_id"),E('SenlyDomain.request(c).id'));
 assert.throws(()=>E("SenlyObserveV3.createRecovery(a.id,'再次执行')"),/不支持/);assert.equal(E('SenlyDomain.request(c).writeAttempts'),1);
});
test('closing an alert requires evidence and keeps the original failure intact',E=>{
 E("const a=SenlyObserveV3.alerts({all:true}).find(a=>a.runId==='RUN-1107-0860');const before=JSON.stringify(SenlyBusinessV2.state().runs[a.runId])");
 assert.throws(()=>E("SenlyObserveV3.recordAlert(a.id,{status:'已解决',owner:'赵诚',note:'完成修复'})"),/复验/);
 E("SenlyObserveV3.recordAlert(a.id,{status:'已解决',owner:'赵诚',note:'连接与上游响应复验通过',evidence:'VERIFY-1108-001',verified:true})");
 assert.equal(E('JSON.stringify(SenlyBusinessV2.state().runs[a.runId])'),E('before'));assert.equal(E('SenlyObserveV3.traceFor(SenlyBusinessV2.state().runs[a.runId]).failed.length'),1);
});
test('recovery creates one linked queued Run without reopening its failed parent',E=>{
 E("const a=SenlyObserveV3.alerts({all:true}).find(a=>a.runId==='RUN-1107-0860'),before=JSON.stringify(SenlyBusinessV2.state().runs[a.runId]);const child=SenlyObserveV3.createRecovery(a.id,'已核查 ERP 连接')");
 assert.equal(E('child.parentRun'),'RUN-1107-0860');assert.equal(E('child.runtime'),'排队中');assert.equal(E('child.businessKey'),E('a.trace.run.businessKey'));
 assert.equal(E("SenlyObserveV3.createRecovery(a.id,'再次点击').id"),E('child.id'));assert.equal(E('JSON.stringify(SenlyBusinessV2.state().runs[a.runId])'),E('before'));
});
test('credential and phone fields are redacted before rendering and export',E=>{
 const value=JSON.parse(E("JSON.stringify(SenlyObserveV3.redact({authorization:'Bearer private',phone:'13912346281',request:{api_key:'private',inputTokens:123}}))"));
 assert.equal(value.authorization,'••••••');assert.equal(value.phone,'139****6281');assert.equal(value.request.api_key,'••••••');assert.equal(value.request.inputTokens,123);
});
test('unknown Agent filter never falls back to unrelated records',E=>{
 E("SenlyObserveV3.state().filters.agent='尚未接入的 Agent'");assert.equal(E('SenlyObserveV3.traces().length'),0);assert.equal(E('SenlyObserveV3.dashboardSummary().successRate'),null);
});
const report={type:'Agent observability state and identity contracts; no external calls',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,results};
fs.writeFileSync(path.join(root,'tests/agent-observability-v3-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));if(report.failed)process.exitCode=1;
