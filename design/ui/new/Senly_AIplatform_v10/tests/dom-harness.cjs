const {JSDOM,VirtualConsole}=require('jsdom');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const root=path.resolve(__dirname,'..');
async function createApp(options={}){
 const errors=[],vc=new VirtualConsole();vc.on('jsdomError',e=>{if(!/Not implemented: (navigation|HTMLFormElement.prototype.requestSubmit)/.test(e.message))errors.push(e.message)});vc.on('error',e=>errors.push(String(e)));
 const raw=fs.readFileSync(options.htmlPath||path.join(root,'index.html'),'utf8');
 const scripts=options.htmlPath?[...raw.matchAll(/<script\b([^>]*)>([\s\S]*?)<\/script>/g)].map(m=>({name:m[1].match(/data-source="([^"]+)"/)?.[1]||'asset-map',code:m[2]})):[...raw.matchAll(/<script src="([^"]+)" defer><\/script>/g)].map(m=>({name:m[1],code:null}));
 const dom=new JSDOM(raw.replace(/<script\b[\s\S]*?<\/script>/g,'').replace(/<style\b[\s\S]*?<\/style>/g,''),{url:options.url||'http://senly.local/',pretendToBeVisual:true,runScripts:'outside-only',virtualConsole:vc});
 const w=dom.window,ctx=dom.getInternalVMContext();w.structuredClone=structuredClone;w.scrollTo=()=>{};w.matchMedia=()=>({matches:false,addListener(){},removeListener(){}});w.ResizeObserver=class{observe(){}disconnect(){}unobserve(){}};w.IntersectionObserver=w.ResizeObserver;w.URL.createObjectURL=()=> 'blob:test';w.URL.revokeObjectURL=()=>{};w.alert=()=>{};w.confirm=()=>true;w.CSS={escape:v=>String(v).replace(/[^a-zA-Z0-9_-]/g,'_')};
 w.HTMLDialogElement.prototype.showModal=function(){this.open=true};w.HTMLDialogElement.prototype.close=function(){this.open=false};w.HTMLElement.prototype.scrollIntoView=function(){};
 w.HTMLFormElement.prototype.requestSubmit=function(){this.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));};
 w.Chart=class{static defaults={font:{}};constructor(c,v){this.data=v.data;}destroy(){}update(){}};
 const blankEditor=(container,value,language,onChange)=>{if(!container)throw new Error('Editor mount target is missing');const el=w.document.createElement('textarea');el.setAttribute('aria-label','代码与提示词编辑器');el.value=typeof value==='string'?value:JSON.stringify(value);el.addEventListener('input',()=>onChange?.(el.value));container.appendChild(el);return{getText:()=>el.value,getValue:()=>el.value,destroy:()=>el.remove()};};
 const diagram=(container,value)=>{if(!container)throw new Error('Diagram mount target is missing');let data=structuredClone(value);const graph={fitView(){},zoom(){},undo(){},redo(){},render(v){data=structuredClone(v)},getGraphRawData(){return data},addNode(n){data.nodes.push(n)},addEdge(e){data.edges.push(e)},deleteNode(id){data.nodes=data.nodes.filter(n=>n.id!==id)},deleteEdge(id){data.edges=data.edges.filter(e=>e.id!==id)},updateText(id,text){const n=data.nodes.find(n=>n.id===id);if(n)n.text=text},setProperties(id,p){const n=data.nodes.find(n=>n.id===id);if(n)n.properties={...n.properties,...p}},getNodeModelById(id){return data.nodes.find(n=>n.id===id)},destroy(){}};return{graph,getValue:()=>structuredClone(data),getText:()=>JSON.stringify(data),destroy(){}};};
 w.SenlyEditors={code:blankEditor,rich:(c,v,cb)=>blankEditor(c,v,'rich',cb),diagram,flow:diagram,renderMarkdown:text=>String(text).split('\n').map(l=>l.startsWith('# ')?'<h1>'+l.slice(2)+'</h1>':l.startsWith('## ')?'<h2>'+l.slice(3)+'</h2>':'<p>'+l.replaceAll('&','&amp;').replaceAll('<','&lt;')+'</p>').join(''),markdownTokens:text=>String(text).split('\n').flatMap(l=>l.startsWith('#')?[{type:'heading_open',tag:l.startsWith('##')?'h2':'h1'},{content:l.replace(/^#+\s*/,'')}]:[]),parseYaml:text=>JSON.parse(text),stringifyYaml:value=>JSON.stringify(value,null,2),validateSchema:()=>({valid:true}),apiDocs:(c,s)=>{if(!c)throw new Error('Missing API mount');c.textContent=s.info.title;}};
 for(const {name,code} of scripts){if(name.startsWith('assets/vendor/'))continue;vm.runInContext(code===null?fs.readFileSync(path.join(root,name),'utf8'):code,ctx,{filename:name});}
 await new Promise(r=>setTimeout(r,20));
 const evaluate=(code)=>vm.runInContext(code,ctx);
 const goto=async id=>{evaluate(`location.hash=${JSON.stringify(id)};navigate();`);await new Promise(r=>setTimeout(r,0));};
 return {dom,w,ctx,errors,evaluate,goto,root};
}
module.exports={createApp};
