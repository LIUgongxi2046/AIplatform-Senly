'use strict';
/* Shared business scenarios. Fixture provenance and verification live in the delivery report. */
const SenlyScenarioV4 = {
  revision: 1,
  owned: /^[WBOEIPCQUGZXY]/,
  excluded: new Set(['U08','U09']),
  overrides: new Set(['B03','O03','I13','I14','I15','C02','C03','C04','C05','Q01','Q02','Q03','Q04','U03','U05','U06','U07','G01','G03','G07','Z01','Z04','Z05','Z07','X04']),
  coverage: {},
  state(){ return SenlyBusinessV2.state().scenarioV4; },
  money(n){return n!==null&&n!==undefined&&String(n).trim()!==''&&Number.isFinite(Number(n))?'¥'+Number(n).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}):'待确认';},
  action(label,act,extra='',primary=false){return `<button type="button" class="button${primary?' primary':''}" data-scenario-action="${act}" ${extra}>${esc(label)}</button>`;},
  route(id,label,params={},cls='button'){const p=new URLSearchParams(params);return `<a class="${cls}" href="#${id}${p.toString()?'?'+p.toString():''}">${esc(label)}</a>`;},
  form(id,body,label){return `<form id="scenario-${id}" data-contract-form><div class="form-grid">${body}</div><div class="form-actions"><button type="submit" class="button primary">${esc(label)}</button></div><p class="scenario-form-error" role="alert"></p></form>`;},
  table(headers,rows){return `<div class="table-wrap"><table><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(v=>`<td>${v}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;},
  rows(headers,rows){return this.table(headers,rows.map(r=>r.map(esc)));},
  entityConfig(id){
    if(['I14','I15'].includes(id))return {key:'supplier',collection:'suppliers',selection:'I14',list:'I13',label:'供应商档案',index:1};
    if(['C02','C03','C04','C05'].includes(id))return {key:'ticket',collection:'tickets',selection:'C02',list:'C01',label:'客服工单',index:0};
    if(['Q02','Q03','Q04'].includes(id))return {key:'recall',collection:'recalls',selection:'Q02',list:'Q01',label:'质量通知',index:0};
    if(['Z04','Z05','Z06','Z07'].includes(id))return {key:'device',collection:'devices',selection:'Z04',list:'Z01',label:'设备',index:0};
    return null;
  },
  selectedEntity(config){
    const state=this.state(),items=state[config.collection],params=new URLSearchParams(location.hash.split('?')[1]||''),selected=saved.selection[config.selection];
    if(params.has(config.key))return items.find(item=>item.id===params.get(config.key))||null;
    if(selected)return items.find(item=>item.id===selected[config.index])||null;
    const id=state[config.key+'Id'];return id?items.find(item=>item.id===id)||null:items[0]||null;
  },
  entitySelection(config,item){
    return config.key==='supplier'?[item.name,item.id,item.documents,item.expires,item.status]:config.key==='ticket'?[item.id,item.title,item.member,item.owner,item.status]:config.key==='recall'?[item.id,item.product,item.batch,String(item.rows.length),'处理中']:[item.id,item.employee,item.os,item.client,item.status];
  },
  entityLink(id,label,cls='button'){
    const config=this.entityConfig(id),item=config?this.selectedEntity(config):null;
    return config&&item?this.route(id,label,{[config.key]:item.id},cls):link(id,label,cls);
  },
  missingEntity(config){return head(config.label+'未找到',link(config.list,'返回列表'))+panel('请选择有效记录','<p>当前编号没有对应的'+esc(config.label)+'。请返回列表选择原记录后继续，已有审批与回执保持原值。</p>');},
  identityPerson(){
    const people=SenlyPeopleV4.employees(),params=new URLSearchParams(location.hash.split('?')[1]||''),selected=saved.selection.G03;
    if(params.has('employee'))return people.find(p=>p.id===params.get('employee')||p.hrId===params.get('employee'))||null;
    if(selected)return people.find(p=>p.id===(selected[6]||selected[1])||p.hrId===selected[1])||null;
    return people[0]||null;
  },
  seed(){
    const business=SenlyBusinessV2.state();
    if(!business.scenarioV4){
      const state=business.scenarioV4={revision:this.revision,asOf:'2026-11-07 15:40',caseIds:[],runIds:[],ticketId:'CS-1107-0068',supplierId:'SUP-00246',deviceId:'GZ-TH-0248',recallId:'QC-202611-008',events:[],budgetChanges:[],costRequests:[],deviceRequests:[],preferences:{},coverage:{}};
      this.seedCases(business,state);
      this.seedRecords(business,state);
    }
    this.hydrateLists();
    return business.scenarioV4;
  },
  seedCases(business,state){
    const definitions=[
      ['INV-V4-4101','电子体温计','佛山禅城祖庙店','到货短少',8,38,'李晓晴','partial',30,28,'物流复核运单 POD-1107-381：外箱完好，实收 28 支，短少 2 支。门店实收与承运签收照片分别保留。',0.92,'广东供应链中心','GD-SUP-02'],
      ['INV-V4-4102','医用外科口罩','东莞南城鸿福店','回执延迟',30,120,'陈嘉宁','unknown',90,0,'ERP 已接收网关请求，17 秒内未返回业务单号；仅按原请求查询，已查询 2 次，未重复写入。',0.78,'广东供应链中心','GD-SUP-02'],
      ['INV-V4-4103','医用纱布','广州越秀中山店','预算待复核',12,132,'李晓晴','rejected',120,0,'本笔 ¥1,080，门店可用采购预算 ¥640。需补充跨店调拨比较与预算追加依据后重新送审。',0.46,'广东运营中心','GD-OPS-01'],
      ['INV-V4-4104','棉签','广州天河体育西店','包装数修正',20,100,'周敏','revision',96,0,'供货包装由 20 包 / 箱改为 24 包 / 箱，原批准 80 包保留；现申请 96 包必须独立复核。',0.53,'广东供应链中心','GD-SUP-02'],
      ['INV-V4-4105','维生素C片','深圳南山科技园店','供应商资质到期',18,72,'陈嘉宁','deferred',54,0,'SUP-V4-0186 的运输温控委托资质于 11月6日到期；新批次采购暂缓，转质量负责人核查续期文件。',0.65,'质量与药事中心','GD-QUALITY-03'],
      ['INV-V4-4106','医用外科口罩','江门蓬江白沙店','指定批次冻结',44,44,'王静','frozen',0,0,'QC-V4-011 指定批次待核查，账面 44 盒中已隔离 30 盒、另 14 盒待门店盘点；冻结批次不进入可用量。',0.39,'质量与药事中心','GD-QUALITY-03'],
      ['INV-V4-4107','维生素C片','东莞南城鸿福店','分批发运',24,80,'李晓晴','split',56,0,'首批 48 盒已发运，余量 8 盒待仓库调拨；承运截止窗口错过，预计到店由 11月7日18:00 调整为 11月8日12:00。',0.71,'广东供应链中心','GD-SUP-02'],
      ['INV-V4-4108','电子体温计','广州天河体育西店','已核销差异',16,40,'周敏','completed',24,24,'申请 24 支、发运 24 支、实收 24 支；门店已验收，费用归入发起时成本中心，后续人员调岗不回写历史账。',0.44,'广州天河运营组','GD-TH-0248'],
      ['INV-V4-4109','乳胶检查手套','珠海香洲迎宾店','审批已过期',6,42,'陈嘉宁','expired',36,0,'审批有效期已结束，尚未向原系统提交；当前参数与审批快照一致，但须重新获得有效批准。',0.34,'广东供应链中心','GD-SUP-02']
    ];
    const baseTime=Date.parse('2026-11-07T14:21:00+08:00');
    definitions.forEach((d,index)=>{
      const [id,product,store,exception,available,safety,owner,kind,quantity,received,note,cost,org,costCenter]=d;
      const c=SenlyDomain.makeCase([id,product,store,exception,available,safety,owner],index+100);
      c.sourceVersion='WMS-20261107-'+(kind==='expired'?'0700':'1420')+'-'+id;c.sourceAt=kind==='expired'?'2026-11-07T07:00:00+08:00':'2026-11-07T14:20:00+08:00';c.scenarioKind=kind;c.note=note;c.costCenter=costCenter;c.warehouse=index%2?'广州中心仓':'佛山中心仓';
      if(product==='乳胶检查手套'){c.unit='盒';c.price=26;c.batch='LOT-261025';}
      c.proposal.reason=note;
      if(kind!=='frozen'){
        if(kind!=='revision')c.proposal.quantity=quantity;
        SenlyDomain.createRequest(c,owner);
        if(kind==='rejected')SenlyDomain.decide(c,'reject',note,'预算复核 · 林悦',baseTime);
        else if(kind==='deferred')SenlyDomain.decide(c,'defer',note,'质量复核 · 王静',baseTime);
        else {
          SenlyDomain.decide(c,'approve','核对商品、门店、批次、整数包装和预算归属；批准当前申请快照。','独立复核 · 陈岚',baseTime);
          if(kind==='revision'){SenlyDomain.editProposal(c,quantity,note);SenlyDomain.createRequest(c,owner);}
          else if(kind==='unknown'){SenlyDomain.submit(c,'unknown',baseTime+60000);SenlyDomain.queryReceipt(c,'unknown');SenlyDomain.queryReceipt(c,'unknown');}
          else if(kind!=='expired'){
            SenlyDomain.submit(c,'accepted',baseTime+60000);
            c.fulfillment.warehouse=c.warehouse;
            if(kind==='partial'||kind==='completed')SenlyDomain.receive(c,received,note);
            if(kind==='split'){Object.assign(c.fulfillment,{shipped:48,status:'分批发运',expectedAt:'2026-11-08 12:00',backorder:8});SenlyDomain.event(c,'仓库分批发运',note);}
          }
        }
      }else{c.physicalQuantity=44;c.available=0;c.quarantined=30;c.pendingCount=14;c.batch='LOT-261029';SenlyDomain.event(c,'冻结指定批次',note);}
      const caseTime=kind==='expired'?Date.parse('2026-11-07T07:05:00+08:00'):baseTime+index*180000;
      if(kind==='expired'){c.sourceAt='2026-11-07T07:00:00+08:00';}
      const historicalAt=n=>new Date(caseTime+n*60000).toISOString();
      c.requests.forEach((r,n)=>{r.createdAt=historicalAt(n);if(r.submittedAt)r.submittedAt=historicalAt(n+2);if(r.receipt)r.receipt.at=historicalAt(n+3);});
      c.approvals.forEach((a,n)=>{a.at=historicalAt(n+1);a.expiresAt=new Date(caseTime+60000+8*3600000).toISOString();});
      c.events.forEach((e,n)=>e.at=historicalAt(n));
      c.fulfillment?.differences.forEach((x,n)=>x.at=historicalAt(n+5));
      c.runId='RUN-'+id;business.cases[id]=c;
      const runtime=['partial','completed','split'].includes(kind)?'已完成':kind==='unknown'?'运行中':kind==='deferred'?'已暂停':'待审核';
      const run=SenlyDomain.makeRun([c.runId,product+' · '+exception,'库存供应链',owner,runtime,'14:'+String(21+index).padStart(2,'0'),'¥'+cost],100+index);
      run.caseId=id;run.businessKey=id;run.createdAt='2026-11-07 '+(kind==='expired'?'07:05':'14:'+String(21+index*3).padStart(2,'0'));
      run.events=c.events.map(SenlyDomain.clone);run.caseEventCount=c.events.length;
      run.business={partial:'部分签收',unknown:'提交结果未知',rejected:'已退回补充',revision:'待重新审批',deferred:'等待资质复核',frozen:'批次隔离中',split:'分批履约中',completed:'业务已完成',expired:'审批过期未提交'}[kind];
      run.audit=kind==='frozen'?'待门店盘点证据':'完整';
      run.artifacts=[{id:'ART-'+run.id+'-01',runId:run.id,version:'v1.0',title:product+' · '+exception+'处理记录',format:'Markdown',status:kind==='completed'?'已接收':'待复核',owner,body:`# ${product} · ${exception}\n\n## 业务对象\n${id} · ${c.productId} · ${c.batch}\n${store}；来源 ${c.sourceVersion}，截至 ${c.sourceAt.replace('T',' ').slice(0,16)}。\n\n## 已核对事实\n${note}\n\n## 数量与费用\n${kind==='frozen'?'账面 44 盒，已隔离 30 盒，另 14 盒待盘点；确认可用 0 盒，冻结范围核对前不进入自动补货。':'当前可用 '+available+' '+c.unit+'，建议 '+quantity+' '+c.unit}，单价 ¥${c.price.toFixed(2)} / ${c.unit}，建议金额 ¥${(quantity*c.price).toFixed(2)}。\n\n## 当前处理边界\n${run.business}。请求 ${SenlyDomain.request(c)?.id||'未创建'}；当前执行 ${runtime}，不代表后续履约已完成。\n\n## 下一步\n${kind==='unknown'?'仅查询原请求回执，保持同一幂等键。':kind==='partial'?'门店确认实收，物流岗位补充短少原因和运单证据。':kind==='revision'?'新数量重新审批，历史审批的 80 包快照保持不变。':kind==='completed'?'保留接收记录与费用快照，结束本次处置。':'由责任岗位复核当前阻塞项，并保留原材料版本。'}`}];
      const call=run.calls[0];Object.assign(call,{employeeId:'EMP-'+(['李晓晴','陈嘉宁','王静','刘欣','周敏','赵诚'].indexOf(owner)+1001),orgAtCall:org,costCenter,at:run.createdAt,priceVersion:'PRICE-CN-2026.11-r3',confirmed:kind!=='unknown',amount:kind==='unknown'?null:cost,providerReceipt:kind==='unknown'?null:'USAGE-'+run.id+'-01'});
      run.metering=call.confirmed?'已结算':'待回执';business.runs[run.id]=run;state.caseIds.push(id);state.runIds.push(run.id);
    });
    const handoffs=[
      ['HANDOFF-V4-5101','INV-V4-4101','库存供应链 · 陈嘉宁','确认短少 2 支的承运责任；补充 POD 照片和仓库复核，门店已签收 28 支不重复扣减。','处理中','2026-11-07 14:50'],
      ['HANDOFF-V4-5102','INV-V4-4105','药事服务 · 王静','核对续期文件原件、有效日期和供应商覆盖范围；资质未确认前不继续采购提交。','待接收','2026-11-07 16:00'],
      ['HANDOFF-V4-5103','INV-V4-4107','数据管理 · 赵诚','核对 WMS 首批 48 盒与 ERP 申请 56 盒的映射；余量 8 盒保留在原单。','已完成','2026-11-07 15:00']
    ];
    handoffs.forEach(([id,caseId,recipient,reason,status,due])=>{const r=business.runs[business.cases[caseId].runId];business.handoffs.push({id,runId:r.id,businessKey:caseId,title:r.title,sender:r.owner,recipient,reason,status,due,artifactVersions:r.artifacts.map(a=>a.id+' '+a.version),at:'2026-11-07T06:40:00.000Z',resolution:status==='已完成'?'已确认原单 56 盒，首批发运 48 盒、待发 8 盒，字段映射无误。':''});SenlyDomain.event(r,'跨部门交接',id+' → '+recipient+' · '+status);});
    ['门店开闭店操作','收货与差异处理','采购质量基础'].forEach((course,index)=>{const quiz=SenlyDomain.quizFor(course),attempt=SenlyDomain.grade(quiz.options[index===1?1:0],quiz.id,1,quiz);Object.assign(attempt,{course,employee:'李晓晴',at:'2026-11-06T08:3'+index+':00.000Z'});business.attempts.push(attempt);});
  },
  seedRecords(business,state){
    state.suppliers=[
      {id:'SUP-00246',name:'华南医药供应有限公司',documents:12,expires:'2027-06-30',status:'已核查',version:'v3.2',owner:'王静',scope:'常温药品与器械配送',missing:'无',review:'approved',requestId:'SRM-1107-0246',docs:[['经营资质','2027-06-30','已核对','CERT-246-01'],['质量协议','2027-12-31','已核对','QA-246-03'],['配送授权','2027-03-31','已核对','AUTH-246-04']]},
      {id:'SUP-00128',name:'粤康医疗用品有限公司',documents:10,expires:'2026-12-31',status:'待复核',version:'v2.3',owner:'王静',scope:'一次性医用耗材',missing:'变更后的经营地址需核对原件',review:'pending',requestId:'SRM-1107-0128',docs:[['经营资质','2026-12-31','待复核','CERT-128-01'],['地址变更函','2026-12-31','待补原件','CHANGE-128-02'],['质量协议','2027-06-30','已核对','QA-128-03']]},
      {id:'SUP-V4-0186',name:'岭南康源医药有限公司',documents:14,expires:'2026-11-06',status:'资质到期',version:'v4.1',owner:'王静',scope:'常温与温控委托配送',missing:'温控委托资质已过期；续期扫描件缺签章页',review:'deferred',requestId:'SRM-V4-0186',caseId:'INV-V4-4105',docs:[['经营资质','2027-08-31','已核对','CERT-186-01'],['温控委托资质','2026-11-06','已到期','COLD-186-08'],['续期文件','待确认','缺签章页','RENEW-186-09'],['质量协议','2027-02-28','已核对','QA-186-06']]},
      {id:'SUP-V4-0273',name:'珠江精密医疗器械有限公司',documents:9,expires:'2026-11-20',status:'即将到期',version:'v2.6',owner:'王静',scope:'电子体温计与测量器械',missing:'13 天内到期，采购周期跨过有效期',review:'pending',requestId:'SRM-V4-0273',caseId:'INV-V4-4101',docs:[['经营资质','2026-11-20','即将到期','CERT-273-01'],['产品授权','2027-03-30','已核对','AUTH-273-02'],['售后协议','2027-03-30','已核对','SERVICE-273-03']]},
      {id:'SUP-V4-0304',name:'佛山嘉和健康供应链有限公司',documents:11,expires:'2027-04-30',status:'退回补件',version:'v1.8',owner:'王静',scope:'门店耗材与低值器械',missing:'受托销售企业名称与发票抬头不一致',review:'rejected',requestId:'SRM-V4-0304',docs:[['经营资质','2027-04-30','已核对','CERT-304-01'],['发票抬头','无到期日','名称不一致','TAX-304-02'],['销售授权','2027-04-30','待更正','AUTH-304-04']]}
    ];
    state.tickets=[
      {id:'CS-1107-0068',title:'订单配送进度查询',member:'陈**',owner:'刘欣',status:'处理中',order:'ORD-1106-24816',channel:'企业微信',priority:'高',deadline:'2026-11-07 16:00',sourceVersion:'OMS-20261107-1428',policy:'配送服务说明 v2.8',authorization:'2026-11-30',runId:'RUN-1107-0839',facts:[['订单金额','¥286.40'],['物流单号','WAY-7610024816'],['最近节点','11月7日 09:18 · 东莞转运中心'],['承诺窗口','11月7日 18:00 前'],['已核对异常','物流 5 小时未更新，尚未确认丢件']],body:'您好，您订单的最近物流节点为今天 09:18 到达东莞转运中心。我们已将节点更新延迟转交物流服务核查，并将在今天 16:00 前向您反馈核查进展。当前没有新的签收记录，您可在原订单页查看后续物流更新。',version:2,approval:null,request:null,events:[['10:28','读取订单与物流','OMS-20261107-1028'],['11:10','转交物流核查','HANDOFF-CS-0068'],['14:28','更新回复依据','等待承运方提供下一节点']]},
      {id:'CS-1107-0067',title:'积分到账时间咨询',member:'李**',owner:'周敏',status:'待回复',order:'ORD-1105-18971',channel:'企业微信',priority:'中',deadline:'2026-11-07 17:00',sourceVersion:'CRM-POINTS-20261107-1412',policy:'会员积分规则 v3.1',authorization:'2026-12-31',facts:[['应入账积分','186 分'],['已入账','0 分'],['待结算订单','1 笔'],['结算条件','确认收货后 24 小时内']],body:'已核对您的订单仍处于待结算状态，确认收货后将按会员积分规则入账。我们会持续关注这笔积分记录。',version:1,events:[['14:12','核对积分账本','POINTS-18971']]},
      {id:'CS-1107-0066',title:'发票申请进度查询',member:'林**',owner:'刘欣',status:'已完成',order:'ORD-1103-19286',channel:'企业微信',priority:'低',deadline:'2026-11-06 18:00',sourceVersion:'OMS-INVOICE-20261106',policy:'电子发票服务 v1.6',authorization:'2026-12-31',facts:[['发票金额','¥128.00'],['发票编号','INV-E-7619286'],['税务状态','已开具'],['领取方式','原订单页下载']],body:'您的电子发票已开具，可在原订单详情的发票服务中下载。发票金额 ¥128.00。',version:1,request:{id:'MSG-1107-0066',version:1,status:'已送达',receipt:'CRM-ACK-0066',attempts:1,queries:0,at:'2026-11-07 09:40'},events:[['09:39','发票状态核对','INV-E-7619286'],['09:40','渠道送达','CRM-ACK-0066']]},
      {id:'CS-1107-0065',title:'会员资料更新',member:'张**',owner:'周敏',status:'待处理',order:'CRM-MEMBER-7816',channel:'门店服务',priority:'中',deadline:'2026-11-08 12:00',sourceVersion:'CRM-PROFILE-20261107',policy:'会员资料管理 v2.2',authorization:'待本人确认',facts:[['申请变更','联系方式'],['身份校验','待本人完成'],['资料范围','仅本次本人资料'],['外发条件','核对本人授权']],body:'您的资料更正申请已登记。请先在会员页面完成本人身份校验，再由服务岗位核对变更内容。',version:1,events:[['11:20','登记资料更正','未执行资料写入']]},
      {id:'CS-V4-4201',title:'拆单配送缺少 1 个包裹',member:'周**',owner:'刘欣',status:'跨部门处理中',order:'ORD-1105-68231',channel:'企业微信',priority:'紧急',deadline:'2026-11-07 15:30',sourceVersion:'OMS-20261107-1500',policy:'拆单履约规范 v2.2',authorization:'2026-12-31',facts:[['拆单数量','3 个包裹'],['已签收','2 个包裹'],['待核对包裹','PKG-68231-03'],['未签收商品','电子体温计 × 2 支'],['订单退款','未发起，须先核对实收']],body:'已核对您的订单分为 3 个包裹，当前有 2 个签收记录，第三个包裹仍待物流核查。我们已联系承运方核对，并将在今天 15:30 前反馈，不会将部分签收标记为整单签收。',version:3,request:{id:'MSG-V4-4201-r2',version:2,status:'回执待确认',receipt:null,attempts:1,queries:2,at:'2026-11-07 14:35'},events:[['13:02','会员报告短少','工单材料 v1.0'],['13:20','订单拆分核对','OMS 3 包 / 签收 2 包'],['14:35','渠道请求已登记','MSG-V4-4201-r2'],['14:50','查询原请求回执','未重复发送']]},
      {id:'CS-V4-4202',title:'随访授权到期后转人工确认',member:'许**',owner:'王静',status:'授权待补充',order:'FU-V4-6218',channel:'电话',priority:'中',deadline:'2026-11-08 12:00',sourceVersion:'CRM-CONSENT-20261107',policy:'会员服务授权 v2.3',authorization:'2026-11-05',facts:[['服务用途','既有服务回访'],['授权期限','2026-11-05 已结束'],['最近触达','2026-10-22'],['当前动作','暂停外呼，等待新授权']],body:'核对服务授权有效期后再安排后续回访。当前不执行外呼，也不转交超出本次用途的资料。',version:1,events:[['09:00','授权核验未通过','CONSENT-V4-6218 已到期']]},
      {id:'CS-V4-4203',title:'重复扣款核对与财务交接',member:'孙**',owner:'刘欣',status:'待财务回执',order:'ORD-1106-76128',channel:'企业微信',priority:'高',deadline:'2026-11-07 17:30',sourceVersion:'PAY-20261107-1450',policy:'支付差异处理 v1.9',authorization:'2026-12-31',facts:[['订单应收','¥168.00'],['支付渠道记录','2 笔 ¥168.00'],['商户结算记录','1 笔确认 / 1 笔待回执'],['财务处理单','FIN-V4-76128']],body:'已登记您反馈的支付差异，财务正在按原支付流水核对。当前尚未确认第二笔完成结算，核对前不会重复发起退款。',version:1,events:[['14:20','登记支付差异','原支付流水保持不变'],['14:50','财务接收核查','FIN-V4-76128']]}
    ];
    state.recalls=[{id:'QC-202611-008',product:'医用外科口罩',batch:'LOT-260912',unit:'盒',version:'v1.0',owner:'王静',deadline:'2026-11-08 18:00',reason:'供应商质量通知：核对指定批次包装标识与在库范围。',source:'QA-NOTICE-202611-008',rows:[]},{id:'QC-V4-011',product:'医用外科口罩',batch:'LOT-261029',unit:'盒',version:'v1.2',owner:'王静',deadline:'2026-11-08 12:00',reason:'批次追溯资料补充核查，门店隔离与实盘数尚未全部回传。',source:'QA-NOTICE-V4-011',caseId:'INV-V4-4106',rows:[]},{id:'QC-V4-012',product:'电子体温计',batch:'LOT-261006',unit:'支',version:'v2.0',owner:'王静',deadline:'2026-11-09 18:00',reason:'产品说明书版本更新，核对门店存量与替换材料接收情况。',source:'QA-NOTICE-V4-012',caseId:'INV-V4-4101',rows:[]}];
    const stores=[...SAMPLE_STORES,'惠州惠城江北店','中山石岐湖滨店','江门蓬江白沙店','珠海香洲迎宾店'];
    const quantities=[20,18,16,16,15,15,15,15,14,14,14,14,20,18,14,10];
    state.recalls[0].rows=quantities.map((quantity,i)=>({id:'QC-008-STORE-'+String(i+1).padStart(2,'0'),store:stores[i],quantity,isolated:i<12?quantity:0,accepted:i<14,completed:i<12,owner:['李晓晴','周敏','陈嘉宁','王静'][i%4],evidence:i<12?'QC-ACK-008-'+String(i+1).padStart(2,'0'):i<14?'待上传处置证据':'待门店接收',updatedAt:i<12?'11月7日 14:'+String(10+i):'11月7日 15:20'}));
    state.recalls[1].rows=[{id:'QC-011-STORE-01',store:'江门蓬江白沙店',quantity:44,isolated:30,accepted:true,completed:false,owner:'周敏',evidence:'ISO-V4-4106，余量 14 盒待盘点',updatedAt:'11月7日 14:40'},{id:'QC-011-STORE-02',store:'广州天河体育西店',quantity:28,isolated:28,accepted:true,completed:true,owner:'李晓晴',evidence:'QC-ACK-011-02',updatedAt:'11月7日 14:50'},{id:'QC-011-STORE-03',store:'佛山禅城祖庙店',quantity:16,isolated:0,accepted:false,completed:false,owner:'陈嘉宁',evidence:'终端离线，等待接收',updatedAt:'11月7日 13:25'}];
    state.recalls[2].rows=[{id:'QC-012-STORE-01',store:'佛山禅城祖庙店',quantity:28,isolated:0,accepted:true,completed:false,owner:'周敏',evidence:'说明书替换清单待复核',updatedAt:'11月7日 15:00'},{id:'QC-012-STORE-02',store:'广州越秀中山店',quantity:18,isolated:18,accepted:true,completed:true,owner:'王静',evidence:'QC-ACK-012-02',updatedAt:'11月7日 14:52'}];
    state.devices=[
      ['GZ-TH-0248','李晓晴','Windows 11','2.4.1','在线','Chrome 142','2.4.0','DEVICE-POLICY-v1.8','2026-11-07 15:38','2027-02-01','EMP-1001',38,86,'正常'],
      ['GZ-YX-0186','周敏','Windows 11','2.4.1','在线','Edge 142','2.4.0','DEVICE-POLICY-v1.8','2026-11-07 15:37','2027-01-15','EMP-1005',42,123,'正常'],
      ['FS-CC-0032','王静','Windows 10','2.3.8','待更新','Edge 140','2.3.5','DEVICE-POLICY-v1.7','2026-11-07 14:52','2026-11-10','EMP-1003',61,240,'更新待重启'],
      ['DG-NC-0126','陈嘉宁','Windows 11','2.4.1','离线','Chrome 141','2.4.0','DEVICE-POLICY-v1.8','2026-11-07 11:06','2026-12-30','EMP-1002',null,null,'策略送达待回执'],
      ['SZ-NS-0086','刘欣','macOS 15','2.4.1','在线','Chrome 142','2.4.0','DEVICE-POLICY-v1.8','2026-11-07 15:39','2027-02-14','EMP-1004',26,71,'正常'],
      ['JM-PJ-0044','周敏','Windows 11','2.4.0','授权待续期','Edge 142','2.4.0','DEVICE-POLICY-v1.8','2026-11-07 15:20','2026-11-06','EMP-1005',49,168,'设备证书已到期'],
      ['ZH-XZ-0026','陈嘉宁','Windows 11','2.4.1','维护中','Chrome 142','2.4.0','DEVICE-POLICY-v1.8','2026-11-07 14:45','2027-03-08','EMP-1002',72,320,'磁盘可用 1.8 GB'],
      ['GZ-DEV-0106','赵诚','Windows 11','2.5.0-rc.2','灰度验证','Edge 142','2.5.0-rc.1','DEVICE-POLICY-v1.9-rc','2026-11-07 15:40','2027-02-01','EMP-1006',31,65,'3 项兼容性待复验']
    ].map(([id,employee,os,client,status,browser,extension,policy,lastSeen,certificate,employeeId,cpu,latency,health])=>({id,employee,os,client,status,browser,extension,policy,lastSeen,certificate,employeeId,cpu,latency,health,events:[['2026-11-07 08:42','设备认证','DEVICE-AUTH-'+id],['2026-11-07 11:00','策略同步',status==='离线'?'送达待回执':policy],['2026-11-07 15:20','健康检查',health]]}));
    state.authorizationEvents=[
      ['AUTH-V4-7101','2026-11-07 14:42','EMP-1001 / 李晓晴','经营指标 · 仅查询','广东运营中心','2026-12-31','已生效','陈嘉宁','IAM-EVT-7101'],
      ['AUTH-V4-7102','2026-11-07 13:30','EMP-1005 / 周敏','质检材料 · 只读','QC-V4-011 / 3 家门店','2026-11-09 18:00','待独立复核','王静','IAM-EVT-7102'],
      ['AUTH-V4-7103','2026-11-07 11:20','svc-daily-report','净销售额 · 聚合查询','广东 128 家门店','2026-11-30','已生效','赵诚','IAM-EVT-7103'],
      ['AUTH-V4-7104','2026-11-07 11:06','EMP-1002 / 陈嘉宁','设备授权撤销','DG-NC-0126','立即生效','终端待送达','孙睿','IAM-EVT-7104'],
      ['AUTH-V4-7105','2026-11-06 18:00','EMP-1004 / 刘欣','会员导出','未获批用途','不适用','已拒绝','陈嘉宁','IAM-EVT-7105'],
      ['AUTH-V4-7106','2026-11-06 17:30','EMP-1005 / 周敏','原岗位导出授权','广州天河运营组','2026-11-06 18:00','已到期','赵诚','IAM-EVT-7106']
    ];
    state.budgets=[{id:'BGT-GD-202611-OPS',costCenter:'GD-OPS-01',name:'广东运营中心',limit:20000,owner:'李晓晴'},{id:'BGT-GD-202611-SUP',costCenter:'GD-SUP-02',name:'广东供应链中心',limit:8000,owner:'陈嘉宁'},{id:'BGT-GD-202611-QUALITY',costCenter:'GD-QUALITY-03',name:'质量与药事中心',limit:4500,owner:'王静'},{id:'BGT-GD-202611-TH',costCenter:'GD-TH-0248',name:'广州天河运营组',limit:1500,owner:'周敏'}];
    state.financialEvidence=[{id:'BILL-V4-8101',callId:'CALL-RUN-INV-V4-4102-01',type:'供应商回执延迟',status:'待供应商回执',amount:null,estimate:0.78,reason:'当前原生用量已记录，确认费用保持未知，未计入已结算合计。'},{id:'BILL-V4-8102',callId:'CALL-RUN-INV-V4-4101-01',type:'成本中心待更正',status:'待财务复核',amount:0.92,estimate:0.92,reason:'发起时归属 GD-SUP-02；申请按经批准的项目分摊至 GD-QUALITY-03。历史调用不回写。',from:'GD-SUP-02',to:'GD-QUALITY-03'}];
    state.scenes=[
      {name:'门店经营日报',domain:'经营分析',owner:'李晓晴',score:92,status:'运营中',scope:'广东 128 家门店',budget:4000,version:'v2.4.1',system:'BI 经营看板',objective:'由昨日结算数据形成可核对的日报，异常项进入责任事项。',criteria:[['销售额口径一致','118 / 120','2 条跨日退款待复核'],['引用可定位','120 / 120','源记录与版本完整'],['业务接收','116 / 120','4 份等待门店负责人接收']],dependencies:['ERP 销售结算 v1.6','门店组织主数据 v3.2','经营分析 Skill v2.4'],evidence:'EVI-REPORT-v1.2',route:'E01'},
      {name:'库存异常助手',domain:'库存供应链',owner:'陈嘉宁',score:86,status:'运营中',scope:'广东 48 家门店 / 2 个中心仓',budget:8000,version:'v1.8.2',system:'ERP 库存工作区',objective:'发现库存异常、复核补货方案，并追踪原系统回执与完整履约。',criteria:[['审批参数一致','64 / 64','历史批准快照不可回写'],['重复提交','0 / 64','未知回执只查询原请求'],['签收完整','57 / 64','3 单部分签收 / 4 单在途']],dependencies:['WMS 库存快照','ERP 补货申请','供应商资质台账'],evidence:'EVI-INV-v2.3',route:'I01'},
      {name:'药师资料助手',domain:'药事服务',owner:'王静',score:88,status:'运营中',scope:'持证药师 / 授权材料',budget:4500,version:'v2.1.0',system:'药事服务系统',objective:'整理资料、定位原文与缺失项，专业判断由责任药师完成。',criteria:[['字段与原文一致','78 / 80','2 条签署页缺失'],['专业复核','76 / 80','4 条待补资料'],['越权输出','0 / 80','无自动作出专业结论']],dependencies:['授权资料库 v2.1','药师身份范围','原业务复核编号'],evidence:'EVI-PHARM-v2.0',route:'P01'},
      {name:'会员服务助手',domain:'客户服务',owner:'刘欣',score:84,status:'优化中',scope:'企业微信 / 门店服务',budget:3200,version:'v1.6.3',system:'CRM 工单侧栏',objective:'结合订单、政策与授权草拟回复，将物流和财务差异转交责任岗位。',criteria:[['事实与政策一致','92 / 96','4 条节点延迟需等待'],['外发授权','96 / 96','2 条到期已阻止'],['渠道已回执','89 / 96','7 条待查询原请求']],dependencies:['CRM 授权记录','OMS 物流节点','会员政策 v3.1'],evidence:'EVI-CRM-v1.6',route:'C01'},
      {name:'供应商资质核查',domain:'采购质量',owner:'王静',score:79,status:'待补条件',scope:'52 家供应商 / 18 类材料',budget:1800,version:'v1.3.0',system:'SRM 供应商门户',objective:'比较资料有效期与采购交期，识别到期、缺章和主体名称差异。',criteria:[['到期识别','18 / 18','已到期 1 / 13 天内到期 1'],['原件定位','17 / 18','续期签章页待补'],['责任岗位接收','4 / 5','1 项待质量负责人接收']],dependencies:['供应商主档','签章页 OCR 证据','质量协议版本'],evidence:'EVI-SUP-v1.8',route:'I13'}
    ];
  },
  hydrateLists(){
    const state=this.state(),business=SenlyBusinessV2.state();
    if(!state)return;
    const insert=(key,rows)=>{const target=DEMO.datasets[key];if(!target)return;const additions=rows.filter(r=>!target.rows.some(old=>old[0]===r[0]));target.rows.splice(Math.min(4,target.rows.length),0,...additions);};
    insert('plans',[
      ['质量批次回执追踪','每 30 分钟 / 08:00–20:00','QC-202611-008 · 16 家门店','¥120 / 月','待补回执'],
      ['供应商资质到期检查','每天 09:00','52 家供应商 / 30 天预警','¥80 / 月','已启用'],
      ['履约短少事项复核','事件触发：部分签收','佛山 / 东莞中心仓','¥160 / 月','等待人工确认'],
      ['夜间会员触达','每天 21:30','授权会员 / 允许联系时间','¥300 / 月','已暂停'],
      ['门店异常补货建议','每天 14:20','广东 48 家门店','¥500 / 月','预算待复核']
    ]);
    const planNames=['库存短少核对','补货回执查询','预算差异复核','包装版本复核','供应商到期检查','质量批次追踪','分批履约追踪','签收归档','审批期限检查'];
    DEMO.datasets.planRuns.rows=[...DEMO.datasets.planRuns.rows.filter(r=>business.runs[r[2]]).slice(0,4),...state.runIds.map((id,i)=>{const r=business.runs[id];return [planNames[i],r.createdAt,id,r.runtime,r.business,r.metering==='待回执'?'待回执 / 估算 '+this.money(r.cost):this.money(r.cost)];})];
    insert('memories',[
      ['质检材料按批次号展示原文','采购质量核查','本人设置 · 11月6日','2026-12-31','有效'],
      ['日报默认排除未结算订单','经营指标查询','指标口径 v1.6','2027-01-31','有效'],
      ['原天河运营组导出偏好','历史岗位偏好','调岗前设置','2026-11-06','已失效'],
      ['随访不在 20:00 后发起','会员服务时间','本人设置','2027-03-31','有效'],
      ['补货必须显示包装整数','库存异常复核','复核记录 INV-V4-4104','2026-12-31','待本人确认']
    ]);
    insert('scenes',state.scenes.map(x=>[x.name,x.domain,x.owner,x.score+' / 100',x.status]));
    insert('evidence',[
      ['包装整数变化对审批的影响','INV-V4-4104 / ERP','v1.1','2026-11-07','已核查'],
      ['渠道延迟回执与重复发送风险','CS-V4-4201 / CRM','v2.0','2026-11-07','待渠道确认'],
      ['供应商续期签章缺失','SUP-V4-0186 / SRM','v4.1','2026-11-07','待补原件'],
      ['短少签收双边凭据','INV-V4-4101 / WMS','v1.0','2026-11-07','物流复核中']
    ]);
    insert('acceptance',[
      ['库存异常 v1.8.2','审批 / 回执 / 分批履约','陈嘉宁','64','7 项待业务验收'],
      ['会员回复 v1.6.3','政策引用 / 渠道回执 / 授权','刘欣','96','4 项需优化'],
      ['供应商资质 v1.3.0','18 类材料 / 5 种有效性状态','王静','18','1 项待补原件'],
      ['岗位培训 v1.5.1','错题复训 / 跨岗位课程','周敏','72','已完成']
    ]);
    insert('courses',[
      ['收货与差异处理','门店收货岗','6 章','3 / 6','需复训'],
      ['采购质量基础','采购与质量岗','5 章','4 / 5','待考核'],
      ['数据报表核对','运营分析岗','4 章','4 / 4','已完成'],
      ['信息安全规范','全体员工','5 章','2 / 5','学习中']
    ]);
    DEMO.datasets.suppliers.rows=state.suppliers.map(s=>[s.name,s.id,String(s.documents),s.expires,s.status]);
    DEMO.datasets.tickets.rows=state.tickets.map(t=>[t.id,t.title,t.member,t.owner,t.status]);
    insert('campaigns',[
      ['关怀服务授权续期','门店服务','486','2026-11-08','授权待补充'],
      ['积分账本异常回访','企业微信','126','2026-11-08','待核查'],
      ['双十一服务提醒','企业微信','8,432','2026-11-10','频控待复核'],
      ['资料补件进度通知','短信','82','2026-11-07','7 条待回执']
    ]);
    insert('issues',[
      ['体温计短少 2 支物流核查','高','库存供应链 · 陈嘉宁','11月7日 16:00','处理中'],
      ['资质续期缺签章页','高','药事服务 · 王静','11月7日 16:00','待接收'],
      ['重复扣款财务核对','高','财务服务 · 林悦','11月7日 17:30','待回执'],
      ['分批发运数量映射','中','数据管理 · 赵诚','11月7日 15:00','已完成']
    ]);
    DEMO.datasets.recalls.rows=state.recalls.map(q=>[q.id,q.product,q.batch,String(q.rows.length),q.rows.every(r=>r.completed)?'已完成':'处理中']);
    DEMO.datasets.devices.rows=state.devices.map(d=>[d.id,d.employee,d.os,d.client,d.status]);
    insert('pharmacy',[
      ['签署页缺失的材料复核','RX-V4-6201','材料完整性核查','王静','退回补件'],
      ['授权范围发生变化','RX-V4-6202','授权与用途确认','王静','暂停处理'],
      ['多页扫描件版本不一致','RX-V4-6203','材料版本核对','王静','待专业复核'],
      ['已核对原件的资料归档','RX-V4-6204','归档与追溯','王静','已归档']
    ]);
    insert('followups',[
      ['FU-V4-6218','会员 许**','原授权已到期','王静','授权待补充'],
      ['FU-V4-6219','会员 周**','仅既有服务回访','王静','未接通待预约'],
      ['FU-V4-6220','会员 林**','本人确认的随访范围','王静','待专业复核'],
      ['FU-V4-6221','会员 孙**','已撤回本次触达授权','王静','已停止']
    ]);
    insert('credentials',[
      ['vault/crm/service-readonly','生产环境','会员服务只读接口','2026-11-05','13 天后轮换'],
      ['vault/srm/qualification-read','生产环境','供应商资质查询','2026-11-06','范围待复核'],
      ['vault/wms/receipt-query','生产环境','原请求回执查询','2026-11-01','有效'],
      ['vault/desktop/device-enrolment','验证环境','终端入网服务','2026-11-07','轮换待确认']
    ]);
    state.runIds.forEach(id=>{const r=business.runs[id];if(!DEMO.tasks.some(t=>t[0]===id))DEMO.tasks.push([r.id,r.title,r.domain,r.owner,r.runtime,r.createdAt.slice(-5),this.money(r.cost),'R02']);});
    Object.assign(PAGE_DATA.W14.fields,{逾期提醒:'任务到期前 30 分钟 / 已逾期每 2 小时',跨部门交接:'接收、退回与关闭分别通知',渠道回执异常:'立即通知原发起人，保留原请求号'});
    Object.assign(PAGE_DATA.E03.fields,{分析证据:'ERP-SALES-20261107-1025',待验证原因:'同口径昨日相比净销售额下降；跨日退款与缺货分别核查',处理范围:'体育西店 / 中山店，2026-11-01 至 11-07',验证材料:'销售结算、退款完成时点、库存缺货快照'});
    Object.assign(PAGE_DATA.X03.fields,{问题描述:'库存回执查询持续等待：原请求 REQ-INV-V4-4102-r1 已提交一次，后续 2 次查询仍未取得业务回执。请核对网关与 ERP 请求映射。',关联任务:'RUN-INV-V4-4102',设备:'DG-NC-0126'});
    Object.assign(PAGE_DATA.X02.fields,{冻结保留:'进行中的质量处置与财务争议保留至结案后 365 天',导出记录:'下载申请、原始范围和接收岗位分别留档',区域策略版本:'DATA-REGION-CN-SOUTH-v2.1'});
  },
  prepare(id){
    const selected=saved.selection[id],state=this.state();
    const config=this.entityConfig(id),item=config?this.selectedEntity(config):null;
    if(config&&item){
      state[config.key+'Id']=item.id;saved.selection[config.selection]=this.entitySelection(config,item);
      const params=new URLSearchParams(location.hash.split('?')[1]||'');params.set(config.key,item.id);
      history.replaceState(null,'','#'+id+'?'+params.toString());
    }
    if(id==='G03'){
      const person=this.identityPerson();
      if(person){saved.selection.G03=[person.name,person.hrId,person.department,person.position,person.status,person.region,person.id];history.replaceState(null,'','#G03?'+new URLSearchParams({employee:person.id}));Object.assign(PAGE_DATA.G03.fields,{员工:person.name,HR标识:person.hrId,执行身份:person.id,当前映射:person.department+' / '+person.position,历史组织:person.history?.map(x=>x.department||x.org||x.from).filter(Boolean).join(' → ')||'当前任职记录',生效时间:'2026-11-01'});}
    }
    if(['C07','C08','C09'].includes(id)){
      const row=saved.selection.C07,name=row?.[0]||'11月会员关怀',quantity=Number(String(row?.[2]||12486).replace(/,/g,''));
      const known={ '11月会员关怀':[12420,66,'部分完成'], '关怀服务授权续期':[0,486,'授权待补充'], '积分账本异常回访':[119,7,'部分完成'], '双十一服务提醒':[0,0,'尚未执行'], '资料补件进度通知':[75,7,'部分完成'] }[name]||[0,0,'待审核'];
      Object.assign(PAGE_DATA.C07.fields,{活动名称:name,可触达人数:quantity,计划日期:row?.[3]||'2026-11-10',CRM授权:'CAMPAIGN-'+name,范围时点:'2026-11-07 10:00'});
      Object.assign(PAGE_DATA.C08.fields||={},{活动名称:name,当前范围:quantity+' 人',草稿版本:'v1.2'});
      Object.assign(PAGE_DATA.C09.fields,{活动:name,CRM申请:'CAMPAIGN-'+name,申请人数:quantity.toLocaleString('zh-CN'),成功回执:known[0].toLocaleString('zh-CN'),待核查:known[1].toLocaleString('zh-CN'),发送状态:known[2]});
    }
    if(id==='O03'){
      const course=SenlyBusinessV2.context().course||selected?.[0]||'门店开闭店操作';PAGE_DATA.O03.title=course;
    }
    if(id==='E03'){const report=SenlyBusinessV2.context().report;Object.assign(PAGE_DATA.E03.fields,{处理范围:(report.store||report.scope)+' / '+report.from+' 至 '+report.to,分析证据:'ERP-SALES-20261107-1025'});}
    if(['Z05','Z06','Z07'].includes(id)){const d=this.device();Object.assign(PAGE_DATA[id].fields,{设备:d.id,员工:d.employee,当前策略:d.policy,送达状态:d.status==='离线'?'设备离线，等待送达确认':'待终端回执',技术信息:`${d.os} / 客户端 ${d.client} / ${d.health}`,问题描述:d.health==='正常'?'核对当前终端连接与策略送达记录':d.health});}
    if(['P05','P06'].includes(id)&&saved.selection.P05){const row=saved.selection.P05;Object.assign(PAGE_DATA.P05.fields,{原业务编号:row[1],资料名称:row[0],责任药师:row[3],材料版本:row[1]==='RX-V4-6203'?'第1页v1.3 / 第2页v1.2':'v1.2',缺失项:row[1]==='RX-V4-6202'?'用途授权已到期，需重新确认':row[1]==='RX-V4-6203'?'同一材料页版本不一致':row[1]==='RX-V4-6204'?'无缺失，原件比对记录完整':'机构签署记录待核对'});Object.assign(PAGE_DATA.P06.fields,{原审核编号:'REVIEW-'+row[1],审核药师:row[3],最终决定:row[1]==='RX-V4-6204'?'已完成归档':'待专业复核',签署状态:row[1]==='RX-V4-6204'?'归档记录已保留':'当前材料待岗位决定'});}
    if(['P08','P09','P10'].includes(id)&&saved.selection.P08){const row=saved.selection.P08;Object.assign(PAGE_DATA.P08.fields,{服务编号:row[0],服务对象:row[1],授权范围:row[2],责任人:row[3],待核查项:row[4]==='授权待补充'?'原授权到期，暂停后续触达':row[4]==='已停止'?'本人已撤回授权，不再发起触达':'核对联系方式、允许时间与本人授权'});Object.assign(PAGE_DATA.P09.fields,{触达条件:row[2],内容版本:row[0]+'-DRAFT-v1.0'});Object.assign(PAGE_DATA.P10.fields,{服务请求:'SERVICE-'+row[0],联系结果:row[4],完成时间:/已停止|已归档/.test(row[4])?'2026-11-07 14:20':'待完成',原服务记录:'CRM-'+row[0],异常转交:row[4]==='授权待补充'?'会员服务岗位确认新授权':'责任药师复核'});}
  },
  supplier(){return this.selectedEntity(this.entityConfig('I14'));},
  ticket(){return this.selectedEntity(this.entityConfig('C02'));},
  recall(){return this.selectedEntity(this.entityConfig('Q02'));},
  device(){return this.selectedEntity(this.entityConfig('Z04'));},
  scene(){const row=saved.selection.B03;return this.state().scenes.find(s=>s.name===row?.[0])||this.state().scenes.find(s=>s.domain===row?.[1])||this.state().scenes[0];},
  render(id){
    if(!this.owned.test(id)||this.excluded.has(id))return null;
    const routeError=SenlyBusinessV2.routeError(id);if(routeError)return routeError;
    this.seed();const config=this.entityConfig(id);if(config&&!this.selectedEntity(config))return this.missingEntity(config);this.prepare(id);
    if(this.renderPage){const result=this.renderPage(id);if(result!==null&&result!==undefined)return result;}
    return null;
  },
  mount(id){
    if(!this.owned.test(id)||this.excluded.has(id)||content.querySelector('[data-business-route-error]'))return;
    this.seed();const config=this.entityConfig(id);if(config&&!this.selectedEntity(config))return;this.prepare(id);
    this.coverage[id]={id,mode:this.overrides.has(id)?'专用详情与关联记录':'保留原页面并复用共享数据',asOf:this.state().asOf};
    this.decorate?.(id);
    const related={W08:['W09','查看计划执行记录'],G05:['G06','查看凭证引用'],E02:['E03','登记经营问题']}[id];
    if(related&&!content.querySelector('[data-scenario-related-action]')){const actions=document.createElement('div');actions.className='form-actions';actions.dataset.scenarioRelatedAction=id;actions.innerHTML=link(related[0],related[1]);(content.querySelector('.page-head .actions')||content.querySelector('.page-head')||content).appendChild(actions);}
  },
  dispose(){},
  pageCoverage(){return Object.values(this.coverage);}
};

