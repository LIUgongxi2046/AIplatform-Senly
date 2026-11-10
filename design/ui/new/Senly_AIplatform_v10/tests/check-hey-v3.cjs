const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createApp}=require('./hey-v3-dom-harness.cjs');

(async()=>{
  const app=await createApp(),{w,evaluate,goto,errors}=app,d=w.document,results=[];
  const click=selector=>{const n=d.querySelector(selector);assert(n,'Missing clickable '+selector);assert(!n.disabled,'Disabled '+selector);n.click();return n;};
  const state=()=>evaluate('SenlyHeyV3.state()');
  const check=(name,fn)=>{fn();results.push({name,status:'PASS'});};
  const speech={spoken:[],cancelled:0};
  w.SpeechSynthesisUtterance=class{constructor(text){this.text=text;}};
  w.speechSynthesis={speak(u){speech.spoken.push(u);u.onstart?.();},cancel(){speech.cancelled++;},getVoices(){return[{lang:'zh-CN'}];}};

  await goto('Y01');
  check('Y01 uses original IP and four concise case launchers without technical forms',()=>{
    assert.equal(d.querySelectorAll('[data-hey-v3-page] [data-hey-v3="case"]').length,4);
    assert.equal(d.querySelector('[data-hey-v3-page] .hey-v3-character img').getAttribute('src'),'assets/master/ip-welcome.png');
    assert(!d.querySelector('[data-hey-v3-page] [data-desktop-action]'));
    assert(!/演示|模拟|设计验证|\btest\b|本地示例/.test(d.querySelector('[data-hey-v3-page]').textContent));
    assert.equal(speech.spoken.length,0,'Entering page must not autoplay');
  });
  for(const id of ['Y16','Y17','Y18','Y19']) {
    click(`[data-hey-v3="case"][data-scene="${id}"]`);
    check(`${id} opens in the same Y01, retains software surface and moves its highlight`,()=>{
      assert.equal(evaluate('active.screen_id'),'Y01');
      assert.equal(state().case.id,id);
      assert(d.querySelector('.hey-v3-case-dialog[open] .simulated-app'));
      assert(!/演示|模拟|设计验证|\btest\b|本地示例/.test(d.querySelector('.hey-v3-case-dialog').textContent));
      assert.equal(d.querySelector('.hey-v3-target-ring>span').textContent,'1');
      click('.hey-v3-case-dialog [data-hey-v3="next"]');
      assert.equal(state().case.step,1);assert.equal(d.querySelector('.hey-v3-target-ring>span').textContent,'2');
      click('[data-hey-v3="close-case"]');assert(!d.querySelector('.hey-v3-case-dialog'));
    });
  }
  for(const id of ['Y16','Y17','Y18','Y19']) {
    await goto(id);
    check(`${id} deep link opens the shared main interface and matching dialog`,()=>{
      assert(d.querySelector('[data-hey-v3-page]'));assert.equal(state().case.id,id);
      assert.equal(d.querySelectorAll('.hey-v3-case-dialog').length,1);
      assert(!d.querySelector('.desktop-lab'));
    });
  }
  await goto('Y16');
  check('One click narrates all steps without saving or changing business data',()=>{
    const before=evaluate('JSON.stringify(SenlyBusinessV2.case())');
    const start=speech.spoken.length;click('[data-hey-v3="play-all"]');
    for(let i=0;i<4;i++){assert.equal(state().case.step,i);assert.equal(speech.spoken.length,start+i+1);speech.spoken[start+i].onend();}
    assert.equal(state().case.complete,true);assert.equal(state().case.playing,false);
    assert(!evaluate('saved.heyV3.sessions[SenlyBusinessV2.actor()].drafts.Y16'));
    assert.equal(evaluate('JSON.stringify(SenlyBusinessV2.case())'),before);
  });
  check('Stop and close cancel narration and ignore delayed speech callbacks',()=>{
    click('[data-hey-v3="replay"]');const old=speech.spoken.at(-1),cancelled=speech.cancelled;
    click('[data-hey-v3="stop-case"]');old.onend();assert.equal(state().case.step,0);assert.equal(state().case.playing,false);assert(speech.cancelled>cancelled);
    click('[data-hey-v3="play-all"]');const pending=speech.spoken.at(-1);click('[data-hey-v3="close-case"]');pending.onend();assert.equal(state().case,null);assert(!d.querySelector('.hey-v3-case-dialog'));
  });
  await goto('Y17');
  check('ERP edits remain a separate draft; changed parameters require fresh confirmation',()=>{
    const original=evaluate('JSON.stringify(SenlyBusinessV2.case())'),originalQuantity=state().case.context.quantity;
    const q=d.querySelector('[aria-label="ERP 补货数量"]');q.value=String(Number(originalQuantity)+3);q.dispatchEvent(new w.Event('input',{bubbles:true}));
    assert.match(d.querySelector('#erp-draft-amount').textContent,/待核对/);
    click('[data-hey-case-surface] [data-lab-task="save"]');assert(state().case.pending);assert.match(d.querySelector('[data-hey-confirm]').textContent,/待重新核对/);
    q.value=String(Number(originalQuantity)+4);q.dispatchEvent(new w.Event('input',{bubbles:true}));assert.equal(state().case.pending,null);
    click('[data-hey-case-surface] [data-lab-task="save"]');click('[data-hey-v3="confirm-save"]');
    const draft=evaluate('saved.heyV3.sessions[SenlyBusinessV2.actor()].drafts.Y17');assert.equal(draft.values['ERP 补货数量'],q.value);assert.equal(draft.status,'待业务复核');assert.equal(draft.amount,null);
    assert.equal(evaluate('JSON.stringify(SenlyBusinessV2.case())'),original);
  });
  await goto('Y18');
  check('Video export saves reviewed configuration only',()=>{
    click('[data-lab-task="export"]');assert.match(d.querySelector('[data-hey-confirm]').textContent,/1080p/);click('[data-hey-v3="confirm-save"]');
    const draft=evaluate('saved.heyV3.sessions[SenlyBusinessV2.actor()].drafts.Y18');assert.equal(draft.export.format,'MP4');assert.equal(draft.status,'导出配置待使用');assert.match(d.querySelector('[data-hey-case-status]').textContent,/在剪映/);
  });
  await goto('Y19');
  check('Tax review preserves selected period and incomplete materials for professional review',()=>{
    const period=d.querySelector('[aria-label="税务账期"]');period.value='2026-09';period.dispatchEvent(new w.Event('input',{bubbles:true}));
    const material=d.querySelector('.tax-document input');material.checked=false;material.dispatchEvent(new w.Event('input',{bubbles:true}));
    click('[data-hey-case-surface] [data-lab-task="save"]');assert.match(d.querySelector('[data-hey-confirm]').textContent,/2 \/ 3/);click('[data-hey-v3="confirm-save"]');
    const draft=evaluate('saved.heyV3.sessions[SenlyBusinessV2.actor()].drafts.Y19');assert.equal(draft.values['税务账期'],'2026-09');assert.equal(draft.status,'待财务复核');
  });
  check('Unsupported microphone provides visible editable text inside the active dialog',()=>{
    delete w.SpeechRecognition;delete w.webkitSpeechRecognition;click('.hey-v3-case-dialog [data-hey-v3="mic"]');
    assert.equal(d.querySelector('.hey-v3-case-input').open,true);assert(d.activeElement.closest('.hey-v3-case-dialog'));assert.match(d.querySelector('[data-hey-case-status]').textContent,/文字输入/);
  });
  const recognitions=[];
  w.SpeechRecognition=class{constructor(){recognitions.push(this);}start(){this.onstart?.();}stop(){this.onend?.();}abort(){this.onend?.();}};
  check('Voice controls advance locally; denied and stopped sessions never issue a write',()=>{
    click('.hey-v3-case-dialog [data-hey-v3="mic"]');const rec=recognitions.at(-1);rec.onresult({results:[[{transcript:'下一步'}]]});rec.onend();assert.equal(state().case.step,1);
    click('.hey-v3-case-dialog [data-hey-v3="mic"]');const denied=recognitions.at(-1);denied.onerror({error:'not-allowed'});assert.equal(state().mic,false);assert.match(state().status,/权限/);
    const count=evaluate('saved.heyV3.sessions[SenlyBusinessV2.actor()].messages.length');click('.hey-v3-case-dialog [data-hey-v3="mic"]');const cancelled=recognitions.at(-1);cancelled.onresult({results:[[{transcript:'提交税务申报'}]]});click('[data-hey-v3="stop-case"]');cancelled.onend();assert.equal(evaluate('saved.heyV3.sessions[SenlyBusinessV2.actor()].messages.length'),count);
  });
  await goto('Y17');
  check('A voice quantity change prepares a new review with the spoken number',()=>{
    click('.hey-v3-case-dialog [data-hey-v3="mic"]');const rec=recognitions.at(-1);rec.onresult({results:[[{transcript:'把补货数量改为37箱并保存'}]]});rec.onend();
    assert.equal(d.querySelector('[aria-label="ERP 补货数量"]').value,'37');assert.equal(state().case.pending.draft.values['ERP 补货数量'],'37');
    assert.equal(evaluate('saved.heyV3.sessions[SenlyBusinessV2.actor()].drafts.Y17.values["ERP 补货数量"]')=== '37',false);
    const usage=evaluate('SenlyDesktopV2.state().voice.sessions[0]');assert.equal(usage.providerCost,null);assert.equal(usage.providerUsage,null);
  });
  await goto('Y21');
  check('Cross-application progress shows saved draft review states without claiming completion',()=>{
    const text=d.querySelector('.cross-app-steps').textContent;assert.match(text,/待业务复核/);assert.match(text,/待财务复核/);assert.match(text,/导出配置待使用/);assert(!text.includes('已完成'));
  });
  await goto('W01');
  check('Global assistant opens over current page; case close returns to it without duplicates',()=>{
    evaluate('SenlyHeyV3.open()');assert(d.querySelector('.hey-v3-assistant-dialog[open]'));assert.equal(evaluate('active.screen_id'),'W01');
    click('.hey-v3-assistant-dialog [data-scene="Y16"]');assert(!d.querySelector('.hey-v3-assistant-dialog').open);assert(d.querySelector('.hey-v3-case-dialog[open]'));
    d.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));assert(!d.querySelector('.hey-v3-case-dialog'));assert(d.querySelector('.hey-v3-assistant-dialog').open);
    click('[data-hey-v3="close-assistant"]');assert(!d.querySelector('.hey-v3-assistant-dialog'));
  });
  await goto('Y16');
  click('[data-hey-v3="play-all"]');const stale=speech.spoken.at(-1);await goto('W01');
  check('Route disposal stops audio and removes all HeySenly dialogs',()=>{stale.onend();assert.equal(state().case,null);assert.equal(state().speech,false);assert(!d.querySelector('.hey-v3-case-dialog,.hey-v3-assistant-dialog'));});
  await goto('Y17');
  click('[data-hey-case-surface] [data-lab-task="save"]');
  click('.hey-v3-case-dialog [data-hey-v3="mic"]');const identityRecording=recognitions.at(-1);
  const previousActor=evaluate('SenlyBusinessV2.actor()');const workbench=d.querySelector('#workbench-view');workbench.value='governance';workbench.dispatchEvent(new w.Event('change',{bubbles:true}));
  await new Promise(resolve=>setTimeout(resolve,0));
  check('Actor change cancels old voice and keeps critical drafts scoped to their owner',()=>{
    assert.notEqual(evaluate('SenlyBusinessV2.actor()'),previousActor);assert.equal(state().mic,false);assert(!state().case?.pending);
    identityRecording.onresult({results:[[{transcript:'补货99箱并保存'}]]});identityRecording.onend();
    assert(!evaluate('saved.heyV3.sessions[SenlyBusinessV2.actor()].drafts.Y17'));assert(!state().case?.pending);
  });
  assert.deepEqual(errors,[]);
  const evidence={kind:'DOM interaction validation',scope:'HeySenly Y01, Y16–Y19 and global compact assistant',tests:results,passed:results.length,errors,browserVisual:'NOT_RUN',realMicrophone:'NOT_RUN',realSpeechOutput:'NOT_RUN',externalSystemWrites:'NOT_RUN',adapters:'jsdom geometry/dialog/editor adapters; controlled SpeechRecognition and SpeechSynthesis mocks; no browser or hardware access'};
  fs.writeFileSync(path.join(app.root,'tests','hey-v3-dom-results.json'),JSON.stringify(evidence,null,2));
  console.log(JSON.stringify(evidence,null,2));app.dom.window.close();
})().catch(error=>{console.error(error.stack);process.exitCode=1;});
