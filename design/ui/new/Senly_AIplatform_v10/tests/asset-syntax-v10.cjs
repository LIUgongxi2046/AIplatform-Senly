'use strict';
const fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto'),vm=require('node:vm');
const cssom=require('rrweb-cssom');
const parse5=require('parse5');
const root=path.resolve(__dirname,'..'),index=fs.readFileSync(path.join(root,'index.html'),'utf8'),at=new Date().toISOString();
const digest=body=>crypto.createHash('sha256').update(body).digest('hex');
const save=(name,data)=>fs.writeFileSync(path.join(root,'tests',name),JSON.stringify(data,null,2));
const scripts=[...index.matchAll(/<script src="([^"]+)" defer><\/script>/g)].map(m=>m[1]);
const syntax=scripts.map(name=>{try{new vm.Script(fs.readFileSync(path.join(root,name),'utf8'),{filename:name});return{name,status:'PASS'};}catch(error){return{name,status:'FAIL',error:error.message};}});
const syntaxReport={type:'V10 source JavaScript parsing; no execution or browser rendering',testedAt:at,passed:syntax.filter(x=>x.status==='PASS').length,failed:syntax.filter(x=>x.status==='FAIL').length,results:syntax};save('syntax-results.json',syntaxReport);
const styles=[...index.matchAll(/<link rel="stylesheet" href="([^"]+)">/g)].map(m=>m[1]);
const css=styles.map(name=>{try{return{name,status:'PASS',rules:cssom.parse(fs.readFileSync(path.join(root,name),'utf8')).cssRules.length};}catch(error){if(name==='assets/vendor/editors.css'&&fs.readFileSync(path.join(root,name),'utf8').includes('@container'))return{name,status:'NOT_RUN',reason:'The original vendor stylesheet uses @container, unsupported by this parser; no browser rendering was attempted'};return{name,status:'FAIL',error:error.message.slice(0,240)};}});
const cssReport={type:'CSS grammar only; no browser or computed layout verification',testedAt:at,passed:css.filter(x=>x.status==='PASS').length,failed:css.filter(x=>x.status==='FAIL').length,notRun:css.filter(x=>x.status==='NOT_RUN').length,results:css};save('css-syntax-results.json',cssReport);
const baseline=JSON.parse(fs.readFileSync(path.join(root,'baseline-evidence/v9/brand-preservation.json'),'utf8'));
const brand=baseline.checks.map(x=>{const sha=digest(fs.readFileSync(path.join(root,x.path)));return{path:x.path,matches_v9:sha===x.sha256,sha256:sha};});
const brandReport={testedAt:at,baseline:'Delivered Senly v9 frozen asset hashes; original repository 98bc5b36ec0f28ba77d8e18a688f9571926b8810',total:brand.length,matched:brand.filter(x=>x.matches_v9).length,checks:brand};save('brand-preservation.json',brandReport);
let portable=null;
const standalone=path.join(root,'dist/Senly_AIplatform_v10_2026-11-08.html');
if(fs.existsSync(standalone)){
 const body=fs.readFileSync(standalone,'utf8'),blocks=[...body.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)];
 const checks=blocks.map(m=>{const source=m[1].match(/data-source="([^"]+)"/)?.[1]||'asset-map';try{new vm.Script(m[2],{filename:source});return{source,status:'PASS'};}catch(error){return{source,status:'FAIL',error:error.message};}});
 let styleCount=0;const externals=[];const walk=node=>{if(node.tagName==='style')styleCount++;if(['script','link','img','source','video','audio','iframe'].includes(node.tagName)){const attr=node.attrs?.find(x=>x.name===(node.tagName==='link'?'href':'src'));if(attr&&!attr.value.startsWith('data:')&&!attr.value.startsWith('#')&&!attr.value.startsWith('blob:'))externals.push({tag:node.tagName,url:attr.value});}for(const child of node.childNodes||[])walk(child);};walk(parse5.parse(body));
 portable={type:'Standalone HTML inline JavaScript parsing and static resource references; no browser rendering',testedAt:at,source:path.basename(standalone),html_bytes:Buffer.byteLength(body),sha256:digest(body),scripts:blocks.length,styles:styleCount,external_static_resources:externals,passed:checks.filter(x=>x.status==='PASS').length,failed:checks.filter(x=>x.status==='FAIL').length,checks};save('portable-validation.json',portable);
}
const report={sourceScripts:syntaxReport.passed,sourceScriptFailures:syntaxReport.failed,cssPassed:cssReport.passed,cssFailures:cssReport.failed,cssNotRun:cssReport.notRun,originalBrandFilesMatched:brandReport.matched,originalBrandFiles:brandReport.total,portable:portable?{scripts:portable.scripts,styles:portable.styles,failed:portable.failed,externalResources:portable.external_static_resources.length}:null};
console.log(JSON.stringify(report,null,2));if(syntaxReport.failed||cssReport.failed||brandReport.matched!==brandReport.total||portable&&(portable.failed||portable.external_static_resources.length))process.exitCode=1;