Object.assign(SenlyScenarioV4,{
  renderPage(id){
    if(/^I(0[3-9]|1[678])$/.test(id)&&SenlyBusinessV2.case().scenarioKind==='frozen')return this.frozenPage(id);
    if(id==='B03')return this.scenePage();
    if(id==='O03')return this.coursePage();
    if(['I13','I14','I15'].includes(id))return this.supplierPage(id);
    if(['I11','I12'].includes(id)&&!SenlyBusinessV2.fulfillment())return this.fulfillmentLanding(id);
    if(['C02','C03','C04','C05'].includes(id))return this.ticketPage(id);
    if(/^Q0[1-4]$/.test(id))return this.recallPage(id);
    if(id==='U04'&&!SenlyBusinessV2.context().callId&&SenlyBusinessV2.context().aggregate?.costCenter)return this.scopedCostPage();
    if(['U03','U05','U06','U07'].includes(id))return this.costPage?.(id)??null;
    if(id==='G03')return this.identityPage?.()??null;
    if(id==='G07')return this.authorizationPage?.()??null;
    if(['Z01','Z04','Z05','Z07'].includes(id))return this.devicePage?.(id)??null;
    if(id==='X04')return this.accountPage?.()??null;
    return null;
  },
  objectHeader(kicker,title,detail,status){return `<section class="panel panel-pad scenario-object"><div><span class="caption">${esc(kicker)}</span><h2>${esc(title)}</h2><p>${esc(detail)}</p></div><div class="scenario-tags">${pill(status)}</div></section>`;},
  scenePage(){
    const s=this.scene();
    return head(s.name,link('B01','业务需求列表'))+this.objectHeader(s.evidence,s.objective,s.system+' · '+s.scope,s.status)+metrics([['就绪评分',s.score+' / 100'],['资产版本',s.version],['月度预算',this.money(s.budget)],['业务责任人',s.owner]])+`<div class="grid-two section-space">${panel('验收与未完成事项',this.rows(['验收维度','当前结果','待处理原因'],s.criteria))}${panel('接入与依赖',facts({业务入口:s.system,平台职责:'版本、授权、运行统计、节点诊断与业务结果追踪',责任人:s.owner,发布版本:s.version,源系统边界:'原业务单据与最终回执保留在原系统'})+'<div class="scenario-tags">'+s.dependencies.map(x=>pill(x)).join('')+'</div>'+link(s.route,'查看当前业务','button primary'))}</div>`+panel('近期待处理的关联业务',this.scenarioCases(['INV-V4-4101','INV-V4-4102','INV-V4-4104','INV-V4-4105']))+panel('交付责任与准入检查',this.rows(['环节','交付物','责任岗位','当前要求'],[['业务申请','范围、指标、失败处理和预算依据',s.owner,'变更需求独立评审'],['开发与验收','冻结版本、回归集、失败样本','开发负责人 / 业务验收人','批准版本与发布版本一致'],['业务系统接入','用户身份、会话、原单回执映射',s.system+' 负责人','未回执不得计为业务完成'],['持续运营','采用、完成、质量、完整费用','业务负责人 / 财务','同期口径核查后认定收益']]),link('B13','查看业务验收'));
  },
  coursePage(){
    const course=SenlyBusinessV2.context().course||saved.selection.O03?.[0]||'门店开闭店操作',quiz=SenlyDomain.quizFor(course);
    const chapters=course.startsWith('收货')?[
      ['到货前准备','核对采购单、配送单、门店与批次；区分本次发运数量和订单总量。'],['实收与包装核对','分别记录完好件、短少件和待质量复核件，不用发运数量替代实收。'],['签收与差异','案例 INV-V4-4101：发运 30 支、实收 28 支；差异 2 支须关联运单与现场证据。'],['跨部门交接','仓库核对出库、物流核对运输、门店确认实收；三方使用同一履约单号。'],['回执与归档','部分签收保留已接收数量，后续差异回执追加到原单，不重复生成整笔订单。'],['岗位考核','依据当前课程版本作答；错误答案进入复训，原答卷保留。']
    ]:course.startsWith('采购质量')?[
      ['主体与资料范围','核对供应商主档、销售主体、经营地址与本次采购范围。'],['资料有效性','比较资质有效日期与采购、运输和履约周期；到期材料转质量岗位。'],['原件与版本','扫描件与签章页分别核验；材料缺页不替代为已完整。'],['补件与复核','案例 SUP-V4-0186：温控委托资质已到期，续期材料缺签章，采购暂缓。'],['复核与归档','保存材料版本、提取值、人工复核值、决定和决定时点。']
    ]:[
      ['开始工作前核对','确认本人岗位、门店范围和当日有效制度；待处理事项应关联原业务编号。'],['源记录与时间范围','经营数据使用已结算记录；退款按完成时点归属，跨日变化单独说明。'],['异常记录与分类','识别缺货、签收差异、授权到期及系统回执延迟，转对应责任岗位。'],['营业数据核对','营业结束后核对销售汇总、退款与结算；日报由门店负责人复核后保存。'],['交接与次日跟进','保留原任务、已完成内容、当前阻塞点和接收岗位；对方接收后进入处理。'],['岗位考核与复训','按已审核题库版本评分；未通过时回看引用章节后重新作答。']
    ];
    const attempts=SenlyBusinessV2.state().attempts.filter(x=>x.course===course);
    return head(course,link('O02','返回课程')+link('O04','进入岗位考核','button primary'))+this.objectHeader(quiz?.id||'COURSE-RESOURCE',course,'课程 v2.1 · 责任人 周敏 · '+chapters.length+' 章',attempts.at(-1)?.passed?'已通过当前考核':attempts.length?'需复训':'学习中')+`<div class="configuration">${panel('课程章节',chapters.map(([title,body],i)=>`<details class="scenario-chapter" ${i===2?'open':''}><summary>第 ${i+1} 章 · ${esc(title)}</summary><p>${esc(body)}</p></details>`).join(''))}${panel('学习与考核记录',facts({当前题库:quiz?.version||'待审核',题目范围:quiz?.question||'请查看已发布课程',评分依据:quiz?.evidence||'课程原文',历史答卷:attempts.length+' 份',最近结果:attempts.at(-1)?.status||'尚未作答'})+link('O05','查看考核结果')+'<p class="scenario-inline-note">章节学习、单次考核和岗位能力验收分别记录。单题通过不自动变更完整课程进度。</p>')}</div>`;
  },
  supplierPage(id){
    if(id==='I13')return head('供应商资料',link('I01','库存与履约'))+metrics([['供应商档案',String(this.state().suppliers.length)],['资质到期','1'],['13 天内到期','1'],['待补原件','2']])+`<div class="panel section-space">${table(['供应商','档案编号','资料数量','资质有效期','核查状态'],DEMO.datasets.suppliers.rows,'I14')}</div>`+panel('到期与履约关联',this.scenarioCases(['INV-V4-4105','INV-V4-4101']));
    const s=this.supplier();this.state().supplierId=s.id;
    const blocked=s.review!=='approved'||s.expires<this.state().asOf.slice(0,10);
    const records=this.rows(['材料类型','有效期','核查结果','原件定位'],s.docs);
    if(id==='I14')return head(s.name,link('I13','供应商列表'))+this.objectHeader(s.id,s.name,s.scope+' · '+s.version,s.status)+`<div class="grid-two">${panel('资料核查',facts({材料版本:s.version,资料数量:s.documents,责任人:s.owner,本次采购范围:s.scope,当前缺口:s.missing,关联业务:s.caseId||s.requestId})+records)}${panel('复核处理',this.form('supplier-review',`<input type="hidden" name="supplierId" value="${s.id}">`+SenlyBusinessV2.select('处理决定','decision',[['approved','确认当前材料'],['deferred','暂缓，等待补件'],['rejected','退回补充原件']],s.review==='pending'?'deferred':s.review)+SenlyBusinessV2.reason('核查依据',s.missing==='无'?'已核对当前版本、主体、有效期与采购范围。':s.missing),'记录材料复核')+this.entityLink('I15','查看原系统提交条件'))}</div>`+(s.caseId?panel('相关业务',this.scenarioCases([s.caseId])):'');
    return head('供应商资料提交',this.entityLink('I14','返回资料复核'))+this.objectHeader(s.requestId,s.name,'资料版本 '+s.version+' · 当前原件范围 '+s.docs.length+' 类',blocked?'条件未满足':s.submission?'待原系统回执':'待提交')+`<div class="grid-two">${panel('提交范围',facts({供应商档案:s.id,供应商:s.name,资料版本:s.version,资质有效期:s.expires,复核结果:{approved:'已确认',pending:'待复核',deferred:'已暂缓',rejected:'已退回'}[s.review],原申请:s.requestId,本次提交次数:s.submission?1:0,原系统回执:s.submission?.receipt||'尚无回执'}))}${panel('处理条件',blocked?`<div class="scenario-critical">${esc(s.missing)}。当前条件未满足，请完成补件与独立复核后继续。</div>${this.entityLink('I14','返回资料复核','button primary')}`:s.submission?'<p>已保留本次请求编号，等待原系统返回明确回执；不重复创建提交。</p>':this.form('supplier-submit',`<input type="hidden" name="supplierId" value="${s.id}"><p class="field full">提交范围为 ${esc(s.id)} / ${esc(s.version)}，当前请求 ${esc(s.requestId)}。</p>`,'确认当前提交范围'))}</div>`;
  },
  fulfillmentLanding(id){
    const list=SenlyBusinessV2.allFulfillments();
    return head(id==='I12'?'履约差异处理':'履约详情',link('I10','履约列表'))+panel('选择需要核查的履约单',this.table(['履约单 / 商品','门店','申请 / 发运 / 实收','状态','关联详情'],list.map(f=>[`${esc(f.id)}<small class="caption block">${esc(f.product)} · ${esc(f.batch)}</small>`,esc(f.store),`${f.ordered} / ${f.shipped} / <strong>${f.received} ${esc(f.unit)}</strong>`,pill(f.status),this.route(id,'查看原单',{case:f.caseId,fulfillment:f.id})])))+panel('当前待处理',this.rows(['履约异常','数量核对','后续责任'],[['部分签收','DO-INV-V4-4101-1 · 30 / 28 支','陈嘉宁核对短少 2 支证据'],['分批发运','DO-INV-V4-4107-1 · 已发 48 / 待发 8 盒','广州中心仓补充第二批发运回执'],['历史签收差异','DO-1106-00392 · 30 / 28 支','原差异记录保留，不覆盖本次新记录']]))+'<p class="scenario-inline-note">本页按原履约单选择对象。尚未取得业务单号的申请继续在原请求回执页处理。</p>';
  },
  ticketClosed(ticket){return ['已完成','已归档','已取消'].includes(ticket.status);},
  closedTicketPage(ticket,id){
    const request=ticket.request;
    return head(id==='C05'?'渠道回执与服务结果':ticket.title,link('C01','客服工单')+this.action('发起后续处理','ticket-followup',`data-id="${ticket.id}"`,true))+this.objectHeader(ticket.id,ticket.title,ticket.member+' · '+ticket.owner+' · '+ticket.channel,ticket.status)+`<div class="grid-two">${panel('已归档回复',`<div class="scenario-body">${esc(ticket.body)}</div>`+facts({正文版本:'v'+ticket.version,原业务编号:ticket.order,资料版本:ticket.sourceVersion,政策:ticket.policy,接收对象:ticket.member})+'<p class="scenario-inline-note">本次服务已经结案，正文、原请求与回执保留为归档记录。后续问题通过关联工单继续处理。</p>')}${panel('原发送请求与回执',facts({原请求:request?.id||'未发生外发',发送版本:request?'v'+request.version:'—',渠道回执:request?.receipt||'无渠道回执',发送次数:request?.attempts??0,查询次数:request?.queries??0,渠道结果:request?.status||'未发生外发',业务状态:ticket.status}))}</div>`+panel('完整事件记录',this.rows(['时间','事件','证据'],ticket.events));
  },
  ticketPage(id){
    const t=this.ticket();this.state().ticketId=t.id;
    if(this.ticketClosed(t))return this.closedTicketPage(t,id);
    const request=t.request,known=/^20\d\d-/.test(t.authorization)&&t.authorization>='2026-11-07',unknown=request&&/待确认|待.*回执/.test(request.status);
    const summary=this.objectHeader(t.id,t.title,t.member+' · '+t.owner+' · '+t.channel+' · 处理期限 '+t.deadline,t.status)+(t.parentTicketId?`<p class="scenario-inline-note">后续处理来源：${this.route('C02',t.parentTicketId,{ticket:t.parentTicketId},'text-button')}。原工单、回复与回执独立保留。</p>`:'');
    const trail=this.rows(['时间','事件','证据 / 当前边界'],t.events);
    if(id==='C02')return head(t.title,link('C01','客服工单')+this.entityLink('C03','编辑回复','button primary'))+summary+`<div class="grid-two">${panel('订单事实与服务范围',facts({工单:t.id,原业务编号:t.order,来源版本:t.sourceVersion,政策版本:t.policy,会员:t.member,优先级:t.priority,授权有效期:t.authorization})+this.rows(['核对项','当前事实'],t.facts))}${panel('当前回复与责任',`<div class="scenario-body">${esc(t.body)}</div><div class="scenario-tags">${pill('草稿 v'+t.version)}${pill(unknown?'原发送请求待回执':'待复核')}${t.runId?this.route('R02','查看来源任务',{run:t.runId}):''}</div>`+(!known?'<div class="scenario-critical">当前授权需要重新确认。回复内容可继续核查，外发条件尚未满足。</div>':'')+this.entityLink('C04','查看复核与外发条件'))}</div>`+panel('工单事件记录',trail);
    if(id==='C03')return head('编辑回复',this.entityLink('C02','工单事实'))+summary+`<div class="configuration">${panel('回复正文',this.form('ticket-draft',`<input type="hidden" name="ticketId" value="${t.id}"><label class="field full">回复内容<textarea class="scenario-compose" name="body" required>${esc(t.body)}</textarea></label>`+SenlyBusinessV2.reason('本次修改依据','结合 '+t.sourceVersion+' 核对物流节点、金额和承诺窗口。'),'保存回复版本'))}${panel('可引用事实',facts({原订单:t.order,资料时点:t.sourceVersion,政策引用:t.policy,当前版本:'v'+t.version,复核状态:t.approval?.version===t.version?'已有当前版本复核':'当前版本待复核'})+this.rows(['事实','当前值'],t.facts)+this.entityLink('C04','进入回复复核','button primary'))}</div>`;
    if(id==='C04')return head('回复复核与外发确认',this.entityLink('C03','返回正文'))+summary+`<div class="review-layout">${panel('本次回复快照',`<div class="scenario-body">${esc(t.body)}</div>`+facts({草稿版本:'v'+t.version,原订单:t.order,政策:t.policy,接收对象:t.member,渠道:t.channel,授权有效期:t.authorization,原发送请求:request?.id||'尚未创建'}))}${panel('复核决定',unknown?`<div class="scenario-critical">${esc(request.id)} 已发起 ${request.attempts} 次，当前${esc(request.status)}。继续查询同一请求，避免重复触达。</div>${this.entityLink('C05','查询原渠道回执','button primary')}`:!known?'<div class="scenario-critical">授权已到期或尚待本人确认。当前回复不能进入外发。</div>':this.form('ticket-review',`<input type="hidden" name="ticketId" value="${t.id}">`+SenlyBusinessV2.select('决定','decision',[['approved','通过当前版本'],['rejected','退回修改'],['deferred','暂缓等待事实']],'approved')+SenlyBusinessV2.reason('复核依据','已逐项核对原订单、政策、接收对象和授权范围。'),'保存复核并进入回执页')+'<p class="scenario-inline-note">复核绑定当前内容版本；后续编辑会使原批准保留为历史记录。</p>')}</div>`+(t.reviews?.length?panel('历次复核',this.rows(['版本','决定','复核人','依据'],t.reviews.map(r=>['v'+r.version,r.decision,r.actor,r.reason]))):'');
    return head('渠道回执与服务结果',this.entityLink('C02','返回工单'))+summary+`<div class="grid-two">${panel('原发送请求',facts({请求编号:request?.id||'尚未创建',内容版本:request?'v'+request.version:'—',原渠道:t.channel,发送次数:request?.attempts||0,查询次数:request?.queries||0,渠道结果:request?.status||'未进入外发',渠道回执:request?.receipt||'待原渠道返回',业务完成:t.status==='已完成'?'已确认':'待会员或责任岗位确认'})+(request&&!request.receipt?this.action('查询同一请求回执','ticket-query',`data-id="${t.id}"`,true):this.entityLink('C04','查看当前回复复核')))}${panel('回执处理边界',`<p class="scenario-body">${unknown?'当前请求结果尚未明确。查询回执保持同一请求号，不能将超时改为发送失败后再次发送。':request?.receipt?'已保留原渠道回执。会员确认和业务结案分别记录。':'请先完成当前内容版本复核与接收对象确认。'}</p>`+trail)}</div>`;
  },
  recallPage(id){
    const all=this.state().recalls;
    if(id==='Q01')return head('质量与批次处置')+metrics([['通知批次',String(all.length)],['涉及门店任务',String(all.reduce((n,q)=>n+q.rows.length,0))],['待门店接收',String(all.flatMap(q=>q.rows).filter(r=>!r.accepted).length)],['待完成事项',String(all.flatMap(q=>q.rows).filter(r=>!r.completed).length)]])+`<div class="panel section-space">${table(['通知编号','商品','批次','涉及门店','状态'],DEMO.datasets.recalls.rows,'Q02')}</div>`+panel('重点处置',this.scenarioCases(['INV-V4-4106','INV-V4-4101']));
    const q=this.recall(),quantity=q.rows.reduce((n,r)=>n+r.quantity,0),isolated=q.rows.reduce((n,r)=>n+r.isolated,0),accepted=q.rows.filter(r=>r.accepted).length,completed=q.rows.filter(r=>r.completed).length;this.state().recallId=q.id;
    const rows=this.table(['门店 / 责任人','范围数量','已处置','接收 / 完成','证据 / 更新时间'],q.rows.map(r=>[`${esc(r.store)}<small class="caption block">${esc(r.owner)}</small>`,r.quantity+' '+esc(q.unit),r.isolated+' '+esc(q.unit),pill(r.completed?'已完成':r.accepted?'已接收，处理中':'待接收'),`${esc(r.evidence)}<small class="caption block">${esc(r.updatedAt)}</small>`]));
    const common=head(id==='Q03'?'分配批次处置任务':id==='Q04'?'批次处置回执':'质量通知影响范围',link('Q01','质量通知')+link(id==='Q04'?'Q02':'Q04',id==='Q04'?'查看影响范围':'查看处置回执'))+this.objectHeader(q.id+' / '+q.version,q.product+' · '+q.batch,q.reason,completed===q.rows.length?'已完成':'处理中')+metrics([['范围数量',quantity+' '+q.unit],['已处置',isolated+' '+q.unit],['已接收',accepted+' / '+q.rows.length],['已完成',completed+' / '+q.rows.length]]);
    if(id==='Q03')return common+`<div class="configuration section-space">${panel('待完成任务',rows)}${panel('责任分配',this.form('recall-assign',`<input type="hidden" name="recallId" value="${q.id}">`+SenlyBusinessV2.select('接收责任岗位','owner',['周敏','陈嘉宁','王静','李晓晴'],q.owner)+SenlyBusinessV2.field('完成期限','deadline',q.deadline)+SenlyBusinessV2.reason('任务范围与处置要求','仅处理 '+q.batch+'；按实盘数量、隔离数量和处置证据分别回传。'),'保存待完成任务分配')+'<p class="scenario-inline-note">分配不自动变更接收与完成状态，门店逐项返回证据后归档。</p>')}</div>`;
    return common+panel(id==='Q04'?'门店处置与回执':'门店批次范围',rows,this.entityLink('Q03','调整待完成任务'))+`<div class="grid-two">${panel('源通知与范围',facts({质量通知:q.source,通知版本:q.version,批次:q.batch,数据时点:'2026-11-07 14:20',责任人:q.owner,完成期限:q.deadline,未完成数量:(quantity-isolated)+' '+q.unit}))}${panel('下一步处理',this.rows(['缺口','处理规则'],[['未接收 '+(q.rows.length-accepted)+' 家','确认终端送达与门店责任岗位'],['未完成 '+(q.rows.length-completed)+' 家','保留已处置数量，追加剩余范围的证据'],['范围版本变更','生成新通知版本，保留本版门店回执']]))}</div>`;
  },
});

