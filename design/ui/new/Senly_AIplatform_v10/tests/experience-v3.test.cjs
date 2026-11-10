const {createApp}=require('./dom-harness.cjs');
const assert=require('node:assert/strict'),fs=require('node:fs');
(async()=>{
  const a=await createApp(),w=a.w,d=w.document,E=a.evaluate,results=[];
  const wait=()=>new Promise(r=>setTimeout(r,5));
  const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(e){results.push({name,status:'FAIL',error:e.message});}};
  const nav=()=>[...d.querySelectorAll('#sidebar .nav-scroll a')].map(n=>n.hash.slice(1));
  const role=async value=>{const select=d.querySelector('#workbench-view');select.value=value;select.dispatchEvent(new w.Event('change',{bubbles:true}));await wait();};
  await test('三类角色显示不同主菜单，业务角色不暴露开发或组织配置入口',async()=>{
    await a.goto('H01');await role('employee');const business=nav();assert.deepEqual(business,['H01','A01','W01','K01','B01']);
    assert.match(d.querySelector('main h1').textContent,/业务工作台/);assert.equal(d.querySelector('#account').textContent,'李');
    await role('developer');const developer=nav();assert(developer.includes('F01')&&developer.includes('S01')&&developer.includes('T01'));assert(!developer.includes('G01'));assert.match(d.querySelector('main h1').textContent,/开发工作台/);
    await role('governance');const manager=nav();assert(manager.includes('G01')&&manager.includes('U01')&&manager.includes('Z01'));assert(!manager.includes('F01')&&!manager.includes('S01'));assert.match(d.querySelector('main h1').textContent,/管理工作台/);
    assert.notDeepEqual(business,developer);assert.notDeepEqual(developer,manager);assert.equal(d.querySelector('#account').textContent,'陈');
  });
  await test('工作台切换离开不属于新角色的构建页面',async()=>{await role('developer');await a.goto('F02');await role('employee');assert.equal(E('active.screen_id'),'H01');assert.match(d.querySelector('main h1').textContent,/业务工作台/);});
  await test('搜索栏右侧只有一个全局新对话入口，可新建空会话并保留历史',async()=>{
    await a.goto('H01');const before=E('saved.conversations.length');const button=d.querySelector('#top-new-chat');assert(button);assert.equal(button.previousElementSibling.id,'search-open');button.click();await wait();
    assert.equal(E('active.screen_id'),'W02');assert.equal(E('saved.messages.length'),0);assert(E('saved.conversations.length')>=before);assert.equal(d.querySelector('main h1').textContent,'对话');
    assert.equal([...d.querySelectorAll('button,a')].filter(n=>/^(开始)?新对话$/.test(n.textContent.trim())).length,1);assert(!nav().includes('W02'));
  });
  await test('全局搜索与当前工作台角色一致',async()=>{await role('employee');let html=E("searchResults('模型')");assert(!/href="#M\d/.test(html));await role('developer');html=E("searchResults('模型')");assert(/href="#M\d/.test(html));});
  await test('AI 能力二级导航收敛为资源入口，详情与操作页不再并列堆放',async()=>{
    await a.goto('N01');let links=[...d.querySelectorAll('.persistent-secondary a')];assert.equal(links.length,5);assert.equal(links.filter(n=>/依赖/.test(n.textContent)).length,1);assert(!links.some(n=>n.hash==='#N06'));
    await a.goto('M01');links=[...d.querySelectorAll('.persistent-secondary a')];assert.equal(links.length,2);assert(!links.some(n=>/停用|轮换|登记|更新/.test(n.textContent)));
    await a.goto('F02');links=[...d.querySelectorAll('.persistent-secondary a')];assert.equal(links.length,4);assert.equal(new Set(links.map(n=>n.hash)).size,links.length);
  });
  await test('个人工作记录只显示当前岗位人员的任务',async()=>{await role('employee');await a.goto('W01');const ds=E("SenlyBusinessV2.dataset('W01')");assert(ds.rows.length>0);assert(ds.rows.every(r=>r[2]==='李晓晴'));await role('developer');await a.goto('W01');assert(E("SenlyBusinessV2.dataset('W01').rows.every(r=>r[2]==='赵诚')"));});
  await test('三类主页引用同一个智能体和 Skill 资产目录',async()=>{await a.goto('H01');await role('developer');const agentCount=E('SenlyProductV3.agents().length'),skillCount=E('SenlyProductV3.skills().length');assert(agentCount>=6&&skillCount>=6);const metricValue=label=>Number([...d.querySelectorAll('main .metric')].find(n=>n.querySelector('.metric-label')?.textContent===label)?.querySelector('.metric-number')?.textContent);assert.equal(metricValue('开发项目'),agentCount);assert.equal(metricValue('可复用技能'),skillCount);});
  await test('审批身份切换保留当前业务上下文和申请页面',async()=>{await role('employee');await a.goto('I06');const caseId=E('SenlyBusinessV2.context().caseId');await role('governance');assert.equal(E('active.screen_id'),'I06');assert.equal(E('SenlyBusinessV2.context().caseId'),caseId);assert.equal(E('SenlyBusinessV2.actor()'),'陈嘉宁');});
  await test('新页面与动态提示不显示设计说明标识',async()=>{await a.goto('H01');assert(!d.querySelector('.environment-label'));assert(!/设计验证|演示|模拟/.test(d.body.textContent));E("toast('演示身份已切换，模拟窗口已关闭')");await wait();assert(!/演示|模拟/.test(d.querySelector('#toast').textContent));});
  const result={suite:'v3-role-navigation-experience',type:'jsdom DOM events with editor/chart adapters; no visual browser test',testedAt:new Date().toISOString(),passed:results.filter(r=>r.status==='PASS').length,failed:results.filter(r=>r.status==='FAIL').length,uncaught:a.errors,results};
  fs.writeFileSync(a.root+'/tests/experience-v3-results.json',JSON.stringify(result,null,2));console.log(JSON.stringify(result,null,2));w.close();if(result.failed||a.errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1);});
