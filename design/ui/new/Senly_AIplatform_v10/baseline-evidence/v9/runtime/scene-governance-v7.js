'use strict';

// Construction scenes and employee requests have separate identities. Original
// source snapshots remain authoritative; new governance records are appended.
const SenlySceneGovernanceV7=(()=>{
  const PAGES=new Set([...Array.from({length:16},(_,i)=>'B'+String(i+3).padStart(2,'0')),'B25','B28']);
  const SCENES=[
    {id:'SCENE-REPORT',name:'门店经营日报',project:'daily-report'},
    {id:'SCENE-INVENTORY',name:'库存异常助手',project:'inventory'},
    {id:'SCENE-PHARMACY',name:'药师资料助手',project:'pharmacy'},
    {id:'SCENE-MEMBER',name:'会员服务助手',project:'member-service'},
    {id:'SCENE-SUPPLIER',name:'供应商资质核查',project:'supplier-check'}
  ];
  const REVIEW_PAGES=new Set(['B05','B07','B08','B09','B10','B13','B14','B17','B18']);
  const REQUIRED_SCENE=new Set(['B03','B05','B07','B08','B09','B10','B12','B18']);
  const NAMES={B03:'场景详情',B04:'场景证据',B05:'场景评分',B06:'建设计划',B07:'用例诊断',B08:'责任与资源',B09:'就绪评审',B10:'复审与退出',B11:'独立验收',B12:'登记验收任务集',B13:'验收记录',B14:'运营移交',B15:'业务价值',B16:'业务结果与证据',B17:'价值核验',B18:'跨域扩展评审',B25:'逐项验收',B28:'场景建设'};
  const E=v=>esc(v),copy=v=>structuredClone(v),q=()=>new URLSearchParams(location.hash.split('?')[1]||'');
  const isManager=()=>SenlyBusinessV2.context().workbench==='governance';
  const actor=()=>SenlyBusinessV2.actor();
  const freeze=value=>{if(value&&typeof value==='object'&&!Object.isFrozen(value)){Object.values(value).forEach(freeze);Object.freeze(value);}return value;};
  const key=text=>{let n=2166136261;for(const c of String(text)){n^=c.charCodeAt(0);n=Math.imul(n,16777619);}return (n>>>0).toString(16).toUpperCase().padStart(8,'0');};
  const href=(id,values={})=>{const p=new URLSearchParams();Object.entries(values).forEach(([k,v])=>{if(v!==null&&v!==undefined&&v!=='')p.set(k,String(v));});const search=p.toString();return '#'+id+(search?'?'+search:'');};
  const a=(id,label,values={},cls='button')=>`<a class="${cls}" href="${E(href(id,values))}">${E(label)}</a>`;
  const button=(label,action,value='',primary=false)=>`<button type="button" class="button${primary?' primary':''}" data-scene7-action="${E(action)}" data-value="${E(value)}">${E(label)}</button>`;
  const money=value=>'¥'+Number(value||0).toLocaleString('zh-CN');
  const table=(headers,rows)=>`<div class="table-wrap"><table><thead><tr>${headers.map(h=>`<th scope="col">${E(h)}</th>`).join('')}</tr></thead><tbody>${rows.length?rows.map(row=>'<tr>'+row.map(cell=>`<td>${cell}</td>`).join('')+'</tr>').join(''):`<tr><td colspan="${headers.length}" class="work7-empty">当前范围没有记录</td></tr>`}</tbody></table></div>`;
  const wrap=body=>'<div data-scene-v7>'+body+'</div>';
  const when=value=>value?String(value).replace('T',' ').replace(/\.\d+Z$/,' UTC'):'未登记';
  const validDate=value=>/^\d{4}-\d{2}-\d{2}$/.test(value||'')&&Number.isFinite(Date.parse(value+'T00:00:00Z'))&&new Date(value+'T00:00:00Z').toISOString().slice(0,10)===value;
  let installed=false;
  const state=()=>saved.sceneGovernanceV7??={schema:1,sequence:0,evidence:[],reviews:[],acceptances:[],annotations:[]};
  const next=prefix=>prefix+'-'+String(++state().sequence).padStart(5,'0');
  const scenes=()=>SCENES.flatMap(spec=>{const source=SenlyScenarioV4.state().scenes.find(s=>s.name===spec.name);return source?[{...copy(source),...spec}]:[];});
  const findScene=id=>scenes().find(s=>s.id===id)||null;
  const selectedScene=()=>q().has('scene')?findScene(q().get('scene')):null;
  function requireManager(){if(!isManager())throw new Error('当前角色不能维护场景建设记录。');}
  function requireScene(id){const scene=findScene(id);if(!scene)throw new Error('场景编号无效，请从场景建设目录选择。');return scene;}
  const contextValues=(scene=selectedScene(),extra={})=>({...scene?{scene:scene.id}:{},...extra});
  function go(id,values={}){const dest=href(id,values);dialog.close();if(location.hash===dest)render();else location.hash=dest;}
  function unavailable(title,detail){return wrap(head(title,a('B28','返回场景建设'))+panel('记录不可用','<p>'+E(detail)+'</p>'));}
  function context(scene,scope='场景建设'){
    if(!scene)return `<div class="work7-scope panel panel-pad"><div><span class="eyebrow">${E(scope)}</span><strong>全部建设场景</strong><p>场景建设记录与员工提交的需求分别管理。</p></div>${a('B28','选择场景')}</div>`;
    return `<section class="panel panel-pad work7-scope"><div><span class="eyebrow">${E(scene.id)} · ${E(scope)}</span><h2>${E(scene.name)}</h2><p>${E(scene.system)} · ${E(scene.scope)} · ${E(scene.owner)} · ${E(scene.version)}</p></div><label class="field">切换场景<select data-scene7-select>${scenes().map(s=>`<option value="${s.id}"${s.id===scene.id?' selected':''}>${E(s.name)}</option>`).join('')}</select></label></section>`;
  }
  function chooseScene(id){return wrap(head('选择建设场景',a('B28','全部场景'))+panel('请选择要核查的场景',table(['场景','责任人','发布版本','操作'],scenes().map(s=>[E(s.name),E(s.owner),E(s.version),a(id,'打开'+NAMES[id],{scene:s.id},'text-button')]))));}
  function paged(headers,records,base={}){
    const p=q(),query=(p.get('query')||'').trim(),filtered=records.filter(row=>row.join(' ').replace(/<[^>]+>/g,'').toLowerCase().includes(query.toLowerCase()));
    const pages=Math.max(1,Math.ceil(filtered.length/12)),page=Math.max(1,Math.min(pages,Number(p.get('page'))||1));
    return `<form data-scene7-form="search" class="work7-filters"><label class="search-field"><input type="search" name="query" value="${E(query)}" placeholder="搜索当前范围" aria-label="搜索当前场景记录"></label><button class="button" type="submit">查询</button>${a(active.screen_id,'重置',base,'text-button')}<span>${filtered.length} 条记录</span></form>${table(headers,filtered.slice((page-1)*12,page*12))}<div class="table-footer"><span>第 ${page} / ${pages} 页</span><div>${page>1?a(active.screen_id,'上一页',{...Object.fromEntries(p),page:page-1}):''}${page<pages?a(active.screen_id,'下一页',{...Object.fromEntries(p),page:page+1}):''}</div></div>`;
  }
  function metric(label,value,id,values,note){return `<a class="metric work7-metric" href="${E(href(id,values))}"><div class="metric-label">${E(label)}<span aria-hidden="true">↗</span></div><div class="metric-number">${E(value)}</div><small>${E(note)}</small></a>`;}
  const sourceEvidenceMap={
    '经营日报流程访谈':'SCENE-REPORT','门店人工统计耗时':'SCENE-REPORT','日报接收与采用记录':'SCENE-REPORT',
    '包装整数变化对审批的影响':'SCENE-INVENTORY','短少签收双边凭据':'SCENE-INVENTORY',
    '渠道延迟回执与重复发送风险':'SCENE-MEMBER','供应商续期签章缺失':'SCENE-SUPPLIER'
  };
  function evidenceRecords(){return [...(DEMO.datasets.evidence?.rows||[]).map(row=>({id:'EVI-SOURCE-'+key(row.slice(0,3).join('|')),title:row[0],source:row[1],version:row[2],checkedAt:row[3],status:row[4],sceneId:sourceEvidenceMap[row[0]]||null,locator:row[1],note:'原证据目录登记',origin:'既有证据目录'})),...state().evidence];}
  function evidenceFor(scene){return evidenceRecords().filter(e=>!scene||e.sceneId===scene.id);}
  function acceptanceScene(title){
    if(['经营日报 v2.4','门店经营助手 · 固定断言集'].includes(title))return 'SCENE-REPORT';
    if(['库存建议 v1.8','库存异常 v1.8.2'].includes(title))return 'SCENE-INVENTORY';
    if(['会员答复验收','会员回复 v1.6.3'].includes(title))return 'SCENE-MEMBER';
    if(title==='供应商资质 v1.3.0')return 'SCENE-SUPPLIER';
    return null;
  }
  function acceptances(){
    const records=(DEMO.datasets.acceptance?.rows||[]).map(row=>({id:'ACC-SOURCE-'+key(row.slice(0,2).join('|')),title:row[0],scope:row[1],owner:row[2],sampleCount:Number(row[3]),status:row[4],sceneId:acceptanceScene(row[0]),origin:'既有验收目录',sourceVersion:row[0],environment:'以原验收材料为准',criteria:'按原验收任务集核查',source:row[0],legacy:true}));
    const cfg=STUDIO_CONFIG.B25;
    records.push({id:'ACCEPT-20261108-v1',title:'门店经营助手 · 固定断言集',scope:cfg.fields.证据要求,owner:cfg.fields.责任人,sampleCount:Number(cfg.fields.原始断言总数),status:cfg.rows.some(r=>r[5]!=='通过')?'存在待执行断言':'原断言已通过',sceneId:'SCENE-REPORT',origin:'既有逐项验收工作台',sourceVersion:cfg.fields.固定样本集,environment:'以原验收材料为准',criteria:cfg.fields.证据要求,source:cfg.fields.固定样本集,legacy:true,assertions:copy(cfg.rows)});
    return [...records,...state().acceptances];
  }
  function selectedAcceptance(){const id=q().get('acceptance');return id?acceptances().find(r=>r.id===id)||null:null;}
  const relatedAcceptances=scene=>acceptances().filter(r=>!scene||r.sceneId===scene.id);
  function directory(){
    const stage=q().get('stage')||'all',all=scenes(),list=all.filter(s=>stage==='all'||s.status===stage),evidence=evidenceRecords(),records=acceptances();
    return wrap(head('场景建设',a('B04','全部证据资料')+a('B11','独立验收'))+`<div class="metric-grid">${metric('建设场景',all.length,'B28',{},'原业务场景登记')}${metric('运营中',all.filter(s=>s.status==='运营中').length,'B28',{stage:'运营中'},'按原场景状态')}${metric('证据资料',evidence.length,'B04',{},'来源与版本分别保留')}${metric('独立验收记录',records.length,'B11',{},'原目录与固定断言集')}</div>`+panel('场景目录',paged(['场景 / 编号','业务系统与范围','责任人','版本 / 就绪评分','当前状态','操作'],list.map(s=>[a('B03',s.name,{scene:s.id},'text-button')+`<small>${s.id}</small>`,E(s.system)+`<small>${E(s.scope)}</small>`,E(s.owner),E(s.version)+`<small>${s.score} / 100</small>`,pill(s.status),a('B03','查看建设记录',{scene:s.id},'text-button')]),{stage}))+panel('记录范围','<p>场景目录保留业务入口、批准范围、版本、证据、独立验收与价值核验。员工提交的需求在“需求管理”中跟踪。</p>'));
  }
  function sceneDetail(scene){
    const project=SenlyDevV4.projects().find(p=>p.id===scene.project),related=relatedAcceptances(scene);
    return wrap(head(scene.name,a('B28','返回场景目录'))+context(scene)+`<div class="metric-grid">${metric('原就绪评分',scene.score+' / 100','B05',{scene:scene.id},'原登记评分，评审记录独立追加')}${metric('当前发布版本',scene.version,'B08',{scene:scene.id},'范围与责任')}${metric('月度预算',money(scene.budget),'B08',{scene:scene.id},'原场景预算口径')}${metric('关联验收记录',related.length,'B11',{scene:scene.id},'仅明确绑定的任务集')}</div>`+`<div class="grid-two">${panel('业务目标与接入',`<p>${E(scene.objective)}</p>${facts({场景:scene.id,业务入口:scene.system,责任人:scene.owner,批准范围:scene.scope,原证据引用:scene.evidence,原状态:scene.status})}<div class="form-actions">${a(scene.route,'查看业务工作区',{},'button primary')}${project?a('D04','查看项目发布检查',{project:project.id}):''}</div>`)}${panel('原验收条件与未完成项',table(['核查条件','已登记结果','待处理事项'],scene.criteria.map(row=>row.map(E))))}</div>`+panel('固定依赖',table(['依赖记录','来源'],scene.dependencies.map(d=>[E(d),'原场景登记'])))+panel('建设操作',`<div class="form-actions">${['B04','B05','B07','B08','B09','B10','B18'].map(id=>a(id,NAMES[id],{scene:scene.id})).join('')}</div>`)+historyPanel(scene.id));
  }
  function evidencePage(scene){const records=evidenceFor(scene);return wrap(head('场景证据',button('登记证据','evidence-new',scene?.id||'',true))+context(scene,'证据范围')+panel('来源、核查状态与关联场景',paged(['证据','来源与版本','关联场景','核查日期','状态','操作'],records.map(r=>[button(r.title,'evidence-detail',r.id),E(r.source)+`<small>${E(r.version)}</small>`,E(findScene(r.sceneId)?.name||'尚未关联建设场景'),E(r.checkedAt),pill(r.status),button('查看来源','evidence-detail',r.id)]),contextValues(scene)))+`<p class="caption">未明确关联的既有资料保留在全部证据目录，不自动归入某个建设场景。</p>`);}
  function roadmap(scene){const list=scene?[scene]:scenes();return wrap(head('建设计划',a('B28','场景目录'))+context(scene)+panel('阶段与下一步核查',table(['建设场景','原状态 / 版本','依赖与范围','核查事项','责任人','操作'],list.map(s=>[a('B03',s.name,{scene:s.id},'text-button'),pill(s.status)+`<small>${E(s.version)}</small>`,E(s.dependencies.join('；'))+`<small>${E(s.scope)}</small>`,E(s.criteria.map(c=>c[2]).join('；')),E(s.owner),a('B09','就绪评审',{scene:s.id},'text-button')+a('B08','责任与资源',{scene:s.id},'text-button')]))));}
  function acceptanceList(scene,choose=false){const list=relatedAcceptances(scene),newAction=scene?a('B12','登记验收任务集',{scene:scene.id},'button primary'):a('B28','选择场景后登记');return wrap(head(choose?'选择独立验收记录':'独立验收',newAction)+context(scene,'验收范围')+panel('独立验收目录',paged(['验收记录 / 编号','批准范围','关联场景','负责人','固定任务数','原状态','操作'],list.map(r=>[a('B13',r.title,{...r.sceneId?{scene:r.sceneId}:{},acceptance:r.id},'text-button')+`<small>${r.id}</small>`,E(r.scope),E(findScene(r.sceneId)?.name||'尚未关联建设场景'),E(r.owner),String(r.sampleCount),pill(r.status),a(r.assertions?'B25':'B13',r.assertions?'逐项查看':'查看记录',{...r.sceneId?{scene:r.sceneId}:{},acceptance:r.id},'text-button')]),contextValues(scene))));}
  function sourceAcceptance(record,scene){return panel('原验收登记',facts({验收编号:record.id,项目名称:record.title,任务集来源:record.source,材料版本:record.sourceVersion,批准范围:record.scope,负责人:record.owner,固定任务数:record.sampleCount,原登记状态:record.status,目标环境:record.environment})+`<p>${E(record.criteria)}</p>${scene?'<p class="caption">该任务集的批准范围和任务数按原登记显示。</p>':''}`);}
  function acceptanceDetail(record,scene,id){
    const actions=a('B11','返回验收目录',contextValues(scene))+a('B14','运营移交',{...contextValues(scene),acceptance:record.id})+(record.assertions?a('B25','逐项验收',{...contextValues(scene),acceptance:record.id}):'');
    return wrap(head(id==='B14'?'运营移交记录':'验收记录',actions)+context(scene,'独立验收')+sourceAcceptance(record,scene)+(scene?panel('建设场景核查条件',table(['条件','场景登记结果','未完成项'],scene.criteria.map(row=>row.map(E)))):'')+reviewPanel(id,scene,record)+historyPanel(scene?.id||null,id,record.id)+(record.assertions?annotationHistory(record.id):''));
  }
  const FIELD_SCHEMAS={
    B05:[['业务价值（0–30）','valueScore','number',30],['数据条件（0–30）','dataScore','number',30],['使用频率（0–20）','frequencyScore','number',20],['交付条件（0–20）','deliveryScore','number',20]],
    B07:[['任务目标','goal','textarea'],['输入与来源','inputs','textarea'],['输出与接收岗位','outputs','textarea'],['完成条件与例外','conditions','textarea']],
    B08:[['业务负责人','owner','text'],['开发与维护岗位','maintenance','text'],['接收范围','scope','text'],['月度预算（元）','budget','number'],['预算与投入依据','budgetEvidence','textarea']],
    B09:[['评审决定','decision',['通过','补充材料','暂缓']],['适用范围与版本','scope','text'],['有效期','effectiveUntil','date']],
    B10:[['申请范围','scope','text'],['未完成事项与接收人','handover','textarea'],['计划生效日期','effectiveAt','date']],
    B13:[['复核结论','decision',['通过复核','补充执行证据','暂缓确认']],['结果与差异说明','result','textarea']],
    B14:[['接收团队与人员','receiver','text'],['资料包与版本','package','text'],['独立操作及未完成项','independent','textarea'],['支持期限','supportUntil','date']],
    B17:[['核验周期','period','text'],['基线与对照依据','baseline','textarea'],['完整费用依据','cost','textarea'],['财务核验结论','decision',['确认','补充凭证','不予确认']]],
    B18:[['新增业务范围','newScope','text'],['与原业务的差异','differences','textarea'],['新增测试与接收岗位','tests','textarea'],['计划预算（元）','budget','number']]
  };
  function field(label,name,type,value='',max){
    if(Array.isArray(type))return `<label class="field">${E(label)}<select name="${name}" required>${type.map(v=>`<option${v===value?' selected':''}>${E(v)}</option>`).join('')}</select></label>`;
    if(type==='textarea')return `<label class="field">${E(label)}<textarea name="${name}" rows="3" required>${E(value)}</textarea></label>`;
    return `<label class="field">${E(label)}<input name="${name}" type="${type}" value="${E(value)}" required${type==='number'?' min="0" step="1"'+(max?' max="'+max+'"':''):''}></label>`;
  }
  function reviewPanel(id,scene,record){
    const previous=state().reviews.filter(r=>r.page===id&&r.sceneId===(scene?.id||null)&&r.acceptanceId===(record?.id||null)).at(-1),defaults=previous?.fields||{};
    if(!previous&&scene){if(id==='B07')Object.assign(defaults,{goal:scene.objective});if(id==='B08')Object.assign(defaults,{owner:scene.owner,scope:scene.scope,budget:scene.budget});if(id==='B09')Object.assign(defaults,{scope:scene.scope+' / '+scene.version});if(id==='B10')Object.assign(defaults,{scope:scene.scope});}
    const scope=record?'验收 '+record.id:scene?scene.id:'全组合价值核验';
    return panel('登记'+NAMES[id],`<form data-scene7-form="review" data-page="${id}" data-scene="${E(scene?.id||'')}" data-acceptance="${E(record?.id||'')}"><p class="caption">${E(scope)} · 每次登记保留原资料版本与处理依据</p><div class="form-grid">${FIELD_SCHEMAS[id].map(([label,name,type,max])=>field(label,name,type,defaults[name]??'',max)).join('')}</div>${field('证据编号或资料位置','evidence','text',defaults.evidence||scene?.evidence||record?.source||'')}${field('处理依据与后续事项','reason','textarea',defaults.reason||'')}<label class="review-checks"><input type="checkbox" name="verified" required> 已核对当前对象、范围、材料版本与本次结论</label><div class="form-actions"><button type="submit" class="button primary">${id==='B10'?'登记退出申请':id==='B18'?'登记扩展评审申请':'保存核查记录'}</button>${a(record?'B13':scene?'B03':'B15','返回记录',contextValues(scene,record?{acceptance:record.id}:{}))}</div><p data-scene7-error role="alert"></p></form>`);
  }
  function reviewPage(id,scene){return wrap(head(NAMES[id],a(scene?'B03':'B15',scene?'返回场景':'返回业务价值',contextValues(scene)))+context(scene,id==='B17'?'全组合价值核验':'建设评审')+(id==='B17'?panel('原核验资料',facts(copy(PAGE_DATA.B17.fields))):panel('原场景范围',facts({业务目标:scene.objective,批准范围:scene.scope,当前发布版本:scene.version,原就绪评分:scene.score,原预算:money(scene.budget),证据引用:scene.evidence})))+reviewPanel(id,scene)+historyPanel(scene?.id||null,id));}
  function acceptanceForm(scene){return wrap(head('登记验收任务集',a('B11','返回验收目录',{scene:scene.id}))+context(scene)+panel('任务集范围',`<form data-scene7-form="acceptance" data-scene="${scene.id}"><div class="form-grid">${field('验收名称','title','text')}${field('批准范围','scope','text',scene.scope)}${field('负责人','owner','text',scene.owner)}${field('配置版本','sourceVersion','text',scene.version)}${field('固定样本数','sampleCount','number')}${field('目标环境','environment',['验收环境','测试环境','生产环境'])}</div>${field('原样本集位置与用途授权','source','textarea')}${field('预期结果、正常与异常条件','criteria','textarea')}<label class="review-checks"><input type="checkbox" name="verified" required> 已核对任务集来源、批准范围和样本数</label><div class="form-actions"><button type="submit" class="button primary">保存待执行任务集</button></div><p data-scene7-error role="alert"></p></form>`));}
  function assertionsPage(record,scene){
    const all=record.assertions||[],status=q().get('status')||'all',list=all.filter(row=>status==='all'||row[5]===status),passed=all.filter(r=>r[5]==='通过').length;
    return wrap(head('逐项验收',a('B13','返回原验收记录',{...contextValues(scene),acceptance:record.id})+button('导出验收快照','export-acceptance',record.id))+context(scene,'固定断言集')+sourceAcceptance(record,scene)+`<div class="metric-grid">${metric('原始断言',all.length,'B25',{...contextValues(scene),acceptance:record.id},'固定原始分母')}${metric('原结果通过',passed,'B25',{...contextValues(scene),acceptance:record.id,status:'通过'},'保留原执行状态')}${metric('原结果待执行',all.filter(r=>r[5]==='待执行').length,'B25',{...contextValues(scene),acceptance:record.id,status:'待执行'},'不推断未执行结果')}${metric('核查记录',state().annotations.filter(a=>a.acceptanceId===record.id).length,'B13',{...contextValues(scene),acceptance:record.id},'逐条追加核查意见')}</div>`+panel('断言、原证据与核查备注',all.length?paged(['断言','预期','实际','原证据','责任人','原执行状态','核查'],list.map(row=>[E(row[0]),E(row[1]),E(row[2]),E(row[3]),E(row[4]),pill(row[5]),button('核查备注','assertion-note',record.id+'|'+row[0])]),{...contextValues(scene),acceptance:record.id}):'<p>该任务集尚未关联逐条执行证据，请在原验收记录中补充来源后复核。</p>')+annotationHistory(record.id));
  }
  const selectCohort=(record,key)=>key==='eligible'?record.eligible:key==='ai'?record.eligible&&record.ai:key==='adopted'?record.eligible&&record.ai&&record.adopted:key==='completed'?record.eligible&&record.completed:key==='quality'?record.eligible&&record.completed&&record.qualityAccepted:false;
  function portfolioPage(scene,listPage=false){
    const all=SenlyBusinessV2.state().cohort,summary=SenlyDomain.cohortSummary(all),metricKey=q().get('metric')||'eligible',metricNames={eligible:'适用业务任务',ai:'AI 参与任务',adopted:'已采用任务',completed:'业务完成任务',quality:'业务认可完成'};
    if(!Object.hasOwn(metricNames,metricKey))return unavailable('业务统计范围不可用','请选择已登记的业务统计范围。');
    const list=all.filter(r=>selectCohort(r,metricKey)),values=contextValues(scene,{scope:'portfolio'});
    const scope=panel('统计范围',`<p><strong>全组合 · 广东 128 家门店 · 2026-11-01 至 2026-11-07</strong></p><p>来源为同一批周期业务台账。${scene?'当前保留 '+E(scene.name)+' 的返回路径；该台账尚未建立场景分摊关系，以下数值仍为全组合统计。':'失败、取消与人工处理保留在适用任务分母中。'}</p>`);
    return wrap(head(listPage?metricNames[metricKey]+' · 明细':'业务价值',a(listPage?'B15':'B28',listPage?'返回业务价值':'场景建设',values))+scope+`<div class="metric-grid">${metric('业务认可完成率',(summary.northStar*100).toFixed(1)+'%','B16',{...values,metric:'quality'},summary.quality+' / '+summary.eligible+' 项适用任务')}${metric('AI 采用率',(summary.adoption*100).toFixed(1)+'%','B16',{...values,metric:'adopted'},summary.adopted+' / '+summary.ai+' 项 AI 任务')}${metric('业务完成',summary.completed,'B16',{...values,metric:'completed'},'适用业务中已完成的任务')}${metric('完整分母',summary.eligible,'B16',{...values,metric:'eligible'},'同期适用业务任务')}</div>`+(listPage?panel('原业务台账 · '+metricNames[metricKey],paged(['业务编号','范围 / 周期','AI参与','采用','业务完成','业务认可','状态','证据'],list.map(r=>[E(r.id),E(r.scope)+`<small>${E(r.period)}</small>`,r.ai?'是':'否',r.adopted?'是':'否',r.completed?'是':'否',r.qualityAccepted?'是':'否',pill(r.status),button('查看原记录','cohort-detail',r.id)]),{...values,metric:metricKey})):panel('同一批业务任务',table(['阶段','任务数','明细'],[['适用业务任务',summary.eligible,'eligible'],['AI 参与',summary.ai,'ai'],['已采用',summary.adopted,'adopted'],['业务完成',summary.completed,'completed'],['业务认可完成',summary.quality,'quality']].map(([name,count,k])=>[E(name),String(count),a('B16','查看明细',{...values,metric:k},'text-button')]))+`<div class="form-actions">${a('B17','价值核验',values)}${a('U01','费用与回执')}</div>`)));
  }
  function historyPanel(sceneId,page=null,acceptanceId=null){const records=state().reviews.filter(r=>r.sceneId===sceneId&&(!page||r.page===page)&&(!acceptanceId||r.acceptanceId===acceptanceId));return panel('建设处理记录',records.length?table(['记录 / 时间','处理内容','对象与版本','登记人','依据'],records.slice().reverse().map(r=>[E(r.id)+`<small>${E(when(r.at))}</small>`,E(NAMES[r.page])+`<small>${E(r.fields.decision||'已登记')}</small>`,E(r.acceptanceId||r.sceneId||'全组合')+`<small>${E(r.sourceVersion)}</small>`,E(r.actor),E(r.fields.reason)])):'<p>当前对象尚无新增处理记录。原发布、验收与业务结果按来源展示。</p>');}
  function annotationHistory(id){const records=state().annotations.filter(r=>r.acceptanceId===id);return panel('逐条核查记录',records.length?table(['断言','核查结论','依据','核查人','时间'],records.map(r=>[E(r.assertionId),E(r.status),E(r.note),E(r.actor),E(when(r.at))])):'<p>尚未追加逐条核查意见。</p>');}
  function addEvidence(fields){
    requireManager();const scene=requireScene(fields.sceneId);
    for(const name of ['title','source','version','locator','note'])if(!String(fields[name]||'').trim())throw new Error('请完整填写证据名称、来源、版本、位置和核查依据。');
    if(!validDate(fields.checkedAt)||!['待核查','已核查','待补材料'].includes(fields.status))throw new Error('请核对日期与证据状态。');
    const record=freeze({id:next('EVI-NEW'),sceneId:scene.id,title:String(fields.title).trim(),source:String(fields.source).trim(),version:String(fields.version).trim(),locator:String(fields.locator).trim(),note:String(fields.note).trim(),checkedAt:fields.checkedAt,status:fields.status,origin:'场景证据登记',actor:actor(),at:new Date().toISOString()});state().evidence.push(record);persist();return copy(record);
  }
  function saveReview(page,sceneId,acceptanceId,fields){
    requireManager();if(!REVIEW_PAGES.has(page))throw new Error('该页面不支持登记核查记录。');
    const scene=sceneId?requireScene(sceneId):null,record=acceptanceId?acceptances().find(r=>r.id===acceptanceId):null;
    if(REQUIRED_SCENE.has(page)&&!scene)throw new Error('请先选择场景。');
    if(['B13','B14'].includes(page)&&(!record||(scene&&record.sceneId!==scene.id)))throw new Error('验收记录与当前场景不匹配。');
    if(!fields.verified)throw new Error('请确认本次对象、范围、版本与结论。');
    for(const [,name,type,max] of FIELD_SCHEMAS[page]){
      const value=String(fields[name]??'').trim();if(!value)throw new Error('请完整填写本次核查项目。');
      if(Array.isArray(type)&&!type.includes(value))throw new Error('处理结论不在可选范围。');
      if(type==='date'&&!validDate(value))throw new Error('请填写有效日历日期。');
      if(type==='number'&&(!Number.isFinite(Number(value))||Number(value)<0||max&&Number(value)>max))throw new Error('评分或预算超出有效范围。');
    }
    for(const name of ['evidence','reason'])if(!String(fields[name]||'').trim())throw new Error('请填写证据位置和处理依据。');
    const recordFields=Object.fromEntries([...FIELD_SCHEMAS[page].map(([,name])=>name),'evidence','reason'].map(name=>[name,String(fields[name]).trim()]));
    const log=freeze({id:next('SCENE-REVIEW'),page,sceneId:scene?.id||null,acceptanceId:record?.id||null,scope:record?.scope||scene?.scope||'广东 128 家门店 · 全组合',sourceVersion:record?.sourceVersion||scene?.version||'VALUE-202611-v1',sceneSnapshot:scene?copy(scene):null,acceptanceSnapshot:record?copy(record):null,fields:recordFields,actor:actor(),at:new Date().toISOString()});state().reviews.push(log);persist();return copy(log);
  }
  function createAcceptance(sceneId,fields){
    requireManager();const scene=requireScene(sceneId);
    for(const name of ['title','scope','owner','sourceVersion','source','criteria'])if(!String(fields[name]||'').trim())throw new Error('请完整填写验收名称、批准范围、版本与来源。');
    const count=Number(fields.sampleCount);if(!Number.isInteger(count)||count<1||count>10000)throw new Error('固定样本数须为1至10000的整数。');
    if(!['验收环境','测试环境','生产环境'].includes(fields.environment)||!fields.verified)throw new Error('请确认环境、批准范围与样本来源。');
    const record=freeze({id:next('ACC-NEW'),sceneId:scene.id,title:String(fields.title).trim(),scope:String(fields.scope).trim(),owner:String(fields.owner).trim(),sourceVersion:String(fields.sourceVersion).trim(),source:String(fields.source).trim(),criteria:String(fields.criteria).trim(),sampleCount:count,environment:fields.environment,status:'待执行',origin:'场景验收任务集登记',createdAt:new Date().toISOString(),actor:actor(),legacy:false});state().acceptances.push(record);persist();return copy(record);
  }
  function addAnnotation(acceptanceId,assertionId,fields){requireManager();const record=acceptances().find(r=>r.id===acceptanceId),row=record?.assertions?.find(r=>r[0]===assertionId);if(!row)throw new Error('该断言不属于当前验收任务集。');if(!['待复核','已核查','需补证据'].includes(fields.status)||!String(fields.note||'').trim())throw new Error('请填写核查结论与依据。');const item=freeze({id:next('ASSERT-REVIEW'),acceptanceId,assertionId,original:copy(row),status:fields.status,note:String(fields.note).trim(),actor:actor(),at:new Date().toISOString()});state().annotations.push(item);persist();return copy(item);}
  function renderPage(id){
    if(!PAGES.has(id))return null;if(!isManager())return unavailable('场景建设仅管理岗位可查看','请返回当前角色的工作台。');
    const scene=selectedScene();if(q().has('scene')&&!scene)return unavailable('建设场景不可用','链接中的场景编号不存在，未打开其他场景。');
    if(REQUIRED_SCENE.has(id)&&!scene)return chooseScene(id);
    if(id==='B28')return directory();if(id==='B03')return sceneDetail(scene);if(id==='B04')return evidencePage(scene);if(id==='B06')return roadmap(scene);if(id==='B11')return acceptanceList(scene);if(id==='B12')return acceptanceForm(scene);
    if(['B13','B14','B25'].includes(id)){
      const record=selectedAcceptance();if(q().has('acceptance')&&(!record||scene&&record.sceneId!==scene.id))return unavailable('独立验收记录不可用','验收编号不存在或不属于当前场景。');
      if(!record)return acceptanceList(scene,true);const ownerScene=scene||findScene(record.sceneId);
      if(!q().has('scene')&&ownerScene)history.replaceState(null,'',href(id,{...Object.fromEntries(q()),scene:ownerScene.id}));
      return id==='B25'?assertionsPage(record,ownerScene):acceptanceDetail(record,ownerScene,id);
    }
    if(['B15','B16'].includes(id))return portfolioPage(scene,id==='B16');if(REVIEW_PAGES.has(id))return reviewPage(id,scene);return null;
  }
  function navigation(id){if(!PAGES.has(id))return null;if(!isManager())return[];const scene=id==='B28'?null:selectedScene();const list=scene?[['B03','场景概览'],['B04','证据资料'],['B05','建设评审'],['B06','建设计划'],['B08','责任与资源'],['B11','独立验收'],['B15','业务价值']]:[['B28','场景目录'],['B04','证据资料'],['B06','建设计划'],['B11','独立验收'],['B15','业务价值']];const selected=['B07','B09','B10','B18'].includes(id)?'B05':['B12','B13','B14','B25'].includes(id)?'B11':['B16','B17'].includes(id)?'B15':id;return list.map(([page,label])=>({id:page,label,href:href(page,contextValues(scene)),active:page===selected}));}
  function breadcrumbs(id){
    if(!PAGES.has(id))return null;const scene=selectedScene(),record=selectedAcceptance();const root={id:'B28',label:'场景建设',href:'#B28'};
    if(id==='B28')return[{id,label:'场景建设'}];
    if(!isManager()||q().has('scene')&&!scene)return[root,{id,label:'记录不可用'}];
    if(['B15','B16','B17'].includes(id))return[root,...(id!=='B15'?[{id:'B15',label:'业务价值 · 全组合',href:href('B15',contextValues(scene,{scope:'portfolio'}))}]:[]),{id,label:id==='B15'?'业务价值 · 全组合':NAMES[id]}];
    const result=[root];if(scene)result.push({id:'B03',label:scene.name,href:href('B03',{scene:scene.id})});
    if(['B12','B13','B14','B25'].includes(id))result.push({id:'B11',label:'独立验收',href:href('B11',contextValues(scene))});
    if(record&&['B14','B25'].includes(id))result.push({id:'B13',label:record.title,href:href('B13',{...contextValues(scene),acceptance:record.id})});
    if(id==='B03'&&scene)delete result[result.length-1].href;else result.push({id,label:id==='B13'&&record?record.title:NAMES[id]});return result;
  }
  function setup(){
    if(installed)return;installed=true;if(byId.B28)throw new Error('B28 页面编号已占用。');
    const page={screen_id:'B28',parent:'',level:'1',module:'场景建设',name:'场景建设',layout:'list',role:'管理岗位',requirement_refs:'USER-V7',source_type:'INFERRED',content:'建设场景、原证据、独立验收与全组合价值',primary_action:'查看场景',profile:'read'};catalog.push(page);byId.B28=page;PAGE_DATA.B28={title:page.name,fields:{},body:'',metrics:[]};
    for(const id of PAGES){if(id==='B28')continue;byId[id].name=NAMES[id];byId[id].module='场景建设';byId[id].role='管理岗位';}
    for(const id of ['B03','B04','B06','B11','B15'])byId[id].parent='B28';
    for(const id of ['B05','B07','B08','B09','B10','B18'])byId[id].parent='B03';
    for(const id of ['B12','B13','B14','B25'])byId[id].parent='B11';
    byId.B16.parent='B15';byId.B17.parent='B15';
    const s=state();for(const group of ['evidence','reviews','acceptances','annotations'])s[group].forEach(freeze);persist();
  }
  function afterRender(id){if(!PAGES.has(id)||!content.querySelector('[data-scene-v7]'))return;for(const link of content.querySelectorAll('[data-scene-v7] a[href="#B01"]'))link.href='#B28';}
  function openEvidence(id){
    requireManager();const item=evidenceRecords().find(r=>r.id===id);if(!item)throw new Error('证据记录不存在。');
    modal('证据来源 · '+item.title,facts({证据编号:item.id,建设场景:findScene(item.sceneId)?.name||'尚未关联',来源:item.source,版本:item.version,原文位置:item.locator,核查日期:item.checkedAt,状态:item.status,登记来源:item.origin})+'<p>'+E(item.note)+'</p>');
  }
  function action(name,value){
    requireManager();if(name==='evidence-new'){const scene=value?requireScene(value):null;modal('登记场景证据',`<form data-scene7-form="evidence"><label class="field">建设场景<select name="sceneId" required><option value="">请选择建设场景</option>${scenes().map(s=>`<option value="${s.id}"${scene?.id===s.id?' selected':''}>${E(s.name)}</option>`).join('')}</select></label><div class="form-grid">${field('证据名称','title','text')}${field('来源','source','text')}${field('资料版本','version','text')}${field('原文位置或业务编号','locator','text')}${field('核查日期','checkedAt','date','2026-11-08')}${field('核查状态','status',['待核查','已核查','待补材料'])}</div>${field('核查依据与局限','note','textarea')}<div class="form-actions"><button type="submit" class="button primary">保存证据记录</button></div><p data-scene7-error role="alert"></p></form>`);return;}
    if(name==='evidence-detail'){openEvidence(value);return;}
    if(name==='assertion-note'){const [acceptanceId,assertionId]=value.split('|'),record=acceptances().find(r=>r.id===acceptanceId),row=record?.assertions?.find(r=>r[0]===assertionId);if(!row)throw new Error('断言记录不存在。');modal('逐条核查 · '+assertionId,table(['断言','预期','实际','原证据','责任人','原状态'],[row.map(E)])+`<form data-scene7-form="assertion" data-acceptance="${E(acceptanceId)}" data-assertion="${E(assertionId)}">${field('核查结论','status',['待复核','已核查','需补证据'])}${field('核查依据','note','textarea')}<div class="form-actions"><button class="button primary" type="submit">追加核查记录</button></div><p data-scene7-error role="alert"></p></form>`);return;}
    if(name==='export-acceptance'){const record=acceptances().find(r=>r.id===value);if(!record)throw new Error('验收记录不存在。');SenlyStudio.download(record.id+'.json',JSON.stringify({record,annotations:state().annotations.filter(r=>r.acceptanceId===value)},null,2),'application/json');return;}
    if(name==='cohort-detail'){const record=SenlyBusinessV2.state().cohort.find(r=>r.id===value);if(!record)throw new Error('原业务台账记录不存在。');const run=SenlyBusinessV2.state().runs[record.runId];modal('原业务记录 · '+record.id,facts({编号:record.id,统计范围:record.scope,统计周期:record.period,适用任务:record.eligible,AI参与:record.ai,业务采用:record.adopted,业务完成:record.completed,业务认可:record.qualityAccepted,状态:record.status,原运行编号:record.runId,人工处理分钟:record.humanMinutes,复核分钟:record.reviewMinutes})+(run?a('R05','查看原执行链路',{run:run.id,return:location.hash}):'<p class="caption">该周期台账没有可展开的 Run 明细，原编号继续保留。</p>'));}
  }
  document.addEventListener('click',event=>{const node=event.target.closest?.('[data-scene7-action]');if(!node)return;event.preventDefault();event.stopImmediatePropagation();try{action(node.dataset.scene7Action,node.dataset.value);}catch(error){toast(error.message);}},true);
  document.addEventListener('change',event=>{const node=event.target;if(!node.matches?.('[data-scene7-select]'))return;try{requireManager();requireScene(node.value);const route=['B13','B14','B25'].includes(active.screen_id)?'B11':active.screen_id;go(route,{scene:node.value});}catch(error){toast(error.message);}});
  document.addEventListener('submit',event=>{
    const form=event.target;if(!form.matches?.('[data-scene7-form]'))return;event.preventDefault();event.stopImmediatePropagation();const fields=Object.fromEntries(new FormData(form));
    try{
      requireManager();const kind=form.dataset.scene7Form;
      if(kind==='search'){const p=Object.fromEntries(q());delete p.page;go(active.screen_id,{...p,query:fields.query});return;}
      if(kind==='evidence'){const item=addEvidence(fields);go('B04',{scene:item.sceneId});toast('证据记录已保存');return;}
      if(kind==='review'){const item=saveReview(form.dataset.page,form.dataset.scene||null,form.dataset.acceptance||null,{...fields,verified:!!fields.verified});render();toast('核查记录已保存 · '+item.id);return;}
      if(kind==='acceptance'){const item=createAcceptance(form.dataset.scene,{...fields,verified:!!fields.verified});go('B13',{scene:item.sceneId,acceptance:item.id});toast('待执行任务集已登记');return;}
      if(kind==='assertion'){addAnnotation(form.dataset.acceptance,form.dataset.assertion,fields);dialog.close();render();toast('逐条核查记录已追加');}
    }catch(error){const target=form.querySelector('[data-scene7-error]');if(target)target.textContent=error.message;toast(error.message);}
  },true);
  return {setup,render:renderPage,mount(){},dispose(){},afterRender,navigation,breadcrumbs,activeNav:id=>PAGES.has(id)?'B28':null,scenes,evidenceRecords,acceptances,state,href,contracts:{addEvidence,saveReview,createAcceptance,addAnnotation}};
})();
