/* Keep the role's workspace identity above its own section content. */
'use strict';
const SenlyWorkspaceShellV9=(()=>{
  const fallbackTabs=[['H01','工作概览'],['W01','我的任务'],['W06','工作计划'],['W12','成果文件'],['W10','个人记忆']];
  const heroes=new Map();
  const role=()=>SenlyBusinessV2.context().workbench;
  function section(id=active.screen_id,who=role()){
    const definition=SenlyExperienceV3.roles[who];if(!definition)return null;
    if(id==='H01')return {root:'H01',activeId:id,role:who,title:definition.name,label:'工作概览',home:true};
    const scoped=typeof SenlyNavigationV7!=='undefined'&&typeof SenlyNavigationV7.workspaceSection==='function'?SenlyNavigationV7.workspaceSection(id,who):who==='employee'&&fallbackTabs.some(([key])=>key===id)?{root:'H01',activeId:id,tabs:fallbackTabs.map(([key,label])=>({id:key,label}))}:null;
    if(!scoped)return null;const item=scoped.tabs?.find(tab=>tab.id===id);if(!item)return null;
    return {root:'H01',activeId:id,role:who,title:definition.name,label:item.label,home:false};
  }
  function identity(who){const r=SenlyExperienceV3.roles[who];return [who,r.name,r.person,r.department].join('|');}
  function originalHero(){
    const html=role()==='developer'?SenlyDeveloperV7.home():SenlyWorkspaceV7.render('H01');
    if(!html)return null;const template=document.createElement('template');template.innerHTML=html;return template.content.querySelector('.home-hero.experience-hero');
  }
  function prepareHero(node,who){
    node.dataset.workspaceHeroV9=who;const title=node.querySelector('h1');
    if(title){title.id='workspace-title-v9-'+who;title.dataset.workspaceTitleV9='';}
    return node;
  }
  function getHero(root,info){
    const key=identity(info.role),record=heroes.get(info.role),existing=root.querySelector('.home-hero.experience-hero');
    if(info.home&&existing){
      if(record?.key===key&&existing===record.node)return record.node;
      const source=existing.outerHTML;
      if(record?.key===key&&record.source===source){existing.replaceWith(record.node);return record.node;}
      const node=prepareHero(existing,info.role);heroes.set(info.role,{key,source,node});return node;
    }
    if(record?.key===key)return record.node;
    const original=originalHero();if(!original)return null;const source=original.outerHTML,node=prepareHero(original,info.role);heroes.set(info.role,{key,source,node});return node;
  }
  function sectionHeading(root){
    const heading=root.querySelector('.page-head');if(!heading)return null;
    heading.classList.add('work9-section-head');let title=heading.querySelector('h1');
    if(title){const replacement=document.createElement('h2');for(const attribute of title.attributes)replacement.setAttribute(attribute.name,attribute.value);replacement.replaceChildren(...title.childNodes);title.replaceWith(replacement);title=replacement;}
    title=title||heading.querySelector('[data-workspace-section-title-v9],h2');
    if(title){title.classList.add('work9-section-title');title.dataset.workspaceSectionTitleV9='';}
    return heading;
  }
  function afterRender(id=active.screen_id){
    const root=document.getElementById('content');if(!root)return;
    delete root.dataset.workspaceShellV9;delete root.dataset.workspaceSectionV9;
    if((root.getAttribute('aria-labelledby')||'').startsWith('workspace-title-v9-'))root.removeAttribute('aria-labelledby');
    const info=section(id);if(!info)return;
    const hero=getHero(root,info);if(!hero)return;
    root.dataset.workspaceShellV9=info.role;root.dataset.workspaceSectionV9=id;
    const title=hero.querySelector('h1');if(title)root.setAttribute('aria-labelledby',title.id);
    if(!info.home){
      const heading=sectionHeading(root);if(!heading)return;
      if(heading.previousElementSibling!==hero&&!root.contains(hero))heading.before(hero);
      const rail=root.querySelector('.nav7-secondary');if(rail&&hero.nextElementSibling!==rail)hero.after(rail);
      // A navigation refresh must keep the section path with the section, not inside the role hero.
      for(const crumb of hero.querySelectorAll('.page-breadcrumb')){
        const holder=heading.querySelector('.title-group')||heading.querySelector('[data-workspace-section-title-v9]')?.parentElement||heading;
        if(heading.querySelector('.page-breadcrumb'))crumb.remove();else holder.append(crumb);
      }
      hero.querySelector('.hero-content')?.classList.remove('heading-with-path');
      root.querySelectorAll('.home-hero.experience-hero').forEach(node=>{if(node!==hero)node.remove();});
    }
    document.title='Senly · '+info.title+(info.home?'':' · '+info.label);
  }
  return {afterRender,section};
})();
