'use strict';

/* A compact voice workspace. Software scenes are dialog contents, never remote writes. */
const SenlyHeyV3 = (() => {
  const scenes = {
    Y16: {app:'WPS', theme:'wps', title:'经营日报', question:'这8家门店的日报怎么核对？帮我算清净销售额，找出待复核事项，再整理一张销售对比图。', description:'核对数据，整理经营图表', icon:'file-text', file:'11月门店经营汇总.xlsx', purpose:'一起完成经营数据核对与日报整理。', steps:[
      ['核对经营数据','先看蓝色选中的数据区域。核对八家门店的净销售额与统计日期，确认经营日报使用同一口径。','sheet-data'],
      ['计算合计金额','在合计行核对公式 SUM，汇总 C2 到 C9。当前八家门店的净销售额合计为六十万一千四百八十元。','sheet-total'],
      ['整理销售图表','接着看门店销售对比图。检查门店名称与净销售额是否一致，方便主管识别经营变化。','sheet-chart'],
      ['保存报告草稿','最后点击保存，核对统计日期和汇总金额，再确认保存报告草稿。讲解不会代替你保存。','sheet-save'] ]},
    Y17: {app:'ERP', theme:'erp', title:'补货申请', description:'核对商品、数量与审批依据', icon:'package', file:'ERP · 门店补货申请', purpose:'把补货信息核对清楚，再保存申请草稿。'},
    Y18: {app:'剪映', theme:'video', title:'门店服务视频', question:'我想把这6段素材做成36秒的门店服务视频。请帮我排好顺序，检查每段字幕，再确认导出参数。', description:'整理素材，检查字幕与导出设置', icon:'monitor', file:'剪映 · 门店服务介绍', purpose:'一起整理门店服务视频的素材与字幕。', steps:[
      ['检查项目素材','先核对六个画面素材、背景音乐和字幕文件。检查授权版本、文件名称与时间线引用是否一致。','video-media'],
      ['整理片段顺序','时间线包含六个片段，总时长三十六秒。按门店外景、服务台、专业咨询、会员关怀、便民服务和片尾排列，核对音轨与字幕轨的起止位置。','video-timeline'],
      ['核对视频字幕','点击片段可查看对应的素材与字幕。修改右侧字幕时，只更新当前片段；重点检查门店名称、服务描述与字幕时长。','video-caption'],
      ['确认导出设置','打开导出设置，核对分辨率、帧率和格式后保存配置。实际视频导出需要在剪映完成。','video-export'] ]},
    Y19: {app:'税务', theme:'tax', title:'网页税费申报', question:'请带我在电子税务局网页端准备本期增值税及附加税费申报。先核对主体、所属期和凭证差额，再检查附表、主表与校验结果，保存草稿交财务复核。', description:'网页填报、校验与提交前复核', icon:'coins', file:'电子税务局 · 税费申报及缴纳', purpose:'核对申报来源，准备报表与草稿，交财务复核。', steps:[
      ['进入税费申报','在我要办税中选择税费申报及缴纳，打开增值税及附加税费申报。先核对办税主体、所属期与申报事项。','tax-period'],
      ['检查材料完整性','核对业务汇总表、原业务凭证和差异核查表的账期与版本。材料仅作为申报核对来源，未确认的项目保留待办。','tax-documents'],
      ['核对业务来源差异','对照五类业务与九份凭证，定位材料差额。这里的业务金额与材料金额不直接作为申报销售额或应纳税额。','tax-values'],
      ['填写附表与主表','点击左侧附列资料，再核对主表与附加税费。填写已确认的申报金额和取数依据；业务材料金额不自动带入，税率与税额口径交财务核定。','tax-fill'],
      ['执行表单校验','点击表单校验，检查主体、所属期、来源材料、申报字段和复核依据。点击问题可返回对应报表；修订后重新校验。','tax-validation'],
      ['预览申报报表','预览附表、主表及附加税费的当前字段与取数依据。未填写的金额显示待填，未确认的数据不会显示为零或已通过。','tax-preview'],
      ['保存草稿并提交复核','保存本次申报准备草稿，再核对字段、来源及校验结果后提交财务复核。提交申报需财务确认，税费缴纳需申报回执。','tax-save'] ]}
  };
  const runtime = {page:null, actor:null, case:null, recognition:null, micSession:null, speechSession:null, mic:false, speech:false, generation:0, timer:null, micTimer:null, status:'随时可以开始', response:'告诉我你想完成什么，我会陪你一步步处理。', assistantDialog:null, caseDialog:null, downloadDialog:null, downloadPlatform:null, downloadTrigger:null, returnToAssistant:false, trigger:null, error:null, resize:null};
  const desktopDownloads={windows:{platform:'Windows',status:'待发布',version:null,url:null,checksum:null,architecture:null,signer:null},macos:{platform:'macOS',status:'待发布',version:null,url:null,checksum:null,architecture:null,signer:null}};
  const e = value => typeof esc === 'function' ? esc(value) : String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const ico = name => {const shapes={download:'<path d="M12 3v12m-5-5 5 5 5-5M5 16v5h14v-5"/>',globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a17 17 0 0 1 0 18 17 17 0 0 1 0-18Z"/>','arrow-left':'<path d="m12 5-7 7 7 7M5 12h15"/>','arrow-right':'<path d="m12 5 7 7-7 7M4 12h15"/>','refresh-cw':'<path d="M20 5v5h-5M4 19v-5h5M5 9a7 7 0 0 1 12-4l3 5M4 14l3 5a7 7 0 0 0 12-4"/>','clipboard-check':'<rect x="6" y="5" width="13" height="16" rx="2"/><rect x="9" y="3" width="7" height="4" rx="1"/><path d="m9 14 2 2 5-5"/>',play:'<path d="m9 5 11 7-11 7Z"/>',square:'<rect x="6" y="6" width="12" height="12" rx="1"/>','rotate-ccw':'<path d="M3 11a9 9 0 1 1 3 7M3 4v7h7"/>'};return shapes[name]?'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+shapes[name]+'</svg>':typeof icon==='function'?icon(name==='settings'?'settings-2':name):'';};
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
    if(c.id==='Y19')return taxBrowserChrome(c);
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
    return `<div class="hey-v3-workspace" data-hey-v3-page><header class="hey-v3-page-head"><div><h1>HeySenly</h1><p>说出目标，一起把工作做好</p></div><div class="hey10-page-actions">${button(ico('download')+'下载客户端','download-desktop',true)}${settings()}</div></header>${voicePanel()}<section class="hey-v3-scenarios"><div class="hey-v3-section-heading"><h2>和 Senly 一起操作</h2><span>打开场景，听取完整讲解</span></div>${launcherCards()}</section></div>`;
  }
  function clientDevice() {
    const identity=(navigator.userAgentData?.platform||navigator.platform||'')+' '+(navigator.userAgent||''),platform=/Windows|Win32|Win64/i.test(identity)?'windows':/Macintosh|MacIntel|Mac OS X/i.test(identity)?'macos':null;
    return {platform,label:platform?desktopDownloads[platform].platform:/Linux/i.test(identity)?'Linux':'其他系统',access:'浏览器访问'};
  }
  function clientGuide(platform=runtime.downloadPlatform) {
    const release=desktopDownloads[platform]||desktopDownloads.windows;
    return '# HeySenly '+release.platform+' 客户端安装说明\n\n更新日期：2026-11-08\n\n## 安装包状态\n\n'+release.platform+' 安装包待发布。此文件是安装说明，不是客户端安装程序。已发布版本、签名、校验值和组织分发地址将随安装包提供。\n\n## 安装步骤\n\n1. 在下载面板选择与设备一致的操作系统。\n2. 从组织发布的客户端入口获取安装包，核对版本、文件签名和校验值。\n3. 运行已签名的安装程序，按安装引导完成安装。\n4. 启动 HeySenly，选择组织并使用工作账户登录。\n5. 按当前工作需要开启麦克风；需要理解窗口内容时，再授予对应窗口的屏幕权限。\n6. 说出工作目标，在每个需要确认的操作前核对对象、数据与权限。\n\n## 首次使用\n\n可先打开一个工作窗口，使用语音或文字描述目标，查看 Senly 的步骤指引。随时可停止语音和当前指导。\n';
  }
  function renderDownloads() {
    const dialog=runtime.downloadDialog;if(!dialog)return;const device=clientDevice(),key=runtime.downloadPlatform||device.platform||'windows',release=desktopDownloads[key],ready=!!release.url&&/^https:\/\//.test(release.url)&&!!release.version;
    runtime.downloadPlatform=key;
    dialog.innerHTML=`<header class="hey10-download-heading"><div><img src="${asset('assets/master/ip-head.png')}" alt=""><div><h2>下载 HeySenly 客户端</h2><p>在桌面工作软件中使用语音与操作指导</p></div></div>${button(ico('x'),'close-download',false,'aria-label="关闭客户端下载面板"')}</header><div class="hey10-download-body"><div class="hey10-device-info">${ico('monitor')}<span>当前设备：<strong>${e(device.label)}</strong> · ${device.access}</span></div><div class="hey10-platforms" role="tablist" aria-label="客户端操作系统">${Object.entries(desktopDownloads).map(([id,item])=>`<button type="button" role="tab" data-hey-v3="download-platform" data-platform="${id}" aria-selected="${id===key}" aria-controls="hey10-client-package"><strong>${item.platform}</strong><span>${item.status}</span>${device.platform===id?'<small>当前设备</small>':''}</button>`).join('')}</div><section id="hey10-client-package" class="hey10-client-release" role="tabpanel"><div><span class="hey10-release-icon">${ico('monitor')}</span><div><h3>HeySenly for ${release.platform}</h3><p>${ready?'已发布版本 '+e(release.version):'安装包待发布'}</p></div>${sceneBadge(ready?'可下载':'待发布',ready?'success':'neutral')}</div><dl><div><dt>版本</dt><dd>${release.version?e(release.version):'待发布'}</dd></div><div><dt>处理器</dt><dd>${release.architecture?e(release.architecture):'随安装包公布'}</dd></div><div><dt>文件签名</dt><dd>${release.signer?e(release.signer):'随安装包公布'}</dd></div><div><dt>校验值</dt><dd>${release.checksum?e(release.checksum):'随安装包公布'}</dd></div></dl><div class="hey10-download-actions">${button(ico('download')+'下载 '+release.platform+' 客户端','download-package',true,`data-hey-client-package ${ready?'':'disabled'} aria-describedby="hey10-release-state"`)}${button(ico('file-text')+'下载安装说明','download-guide',false,'data-hey-client-guide')}</div><p id="hey10-release-state">${ready?'下载后按安装引导完成配置。':'客户端安装包将由组织发布，可先查看安装步骤。'}</p><p class="hey10-guide-download-status" data-hey10-download-status role="status"></p></section><section class="hey10-install-steps"><h3>安装与首次使用</h3><ol><li><b>1</b><div><strong>获取安装包</strong><span>选择操作系统，核对组织发布的版本与签名。</span></div></li><li><b>2</b><div><strong>安装并登录</strong><span>完成安装后，使用组织工作账户登录 HeySenly。</span></div></li><li><b>3</b><div><strong>开启所需权限</strong><span>按需要开启麦克风及当前工作窗口的屏幕权限。</span></div></li></ol></section></div>`;
  }
  function openDownloads() {
    if(runtime.downloadDialog?.open){runtime.downloadDialog.querySelector('button')?.focus();return;}
    runtime.downloadTrigger=document.activeElement;runtime.downloadPlatform=clientDevice().platform||'windows';const dialog=document.createElement('dialog');dialog.className='hey10-download-dialog';dialog.setAttribute('aria-label','HeySenly 客户端下载');document.body.append(dialog);runtime.downloadDialog=dialog;
    dialog.addEventListener('cancel',event=>{event.preventDefault();closeDownloads();});dialog.addEventListener('click',event=>{if(event.target!==dialog)return;const rect=dialog.getBoundingClientRect();if(event.clientX<rect.left||event.clientX>rect.right||event.clientY<rect.top||event.clientY>rect.bottom)closeDownloads();});renderDownloads();dialog.showModal();dialog.querySelector('[aria-selected="true"]')?.focus();
  }
  function closeDownloads() {runtime.downloadDialog?.close();runtime.downloadDialog?.remove();runtime.downloadDialog=null;if(runtime.downloadTrigger?.isConnected)runtime.downloadTrigger.focus();runtime.downloadTrigger=null;}
  function downloadClientGuide() {
    const key=runtime.downloadPlatform||'windows',blob=new Blob([clientGuide(key)],{type:'text/markdown;charset=utf-8'}),url=URL.createObjectURL(blob),anchor=document.createElement('a');anchor.href=url;anchor.download='HeySenly_'+desktopDownloads[key].platform+'_安装说明.md';document.body.append(anchor);anchor.click();anchor.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);const status=runtime.downloadDialog?.querySelector('[data-hey10-download-status]');if(status)status.textContent=desktopDownloads[key].platform+' 安装说明已下载。';
  }
  function downloadClientPackage() {const release=desktopDownloads[runtime.downloadPlatform];if(!release?.url||!/^https:\/\//.test(release.url)||!release.version)return;const anchor=document.createElement('a');anchor.href=release.url;anchor.download='';anchor.rel='noopener';document.body.append(anchor);anchor.click();anchor.remove();}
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
      steps[0][1]='从“我要办税 → 税费申报及缴纳”进入增值税及附加税费申报。核对主体 '+selected['税务主体']+' 与所属期 '+period+'，材料版本随当前范围读取。';
      steps[2][1]=(matched?(difference?'五类业务合计 '+sceneMoney(data.groups.reduce((a,b)=>a+b,0))+'，材料汇总 '+sceneMoney(data.documents.reduce((a,b)=>a+b,0))+'。团购结算单02相差 '+sceneMoney(difference)+'，先补齐原凭证再由财务复核。':'本账期五类业务合计 '+sceneMoney(data.groups.reduce((a,b)=>a+b,0))+'，九份凭证材料汇总同为 '+sceneMoney(data.documents.reduce((a,b)=>a+b,0))+'。继续核对来源版本与口径，保留待财务复核状态。'):'当前主体或账期缺少可对应的材料快照，不能形成金额一致结论。请保留待办并补充依据。')+'上述金额是业务材料核对金额，不直接作为申报销售额或应纳税额。';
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
  const taxPages=[['prepare','申报准备'],['fill','我要填表'],['validation','表单校验'],['preview','预览报表'],['review','提交前复核']];
  const taxForms=[
    {id:'annex1',name:'附列资料（一）',detail:'本期销售情况',fields:[['申报销售额','确认后的销售额','money'],['申报销项税额','确认后的销项税额','money'],['销项取数依据','销售与销项税额取数依据','source']]},
    {id:'annex2',name:'附列资料（二）',detail:'本期进项税额明细',fields:[['申报进项税额','确认后的可抵扣进项税额','money'],['进项取数依据','进项税额取数依据','source']]},
    {id:'main',name:'主表',detail:'申报数据汇总与复核',fields:[['上期留抵税额','上期留抵税额','money'],['本期应补退税额','本期应补（退）税额','signed-money'],['主表复核依据','主表金额复核依据','source']]},
    {id:'surtax',name:'附加税费情况表',detail:'附加税费申报数据',fields:[['附加税费计税依据','确认后的附加税费计税依据','money'],['附加税费申报金额','确认后的附加税费金额','money'],['附加税费复核依据','附加税费复核依据','source']]}
  ];
  const taxFieldDefinitions=taxForms.flatMap(form=>form.fields.map(([key,label,type])=>({key,label,type,form:form.id})));
  const taxDeclarationPackages=[
    {id:'VAT-WP-202609-02',period:'2026-09',subject:'广东运营中心',file:'2026年09月增值税及附加税费申报底稿.xlsx',version:'r2',status:'已复核',reviewer:'财务复核组',reviewedAt:'2026-10-08 17:20',values:{'申报销售额':'104680.00','申报销项税额':'8364.20','销项取数依据':'VAT-WP-202609-02 · 销售及销项明细第3页；经财务按申报口径确认','申报进项税额':'7745.00','进项取数依据':'VAT-WP-202609-02 · 进项核定清单第5页','上期留抵税额':'169.20','本期应补退税额':'450.00','主表复核依据':'VAT-WP-202609-02 · 主表复核页第7页，保留原核定结果','附加税费计税依据':'450.00','附加税费申报金额':'54.00','附加税费复核依据':'VAT-WP-202609-02 · 附加税费核定页第8页'}},
    {id:'VAT-WP-202610-01',period:'2026-10',subject:'广东运营中心',file:'2026年10月增值税及附加税费申报底稿.xlsx',version:'r1',status:'待补凭证',reviewer:'财务复核组',reviewedAt:null,values:{'申报销售额':'114220.00','申报销项税额':'9137.60','销项取数依据':'VAT-WP-202610-01 · 销售及销项明细第3页；团购来源材料仍待补齐','申报进项税额':'8427.10','进项取数依据':'VAT-WP-202610-01 · 进项核定清单第5页','上期留抵税额':'210.50','本期应补退税额':'500.00','主表复核依据':'VAT-WP-202610-01 · 主表待复核页第7页，材料差异处理后重新确认','附加税费计税依据':'500.00','附加税费申报金额':'60.00','附加税费复核依据':'VAT-WP-202610-01 · 附加税费待复核页第8页'}}
  ];
  function taxUI(c=runtime.case) {
    c.ui.tax ??= {page:'prepare',form:'annex1',preview:'main',history:['prepare'],index:0,validation:null,review:null,savedSignature:null};
    return c.ui.tax;
  }
  function taxAmount(value,signed=false) {
    const text=String(value??'').trim();if(!text)return null;
    if(!(signed?/^-?\d+(?:\.\d{1,2})?$/:/^\d+(?:\.\d{1,2})?$/).test(text))return NaN;
    const cents=Math.round(Number(text)*100);return Number.isSafeInteger(cents)?cents:NaN;
  }
  function taxFieldValue(value,type) {if(type==='source')return String(value||'').trim()||'待补充取数依据';const amount=taxAmount(value,type==='signed-money');return amount===null?'待填写':Number.isNaN(amount)?'金额格式待修正':sceneMoney(amount);}
  function taxSignature(c=runtime.case,values=c.values) {return JSON.stringify(['税务主体','税务账期','申报底稿编号',...taxMaterialNames.map(name=>'材料:'+name),...taxFieldDefinitions.map(field=>field.key),'税务核查意见'].map(key=>[key,values[key]??'']));}
  function taxChecks(c=runtime.case,values=c.values) {
    const source=currentTaxData({...c,values}),difference=source.matched?source.total-source.documents:null,checked=taxMaterialNames.filter(name=>values['材料:'+name]===true).length;
    const checks=[
      {id:'scope',label:'办税主体与所属期',ok:source.matched,detail:source.matched?values['税务主体']+' · '+source.period+' · '+source.data.version:'当前主体或所属期没有对应的材料版本',page:'prepare'},
      {id:'materials',label:'来源材料完整性',ok:source.matched&&checked===3,detail:checked+' / 3 类材料已核对',page:'prepare'},
      {id:'difference',label:'业务来源金额核对',ok:source.matched&&difference===0,detail:source.matched?(difference?'原材料仍有 '+sceneMoney(difference)+' 差额，请补齐凭证后复核':'当前材料与业务金额对应一致；此项不是税额校验'):'尚无对应金额依据',page:'prepare'}
    ];
    for(const field of taxFieldDefinitions){const value=values[field.key],amount=field.type==='source'?null:taxAmount(value,field.type==='signed-money'),ok=field.type==='source'?String(value||'').trim().length>=4:amount!==null&&!Number.isNaN(amount);checks.push({id:field.key,label:field.label,ok,detail:ok?(field.type==='source'?'已填写取数依据，待财务核验':'金额格式完整，税务口径待财务核验'):(field.type==='source'?'请补充能够定位来源的依据':'请填写金额，最多保留两位小数'),page:'fill',form:field.form});}
    return {checks,passed:checks.filter(item=>item.ok).length,total:checks.length,ready:checks.every(item=>item.ok)};
  }
  function taxDeclarationSnapshot(c=runtime.case,values=c.values) {
    const ui=taxUI(c),signature=taxSignature(c,values),validation=ui.validation?.signature===signature?clone(ui.validation):null;
    const sourcePackage=taxDeclarationPackages.find(item=>item.id===values['申报底稿编号']&&item.period===values['税务账期']&&item.subject===values['税务主体']);
    return {type:'增值税及附加税费申报（一般纳税人适用）',subject:values['税务主体'],period:values['税务账期'],sourcePackage:sourcePackage?clone({id:sourcePackage.id,file:sourcePackage.file,version:sourcePackage.version,status:sourcePackage.status,reviewer:sourcePackage.reviewer,reviewedAt:sourcePackage.reviewedAt}):null,fields:Object.fromEntries(taxFieldDefinitions.map(field=>[field.key,{value:values[field.key]??'',amountCents:field.type==='source'?null:(Number.isNaN(taxAmount(values[field.key],field.type==='signed-money'))?null:taxAmount(values[field.key],field.type==='signed-money')),source:sourcePackage&&values[field.key]===sourcePackage.values[field.key]?sourcePackage.id+' · '+sourcePackage.version:'本次填写，待财务核定'}])),validation,review:ui.review?clone(ui.review):null,status:ui.review?'待财务复核':validation?.ready?'待提交复核':'填写中',submitted:false,filingReceipt:null,paymentStatus:'未进入缴款',taxRate:null};
  }
  function taxBrowserChrome(c) {
    const ui=taxUI(c),help=ui.page==='help';
    return `<div class="hey10-chrome" data-hey10-browser><div class="hey10-chrome-tabstrip"><span class="hey10-chrome-brand" aria-label="Chrome 浏览器">${ico('globe')}</span><button type="button" class="hey10-browser-tab ${help?'':'active'}" data-hey6-action="tax-browser-tab" data-page="${e(ui.page==='help'?'prepare':ui.page)}" aria-selected="${!help}">${ico('file-text')}<span class="hey7-window-file">${e(c.info.file)}</span><span aria-hidden="true">×</span></button><button type="button" class="hey10-browser-tab ${help?'active':''}" data-hey6-action="tax-browser-tab" data-page="help" aria-selected="${help}">${ico('book-open')}<span>申报填写指引</span><span aria-hidden="true">×</span></button><span class="hey10-new-tab" aria-hidden="true">＋</span><span class="hey10-window-controls" aria-hidden="true">—　□　×</span></div><div class="hey10-chrome-toolbar"><button type="button" data-hey6-action="tax-browser-back" aria-label="浏览器后退" ${ui.index===0?'disabled':''}>${ico('arrow-left')}</button><button type="button" data-hey6-action="tax-browser-forward" aria-label="浏览器前进" ${ui.index>=ui.history.length-1?'disabled':''}>${ico('arrow-right')}</button><button type="button" data-hey6-action="tax-browser-refresh" aria-label="刷新当前页面">${ico('refresh-cw')}</button><div class="hey10-address" role="textbox" aria-readonly="true" aria-label="当前网页地址">${ico('lock-keyhole')}<span data-hey10-address>https://etax.guangdong.chinatax.gov.cn/#/${help?'guide/vat':'declaration/vat/'+ui.page}</span><span aria-hidden="true">☆</span></div><span class="hey10-browser-profile">林</span><span aria-hidden="true">⋮</span></div></div>`;
  }
  function taxFormMarkup(c,form) {
    const current=taxUI(c).form;
    return `<section class="hey10-tax-form" data-hey10-form="${form.id}" ${current===form.id?'':'hidden'}><div class="hey10-form-title"><div><h3>${e(form.name)}</h3><p>${e(form.detail)}</p></div>${sceneBadge('金额单位：元')}</div>${form.id==='main'?`<div class="hey10-linked-fields">${[['申报销售额','附一 · 销售额'],['申报销项税额','附一 · 销项税额'],['申报进项税额','附二 · 进项税额']].map(([key,label])=>`<div><small>${label}</small><strong data-hey10-linked="${key}">${taxFieldValue(c.values[key],'money')}</strong></div>`).join('')}</div>`:''}<table class="hey6-table hey10-form-table"><thead><tr><th>申报项目</th><th>本期金额 / 取数依据</th><th>填写状态</th></tr></thead><tbody>${form.fields.map(([key,label,type])=>`<tr><td><label for="hey10-${form.id}-${taxFieldDefinitions.findIndex(item=>item.key===key)}">${e(label)}</label><small>${type==='source'?'填写文件、表页或凭证定位':'由财务按确认后的申报口径填写'}</small></td><td>${type==='source'?`<textarea id="hey10-${form.id}-${taxFieldDefinitions.findIndex(item=>item.key===key)}" aria-label="${e(key)}" rows="2" maxlength="240" placeholder="填写来源文件、账期、表页或凭证定位">${e(c.values[key])}</textarea>`:`<input id="hey10-${form.id}-${taxFieldDefinitions.findIndex(item=>item.key===key)}" type="text" inputmode="decimal" aria-label="${e(key)}" value="${e(c.values[key])}" placeholder="待确认后填写" autocomplete="off">`}</td><td><span data-hey10-field-state="${e(key)}">${String(c.values[key]||'').trim()?'已填写':'待填写'}</span></td></tr>`).join('')}</tbody></table><p class="hey10-form-note">销售、进项、税额及附加税费分别核对。取数口径与适用税率由财务确认，材料汇总金额不带入申报字段。</p></section>`;
  }
  function taxValidationMarkup(c) {
    const ui=taxUI(c),validation=ui.validation?.signature===taxSignature(c)?ui.validation:null;
    if(!validation)return `<div class="hey10-validation-empty">${ico('clipboard-check')}<strong>等待表单校验</strong><p>填写后检查主体、材料来源、金额格式及取数依据；修改字段后需要重新校验。</p></div>`;
    return `<div class="hey10-validation-summary ${validation.ready?'ready':'attention'}"><strong>${validation.ready?'填写项校验通过，待财务复核':validation.total-validation.passed+' 项需要处理'}</strong><span>${validation.passed} / ${validation.total} 项通过 · ${e(validation.at.slice(11,19))}</span></div><table class="hey6-table hey10-validation-table"><thead><tr><th>检查项目</th><th>结果</th><th>处理说明</th><th></th></tr></thead><tbody>${validation.checks.map(check=>`<tr data-hey10-check="${e(check.id)}"><td>${e(check.label)}</td><td>${sceneBadge(check.ok?'通过':'待处理',check.ok?'success':'warning')}</td><td>${e(check.detail)}</td><td><button type="button" data-hey6-action="tax-fix" data-page="${check.page}" ${check.form?`data-form="${check.form}"`:''}>查看</button></td></tr>`).join('')}</tbody></table>`;
  }
  function taxPreviewMarkup(c) {
    const ui=taxUI(c),form=taxForms.find(item=>item.id===ui.preview)||taxForms[2];
    return `<div class="hey10-preview-tabs">${taxForms.map(item=>`<button type="button" data-hey6-action="tax-preview-form" data-form="${item.id}" aria-selected="${item.id===form.id}">${item.name}</button>`).join('')}</div><article class="hey10-tax-paper"><header><p>增值税及附加税费申报</p><h3>${e(form.name)} · ${e(form.detail)}</h3><small>纳税主体：${e(c.values['税务主体'])}　税款所属期：${e(c.values['税务账期'])}　金额单位：元</small></header><table class="hey6-table"><thead><tr><th>项目</th><th>当前填写内容</th><th>数据来源</th></tr></thead><tbody>${form.fields.map(([key,label,type])=>`<tr><td>${e(label)}</td><td data-hey10-preview-value="${e(key)}">${e(taxFieldValue(c.values[key],type))}</td><td>本次填写 · 待财务核定</td></tr>`).join('')}</tbody></table><footer><span>报表状态：待复核</span><span>申报回执：尚未生成</span></footer></article>`;
  }
  function taxReviewMarkup(c) {
    const ui=taxUI(c),checks=taxChecks(c),valid=ui.validation?.signature===taxSignature(c),prior=storage().session.drafts.Y19,same=prior&&taxSignature(c,prior.values)===taxSignature(c);
    return `<div class="hey10-review-grid"><div><small>申报事项</small><strong>增值税及附加税费申报</strong><span>一般纳税人适用</span></div><div><small>当前填写校验</small><strong>${valid?(checks.ready?'填写项通过':'有 '+(checks.total-checks.passed)+' 项待处理'):'待重新校验'}</strong><span>税务口径仍需财务核定</span></div><div><small>草稿版本</small><strong>${same?'第 '+prior.revision+' 版':'有未保存内容'}</strong><span>${same?e(prior.draftId):'保存后生成版本编号'}</span></div><div><small>财务复核</small><strong>${ui.review?'已提交复核':'尚未提交复核'}</strong><span>${ui.review?'接收岗位：财务复核 · 待处理':'准备完整后提交'}</span></div></div><ol class="hey10-filing-status"><li class="active"><b>1</b><span>申报准备<small>${same?'草稿已保存':'填写中'}</small></span></li><li class="${ui.review?'active':''}"><b>2</b><span>财务复核<small>${ui.review?'待处理':'待提交'}</small></span></li><li><b>3</b><span>提交申报<small>待财务确认</small></span></li><li><b>4</b><span>税费缴纳<small>待申报回执</small></span></li></ol>`;
  }
  function taxOverlayMarkup(c) {
    const ui=taxUI(c);if(!ui.overlay)return '';
    let title='',body='',action='';
    if(ui.overlay==='prefill'){
      const selected=taxDeclarationPackages.find(item=>item.id===ui.packageId)||taxDeclarationPackages[0];
      title='读取申报底稿';
      body=`<p class="hey10-modal-intro">选择已登记的财务底稿，核对所属期、版本和取数内容后填写报表。</p><div class="hey10-package-list">${taxDeclarationPackages.map(item=>`<button type="button" data-hey6-action="tax-package-select" data-package="${item.id}" aria-selected="${item.id===selected.id}"><strong>${item.period} · ${item.file}</strong><span>${item.id} · ${item.version}</span>${sceneBadge(item.status,item.status==='已复核'?'success':'warning')}</button>`).join('')}</div><div class="hey10-package-meta"><span>责任岗位：${e(selected.reviewer)}</span><span>${selected.reviewedAt?'复核时间：'+selected.reviewedAt:'复核进度：等待凭证补齐'}</span></div><table class="hey6-table"><thead><tr><th>底稿字段</th><th>预填金额</th><th>来源</th></tr></thead><tbody>${['申报销售额','申报销项税额','申报进项税额','本期应补退税额'].map(key=>`<tr><td>${key}</td><td>${taxFieldValue(selected.values[key],'money')}</td><td>${selected.id}</td></tr>`).join('')}</tbody></table><div class="hey10-modal-notice">读取后将主体设为 ${e(selected.subject)}、所属期设为 ${selected.period}，覆盖当前四张报表的申报字段。原材料和凭证按所选账期读取，业务材料金额不参与申报金额计算。</div>`;
      action=`<button type="button" class="button primary" data-hey6-action="tax-package-apply">使用底稿并填表</button>`;
    }else if(ui.overlay==='filing'){
      const prior=storage().session.drafts.Y19,same=prior&&taxSignature(c,prior.values)===taxSignature(c),valid=ui.validation?.signature===taxSignature(c)&&ui.validation.ready,ready=!!same&&!!valid&&!!ui.review;
      title='提交申报确认';
      body=`<p class="hey10-modal-intro">核对本次报表、草稿版本和财务复核状态。</p><div class="hey10-submission-facts"><div><span>办税主体 / 所属期</span><strong>${e(c.values['税务主体'])} · ${e(c.values['税务账期'])}</strong></div><div><span>当前草稿</span><strong>${same?e(prior.draftId):'当前修改尚未保存'}</strong></div><div><span>填写校验</span><strong>${valid?'填写项通过':'待校验或修正'}</strong></div><div><span>财务复核</span><strong>${ui.review?'待财务处理':'尚未提交复核'}</strong></div><div><span>本期应补（退）税额</span><strong>${taxFieldValue(c.values['本期应补退税额'],'signed-money')}</strong></div><div><span>申报回执</span><strong>尚未生成</strong></div></div><div class="hey10-modal-notice">${ready?'可保存本次提交确认，等待财务完成审核后办理申报。':'请先保存当前草稿、完成填写校验并提交财务复核，再保留提交确认。'}</div><label class="hey10-review-check"><input type="checkbox" aria-label="提交确认已核对" ${c.values['提交确认已核对']?'checked':''} ${ready?'':'disabled'}><span>已核对本次报表与草稿版本，保留提交确认，等待财务审核。</span></label><button type="button" class="hey10-modal-link" data-hey6-action="tax-modal-preview">查看完整报表 →</button>`;
      action=`<button type="button" class="button primary" data-hey6-action="tax-filing-confirm" ${ready&&c.values['提交确认已核对']?'':'disabled'}>保存提交确认</button>`;
    }else{
      title='税费缴纳';
      body=`<div class="hey10-payment-wait">${ico('file-text')}<strong>等待申报回执</strong><p>当前申报仍待财务确认，尚未形成可缴税费记录。</p></div><div class="hey10-submission-facts"><div><span>所属期</span><strong>${e(c.values['税务账期'])}</strong></div><div><span>提交状态</span><strong>${ui.filingIntent?'提交确认已保留 · 待财务审核':'待财务确认'}</strong></div><div><span>申报回执</span><strong>尚未生成</strong></div><div><span>缴款记录</span><strong>暂无</strong></div></div><p class="hey10-modal-intro">取得申报回执后，再核对待缴税费、缴款方式与金额。</p>`;
      action=`<button type="button" class="button primary" data-hey6-action="tax-modal-preview">返回报表预览</button>`;
    }
    return `<div class="hey10-tax-overlay"><section class="hey10-tax-modal" role="dialog" aria-modal="true" aria-labelledby="hey10-tax-modal-title"><header><h2 id="hey10-tax-modal-title">${title}</h2><button type="button" data-hey6-action="tax-modal-close" aria-label="关闭当前税务窗口">${ico('x')}</button></header><div class="hey10-tax-modal-body">${body}</div><footer><button type="button" class="button" data-hey6-action="tax-modal-close">取消，返回当前页面</button>${action}</footer></section></div>`;
  }
  function openTaxOverlay(kind) {
    const c=runtime.case;if(c?.id!=='Y19')return;stopSpeech();c.playing=false;const ui=taxUI(c);ui.overlay=kind;if(kind==='prefill')ui.packageId=taxDeclarationPackages[0].id;if(kind==='filing')c.values['提交确认已核对']=false;
    updateTaxPortal();updateCase();const dialog=runtime.caseDialog.querySelector('.hey10-tax-modal');dialog?.scrollIntoView({block:'nearest',behavior:'smooth'});dialog?.querySelector('button')?.focus();
  }
  function closeTaxOverlay() {
    const c=runtime.case;if(c?.id!=='Y19')return;const ui=taxUI(c),kind=ui.overlay;ui.overlay=null;updateTaxPortal();updateHighlight();runtime.caseDialog.querySelector('[data-hey6-action="'+(kind==='prefill'?'tax-prefill':kind==='filing'?'tax-submit-review':'tax-payment')+'"]')?.focus();
  }
  function applyTaxPackage() {
    const c=runtime.case,ui=taxUI(c),selected=taxDeclarationPackages.find(item=>item.id===ui.packageId);if(!selected)return;
    invalidateSceneConfirmation();c.values={...c.values,'税务主体':selected.subject,'税务账期':selected.period,'申报底稿编号':selected.id,...clone(selected.values),'申报字段已核对':false,'提交确认已核对':false};
    taxMaterialNames.forEach(name=>c.values['材料:'+name]=true);ui.validation=null;ui.review=null;ui.filingIntent=null;ui.overlay=null;ui.form='annex1';
    runtime.caseDialog.querySelectorAll('[data-hey-case-surface] input,[data-hey-case-surface] textarea').forEach(node=>{const key=node.getAttribute('aria-label');if(Object.hasOwn(c.values,key)){if(node.type==='checkbox')node.checked=c.values[key];else node.value=c.values[key];}});
    updateTaxData();setTaxPage('fill');c.step=3;c.lastRevealedStep=-1;c.notice='已读取 '+selected.id+'，请核对四张报表后执行表单校验。';activityEvent('tax_source_read','读取申报底稿',{sourceId:selected.id,version:selected.version,period:selected.period,sourceStatus:selected.status});updateCase();
  }
  function prepareTaxFiling() {
    const c=runtime.case,ui=taxUI(c),prior=storage().session.drafts.Y19;
    if(!c.values['提交确认已核对']||!prior||taxSignature(c,prior.values)!==taxSignature(c)||!ui.validation?.ready||ui.validation.signature!==taxSignature(c)||!ui.review)return;
    const record=activity(),at=activityTime();record.filingConfirmations ??=[];
    const confirmation={id:c.activityId+'-FC'+String(record.filingConfirmations.length+1).padStart(2,'0'),at,draftId:prior.draftId,subject:c.values['税务主体'],period:c.values['税务账期'],signature:taxSignature(c),status:'待财务确认',submitted:false,filingReceipt:null,snapshot:clone(prior.taxDeclaration)};
    record.filingConfirmations.push(clone(confirmation));storage().session.filingConfirmations ??=[];storage().session.filingConfirmations.push(clone(confirmation));ui.filingIntent=clone(confirmation);ui.overlay=null;
    activityEvent('tax_filing_confirmation','保存申报提交确认',{confirmationId:confirmation.id,draftId:prior.draftId,status:'待财务确认',submitted:false,filingReceipt:null});c.notice='提交确认已保存，等待财务审核。';updateTaxPortal();updateCase();
  }
  function sceneDefaults(id,context) {
    if(id==='Y16')return {'表格公式':'=SUM(C2:C9)','汇总金额':'601,480.00','日报复核备注':'重点复核退货单与晚到批次，确认后提交运营主管。'};
    if(id==='Y17')return {'ERP 接收门店':context.store,'ERP 补货数量':String(context.quantity),'ERP 申请原因':'补足安全库存，并核对现有批次与在途数量。','ERP 期望到货日':'2026-11-10'};
    if(id==='Y18')return {'视频字幕':'用心服务每一位顾客','选中片段':'service','视频分辨率':'1080p','视频帧率':'25','视频格式':'MP4','视频画幅':'16:9','视频码率':'12 Mbps',...Object.fromEntries(videoClips.map(c=>['字幕:'+c.id,c.caption]))};
    return {'税务主体':'广东运营中心','税务账期':'2026-10',['材料:'+taxMaterialNames[0]]:true,['材料:'+taxMaterialNames[1]]:true,['材料:'+taxMaterialNames[2]]:true,'税务核查意见':'团购结算单02存在180.00元材料差额，待经办岗位补齐原凭证。',...Object.fromEntries(taxFieldDefinitions.map(field=>[field.key,''])),'申报字段已核对':false,'提交确认已核对':false,'申报底稿编号':''};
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
    const m=taxDataMarkup(c),current=c.ui.tabs.tax||'overview',ui=taxUI(c);if(!m.matched)taxMaterialNames.forEach(name=>c.values['材料:'+name]=false);
    const materials=`<div id="tax-documents" class="lab-target"><div class="hey6-section-title"><h3>申报来源材料</h3><span data-hey6-material-count>${m.matched?'3类材料 · 9份凭证':'3类待补充材料'}</span></div>${taxMaterialNames.map((name,i)=>`<label class="tax-document"><input type="checkbox" aria-label="材料:${e(name)}" ${c.values['材料:'+name]?'checked':''} ${m.matched?'':'disabled'}><span><strong>${e(name)}</strong><small data-hey6-material-version>${e(m.period)} · ${e(m.materialCaption)} · ${m.matched?['5类业务','9份凭证','2项核查事项'][i]:'待补充'}</small></span>${sceneBadge(['业务归集','凭证索引','差异事项'][i])}</label>`).join('')}</div><div id="tax-values" class="lab-target" data-hey6-tax-values>${m.totals}${m.table}</div>`;
    const prepare=`<div id="tax-period" class="lab-target"><div class="hey6-section-title"><div><h2>增值税及附加税费申报</h2><p>一般纳税人适用 · 按月申报</p></div>${sceneBadge('填写中','warning')}</div><div class="hey6-form-grid"><label class="hey6-field">办税主体<input aria-label="税务主体" value="${e(c.values['税务主体'])}" required></label><label class="hey6-field">税款所属期<input type="month" aria-label="税务账期" value="${e(c.values['税务账期'])}" required></label></div><div class="hey10-scope-meta"><span>纳税人识别号：••••••••••••••••••</span><span>来源版本：<strong data-hey6-tax-version>${e(m.version)}</strong></span></div><div class="hey10-prepare-actions"><span>已读取当前账期的来源材料，申报字段待财务核定后填写。</span><div class="hey10-prepare-buttons"><button class="button" type="button" data-hey6-action="tax-prefill">读取申报底稿</button><button class="button primary" type="button" data-hey6-action="tax-page" data-page="fill">我要填表 →</button></div></div></div><div class="hey10-source-heading"><strong>业务核对来源</strong><span>以下为业务与材料金额，不是申报销售额或税额</span></div>${sceneTabs('tax',[['overview','材料总览'],['receipts','凭证核查'],['differences','差异处理']],current)}${scenePanel('tax','overview',current,materials)}${scenePanel('tax','receipts',current,`<div class="hey6-section-title"><h3>业务凭证与材料对应</h3><span>金额单位：元</span></div><div data-hey6-tax-receipts>${m.receipts}</div>`)}${scenePanel('tax','differences',current,`<div class="hey6-section-title"><h3>差异与责任事项</h3><span>保留原记录，补充核查依据</span></div><div data-hey6-tax-differences>${m.differences}</div>`)}<label class="hey6-field">来源核查意见<textarea aria-label="税务核查意见" rows="2">${e(c.values['税务核查意见'])}</textarea></label>`;
    const fill=`<div id="tax-fill" class="lab-target"><div class="hey6-section-title"><div><h2>我要填表</h2><p>先填写附列资料，再核对主表及附加税费</p></div><button type="button" class="button" data-hey6-action="tax-validate">表单校验</button></div><div class="hey10-tax-form-layout"><nav class="hey10-form-directory" aria-label="申报表目录">${taxForms.map(form=>`<button type="button" data-hey6-action="tax-form" data-form="${form.id}" aria-selected="${ui.form===form.id}"><strong>${form.name}</strong><span>${form.detail}</span><small data-hey10-form-state="${form.id}">待填写</small></button>`).join('')}</nav><div class="hey10-form-body">${taxForms.map(form=>taxFormMarkup(c,form)).join('')}</div></div><div class="hey10-prefill-source" data-hey10-prefill-source></div><div class="hey10-form-footer"><button type="button" class="button" data-hey6-action="tax-prefill">读取申报底稿</button><span>申报金额与原业务材料分别保存，修改字段不改变原凭证。</span><button type="button" class="button primary" data-hey6-action="tax-page" data-page="validation">下一步：表单校验</button></div></div>`;
    const validation=`<div id="tax-validation" class="lab-target"><div class="hey6-section-title"><div><h2>表单校验</h2><p>检查填写完整性、来源关联及金额格式</p></div><button type="button" class="button primary" data-hey6-action="tax-validate">开始校验</button></div><div data-hey10-validation-results>${taxValidationMarkup(c)}</div><div class="hey10-form-footer"><button type="button" class="button" data-hey6-action="tax-page" data-page="fill">返回填表</button><button type="button" class="button primary" data-hey6-action="tax-page" data-page="preview">预览报表 →</button></div></div>`;
    const preview=`<div id="tax-preview" class="lab-target"><div class="hey6-section-title"><div><h2>预览申报报表</h2><p>核对当前填写版本与取数依据</p></div>${sceneBadge('待财务复核','warning')}</div><div data-hey10-preview>${taxPreviewMarkup(c)}</div><div class="hey10-form-footer"><button type="button" class="button" data-hey6-action="tax-page" data-page="fill">返回修改</button><button type="button" class="button primary" data-hey6-action="tax-page" data-page="review">继续：提交前复核 →</button></div></div>`;
    const review=`<div id="tax-save" class="lab-target"><div class="hey6-section-title"><div><h2>提交前复核</h2><p>核对草稿版本后，交财务确认税务口径</p></div>${sceneBadge('尚未申报','warning')}</div><div data-hey10-review-summary>${taxReviewMarkup(c)}</div><label class="hey10-review-check"><input type="checkbox" aria-label="申报字段已核对" ${c.values['申报字段已核对']?'checked':''}><span>我已核对本次填写内容与取数依据，交财务进行税务口径复核。</span></label><div class="hey10-review-actions"><button class="button" type="button" data-lab-task="save">保存申报草稿</button><button class="button primary" type="button" data-hey6-action="tax-review">提交财务复核</button><button class="button" type="button" data-hey6-action="tax-submit-review" aria-label="查看提交申报确认">提交申报</button><button class="button" type="button" data-hey6-action="tax-payment" aria-label="查看税费缴纳状态">税费缴纳</button></div><p class="hey10-pending-state" data-hey10-filing-state>提交申报：待财务确认　·　缴款状态：待申报回执</p></div>`;
    return `<div data-hey10-browser-content="portal" ${ui.page==='help'?'hidden':''}><header class="hey10-tax-portal-header"><div class="hey10-portal-wordmark"><strong>电子税务局</strong><span>广东省 · 企业业务</span></div><div class="hey10-portal-account"><span>办税人员 <strong>林悦</strong></span><span>身份：办税员</span><span class="hey10-login-state">已登录</span></div></header><nav class="hey10-portal-menu" aria-label="电子税务局主导航"><button type="button" data-hey6-action="tax-page" data-page="prepare">首页</button><button type="button" class="active" data-hey6-action="tax-page" data-page="prepare">我要办税</button><button type="button" data-hey6-action="tax-page" data-page="review">办税进度</button><button type="button" data-hey6-action="tax-page" data-page="help">操作指引</button></nav><div class="hey10-portal-path">首页 <span>›</span> 我要办税 <span>›</span> 税费申报及缴纳 <span>›</span> 增值税及附加税费申报</div><div class="hey6-tax-layout hey10-tax-layout"><aside class="hey6-app-nav hey10-tax-nav"><strong>申报办理</strong>${taxPages.map(([page,label],index)=>`<button type="button" data-hey6-action="tax-page" data-page="${page}" aria-selected="${ui.page===page}"><span>${index+1}</span>${label}</button>`).join('')}<div class="hey6-nav-note"><small>税款所属期</small><strong data-hey6-tax-period>${e(m.period)}</strong><span>申报回执：尚未生成</span><span>税费缴纳：未进入</span></div></aside><div class="hey6-tax-main hey10-tax-main"><div class="hey10-progress" aria-label="申报步骤">${taxPages.map(([page,label],index)=>`<button type="button" data-hey6-action="tax-page" data-page="${page}" aria-current="${ui.page===page?'step':'false'}"><b>${index+1}</b><span>${label}</span></button>`).join('')}</div>${scenePanel('taxpage','prepare',ui.page,prepare)}${scenePanel('taxpage','fill',ui.page,fill)}${scenePanel('taxpage','validation',ui.page,validation)}${scenePanel('taxpage','preview',ui.page,preview)}${scenePanel('taxpage','review',ui.page,review)}<footer class="hey10-portal-footer"><span data-hey10-draft-state>填写内容尚未保存</span><div><button type="button" class="button" data-hey6-action="tax-save">保存草稿</button><button type="button" class="button" data-hey6-action="tax-page" data-page="review">复核与提交</button></div></footer></div></div></div><section class="hey10-browser-help" data-hey10-browser-content="guide" ${ui.page==='help'?'':'hidden'}><div class="hey10-help-heading"><span>办税服务</span><h2>增值税及附加税费申报填写指引</h2><p>一般纳税人适用 · 网页端</p></div><ol><li><strong>核对所属期</strong><p>从我要办税进入税费申报及缴纳，确认办税主体及申报事项。</p></li><li><strong>核对来源与填写报表</strong><p>对照材料版本核查差异，按附列资料、主表及附加税费逐项填写已确认数据。</p></li><li><strong>校验与预览</strong><p>处理表单问题，预览每张报表，补齐金额口径与取数依据。</p></li><li><strong>保存与复核</strong><p>保存草稿交财务复核，复核完成后才能进入申报确认；取得申报回执后再办理缴款。</p></li></ol><button type="button" class="button primary" data-hey6-action="tax-page" data-page="prepare">返回税费申报</button></section><div data-hey10-overlay-host>${taxOverlayMarkup(c)}</div>`;
  }
  function updateTaxPortal() {
    const c=runtime.case,d=runtime.caseDialog;if(c?.id!=='Y19'||!d)return;const ui=taxUI(c),help=ui.page==='help';
    d.querySelectorAll('[data-hey10-browser-content]').forEach(node=>node.hidden=(node.dataset.hey10BrowserContent==='guide')!==help);
    d.querySelectorAll('[data-hey6-panel="taxpage"]').forEach(node=>node.hidden=node.dataset.tab!==ui.page);
    d.querySelectorAll('.hey10-tax-nav [data-hey6-action="tax-page"]').forEach(node=>node.setAttribute('aria-selected',String(node.dataset.page===ui.page)));
    d.querySelectorAll('.hey10-progress [data-hey6-action="tax-page"]').forEach(node=>node.setAttribute('aria-current',node.dataset.page===ui.page?'step':'false'));
    d.querySelectorAll('[data-hey10-form]').forEach(node=>node.hidden=node.dataset.hey10Form!==ui.form);
    d.querySelectorAll('[data-hey6-action="tax-form"]').forEach(node=>node.setAttribute('aria-selected',String(node.dataset.form===ui.form)));
    d.querySelectorAll('[data-hey6-action="tax-browser-tab"]').forEach(node=>{const active=(node.dataset.page==='help')===help;node.classList.toggle('active',active);node.setAttribute('aria-selected',String(active));if(node.dataset.page!=='help')node.dataset.page=ui.lastPortalPage||'prepare';});
    const address=d.querySelector('[data-hey10-address]');if(address)address.textContent='https://etax.guangdong.chinatax.gov.cn/#/'+(help?'guide/vat':'declaration/vat/'+ui.page+(ui.page==='fill'?'/'+ui.form:''));
    const back=d.querySelector('[data-hey6-action="tax-browser-back"]'),forward=d.querySelector('[data-hey6-action="tax-browser-forward"]');if(back)back.disabled=ui.index===0;if(forward)forward.disabled=ui.index>=ui.history.length-1;
    const checks=taxChecks(c);for(const form of taxForms){const complete=form.fields.filter(([key])=>checks.checks.find(item=>item.id===key)?.ok).length;const label=d.querySelector('[data-hey10-form-state="'+form.id+'"]');if(label)label.textContent=complete===form.fields.length?'填写完整':complete+' / '+form.fields.length+' 项填写';}
    for(const field of taxFieldDefinitions){const label=d.querySelector('[data-hey10-field-state="'+field.key+'"]');if(label)label.textContent=checks.checks.find(item=>item.id===field.key)?.ok?'已填写':'待填写 / 修正';}
    d.querySelectorAll('[data-hey10-linked]').forEach(node=>node.textContent=taxFieldValue(c.values[node.dataset.hey10Linked],'money'));
    const validation=d.querySelector('[data-hey10-validation-results]');if(validation)validation.innerHTML=taxValidationMarkup(c);
    const preview=d.querySelector('[data-hey10-preview]');if(preview)preview.innerHTML=taxPreviewMarkup(c);
    const review=d.querySelector('[data-hey10-review-summary]');if(review)review.innerHTML=taxReviewMarkup(c);
    const prior=storage().session.drafts.Y19,same=prior&&taxSignature(c,prior.values)===taxSignature(c),status=d.querySelector('[data-hey10-draft-state]');if(status)status.textContent=ui.review?'已提交财务复核 · 待处理':same?'草稿第 '+prior.revision+' 版已保存':'填写内容尚未保存';
    const sourcePackage=taxDeclarationPackages.find(item=>item.id===c.values['申报底稿编号']),sourceLabel=d.querySelector('[data-hey10-prefill-source]');if(sourceLabel){sourceLabel.hidden=!sourcePackage;sourceLabel.textContent=sourcePackage?'来源底稿：'+sourcePackage.file+' · '+sourcePackage.version+' · '+sourcePackage.status+(taxFieldDefinitions.some(field=>c.values[field.key]!==sourcePackage.values[field.key])?' · 有手工修改':''):'';}
    const filing=d.querySelector('[data-hey10-filing-state]');if(filing)filing.textContent=(ui.filingIntent?'提交确认已保存，等待财务审核':'提交申报：待财务确认')+' · 缴款状态：待申报回执';
    const host=d.querySelector('[data-hey10-overlay-host]');if(host)host.innerHTML=taxOverlayMarkup(c);
  }
  function setTaxPage(page,{history=true}={}) {
    const c=runtime.case;if(c?.id!=='Y19'||!['help',...taxPages.map(item=>item[0])].includes(page))return;const ui=taxUI(c),changed=page!==ui.page;
    ui.page=page;if(page!=='help')ui.lastPortalPage=page;
    if(history&&changed){ui.history=ui.history.slice(0,ui.index+1);ui.history.push(page);ui.index=ui.history.length-1;activityEvent('tax_page','打开'+(taxPages.find(item=>item[0]===page)?.[1]||'申报填写指引'),{page});}
    updateTaxPortal();updateHighlight();
  }
  function validateTaxForm() {
    const c=runtime.case;if(c?.id!=='Y19')return;const ui=taxUI(c),result=taxChecks(c);invalidateSceneConfirmation();ui.validation={...clone(result),signature:taxSignature(c),at:activityTime()};
    c.notice=result.ready?'填写项校验通过，请预览报表并交财务复核。':'校验发现 '+(result.total-result.passed)+' 项待处理，可点击问题返回对应位置。';activityEvent('tax_validation','执行申报表单校验',{passed:result.passed,total:result.total,ready:result.ready});setTaxPage('validation');updateCase();
  }
  function requestTaxReview() {
    const c=runtime.case;if(c?.id!=='Y19')return;const ui=taxUI(c);
    if(!ui.validation||ui.validation.signature!==taxSignature(c)||!ui.validation.ready){validateTaxForm();return;}
    if(!c.values['申报字段已核对']){setTaxPage('review');c.notice='请先确认本次填写内容与取数依据已核对。';updateCase();return;}
    setTaxPage('review');requestSave();if(c.pending){c.pending.intent='tax-review';c.notice='请确认保存当前申报草稿，并提交财务复核。';updateCase();}
  }
  function sceneSurface(c) {return c.id==='Y16'?sheetSurface(c):c.id==='Y17'?erpSurface(c):c.id==='Y18'?videoSurface(c):taxSurface(c);}
  function setSceneTab(group,tab) {
    const c=runtime.case,d=runtime.caseDialog;if(!c||!d)return;
    if(group==='taxpage'){setTaxPage(tab);return;}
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
    c.info=sceneInfo(c.id,c.context,c.values);updateTaxPortal();updateCase();
  }
  function invalidateSceneConfirmation() {const c=runtime.case;if(c?.pending){c.pending=null;c.notice='内容已修改，请重新核对后保存。';updateConfirmation();runtime.caseDialog.querySelector('[data-hey-case-status]').textContent=c.notice;}}
  function sceneAction(node) {
    const c=runtime.case,d=runtime.caseDialog;if(!c)return;const action=node.dataset.hey6Action;
    if(c.id==='Y19'&&action.startsWith('tax-')){
      const ui=taxUI(c);
      if(action==='tax-prefill'){openTaxOverlay('prefill');return;}
      if(action==='tax-package-select'){if(taxDeclarationPackages.some(item=>item.id===node.dataset.package)){ui.packageId=node.dataset.package;updateTaxPortal();}return;}
      if(action==='tax-package-apply'){applyTaxPackage();return;}
      if(action==='tax-submit-review'){openTaxOverlay('filing');return;}
      if(action==='tax-payment'){openTaxOverlay('payment');return;}
      if(action==='tax-modal-close'){closeTaxOverlay();return;}
      if(action==='tax-modal-preview'){ui.overlay=null;setTaxPage('preview');return;}
      if(action==='tax-filing-confirm'){prepareTaxFiling();return;}
      if(action==='tax-page'||action==='tax-browser-tab'){setTaxPage(node.dataset.page);return;}
      if(action==='tax-browser-back'||action==='tax-browser-forward'){const next=ui.index+(action==='tax-browser-back'?-1:1);if(next>=0&&next<ui.history.length){ui.index=next;setTaxPage(ui.history[next],{history:false});}return;}
      if(action==='tax-browser-refresh'){updateTaxPortal();c.notice='当前页面已刷新，填写内容已保留。';activityEvent('tax_refresh','刷新申报页面',{page:ui.page});updateCase();return;}
      if(action==='tax-form'){if(taxForms.some(form=>form.id===node.dataset.form)){ui.form=node.dataset.form;setTaxPage('fill');}return;}
      if(action==='tax-preview-form'){if(taxForms.some(form=>form.id===node.dataset.form)){ui.preview=node.dataset.form;updateTaxPortal();updateHighlight();}return;}
      if(action==='tax-fix'){if(node.dataset.form)ui.form=node.dataset.form;setTaxPage(node.dataset.page);if(node.dataset.page==='prepare')setSceneTab('tax','overview');return;}
      if(action==='tax-validate'){validateTaxForm();return;}
      if(action==='tax-review'){requestTaxReview();return;}
      if(action==='tax-save'){requestSave();return;}
    }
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
    if(!scenes[id])return;closeDownloads();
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
    if(id==='Y19'){
      const ui=taxUI(runtime.case);
      if(!canResume&&compatible&&prior.taxDeclaration){ui.validation=clone(prior.taxDeclaration.validation);ui.review=clone(prior.taxDeclaration.review);ui.savedSignature=taxSignature(runtime.case);ui.filingIntent=clone((storage().session.filingConfirmations||[]).filter(item=>item.signature===taxSignature(runtime.case)).at(-1)||null);}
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
    if(id==='Y19')updateTaxPortal();
    runtime.caseDialog.showModal();
    runtime.resize=new ResizeObserver(updateHighlight);runtime.resize.observe(surface);
    runtime.caseDialog.addEventListener('scroll',updateHighlight,true);window.addEventListener('resize',updateHighlight);
    updateCase();sync();
  }
  function fieldKey(node,index) {return node.getAttribute('aria-label')||(node.type==='checkbox'?node.parentElement.textContent.trim():'field-'+index);}
  function captureCaseInput(node) {
    const c=runtime.case;if(!c||!node.closest('[data-hey-case-surface]'))return;
    const fields=[...runtime.caseDialog.querySelectorAll('[data-hey-case-surface] input,[data-hey-case-surface] select,[data-hey-case-surface] textarea')];
    const key=fieldKey(node,fields.indexOf(node)),previous=c.values[key];
    c.values[key]=node.type==='checkbox'?node.checked:node.value;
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
    if(c.id==='Y19'){
      const ui=taxUI(c),changed=previous!==c.values[key];
      if(changed&&!['申报字段已核对','提交确认已核对'].includes(key)){ui.validation=null;ui.review=null;ui.filingIntent=null;c.values['提交确认已核对']=false;c.values['申报字段已核对']=false;const confirmation=runtime.caseDialog.querySelector('[aria-label="申报字段已核对"]');if(confirmation)confirmation.checked=false;}
      if(changed&&['税务主体','税务账期'].includes(key)){
        c.values['申报底稿编号']='';
        taxFieldDefinitions.forEach(field=>{c.values[field.key]='';const input=runtime.caseDialog.querySelector('[aria-label="'+field.key+'"]');if(input)input.value='';});
        c.notice='主体或所属期已更改，请重新填写申报字段并校验。';updateTaxData();
      }
      updateTaxPortal();updateHighlight();
      if(key==='提交确认已核对')runtime.caseDialog.querySelector('.hey10-tax-modal [aria-label="提交确认已核对"]')?.focus();
    }
    updateConfirmation();
  }
  function updateHighlight() {
    const c=runtime.case,d=runtime.caseDialog;if(!c||!d?.open)return;
    const surface=d.querySelector('[data-hey-case-surface]'),target=surface.querySelector('#'+c.info.steps[c.step][2]),ring=surface.querySelector('.hey-v3-target-ring');
    const noteId='hey7-explanation-'+c.id;
    surface.querySelectorAll('.hey-v3-current-target').forEach(node=>{node.classList.remove('hey-v3-current-target');const refs=(node.getAttribute('aria-describedby')||'').split(' ').filter(ref=>ref&&ref!==noteId);if(refs.length)node.setAttribute('aria-describedby',refs.join(' '));else node.removeAttribute('aria-describedby');});
    surface.querySelectorAll('.hey7-guided-region').forEach(node=>node.classList.remove('hey7-guided-region'));
    let note=surface.querySelector('[data-hey7-inline-explanation]');
    if(!target||target.closest('[hidden]')||(c.id==='Y19'&&taxUI(c).overlay)){ring.hidden=true;if(note)note.hidden=true;return;}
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
    if(c.lastRevealedStep!==c.step){if(c.id==='Y19')taxUI(c).overlay=null;c.lastRevealedStep=c.step;const target=d.querySelector('#'+step[2]),panels=[];for(let node=target;node&&node!==d;node=node.parentElement){if(node.matches('[data-hey6-panel]'))panels.unshift(node);}for(const panel of panels)setSceneTab(panel.dataset.hey6Panel,panel.dataset.tab);}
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
    return {scene:c.id,actor:actor(),values,context:clone(c.context),amount:changed?null:(c.context.amount??null),status:c.id==='Y19'?'待财务复核':c.id==='Y17'?'待业务复核':c.id==='Y18'?'导出配置待使用':'报告草稿',export:c.id==='Y18'?{resolution:values['视频分辨率'],fps:Number(values['视频帧率']),format:values['视频格式'],ratio:values['视频画幅'],bitrate:values['视频码率'],duration:36}:null,timeline:c.id==='Y18'?videoClips.map(clip=>({...clone(clip),caption:values['字幕:'+clip.id]??clip.caption})):null,workbook:c.id==='Y16'?{date:'2026-11-07',rows:sheetRows(),netCents:sheetRows().reduce((sum,row)=>sum+row.net,0),formula:values['表格公式']}:null,taxSnapshot:tax?{period:tax.period,subject:values['税务主体'],matched:tax.matched,sourceVersion:tax.matched?tax.data.version:null,ledgerCents:tax.total,documentCents:tax.documents,differenceCents:tax.matched?tax.total-tax.documents:null}:null,taxDeclaration:tax?taxDeclarationSnapshot(c,values):null};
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
    if(c.id==='Y19')entries=[['主体',d.values['税务主体']],['税款所属期',d.values['税务账期']],['申报事项',d.taxDeclaration.type],['已核对材料',taxMaterialNames.filter(name=>d.values['材料:'+name]===true).length+' / 3'],['业务材料差额',sceneMoney(d.taxSnapshot.differenceCents)],['填写校验',d.taxDeclaration.validation?(d.taxDeclaration.validation.ready?'填写项通过，税务口径待财务核定':'仍有待处理项目'):'尚未校验'],['后续状态',c.pending.intent==='tax-review'?'保存并提交财务复核':'保存草稿，待财务复核']];
    box.innerHTML=`<h4>${c.id==='Y18'?'确认保存导出配置':'确认保存草稿'}</h4><dl>${entries.map(([key,value])=>`<div><dt>${e(key)}</dt><dd>${e(value??'待核对')}</dd></div>`).join('')}</dl><div>${button('返回修改','cancel-save')}${button(c.id==='Y18'?'确认保存配置':c.pending.intent==='tax-review'?'确认保存并提交复核':'确认保存草稿','confirm-save',true)}</div>`;
  }
  function confirmSave() {
    const c=runtime.case;if(!c?.pending)return;
    if(c.actor!==actor()){closeCase(false);runtime.status='账户已切换，请重新打开场景。';sync();return;}
    if(c.id==='Y17'&&JSON.stringify(SenlyDesktopV2.businessContext())!==JSON.stringify(c.context)){c.pending=null;c.notice='业务参数已更新，请关闭后重新打开场景核对。';updateCase();return;}
    const reviewIntent=c.pending.intent==='tax-review';
    const current=readDraft();if(!current)return;
    if(JSON.stringify(current)!==c.pending.signature){c.pending=null;c.notice='参数已修改，请重新核对后保存。';updateCase();return;}
    current.savedAt=new Date().toISOString();
    const record=activity(),revision=(record?.draftVersions.length||0)+1;
    current.draftId=(record?.id||c.activityId)+'-D'+String(revision).padStart(2,'0');current.sessionId=c.activityId;current.revision=revision;
    if(c.id==='Y19'&&reviewIntent){const ui=taxUI(c);ui.review={status:'待财务复核',draftId:current.draftId,requestedAt:current.savedAt,requester:c.actor,signature:taxSignature(c,current.values)};current.taxDeclaration.review=clone(ui.review);current.taxDeclaration.status='待财务复核';}
    storage().session.drafts[c.id]=current;c.values=clone(current.values);
    if(record){record.draftId=current.draftId;record.draftSnapshot=clone(current);record.draftVersions.push({id:current.draftId,revision,savedAt:current.savedAt,status:current.status,snapshot:clone(current)});record.status='已保存草稿';record.outcome=current.status;activityEvent('draft_saved','保存'+current.status,{draftId:current.draftId,revision,status:current.status});}
    if(c.id==='Y19'&&reviewIntent)activityEvent('tax_review_requested','提交申报草稿供财务复核',{draftId:current.draftId,status:'待财务复核',submitted:false,filingReceipt:null});
    save();c.pending=null;
    if(c.id==='Y19')updateTaxPortal();
    c.notice=c.id==='Y18'?'导出配置已保存。可在剪映中按此配置导出。':c.id==='Y19'?(reviewIntent?'申报草稿已提交财务复核，等待处理。':'申报准备草稿已保存，待财务复核。'):c.id==='Y17'?'申请草稿已保存，待业务复核。':'经营报告草稿已保存。';updateCase();
  }
  function addMessage(role,text) {const m=storage().session.messages;m.push({role,text,at:new Date().toISOString()});if(m.length>24)m.splice(0,m.length-24);save();}
  function sendText(text,fromVoice=false) {
    text=String(text||'').trim();if(!text)return;
    addMessage('user',text);if(runtime.case)recordQuestion(text,fromVoice?'voice':'text');let reply='当前还没有连接对话服务。可以打开工作场景，跟随讲解完成核对。';
    if(/^(停止|暂停|停一下)/.test(text)){stop('已停止');reply='已停止讲解。';}
    else if(runtime.case?.id==='Y17'&&/(?:补货|数量)[^\d]{0,5}(\d+)/.test(text)){const match=text.match(/(?:补货|数量)[^\d]{0,5}(\d+)/),input=runtime.caseDialog.querySelector('[aria-label="ERP 补货数量"]');input.value=match[1];captureCaseInput(input);requestSave();reply='数量已填写到草稿，请核对商品、门店和数量后确认保存。';}
    else if(runtime.case?.id==='Y19'&&/提交.*复核/.test(text)){requestTaxReview();reply=runtime.case.notice;}
    else if(runtime.case?.id==='Y19'&&/提交申报|扣款|缴款|缴纳/.test(text)){runtime.case.step=6;runtime.case.lastRevealedStep=-1;updateCase();reply='当前申报尚待财务复核，申报回执尚未生成。请先确认草稿与复核结果，再办理申报和缴款。';}
    else if(runtime.case?.id==='Y19'&&/校验/.test(text)){runtime.case.step=4;runtime.case.lastRevealedStep=-1;validateTaxForm();reply=runtime.case.notice;}
    else if(runtime.case&&/保存|提交|导出/.test(text)){requestSave();reply=runtime.case.id==='Y19'?'请核对申报准备草稿的字段、来源与状态，再确认保存。':'请核对保存内容，再点击确认；当前没有提交到外部系统。';}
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
    const rules={Y16:[[/公式|合计|汇总|求和/,1],[/图表|图形|对比/,2],[/退货|门店|数据|差异/,0]],Y17:[[/审批|回执|请求|重复/,2],[/商品|数量|库存|批次/,1],[/门店|来源|接收/,0]],Y18:[[/字幕|文字|描边/,2],[/顺序|片段|时间线|音轨/,1],[/素材|授权|文件/,0]],Y19:[[/预览|报表查看/,5],[/复核|确认/,6],[/主表|附表|附列|填表|税额|申报字段/,3],[/差额|差异|金额|凭证/,2],[/材料|文件|缺少/,1],[/主体|账期|月份|所属期/,0]]};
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
    closeCase(false,!samePage);closeAssistant();closeDownloads();stop('随时可以开始');runtime.resumeCase=resume;document.body.classList.remove('hey-v3-active');runtime.page=null;
    runtime.response='告诉我你想完成什么，我会陪你一步步处理。';runtime.actor=null;
  }
  document.addEventListener('click',event=>{
    const sceneControl=event.target.closest('[data-hey-case-surface] [data-hey6-action]');if(sceneControl&&runtime.case){event.preventDefault();event.stopImmediatePropagation();sceneAction(sceneControl);return;}
    const lab=event.target.closest('[data-hey-case-surface] [data-lab-task]');
    if(lab&&runtime.case){event.preventDefault();event.stopImmediatePropagation();if(lab.dataset.labTask==='sum'){const formula=runtime.caseDialog.querySelector('[aria-label="表格公式"]');if(formula.value.replace(/\s/g,'').toUpperCase()!=='=SUM(C2:C9)'){runtime.case.notice='请先核对公式范围，当前合计应使用 =SUM(C2:C9)。';updateCase();return;}const n=runtime.caseDialog.querySelector('[aria-label="汇总金额"]'),total=sheetRows().reduce((sum,row)=>sum+row.net,0);n.value=(total/100).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});captureCaseInput(n);runtime.case.notice='合计金额：'+sceneMoney(total);runtime.caseDialog.querySelector('[data-hey6-formula-status]').textContent='公式已核对 · 8家门店';updateCase();}else if(lab.dataset.labTask==='media'){runtime.case.notice='素材已选中，可以继续核对时间线。';lab.classList.toggle('selected');updateCase();}else requestSave();return;}
    const t=event.target.closest('[data-hey-v3]');if(!t)return;event.preventDefault();event.stopImmediatePropagation();
    const action=t.dataset.heyV3;
    if(action==='download-desktop')openDownloads();
    else if(action==='close-download')closeDownloads();
    else if(action==='download-platform'){if(desktopDownloads[t.dataset.platform]){runtime.downloadPlatform=t.dataset.platform;renderDownloads();runtime.downloadDialog.querySelector('[aria-selected="true"]')?.focus();}}
    else if(action==='download-guide')downloadClientGuide();
    else if(action==='download-package')downloadClientPackage();
    else if(action==='case')openCase(t.dataset.scene);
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
  document.addEventListener('keydown',event=>{if(event.key==='Escape'&&runtime.downloadDialog?.open){event.preventDefault();event.stopImmediatePropagation();closeDownloads();return;}if(runtime.case?.id==='Y19'&&taxUI(runtime.case).overlay){if(event.key==='Escape'){event.preventDefault();event.stopImmediatePropagation();closeTaxOverlay();return;}if(event.key==='Tab'){const items=[...runtime.caseDialog.querySelectorAll('.hey10-tax-modal button:not(:disabled),.hey10-tax-modal input:not(:disabled)')],first=items[0],last=items.at(-1);if(event.shiftKey&&document.activeElement===first){event.preventDefault();last?.focus();}else if(!event.shiftKey&&document.activeElement===last){event.preventDefault();first?.focus();}}}if(event.key==='Escape'&&(runtime.caseDialog?.open||runtime.assistantDialog?.open)){event.preventDefault();event.stopImmediatePropagation();runtime.caseDialog?.open?closeCase():closeAssistant();}},true);
  document.addEventListener('visibilitychange',()=>{if(document.hidden&&(runtime.recognition||runtime.speech||runtime.case?.playing))stop('页面已离开，语音已停止。');});
  window.addEventListener('pagehide',()=>stop('语音已停止'));
  return {render,mount,open,dispose,openCase,captureCaseInput,recentActivity,clientDownloads:()=>clone(desktopDownloads),clientGuide,sceneEvidence:()=>({stores:clone(sheetRows()),clips:clone(videoClips),taxPeriods:clone(taxPeriods)}),declarationEvidence:()=>clone(taxDeclarationPackages),drafts:()=>clone(storage().session.drafts),state:()=>runtime};
})();
window.SenlyHeyV3=SenlyHeyV3;
