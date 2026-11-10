'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {createApp}=require('./dom-harness.cjs');
(async()=>{
 const a=await createApp(),d=a.w.document,E=a.evaluate,checks=[];
 const check=async(name,fn)=>{await fn();checks.push(name);console.log('PASS '+name);};
 await check('initial business home contains no floating HeySenly entry',()=>{assert.equal(E('active.screen_id'),'H01');assert.equal(d.querySelector('#hey-launcher'),null);});
 await check('all three role homes preserve the original full IP and omit the launcher',async()=>{
  for(const role of ['employee','developer','governance']){E(`SenlyExperienceV3.switchRole(${JSON.stringify(role)})`);await a.goto('H01');assert.equal(d.querySelectorAll('.home-hero .hero-character').length,1);assert.equal(d.querySelector('.hero-character').getAttribute('src'),'assets/master/ip-welcome.png');assert.equal(d.querySelector('#hey-launcher'),null);}
 });
 await check('conversation, ranking, application and editor pages have no launcher or tab stop',async()=>{
  for(const [role,id] of [['employee','W02'],['employee','A01'],['governance','U08'],['developer','F02']]){E(`SenlyExperienceV3.switchRole(${JSON.stringify(role)})`);await a.goto(id);assert.equal(d.querySelector('#hey-launcher'),null,id);assert.equal(d.body.classList.contains('hey-launcher-page'),false,id);}
 });
 await check('HeySenly home creates one labelled entry and returns focus to voice input',async()=>{
  E("SenlyExperienceV3.switchRole('employee')");await a.goto('Y01');const button=d.querySelector('#hey-launcher');assert.ok(button);assert.equal(button.type,'button');assert.ok(button.getAttribute('aria-label').includes('HeySenly'));button.click();assert.equal(d.activeElement,d.querySelector('[data-hey-v3-page] [data-hey-v3="mic"]'));assert.equal(d.querySelector('.hey-v3-assistant-dialog[open]'),null);assert.equal(d.querySelectorAll('#hey-launcher').length,1);
 });
 await check('leaving HeySenly removes its entry and closes the voice dialog',async()=>{
  await a.goto('W02');assert.equal(d.querySelector('#hey-launcher'),null);assert.equal(d.querySelector('.hey-v3-assistant-dialog[open]'),null);assert.ok(d.querySelector('#chat-form'));
 });
 await check('HeySenly settings retains one usable entry and returning home does not duplicate it',async()=>{
  await a.goto('Y02');assert.equal(d.querySelectorAll('#hey-launcher').length,1);d.querySelector('#hey-launcher').click();assert.ok(d.querySelector('.hey-v3-assistant-dialog[open]'));await a.goto('Y01');E('render()');assert.equal(d.querySelectorAll('#hey-launcher').length,1);
 });
 await check('scene deep links keep the correct dialog and remove it on unrelated navigation',async()=>{
  for(const id of ['Y16','Y17','Y18','Y19']){await a.goto(id);assert.equal(E('SenlyHeyV3.state().case.id'),id);assert.equal(d.querySelectorAll('#hey-launcher').length,1);assert.ok(d.querySelector('.hey-v3-case-dialog[open]'));await a.goto('H01');assert.equal(d.querySelector('#hey-launcher'),null);assert.equal(d.querySelector('.hey-v3-case-dialog[open]'),null);}
 });
 await check('workspace navigation produces no uncaught DOM errors',()=>assert.deepEqual(a.errors,[]));
 const report={suite:'v6-workspace-navigation-and-launcher',testMode:'Node/jsdom DOM events; no browser visual verification',testedAt:new Date().toISOString(),passed:checks.length,failed:0,checks,uncaught:a.errors};fs.writeFileSync(path.join(a.root,'tests/workspace-v6-results.json'),JSON.stringify(report,null,2)+'\n');console.log(JSON.stringify({passed:checks.length,failed:0}));a.w.close();
})().catch(e=>{console.error(e);process.exitCode=1});
