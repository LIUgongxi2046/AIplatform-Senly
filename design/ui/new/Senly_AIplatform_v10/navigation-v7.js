'use strict';
const SenlyNavigationV7=(()=>{
  const role=()=>SenlyBusinessV2.context().workbench;
  const href=(id,p={})=>SenlyWorkspaceV7.href(id,p);
  const params=()=>new URLSearchParams(location.hash.split('?')[1]||'');
  const entry=(id,label,p={},selected=false)=>({id,label,href:href(id,p),active:selected});
  const projectPages=new Set(['D02','D03','D04','D05','D06','D07','D08','D09','D10','D11','D12','D13','D14','D15']);
  const flowPages=new Set(Array.from({length:13},(_,i)=>'F'+String(i+2).padStart(2,'0')));
  const evaluationPages=new Set(Array.from({length:8},(_,i)=>'J'+String(i+1).padStart(2,'0')));
  let pendingEntry=null,lastDetail=null,bound=false;
  function workspaceTabs(who=role()){return who==='employee'?[['H01','工作概览'],['W01','我的任务'],['W06','工作计划'],['W12','成果文件'],['W10','个人记忆']].map(([id,label])=>({id,label})):[];}
  function workspaceSection(id=active.screen_id,who=role()){const tabs=workspaceTabs(who);return tabs.some(tab=>tab.id===id)?{root:'H01',activeId:id,tabs}:null;}
  const hashRoute=(id,q)=>'#'+id+(q.toString()?'?'+q.toString():'');
  function parseRoute(value){if(typeof value!=='string'||!/^#[A-Z]\d{2}(?:\?[^#]*)?$/.test(value))return null;const index=value.indexOf('?'),id=value.slice(1,index<0?undefined:index),query=index<0?'':value.slice(index+1);return byId[id]?{id,q:new URLSearchParams(query),href:value}:null;}
  function signature(value){const route=parseRoute(value);if(!route)return null;const q=new URLSearchParams(route.q);q.delete('return');q.sort();return hashRoute(route.id,q);}
  function objectContext(id=active.screen_id,q=params(),implicit=id===active.screen_id){
    const selected=()=>typeof SenlyCapabilityV4!=='undefined'?SenlyCapabilityV4.state().selected:{};
    const make=(type,key,root,list,parent=null,sticky=[])=>{
      let value=q.has(key)?q.get(key):null;
      if(value===null&&implicit){
        if(['model','source','definition','tool','batch'].includes(key))value=selected()[key]||null;
        else if(key==='agent')value=saved.productV3?.agentId||null;
        else if(key==='skill')value=saved.productV3?.skillId||null;
        else if(key==='run'&&id!=='R09')value=SenlyBusinessV2.context().runId||null;
      }
      const scope=new URLSearchParams();if(value!==null)scope.set(key,value);for(const k of sticky)if(q.has(k))scope.set(k,q.get(k));
      const depth=parent?(id==='R07'&&parent==='R06'||id==='K13'||['B14','B25'].includes(id)?2:1):0;
      return {type,key,value,root,list,parent,depth,sticky,scope};
    };
    if(id==='J08'&&q.has('feedback')&&!q.has('project'))return make('feedback','feedback','J08','J08');
    if(evaluationPages.has(id)&&q.has('project'))return make(q.get('evalFrom')==='J01'?'evaluation':'project','project',q.get('evalFrom')==='J01'?'J01':'D02',q.get('evalFrom')==='J01'?'J01':'D01',null,['evalFrom']);
    if((projectPages.has(id)||flowPages.has(id))&&q.has('project'))return make('project','project','D02','D01',({D06:'D05',D15:'D07',F03:'F02',F04:'F02',F05:'F10'})[id]||(id==='J04'&&q.has('experiment')?'J03':null),['environment']);
    if(flowPages.has(id))return make('flow','flow','F02','F01',({F03:'F02',F04:'F02',F05:'F10'})[id],['version']);
    if(id==='A02')return make('agent','agent','A02','A01');
    if(/^S0[2-6]$/.test(id))return make('skill','skill','S02','S01',null,['version']);
    if(['T02','T03','T04','T06','T09'].includes(id))return make('tool','tool','T02','T01',null,['version']);
    if(['T12','T13','T05','T10','T14'].includes(id)&&q.has('api'))return make('api','api','T12','T11',null,['environment','version']);
    if(['M03','M04','M05','M06','M07','M08'].includes(id)||id==='M12'&&q.has('model'))return make('model','model','M04','M01',['M06','M07'].includes(id)?'M04':null,['version','environment']);
    if(['N02','N03','N06'].includes(id))return make('source','source','N02','N01');
    if(id==='N05')return make('batch','batch','N05','N04');
    if(['N08','N09','N10','N11','N13','N14'].includes(id))return make('definition','definition','N08','N07');
    if(id==='N16')return make('table','table','N16','N15');
    if(id==='R09'&&q.has('devrun'))return make('devrun','devrun','R09','R01',q.has('node')?'R09':null,['project']);
    if(/^R0[2-9]$/.test(id))return make('run','run','R02',role()==='employee'?'W01':'R01',id==='R06'?'R05':id==='R07'?(q.has('span')?'R06':'R05'):id==='R09'&&q.has('node')?'R09':null,['from']);
    if(id==='V04')return make('alert','alert','V04','V03',null,['run','span']);
    if(['K10','K13'].includes(id)&&q.has('project'))return make('retrieval','project','K10','D01',id==='K13'?'K10':'D02',['document','version']);
    if(id==='K19')return make('knowledge','document','K19','K16',q.has('project')?'D02':null,['project','version']);
    if(id==='K17')return make('personal-knowledge','personal','K17','K01');
    if(['K18','K21'].includes(id))return make('submission','submission',id,id==='K21'?'K20':'K15');
    if(['K04','K05','K06','K07','K08','K09','K11','K12','K14'].includes(id)&&q.has('document'))return make('knowledge','document','K04',role()==='governance'?'K20':'K16',null,['version']);
    if(['B27','B02','B26'].includes(id)&&q.has('request'))return make('request','request','B27','B01',id!=='B27'?'B27':null);
    if(['B03','B04','B05','B06','B07','B08','B09','B10','B11','B12','B13','B14','B18','B25'].includes(id)&&q.has('scene'))return make('scene','scene','B03','B28',({B07:'B05',B09:'B05',B10:'B05',B18:'B05',B12:'B11',B13:'B11',B14:'B13',B25:'B13'})[id],['acceptance']);
    if(['Z04','Z05','Z06','Z07'].includes(id))return make('device','device','Z04','Z01');
    if(id==='U09'||id==='G03')return make('employee','employee',id,id==='U09'?'U08':'G02',null,['rangeFrom','rangeTo','department','region','agent']);
    if(id==='Y23')return make('hey-session','session','Y23','Y22');
    if(id==='W13')return make('artifact','artifact','W13','W12');
    if(id==='U04')return make('call','call','U04',role()==='employee'?'H02':'U02');
    return null;
  }
  function sameObject(a,b){return !!a&&!!b&&a.type===b.type&&a.value!==null&&a.value===b.value;}
  function needsSource(value,context){return !!value&&signature(value)!==(context.list==='H02'?'#H02?metric=myCost':'#'+context.list);}
  function groups(who=role()){
    const map={
      employee:[['工作入口',[['H01','业务工作台'],['A01','智能体中心']]],['业务协作',[['K01','知识空间'],['B01','我的需求']]]],
      developer:[['工作入口',[['H01','开发工作台'],['A01','智能体中心']]],['开发与知识',[['D01','开发项目'],['F01','工作流资产'],['S01','Skills 资产'],['K01','知识空间'],['T01','工具与 MCP'],['T11','接口中心']]],['数据与模型',[['N01','数据接入'],['M01','模型服务']]],['质量与运行',[['J01','测试与评估'],['R01','运行记录'],['V01','运行观测']]]],
      governance:[['工作入口',[['H01','管理工作台']]],['运营与使用',[['A01','智能体中心'],['B01','需求管理'],['B28','场景建设'],['U08','员工使用排名'],['U01','费用与预算'],['Y22','HeySenly 记录']]],['质量与运行',[['J01','测试与评估'],['R01','运行记录'],['V01','运行观测']]],['企业治理',[['K20','企业知识审核'],['M12','模型调用授权'],['T14','接口访问授权'],['G01','组织与权限'],['Z01','终端管理'],['X01','平台设置']]]]
    };
    return (map[who]||map.employee).map(([label,items])=>[label,items.filter(([id])=>byId[id])]);
  }
  function ownerCall(method,id){for(const owner of [typeof SenlySceneGovernanceV7!=='undefined'?SenlySceneGovernanceV7:null,typeof SenlyKnowledgeV7!=='undefined'?SenlyKnowledgeV7:null,typeof SenlyDeveloperV7!=='undefined'?SenlyDeveloperV7:null,SenlyWorkspaceV7]){if(typeof owner?.[method]!=='function')continue;const value=owner[method](id);if(value!==null&&value!==undefined)return value;}return null;}
  function label(id){return groups().flatMap(group=>group[1]).find(item=>item[0]===id)?.[1]||byId[id]?.name||id;}
  function activeNav(id=active.screen_id){
    if (typeof SenlyGovernanceV11 !== 'undefined' && SenlyGovernanceV11.screens[id]) {
      return activeNav(SenlyGovernanceV11.parentFor(id,role()));
    }
    if(/^H/.test(id))return 'H01';
    if(role()==='employee'&&(/^R0[2-6]$/.test(id)||id==='U04'))return 'H01';
    if(['Y22','Y23'].includes(id))return 'Y22';if(/^Y/.test(id))return 'Y01';
    const owned=ownerCall('activeNav',id);if(owned)return owned;
    if(/^H/.test(id)||(/^W/.test(id)&&role()==='employee'))return 'H01';
    if(['U08','U09'].includes(id))return 'U08';
    if(['B01','B02','B26','B27'].includes(id)||(/^B/.test(id)&&!['B19','B20','B21','B22','B23','B24'].includes(id)))return 'B01';
    if(['B19','B20','B21','B22','B23','B24'].includes(id)||/^[OEIPCQ]/.test(id))return 'A01';
    if(/^R/.test(id))return role()==='employee'?'H01':'R01';
    if(/^K/.test(id))return role()==='governance'&&['K20','K21'].includes(id)?'K20':'K01';
    let p=byId[id],seen=new Set();while(p?.parent&&byId[p.parent]&&!seen.has(p.screen_id)){seen.add(p.screen_id);p=byId[p.parent];}
    return p?.screen_id||'H01';
  }
  function discoverable(page,who=role()){
    const id=typeof page==='string'?page:page.screen_id;
    if (typeof SenlyGovernanceV11 !== 'undefined' && SenlyGovernanceV11.screens[id]) return SenlyGovernanceV11.allowed(id,who);
    if(['M09','M10','M11'].includes(id))return false;
    if(['Y22','Y23','K20','K21','U08','U09','H03'].includes(id))return who==='governance';
    if(id==='H02')return who!=='developer';
    if(who==='employee')return /^H/.test(id)||/^W/.test(id)||/^A/.test(id)||/^[OEIPCQ]/.test(id)||/^Y(0[1-9]|1\d|20|21)$/.test(id)||['K01','K15','K16','K17','K18','K19','B01','B02','B26','B27','B19','B20','B21','B22','B23','B24','R02','R03','R04','R05','R06','U04','L03','L04','L05','L06','X02','X03','X04'].includes(id);
    if(who==='developer')return !/^[GZ]/.test(id)&&(!/^K/.test(id)||['K01','K10','K13','K15','K16','K17','K18','K19'].includes(id))&&(!/^B/.test(id)||['B01','B02','B26','B27'].includes(id));
    return !/^D/.test(id)||['D01','D04','D05'].includes(id);
  }
  function routeTo(id){
    const p=params(),o={};
    const families={
      I03:['case'],I04:['case'],I05:['case'],I06:['case'],I07:['case'],I08:['case'],I09:['case'],I11:['case','fulfillment'],I12:['case','fulfillment'],I14:['supplier'],I15:['supplier'],I16:['case'],I17:['case'],I18:['case'],
      R02:['run'],R03:['run'],R04:['run'],R05:['run','span'],R06:['run','span'],R07:['run','span'],R08:['run'],R09:['project','devrun'],V04:['alert','run','span'],
      W05:['run'],W13:['artifact'],U04:['call'],U09:['employee'],G03:['employee'],Q02:['recall'],Q03:['recall'],Q04:['recall'],Z04:['device'],Z05:['device'],Z06:['device'],Z07:['device'],
      C02:['ticket'],C03:['ticket'],C04:['ticket'],C05:['ticket'],C13:['handoff','run'],A02:['agent'],S02:['skill','version'],S03:['skill','version'],S04:['skill','version'],S05:['skill','version'],S06:['skill','version'],
      M03:['model'],M04:['model'],M05:['model'],M06:['model'],M07:['model'],M08:['model'],M12:['model'],N02:['source'],N03:['source'],N05:['batch'],N06:['source'],N08:['definition'],N09:['definition'],N10:['definition'],N11:['definition'],N13:['definition'],N14:['definition'],N16:['table'],E02:['store'],
      T02:['tool'],T03:['tool'],T04:['tool'],T06:['tool'],T09:['tool'],T05:['api'],T10:['api'],T12:['api'],T13:['api'],T14:['api'],K17:['personal'],K18:['submission'],K19:['document','version','project'],K21:['submission'],Y23:['session']
    };
    for(const k of families[id]||[])if(p.has(k))o[k]=p.get(k);
    if(p.has('project')&&(projectPages.has(id)||flowPages.has(id)||evaluationPages.has(id)||['K10','K13'].includes(id)))o.project=p.get('project');
    if(p.has('flow')&&flowPages.has(id))o.flow=p.get('flow');
    const context=objectContext(),target=objectContext(id,new URLSearchParams(o),false);if(context&&target?.type===context.type){if(context.value!==null)o[context.key]=context.value;for(const key of context.sticky)if(p.has(key))o[key]=p.get(key);const source=outerReturn(context);if(source)o.return=source;}
    if(!Object.keys(o).length&&families[id]&&/^R|^I|^W13$|^U04$/.test(id))return SenlyBusinessV2.href(id);
    return hashRoute(id,new URLSearchParams(o));
  }
  function finishNavigation(list,id=active.screen_id){
    const context=objectContext(id),source=outerReturn(context),current=params();
    const items=(list||[]).filter(item=>byId[item.id]&&!['M09','M10','M11'].includes(item.id));
    let selected=items.find(item=>item.active);if(!selected){let page=byId[id];const seen=new Set();while(page&&!seen.has(page.screen_id)){seen.add(page.screen_id);selected=items.find(item=>item.id===page.screen_id);if(selected)break;page=byId[page.parent];}selected=selected||items[0];}
    return items.map(item=>{
      const result={...item,active:item===selected},target=new URLSearchParams((item.href||'').split('?')[1]||''),scope=objectContext(item.id,target,false);
      if(context&&scope?.type===context.type){
        if(context.value!==null)target.set(context.key,context.value);
        for(const key of context.sticky)if(current.has(key)&&!target.has(key))target.set(key,current.get(key));
        if(source)target.set('return',source);else target.delete('return');
        result.href=hashRoute(item.id,target);
      }
      return result;
    });
  }
  function secondary(id=active.screen_id){
    if(id==='M02')return finishNavigation([entry('M01','模型目录',{},true),entry('M12','调用授权')],id);
    if(role()==='employee'&&/^R0[2-6]$/.test(id))return finishNavigation(SenlyWorkspaceV7.navigation('W01'));
    if(role()==='employee'&&id==='U04')return [];
    const owned=ownerCall('navigation',id);if(owned!==null)return finishNavigation(owned);
    const root=activeNav(id),spec={
      B01:[['B01',role()==='governance'?'需求列表':'我的需求'],['B02','提交需求'],['B26','待我验收']],
      V01:[['V01','运行总览'],['V02','执行链路'],['V03','告警中心']],
      U01:[['U01','费用总览'],['U02','按智能体'],['U03','按员工'],['U05','预算控制'],['U06','账单核对']],
      G01:[['G01','权限总览'],['G02','成员与组织'],['G04','角色'],['G05','服务身份'],['G08','工作空间']],
      Z01:[['Z01','终端列表'],['Z08','兼容能力'],['Z03','安装与更新']],
      X01:[['X01','平台设置'],['X02','个人偏好'],['X03','帮助与反馈']]
    };
    let items=spec[root]||[];
    if(/^I/.test(id))items=[['I01','库存异常'],['I10','履约跟进'],['I13','采购资料'],['I16','补货建议']];
    if(/^C/.test(id))items=[['C01','服务工单'],['C06','会员触达'],['C10','协作事项']];
    if(/^P/.test(id))items=[['P01','药事任务'],['P04','专业资料'],['P07','服务记录']];
    if(/^O/.test(id))items=[['O01','岗位工作'],['O02','课程与考核']];
    if(/^Y/.test(id)||['H02','H03','W02','W03','U08','U09'].includes(id))return [];
    const chain=[];let page=byId[id],seen=new Set();while(page&&!seen.has(page.screen_id)){seen.add(page.screen_id);chain.push(page.screen_id);page=byId[page.parent];}
    const selected=chain.find(k=>items.some(x=>x[0]===k))||items[0]?.[0];
    return finishNavigation(items.map(([key,label])=>({...entry(key,label,{},key===selected),href:routeTo(key)})));
  }
  function secondaryHtml(id=active.screen_id){const list=secondary(id);if(!list?.length)return '';return `<nav class="section-nav persistent-secondary nav7-secondary" aria-label="当前模块功能">${list.map(x=>`<a class="section-link ${x.active?'selected':''}" href="${esc(x.href||href(x.id))}" ${x.active?'aria-current="page"':''}>${esc(x.label)}</a>`).join('')}</nav>`;}
  function contextualName(id,fallback){
    const p=params();
    if(id==='A02'){const value=p.get('agent');return SenlyProductV3.agents().find(a=>a.id===value)?.name||fallback;}
    if(id==='R02'){const r=SenlyBusinessV2.state().runs[p.get('run')||SenlyBusinessV2.context().runId];return r?.title||fallback;}
    if(id==='I03'){const c=SenlyBusinessV2.state().cases[p.get('case')||SenlyBusinessV2.context().caseId];return c?(c.product+' · '+c.store):fallback;}
    if(id==='W13'){const value=p.get('artifact')||SenlyBusinessV2.context().artifactId;return SenlyBusinessV2.allArtifacts().find(x=>x.id===value)?.title||fallback;}
    if(id==='U09'||id==='G03'){const value=p.get('employee');return SenlyPeopleV4.employees().find(x=>x.id===value)?.name||fallback;}
    return fallback;
  }
  function crumbs(id=active.screen_id){
    if(id==='H01')return [];
    if(id==='U04'&&role()==='employee'){const call=SenlyExperienceV3.ownedRuns().flatMap(r=>r.calls).find(c=>c.id===params().get('call'));return [{id:'H01',label:SenlyExperienceV3.role().name,href:'#H01'},{id:'H02',label:'任务费用明细',href:'#H02?metric=myCost'},{id,label:call?.id||'调用费用明细'}];}
    const home={id:'H01',label:SenlyExperienceV3.role().name,href:'#H01'};
    if(id==='M02')return [home,{id:'M01',label:'模型服务',href:'#M01'},{id,label:'模型登记'}];
    const custom=ownerCall('breadcrumbs',id);
    if(custom!==null)return [home,...custom].filter((x,i,a)=>i===0||x.id!==a[i-1].id||x.href!==a[i-1].href);
    const root=activeNav(id);let result=[];
    if(/^W/.test(id)){
      const base=['W06','W07','W08','W09'].includes(id)?'W06':['W10','W11'].includes(id)?'W10':['W12','W13'].includes(id)?'W12':'W01';
      if(!['W02','W03'].includes(id)&&id!==base)result.push({id:base,label:byId[base].name,href:routeTo(base)});
      result.push({id,label:contextualName(id,byId[id].name)});return [home,...result];
    }
    if(/^R/.test(id)){
      const list=role()==='employee'?'W01':'R01';if(id!==list)result.push({id:list,label:role()==='employee'?'我的任务':'运行记录',href:href(list)});
      if(!['R01','R02','R09'].includes(id))result.push({id:'R02',label:contextualName('R02',role()==='employee'?'任务详情':'运行详情'),href:routeTo('R02')});
      if(['R06','R07'].includes(id))result.push({id:'R05',label:'执行链路',href:routeTo('R05')});
      result.push({id,label:contextualName(id,byId[id].name)});return [home,...result];
    }
    if(['B19','B20','B21','B22','B23','B24'].includes(id)){
      const parent={B20:'B19',B22:'B21',B24:'B23'}[id];return [home,{id:'A01',label:'智能体中心',href:'#A01'},...(parent?[{id:parent,label:byId[parent].name,href:routeTo(parent)}]:[]),{id,label:byId[id].name}];
    }
    const chain=[];let page=byId[id],seen=new Set();while(page&&!seen.has(page.screen_id)&&page.screen_id!=='H01'){seen.add(page.screen_id);chain.unshift({id:page.screen_id,label:contextualName(page.screen_id,page.name),href:routeTo(page.screen_id)});page=byId[page.parent];}
    if(root==='A01'&&chain[0]?.id!=='A01')chain.unshift({id:'A01',label:'智能体中心',href:'#A01'});
    if(root==='H01'&&chain[0]?.id==='R01')chain.shift();
    if(role()==='employee'&&chain[0]?.id==='X01')chain.shift();
    if(chain.length)delete chain[chain.length-1].href;
    return [home,...chain];
  }
  function validReturn(value){const route=parseRoute(value);return route&&discoverable(route.id)&&signature(value)!==signature(location.hash)?value:null;}
  function resolveReturn(value,context=objectContext()){
    const seen=new Set();
    while(value&&!seen.has(value)&&seen.size<8){
      seen.add(value);const route=parseRoute(value);if(!route||!discoverable(route.id))return null;
      const target=objectContext(route.id,route.q,false);
      if(evaluationPages.has(active.screen_id)&&params().has('project')&&route.q.has('project')&&(projectPages.has(route.id)||flowPages.has(route.id)||evaluationPages.has(route.id))&&params().get('project')!==route.q.get('project'))return null;
      if(context&&target?.type===context.type){
        if(context.value!==target.value)return null;
        // An object tab cannot be its own exit. Unwrap the original directory source.
        if(signature(value)===signature(location.hash)||target.depth>=context.depth){value=route.q.get('return');continue;}
      }
      return signature(value)===signature(location.hash)?null:value;
    }
    return null;
  }
  function safeReturn(){return resolveReturn(params().get('return'));}
  function outerReturn(context=objectContext()){return resolveReturn(params().get('return'),context?{...context,depth:0}:null);}
  function returnControls(){
    return [...content.querySelectorAll('.page-head a,.page-head button[data-action="back"],.form-actions a,.form-actions button[data-action="back"],.title-group .back-link')].filter(node=>node.matches('.back-link,[data-action="back"]')||/^返回(?:\s|[^\x00-\x7f]|$)/.test(node.textContent.trim()));
  }
  function isSecondaryPage(id=active.screen_id){
    if(objectContext(id))return false;
    if((['B02','B26'].includes(id)&&params().has('request'))||(id==='J04'&&params().has('experiment')))return false;
    if(secondary(id).some(item=>item.id===id))return true;
    return [...content.querySelectorAll('.dev7-subnav a,.lab-tabs a')].some(anchor=>anchor.getAttribute('href')?.slice(1).split('?')[0]===id);
  }
  function backTarget(id,path=crumbs(id),controls=returnControls()){
    if(id==='H01'||isSecondaryPage(id))return null;
    const context=objectContext(id);
    const roots=groups().flatMap(group=>group[1]).map(item=>item[0]);
    if(roots.includes(id)&&!context)return null;
    const explicit=safeReturn();if(explicit)return explicit;
    const declared=controls.filter(node=>!node.matches('.back-link')&&node.closest('.page-head')).map(node=>resolveReturn(node.getAttribute('href'),context)).find(Boolean);
    if(context){
      if(context.parent){
        if(parseRoute(declared)?.id===context.parent)return declared;
        const q=new URLSearchParams(context.scope),current=params(),origin=outerReturn(context);
        if(context.parent==='D02'){q.delete('document');q.delete('version');}
        if(context.parent==='R05'||context.parent==='R06'){if(current.has('span'))q.set('span',current.get('span'));}
        if(origin)q.set('return',origin);
        const parent=validReturn(hashRoute(context.parent,q));if(parent)return parent;
      }
      if(declared)return declared;
      const list=validReturn(context.list==='H02'?'#H02?metric=myCost':'#'+context.list);if(list)return list;
    }
    if(declared)return declared;
    const previous=path[path.length-2],parent=previous?.href?validReturn(previous.href):null;if(parent)return parent;
    return controls.filter(node=>!node.matches('.back-link')).map(node=>validReturn(node.getAttribute('href'))).find(Boolean)||null;
  }
  function restoreDetailSource(id){
    const context=objectContext(id),q=params();
    if(!context){pendingEntry=null;lastDetail=null;return;}
    if(context.value!==null&&!q.has(context.key))q.set(context.key,context.value);
    if(!q.has('return')){
      const source=pendingEntry&&pendingEntry.role===role()&&pendingEntry.type===context.type&&pendingEntry.value===context.value?pendingEntry.source:lastDetail&&lastDetail.role===role()&&sameObject(lastDetail.context,context)?lastDetail.source:null;
      if(needsSource(source,context)&&resolveReturn(source,context))q.set('return',source);
    }
    pendingEntry=null;const target=hashRoute(id,q);if(location.hash!==target)history.replaceState(null,'',target);
  }
  function scopedCrumbs(path,id){
    const context=objectContext(id),source=outerReturn(context),origin=parseRoute(source);
    if(path.length&&path[path.length-1].id!==id)path=[...path,{id,label:byId[id]?.name||id}];
    return path.map(item=>{
      if(!item.href||!context)return item;
      if(item.id===context.list&&origin?.id===context.list)return {...item,href:source};
      const route=parseRoute(item.href);if(!route)return item;const target=objectContext(route.id,route.q,false);
      if(target?.type===context.type&&context.value!==null){route.q.set(context.key,context.value);for(const key of context.sticky)if(params().has(key)&&!route.q.has(key))route.q.set(key,params().get(key));if(source)route.q.set('return',source);return {...item,href:hashRoute(route.id,route.q)};}
      return item;
    });
  }
  function scopeContentLinks(id){
    const context=objectContext(id),source=outerReturn(context),current=params();
    for(const anchor of content.querySelectorAll('a[href^="#"]:not(.nav7-back)')){
      if(anchor.closest('.nav7-breadcrumb'))continue;
      const route=parseRoute(anchor.getAttribute('href'));if(!route||!discoverable(route.id))continue;
      let target=objectContext(route.id,route.q,false);if(!target)continue;
      if(context?.type===target.type&&!route.q.has(target.key)&&context.value!==null){route.q.set(target.key,context.value);target=objectContext(route.id,route.q,false);}
      if(sameObject(context,target)&&context.type==='run'&&['R06','R07'].includes(route.id)&&current.has('span')&&!route.q.has('span')){route.q.set('span',current.get('span'));target=objectContext(route.id,route.q,false);}
      if(sameObject(context,target)){
        for(const key of context.sticky)if(current.has(key)&&!route.q.has(key))route.q.set(key,current.get(key));
        const origin=target.depth>context.depth?location.hash:target.depth===context.depth&&target.depth>0?safeReturn():source;
        if(origin)route.q.set('return',origin);else route.q.delete('return');
      }else if(target.value!==null&&target.value!==''&&(!context||context.type!==target.type)&&!route.q.has('return')){
        // Project tabs reached from a dependency reader lead back into its parent workspace.
        if(needsSource(location.hash,target)&&!(anchor.closest('.nav7-secondary')&&target.type==='project'&&current.get('project')===target.value))route.q.set('return',location.hash);
      }
      anchor.setAttribute('href',hashRoute(route.id,route.q));
    }
  }
  function afterRender(id=active.screen_id){
    restoreDetailSource(id);
    content.querySelectorAll('.page-breadcrumb,.nav7-back,.persistent-secondary,.section-nav,.studio-tabs').forEach(x=>{
      if(x.matches('.product-tabs')&&x.querySelector('[data-product-action]'))return;
      if(x.matches('.studio-tabs')&&x.querySelector('[data-mcp-tab]')){x.classList.add('nav8-local-tabs');x.setAttribute('aria-label','MCP 能力类型');x.setAttribute('role','tablist');x.querySelectorAll('[data-mcp-tab]').forEach(button=>{button.setAttribute('role','tab');button.setAttribute('aria-selected',String(button.classList.contains('selected')));});return;}
      x.remove();
    });
    const title=content.querySelector('.page-head h1,.home-hero h1,h1');if(!title)return;
    const path=scopedCrumbs(crumbs(id),id),holder=title.closest('.title-group')||title.parentElement,controls=returnControls(),back=backTarget(id,path,controls);
    controls.forEach(node=>node.remove());
    if(path.length){
      holder.classList.add('heading-with-path');const nav=document.createElement('nav');nav.className='page-breadcrumb nav7-breadcrumb';nav.setAttribute('aria-label','页面层级');nav.innerHTML=path.map((x,i)=>i===path.length-1?`<span aria-current="page">${esc(x.label)}</span>`:`<a href="${esc(x.href||routeTo(x.id))}">${esc(x.label)}</a>`).join('<span class="nav7-separator" aria-hidden="true">/</span>');title.after(nav);
      if(back){const button=document.createElement('a');button.className='nav7-back';button.dataset.navBack='detail';button.href=back;button.setAttribute('aria-label','返回上一级或来源列表');button.innerHTML=icon('arrow-up')+'<span>返回</span>';holder.insertBefore(button,title);}
    }
    const menu=secondaryHtml(id),heading=content.querySelector('.page-head,.home-hero,.personal-welcome,.login-card,.system-state');
    if(menu){if(heading)heading.insertAdjacentHTML('afterend',menu);else content.insertAdjacentHTML('afterbegin',menu);}
    scopeContentLinks(id);const context=objectContext(id);lastDetail=context?{role:role(),context,source:safeReturn()}:null;
    content.dataset.navRoot=activeNav(id);document.title='Senly · '+title.textContent.trim();
  }
  function setup(){
    SenlyExperienceV3.groups=groups;SenlyExperienceV3.activeNav=()=>activeNav();SenlyExperienceV3.discoverable=discoverable;
    SenlyExperienceV3.secondary=()=>secondary().map(x=>[x.id,x.label]);SenlyExperienceV3.secondaryHtml=()=>secondaryHtml();
    if(!SenlyExperienceV3.switchRoleV7){
      const switchRole=SenlyExperienceV3.switchRole.bind(SenlyExperienceV3);
      SenlyExperienceV3.switchRole=function(value){
        if(!this.roles[value])return;
        if(value!==role()&&active.screen_id!=='H01'&&workspaceSection(active.screen_id,role())&&!workspaceSection(active.screen_id,value)){history.replaceState(null,'','#H01');active=byId.H01;}
        if(value!==role()&&/^Y1[6-9]$/.test(active.screen_id)){
          SenlyHeyV3.dispose({endSession:true});
          history.replaceState(null,'','#Y01');active=byId.Y01;
        }
        switchRole(value);
      };
      SenlyExperienceV3.switchRoleV7=true;
    }
    if(!bound){document.addEventListener('click',event=>{const button=event.target.closest('[data-product-action="open-agent"],[data-product-action="open-skill"]');if(button)pendingEntry={type:button.dataset.productAction==='open-agent'?'agent':'skill',value:button.dataset.id,source:location.hash,role:role()};},true);bound=true;}
    const names={D01:'开发项目',F01:'工作流资产',R01:'运行记录',J01:'测试与评估',B01:'需求管理',W01:'我的任务'};
    for(const [id,name]of Object.entries(names))if(byId[id])byId[id].name=name;
  }
  return {setup,groups,label,activeNav,discoverable,secondary,secondaryHtml,breadcrumbs:crumbs,routeTo,afterRender,safeReturn,isSecondaryPage,backTarget,workspaceTabs,workspaceSection,objectContext};
})();
