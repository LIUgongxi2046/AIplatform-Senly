const {createApp}=require('./dom-harness.cjs');
const fs=require('node:fs'),path=require('node:path');
(async()=>{
  const a=await createApp(),d=a.w.document,pages=a.evaluate('catalog.map(p=>p.screen_id)'),metadata=a.evaluate('catalog.map(p=>({id:p.screen_id,name:p.name,module:p.module,requirement_refs:p.requirement_refs,layout:p.layout,parent:p.parent,source_type:p.source_type}))'),results=[],missingAssets=[],markers=[],technicalNotes=[],missingLinks=[],launcherIssues=[];
  for(const id of pages){try{
    const workbench=['H03','Y22','Y23','K20','K21','B28'].includes(id)||/^B(0[3-9]|1\d|25)$/.test(id)?'governance':/^[UGZXRJV]/.test(id)?'governance':/^[DMNTFSK]/.test(id)?'developer':'employee';
    a.evaluate(`SenlyBusinessV2.context().workbench=${JSON.stringify(workbench)}`);
    await a.goto(id);await new Promise(r=>setTimeout(r,1));
    const launcher=d.querySelector('#hey-launcher');if(!!launcher!==/^Y(0[1-9]|1\d|20|21)$/.test(id))launcherIssues.push({id,present:!!launcher});
    const root=d.querySelector('main'),texts=[];const walker=d.createTreeWalker(root,a.w.NodeFilter.SHOW_TEXT);while(walker.nextNode()){const n=walker.currentNode;if(!n.parentElement.closest('script,style'))texts.push(n.nodeValue);}
    const text=texts.join(' ');if(!root.querySelector('h1')?.textContent.trim()||/页面初始化未完成/.test(text)||id!=='L06'&&/页面未找到/.test(text))throw new Error('Missing registered page content');if(/设计验证|演示|模拟|· test|浏览器限制了本地保存|关闭页面后可能无法保留|本次操作在当前页面有效/.test(text))markers.push({id,text:text.match(/.{0,45}(设计验证|演示|模拟|· test|浏览器限制了本地保存|关闭页面后可能无法保留|本次操作在当前页面有效).{0,90}/g)});
    const note=text.match(/.{0,25}(HTML|本地预演|未接入|未连接|不代表).{0,100}/g);if(note)technicalNotes.push({id,notes:note});
    for(const img of d.querySelectorAll('img[src]')){let src=img.getAttribute('src');if(src.startsWith('data:')||src.startsWith('blob:')||/^https?:/.test(src))continue;src=src.split('?')[0];if(!fs.existsSync(path.join(a.root,src))&&!missingAssets.some(x=>x.src===src))missingAssets.push({id,src});}
    for(const link of root.querySelectorAll('a[href^="#"]')){const target=link.getAttribute('href').slice(1).split('?')[0];if(target&&target!=='content'&&!pages.includes(target))missingLinks.push({id,target});}
    const values=[...root.querySelectorAll('input:not([type="checkbox"]):not([type="file"]),textarea,select')].filter(el=>String(el.value||'').trim()).length;
    results.push({id,workbench,status:'PASS',heading:root.querySelector('h1')?.textContent.trim(),characters:text.trim().length,tableRows:root.querySelectorAll('tbody tr').length,populatedControls:values,interactiveControls:root.querySelectorAll('button,a,input,select,textarea').length});
  }catch(e){results.push({id,status:'FAIL',error:e.message});}}
  const report={type:'V10 role-aware DOM content, registered routes, labels and local image references; not a visual test',testedAt:new Date().toISOString(),routes:pages.length,failedRoutes:results.filter(x=>x.status==='FAIL'),markers,missingAssets,missingLinks,launcherIssues,technicalNotes,uncaught:a.errors,metadata,results};
  fs.writeFileSync(a.root+'/tests/v10-surface-audit.json',JSON.stringify(report,null,2));console.log(JSON.stringify({...report,results:undefined,metadata:undefined},null,2));a.w.close();if(report.failedRoutes.length||markers.length||missingAssets.length||missingLinks.length||launcherIssues.length||a.errors.length)process.exitCode=1;
})().catch(e=>{console.error(e);process.exit(1);});
