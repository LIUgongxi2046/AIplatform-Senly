'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {createApp}=require('./hey-v3-dom-harness.cjs');

(async()=>{
  const app=await createApp(),{w,evaluate:E,goto,root}=app,d=w.document,results=[];
  const read=code=>JSON.parse(E('JSON.stringify('+code+')'));
  const state=()=>E('SenlyHeyV3.state()');
  const node=selector=>{const value=d.querySelector(selector);assert(value,'Missing '+selector);return value;};
  const visible=element=>!element.closest('[hidden]');
  const click=selector=>{const el=node(selector);assert(visible(el),'Hidden '+selector);assert(!el.disabled,'Disabled '+selector);el.click();return el;};
  const input=(key,value)=>{const el=node('[aria-label="'+key+'"]');assert(visible(el),'Hidden field '+key);if(typeof value==='boolean')el.checked=value;else el.value=value;el.dispatchEvent(new w.Event('input',{bubbles:true}));return el;};
  const page=id=>{const candidates=[...d.querySelectorAll('[data-hey6-action="tax-page"][data-page="'+id+'"]')];const el=candidates.find(visible);assert(el,'Visible tax page action '+id);el.click();};
  const form=id=>{page('fill');click('[data-hey6-action="tax-form"][data-form="'+id+'"]');};
  const next=()=>click('[data-hey-v3="next"]');
  const send=text=>{const f=node('.hey-v3-case-dialog [data-hey-text-form]');f.querySelector('textarea').value=text;f.requestSubmit();};
  const record=()=>read('SenlyHeyV3.recentActivity()').find(item=>item.id===state().case?.activityId);
  const currentDraft=()=>read('SenlyHeyV3.drafts().Y19');
  const check=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});console.log('PASS '+name);}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error('FAIL '+name+'\n'+error.stack);}};
  const baseline=E('JSON.stringify({cases:SenlyBusinessV2.state().cases,calls:SenlyBusinessV2.allCalls(),ledger:SenlyPeopleV4.ledger()})');
  const evidence=E('JSON.stringify(SenlyHeyV3.sceneEvidence())');
  const beforeCss=fs.readFileSync(path.join(root,'baseline-evidence/v9/runtime/heysenly-v3.css'),'utf8'),css=fs.readFileSync(path.join(root,'heysenly-v3.css'),'utf8');
  const beforeJs=fs.readFileSync(path.join(root,'baseline-evidence/v9/runtime/heysenly-v3.js'),'utf8'),source=fs.readFileSync(path.join(root,'heysenly-v3.js'),'utf8');
  const section=(text,start,end)=>text.slice(text.indexOf(start),text.indexOf(end,text.indexOf(start)));
  const downloadedBlobs=[],downloadNames=[];w.Blob=Blob;w.URL.createObjectURL=blob=>{downloadedBlobs.push(blob);return 'blob:heysenly-guide-'+downloadedBlobs.length;};const originalAnchorClick=w.HTMLAnchorElement.prototype.click;w.HTMLAnchorElement.prototype.click=function(){if(this.hasAttribute('download')){downloadNames.push(this.download);return;}originalAnchorClick.call(this);};
  let networkAttempts=0;w.fetch=()=>{networkAttempts++;throw new Error('Unexpected fetch');};w.XMLHttpRequest.prototype.open=function(){networkAttempts++;throw new Error('Unexpected XMLHttpRequest');};

  await goto('Y01');
  await check('HeySenly 首页新增显著客户端下载入口，保持四场景与语音主区',()=>{
    const button=node('.hey-v3-page-head [data-hey-v3="download-desktop"]');assert.match(button.textContent,/下载客户端/);assert(button.classList.contains('primary'));assert.equal(d.querySelectorAll('[data-hey-v3="case"]').length,4);assert.equal(state().mic,false);assert.equal(state().speech,false);
    click('[data-hey-v3="download-desktop"]');assert(node('.hey10-download-dialog').open);assert.equal(d.querySelectorAll('[data-hey-v3="download-platform"]').length,2);assert.match(node('.hey10-device-info').textContent,/当前设备/);assert.equal(d.querySelectorAll('.hey10-install-steps li').length,3);
  });
  await check('客户端无可核实发行物时显示待发布，不制造版本或.exe/.dmg下载链接',()=>{
    const releases=read('SenlyHeyV3.clientDownloads()');for(const item of Object.values(releases)){assert.equal(item.version,null);assert.equal(item.url,null);assert.equal(item.checksum,null);assert.equal(item.signer,null);assert.equal(item.status,'待发布');}
    for(const platform of ['windows','macos']){click('[data-hey-v3="download-platform"][data-platform="'+platform+'"]');assert(node('[data-hey-client-package]').disabled);assert.match(node('.hey10-client-release').textContent,/安装包待发布/);assert(!d.querySelector('.hey10-download-dialog a[href]'));}
    assert.equal(downloadedBlobs.length,0);assert.equal(networkAttempts,0);
  });
  await check('Windows与macOS安装说明分别生成真实Markdown下载，明确是说明文件',async()=>{
    for(const [platform,name] of [['windows','Windows'],['macos','macOS']]){click('[data-hey-v3="download-platform"][data-platform="'+platform+'"]');click('[data-hey-v3="download-guide"]');assert.equal(downloadNames.at(-1),'HeySenly_'+name+'_安装说明.md');const text=await downloadedBlobs.at(-1).text();assert.match(text,new RegExp('# HeySenly '+name+' 客户端安装说明'));assert.match(text,/不是客户端安装程序/);assert.match(text,/安装步骤/);assert.match(node('[data-hey10-download-status]').textContent,/安装说明已下载/);}
    click('[data-hey-v3="close-download"]');assert.equal(d.querySelectorAll('.hey10-download-dialog').length,0);
  });
  await check('设备识别可默认选择macOS，Esc只关闭下载面板且恢复主页入口',()=>{
    Object.defineProperty(w.navigator,'platform',{value:'MacIntel',configurable:true});click('[data-hey-v3="download-desktop"]');assert.equal(node('[data-hey-v3="download-platform"][aria-selected="true"]').dataset.platform,'macos');assert.match(node('.hey10-device-info').textContent,/macOS/);d.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));assert.equal(state().downloadDialog,null);assert.equal(d.querySelectorAll('.hey10-download-dialog').length,0);delete w.navigator.platform;
  });

  await goto('Y16');
  await check('WPS 明确采用蓝色主题，工作簿功能带、选区、页签与图表均有作用域规则',()=>{
    assert.match(css,/\.hey7-app-wps\{--hey7-app-accent:#2867c7/);
    const wps=section(css,'/* Spreadsheet:','/* Supply chain ERP:');assert.doesNotMatch(wps,/#217346|#1a613a/);
    assert.match(wps,/\.hey6-wps-ribbon\{background:#2867c7/);assert.match(wps,/outline-color:#2867c7/);assert.match(wps,/border-bottom-color:#2867c7/);assert.match(wps,/meter\{accent-color:#2867c7/);
    assert.match(node('[data-hey7-inline-explanation]').textContent,/蓝色/);assert.equal(d.querySelectorAll('[data-hey6-sheet-row]').length,8);assert.equal(node('[aria-label="汇总金额"]').value,'601,480.00');
  });
  await check('Senly 外围、原IP、ERP和视频主题及场景正文不随WPS主题修改',()=>{
    for(const [start,end] of [['/* Supply chain ERP:','/* Video editing:'],['/* Video editing:','/* Tax workspace:']])assert.equal(section(css,start,end),section(beforeCss,start,end));
    for(const [start,end] of [['  function erpSurface(c) {','  function videoSurface(c) {'],['  function videoSurface(c) {','  function taxDataMarkup(c) {']])assert.equal(section(source,start,end),section(beforeJs,start,end));
    for(const file of ['ip-head.png','ip-welcome.png'])assert(fs.readFileSync(path.join(root,'assets/master',file)).equals(fs.readFileSync(path.join(root,'baseline-evidence/v9/runtime/assets/master',file))));
    assert.equal(section(css,'.hey7-ip-cursor{','@media(max-width:1250px)'),section(beforeCss,'.hey7-ip-cursor{','@media(max-width:1250px)'));
  });

  await goto('Y19');
  await check('Y19 打开 Chrome 风格多标签浏览器、真实门户主域及已登录网页工作台',()=>{
    assert.equal(d.querySelectorAll('[data-hey10-browser]').length,1);assert.equal(d.querySelectorAll('.hey10-browser-tab').length,2);
    assert.match(node('[data-hey10-address]').textContent,/^https:\/\/etax\.guangdong\.chinatax\.gov\.cn\/#\/declaration\/vat\/prepare$/);
    for(const name of ['浏览器后退','浏览器前进','刷新当前页面'])node('[aria-label="'+name+'"]');
    assert.match(node('.hey10-tax-portal-header').textContent,/电子税务局.*广东省.*林悦.*办税员.*已登录/);
    assert.match(node('.hey10-portal-path').textContent,/我要办税.*税费申报及缴纳.*增值税及附加税费申报/);
    assert.match(node('#tax-period').textContent,/一般纳税人适用/);assert.match(node('.hey10-scope-meta').textContent,/••••/);
    assert.equal(record().stepCount,7);assert.equal(record().title,'网页税费申报');
  });
  await check('网页税务场景右侧保留用户完整问题，框内解释和原IP指针对应当前目标',()=>{
    const question=node('[data-hey7-question]');assert(question.closest('.hey-v3-guide'));assert(question.textContent.includes('网页端'));assert.equal(question.textContent,record().question);
    assert.equal(node('[data-hey7-inline-explanation]').dataset.targetId,'tax-period');assert.equal(node('[data-hey7-ip-cursor] img').getAttribute('src'),'assets/master/ip-head.png');
    assert(!node('[data-hey-case-surface]').contains(question));
  });
  await check('原五类业务、九凭证及180元差额保持，申报金额没有自动套用材料金额',()=>{
    assert.equal(d.querySelectorAll('#tax-values tbody tr').length,5);assert.equal(d.querySelectorAll('.hey6-receipt-table tbody tr').length,9);assert.match(node('#tax-values').textContent,/128,460\.00.*128,280\.00.*180\.00/);
    const values=state().case.values;for(const key of ['申报销售额','申报销项税额','申报进项税额','本期应补退税额','附加税费申报金额'])assert.equal(values[key],'');
    assert.match(node('.hey10-source-heading').textContent,/不是申报销售额或税额/);assert.equal(E('JSON.stringify(SenlyHeyV3.sceneEvidence())'),evidence);
  });
  await check('浏览器后退、前进和指引标签在场景内切换，地址与可见页面一致',()=>{
    page('fill');assert(visible(node('#tax-fill')));assert.match(node('[data-hey10-address]').textContent,/\/fill\/annex1$/);
    click('[data-hey6-action="tax-browser-tab"][data-page="help"]');assert(visible(node('[data-hey10-browser-content="guide"]')));assert(!visible(node('#tax-fill')));assert.match(node('[data-hey10-address]').textContent,/guide\/vat$/);
    click('[aria-label="浏览器后退"]');assert(visible(node('#tax-fill')));click('[aria-label="浏览器前进"]');assert(visible(node('[data-hey10-browser-content="guide"]')));
    click('.hey10-browser-tab:not([data-page="help"])');assert(visible(node('#tax-fill')));assert.equal(networkAttempts,0);
  });
  await check('七步讲解逐步打开目标网页，所有框内说明和IP目标可见且唯一',()=>{
    const expected=['tax-period','tax-documents','tax-values','tax-fill','tax-validation','tax-preview','tax-save'];
    click('[data-hey-v3="next"]');click('[data-hey-v3="previous"]');
    for(let index=0;index<expected.length;index++){
      const target=node('#'+expected[index]),note=node('[data-hey7-inline-explanation]'),ring=node('.hey-v3-target-ring');
      assert.equal(state().case.step,index);assert(visible(target));assert(visible(note));assert(!ring.hidden);assert.equal(ring.dataset.targetId,target.id);assert.equal(note.dataset.targetId,target.id);assert.equal(node('[data-hey7-ip-cursor]').dataset.targetId,target.id);assert.equal(note.querySelector('p').textContent,state().case.info.steps[index][1]);assert.equal(d.querySelectorAll('[data-hey7-inline-explanation]').length,1);assert(note.parentElement.contains(target));
      if(index<expected.length-1)next();
    }
    assert(node('[data-hey-v3="next"]').disabled);assert(visible(node('#tax-save')));
  });
  let originalDraft;
  await check('未填写完也可确认保存草稿，申报快照与材料快照独立且不虚构税额',()=>{
    click('[data-hey6-action="tax-save"]');assert(state().case.pending);assert.match(node('[data-hey-confirm]').textContent,/尚未校验/);click('[data-hey-v3="confirm-save"]');
    const draft=currentDraft();assert.equal(draft.status,'待财务复核');assert.equal(draft.taxSnapshot.ledgerCents,12846000);assert.equal(draft.taxSnapshot.differenceCents,18000);
    assert.equal(draft.taxDeclaration.fields['申报销售额'].amountCents,null);assert.equal(draft.taxDeclaration.fields['本期应补退税额'].amountCents,null);assert.equal(draft.taxDeclaration.taxRate,null);assert.equal(draft.taxDeclaration.submitted,false);assert.equal(draft.taxDeclaration.filingReceipt,null);assert.equal(draft.taxDeclaration.paymentStatus,'未进入缴款');
    originalDraft=JSON.stringify(record().draftVersions[0]);
  });
  await check('初次校验明确列出14项规则及来源差额，问题链接返回可编辑报表',()=>{
    page('validation');click('#tax-validation [data-hey6-action="tax-validate"]');const validation=state().case.ui.tax.validation;
    assert.equal(validation.total,14);assert.equal(validation.passed,2);assert.equal(validation.ready,false);assert.equal(d.querySelectorAll('[data-hey10-check]').length,14);assert.match(node('[data-hey10-check="difference"]').textContent,/180\.00/);
    click('[data-hey10-check="申报销售额"] [data-hey6-action="tax-fix"]');assert(visible(node('[aria-label="申报销售额"]')));assert.equal(state().case.ui.tax.form,'annex1');
  });
  await check('填写金额只改变申报字段，非法格式校验失败且刷新保留当前填写',()=>{
    input('申报销售额','-20');input('申报销项税额','12.345');input('销项取数依据','收入明细-财务核定单A-附一第3页');click('#tax-fill [data-hey6-action="tax-validate"]');
    const validation=state().case.ui.tax.validation;assert.equal(validation.checks.find(item=>item.id==='申报销售额').ok,false);assert.equal(validation.checks.find(item=>item.id==='申报销项税额').ok,false);
    form('annex1');const before=JSON.stringify(state().case.values);click('[aria-label="刷新当前页面"]');assert.equal(JSON.stringify(state().case.values),before);assert(visible(node('[aria-label="申报销售额"]')));assert.equal(E('JSON.stringify(SenlyHeyV3.sceneEvidence())'),evidence);
  });
  await check('切换所属期清空独立申报字段并使校验失效，不沿用上期金额和凭证',()=>{
    page('prepare');input('税务账期','2026-09');assert.equal(state().case.values['申报销售额'],'');assert.equal(state().case.values['申报销项税额'],'');assert.equal(state().case.ui.tax.validation,null);assert.equal(state().case.ui.tax.review,null);
    assert.match(node('#tax-values').textContent,/117,320\.00/);assert(!node('.hey6-receipt-table').textContent.includes('PZ-202610'));assert.match(node('[data-hey7-question-context]').textContent,/2026-09/);assert.equal(node('[data-hey6-tax-version]').textContent,'FIN-202609-r2');
  });
  const entries={annex1:{'申报销售额':'90542.12','申报销项税额':'1221.26','销项取数依据':'财务核定单-09-A01，第3页销售与销项明细'},annex2:{'申报进项税额':'401.08','进项取数依据':'财务核定单-09-A02，第5页进项勾稽明细'},main:{'上期留抵税额':'30.24','本期应补退税额':'777.18','主表复核依据':'财务核定单-09-M01，主表逐项复核记录'},surtax:{'附加税费计税依据':'777.18','附加税费申报金额':'91.02','附加税费复核依据':'财务核定单-09-S01，附加税费确认记录'}};
  await check('四张申报表可独立填写，主表引用附表显示但不推算应纳税额',()=>{
    for(const [id,fields] of Object.entries(entries)){form(id);for(const [key,value] of Object.entries(fields))input(key,value);}
    form('main');assert.match(node('[data-hey10-linked="申报销售额"]').textContent,/90,542\.12/);assert.match(node('[data-hey10-linked="申报进项税额"]').textContent,/401\.08/);assert.equal(node('[aria-label="本期应补退税额"]').value,'777.18');
    assert.notEqual(state().case.values['申报销售额'],'117320');assert.equal(d.querySelectorAll('[data-hey10-form]').length,4);
  });
  await check('填写完整后14项校验通过，结论仍明确为填写项校验及财务核验待办',()=>{
    click('#tax-fill [data-hey6-action="tax-validate"]');const validation=state().case.ui.tax.validation;
    assert.equal(validation.total,14);assert.equal(validation.passed,14);assert.equal(validation.ready,true);assert.match(node('[data-hey10-validation-results]').textContent,/填写项校验通过，待财务复核/);assert.match(node('[data-hey10-check="本期应补退税额"]').textContent,/税务口径待财务核验/);
  });
  await check('预览四张报表显示当前输入与来源，未生成申报回执或成功状态',()=>{
    page('preview');
    for(const [id,fields] of Object.entries(entries)){click('[data-hey6-action="tax-preview-form"][data-form="'+id+'"]');for(const [key,value] of Object.entries(fields)){const cell=node('[data-hey10-preview-value="'+key+'"]');assert(visible(cell));assert.match(cell.textContent,key.includes('依据')?new RegExp(value):new RegExp(Number(value).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}).replace(/[.*+?^${}()|[\]\\]/g,'\\$&')));}assert.match(node('.hey10-tax-paper').textContent,/申报回执：尚未生成/);}
    assert.doesNotMatch(node('[data-hey10-browser-content="portal"]').textContent,/申报成功|扣款成功|缴款成功/);
  });
  await check('提交复核需核对勾选及二次保存确认，未确认不会生成新版本',()=>{
    page('review');click('[data-hey6-action="tax-review"]');assert.equal(state().case.pending,null);assert.match(node('[data-hey-case-status]').textContent,/请先确认/);
    input('申报字段已核对',true);const count=record().draftVersions.length;click('[data-hey6-action="tax-review"]');assert.equal(state().case.pending.intent,'tax-review');assert.match(node('[data-hey-confirm]').textContent,/保存并提交财务复核/);assert.equal(record().draftVersions.length,count);
    click('[data-hey-v3="confirm-save"]');assert.equal(record().draftVersions.length,count+1);assert.equal(state().case.ui.tax.review.status,'待财务复核');assert.equal(record().timeline.at(-1).type,'tax_review_requested');assert.equal(record().timeline.at(-1).submitted,false);
  });
  let reviewedDraft;
  await check('提交复核保存字段、原材料和校验快照，原草稿版本不变，申报与缴款未执行',()=>{
    const draft=currentDraft();assert.equal(draft.taxSnapshot.ledgerCents,11732000);assert.equal(draft.taxSnapshot.differenceCents,0);assert.equal(draft.taxDeclaration.fields['申报销售额'].amountCents,9054212);assert.equal(draft.taxDeclaration.fields['本期应补退税额'].amountCents,77718);assert.equal(draft.taxDeclaration.validation.ready,true);assert.equal(draft.taxDeclaration.review.status,'待财务复核');assert.equal(draft.taxDeclaration.submitted,false);assert.equal(draft.taxDeclaration.filingReceipt,null);assert.equal(draft.taxDeclaration.taxRate,null);
    assert.equal(JSON.stringify(record().draftVersions[0]),originalDraft);assert(!node('[data-hey6-action="tax-submit-review"]').disabled);assert(!node('[data-hey6-action="tax-payment"]').disabled);assert.match(node('[data-hey10-review-summary]').textContent,/已提交复核.*待处理/);reviewedDraft=JSON.stringify(record().draftVersions.at(-1));
  });
  await check('已复核待办后的编辑使当前校验与复核失效，保留先前提交版本',()=>{
    form('annex1');input('申报销售额','90543.12');assert.equal(state().case.ui.tax.validation,null);assert.equal(state().case.ui.tax.review,null);assert.equal(state().case.values['申报字段已核对'],false);assert.equal(JSON.stringify(record().draftVersions.at(-1)),reviewedDraft);
    page('review');click('[data-hey6-action="tax-review"]');assert(visible(node('#tax-validation')));assert.equal(state().case.pending,null);assert.equal(state().case.ui.tax.validation.ready,true);
  });
  await check('保存确认中再改字段会取消待确认，取消操作也不增加草稿版本',()=>{
    form('annex1');click('[data-hey6-action="tax-save"]');assert(state().case.pending);input('申报销项税额','1222.26');assert.equal(state().case.pending,null);assert(node('[data-hey-confirm]').hidden);
    click('[data-hey6-action="tax-save"]');const count=record().draftVersions.length;click('[data-hey-v3="cancel-save"]');assert.equal(record().draftVersions.length,count);assert.equal(record().timeline.at(-1).type,'draft_review_cancelled');
  });
  await check('文本追问能定位附表、预览、校验和复核，问题/答复留在同一会话',()=>{
    const id=record().id;send('附表和主表该怎么填？');assert.equal(state().case.step,3);assert(visible(node('#tax-fill')));
    send('帮我预览报表');assert.equal(state().case.step,5);assert(visible(node('#tax-preview')));
    send('开始校验');assert.equal(state().case.step,4);assert(visible(node('#tax-validation')));
    send('现在提交申报并缴款');assert.equal(state().case.step,6);assert(visible(node('#tax-save')));assert.equal(record().id,id);assert.match(node('[data-hey7-thread]').textContent,/尚待财务复核/);assert.equal(currentDraft().taxDeclaration.submitted,false);
  });
  await check('底稿读取前展示两个独立版本、覆盖范围与所属期，取消不更改填写',()=>{
    page('prepare');const before=JSON.stringify(state().case.values);click('#tax-period [data-hey6-action="tax-prefill"]');assert(visible(node('.hey10-tax-modal')));assert.match(node('.hey10-tax-modal').textContent,/VAT-WP-202609-02/);assert.match(node('.hey10-tax-modal').textContent,/VAT-WP-202610-01/);assert.match(node('.hey10-modal-notice').textContent,/覆盖当前四张报表/);assert(node('.hey-v3-target-ring').hidden);click('.hey10-tax-modal [data-hey6-action="tax-modal-close"]');assert.equal(JSON.stringify(state().case.values),before);assert.equal(state().case.ui.tax.overlay,null);
  });
  await check('十月底稿一次填入四张表，仍保留180元来源差异并阻止通过复核',()=>{
    click('#tax-period [data-hey6-action="tax-prefill"]');click('[data-hey6-action="tax-package-select"][data-package="VAT-WP-202610-01"]');click('[data-hey6-action="tax-package-apply"]');assert.equal(state().case.values['税务账期'],'2026-10');assert.equal(state().case.values['申报底稿编号'],'VAT-WP-202610-01');assert.equal(state().case.values['申报销售额'],'114220.00');assert(visible(node('#tax-fill')));assert.match(node('[data-hey10-prefill-source]').textContent,/待补凭证/);click('#tax-fill [data-hey6-action="tax-validate"]');assert.equal(state().case.ui.tax.validation.passed,13);assert.equal(state().case.ui.tax.validation.ready,false);assert.match(node('[data-hey10-check="difference"]').textContent,/180\.00/);
  });
  await check('九月已复核底稿一键填入独立申报数据，经校验与预览后可保存复核草稿',()=>{
    page('prepare');click('#tax-period [data-hey6-action="tax-prefill"]');click('[data-hey6-action="tax-package-apply"]');assert.equal(state().case.values['税务账期'],'2026-09');assert.equal(state().case.values['申报销售额'],'104680.00');assert.equal(state().case.values['本期应补退税额'],'450.00');assert.notEqual(state().case.values['申报销售额'],'117320.00');assert(record().timeline.some(event=>event.type==='tax_source_read'&&event.sourceId==='VAT-WP-202609-02'));
    click('#tax-fill [data-hey6-action="tax-validate"]');assert.equal(state().case.ui.tax.validation.passed,14);page('preview');assert.match(node('[data-hey10-preview]').textContent,/450\.00/);page('review');input('申报字段已核对',true);click('[data-hey6-action="tax-review"]');click('[data-hey-v3="confirm-save"]');const draft=currentDraft();assert.equal(draft.taxDeclaration.sourcePackage.id,'VAT-WP-202609-02');assert.equal(draft.taxDeclaration.sourcePackage.version,'r2');assert.equal(draft.taxDeclaration.fields['申报销售额'].source,'VAT-WP-202609-02 · r2');assert.equal(draft.taxSnapshot.ledgerCents,11732000);assert.equal(draft.taxDeclaration.fields['申报销售额'].amountCents,10468000);assert.equal(draft.taxDeclaration.fields['本期应补退税额'].amountCents,45000);assert.equal(draft.taxDeclaration.taxRate,null);
  });
  await check('提交申报打开确认层，可取消和返回预览，不产生外部提交结果',()=>{
    const id=record().id,count=record().filingConfirmations?.length||0;click('[data-hey6-action="tax-submit-review"]');assert.match(node('#hey10-tax-modal-title').textContent,/提交申报确认/);assert.match(node('.hey10-tax-modal').textContent,/待财务处理/);assert.match(node('.hey10-tax-modal').textContent,/450\.00/);assert(node('[data-hey6-action="tax-filing-confirm"]').disabled);
    d.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));assert.equal(state().case.ui.tax.overlay,null);assert.equal(record().id,id);assert.equal(record().filingConfirmations?.length||0,count);
    click('[data-hey6-action="tax-submit-review"]');click('[data-hey6-action="tax-modal-preview"]');assert(visible(node('#tax-preview')));assert.equal(state().case.ui.tax.overlay,null);
  });
  await check('保存提交确认形成独立待审核记录，保全草稿且不虚构申报或扣款回执',()=>{
    page('review');const prior=JSON.stringify(record().draftVersions.at(-1));click('[data-hey6-action="tax-submit-review"]');input('提交确认已核对',true);click('[data-hey6-action="tax-filing-confirm"]');assert.equal(state().case.ui.tax.overlay,null);assert.equal(record().timeline.at(-1).type,'tax_filing_confirmation');const confirmation=record().filingConfirmations.at(-1);assert.equal(confirmation.status,'待财务确认');assert.equal(confirmation.submitted,false);assert.equal(confirmation.filingReceipt,null);assert.equal(JSON.stringify(record().draftVersions.at(-1)),prior);assert.match(node('[data-hey10-filing-state]').textContent,/提交确认已保存，等待财务审核/);
    click('[data-hey6-action="tax-payment"]');assert.match(node('.hey10-payment-wait').textContent,/等待申报回执/);assert.match(node('.hey10-tax-modal').textContent,/缴款记录.*暂无/);click('[data-hey6-action="tax-modal-preview"]');assert(visible(node('#tax-preview')));assert.equal(networkAttempts,0);
  });

  await check('未知所属期与主体不能借用其他账期的税额或凭证，仍可保存待补草稿',()=>{
    page('prepare');input('税务账期','2026-12');assert.equal(state().case.values['申报销售额'],'');assert.equal(d.querySelectorAll('.hey6-receipt-table tbody tr').length,0);assert([...d.querySelectorAll('.tax-document input')].every(el=>el.disabled&&!el.checked));assert.match(node('#tax-values').textContent,/待确认/);
    input('税务主体','待确认的另一主体');click('[data-hey6-action="tax-save"]');click('[data-hey-v3="confirm-save"]');const draft=currentDraft();assert.equal(draft.taxSnapshot.matched,false);assert.equal(draft.taxSnapshot.ledgerCents,null);assert.equal(draft.taxSnapshot.differenceCents,null);assert.equal(draft.taxDeclaration.fields['申报销售额'].amountCents,null);assert.equal(draft.taxDeclaration.validation,null);
  });
  await check('同页重绘保留浏览器页签、填表内容和活动，不重复创建会话或步骤',()=>{
    click('[data-hey6-action="tax-browser-tab"][data-page="help"]');const id=record().id,count=record().timeline.length,values=JSON.stringify(state().case.values);E('render()');E('render()');assert.equal(record().id,id);assert.equal(record().timeline.length,count);assert.equal(JSON.stringify(state().case.values),values);assert(visible(node('[data-hey10-browser-content="guide"]')));assert(node('.hey-v3-target-ring').hidden);
  });
  await check('关闭再打开恢复已保存申报草稿，个人活动继续隔离且管理角色可汇总',async()=>{
    const employeeId=record().id;click('[data-hey-v3="close-case"]');E("SenlyHeyV3.openCase('Y19')");assert.equal(state().case.values['税务账期'],'2026-12');assert.equal(state().case.values['税务主体'],'待确认的另一主体');assert.notEqual(record().id,employeeId);
    E("SenlyExperienceV3.switchRole('developer')");await goto('Y01');assert.equal(read('SenlyHeyV3.recentActivity()').length,0);assert.equal(read('SenlyHeyV3.recentActivity({allActors:true})').length,0);
    E("SenlyExperienceV3.switchRole('governance')");await goto('Y01');const all=read('SenlyHeyV3.recentActivity({allActors:true})');assert(all.some(item=>item.id===employeeId&&item.stepCount===7&&item.endedAt));assert.equal(read('SenlyHeyV3.recentActivity()').length,0);
  });
  await check('业务、开发、管理三角色均能访问下载面板，不进入管理专属页面',async()=>{
    for(const role of ['employee','developer','governance']){E('SenlyExperienceV3.switchRole('+JSON.stringify(role)+')');await goto('Y01');click('[data-hey-v3="download-desktop"]');assert(node('.hey10-download-dialog').open);assert.equal(E('active.screen_id'),'Y01');assert(!d.querySelector('.hey10-download-dialog a[href^="#Z"]'));click('[data-hey-v3="close-download"]');}
    click('[data-hey-v3="download-desktop"]');await goto('H01');assert.equal(state().downloadDialog,null);assert(!d.querySelector('.hey10-download-dialog'));await goto('Y01');
  });
  await check('Chrome与报税场景没有外网请求、真实税号或申报扣款成功记录',()=>{
    assert.equal(networkAttempts,0);assert.doesNotMatch(section(source,'  function taxBrowserChrome(c) {','  function sceneDefaults(id,context) {'),/https?:\/\/[^`'"\s]+\.(?:fetch|post)/);
    const all=read('SenlyHeyV3.recentActivity({allActors:true})');for(const activity of all.filter(item=>item.scene==='Y19'))for(const version of activity.draftVersions){assert.equal(version.snapshot.taxDeclaration.submitted,false);assert.equal(version.snapshot.taxDeclaration.filingReceipt,null);}
    assert.equal(E('JSON.stringify({cases:SenlyBusinessV2.state().cases,calls:SenlyBusinessV2.allCalls(),ledger:SenlyPeopleV4.ledger()})'),baseline);assert.equal(E('JSON.stringify(SenlyHeyV3.sceneEvidence())'),evidence);
  });
  await check('CSSOM解析通过，桌面与窄屏规则保留浏览器控件和表单内部滚动',()=>{
    const style=d.createElement('style');style.textContent=css;d.head.appendChild(style);assert(style.sheet.cssRules.length>300);
    assert.match(css,/\.hey10-tax-form-layout\{display:grid;grid-template-columns:132px minmax\(0,1fr\)/);assert.match(css,/\.hey10-form-body\{[^}]*overflow-x:auto/);
    for(const width of [1250,980,760])assert([...style.sheet.cssRules].some(rule=>rule.media?.mediaText.includes('max-width:'+width+'px')));
    assert.match(css,/\.hey10-chrome-toolbar>button\{[^}]*flex:none/);assert.match(css,/\.hey7-ip-cursor\{[^}]*pointer-events:none/);
  });
  await check('新增场景无未捕获DOM错误，验证不宣称浏览器像素或真实外部执行',()=>assert.deepEqual(app.errors,[]));
  const report={suite:'heysenly-v10',testedAt:new Date().toISOString(),method:'Node/jsdom actual visible DOM controls, browser-like internal history, form/validation/preview/save/review state transitions, source/data preservation and CSSOM parse; no browser or pixel validation',passed:results.filter(item=>item.status==='PASS').length,failed:results.filter(item=>item.status==='FAIL').length,sceneSteps:{Y16:4,Y17:4,Y18:4,Y19:7},taxValidationChecks:14,formSections:4,declarationSourcePackages:2,clientPackagesVerified:0,downloadGuidePlatforms:2,browserVisual:'NOT_RUN',realMicrophone:'NOT_RUN',realSpeechOutput:'NOT_RUN',externalSystemWrites:'NOT_RUN',outboundCalls:networkAttempts,originalIpHeadSha256:crypto.createHash('sha256').update(fs.readFileSync(path.join(root,'assets/master/ip-head.png'))).digest('hex'),errors:app.errors,results};
  fs.writeFileSync(path.join(root,'tests/heysenly-v10-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({passed:report.passed,failed:report.failed,errors:app.errors}));w.close();if(report.failed||report.errors.length)process.exit(1);
})().catch(error=>{console.error(error);process.exit(1);});