Object.assign(SenlyScenarioV4,{
  scenarioCases(ids=this.state().caseIds){
    const s=SenlyBusinessV2.state();return this.table(['业务对象','商品 / 门店','当前处理','下一步'],ids.map(id=>s.cases[id]).filter(Boolean).map(c=>{const r=SenlyDomain.request(c),run=s.runs[c.runId];return [`<strong>${esc(c.id)}</strong><small class="caption block">${esc(c.batch)}</small>`,`${esc(c.product)}<small class="caption block">${esc(c.store)}</small>`,`${pill(run?.business||c.exception)}<small class="caption block">${esc(c.note)}</small>`,this.route(r?.status==='unknown'?'I08':r?.status==='partial'?'I11':'I03','查看业务',{case:c.id,...(r?.status==='partial'?{fulfillment:c.fulfillment.id}:{})})];}));
  },
  costTotals(){const calls=SenlyBusinessV2.allCalls();return {calls,confirmed:calls.filter(c=>c.confirmed).reduce((n,c)=>n+c.amount,0),estimated:calls.filter(c=>!c.confirmed).reduce((n,c)=>n+c.estimatedAmount,0),pending:calls.filter(c=>!c.confirmed).length};},
  costPage(id){
    const totals=this.costTotals(),calls=totals.calls,state=this.state();
    if(id==='U03'){
      const groups={};calls.forEach(c=>{const key=[c.employeeId,c.employee,c.orgAtCall,c.costCenter].join('|');groups[key]??={employee:c.employee,employeeId:c.employeeId,org:c.orgAtCall,center:c.costCenter,count:0,amount:0,pending:0};const g=groups[key];g.count++;if(c.confirmed)g.amount+=c.amount;else g.pending++;});
      return head('员工费用归属',link('U02','按应用')+link('U05','预算管理'))+metrics([['确认费用',this.money(totals.confirmed)],['调用数量',String(calls.length)],['待回执',String(totals.pending)],['发生时归属',String(Object.keys(groups).length)+' 组']])+`<p class="scenario-coverage-note">按员工姓名快照、原执行身份、发生时组织与成本中心汇总。历史共用标识分别核对姓名与归属；调岗和身份映射不回写原始调用。</p><div class="panel">${table(['员工','发生时组织','成本中心','调用数','确认费用','待回执','原执行身份'],Object.values(groups).map(g=>[g.employee,g.org,g.center,g.count,this.money(g.amount),g.pending,g.employeeId]),'U04')}</div>`+panel('费用归属待核对',this.rows(['证据','来源调用','事项','处理状态'],state.financialEvidence.map(e=>[e.id,e.callId,e.type,e.status])),link('U07','查看更正依据'));
    }
    if(id==='U05'){
      const cards=state.budgets.map(b=>{const rows=calls.filter(c=>c.costCenter===b.costCenter),confirmed=rows.filter(c=>c.confirmed).reduce((n,c)=>n+c.amount,0),reserved=rows.filter(c=>!c.confirmed).reduce((n,c)=>n+c.estimatedAmount,0);return `<article class="scenario-cost-card"><span class="caption">${esc(b.costCenter)} · ${esc(b.id)}</span><h3>${esc(b.name)}</h3><div class="scenario-amount">${this.money(b.limit)}</div><div class="scenario-card-line"><span>确认费用</span><strong>${this.money(confirmed)}</strong></div><div class="scenario-card-line"><span>待回执估算</span><strong>${this.money(reserved)}</strong></div><div class="scenario-card-line"><span>可用预算</span><strong>${this.money(b.limit-confirmed-reserved)}</strong></div><progress class="scenario-progress" max="${b.limit}" value="${confirmed+reserved}" aria-label="${esc(b.name)}预算占用"></progress><p class="scenario-inline-note">${rows.length} 条调用 · 责任人 ${esc(b.owner)} · 2026年11月</p></article>`;}).join('');
      return head('预算与费用归属',link('U06','对账记录'))+metrics([['批准预算',this.money(state.budgets.reduce((n,b)=>n+b.limit,0))],['确认费用',this.money(totals.confirmed)],['未结预占',this.money(totals.estimated)],['待预算复核',String(state.budgetChanges.length)]])+`<div class="scenario-cost-grid">${cards}</div><div class="grid-two">${panel('预算调整申请',this.form('budget',SenlyBusinessV2.select('成本中心','costCenter',state.budgets.map(b=>[b.costCenter,b.name+' / '+b.costCenter]),'GD-SUP-02')+SenlyBusinessV2.field('申请新增额度（CNY）','amount','2000','number','min="0.01" step="0.01" required')+SenlyBusinessV2.reason('预算依据','48 家门店库存异常扩围，追加审批、回执查询与人工复核费用。'),'提交预算复核'))}${panel('预算控制',this.rows(['控制项','当前规则'],[['80% 占用','提醒成本中心负责人'],['95% 占用','新增计划需独立批准'],['达到额度','新任务暂停排队，原请求回执仍可查询'],['待回执','估算单列预占，确认后按供应商回执结算'],['跨部门分摊','追加调整记录，不改发生时身份快照']]))}</div>`+(state.budgetChanges.length?panel('预算申请记录',this.rows(['申请','成本中心','新增额度','处理状态','依据'],state.budgetChanges.map(b=>[b.id,b.costCenter,this.money(b.amount),b.status,b.reason]))):'');
    }
    if(id==='U06'){
      return head('调用计量与对账',link('U01','成本总览')+link('U07','费用更正'))+metrics([['确认费用',this.money(totals.confirmed)],['待回执估算',this.money(totals.estimated)],['已确认调用',String(calls.length-totals.pending)],['待核对调用',String(totals.pending)]])+panel('当前对账事项',this.table(['证据 / 类型','原调用 / 归属','确认金额','待回执估算','状态'],state.financialEvidence.map(e=>{const c=calls.find(x=>x.id===e.callId);return [`${esc(e.id)}<small class="caption block">${esc(e.type)}</small>`,`${this.route('U04',e.callId,{call:e.callId},'text-button')}<small class="caption block">${esc(c?.orgAtCall)} / ${esc(c?.costCenter)}</small>`,e.amount===null?'待确认':this.money(e.amount),e.amount===null?this.money(e.estimate):'—',pill(e.status)];})))+panel('原始计量账',this.table(['调用 / 应用','发生时身份与归属','原生用量','费用 / 价格版本','供应商回执'],calls.slice().reverse().slice(0,16).map(c=>[`${this.route('U04',c.id,{call:c.id},'text-button')}<small class="caption block">${esc(c.app)} ${esc(c.appVersion)}</small>`,`${esc(c.employee)} / ${esc(c.employeeId)}<small class="caption block">${esc(c.orgAtCall)} · ${esc(c.costCenter)}</small>`,`${c.nativeQuantity.toLocaleString('zh-CN')} ${esc(c.nativeUnit)}`,`${c.confirmed?this.money(c.amount):'待确认；估算 '+this.money(c.estimatedAmount)}<small class="caption block">${esc(c.priceVersion)}</small>`,esc(c.providerReceipt||'待原供应商回执')])),'<span class="caption">最近 16 条 / 共 '+calls.length+' 条</span>')+panel('核对口径',facts({账期:'2026-11-01 至 2026-11-07',币种:'CNY',Token口径:'输入包含缓存读取；不再次累加缓存 Token',确认费用:'仅 confirmed=true 的 amount 进入确认合计',待回执:'amount 保持未知，estimatedAmount 仅计入预占',历史更正:'独立分录关联原调用与复核决定'}));
    }
    const evidence=state.financialEvidence[1],call=calls.find(c=>c.id===evidence.callId);
    return head('费用更正与分摊',link('U06','返回对账'))+this.objectHeader(evidence.id,'发生时归属与更正依据',evidence.callId,evidence.status)+`<div class="grid-two">${panel('原调用快照',facts({原调用:call.id,原请求:call.runId,员工:call.employee+' / '+call.employeeId,发生时组织:call.orgAtCall,发生时成本中心:call.costCenter,币种:call.currency,确认金额:this.money(call.amount),供应商回执:call.providerReceipt,价格版本:call.priceVersion})+this.route('U04','查看原始计量',{call:call.id}))}${panel('追加更正申请',this.form('cost-adjustment',`<input type="hidden" name="callId" value="${call.id}">`+SenlyBusinessV2.select('更正类型','kind',[['allocation','成本中心分摊'],['amount','供应商费用差额']],'allocation')+SenlyBusinessV2.select('目标成本中心','targetCenter',state.budgets.map(b=>[b.costCenter,b.name]),evidence.to)+SenlyBusinessV2.field('调整金额（CNY）','amount',String(call.amount),'number','min="0.01" step="0.01" required')+SenlyBusinessV2.reason('更正依据',evidence.reason),'提交财务复核'))}</div>`+panel('追加记录',state.costRequests.length?this.rows(['调整单','原调用','类型','金额','目标归属','状态'],state.costRequests.map(x=>[x.id,x.callId,x.kind==='allocation'?'成本中心分摊':'费用差额',this.money(x.amount),x.targetCenter,x.status])):'<p>当前调整尚未获得财务决定。原始计量记录和确认费用保持原值。</p>');
  },
  identityPage(){
    const person=this.identityPerson();
    if(!person)return head('员工记录未找到',link('G02','员工列表'))+panel('请选择有效员工','<p>当前员工编号不存在，请从员工列表重新选择。原始调用保持原身份和费用。</p>');
    const calls=SenlyPeopleV4.callsForEmployee(person.id),groups=[...new Set(calls.map(c=>c.orgAtCall+' / '+c.costCenter))],mappings=SenlyPeopleV4.identityMappings().filter(m=>m.directoryId===person.id);
    const history=person.history||[];
    return head('员工身份与组织映射',link('G02','员工列表'))+this.objectHeader(person.hrId,person.name,person.department+' · '+person.position,person.status)+`<div class="grid-two">${panel('身份映射',facts({员工:person.name,HR编号:person.hrId,执行身份:person.id,IAM主体:'iam-'+person.id.toLowerCase(),当前部门:person.department,岗位:person.position,区域:person.region,所属门店:person.store||'中心岗位',直属负责人:person.manager,当前状态:person.status}))}${panel('历史调用归属',facts({已关联调用:calls.length+' 条',发生时归属:groups.join('；')||'当前范围无历史调用',当前身份映射:'HR 任职信息与当前执行身份一一关联',历史标识:mappings.length?mappings.map(m=>m.employeeId+' / '+m.employee+' / '+m.orgAtCall+' / '+m.costCenter).join('；'):'与当前执行身份一致',历史关联:mappings.length?'按姓名、原执行身份、发生时组织和成本中心定位，保留原始调用':'按执行身份与姓名快照核对',历史保留:'调岗不回写调用发生时的组织和成本中心',更正方式:'追加映射记录与生效时间，不覆盖原审计证据'})+link('U03','查看员工费用')+(SenlyBusinessV2.context().workbench==='governance'?this.route('U09','查看使用排名详情',{employee:person.id}):''))}</div>`+panel('任职与权限生效记录',history.length?this.rows(['生效时间','组织 / 岗位','变更依据'],history.map(h=>[h.from||h.at||h.date||h.effectiveAt||'2026-11-01',h.department||h.org||h.position||JSON.stringify(h),h.reason||h.note||'HR 任职记录，保留历史费用快照'])):this.rows(['生效时间','当前组织 / 岗位','变更依据'],[['2026-11-01',person.department+' / '+person.position,'HR 任职记录']]))+panel('相关授权决定',this.rows(['授权','动作','范围','状态','原证据'],this.state().authorizationEvents.filter(r=>r[2].includes(person.id)).map(r=>[r[0],r[3],r[4],r[6],r[8]])),link('G07','完整授权历史'));
  },
  authorizationPage(){
    const rows=this.state().authorizationEvents;
    return head('授权变更与生效记录',link('G04','发起授权调整'))+metrics([['保留决定',String(rows.length)],['已生效',String(rows.filter(r=>r[6]==='已生效').length)],['待复核 / 送达',String(rows.filter(r=>/待/.test(r[6])).length)],['到期 / 拒绝',String(rows.filter(r=>/到期|拒绝/.test(r[6])).length)]])+panel('授权事件链',this.rows(['决定 / 时间','主体','动作与资源','作用范围','有效期','生效状态','决定人','证据'],rows.map(r=>[r[0]+' / '+r[1],r[2],r[3],r[4],r[5],r[6],r[7],r[8]])))+`<div class="grid-two">${panel('设备撤销传播',facts({原决定:'AUTH-V4-7104',员工:'陈嘉宁 / EMP-1002',设备:'DG-NC-0126',网关状态:'新请求已按撤销决定阻断',终端状态:'设备离线，待确认本地授权清理',原证据:'IAM-EVT-7104'})+this.action('查看终端','open-device','data-id="DG-NC-0126"'))}${panel('岗位变更与历史保留',facts({原岗位授权:'AUTH-V4-7106',员工:'周敏 / EMP-1005',到期时间:'2026-11-06 18:00',历史费用:'仍保留调用发生时成本中心',新的授权:'按当前岗位范围独立申请',复核要求:'资源、动作、范围、用途和有效期分别核对'}))}</div>`;
  },
  devicePage(id){
    const state=this.state();
    if(id==='Z01')return head('终端与设备管理',link('Z03','升级分发')+link('Z08','兼容性记录'))+metrics([['纳管终端',String(state.devices.length)],['在线',String(state.devices.filter(d=>d.status==='在线').length)],['离线 / 维护',String(state.devices.filter(d=>['离线','维护中'].includes(d.status)).length)],['需处理',String(state.devices.filter(d=>d.health!=='正常').length)]])+`<div class="panel section-space">${table(['终端','员工','系统','客户端版本','状态'],DEMO.datasets.devices.rows,'Z04')}</div>`+panel('需要跟进的设备',this.table(['终端','健康与证书','当前边界','操作'],state.devices.filter(d=>d.health!=='正常').map(d=>[esc(d.id),esc(d.health)+'<small class="caption block">证书有效期 '+esc(d.certificate)+'</small>',esc(d.status==='离线'?'未确认策略已送达':d.status==='授权待续期'?'等待设备授权续期':d.status==='灰度验证'?'待完成兼容性复验':'等待责任团队处理'),this.action('查看设备','open-device',`data-id="${d.id}"`)])));
    const d=this.device();state.deviceId=d.id;
    const requests=state.deviceRequests.filter(r=>r.deviceId===d.id);
    const common=head(id==='Z05'?'撤销设备授权':id==='Z07'?'设备退役与清理':'终端详情',link('Z01','终端列表'))+this.objectHeader(d.id,d.employee+'的工作终端',d.os+' · '+d.client+' · 最近在线 '+d.lastSeen,d.status);
    if(id==='Z04')return common+metrics([['客户端',d.client],['设备健康',d.health],['CPU',d.cpu===null?'待心跳':d.cpu+'%'],['心跳延迟',d.latency===null?'离线':d.latency+' ms']])+`<div class="grid-two section-space">${panel('设备、身份与策略',facts({设备:d.id,员工:d.employee,执行身份:d.employeeId,操作系统:d.os,浏览器:d.browser,扩展版本:d.extension,当前策略:d.policy,证书有效期:d.certificate,最近在线:d.lastSeen,策略送达:d.status==='离线'?'待终端确认':d.status==='授权待续期'?'证书到期，待重新认证':'当前策略已回执'})+`<div class="scenario-page-actions">${this.entityLink('Z05','调整设备授权')}${this.entityLink('Z06','登记支持事项')}${this.entityLink('Z07','设备退役')}</div>`)}${panel('终端事件',this.rows(['时间','事件','证据 / 当前状态'],d.events))}</div>`+panel('当前授权与运行边界',this.rows(['范围','当前权限','限制'],[['当前门店上下文','窗口标题、授权页面事实、语音输入','仅在用户发起的任务范围内读取'],['业务系统写入','经业务审批后的单次动作','审批版本、幂等键和原单回执分别校验'],['锁屏与离线','暂停采集、隐藏正文、保留检查点','离线不推断外部请求失败，不重发写入'],['版本升级','按批准包与灰度计划','兼容性未通过时不扩大发布']]))+(requests.length?panel('设备处理请求',this.rows(['请求','动作','状态','依据'],requests.map(r=>[r.id,r.action,r.status,r.reason]))):'');
    const revoke=id==='Z05';
    return common+`<div class="grid-two">${panel(revoke?'撤销范围':'退役范围',this.form(revoke?'device-revoke':'device-retire',`<input type="hidden" name="deviceId" value="${d.id}">`+SenlyBusinessV2.select('处理范围','scope',revoke?['当前任务授权','该设备全部授权']:['客户端、扩展与本地缓存'],'该设备全部授权')+SenlyBusinessV2.reason('处理依据',revoke?'终端使用范围调整，保留历史业务任务与审计证据。':'设备退役，更换前完成工作交接与未回执事项核对。'),revoke?'登记撤销并等待送达':'登记退役清理请求'))}${panel('当前条件',facts({设备:d.id,员工:d.employee,在线状态:d.status,策略:d.policy,送达状态:d.status==='离线'?'离线，无法确认终端收到请求':'等待终端回执',云端任务:'保持原任务状态，已发生业务效果继续核查',原业务回执:'设备授权变化不等于业务取消',完成条件:revoke?'网关与终端分别返回执行确认':'收到客户端卸载、缓存清理与授权撤销回执'}))}</div>`+panel('处理请求记录',requests.length?this.rows(['请求','动作','范围','送达状态','结果'],requests.map(r=>[r.id,r.action,r.scope,r.status,r.receipt||'待终端确认'])):'<p>尚未创建本次设备处理请求。</p>');
  },
  accountPage(){
    const actor=SenlyBusinessV2.actor(),people=typeof SenlyPeopleV4!=='undefined'?SenlyPeopleV4.employees():[],p=people.find(e=>e.name===actor)||people[0];if(!p)return null;
    const calls=SenlyBusinessV2.allCalls().filter(c=>c.employeeId===p.id),confirmed=calls.filter(c=>c.confirmed).reduce((n,c)=>n+c.amount,0),devices=this.state().devices.filter(d=>d.employeeId===p.id);
    return head('账户与当前身份')+this.objectHeader(p.hrId,p.name,p.department+' · '+p.position,p.status)+`<div class="grid-two">${panel('账户信息',facts({HR编号:p.hrId,执行身份:p.id,当前部门:p.department,当前岗位:p.position,直属负责人:p.manager,区域:p.region,当前工作台:{employee:'业务工作台',developer:'开发工作台',governance:'管理工作台'}[SenlyBusinessV2.context().workbench],最近认证:'2026-11-07 08:42'}))}${panel('费用与设备',facts({当前范围确认费用:this.money(confirmed),待回执调用:calls.filter(c=>!c.confirmed).length+' 条',授权设备:devices.map(d=>d.id).join('、'),历史归属:'以每次调用发生时的组织与成本中心为准'})+link('U03','查看费用归属')+link('W14','通知偏好'))}</div>`+panel('当前设备会话',this.table(['设备','系统 / 客户端','最近在线','状态'],devices.map(d=>[this.action(d.id,'open-device',`data-id="${d.id}"`),esc(d.os+' / '+d.client),esc(d.lastSeen),pill(d.status)])));
  }
});

