const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const {resolve, sep} = require('node:path');
const base = process.argv[2] || pathToFileURL(resolve(__dirname,'..') + sep).href;
async function check() {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({viewport:{width:1440,height:1000}});
    page.setDefaultTimeout(3500);
    page.setDefaultNavigationTimeout(30000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    const at = id => page.waitForFunction(key => document.querySelector('#content').dataset.page === key,id);
    const go = async hash => {await page.evaluate(s=>location.hash=s, hash);await at(hash.split('?')[0]);};
    await page.goto(base+'index.html#H01');
    await at('H01');
    const catalog = await page.evaluate(()=>({total:catalog.length,unique:new Set(catalog.map(x=>x.screen_id)).size}));
    console.log('catalog',catalog);
    assert.deepEqual(catalog,{total:302,unique:302});
    await page.evaluate(()=>window.shareShell=document.querySelector('#sidebar'));
    const mine = 'PROP-1202-01';
    await page.locator('#content a[href*="'+mine+'"]').first().click();
    await at('N20');
    assert.match(await page.locator('aside.panel').innerText(),new RegExp(mine));
    assert.equal(await page.locator('[data-select-proposal="PROP-1202-04"]').count(),0);
    await page.locator('.nav7-back').click();
    await at('H01');
    await page.getByRole('link',{name:'查看全部任务'}).click();
    await at('W01');
    const origin = await page.evaluate(()=>location.hash);
    await page.locator('#content a[href*="'+mine+'"]').first().click();
    await at('N20');
    await page.locator('[data-decide-proposal="Verified"]').click();
    await page.reload();
    await at('N20');
    assert.match(await page.locator('aside.panel').innerText(),/ERP-TRF-9981/);
    await page.locator('.nav7-back').click();await at('W01');
    assert.equal(await page.evaluate(()=>location.hash),origin);
    assert.equal(await page.locator('#content a[href*="'+mine+'"]').count(),0);
    await go('W01?state=completed');
    assert.ok(await page.locator('#content a[href*="'+mine+'"]').count());
    await go('H01');
    assert.equal(await page.locator('#content a[href*="'+mine+'"]').count(),0);
    await page.locator('#search-open').click();
    await page.locator('#dialog-search').fill(mine);
    await page.locator('#search-results a[href*="record='+mine+'"]').click();await at('N20');
    await go('N20?record=PROP-1202-04');
    await page.getByRole('heading',{name:'当前岗位无法查看此提案'}).waitFor();
    await go('J09');await page.getByRole('heading',{name:'当前岗位无权访问'}).waitFor();
    for(const role of ['developer','governance']){
      await page.locator('#workbench-view').selectOption(role);
      const ids=await page.evaluate(()=>Object.keys(SenlyGovernanceV11.screens).filter(id=>SenlyGovernanceV11.allowed(id)));
      const root=await page.evaluate(()=>{window.shareShell=document.querySelector('#sidebar');return location.pathname});
      for(const width of [1440,420,375]){
        await page.setViewportSize({width,height:width===1440?1000:720});
        for(const id of ids){
          const parent=await page.evaluate(id=>SenlyGovernanceV11.parentFor(id,SenlyBusinessV2.context().workbench),id);
          await go(parent);
          const route=page.locator('#content .section-link[href^="#'+id+'?"]').first();
          assert.equal(await route.count(),1,role+' parent '+parent+' missing '+id);
          await route.evaluate(a=>a.click());await at(id);
          assert.equal(await page.locator('#content [aria-current="page"].section-link').count(),1,id);
          const metrics=await page.evaluate(()=>({overflow:document.documentElement.scrollWidth-innerWidth,same:window.shareShell===document.querySelector('#sidebar'),path:location.pathname}));
          assert.deepEqual(metrics,{overflow:0,same:true,path:root},role+':'+id+' '+width);
          assert.ok(await page.locator('#content section,#content .panel').count(),id);
          await page.locator('.nav7-back').click();await at(parent);
        }
      }
      console.log(role,ids.length,'pages across 1440, 420, 375');
    }
    await page.goto(base+'governance-v10.html#T17?state=empty');
    await at('T17');assert.equal(await page.locator('#state-mode').inputValue(),'empty');
    assert.equal(new URL(page.url()).href.split('#')[0],new URL('index.html',base).href);

    // P1/P2 regression checks across J09, J10->J12, N17, N18, T15, T16, T18->T17, N20
    await page.locator('#workbench-view').selectOption('developer');
    await go('J09');
    await page.locator('[data-select-harness="HP-CORE-V1"]').first().click();
    assert.equal(await page.locator('#hp-turns').isDisabled(), true);
    assert.equal(await page.locator('[data-action="save-harness"]').isDisabled(), true);
    assert.equal(await page.locator('#hp-noprogress').count(), 1);
    assert.equal(await page.locator('#hp-sandbox').count(), 1);
    await page.locator('[data-select-harness="HP-INV-V2"]').first().click();
    assert.equal(await page.locator('#hp-turns').isDisabled(), true);
    assert.equal(await page.locator('#hp-canary').isDisabled(), false);
    await page.locator('#hp-canary').fill('25');
    await page.locator('[data-action="save-harness"]').click();
    await page.reload();
    await at('J09');
    assert.equal(await page.locator('#hp-canary').inputValue(), '25');

    await go('J10');
    await page.locator('[data-audit-filter="Deny"]').click();
    await page.locator('#content table a[href*="#J12"]').first().click();
    await at('J12');
    assert.equal(await page.locator('#traj-select').inputValue(), 'TRAJ-20261202-02');

    await go('N17');
    await page.locator('[data-action="import-ontology"]').click();
    await page.locator('#import-pack-mode').selectOption('missing_mapping');
    await page.locator('#import-ontology-form button[type="submit"]').click();
    assert.match(await page.locator('#import-pack-result').innerText(), /422 SOURCE_MAPPING_MISSING/);
    await page.locator('#dlg-close').click();

    await page.locator('#workbench-view').selectOption('governance');
    await go('N18');
    await page.locator('#sim-persona').selectOption('SOUTH_SUPPLY');
    assert.match(await page.locator('aside.panel').innerText(), /可见字段（5\/5）/);
    await page.locator('#sim-persona').selectOption('EAST_MANAGER');
    assert.match(await page.locator('aside.panel').innerText(), /可见字段（4\/5）/);
    await page.locator('#sim-persona').selectOption('CLERK');
    assert.match(await page.locator('aside.panel').innerText(), /可见字段（3\/5）/);

    await page.locator('#workbench-view').selectOption('employee');
    await go('T15');
    assert.equal(await page.locator('[data-market-tab="PendingReview"]').count(), 0);
    await page.locator('[data-select-plugin="PLG-INV-STARTER"]').click();
    assert.equal(await page.locator('#dialog [data-action="install-from-market"]').count(), 0);
    await page.locator('#dlg-close').click();

    await page.locator('#workbench-view').selectOption('developer');
    await go('T16');
    await page.locator('[data-action="fix-scan-issues"]').click();
    await page.locator('#workbench-view').selectOption('governance');
    await go('T16');
    await page.locator('[data-action="approve-plugin"]').click();
    assert.match(await page.locator('#content .panel-head .pill').first().innerText(), /Published/);
    assert.equal(await page.locator('[data-action="approve-plugin"]').isDisabled(), true);
    await page.reload();
    await at('T16');
    assert.match(await page.locator('#content .panel-head .pill').first().innerText(), /Published/);
    assert.equal(await page.locator('[data-action="approve-plugin"]').isDisabled(), true);

    await go('T18');
    await page.locator('[data-action="revoke-drift"]').click();
    assert.match(await page.locator('#content .panel-head .pill').first().innerText(), /EmergencyDisabled/);
    assert.equal(await page.locator('[data-action="revoke-drift"]').isDisabled(), true);
    assert.equal(await page.locator('[data-action="approve-drift"]').isDisabled(), true);
    await go('T17');
    assert.match(await page.locator('#content tr', { hasText: 'INST-02' }).innerText(), /EmergencyDisabled/);

    await page.locator('#workbench-view').selectOption('employee');
    await go('W01?state=pending');
    assert.ok(await page.locator('#content a[href*="PROP-1202-02"]').count());
    assert.ok(await page.locator('#content a[href*="PROP-1202-03"]').count());
    await page.locator('#content a[href*="PROP-1202-02"]').first().click();
    await at('N20');
    await page.locator('[data-action="restage-proposal"]').click();
    await page.locator('[data-decide-proposal="Rejected"]').click();
    await page.locator('#reject-proposal-reason').fill('门店安全库存不足，暂不调出');
    await page.locator('#reject-proposal-form button[type="submit"]').click();
    assert.match(await page.locator('aside.panel').innerText(), /门店安全库存不足/);

    assert.deepEqual(errors,[]);
    console.log('PASS shared shell, employee queue, receipt, search, return, permissions and old URL');
  } finally {await browser.close();}
}
check().catch(e=>{console.error(e);process.exitCode=1;});
