const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
 const htmlPath=process.argv[2]||path.resolve(__dirname,'../dist/Senly_AIplatform_v5_2026-11-08.html');
 const a=await createApp({htmlPath}),d=a.w.document,E=a.evaluate,checks=[];
 assert.match(d.querySelector('h1').textContent,/业务工作台/);assert(d.querySelector('.hero-character').src.startsWith('data:image/png'));checks.push('cold initialization and embedded original IP');
 E("SenlyBusinessV2.context().workbench='governance'");await a.goto('U08');assert.equal(d.querySelectorAll('.people-rank-table tbody tr').length,10);assert(E('SenlyPeopleV4.reconciliation().every(r=>r.matched)'));checks.push('employee ranking and Agent-period reconciliation');
 await a.goto('U09?employee=EMP-1001');assert.match(d.querySelector('h1').textContent,/李晓晴/);assert(d.querySelectorAll('[data-people-agent]').length>1);checks.push('employee detail deep link');
 E("SenlyBusinessV2.context().workbench='developer';SenlyDevV4.openProject('inventory','D03')");await a.goto('D03');assert(d.querySelector('[data-dev-form="debug"]'));assert(d.querySelector('.dev4-debug-main'));checks.push('developer debugging workspace');
 for(const id of ['K13','F10','I01','V02','Y01']){await a.goto(id);assert(d.querySelector('main h1'));assert(!/页面初始化未完成/.test(d.querySelector('main').textContent));}checks.push('knowledge, workflow, business, observability and voice entry routes');
 const externals=[...d.querySelectorAll('img[src]')].map(x=>x.getAttribute('src')).filter(x=>!x.startsWith('data:'));assert.equal(externals.length,0);assert.equal(a.errors.length,0);checks.push('runtime icon paths resolve to embedded assets');
 const report={type:'Standalone HTML DOM/JavaScript smoke with editor/chart/geometry adapters and without styles; not a browser rendering or audio test',testedAt:new Date().toISOString(),source:path.basename(htmlPath),passed:checks.length,failed:0,checks,uncaught:a.errors};
 fs.writeFileSync(path.join(a.root,'tests/portable-dom-v5-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));a.w.close();
})().catch(e=>{console.error(e);process.exit(1)});