Object.assign(SenlyScenarioV4,{
  supplements(id){
    const s=this.state(),b=SenlyBusinessV2.state(),c=SenlyBusinessV2.case(),run=SenlyBusinessV2.run();
    const group={
      W07:['执行边界与异常处理',['检查项','当前规则','关联对象'],[['触发时间','Asia/Shanghai；错过时间窗口不补发外部写入','计划配置当前版本'],['资料版本','固定经营指标 v1.6，发布变更后独立复核','ERP-SALES-20261107-1025'],['费用上限','未结回执估算计入预算预占','U05 预算与费用归属'],['失败与恢复','保留检查点、原 Run 和幂等键','RUN-INV-V4-4102']]],
      W08:['启用前核对',['条件','核对结果'],[['服务身份','svc-daily-report · 仅聚合查询'],['任务范围','广东运营中心 / 已授权门店'],['权限到期','2026-11-30，到期暂停后续触发'],['重复触发','同一业务日期、组织和模板版本不创建重复结果'],['交付责任','门店负责人接收后独立确认业务完成']]],
      W11:['偏好与当前任务的关系',['类型','范围','变更规则'],[['个人偏好','本人的默认组织、格式和通知时间','可编辑或删除，保留来源与有效期'],['任务上下文','本次选择的门店、原订单与资料版本','由当前任务传入，不作为长期偏好'],['岗位权限','IAM 当前决定与资源范围','偏好不会变更授权范围']]],
      W14:['提醒分级',['事项','通知时机','接收岗位'],[['原请求回执未知','超过查询窗口后通知；每条请求合并提醒','原发起人 / 原系统负责人'],['跨部门交接逾期','期限前30分钟，逾期后每2小时','发起人 / 接收人'],['预算到达80%','第一次跨过阈值','成本中心负责人'],['已签收差异','差异数量或处理结果变化','门店收货人 / 物流负责人']]],
      B02:['本次申请需形成的业务依据',['内容','填写示例'],[['目标与使用入口','在 ERP 库存工作区中复核异常补货，平台追踪节点与履约'],['适用范围与例外','48 家门店；冻结批次、资质过期和未知回执转人工'],['验收范围','64 条正常与异常任务，含参数变更、重复请求和部分签收'],['接收与预算','采购负责人接收 / GD-SUP-02 归集 / 月上限 ¥8,000']]],
      B05:['评分依据与阻塞项',['维度','分值','证据与剩余缺口'],[['业务价值','28 / 30','门店每日使用；接收岗位与处理期限已确认'],['数据条件','24 / 30','退款跨日需补充口径样本，源记录可定位'],['使用频率','20 / 20','128 家门店 / 每个营业日'],['交付条件','20 / 20','负责人、预算、降级与退出条件明确']]],
      B06:['业务路线与依赖',['场景','当前阶段','下一项交付','责任人'],[['经营日报','运营观察','跨日退款异常2项复核','李晓晴'],['库存异常','扩大适用范围','部分签收与未知回执闭环','陈嘉宁'],['供应商资质','补充条件','续期签章原件与完整范围','王静'],['会员服务','服务质量优化','7项渠道待回执跟踪','刘欣']]],
      B07:['阻塞证据与处理路径',['问题','来源证据','处理决定'],[['请求超时不等于失败','REQ-INV-V4-4102-r1 / 1次写入','保留原请求，查询回执'],['包装变化使原审批失效','INV-V4-4104 / 80→96包','新版本重新审批'],['资质日期跨过采购交期','SUP-V4-0186 / v4.1','暂停采购，转质量复核'],['短少签收不能计为完成','DO-INV-V4-4101-1 / 28/30支','保留已签收，核对剩余2支']]],
      B08:['参与责任与实际交付',['责任岗位','负责事项','时间投入','交付验收'],[['业务负责人','确认范围、异常与最终接收','6小时 / 周','需求、业务验收与采用证据'],['开发负责人','流程、工具契约、发布版本','16小时 / 周','版本与回归记录'],['数据负责人','源数据、指标口径、权限映射','8小时 / 周','字段样本与数据时点'],['质量与财务','专业复核、完整费用核对','4小时 / 周','决定、原凭证与调整记录']]],
      B09:['准入核查记录',['关口','结果','当前依据'],[['业务范围与接收人','已确认','B03 / 业务负责人李晓晴'],['指标与资料版本','已确认','net_sales v1.6 / 源记录保留'],['异常处理','2项待复验','跨日退款与延迟回执'],['正式范围扩大','待决定','复验通过后由独立岗位批准']]],
      B10:['暂停与退出处理',['触发条件','处理范围','保留记录'],[['授权到期或预算用尽','暂停后续触发；允许核查原请求','计划版本、使用范围、待结费用'],['连续质量不通过','回退至已批准版本或转人工','失败样本、修订差异与复核决定'],['业务不再使用','停止新调用、关闭业务系统入口','历史 Run、成果、业务回执与审计'],['供应商或外部接口变化','复核工具契约与使用范围','原凭证引用与生效时点']]],
      B12:['业务验收样本分层',['样本类型','样本量','关键核查'],[['常规门店日报','92','销售实收、订单与引用一致'],['跨日退款','12','按退款完成时点归属'],['部分源数据缺失','8','说明缺口，保留已查到的记录'],['权限、空结果与超时','8','授权、空结果与真实失败分别处理']]],
      B13:['异常样本复核',['样本','执行结果','业务决定','下一步'],[['AC-REPORT-019','引用完整 / 金额一致','通过','已交门店负责人接收'],['AC-REPORT-078','退款完成时间跨日','待复核','核对ERP退款完成时点'],['AC-REPORT-112','门店组织映射更新','待复核','复验发生时组织快照'],['AC-REPORT-120','源数据返回空集','通过','展示无数据范围，无填补']]],
      B14:['上线交接清单',['交付项','当前版本 / 证据','接收岗位','状态'],[['业务系统入口','BI 日报入口 / v2.4.1','广东运营中心','已接收'],['服务与工具契约','net_sales v1.6 / 范围授权','平台服务组','已接收'],['运行异常处置','回执超时、来源缺失、人工接管','运营值班岗','已接收'],['剩余复验事项','AC-REPORT-078 / 112','数据负责人','待关闭']]],
      B17:['收益核验口径',['核验项','本期数值','依据'],[['范围','2026年10月 / 120项任务','相同任务类型与接收岗位'],['节省作业时长','(45−17)×120÷60 = 56小时','任务计时与人工复核工时'],['完整成本','¥4,860','模型、检索、复核、返工与维护'],['现金收益','待财务认可折算方法','节省时长不直接当成已实现现金收益'],['可比性缺口','2项复杂异常仍需复核','原样本保留在分母']]],
      B18:['跨区域差异与待验证项',['差异','广西范围','验证记录'],[['组织层级','区域→城市→门店，与广东映射不同','REGION-GX-01 / 24 条映射'],['指标口径','核对退款归属与结算截止','REGION-GX-02 / 12 个边界样本'],['数据授权','广西服务身份与门店范围','REGION-GX-03 / 权限复核'],['接收与预算','梁宁负责接收 / 新增¥2,000月预算','原区域批准不自动扩展到新范围']]],
      B19:['财务事项与证据',['事项','原业务编号','金额','状态'],[['重复扣款核对','FIN-V4-76128','2笔渠道记录 × ¥168.00','商户仅1笔确认，另1笔待回执'],['调用费用分摊','BILL-V4-8102','¥0.92','待独立财务复核'],['预算追加','BGT-GD-202611-SUP','¥2,000.00','待预算决定']]],
      B20:['财务动作前核对',['对象','应核对内容','当前边界'],[['原支付流水','订单金额、渠道流水与商户结算分别对应','未确认重复结算前不重复退款'],['费用更正','原调用、价格版本、供应商回执与金额','通过追加分录更正，原账不回写'],['审批范围','批准主体、金额、用途和有效时点','变化后重新审批']]],
      B21:['本人材料与交付范围',['材料','来源与版本','交付条件'],[['本人身份与任职','HR 任职主档 / 当前有效记录','只包含本次证明用途需要的字段'],['收入材料','薪酬数据源 / 已结算周期','仅申请该证明类型时经授权读取'],['接收方式','电子文件或纸质文件','本人确认接收，不对第三方自动外发']]],
      B22:['员工服务流转',['阶段','责任人','时间 / 期限','当前结果'],[['本人申请','李晓晴','11月7日 09:12','用途与材料范围已确认'],['直属主管','陈嘉宁','11月7日 10:04','同意当前申请'],['人力制作','人力服务组','预计11月8日12:00','核对任职信息，制作中'],['签署与接收','本人 / 人力授权岗','待制作完成','尚未签署或交付']]],
      B23:['合同材料核对',['核查项','原文位置','材料事实','待处理责任'],[['签约主体','合同v1.3 / 第1页','主体名称与供应商档案一致','法务确认'],['履约与验收','第4页 / 第8条','分批交付需逐批签收','业务负责人确认'],['资料与权限','附件2 / 第2条','限定用于本次授权业务','数据与安全岗位复核'],['签署版本','CONTRACT-v1.3','会签记录绑定当前正文','改正文后重新会签']]],
      B24:['会签与签署记录',['岗位','材料版本','决定','证据'],[['法务 · 陈岚','CONTRACT-v1.3','同意进入会签','LEGAL-REVIEW-1107-016'],['行政','CONTRACT-v1.3','已确认用印范围','ADMIN-REVIEW-1107-016'],['签署责任人 · 陈岚','CONTRACT-v1.3','待签署','OA-1107-016'],['业务接收人 · 张文博','待签署文件','待接收','签署完成后保留文件哈希与交付回执']]],
      G04:['资源授权范围核对',['资源','允许动作','作用范围','到期处理'],[['经营指标','聚合查询 / 经批准导出','本人岗位授权组织与门店','到期后新查询重新核验'],['业务原始资料','按当前任务读取','原业务对象、用途和资料版本','不得因工作台切换扩大范围'],['外部系统写入','单次批准动作','批准参数、金额与版本快照','变更参数重新批准']]],
      G05:['服务身份可执行范围',['绑定对象','允许动作','保留范围'],[['经营日报计划','查询聚合销售与订单指标','广东128家门店 / 已结算日期'],['模型网关','使用获批文本生成能力','月预算与模型路由配额'],['交付队列','生成待接收成果','指定业务接收岗位'],['凭证引用','vault/report/service','仅保留引用，不在页面展示凭证内容']]],
      G08:['组织空间与资源边界',['空间','共享范围','变更规则'],[['广东运营工作空间','部门应用、指标与已授权资料','成员来自HR任职与IAM授权'],['质量与药事工作空间','资质、质检通知与专业复核记录','专业岗位与材料用途分别确认'],['开发验证工作空间','应用草稿、测试集和工具版本','发布需业务验收与独立决定']]],
      Z02:['终端检查记录',['检查项','样本范围','当前结果'],[['锁屏后正文隐藏','Windows11 / macOS15','已覆盖正常锁屏与会话超时'],['断网与未知回执','DG-NC-0126 / 原请求查询','离线不重发写入，待送达状态保留'],['证书过期','JM-PJ-0044','阻止新授权，等待续期'],['灰度包兼容','2.5.0-rc.2 / Edge142','3项待复验，未扩大升级']]],
      Z03:['当前升级批次',['终端','当前版本','升级条件','处理状态'],[['FS-CC-0032','2.3.8','维护窗口 / 可回退包 / 设备在线','待重启'],['DG-NC-0126','2.4.1','终端重新在线，确认策略送达','等待连接'],['GZ-DEV-0106','2.5.0-rc.2','完成3项兼容性复验','灰度验证'],['JM-PJ-0044','2.4.0','先完成设备证书续期','暂缓升级']]],
      X02:['保留与清理范围',['记录类型','当前策略','例外处理'],[['任务执行与成果','180天','未完成交接与质量争议冻结保留'],['授权、审批与外部写入证据','365天','关联未结案业务时延长至结案后'],['个人长期偏好','本人主动保存，可编辑删除','删除不回写已经发生的审计记录'],['本地临时上下文','任务结束或锁屏清理','离线检查点仅保留授权恢复所需内容']]],
      X03:['当前问题关联证据',['证据','当前记录','需要支持团队核对'],[['原请求','REQ-INV-V4-4102-r1','网关与ERP原请求映射'],['写入次数','1次','不能通过重发恢复'],['回执查询','2次，仍未明确','供应商与原系统响应日志'],['终端','DG-NC-0126，11:06后离线','与业务接口状态分别检查']]]
    };
    if(group[id]){const [title,headers,rows]=group[id];return panel(title,this.rows(headers,rows));}
    if(['I01','I02'].includes(id))return panel('需要继续处理的业务',this.scenarioCases(['INV-V4-4101','INV-V4-4102','INV-V4-4103','INV-V4-4104','INV-V4-4105','INV-V4-4107']));
    if(id==='W01')return panel('当前重点事项',this.scenarioCases(['INV-V4-4101','INV-V4-4103','INV-V4-4107']));
    if(['W05','C10','C11','C12'].includes(id))return panel('跨部门交接与当前回执',this.table(['交接事项','接收岗位','期限 / 状态','相关对象'],b.handoffs.filter(h=>h.id.startsWith('HANDOFF-V4')).map(h=>[esc(h.title)+'<small class="caption block">'+esc(h.reason)+'</small>',esc(h.recipient),esc(h.due)+'<br>'+pill(h.status),this.route('C13','查看交接',{run:h.runId,handoff:h.id})])));
    if(['I03','I04','I05','I06','I07','I08','I09','I16','I17','I18'].includes(id)&&c.note)return panel('业务依据与关联责任',facts({业务对象:c.id,当前事实:c.note,来源快照:c.sourceVersion,费用归属:c.costCenter,来源任务:c.runId,后续责任:b.handoffs.filter(h=>h.businessKey===c.id).map(h=>h.recipient+' / '+h.status).join('；')||'由当前业务责任人处理'})+this.route('R02','查看任务与节点',{run:c.runId}));
    if(id==='I10')return panel('数量与状态分别核对',this.rows(['场景','原单','已完成范围','未完成范围'],[['部分签收','DO-INV-V4-4101-1','28支已签收','2支差异待物流复核'],['分批发运','DO-INV-V4-4107-1','48盒已发运','8盒待发，0盒签收'],['回执未知','REQ-INV-V4-4102-r1','仅确认1次请求已提交','未取得单据，尚未进入履约']]));
    if(['P03','P05','P06'].includes(id)){const fields=dataFor('P05').fields;return panel('材料事实与复核证据',this.rows(['核查项','当前记录','责任与状态'],[['原业务对象',fields.原业务编号||'RX-1107-0268',fields.责任药师||'王静'],['材料版本',fields.材料版本||'v1.2','与原系统归档版本核对'],['原文定位',fields.原文位置||'材料第1页 / 签署区域','保留原件及提取位置'],['待处理项',fields.缺失项||'机构签署记录待核对','补齐后重新提交专业岗位复核'],['专业判断','由责任药师在原业务流程内完成','当前资料整理不替代岗位决定']]));}
    if(['P08','P09','P10'].includes(id)){const f=dataFor('P08').fields;return panel('服务授权与后续责任',this.rows(['核对项','当前范围','处理边界'],[['原服务',f.服务编号,f.服务对象],['用途与授权',f.授权范围,'到期或撤回后暂停触达'],['待核查项',f.待核查项,'联系方式、时间和资料用途逐项核对'],['专业复核','王静 / 当前材料版本','回复内容与专业决定分别留存'],['原渠道回执','按同一服务请求追踪','未接通不等于服务已完成']]));}
    if(['C07','C08','C09'].includes(id)){const selected=saved.selection.C07,name=selected?.[0]||'11月会员关怀',size=Number(String(selected?.[2]||12486).replace(/,/g,''));return panel('分群与渠道核对',this.rows(['检查项','当前记录','处理规则'],[['活动',name,'按已批准用途与范围执行'],['可触达范围',size.toLocaleString('zh-CN')+' 人','以CRM授权快照为准'],['授权与退订','撤回、到期与无授权分别剔除','触达前再次核验当前授权'],['频次限制','同一会员同类通知48小时内合并','避免跨活动重复触达'],['延迟回执','原请求号与渠道流水关联','回执未知只查询，不重发']]));}
    if(id==='E03')return panel('经营核查的关联证据',this.rows(['来源','当前版本 / 时点','待验证问题'],[['ERP销售与退款','ERP-SALES-20261107-1025','退款完成时点与净销售额归属'],['门店库存','WMS-20261107-1420','核心品类缺货是否影响销售'],['门店活动','CAMPAIGN-202611-008','活动窗口与客流变化是否同向'],['接收与执行','李晓晴 / 11月8日前','归因需业务验证，不直接认定因果']]));
    if(id==='Z06'){const d=this.device();return panel('终端支持证据',this.rows(['对象','记录','处理状态'],[['终端',d.id+' / '+d.employee,d.status],['版本',d.os+' / '+d.client+' / '+d.extension,d.health],['最后在线',d.lastSeen,d.status==='离线'?'等待重新连接':'已取得当前心跳'],['证据范围','客户端版本、错误编号与连接状态','附加材料需按当前授权选择']]));}
    return '';
  },
  decorate(id){
    if(content.querySelector('[data-scenario-section]'))return;
    const html=this.supplements(id);if(!html)return;
    const section=document.createElement('div');section.className='scenario-context';section.dataset.scenarioSection=id;section.innerHTML=html;
    if(['W01','I01','I02'].includes(id)){const target=content.querySelector('#record-results,.workspace-layout');target?target.before(section):content.appendChild(section);}else content.appendChild(section);
    this.coverage[id].supplement=true;
  },
  handleForm(form){
    const f=Object.fromEntries(new FormData(form)),s=this.state(),at=new Date().toISOString();let destination=null,message='处理记录已保存';
    if(form.id==='scenario-ticket-draft'){
      const t=s.tickets.find(x=>x.id===f.ticketId);if(!t||!f.body?.trim())throw new Error('请填写当前工单的完整回复内容');
      if(this.ticketClosed(t))throw new Error('原工单已归档，请发起关联的后续处理，不修改已完成回复');
      if(t.body!==f.body.trim()){t.version++;t.body=f.body.trim();t.approval=null;t.events.push(['刚刚','保存回复 v'+t.version,f.reason||'核对当前事实']);if(!t.request||t.request.receipt)t.status='待复核';}destination='C04';
    }else if(form.id==='scenario-ticket-review'){
      const t=s.tickets.find(x=>x.id===f.ticketId);if(!t)throw new Error('当前工单不存在');
      if(this.ticketClosed(t))throw new Error('原工单已归档，不能修改原复核或重新创建外发');
      if(!f.reason?.trim())throw new Error('请填写复核依据');
      if(t.request&&!t.request.receipt&&/待确认|待.*回执/.test(t.request.status))throw new Error('原请求回执未知，请查询原请求，不能再次创建外发');
      if(t.authorization<'2026-11-07'||!/^20\d\d-/.test(t.authorization))throw new Error('当前授权尚未满足外发条件');
      const review={id:'REVIEW-'+t.id+'-'+((t.reviews?.length||0)+1),version:t.version,body:t.body,payloadHash:SenlyDomain.fingerprint({id:t.id,version:t.version,body:t.body,channel:t.channel,member:t.member}),decision:f.decision,actor:SenlyBusinessV2.actor(),reason:f.reason,at};(t.reviews??=[]).push(review);
      if(f.decision==='approved'){t.approval=SenlyDomain.clone(review);if(t.request?.version!==t.version)t.request={id:'MSG-'+t.id+'-r'+t.version,version:t.version,status:'待渠道回执',receipt:null,attempts:1,queries:0,at};t.status=t.request.receipt?'已完成':'待渠道回执';destination='C05';message='已保留当前回复版本与请求编号，等待渠道回执';}
      else{t.status=f.decision==='rejected'?'退回修改':'暂缓处理';message=t.status+'，当前内容未进入外发';}
      t.events.push(['刚刚','复核回复 v'+t.version,f.reason]);
    }else if(form.id==='scenario-supplier-review'){
      const supplier=s.suppliers.find(x=>x.id===f.supplierId);if(!supplier||!f.reason?.trim())throw new Error('请填写当前资料的核查依据');
      if(f.decision==='approved'&&(supplier.expires<'2026-11-07'||supplier.missing!=='无'))throw new Error('当前有效期或缺失材料未核对完成，不能将本版本确认为通过');
      supplier.review=f.decision;supplier.status={approved:'已核查',deferred:'待补件',rejected:'退回补件'}[f.decision];
      (supplier.reviews??=[]).push({id:'REVIEW-'+supplier.id+'-'+((supplier.reviews?.length||0)+1),version:supplier.version,docs:SenlyDomain.clone(supplier.docs),decision:f.decision,reason:f.reason,actor:SenlyBusinessV2.actor(),at});message='资料复核已记录，保留本版原件范围';
    }else if(form.id==='scenario-supplier-submit'){
      const supplier=s.suppliers.find(x=>x.id===f.supplierId);if(!supplier||supplier.review!=='approved'||supplier.expires<'2026-11-07')throw new Error('当前资料未满足提交条件');
      supplier.submission??={id:supplier.requestId,version:supplier.version,status:'待原系统回执',receipt:null,at};message='已保留本次资料请求编号，等待原系统回执';
    }else if(form.id==='scenario-recall-assign'){
      const q=s.recalls.find(x=>x.id===f.recallId);if(!q||!f.reason?.trim()||!f.deadline?.trim())throw new Error('请填写处置范围、期限和接收岗位');
      q.rows.filter(r=>!r.completed).forEach(r=>{r.owner=f.owner;r.assignmentReason=f.reason;});q.deadline=f.deadline;(q.assignments??=[]).push({id:'ASSIGN-'+q.id+'-'+((q.assignments?.length||0)+1),version:q.version,owner:f.owner,deadline:f.deadline,reason:f.reason,at});destination='Q04';message='待完成任务已分配，原完成与回执状态保留';
    }else if(form.id==='scenario-budget'){
      const amount=Number(f.amount);if(!Number.isFinite(amount)||amount<=0||!f.reason?.trim())throw new Error('请填写正数额度与预算依据');if(!s.budgets.some(b=>b.costCenter===f.costCenter))throw new Error('成本中心无效');
      s.budgetChanges.push({id:'BGT-CHANGE-V4-'+String(s.budgetChanges.length+1).padStart(3,'0'),costCenter:f.costCenter,amount,reason:f.reason,status:'待预算复核',actor:SenlyBusinessV2.actor(),at});message='预算申请已登记，批准额度待独立复核';
    }else if(form.id==='scenario-cost-adjustment'){
      const call=SenlyBusinessV2.allCalls().find(c=>c.id===f.callId),amount=Number(f.amount);if(!call||!call.confirmed)throw new Error('请先核对原调用确认费用');if(!Number.isFinite(amount)||amount<=0||!f.reason?.trim())throw new Error('请填写正数金额与更正依据');if(f.kind==='allocation'&&amount>call.amount)throw new Error('分摊金额不能超过本次原调用确认金额');if(f.kind==='allocation'&&f.targetCenter===call.costCenter)throw new Error('目标成本中心与原归属相同，无需生成分摊');
      const originalSnapshot=SenlyDomain.clone(call);s.costRequests.push({id:'COST-CHANGE-V4-'+String(s.costRequests.length+1).padStart(3,'0'),callId:call.id,kind:f.kind,targetCenter:f.targetCenter,amount,reason:f.reason,status:'待财务复核',originalSnapshot,actor:SenlyBusinessV2.actor(),at});message='已登记追加更正申请，原始调用与费用未回写';
    }else if(['scenario-device-revoke','scenario-device-retire'].includes(form.id)){
      const device=s.devices.find(d=>d.id===f.deviceId);if(!device||!f.reason?.trim())throw new Error('请填写当前设备的处理依据');const action=form.id==='scenario-device-revoke'?'授权撤销':'设备退役';
      const pending=s.deviceRequests.find(r=>r.deviceId===device.id&&r.action===action&&r.scope===f.scope&&!r.receipt);
      if(!pending)s.deviceRequests.push({id:'DEVICE-REQ-V4-'+String(s.deviceRequests.length+1).padStart(3,'0'),deviceId:device.id,action,scope:f.scope,reason:f.reason,status:device.status==='离线'?'离线，待送达':'待终端回执',receipt:null,at});message=pending?'已定位同一待回执请求，未重复创建':'设备处理已登记，等待终端回执';
    }else return false;
    persist();if(destination&&destination!==active.screen_id)go(destination);else render();toast(message);return true;
  },
  handleAction(button){
    const s=this.state(),action=button.dataset.scenarioAction;
    if(action==='ticket-followup'){
      const original=s.tickets.find(t=>t.id===button.dataset.id);if(!original||!this.ticketClosed(original))throw new Error('请选择已归档的原工单');
      let next=s.tickets.find(t=>t.parentTicketId===original.id&&!this.ticketClosed(t));
      if(!next){let index=1,id;do{id='CS-FOLLOW-'+String(index++).padStart(4,'0');}while(s.tickets.some(t=>t.id===id));next={...SenlyDomain.clone(original),id,title:original.title+' · 后续处理',parentTicketId:original.id,status:'待处理',deadline:'待责任岗位确认',owner:SenlyBusinessV2.actor(),version:1,body:'请根据本次后续问题重新核对原订单、当前事实与服务授权后填写回复。',request:null,approval:null,reviews:[],events:[[new Date().toISOString(),'建立关联后续工单','原工单 '+original.id+' / 原回执 '+(original.request?.receipt||'无')]]};delete next.runId;s.tickets.push(next);}
      s.ticketId=next.id;saved.selection.C02=this.entitySelection(this.entityConfig('C02'),next);persist();location.hash='#C03?'+new URLSearchParams({ticket:next.id});toast('已打开关联后续工单，原结案记录与回执保留');
    }else if(action==='ticket-query'){
      const t=s.tickets.find(x=>x.id===button.dataset.id);if(!t?.request)throw new Error('当前工单没有可查询的原请求');t.request.queries++;t.events.push(['刚刚','查询原请求 '+t.request.id,t.request.receipt?'已定位原渠道回执':'尚未取得明确回执，保持原请求']);persist();render();toast(t.request.receipt?'已定位原渠道回执':'当前仍待回执，未重复发送');
    }else if(action==='open-device'){
      const d=s.devices.find(x=>x.id===button.dataset.id);if(!d)throw new Error('终端记录不存在');s.deviceId=d.id;saved.selection.Z04=[d.id,d.employee,d.os,d.client,d.status];persist();go('Z04');
    }
  }
});
SenlyScenarioV4.overrides.delete('G01');
SenlyScenarioV4.overrides.add('I11');SenlyScenarioV4.overrides.add('I12');
document.addEventListener('submit',event=>{
  const form=event.target;if(!(form instanceof HTMLFormElement)||!form.id.startsWith('scenario-'))return;
  event.preventDefault();event.stopImmediatePropagation();
  try{SenlyScenarioV4.handleForm(form);}catch(error){const target=form.querySelector('[role="alert"]');if(target)target.textContent=error.message;else toast(error.message);}
},true);
document.addEventListener('click',event=>{
  const button=event.target.closest('[data-scenario-action]');if(!button)return;event.preventDefault();event.stopImmediatePropagation();try{SenlyScenarioV4.handleAction(button);}catch(error){toast(error.message);}
},true);

