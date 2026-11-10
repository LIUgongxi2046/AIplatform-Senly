'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {createApp}=require('./hey-v3-dom-harness.cjs');

(async()=>{
  const app=await createApp(),{w,evaluate:E,goto,errors}=app,d=w.document,checks=[];
  const V=code=>JSON.parse(JSON.stringify(E(code)));
  const state=()=>E('SenlyHeyV3.state()');
  const click=selector=>{const n=d.querySelector(selector);assert(n,'Missing '+selector);assert(!n.disabled,'Disabled '+selector);n.click();return n;};
  const field=(label,value)=>{const n=d.querySelector('[aria-label="'+label+'"]');assert(n,'Missing field '+label);if(typeof value==='boolean')n.checked=value;else n.value=value;n.dispatchEvent(new w.Event('input',{bubbles:true}));return n;};
  const check=async(name,fn)=>{await fn();checks.push({name,status:'PASS'});console.log('PASS '+name);};
  const scene=()=>d.querySelector('[data-hey-case-surface]');
  const originalCases=E('JSON.stringify(SenlyBusinessV2.state().cases)');

  await goto('Y16');
  await check('WPS exposes eight store records, nine business columns and three backed worksheets',()=>{
    assert.equal(scene().querySelectorAll('[data-hey6-sheet-row]').length,8);
    assert.equal(scene().querySelector('.hey6-sheet-column-names').querySelectorAll('td').length,9);
    assert.equal(scene().querySelectorAll('[data-hey6-panel="sheet"]').length,3);
    assert.equal(scene().querySelectorAll('#sheet-chart meter').length,8);
  });
  await check('WPS store values reconcile to the original 601480 total and gross less refunds equals net',()=>{
    const rows=V('SenlyHeyV3.sceneEvidence().stores');assert.equal(rows.reduce((s,r)=>s+r.net,0),60148000);
    const cells=[...scene().querySelectorAll('[data-hey6-sheet-row]')];
    cells.forEach((row,i)=>{const td=row.querySelectorAll('td'),num=n=>Number(td[n].textContent.replaceAll(',',''));assert.equal(num(4)-num(3),num(2));assert.equal(num(2)*100,rows[i].net);});
  });
  await check('WPS issue rows return to their exact store record and source',()=>{
    click('[data-hey6-action="sheet-issues"]');assert(!d.querySelector('#hey6-sheet-issues').hidden);
    click('#hey6-sheet-issues [data-hey6-action="sheet-row"][data-record="S3"]');
    assert(!d.querySelector('#hey6-sheet-detail').hidden);assert(d.querySelector('[data-hey6-sheet-row="S3"]').classList.contains('selected'));
    assert.match(d.querySelector('[data-hey6-sheet-selection]').textContent,/POS-1107-003/);
  });
  await check('WPS rejects an incorrect formula instead of silently reporting the fixed total',()=>{
    field('表格公式','=SUM(C2:C7)');field('汇总金额','1');click('[data-lab-task="sum"]');assert.equal(d.querySelector('[aria-label="汇总金额"]').value,'1');assert.match(state().case.notice,/C2:C9/);
    click('[data-lab-task="save"]');assert.equal(state().case.pending,null);
    field('表格公式','=SUM(C2:C9)');click('[data-lab-task="sum"]');assert.equal(d.querySelector('[aria-label="汇总金额"]').value,'601,480.00');
  });
  await check('WPS narration reveals the chart worksheet before highlighting it',()=>{
    click('[data-hey-v3="next"]');click('[data-hey-v3="next"]');
    assert.equal(state().case.step,2);assert(!d.querySelector('#hey6-sheet-analysis').hidden);assert(d.querySelector('#sheet-chart').classList.contains('hey-v3-current-target'));
  });
  await check('WPS saves an immutable eight-store workbook and edited review note',()=>{
    field('日报复核备注','复核S3退货凭证及S6晚到批次。');click('[data-lab-task="save"]');click('[data-hey-v3="confirm-save"]');
    const draft=V('SenlyHeyV3.drafts().Y16');assert.equal(draft.workbook.rows.length,8);assert.equal(draft.workbook.netCents,60148000);assert.equal(draft.values['日报复核备注'],'复核S3退货凭证及S6晚到批次。');
  });

  E("SenlyBusinessV2.context().caseId='INV-V4-4102'");await goto('Y17');
  const requestSnapshot=E('JSON.stringify(SenlyBusinessV2.case())'),erpContext=V('SenlyDesktopV2.businessContext()');
  await check('ERP renders the selected case, source snapshot and six approval checks',()=>{
    assert.equal(state().case.context.caseId,'INV-V4-4102');assert(scene().textContent.includes('INV-V4-4102'));assert.equal(d.querySelectorAll('#erp-approval tbody tr').length,6);
    assert.equal(d.querySelector('[aria-label="ERP 补货数量"]').value,String(erpContext.quantity));
    assert(d.querySelectorAll('.hey6-erp-main [data-hey6-panel]').length===3);
  });
  await check('ERP unknown receipt retains the exact original request and write-attempt count',()=>{
    click('.hey6-erp-main [data-group="erp"][data-tab="receipt"]');const text=d.querySelector('#hey6-erp-receipt').textContent;
    assert.match(text,/回执未知/);assert(text.includes(erpContext.requestId));assert.match(text,/先查询处理结果/);
    assert.equal(E('SenlyDomain.request(SenlyBusinessV2.case()).writeAttempts'),1);
    assert.equal(d.querySelector('#hey6-erp-receipt a').getAttribute('href'),'#I08?case=INV-V4-4102');
  });
  await check('ERP related-case links carry their own ids rather than the current case',()=>{
    const links=[...scene().querySelectorAll('a[href^="#I03?case="]')];assert.equal(links.length,5);
    for(const a of links){const id=new URLSearchParams(a.getAttribute('href').split('?')[1]).get('case');assert(id);assert.notEqual(id,erpContext.caseId);assert(E(`!!SenlyBusinessV2.state().cases[${JSON.stringify(id)}]`));}
  });
  await check('ERP field changes invalidate approval, amount and pending confirmation without writing source state',()=>{
    const qty=Number(erpContext.quantity)+2;field('ERP 补货数量',String(qty));assert.equal(d.querySelector('#erp-draft-amount').textContent,'待核对');assert.match(d.querySelector('#erp-approval-status').textContent,/重新复核/);
    click('[data-lab-task="save"]');assert(state().case.pending);field('ERP 申请原因','重新核对库存及在途后保存。');assert.equal(state().case.pending,null);
    click('[data-lab-task="save"]');click('[data-hey-v3="confirm-save"]');const draft=V('SenlyHeyV3.drafts().Y17');assert.equal(draft.amount,null);assert.equal(draft.status,'待业务复核');assert.equal(E('JSON.stringify(SenlyBusinessV2.case())'),requestSnapshot);
  });
  await check('ERP narration reflects the edited quantity and automatically opens its approval tab',()=>{
    assert(state().case.info.steps[1][1].includes(String(Number(erpContext.quantity)+2)));
    click('[data-hey-v3="next"]');click('[data-hey-v3="next"]');assert(!d.querySelector('#hey6-erp-approval').hidden);assert(d.querySelector('#erp-approval').classList.contains('hey-v3-current-target'));
  });

  await goto('Y18');
  await check('Video timeline has six contiguous clips totalling 36 seconds and eight assets',()=>{
    const clips=V('SenlyHeyV3.sceneEvidence().clips');assert.equal(clips.length,6);assert.equal(clips.reduce((s,v)=>s+v.duration,0),36);assert.equal(clips[0].start,0);
    for(let i=1;i<clips.length;i++)assert.equal(clips[i].start,clips[i-1].start+clips[i-1].duration);
    assert.equal(d.querySelectorAll('.hey6-track-clips [data-hey6-action="clip"]').length,6);assert.equal(d.querySelectorAll('[data-hey6-cue]').length,6);assert.equal(d.querySelectorAll('.hey6-media-grid>.media-tile,.hey6-media-grid>.hey6-audio-asset').length,8);
  });
  await check('Video main preview and branded outro thumbnail use the preserved PNG artwork',()=>{
    assert.equal(d.querySelector('.hey6-video-frame>img').getAttribute('src'),'assets/master/ip-welcome.png');assert.equal(d.querySelector('.hey6-asset-png').getAttribute('src'),'assets/master/ip-welcome.png');assert(d.querySelector('.hey6-video-safearea'));
  });
  await check('Selecting a clip synchronizes preview, metadata, timecode and the current subtitle',()=>{
    click('.hey6-track-clips [data-record="advice"]');assert.equal(state().case.values['选中片段'],'advice');assert.match(d.querySelector('[data-hey6-selected-file]').textContent,/03_专业咨询/);assert.equal(d.querySelector('[data-hey6-timecode]').textContent,'00:14 / 00:36');assert.equal(d.querySelector('[aria-label="视频字幕"]').value,'专业咨询，认真回应每一个问题');
  });
  await check('Subtitle editing changes only the selected cue and survives clip switching',()=>{
    const before=d.querySelector('[data-hey6-cue="service"]').textContent;field('视频字幕','专业咨询，先了解您的具体需要');assert.equal(d.querySelector('[data-hey6-cue="advice"]').textContent,'专业咨询，先了解您的具体需要');assert.equal(d.querySelector('[data-hey6-cue="service"]').textContent,before);assert.equal(d.querySelectorAll('[data-hey6-cue]').length,6);
    click('.hey6-track-clips [data-record="outro"]');click('.hey6-track-clips [data-record="advice"]');assert.equal(d.querySelector('[aria-label="视频字幕"]').value,'专业咨询，先了解您的具体需要');
  });
  await check('Timeline scrubbing follows the containing clip without an artificial external video render',()=>{
    field('视频播放位置','28.5');assert.equal(state().case.values['选中片段'],'support');assert.equal(d.querySelector('[data-hey6-timecode]').textContent,'00:28 / 00:36');assert.equal(d.querySelector('[aria-label="视频播放位置"]').value,'28.5');
  });
  await check('Reviewed video export stores selected settings and all six caption snapshots',()=>{
    field('视频分辨率','720p');field('视频帧率','30');field('视频格式','MOV');field('视频画幅','9:16');click('[data-lab-task="export"]');assert.match(d.querySelector('[data-hey-confirm]').textContent,/720p · 30 fps · MOV · 9:16/);
    field('视频码率','8 Mbps');assert.equal(state().case.pending,null);click('[data-lab-task="export"]');click('[data-hey-v3="confirm-save"]');
    const draft=V('SenlyHeyV3.drafts().Y18');assert.deepEqual(draft.export,{resolution:'720p',fps:30,format:'MOV',ratio:'9:16',bitrate:'8 Mbps',duration:36});assert.equal(draft.timeline.length,6);assert.equal(draft.timeline.find(x=>x.id==='advice').caption,'专业咨询，先了解您的具体需要');assert.equal(draft.status,'导出配置待使用');
  });
  await check('Reopening a video draft restores the selected clip, settings and captions',async()=>{
    click('[data-hey-v3="close-case"]');E("SenlyHeyV3.openCase('Y18')");assert.equal(d.querySelector('[aria-label="视频分辨率"]').value,'720p');assert.equal(d.querySelector('[data-hey6-cue="advice"]').textContent,'专业咨询，先了解您的具体需要');assert.equal(state().case.values['选中片段'],'support');
  });

  await goto('Y19');
  await check('Tax overview uses five business categories, nine vouchers and a real 180 difference',()=>{
    const data=V('SenlyHeyV3.sceneEvidence().taxPeriods["2026-10"]');assert.equal(data.groups.reduce((s,v)=>s+v,0),12846000);assert.equal(data.documents.reduce((s,v)=>s+v,0),12828000);assert.equal(data.receipts.reduce((s,v)=>s+v,0),12846000);assert.equal(data.documentReceipts.reduce((s,v)=>s+v,0),12828000);
    assert.equal(d.querySelectorAll('#tax-values tbody tr').length,5);assert.equal(d.querySelectorAll('.hey6-receipt-table tbody tr').length,9);assert.equal(d.querySelectorAll('.tax-document input').length,3);assert.match(d.querySelector('#tax-values').textContent,/180\.00/);
  });
  await check('Voucher selection shows the exact source amount, document amount, period and item locator',()=>{
    click('.hey6-tax-main [data-group="tax"][data-tab="receipts"]');click('[data-hey6-action="tax-receipt"][data-record="6"]');const text=d.querySelector('[data-hey6-receipt-detail]').textContent;assert.match(text,/PZ-202610-007/);assert.match(text,/5,300\.00/);assert.match(text,/5,120\.00/);assert.match(text,/180\.00/);assert.match(text,/第7项/);
  });
  await check('Changing the period switches figures, voucher identifiers, review text and narration together',()=>{
    field('税务账期','2026-09');assert.equal(d.querySelectorAll('.hey6-receipt-table tbody tr').length,9);assert.match(d.querySelector('#tax-values').textContent,/117,320\.00/);assert(d.querySelector('.hey6-receipt-table').textContent.includes('PZ-202609-'));assert(!d.querySelector('.hey6-receipt-table').textContent.includes('PZ-202610-'));assert(!d.querySelector('[aria-label="税务核查意见"]').value.includes('180'));assert(!state().case.info.steps[2][1].includes('180'));assert.equal(d.querySelector('[data-hey6-tax-version]').textContent,'FIN-202609-r2');
  });
  await check('Tax incomplete material selection and zero difference are preserved as a review draft',()=>{
    field('材料:账期业务汇总表.xlsx',false);click('[data-lab-task="save"]');assert.match(d.querySelector('[data-hey-confirm]').textContent,/2 \/ 3/);click('[data-hey-v3="confirm-save"]');const draft=V('SenlyHeyV3.drafts().Y19');assert.equal(draft.taxSnapshot.period,'2026-09');assert.equal(draft.taxSnapshot.differenceCents,0);assert.equal(draft.status,'待财务复核');assert.equal(draft.values['材料:账期业务汇总表.xlsx'],false);
  });
  await check('Unknown periods never borrow amounts or vouchers from another period',()=>{
    field('税务账期','2026-12');assert.equal(d.querySelectorAll('.hey6-receipt-table tbody tr').length,0);assert(!d.querySelector('#tax-values').textContent.includes('117,320'));assert.match(d.querySelector('#tax-values').textContent,/待确认/);assert([...d.querySelectorAll('.tax-document input')].every(n=>n.disabled&&!n.checked));
    click('[data-lab-task="save"]');click('[data-hey-v3="confirm-save"]');const snap=V('SenlyHeyV3.drafts().Y19.taxSnapshot');assert.equal(snap.matched,false);assert.equal(snap.ledgerCents,null);assert.equal(snap.documentCents,null);assert.equal(snap.differenceCents,null);
  });
  await check('Changing the subject removes unbound financial evidence and does not mark zero variance',()=>{
    field('税务账期','2026-10');field('税务主体','另一区域待核对');assert.match(d.querySelector('#tax-values').textContent,/主体与材料所属主体不一致/);assert.equal(d.querySelectorAll('#tax-values tbody tr').length,0);assert(!state().case.info.steps[2][1].includes('金额对应一致'));
  });
  await check('Guidance reopens the required worksheet after manual tab changes and requests target scrolling',async()=>{
    const originalScroll=w.HTMLElement.prototype.scrollIntoView,scrolled=[];w.HTMLElement.prototype.scrollIntoView=function(){scrolled.push(this.id);};
    try{
      await goto('Y16');click('[data-hey6-action="sheet-issues"]');assert(d.querySelector('.hey-v3-target-ring').hidden);click('[data-hey-v3="next"]');click('[data-hey-v3="next"]');assert(!d.querySelector('#hey6-sheet-analysis').hidden);assert(scrolled.includes('sheet-chart'));
      await goto('Y17');click('.hey6-erp-main [data-group="erp"][data-tab="receipt"]');click('[data-hey-v3="next"]');assert(!d.querySelector('#hey6-erp-application').hidden);click('[data-hey-v3="next"]');assert(!d.querySelector('#hey6-erp-approval').hidden);assert(scrolled.includes('erp-approval'));
      await goto('Y19');field('税务主体','广东运营中心');field('税务账期','2026-09');click('.hey6-tax-main [data-group="tax"][data-tab="receipts"]');click('[data-hey-v3="next"]');assert(!d.querySelector('#hey6-tax-overview').hidden);click('[data-hey-v3="next"]');assert(scrolled.includes('tax-values'));assert(!d.querySelector('#tax-values').closest('[hidden]'));
    }finally{w.HTMLElement.prototype.scrollIntoView=originalScroll;}
  });
  await check('Changed-period narration, full transcript and saved tax snapshot share the same amount and version',()=>{
    const speech=state().case.info.steps[2][1];assert.match(speech,/117,320\.00/);assert(!speech.includes('128,460'));assert.match(d.querySelector('.hey-v3-case-script').textContent,/117,320\.00/);
    click('[data-lab-task="save"]');click('[data-hey-v3="confirm-save"]');const snap=V('SenlyHeyV3.drafts().Y19.taxSnapshot');assert.equal(snap.period,'2026-09');assert.equal(snap.ledgerCents,11732000);assert.equal(snap.documentCents,11732000);assert.equal(snap.sourceVersion,'FIN-202609-r2');
  });
  await check('Every guided target exists and hidden worksheet targets are revealed during navigation',async()=>{
    for(const id of ['Y16','Y17','Y18','Y19']){await goto(id);for(let i=0;i<state().case.info.steps.length;i++){const target=d.getElementById(state().case.info.steps[i][2]);assert(target,id+' target '+i);assert(!target.closest('[hidden]'),id+' hidden '+i);if(i<state().case.info.steps.length-1)click('[data-hey-v3="next"]');}}
  });
  await check('All four workspaces retain local assets, resolved page links and no global design markers',async()=>{
    for(const id of ['Y16','Y17','Y18','Y19']){await goto(id);assert(!/演示|模拟|设计验证|\btest\b/.test(d.querySelector('.hey-v3-case-dialog').textContent));for(const img of scene().querySelectorAll('img[src]')){const src=img.getAttribute('src');if(src.startsWith('data:'))continue;assert(fs.existsSync(path.join(app.root,src)),src);}for(const a of scene().querySelectorAll('a[href^="#"]')){const target=a.getAttribute('href').slice(1).split('?')[0];assert(E(`!!byId[${JSON.stringify(target)}]`),target);}}
  });
  await check('Expanded scenes leave all original business cases, requests and receipts unchanged',()=>assert.equal(E('JSON.stringify(SenlyBusinessV2.state().cases)'),originalCases));
  await check('No uncaught DOM errors occurred in expanded software interactions',()=>assert.deepEqual(errors,[]));

  const report={suite:'HeySenly v6 expanded software workspaces',testedAt:new Date().toISOString(),passed:checks.length,failed:0,checks,errors,method:'Node/jsdom events and deterministic data checks; original 21-case suite also retained',browserVisual:'NOT_RUN',realAudio:'NOT_RUN',externalSystemWrites:'NOT_RUN'};
  fs.writeFileSync(path.join(app.root,'tests/heysenly-v6-results.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({passed:report.passed,failed:0,errors:[]}));app.w.close();
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
