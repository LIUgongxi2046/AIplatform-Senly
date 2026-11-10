'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {createApp}=require('./dom-harness.cjs');

(async()=>{
  const app=await createApp(),w=app.w,d=w.document,results=[];
  const wait=()=>new Promise(resolve=>setTimeout(resolve,10));
  const evaluate=app.evaluate;
  const json=code=>JSON.parse(evaluate('JSON.stringify('+code+')'));
  const q=selector=>{const n=d.querySelector(selector);assert.ok(n,'Missing '+selector);return n;};
  const click=async selector=>{q(selector).click();await wait();};
  const submit=async selector=>{const form=q(selector);assert.equal(form.checkValidity(),true,'Invalid '+selector);form.requestSubmit();await wait();};
  const test=async(name,fn)=>{await fn();results.push({name,status:'PASS'});};
  try{
    await test('9 original agents remain intact alongside 3 technical agents with explicit system integrations',async()=>{
      const all=json('SenlyProductV3.agents()'),agents=all.filter(a=>!a.technical);assert.equal(all.length,12);assert.equal(agents.length,9);assert.equal(new Set(all.map(a=>a.id)).size,12);assert.ok(agents.every(a=>a.systems.length>=2&&a.prompt&&a.entry));
      assert.deepEqual(agents.map(a=>a.name),json('DEMO.apps.slice(0,9).map(a=>a[0])'));
    });
    await test('agent statistics use the selected daily buckets and their own denominators',async()=>{
      const a=json('SenlyProductV3.agents()[0]');assert.equal(a.summary.calls,1286);assert.equal(a.summary.success,1276);assert.equal(a.summary.adopted,1206);
      const day=json("SenlyProductV3.agentSummary(SenlyProductV3.agents()[0],'today')");assert.equal(day.calls,177);assert.equal(day.failures,1);assert.equal(day.cost,125.9);
    });
    await test('8 complete business skills contain instructions, dependencies, samples and five files',async()=>{
      const all=json('SenlyProductV3.skills()'),skills=all.filter(s=>s.category!=='技术研发');assert.equal(all.length,11);assert.equal(skills.length,8);
      for(const s of skills){assert.ok(s.instructions.length>600,s.slug);assert.ok(s.steps.length>=5);assert.ok(s.dependencies.length>=3);assert.ok(s.references.length);const files=json(`SenlyProductV3.filesFor(SenlyProductV3.snapshot(${JSON.stringify(s.slug)}))`);assert.equal(Object.keys(files).length,5);assert.ok(Object.values(files).every(x=>typeof x==='string'&&x.length>20));}
    });
    await test('report calculations change with the supplied numbers and guard zero denominators',async()=>{
      const out=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('daily-operations-report'),{store_name:'目标门店',report_date:'2026-11-07',net_sales:1000,orders:4,comparison_sales:800,source_version:'ERP-v9'}).output");assert.equal(out.average_order,250);assert.equal(out.change_percent,25);assert.equal(out.citations[0].version,'ERP-v9');
      const zero=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('daily-operations-report'),{store_name:'目标门店',report_date:'2026-11-07',net_sales:0,orders:0,comparison_sales:0,source_version:'ERP-v9'}).output");assert.equal(zero.average_order,null);assert.equal(zero.change_percent,null);
    });
    await test('replenishment preserves units and source versions and permits a true zero recommendation',async()=>{
      const out=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('replenishment-review'),{store_name:'佛山禅城祖庙店',product_name:'电子体温计',product_id:'SKU-100246',unit:'支',available:8,target_stock:30,in_transit:0,unit_price:30,source_version:'WMS-v6'}).output");assert.equal(out.quantity,22);assert.equal(out.amount,660);assert.equal(out.unit,'支');assert.equal(out.source_version,'WMS-v6');
      const zero=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('replenishment-review'),{store_name:'目标店',product_name:'商品',product_id:'SKU-1',unit:'支',available:40,target_stock:30,in_transit:4,unit_price:30,source_version:'WMS-v6'}).output");assert.equal(zero.quantity,0);assert.equal(zero.status,'当前无需补货');
    });
    await test('missing required inputs and negative quantities do not produce outputs',async()=>{
      const missing=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('replenishment-review'),{})");assert.equal(missing.output,null);assert.ok(missing.errors.length>=8);
      const bad=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('replenishment-review'),{...SenlyProductV3.snapshot('replenishment-review').example.input,available:-1})");assert.equal(bad.output,null);
    });
    await test('knowledge answers exclude ungrounded questions and wrong roles or versions',async()=>{
      const accepted=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('source-grounded-answer'),SenlyProductV3.snapshot('source-grounded-answer').example.input).output");assert.equal(accepted.citations.length,1);
      for(const patch of [{question:'明天会下雨吗？'},{role:'未授权岗位'},{document_version:'v1.0'}]){const x=json(`SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('source-grounded-answer'),{...SenlyProductV3.snapshot('source-grounded-answer').example.input,...${JSON.stringify(patch)}}).output`);assert.equal(x.citations.length,0);}
    });
    await test('customer replies retain ticket and order identities and remain unsent drafts',async()=>{
      const x=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('ticket-response'),SenlyProductV3.snapshot('ticket-response').example.input).output");assert.equal(x.ticket_id,'CS-20261107-0186');assert.equal(x.order_id,'SO-20261105-2098');assert.equal(x.sent,false);assert.equal(x.status,'待客服确认');
    });
    await test('reconciliation identifies the exact row difference and rejects duplicate keys',async()=>{
      const x=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('reconciliation-review'),SenlyProductV3.snapshot('reconciliation-review').example.input).output");assert.equal(x.business_total,128460);assert.equal(x.settlement_total,128360);assert.equal(x.differences[0].id,'SO-1002');assert.equal(x.difference,100);
      const duplicate=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('reconciliation-review'),{...SenlyProductV3.snapshot('reconciliation-review').example.input,business_rows:[{id:'SO-1',amount:1},{id:'SO-1',amount:2}]})");assert.equal(duplicate.output,null);assert.match(duplicate.errors[0],/重复/);
    });
    await test('training distinguishes unanswered, wrong and correct answers using the bound course',async()=>{
      const base="SenlyProductV3.snapshot('staff-coaching')";
      const wrong=json(`SenlyProductV3.evaluateSkill(${base},${base}.example.input).output`);assert.equal(wrong.score,0);assert.equal(wrong.retraining_required,true);
      const correct=json(`SenlyProductV3.evaluateSkill(${base},{...${base}.example.input,answer:'门店负责人'}).output`);assert.equal(correct.score,100);
      const unanswered=json(`SenlyProductV3.evaluateSkill(${base},{...${base}.example.input,answer:''}).output`);assert.equal(unanswered.score,null);
    });
    await test('supplier and pharmacy reviews report the specific invalid sources',async()=>{
      const supplier=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('supplier-qualification'),SenlyProductV3.snapshot('supplier-qualification').example.input).output");assert.equal(supplier.expired,1);assert.equal(supplier.expiring,1);assert.equal(supplier.followups.length,2);
      const evidence=json("SenlyProductV3.evaluateSkill(SenlyProductV3.snapshot('evidence-review'),SenlyProductV3.snapshot('evidence-review').example.input).output");assert.equal(evidence.usable,2);assert.equal(evidence.gaps[0].name,'历史补充材料');
    });
    await test('all seven module routes render without generic duplicate tabs or missing content',async()=>{
      evaluate("SenlyBusinessV2.context().workbench='developer'");
      for(const id of ['A01','A02','S01','S02','S03','S05','S06']){await app.goto(id);assert.ok(q('#content').textContent.length>200);assert.ok(q('.product-v3'));assert(d.querySelectorAll('.nav7-secondary').length<=1);assert.equal(d.querySelectorAll('.section-nav:not(.nav7-secondary):not(.product-tabs)').length,0);for(const tabs of d.querySelectorAll('.product-tabs'))assert(tabs.querySelector('[data-product-action]'));}
    });
    await test('agent search finds systems case-insensitively and the period changes visible counts',async()=>{
      await app.goto('A01');assert.equal(d.querySelectorAll('.product-agent-card').length,12);
      const search=q('#product-agent-search');search.value='crm';search.dispatchEvent(new w.Event('input',{bubbles:true}));await wait();assert.equal(d.querySelectorAll('.product-agent-card').length,1);assert.match(q('.product-agent-card').textContent,/会员服务助手/);
      const clear=q('#product-agent-search');clear.value='';clear.dispatchEvent(new w.Event('input',{bubbles:true}));await wait();const period=q('#product-period');period.value='today';period.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();assert.match(q('.product-agent-card').textContent,/177/);
    });
    await test('embedded business-system entry opens in a modal without external navigation',async()=>{
      await click('[data-product-action="open-agent"][data-id="daily-report"]');await click('[data-product-action="preview-system"]');assert.equal(q('#dialog').open,true);assert.ok(q('.product-embedded-window'));assert.match(q('.product-system-top').textContent,/ERP/);assert.match(q('.product-embedded-assistant').textContent,/经营日报/);assert.equal(w.location.hostname,'senly.local');q('#dialog').close();
    });
    await test('Agent invocation preserves its identity, produces its own result and creates a linked Run',async()=>{
      evaluate("SenlyProductV3.runAgent('reconciliation')");await wait();assert.equal(q('#content').dataset.page,'W02');assert.match(q('.product-chat-agent').textContent,/财务核对助手/);assert.match(q('#chat-form').elements.message.value,/对账|结算/);
      const before=evaluate('Object.keys(SenlyBusinessV2.state().runs).length');await submit('#chat-form');assert.equal(evaluate('Object.keys(SenlyBusinessV2.state().runs).length'),before+1);assert.match(q('.product-agent-message').textContent,/100.00/);assert.doesNotMatch(q('.product-agent-message').textContent,/体育西店增长/);
      const run=json('SenlyBusinessV2.run()');assert.equal(run.agentId,'reconciliation');assert.equal(run.app,'财务核对助手');assert.equal(run.sourceSystem,'Senly 工作台');assert.equal(run.metering,'待回执');assert.equal(run.calls.length,0);assert.equal(run.artifacts.length,1);
    });
    await test('a plain new conversation clears the previous Agent context',async()=>{
      await click('#top-new-chat');assert.equal(d.querySelector('.product-chat-agent'),null);assert.equal(evaluate('saved.messages.length'),0);
    });
    await test('skill category filtering opens a complete file tree and readable Skill instructions',async()=>{
      await app.goto('S01');await click('[data-product-action="skill-category"][data-value="财务管理"]');assert.equal(d.querySelectorAll('.product-skill-card').length,1);await click('[data-product-action="open-skill"][data-id="reconciliation-review"]');assert.equal(d.querySelectorAll('.product-file-tree>[data-product-action="skill-file"]').length,5);assert.match(q('.product-prose').textContent,/逐单计算差异/);
      await click('[data-product-action="skill-file"][data-value="examples/input.json"]');assert.match(q('.product-code').textContent,/SO-1002/);
    });
    await test('editing Skill instructions creates a separate draft and preserves the released version',async()=>{
      await app.goto('S02?skill=reconciliation-review');await click('[data-product-action="skill-file"][data-value="SKILL.md"]');const original=evaluate("SenlyProductV3.record('reconciliation-review').releases.at(-1).instructions");await click('[data-product-action="edit-skill"]');q('#product-skill-form').elements.instructions.value+='\n## 新增复核要求\n- 财务主管确认后归档。\n';await submit('#product-skill-form');assert.equal(evaluate("SenlyProductV3.record('reconciliation-review').releases.at(-1).instructions"),original);assert.match(evaluate("SenlyProductV3.record('reconciliation-review').draft.instructions"),/新增复核要求/);assert.match(q('.product-skill-meta').textContent,/草稿/);
    });
    await test('version selection restores published instructions without deleting the draft',async()=>{
      const select=q('#product-skill-version');select.value='v1.2.0';select.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();assert.doesNotMatch(q('.product-prose').textContent,/新增复核要求/);assert.ok(evaluate("SenlyProductV3.record('reconciliation-review').draft"));
    });
    await test('Skill trial form executes its rule checks and persists versioned input/output evidence',async()=>{
      await click('[data-product-action="trial-skill"]');await submit('#product-trial-form');assert.match(q('.product-trial-output').textContent,/SO-1002/);assert.match(q('.product-trial-output').textContent,/100/);assert.equal(evaluate("SenlyProductV3.record('reconciliation-review').trialHistory[0].version"),'v1.2.0');q('#dialog').close();
    });
    await test('invalid trial JSON reports an inline error rather than generic success',async()=>{
      await click('[data-product-action="trial-skill"]');q('#product-trial-form').elements.input.value='{bad';await submit('#product-trial-form');assert.match(q('#product-trial-error').textContent,/JSON/);assert.doesNotMatch(q('.product-trial-output').textContent,/已生成结果/);q('#dialog').close();
    });
    await test('context and template editing stay in the draft while old versions are immutable',async()=>{
      const published=json("SenlyProductV3.record('reconciliation-review').releases.at(-1)");await app.goto('S03?skill=reconciliation-review');q('#product-context-form').elements.scope.value='广东运营中心 · 财务一组';await submit('#product-context-form');assert.equal(evaluate("SenlyProductV3.record('reconciliation-review').draft.context.scope"),'广东运营中心 · 财务一组');assert.equal(evaluate("SenlyProductV3.record('reconciliation-review').releases.at(-1).context.scope"),published.context.scope);
      await app.goto('S05?skill=reconciliation-review&version=draft');q('#product-template-form').elements.template.value+='\n经办人：________\n';await submit('#product-template-form');assert.match(evaluate("SenlyProductV3.record('reconciliation-review').draft.template"),/经办人/);assert.equal(evaluate("SenlyProductV3.record('reconciliation-review').releases.at(-1).template"),published.template);
    });
    await test('asset exports contain complete files and imported duplicates never overwrite existing releases',async()=>{
      const before=evaluate("JSON.stringify(SenlyProductV3.record('reconciliation-review').releases)");const pkg=json('SenlyProductV3.packageFor()');assert.equal(pkg.schema_version,'senly.skill/v1');assert.equal(Object.keys(pkg.files).length,5);
      const imported=json(`SenlyProductV3.importPackage(${JSON.stringify(pkg)})`);assert.equal(imported.slug,'reconciliation-review-copy-1');assert.equal(evaluate("SenlyProductV3.record('reconciliation-review-copy-1').releases.length"),0);assert.equal(evaluate("JSON.stringify(SenlyProductV3.record('reconciliation-review').releases)"),before);assert.match(imported.instructions,/name: reconciliation-review-copy-1/);
    });
    await test('invalid packages and malicious identifiers are rejected before storing an asset',async()=>{
      assert.throws(()=>evaluate("SenlyProductV3.importPackage({schema_version:'wrong',skill:{}})"),/格式/);
      assert.throws(()=>evaluate("SenlyProductV3.importPackage({schema_version:'senly.skill/v1',skill:{slug:'__proto__'}})"),/标识/);
      const count=evaluate('SenlyProductV3.skills().length');const pkg=json('SenlyProductV3.packageFor()');delete pkg.skill.dependencies;assert.throws(()=>evaluate(`SenlyProductV3.importPackage(${JSON.stringify(pkg)})`),/数组/);assert.equal(evaluate('SenlyProductV3.skills().length'),count);
    });
    await test('import preview is reviewable and invalidated if the submitted JSON changes',async()=>{
      await app.goto('S06?skill=daily-operations-report');await click('[data-product-action="open-import"]');const pkg=evaluate('JSON.stringify(SenlyProductV3.packageFor())');q('#product-import-form').elements.package.value=pkg;await submit('#product-import-form');assert.equal(q('[data-product-action="commit-import"]').disabled,false);assert.match(q('#product-import-preview').textContent,/门店经营日报/);q('#product-import-form').elements.package.value='{}';q('#product-import-form').elements.package.dispatchEvent(new w.Event('input',{bubbles:true}));assert.equal(q('[data-product-action="commit-import"]').disabled,true);q('#dialog').close();
    });
    await test('download actions generate complete Blob content with explicit file names',async()=>{
      await app.goto('S06?skill=daily-operations-report');const downloaded=[],blobs=[];w.URL.createObjectURL=blob=>{blobs.push(blob);return'blob:product-'+blobs.length;};const old=w.HTMLAnchorElement.prototype.click;w.HTMLAnchorElement.prototype.click=function(){if(this.download)downloaded.push(this.download);else old.call(this);};await click('[data-product-action="export-skill"]');await click('[data-product-action="download-skill-md"]');assert.ok(downloaded[0].endsWith('.json'));assert.equal(downloaded[1],'daily-operations-report-SKILL.md');assert.ok(blobs.every(b=>b.size>600));w.HTMLAnchorElement.prototype.click=old;
    });
    await test('business workspaces can use Agents but do not expose technical configuration actions',async()=>{
      evaluate("SenlyBusinessV2.context().workbench='employee'");await app.goto('A01');assert.equal(d.querySelector('[data-product-action="register-agent"]'),null);assert.ok(d.querySelector('[data-product-action="run-agent"]'));
      await app.goto('A02?agent=daily-report');await click('[data-product-action="agent-tab"][data-value="integration"]');assert.equal(d.querySelector('[data-product-action="edit-integration"]'),null);assert.equal(d.querySelector('.product-v3 a[href="#D02"]'),null);assert.equal(d.querySelector('.product-v3 a[href="#D14"]'),null);
      await app.goto('S01');assert.equal(d.querySelector('[data-product-action="create-skill"]'),null);await app.goto('S02?skill=daily-operations-report');assert.equal(d.querySelector('[data-product-action="edit-skill"]'),null);assert.equal(d.querySelector('[data-product-action="trial-skill"]'),null);
    });
    await test('configuration handlers reject a forced submission from a business role',async()=>{
      await app.goto('S03?skill=daily-operations-report');const before=evaluate("JSON.stringify(SenlyProductV3.record('daily-operations-report'))");const form=q('#product-context-form');assert.equal(form.querySelector('button[type="submit"]'),null);form.elements.scope.value='不能保存的修改';form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await wait();assert.equal(evaluate("JSON.stringify(SenlyProductV3.record('daily-operations-report'))"),before);assert.match(q('#product-context-form .product-inline-error').textContent,/没有配置权限/);
    });
    await test('developer connection changes preserve the selected Agent and show new systems awaiting integration',async()=>{
      evaluate("SenlyBusinessV2.context().workbench='developer'");await app.goto('A02?agent=daily-report');await click('[data-product-action="agent-tab"][data-value="integration"]');await click('[data-product-action="edit-integration"]');const form=q('#product-integration-form');form.elements.system.value='区域营运门户';form.elements.entry.value='经营看板 · 日报侧栏';await submit('#product-integration-form');assert.equal(evaluate('SenlyProductV3.state().agentId'),'daily-report');assert.ok(json('SenlyProductV3.agents()[0].systems').includes('区域营运门户'));assert.equal(evaluate("SenlyProductV3.agents()[0].connectionChecks['区域营运门户']"),'待联调');
    });
    await test('a new Skill becomes a complete draft without automatically joining a published Agent',async()=>{
      await app.goto('S01');await click('[data-product-action="create-skill"]');const form=q('#product-create-skill-form');form.elements.name.value='门店交接核查';form.elements.slug.value='store-handover-review';form.elements.description.value='整理交接事项、接收岗位和未完成问题。';await submit('#product-create-skill-form');assert.match(q('h1').textContent,/门店交接核查/);assert.equal(evaluate("SenlyProductV3.record('store-handover-review').releases.length"),0);assert.equal(Object.keys(json("SenlyProductV3.filesFor(SenlyProductV3.snapshot('store-handover-review','draft'))")).length,5);
      await app.goto('S03?skill=store-handover-review&version=draft');q('#product-binding-form input[value="daily-report"]').checked=true;const previous=evaluate('JSON.stringify(SenlyProductV3.state().bindings)');await submit('#product-binding-form');assert.equal(evaluate('JSON.stringify(SenlyProductV3.state().bindings)'),previous);assert.match(q('#product-binding-form .product-inline-error').textContent,/尚未发布/);
    });
    await test('all referenced icons exist and product labels contain no presentation-mode banners',async()=>{
      for(const id of ['A01','A02','S01','S02','S03','S05','S06']){await app.goto(id);assert.doesNotMatch(q('.product-v3').textContent,/设计验证|演示|模拟/);for(const img of d.querySelectorAll('.product-v3 img')){const src=img.getAttribute('src');if(src?.startsWith('assets/'))assert.ok(fs.existsSync(path.join(app.root,src)),src);}}
    });
    assert.deepEqual(app.errors,[],'Uncaught DOM errors');
    const report={suite:'product-assets-v3',type:'Business rules and jsdom DOM integration with editor/geometry adapters; not browser visual or live-service validation',testedAt:new Date().toISOString(),passed:results.length,failed:0,uncaught:app.errors,results};fs.writeFileSync(path.join(app.root,'tests/product-assets-v3-results.json'),JSON.stringify(report,null,2));console.log(JSON.stringify({passed:report.passed,failed:report.failed}));
  }catch(error){const report={suite:'product-assets-v3',passed:results.length,failed:1,error:error.stack,uncaught:app.errors,results};fs.writeFileSync(path.join(app.root,'tests/product-assets-v3-results.json'),JSON.stringify(report,null,2));console.error(error);process.exitCode=1;}finally{app.dom.window.close();}
})();