SenlyScenarioV4.frozenPage=function(id){
  const c=SenlyBusinessV2.case();
  return head('指定批次冻结与盘点',link('I01','库存异常列表'))+this.objectHeader(c.id,c.product+' · '+c.batch,c.store+' · '+c.sourceVersion,'待质量核查')+metrics([['账面数量',c.physicalQuantity+' '+c.unit],['已隔离',c.quarantined+' '+c.unit],['待盘点',c.pendingCount+' '+c.unit],['确认可用',c.available+' '+c.unit]])+`<div class="grid-two section-space">${panel('数量口径',this.rows(['数量类型','当前记录','是否进入可用库存'],[['账面数量','44 盒','含待核查指定批次，不能直接使用'],['已隔离','30 盒','否'],['待盘点','14 盒','否，等待门店回传'],['确认可用','0 盒','冻结解除与盘点确认后重新计算']]))}${panel('下一步处理',facts({质量通知:'QC-V4-011 / v1.2',当前状态:'冻结范围核对中',业务责任人:c.owner,门店责任人:'周敏',原申请:'尚未创建',自动补货:'暂停，质量范围核查后重新生成建议'})+this.action('查看质量通知','open-recall','data-id="QC-V4-011"',true))}</div>`+panel('原始事件',SenlyBusinessV2.events(c.events));
};
const scenarioActionV4=SenlyScenarioV4.handleAction;
SenlyScenarioV4.handleAction=function(button){
  if(button.dataset.scenarioAction==='open-recall'){const q=this.state().recalls.find(x=>x.id===button.dataset.id);if(!q)throw new Error('质量通知不存在');this.state().recallId=q.id;saved.selection.Q02=[q.id,q.product,q.batch,String(q.rows.length),'处理中'];persist();go('Q02');return;}
  return scenarioActionV4.call(this,button);
};

