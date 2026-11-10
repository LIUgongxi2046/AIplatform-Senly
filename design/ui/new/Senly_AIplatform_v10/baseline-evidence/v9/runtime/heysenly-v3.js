'use strict';

/* A compact voice workspace. Software scenes are dialog contents, never remote writes. */
const SenlyHeyV3 = (() => {
  const scenes = {
    Y16: {app:'WPS', theme:'wps', title:'经营日报', question:'这8家门店的日报怎么核对？帮我算清净销售额，找出待复核事项，再整理一张销售对比图。', description:'核对数据，整理经营图表', icon:'file-text', file:'11月门店经营汇总.xlsx', purpose:'一起完成经营数据核对与日报整理。', steps:[
      ['核对经营数据','先看绿色标注的数据区域。核对八家门店的净销售额与统计日期，确认经营日报使用同一口径。','sheet-data'],
      ['计算合计金额','在合计行核对公式 SUM，汇总 C2 到 C9。当前八家门店的净销售额合计为六十万一千四百八十元。','sheet-total'],
      ['整理销售图表','接着看门店销售对比图。检查门店名称与净销售额是否一致，方便主管识别经营变化。','sheet-chart'],
      ['保存报告草稿','最后点击保存，核对统计日期和汇总金额，再确认保存报告草稿。讲解不会代替你保存。','sheet-save'] ]},
    Y17: {app:'ERP', theme:'erp', title:'补货申请', description:'核对商品、数量与审批依据', icon:'package', file:'ERP · 门店补货申请', purpose:'把补货信息核对清楚，再保存申请草稿。'},
    Y18: {app:'剪映', theme:'video', title:'门店服务视频', question:'我想把这6段素材做成36秒的门店服务视频。请帮我排好顺序，检查每段字幕，再确认导出参数。', description:'整理素材，检查字幕与导出设置', icon:'monitor', file:'剪映 · 门店服务介绍', purpose:'一起整理门店服务视频的素材与字幕。', steps:[
      ['检查项目素材','先核对六个画面素材、背景音乐和字幕文件。检查授权版本、文件名称与时间线引用是否一致。','video-media'],
      ['整理片段顺序','时间线包含六个片段，总时长三十六秒。按门店外景、服务台、专业咨询、会员关怀、便民服务和片尾排列，核对音轨与字幕轨的起止位置。','video-timeline'],
      ['核对视频字幕','点击片段可查看对应的素材与字幕。修改右侧字幕时，只更新当前片段；重点检查门店名称、服务描述与字幕时长。','video-caption'],
      ['确认导出设置','打开导出设置，核对分辨率、帧率和格式后保存配置。实际视频导出需要在剪映完成。','video-export'] ]},
    Y19: {app:'税务', theme:'tax', title:'账期材料核对', question:'当前账期的业务金额和材料金额对不上。请帮我定位到具体凭证，说明还缺什么材料，并整理给财务复核。', description:'核对账期、材料与差异', icon:'coins', file:'税务业务工作台 · 材料核查', purpose:'逐项核对账期资料，形成待财务复核的记录。', steps:[
      ['核对主体与账期','先确认当前主体与所属账期。主体、月份和本次核查的材料必须一致。','tax-period'],
      ['检查材料完整性','逐项检查业务汇总表、原业务凭证和差异核查表。未完成核对的材料，可以取消勾选并保留待办。','tax-documents'],
      ['核对金额与差异','对照五类业务与九份凭证。当前账期有一笔团购材料差额，需补齐原凭证并保留核查依据。','tax-values'],
      ['保存核查草稿','最后保存核查草稿，保留待财务复核状态。专业审核与申报由有权人员在原系统完成。','tax-save'] ]}
  };
  const runtime = {page:null, actor:null, case:null, recognition:null, micSession:null, speechSession:null, mic:false, speech:false, generation:0, timer:null, micTimer:null, status:'随时可以开始', response:'告诉我你想完成什么，我会陪你一步步处理。', assistantDialog:null, caseDialog:null, returnToAssistant:false, trigger:null, error:null, resize:null};
  const e = value => typeof esc === 'function' ? esc(value) : String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const ico = name => {const shapes={play:'<path d="m9 5 11 7-11 7Z"/>',square:'<rect x="6" y="6" width="12" height="12" rx="1"/>','rotate-ccw':'<path d="M3 11a9 9 0 1 1 3 7M3 4v7h7"/>'};return shapes[name]?'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+shapes[name]+'</svg>':typeof icon==='function'?icon(name==='settings'?'settings-2':name):'';};
  const actor = () => typeof SenlyBusinessV2 !== 'undefined' ? SenlyBusinessV2.actor() : '李晓晴';
  const clone = value => JSON.parse(JSON.stringify(value));
  function storage() {
    saved.heyV3 ??= {settings:{spokenReplies:false,continuous:false,rate:1},sessions:{}};
    saved.heyV3.settings ??= {spokenReplies:false,continuous:false,rate:1};
    saved.heyV3.sessions ??= {};
    const who = actor();
    saved.heyV3.sessions[who] ??= {messages:[],drafts:{}};
    saved.heyV3.sessions[who].records ??= [];
    return {all:saved.heyV3,settings:saved.heyV3.settings,session:saved.heyV3.sessions[who]};
  }
  function save() { if (typeof persist === 'function') persist(); }
  const asset = path => typeof assetUrl==='function'?assetUrl(path):path;
  const activityTime = () => new Date().toISOString();
  function initialQuestion(id,context) {
    return id==='Y17'?`这笔${context.product||'门店'}补货该怎么核对？请带我确认${context.store||'接收门店'}的库存、申请数量、审批依据和原请求回执。`:scenes[id].question;
  }
  function activity() {
    const c=runtime.case;
    return c?saved.heyV3?.sessions?.[c.actor]?.records?.find(record=>record.id===c.activityId):null;
  }
  function activityEvent(type,title,detail={},record=activity()) {
    if(!record)return;
    const at=activityTime();record.updatedAt=at;
    record.timeline.push({id:record.id+'-E'+String(record.timeline.length+1).padStart(3,'0'),at,type,title,...clone(detail)});
    save();
  }
  function startActivity(c,question,origin,source='scene-entry') {
    const store=storage();store.all.sequence=(Number(store.all.sequence)||0)+1;
    const at=activityTime(),id='HEY-'+at.slice(0,10).replaceAll('-','')+'-'+String(store.all.sequence).padStart(5,'0');
    const record={id,scene:c.id,app:c.info.app,title:c.info.title,actor:c.actor,startedAt:at,updatedAt:at,endedAt:null,status:'进行中',outcome:'尚未保存',question,questionOrigin:origin,questions:[{id:id+'-Q001',at,text:question,origin,source}],stepCount:c.info.steps.length,steps:[],timeline:[],draftId:null,draftSnapshot:null,draftVersions:[],caseId:c.context.caseId||null,requestId:c.context.requestId||null};
    store.session.records.unshift(record);c.activityId=id;c.question=question;c.questionOrigin=origin;c.thread=[];
    activityEvent('opened','打开'+c.info.app+'工作窗口',{scene:c.id,question,questionOrigin:origin},record);
  }
  function recordQuestion(text,source='text') {
    const c=runtime.case,record=activity();if(!c||!record)return;
    const entry={id:record.id+'-Q'+String(record.questions.length+1).padStart(3,'0'),at:activityTime(),text,origin:'user-input',source};
    record.questions.push(entry);record.lastQuestion=text;
    c.thread.push({role:'user',text,at:entry.at});
    activityEvent('question','继续提问',{questionId:entry.id,text,source});
  }
  function recordReply(text) {
    const c=runtime.case;if(!c)return;
    c.thread.push({role:'assistant',text,at:activityTime()});
    activityEvent('answer','Senly答复',{text,step:c.step+1,targetId:c.info.steps[c.step][2]});
  }
  function recordStep() {
    const c=runtime.case,record=activity();if(!c||!record)return;
    const key=c.step+':'+c.info.steps[c.step][1];if(c.recordedStep===key)return;
    c.recordedStep=key;
    const step={index:c.step+1,title:c.info.steps[c.step][0],targetId:c.info.steps[c.step][2],explanation:c.info.steps[c.step][1],at:activityTime()};
    record.steps.push(clone(step));activityEvent('step','定位：'+step.title,step);
  }
  function recentActivity(options={}) {
    const all=saved.heyV3?.sessions||{},canSeeAll=options.allActors===true&&typeof SenlyBusinessV2!=='undefined'&&SenlyBusinessV2.context().workbench==='governance';
    const records=canSeeAll?Object.values(all).flatMap(session=>session.records||[]):all[actor()]?.records||[];
    return clone(records).sort((a,b)=>String(b.startedAt).localeCompare(String(a.startedAt))||String(b.id).localeCompare(String(a.id)));
  }
  function windowChrome(c) {
    const scopes={Y16:'广东运营中心 · 日结工作簿',Y17:c.context.store||'广东供应链中心',Y18:'本地项目 · 1080p',Y19:'企业工作台 · 财务资料'};
    return `<div class="sim-window-bar hey7-window-chrome"><div class="hey7-window-app">${ico(c.info.icon)}<strong>${e(c.info.app)}</strong></div><span class="hey7-window-file">${e(c.info.file)}</span><span class="hey7-window-scope">${e(scopes[c.id])}</span><span class="hey-v3-window-dots" aria-hidden="true">—　□　×</span></div>`;
  }
  function questionPanel(c) {
    return `<section class="hey7-user-question" aria-label="本次工作目标"><div><span class="hey7-question-avatar" aria-hidden="true">${e(c.actor.slice(0,1))}</span><strong>${e(c.actor)}</strong><span>本次提问</span></div><p data-hey7-question>${e(c.question)}</p><footer><span>${e(c.info.app)}</span><span data-hey7-question-context>${e(c.id==='Y17'?c.context.caseId:c.id==='Y19'?c.values['税务账期']:c.id==='Y18'?'6段素材 · 00:36':'8家门店 · 11月7日')}</span></footer></section><div class="hey7-case-thread" data-hey7-thread aria-label="本次追问与答复" aria-live="polite"></div>`;
  }
  function button(label,action,primary=false,extra='') {return `<button type="button" class="button${primary?' primary':''}" data-hey-v3="${action}" ${extra}>${label}</button>`;}
  function launcherCards(compact=false) {return `<div class="hey-v3-cases${compact?' compact':''}" aria-label="工作场景">${Object.entries(scenes).map(([id,s])=>`<button type="button" class="hey-v3-case-card" data-hey-v3="case" data-scene="${id}"><span class="hey-v3-app-icon app-${id}">${ico(s.icon)}</span><span><small>${s.app}</small><strong>${s.title}</strong>${compact?'':`<span>${s.description}</span>`}</span><span class="hey-v3-card-arrow" aria-hidden="true">↗</span></button>`).join('')}</div>`;}
  function settings() {
    const s=storage().settings;
    return `<details class="hey-v3-settings"><summary>${ico('settings')}<span>设置</span></summary><div><label><input type="checkbox" data-hey-setting="spokenReplies" ${s.spokenReplies?'checked':''}> 语音回答自动朗读</label><label><input type="checkbox" data-hey-setting="continuous" ${s.continuous?'checked':''}> 连续听取一段话</label><label>朗读速度<select data-hey-setting="rate" aria-label="朗读速度"><option value="0.85" ${s.rate===0.85?'selected':''}>舒缓</option><option value="1" ${s.rate===1?'selected':''}>自然</option><option value="1.15" ${s.rate===1.15?'selected':''}>轻快</option></select></label><p>仅在点击麦克风后听取声音；随时可以停止。</p></div></details>`;
  }
  function voicePanel(compact=false) {
    return `<section class="hey-v3-voice${compact?' compact':''}" data-hey-voice-panel><div class="hey-v3-character"><img src="assets/master/ip-welcome.png" alt="Senly" draggable="false"><div class="hey-v3-wave" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i></div></div><div class="hey-v3-greeting"><h2>${e(actor())}，今天需要我帮你做什么？</h2><p data-hey-response>${e(runtime.response)}</p></div><div class="hey-v3-voice-actions">${button(ico('mic')+'<span data-hey-mic-label>开始说话</span>','mic',true,'aria-label="开始说话"')}${button(ico('volume-2')+'朗读答复','speak',false)}${button(ico('square')+'停止','stop',false,'data-hey-stop hidden')}</div><p class="hey-v3-status" data-hey-status role="status" aria-live="polite">${e(runtime.status)}</p><details class="hey-v3-transcript"><summary>文字输入与记录</summary><div class="hey-v3-messages" data-hey-messages aria-live="polite"></div><form data-studio-form data-hey-text-form><label><textarea name="message" rows="2" aria-label="输入工作目标" placeholder="也可以输入文字，例如：讲解 ERP 补货流程" required></textarea></label><button class="button primary" type="submit" aria-label="发送文字">${ico('arrow-up')}</button></form></details></section>`;
  }
  function render(id) {
    if(id!=='Y01'&&!scenes[id]) return null;
    return `<div class="hey-v3-workspace" data-hey-v3-page><header class="hey-v3-page-head"><div><h1>HeySenly</h1><p>说出目标，一起把工作做好</p></div>${settings()}</header>${voicePanel()}<section class="hey-v3-scenarios"><div class="hey-v3-section-heading"><h2>和 Senly 一起操作</h2><span>打开场景，听取完整讲解</span></div>${launcherCards()}</section></div>`;
  }
  function mount(id) {
    if(id!=='Y01'&&!scenes[id])return;
    runtime.page=id; runtime.actor=actor();
    document.body.classList.add('hey-v3-active');
    const old=document.querySelector('#heysenly-panel');if(old)old.hidden=true;
    sync();
    const resume=runtime.resumeCase;runtime.resumeCase=null;
    if(resume?.page===id&&resume.case.actor===actor())openCase(resume.case.id,{resume:resume.case});
    else if(scenes[id]) openCase(id);
  }
  function dialogNode(className,label) {
    const node=document.createElement('dialog');node.className=className;node.setAttribute('aria-label',label);document.body.append(node);
    node.addEventListener('cancel',event=>{event.preventDefault();className==='hey-v3-case-dialog'?closeCase():closeAssistant();});
    node.addEventListener('click',event=>{if(event.target===node){const r=node.getBoundingClientRect();if(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom)className==='hey-v3-case-dialog'?closeCase():closeAssistant();}});
    return node;
  }
  function open() {
    if(document.querySelector('[data-hey-v3-page]')) {document.querySelector('[data-hey-v3="mic"]')?.focus();return;}
    closeCase(false); stop('随时可以开始');
    runtime.actor=actor(); runtime.trigger=document.activeElement;
    runtime.assistantDialog?.remove();
    runtime.assistantDialog=dialogNode('hey-v3-assistant-dialog','HeySenly 语音助手');
    runtime.assistantDialog.innerHTML=`<header class="hey-v3-dialog-heading"><strong>HeySenly</strong><div>${settings()}${button(ico('x'),'close-assistant',false,'aria-label="关闭 HeySenly"')}</div></header>${voicePanel(true)}${launcherCards(true)}`;
    runtime.assistantDialog.showModal();sync();
  }
  function closeAssistant() {
    stop('已停止');runtime.assistantDialog?.close();runtime.assistantDialog?.remove();runtime.assistantDialog=null;
    if(runtime.trigger?.isConnected)runtime.trigger.focus();
  }
  function sceneInfo(id,context,values=null) {
    const base=scenes[id];
    if(id==='Y19') {
      const selected=values||sceneDefaults(id,context),period=selected['税务账期'],data=taxPeriods[period],matched=!!data&&selected['税务主体']?.trim()===data.subject;
      const difference=matched?data.groups.reduce((a,b)=>a+b,0)-data.documents.reduce((a,b)=>a+b,0):null;
      const steps=base.steps.map(step=>[...step]);
      steps[0][1]='核对主体 '+selected['税务主体']+' 与所属账期 '+period+'，材料版本随当前范围读取。';
      steps[2][1]=matched?(difference?'五类业务合计 '+sceneMoney(data.groups.reduce((a,b)=>a+b,0))+'，材料汇总 '+sceneMoney(data.documents.reduce((a,b)=>a+b,0))+'。团购结算单02相差 '+sceneMoney(difference)+'，先补齐原凭证再由财务复核。':'本账期五类业务合计 '+sceneMoney(data.groups.reduce((a,b)=>a+b,0))+'，九份凭证材料汇总同为 '+sceneMoney(data.documents.reduce((a,b)=>a+b,0))+'。继续核对来源版本与口径，保留待财务复核状态。'):'当前主体或账期缺少可对应的材料快照，不能形成金额一致结论。请保留待办并补充依据。';
      return {...base,steps};
    }
    if(id!=='Y17')return base;
    const selected=values||{},store=selected['ERP 接收门店']||context.store,quantity=selected['ERP 补货数量']??context.quantity,changed=store!==context.store||Number(quantity)!==Number(context.quantity);
    return {...base,steps:[
      ['核对接收门店',`先确认接收门店为${store||'当前选择门店'}，核对申请人、来源快照和对应业务事项。`,'erp-store'],
      ['核对商品与数量',`核对${context.product||'当前商品'}，草稿申请数量为${quantity??'待确认'}${context.unit||''}。库存依据与区域其他业务分别查看，其他单据不计入本次金额。`,'erp-items'],
      ['检查审批依据',!changed&&context.approvalValid?'检查审批编号与当前申请参数是否对应。审批有效后，也要确认接收门店、商品和数量没有变化。':'当前草稿需要业务复核。核对原请求、参数版本及审批范围；回执未知时先查看原请求处理结果。','erp-approval'],
      ['保存申请草稿','点击保存申请草稿，检查门店、商品、数量与金额，再确认保存。后续提交由对应岗位完成。','erp-save']
    ]};
  }
  const sceneMoney = cents => cents==null?'待确认':'¥'+(Number(cents)/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
  const sceneNumber = value => Number(value).toLocaleString('zh-CN',{maximumFractionDigits:2});
  const sheetRows = () => SAMPLE_STORES.slice(0,8).map((name,i)=>({id:'S'+(i+1),name,orders:1100-i*67,net:(86420-i*3210)*100,refund:(1360+i*85)*100,target:(90000-i*3450)*100,margin:29.6-i*.45,yoy:12.4-i*.7,date:'2026-11-07',source:'POS-1107-'+String(i+1).padStart(3,'0'),issue:i===2?'退货待复核':i===5?'晚到批次':i===7?'目标未达':'已核对'}));
  const videoClips = [
    {id:'entrance',name:'门店外景',file:'01_门店外景_授权版.mp4',start:0,duration:6,caption:'大药业 · 把健康服务带到身边',kind:'视频',color:'green',size:'84.6 MB'},
    {id:'service',name:'服务台接待',file:'02_服务台接待_复核版.mp4',start:6,duration:8,caption:'用心服务每一位顾客',kind:'视频',color:'blue',size:'126.8 MB'},
    {id:'advice',name:'专业咨询',file:'03_专业咨询_授权版.mp4',start:14,duration:7,caption:'专业咨询，认真回应每一个问题',kind:'视频',color:'purple',size:'112.4 MB'},
    {id:'member',name:'会员关怀',file:'04_会员关怀_授权版.mp4',start:21,duration:6,caption:'让每一份关心，都有及时回应',kind:'视频',color:'amber',size:'96.2 MB'},
    {id:'support',name:'便民服务',file:'05_便民服务_复核版.mp4',start:27,duration:5,caption:'便民服务，让日常更安心',kind:'视频',color:'green',size:'78.9 MB'},
    {id:'outro',name:'品牌片尾',file:'06_品牌片尾_v3.png',start:32,duration:4,caption:'广州天河体育西店 · 欢迎到店咨询',kind:'图片',color:'gray',size:'2.6 MB'}
  ];
  const taxPeriods = {
    '2026-10':{subject:'广东运营中心',owner:'林悦',cutoff:'2026-11-05 18:00',version:'FIN-202610-r3',groups:[8942000,2436000,1248000,360000,-140000],documents:[8942000,2436000,1230000,360000,-140000],receipts:[4210000,2842000,1890000,1600000,836000,718000,530000,360000,-140000],documentReceipts:[4210000,2842000,1890000,1600000,836000,718000,512000,360000,-140000]},
    '2026-09':{subject:'广东运营中心',owner:'林悦',cutoff:'2026-10-08 18:00',version:'FIN-202609-r2',groups:[8290000,2214000,958000,410000,-140000],documents:[8290000,2214000,958000,410000,-140000],receipts:[3700000,2850000,1740000,1400000,814000,570000,388000,410000,-140000],documentReceipts:[3700000,2850000,1740000,1400000,814000,570000,388000,410000,-140000]}
  };
  const taxMaterialNames=['账期业务汇总表.xlsx','原业务凭证清单.pdf','差异核查表.xlsx'];
  const taxGroupNames=['门店收款','线上结算','团购业务','服务收入','退货冲减'];
  const taxReceiptNames=['体育西店日结汇总','中山店日结汇总','其余门店归集','线上渠道A结算','线上渠道B结算','团购结算单01','团购结算单02','服务业务汇总','退货冲减凭证'];
  function sceneDefaults(id,context) {
    if(id==='Y16')return {'表格公式':'=SUM(C2:C9)','汇总金额':'601,480.00','日报复核备注':'重点复核退货单与晚到批次，确认后提交运营主管。'};
    if(id==='Y17')return {'ERP 接收门店':context.store,'ERP 补货数量':String(context.quantity),'ERP 申请原因':'补足安全库存，并核对现有批次与在途数量。','ERP 期望到货日':'2026-11-10'};
    if(id==='Y18')return {'视频字幕':'用心服务每一位顾客','选中片段':'service','视频分辨率':'1080p','视频帧率':'25','视频格式':'MP4','视频画幅':'16:9','视频码率':'12 Mbps',...Object.fromEntries(videoClips.map(c=>['字幕:'+c.id,c.caption]))};
    return {'税务主体':'广东运营中心','税务账期':'2026-10',['材料:'+taxMaterialNames[0]]:true,['材料:'+taxMaterialNames[1]]:true,['材料:'+taxMaterialNames[2]]:true,'税务核查意见':'团购结算单02存在180.00元材料差额，待经办岗位补齐原凭证。'};
  }
  function sceneTabs(group,items,current) {return `<div class="hey6-tabs" role="tablist">${items.map(([id,label])=>`<button type="button" role="tab" aria-selected="${id===current}" aria-controls="hey6-${group}-${id}" data-hey6-action="tab" data-group="${group}" data-tab="${id}">${e(label)}</button>`).join('')}</div>`;}
  function scenePanel(group,id,current,body) {return `<section id="hey6-${group}-${id}" data-hey6-panel="${group}" data-tab="${id}" role="tabpanel" ${id===current?'':'hidden'}>${body}</section>`;}
  function sceneBadge(label,tone='neutral') {return `<span class="hey6-badge ${tone}">${e(label)}</span>`;}
  function sceneToolbar(items) {return `<div class="hey6-ribbon">${items.map(([label,action])=>`<button type="button" data-hey6-action="${action}">${e(label)}</button>`).join('')}</div>`;}
  function currentTaxData(c=runtime.case) {const period=c.values['税务账期']||'2026-10',data=taxPeriods[period],matched=!!data&&(c.values['税务主体']||'').trim()===data.subject;return {period,data,matched,total:matched?data.groups.reduce((s,v)=>s+v,0):null,documents:matched?data.documents.reduce((s,v)=>s+v,0):null};}
  function sheetSurface(c) {
    const rows=sheetRows(),total=rows.reduce((s,r)=>s+r.net,0),target=rows.reduce((s,r)=>s+r.target,0),orders=rows.reduce((s,r)=>s+r.orders,0),refund=rows.reduce((s,r)=>s+r.refund,0),current=c.ui.tabs.sheet||'detail';
    const table=`<div id="sheet-data" class="lab-target"><div class="hey6-sheet-caption"><strong>广东运营中心 · 门店经营日报</strong><span>统计日 2026-11-07 · 8家门店 · POS日结快照</span>${sceneBadge('3项需复核','warning')}</div><div class="sheet-scroll"><table class="spreadsheet hey6-sheet-table"><thead><tr><th></th><th>A</th><th>B</th><th>C</th><th>D</th><th>E</th><th>F</th><th>G</th><th>H</th><th>I</th></tr></thead><tbody><tr class="hey6-sheet-column-names"><th>1</th><td>门店</td><td>成交订单</td><td>净销售额</td><td>退货金额</td><td>销售总额</td><td>目标净额</td><td>完成率</td><td>同比</td><td>核查状态</td></tr>${rows.map((r,i)=>`<tr data-hey6-sheet-row="${r.id}" class="${c.ui.sheetRow===r.id?'selected':''}"><th>${i+2}</th><td><button type="button" data-hey6-action="sheet-row" data-record="${r.id}">${e(r.name)}</button></td><td>${sceneNumber(r.orders)}</td><td data-net-cents="${r.net}">${sceneNumber(r.net/100)}</td><td>${sceneNumber(r.refund/100)}</td><td>${sceneNumber((r.net+r.refund)/100)}</td><td>${sceneNumber(r.target/100)}</td><td>${(r.net/r.target*100).toFixed(1)}%</td><td>+${r.yoy.toFixed(1)}%</td><td>${sceneBadge(r.issue,r.issue==='已核对'?'success':'warning')}</td></tr>`).join('')}</tbody></table></div><div class="hey6-sheet-selection" data-hey6-sheet-selection></div></div>`;
    const chart=`<div id="sheet-chart" class="lab-target"><div class="hey6-section-title"><h3>门店净销售额与目标</h3><span>金额单位：元</span></div><div class="sheet-bars hey6-sheet-bars">${rows.map(r=>`<div><span>${e(r.name)}</span><meter min="0" max="90000" value="${r.net/100}"></meter><b>${sceneNumber(r.net/100)}</b><small>目标 ${sceneNumber(r.target/100)}</small></div>`).join('')}</div><div class="hey6-mini-grid">${[['净销售额',sceneMoney(total)],['成交订单',sceneNumber(orders)],['目标完成率',(total/target*100).toFixed(1)+'%'],['退货金额',sceneMoney(refund)]].map(([k,v])=>`<div><small>${k}</small><strong>${v}</strong></div>`).join('')}</div></div>`;
    const issues=`<div class="hey6-section-title"><h3>差异核查</h3><span>只记录问题与责任，不改写原日结</span></div><table class="hey6-table"><thead><tr><th>门店 / 来源</th><th>核查事项</th><th>金额依据</th><th>责任岗位</th><th>处理</th></tr></thead><tbody>${rows.filter(r=>r.issue!=='已核对').map((r,i)=>`<tr><td><strong>${e(r.name)}</strong><small>${r.source}</small></td><td>${e(r.issue)}<small>${['退货明细与当班交接记录待二次核对','该店最后一批日结于22:08归集','按净销售额与当日目标计算差额'][i]}</small></td><td>${sceneMoney(i===0?r.refund:i===1?r.net:r.target-r.net)}</td><td>${['门店值班主管','数据运营岗位','区域运营主管'][i]}</td><td><button type="button" data-hey6-action="sheet-row" data-record="${r.id}" class="text-button">查看门店</button></td></tr>`).join('')}</tbody></table><label class="hey6-field">复核备注<textarea aria-label="日报复核备注" rows="3">${e(c.values['日报复核备注'])}</textarea></label>`;
    return `<div class="wps-ribbon hey6-wps-ribbon"><strong>WPS 表格</strong><span>开始</span><span>插入</span><span>公式</span><span>数据</span><span>审阅</span><button id="sheet-save" class="lab-target" data-lab-task="save">保存</button></div>${sceneToolbar([['门店明细','sheet-detail'],['差异核查','sheet-issues'],['销售图表','sheet-analysis'],['核对公式','sheet-validate']])}<div class="sheet-formula"><span data-hey6-cell-name>C10</span><span>fx</span><input aria-label="表格公式" value="${e(c.values['表格公式'])}"></div><div class="hey6-sheet-panels">${scenePanel('sheet','detail',current,table)}${scenePanel('sheet','issues',current,issues)}${scenePanel('sheet','analysis',current,chart)}</div><div id="sheet-total" class="lab-target"><strong>8家门店合计</strong><input aria-label="汇总金额" value="${e(c.values['汇总金额'])}"><button data-lab-task="sum">计算合计</button><span data-hey6-formula-status>公式范围 C2:C9 · 8个数值</span></div>${sceneTabs('sheet',[['detail','门店明细'],['issues','差异核查'],['analysis','销售图表']],current)}<div class="hey6-app-status"><span>就绪 · 当前工作簿3个工作表</span><span>汇总不含待复核调整 · 100%</span></div>`;
  }
  function erpSurface(c) {
    const context=c.context,record=SenlyBusinessV2.state().cases[context.caseId],request=SenlyDomain.request(record),approval=SenlyDomain.approvalCheck(record),current=c.ui.tabs.erp||'application',stores=[...new Set([context.store,'广州天河体育西店','广州越秀中山店'].filter(Boolean))],related=Object.values(SenlyBusinessV2.state().cases).filter(x=>x.id!==record.id).slice(0,5),changed=Number(c.values['ERP 补货数量'])!==Number(context.quantity)||c.values['ERP 接收门店']!==context.store;
    const status={pending:'待审批',approved:'审批通过',rejected:'已退回',deferred:'暂缓',superseded:'参数已变更',unknown:'回执未知',accepted:'已接收',partial:'部分签收',completed:'已完成'};
    const header=`<div class="hey6-erp-breadcrumb">供应链中心 / 门店补货 / ${e(record.id)}</div><div id="erp-store" class="lab-target"><div class="hey6-section-title"><div><h2>门店补货申请</h2><p>${e(record.id)} · ${e(record.productId)} · 建议 v${record.proposal.version}</p></div>${sceneBadge(status[request?.status]||'待核对',request?.status==='unknown'?'warning':'neutral')}</div><div class="hey6-form-grid"><label class="hey6-field">接收门店<select aria-label="ERP 接收门店">${stores.map(s=>`<option ${s===c.values['ERP 接收门店']?'selected':''}>${e(s)}</option>`).join('')}</select></label><label class="hey6-field">期望到货日<input type="date" aria-label="ERP 期望到货日" value="${e(c.values['ERP 期望到货日'])}" required></label><div class="hey6-readonly"><small>申请人 / 责任人</small><strong>${e(actor())} / ${e(record.owner)}</strong></div><div class="hey6-readonly"><small>来源快照</small><strong>${e(record.sourceVersion)}</strong></div></div></div>`;
    const application=`<div id="erp-items" class="lab-target"><div class="hey6-section-title"><h3>本次申请明细</h3><span>数量与审批参数逐项绑定</span></div><table class="hey6-table"><thead><tr><th>商品 / 批次</th><th>可用 / 安全</th><th>单位</th><th>申请数量</th><th>单价</th><th>本次金额</th></tr></thead><tbody><tr><td><strong>${e(record.product)}</strong><small>${e(record.productId)} · ${e(record.batch)}</small></td><td>${record.available} / ${record.safety}</td><td>${e(context.unit)}</td><td><input aria-label="ERP 补货数量" type="number" min="1" max="999999" step="1" value="${e(c.values['ERP 补货数量'])}" required></td><td>${sceneMoney(Math.round(record.price*100))}</td><td id="erp-draft-amount">${changed||context.amount==null?'待核对':sceneMoney(Math.round(context.amount*100))}</td></tr></tbody></table><label class="hey6-field">申请原因<textarea aria-label="ERP 申请原因" rows="2" required>${e(c.values['ERP 申请原因'])}</textarea></label></div><div class="hey6-mini-grid">${[['账面可用',record.available+' '+record.unit],['安全库存',record.safety+' '+record.unit],['缺口',Math.max(0,record.safety-record.available)+' '+record.unit],['原建议数量',context.quantity+' '+record.unit]].map(([k,v])=>`<div><small>${k}</small><strong>${e(v)}</strong></div>`).join('')}</div><div class="hey6-section-title"><h3>区域待核对业务</h3><span>独立业务对象，不计入本次金额</span></div><table class="hey6-table"><thead><tr><th>业务编号 / 门店</th><th>商品</th><th>问题</th><th>数量</th><th>操作</th></tr></thead><tbody>${related.map(r=>`<tr><td>${e(r.id)}<small>${e(r.store)}</small></td><td>${e(r.product)}</td><td>${e(r.exception)}</td><td>${r.proposal.quantity} ${e(r.unit)}</td><td><a href="#I03?case=${encodeURIComponent(r.id)}">查看业务</a></td></tr>`).join('')}</tbody></table>`;
    const approvals=`<div id="erp-approval" class="lab-target"><div class="hey6-section-title"><h3>审批与参数核查</h3><span>每次提交对应固定参数版本</span></div><p id="erp-approval-status" class="hey6-inline-notice">${changed?'参数已修改，待重新复核':context.approvalValid?'当前参数审批有效':'待业务复核'}</p><table class="hey6-table"><thead><tr><th>检查项</th><th>依据</th><th>结果</th></tr></thead><tbody>${approval.checks.map(([name,ok,evidence])=>`<tr><td>${e(name)}</td><td>${e(evidence)}</td><td>${sceneBadge(ok?'已核对':'待处理',ok?'success':'warning')}</td></tr>`).join('')}</tbody></table><div class="hey6-record-list">${record.approvals.length?record.approvals.map(a=>`<article><strong>${e(a.id)}</strong><span>${e(a.actor||a.reviewer||'复核岗位')} · ${e(a.decision==='approve'?'同意':'需处理')}</span><small>申请 ${e(a.requestId)} · 参数 r${a.requestRevision} · ${e(a.reason||'已留存审批依据')}</small></article>`).join(''):'<article><strong>尚未形成审批记录</strong><span>核对草稿后，在审批中心发起独立复核。</span></article>'}</div><a class="text-button" href="#I06?case=${encodeURIComponent(record.id)}">查看审批业务</a></div>`;
    const receipt=`<div class="hey6-section-title"><h3>原系统请求与回执</h3>${sceneBadge(status[request?.status]||'尚未生成请求',request?.status==='unknown'?'warning':'neutral')}</div><div class="hey6-detail-grid">${[['原请求',request?.id||'尚未生成'],['参数版本',request?'r'+request.revision:'待送审'],['写入次数',request?.writeAttempts||0],['幂等键',request?.idempotencyKey||'提交前生成'],['原系统回执',request?.receipt?.id||'尚未取得'],['回执状态',request?.receipt?.status||'待原系统确认']].map(([k,v])=>`<div><small>${k}</small><strong>${e(v)}</strong></div>`).join('')}</div><p class="hey6-inline-notice">${request?.status==='unknown'?'原请求回执尚未确认。保持原请求编号，先查询处理结果。':request?.receipt?'已收到的回执与原请求保持关联。':'保存草稿不会产生原系统请求或业务回执。'}</p>${request?`<a class="button" href="#I08?case=${encodeURIComponent(record.id)}">查看原请求</a>`:''}<div class="hey6-record-list">${record.events.slice(-6).reverse().map(ev=>`<article><strong>${e(ev.type||ev.title||ev.event||'业务记录')}</strong><span>${e(ev.detail||ev.message||ev.text||'参数与对象记录已留存')}</span><small>${e(ev.at||'')}</small></article>`).join('')}</div>`;
    return `<div class="erp-menu hey6-erp-menu"><strong>ERP · 供应链</strong><span>门店补货</span><span>库存查询</span><span>审批中心</span><span>履约管理</span></div><div class="hey6-erp-layout"><aside class="hey6-app-nav"><strong>工作导航</strong>${[['application','申请明细'],['approval','审批依据'],['receipt','原系统回执']].map(([tab,name])=>`<button type="button" data-hey6-action="tab" data-group="erp" data-tab="${tab}" aria-selected="${tab===current}">${name}</button>`).join('')}<div class="hey6-nav-note"><small>当前业务</small><strong>${e(record.id)}</strong><span>${e(record.store)}</span></div></aside><div class="hey6-erp-main">${header}${sceneTabs('erp',[['application','申请明细'],['approval','审批依据'],['receipt','原系统回执']],current)}${scenePanel('erp','application',current,application)}${scenePanel('erp','approval',current,approvals)}${scenePanel('erp','receipt',current,receipt)}<div id="erp-save" class="lab-target hey6-save-bar"><span>保存后保留待业务复核状态</span><button class="button primary" data-lab-task="save">保存申请草稿</button></div></div></div><div class="hey6-app-status"><span>${e(record.source)} · ${e(record.sourceAt)}</span><span>原始请求和审批记录保留</span></div>`;
  }
  function videoSurface(c) {
    const selected=videoClips.find(v=>v.id===c.values['选中片段'])||videoClips[1];c.ui.videoClip=selected.id;c.values['视频字幕']=c.values['字幕:'+selected.id]??selected.caption;
    return `<div class="video-tools hey6-video-tools"><strong>剪映 · 门店服务介绍</strong><span>媒体</span><span>音频</span><span>文本</span><span>转场</span><span class="hey6-video-autosave">项目草稿 · 00:36</span><button id="video-export" class="lab-target" data-lab-task="export">导出设置</button></div><div class="hey6-video-work"><section id="video-media" class="lab-target"><div class="hey6-section-title"><h3>项目素材</h3><span>8项</span></div><div class="hey6-media-grid">${videoClips.map(v=>`<button type="button" class="media-tile hey6-media-tile ${v.id===selected.id?'selected':''}" data-hey6-action="clip" data-record="${v.id}"><span class="hey6-media-thumb ${v.color}">${v.kind==='图片'?'<img src="assets/master/ip-welcome.png" class="hey6-asset-png" alt="品牌片尾素材">':ico('monitor')}<small>${v.kind==='图片'?'PNG':'00:'+String(v.duration).padStart(2,'0')}</small></span><strong>${e(v.name)}</strong><small>${e(v.file)}</small></button>`).join('')}<div class="hey6-audio-asset">${ico('volume-2')}<span>轻快日常_已授权.wav<small>00:36 · 48 kHz · 立体声</small></span></div><div class="hey6-audio-asset">${ico('file-text')}<span>门店服务_审校字幕.srt<small>6段 · 中文 · v2</small></span></div></div></section><section class="video-preview hey6-video-preview"><div class="hey6-preview-head"><strong>播放器</strong><span>适应 · <span data-hey6-ratio>16:9</span></span></div><div class="video-title-card hey6-video-frame"><img src="assets/master/ip-welcome.png" alt="Senly 门店服务片尾形象"><div class="hey6-frame-copy"><small data-hey6-frame-scene>${e(selected.name)}</small><strong>${e(c.values['视频字幕'])}</strong><span>大药业 · 门店服务</span></div><div class="hey6-video-safearea" aria-hidden="true"><span>字幕安全区</span></div></div><div class="hey6-preview-transport"><button type="button" data-hey6-action="previous-clip" aria-label="上一个片段">${ico('arrow-up')}</button><span data-hey6-timecode>00:${String(selected.start).padStart(2,'0')} / 00:36</span><button type="button" data-hey6-action="next-clip" aria-label="下一个片段">${ico('arrow-up')}</button></div><input type="range" min="0" max="35.9" step="0.1" value="${selected.start}" aria-label="视频播放位置"><div class="hey6-preview-note"><span data-hey6-selected-file>${e(selected.file)}</span>${sceneBadge('素材已登记','success')}</div></section><aside class="hey6-video-inspector"><h3>片段属性</h3><div class="hey6-detail-grid" data-hey6-clip-properties></div><div id="video-caption" class="lab-target"><label class="hey6-field">字幕内容<input aria-label="视频字幕" value="${e(c.values['视频字幕'])}" maxlength="100"></label><div class="hey6-style-chips"><span>思源黑体</span><span>描边 2px</span><span>底部居中</span></div></div><details class="hey6-export-settings" open><summary>导出配置</summary>${[['视频分辨率','分辨率',['720p','1080p','4K']],['视频帧率','帧率',['25','30','60']],['视频格式','格式',['MP4','MOV']],['视频画幅','画幅',['16:9','9:16','1:1']],['视频码率','码率',['8 Mbps','12 Mbps','20 Mbps']]].map(([key,label,options])=>`<label class="hey6-field">${label}<select aria-label="${key}">${options.map(o=>`<option ${o===c.values[key]?'selected':''}>${o}</option>`).join('')}</select></label>`).join('')}</details></aside></div><div id="video-timeline" class="lab-target hey6-timeline"><div class="hey6-timeline-toolbar"><strong>时间线</strong><span>主轨吸附 · 自动衔接</span><span>总时长 00:36</span></div><div class="hey6-timeline-ruler"><span>00:00</span><span>00:06</span><span>00:12</span><span>00:18</span><span>00:24</span><span>00:30</span><span>00:36</span></div><div class="hey6-track-row"><small>视频 V1</small><div class="hey6-track-clips">${videoClips.map(v=>`<button type="button" data-hey6-action="clip" data-record="${v.id}" style="--clip-span:${v.duration}" class="hey6-clip ${v.color} ${v.id===selected.id?'selected':''}"><strong>${e(v.name)}</strong><span>${v.duration}s</span></button>`).join('')}</div></div><div class="hey6-track-row"><small>音频 A1</small><div class="audio-track hey6-audio-track"><span>轻快日常_已授权.wav</span><span>−18 LUFS · 淡入0.8s / 淡出1.2s</span></div></div><div class="hey6-track-row"><small>字幕 T1</small><div class="subtitle-track hey6-subtitle-track">${videoClips.map(v=>`<button type="button" data-hey6-action="clip" data-record="${v.id}" data-hey6-cue="${v.id}" style="--clip-span:${v.duration}">${e(c.values['字幕:'+v.id]??v.caption)}</button>`).join('')}</div></div><div class="hey6-timeline-playhead" data-hey6-playhead style="left:calc(69px + (100% - 81px) * ${selected.start/36})"><span></span></div></div><div class="hey6-app-status hey6-video-status"><span data-hey6-export-summary>1080p · 25 fps · MP4 · 16:9</span><span>6个片段 · 1条音轨 · 6条字幕</span></div>`;
  }
  function taxDataMarkup(c) {
    const {period,data,matched,total,documents}=currentTaxData(c),prefix=period.replace('-',''),issue=matched?total-documents:null;
    const totals=`<div class="hey6-mini-grid">${[['账期业务金额',sceneMoney(total)],['材料汇总金额',sceneMoney(documents)],['待核对差额',sceneMoney(issue)],['核查责任人',data?.owner||'待指定']].map(([k,v])=>`<div><small>${k}</small><strong>${e(v)}</strong></div>`).join('')}</div>`;
    const unavailable=!data?'当前账期尚未登记材料快照。':!matched?'当前主体与材料所属主体不一致，请先核对。':null;
    const table=matched?`<table class="hey6-table"><thead><tr><th>业务分类 / 来源</th><th>账面金额</th><th>材料金额</th><th>差额</th><th>核查状态</th></tr></thead><tbody>${data.groups.map((amount,i)=>`<tr><td><strong>${taxGroupNames[i]}</strong><small>FIN-${prefix}-${i+1} · r${period==='2026-10'?3:2}</small></td><td>${sceneMoney(amount)}</td><td>${sceneMoney(data.documents[i])}</td><td>${sceneMoney(amount-data.documents[i])}</td><td>${sceneBadge(amount===data.documents[i]?'金额一致':'待补凭证',amount===data.documents[i]?'success':'warning')}</td></tr>`).join('')}</tbody></table>`:`<div class="hey6-empty"><strong>${e(unavailable)}</strong><p>可保留核查草稿，待责任岗位补充该主体和账期的依据。</p></div>`;
    const receipts=matched?`<table class="hey6-table hey6-receipt-table"><thead><tr><th>凭证编号 / 业务</th><th>账面金额</th><th>材料金额</th><th>状态</th></tr></thead><tbody>${data.receipts.map((amount,i)=>`<tr><td><button type="button" data-hey6-action="tax-receipt" data-record="${i}">PZ-${prefix}-${String(i+1).padStart(3,'0')}</button><small>${taxReceiptNames[i]}</small></td><td>${sceneMoney(amount)}</td><td>${sceneMoney(data.documentReceipts[i])}</td><td>${sceneBadge(amount===data.documentReceipts[i]?'已对应':'待补充',amount===data.documentReceipts[i]?'success':'warning')}</td></tr>`).join('')}</tbody></table><div data-hey6-receipt-detail class="hey6-receipt-detail">点击凭证编号，查看其版本、金额和关联材料。</div>`:`<div class="hey6-empty">${e(unavailable)}</div>`;
    const differences=matched?`<div class="hey6-record-list"><article><strong>${issue?'团购结算单02 · 材料金额差异':'金额核对完成 · 未发现账面差额'}</strong><span>${issue?'账面 '+sceneMoney(data.receipts[6])+'，材料 '+sceneMoney(data.documentReceipts[6])+'，差额 '+sceneMoney(issue)+'。':'5类业务、9份凭证的材料金额与账面一致。'}</span><small>${issue?'责任岗位：团购业务经办；补充原凭证后，由财务重新核对。':'仍须完成来源和口径复核，再形成核查结论。'}</small></article><article><strong>版本与账期一致性</strong><span>${e(data.version)} · 截止 ${e(data.cutoff)}</span><small>修改主体或账期后，按新范围重新读取登记材料。</small></article></div>`:`<div class="hey6-empty">${e(unavailable)}</div>`;
    return {totals,table,receipts,differences,period,matched,version:matched?data.version:'尚无对应材料快照',materialCaption:matched?'已登记版本':'待补充当前范围材料'};
  }
  function taxSurface(c) {
    const m=taxDataMarkup(c),current=c.ui.tabs.tax||'overview';if(!m.matched)taxMaterialNames.forEach(name=>c.values['材料:'+name]=false);
    return `<div class="browser-address">${ico('lock-keyhole')}集团财务工作台 / 账期材料核对</div><div class="tax-header hey6-tax-header"><strong>税务业务工作台</strong><span>材料核对 · 林悦</span>${sceneBadge('待财务复核','warning')}</div><div class="hey6-tax-layout"><aside class="hey6-app-nav"><strong>财务工作</strong>${[['overview','材料总览'],['receipts','凭证核查'],['differences','差异处理']].map(([tab,name])=>`<button type="button" data-hey6-action="tab" data-group="tax" data-tab="${tab}" aria-selected="${tab===current}">${name}</button>`).join('')}<div class="hey6-nav-note"><small>工作范围</small><strong data-hey6-tax-period>${e(m.period)}</strong><span>资料核对与草稿</span></div></aside><div class="hey6-tax-main"><div id="tax-period" class="lab-target"><div class="hey6-section-title"><div><h2>账期材料核对</h2><p data-hey6-tax-version>${e(m.version)}</p></div><span>核查单 TX-2026-OPS</span></div><div class="hey6-form-grid"><label class="hey6-field">主体<input aria-label="税务主体" value="${e(c.values['税务主体'])}" required></label><label class="hey6-field">所属账期<input type="month" aria-label="税务账期" value="${e(c.values['税务账期'])}" required></label></div></div>${sceneTabs('tax',[['overview','材料总览'],['receipts','凭证核查'],['differences','差异处理']],current)}${scenePanel('tax','overview',current,`<div id="tax-documents" class="lab-target"><div class="hey6-section-title"><h3>材料包</h3><span data-hey6-material-count>${m.matched?'3类材料 · 9份凭证':'3类待补充材料'}</span></div>${taxMaterialNames.map((name,i)=>`<label class="tax-document"><input type="checkbox" aria-label="材料:${e(name)}" ${c.values['材料:'+name]?'checked':''} ${m.matched?'':'disabled'}><span><strong>${e(name)}</strong><small data-hey6-material-version>${e(m.period)} · ${e(m.materialCaption)} · ${m.matched?['5类业务','9份凭证','2项核查事项'][i]:'待补充'}</small></span>${sceneBadge(['业务归集','凭证索引','差异事项'][i])}</label>`).join('')}</div><div id="tax-values" class="lab-target" data-hey6-tax-values>${m.totals}${m.table}</div>`)}${scenePanel('tax','receipts',current,`<div class="hey6-section-title"><h3>业务凭证与材料对应</h3><span>金额单位：元</span></div><div data-hey6-tax-receipts>${m.receipts}</div>`)}${scenePanel('tax','differences',current,`<div class="hey6-section-title"><h3>差异与责任事项</h3><span>保留原记录，补充核查依据</span></div><div data-hey6-tax-differences>${m.differences}</div>`)}<label class="hey6-field">核查意见<textarea aria-label="税务核查意见" rows="2">${e(c.values['税务核查意见'])}</textarea></label><div id="tax-save" class="lab-target hey6-save-bar"><span>核查记录保存后进入财务复核</span><button class="button primary" data-lab-task="save">保存核查记录</button></div></div></div><div class="hey6-app-status"><span>依据已登记的材料版本核对</span><span>原始金额和业务凭证保留</span></div>`;
  }
  function sceneSurface(c) {return c.id==='Y16'?sheetSurface(c):c.id==='Y17'?erpSurface(c):c.id==='Y18'?videoSurface(c):taxSurface(c);}
  function setSceneTab(group,tab) {
    const c=runtime.case,d=runtime.caseDialog;if(!c||!d)return;
    const panel=d.querySelector(`[data-hey6-panel="${group}"][data-tab="${tab}"]`);if(!panel)return;
    c.ui.tabs[group]=tab;d.querySelectorAll(`[data-hey6-panel="${group}"]`).forEach(n=>n.hidden=n!==panel);
    d.querySelectorAll(`[data-hey6-action="tab"][data-group="${group}"]`).forEach(n=>n.setAttribute('aria-selected',String(n.dataset.tab===tab)));
    updateHighlight();
  }
  function updateSheetSelection(id) {
    const c=runtime.case,d=runtime.caseDialog,row=sheetRows().find(r=>r.id===id);if(!c||!row)return;c.ui.sheetRow=id;
    d.querySelectorAll('[data-hey6-sheet-row]').forEach(n=>n.classList.toggle('selected',n.dataset.hey6SheetRow===id));
    const node=d.querySelector('[data-hey6-sheet-selection]');if(node)node.innerHTML=`<strong>${e(row.name)}</strong><span>${e(row.source)} · 日结 v1</span><span>净额 ${sceneMoney(row.net)} / 目标 ${sceneMoney(row.target)}</span><span>毛利率 ${row.margin.toFixed(2)}% · ${e(row.issue)}</span>`;
  }
  function updateVideoSelection(id) {
    const c=runtime.case,d=runtime.caseDialog,clip=videoClips.find(v=>v.id===id);if(!c||!clip)return;c.ui.videoClip=id;c.values['选中片段']=id;
    c.values['视频字幕']=c.values['字幕:'+id]??clip.caption;d.querySelector('[aria-label="视频字幕"]').value=c.values['视频字幕'];
    d.querySelector('.video-title-card strong').textContent=c.values['视频字幕'];d.querySelector('[data-hey6-frame-scene]').textContent=clip.name;d.querySelector('[data-hey6-selected-file]').textContent=clip.file;
    d.querySelectorAll('[data-hey6-action="clip"]').forEach(n=>n.classList.toggle('selected',n.dataset.record===id));
    d.querySelector('[data-hey6-clip-properties]').innerHTML=[['素材',clip.name],['起点','00:'+String(clip.start).padStart(2,'0')],['时长',clip.duration+'秒'],['素材大小',clip.size]].map(([k,v])=>`<div><small>${k}</small><strong>${e(v)}</strong></div>`).join('');
    d.querySelector('[aria-label="视频播放位置"]').value=clip.start;updateVideoPosition(clip.start);updateVideoExport();
  }
  function updateVideoPosition(value) {const d=runtime.caseDialog,position=Math.max(0,Math.min(35.9,Number(value)||0));d.querySelector('[data-hey6-timecode]').textContent='00:'+String(Math.floor(position)).padStart(2,'0')+' / 00:36';d.querySelector('[data-hey6-playhead]').style.left='calc(69px + (100% - 81px) * '+(position/36)+')';}
  function updateVideoExport() {
    const c=runtime.case,d=runtime.caseDialog;if(!c||c.id!=='Y18')return;const label=[c.values['视频分辨率'],c.values['视频帧率']+' fps',c.values['视频格式'],c.values['视频画幅']].join(' · ');d.querySelector('[data-hey6-export-summary]').textContent=label;d.querySelector('[data-hey6-ratio]').textContent=c.values['视频画幅'];d.querySelector('.hey6-video-frame').dataset.ratio=c.values['视频画幅'];
  }
  function updateTaxData() {
    const c=runtime.case,d=runtime.caseDialog;if(!c||c.id!=='Y19')return;const m=taxDataMarkup(c);
    d.querySelector('[data-hey6-tax-values]').innerHTML=m.totals+m.table;d.querySelector('[data-hey6-tax-receipts]').innerHTML=m.receipts;d.querySelector('[data-hey6-tax-differences]').innerHTML=m.differences;d.querySelector('[data-hey6-tax-period]').textContent=m.period;d.querySelector('[data-hey6-tax-version]').textContent=m.version;d.querySelectorAll('[data-hey6-material-version]').forEach((n,i)=>n.textContent=m.period+' · '+m.materialCaption+' · '+(m.matched?['5类业务','9份凭证','2项核查事项'][i]:'待补充'));
    d.querySelector('[data-hey6-material-count]').textContent=m.matched?'3类材料 · 9份凭证':'3类待补充材料';
    d.querySelectorAll('.tax-document input').forEach(n=>{n.disabled=!m.matched;if(!m.matched){n.checked=false;c.values[n.getAttribute('aria-label')]=false;}});
    const defaultNotes=['团购结算单02存在180.00元材料差额，待经办岗位补齐原凭证。','9份凭证与账面金额一致，待财务复核来源与口径。','当前主体或账期缺少对应材料，请补充核查依据。'];
    if(defaultNotes.includes(c.values['税务核查意见'])){c.values['税务核查意见']=!m.matched?defaultNotes[2]:m.period==='2026-10'?defaultNotes[0]:defaultNotes[1];d.querySelector('[aria-label="税务核查意见"]').value=c.values['税务核查意见'];}
    c.info=sceneInfo(c.id,c.context,c.values);updateCase();
  }
  function invalidateSceneConfirmation() {const c=runtime.case;if(c?.pending){c.pending=null;c.notice='内容已修改，请重新核对后保存。';updateConfirmation();runtime.caseDialog.querySelector('[data-hey-case-status]').textContent=c.notice;}}
  function sceneAction(node) {
    const c=runtime.case,d=runtime.caseDialog;if(!c)return;const action=node.dataset.hey6Action;
    if(action==='tab'){setSceneTab(node.dataset.group,node.dataset.tab);return;}
    if(action==='sheet-detail'||action==='sheet-issues'||action==='sheet-analysis'){setSceneTab('sheet',action.replace('sheet-',''));return;}
    if(action==='sheet-row'){setSceneTab('sheet','detail');updateSheetSelection(node.dataset.record);return;}
    if(action==='sheet-validate'){const formula=d.querySelector('[aria-label="表格公式"]').value.replace(/\s/g,'').toUpperCase();c.notice=formula==='=SUM(C2:C9)'?'公式有效，范围覆盖8家门店的净销售额。':'请使用 =SUM(C2:C9) 汇总8家门店净销售额。';d.querySelector('[data-hey6-formula-status]').textContent=c.notice;updateCase();return;}
    if(action==='clip'||action==='previous-clip'||action==='next-clip'){
      const index=videoClips.findIndex(v=>v.id===c.ui.videoClip),id=action==='clip'?node.dataset.record:videoClips[Math.max(0,Math.min(videoClips.length-1,index+(action==='next-clip'?1:-1)))].id;invalidateSceneConfirmation();updateVideoSelection(id);return;
    }
    if(action==='tax-receipt'){
      const {period,data,matched}=currentTaxData(c),i=Number(node.dataset.record);if(!matched||!Number.isInteger(i)||i<0||i>=data.receipts.length)return;
      d.querySelector('[data-hey6-receipt-detail]').innerHTML=`<strong>PZ-${period.replace('-','')}-${String(i+1).padStart(3,'0')} · ${taxReceiptNames[i]}</strong><span>账面 ${sceneMoney(data.receipts[i])} / 材料 ${sceneMoney(data.documentReceipts[i])} / 差额 ${sceneMoney(data.receipts[i]-data.documentReceipts[i])}</span><small>材料版本 ${e(data.version)} · 原业务凭证清单.pdf · 第${i+1}项</small>`;
    }
  }

  function openCase(id,options={}) {
    if(!scenes[id])return;
    const returnToAssistant=runtime.returnToAssistant||!!runtime.assistantDialog?.open;
    closeCase(false);stop('随时可以开始');
    if(runtime.assistantDialog?.open)runtime.assistantDialog.close();
    runtime.returnToAssistant=returnToAssistant;runtime.actor=actor();runtime.page=typeof active!=='undefined'?active.screen_id:(runtime.page||'Y01');
    const context=id==='Y17'?clone(SenlyDesktopV2.businessContext()):{};
    const prior=storage().session.drafts[id];
    // A changed business object must not inherit another object's editable ERP fields.
    const compatible=prior&&prior.actor===actor()&&(id!=='Y17'||(prior.context?.caseId===context.caseId&&prior.context?.revision===context.revision));
    const values={...sceneDefaults(id,context),...(compatible?clone(prior.values):{})};
    const resume=options.resume,canResume=resume&&resume.id===id&&resume.actor===actor()&&(id!=='Y17'||JSON.stringify(resume.context)===JSON.stringify(context));
    if(canResume){runtime.case=clone(resume);runtime.case.playing=false;if(resume.playing)runtime.case.notice='讲解已暂停，可从当前步骤继续。';runtime.case.info=sceneInfo(id,context,runtime.case.values);}
    else {
      if(resume){const priorRecord=saved.heyV3?.sessions?.[resume.actor]?.records?.find(record=>record.id===resume.activityId);if(priorRecord&&!priorRecord.endedAt){priorRecord.status='已结束';priorRecord.endedAt=activityTime();activityEvent('closed','业务上下文已变化',{outcome:priorRecord.outcome},priorRecord);}}
      runtime.case={id,step:0,values,context,actor:actor(),pending:null,playing:false,complete:false,ui:{tabs:{sheet:'detail',erp:'application',tax:'overview'},sheetRow:'S1'},lastRevealedStep:-1,recordedStep:-1,notice:'可以直接操作框选区域，或播放完整讲解。',info:sceneInfo(id,context,values)};
      const suppliedQuestion=typeof options.question==='string'?options.question.trim():'';
      startActivity(runtime.case,suppliedQuestion||initialQuestion(id,context),suppliedQuestion?'user-input':'scene-entry',options.source||(suppliedQuestion?'text':'scene-entry'));
    }
    runtime.caseDialog=dialogNode('hey-v3-case-dialog',scenes[id].app+' · '+scenes[id].title);
    runtime.caseDialog.dataset.heyScene=id;
    runtime.caseDialog.innerHTML=`
      <header class="hey-v3-dialog-heading"><div><span class="hey-v3-app-pill hey7-pill-${scenes[id].theme}">${e(scenes[id].app)}</span><h2>${e(scenes[id].title)}</h2></div><div>${button(ico('rotate-ccw')+'重播','replay')}${button(ico('x'),'close-case',false,'aria-label="关闭场景"')}</div></header>
      <div class="hey-v3-case-body">
        <div class="hey-v3-case-window hey7-window-${scenes[id].theme}">
          <section class="simulated-app hey7-app-${scenes[id].theme} ${id==='Y18'?'video-app':''}" data-hey-case-surface data-hey7-app="${scenes[id].theme}">
            ${windowChrome(runtime.case)}${sceneSurface(runtime.case)}
            <div class="hey-v3-target-ring" aria-hidden="true" hidden><span class="hey7-step-badge">1</span><div class="hey7-ip-cursor" data-hey7-ip-cursor><span class="hey7-cursor-tip"></span><img src="${asset('assets/master/ip-head.png')}" alt="" draggable="false"><small>Senly</small></div></div>
          </section>
        </div>
        <aside class="hey-v3-guide" aria-label="HeySenly 提问与指导">
          <div class="hey-v3-guide-brand"><img src="${asset('assets/master/ip-head.png')}" alt=""><div><strong>HeySenly</strong><span>当前窗口 · ${e(scenes[id].app)}</span></div><span class="hey7-connected-dot" aria-label="已选择当前窗口"></span></div>
          ${questionPanel(runtime.case)}
          <div class="hey-v3-step-meter" aria-label="讲解进度"></div><div class="hey-v3-guide-copy" aria-live="polite"></div>
          <div class="hey-v3-guide-primary">${button(ico('play')+'<span data-hey-play-label>播放完整讲解</span>','play-all',true)}${button(ico('square')+'停止','stop-case',false,'data-hey-case-stop hidden')}</div>
          <div class="hey-v3-step-actions">${button('← 上一步','previous')}${button('下一步 →','next')}</div>
          <p class="hey-v3-case-status" data-hey-case-status role="status"></p><div class="hey-v3-write-confirm" data-hey-confirm hidden></div>
          <details class="hey-v3-transcript hey-v3-case-input" open><summary>继续提问</summary><form data-studio-form data-hey-text-form><label><textarea name="message" rows="2" aria-label="输入工作目标" placeholder="${e({Y16:'例如：这笔退货为什么要单独复核？',Y17:'例如：原请求还没有回执，接下来怎么办？',Y18:'例如：怎样修改当前片段的字幕？',Y19:'例如：这笔差额对应哪份凭证？'}[id])}" required></textarea></label><button class="button primary" type="submit" aria-label="发送文字">${ico('arrow-up')}</button></form></details>
          <details class="hey-v3-case-script"><summary>查看完整讲解</summary><ol>${runtime.case.info.steps.map(step=>`<li><strong>${e(step[0])}</strong><p>${e(step[1])}</p></li>`).join('')}</ol></details>
        </aside>
      </div>
      <footer class="hey-v3-case-footer"><span data-hey-case-footer-note>${e(runtime.case.info.purpose)}</span>${button(ico('mic')+'<span data-hey-mic-label>开始说话</span>','mic',false,'aria-label="开始说话"')}</footer>`;
    const surface=runtime.caseDialog.querySelector('[data-hey-case-surface]');
    surface.querySelectorAll('input,select,textarea').forEach((node,index)=>{const key=fieldKey(node,index);if(Object.hasOwn(runtime.case.values,key)){if(node.type==='checkbox')node.checked=runtime.case.values[key];else node.value=runtime.case.values[key];}});
    if(id==='Y16')updateSheetSelection(runtime.case.ui.sheetRow||'S1');
    if(id==='Y18')updateVideoSelection(runtime.case.values['选中片段']);
    runtime.caseDialog.showModal();
    runtime.resize=new ResizeObserver(updateHighlight);runtime.resize.observe(surface);
    runtime.caseDialog.addEventListener('scroll',updateHighlight,true);window.addEventListener('resize',updateHighlight);
    updateCase();sync();
  }
  function fieldKey(node,index) {return node.getAttribute('aria-label')||(node.type==='checkbox'?node.parentElement.textContent.trim():'field-'+index);}
  function captureCaseInput(node) {
    const c=runtime.case;if(!c||!node.closest('[data-hey-case-surface]'))return;
    const fields=[...runtime.caseDialog.querySelectorAll('[data-hey-case-surface] input,[data-hey-case-surface] select,[data-hey-case-surface] textarea')];
    c.values[fieldKey(node,fields.indexOf(node))]=node.type==='checkbox'?node.checked:node.value;
    if(c.pending){c.pending=null;c.notice='参数已修改，请重新核对后保存。';const status=runtime.caseDialog.querySelector('[data-hey-case-status]');if(status)status.textContent=c.notice;}
    if(c.id==='Y17') {
      const changed=Number(c.values['ERP 补货数量']??c.context.quantity)!==Number(c.context.quantity)||(c.values['ERP 接收门店']||c.context.store)!==c.context.store;
      runtime.caseDialog.querySelector('#erp-draft-amount').textContent=changed||c.context.amount==null?'待核对':'¥'+Number(c.context.amount).toFixed(2);
      runtime.caseDialog.querySelector('#erp-approval-status').textContent=changed?'参数已修改，待重新复核':c.context.approvalValid?'当前参数审批有效':'待业务复核';
    }
    if(c.id==='Y17'){c.info=sceneInfo(c.id,c.context,c.values);updateCase();}
    if(c.id==='Y18') {
      const key=node.getAttribute('aria-label');
      if(key==='视频字幕'){c.values['字幕:'+c.ui.videoClip]=node.value;runtime.caseDialog.querySelector('[data-hey6-cue="'+c.ui.videoClip+'"]').textContent=node.value;runtime.caseDialog.querySelector('.video-title-card strong').textContent=node.value;}
      else if(key==='视频播放位置'){const position=Number(node.value),clip=videoClips.find(v=>position>=v.start&&position<v.start+v.duration);if(clip&&clip.id!==c.ui.videoClip)updateVideoSelection(clip.id);node.value=position;updateVideoPosition(position);}
      else updateVideoExport();
    }
    if(c.id==='Y19'&&['税务主体','税务账期'].includes(node.getAttribute('aria-label')))updateTaxData();
    updateConfirmation();
  }
  function updateHighlight() {
    const c=runtime.case,d=runtime.caseDialog;if(!c||!d?.open)return;
    const surface=d.querySelector('[data-hey-case-surface]'),target=surface.querySelector('#'+c.info.steps[c.step][2]),ring=surface.querySelector('.hey-v3-target-ring');
    const noteId='hey7-explanation-'+c.id;
    surface.querySelectorAll('.hey-v3-current-target').forEach(node=>{node.classList.remove('hey-v3-current-target');const refs=(node.getAttribute('aria-describedby')||'').split(' ').filter(ref=>ref&&ref!==noteId);if(refs.length)node.setAttribute('aria-describedby',refs.join(' '));else node.removeAttribute('aria-describedby');});
    surface.querySelectorAll('.hey7-guided-region').forEach(node=>node.classList.remove('hey7-guided-region'));
    let note=surface.querySelector('[data-hey7-inline-explanation]');
    if(!target||target.closest('[hidden]')){ring.hidden=true;if(note)note.hidden=true;return;}
    target.classList.add('hey-v3-current-target');
    // A toolbar action uses its toolbar as the frame; controls remain in normal flow.
    const frame=target.matches('button,input,select,textarea')?(target.closest('.hey6-wps-ribbon,.hey6-video-tools')||target.parentElement):target;
    frame.classList.add('hey7-guided-region');
    if(!note){note=document.createElement('aside');note.id=noteId;note.className='hey7-inline-explanation';note.dataset.hey7InlineExplanation='';note.setAttribute('role','note');}
    const step=c.info.steps[c.step],markup=`<header><span>Senly 正在指引 · ${c.step+1} / ${c.info.steps.length}</span><strong>${e(step[0])}</strong></header><p>${e(step[1])}</p>`;
    note.hidden=false;note.dataset.targetId=target.id;
    if(note.innerHTML!==markup)note.innerHTML=markup;
    if(target.matches('button,input,select,textarea')){if(note.parentElement!==frame)frame.append(note);}
    else if(note.parentElement!==frame||frame.firstElementChild!==note)frame.prepend(note);
    target.setAttribute('aria-describedby',[(target.getAttribute('aria-describedby')||''),noteId].filter(Boolean).join(' '));
    const r=frame.getBoundingClientRect(),p=surface.getBoundingClientRect(),n=note.getBoundingClientRect();
    ring.hidden=false;ring.dataset.targetId=target.id;ring.dataset.frameMode=frame===target?'region':'toolbar';
    ring.style.left=Math.max(3,r.left-p.left-3)+'px';ring.style.top=Math.max(3,r.top-p.top-3)+'px';ring.style.width=Math.max(20,r.width+6)+'px';ring.style.height=Math.max(20,r.height+6)+'px';ring.querySelector('.hey7-step-badge').textContent=String(c.step+1);ring.querySelector('.hey7-step-badge').style.left=r.left-p.left<12?'4px':'-10px';ring.querySelector('.hey7-step-badge').style.top=r.top-p.top<12?'4px':'-11px';
    const cursor=ring.querySelector('[data-hey7-ip-cursor]');cursor.style.left=Math.max(8,r.width-55)+'px';cursor.style.top=Math.max(7,n.top-r.top+8)+'px';cursor.dataset.targetId=target.id;
  }
  function updateCase() {
    const c=runtime.case,d=runtime.caseDialog;if(!c||!d)return;
    const step=c.info.steps[c.step];
    if(c.lastRevealedStep!==c.step){c.lastRevealedStep=c.step;const target=d.querySelector('#'+step[2]),panel=target?.closest('[data-hey6-panel]');if(panel)setSceneTab(panel.dataset.hey6Panel,panel.dataset.tab);}
    const script=d.querySelector('.hey-v3-case-script ol');if(script)script.innerHTML=c.info.steps.map(item=>`<li><strong>${e(item[0])}</strong><p>${e(item[1])}</p></li>`).join('');
    d.querySelector('.hey-v3-guide-copy').innerHTML=`<span class="hey-v3-step-caption">${c.complete?'讲解结束':`第 ${c.step+1} 步 · 共 ${c.info.steps.length} 步`}</span><h3>${e(step[0])}</h3><p>${e(step[1])}</p>`;
    d.querySelector('.hey-v3-step-meter').innerHTML=c.info.steps.map((_,i)=>`<span class="${i<=c.step?'active':''}"></span>`).join('');
    d.querySelector('[data-hey-play-label]').textContent=c.playing?'重新开始讲解':c.complete?'再听一遍':'播放完整讲解';
    d.querySelector('[data-hey-case-stop]').hidden=!c.playing&&!runtime.speech&&!runtime.mic;
    d.querySelector('[data-hey-v3="previous"]').disabled=c.step===0;
    d.querySelector('[data-hey-v3="next"]').disabled=c.step===c.info.steps.length-1;
    d.querySelector('[data-hey-case-status]').textContent=c.notice;
    recordStep();updateQuestionPanel();updateConfirmation();updateHighlight();
  }
  function updateQuestionPanel() {
    const c=runtime.case,d=runtime.caseDialog;if(!c||!d)return;
    const thread=d.querySelector('[data-hey7-thread]');
    if(thread){const html=c.thread.slice(-4).map(message=>`<div class="hey7-thread-message ${message.role}"><strong>${message.role==='user'?'你':'Senly'}</strong><p>${e(message.text)}</p></div>`).join('');if(thread.innerHTML!==html){thread.innerHTML=html;thread.scrollTop=thread.scrollHeight;}thread.hidden=!c.thread.length;}
    const context=d.querySelector('[data-hey7-question-context]');if(context&&c.id==='Y19')context.textContent=c.values['税务主体']+' · '+c.values['税务账期'];
  }
  function advance(delta) {
    const c=runtime.case;if(!c)return;
    stopSpeech();c.playing=false;c.complete=false;c.step=Math.max(0,Math.min(c.info.steps.length-1,c.step+delta));c.notice='可朗读完整讲解，也可直接操作高亮区域。';updateCase();
    runtime.caseDialog?.querySelector('#'+c.info.steps[c.step][2])?.scrollIntoView({block:'nearest',behavior:'smooth'});
  }
  function beginUsage(mode) {
    if(typeof SenlyDesktopV2==='undefined')return null;const s=SenlyDesktopV2.state();return {id:SenlyDesktopV2.id('VOICE'),taskId:s.task.id,employeeId:s.task.employeeId,mode,startedAt:Date.now()};
  }
  function finishUsage(kind,reason) {const session=runtime[kind];runtime[kind]=null;if(session&&typeof SenlyDesktopV2!=='undefined')SenlyDesktopV2.recordVoiceSession(session,reason);}
  function stopSpeech() {
    runtime.generation++;clearTimeout(runtime.timer);runtime.timer=null;runtime.speech=false;finishUsage('speechSession','朗读停止');
    if(window.speechSynthesis){try{window.speechSynthesis.cancel();}catch(_) {}}
  }
  function speak(text,onEnd,onError) {
    const generation=runtime.generation;
    if(!window.speechSynthesis||!window.SpeechSynthesisUtterance){onError?.('语音播放暂不可用，可以继续查看文字稿。');return false;}
    try {
      const utterance=new window.SpeechSynthesisUtterance(text);utterance.lang='zh-CN';utterance.rate=Number(storage().settings.rate)||1;
      const voice=window.speechSynthesis.getVoices?.().find(v=>/^zh(?:-|_)/i.test(v.lang));if(voice)utterance.voice=voice;
      runtime.speech=true;runtime.status='Senly 正在说话';sync();utterance.onstart=()=>{if(generation===runtime.generation)runtime.speechSession=beginUsage('tts');};
      utterance.onend=()=>{if(generation!==runtime.generation)return;runtime.speech=false;finishUsage('speechSession','朗读完成');onEnd?.();sync();};
      utterance.onerror=()=>{if(generation!==runtime.generation)return;runtime.speech=false;finishUsage('speechSession','朗读中断');onError?.('朗读暂时不可用，可以继续查看文字稿。');sync();};
      window.speechSynthesis.speak(utterance);return true;
    } catch(_) {runtime.speech=false;onError?.('朗读暂时不可用，可以继续查看文字稿。');return false;}
  }
  function playAll() {
    const c=runtime.case;if(!c)return;
    stop('随时可以开始');c.step=0;c.lastRevealedStep=-1;c.recordedStep=-1;c.playing=true;c.complete=false;c.notice='正在讲解，可随时停止。';activityEvent('narration_started','开始完整讲解',{stepCount:c.info.steps.length});updateCase();
    const generation=runtime.generation;
    const next=()=>{
      if(generation!==runtime.generation||runtime.case!==c||!c.playing)return;
      updateCase();runtime.caseDialog.querySelector('#'+c.info.steps[c.step][2])?.scrollIntoView({block:'nearest',behavior:'smooth'});
      const finish=()=>{if(generation!==runtime.generation||runtime.case!==c)return;if(c.step<c.info.steps.length-1){c.step++;next();}else{c.playing=false;c.complete=true;c.notice='讲解已结束。需要保存时，请核对内容后确认。';runtime.status='讲解已结束';if(activity()&&!activity().draftId)activity().outcome='讲解完成';activityEvent('narration_completed','完整讲解结束',{stepCount:c.info.steps.length});updateCase();}};
      const failed=message=>{if(generation!==runtime.generation)return;c.playing=false;c.notice=message;runtime.status=message;activityEvent('narration_unavailable','朗读未完成',{message});runtime.caseDialog.querySelector('.hey-v3-case-script').open=true;updateCase();};
      speak(c.info.steps[c.step][1],finish,failed);
    };next();
  }
  function closeCase(restore=true,endActivity=true) {
    const had=!!runtime.caseDialog,returnToAssistant=runtime.returnToAssistant;
    if(had)stop('已停止');runtime.resize?.disconnect();runtime.resize=null;window.removeEventListener('resize',updateHighlight);
    const record=activity();if(endActivity&&record&&!record.endedAt){record.endedAt=activityTime();record.status='已结束';activityEvent('closed','结束工作窗口',{lastStep:(runtime.case?.step??0)+1,outcome:record.outcome},record);}
    runtime.caseDialog?.close();runtime.caseDialog?.remove();runtime.caseDialog=null;runtime.case=null;runtime.returnToAssistant=false;
    if(restore&&returnToAssistant&&runtime.assistantDialog){runtime.assistantDialog.showModal();sync();}
  }
  function readDraft() {
    const c=runtime.case;if(!c)return null;
    const values=clone(c.values);const fields=[...runtime.caseDialog.querySelectorAll('[data-hey-case-surface] input,[data-hey-case-surface] select,[data-hey-case-surface] textarea')];
    for(let i=0;i<fields.length;i++){const n=fields[i];if(!n.checkValidity()) {n.reportValidity();return null;}values[fieldKey(n,i)]=n.type==='checkbox'?n.checked:n.value;}
    if(c.id==='Y16'&&(Number(String(values['汇总金额']).replaceAll(',',''))!==sheetRows().reduce((sum,row)=>sum+row.net,0)/100||values['表格公式'].replace(/\s/g,'').toUpperCase()!=='=SUM(C2:C9)')){c.notice='公式或汇总金额与门店明细不一致，请核对C2:C9后重新计算。';updateCase();return null;}
    if(c.id==='Y17'&&(!Number.isSafeInteger(Number(values['ERP 补货数量']))||Number(values['ERP 补货数量'])<1)) {c.notice='请填写大于零的整数补货数量。';updateCase();return null;}
    if(c.id==='Y19'&&(!values['税务主体']?.trim()||!values['税务账期'])) {c.notice='请先填写主体与所属账期。';updateCase();return null;}
    const changed=c.id==='Y17'&&(Number(values['ERP 补货数量'])!==Number(c.context.quantity)||values['ERP 接收门店']!==c.context.store);
    const tax=c.id==='Y19'?currentTaxData({...c,values}):null;
    return {scene:c.id,actor:actor(),values,context:clone(c.context),amount:changed?null:(c.context.amount??null),status:c.id==='Y19'?'待财务复核':c.id==='Y17'?'待业务复核':c.id==='Y18'?'导出配置待使用':'报告草稿',export:c.id==='Y18'?{resolution:values['视频分辨率'],fps:Number(values['视频帧率']),format:values['视频格式'],ratio:values['视频画幅'],bitrate:values['视频码率'],duration:36}:null,timeline:c.id==='Y18'?videoClips.map(clip=>({...clone(clip),caption:values['字幕:'+clip.id]??clip.caption})):null,workbook:c.id==='Y16'?{date:'2026-11-07',rows:sheetRows(),netCents:sheetRows().reduce((sum,row)=>sum+row.net,0),formula:values['表格公式']}:null,taxSnapshot:tax?{period:tax.period,subject:values['税务主体'],matched:tax.matched,sourceVersion:tax.matched?tax.data.version:null,ledgerCents:tax.total,documentCents:tax.documents,differenceCents:tax.matched?tax.total-tax.documents:null}:null};
  }
  function requestSave() {
    const c=runtime.case;if(!c)return;stop('请核对保存内容');
    const draft=readDraft();if(!draft)return;c.pending={draft,signature:JSON.stringify(draft)};c.notice='请核对关键内容，再确认保存。';activityEvent('draft_review','核对保存内容',{draftSnapshot:clone(draft)});updateCase();
    runtime.caseDialog.querySelector('[data-hey-confirm]').scrollIntoView({block:'nearest',behavior:'smooth'});
  }
  function updateConfirmation() {
    const c=runtime.case,box=runtime.caseDialog?.querySelector('[data-hey-confirm]');if(!c||!box)return;
    box.hidden=!c.pending;if(!c.pending){box.innerHTML='';return;}
    const d=c.pending.draft;let entries=[];
    if(c.id==='Y16')entries=[['统计日期','2026-11-07'],['汇总金额',d.values['汇总金额']],['保存内容','经营报告草稿']];
    if(c.id==='Y17')entries=[['接收门店',d.values['ERP 接收门店']],['商品',d.context.product],['数量',d.values['ERP 补货数量']+' '+(d.context.unit||'')],['金额',d.amount==null?'待重新核对':'¥'+Number(d.amount).toFixed(2)],['保存状态','待业务复核']];
    if(c.id==='Y18')entries=[['字幕',d.values['视频字幕']],['导出配置',d.export.resolution+' · '+d.export.fps+' fps · '+d.export.format+' · '+d.export.ratio],['后续操作','在剪映完成视频导出']];
    if(c.id==='Y19')entries=[['主体',d.values['税务主体']],['账期',d.values['税务账期']],['已核对材料',taxMaterialNames.filter(name=>d.values['材料:'+name]===true).length+' / 3'],['待核对差额',sceneMoney(d.taxSnapshot.differenceCents)],['保存状态','待财务复核']];
    box.innerHTML=`<h4>${c.id==='Y18'?'确认保存导出配置':'确认保存草稿'}</h4><dl>${entries.map(([key,value])=>`<div><dt>${e(key)}</dt><dd>${e(value??'待核对')}</dd></div>`).join('')}</dl><div>${button('返回修改','cancel-save')}${button(c.id==='Y18'?'确认保存配置':'确认保存草稿','confirm-save',true)}</div>`;
  }
  function confirmSave() {
    const c=runtime.case;if(!c?.pending)return;
    if(c.actor!==actor()){closeCase(false);runtime.status='账户已切换，请重新打开场景。';sync();return;}
    if(c.id==='Y17'&&JSON.stringify(SenlyDesktopV2.businessContext())!==JSON.stringify(c.context)){c.pending=null;c.notice='业务参数已更新，请关闭后重新打开场景核对。';updateCase();return;}
    const current=readDraft();if(!current)return;
    if(JSON.stringify(current)!==c.pending.signature){c.pending=null;c.notice='参数已修改，请重新核对后保存。';updateCase();return;}
    current.savedAt=new Date().toISOString();
    const record=activity(),revision=(record?.draftVersions.length||0)+1;
    current.draftId=(record?.id||c.activityId)+'-D'+String(revision).padStart(2,'0');current.sessionId=c.activityId;current.revision=revision;
    storage().session.drafts[c.id]=current;c.values=clone(current.values);
    if(record){record.draftId=current.draftId;record.draftSnapshot=clone(current);record.draftVersions.push({id:current.draftId,revision,savedAt:current.savedAt,status:current.status,snapshot:clone(current)});record.status='已保存草稿';record.outcome=current.status;activityEvent('draft_saved','保存'+current.status,{draftId:current.draftId,revision,status:current.status});}
    save();c.pending=null;
    c.notice=c.id==='Y18'?'导出配置已保存。可在剪映中按此配置导出。':c.id==='Y19'?'核查草稿已保存，待财务复核。':c.id==='Y17'?'申请草稿已保存，待业务复核。':'经营报告草稿已保存。';updateCase();
  }
  function addMessage(role,text) {const m=storage().session.messages;m.push({role,text,at:new Date().toISOString()});if(m.length>24)m.splice(0,m.length-24);save();}
  function sendText(text,fromVoice=false) {
    text=String(text||'').trim();if(!text)return;
    addMessage('user',text);if(runtime.case)recordQuestion(text,fromVoice?'voice':'text');let reply='当前还没有连接对话服务。可以打开工作场景，跟随讲解完成核对。';
    if(/^(停止|暂停|停一下)/.test(text)){stop('已停止');reply='已停止讲解。';}
    else if(runtime.case?.id==='Y17'&&/(?:补货|数量)[^\d]{0,5}(\d+)/.test(text)){const match=text.match(/(?:补货|数量)[^\d]{0,5}(\d+)/),input=runtime.caseDialog.querySelector('[aria-label="ERP 补货数量"]');input.value=match[1];captureCaseInput(input);requestSave();reply='数量已填写到草稿，请核对商品、门店和数量后确认保存。';}
    else if(runtime.case&&/保存|提交|导出/.test(text)){requestSave();reply='请核对保存内容，再点击确认；当前没有提交到外部系统。';}
    else if(runtime.case&&/关闭/.test(text)){closeCase();reply='场景已关闭。';}
    else if(runtime.case&&/下一步|继续下一/.test(text)){advance(1);reply=runtime.case.info.steps[runtime.case.step][1];}
    else if(runtime.case&&/上一步/.test(text)){advance(-1);reply=runtime.case.info.steps[runtime.case.step][1];}
    else if(runtime.case&&/重播|重新讲|完整讲解/.test(text)){reply='好的，从第一步开始讲解。';runtime.response=reply;addMessage('assistant',reply);recordReply(reply);playAll();sync();return;}
    else {
      const scene=/WPS|表格|日报/i.test(text)?'Y16':/ERP|补货|库存/i.test(text)?'Y17':/剪映|视频|字幕/.test(text)?'Y18':/税务|账期|申报/.test(text)?'Y19':null;
      if(scene) {
        const continuing=runtime.case?.id===scene;
        if(!continuing)openCase(scene,{question:text,source:fromVoice?'voice':'text'});reply=scenes[scene].purpose;
        const quantity=text.match(/(?:补货|数量)[^\d]{0,5}(\d+)\s*(?:箱|件|瓶|个)?/);
        if(scene==='Y17'&&quantity) {const n=runtime.caseDialog.querySelector('[aria-label="ERP 补货数量"]');n.value=quantity[1];captureCaseInput(n);requestSave();reply='数量已填写到草稿，请核对商品、门店和数量后确认保存。';}
        else if(continuing){const step=questionStep(runtime.case,text);if(step!==null){stopSpeech();runtime.case.playing=false;runtime.case.complete=false;runtime.case.step=step;runtime.case.lastRevealedStep=-1;updateCase();runtime.caseDialog.querySelector('#'+runtime.case.info.steps[step][2])?.scrollIntoView({block:'nearest',behavior:'smooth'});}reply=runtime.case.info.steps[runtime.case.step][1];}
        else if(/讲解|怎么|介绍|带我/.test(text)){runtime.response=reply;addMessage('assistant',reply);recordReply(reply);playAll();sync();return;}
      } else if(runtime.case) {
        const target=questionStep(runtime.case,text);if(target!==null){stopSpeech();runtime.case.playing=false;runtime.case.complete=false;runtime.case.step=target;runtime.case.lastRevealedStep=-1;updateCase();runtime.caseDialog.querySelector('#'+runtime.case.info.steps[target][2])?.scrollIntoView({block:'nearest',behavior:'smooth'});reply=runtime.case.info.steps[target][1];}
        else reply=runtime.case.info.steps[runtime.case.step][1];
      } else if(/保存|提交|付款|转账|删除/.test(text)) reply='请先打开对应工作场景，核对对象与关键参数后再确认操作。';
    }
    runtime.response=reply;runtime.status='已收到';addMessage('assistant',reply);if(runtime.case)recordReply(reply);sync();
    if(fromVoice&&storage().settings.spokenReplies&&!runtime.case?.playing){stopSpeech();speak(reply,()=>{runtime.status='随时可以开始';sync();},message=>{runtime.status=message;sync();});}
  }
  function questionStep(c,text) {
    const rules={Y16:[[/公式|合计|汇总|求和/,1],[/图表|图形|对比/,2],[/退货|门店|数据|差异/,0]],Y17:[[/审批|回执|请求|重复/,2],[/商品|数量|库存|批次/,1],[/门店|来源|接收/,0]],Y18:[[/字幕|文字|描边/,2],[/顺序|片段|时间线|音轨/,1],[/素材|授权|文件/,0]],Y19:[[/差额|差异|金额|凭证/,2],[/材料|文件|缺少/,1],[/主体|账期|月份/,0]]};
    return rules[c.id]?.find(([pattern])=>pattern.test(text))?.[1]??null;
  }
  function startMic() {
    if(runtime.mic){runtime.recognition?._finish?.();return;}
    stopSpeech();if(runtime.case){runtime.case.playing=false;updateCase();}
    if(typeof SenlyDesktopV2!=='undefined'&&SenlyDesktopV2.state().device.locked){runtime.status='工作会话已锁定，请先解锁后使用语音。';sync();showText();return;}
    if(navigator.onLine===false){runtime.status='网络已断开，可以使用文字输入继续。';sync();showText();return;}
    const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(!Recognition){runtime.status='语音输入暂不可用，请使用文字输入。';sync();showText();return;}
    const recognition=new Recognition(),generation=++runtime.generation;let transcript='',finalized=false,submit=true;
    recognition.lang='zh-CN';recognition.continuous=!!storage().settings.continuous;recognition.interimResults=true;recognition.onstart=()=>{if(runtime.recognition===recognition)runtime.micSession=beginUsage(recognition.continuous?'conversation':'dictation');};
    runtime.recognition=recognition;runtime.mic=true;runtime.status='正在听，请说话';runtime.actor=actor();
    recognition._finish=()=>{submit=true;try{recognition.stop();}catch(_){finish();}};
    recognition._cancel=()=>{submit=false;try{recognition.abort();}catch(_){}finish();};
    const finish=()=>{
      if(finalized)return;finalized=true;clearTimeout(runtime.micTimer);runtime.micTimer=null;
      if(runtime.recognition!==recognition)return;runtime.recognition=null;runtime.mic=false;finishUsage('micSession',submit?'听取结束':'听取停止');
      if(generation!==runtime.generation||actor()!==runtime.actor){sync();return;}
      runtime.status=transcript?'已听取，可以继续修改文字':'随时可以开始';sync();if(submit&&transcript.trim())sendText(transcript,true);
    };
    recognition.onresult=event=>{if(generation!==runtime.generation)return;transcript=Array.from(event.results).map(result=>result[0]?.transcript||'').join('');runtime.status=transcript||'正在听，请说话';document.querySelectorAll('[data-hey-text-form] textarea').forEach(n=>n.value=transcript);sync();};
    recognition.onend=finish;
    recognition.onerror=event=>{if(generation!==runtime.generation)return;submit=false;finish();runtime.status=event.error==='not-allowed'||event.error==='service-not-allowed'?'麦克风权限未开启，请使用文字输入或在浏览器中允许麦克风。':event.error==='no-speech'?'没有听到声音，可以重试或使用文字输入。':'语音连接中断，可以使用文字输入继续。';sync();showText();};
    try {recognition.start();runtime.micTimer=setTimeout(()=>recognition._finish(),recognition.continuous?120000:30000);sync();}
    catch(_){runtime.recognition=null;runtime.mic=false;runtime.status='麦克风暂时不可用，请使用文字输入。';sync();showText();}
  }
  function showText() {
    document.querySelectorAll('.hey-v3-transcript').forEach(node=>node.open=true);
    if(runtime.caseDialog?.open){runtime.case.notice=runtime.status;updateCase();}
    const visible=runtime.caseDialog?.open?runtime.caseDialog:runtime.assistantDialog?.open?runtime.assistantDialog:document;visible.querySelector('[data-hey-text-form] textarea')?.focus();
  }
  function stop(message='已停止') {
    const rec=runtime.recognition;stopSpeech();rec?._cancel?.();runtime.recognition=null;runtime.mic=false;finishUsage('micSession','听取停止');clearTimeout(runtime.micTimer);runtime.micTimer=null;
    if(runtime.case){runtime.case.playing=false;runtime.case.notice=message;updateCase();}runtime.status=message;sync();
  }
  function sync() {
    document.querySelectorAll('[data-hey-status]').forEach(n=>n.textContent=runtime.status);
    document.querySelectorAll('[data-hey-response]').forEach(n=>n.textContent=runtime.response);
    document.querySelectorAll('[data-hey-mic-label]').forEach(n=>n.textContent=runtime.mic?'结束说话':'开始说话');
    document.querySelectorAll('[data-hey-v3="mic"]').forEach(n=>{n.classList.toggle('listening',runtime.mic);n.setAttribute('aria-label',runtime.mic?'结束说话':'开始说话');n.setAttribute('aria-pressed',String(runtime.mic));});
    document.querySelectorAll('[data-hey-stop]').forEach(n=>n.hidden=!runtime.mic&&!runtime.speech);
    document.querySelectorAll('[data-hey-voice-panel]').forEach(n=>{n.classList.toggle('is-listening',runtime.mic);n.classList.toggle('is-speaking',runtime.speech);});
    document.querySelectorAll('[data-hey-messages]').forEach(n=>{n.innerHTML=storage().session.messages.slice(-6).map(m=>`<p class="${m.role}"><strong>${m.role==='user'?'你':'Senly'}</strong><span>${e(m.text)}</span></p>`).join('');n.scrollTop=n.scrollHeight;});
    if(runtime.caseDialog?.open){runtime.caseDialog.querySelector('[data-hey-case-stop]').hidden=!runtime.case.playing&&!runtime.speech&&!runtime.mic;runtime.caseDialog.querySelector('[data-hey-case-footer-note]').textContent=runtime.mic?runtime.status:runtime.case.info.purpose;updateQuestionPanel();}
  }
  function dispose(options={}) {
    const priorCase=runtime.case||runtime.resumeCase?.case,priorPage=runtime.case?runtime.page:runtime.resumeCase?.page;
    const samePage=options.endSession!==true&&priorCase&&priorCase.actor===actor()&&typeof active!=='undefined'&&priorPage===active.screen_id&&(active.screen_id==='Y01'||scenes[active.screen_id]);
    const resume=samePage?{page:priorPage,case:clone(priorCase)}:null;
    if(!runtime.case&&priorCase&&!samePage){const record=saved.heyV3?.sessions?.[priorCase.actor]?.records?.find(item=>item.id===priorCase.activityId);if(record&&!record.endedAt){record.endedAt=activityTime();record.status='已结束';activityEvent('closed','结束工作窗口',{lastStep:priorCase.step+1,outcome:record.outcome},record);}}
    closeCase(false,!samePage);closeAssistant();stop('随时可以开始');runtime.resumeCase=resume;document.body.classList.remove('hey-v3-active');runtime.page=null;
    runtime.response='告诉我你想完成什么，我会陪你一步步处理。';runtime.actor=null;
  }
  document.addEventListener('click',event=>{
    const sceneControl=event.target.closest('[data-hey-case-surface] [data-hey6-action]');if(sceneControl&&runtime.case){event.preventDefault();event.stopImmediatePropagation();sceneAction(sceneControl);return;}
    const lab=event.target.closest('[data-hey-case-surface] [data-lab-task]');
    if(lab&&runtime.case){event.preventDefault();event.stopImmediatePropagation();if(lab.dataset.labTask==='sum'){const formula=runtime.caseDialog.querySelector('[aria-label="表格公式"]');if(formula.value.replace(/\s/g,'').toUpperCase()!=='=SUM(C2:C9)'){runtime.case.notice='请先核对公式范围，当前合计应使用 =SUM(C2:C9)。';updateCase();return;}const n=runtime.caseDialog.querySelector('[aria-label="汇总金额"]'),total=sheetRows().reduce((sum,row)=>sum+row.net,0);n.value=(total/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});captureCaseInput(n);runtime.case.notice='合计金额：'+sceneMoney(total);runtime.caseDialog.querySelector('[data-hey6-formula-status]').textContent='公式已核对 · 8家门店';updateCase();}else if(lab.dataset.labTask==='media'){runtime.case.notice='素材已选中，可以继续核对时间线。';lab.classList.toggle('selected');updateCase();}else requestSave();return;}
    const t=event.target.closest('[data-hey-v3]');if(!t)return;event.preventDefault();event.stopImmediatePropagation();
    const action=t.dataset.heyV3;
    if(action==='case')openCase(t.dataset.scene);
    else if(action==='close-case')closeCase();
    else if(action==='close-assistant')closeAssistant();
    else if(action==='play-all'||action==='replay')playAll();
    else if(action==='previous')advance(-1);
    else if(action==='next')advance(1);
    else if(action==='stop'||action==='stop-case'){activityEvent('stopped','停止讲解',{step:(runtime.case?.step??0)+1});stop('已停止，可继续查看当前步骤。');}
    else if(action==='mic')startMic();
    else if(action==='speak'){stop('Senly 正在说话');speak(runtime.response,()=>{runtime.status='随时可以开始';sync();},message=>{runtime.status=message;sync();showText();});}
    else if(action==='confirm-save')confirmSave();
    else if(action==='cancel-save'){activityEvent('draft_review_cancelled','返回修改草稿');runtime.case.pending=null;runtime.case.notice='可以直接修改窗口中的内容。';updateCase();}
  },true);
  document.addEventListener('submit',event=>{if(!event.target.matches('[data-hey-text-form]'))return;event.preventDefault();event.stopImmediatePropagation();const input=event.target.querySelector('textarea');sendText(input.value);input.value='';},true);
  document.addEventListener('input',event=>{if(event.target.closest('[data-hey-case-surface]'))captureCaseInput(event.target);},true);
  document.addEventListener('change',event=>{const node=event.target;if(node.matches('[data-hey-setting]')){const key=node.dataset.heySetting;storage().settings[key]=node.type==='checkbox'?node.checked:Number(node.value);save();}else if(node.closest('[data-hey-case-surface]'))captureCaseInput(node);},true);
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&(runtime.caseDialog?.open||runtime.assistantDialog?.open)){event.preventDefault();event.stopImmediatePropagation();runtime.caseDialog?.open?closeCase():closeAssistant();}},true);
  document.addEventListener('visibilitychange',()=>{if(document.hidden&&(runtime.recognition||runtime.speech||runtime.case?.playing))stop('页面已离开，语音已停止。');});
  window.addEventListener('pagehide',()=>stop('语音已停止'));
  return {render,mount,open,dispose,openCase,captureCaseInput,recentActivity,sceneEvidence:()=>({stores:clone(sheetRows()),clips:clone(videoClips),taxPeriods:clone(taxPeriods)}),drafts:()=>clone(storage().session.drafts),state:()=>runtime};
})();
window.SenlyHeyV3=SenlyHeyV3;
