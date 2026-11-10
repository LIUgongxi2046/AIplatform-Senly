'use strict';
/* Shared local design records. No call in this module reaches a business system. */
const SenlyDomain = (() => {
  const clone = value => JSON.parse(JSON.stringify(value));
  const now = () => new Date().toISOString();
  const money = value => Math.round(Number(value) * 100) / 100;
  const terminal = new Set(['已完成','失败','已取消','已停止']);
  const fingerprint = value => {
    const sort = x => Array.isArray(x) ? x.map(sort) : x && typeof x === 'object' ? Object.fromEntries(Object.keys(x).sort().map(k => [k, sort(x[k])])) : x;
    return JSON.stringify(sort(value));
  };
  const event = (record, name, detail) => {
    record.events ??= []; record.events.push({id:`EVT-${record.id}-${record.events.length + 1}`,name,detail,at:now()});
  };
  function makeCase(row, index = 0) {
    const number = (v) => Number(String(v).match(/[\d.]+/)?.[0] || 0);
    const units = {'维生素C片':'盒','医用外科口罩':'盒','电子体温计':'支','棉签':'包','医用纱布':'包'}[row[1]] || String(row[4]).replace(/[\d.\s]/g,'') || '件';
    const names = {'维生素C片':['SKU-100248','LOT-261005',12],'医用外科口罩':['SKU-100247','LOT-260912',18],'电子体温计':['SKU-100246','LOT-261006',36],'棉签':['SKU-100245','LOT-260916',4],'医用纱布':['SKU-100244','LOT-260826',9]};
    const [productId,batch,price] = names[row[1]] || ['SKU-'+Array.from(row[1]).reduce((h,v)=>(h*31+v.codePointAt(0))>>>0,9).toString(36),`LOT-2611${String(index + 1).padStart(2,'0')}`,10 + index];
    const available=number(row[4]), safety=number(row[5]);
    const id=row[0], quantity=Math.max(0,safety-available);
    return {id,product:row[1],productId,store:row[2],storeId:({'广州天河体育西店':'GZ-TH-0248','广州越秀中山店':'GZ-YX-0186','佛山禅城祖庙店':'FS-CC-0032','东莞南城鸿福店':'DG-NC-0042'}[row[2]]||'STORE-'+Array.from(row[2]).reduce((h,v)=>(h*31+v.codePointAt(0))>>>0,7).toString(36)),batch,unit:units,price,available,safety,exception:row[3],owner:row[6],sourceVersion:`WMS-20261107-1024-${id}`,sourceAt:'2026-11-07T10:24:00+08:00',source:'WMS / ERP',proposal:{version:1,quantity,reason:quantity?'补足安全库存':'转交库存岗位核查，不自动生成补货数量'},requests:[],approvals:[],events:[],fulfillment:null};
  }
  const payload = c => ({caseId:c.id,productId:c.productId,storeId:c.storeId,batch:c.batch,unit:c.unit,quantity:c.proposal.quantity,amount:money(c.proposal.quantity*c.price),proposalVersion:c.proposal.version,sourceVersion:c.sourceVersion});
  const request = c => c.requests.at(-1) || null;
  function editProposal(c, quantity, reason) {
    quantity=Number(quantity);
    if (!Number.isFinite(quantity)||quantity<=0||!Number.isInteger(quantity)) throw new Error('数量必须是大于 0 的整数，并符合当前包装单位');
    if (!String(reason||'').trim()) throw new Error('请填写调整依据');
    const r=request(c);
    if (r && ['unknown','accepted','partial','completed'].includes(r.status)) throw new Error('当前申请已有提交结果，请先核查原请求；后续变更需另建关联申请');
    if(quantity!==c.proposal.quantity) {
      c.proposal={version:c.proposal.version+1,quantity,reason:reason.trim()};
      if(r && !['rejected','superseded'].includes(r.status)) { r.status='superseded'; event(c,'申请版本已失效',`${r.id}；数量变更，原审批保留为历史证据`); }
      event(c,'补货建议已修订',`v${c.proposal.version} · ${quantity} ${c.unit} · ${reason}`);
    } else c.proposal.reason=reason.trim();
    return c;
  }
  function createRequest(c, actor) {
    if(c.proposal.quantity<=0) throw new Error('当前异常需要人工核查，不能提交数量为 0 的补货申请');
    const latest=request(c), body=payload(c), sign=fingerprint(body);
    if(latest && latest.payloadHash===sign && !['rejected','superseded','cancelled'].includes(latest.status)) return latest;
    const rev=c.requests.length+1;
    const r={id:`REQ-${c.id}-r${rev}`,caseId:c.id,revision:rev,payload:clone(body),payloadHash:sign,createdBy:actor,createdAt:now(),status:'pending',idempotencyKey:`replenishment:${c.id}:r${rev}`,writeAttempts:0,receipt:null};
    c.requests.push(r);event(c,'申请已送审',`${r.id} · ${body.quantity} ${c.unit} · ¥${body.amount.toFixed(2)}`);return r;
  }
  function decide(c, decision, reason, actor, time=Date.now()) {
    const r=request(c);
    if(!r || r.status==='superseded') throw new Error('请先提交当前建议版本的申请');
    if(actor===r.createdBy) throw new Error('申请人与复核人必须分离，请由独立复核岗位处理');
    if(!['pending','deferred'].includes(r.status)) throw new Error('当前申请已有处理决定；修改参数后应提交新版本');
    if(!['approve','reject','defer'].includes(decision)) throw new Error('请选择有效的处理决定');
    if(!String(reason||'').trim()) throw new Error('请填写处理依据');
    const a={id:`APR-${c.id}-${c.approvals.length+1}`,requestId:r.id,requestRevision:r.revision,payload:clone(r.payload),payloadHash:r.payloadHash,decision,reason:reason.trim(),actor,at:now(),expiresAt:new Date(time+8*3600000).toISOString()};
    c.approvals.push(a);r.status={approve:'approved',reject:'rejected',defer:'deferred'}[decision];event(c,{approve:'申请已批准',reject:'申请已退回',defer:'申请已暂缓'}[decision],`${a.id} · ${reason}`);return a;
  }
  function approvalCheck(c, time=Date.now()) {
    const r=request(c), a=c.approvals.filter(x=>x.requestId===r?.id).at(-1);
    const checks=[['当前申请',!!r,r?.id||'尚未送审'],['审批决定',r?.status==='approved'||['unknown','accepted','partial','completed'].includes(r?.status),a?.decision==='approve'?'同意':r?.status==='rejected'?'已退回':'待批准'],['审批范围',!!a && a.decision==='approve' && a.payloadHash===r?.payloadHash && a.requestRevision===r?.revision,a?.id||'无有效审批'],['参数与版本',!!r && r.payloadHash===fingerprint(payload(c)),`建议 v${c.proposal.version} / ${c.sourceVersion}`],['有效时间',!!a && new Date(a.expiresAt).getTime()>time,a?.expiresAt||'待审批'],['未知结果',r?.status!=='unknown',r?.status==='unknown'?'请先查询原请求回执':'无待查询请求']];
    return {ok:checks.every(x=>x[1]),checks,approval:a,request:r};
  }
  function submit(c, response='accepted', time=Date.now()) {
    const r=request(c);
    if(r && ['accepted','partial','completed'].includes(r.status)) return {duplicate:true,request:r};
    if(r?.status==='unknown') throw new Error('原请求结果未知，禁止重发；请使用同一请求编号查询回执');
    const result=approvalCheck(c,time);if(!result.ok) throw new Error('提交已阻止：'+result.checks.filter(x=>!x[1]).map(x=>x[0]).join('、'));
    if(!['accepted','unknown','rejected'].includes(response)) throw new Error('无效的回执场景');
    r.writeAttempts+=1;r.submittedAt=now();r.status=response;r.receipt=response==='accepted'?{id:`ACK-${c.id}-${r.revision}`,businessId:`DO-${c.id}-${r.revision}`,status:'已接收',at:now()}:null;
    if(response==='accepted') c.fulfillment={id:r.receipt.businessId,caseId:c.id,requestId:r.id,productId:c.productId,product:c.product,batch:c.batch,store:c.store,unit:c.unit,ordered:r.payload.quantity,shipped:0,received:0,status:'待出库',differences:[]};
    event(c,response==='unknown'?'提交结果待查询':response==='rejected'?'原系统拒绝':'原系统已接收',`${r.id} · ${r.idempotencyKey}`);return {duplicate:false,request:r};
  }
  function queryReceipt(c,response='accepted') {
    const r=request(c);if(!r) throw new Error('尚无原请求');
    if(r.status!=='unknown') return r;
    if(!['accepted','unknown','rejected'].includes(response)) throw new Error('无效回执');
    event(c,'查询原请求回执',r.id);
    if(response==='unknown') return r;
    r.status=response;
    if(response==='accepted'){r.receipt={id:`ACK-${c.id}-${r.revision}`,businessId:`DO-${c.id}-${r.revision}`,status:'已接收',at:now()};c.fulfillment={id:r.receipt.businessId,caseId:c.id,requestId:r.id,productId:c.productId,product:c.product,batch:c.batch,store:c.store,unit:c.unit,ordered:r.payload.quantity,shipped:0,received:0,status:'待出库',differences:[]};}
    return r;
  }
  function receive(c, received, reason) {
    const f=c.fulfillment;if(!f) throw new Error('尚无履约单据');received=Number(received);
    if(!Number.isInteger(received)||received<0||received>f.ordered) throw new Error('实收数量应在 0 与申请数量之间');
    if(received!==f.ordered&&!String(reason||'').trim()) throw new Error('请说明差异依据');
    f.shipped=f.ordered;f.received=received;f.status=received===f.ordered?'已签收':'部分签收';
    if(received!==f.ordered)f.differences.push({id:`DIF-${f.id}-${f.differences.length+1}`,quantity:f.ordered-received,reason,at:now()});
    const r=request(c);if(r)r.status=received===f.ordered?'completed':'partial';event(c,'履约回执已记录',`${f.id} · 实收 ${received} ${f.unit}`);return f;
  }
  function makeRun(row,index=0) {
    const completed=row[4]==='已完成',failed=row[4]==='失败',waiting=/待|审核/.test(row[4]);
    const app={'经营分析':['门店经营日报','v2.4.1'],'库存供应链':['库存异常助手','v1.8.2'],'药事服务':['药师资料助手','v2.1.0'],'客户服务':['会员服务助手','v1.6.3'],'门店运营':['岗位培训助手','v1.5.1'],'数据接入':['经营指标同步','v1.6']}[row[2]]||[row[1],'v1.0'];
    const r={id:row[0],title:row[1],domain:row[2],owner:row[3],runtime:row[4],business:completed?'待业务确认':failed?'未完成':waiting?'待人工处理':'处理中',metering:row[4]==='运行中'?'待回执':'已结算',audit:'完整',app:app[0],appVersion:app[1],cost:Number(String(row[6]).replace(/[^\d.]/g,''))||0,createdAt:`2026-11-07 ${row[5]}`,businessKey:`CASE-${row[0]}`,parentRun:null,events:[],artifacts:[],calls:[]};
    event(r,'任务创建',`${r.app} ${r.appVersion} · 责任人 ${r.owner}`);
    event(r,failed?'数据读取失败':waiting?'等待岗位复核':completed?'执行已完成':'执行处理中',`${r.title} · ${row[5]}`);
    if(completed){r.artifacts=[{id:`ART-${r.id}-01`,runId:r.id,version:'v1.0',title:`${r.title} · 工作成果`,format:'Markdown',status:'待接收',owner:r.owner,body:`# ${r.title}\n\n## 工作范围\n${r.domain} · ${r.app} ${r.appVersion}\n\n## 执行结果\n${r.title.includes('日报')?'净销售额 ¥86,420；成交订单 1,100。来源：ERP 销售结算，2026-11-07 10:25。':r.title.includes('处方')?'已整理授权资料和来源版本，专业结论由责任药师复核。':r.title.includes('培训')?'已汇总学习进度，需按答卷版本核查评分结果。':'已整理本次工作记录，等待责任岗位核对。'}\n\n## 交付记录\n来源任务：${r.id}；业务接收与执行状态分别记录。`}];}
    r.calls=[{id:`CALL-${r.id}-01`,runId:r.id,app:r.app,appVersion:r.appVersion,employee:r.owner,employeeId:`EMP-${['李晓晴','陈嘉宁','王静','刘欣','周敏','赵诚'].indexOf(r.owner)+1001}`,orgAtCall:'广东运营中心',costCenter:'GD-OPS-01',at:r.createdAt,inputTokens:920+index*13,outputTokens:180+index*3,cacheReadTokens:120+index,inputUnit:'token',nativeUnit:'token',nativeQuantity:1100+index*16,currency:'CNY',confirmed:r.metering==='已结算',amount:r.metering==='已结算'?r.cost:null,estimatedAmount:r.cost,priceVersion:'PRICE-DEMO-2026.11',providerReceipt:r.metering==='已结算'?`USAGE-${r.id}-01`:null}];
    return r;
  }
  function runAction(state,id,action,reason='') {
    const r=state.runs[id];if(!r)throw new Error('任务不存在');
    if(action==='continue'){
      if(terminal.has(r.runtime)) {
        const n=Object.keys(state.runs).filter(k=>k.startsWith(`${id}-C`)).length+1;
        const copy={...clone(r),id:`${id}-C${n}`,parentRun:id,runtime:'排队中',business:'待核查原业务状态',metering:'待回执',audit:'待执行',events:[],artifacts:[],calls:[],createdAt:now(),cost:0};
        event(copy,'关联新任务',`原任务 ${id} 保持 ${r.runtime}；业务幂等标识 ${r.businessKey}`);state.runs[copy.id]=copy;return copy;
      }
      if(!['待审核','待处理','已暂停','等待输入','排队中'].includes(r.runtime))throw new Error('当前任务没有可恢复的等待点');
      r.runtime='运行中';r.business='处理中';event(r,'恢复原任务',reason||'从已保存的检查点继续');return r;
    }
    if(action==='cancel') {if(terminal.has(r.runtime))throw new Error('终态任务不可改写');if(!reason.trim())throw new Error('请填写取消依据');r.runtime='已取消';r.business='待核查已发生效果';event(r,'任务取消',reason);return r;}
    if(action==='accept') {if(r.runtime!=='已完成')throw new Error('执行未完成，不能确认成果交付');r.business='业务已完成';r.artifacts.forEach(a=>a.status='已接收');event(r,'业务结果已确认',reason||'接收人核对当前成果版本');return r;}
    throw new Error('未知任务操作');
  }
  function makeCohort() {
    return Array.from({length:1480},(_,i)=>({id:`BIZ-202611-${String(i+1).padStart(4,'0')}`,scope:'广东 128 家门店',period:'2026-11-01 / 2026-11-07',eligible:true,ai:i<1186,adopted:i<1024,completed:i<983,qualityAccepted:i<956,status:i<956?'质量通过':i<983?'质量待改进':i<1024?'业务待完成':i<1124?'执行失败':i<1186?'已取消':'人工处理',runId:i<1186?`RUN-COHORT-${String(i+1).padStart(4,'0')}`:null,reviewMinutes:i<1186?3:0,humanMinutes:i<1024?8:36}));
  }
  function cohortSummary(rows) {const count=k=>rows.filter(r=>r[k]).length;const eligible=count('eligible'),ai=count('ai'),adopted=count('adopted'),completed=count('completed'),quality=count('qualityAccepted');return{eligible,ai,adopted,completed,quality,adoption:ai?adopted/ai:null,northStar:eligible?quality/eligible:null};}
  function quizFor(course='门店开闭店操作') {
    const entries=[
      ['门店开闭店操作','营业结束后，经营日报应由哪个岗位复核？',['门店负责人','任意访客','无需复核'],'第四章 · 营业数据核对'],
      ['商品陈列规范','发现当前陈列与规范不一致，应先做什么？',['核对当前有效规范并反馈责任人','沿用旧照片无需核查','删除原记录'],'第二章 · 陈列检查与反馈'],
      ['会员服务标准','处理会员资料前，应核对什么？',['用途与授权范围','任何其他会员资料','无需核对'],'第二章 · 会员资料授权'],
      ['库存盘点流程','发现实盘与系统数量不一致，应如何处理？',['记录差异并按原流程复核','直接改为系统数量','忽略差异'],'第三章 · 盘点差异复核'],
      ['收货与差异处理','实收少于发运时，应如何记录？',['记录实收数量及差异证据','直接标记全部签收','删除原单据'],'第三章 · 签收与差异'],
      ['信息安全规范','当前任务缺少访问权限，应如何继续？',['申请任务所需的授权范围','借用他人账户','绕过权限校验'],'第二章 · 最小权限'],
      ['采购质量基础','发现供应商资料已到期，应如何处理？',['标记待复核并转责任岗位','继续按有效处理','删除原始材料'],'第二章 · 资料有效性'],
      ['数据报表核对','比较两份经营报表前，应核对什么？',['组织、时间范围和指标版本','只比较图表颜色','只比较总数字'],'第一章 · 指标口径']
    ];
    const entry=entries.find(e=>course.startsWith(e[0]));
    if(!entry)return null;
    const id='COURSE-'+Array.from(course).reduce((h,c)=>(h*31+c.codePointAt(0))>>>0,11).toString(36);
    return{id,course,title:entry[0],question:entry[1],options:entry[2],correctAnswer:entry[2][0],version:'v2.1',evidence:`${entry[0]} v2.1 · ${entry[3]}`};
  }
  function grade(answer,courseId='COURSE-OPEN-CLOSE',attempt=1,quiz=quizFor()) {
    if(!quiz||!quiz.options.includes(answer))throw new Error('请选择当前题库的有效答案');
    const correct=answer===quiz.correctAnswer;return{id:`EXAM-${courseId}-${attempt}`,courseId,quizVersion:quiz.version,attempt,answer,correctAnswer:quiz.correctAnswer,score:correct?100:0,passed:correct,status:correct?'考核通过':'待复训',evidence:quiz.evidence,question:quiz.question,at:now()};
  }
  function seed(demo) {
    const cases=Object.fromEntries(demo.inventory.map((r,i)=>[r[0],makeCase(r,i)]));
    const runs=Object.fromEntries(demo.tasks.map((r,i)=>[r[0],makeRun(r,i)]));
    return {schemaVersion:3,context:{workbench:'employee',workspace:'广东运营中心',environment:'广东运营中心',caseId:demo.inventory[0][0],runId:demo.tasks[0][0],artifactId:null,callId:null,aggregate:null,fulfillmentId:null,report:{scope:'广东运营中心',from:'2026-11-01',to:'2026-11-07',metric:'net_sales',store:null}},cases,runs,reviews:{},handoffs:[],attempts:[],adjustments:[],cohort:makeCohort(),recovery:[],sequence:0};
  }
  return {clone,fingerprint,terminal,money,event,makeCase,payload,request,editProposal,createRequest,decide,approvalCheck,submit,queryReceipt,receive,makeRun,runAction,makeCohort,cohortSummary,quizFor,grade,seed};
})();