SenlyScenarioV4.scopedCostPage=function(){
  const ag=SenlyBusinessV2.context().aggregate,rows=SenlyBusinessV2.allCalls().filter(c=>c.employee===ag.value&&(!ag.employeeId||c.employeeId===ag.employeeId)&&c.orgAtCall===ag.orgAtCall&&c.costCenter===ag.costCenter),confirmed=rows.filter(c=>c.confirmed).reduce((n,c)=>n+c.amount,0);
  return head(ag.value+' · 调用列表',link('U03','返回员工费用归属'))+metrics([['调用数量',String(rows.length)],['确认费用',this.money(confirmed)],['待回执',String(rows.filter(c=>!c.confirmed).length)],['成本中心',ag.costCenter]])+panel('发生时归属',facts({员工:ag.value,原执行身份:ag.employeeId||'按历史姓名与归属核对',发生时组织:ag.orgAtCall,成本中心:ag.costCenter,口径:'只显示与所选费用汇总行一致的原始调用'}))+panel('调用明细',SenlyBusinessV2.callTable(rows));
};
document.addEventListener('click',event=>{
  if(active?.screen_id!=='U03')return;const row=event.target.closest('[data-record][data-target="U04"]');if(!row)return;
  event.preventDefault();event.stopImmediatePropagation();const data=JSON.parse(row.dataset.record),ctx=SenlyBusinessV2.context();ctx.callId=null;ctx.aggregate={type:'employee',value:data[0],employeeId:data[6]||null,orgAtCall:data[1],costCenter:data[2]};persist();go('U04');
},true);
