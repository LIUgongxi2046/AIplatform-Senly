'use strict';
// CSSOM rule evaluation in jsdom; deliberately not a browser geometry test.
const fs=require('node:fs'),path=require('node:path'),cssom=require('rrweb-cssom');
const properties=['display','gap','row-gap','column-gap','margin','margin-top','margin-right','margin-bottom','margin-left','padding','padding-top','padding-bottom','grid-template-columns','flex-direction','align-items','align-content','min-width','max-width','width','overflow','overflow-x','overflow-y','position'];
function mediaMatches(text,width){
  return text.split(',').some(part=>{
    if(/print|prefers-color-scheme|prefers-reduced-motion/.test(part))return false;
    const min=part.match(/min-width\s*:\s*([\d.]+)px/),max=part.match(/max-width\s*:\s*([\d.]+)px/);
    return (!min||width>=Number(min[1]))&&(!max||width<=Number(max[1]));
  });
}
function layoutCss(root,width=1440,exclude=[]){
  const index=fs.readFileSync(path.join(root,'index.html'),'utf8'),names=[...index.matchAll(/<link rel="stylesheet" href="([^"]+)">/g)].map(x=>x[1]).filter(n=>n!=='assets/vendor/editors.css'&&!exclude.includes(n));
  const variables={'--layout-section-gap':width<=760?'20px':'24px','--layout-card-gap':width<=760?'16px':'20px','--layout-dense-gap':width<=760?'12px':'16px'},out=[];
  function visit(rules){for(const rule of rules){
    if(rule.media){if(mediaMatches(rule.media.mediaText,width))visit(rule.cssRules);continue;}
    if(!rule.selectorText||!rule.style)continue;
    const declarations=properties.map(k=>{let value=rule.style.getPropertyValue(k);if(!value)return '';for(const [name,body]of Object.entries(variables))value=value.replaceAll('var('+name+')',body);return k+':'+value+(rule.style.getPropertyPriority(k)?' !important':'')+';';}).filter(Boolean).join('');
    if(declarations)out.push(rule.selectorText+'{'+declarations+'}');
  }}
  for(const name of names)visit(cssom.parse(fs.readFileSync(path.join(root,name),'utf8')).cssRules);
  return out.join('\n');
}
function attachLayoutCss(app,width=1440,exclude=[]){const node=app.w.document.createElement('style');node.dataset.layoutContract='';node.textContent=layoutCss(app.root,width,exclude);app.w.document.head.append(node);return node;}
const number=value=>Math.max(0,Number.parseFloat(value)||0);
function styleReader(app){const cache=new WeakMap();return element=>{if(!cache.has(element))cache.set(element,app.w.getComputedStyle(element));return cache.get(element);};}
function pairGap(previous,current,read){
  const parent=read(current.parentElement),a=read(previous),b=read(current),gap=parent.rowGap||parent.gap||'',track=number(gap.split(/\s+/)[0]),flex=/flex/.test(parent.display),grid=/grid/.test(parent.display);
  const margin=flex||grid?number(a.marginBottom)+number(b.marginTop):Math.max(number(a.marginBottom),number(b.marginTop));
  return {display:parent.display,gap:track,previousMarginBottom:number(a.marginBottom),marginTop:number(b.marginTop),effective:grid||flex?track+margin:margin};
}
module.exports={layoutCss,attachLayoutCss,number,styleReader,pairGap};
