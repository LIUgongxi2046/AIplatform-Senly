/* 模拟业务数据使用固定种子，保持刷新前后的对象编号一致。 */
const SAMPLE_STORES=['广州天河体育西店','广州越秀中山店','佛山禅城祖庙店','东莞南城鸿福店','深圳南山科技园店','中山石岐悦来店','珠海香洲凤凰店','惠州惠城江北店','江门蓬江建设店','肇庆端州星湖店','清远清城新城店','湛江赤坎海田店'];
const SAMPLE_PEOPLE=['李晓晴','陈嘉宁','王静','赵诚','刘欣','张文博','周敏','何洁','林佳','孙睿','梁宁','林悦'];
const SAMPLE_PRODUCTS=['维生素C片','医用外科口罩','电子体温计','棉签','医用纱布','创口贴','一次性手套','医用胶带','血压计','消毒棉片','护理垫','防护口罩'];
const SAMPLE_NAMES={
  plans:['区域经营晨报','库存日巡检','供应商资质月检','会员服务周报','质量事项提醒','岗位学习汇总','门店月度复盘','费用预算提醒'],
  memories:['默认查看负责门店','日报按门店分组','关注库存不足事项','优先显示待接收成果','报告包含查询时点','日报使用人民币单位','每周查看会员服务','关注计划费用上限'],
  files:['区域经营日报','库存巡检结果','供应商资质核对','会员服务周报','质量事项清单','岗位学习报告','门店经营复盘','费用分析报告'],
  scenes:['经营日报自动汇总','库存差异核查','供应商资质核验','会员咨询处理','质量资料复核','岗位学习辅导','财务差异核对','门店活动复盘'],
  evidence:['门店操作访谈','经营资料核查','库存异常采样','服务接收记录','采购资料复核','员工岗位反馈','流程工时记录','系统数据授权'],
  acceptance:['经营日报验收','库存建议验收','资料核查验收','会员答复验收','任务恢复验收','权限范围验收','计划触发验收','成果交付验收'],
  adoption:['经营日报接收','补货建议采用','资料核查接收','客服答复采用','岗位课程完成','异常事项接收','采购材料接收','月度经营复盘'],
  courses:['门店开闭店操作','商品陈列规范','会员服务标准','库存盘点流程','收货与差异处理','信息安全规范','采购质量基础','数据报表核对'],
  suppliers:['华南医药供应有限公司','粤康医疗用品有限公司','穗宁健康科技有限公司','南粤医疗器械有限公司','岭南健康用品有限公司','珠江医药配送有限公司','湾区医疗科技有限公司','东江卫生用品有限公司'],
  pharmacy:['处方材料完整性核查','商品资料版本核对','专业资料引用复核','药师服务交接','审核材料补充','授权资料核验','随访资料整理','专业记录核查'],
  campaigns:['会员积分提醒','门店服务回访','11月会员关怀','服务满意度调查','会员资料核对','到店服务通知','会员权益说明','活动服务回顾'],
  issues:['配送进度核查','供应商资料补充','库存同步复核','成果文件接收','门店数据复验','客户订单核查','岗位资料更新','费用归属核对'],
  sources:['门店销售数据','库存批次数据','会员服务数据','供应商档案','物流履约记录','岗位培训记录','组织身份数据','财务核对资料'],
  definitions:['净销售额','缺货率','门店','商品批次','订单','会员服务事项','履约单据','供应商档案'],
  tools:['查询门店销售','查询库存批次','查询物流状态','查询供应商资质','查询会员工单','提交补货申请','查询审批状态','查询课程进度'],
  workflows:['门店日报生成','库存异常处置','资料核查与复核','会员答复审核','采购材料核查','成果复核交付','岗位学习汇总','质量事项分配'],
  skills:['经营分析','库存核查','资料复核','客服处理','采购质量','岗位培训','费用核验','成果交付'],
  evaluations:['经营日报准确性','库存建议约束','资料引用完整性','会员答复质量','工具权限验证','计划触发一致性','任务恢复检查','文件交付校验'],
  notifications:['经营日报已生成','库存建议等待审核','采购资料需要补充','成果文件等待接收','岗位课程即将到期','应用发布检查完成','预算达到提醒阈值','任务需要人工处理'],
  workspaces:['广东运营工作空间','广州供应链工作空间','药事专业工作空间','客户服务工作空间','数据研发工作空间','财务核验工作空间','采购质量工作空间','门店培训工作空间']
};

