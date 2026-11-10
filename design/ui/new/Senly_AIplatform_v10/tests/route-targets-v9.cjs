'use strict';
// Match the original destination and every business parameter. v9 adds only a
// return origin; it must remain an internal registered-style route.
function sameDestination(actual,expected){
  if(typeof actual!=='string'||typeof expected!=='string'||actual.split('?')[0]!==expected.split('?')[0])return false;
  const current=new URLSearchParams(actual.split('?')[1]||''),wanted=new URLSearchParams(expected.split('?')[1]||'');
  if(!wanted.has('return')&&current.has('return')){
    if(current.getAll('return').length!==1||!/^#[A-Z]\d{2}(?:\?[^#]*)?$/.test(current.get('return')))return false;
    current.delete('return');
  }
  const entries=p=>[...p].sort(([a,av],[b,bv])=>a.localeCompare(b)||av.localeCompare(bv));
  return JSON.stringify(entries(current))===JSON.stringify(entries(wanted));
}
function queryWithSource(root,selector){
  const direct=root.querySelector(selector);if(direct)return direct;
  const match=selector.match(/\[href="(#[^"]+)"\]/);if(!match)return null;
  return [...root.querySelectorAll(selector.replace(match[0],'[href]'))].find(node=>sameDestination(node.getAttribute('href'),match[1]))||null;
}
module.exports={sameDestination,queryWithSource};
