'use strict';
const SenlyFeatures={
  editor:null,editorDirty:false,selectedNode:null,lab:{},segmentsPage:1,historyPage:1,historyQuery:'',experimentPage:1,
  beforeRender(){this.ensureConversationOwner();if(typeof SenlyProductV3!=='undefined')SenlyProductV3.captureConversationDraft?.();this.lastPage=active.screen_id;if(this.editor){this.editor.destroy();this.editor=null;}this.editorDirty=false;},
  afterRender(){
    if(active.screen_id==='W03'&&!saved.messages.length){document.querySelector('h1').textContent=active.name;document.querySelector('#messages').innerHTML=`<article class="message-assistant"><div class="assistant-identity">${ip('message-avatar')}<strong>senly</strong></div><p>当前有效的门店运营手册为 v3.2。经营日报需要核对销售、退货、客流与库存记录，并由运营主管复核。</p>${link('W04','门店运营手册 · 第 12 页','citation')}${link('W05','转交处理','text-button')}</article>`;}
    if(active.screen_id==='G08')document.querySelector('.page-head [data-action="primary"]').onclick=event=>{event.stopPropagation();go('G04');};
    if(active.screen_id==='I06'){const description=document.querySelectorAll('.timeline li p')[1];if(description)description.textContent='批准数量 '+dataFor('I06').fields.批准数量;}
    if(active.screen_id==='L06'){document.querySelector('h1').textContent='页面未找到';document.querySelector('.system-state p').textContent='当前地址没有对应页面，可以返回工作台或联系支持。';}
    if(EDITOR_TYPES[active.screen_id]==='rich'&&active.layout!=='editor'){
      const section=document.createElement('section');section.className='panel rich-body-section';
      section.innerHTML=`<div class="editor-tabs"><strong>正文编辑</strong><span id="editor-status">已保存</span>${btn('保存正文','editor-save')}</div><div id="editor-host"></div>`;
      content.append(section);
    }
    if(document.querySelector('#editor-host'))this.mountEditor();
    if(document.querySelector('#flow-host'))this.mountFlow();
    if(active.layout==='desktop-test'){const values=this.labState().values||{};document.querySelectorAll('.simulated-app input,.simulated-app select').forEach((node,index)=>{const key=node.getAttribute('aria-label')||'field-'+index;if(Object.hasOwn(values,key)){if(node.type==='checkbox')node.checked=values[key];else node.value=values[key];}});}
    if(active.screen_id==='J05')this.renderExperimentSamples();
    this.paginateSupplementary();
    if(active.layout==='desktop-test')SenlyDesktopV2.mount(active.screen_id);
  },
  paginateSupplementary(){
    document.querySelectorAll('table').forEach(table=>{
      if(table.closest('#record-results')||table.closest('.desktop-lab'))return;
      const rows=[...table.querySelectorAll('tbody tr')];if(rows.length<=8)return;
      const container=table.closest('.table-wrap');if(!container)return;
      const footer=document.createElement('div');footer.className='table-footer';container.after(footer);
      const update=(number,size)=>{const pages=Math.ceil(rows.length/size);number=Math.min(pages,Math.max(1,number));rows.forEach((row,i)=>row.hidden=i<(number-1)*size||i>=number*size);footer.innerHTML=`<span>共 ${rows.length} 条</span><div><select aria-label="报表每页条数">${[8,16,32].map(n=>`<option ${n===size?'selected':''}>${n}</option>`).join('')}</select><button class="button" ${number===1?'disabled':''}>上一页</button><span>${number} / ${pages}</span><button class="button" ${number===pages?'disabled':''}>下一页</button></div>`;const buttons=footer.querySelectorAll('button');buttons[0].onclick=()=>update(number-1,size);buttons[1].onclick=()=>update(number+1,size);footer.querySelector('select').onchange=event=>update(1,Number(event.target.value));};
      update(1,8);
    });
  },
  editorPage(){
    const id=active.screen_id,data=dataFor(id);
    if(id==='F02')return this.flowPage();
    return head(active.name,`${btn('保存草稿','editor-save')}${btn('运行调试','editor-run',true)}`)+sections()+`<div class="professional-editor"><section class="panel"><div class="editor-tabs"><button class="active" data-editor-tab="edit">编辑</button><button data-editor-tab="preview">预览</button><span id="editor-status">已保存</span></div><div id="editor-host"></div><div id="editor-preview" class="document-paper" hidden></div><div class="editor-meta"><span>${EDITOR_TYPES[id]==='rich'?'正文编辑':'变量与配置'}</span><span>${esc(data.fields.版本||data.fields.内容版本||'v1.0')}</span></div><div class="debug-panel"><div class="panel-head"><h2>调试输入</h2>${link('R05','运行记录','text-button')}</div><label class="field">输入内容<textarea id="debug-input" rows="3">${id==='D07'?'store_name：广州天河体育西店\nreport_date：2026-11-07':id==='T02'?'store_id：GZ-TH-0248':'核查当前内容、变量与来源引用'}</textarea></label><div id="debug-output" class="debug-output" role="status">等待运行</div></div></section><aside>${panel('配置与依赖',`<form id="editor-fields" class="form-grid one-column">${inputs(data)}</form>`)}${panel('版本记录',`<div class="version-item"><strong>v2.5.0</strong>${pill('草稿')}<small>李晓晴 · 今天 10:28</small></div><div class="version-item"><strong>v2.4.1</strong>${pill('已发布')}<small>赵诚 · 11月6日 18:30</small></div>${link('D05','查看全部版本','text-button')}`)}${related()}</aside></div>`;
  },
  mountEditor(){
    const id=active.screen_id,config=PAGE_DATA[id],kind=EDITOR_TYPES[id]||'markdown';
    const value=kind==='rich'?(saved.forms[id]?.richContent||saved.forms[id]?.正文||config.body||'请核对当前对象、资料来源与处理依据。'):(saved.forms[id]?.正文||config.body||'');
    const changed=()=>{this.editorDirty=true;const node=document.querySelector('#editor-status');if(node)node.textContent='未保存';};
    this.editor=kind==='rich'?SenlyEditors.rich(document.querySelector('#editor-host'),value,changed):SenlyEditors.code(document.querySelector('#editor-host'),value,kind,changed);
  },
  flowPage(){
    return head('流程编辑',`${btn('保存流程','editor-save')}${btn('运行调试','flow-run',true)}`)+sections()+`<div class="flow-toolbar"><label>添加节点<select id="flow-node-type"><option value="rect">模型调用</option><option value="diamond">条件分支</option><option value="rect-human">人工处理</option><option value="rect-loop">循环迭代</option><option value="rect-tool">工具调用</option></select></label>${btn('添加节点','flow-add',false,'plus')}${btn('撤销','flow-undo')}${btn('重做','flow-redo')}${btn('适应画布','flow-fit')}<span id="editor-status">已保存</span></div><div class="flow-editor-layout"><section class="panel"><div id="flow-host" aria-label="可编辑工作流画布"></div><div class="debug-output" id="flow-output" role="status">选择节点查看输入、输出与配置</div></section><aside>${panel('节点属性',`<form id="flow-node-form"><label class="field">节点名称<input name="节点名称" value="查询经营指标" required></label><label class="field section-space">输入绑定<textarea name="输入绑定" rows="3">store_id: context.store_id\ndate: context.date</textarea></label><label class="field section-space">完成条件<textarea name="完成条件" rows="2">查询返回且质量检查通过</textarea></label><button class="button primary section-space" type="submit">应用节点配置</button></form>`)}${panel('流程配置',`<form id="editor-fields" class="form-grid one-column">${inputs(dataFor('F02'))}</form>`)}${link('F05','查看节点运行记录 →','text-button')}</aside></div>`;
  },
  mountFlow(){
    this.editor=SenlyEditors.flow(document.querySelector('#flow-host'),saved.forms.F02?.graph||FLOW_SEED,node=>{this.selectedNode=node.id;const form=document.querySelector('#flow-node-form');form.elements.节点名称.value=typeof node.text==='string'?node.text:node.text?.value||'';form.elements.输入绑定.value=node.properties?.input||'context.store_id';form.elements.完成条件.value=node.properties?.completion||'当前节点完成';},()=>{this.editorDirty=true;document.querySelector('#editor-status').textContent='未保存';});
    this.selectedNode='query';this.editor.graph.fitView(50,35);
  },
  saveEditor(){
    const id=active.screen_id,form=document.querySelector('#editor-fields');if(form&&!form.reportValidity())return;
    const fields=form?readForm(form):{};
    if(id==='F02')fields.graph=this.editor.getValue();
    else{fields.正文=this.editor.getText();if(EDITOR_TYPES[id]==='json')JSON.parse(fields.正文);if(EDITOR_TYPES[id]==='rich')fields.richContent=this.editor.getValue();}
    saved.forms[id]={...saved.forms[id],...fields};persist();this.editorDirty=false;document.querySelector('#editor-status').textContent='已保存';toast('内容已保存');
  },
  renderExperimentSamples(){
    const container=document.querySelector('.comparison-samples'),start=(this.experimentPage-1)*8;
    container.innerHTML=Array.from({length:Math.min(8,120-start)},(_,i)=>{const number=start+i;return `<div><strong>样本 ${String(number+1).padStart(3,'0')}</strong><span>${SAMPLE_STORES[number%12]}</span>${pill(number===3||number===47?'基准未通过':'通过')}${pill(number===47?'候选未通过':'候选通过')}${link('R07','查看依据','text-button')}</div>`;}).join('')+`<div class="table-footer"><span>共 120 项</span><div><button class="button" data-action="experiment-prev" ${this.experimentPage===1?'disabled':''}>上一页</button><span>${this.experimentPage} / 15</span><button class="button" data-action="experiment-next" ${this.experimentPage===15?'disabled':''}>下一页</button></div></div>`;
  },
  conversationOwner(){return typeof SenlyBusinessV2!=='undefined'?SenlyBusinessV2.actor():'李晓晴';},
  conversationId(){return 'chat-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2,8);},
  saveConversationAccount(owner=saved.conversationAccountOwner){
    if(!owner)return;
    const context=typeof SenlyProductV3!=='undefined'?SenlyProductV3.exportConversationContext?.():null;
    saved.conversationAccounts[owner]={conversations:structuredClone((saved.conversations||[]).filter(item=>item.owner===owner)),currentConversation:saved.currentConversation||null,messages:structuredClone(saved.messages||[]),chatContext:context&&(!context.owner||context.owner===owner)?structuredClone(context):null,historyPage:this.historyPage,historyQuery:this.historyQuery||''};
  },
  ensureConversationOwner(){
    const owner=this.conversationOwner();
    if(!saved.conversationAccounts){
      const previousOwner=(saved.conversations||[]).find(item=>item.id===saved.currentConversation)?.owner||owner;
      saved.conversationAccounts={};
      for(const item of saved.conversations||[]){const itemOwner=item.owner||previousOwner;const bucket=saved.conversationAccounts[itemOwner]??={conversations:[],currentConversation:null,messages:[],chatContext:null,historyPage:1};bucket.conversations.push({...structuredClone(item),owner:itemOwner});}
      const bucket=saved.conversationAccounts[previousOwner]??={conversations:[],currentConversation:null,messages:[],chatContext:null,historyPage:1};
      bucket.currentConversation=saved.currentConversation||null;bucket.messages=structuredClone(saved.messages||[]);bucket.chatContext=typeof SenlyProductV3!=='undefined'?SenlyProductV3.exportConversationContext?.()||null:null;
      saved.conversationAccountOwner=previousOwner;saved.conversations=bucket.conversations;
    }
    if(saved.conversationAccountOwner!==owner){
      this.saveConversationAccount();
      const bucket=saved.conversationAccounts[owner]??={conversations:[],currentConversation:null,messages:[],chatContext:null,historyPage:1};
      saved.conversationAccountOwner=owner;saved.conversations=structuredClone(bucket.conversations);saved.currentConversation=bucket.currentConversation||this.conversationId();saved.messages=structuredClone(bucket.messages||[]);this.historyPage=bucket.historyPage||1;this.historyQuery=bucket.historyQuery||'';
      if(typeof SenlyProductV3!=='undefined')SenlyProductV3.restoreConversationContext?.(bucket.chatContext||bucket.conversations.find(item=>item.id===saved.currentConversation)?.context||null);
      persist();
    }
    return owner;
  },
  beforeConversationRoleChange(){this.syncConversation();this.saveConversationAccount();persist();},
  afterConversationRoleChange(){this.ensureConversationOwner();},
  conversationPage(){
    const owner=this.ensureConversationOwner(),sessions=(saved.conversations||[]).filter(item=>item.owner===owner);this.historyPage=Math.max(1,Math.min(this.historyPage,Math.ceil(sessions.length/8)||1));const items=sessions.slice((this.historyPage-1)*8,this.historyPage*8);
    return head('对话',link('W12','成果文件'))+`<div class="conversation-shell"><aside class="conversation-history">${typeof SenlyConversationV6!=='undefined'?SenlyConversationV6.historyHtml(sessions,this.historyPage):`<p>会话记录</p>${items.map(item=>`<button class="history-item ${item.id===saved.currentConversation?'selected':''}" data-conversation="${item.id}">${esc(item.title)}<small>${item.date}</small></button>`).join('')}<p>${sessions.length} 个会话</p>`}</aside><section class="conversation-main"><div class="conversation-context"><span>${icon('lock-keyhole')} 广东运营中心</span>${pill('岗位能力已启用')}</div><div id="messages" class="messages">${saved.messages.length?answers():typeof SenlyConversationV6!=='undefined'?SenlyConversationV6.welcomeHtml():`<div class="conversation-welcome">${ip('chat-character')}<h2>和 senly 开始一项工作</h2><p class="muted">查询知识、分析经营，或处理一项任务</p><div class="suggestions">${['生成今日经营日报','查询门店库存异常','查询会员服务政策'].map(t=>`<button data-prompt="${t}">${t}${icon('arrow-up')}</button>`).join('')}</div></div>`}</div><form id="chat-form" class="composer"><textarea name="message" aria-label="问题" placeholder="输入问题，或描述需要处理的工作…" required></textarea><div class="composer-footer"><div class="actions"><label class="icon-button" aria-label="添加附件">${icon('paperclip')}<input type="file" id="chat-file" hidden></label><select class="select" name="capability" aria-label="岗位能力"><option>自动选择能力</option><option>经营分析</option><option>知识查询</option></select><span id="chat-file-name" class="caption"></span></div><button class="button primary send-button" type="submit" aria-label="发送问题">${icon('arrow-up')}</button></div></form></section></div>`;
  },
  syncConversation(){
    const owner=this.ensureConversationOwner();
    saved.conversations??=[];
    if(typeof SenlyProductV3!=='undefined')SenlyProductV3.captureConversationDraft?.();
    const context=typeof SenlyProductV3!=='undefined'?SenlyProductV3.exportConversationContext?.():null;
    if(!saved.messages.length&&!context?.draft?.text&&!context?.draft?.attachments?.length&&!context?.agentId){this.saveConversationAccount();return;}
    if(!saved.currentConversation)saved.currentConversation=this.conversationId();
    const existing=saved.conversations.find(item=>item.id===saved.currentConversation&&item.owner===owner),at=new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium'}).format(new Date());
    const record={...existing,id:saved.currentConversation,owner,title:existing?.origin==='conversation-v6'?existing.title:String(saved.messages[0]?.question||context?.draft?.text||'新对话').slice(0,28),date:existing?.date||at.slice(0,10),updatedAt:at,messages:structuredClone(saved.messages),context:context?structuredClone(context):existing?.context||null};
    const index=saved.conversations.findIndex(item=>item.id===record.id);if(index>=0)saved.conversations[index]=record;else saved.conversations.unshift(record);
    this.saveConversationAccount();persist();
  },
  openConversation(id){
    this.syncConversation();const owner=this.conversationOwner(),session=saved.conversations.find(item=>item.id===id&&item.owner===owner);if(!session)return false;
    saved.currentConversation=session.id;saved.messages=structuredClone(session.messages||[]);if(typeof SenlyProductV3!=='undefined')SenlyProductV3.restoreConversationContext?.(session.context||null);this.saveConversationAccount();persist();render();return true;
  },
  newConversation(){this.syncConversation();saved.currentConversation=this.conversationId();saved.messages=[];if(typeof SenlyProductV3!=='undefined')SenlyProductV3.restoreConversationContext?.(null);this.historyPage=1;this.saveConversationAccount();persist();if(active.screen_id==='W02')render();else go('W02');},
  desktopPage(){
    if(active.layout==='desktop-test')return this.labPage();
    return null;
  },
  labState(){return SenlyDesktopV2.labState(active.screen_id);},
  labPage(){
    const id=active.screen_id,scenario=SenlyDesktopV2.scenario(id),state=SenlyDesktopV2.activateScenario(id),D=SenlyDesktopV2;
    const tabs=Object.entries(DESKTOP_SCENARIOS).map(([key,item])=>link(key,item.app,key===id?'selected':'')).join('');
    const checklist=scenario.steps.map(([name],i)=>'<li class="'+(state.confirmed.includes(i)?'complete':i===state.step?'current':'')+'"><span>'+(state.confirmed.includes(i)?'✓':i+1)+'</span>'+esc(name)+'</li>').join('');
    const controls=(state.authorized?D.button('暂停指导','pause',false,'data-scenario="'+id+'"'):'')+
      (state.authorized||state.paused?D.button('停止并撤销','revoke',false,'data-scenario="'+id+'"'):'')+
      link('Y03','更改授权范围','text-button');
    return head(scenario.app+' · test',link('Y01','返回 HeySenly')+D.button('重新开始','reset',false,'data-scenario="'+id+'"'))+
      '<div class="lab-tabs">'+tabs+'</div><div class="desktop-lab"><section class="simulated-app '+(id==='Y18'?'video-app':'')+'"><div class="sim-window-bar"><span>'+esc(scenario.title)+'</span><span class="test-chip">test</span></div>'+this.labBackground(id,state)+'</section>'+
      '<aside class="guide-panel"><div class="guide-brand">'+ip('message-avatar')+'<strong>HeySenly</strong>'+pill(state.done?'已完成':D.labels[state.authStatus])+'</div>'+
      '<p class="guide-purpose">'+esc(scenario.purpose)+'</p><div class="guide-scope">'+icon('lock-keyhole')+'仅当前模拟窗口 · 本次任务</div>'+
      D.scopeSummary(id)+'<div class="guide-card">'+D.labCard(id)+'</div><ol class="guide-checklist">'+checklist+'</ol><div class="guide-stop">'+controls+'</div></aside></div>';
  },
  target(id,state,scenarioId=active.screen_id){const current=DESKTOP_SCENARIOS[scenarioId].steps[state.step][2];return `id="${id}" class="lab-target ${state.authorized&&!state.done&&!state.stopped&&current===id?'guide-highlight':''}"`;},
  labBackground(id,state,businessContext=null){
    const attr=key=>this.target(key,state,id);
    if(id==='Y16')return `<div class="wps-ribbon"><strong>WPS</strong><span>开始</span><span>插入</span><span>页面布局</span><span>公式</span><span>数据</span><button ${attr('sheet-save')} data-lab-task="save">保存</button></div><div class="sheet-formula"><span>A1</span><span>fx</span><input aria-label="表格公式" value="=SUM(C2:C9)"></div><div ${attr('sheet-data')}><div class="sheet-scroll"><table class="spreadsheet"><thead><tr><th></th><th>A</th><th>B</th><th>C</th><th>D</th><th>E</th></tr></thead><tbody><tr><th>1</th><td>门店</td><td>成交订单</td><td>净销售额</td><td>同比</td><td>统计日期</td></tr>${SAMPLE_STORES.slice(0,8).map((store,i)=>`<tr><th>${i+2}</th><td>${store}</td><td>${1100-i*67}</td><td>${86420-i*3210}</td><td>${(12.4-i*.7).toFixed(1)}%</td><td>2026-11-07</td></tr>`).join('')}</tbody></table></div></div><div ${attr('sheet-total')}><strong>合计</strong><input aria-label="汇总金额" value="601,480.00"><button data-lab-task="sum">计算合计</button></div><div ${attr('sheet-chart')}><h3>门店销售对比</h3><div class="sheet-bars">${SAMPLE_STORES.slice(0,5).map((s,i)=>`<div><span>${s.slice(2,6)}</span><meter min="0" max="100000" value="${86420-i*3210}"></meter><b>${86420-i*3210}</b></div>`).join('')}</div></div><div class="sheet-footer">经营数据 <span>门店明细</span><span>统计周期：2026-11-07</span></div>`;
    if(id==='Y17'){
      const c=businessContext||SenlyDesktopV2.businessContext(),stores=[...new Set([c.store,'广州天河体育西店','广州越秀中山店'].filter(Boolean))];
      const quantity=state.values?.['ERP 补货数量']??c.quantity,selectedStore=state.values?.['ERP 接收门店']||c.store;
      const changed=Number(quantity)!==Number(c.quantity)||selectedStore!==c.store;
      return '<div class="erp-menu"><strong>门店补货</strong><span>库存查询</span><span>审批中心</span><span>履约管理</span></div><div class="sim-app-content">'+
        '<div '+attr('erp-store')+'><h2>补货申请</h2><label>接收门店<select aria-label="ERP 接收门店">'+stores.map(store=>'<option'+(store===selectedStore?' selected':'')+'>'+esc(store)+'</option>').join('')+'</select></label><p>申请人：'+esc(SenlyDesktopV2.state().task.employee)+' · 广东运营中心</p><p>'+esc(c.caseId)+' · 参数 r'+esc(c.revision)+'</p></div>'+
        '<div '+attr('erp-items')+'><table><thead><tr><th>商品</th><th>单位</th><th>数量</th><th>金额</th></tr></thead><tbody><tr><td>'+esc(c.product)+'</td><td>'+esc(c.unit)+'</td><td><input aria-label="ERP 补货数量" type="number" min="1" value="'+esc(quantity)+'"></td><td id="erp-draft-amount">'+(changed||c.amount==null?'待核对':'¥'+Number(c.amount).toFixed(2))+'</td></tr></tbody></table></div>'+
        '<div '+attr('erp-approval')+'>'+facts({审批编号:c.approvalId||'未生成',申请编号:c.requestId||'未生成',审批参数版本:c.approvalRevision==null?'待复核':'r'+c.approvalRevision})+'<p id="erp-approval-status">'+(changed?'窗口草稿参数已变化，需重新复核':c.approvalValid?'当前参数审批有效':'待业务复核')+'</p></div>'+
        '<div '+attr('erp-save')+'><button class="button primary" data-lab-task="save">保存申请草稿</button><span class="caption">保存草稿后，由对应岗位复核并提交。</span></div></div>';
    }
    if(id==='Y18')return `<div class="video-tools"><span>媒体</span><span>音频</span><span>文本</span><span>转场</span><button ${attr('video-export')} data-lab-task="export">导出设置</button></div><div class="video-work"><div ${attr('video-media')}><h3>项目素材</h3>${['门店介绍.mp4','服务台.mp4','片尾信息.png'].map((name,i)=>`<button class="media-tile" data-lab-task="media">${icon(i===2?'file-text':'monitor')}<span>${name}</span><small>${i===2?'图片':'00:12'}</small></button>`).join('')}</div><div class="video-preview"><div class="video-title-card"><strong>用心服务每一位顾客</strong><span>门店服务介绍</span></div><p>00:12 / 00:36</p></div></div><div ${attr('video-caption')}><label>字幕内容<input aria-label="视频字幕" value="用心服务每一位顾客"></label></div><div ${attr('video-timeline')}><div class="timeline-ruler">00:00　　　　　00:12　　　　　00:24　　　　　00:36</div><div class="video-track"><span>门店介绍</span><span>服务台</span><span>片尾信息</span></div><div class="audio-track">背景音乐 · 36 秒</div><div class="subtitle-track">用心服务每一位顾客</div></div>`;
    return `<div class="browser-address">${icon('lock-keyhole')}税务工作台 / 材料核查</div><div class="tax-header"><strong>税务业务工作台</strong><span>财务工作记录</span></div><div class="sim-app-content"><div ${attr('tax-period')}><h2>材料核查</h2><div class="form-grid"><label class="field">主体<input value="广东运营中心" aria-label="税务主体"></label><label class="field">所属账期<input type="month" value="2026-10" aria-label="税务账期"></label></div></div><div ${attr('tax-documents')}><h3>材料清单</h3>${['账期业务汇总表.xlsx','原业务凭证清单.pdf','差异核查表.xlsx'].map(name=>`<label class="tax-document"><input type="checkbox" checked>${name}<span>已核对版本</span></label>`).join('')}</div><div ${attr('tax-values')}>${facts({账期业务金额:'¥128,460.00',材料汇总金额:'¥128,460.00',当前差异:'¥0.00',核查责任人:'林悦'})}</div><div ${attr('tax-save')}><button class="button primary" data-lab-task="save">保存核查记录</button><span class="caption">专业审核及申报由有权人员在原系统完成</span></div></div>`;
  },
  extraPage(){
    const id=active.screen_id;
    if(id==='K09')return this.segments();
    if(id==='K10')return this.retrieval();
    if(id==='J05')return this.experiments();
    if(id==='S06')return this.assetTransfer();
    return null;
  },
  segments(){
    const rows=Array.from({length:32},(_,i)=>({id:'SEG-'+String(i+1).padStart(3,'0'),title:['经营日报','门店交接','库存核对','会员服务'][i%4]+' · 第 '+(i+1)+' 节',text:'完成当前业务后，核对记录与来源版本，确认责任岗位、更新时间和接收状态。',page:Math.floor(i/3)+1}));
    const start=(this.segmentsPage-1)*8;
    return head('知识分段与索引',btn('保存索引配置','segments-save',true))+sections()+`<div class="configuration"><section>${rows.slice(start,start+8).map(row=>`<article class="segment-card panel panel-pad"><div class="panel-head"><h2>${row.title}</h2>${pill('已索引')}</div><p>${saved.segmentEdits?.[row.id]||row.text}</p><footer><span>${row.id} · 第 ${row.page} 页 · v3.2 · 128 Token</span><button class="text-button" data-segment="${row.id}">编辑分段</button></footer></article>`).join('')}<div class="table-footer"><span>共 32 段</span><div>${btn('上一页','segments-prev')}<span>${this.segmentsPage} / 4</span>${btn('下一页','segments-next')}</div></div></section><aside>${panel('索引配置',`<form id="segments-config" class="form-grid one-column">${inputs(dataFor('K09'))}</form>`)}${link('K10','进入检索测试 →','text-button')}</aside></div>`;
  },
  retrieval(){return head('检索测试')+sections()+`<div class="configuration"><section class="panel panel-pad"><form id="retrieval-form"><label class="field">测试问题<textarea name="问题" rows="3" required>门店经营日报需要由谁复核？</textarea></label><div class="form-actions"><button class="button primary" type="submit">运行检索</button></div></form><div id="retrieval-results"><h2>最近检索结果</h2>${this.retrievalResults()}</div></section><aside>${panel('检索设置',`<form id="retrieval-config" class="form-grid one-column">${inputs(dataFor('K10'))}</form>`)}</aside></div>`;},
  retrievalResults(){return [0.94,0.88,0.82].map((score,i)=>`<article class="segment-card"><div class="panel-head"><h3>门店运营手册 · ${['经营日报','责任交接','资料归档'][i]}</h3>${pill('相似度 '+score)}</div><p>${['次日经营日报由运营主管复核，异常事项应明确责任人与处理期限。','业务交接需要明确当前责任岗位，接收人确认后更新状态。','经营资料保存时应包含数据来源、查询周期与版本信息。'][i]}</p>${link('W04','查看原文 · 第 '+(12+i)+' 页','citation')}</article>`).join('');},
  experiments(){return head('实验比较',btn('导出比较','export'))+sections()+`<div class="query-bar"><label>基准实验<select><option>经营日报 v2.4.1</option><option>经营日报 v2.4.0</option></select></label><label>候选实验<select><option>经营日报 v2.5.0</option></select></label>${btn('比较实验','compare-experiments',true)}</div>${metrics([['同一评估集','120 项'],['基准通过率','98.3%'],['候选通过率','99.2%'],['费用变化','−6.8%']])}<div class="section-space">${panel('指标比较',table(['指标','基准版本','候选版本','变化'],[['通过率','98.3%','99.2%','+0.9%'],['平均费用','¥0.86','¥0.80','−6.8%'],['P95 延迟','12.8 s','11.6 s','−1.2 s'],['引用完整性','97.5%','100%','+2.5%']],'J04'))}</div>${panel('样本对照',`<div class="comparison-samples">${Array.from({length:8},(_,i)=>`<div><strong>样本 ${String(i+1).padStart(3,'0')}</strong><span>${SAMPLE_STORES[i]}</span>${pill(i===3?'基准未通过':'通过')}${pill('候选通过')}${link('R07','查看依据','text-button')}</div>`).join('')}</div>`)}<div class="caption section-space">同一评估集版本 v1.2 · 120 项样本 · 同一授权范围</div>`;},
  assetTransfer(){return head('资产导入与导出',btn('导出资产','asset-export',true))+sections()+`<div class="grid-two">${panel('导出内容',`<form id="asset-export-fields" class="form-grid">${inputs(dataFor('S06'))}</form>`)}${panel('导入资产',`<form id="asset-import-form"><label class="upload-zone field">选择 JSON 配置<input type="file" id="asset-import-file" accept=".json" required></label><div class="form-actions"><button class="button primary" type="submit">校验并导入</button></div></form><div id="asset-import-result" role="status"></div>`)}</div>`;}
};

document.addEventListener('click',event=>{
  const element=event.target.closest('button,a');if(!element)return;
  const action=element.dataset.action;
  if(element.dataset.conversation){SenlyFeatures.openConversation(element.dataset.conversation);return;}
  if(element.dataset.editorTab){const preview=element.dataset.editorTab==='preview';document.querySelectorAll('[data-editor-tab]').forEach(button=>button.classList.toggle('active',button===element));document.querySelector('#editor-host').hidden=preview;const toolbar=document.querySelector('.ql-toolbar');if(toolbar)toolbar.hidden=preview;const node=document.querySelector('#editor-preview');node.hidden=!preview;if(preview)node.textContent=SenlyFeatures.editor.getText();return;}
  if(element.dataset.segment){const id=element.dataset.segment;modal('编辑分段',`<form id="segment-form" data-segment="${id}"><label class="field">分段正文<textarea name="正文" rows="7" required>${esc(saved.segmentEdits?.[id]||'完成当前业务后，核对记录与来源版本，确认责任岗位、更新时间和接收状态。')}</textarea></label><div class="form-actions"><button class="button primary" type="submit">保存分段</button></div></form>`);return;}
  if(element.dataset.labTask&&element.closest('[data-hey-case-surface]'))return;
  if(element.dataset.labTask){toast(element.dataset.labTask==='sum'?'合计金额：¥601,480.00':element.dataset.labTask==='export'?'导出设置：1080p · 25 fps · MP4':'当前模拟工作内容已保存');return;}
  if(action==='editor-save')return SenlyFeatures.saveEditor();
  if(action==='editor-run'){
    const output=document.querySelector('#debug-output'),text=SenlyFeatures.editor.getText();
    if(!text.trim()){output.textContent='请填写编辑内容';return;}
    output.innerHTML=`<strong>运行完成</strong>${facts({配置版本:dataFor(active.screen_id).fields.版本||'当前草稿',输入:document.querySelector('#debug-input').value,输出:active.screen_id==='T02'?'返回 7 条门店销售记录':'已生成当前内容的核查结果与引用',耗时:'1.28 s',费用:'¥0.06',关联任务:'RUN-1107-0842'})}`;return;
  }
  if(action?.startsWith('flow-')){
    const graph=SenlyFeatures.editor.graph;
    if(action==='flow-add'){const select=document.querySelector('#flow-node-type'),label=select.selectedOptions[0].text,node=graph.addNode({type:select.value==='diamond'?'diamond':'rect',x:460,y:390,text:label});SenlyFeatures.selectedNode=node.id;document.querySelector('#flow-node-form').elements.节点名称.value=label;graph.fitView(50,35);}
    if(action==='flow-undo')graph.undo();if(action==='flow-redo')graph.redo();if(action==='flow-fit')graph.fitView(50,35);
    if(action==='flow-run'){const data=graph.getGraphRawData(),isolated=data.nodes.filter(node=>!data.edges.some(edge=>edge.sourceNodeId===node.id||edge.targetNodeId===node.id));if(!data.nodes.length||isolated.length){document.querySelector('#flow-output').textContent='无法运行：'+(isolated.length?'存在未连接节点，请完成节点连接。':'请添加流程节点。');return;}document.querySelector('#flow-output').innerHTML=`${pill('运行完成')} ${data.nodes.length} 个节点 · ${data.edges.length} 条连接 · 已返回经营指标与人工复核结果 ${link('F05','查看节点记录','text-button')}`;}
    return;
  }
  if(action==='history-prev'||action==='history-next'){SenlyFeatures.historyPage=Math.max(1,Math.min(Math.ceil((saved.conversations||[]).length/8),SenlyFeatures.historyPage+(action==='history-next'?1:-1)));render();return;}
  if(action==='experiment-prev'||action==='experiment-next'){SenlyFeatures.experimentPage=Math.max(1,Math.min(15,SenlyFeatures.experimentPage+(action==='experiment-next'?1:-1)));SenlyFeatures.renderExperimentSamples();return;}
  if(action==='segments-prev'||action==='segments-next'){SenlyFeatures.segmentsPage=Math.max(1,Math.min(4,SenlyFeatures.segmentsPage+(action==='segments-next'?1:-1)));render();return;}
  if(action==='segments-save'){saved.forms.K09=readForm(document.querySelector('#segments-config'));persist();toast('索引配置已保存');return;}
  if(action==='compare-experiments'){toast('同一评估集的实验比较已更新');return;}
  if(action==='asset-export'){const data={name:'门店经营分析',version:'2.4',prompt:PAGE_DATA.S02.body,dependencies:['企业通用语言模型 2026.10','门店运营手册 v3.2'],...readForm(document.querySelector('#asset-export-fields'))};const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const anchor=document.createElement('a');anchor.href=url;anchor.download='senly-skill-2.4.json';anchor.click();setTimeout(()=>URL.revokeObjectURL(url),1000);toast('资产配置已导出');return;}
  if(action?.startsWith('lab-')){
    const id=active.screen_id;let result;
    if(action==='lab-authorize'||action==='lab-reauthorize'){
      if(!document.querySelector('#lab-consent')?.checked){toast('请先确认当前窗口、用途与范围');return;}
      result=SenlyDesktopV2.authorize(id);
    }
    if(action==='lab-next')result=SenlyDesktopV2.next(id);
    if(action==='lab-stop')result=SenlyDesktopV2.transition(id,'revoke');
    if(action==='lab-reset')SenlyDesktopV2.resetLab(id);
    if(action==='lab-locate'){document.querySelector('.guide-highlight')?.scrollIntoView({block:'center',behavior:'smooth'});return;}
    if(result&&!result.ok)toast(result.message);persist();render();
  }
});
document.addEventListener('submit',async event=>{
  const form=event.target;
  if(form.id==='flow-node-form'){event.preventDefault();const graph=SenlyFeatures.editor.graph,id=SenlyFeatures.selectedNode;graph.updateText(id,form.elements.节点名称.value);graph.setProperties(id,{input:form.elements.输入绑定.value,completion:form.elements.完成条件.value});toast('节点配置已更新');}
  if(form.id==='segment-form'){event.preventDefault();saved.segmentEdits??={};saved.segmentEdits[form.dataset.segment]=new FormData(form).get('正文');persist();dialog.close();render();}
  if(form.id==='retrieval-form'){event.preventDefault();document.querySelector('#retrieval-results').innerHTML='<h2>检索完成 · 3 条命中</h2>'+SenlyFeatures.retrievalResults();toast('检索结果已更新');}
  if(form.id==='asset-import-form'){event.preventDefault();const file=document.querySelector('#asset-import-file').files[0];const data=JSON.parse(await file.text());if(!data.name||!data.version)throw new Error('资产配置需要 name 和 version');saved.importedAssets??=[];saved.importedAssets.push(data);persist();document.querySelector('#asset-import-result').textContent='已导入：'+data.name+' · '+data.version;}
});
document.addEventListener('input',event=>{const node=event.target;if(!node.closest('.simulated-app')||node.closest('[data-hey-case-surface]'))return;const fields=[...document.querySelectorAll('.simulated-app input,.simulated-app select')],key=node.getAttribute('aria-label')||'field-'+fields.indexOf(node),state=SenlyFeatures.labState();state.values??={};state.values[key]=node.type==='checkbox'?node.checked:node.value;SenlyDesktopV2.updateDemoInput(node,state);persist();});
