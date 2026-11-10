'use strict';
const SenlyExperienceV3={
  roles:{employee:{name:'业务工作台',department:'业务部门',person:'李晓晴',position:'运营主管'},developer:{name:'开发工作台',department:'开发部门',person:'赵诚',position:'AI 开发工程师'},governance:{name:'管理工作台',department:'管理部门',person:'陈嘉宁',position:'平台负责人'}},
  role(){return this.roles[SenlyBusinessV2.context().workbench]||this.roles.employee;},
  groups(role=SenlyBusinessV2.context().workbench){
    const all={
      employee:[['工作入口',[['H01','业务工作台'],['A01','智能体中心'],['W01','我的工作']]],['业务协作',[['K01','知识空间'],['B01','需求与价值']]]],
      developer:[['工作入口',[['H01','开发工作台'],['A01','智能体中心']]],['构建与资产',[['D01','智能体开发'],['F01','工作流'],['S01','Skills 资产'],['K01','知识空间'],['T01','工具与 MCP']]],['基础能力',[['M01','模型服务'],['N01','数据接入']]],['质量与运行',[['J01','质量评估'],['R01','运行记录'],['V01','运行观测']]]],
      governance:[['工作入口',[['H01','管理工作台']]],['智能体运营',[['A01','智能体中心'],['B01','需求与价值'],['U01','费用与预算']]],['运行治理',[['V01','运行观测'],['R01','运行记录'],['J01','质量评估']]],['企业管理',[['G01','组织与权限'],['Z01','终端管理'],['X01','平台设置']]]]
    };
    return all[role]||all.employee;
  },
  moduleRoot(id=active.screen_id){let p=byId[id];while(p?.parent)p=byId[p.parent];return p?.screen_id||'H01';},
  activeNav(){const id=active.screen_id,root=this.moduleRoot(id);if(/^Y/.test(id))return 'Y01';if(/^W/.test(id))return 'W01';if(/^[OEIPCQ]/.test(root))return 'A01';if(root==='R01'&&SenlyBusinessV2.context().workbench==='employee')return 'W01';return root;},
  discoverable(page,role=SenlyBusinessV2.context().workbench){
    const id=typeof page==='string'?page:page.screen_id;
    if(/^[HAYL]/.test(id)||/^W/.test(id))return true;
    if(role==='employee')return /^[BOEIPCQKR]/.test(id)&&!['K08','K09','K10','K12','K13','K14','R07','R08'].includes(id);
    if(role==='developer')return !/^[GZX]/.test(id);
    return !/^[DFTMNS]/.test(id)||['S01','S02','M01','M04'].includes(id);
  },
  renamePages(){
    const names={H01:'工作台',W01:'我的工作',W02:'对话',B01:'需求与价值',A01:'智能体中心',A02:'智能体详情',D01:'智能体开发',D02:'智能体配置',D03:'智能体调试',D04:'发布检查',D05:'版本管理',D06:'智能体停用',D08:'发布与 API',S01:'Skills 资产',S02:'Skill 详情',S03:'上下文配置',S05:'交付模板',S06:'资产导入与导出',R01:'运行记录',R05:'执行链路',R06:'节点详情',V01:'运行观测',V02:'链路查询',V03:'告警中心',V04:'告警处置',N06:'来源与依赖',N12:'依赖关系',N13:'对象关系',G01:'组织与权限',Y16:'WPS 工作指导',Y17:'ERP 工作指导',Y18:'剪映工作指导',Y19:'税务工作指导'};
    for(const p of catalog){if(names[p.screen_id])p.name=names[p.screen_id];p.name=this.cleanText(p.name);p.module=this.cleanText(p.module);}
  },
  secondary(){
    const id=active.screen_id,root=this.moduleRoot(id),business=SenlyBusinessV2.context().workbench==='employee';
    if(['H01','W02','A01','S01','R01','Y01'].includes(root)||/^Y/.test(id))return [];
    const spec={
      W01:[['W01','我的任务'],['W06','工作计划'],['W12','成果文件'],['W10','个人记忆'],['W14','提醒设置']],
      B01:[['B01','业务需求'],['B06','推进路线'],['B11','验收移交'],['B15','业务价值']],
      D01:[['D01','项目'],['D07','Prompt'],['D08','发布与 API'],['D09','运行环境'],['D10','代码 Agent'],['D12','外部协作'],['D13','接入渠道']],
      M01:[['M01','模型目录']],
      K01:business?[['K01','知识集合'],['K11','知识工作空间']]:[['K01','知识集合'],['K11','知识工作空间'],['K10','检索验证']],
      N01:[['N01','数据源'],['N07','指标与对象'],['N10','业务规则'],['N12','依赖关系'],['N15','应用数据库']],
      T01:[['T01','工具目录'],['T07','MCP 服务'],['T08','资源与订阅']],
      F01:id==='F02'?[['F01','流程列表'],['F02','流程编辑'],['F10','调试记录'],['F11','导入与导出']]:[['F01','流程列表'],['F06','版本管理'],['F10','调试记录'],['F11','导入与导出']],
      V01:[['V01','运行总览'],['V02','执行链路'],['V03','告警中心']],
      J01:[['J01','评估总览'],['J02','数据集'],['J05','实验比较'],['J07','人工标注'],['J08','线上评估']],
      U01:[['U01','费用总览'],['U02','按智能体'],['U03','按员工'],['U05','预算控制'],['U06','对账']],
      G01:[['G01','权限总览'],['G02','成员与组织'],['G04','角色'],['G05','服务身份'],['G08','工作空间']],
      Z01:[['Z01','终端列表'],['Z08','兼容能力'],['Z03','安装与更新']],
      X01:[['X01','平台设置'],['X02','个人偏好'],['X03','帮助与反馈']],
      I01:[['I01','异常任务'],['I10','履约跟进'],['I13','采购资料'],['I16','补货预测']],
      C01:[['C01','服务工单'],['C06','会员触达'],['C10','协作事项']],
      P01:[['P01','药事任务'],['P04','专业资料'],['P07','服务记录']],
      O01:[['O01','岗位工作'],['O02','课程与考核']],E01:[['E01','经营分析']],Q01:[['Q01','质量任务']]
    };
    return spec[root]||[];
  },
  secondaryHtml(){
    const items=this.secondary();if(items.length<2)return '';
    const path=[];let p=active;while(p){path.push(p.screen_id);p=p.parent?byId[p.parent]:null;}
    const selected=path.find(id=>items.some(x=>x[0]===id))||items[0][0];
    return '<nav class="section-nav persistent-secondary" aria-label="模块功能">'+items.map(([id,label])=>link(id,label,'section-link '+(id===selected?'selected':'')).replace('<a ',id===selected?'<a aria-current="page" ':'<a ')).join('')+'</nav>';
  },
  agents(){return typeof SenlyProductV3!=='undefined'&&typeof SenlyProductV3.agents==='function'?SenlyProductV3.agents():[];},
  skills(){return typeof SenlyProductV3!=='undefined'&&typeof SenlyProductV3.skills==='function'?SenlyProductV3.skills():[];},
  runs(){return Object.values(SenlyBusinessV2.state().runs);},
  ownedRuns(){const person=this.role().person;return this.runs().filter(r=>r.owner===person);},
  runList(runs){return runs.length?'<div class="experience-run-list">'+runs.slice(0,5).map(r=>'<button class="experience-run-row" data-experience-run="'+esc(r.id)+'"><span class="icon-tile">'+icon(r.runtime==='失败'?'circle-help':'list-todo')+'</span><span><strong>'+esc(r.title)+'</strong><small>'+esc(r.app)+' · '+esc(r.id)+'</small></span>'+pill(r.runtime)+'</button>').join('')+'</div>':'<div class="empty"><h3>当前没有待处理任务</h3><p>可从智能体中心开始工作</p>'+link('A01','选择智能体','button primary')+'</div>';},
  agentCards(){const list=this.agents().slice(0,4);return list.length?'<div class="experience-agent-list">'+list.map(a=>'<button class="experience-agent-card" data-experience-agent="'+esc(a.id)+'"><span class="icon-tile">'+icon(a.icon||'box')+'</span><span><strong>'+esc(a.name||a.title)+'</strong><small>'+esc(a.systems?.join(' / ')||a.system||a.systemName||a.domain||'业务系统')+'</small></span><span aria-hidden="true">→</span></button>').join('')+'</div>':link('A01','查看可用智能体','button primary');},
  hero(title,description){const r=this.role();return '<section class="home-hero experience-hero"><div class="hero-content"><span class="date-label">2026年11月8日 · '+esc(r.department)+'</span><h1>'+esc(title)+'</h1><div class="hero-caption"><span>'+esc(description)+'</span></div></div>'+ip('hero-character')+'<div class="hero-orbit"></div></section>';},
  quick(items){return '<div class="quick-grid experience-quick">'+items.map(([id,title,desc,ico])=>'<a class="quick" href="'+SenlyBusinessV2.href(id)+'"><span class="icon-tile">'+icon(ico)+'</span><span>'+esc(title)+'<small>'+esc(desc)+'</small></span></a>').join('')+'</div>';},
  businessHome(){
    const mine=this.ownedRuns(),pending=mine.filter(r=>!['已完成','已取消'].includes(r.runtime)),artifacts=mine.flatMap(r=>r.artifacts),cost=mine.reduce((sum,r)=>sum+r.calls.filter(c=>c.confirmed).reduce((s,c)=>s+(c.amount||0),0),0);
    return this.hero('业务工作台','李晓晴，查看工作进展，使用智能体处理今天的任务。')+
      metrics([['我的任务',mine.length,'','list-todo'],['待处理',pending.length,'','clock'],['工作成果',artifacts.length,'','file-text'],['任务费用','¥'+cost.toFixed(2),'','coins']])+
      this.quick([['A01','使用智能体','按业务目标选择能力','box'],['W06','工作计划','按时间或业务事件执行','clock'],['W12','查看成果','接收、复核与交付','file-text'],['B02','提交需求','登记业务目标与验收标准','plus']])+
      '<div class="grid-two section-space">'+panel('我的待办',this.runList(pending),link('W01','全部工作','text-button'))+panel('常用智能体',this.agentCards(),link('A01','全部智能体','text-button'))+'</div>'+
      '<div class="experience-system-note">'+icon('workflow')+'<span>智能体已接入日常业务系统，也可以在这里发起任务、查看成果和处理待办。</span>'+link('A01','查看接入情况','text-button')+'</div>';
  },
  developerHome(){
    const runs=this.runs(),failed=runs.filter(r=>r.runtime==='失败'),waiting=runs.filter(r=>/待|暂停/.test(r.runtime));
    return this.hero('开发工作台','赵诚，从业务能力构建到发布后的每个执行节点。')+
      metrics([['智能体项目',this.agents().length,'','box'],['Skills 资产',this.skills().length,'','layers'],['近期异常运行',failed.length,'','circle-help'],['等待处理',waiting.length,'','clock']])+
      this.quick([['D01','智能体开发','配置上下文与业务能力','box'],['F01','工作流','编排节点与人工处理','workflow'],['S01','Skills 资产','复用任务方法与交付标准','layers'],['V02','排查执行链路','定位失败节点与上下游','workflow']])+
      '<div class="grid-two section-space">'+panel('需要排查的运行',this.runList(failed),link('V01','运行观测','text-button'))+panel('近期项目',this.agentCards(),link('D01','项目管理','text-button'))+'</div>'+
      '<div class="experience-build-path">'+[['S01','1','准备能力资产','Skill、知识与工具'],['F01','2','编排与调试','输入、节点与分支'],['J01','3','评估与发布','样本、版本与审批'],['V01','4','持续观测','节点、告警与效果']].map(([id,n,title,desc])=>'<a href="#'+id+'"><span>'+n+'</span><strong>'+title+'</strong><small>'+desc+'</small></a>').join('')+'</div>';
  },
  managementHome(){
    const runs=this.runs(),cohort=SenlyDomain.cohortSummary(SenlyBusinessV2.state().cohort),failed=runs.filter(r=>r.runtime==='失败'),pending=runs.filter(r=>/待|暂停|失败/.test(r.runtime));
    const fee=this.agents().reduce((sum,a)=>sum+(a.summary?.cost||0),0),observe=typeof SenlyObserveV3!=='undefined'&&typeof SenlyObserveV3.dashboardSummary==='function'?SenlyObserveV3.dashboardSummary():null;
    const funnel=[['适用业务任务',cohort.eligible],['AI 参与',cohort.ai],['已采用',cohort.adopted],['业务认可完成',cohort.quality]];
    return this.hero('管理工作台','陈嘉宁，掌握智能体的业务效果、运行风险与投入。')+
      metrics([['接入智能体',this.agents().length,'','box'],['业务认可完成率',(cohort.northStar*100).toFixed(1)+'%','','chart-no-axes-combined'],['近期异常运行',failed.length,'','circle-help'],['近 7 天调用费用','¥'+fee.toFixed(2),'','coins']])+
      this.quick([['B15','业务价值','参与、采用与业务认可','chart-no-axes-combined'],['V03','告警中心','节点异常与处置进度','bell'],['U01','费用与预算','调用、部门和成本归属','coins'],['G01','组织与权限','成员、岗位与访问范围','users']])+
      '<div class="grid-two section-space">'+panel('业务采用与完成', '<p class="caption">广东 128 家门店 · 11月1日—7日</p><div class="experience-funnel">'+funnel.map(([label,count])=>'<a href="#B15"><span>'+label+'</span><meter min="0" max="'+cohort.eligible+'" value="'+count+'">'+count+'</meter><strong>'+count.toLocaleString()+'</strong></a>').join('')+'</div>'+facts({AI采用率:(cohort.adoption*100).toFixed(1)+'%',统计口径:'同期准入业务任务'}),link('B15','查看依据','text-button'))+
      panel('运行与业务待办',this.runList(pending),link('V01','查看运行观测','text-button'))+'</div>'+
      '<div class="experience-system-note">'+icon('workflow')+'<span>运行观测覆盖智能体、模型、知识检索、工具调用、人工确认和业务写入节点。</span>'+link('V02','查看执行链路','text-button')+'</div>';
  },
  render(id){if(id!=='H01')return null;return {employee:()=>this.businessHome(),developer:()=>this.developerHome(),governance:()=>this.managementHome()}[SenlyBusinessV2.context().workbench]?.()||this.businessHome();},
  cleanText(text){
    return String(text).replace(/（设计验证）|（兼容演示）/g,'').replace(/演示身份与工作台/g,'工作台').replace(/演示身份/g,'当前身份').replace(/设计验证/g,'当前工作空间').replace(/本地设计/g,'工作空间').replace(/本地预演/g,'执行预览').replace(/本地任务演示/g,'协作任务').replace(/演示|模拟/g,'').replace(/\s*[··]\s*test\b/gi,'').replace(/\s+test\b/gi,'').replace(/员工工作台/g,'业务工作台').replace(/治理工作台/g,'管理工作台').replace(/员工或开发工作台/g,'业务或开发工作台').replace(/兼容演示/g,'兼容配置');
  },
  cleanSurface(root=document.body){
    if(!root)return;const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT),nodes=[];while(walker.nextNode())nodes.push(walker.currentNode);
    for(const node of nodes){const parent=node.parentElement;if(!parent||parent.closest('script,style,.cm-editor,.tiptap,[contenteditable="true"],textarea,pre,code,.message-user,.document-paper,[data-user-content]'))continue;const text=this.cleanText(node.nodeValue);if(text!==node.nodeValue){if(parent.tagName==='OPTION'&&!parent.hasAttribute('value'))parent.setAttribute('value',parent.textContent);node.nodeValue=text;}}
    root.querySelectorAll?.('[title],[aria-label],[placeholder]').forEach(node=>['title','aria-label','placeholder'].forEach(key=>{if(node.hasAttribute(key))node.setAttribute(key,this.cleanText(node.getAttribute(key)));}));
    root.querySelectorAll?.('.environment-label,.test-chip').forEach(node=>node.remove());
  },
  afterRender(){
    const brandHead=document.querySelector('.brand-head img');if(brandHead)brandHead.src=assetUrl('assets/master/ip-head.png');
    const role=this.role(),select=document.querySelector('#workbench-view');if(select)select.value=SenlyBusinessV2.context().workbench;
    const account=document.querySelector('#account');if(account){account.textContent=role.person[0];account.setAttribute('aria-label',role.person+'的账户');account.title=role.person+' · '+role.position;}
    document.body.dataset.workbench=SenlyBusinessV2.context().workbench;
    this.cleanSurface();
    if(!this.copyObserver&&typeof MutationObserver!=='undefined'){this.copyObserver=new MutationObserver(records=>{if(this.copyQueued)return;const affected=records.some(m=>!m.target.parentElement?.closest('script,style,.cm-editor,.tiptap,[contenteditable="true"],textarea,pre,code,.message-user,.document-paper,[data-user-content]')&&/设计验证|演示|模拟|员工工作台|治理工作台|· test/.test(m.target.textContent||''));if(affected){this.copyQueued=true;Promise.resolve().then(()=>{this.copyQueued=false;this.cleanSurface();});}});this.copyObserver.observe(document.body,{childList:true,characterData:true,subtree:true});}
  },
  switchRole(value){if(!this.roles[value])return;SenlyFeatures.beforeConversationRoleChange?.();SenlyBusinessV2.context().workbench=value;SenlyFeatures.afterConversationRoleChange?.();SenlyDesktopV2.state();persist();if(this.discoverable(active,value))render();else go('H01');},
  mount(){this.afterRender();}
};
document.addEventListener('click',event=>{
  const run=event.target.closest('[data-experience-run]');if(run){SenlyBusinessV2.setRun(run.dataset.experienceRun);persist();go('R02');return;}
  const agent=event.target.closest('[data-experience-agent]');if(agent){if(typeof SenlyProductV3!=='undefined'&&SenlyProductV3.openAgent)SenlyProductV3.openAgent(agent.dataset.experienceAgent);else go('A01');}
});
