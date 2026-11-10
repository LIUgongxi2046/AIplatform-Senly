'use strict';
const {createApp}=require('./dom-harness.cjs'),{attachLayoutCss,number,styleReader,pairGap,layoutCss}=require('./style-contracts-v9.cjs');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
(async()=>{
 const app=await createApp(),w=app.w,d=w.document,E=app.evaluate,results=[],pages=[],boundaries=[],issues=[];
 const test=async(name,fn)=>{try{await fn();results.push({name,status:'PASS'});}catch(error){results.push({name,status:'FAIL',error:error.stack});console.error(name+'\n'+error.stack);}};
 const role=id=>['H03','Y22','Y23','K20','K21','B28'].includes(id)||/^B(0[3-9]|1\d|25)$/.test(id)?'governance':/^[UGZXRJV]/.test(id)?'governance':/^[DMNTFSK]/.test(id)?'developer':'employee';
 const go=async(id,who=role(id))=>{E('SenlyBusinessV2.context().workbench='+JSON.stringify(who));await app.goto(id);};
 const surface='.panel,.metric,.product-agent-card,.product-skill-card,.dev4-project-card,.experience-agent-card,.dev8-recent-project,.setting-card,.app-card';
 const block='.panel,.metric-grid,.grid-two,.configuration,.review-layout,.studio-config-grid,.cap4-grid,.dev7-doc-columns,.dev4-code-workbench,.dev7-eval-guide,.product-detail-columns,.obs-overview,.scenario-context';
 const signature=node=>node.tagName.toLowerCase()+(node.id?'#'+node.id:'')+(node.className?'.'+String(node.className).trim().split(/\s+/).join('.'):'');
 let style=attachLayoutCss(app,1440,['layout-v9.css']);
 const before=[];
 await test('记录原稿确有缺少间距的相邻区块，不把静态规则当成像素检查',async()=>{
  for(const id of ['B04','B15','I11','C02','G03','U06']){await go(id);const read=styleReader(app);for(const current of d.querySelectorAll('main .panel')){const previous=current.previousElementSibling;if(previous?.matches(block)){const gap=pairGap(previous,current,read);if(gap.effective<12)before.push({id,parent:signature(current.parentElement),previous:signature(previous),current:signature(current),...gap});}}}
  assert(before.length>0,'Expected observable legacy spacing gaps in the reviewed pages');
 });
 style.remove();style=attachLayoutCss(app,1440);
 await test('全部登记页面的卡片组和相邻区块具备间距规则',async()=>{
  for(const id of E('catalog.map(p=>p.screen_id)')){
   await go(id);const root=d.querySelector('main'),read=styleReader(app),containers=new Set(),pairs=[];
   for(const current of root.querySelectorAll(surface)){const previous=current.previousElementSibling;containers.add(current.parentElement);if(previous?.matches(block)||previous?.matches(surface))pairs.push([previous,current]);}
   let checked=0;
   for(const [previous,current] of pairs){if(current.closest('[hidden]')||previous.closest('[hidden]'))continue;const gap=pairGap(previous,current,read),record={id,parent:signature(current.parentElement),previous:signature(previous),current:signature(current),...gap};boundaries.push(record);checked++;
    if(gap.effective<12)issues.push({...record,problem:'No surface separation rule'});
    if(/grid/.test(gap.display)&&(gap.marginTop>0||gap.previousMarginBottom>0))issues.push({...record,problem:'Card margin adds to the grid gap'});
   }
   pages.push({id,role:role(id),surfaces:root.querySelectorAll(surface).length,containers:containers.size,boundaries:checked,status:'PASS'});
  }
  assert.equal(pages.length,288);assert.equal(issues.length,0,JSON.stringify(issues.slice(0,50)));
 });
 await test('三角色首页的卡片间距一致，工作台IP尺寸和素材不变',async()=>{
  for(const who of ['employee','developer','governance']){await go('H01',who);const read=styleReader(app),hero=d.querySelector('.home-hero'),ip=hero?.querySelector('.hero-character');assert(ip);assert.equal(ip.getAttribute('src'),'assets/master/ip-welcome.png');const ipStyle=read(ip);assert.equal(ipStyle.width,'208px');assert.equal(read(hero).overflow,'visible');for(const current of d.querySelectorAll('main .panel')){const previous=current.previousElementSibling;if(previous?.matches(block))assert(pairGap(previous,current,read).effective>=12,who+' '+signature(current));}}
 });
 await test('模型服务两侧的连续详情卡保持独立间距',async()=>{
  await go('M04');const read=styleReader(app),pairs=[...d.querySelectorAll('.configuration>section>.panel+.panel,.configuration>aside>.panel+.panel')];assert(pairs.length>=4);for(const node of pairs)assert(pairGap(node.previousElementSibling,node,read).effective>=20);
 });
 await test('卡片网格清除旧外边距，不再使后一列向下错位',async()=>{
  for(const id of ['D06','N10','T02','J04','A01','S01','D01']){await go(id);const read=styleReader(app);for(const parent of d.querySelectorAll('.grid-two,.product-agent-grid,.product-skill-grid,.dev4-project-grid'))for(const card of parent.children){if(!card.matches(surface))continue;assert.equal(number(read(card).marginTop),0,id);assert.equal(number(read(card).marginBottom),0,id);}}
 });
 await test('760px和390px使用较紧凑的间距并保持网格卡片无叠加外边距',async()=>{
  style.remove();for(const width of [760,390]){style=attachLayoutCss(app,width);for(const id of ['H01','D01','M04','K19','T02','A01','S01','U09']){await go(id);const read=styleReader(app);for(const current of d.querySelectorAll('main .panel')){const previous=current.previousElementSibling;if(previous?.matches(block)){const g=pairGap(previous,current,read);assert(g.effective>=12,id+' at '+width+' '+JSON.stringify(g));if(/grid/.test(g.display))assert.equal(g.marginTop,0,id);}}}style.remove();}style=attachLayoutCss(app,1440);
 });
 await test('卡片标题和操作支持换行，不改变品牌基础文件',()=>{
  const css=fs.readFileSync(path.join(app.root,'layout-v9.css'),'utf8');assert.match(css,/\.panel-head\{flex-wrap:wrap/);const baseline=JSON.parse(fs.readFileSync(path.join(app.root,'baseline-evidence/v8/brand-preservation.json'),'utf8'));for(const item of baseline.checks)assert.equal(crypto.createHash('sha256').update(fs.readFileSync(path.join(app.root,item.path))).digest('hex'),item.sha256,item.path);assert.equal(baseline.total,71);
 });
 await test('间距规则在不同视口均可解析，页面无未捕获DOM错误',()=>{for(const width of [1440,1100,760,390])assert(layoutCss(app.root,width).length>0);assert.deepEqual(app.errors,[]);});
 const report={suite:'layout-v10',method:'Node/jsdom DOM and CSSOM spacing rules at explicit media widths; no browser rendering, geometry or screenshot verification',testedAt:new Date().toISOString(),passed:results.filter(x=>x.status==='PASS').length,failed:results.filter(x=>x.status==='FAIL').length,registeredPages:pages.length,surfaceInstances:pages.reduce((n,p)=>n+p.surfaces,0),boundaryChecks:boundaries.length,legacyMissingSpacing:before,spacingIssues:issues,uncaught:app.errors,results};
 fs.writeFileSync(path.join(app.root,'tests/layout-v10-results.json'),JSON.stringify(report,null,2));fs.writeFileSync(path.join(app.root,'tests/layout-v10-coverage.json'),JSON.stringify({pages,boundaries},null,2));console.log(JSON.stringify({...report,legacyMissingSpacing:before.length,results:results.filter(x=>x.status==='FAIL')},null,2));w.close();if(report.failed||app.errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1)});
