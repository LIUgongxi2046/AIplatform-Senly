'use strict';
const SenlyPeopleV4=(()=>{
  const departments=['运营管理中心','供应链管理中心','药事管理中心','客户服务中心','财务管理中心','信息技术中心','知识运营中心','人力培训中心'];
  const positions=['区域运营主管','采购与库存专员','执业药师','会员服务专员','结算会计','AI 应用工程师','知识运营专员','培训专员'];
  const regions=['广州','佛山','东莞','深圳'];
  const anchors=[['李晓晴','EMP-002846',0,'运营主管'],['陈嘉宁','EMP-003128',1,'供应链专员'],['王静','EMP-001628',2,'执业药师'],['刘欣','EMP-001847',3,'客服主管'],['周敏','EMP-003962',6,'知识运营主管'],['赵诚','EMP-004218',5,'平台开发']];
  // Keep the original 72 slots and their usage allocations. These directory entries
  // are the named owners already present in the immutable source task snapshots.
  const directoryOwners={9:'张文博',10:'何洁',12:'林悦',13:'孙睿',16:'林佳',19:'梁宁'};
  const legacyMappings=Object.entries(directoryOwners).map(([index,name])=>({employeeId:'EMP-1000',employee:name,orgAtCall:'广东运营中心',costCenter:'GD-OPS-01',directoryId:'EMP-'+(1001+Number(index))}));
  const historicalDepartments={'广东运营中心':'运营管理中心','广东供应链中心':'供应链管理中心','质量与药事中心':'药事管理中心','广州天河运营组':'运营管理中心'};
  let employeeCache=null,ledgerCache=null,signature=null,searchTimer=null,searchComposing=false;
  const money=n=>'¥'+Number(n).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
  const percent=(a,b)=>b?(a/b*100).toFixed(1)+'%':'—';
  const clone=o=>JSON.parse(JSON.stringify(o));
  function employees(){
    if(employeeCache)return clone(employeeCache);
    const surnames=['林','吴','黄','何','许','梁','郑','陈','杨','谢','邓','罗','苏','钟','冯','曾','张','刘','周','李','温','方'];
    const given=['嘉怡','子涵','文博','晓雯','思远','雅婷','明轩','若宁','嘉豪','梓晴','志杰','雨桐'];
    employeeCache=Array.from({length:72},(_,i)=>{
      const anchor=anchors[i],dep=anchor?anchor[2]:i%8,region=regions[Math.floor(i/8)%4],storeList=typeof SAMPLE_STORES!=='undefined'?SAMPLE_STORES.filter(s=>s.includes(region)):[];
      const person={id:'EMP-'+(1001+i),hrId:anchor?anchor[1]:'HR-26'+String(5100+i).padStart(5,'0'),name:anchor?anchor[0]:surnames[(i-6)%surnames.length]+given[Math.floor((i-6)/surnames.length)*3+(i%3)],department:departments[dep],departmentId:'DEPT-'+String(dep+1).padStart(2,'0'),region,store:storeList[i%Math.max(1,storeList.length)]||region+'区域办公室',position:anchor?anchor[3]:positions[dep],status:i>=68?'待激活':i>=66?'已离职':i%17===0&&i>6?'试用期':'在职',manager:['林悦','陈嘉宁','王静','刘欣','黄文博','赵诚','周敏','李晓晴'][dep],joinedAt:i>=60?'2026-11-03':'2024-'+String(i%12+1).padStart(2,'0')+'-15',history:[]};
      if(directoryOwners[i])person.name=directoryOwners[i];
      if([20,37,53].includes(i)){person.previousDepartment=departments[(dep+1)%8];person.history=[{from:'2025-03-01',to:'2026-11-04',department:person.previousDepartment,reason:'业务岗位调整前'},{from:'2026-11-05',to:null,department:person.department,reason:'跨部门调岗，保留发生时成本归属'}];}
      else person.history=[{from:person.joinedAt,to:person.status==='已离职'?'2026-11-04':null,department:person.department,reason:person.status==='已离职'?'离职交接已完成':'当前岗位'}];
      return person;
    });
    return clone(employeeCache);
  }
  function identityMappings(){return clone(legacyMappings);}
  function resolveCallEmployee(call){
    if(!call)return null;const staff=employees(),direct=staff.find(p=>p.id===call.employeeId);
    if(direct)return direct.name===call.employee?direct:null;
    const mapping=legacyMappings.find(m=>['employeeId','employee','orgAtCall','costCenter'].every(key=>m[key]===call[key]));
    return mapping?staff.find(p=>p.id===mapping.directoryId&&p.name===mapping.employee)||null:null;
  }
  function callsForEmployee(id){return SenlyBusinessV2.allCalls().filter(call=>resolveCallEmployee(call)?.id===id);}
  function traceableCalls(person,filters=state().filters){
    const business=SenlyBusinessV2.state(),agent=SenlyProductV3.agents().find(a=>a.id===filters.agent);
    return callsForEmployee(person.id).filter(call=>{
      const date=String(call.at||'').slice(0,10),run=business.runs[call.runId],sourceCase=business.cases[run?.caseId||run?.businessKey],place=sourceCase?.store||run?.store||run?.title||'';
      return date>=filters.from&&date<=filters.to&&(filters.agent==='全部'||agent?.name===call.app)&&(filters.department==='全部'||(historicalDepartments[call.orgAtCall]||call.orgAtCall)===filters.department)&&(filters.region==='全部'||place.includes(filters.region));
    }).sort((a,b)=>String(b.at).localeCompare(String(a.at))||b.id.localeCompare(a.id));
  }
  function defaultFilters(){return {from:'2026-11-01',to:'2026-11-07',department:'全部',region:'全部',agent:'全部',query:'',sort:'adopted',scope:'active'};}
  function state(){saved.peopleV4??={schemaVersion:1,filters:defaultFilters(),page:1,size:10,employeeId:'EMP-1001',notes:{}};return saved.peopleV4;}
  function allocate(total,weights,caps=null){
    total=Math.max(0,Math.round(total));const out=weights.map(()=>0),capacity=caps||weights.map(()=>total);let remaining=Math.min(total,capacity.reduce((a,b)=>a+b,0));
    while(remaining>0){const eligible=weights.map((w,i)=>({i,w:Math.max(0,w),cap:capacity[i]-out[i]})).filter(x=>x.cap>0&&x.w>0);if(!eligible.length)break;
      const denom=eligible.reduce((s,x)=>s+x.w,0);let assigned=0;
      const remainders=eligible.map(x=>{const exact=remaining*x.w/denom,n=Math.min(x.cap,Math.floor(exact));out[x.i]+=n;assigned+=n;return {...x,fraction:exact-Math.floor(exact)};});remaining-=assigned;
      if(!remaining)break;
      remainders.sort((a,b)=>b.fraction-a.fraction||a.i-b.i);
      let extras=0;for(const x of remainders){if(!remaining)break;if(out[x.i]<capacity[x.i]){out[x.i]++;remaining--;extras++;}}
      if(!assigned&&!extras)break;
    }
    if(remaining)throw new Error('使用明细分配容量不足');return out;
  }
  function weight(person,index,agent,day){
    if(person.status==='待激活'||person.status==='已离职'&&day>=4||person.joinedAt>'2026-11-0'+(day+1))return 0;
    const dep=person.department,domain=agent.domain;
    const allow=agent.id==='knowledge'||agent.id==='training'||/培训/.test(agent.name)||
      /经营/.test(domain)&&/运营|财务|信息技术/.test(dep)||
      /库存|采购|预测/.test(domain+agent.name)&&/运营|供应链|信息技术/.test(dep)||
      /药事/.test(domain)&&/药事/.test(dep)||
      /客户|会员/.test(domain+agent.name)&&/客户服务|运营/.test(dep)||
      /财务|核对/.test(agent.name)&&/财务|运营/.test(dep);
    return allow?2+(index*7+day*3+agent.id.length)%11+(person.id==='EMP-1001'?3:0):0;
  }
  function ledger(){
    const agents=SenlyProductV3.agents(),current=JSON.stringify(agents.map(a=>[a.id,a.calls,a.failures,a.adopted,a.cost]));
    if(ledgerCache&&signature===current)return ledgerCache;
    signature=current;ledgerCache=[];const staff=employees();
    agents.forEach((agent,ai)=>{
      for(let day=0;day<7;day++){
        const weights=staff.map((p,i)=>weight(p,i,agent,day));
        const calls=allocate(agent.calls[day],weights),failures=allocate(agent.failures[day],calls,calls),success=calls.map((v,i)=>v-failures[i]),adopted=allocate(agent.adopted[day],success,success),cents=allocate(Math.round(agent.cost[day]*100),calls);
        staff.forEach((person,i)=>{if(!calls[i])return;const date='2026-11-0'+(day+1),departmentAtCall=person.previousDepartment&&day<4?person.previousDepartment:person.department,di=departments.indexOf(departmentAtCall);
          ledgerCache.push({id:'USE-'+date.replaceAll('-','')+'-'+person.id+'-'+agent.id,date,employeeId:person.id,agentId:agent.id,agentName:agent.name,agentVersion:agent.version,departmentAtCall,region:person.region,store:person.store,costCenter:'GD-'+String(di+1).padStart(2,'0')+'-'+(regions.indexOf(person.region)+1),calls:calls[i],failures:failures[i],success:success[i],adopted:adopted[i],costCents:cents[i],inputTokens:calls[i]*(820+ai*127+(i%4)*46),outputTokens:calls[i]*(180+ai*39),pendingReceipts:day===6?Math.min(failures[i],1):0,priceVersion:'PRICE-2026.11-'+String(ai+1).padStart(2,'0')});
        });
      }
    });return ledgerCache;
  }
  function filtered(filters=state().filters){return ledger().filter(x=>x.date>=filters.from&&x.date<=filters.to&&(filters.department==='全部'||x.departmentAtCall===filters.department)&&(filters.region==='全部'||x.region===filters.region)&&(filters.agent==='全部'||x.agentId===filters.agent));}
  function summaryRows(filters=state().filters){
    const all=employees(),rows=filtered(filters),map=Object.fromEntries(all.map(p=>[p.id,{...p,calls:0,success:0,failures:0,adopted:0,costCents:0,inputTokens:0,outputTokens:0,pendingReceipts:0,days:new Set(),agentIds:new Set(),departments:new Set()}]));
    rows.forEach(x=>{const p=map[x.employeeId];for(const k of ['calls','success','failures','adopted','costCents','inputTokens','outputTokens','pendingReceipts'])p[k]+=x[k];p.days.add(x.date);p.agentIds.add(x.agentId);p.departments.add(x.departmentAtCall);});
    let result=Object.values(map).filter(p=>(filters.scope!=='active'||p.calls>0)&&(filters.department==='全部'||p.departments.has(filters.department)||!p.calls&&p.department===filters.department)&&(filters.region==='全部'||p.region===filters.region)&&(!filters.query||[p.name,p.hrId,p.id,p.department,p.store].join(' ').includes(filters.query)));
    result=result.map(p=>({...p,activeDays:p.days.size,agentCount:p.agentIds.size,agentIds:[...p.agentIds],departmentNames:[...p.departments],adoptionRate:p.calls?p.adopted/p.calls:null,cost:p.costCents/100}));
    const sort=filters.sort||'adopted';result.sort((a,b)=>(b[sort]??-1)-(a[sort]??-1)||b.calls-a.calls||a.id.localeCompare(b.id));return result.map((p,i)=>({...p,rank:i+1}));
  }
  function totals(rows=filtered()){return rows.reduce((s,x)=>{s.calls+=x.calls;s.success+=x.success;s.adopted+=x.adopted;s.failures+=x.failures;s.costCents+=x.costCents;s.pendingReceipts+=x.pendingReceipts;s.people.add(x.employeeId);return s;},{calls:0,success:0,adopted:0,failures:0,costCents:0,pendingReceipts:0,people:new Set()});}
  function reconciliation(){const rows=ledger();return SenlyProductV3.agents().map(a=>{const total=totals(rows.filter(r=>r.agentId===a.id)),expected=SenlyProductV3.agentSummary(a,'7d');return {agent:a.name,matched:total.calls===expected.calls&&total.success===expected.success&&total.adopted===expected.adopted&&total.costCents===Math.round(expected.cost*100),calls:total.calls,adopted:total.adopted,cost:total.costCents/100};});}
  function datasetG02(){const staff=employees();return {headers:['员工','员工编号','组织','岗位','状态','地区'],rows:staff.map(p=>[p.name,p.hrId,p.department,p.position,p.status,p.region]),raw:staff.map(p=>[p.name,p.hrId,p.department,p.position,p.status,p.region,p.id]),target:'G03'};}
  function dataset(id){return ['G01','G02'].includes(id)?datasetG02():null;}
  function seed(){state();ledger();if(!reconciliation().every(x=>x.matched))throw new Error('员工使用统计与智能体汇总未对齐');}
  function goPerson(id){state().employeeId=id;persist();const target='#U09?'+new URLSearchParams({employee:id});if(location.hash===target)renderApp();else location.hash=target;}
  const option=(value,label,chosen)=>'<option value="'+esc(value)+'" '+(value===chosen?'selected':'')+'>'+esc(label)+'</option>';
  function filters(){const f=state().filters;return '<form id="people-filter-form" data-contract-form class="people-filter-form"><label class="field">开始日期<input type="date" name="from" value="'+f.from+'" min="2026-11-01" max="2026-11-07" required></label><label class="field">结束日期<input type="date" name="to" value="'+f.to+'" min="2026-11-01" max="2026-11-07" required></label><label class="field">发生时部门<select name="department">'+['全部',...departments].map(v=>option(v,v,f.department)).join('')+'</select></label><label class="field">地区<select name="region">'+['全部',...regions].map(v=>option(v,v,f.region)).join('')+'</select></label><label class="field">智能体<select name="agent">'+option('全部','全部智能体',f.agent)+SenlyProductV3.agents().map(a=>option(a.id,a.name,f.agent)).join('')+'</select></label><label class="field">员工范围<select name="scope">'+option('active','期间活跃员工',f.scope)+option('all','全部员工',f.scope)+'</select></label><button type="submit" class="button primary">查询</button><button type="button" class="button" data-people-action="reset">重置</button></form>';}
  function rankTable(list,compact=false){
    const s=state(),start=compact?0:(s.page-1)*s.size,items=list.slice(start,compact?5:start+s.size);
    if(!items.length)return '<div class="empty"><h3>当前范围没有使用记录</h3><p>可以调整日期、部门或员工范围。</p><button class="button" data-people-action="reset">恢复全部范围</button></div>';
    if(compact)return '<div class="people-home-list">'+items.map(p=>'<button data-people-id="'+p.id+'"><span class="people-rank '+(p.rank<=3?'top':'')+'">'+p.rank+'</span><span class="people-mini-avatar">'+esc(p.name[0])+'</span><span class="people-person"><strong>'+esc(p.name)+'</strong><small>'+esc(p.department)+'</small></span><span class="people-home-value"><strong>'+p.adopted+'</strong><small>已采用</small></span></button>').join('')+'</div>';
    return '<div class="table-wrap people-rank-table"><table><thead><tr><th>排名</th><th>员工</th><th>部门与岗位</th><th><button data-people-sort="calls">调用次数 ↕</button></th><th><button data-people-sort="activeDays">活跃天数 ↕</button></th><th><button data-people-sort="adopted">已采用 ↕</button></th><th><button data-people-sort="adoptionRate">采用率 ↕</button></th><th><button data-people-sort="cost">已确认费用 ↕</button></th></tr></thead><tbody>'+items.map(p=>'<tr><td><span class="people-rank '+(p.rank<=3?'top':'')+'">'+p.rank+'</span></td><td><button class="people-name" data-people-id="'+p.id+'"><span class="people-mini-avatar">'+esc(p.name[0])+'</span><span><strong>'+esc(p.name)+'</strong><small>'+esc(p.hrId)+' · '+esc(p.region)+'</small></span></button></td><td>'+esc(p.department)+'<small class="people-block">'+esc(p.position)+(p.previousDepartment?' · 期间调岗':'')+'</small></td><td>'+p.calls.toLocaleString()+'</td><td>'+p.activeDays+' 天</td><td>'+p.adopted.toLocaleString()+'</td><td>'+percent(p.adopted,p.calls)+'</td><td>'+money(p.cost)+(p.pendingReceipts?'<small class="people-block">'+p.pendingReceipts+' 项待计量回执</small>':'')+'</td></tr>').join('')+'</tbody></table></div>';
  }
  function trend(rows){const days=Array.from({length:7},(_,i)=>'2026-11-0'+(i+1)).filter(d=>d>=state().filters.from&&d<=state().filters.to),counts=days.map(date=>rows.filter(x=>x.date===date).reduce((s,x)=>s+x.calls,0)),max=Math.max(1,...counts);return '<div class="people-trend" role="img" aria-label="每日智能体调用次数">'+days.map((date,i)=>'<div><strong>'+counts[i].toLocaleString()+'</strong><span class="people-bar" style="--bar-height:'+Math.max(counts[i]?3:0,counts[i]/max*100)+'%"></span><small>'+date.slice(5)+'</small></div>').join('')+'</div>';}
  function traceablePanel(person){
    const calls=traceableCalls(person),all=callsForEmployee(person.id),f=state().filters;
    const description='<p class="caption">'+esc(f.from)+' 至 '+esc(f.to)+' · 仅列出符合当前日期、智能体、发生时部门与地区范围的原始调用。原始任务保留节点、费用回执与历史身份，期间汇总另含其他已归集调用。</p>';
    const rows=calls.map(call=>{const run=SenlyBusinessV2.state().runs[call.runId];return '<tr><td><a class="text-button" href="#R05?run='+encodeURIComponent(run.id)+'">'+esc(run.title)+'</a><small class="people-block">'+esc(run.id)+'</small></td><td>'+esc(call.at)+'<small class="people-block">'+esc(call.app)+' '+esc(call.appVersion)+'</small></td><td>'+esc(call.employee)+' / '+esc(call.employeeId)+(call.employeeId!==person.id?'<small class="people-block">历史标识，按姓名与发生时归属关联</small>':'')+'<small class="people-block">'+esc(call.orgAtCall)+' · '+esc(call.costCenter)+'</small></td><td>'+(call.confirmed&&Number.isFinite(call.amount)?money(call.amount):'待确认')+(!call.confirmed&&Number.isFinite(call.estimatedAmount)?'<small class="people-block">估算 '+money(call.estimatedAmount)+'</small>':'')+'<a class="people-block text-button" href="#U04?call='+encodeURIComponent(call.id)+'">查看原计量回执</a></td></tr>';}).join('');
    return panel('当前范围的原始任务',description+(calls.length?'<div class="table-wrap people-trace-table"><table><thead><tr><th>原始任务</th><th>发生时间 / 智能体</th><th>发生时身份与归属</th><th>确认费用</th></tr></thead><tbody>'+rows+'</tbody></table></div>':'<div class="empty"><h3>当前范围没有可核对的原始任务</h3><p>已关联 '+all.length+' 条该员工的原始调用；日期、应用或有证据的发生时归属不符合当前筛选时，不混入本页。</p></div>'));
  }
  function departmentTable(rows){const items=departments.map(name=>({name,items:rows.filter(x=>x.departmentAtCall===name)})).filter(x=>x.items.length).map(x=>({name:x.name,...totals(x.items)})).sort((a,b)=>b.adopted-a.adopted);return '<div class="people-department-list">'+items.map(x=>'<button data-people-department="'+esc(x.name)+'"><span>'+esc(x.name)+'</span><strong>'+x.people.size+' 人</strong><span>'+x.adopted.toLocaleString()+' 次采用</span><small>'+money(x.costCents/100)+'</small></button>').join('')+'</div>';}
  function homePanel(){const defaults=defaultFilters(),list=summaryRows(defaults),total=totals(filtered(defaults));return '<section class="panel panel-pad people-home-panel"><div class="panel-head"><div><h2>员工使用排名</h2><p class="caption">11月1日—7日 · 按已采用次数排序</p></div>'+link('U08','查看全部排名','text-button')+'</div><div class="people-home-body">'+rankTable(list,true)+'<div class="people-home-summary"><span>期间活跃员工</span><strong>'+total.people.size+'<small> / '+employees().length+' 人</small></strong><span>已采用次数</span><strong>'+total.adopted.toLocaleString()+'</strong><p>可按部门、地区、智能体与日期查看，并进入员工使用详情。</p>'+link('U08','分析员工使用情况','button')+'</div></div></section>';}
  function rankPage(){const s=state(),list=summaryRows(),scopeRows=filtered().filter(x=>list.some(p=>p.id===x.employeeId)),total=totals(scopeRows),pages=Math.max(1,Math.ceil(list.length/s.size));s.page=Math.min(s.page,pages);const labels={adopted:'已采用次数',calls:'调用次数',activeDays:'活跃天数',adoptionRate:'采用率',cost:'已确认费用'};
    return '<div class="people-v4">'+head('员工使用排名','<button class="button" data-people-action="definition">统计口径</button><button class="button" data-people-action="export">'+icon('upload')+'导出排名</button>')+panel('统计范围',filters())+metrics([['活跃员工',total.people.size,' / '+employees().length,'users'],['调用次数',total.calls.toLocaleString(),'','zap'],['已采用次数',total.adopted.toLocaleString(),'','shield-check'],['已确认费用',money(total.costCents/100),'','coins']])+ '<div class="panel people-ranking"><div class="panel-head panel-pad"><div><h2>员工排名</h2><span class="caption">按'+labels[s.filters.sort]+'排序 · '+esc(s.filters.from)+' 至 '+esc(s.filters.to)+'</span></div><label class="search-field">'+icon('search')+'<input type="search" id="people-search" value="'+esc(s.filters.query)+'" aria-label="搜索员工" placeholder="姓名、编号、部门或门店"></label></div>'+rankTable(list)+'<div class="table-footer"><span>共 '+list.length+' 人</span><div><button class="button" data-people-page="'+(s.page-1)+'" '+(s.page<=1?'disabled':'')+'>上一页</button><span>'+s.page+' / '+pages+'</span><button class="button" data-people-page="'+(s.page+1)+'" '+(s.page>=pages?'disabled':'')+'>下一页</button></div></div></div><div class="grid-two section-space">'+panel('每日使用趋势',trend(scopeRows))+panel('部门采用与费用',departmentTable(scopeRows))+'</div></div>';
  }
  function personPage(){const p=new URLSearchParams(location.hash.split('?')[1]||''),id=p.get('employee')||state().employeeId,person=employees().find(x=>x.id===id||x.hrId===id);if(!person)return head('员工使用详情')+panel('员工记录未找到','<p>当前编号没有对应员工。</p>'+link('U08','返回员工排名','button primary'));state().employeeId=person.id;const rows=filtered().filter(x=>x.employeeId===person.id),total=totals(rows),rank=summaryRows().find(x=>x.id===person.id),appRows=SenlyProductV3.agents().map(a=>({agent:a,rows:rows.filter(x=>x.agentId===a.id)})).filter(a=>a.rows.length);
    return '<div class="people-v4">'+head(person.name+' · 使用详情',link('U08','返回排名')+'<button class="button" data-people-action="export-person">导出使用明细</button>')+'<section class="panel panel-pad people-profile"><span class="people-large-avatar">'+esc(person.name[0])+'</span><div><h2>'+esc(person.name)+'</h2><p>'+esc(person.department)+' · '+esc(person.position)+' · '+esc(person.store)+'</p>'+pill(person.status)+'</div>'+facts({员工编号:person.hrId,执行身份:person.id,直属负责人:person.manager,统计时间:state().filters.from+' 至 '+state().filters.to,筛选范围:[state().filters.department==='全部'?'全部部门':state().filters.department,state().filters.region==='全部'?'全部地区':state().filters.region,state().filters.agent==='全部'?'全部智能体':SenlyProductV3.agents().find(a=>a.id===state().filters.agent)?.name||state().filters.agent].join(' · ')})+'</section>'+metrics([['调用次数',total.calls.toLocaleString(),'','zap'],['活跃天数',new Set(rows.map(x=>x.date)).size,' 天','clock'],['已采用次数',total.adopted.toLocaleString(),percent(total.adopted,total.calls),'shield-check'],['已确认费用',money(total.costCents/100),'','coins']])+'<div class="grid-two section-space">'+panel('智能体使用分布','<div class="table-wrap"><table><thead><tr><th>智能体</th><th>调用</th><th>采用</th><th>费用</th></tr></thead><tbody>'+appRows.map(({agent,rows})=>{const t=totals(rows);return '<tr><td><button class="text-button" data-people-agent="'+agent.id+'">'+esc(agent.name)+'</button></td><td>'+t.calls+'</td><td>'+t.adopted+'</td><td>'+money(t.costCents/100)+'</td></tr>';}).join('')+'</tbody></table></div>')+panel('每日使用趋势',trend(rows))+'</div>'+panel('每日使用明细','<p class="caption">按员工、日期和智能体归集。部门与成本中心使用调用发生时的归属。</p><div class="table-wrap"><table><thead><tr><th>日期</th><th>智能体</th><th>发生时部门</th><th>成本中心</th><th>调用 / 失败 / 采用</th><th>输入 / 输出 Token</th><th>确认费用</th></tr></thead><tbody>'+rows.slice().sort((a,b)=>b.date.localeCompare(a.date)||a.agentName.localeCompare(b.agentName)).map(x=>'<tr><td>'+x.date+'</td><td>'+esc(x.agentName)+'<small class="people-block">'+esc(x.agentVersion)+'</small></td><td>'+esc(x.departmentAtCall)+'</td><td>'+x.costCenter+'</td><td>'+x.calls+' / '+x.failures+' / '+x.adopted+'</td><td>'+x.inputTokens.toLocaleString()+' / '+x.outputTokens.toLocaleString()+'</td><td>'+money(x.costCents/100)+(x.pendingReceipts?'<small class="people-block">另有 '+x.pendingReceipts+' 项待回执</small>':'')+'</td></tr>').join('')+'</tbody></table></div>')+traceablePanel(person)+panel('组织与使用范围',facts({当前部门:person.department,直属负责人:person.manager,期间归属:[...new Set(rows.map(r=>r.departmentAtCall))].join(' / ')||person.department,待计量回执:total.pendingReceipts+' 项'})+(person.history.length>1?'<ol class="timeline">'+person.history.map(h=>'<li><strong>'+esc(h.department)+'</strong><p>'+h.from+' — '+(h.to||'至今')+' · '+esc(h.reason)+'</p></li>').join('')+'</ol>':''))+'</div>';
  }
  function definition(){modal('员工使用统计口径','<div class="document-paper"><h3>统计范围</h3><p>统计日期为 2026年11月1日—7日。智能体调用、执行结果、采用记录与已确认费用按员工和发生日期归集；与智能体中心同周期汇总对账。</p><h3>排名方式</h3><p>默认按已采用次数排序，可以切换调用次数、活跃天数、采用率和费用。采用率为已采用次数 ÷ 调用次数；零调用不计算采用率。</p><h3>组织与计量</h3><p>调岗前的调用保留原部门和成本中心。费用仅汇总已确认金额，待计量回执单独标记。排名用于了解使用分布，业务成果可继续进入具体任务核查。</p></div>');}
  function csv(rows){return '\ufeff'+rows.map(r=>r.map(v=>'"'+String(v??'').replaceAll('"','""')+'"').join(',')).join('\r\n');}
  function exportCsv(person=false){let rows,name;if(person){const p=employees().find(p=>p.id===state().employeeId);rows=[['员工','员工编号','日期','智能体','发生时部门','成本中心','调用次数','采用次数','确认费用(元)'],...filtered().filter(x=>x.employeeId===p.id).map(x=>[p.name,p.hrId,x.date,x.agentName,x.departmentAtCall,x.costCenter,x.calls,x.adopted,(x.costCents/100).toFixed(2)])];name=p.name+'-使用明细.csv';}else{rows=[['排名','员工','员工编号','当前部门','地区','调用次数','活跃天数','已采用','采用率','已确认费用(元)'],...summaryRows().map(p=>[p.rank,p.name,p.hrId,p.department,p.region,p.calls,p.activeDays,p.adopted,percent(p.adopted,p.calls),p.cost.toFixed(2)])];name='员工使用排名-'+state().filters.from+'-'+state().filters.to+'.csv';}SenlyStudio.download(name,csv(rows),'text/csv;charset=utf-8');}
  function renderPage(id){if(!['U08','U09'].includes(id))return null;if(SenlyBusinessV2.context().workbench!=='governance')return head('员工使用分析')+panel('组织使用情况','<p>请切换到管理工作台查看员工与部门的使用情况。</p>');return id==='U08'?rankPage():personPage();}
  function mount(){}
  document.addEventListener('click',event=>{
    const homeAll=event.target.closest('.people-home-panel a[href^="#U08"]');if(homeAll){state().filters=defaultFilters();state().page=1;persist();}
    const person=event.target.closest('[data-people-id]');if(person){if(person.closest('.people-home-list')){state().filters=defaultFilters();state().page=1;}goPerson(person.dataset.peopleId);return;}
    const agent=event.target.closest('[data-people-agent]');if(agent){SenlyProductV3.openAgent(agent.dataset.peopleAgent);return;}
    const action=event.target.closest('[data-people-action]')?.dataset.peopleAction,sort=event.target.closest('[data-people-sort]')?.dataset.peopleSort,page=event.target.closest('[data-people-page]')?.dataset.peoplePage,dept=event.target.closest('[data-people-department]')?.dataset.peopleDepartment;
    if(!action&&!sort&&!page&&!dept)return;if(SenlyBusinessV2.context().workbench!=='governance'){toast('请在管理工作台查看组织使用情况');return;}
    if(action==='definition')return definition();if(action==='export'||action==='export-person')return exportCsv(action==='export-person');
    if(action==='reset'){state().filters=defaultFilters();state().page=1;}
    if(sort&&['calls','activeDays','adopted','adoptionRate','cost'].includes(sort)){state().filters.sort=sort;state().page=1;}
    if(page)state().page=Math.max(1,Number(page));if(dept){state().filters.department=dept;state().page=1;}persist();renderApp();
  });
  function renderApp(){render();}
  function applySearch(input){
    clearTimeout(searchTimer);searchTimer=null;if(active?.screen_id!=='U08'||!input?.isConnected||searchComposing)return;
    const query=input.value.trim();if(state().filters.query===query)return;
    const focused=document.activeElement===input,value=input.value,start=input.selectionStart,end=input.selectionEnd;
    state().filters.query=query;state().page=1;persist();renderApp();
    if(focused){const next=document.getElementById('people-search');if(next){next.value=value;next.focus({preventScroll:true});if(start!==null)next.setSelectionRange(start,end);}}
  }
  function queueSearch(input){clearTimeout(searchTimer);if(!searchComposing)searchTimer=setTimeout(()=>applySearch(input),220);}
  document.addEventListener('input',event=>{if(event.target.id==='people-search')queueSearch(event.target);});
  document.addEventListener('compositionstart',event=>{if(event.target.id==='people-search'){searchComposing=true;clearTimeout(searchTimer);}});
  document.addEventListener('compositionend',event=>{if(event.target.id==='people-search'){searchComposing=false;queueSearch(event.target);}});
  document.addEventListener('keydown',event=>{if(event.target.id==='people-search'&&event.key==='Enter'&&!event.isComposing&&!searchComposing){event.preventDefault();applySearch(event.target);}});
  document.addEventListener('submit',event=>{if(event.target.id!=='people-filter-form')return;event.preventDefault();event.stopPropagation();if(SenlyBusinessV2.context().workbench!=='governance')return;const f=Object.fromEntries(new FormData(event.target));if(f.from>f.to){toast('开始日期不能晚于结束日期');return;}state().filters={...state().filters,...f};state().page=1;persist();renderApp();},true);
  document.addEventListener('change',event=>{if(event.target.id==='people-search')applySearch(event.target);});
  return {render:renderPage,mount,dispose(){clearTimeout(searchTimer);searchTimer=null;searchComposing=false;},seed,state,employees,identityMappings,resolveCallEmployee,callsForEmployee,traceableCalls,ledger,filtered,summaryRows,totals,reconciliation,dataset,datasetG02,homePanel,goPerson,allocate,departments};
})();
