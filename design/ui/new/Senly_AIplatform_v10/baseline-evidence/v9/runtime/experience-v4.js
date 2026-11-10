'use strict';
const SenlyExperienceV4={
  installed:false,
  setup(){
    if(this.installed)return;
    this.installed=true;
    const oldGroups=SenlyExperienceV3.groups.bind(SenlyExperienceV3);
    const oldDiscoverable=SenlyExperienceV3.discoverable.bind(SenlyExperienceV3);
    const oldActiveNav=SenlyExperienceV3.activeNav.bind(SenlyExperienceV3);
    const oldSecondary=SenlyExperienceV3.secondary.bind(SenlyExperienceV3);
    SenlyExperienceV3.groups=function(role=SenlyBusinessV2.context().workbench){
      const groups=oldGroups(role).map(([name,items])=>[name,items.map(item=>[...item])]);
      if(role==='governance')groups.find(g=>g[0]==='智能体运营')[1].splice(2,0,['U08','员工使用排名']);
      return groups;
    };
    SenlyExperienceV3.discoverable=function(page,role=SenlyBusinessV2.context().workbench){
      const id=typeof page==='string'?page:page.screen_id;
      return ['U08','U09'].includes(id)?role==='governance':oldDiscoverable(page,role);
    };
    SenlyExperienceV3.activeNav=function(){return ['U08','U09'].includes(active.screen_id)?'U08':oldActiveNav();};
    SenlyExperienceV3.secondary=function(){return ['U08','U09'].includes(active.screen_id)?[]:oldSecondary();};
  },
  render(id){
    if(id!=='H01')return null;
    const role=SenlyBusinessV2.context().workbench;
    if(role==='developer'&&typeof SenlyDevV4!=='undefined')return SenlyDevV4.home();
    const home=SenlyExperienceV3.render(id);
    return role==='governance'?home.replace('<div class="experience-system-note">',SenlyPeopleV4.homePanel()+'<div class="experience-system-note">'):home;
  },
  mount(id){
    SenlyExperienceV3.afterRender();
    if(id==='H01'&&SenlyBusinessV2.context().workbench==='developer'&&typeof SenlyDevV4!=='undefined')SenlyDevV4.mount(id);
  },
  dispose(){}
};