const appBase=DEMO.apps.map(row=>[...row]);
for(let i=appBase.length;i<36;i++){
  const row=[...appBase[i%appBase.length]],region=['广州','佛山','东莞','深圳'][Math.floor(i/appBase.length)-1];
  row[0]=region+' · '+row[0];row[2]=SAMPLE_PEOPLE[i%12];row[8]=String(126+i*23);DEMO.apps.push(row);
}
const taskBase=DEMO.tasks.map(row=>[...row]);
for(let i=taskBase.length;i<48;i++){
  const row=[...taskBase[i%taskBase.length]];row[0]='RUN-1107-'+String(843+i).padStart(4,'0');row[1]=SAMPLE_STORES[i%12]+' · '+row[1];row[3]=SAMPLE_PEOPLE[i%12];row[4]=['已完成','待审核','运行中','排队中','待处理','失败'][i%6];row[5]=`${String(8+i%3).padStart(2,'0')}:${String((i*7)%60).padStart(2,'0')}`;row[6]='¥'+(0.18+i*0.037).toFixed(2);DEMO.tasks.push(row);
}
const inventoryBase=DEMO.inventory.map(row=>[...row]);
for(let i=inventoryBase.length;i<36;i++){
  const row=[...inventoryBase[i%inventoryBase.length]];row[0]='INV-'+String(249+i).padStart(4,'0');row[1]=SAMPLE_PRODUCTS[i%12];row[2]=SAMPLE_STORES[Math.floor(i/3)%12];row[4]=(8+i*2)+' 件';row[5]=(60+i*2)+' 件';row[6]=SAMPLE_PEOPLE[i%12];DEMO.inventory.push(row);
}
const modelBase=DEMO.models.map(row=>[...row]);
for(let i=modelBase.length;i<24;i++){
  const row=[...modelBase[i%5]];row[0]=['华南','华东','测试','研发'][Math.floor(i/5)-1]+' · '+row[0];row[4]=['华南一区','华东一区','测试区域'][i%3];row[3]='2026.'+String(7+i%5).padStart(2,'0');DEMO.models.push(row);
}
const knowledgeBase=DEMO.knowledge.map(row=>[...row]);
for(let i=knowledgeBase.length;i<36;i++){
  const row=[...knowledgeBase[i%6]];row[0]=['广州区域','佛山区域','东莞区域','深圳区域','广西区域'][Math.floor(i/6)-1]+' · '+row[0];row[2]=SAMPLE_PEOPLE[i%12];row[3]=String(24+i*3);DEMO.knowledge.push(row);
}
DEMO.datasets.workspaces={headers:['工作空间','负责人','成员数量','授权范围','状态'],rows:[['广东运营工作空间','李晓晴','128','广东运营中心','已启用'],['供应链工作空间','陈嘉宁','64','供应链管理中心','已启用'],['药事专业工作空间','王静','48','获准药师岗位','已启用']],target:'G04'};
LIST_DATA.G08='workspaces';
for(const [key,set] of Object.entries(DEMO.datasets)){
  const originals=set.rows.map(row=>[...row]);
  for(let i=originals.length;i<32;i++){
    const row=[...originals[i%originals.length]],group=Math.floor(i/8),names=SAMPLE_NAMES[key];
    if(names)row[0]=(key==='suppliers'?'':key==='memories'?'':group?['广州','佛山','东莞','深圳'][group%4]+' · ':'')+names[i%names.length]+(key==='files'?' · 11月'+(1+i%7)+'日':'');
    else if(/^[A-Z]+[-/]/.test(String(row[0])))row[0]=String(row[0]).replace(/\d+$/,String(1000+i));
    else row[0]=['广州','佛山','东莞','深圳'][group%4]+' · '+row[0];
    set.headers.forEach((name,j)=>{
      if(j===0)return;
      if(/负责人|责任人|接收人|员工$/.test(name))row[j]=SAMPLE_PEOPLE[i%12];
      if(/门店/.test(name))row[j]=SAMPLE_STORES[i%12];
      if(/编号|^Trace$|^关联任务$/.test(name))row[j]=String(row[j]).replace(/\d+$/,String(1100+i));
      if(/日期|有效期/.test(name))row[j]=name.includes('有效期')?'2027-'+String(1+i%12).padStart(2,'0')+'-28':'2026-11-'+String(1+i%7).padStart(2,'0');
      if(name==='时间'||name==='更新时间')row[j]='11月'+(1+i%7)+'日 '+String(8+i%9).padStart(2,'0')+':20';
      if(/版本/.test(name))row[j]='v'+(1+i%3)+'.'+(i%8)+'.0';
    });
    if(key==='employees')row[0]=SAMPLE_PEOPLE[i%12]+' · '+['运营','采购','质量','数据'][group%4];
    if(key==='tickets'){row[0]='CS-1107-'+String(70+i).padStart(4,'0');row[1]=['订单配送进度查询','会员积分到账咨询','发票申请进度','会员资料更新'][i%4];}
    if(key==='fulfillment'){row[0]='DO-1107-'+String(429+i).padStart(5,'0');row[2]=SAMPLE_STORES[i%12];}
    if(key==='devices'){row[0]='GZ-DEV-'+String(250+i);row[1]=SAMPLE_PEOPLE[i%12];}
    if(key==='credentials'){row[0]=['vault/model','vault/data','vault/tools'][i%3]+'/service-'+String(10+i);}
    if(key==='usage'){row[0]=DEMO.apps[i%DEMO.apps.length][0];}
    set.rows.push(row);
  }
}

