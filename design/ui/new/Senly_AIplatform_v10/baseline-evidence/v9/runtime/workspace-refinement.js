'use strict';
const WorkspaceRefinement={
  recognition:null,listening:false,keys:new Set(),shortcutAt:0,panel:null,voiceRoute:null,
  root(){let node=active;const visited=new Set();while(node.parent){if(visited.has(node.screen_id))throw new Error('页面父级存在循环');visited.add(node.screen_id);node=byId[node.parent];if(!node)throw new Error('页面父级不存在');}return ['H01','W01','W02'].includes(node.screen_id)?byId.W01:node;},
  mount(){
    content.dataset.module=SenlyExperienceV3.moduleRoot();
    const headImage=document.querySelector('.brand-head img');if(headImage)headImage.src='assets/master/ip-head.png';
    if(typeof SenlyNavigationV7==='undefined'){
    if(!/^[AS]/.test(active.screen_id)||active.screen_id==='S04')content.querySelectorAll('.section-nav').forEach(node=>node.remove());
    if(active.screen_id==='F02')content.querySelector('.studio-tabs')?.remove();
    const chain=[];let current=active;while(current){chain.unshift(current);current=current.parent?byId[current.parent]:null;}
    if(SenlyExperienceV3.activeNav()==='A01'&&chain[0]?.screen_id!=='A01')chain.unshift(byId.A01);
    const title=content.querySelector('h1');
    if(title&&active.screen_id!=='H01'){
      const holder=title.closest('.title-group')||title.parentElement;holder.classList.add('heading-with-path');holder.querySelector('.back-link')?.remove();
      const path=document.createElement('nav');path.className='page-breadcrumb';path.setAttribute('aria-label','页面层级');path.innerHTML=chain.map((p,i)=>i===chain.length-1?`<span aria-current="page">${esc(p.name)}</span>`:link(p.screen_id,p.name,'')).join('<span aria-hidden="true">/</span>');title.after(path);
    }
    const secondary=SenlyExperienceV3.secondaryHtml(),heading=content.querySelector('.page-head,.home-hero,.personal-welcome,.login-card,.system-state');if(secondary){if(heading)heading.insertAdjacentHTML('afterend',secondary);else content.insertAdjacentHTML('afterbegin',secondary);}
    if(active.screen_id==='F02'&&title)title.textContent=WorkflowStudio.documentName;
    }
    content.querySelectorAll('.message-assistant').forEach((message,index)=>{if(saved.messages[index]?.kind==='product-agent'||message.querySelector('.agent-process'))return;const details=document.createElement('details');details.className='agent-process';details.innerHTML=`<summary><span class="tiny-dot"></span>Agent 处理过程 <span>已完成 · 4 个步骤</span></summary><ol>${[['理解工作目标','确认门店、日期与资料范围'],['选择岗位能力','经营查询、知识检索与库存核查'],['读取业务资料','关联当前有效资料与来源记录'],['整理工作结果','生成答复并保留后续操作入口']].map(([name,description],i)=>`<li><span>${i+1}</span><div><strong>${name}</strong><p>${description}</p></div><small>完成</small></li>`).join('')}</ol><a href="#R05" class="text-button">查看执行链路</a>`;message.querySelector('.assistant-identity')?.after(details);});
    const walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT),nodes=[];while(walker.nextNode())nodes.push(walker.currentNode);nodes.forEach(node=>{if(node.parentElement.closest('script,style,.cm-editor,pre,code'))return;node.nodeValue=node.nodeValue.replace(/桌面助手/g,'HeySenly').replace(/Alt \+ Space/g,'Ctrl + S + H');});
    this.mountFocus();
    this.syncLauncher();
  },
  syncLauncher(){
    const available=typeof active!=='undefined' && /^Y(0[1-9]|1\d|20|21)$/.test(active.screen_id);
    document.body.classList.toggle('hey-launcher-page',available);
    const current=document.querySelector('#hey-launcher');
    if(!available){current?.remove();return;}
    const label=document.querySelector('[data-hey-v3-page]')?'回到 HeySenly 语音输入':'打开 HeySenly 语音助手';
    if(current){current.setAttribute('aria-label',label);return;}
    const button=document.createElement('button');button.id='hey-launcher';button.type='button';button.className='button';button.dataset.action='hey-v3-open';button.setAttribute('aria-label',label);button.innerHTML='<img src="'+assetUrl('assets/master/ip-head.png')+'" alt="">HeySenly <kbd>Ctrl S H</kbd>';document.body.append(button);
  },
  syncSidebarPreference(){
    saved.desktopUi??={};
    saved.desktopUi.focus??={};saved.desktopUi.side??={};
    if(typeof saved.desktopUi.sidebarCollapsed==='boolean')document.body.classList.toggle('compact',saved.desktopUi.sidebarCollapsed);
    const expanded=innerWidth<=960?document.body.classList.contains('mobile-open'):!document.body.classList.contains('compact');
    const button=document.querySelector('#menu');
    if(button){button.setAttribute('aria-expanded',String(expanded));button.setAttribute('aria-label',expanded?'收起全局菜单':'展开全局菜单');}
  },
  toggleSidebar(){
    if(innerWidth<=960)document.body.classList.toggle('mobile-open');
    else{saved.desktopUi??={};saved.desktopUi.sidebarCollapsed=document.body.classList.toggle('compact');persist();}
    this.syncSidebarPreference();
  },
  mountFocus(){
    this.syncSidebarPreference();
    const id=active.screen_id,eligible=['K04','K11','F02'].includes(id);
    const enabled=eligible&&(saved.desktopUi.focus[id]??['K11','F02'].includes(id));
    const sideVisible=saved.desktopUi.side[id]??id==='F02';
    document.body.classList.toggle('workspace-focus',enabled);
    document.body.classList.toggle('workspace-side-visible',sideVisible);
    if(!eligible)return;
    const actions=content.querySelector('.page-head .actions');
    if(!actions)return;
    const controls=document.createElement('div');controls.className='workspace-focus-controls';
    controls.innerHTML='<button type="button" class="button" data-action="workspace-focus" aria-pressed="'+enabled+'">'+(enabled?'退出专注':'专注模式')+'</button>'+
      (enabled?'<button type="button" class="button" data-action="workspace-side" aria-expanded="'+sideVisible+'">'+(id==='F02'?'节点库':'参考信息')+'</button>':'');
    actions.append(controls);
  },
  createPanel(){
    const prefs=SenlyDesktopV2.state().voice,panel=document.createElement('aside');
    panel.id='heysenly-panel';panel.hidden=true;panel.setAttribute('aria-label','HeySenly 语音助手');
    panel.innerHTML='<div class="hey-header"><img src="assets/master/ip-head.png" alt="HeySenly"><strong>HeySenly</strong><button class="icon-button" data-action="hey-close" aria-label="关闭 HeySenly">'+icon('x')+'</button></div>'+
      '<div class="hey-toolbar"><strong>语音交互</strong><label><input type="checkbox" id="hey-auto-read"'+(prefs.autoRead?' checked':'')+'> 自动朗读答复</label></div>'+
      '<div class="hey-mode-row"><label>输入模式<select id="hey-voice-mode" aria-label="语音输入模式"><option value="dictation"'+(prefs.mode==='dictation'?' selected':'')+'>短句输入</option><option value="conversation"'+(prefs.mode==='conversation'?' selected':'')+'>持续会话</option></select></label><span id="hey-mic-state" class="pill">麦克风关闭</span><span id="hey-recording-clock"></span></div>'+
      '<form id="hey-form" data-studio-form><label class="field">工作目标<textarea id="hey-transcript" rows="3" required placeholder="输入工作目标，或使用语音输入"></textarea></label>'+
      '<div class="hey-buttons"><button type="button" class="button" data-action="hey-listen" aria-pressed="false">'+icon('mic')+'语音输入</button>'+btn('结束录音','hey-stop-listening')+'<button type="submit" class="button primary">发送目标</button></div>'+
      '<div id="hey-critical-preview" class="hey-critical-preview" hidden></div></form>'+
      '<div id="hey-response" class="hey-response" aria-live="polite">描述工作目标，我会结合当前页面提供操作指引。</div><div id="hey-goal-actions" class="actions"></div>'+
      '<div class="hey-buttons hey-output"><span>语音输出</span><button type="button" class="button" data-action="hey-speak">'+icon('volume-2')+'朗读答复</button>'+btn('停止朗读','hey-stop-speaking')+'</div>'+
      '<p id="hey-voice-status" role="status">等待输入</p>'+
      '<details class="voice-engine-info"><summary>语音与转写设置</summary><p>短句输入最长 30 秒；持续会话最长 2 分钟，由你主动开启。关闭面板、离开页面或锁屏后停止录音。转写可编辑，关键参数需要确认。</p>'+link('Y20','查看转写与会话记录','text-button')+'</details>'+
      '<small>Ctrl + S + H 在当前网页唤起 · Esc 停止语音</small>';
    this.panel=panel;document.body.append(panel);
  },
  mountVoice(){
    if(!this.panel)this.createPanel();
    const inline=active.screen_id.startsWith('Y'),wasInline=this.panel.classList.contains('hey-inline');
    this.panel.classList.toggle('hey-inline',inline);
    if(inline){
      const host=content.querySelector('.guide-panel,.assistant-panel');
      if(host){const before=host.querySelector('.guide-card,.assistant-welcome');if(before)before.before(this.panel);else host.append(this.panel);}
      else{const nav=content.querySelector('.persistent-secondary');if(nav)nav.after(this.panel);else content.prepend(this.panel);}
      this.panel.hidden=false;
    }else{document.body.append(this.panel);if(wasInline)this.panel.hidden=true;}
    if(this.voiceRoute!==active.screen_id){
      this.closeAudio('离开当前语音会话');
      this.voiceRoute=active.screen_id;
      this.status('麦克风关闭 · 点击语音输入开始');
    }
    if(active.screen_id==='Y01'){
      content.querySelector('#assistant-chat')?.remove();
      const welcome=content.querySelector('.assistant-welcome h2'),role=content.querySelector('.assistant-welcome .muted');
      if(welcome)welcome.textContent='你好，'+SenlyDesktopV2.state().task.employee;
      if(role&&typeof SenlyBusinessV2!=='undefined')role.textContent=SenlyBusinessV2.context().workspace+' · '+({employee:'员工工作台',developer:'开发工作台',governance:'治理工作台'})[SenlyBusinessV2.context().workbench];
    }
    const scenario=SenlyDesktopV2.scenario(active.screen_id);
    if(scenario){
      const state=SenlyFeatures.labState();
      document.querySelector('#hey-response').textContent=state.done?'当前工作已完成，可以查看工作记录。':
        state.authStatus==='paused'?'指导已暂停。原窗口与授权仍有效时，可以继续。':
        state.authStatus==='revoked'?'授权已撤销。请先确认当前窗口和使用范围。':
        state.authStatus==='expired'?'授权已到期。请重新确认当前范围。':
        !state.authorized?'确认当前窗口与用途后开始指导。':scenario.steps[state.step][1];
    }
    if(SenlyDesktopV2.state().device.locked){
      document.querySelector('#hey-response').textContent='会话已锁定，麦克风与本地输入均已停止。';
      document.querySelector('#hey-transcript').value='';
    }
    this.updateMic();
  },
  open(){if(typeof SenlyHeyV3!=='undefined')return SenlyHeyV3.open();if(!this.panel)this.createPanel();this.panel.hidden=false;document.querySelector('#hey-transcript').focus();},
  updateMic(){
    if(!this.panel)return;
    const button=this.panel.querySelector('[data-action="hey-listen"]'),badge=this.panel.querySelector('#hey-mic-state');
    button.setAttribute('aria-pressed',String(this.listening));
    badge.textContent=this.listening?'麦克风开启':'麦克风关闭';
    badge.className='pill'+(this.listening?' green':'');
    this.panel.querySelector('[data-action="hey-stop-listening"]').disabled=!this.listening;
    if(!this.listening)this.panel.querySelector('#hey-recording-clock').textContent='';
  },
  finishRecording(reason){
    clearTimeout(this.voiceLimit);clearInterval(this.voiceClock);this.voiceLimit=null;this.voiceClock=null;
    if(this.voiceSession){SenlyDesktopV2.recordVoiceSession(this.voiceSession,reason);this.voiceSession=null;}
    this.listening=false;this.updateMic();
  },
  stopSpeaking(reason='员工停止朗读'){
    const session=this.ttsSession;this.ttsSession=null;
    if('speechSynthesis'in window)speechSynthesis.cancel();
    if(session)SenlyDesktopV2.recordVoiceSession(session,reason);
  },
  closeAudio(reason='语音已停止'){
    const recognition=this.recognition;this.recognition=null;
    if(recognition){try{recognition.abort();}catch{}}
    this.finishRecording(reason);this.stopSpeaking(reason);this.recordingEndReason=null;
  },
  close(){
    if(!this.panel)return;
    if(!this.panel.classList.contains('hey-inline'))this.panel.hidden=true;
    this.closeAudio();this.status('麦克风与朗读均已停止');
  },
  status(message){const node=document.querySelector('#hey-voice-status');if(node)node.textContent=message;},
  markDraftChanged(){
    this.reviewSource=null;this.reviewFields=null;
    const preview=document.querySelector('#hey-critical-preview');
    if(preview){preview.hidden=true;preview.innerHTML='';}
  },
  listen(){
    if(this.listening)return;
    const device=SenlyDesktopV2.state().device;
    if(device.locked){this.status('会话已锁定，请先确认本人会话');return;}
    if(!device.online||navigator.onLine===false){this.status('设备离线，文字输入仍可编辑');return;}
    const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(!Recognition){this.status('语音输入暂不可用，请输入文字');return;}
    this.stopSpeaking('语音输入打断朗读');
    const mode=document.querySelector('#hey-voice-mode').value,options=SenlyDesktopContract.voiceOptions(mode),recognition=new Recognition();
    this.recognition=recognition;this.listening=true;this.recordingEndReason=null;
    recognition.lang=options.lang;recognition.continuous=options.continuous;recognition.interimResults=options.interimResults;
    const original=document.querySelector('#hey-transcript').value;
    const s=SenlyDesktopV2.state();
    this.voiceSession={id:SenlyDesktopV2.id('VOICE'),taskId:s.task.id,employeeId:s.task.employeeId,mode,startedAt:Date.now()};
    this.markDraftChanged();this.updateMic();this.status('正在连接麦克风…');
    recognition.onstart=()=>{
      if(this.recognition!==recognition)return;
      this.voiceSession.startedAt=Date.now();
      this.status(mode==='conversation'?'持续会话已开启，点击结束录音或发送本次目标':'短句输入中，静音后自动结束');
      this.voiceClock=setInterval(()=>{
        const node=document.querySelector('#hey-recording-clock');if(node&&this.voiceSession)node.textContent=Math.floor((Date.now()-this.voiceSession.startedAt)/1000)+' / '+(options.maxDurationMs/1000)+' s';
      },500);
      this.voiceLimit=setTimeout(()=>this.stopListening('已达到本次录音时限'),options.maxDurationMs);
    };
    recognition.onresult=event=>{
      if(this.recognition!==recognition)return;
      const value=original+Array.from(event.results).map(result=>result[0].transcript).join('');
      document.querySelector('#hey-transcript').value=value;
      SenlyDesktopV2.state().voice.latestTranscript=value;persist();this.markDraftChanged();
    };
    recognition.onerror=event=>{
      if(this.recognition!==recognition)return;
      const labels={'not-allowed':'麦克风权限未获得，可调整权限后重试或输入文字','service-not-allowed':'当前语音服务未获得使用权限','audio-capture':'未找到可用麦克风','no-speech':'未识别到语音，可以再次开始','network':'语音连接中断，已识别文字保留','aborted':'录音已停止'};
      this.recordingEndReason=labels[event.error]||'语音识别未完成：'+event.error;
      this.status(this.recordingEndReason);
    };
    recognition.onend=()=>{
      if(this.recognition!==recognition)return;
      this.recognition=null;
      const reason=this.recordingEndReason||'识别已结束，可编辑文字后发送';
      this.recordingEndReason=null;this.finishRecording(reason);this.status(reason);
    };
    try{recognition.start();}catch(error){
      this.recognition=null;this.finishRecording('识别未能启动');
      this.status('麦克风未能启动，请重试或输入文字');
    }
  },
  stopListening(reason='录音已结束，可编辑文字后发送'){
    if(!this.recognition){this.finishRecording(reason);this.status(reason);return;}
    this.recordingEndReason=reason;
    try{this.recognition.stop();}catch{this.closeAudio(reason);}
    this.status(reason);
  },
  speak(){
    if(!('speechSynthesis'in window)){this.status('语音播放暂不可用');return;}
    if(SenlyDesktopV2.state().device.locked){this.status('会话已锁定');return;}
    this.closeAudio('朗读前停止麦克风');
    const utterance=new SpeechSynthesisUtterance(document.querySelector('#hey-response').textContent);
    utterance.lang='zh-CN';const s=SenlyDesktopV2.state();
    utterance.onstart=()=>{this.ttsSession={id:SenlyDesktopV2.id('VOICE-TTS'),taskId:s.task.id,employeeId:s.task.employeeId,mode:'tts',startedAt:Date.now()};this.status('正在朗读 · 可随时停止');};
    utterance.onend=()=>{if(this.ttsSession){SenlyDesktopV2.recordVoiceSession(this.ttsSession,'朗读完成');this.ttsSession=null;}this.status('朗读完成');};
    utterance.onerror=event=>{if(this.ttsSession){SenlyDesktopV2.recordVoiceSession(this.ttsSession,'朗读中断');this.ttsSession=null;}if(event.error!=='canceled'&&event.error!=='interrupted')this.status('朗读未完成：'+event.error);};
    speechSynthesis.speak(utterance);
  },
  numberFromSpeech(value){
    if(/^\d+(?:\.\d+)?$/.test(value))return value;
    const digits={'零':0,'〇':0,'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9},units={'十':10,'百':100,'千':1000,'万':10000};
    let result=0,current=0;
    for(const char of value){if(Object.hasOwn(digits,char))current=digits[char];else if(units[char]){if(units[char]===10000){result=(result+current)*10000;current=0;}else{result+=(current||1)*units[char];current=0;}}else return '';}
    return String(result+current);
  },
  criticalFields(text){
    const fields=[],quantity=text.match(/(\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+)\s*(盒|瓶|片|支|袋|件|个|台|套)/);
    const amount=text.match(/[¥￥]\s*(\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+)/)||text.match(/(\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百千万]+)\s*元/);
    const context=SenlyDesktopV2.businessContext();
    if(/补货|药品|商品/.test(text)){
      const product=context.product&&text.includes(context.product)?context.product:(text.match(/补货(?:商品)?[：:\s]*([^\d零〇一二两三四五六七八九十百千万，。；\s]+)/)?.[1]||'');
      fields.push({key:'product',label:'药品 / 商品',value:product});
    }
    const store=context.store&&text.includes(context.store)?context.store:(text.match(/([\u4e00-\u9fa5]{2,18}店)/)?.[1]?.replace(/^(请|给|为)/,'')||'');
    if(store)fields.push({key:'store',label:'门店',value:store});
    if(quantity){fields.push({key:'quantity',label:'数量',value:this.numberFromSpeech(quantity[1])});fields.push({key:'unit',label:'单位',value:quantity[2]});}
    if(amount)fields.push({key:'amount',label:'金额（元）',value:this.numberFromSpeech(amount[1])});
    const recipient=text.match(/(?:发送给|发送到|发给|交给|接收人(?:是|为|：|:)?)[\s：:]*([^，。；\n]+)/)?.[1];
    if(recipient)fields.push({key:'recipient',label:'接收对象',value:recipient});
    return fields;
  },
  submitGoal(){
    const textarea=document.querySelector('#hey-transcript');
    if(!textarea.reportValidity())return;
    this.closeAudio('发送前停止录音');
    const question=textarea.value.trim();if(!question)return;
    const fields=this.criticalFields(question),preview=document.querySelector('#hey-critical-preview');
    if(fields.length&&this.reviewSource!==question){
      this.reviewSource=question;this.reviewFields=fields;preview.hidden=false;
      preview.innerHTML='<strong>发送前核对关键字段</strong><p>请编辑识别有误的内容，并逐项确认。</p>'+
        fields.map(field=>'<div class="hey-critical-row"><label class="field">'+field.label+'<input data-voice-critical="'+field.key+'" value="'+esc(field.value)+'" required></label><label><input type="checkbox" data-voice-confirm="'+field.key+'"> 已核对</label></div>').join('');
      this.status('关键字段尚未确认，请核对后再次发送');return;
    }
    const confirmed={};
    if(fields.length){
      for(const field of this.reviewFields){
        const input=preview.querySelector('[data-voice-critical="'+field.key+'"]'),check=preview.querySelector('[data-voice-confirm="'+field.key+'"]');
        if(!input.reportValidity()||!check.checked){this.status('请逐项确认关键字段');return;}
        confirmed[field.key]=input.value.trim();
      }
      const validation=SenlyDesktopContract.validateVoice(confirmed);
      if(!validation.ok){this.status(validation.errors.join('；'));return;}
    }
    SenlyDesktopV2.storeVoiceDraft(question,confirmed,true);
    const scenario=SenlyDesktopV2.scenario(active.screen_id),state=scenario?SenlyFeatures.labState():null;
    const reply=fields.length?'工作目标与关键字段已保存为草稿。请核对目标窗口与使用范围，再继续当前工作。':
      scenario?(state.authorized?scenario.steps[state.step][1]:'请先确认当前窗口与有效授权。已保存本次工作目标。'):
      '已保存工作目标：'+question+'。可以核对目标窗口、选择岗位能力，或继续编辑这份草稿。';
    document.querySelector('#hey-response').textContent=reply;
    document.querySelector('#hey-goal-actions').innerHTML=link('Y20','查看目标与转写','text-button');
    this.status('目标已保存 · 麦克风关闭');
    if(document.querySelector('#hey-auto-read').checked)this.speak();
  }
};
document.addEventListener('click',event=>{
  const action=event.target.closest('[data-action]')?.dataset.action;
  if(action==='hey-open'||action==='hey-v3-open')SenlyHeyV3.open();
  if(action==='hey-close')WorkspaceRefinement.close();
  if(action==='hey-listen')WorkspaceRefinement.listen();
  if(action==='hey-stop-listening')WorkspaceRefinement.stopListening();
  if(action==='hey-speak')WorkspaceRefinement.speak();
  if(action==='hey-stop-speaking'){WorkspaceRefinement.stopSpeaking();WorkspaceRefinement.status('朗读已停止');}
  if(action==='workspace-focus'){
    saved.desktopUi??={focus:{},side:{}};
    const id=active.screen_id,current=saved.desktopUi.focus[id]??['K11','F02'].includes(id);
    saved.desktopUi.focus[id]=!current;persist();render();
  }
  if(action==='workspace-side'){
    const id=active.screen_id;saved.desktopUi.side[id]=!(saved.desktopUi.side[id]??id==='F02');persist();render();
  }
});
document.addEventListener('change',event=>{
  if(event.target.id==='hey-auto-read'){
    SenlyDesktopV2.state().voice.autoRead=event.target.checked;persist();
  }
  if(event.target.id==='hey-voice-mode'){
    WorkspaceRefinement.closeAudio('语音模式已切换');
    SenlyDesktopV2.state().voice.mode=event.target.value;persist();
    WorkspaceRefinement.status(event.target.value==='conversation'?'持续会话待开启 · 点击语音输入开始':'短句输入待开启 · 点击语音输入开始');
  }
});
document.addEventListener('input',event=>{
  if(event.target.id==='hey-transcript')WorkspaceRefinement.markDraftChanged();
  if(event.target.hasAttribute('data-voice-critical')){
    const check=document.querySelector('[data-voice-confirm="'+event.target.dataset.voiceCritical+'"]');if(check)check.checked=false;
  }
});
document.addEventListener('keydown',event=>{
  if(event.repeat)return;
  const key=event.key.toLowerCase();WorkspaceRefinement.keys.add(key);
  if(event.ctrlKey&&key==='s'){event.preventDefault();WorkspaceRefinement.shortcutAt=Date.now();}
  if(event.ctrlKey&&((key==='h'&&(WorkspaceRefinement.keys.has('s')||Date.now()-WorkspaceRefinement.shortcutAt<1500))||(key==='s'&&WorkspaceRefinement.keys.has('h')))){event.preventDefault();SenlyHeyV3.open();}
  if(key==='escape')WorkspaceRefinement.close();
});
document.addEventListener('keyup',event=>WorkspaceRefinement.keys.delete(event.key.toLowerCase()));
window.addEventListener('blur',()=>WorkspaceRefinement.keys.clear());
document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&WorkspaceRefinement.panel){
    WorkspaceRefinement.closeAudio('页面暂离，语音已停止');WorkspaceRefinement.status('页面暂离，语音已停止');
    SenlyDesktopV2.pauseAll('页面暂离，本地输入已释放');
  }else if(!document.hidden&&typeof active!=='undefined'&&DESKTOP_SCENARIOS[active.screen_id])render();
});
window.addEventListener('offline',()=>{
  if(!WorkspaceRefinement.panel)return;
  SenlyDesktopV2.state().device.online=false;
  SenlyDesktopV2.stopAll('网络中断');WorkspaceRefinement.status('网络中断，语音与本地输入已停止');
  if(typeof active!=='undefined'&&active.screen_id.startsWith('Y'))render();
});
window.addEventListener('pagehide',()=>{
  if(!WorkspaceRefinement.panel)return;
  SenlyDesktopV2.stopAll('页面会话结束');
});
document.addEventListener('submit',event=>{if(event.target.id==='hey-form'){event.preventDefault();WorkspaceRefinement.submitGoal();}});
