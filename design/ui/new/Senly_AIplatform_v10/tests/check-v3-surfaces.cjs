const {createApp}=require('./dom-harness.cjs');
const fs=require('node:fs'),path=require('node:path');
(async()=>{
  const a=await createApp(),d=a.w.document,pages=a.evaluate('catalog.map(p=>p.screen_id)'),results=[],missingAssets=[],markers=[],technicalNotes=[];
  for(const id of pages){try{
    await a.goto(id);await new Promise(r=>setTimeout(r,1));
    const root=d.querySelector('main'),texts=[];const walker=d.createTreeWalker(root,a.w.NodeFilter.SHOW_TEXT);while(walker.nextNode()){const n=walker.currentNode;if(!n.parentElement.closest('script,style'))texts.push(n.nodeValue);}
    const text=texts.join(' ');if(/设计验证|演示|模拟|· test/.test(text))markers.push({id,text:text.match(/.{0,45}(设计验证|演示|模拟|· test).{0,90}/g)});
    const note=text.match(/.{0,25}(HTML|本地预演|未接入|未连接|不代表).{0,100}/g);if(note)technicalNotes.push({id,notes:note});
    for(const img of d.querySelectorAll('img[src]')){let src=img.getAttribute('src');if(src.startsWith('data:')||src.startsWith('blob:')||/^https?:/.test(src))continue;src=src.split('?')[0];if(!fs.existsSync(path.join(a.root,src))&&!missingAssets.some(x=>x.src===src))missingAssets.push({id,src});}
    results.push({id,status:'PASS'});
  }catch(e){results.push({id,status:'FAIL',error:e.message});}}
  const report={type:'DOM copy and local image reference check; not a visual test',testedAt:new Date().toISOString(),routes:pages.length,failedRoutes:results.filter(x=>x.status==='FAIL'),markers,missingAssets,technicalNotes,uncaught:a.errors};
  fs.writeFileSync(a.root+'/tests/v3-surface-audit.json',JSON.stringify(report,null,2));console.log(JSON.stringify(report,null,2));a.w.close();if(report.failedRoutes.length||markers.length||missingAssets.length||a.errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1);});