Object.assign(PAGE_DATA,{
  D07:{fields:{Prompt名称:'门店经营日报',版本:'v2.5.0',用途:'生成有引用的经营摘要',模型:'企业通用语言模型',温度:0.2,变量:'store_name、report_date、sales_data',负责人:'李晓晴'},body:'# 角色\n你是 Senly 经营分析助手。\n\n# 任务\n依据 {{sales_data}} 生成 {{store_name}} 在 {{report_date}} 的经营摘要。\n\n# 输出要求\n列出指标、异常事项、来源与更新时间；缺失信息明确列为待核查。'},
  D08:{fields:{应用:'门店经营日报',发布版本:'v2.4.1',发布渠道:['员工工作空间','API','企业微信'],环境:['测试环境','生产环境'],服务身份:'svc-daily-report',授权范围:'广东运营中心',请求限额:120,凭证引用:'vault/apps/daily-report'},body:'{\n  "application_id": "app_daily_report",\n  "version": "2.4.1",\n  "inputs": {\n    "store_id": "GZ-TH-0248",\n    "report_date": "2026-11-07"\n  },\n  "response_mode": "streaming"\n}'},
  K09:{fields:{知识集合:'门店运营手册',资料版本:'v3.2',分段方式:['按章节','固定长度'],分段长度:512,重叠长度:64,索引模型:'bge-m3',重排模型:'bge-reranker',有效段数:'32',索引状态:'已完成'}},
  K10:{fields:{知识集合:'门店运营手册',检索方式:['混合检索','关键词检索','向量检索'],TopK:5,相似度阈值:0.65,授权范围:'广东运营中心'}},
  J05:{fields:{评估集:'经营日报准确性 v1.2',基准版本:'v2.4.1',候选版本:'v2.5.0',样本数:120,质量阈值:'95%',负责人:'李晓晴'}},
  F05:{fields:{流程:'门店日报生成 v2.4',Run:'RUN-1107-0842',节点:'查询经营指标',输入:'store_id=GZ-TH-0248',输出:'7 条有效记录',耗时:'240 ms',费用:'¥0.02',分支:'数据质量检查通过',运行状态:'已完成'}},
  S06:{fields:{资产:'门店经营分析',版本:'v2.4',格式:['JSON 配置','Markdown 文档'],包含依赖:true,包含凭证:false,导出范围:'配置、Prompt、依赖引用',接收工作空间:'广东运营工作空间'}}
});
const EDITOR_TYPES={D03:'markdown',D07:'markdown',D08:'json',T02:'json',N10:'javascript',S02:'markdown',S05:'rich',C03:'rich',C08:'rich',P08:'rich',B23:'rich',K03:'rich',K04:'rich',W13:'rich'};
const FLOW_SEED={nodes:[{id:'start',type:'circle',x:100,y:160,text:'开始'},{id:'query',type:'rect',x:280,y:160,text:'查询经营指标'},{id:'quality',type:'diamond',x:470,y:160,text:'数据有效？'},{id:'summary',type:'rect',x:660,y:90,text:'生成经营摘要'},{id:'human',type:'rect',x:660,y:270,text:'人工补充资料'},{id:'review',type:'rect',x:850,y:90,text:'运营主管复核'},{id:'finish',type:'circle',x:1040,y:90,text:'交付'}],edges:[{id:'e1',type:'polyline',sourceNodeId:'start',targetNodeId:'query'},{id:'e2',type:'polyline',sourceNodeId:'query',targetNodeId:'quality'},{id:'e3',type:'polyline',sourceNodeId:'quality',targetNodeId:'summary',text:'通过'},{id:'e4',type:'polyline',sourceNodeId:'quality',targetNodeId:'human',text:'补充'},{id:'e5',type:'polyline',sourceNodeId:'summary',targetNodeId:'review'},{id:'e6',type:'polyline',sourceNodeId:'review',targetNodeId:'finish'}]};
const DESKTOP_SCENARIOS={
  Y16:{app:'WPS 表格',title:'11月门店经营汇总.xlsx',purpose:'汇总门店销售并生成经营图表',steps:[['选择数据区域','选择 A1:E9，核对门店、销售额和统计日期。','sheet-data'],['计算汇总金额','在合计行使用 SUM，确认净销售额合计。','sheet-total'],['插入销售图表','选择柱形图，比较各门店净销售额。','sheet-chart'],['保存工作文件','保存文件，保留统计周期与数据来源。','sheet-save']]},
  Y17:{app:'ERP 门店补货',title:'ERP · 门店补货申请',purpose:'核对补货参数并保存申请草稿',steps:[['核对接收门店','确认门店为广州天河体育西店，检查当前业务账号。','erp-store'],['核对商品与数量','选择指定商品，核对批次、56 盒与批准数量。','erp-items'],['检查审批依据','核对 APP-1107-0248 与当前参数版本一致。','erp-approval'],['保存申请草稿','保存待人工复核的申请，不在本场景提交真实单据。','erp-save']]},
  Y18:{app:'剪映',title:'剪映 · 门店服务介绍',purpose:'整理素材、添加字幕并核对导出设置',steps:[['整理导入素材','选择门店介绍、服务台和片尾素材。','video-media'],['核对时间线','检查片段顺序与总时长，保留自然转场。','video-timeline'],['复核字幕','校对门店名称、服务信息与字幕时间。','video-caption'],['核对导出设置','选择 1080p、25 fps，并保存导出配置。','video-export']]},
  Y19:{app:'税务系统网页',title:'税务业务工作台 · test',purpose:'核对账期与材料，形成待专业复核的工作记录',steps:[['确认主体与账期','核对当前主体和 2026 年 10 月账期。','tax-period'],['检查材料清单','核对账单、凭证和核查表的版本及完整性。','tax-documents'],['核查金额来源','逐项检查金额与原业务资料一致，疑问交财务人员。','tax-values'],['保存核查记录','保存工作记录，由有权人员在原系统完成专业复核。','tax-save']]}
};
