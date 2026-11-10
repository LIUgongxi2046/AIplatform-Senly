'use strict';
const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{
  const a=await createApp(),w=a.w,d=w.document,results=[];
  const wait=()=>new Promise(resolve=>setTimeout(resolve,0));
  const q=selector=>{const node=d.querySelector(selector);assert.ok(node,'Missing node: '+selector);return node;};
  const click=async selector=>{q(selector).click();await wait();};
  const submit=async selector=>{const form=q(selector);assert.equal(form.checkValidity(),true,'Invalid form: '+selector);form.requestSubmit();await wait();};
  const change=async(selector,value)=>{const node=q(selector);node.value=value;node.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();};
  const test=async(name,fn)=>{await fn();results.push({name,status:'PASS'});};
  try{
    await test('Y16 pause and resume preserve the grant, revocation requires checked scope and a new grant',async()=>{
      await a.goto('Y16');
      const initial=a.evaluate("SenlyDesktopV2.grantFor('Y16').id");
      await click('[data-desktop-action="pause"]');
      assert.match(q('.guide-card').textContent,/已暂停/);
      await click('[data-desktop-action="resume"]');
      assert.equal(a.evaluate("SenlyDesktopV2.grantFor('Y16').id"),initial);
      await click('[data-desktop-action="revoke"]');
      assert.match(q('.guide-card').textContent,/已撤销/);
      assert.equal(d.querySelector('.desktop-annotation'),null);
      await click('[data-desktop-action="authorize"]');
      assert.equal(a.evaluate("SenlyDesktopV2.grantFor('Y16').status"),'revoked');
      q('#lab-consent').checked=true;
      await click('[data-desktop-action="authorize"]');
      assert.notEqual(a.evaluate("SenlyDesktopV2.grantFor('Y16').id"),initial);
      assert.ok(d.querySelector('.desktop-annotation'));
    });
    await test('a new window requires consent and the context preview submits the selected window',async()=>{
      await a.goto('Y17');
      assert.match(q('.guide-card').textContent,/确认当前窗口/);
      q('#lab-consent').checked=true;await click('[data-desktop-action="authorize"]');
      assert.equal(a.evaluate("SenlyDesktopV2.labState('Y17').authorized"),true);
      await a.goto('Y03');
      q('#desktop-context-form [name="scenario"]').value='Y18';
      q('#desktop-context-form [name="purpose"]').value='本次校对门店视频字幕';
      await submit('#desktop-context-form');
      assert.equal(q('#content').dataset.page,'Y04');
      assert.match(q('#content').textContent,/本次校对门店视频字幕/);
      q('#desktop-grant-form [name="scopeConfirmed"]').checked=true;
      await submit('#desktop-grant-form');
      assert.equal(q('#content').dataset.page,'Y18');
      assert.equal(a.evaluate("SenlyDesktopV2.grantFor('Y18').purpose"),'本次校对门店视频字幕');
    });
    await test('voice targets require separate field confirmations and save a draft without a business write',async()=>{
      await a.goto('Y17');
      q('#hey-transcript').value='佛山禅城祖庙店补货电子体温计二十二支，金额792元，发送给陈嘉宁';
      q('#hey-transcript').dispatchEvent(new w.Event('input',{bubbles:true}));
      await submit('#hey-form');
      assert.equal(q('#hey-critical-preview').hidden,false);
      assert.equal(a.evaluate('SenlyDesktopV2.state().voice.draft'),null);
      q('#hey-critical-preview').querySelectorAll('input[type="checkbox"]').forEach(input=>input.checked=true);
      await submit('#hey-form');
      const draft=a.evaluate('SenlyDesktopV2.state().voice.draft');
      assert.equal(draft.fields.quantity,'22');assert.equal(draft.fields.amount,'792');
      assert.equal(draft.fields.recipient,'陈嘉宁');
      assert.equal(a.evaluate('SenlyDomain.request(SenlyBusinessV2.case())'),null);
    });
    await test('demo identity switching stops mocked recording, clears the draft and revokes the prior grant',async()=>{
      let recognition;
      w.SpeechRecognition=class{
        constructor(){recognition=this;}
        start(){this.onstart?.();}
        stop(){this.onend?.();}
        abort(){this.aborted=true;this.onend?.();}
      };
      await change('#hey-voice-mode','conversation');
      await click('[data-action="hey-listen"]');
      assert.equal(recognition.continuous,true);
      assert.equal(q('#hey-mic-state').textContent,'麦克风开启');
      const prior=a.evaluate("SenlyDesktopV2.grantFor('Y17').id");
      await change('#workbench-view','governance');
      assert.equal(recognition.aborted,true);
      assert.equal(q('#hey-mic-state').textContent,'麦克风关闭');
      assert.equal(q('#hey-transcript').value,'');
      assert.equal(a.evaluate('SenlyDesktopV2.state().task.employee'),'陈嘉宁');
      assert.equal(a.evaluate('SenlyDesktopV2.state().voice.draft'),null);
      assert.equal(a.evaluate('SenlyDesktopV2.state().grants['+JSON.stringify(prior)+'].status'),'revoked');
      assert.equal(a.evaluate("SenlyDesktopV2.labState('Y17').authorized"),false);
      const session=a.evaluate('SenlyDesktopV2.state().voice.sessions[0]');
      assert.equal(session.employeeId,'EMP-DEMO-LXQ');
      assert.equal(session.providerCost,null);
    });
    await test('locking masks simulated desktop surfaces and unlocking creates a new OS session',async()=>{
      const prior=a.evaluate('SenlyDesktopV2.state().device.osSessionId');
      await a.goto('Y12');await click('[data-desktop-action="lock"]');
      await a.goto('Y17');
      assert.equal(d.querySelector('.simulated-app'),null);
      assert.match(q('main h1').textContent,/锁屏/);
      await click('[data-desktop-action="unlock"]');
      assert.equal(q('#content').dataset.page,'Y03');
      assert.notEqual(a.evaluate('SenlyDesktopV2.state().device.osSessionId'),prior);
    });
    await test('action preview binds its approval and original request, and stop releases the lease',async()=>{
      a.evaluate("(()=>{const c=SenlyBusinessV2.case();SenlyDomain.createRequest(c,'李晓晴');SenlyDomain.decide(c,'approve','本地测试：审批参数快照核对',c.owner);persist();})()");
      const request=a.evaluate('SenlyDomain.request(SenlyBusinessV2.case()).id');
      await a.goto('Y09');
      q('#desktop-action-grant-form').querySelectorAll('input[type="checkbox"]').forEach(input=>input.checked=true);
      await submit('#desktop-action-grant-form');
      assert.equal(q('#content').dataset.page,'Y10');
      assert.equal(a.evaluate('SenlyDesktopV2.state().inputLease.status'),'active');
      await click('[data-desktop-action="step-action"]');
      await click('[data-desktop-action="step-action"]');
      assert.equal(a.evaluate('SenlyDesktopV2.state().action.previewRequestId'),'PREVIEW-'+request);
      await click('[data-desktop-action="stop-action"]');
      assert.equal(q('#content').dataset.page,'Y11');
      assert.equal(a.evaluate('SenlyDesktopV2.state().inputLease.status'),'released');
      await click('[data-desktop-action="query-action"]');
      assert.equal(a.evaluate('SenlyDesktopV2.state().action.receipt.requestId'),'PREVIEW-'+request);
      assert.equal(a.evaluate('SenlyDomain.request(SenlyBusinessV2.case()).status'),'approved');
    });
    await test('certification evidence records pending review without claiming a passed native test',async()=>{
      await a.goto('Z08');
      const form=q('#desktop-cert-form');
      form.elements.versions.value='TEST-CLIENT / OS-BUILD';
      form.elements.evidence.value='LOCAL-DOM-EVIDENCE-01';
      await submit('#desktop-cert-form');
      assert.match(q('main').textContent,/待复核/);
      assert.equal(a.evaluate('Object.values(SenlyDesktopV2.state().certification)[0].status'),'待复核');
    });
    assert.deepEqual(a.errors,[]);
    const result={type:'jsdom DOM events; chart/editor/geometry adapters and mock SpeechRecognition; not a browser, visual, microphone or audio test',testedAt:new Date().toISOString(),passed:results.length,failed:0,uncaught:a.errors,results};
    fs.writeFileSync(a.root+'/tests/desktop-dom-events-results.json',JSON.stringify(result,null,2));
    console.log(JSON.stringify(result,null,2));
  }catch(error){
    console.error(JSON.stringify({passed:results.length,results,error:error.stack,uncaught:a.errors},null,2));process.exitCode=1;
  }finally{a.dom.window.close();}
})().catch(error=>{console.error(error);process.exit(1);});
