'use strict';

/* Agent registry and versioned business skills for the third HTML revision. */
const SenlyProductV3 = (() => {
  const clone = value => JSON.parse(JSON.stringify(value));
  const text = value => String(value ?? '');
  const money = value => Math.round(Number(value) * 100) / 100;
  const role = () => typeof SenlyBusinessV2 !== 'undefined' ? SenlyBusinessV2.actor() : '李晓晴';
  const canConfigure = () => ['developer','governance'].includes(SenlyBusinessV2.context().workbench);
  const timestamp = () => new Intl.DateTimeFormat('sv-SE', {timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium'}).format(new Date());
  const uid = prefix => prefix + '-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2,6);
  const routes = new Set(['A01','A02','S01','S02','S03','S05','S06']);
  const agentSeeds = [
    {id:'daily-report',name:'门店经营日报',domain:'经营分析',owner:'李晓晴',version:'v2.4.1',icon:'chart-no-axes-combined',description:'汇总门店经营指标，整理波动原因与负责人待办。',systems:['ERP','经营 BI','企业微信'],entry:'经营看板侧栏 · 每日 08:00',channel:'页面侧栏 / 定时任务',target:'E01',skill:'daily-operations-report',prompt:'生成广东运营中心 11 月 7 日经营日报，列出需要跟进的门店与依据。',calls:[176,182,169,185,194,203,177],failures:[2,1,2,0,1,3,1],adopted:[164,172,159,175,181,190,165],cost:[121.4,128.6,117.3,129.5,139.1,145.7,125.9],latency:3.2,status:'运行中'},
    {id:'inventory',name:'库存异常助手',domain:'库存供应链',owner:'陈嘉宁',version:'v1.8.2',icon:'package',description:'识别店仓商品异常，生成可追溯的补货建议与待审申请。',systems:['ERP','WMS'],entry:'库存异常清单 · 商品行操作',channel:'行内操作 / 事件触发',target:'I01',skill:'replenishment-review',prompt:'核查当前门店库存异常，给出补货数量、计算依据与待确认事项。',calls:[131,148,139,142,155,136,135],failures:[1,2,1,1,3,1,1],adopted:[116,132,125,127,138,122,121],cost:[136.2,157.3,146.1,151.8,168.9,144.6,142.7],latency:4.7,status:'运行中'},
    {id:'knowledge',name:'门店知识助手',domain:'门店运营',owner:'周敏',version:'v3.2.0',icon:'book-open',description:'回答门店制度和操作问题，提供可打开的有效资料引用。',systems:['门店工作台','企业微信'],entry:'全局搜索 · 右侧问答栏',channel:'搜索框 / 对话组件',target:'W03',skill:'source-grounded-answer',prompt:'门店经营日报需要核对哪些内容，由谁确认？请附上当前有效资料来源。',calls:[472,501,489,513,506,498,489],failures:[3,4,2,3,4,2,3],adopted:[431,456,444,469,461,454,445],cost:[113.3,120.2,117.4,123.1,121.4,119.5,117.4],latency:1.8,status:'运行中'},
    {id:'pharmacy',name:'药师资料助手',domain:'药事服务',owner:'王静',version:'v2.1.0',icon:'shield-check',description:'按授权范围整理药事资料，保留原文位置与责任药师复核记录。',systems:['药事工作站','门店 POS'],entry:'药事资料页 · 资料核查',channel:'页面侧栏 / Service API',target:'P02',skill:'evidence-review',prompt:'整理本次药事资料核查清单，核对来源、版本与有效范围。',calls:[98,103,102,106,112,104,100],failures:[1,0,1,1,1,0,1],adopted:[89,94,93,98,103,95,92],cost:[49.0,51.5,51.0,53.0,56.0,52.0,50.0],latency:3.4,status:'运行中'},
    {id:'member-service',name:'会员服务助手',domain:'客户服务',owner:'刘欣',version:'v1.6.3',icon:'messages-square',description:'关联订单和服务政策，辅助客服起草答复并交回原会话。',systems:['CRM','在线客服'],entry:'订单详情 · 回复编辑区',channel:'对话组件 / Webhook',target:'C01',skill:'ticket-response',prompt:'处理工单 CS-20261107-0186，核对订单事实与服务政策，生成待确认的客服答复。',calls:[208,216,223,218,231,222,214],failures:[2,3,1,2,2,3,1],adopted:[189,197,204,199,210,204,196],cost:[62.4,64.8,66.9,65.4,69.3,66.6,64.2],latency:2.6,status:'运行中'},
    {id:'supplier-check',name:'采购资料核查',domain:'库存供应链',owner:'张文博',version:'v1.3.0',icon:'file-text',description:'检查供应商资料的齐备性与到期风险，生成责任人待办。',systems:['SRM','ERP'],entry:'供应商档案 · 资料核查',channel:'页面按钮 / 定时任务',target:'I13',skill:'supplier-qualification',prompt:'核查广州康源供应商的资质有效期，列出到期材料和处理责任人。',calls:[56,61,60,57,64,62,58],failures:[1,0,0,1,1,0,0],adopted:[51,55,55,53,58,57,54],cost:[30.8,33.6,33.0,31.4,35.2,34.1,31.9],latency:2.2,status:'运行中'},
    {id:'replenishment',name:'补货预测',domain:'库存供应链',owner:'陈嘉宁',version:'v2.0.0',icon:'layers',description:'结合销量、可用库存和在途量，形成待复核的补货计划。',systems:['WMS','ERP'],entry:'补货计划 · 建议数量',channel:'表单组件 / 定时任务',target:'I16',skill:'replenishment-review',prompt:'核对补货计划中的商品、数量、单位和库存快照，列出预算与交期约束。',calls:[84,91,87,94,96,92,88],failures:[1,1,1,1,2,1,1],adopted:[74,82,78,85,87,83,80],cost:[105.8,114.7,109.6,118.4,121.0,115.9,110.9],latency:5.1,status:'运行中'},
    {id:'staff-training',name:'岗位培训助手',domain:'门店运营',owner:'周敏',version:'v1.5.1',icon:'users',description:'按岗位推送课程、核对答卷并安排对应章节复训。',systems:['学习平台','企业微信'],entry:'课程页 · 学习问答与复训',channel:'对话组件 / Service API',target:'O02',skill:'staff-coaching',prompt:'给我安排门店开闭店操作复训，并说明需要重点掌握的内容。',calls:[116,122,128,123,129,126,118],failures:[1,0,1,1,0,1,1],adopted:[109,115,121,116,122,119,111],cost:[40.6,42.7,44.8,43.1,45.2,44.1,41.3],latency:2.1,status:'运行中'},
    {id:'reconciliation',name:'财务核对助手',domain:'财务管理',owner:'林悦',version:'v1.2.0',icon:'coins',description:'按账期比对业务单据与费用记录，定位差异并输出核查表。',systems:['ERP 财务','费控系统'],entry:'账期对账页 · 差异核查',channel:'页面侧栏 / 文件任务',target:'B19',skill:'reconciliation-review',prompt:'核对 2026 年 10 月广东运营中心的业务单据与结算记录，生成差异核查表。',calls:[38,43,41,45,44,43,42],failures:[0,1,0,0,1,0,0],adopted:[35,39,38,42,40,40,39],cost:[57.0,64.5,61.5,67.5,66.0,64.5,63.0],latency:4.1,status:'运行中'}
  ];
  const dep = (kind,name,version,page,access='读取') => ({kind,name,version,page,access});
  const input = (name,type,description,required=true) => ({name,type,description,required});
  const skillSeeds = [
    {
      slug:'daily-operations-report',name:'门店经营日报',description:'把同一组织、日期和指标口径的经营数据，整理为附来源的日报与负责人待办。',category:'经营分析',owner:'李晓晴',version:'v2.4.0',icon:'chart-no-axes-combined',agents:['daily-report'],
      triggers:['每天 08:00 的经营日报计划','员工要求生成或复核某门店、某日期的经营日报'],
      inputs:[input('store_name','string','门店或授权组织名称'),input('report_date','string','报表日期，YYYY-MM-DD'),input('net_sales','number','净销售额，单位元'),input('orders','number','成交订单数'),input('comparison_sales','number','同口径对比期净销售额'),input('source_version','string','经营数据快照版本')],
      outputs:[input('summary','object','净销售额、订单、客单价与同比结果'),input('followups','array','责任人、依据和待跟进事项'),input('citations','array','来源标识、版本和数据时点')],
      dependencies:[dep('工具','query_business_metrics','v2.3','T06'),dep('知识','经营指标口径手册','v1.8','K11'),dep('模板','门店经营日报.md','v2.1','S05')],
      steps:[['核对范围','确认组织授权、日期和指标版本；不把不同门店或不同统计周期拼接为同一结果。'],['获取经营事实','读取净销售额、成交订单及对比期数值，保留数据快照标识和更新时间。'],['计算变化','客单价按净销售额 ÷ 订单数计算；同比按（本期－对比期）÷ 对比期计算，零分母标记不可计算。'],['整理待办','把异常指标、待验证原因和责任人分开；来源没有提供原因时，列为待核查。'],['生成日报','按输出模板附上指标口径、引用与复核栏，将成果交由运营主管确认。']],
      constraints:['金额保留两位小数，比例保留一位；不同单位不得相加。','日报不自动调整库存或发送经营通知。','对比期缺失时不输出增长率；保留待补充项。'],
      references:[{name:'经营指标口径手册',version:'v1.8',locator:'第 2 章 · 净销售额与客单价',body:'净销售额使用已结算销售减退货的同口径值；订单数使用同一组织和日期的成交订单。'}],
      context:{scope:'广东运营中心',roles:['运营主管','门店负责人'],budget:1.5,sourcePolicy:'只使用指定统计日期与已登记的指标版本',retention:'经营结果保存 90 天，引用保留版本标识'},
      example:{input:{store_name:'广州天河体育西店',report_date:'2026-11-07',net_sales:86420,orders:1100,comparison_sales:76886.12,source_version:'ERP-SALES-20261107-1025'},expected:{net_sales:86420,orders:1100,average_order:78.56,change_percent:12.4}},
      template:'# {{store_name}}经营日报\n\n统计日期：{{report_date}}\n\n## 经营概览\n净销售额：¥{{net_sales}}\n成交订单：{{orders}} 笔\n客单价：¥{{average_order}}\n同比：{{change_percent}}\n\n## 待跟进事项\n{{followups}}\n\n## 数据依据\n{{citations}}\n\n复核人：________  复核时间：________'
    },
    {
      slug:'replenishment-review',name:'门店补货核查',description:'核对库存快照、商品单位、建议数量与审批参数，生成可复核的补货草稿。',category:'库存供应链',owner:'陈嘉宁',version:'v1.8.2',icon:'package',agents:['inventory','replenishment'],
      triggers:['库存异常记录需要形成补货建议','补货申请提交前需要核对参数与库存快照'],
      inputs:[input('store_name','string','接收门店'),input('product_name','string','商品名称'),input('product_id','string','商品主数据标识'),input('unit','string','最小库存或采购单位'),input('available','number','当前可用库存'),input('target_stock','number','目标库存'),input('in_transit','number','可在交期内使用的在途量'),input('unit_price','number','已确认单位价格'),input('source_version','string','库存快照版本')],
      outputs:[input('proposal','object','商品、门店、单位、数量、金额与参数版本'),input('checks','array','审批和执行前核验事项'),input('next_action','string','补充信息或提交复核')],
      dependencies:[dep('工具','get_inventory_snapshot','v1.4','T06'),dep('工具','create_replenishment_draft','v1.2','T09','生成草稿'),dep('规则','补货单位与审批规则','v3.1','N10')],
      steps:[['锁定业务对象','读取门店、商品 ID、批次、单位和来源版本，后续步骤沿用同一对象。'],['核对可用量','确认目标库存、可用库存与有效在途量；冻结或过期数量不计入可用库存。'],['计算建议','建议数量 = max(0, 目标库存－可用库存－有效在途量)，按包装约束记录需复核事项。'],['检查审批范围','比较批准参数与当前商品、门店、数量和版本；任一参数变化都需要重新复核。'],['生成待审草稿','输出计算依据、预计金额和资料版本；用户确认后进入原审批流程。']],
      constraints:['不把商品单位默认为“盒”，不直接用统一倍数推算金额。','提交回执未知时只查询原请求，禁止重新生成重复业务写入。','零建议数量意味着当前无需补货，不能自动修改为正数。'],
      references:[{name:'门店补货管理规范',version:'v3.1',locator:'第 4 章 · 补货建议与审批',body:'商品、门店、数量、单位与来源快照应保持一致；调整参数后保留历史审批并重新复核。'}],
      context:{scope:'广东运营中心 · 授权店仓',roles:['供应链专员','门店负责人'],budget:2,sourcePolicy:'使用本次请求绑定的库存快照；不复用其他门店的参数',retention:'申请、审批与回执按业务单据保存'},
      example:{input:{store_name:'佛山禅城祖庙店',product_name:'电子体温计',product_id:'SKU-100246',unit:'支',available:8,target_stock:30,in_transit:0,unit_price:30,source_version:'WMS-FSCC0032-20261107-1018'},expected:{quantity:22,unit:'支',amount:660,status:'待复核'}},
      template:'# 补货建议复核单\n\n门店：{{store_name}}\n商品：{{product_name}} / {{product_id}}\n来源：{{source_version}}\n\n## 建议参数\n数量：{{quantity}} {{unit}}\n预计金额：¥{{amount}}\n计算依据：{{formula}}\n\n## 审批检查\n{{checks}}\n\n复核意见：________'
    },
    {
      slug:'source-grounded-answer',name:'有据可查的门店问答',description:'在当前权限与生效版本内回答制度问题，逐条展示原文依据和无证据时的处理方式。',category:'知识服务',owner:'周敏',version:'v3.2.0',icon:'book-open',agents:['knowledge'],
      triggers:['门店员工询问制度、操作流程或岗位职责','用户要求解释某条制度或查看原文'],
      inputs:[input('question','string','需要回答的业务问题'),input('store_name','string','适用门店'),input('role','string','当前岗位'),input('document_version','string','知识发布版本')],
      outputs:[input('answer','string','有依据的回答或补充问题'),input('citations','array','文档、版本、原文位置与摘录'),input('evidence_status','string','证据充分 / 需要补充')],
      dependencies:[dep('知识','门店运营手册','v3.2','K11'),dep('工具','search_published_knowledge','v2.1','K10'),dep('规则','岗位与门店访问范围','v1.3','G04')],
      steps:[['理解问题','识别业务对象、门店和岗位；问题缺少范围时先补问。'],['约束检索','只检索已发布、生效且当前岗位可访问的资料，固定本次使用的版本。'],['核对证据','逐条确认片段与问题相关，并保留文档 ID、版本和原文位置。'],['组织回答','把结论与引用对应；对没有证据的内容明确列出待补充事项。'],['交付与反馈','允许用户打开原文、反馈引用问题或转交资料责任人。']],
      constraints:['未命中证据时不拼凑制度要求。','停用或过期资料不进入新回答；旧任务仍能查看其原引用。','不同门店或岗位的资料不跨范围拼接。'],
      references:[{name:'门店运营手册',version:'v3.2',locator:'第 12 页 · 经营日报复核',body:'经营日报需核对销售、退货、客流与库存记录，由运营主管复核后归档。'}],
      context:{scope:'当前授权门店',roles:['门店员工','门店负责人'],budget:0.8,sourcePolicy:'仅使用当前生效的发布版本与可访问片段',retention:'会话保留 30 天，原文引用按版本保留'},
      example:{input:{question:'经营日报需要核对什么，由谁确认？',store_name:'广州天河体育西店',role:'门店负责人',document_version:'v3.2'},expected:{evidence_status:'证据充分',citation_version:'v3.2',location:'第 12 页 · 经营日报复核'}},
      template:'# {{question}}\n\n## 回答\n{{answer}}\n\n## 原文依据\n{{citations}}\n\n## 待补充事项\n{{followups}}'
    },
    {
      slug:'ticket-response',name:'客户工单答复',description:'核对订单事实、用户诉求和当前服务政策，形成可修改、可复核的客服答复草稿。',category:'客户服务',owner:'刘欣',version:'v1.6.3',icon:'messages-square',agents:['member-service'],
      triggers:['客服在工单或订单页面点击“生成答复”','收到客户咨询，需要整理事实并转交处理'],
      inputs:[input('ticket_id','string','原渠道工单编号'),input('customer_request','string','客户诉求'),input('order_id','string','订单编号'),input('order_status','string','原系统订单状态'),input('policy_version','string','本次生效的服务政策版本')],
      outputs:[input('reply_draft','string','待客服确认的答复'),input('facts','array','订单与服务事实'),input('handoff','object','需跨岗处理时的接收人和期限')],
      dependencies:[dep('工具','get_order_status','v2.0','T06'),dep('知识','会员服务政策','v2.4','K11'),dep('工具','create_service_handoff','v1.1','C13','创建待办')],
      steps:[['关联工单','确认工单、客户诉求与订单对应关系，不使用其他客户的订单事实。'],['读取当前事实','取得订单状态、发货或签收时点，并记录查询时间。'],['匹配政策','使用本次渠道与业务类型适用的政策版本，缺少资料时先补充。'],['起草答复','先回应诉求，再说明已核实事实和下一步；没有原系统凭证时不承诺退款已完成。'],['确认与转交','由客服确认接收对象与文本，跨岗事项保留原工单关联和接收回执。']],
      constraints:['写回原渠道前必须确认接收对象与答复文本。','答复草稿不改变订单、退款或赔付状态。','订单事实变更后重新核对草稿。'],
      references:[{name:'会员服务政策',version:'v2.4',locator:'第 3 章 · 物流咨询与工单转交',body:'核实订单当前状态后向客户说明进度；需要物流岗位核查时，记录工单、订单、诉求与承接岗位。'}],
      context:{scope:'客服授权工单与订单',roles:['客服专员','客服主管'],budget:1,sourcePolicy:'以原订单最新状态和渠道适用政策为准',retention:'客户文本按工单归档，不写入个人长期记忆'},
      example:{input:{ticket_id:'CS-20261107-0186',customer_request:'包裹还没有收到，希望核查配送进度',order_id:'SO-20261105-2098',order_status:'已发货，等待物流更新',policy_version:'v2.4'},expected:{status:'待客服确认',ticket_id:'CS-20261107-0186',requires_handoff:true}},
      template:'# 客服答复草稿\n\n工单：{{ticket_id}}\n订单：{{order_id}}\n\n## 已核实事实\n{{facts}}\n\n## 答复正文\n{{reply_draft}}\n\n## 后续处理\n{{handoff}}\n\n确认接收对象：________'
    },
    {
      slug:'reconciliation-review',name:'账期单据对账',description:'按账期与原业务编号逐项比对金额，输出差异明细和责任人核查表。',category:'财务管理',owner:'林悦',version:'v1.2.0',icon:'coins',agents:['reconciliation'],
      triggers:['财务在账期对账页发起差异核查','业务单据与结算记录金额不一致，需要定位原因'],
      inputs:[input('period','string','所属账期，YYYY-MM'),input('organization','string','核对组织'),input('currency','string','币种'),input('business_rows','array','原业务编号与金额'),input('settlement_rows','array','同编号结算金额')],
      outputs:[input('summary','object','业务总额、结算总额与差额'),input('differences','array','逐单差额、缺单和待核查原因'),input('review_status','string','待财务复核')],
      dependencies:[dep('工具','read_business_vouchers','v1.2','T06'),dep('工具','read_settlement_ledger','v1.1','T06'),dep('模板','账期差异核查表.md','v1.2','S05')],
      steps:[['统一核对范围','固定组织、账期和币种；不同币种分别核对，不擅自折算。'],['对齐原业务编号','按原业务编号连接业务单据与结算记录；重复编号先列异常。'],['逐单计算差异','逐单计算业务金额减结算金额，分别列出差额、业务侧缺单、结算侧缺单。'],['汇总与定位','汇总总额和差异笔数；原因必须由原凭证支持，尚不明确的标记待核查。'],['输出核查表','保留原编号、金额、币种、账期与责任人，交财务复核。']],
      constraints:['不得只比较两个总数后宣称对账完成。','不自动调整账务或生成付款。','业务编号重复、账期缺失或币种不一致时停止结论性汇总。'],
      references:[{name:'账期对账作业规范',version:'v1.2',locator:'第 2 章 · 逐单核对',body:'对账以原业务编号逐项对应为依据，缺单与金额差异分别记录，由责任岗位复核。'}],
      context:{scope:'广东运营中心 · 财务授权账期',roles:['财务专员','财务主管'],budget:3,sourcePolicy:'业务表与结算表使用同一账期、组织和币种',retention:'按财务核查记录保存原文件与结果版本'},
      example:{input:{period:'2026-10',organization:'广东运营中心',currency:'CNY',business_rows:[{id:'SO-1001',amount:86420},{id:'SO-1002',amount:26840},{id:'SO-1003',amount:15200}],settlement_rows:[{id:'SO-1001',amount:86420},{id:'SO-1002',amount:26740},{id:'SO-1003',amount:15200}]},expected:{business_total:128460,settlement_total:128360,difference:100,difference_count:1}},
      template:'# {{organization}}账期差异核查表\n\n账期：{{period}}\n币种：{{currency}}\n\n## 核对汇总\n业务金额：{{business_total}}\n结算金额：{{settlement_total}}\n差额：{{difference}}\n\n## 差异明细\n{{differences}}\n\n核查责任人：________\n处理依据：________'
    },
    {
      slug:'staff-coaching',name:'岗位学习与复训',description:'按岗位和课程版本组织学习内容，核对答卷并把错误题目对应到复训章节。',category:'门店运营',owner:'周敏',version:'v1.5.1',icon:'users',agents:['staff-training'],
      triggers:['员工需要学习岗位课程或复习某项操作','提交答卷后需要查看评分依据与复训建议'],
      inputs:[input('course','string','课程名称'),input('employee_role','string','员工岗位'),input('answer','string','本次答案；未答题可留空',false),input('course_version','string','课程版本')],
      outputs:[input('learning_plan','array','章节、重点和练习要求'),input('score','number','已提交答案的得分；未作答为空'),input('retraining','array','错题对应章节与复训要求')],
      dependencies:[dep('知识','门店开闭店操作','v2.1','O03'),dep('规则','岗位题库与评分表','v2.1','O04'),dep('模板','岗位复训清单.md','v1.1','S05')],
      steps:[['核对岗位与课程','确认所选课程适用于当前岗位，固定课程与题库版本。'],['整理学习重点','按章节给出要掌握的操作顺序、责任人和记录要求。'],['核对应答','使用当前题目与评分依据逐项判断，未作答不产生得分。'],['关联复训章节','错误答案对应到具体章节，保留原答卷记录和本次评分依据。'],['安排下一步','已掌握进入下一课程；需要复训则回到对应章节，再提交新答卷。']],
      constraints:['每门课程使用自身题库，不共享固定答案和分数。','学习进度、答卷成绩和业务采用分别统计。','修改答案生成新答卷，不覆盖旧答卷。'],
      references:[{name:'门店开闭店操作',version:'v2.1',locator:'第四章 · 营业数据核对',body:'营业结束后由门店负责人复核经营日报，确认来源与统计日期一致后归档。'}],
      context:{scope:'员工所属门店与岗位',roles:['门店员工','门店负责人'],budget:1,sourcePolicy:'课程、题库、答案和评分依据按同一发布版本读取',retention:'保留答卷版本与复训完成记录'},
      example:{input:{course:'门店开闭店操作',employee_role:'门店员工',answer:'任意访客',course_version:'v2.1'},expected:{score:0,retraining_required:true,chapter:'第四章 · 营业数据核对'}},
      template:'# {{course}}复训清单\n\n适用岗位：{{employee_role}}\n课程版本：{{course_version}}\n\n## 学习重点\n{{learning_plan}}\n\n## 本次答卷\n得分：{{score}}\n依据：{{evidence}}\n\n## 复训安排\n{{retraining}}'
    },
    {
      slug:'supplier-qualification',name:'供应商资质到期核查',description:'核对供应商资料清单和有效期，逐份标记缺失、已到期与即将到期的材料。',category:'库存供应链',owner:'张文博',version:'v1.3.0',icon:'file-text',agents:['supplier-check'],
      triggers:['供应商资料更新或采购前核查','每天扫描未来 30 天将到期的资质材料'],
      inputs:[input('supplier','string','供应商名称'),input('as_of','string','核查日期'),input('documents','array','资料名称、原编号及有效期')],
      outputs:[input('checks','array','逐份材料的有效状态与剩余天数'),input('followups','array','待更新材料、责任人与期限'),input('status','string','待补齐 / 待更新 / 当前有效')],
      dependencies:[dep('工具','get_supplier_documents','v1.3','T06'),dep('知识','采购资料清单','v2.2','K11'),dep('工具','create_procurement_issue','v1.0','C10','创建待办')],
      steps:[['读取原档案','绑定供应商编号、资料原编号和当前版本。'],['核对必需材料','对照适用采购资料清单，单独列出缺失项。'],['计算有效期','按核查日期计算剩余天数，区分已到期、30 天内到期和当前有效。'],['安排更新','按资料责任人创建待办，保留原材料与更新要求。'],['交回采购岗位','输出核查结果，由采购岗位决定后续准入与采购操作。']],
      constraints:['缺少有效期的材料不能自动视为长期有效。','资料更新不覆盖此前采购业务的原引用。','核查结果不自动批准供应商准入。'],
      references:[{name:'采购资料清单',version:'v2.2',locator:'附件 1 · 供应商资料有效期',body:'对需定期更新的材料登记原编号、有效期及责任人，过期与缺失材料分别处理。'}],
      context:{scope:'广东采购中心授权供应商',roles:['采购专员','质量管理'],budget:1,sourcePolicy:'以供应商档案原材料和登记有效期为准',retention:'保留核查日期、原资料版本与更新回执'},
      example:{input:{supplier:'广州康源供应商',as_of:'2026-11-07',documents:[{id:'DOC-KY-001',name:'经营资质',valid_until:'2027-05-31'},{id:'DOC-KY-002',name:'年度授权文件',valid_until:'2026-11-25'},{id:'DOC-KY-003',name:'质量协议',valid_until:'2026-10-31'}]},expected:{expired:1,expiring:1,status:'待更新'}},
      template:'# {{supplier}}资质核查\n\n核查日期：{{as_of}}\n\n## 材料状态\n{{checks}}\n\n## 待更新资料\n{{followups}}\n\n责任人：________\n复核意见：________'
    },
    {
      slug:'evidence-review',name:'药事资料来源核查',description:'整理已授权的资料清单、版本、原文位置与范围，形成责任药师的资料复核包。',category:'药事服务',owner:'王静',version:'v2.1.0',icon:'shield-check',agents:['pharmacy'],
      triggers:['药师需要核对一组资料的版本与适用范围','收到资料整理任务，需要标出缺失来源或待更新版本'],
      inputs:[input('request_id','string','资料请求编号'),input('purpose','string','资料使用目的'),input('documents','array','资料名称、发布版本、原文位置和有效状态')],
      outputs:[input('evidence_pack','array','逐份资料的版本与原文位置'),input('gaps','array','缺失来源或无效资料'),input('review_owner','string','责任药师')],
      dependencies:[dep('知识','已审核药事资料库','v2.1','K11'),dep('工具','get_published_evidence','v1.4','T08'),dep('模板','资料来源核查表.md','v1.2','S05')],
      steps:[['确认用途与范围','核对资料请求编号、使用目的与当前岗位可访问范围。'],['整理发布版本','读取已审核资料的发布版本，不用编辑草稿替代正式来源。'],['定位原文','每条资料保留原文位置，无法定位的材料列为缺口。'],['标记待复核项','分别记录过期、停用、缺少版本和缺少原文位置的资料。'],['交付复核包','输出资料表与待补齐清单，交责任药师核对。']],
      constraints:['资料整理结果不替代责任药师的专业判断。','不根据缺失资料生成具体用药结论。','不把未审核正文列为当前有效依据。'],
      references:[{name:'药事资料管理规范',version:'v2.1',locator:'第 2 章 · 来源与版本',body:'资料使用时保留当前发布版本、适用范围和原文位置，未审核资料不作为正式来源。'}],
      context:{scope:'药事岗位授权资料',roles:['药师','药事管理'],budget:1.5,sourcePolicy:'只读已审核、有效且有原文位置的资料',retention:'资料核查结果关联原请求及来源版本'},
      example:{input:{request_id:'PH-20261107-0032',purpose:'核查本次资料的来源与版本',documents:[{name:'门店药事服务流程',version:'v2.1',locator:'第 3 章',status:'有效'},{name:'资料交付核对表',version:'v1.4',locator:'附件 2',status:'有效'},{name:'历史补充材料',version:'v0.9',locator:'',status:'待更新'}]},expected:{usable:2,gaps:1,review_owner:'王静'}},
      template:'# 药事资料来源核查表\n\n请求编号：{{request_id}}\n用途：{{purpose}}\n\n## 来源资料\n{{evidence_pack}}\n\n## 待补齐事项\n{{gaps}}\n\n责任药师：{{review_owner}}\n复核记录：________'
    }
  ];

  function skillMarkdown(s) {
    return `---\nname: ${s.slug}\ndescription: ${s.description}\nversion: ${s.version}\nowner: ${s.owner}\n---\n\n# ${s.name}\n\n${s.description}\n\n## 何时使用\n${s.triggers.map(x=>'- '+x).join('\n')}\n\n## 输入\n${s.inputs.map(x=>`- \`${x.name}\` · ${x.type} · ${x.required?'必填':'选填'}：${x.description}`).join('\n')}\n\n## 执行步骤\n${s.steps.map(([name,body],i)=>`${i+1}. **${name}**：${body}`).join('\n')}\n\n## 输出\n${s.outputs.map(x=>`- \`${x.name}\`：${x.description}`).join('\n')}\n\n## 处理边界\n${s.constraints.map(x=>'- '+x).join('\n')}\n\n## 依赖资产\n${s.dependencies.map(x=>`- ${x.kind}：${x.name} ${x.version} · ${x.access}`).join('\n')}\n\n## 验收要点\n- 输出对应当前输入和来源版本。\n- 必填项缺失时指出待补充字段。\n- 生成结果与业务写入分开，需确认的操作保留复核入口。\n\n## 配套文件\n- references/business-rules.md\n- templates/result.md\n- examples/input.json\n- examples/output.json\n`;
  }
  function makeSkill(seed) {
    const current={...clone(seed),instructions:skillMarkdown(seed)};
    const parts=seed.version.slice(1).split('.').map(Number);parts[2]=Math.max(0,parts[2]-1);
    let previous='v'+parts.join('.');if(previous===seed.version)previous='v'+parts[0]+'.'+Math.max(0,parts[1]-1)+'.0';
    const old={...clone(current),version:previous};old.instructions=skillMarkdown(old);
    return {slug:seed.slug,releases:[{...old,releasedAt:'2026-10-21 16:30',changeNote:'整理业务步骤、输入输出与资料引用。'},{...current,releasedAt:'2026-11-06 18:30',changeNote:'补齐异常处理、版本绑定与结果复核。'}],draft:null,history:[],trialHistory:[]};
  }
  function state() {
    if(!saved.productV3 || saved.productV3.schemaVersion!==1) saved.productV3={schemaVersion:1,agentId:'daily-report',agentTab:'overview',agentDomain:'全部',agentSearch:'',period:'7d',skillId:'daily-operations-report',skillCategory:'全部',skillSearch:'',skillVersion:null,skillFile:'SKILL.md',skills:Object.fromEntries(skillSeeds.map(s=>[s.slug,makeSkill(s)])),integrations:{},bindings:{},agentExtraRuns:{},chatContext:null,imports:[],trial:null};
    return saved.productV3;
  }
  function registerAssets(bundle){
    const data=state();
    for(const value of bundle.skills||[]){if(!skillSeeds.some(s=>s.slug===value.slug))skillSeeds.push(clone(value));if(!Object.hasOwn(data.skills,value.slug))data.skills[value.slug]=makeSkill(value);}
    for(const value of bundle.agents||[]){if(!data.skills[value.skill])throw new Error('智能体缺少绑定技能：'+value.id);if(!agentSeeds.some(a=>a.id===value.id))agentSeeds.push(clone(value));}
  }
  function currentAgent(id=state().agentId) {const base=agentSeeds.find(a=>a.id===id)||agentSeeds[0];return {...clone(base),...clone(state().integrations[base.id]||{})};}
  function record(slug=state().skillId){return state().skills[slug]||state().skills[Object.keys(state().skills)[0]];}
  function snapshot(slug=state().skillId,version=state().skillVersion){const r=record(slug);if(version==='draft'&&r.draft)return r.draft;return r.releases.find(s=>s.version===version)||r.releases[r.releases.length-1]||r.draft;}
  function skillStatus(r){return r.releases.length?(r.draft?'有草稿':'已发布'):'草稿';}
  function agentSummary(agent,period=state().period){const from=period==='today'?6:0,sum=a=>a.slice(from).reduce((s,v)=>s+v,0),calls=sum(agent.calls),failures=sum(agent.failures),adopted=sum(agent.adopted),cost=money(sum(agent.cost));return {calls,failures,success:calls-failures,successRate:calls?((calls-failures)/calls*100).toFixed(1):'—',adopted,adoptionRate:calls?(adopted/calls*100).toFixed(1):'—',cost};}
  function agents(){return agentSeeds.map(a=>{const item=currentAgent(a.id);return {...item,summary:agentSummary(item)};});}
  function skills(){return Object.values(state().skills).map(r=>{const s=snapshot(r.slug,r.releases.at(-1)?.version||'draft');return {...clone(s),status:skillStatus(r),hasDraft:!!r.draft};});}
  function safeRoute(id,params={}) {const query=new URLSearchParams(params).toString();return '#'+id+(query?'?'+query:'');}
  function navigateTo(id,params={}) {const href=safeRoute(id,params);if(dialog.open)dialog.close();if(location.hash===href)render();else location.hash=href;}
  function openAgent(id){if(!agentSeeds.some(a=>a.id===id))return;state().agentId=id;state().agentTab='overview';persist();navigateTo('A02',{agent:id});}
  function openSkill(id,version=null){if(!state().skills[id])return;state().skillId=id;state().skillVersion=version;state().skillFile='SKILL.md';persist();navigateTo('S02',{skill:id,...(version?{version}:{})});}
  function parseSelection(id){
    const q=new URLSearchParams((location.hash.split('?')[1]||''));
    const unavailable=(label,value,target)=>`<div class="product-v3" data-product-route-error><section class="panel panel-pad"><h1>${esc(label)}不可用</h1><p>当前地址中的${esc(label)}不存在或已不可访问，请从目录重新选择。</p><p class="caption">${esc(value)}</p>${actionLink(target==='A01'?'返回智能体目录':'返回 Skill 目录',target)}</section></div>`;
    if(id==='A02'&&q.has('agent')){const agentId=q.get('agent');if(!agentSeeds.some(a=>a.id===agentId))return unavailable('智能体',agentId,'A01');state().agentId=agentId;}
    if(id[0]==='S'){
      const slug=q.has('skill')?q.get('skill'):state().skillId;
      if(q.has('skill')&&!Object.hasOwn(state().skills,slug))return unavailable('Skill',slug,'S01');
      const r=state().skills[slug];
      if(q.has('version')){const v=q.get('version');if(!r||!((v==='draft'&&r.draft)||r.releases.some(x=>x.version===v)))return unavailable('Skill 版本',slug+' / '+v,'S01');}
      if(q.has('skill')){const changed=state().skillId!==slug;state().skillId=slug;if(changed)state().skillVersion=null;}
      if(q.has('version'))state().skillVersion=q.get('version');
    }
    return null;
  }
  function boundAgents(slug){return agentSeeds.filter(a=>(state().bindings[a.id]||[a.skill]).includes(slug));}
  function runAgentId(r){if(r.agentId)return r.agentId;if(/采购需求预测|补货预测/.test(r.title))return'replenishment';if(/供应商|采购资料/.test(r.title))return'supplier-check';return agentSeeds.find(a=>a.name===r.app)?.id||null;}
  function runsFor(agent){return Object.values(SenlyBusinessV2.state().runs).filter(r=>runAgentId(r)===agent.id).sort((a,b)=>b.createdAt.localeCompare(a.createdAt));}
  function formatCurrency(n){return '¥'+Number(n).toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});}
  function button(label,action,primary=false,attrs=''){return `<button type="button" class="button${primary?' primary':''}" data-product-action="${action}" ${attrs}>${esc(label)}</button>`;}
  function actionLink(label,id,params={},cls='button'){return `<a class="${cls}" href="${safeRoute(id,params)}">${esc(label)}</a>`;}
  function field(label,name,value='',type='text',attrs=''){return `<label class="field">${esc(label)}<input type="${type}" name="${name}" value="${esc(value)}" ${attrs}></label>`;}
  function select(label,name,options,value){return `<label class="field">${esc(label)}<select name="${name}">${options.map(x=>`<option value="${esc(x)}" ${x===value?'selected':''}>${esc(x)}</option>`).join('')}</select></label>`;}
  function tabs(items,current,action){return `<nav class="section-nav product-tabs" aria-label="当前对象功能">${items.map(([id,name])=>`<button class="section-link ${id===current?'selected':''}" data-product-action="${action}" data-value="${id}" ${id===current?'aria-current="page"':''}>${esc(name)}</button>`).join('')}</nav>`;}
  function productHeader(title,subtitle,actions=''){return head(title,actions)+`<p class="product-page-intro">${esc(subtitle)}</p>`;}

  function validateInput(skill,value){
    const errors=[];
    if(!value||typeof value!=='object'||Array.isArray(value))return['输入应为 JSON 对象'];
    for(const item of skill.inputs){const v=value[item.name];if(v===undefined||v===null||v===''){if(item.required)errors.push(item.name+'：请补充'+item.description);continue;}
      if(item.type==='number'&&(!Number.isFinite(v)||v<0))errors.push(item.name+'：需要大于或等于 0 的数字');
      if(item.type==='string'&&typeof v!=='string')errors.push(item.name+'：需要文本');
      if(item.type==='array'&&!Array.isArray(v))errors.push(item.name+'：需要数组');
      if(item.type==='object'&&(!v||typeof v!=='object'||Array.isArray(v)))errors.push(item.name+'：需要对象');
      if(item.type==='integer'&&!Number.isInteger(v))errors.push(item.name+'：需要整数');
      if(item.type==='boolean'&&typeof v!=='boolean')errors.push(item.name+'：需要布尔值');
    }
    return errors;
  }
  function evaluateSkill(skill,value){
    const errors=validateInput(skill,value);if(errors.length)return{status:'需要补充',errors,output:null};
    if(typeof SenlyTechnicalV8!=='undefined'){const result=SenlyTechnicalV8.evaluateSkill(skill,value);if(result)return result;}
    const citation=(name,version,location)=>({name,version,location});let output;
    if(skill.slug==='daily-operations-report'){
      const average=value.orders?money(value.net_sales/value.orders):null,change=value.comparison_sales?Math.round((value.net_sales-value.comparison_sales)/value.comparison_sales*1000)/10:null;
      output={store_name:value.store_name,report_date:value.report_date,net_sales:value.net_sales,orders:value.orders,average_order:average,change_percent:change,followups:[{owner:'门店负责人',action:change===null?'补充同口径对比期数值':change<0?'核对客流、活动和缺货情况后补充波动原因':'复核来源与统计口径后归档日报',reason:change===null?'对比期为零或缺失，暂不计算增长率':`净销售额较对比期${change<0?'下降':'增长'} ${Math.abs(change)}%`}],citations:[citation('ERP 销售结算',value.source_version,'净销售额 / 成交订单')],review_status:'待运营主管复核'};
    } else if(skill.slug==='replenishment-review'){
      const quantity=Math.max(0,Math.ceil(value.target_stock-value.available-value.in_transit));
      output={store_name:value.store_name,product_name:value.product_name,product_id:value.product_id,source_version:value.source_version,quantity,unit:value.unit,amount:money(quantity*value.unit_price),formula:`max(0, ${value.target_stock} − ${value.available} − ${value.in_transit}) = ${quantity}`,checks:['核对当前库存快照与商品单位','复核包装、交期与预算约束','审批通过后核验同一版本参数'],status:quantity?'待复核':'当前无需补货',next_action:quantity?'生成申请草稿并提交复核':'保留核查记录'};
    } else if(skill.slug==='source-grounded-answer'){
      const relevant=/经营|日报|报表|运营主管/.test(value.question),ref=skill.references[0],allowed=skill.context.roles.includes(value.role)&&value.document_version===ref.version;
      output={question:value.question,store_name:value.store_name,evidence_status:!allowed?'访问或版本需确认':relevant?'证据充分':'需要补充',answer:!allowed?'请核对当前岗位、门店范围与知识发布版本。':relevant?ref.body:'当前资料未提供该问题的直接依据，请补充制度名称或转交资料负责人。',citations:allowed&&relevant?[citation(ref.name,ref.version,ref.locator)]:[],followups:allowed&&relevant?[]:['补充适用资料与范围后重新检索']};
    } else if(skill.slug==='ticket-response'){
      output={ticket_id:value.ticket_id,order_id:value.order_id,status:'待客服确认',facts:[`客户诉求：${value.customer_request}`,`订单状态：${value.order_status}`,`服务政策：${value.policy_version}`],reply_draft:`您好，我们已收到您关于“${value.customer_request}”的反馈。已核对订单 ${value.order_id}，当前状态为“${value.order_status}”。我们会将需要进一步核查的事项交由对应岗位跟进，有新进展后在本会话回复您。`,requires_handoff:true,handoff:{team:'物流服务岗位',source_ticket:value.ticket_id,action:'核查配送进度并回传工单'},sent:false};
    } else if(skill.slug==='reconciliation-review'){
      const rows=[...value.business_rows,...value.settlement_rows];
      if(rows.some(r=>!r||typeof r.id!=='string'||!r.id.trim()||typeof r.amount!=='number'||!Number.isFinite(r.amount)))return{status:'需要补充',errors:['每条单据需要原业务 id 和有效 amount 数值'],output:null};
      if(new Set(value.business_rows.map(r=>r.id)).size!==value.business_rows.length||new Set(value.settlement_rows.map(r=>r.id)).size!==value.settlement_rows.length)return{status:'需要核查',errors:['存在重复业务编号，请先核对原单据，避免合并或重复计数'],output:null};
      const business=new Map(value.business_rows.map(r=>[r.id,r.amount])),settlement=new Map(value.settlement_rows.map(r=>[r.id,r.amount]));
      const differences=[...new Set([...business.keys(),...settlement.keys()])].flatMap(id=>{const b=business.get(id),s=settlement.get(id),difference=money((b||0)-(s||0));return b===undefined||s===undefined||difference!==0?[{id,business_amount:b??null,settlement_amount:s??null,difference,reason:b===undefined?'业务侧缺单':s===undefined?'结算侧缺单':'金额不一致，待原凭证核查'}]:[];});
      const total=arr=>money(arr.reduce((sum,r)=>sum+r.amount,0));output={period:value.period,organization:value.organization,currency:value.currency,business_total:total(value.business_rows),settlement_total:total(value.settlement_rows),difference:money(total(value.business_rows)-total(value.settlement_rows)),difference_count:differences.length,differences,review_status:'待财务复核'};
    } else if(skill.slug==='staff-coaching'){
      const quiz=SenlyDomain.quizFor(value.course);if(!quiz||quiz.version!==value.course_version)return{status:'需要补充',errors:['未找到当前课程与版本对应的题库，请重新选择课程或版本'],output:null};
      const answered=!!value.answer,correct=answered&&value.answer===quiz.correctAnswer;
      output={course:value.course,employee_role:value.employee_role,course_version:value.course_version,learning_plan:[{chapter:quiz.evidence,focus:'核对业务顺序、责任人和记录要求',practice:quiz.question}],score:answered?(correct?100:0):null,retraining_required:answered&&!correct,retraining:answered&&!correct?[{chapter:quiz.evidence,action:'复习对应章节，核对正确操作后重新提交答卷'}]:[],evidence:quiz.evidence,chapter:quiz.evidence.split(' · ').slice(1).join(' · '),status:answered?(correct?'本题通过':'需要复训'):'待学习与作答'};
    } else if(skill.slug==='supplier-qualification'){
      const at=Date.parse(value.as_of+'T00:00:00+08:00');if(!Number.isFinite(at))return{status:'需要补充',errors:['核查日期格式应为 YYYY-MM-DD'],output:null};
      const checks=value.documents.map(d=>{const end=d.valid_until?Date.parse(d.valid_until+'T23:59:59+08:00'):NaN,days=Number.isFinite(end)?Math.floor((end-at)/86400000):null;return{id:text(d.id),name:text(d.name),valid_until:d.valid_until||null,remaining_days:days,status:days===null?'缺少有效期':days<0?'已到期':days<=30?'即将到期':'当前有效'};});
      const followups=checks.filter(d=>d.status!=='当前有效').map(d=>({document:d.name,status:d.status,owner:'张文博',action:d.status==='缺少有效期'?'补充原资料和有效期':'联系供应商更新材料'}));
      output={supplier:value.supplier,as_of:value.as_of,checks,expired:checks.filter(d=>d.status==='已到期').length,expiring:checks.filter(d=>d.status==='即将到期').length,followups,status:followups.length?'待更新':'当前有效'};
    } else if(skill.slug==='evidence-review'){
      const usable=d=>d.status==='有效'&&!!d.version&&!!d.locator,evidence_pack=value.documents.filter(usable).map(d=>({name:d.name,version:d.version,location:d.locator})),gaps=value.documents.filter(d=>!usable(d)).map(d=>({name:d.name,reason:!d.version?'缺少版本':!d.locator?'缺少原文位置':'资料需要更新'}));
      output={request_id:value.request_id,purpose:value.purpose,evidence_pack,usable:evidence_pack.length,gaps,review_owner:skill.owner,status:gaps.length?'待补齐资料':'待药师复核'};
    } else return {status:'待执行配置',errors:['已读取技能资产，请在应用编排中配置对应执行节点后运行。'],output:null};
    return{status:'已生成结果',errors:[],output};
  }
  function saveDraft(slug,changes){
    const r=record(slug),base=snapshot(slug,r.draft?'draft':null),next={...clone(base),...clone(changes)};
    next.slug=r.slug;next.revision=(r.draft?.revision||0)+1;next.updatedAt=timestamp();next.updatedBy=role();next.baseVersion=r.releases.at(-1)?.version||null;
    if(!next.instructions?.trim())throw new Error('SKILL.md 不能为空');
    if(!/^---\s*\n[\s\S]*?\n---/.test(next.instructions))throw new Error('SKILL.md 需要保留 name、description 的 YAML 头部');
    const name=next.instructions.match(/^name:\s*(.+)$/m)?.[1].trim();if(name!==r.slug)throw new Error('技能 name 必须与当前资产标识一致：'+r.slug);
    if(!/^description:\s*\S.+$/m.test(next.instructions))throw new Error('请填写技能 description');
    if(r.draft)r.history.unshift(clone(r.draft));r.draft=next;state().skillVersion='draft';persist();return clone(next);
  }
  function runTrial(slug,value){const s=snapshot(slug),result=evaluateSkill(s,value),trial={id:uid('TRIAL'),slug,version:state().skillVersion==='draft'?'draft-r'+s.revision:s.version,at:timestamp(),input:clone(value),...result};record(slug).trialHistory.unshift(trial);record(slug).trialHistory=record(slug).trialHistory.slice(0,20);state().trial=trial;persist();return clone(trial);}
  function packageFor(slug=state().skillId){const s=snapshot(slug);return{schema_version:'senly.skill/v1',exported_at:timestamp(),skill:clone(s),files:filesFor(s)};}
  function filesFor(s){return {'SKILL.md':s.instructions,'references/business-rules.md':`# ${s.name} · 业务依据\n\n`+s.references.map(r=>`## ${r.name} ${r.version}\n\n原文位置：${r.locator}\n\n${r.body}`).join('\n\n')+'\n\n## 处理边界\n'+s.constraints.map(c=>'- '+c).join('\n'),'templates/result.md':s.template,'examples/input.json':JSON.stringify(s.example.input,null,2),'examples/output.json':JSON.stringify(evaluateSkill(s,s.example.input).output||s.example.expected,null,2)};}
  function validatePackage(value){
    if(!value||value.schema_version!=='senly.skill/v1'||!value.skill)throw new Error('请选择 senly.skill/v1 格式的技能资产包');
    const s=value.skill;
    if(!/^[a-z][a-z0-9-]{2,63}$/.test(s.slug||'')||['constructor','prototype','__proto__'].includes(s.slug))throw new Error('技能标识需由小写字母、数字和连字符组成');
    if(!/^v\d+\.\d+\.\d+$/.test(s.version||''))throw new Error('版本格式应为 v主版本.次版本.修订号');
    for(const key of ['name','description','category','owner','instructions','template'])if(typeof s[key]!=='string'||!s[key].trim())throw new Error('缺少资产字段：'+key);
    if(!/^---\s*\n[\s\S]*?\n---/.test(s.instructions)||s.instructions.match(/^name:\s*(.+)$/m)?.[1].trim()!==s.slug||!/^description:\s*\S.+$/m.test(s.instructions))throw new Error('SKILL.md 需要与资产一致的 name 和完整 description 头部');
    for(const key of ['triggers','inputs','outputs','dependencies','steps','constraints','references','agents'])if(!Array.isArray(s[key]))throw new Error('资产字段需要数组：'+key);
    if(!s.inputs.length||!s.outputs.length||!s.steps.length||s.steps.some(x=>!Array.isArray(x)||x.length!==2||x.some(v=>typeof v!=='string')))throw new Error('请补齐输入、输出和执行步骤');
    if(s.inputs.concat(s.outputs).some(x=>!x||typeof x.name!=='string'||typeof x.description!=='string'||!['string','number','array','object','boolean'].includes(x.type)))throw new Error('输入输出定义需要 name、type 和 description');
    if(s.dependencies.some(x=>!x||['kind','name','version','access'].some(k=>typeof x[k]!=='string')))throw new Error('依赖需包含类型、名称、版本与访问方式');
    if(s.references.some(x=>!x||['name','version','locator','body'].some(k=>typeof x[k]!=='string')))throw new Error('引用资料需保留名称、版本、原文位置和内容');
    if(s.triggers.concat(s.constraints).some(x=>typeof x!=='string')||s.agents.some(x=>typeof x!=='string'))throw new Error('触发条件、处理边界和应用标识应为文本');
    if(!s.context||typeof s.context.scope!=='string'||!Array.isArray(s.context.roles)||s.context.roles.some(x=>typeof x!=='string')||!Number.isFinite(Number(s.context.budget))||Number(s.context.budget)<=0)throw new Error('请补齐上下文范围、岗位和预算');
    if(!s.example||typeof s.example.input!=='object'||Array.isArray(s.example.input)||!s.example.input||!s.example.expected||typeof s.example.expected!=='object')throw new Error('请补齐样例输入和预期输出');
    const clean={};for(const key of ['slug','name','description','category','owner','version','icon','agents','triggers','inputs','outputs','dependencies','steps','constraints','references','context','example','template','instructions'])clean[key]=clone(s[key]??(key==='icon'?'layers':null));
    clean.dependencies=clean.dependencies.map(d=>({...d,page:typeof byId!=='undefined'&&byId[d.page]?d.page:null}));clean.icon=new Set(agentSeeds.map(a=>a.icon)).has(clean.icon)?clean.icon:'layers';clean.agents=[];return clean;
  }
  function importPackage(value){
    const original=validatePackage(value);let slug=original.slug,index=1;while(Object.hasOwn(state().skills,slug))slug=original.slug+'-copy-'+index++;
    const s={...original,slug,baseVersion:null,revision:1,updatedAt:timestamp(),updatedBy:role()};s.instructions=s.instructions.replace(/^name:.*$/m,'name: '+slug);s.agents=[];
    state().skills[slug]={slug,releases:[],draft:s,history:[],trialHistory:[]};state().imports.unshift({slug,source:original.slug,at:timestamp(),owner:role()});state().skillId=slug;state().skillVersion='draft';state().skillFile='SKILL.md';persist();return clone(s);
  }
  function download(name,body,type='text/plain;charset=utf-8'){
    const blob=new Blob([body],{type}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=name;a.style.display='none';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);return{filename:name,bytes:blob.size};
  }
  function periodControl(){return `<select id="product-period" aria-label="统计周期"><option value="7d" ${state().period==='7d'?'selected':''}>近 7 天 · 11/1—11/7</option><option value="today" ${state().period==='today'?'selected':''}>11 月 7 日</option></select>`;}
  function agentCard(a){const s=agentSummary(a);return `<article class="panel product-agent-card"><div class="product-card-top"><span class="icon-tile">${icon(a.icon)}</span><div><button class="product-title-link" data-product-action="open-agent" data-id="${a.id}">${esc(a.name)}</button><span class="caption block">${esc(a.domain)} · ${esc(a.owner)} · ${esc(a.version)}</span></div>${pill(a.status)}</div><p class="product-description">${esc(a.description)}</p><div class="product-system-tags">${a.systems.map(x=>`<span>${icon('monitor')}${esc(x)}</span>`).join('')}</div><div class="product-entry">${icon('arrow-up')}<span>${esc(a.entry)}</span></div><dl class="product-card-metrics"><div><dt>执行次数</dt><dd>${s.calls.toLocaleString()}</dd></div><div><dt>执行成功率</dt><dd>${s.successRate}%</dd></div><div><dt>已确认费用</dt><dd>${formatCurrency(s.cost)}</dd></div></dl><div class="product-card-footer"><button class="text-button" data-product-action="open-agent" data-id="${a.id}">查看管理详情 →</button>${button('使用智能体','run-agent',false,`data-id="${a.id}"`)}</div></article>`;}
  function agentCenter(){
    const all=agents(),domains=['全部',...new Set(all.map(a=>a.domain))],filtered=all.filter(a=>(state().agentDomain==='全部'||a.domain===state().agentDomain)&&(a.name+' '+a.description+' '+a.systems.join(' ')).toLowerCase().includes(state().agentSearch.trim().toLowerCase()));
    const summaries=filtered.map(a=>a.summary),sum=k=>summaries.reduce((s,v)=>s+v[k],0),systems=new Set(filtered.flatMap(a=>a.systems));
    return `<div class="product-v3">${productHeader('智能体中心','查看业务系统中的智能体、管理接入与效果，也可以在这里直接发起任务。',(canConfigure()?button('接入智能体','register-agent',false):''))}<div class="product-registry-summary"><div><strong>${filtered.length}</strong><span>个智能体</span></div><div><strong>${systems.size}</strong><span>个接入系统</span></div><div><strong>${sum('calls').toLocaleString()}</strong><span>次执行</span></div><div><strong>${formatCurrency(sum('cost'))}</strong><span>已确认费用</span></div><div class="product-summary-period">${periodControl()}<small>数据截至 11 月 7 日 18:00</small></div></div><div class="toolbar"><div class="filter-tabs" role="tablist" aria-label="智能体业务域">${domains.map(d=>`<button class="tab ${d===state().agentDomain?'active':''}" role="tab" aria-selected="${d===state().agentDomain}" data-product-action="agent-domain" data-value="${esc(d)}">${esc(d)}</button>`).join('')}</div><label class="search-field">${icon('search')}<input id="product-agent-search" type="search" aria-label="搜索智能体或业务系统" placeholder="搜索智能体、业务系统" value="${esc(state().agentSearch)}"></label></div><div class="product-agent-grid" id="product-agent-results">${filtered.length?filtered.map(agentCard).join(''):`<section class="panel product-no-results"><h2>没有找到匹配的智能体</h2><p>换一个名称，或查看其他业务域。</p>${button('清除筛选','agent-clear')}</section>`}</div></div>`;
  }
  function runRows(agent){if(agent.technical&&typeof SenlyTechnicalV8!=='undefined')return SenlyTechnicalV8.agentRunRows(agent);const list=runsFor(agent);return list.length?`<div class="table-wrap"><table><thead><tr><th>任务 / Run</th><th>来源</th><th>执行状态</th><th>业务状态</th><th>费用</th><th>操作</th></tr></thead><tbody>${list.map(r=>`<tr><td><strong>${esc(r.title)}</strong><small class="caption block">${esc(r.id)} · ${esc(r.createdAt)}</small></td><td>${esc(r.sourceSystem||agent.systems[0])}</td><td>${pill(r.runtime)}</td><td>${pill(r.business)}</td><td>${r.metering==='待回执'?'待回执':formatCurrency(r.cost)}</td><td><a class="text-button" href="${safeRoute('R05',{run:r.id})}">节点详情 →</a></td></tr>`).join('')}</tbody></table></div>`:`<div class="product-no-results"><h3>当前没有待查看的运行记录</h3><p>发起任务后，运行过程和业务结果会出现在这里。</p>${button('使用智能体','run-agent',true,`data-id="${agent.id}"`)}</div>`;}
  function agentDetail(){
    const a=currentAgent(),s=agentSummary(a),tab=state().agentTab,runLink=a.technical?(canConfigure()?safeRoute('R01',{project:a.id,kind:'debug'}):safeRoute('A02',{agent:a.id})):safeRoute('V02',{agent:a.name});
    let body='';
    if(tab==='overview')body=`<div class="product-detail-columns"><section>${panel('业务系统中的使用入口',`<div class="product-integration-list">${a.systems.map((system,i)=>`<div class="product-integration-row"><span class="icon-tile">${icon('monitor')}</span><div><strong>${esc(system)}</strong><p>${esc(i===0?a.entry:i===1?'沿用业务对象与任务上下文':'结果通知与任务入口')}</p></div>${pill(a.connectionChecks?.[system]||'已接入')}${button('查看入口','preview-system',false,`data-id="${a.id}" data-system="${esc(system)}"`)}</div>`).join('')}</div>`)}${panel(a.technical?'研发调试记录':'最近运行',runRows(a),`<a class="text-button" href="${runLink}">查看全部运行 →</a>`)}${a.technical&&typeof SenlyTechnicalV8!=='undefined'?SenlyTechnicalV8.assetPanel(a):''}</section><aside>${panel('在中台使用',`<p class="product-description">${esc(a.description)}</p><div class="product-prompt">${esc(a.prompt)}</div>${button('开始处理','run-agent',true,`data-id="${a.id}"`)}<div class="product-related-link">${a.technical&&!canConfigure()?'':actionLink(a.technical?'打开研发项目 →':'打开相关业务记录 →',a.target,a.targetParams||{},'text-button')}</div>`)}${panel('使用的 Skills',`<div class="product-skill-bindings">${(state().bindings[a.id]||[a.skill]).map(slug=>{const k=snapshot(slug);return `<button data-product-action="open-skill" data-id="${slug}"><span>${icon(k.icon||'layers')}<strong>${esc(k.name)}</strong></span><small>${esc(k.version)} · ${k.steps.length} 个步骤</small></button>`;}).join('')}</div>`)}${panel('责任与版本',facts({业务负责人:a.owner,当前版本:a.version,业务域:a.domain,最近变更:'2026-11-06 18:30',状态:a.status}))}</aside></div>`;
    if(tab==='runs')body=panel('运行记录',runRows(a),`<a class="text-button" href="${runLink}">查看节点监控 →</a>`);
    if(tab==='integration')body=`<div class="product-detail-columns">${panel('系统接入',`<div class="product-connection-path"><div>${icon('monitor')}<strong>${esc(a.systems[0])}</strong><small>业务对象与用户身份</small></div><span>→</span><div>${icon(a.icon)}<strong>${esc(a.name)}</strong><small>${esc(a.version)}</small></div><span>→</span><div>${icon('file-text')}<strong>业务结果与回执</strong><small>回到原系统 / 待办与成果</small></div></div>${facts({接入方式:a.channel,入口位置:a.entry,业务系统:a.systems.join(' / '),身份关联:'沿用原系统员工与组织',上下文映射:a.contextMapping||'employee_id / organization_id / business_object_id / source_version',结果返回:a.resultMode||'返回结果卡片；业务写入单独确认'})}<div class="form-actions">${canConfigure()?button('编辑接入配置','edit-integration',false):''}${button('查看系统入口','preview-system',true,`data-id="${a.id}" data-system="${esc(a.systems[0])}"`)}</div>`)}${panel('版本与发布',facts({当前应用:a.name,应用版本:a.version,接入状态:a.status,负责人:a.owner})+`${canConfigure()?`<div class="product-links">${actionLink('应用开发 →','D02',{project:a.id},'text-button')}${actionLink('渠道与会话 →','D13',{project:a.id},'text-button')}${actionLink('嵌入组件配置 →','D14',{project:a.id},'text-button')}${actionLink('调用与费用 →','U01',{},'text-button')}</div>`:`<p class="caption">可从原业务系统使用，也可在中台发起任务并查看结果。</p>`}`)}</div>`;
    return `<div class="product-v3">${productHeader(a.name,a.description,actionLink('返回智能体中心','A01')+button('使用智能体','run-agent',true,`data-id="${a.id}"`))}<div class="product-agent-meta">${pill(a.status)}<span>${esc(a.domain)}</span><span>${esc(a.owner)}</span><span>${esc(a.version)}</span><span>${esc(a.systems.join(' / '))}</span></div><div class="product-period-row"><span>${a.technical?'生产运行与采用':'业务运行与采用'}</span>${periodControl()}</div>${metrics([['执行次数',s.calls.toLocaleString()],['执行成功率',s.successRate+'%',`${s.success} / ${s.calls}`],['结果采用率',s.adoptionRate+'%',`${s.adopted} / ${s.calls}`],['已确认费用',formatCurrency(s.cost)]])}${tabs([['overview','概览'],['runs','运行记录'],['integration','系统接入']],tab,'agent-tab')}${body}</div>`;
  }

  function skillCard(s){const r=record(s.slug),bindings=boundAgents(s.slug);return `<article class="panel product-skill-card"><div class="product-card-top"><span class="icon-tile">${icon(s.icon||'layers')}</span><div><button class="product-title-link" data-product-action="open-skill" data-id="${esc(s.slug)}">${esc(s.name)}</button><code>${esc(s.slug)}</code></div>${pill(skillStatus(r))}</div><p class="product-description">${esc(s.description)}</p><div class="product-skill-step-tags">${s.steps.slice(0,3).map(([name],i)=>`<span>${i+1}. ${esc(name)}</span>`).join('')}<span>+${Math.max(0,s.steps.length-3)} 步</span></div><div class="product-skill-info"><span>${esc(s.version)} · ${esc(s.owner)}</span><span>${s.inputs.length} 项输入 · ${s.dependencies.length} 项依赖</span></div><div class="product-card-footer"><span class="caption">${bindings.length?bindings.map(a=>a.name).join(' / '):'尚未绑定智能体'}</span>${button('查看 Skill','open-skill',false,`data-id="${esc(s.slug)}"`)}</div></article>`;}
  function skillCenter(){
    const all=skills(),categories=['全部',...new Set(all.map(s=>s.category))],filtered=all.filter(s=>(state().skillCategory==='全部'||s.category===state().skillCategory)&&(s.name+' '+s.slug+' '+s.description+' '+s.owner).toLowerCase().includes(state().skillSearch.trim().toLowerCase())),published=filtered.filter(s=>record(s.slug).releases.length).length;
    return `<div class="product-v3">${productHeader('Skills 资产','把业务步骤、知识依据、工具依赖和结果模板整理为可复用的技能。',(canConfigure()?button('导入资产','open-import')+button('新建 Skill','create-skill',true):''))}<div class="product-registry-summary product-skill-summary"><div><strong>${filtered.length}</strong><span>个技能资产</span></div><div><strong>${published}</strong><span>个已发布</span></div><div><strong>${filtered.filter(s=>s.hasDraft).length}</strong><span>个有待处理草稿</span></div><div><strong>${agentSeeds.filter(a=>(state().bindings[a.id]||[a.skill]).some(slug=>filtered.some(s=>s.slug===slug))).length}</strong><span>个智能体引用</span></div><p>说明、资源和样例一起管理<br><code>SKILL.md + references + templates</code></p></div><div class="toolbar"><div class="filter-tabs" role="tablist" aria-label="技能业务域">${categories.map(c=>`<button class="tab ${c===state().skillCategory?'active':''}" role="tab" aria-selected="${c===state().skillCategory}" data-product-action="skill-category" data-value="${esc(c)}">${esc(c)}</button>`).join('')}</div><label class="search-field">${icon('search')}<input id="product-skill-search" type="search" aria-label="搜索技能资产" placeholder="搜索名称、技能标识、负责人" value="${esc(state().skillSearch)}"></label></div><div class="product-skill-grid">${filtered.length?filtered.map(skillCard).join(''):`<section class="panel product-no-results"><h2>没有匹配的技能</h2><p>可按业务域查看，或导入已有的技能资产。</p>${button('清除筛选','skill-clear')}</section>`}</div></div>`;
  }
  function skillTabs(id){const s=snapshot(),items=[['S02','技能说明'],['S03','上下文与依赖'],['S05','输出模板'],['S06','版本与导出']];return `<nav class="section-nav product-tabs" aria-label="技能功能">${items.map(([page,name])=>actionLink(name,page,{skill:s.slug,...(state().skillVersion?{version:state().skillVersion}:{})},`section-link ${id===page?'selected':''}`)).join('')}</nav>`;}
  function versionControl(){const r=record(),selected=state().skillVersion||(r.releases.at(-1)?.version||'draft');return `<label class="product-version-control">版本<select id="product-skill-version" aria-label="技能版本">${r.draft?`<option value="draft" ${selected==='draft'?'selected':''}>草稿 · r${r.draft.revision}</option>`:''}${r.releases.slice().reverse().map((s,i)=>`<option value="${esc(s.version)}" ${selected===s.version?'selected':''}>${esc(s.version)}${i===0?' · 当前发布':' · 历史版本'}</option>`).join('')}</select></label>`;}
  function skillTop(id){const s=snapshot(),r=record();return productHeader(s.name,s.description,actionLink('返回 Skills','S01')+(canConfigure()?button('试运行','trial-skill',true):''))+`<div class="product-skill-meta"><code>${esc(s.slug)}</code><span>${esc(s.category)}</span><span>负责人 ${esc(s.owner)}</span>${pill(state().skillVersion==='draft'?'草稿 · r'+s.revision:r.releases.at(-1)?.version===s.version?'当前发布':'历史版本')}${versionControl()}</div>`+skillTabs(id);}
  function inlineMarkdown(line){return esc(line).replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/`([^`]+)`/g,'<code>$1</code>');}
  function markdown(body){
    const lines=body.replace(/^---\s*\n[\s\S]*?\n---\s*\n/,'').split('\n');let out='',list=null,inCode=false,code=[];
    const closeList=()=>{if(list){out+='</'+list+'>';list=null;}};
    for(const l of lines){if(l.startsWith('```')){closeList();if(inCode){out+='<pre class="product-code">'+esc(code.join('\n'))+'</pre>';code=[];}inCode=!inCode;continue;}if(inCode){code.push(l);continue;}if(!l.trim()){closeList();continue;}
      const heading=l.match(/^(#{1,4})\s+(.+)/);if(heading){closeList();const level=Math.min(heading[1].length+1,4);out+=`<h${level}>${inlineMarkdown(heading[2])}</h${level}>`;continue;}
      const ul=l.match(/^[-*]\s+(.+)/),ol=l.match(/^\d+\.\s+(.+)/);if(ul||ol){const tag=ul?'ul':'ol';if(list!==tag){closeList();list=tag;out+='<'+tag+'>';}out+='<li>'+inlineMarkdown((ul||ol)[1])+'</li>';continue;}
      closeList();out+='<p>'+inlineMarkdown(l)+'</p>';
    }closeList();if(inCode)out+='<pre class="product-code">'+esc(code.join('\n'))+'</pre>';return out;
  }
  function skillDocument(){
    const s=snapshot(),files=filesFor(s),selected=files[state().skillFile]!==undefined?state().skillFile:'SKILL.md',source=state().skillSource||selected.endsWith('.json');
    return `<div class="product-v3">${skillTop('S02')}<div class="product-skill-workspace"><aside class="panel product-file-tree"><div class="product-file-tree-head"><strong>资产文件</strong><small>5 个文件</small></div>${Object.keys(files).map(name=>`<button data-product-action="skill-file" data-value="${name}" class="${name===selected?'selected':''}" aria-current="${name===selected?'page':'false'}">${icon(name==='SKILL.md'?'file-text':name.startsWith('references')?'book-open':name.startsWith('templates')?'layers':'file-text')}<span>${esc(name)}</span></button>`).join('')}<div class="product-file-owner"><span>引用此技能</span>${boundAgents(s.slug).map(a=>`<button class="text-button" data-product-action="open-agent" data-id="${a.id}">${esc(a.name)} →</button>`).join('')||'<small>尚未绑定智能体</small>'}</div></aside><section class="panel product-skill-document"><div class="product-document-toolbar"><strong>${esc(selected)}</strong><div>${button(source?'阅读模式':'查看源码','skill-source')}${button('下载文件','download-skill-file')}${selected==='SKILL.md'&&canConfigure()?button('编辑说明','edit-skill',true):''}</div></div><div class="${source?'product-source-body':'product-prose'}">${source?`<pre class="product-code">${esc(files[selected])}</pre>`:markdown(files[selected])}</div></section></div></div>`;
  }
  function fieldTable(rows){return `<div class="table-wrap"><table><thead><tr><th>字段</th><th>类型</th><th>要求</th><th>说明</th></tr></thead><tbody>${rows.map(x=>`<tr><td><code>${esc(x.name)}</code></td><td>${esc(x.type)}</td><td>${x.required?'必填':'选填'}</td><td>${esc(x.description)}</td></tr>`).join('')}</tbody></table></div>`;}
  function skillContext(){const s=snapshot();return `<div class="product-v3">${skillTop('S03')}<div class="product-detail-columns"><section>${panel('上下文范围',`<form id="product-context-form" data-product-form data-contract-form><div class="form-grid">${field('组织与资源范围','scope',s.context.scope,'text','required')}${field('可使用岗位（逗号分隔）','roles',s.context.roles.join('，'),'text','required')}${field('单次费用上限（元）','budget',s.context.budget,'number','min="0.01" step="0.01" required')}<label class="field full">来源使用规则<textarea name="sourcePolicy" rows="3" required>${esc(s.context.sourcePolicy)}</textarea></label><label class="field full">保存与引用规则<textarea name="retention" rows="2" required>${esc(s.context.retention)}</textarea></label></div><div class="form-actions"><button class="button primary" type="submit">保存配置草稿</button></div></form>`)}${panel('固定依赖',`<div class="product-dependencies">${s.dependencies.map(d=>`<div><span class="icon-tile">${icon(d.kind==='知识'?'book-open':d.kind==='工具'?'settings-2':'layers')}</span><div><strong>${esc(d.name)}</strong><p>${esc(d.kind)} · ${esc(d.version)} · ${esc(d.access)}</p></div>${d.page&&byId[d.page]?actionLink('查看 →',d.page,d.params||{},'text-button'):pill('已登记')}</div>`).join('')}</div>`)}${panel('输入字段',fieldTable(s.inputs))}${panel('输出字段',fieldTable(s.outputs))}</section><aside>${panel('绑定的智能体',`<form id="product-binding-form" data-product-form data-contract-form><div class="product-binding-options">${agentSeeds.map(a=>`<label><input type="checkbox" name="agents" value="${a.id}" ${boundAgents(s.slug).some(b=>b.id===a.id)?'checked':''}><span><strong>${esc(a.name)}</strong><small>${esc(a.domain)} · ${esc(a.version)}</small></span></label>`).join('')}</div><div class="form-actions"><button class="button" type="submit">保存绑定</button></div></form>`)}${panel('版本使用',`<p class="product-description">智能体使用已发布的固定版本。编辑说明、上下文或模板会保存为草稿，已发布内容保持原版本。</p>${actionLink('查看版本与导出 →','S06',{skill:s.slug},'text-button')}`)}</aside></div></div>`;}
  function templateResult(skill=snapshot(),value=null,inputValues=skill.example.input){const result=value||evaluateSkill(skill,inputValues).output||{},data={...inputValues,...result};return skill.template.replace(/\{\{\s*([a-zA-Z_]+)\s*\}\}/g,(_,key)=>{const v=data[key];if(v===null||v===undefined)return'—';if(Array.isArray(v))return v.map(x=>typeof x==='object'?'- '+Object.entries(x).map(([k,val])=>k+'：'+(typeof val==='object'?JSON.stringify(val):text(val))).join('；'):'- '+text(x)).join('\n');if(typeof v==='object')return Object.entries(v).map(([k,x])=>'- '+k+'：'+text(x)).join('\n');return text(v);});}
  function skillTemplate(){const s=snapshot();return `<div class="product-v3">${skillTop('S05')}<div class="product-template-grid">${panel('输出模板 · templates/result.md',`<form id="product-template-form" data-product-form data-contract-form><label class="field"><span class="sr-only">结果模板 Markdown</span><textarea class="product-code-input" name="template" rows="22" required>${esc(s.template)}</textarea></label><div class="form-actions"><button class="button primary" type="submit">保存模板草稿</button>${button('下载模板','download-template')}</div></form>`)}${panel('填充结果',`<div class="product-prose product-template-preview">${markdown(templateResult(s))}</div><div class="form-actions">${button('下载结果','download-result')}</div>`)}</div></div>`;}
  function skillVersions(){const r=record(),s=snapshot();return `<div class="product-v3">${skillTop('S06')}<div class="product-detail-columns"><section>${panel('版本记录',`${r.draft?`<div class="product-version-row"><div><strong>草稿 · r${r.draft.revision}</strong><p>${esc(r.draft.updatedBy)} · ${esc(r.draft.updatedAt)}</p><p>基于 ${esc(r.draft.baseVersion||'新建资产')}，已发布版本保持不变。</p></div>${pill('草稿')}${button('查看草稿','skill-read-version',false,'data-value="draft"')}</div>`:''}${r.releases.slice().reverse().map((v,i)=>`<div class="product-version-row"><div><strong>${esc(v.version)}</strong><p>${esc(v.releasedAt)} · ${esc(v.owner)}</p><p>${esc(v.changeNote)}</p></div>${pill(i===0?'当前发布':'历史版本')}${button('查看版本','skill-read-version',false,`data-value="${esc(v.version)}"`)}</div>`).join('')||(!r.draft?'<p>尚无版本记录。</p>':'')}`)}${panel('试运行记录',r.trialHistory.length?`<div class="table-wrap"><table><thead><tr><th>时间</th><th>版本</th><th>结果</th><th>操作</th></tr></thead><tbody>${r.trialHistory.map(t=>`<tr><td>${esc(t.at)}</td><td>${esc(t.version)}</td><td>${pill(t.status)}</td><td>${button('查看','view-trial',false,`data-id="${esc(t.id)}"`)}</td></tr>`).join('')}</tbody></table></div>`:'<p class="product-description">试运行会保存输入、当前版本和输出，便于比较后续修改。</p>'+button('试运行当前版本','trial-skill'))}</section><aside>${panel('导出资产',`<p class="product-description">当前选中 ${esc(state().skillVersion==='draft'?'草稿 r'+s.revision:s.version)}。资产包包含说明、输入输出、依赖、模板与样例。</p><div class="product-export-list">${Object.keys(filesFor(s)).map(name=>`<span>${icon('file-text')}${esc(name)}</span>`).join('')}</div><div class="product-export-actions">${button('下载完整资产包','export-skill',true)}${button('下载 SKILL.md','download-skill-md')}</div>`)}${panel('导入资产',`<p class="product-description">先核对资产内容，再创建新的草稿。相同标识会创建副本，已有发布版本不被覆盖。</p>${button('选择资产文件','open-import')}`)}</aside></div></div>`;}
  function showModal(title,body){modal(title,`<div class="product-v3 product-modal">${body}</div>`);dialog.classList.add('product-v3-dialog');}
  function inputValueForAgent(a){
    const skill=snapshot(a.skill,record(a.skill).releases.at(-1)?.version),value=clone(skill.example.input);
    if(a.skill==='replenishment-review'){const c=SenlyBusinessV2.case();Object.assign(value,{store_name:c.store,product_name:c.product,product_id:c.productId,unit:c.unit,available:c.available,target_stock:c.safety,in_transit:0,unit_price:c.price,source_version:c.sourceVersion});}
    if(a.skill==='staff-coaching')value.answer='';return value;
  }
  function systemPreview(a,system){
    const sample=inputValueForAgent(a),result=evaluateSkill(snapshot(a.skill,record(a.skill).releases.at(-1)?.version),sample),body=result.output;
    const fields=Object.entries(sample).filter(([,v])=>!Array.isArray(v)&&typeof v!=='object').slice(0,6),labels={store_name:'门店',report_date:'日期',net_sales:'净销售额',orders:'订单数',product_name:'商品',product_id:'商品编号',unit:'单位',available:'可用库存',target_stock:'目标库存',question:'问题',ticket_id:'工单',order_id:'订单',order_status:'订单状态',period:'账期',organization:'组织',currency:'币种',course:'课程',employee_role:'岗位',supplier:'供应商',as_of:'核查日期',request_id:'请求编号',purpose:'用途'};
    showModal(`${system} · ${a.name}`,`<div class="product-embedded-window"><div class="product-system-top"><strong>${esc(system)}</strong><span>广东运营中心</span><span>${esc(role())}</span></div><div class="product-embedded-layout"><section class="product-business-surface"><nav>工作台 / ${esc(a.domain)} / ${esc(a.entry.split(' · ')[0])}</nav><h2>${esc(a.entry.split(' · ')[0])}</h2><div class="product-business-fields">${fields.map(([k,v])=>`<div><small>${esc(labels[k]||k)}</small><strong>${esc(v)}</strong></div>`).join('')}</div><div class="product-business-record"><div><span>${icon('file-text')}当前业务对象</span>${pill('处理中')}</div><p>范围、对象编号与来源版本随任务传递，处理结果保留在原业务记录。</p>${button('打开业务记录','open-business',false,`data-id="${a.id}"`)}</div></section><aside class="product-embedded-assistant"><div class="product-embedded-brand">${ip('message-avatar')}<div><strong>${esc(a.name)}</strong><small>已关联当前业务对象</small></div></div><p>${esc(a.prompt)}</p><div class="product-embedded-result">${outcomeHtml(a,body)}</div><div class="product-embedded-actions">${button('在中台继续处理','run-agent',true,`data-id="${a.id}"`)}${button('查看运行记录','open-agent-runs',false,`data-id="${a.id}"`)}</div></aside></div></div>`);
  }
  function outcomeHtml(a,o){
    if(!o)return'<p>请补充本次任务所需的业务资料。</p>';
    if(a.technical&&typeof SenlyTechnicalV8!=='undefined')return SenlyTechnicalV8.outcomeHtml(a,o);
    if(a.skill==='daily-operations-report')return `<h3>${esc(o.store_name)}</h3>${facts({净销售额:formatCurrency(o.net_sales),成交订单:o.orders+' 笔',客单价:o.average_order===null?'不可计算':formatCurrency(o.average_order),同比:o.change_percent===null?'不可计算':o.change_percent+'%'})}<p>${esc(o.followups[0].action)}</p>`;
    if(a.skill==='replenishment-review')return `<h3>${esc(o.product_name)}</h3>${facts({门店:o.store_name,建议数量:o.quantity+' '+o.unit,预计金额:formatCurrency(o.amount),状态:o.status})}<p>${esc(o.formula)}</p>`;
    if(a.skill==='source-grounded-answer')return `<h3>${esc(o.evidence_status)}</h3><p>${esc(o.answer)}</p>${o.citations.map(c=>`<span class="citation">${esc(c.name)} ${esc(c.version)} · ${esc(c.location)}</span>`).join('')}`;
    if(a.skill==='ticket-response')return `<h3>客服答复草稿</h3><p>${esc(o.reply_draft)}</p><span class="caption">${esc(o.ticket_id)} · ${esc(o.status)}</span>`;
    if(a.skill==='reconciliation-review')return `<h3>${esc(o.period)} 对账核查</h3>${facts({业务金额:formatCurrency(o.business_total),结算金额:formatCurrency(o.settlement_total),差额:formatCurrency(o.difference),差异笔数:o.difference_count+' 笔'})}<p>${esc(o.review_status)}</p>`;
    if(a.skill==='staff-coaching')return `<h3>${esc(o.course)}</h3><p>${esc(o.learning_plan[0].focus)}</p><p>${esc(o.learning_plan[0].chapter)}</p>${pill(o.status)}`;
    if(a.skill==='supplier-qualification')return `<h3>${esc(o.supplier)}</h3>${facts({已到期:o.expired+' 份',即将到期:o.expiring+' 份',核查日期:o.as_of,状态:o.status})}`;
    return `<h3>资料来源核查</h3>${facts({有效来源:o.usable+' 份',待补齐:o.gaps.length+' 份',责任药师:o.review_owner,状态:o.status})}`;
  }
  function trialBody(trial=null){const s=snapshot(),value=trial?.input||s.example.input;return `<div class="product-trial-layout"><form id="product-trial-form" data-product-form data-contract-form><div class="panel-head"><h3>输入</h3>${button('填入样例','fill-trial')}</div><label class="field"><span class="sr-only">技能试运行输入 JSON</span><textarea name="input" class="product-code-input" rows="18" required>${esc(JSON.stringify(value,null,2))}</textarea></label><div id="product-trial-error" class="product-inline-error" role="alert"></div><div class="form-actions"><span class="caption">${esc(state().skillVersion==='draft'?'草稿 r'+s.revision:s.version)}</span><button class="button primary" type="submit">运行检查</button></div></form><section class="product-trial-output"><div class="panel-head"><h3>输出</h3>${trial?pill(trial.status):pill('等待运行')}</div>${trial?(trial.output?`<div class="product-trial-steps">${s.steps.map(([title],i)=>`<span>${i+1}. ${esc(title)}</span>`).join('')}</div><pre class="product-code">${esc(JSON.stringify(trial.output,null,2))}</pre>`:`<ul class="product-inline-error">${trial.errors.map(e=>'<li>'+esc(e)+'</li>').join('')}</ul>`):'<div class="product-trial-empty">'+icon('workflow')+'<p>填写业务输入，查看步骤检查与结果。</p><small>输入与当前技能版本一起保存。</small></div>'}</section></div>`;}

  // Keep routing, the selected capability and unsent material inside one owned conversation.
  function exportConversationContext(){const ctx=state().chatContext;return ctx&&ctx.conversationId===saved.currentConversation?clone(ctx):null;}
  function restoreConversationContext(value){
    state().chatContext=value&&(!value.owner||value.owner===role())?{...clone(value),owner:role(),conversationId:saved.currentConversation,draft:{text:'',attachments:[],...clone(value.draft||{})}}:null;
  }
  function clearConversationContext(){SenlyFeatures.syncConversation();state().chatContext=null;const form=document.querySelector('#chat-form');if(form)form.dataset.conversationId='';persist();}
  function conversationContext(create=false){
    const ctx=state().chatContext;if(ctx&&ctx.conversationId===saved.currentConversation&&(!ctx.owner||ctx.owner===role())){ctx.owner??=role();ctx.capability??=ctx.agentId||'auto';ctx.draft??={text:ctx.prompt||'',attachments:[]};return ctx;}
    const m=[...(saved.messages||[])].reverse().find(m=>m.kind==='product-agent'&&agentSeeds.some(a=>a.id===m.agentId));
    if(!m&&!create)return null;
    if(!saved.currentConversation)saved.currentConversation=SenlyFeatures.conversationId();
    const next={owner:role(),conversationId:saved.currentConversation,capability:m?.capability||'auto',agentId:m?.agentId||null,lastAgentId:m?.agentId||null,input:m?.input?clone(m.input):null,inputs:m?.input?{[m.agentId]:clone(m.input)}:{},draft:{text:'',attachments:[]}};
    state().chatContext=next;return next;
  }
  function captureConversationDraft(){
    const ctx=state().chatContext,form=document.querySelector('#chat-form');
    if(!ctx||!form||ctx.owner!==role()||ctx.conversationId!==saved.currentConversation||form.dataset.conversationId!==ctx.conversationId||form.dataset.conversationOwner!==ctx.owner)return;
    ctx.draft??={text:'',attachments:[]};ctx.draft.text=form.elements.message.value;
    const capability=form.elements.capability?.value;if(capability==='auto'||agentSeeds.some(a=>a.id===capability))ctx.capability=capability;
  }
  function runAgent(id){
    if(!agentSeeds.some(a=>a.id===id))return;
    const a=currentAgent(id);SenlyFeatures.syncConversation();saved.currentConversation=uid('CHAT-AGENT');saved.messages=[];
    const input=inputValueForAgent(a);state().chatContext={owner:role(),agentId:a.id,lastAgentId:a.id,capability:a.id,conversationId:saved.currentConversation,input,inputs:{[a.id]:clone(input)},draft:{text:a.prompt,attachments:[]}};
    SenlyFeatures.saveConversationAccount();persist();navigateTo('W02');
  }
  function routeQuestion(question,ctx=conversationContext()){
    const rules=[
      ['code-review',/代码审查|代码评审|审查.*(?:PR|MR|代码)|(?:PR|MR)-?\d+|合并请求/],
      ['api-integration',/接口.*(?:兼容|回归|契约|联调)|(?:兼容|回归|契约|联调).*接口|契约回归|OpenAPI|API.*(?:兼容|回归|契约|联调)/i],
      ['release-triage',/发布排障|发布异常|灰度发布|发布后.*异常|REL-\d+/],
      ['pharmacy',/药事|药师|药学|用药资料|药品资料|说明书/],
      ['supplier-check',/供应商|资质|采购资料|证照/],
      ['reconciliation',/财务|对账|账期|结算|核销|费用核对|发票|账单/],
      ['staff-training',/培训|课程|学习|复训|考试|测验|答卷|开闭店|岗位辅导/],
      ['member-service',/工单|客服|投诉|退款|退换货|物流|会员.*积分|订单.*(?:配送|咨询|状态)|客户诉求/],
      ['replenishment',/补货预测|补货计划|采购计划|需求预测|预测.*(?:库存|补货)/],
      ['inventory',/库存|缺货|盘点|补货|店仓/],
      ['knowledge',/知识|制度|政策|手册|规范|由谁|谁来(?:确认|复核)|需要核对哪些/],
      ['daily-report',/经营|日报|报表|销售|营收|业绩/]
    ];
    let candidates=rules.filter(([,re])=>re.test(question)).map(([id])=>id);
    const technical=candidates.filter(id=>['code-review','api-integration','release-triage'].includes(id));if(technical.length===1)candidates=technical;
    if(candidates.includes('replenishment'))candidates=candidates.filter(id=>id!=='inventory');
    if(candidates.includes('knowledge')&&/需要核对哪些|由谁|谁来|什么规定|政策|制度|手册/.test(question))candidates=candidates.filter(id=>id!=='daily-report');
    if(candidates.includes('supplier-check')&&/供应商|资质|采购资料/.test(question))candidates=candidates.filter(id=>id!=='knowledge');
    if(candidates.includes('member-service')&&/工单|客服|投诉|退款|退换货|物流|订单/.test(question))candidates=candidates.filter(id=>id!=='knowledge');
    if(!candidates.length&&/^(继续|好的|确认|重新核查|再核查|详细一点|查看依据|重新运行|再检查一遍)[。！!?？\s]*$/.test(question)&&agentSeeds.some(a=>a.id===ctx?.lastAgentId))candidates=[ctx.lastAgentId];
    return {agentId:candidates.length===1?candidates[0]:null,candidates};
  }
  function conversationCapability(id){
    if(id!=='auto'&&!agentSeeds.some(a=>a.id===id))return;
    SenlyFeatures.ensureConversationOwner();captureConversationDraft();const ctx=conversationContext(true);ctx.capability=id;ctx.agentId=id==='auto'?null:id;
    if(ctx.agentId){ctx.inputs??={};ctx.input=clone(ctx.inputs[id]||inputValueForAgent(currentAgent(id)));ctx.inputs[id]=clone(ctx.input);}
    else ctx.input=null;
    const selector=document.querySelector('#chat-form')?.elements.capability;if(selector)selector.value=id;
    SenlyFeatures.syncConversation();persist();render();
  }
  function attachmentMeta(attachment){const {data,...meta}=attachment;return clone(meta);}
  function attachmentHtml(items=[],removable=false){return items.length?`<span class="product-chat-attachments" data-user-content>${items.map(item=>`<span class="product-chat-attachment">${icon('paperclip')}<span>${esc(item.name)}<small>${esc(item.status==='ready'?'业务字段已读取':item.status==='reading'?'正在读取':item.status==='invalid'?'需检查文件内容':'待补充业务字段')}</small></span>${removable?`<button type="button" class="icon-button" data-product-action="remove-chat-attachment" data-id="${esc(item.id)}" aria-label="移除附件 ${esc(item.name)}">${icon('x')}</button>`:''}</span>`).join('')}</span>`:'';}
  function updateAttachment(owner,conversationId,id,patch){
    const targets=[],ctx=state().chatContext;
    if(ctx?.owner===owner&&ctx.conversationId===conversationId)targets.push(ctx);
    const account=saved.conversationAccounts?.[owner];if(account?.chatContext?.conversationId===conversationId)targets.push(account.chatContext);
    for(const record of [...(account?.conversations||[]),...(saved.conversationAccountOwner===owner?saved.conversations||[]:[])])if(record.id===conversationId&&record.context)targets.push(record.context);
    let updated=false;for(const target of new Set(targets)){const attachment=target.draft?.attachments?.find(item=>item.id===id);if(attachment){Object.assign(attachment,clone(patch));updated=true;}}
    if(updated){persist();if(ctx?.owner===role()&&ctx.conversationId===saved.currentConversation&&document.querySelector('#chat-form')?.dataset.conversationId===conversationId){const label=document.querySelector('#chat-file-name');if(label)label.innerHTML=attachmentHtml(ctx.draft.attachments,true);}}
  }
  function attachConversationFile(file){
    if(!file)return;SenlyFeatures.ensureConversationOwner();captureConversationDraft();const ctx=conversationContext(true);
    const attachment={id:uid('FILE'),name:text(file.name),size:Number(file.size)||0,type:text(file.type),lastModified:Number(file.lastModified)||0,status:/\.json$/i.test(file.name)||file.type==='application/json'?'reading':'needs-input'};
    ctx.draft.attachments=[attachment];SenlyFeatures.syncConversation();persist();const label=document.querySelector('#chat-file-name');if(label)label.innerHTML=attachmentHtml(ctx.draft.attachments,true);
    if(attachment.status!=='reading')return;
    const owner=ctx.owner,conversationId=ctx.conversationId,id=attachment.id;
    if(file.size>1024*1024){updateAttachment(owner,conversationId,id,{status:'invalid',error:'业务资料超过 1 MB，请只保留本次需要核对的数据。'});return;}
    const reader=new FileReader();reader.onload=()=>{try{const value=JSON.parse(String(reader.result));if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('业务资料需要包含字段名称与字段值。');updateAttachment(owner,conversationId,id,{status:'ready',data:value});}catch(error){updateAttachment(owner,conversationId,id,{status:'invalid',error:error instanceof SyntaxError?'无法读取 JSON，请检查文件格式。':error.message});}};reader.onerror=()=>updateAttachment(owner,conversationId,id,{status:'invalid',error:'文件读取失败，请重新选择。'});reader.readAsText(file);
  }
  function appendClarification(question,route,ctx){
    const choices=route.candidates.length?route.candidates:agentSeeds.map(a=>a.id);
    saved.messages.push({id:uid('MESSAGE'),kind:'product-agent',owner:role(),question,agentId:null,at:timestamp(),attachments:ctx.draft.attachments.map(attachmentMeta),clarification:{text:route.candidates.length>1?'这项工作涉及多个业务能力。请选择先处理的工作，其他事项可以在同一会话继续。':'请补充需要处理的业务对象和目标，或先选择下面的智能体。',choices}});
    ctx.draft.text='';const field=document.querySelector('#chat-form')?.elements.message;if(field)field.value='';SenlyFeatures.syncConversation();persist();render();
  }
  function handleAgentChat(form){
    SenlyFeatures.ensureConversationOwner();const ctx=conversationContext(true),question=text(new FormData(form).get('message')).trim();if(!question)return true;
    captureConversationDraft();const selected=form.elements.capability?.value||ctx.capability||'auto';ctx.capability=selected;
    const route=selected==='auto'?routeQuestion(question,ctx):{agentId:agentSeeds.some(a=>a.id===selected)?selected:null,candidates:[]};
    if(!route.agentId){appendClarification(question,route,ctx);return true;}
    if(typeof SenlyConversationV6!=='undefined'&&SenlyConversationV6.continueCase(question,ctx,route.agentId,form))return true;
    if(ctx.draft.attachments.some(item=>item.status==='reading')){toast('业务资料正在读取，请稍后提交');return true;}
    const a=currentAgent(route.agentId),s=snapshot(a.skill,record(a.skill).releases.at(-1)?.version),attachments=clone(ctx.draft.attachments||[]);
    ctx.inputs??={};let value=clone(ctx.inputs[a.id]||inputValueForAgent(a)),result;
    const blocked=attachments.find(item=>item.status!=='ready');
    if(blocked)result={status:'需要补充',output:null,errors:[blocked.error||`“${blocked.name}”尚未形成可用的业务字段。请补充 JSON 业务资料，或移除附件后使用当前关联资料。`]};
    else {if(attachments[0]?.data)value=clone(attachments[0].data);if(a.skill==='source-grounded-answer'&&!/^(继续|继续处理|继续核对)[。！!？?]?$/.test(question))value.question=question;if(a.skill==='ticket-response'&&!question.includes(value.ticket_id))value.customer_request=question;if(a.skill==='staff-coaching'&&/^(门店负责人|运营主管|收银员|店长)$/.test(question))value.answer=question;result=evaluateSkill(s,value);}
    ctx.agentId=a.id;ctx.lastAgentId=a.id;ctx.input=clone(value);ctx.inputs[a.id]=clone(value);let runId=null;
    if(result.output){
      runId=uid('RUN');const r=SenlyDomain.makeRun([runId,a.name+' · '+question.slice(0,26),a.domain,role(),'已完成',timestamp().slice(-8,-3),'¥0.00']);
      Object.assign(r,{agentId:a.id,app:a.name,appVersion:a.version,sourceSystem:'Senly 工作台',sourceChannel:'中台对话',createdAt:timestamp(),business:result.output.review_status||result.output.status||'待业务确认',metering:'待回执',cost:0,calls:[],skill:{id:s.slug,version:s.version},inputSnapshot:clone(value),conversationId:saved.currentConversation,attachments:attachments.map(attachmentMeta)});
      r.artifacts=[{id:'ART-'+runId+'-01',runId,version:'v1.0',title:a.name+' · '+(result.output.review_status||'处理结果'),format:'Markdown',status:'待接收',owner:role(),body:templateResult(s,result.output,value)}];
      r.events=[{id:'EVT-'+runId+'-1',name:'接收工作目标',detail:question,at:new Date().toISOString()},{id:'EVT-'+runId+'-2',name:'已生成处理结果',detail:s.name+' '+s.version+'；业务复核与结果接收单独记录。',at:new Date().toISOString()}];
      SenlyBusinessV2.state().runs[runId]=r;SenlyBusinessV2.setRun(runId);
    }
    const message={id:uid('MESSAGE'),kind:'product-agent',owner:role(),question,agentId:a.id,agentVersion:a.version,skillVersion:s.version,capability:selected,runId,input:value,result,attachments:attachments.map(attachmentMeta),at:timestamp()};
    if(typeof SenlyConversationV6!=='undefined')SenlyConversationV6.enrichRun(runId?SenlyBusinessV2.state().runs[runId]:null,message);
    saved.messages.push(message);
    ctx.draft={text:'',attachments:result.output?[]:attachments};form.elements.message.value='';SenlyFeatures.syncConversation();persist();render();const list=document.querySelector('#messages');if(list)list.scrollTop=list.scrollHeight;return true;
  }
  function messageHtml(m){
    if(m.story&&typeof SenlyConversationV6!=='undefined')return SenlyConversationV6.storyHtml(m);
    const user=`<div class="message-user">${esc(m.question)}${attachmentHtml(m.attachments)}</div>`;
    if(m.clarification)return user+`<article class="message-assistant product-agent-message product-chat-clarification"><div class="assistant-identity">${ip('message-avatar')}<strong>senly</strong></div><p>${esc(m.clarification.text)}</p><div class="product-chat-choices">${m.clarification.choices.filter(id=>agentSeeds.some(a=>a.id===id)).map(id=>`<button type="button" class="button" data-product-action="clarify-agent" data-id="${esc(id)}" data-message="${esc(m.id)}">${icon(currentAgent(id).icon)}${esc(currentAgent(id).name)}</button>`).join('')}</div></article>`;
    const a=currentAgent(m.agentId),result=m.result||{},body=result.output;
    return user+`<article class="message-assistant product-agent-message"><div class="assistant-identity">${ip('message-avatar')}<strong>${esc(a.name)}</strong><span class="caption">${esc(m.agentVersion||a.version)}</span></div><div class="product-conversation-output">${body?outcomeHtml(a,body):`<p>${esc((result.errors||['请补充业务资料']).join('；'))}</p>`}</div>${typeof SenlyConversationV6!=='undefined'?SenlyConversationV6.liveSections(m):''}<div class="product-message-provenance"><span>Skill · ${esc(a.skill)} ${esc(m.skillVersion||'')}</span><span>${esc(m.at||'')}</span></div><div class="message-actions">${m.runId?`<a class="text-button" href="${safeRoute('R05',{run:m.runId})}">查看节点过程 →</a><a class="text-button" href="${safeRoute('W13',{artifact:'ART-'+m.runId+'-01'})}">查看成果 →</a>`:''}${m.runId?actionLink('查看任务详情','R02',{run:m.runId}):''}</div></article>`;
  }
  function inputCaption(value={}){return [value.store_name||value.organization,value.period||value.report_date||value.as_of,value.ticket_id||value.product_name||value.course||value.supplier||value.request_id||value.merge_request||value.service||value.release_id,value.source_version||value.document_version||value.course_version].filter(Boolean).join(' · ')||'当前业务资料';}
  function mountConversation(){
    const form=document.querySelector('#chat-form'),main=document.querySelector('.conversation-main');if(!form||!main)return;
    SenlyFeatures.ensureConversationOwner();const ctx=conversationContext(true);ctx.capability??=ctx.agentId||'auto';ctx.draft??={text:ctx.prompt||'',attachments:[]};ctx.draft.attachments??=[];
    form.dataset.conversationId=ctx.conversationId;form.dataset.conversationOwner=ctx.owner;
    const capability=form.elements.capability;if(capability){capability.innerHTML='<option value="auto">自动匹配智能体</option>'+agentSeeds.map(a=>`<option value="${a.id}">${esc(a.name)}</option>`).join('');capability.value=ctx.capability;capability.setAttribute('aria-label','岗位能力');}
    form.elements.message.value=ctx.draft.text||'';
    const label=document.querySelector('#chat-file-name');if(label)label.innerHTML=attachmentHtml(ctx.draft.attachments,true);
    const file=form.querySelector('#chat-file');if(file)file.setAttribute('aria-label','添加业务资料');
    const context=main.querySelector('.conversation-context');if(context)context.innerHTML=`<span>${icon('lock-keyhole')} 广东运营中心 · ${esc(role())}</span>${pill('岗位能力已启用')}`;
    main.querySelector('.product-chat-agent')?.remove();
    if(!ctx.agentId)return;
    const a=currentAgent(ctx.agentId),block=document.createElement('div');block.className='product-chat-agent';block.innerHTML=`<span class="icon-tile">${icon(a.icon)}</span><div><strong>${esc(a.name)}${ctx.capability==='auto'?'<span class="product-chat-match">当前匹配</span>':''}</strong><small>${esc(a.version)} · ${esc(a.systems.join(' / '))}</small><small>${esc(inputCaption(ctx.input||inputValueForAgent(a)))}</small></div>${button('查看资料','chat-source',false,`data-id="${a.id}"`)}${button('智能体详情','open-agent',false,`data-id="${a.id}"`)}`;main.insertBefore(block,main.firstChild);
    const title=main.querySelector('.conversation-welcome h2');if(title)title.textContent='使用'+a.name;const desc=main.querySelector('.conversation-welcome>p');if(desc)desc.textContent=a.description;
    const suggestions=main.querySelector('.conversation-welcome .suggestions');if(suggestions)suggestions.innerHTML=`<button data-product-action="fill-agent-prompt" data-id="${a.id}">${esc(a.prompt)}${icon('arrow-up')}</button>`;
  }
  function integrationForm(a,register=false){return `<form id="${register?'product-register-form':'product-integration-form'}" data-product-form data-contract-form><div class="form-grid">${register?`<label class="field">选择智能体<select name="agentId">${agentSeeds.map(item=>`<option value="${item.id}" ${item.id===a.id?'selected':''}>${esc(item.name)} · ${esc(item.version)}</option>`).join('')}</select></label>`:''}${field('业务系统','system',register?'':a.systems[0],'text','required placeholder="如 ERP、CRM、门店工作台"')}${field('入口位置','entry',a.entry,'text','required')}${select('接入方式','channel',['页面侧栏 / Service API','页面侧栏 / 定时任务','行内操作 / 事件触发','对话组件 / Webhook','表单组件 / 定时任务','页面按钮 / 定时任务','搜索框 / 对话组件','对话组件 / Service API','页面侧栏 / 文件任务',a.channel].filter((x,i,arr)=>arr.indexOf(x)===i),a.channel)}${field('负责人','owner',a.owner,'text','required')}<label class="field full">上下文映射<textarea name="contextMapping" rows="3" required>${esc(a.contextMapping||'employee_id / organization_id / business_object_id / source_version')}</textarea></label><label class="field full">结果返回方式<textarea name="resultMode" rows="2" required>${esc(a.resultMode||'返回结果卡片；业务写入单独确认')}</textarea></label></div><div class="product-inline-error" id="product-form-error" role="alert"></div><div class="form-actions"><button class="button primary" type="submit">保存接入配置</button></div></form>`;}
  function importBody(){return `<form id="product-import-form" data-product-form data-contract-form><label class="field">选择技能资产包<input id="product-import-file" name="file" type="file" accept=".json,application/json"></label><p class="caption">文件包含 SKILL.md、依赖、上下文、输出模板和样例。</p><label class="field">或粘贴资产 JSON<textarea name="package" rows="9" class="product-code-input" placeholder="{ &quot;schema_version&quot;: &quot;senly.skill/v1&quot;, &quot;skill&quot;: { … } }"></textarea></label><div class="product-inline-error" id="product-import-error" role="alert"></div><div id="product-import-preview"></div><div class="form-actions"><button class="button" type="submit">核对资产</button><button class="button primary" type="button" data-product-action="commit-import" disabled>创建草稿副本</button></div></form>`;}
  let pendingImport=null,bound=false;
  function updateSearch(id,key,value){state()[key]=value;persist();const position=document.querySelector('#'+id)?.selectionStart;render();const n=document.querySelector('#'+id);n?.focus();if(typeof position==='number')n?.setSelectionRange?.(position,position);}
  function handleAction(element){
    const action=element.dataset.productAction,value=element.dataset.value,id=element.dataset.id,s=snapshot();
    if(action==='remove-chat-attachment'){const ctx=conversationContext(true);ctx.draft.attachments=ctx.draft.attachments.filter(item=>item.id!==id);const file=document.querySelector('#chat-file');if(file)file.value='';SenlyFeatures.syncConversation();persist();render();return;}
    if(action==='clarify-agent'){const message=saved.messages.find(item=>item.id===element.dataset.message&&item.clarification);if(!message)return;conversationCapability(id);const ctx=conversationContext(true);ctx.draft.text=message.question;const field=document.querySelector('#chat-form')?.elements.message;if(field){field.value=message.question;field.focus();}SenlyFeatures.syncConversation();persist();return;}
    if(action==='chat-source'){const ctx=conversationContext(true),a=currentAgent(id),value=ctx.inputs?.[a.id]||ctx.input||inputValueForAgent(a);return showModal(a.name+' · 当前资料',`<p>${esc(inputCaption(value))}</p><p class="caption">本次处理使用下列资料与当前 Skill 版本；结果保留资料快照与运行记录。</p><pre class="product-code" data-user-content>${esc(JSON.stringify(value,null,2))}</pre>`);}
    if(new Set(['register-agent','edit-integration','edit-skill','create-skill','open-import','commit-import','trial-skill']).has(action)&&!canConfigure())throw new Error('当前工作台可查看资料；编辑与配置由开发或管理岗位处理');
    if(action==='open-agent')return openAgent(id);
    if(action==='run-agent')return runAgent(id||state().agentId);
    if(action==='open-skill')return openSkill(id);
    if(action==='open-agent-runs'){state().agentId=id;state().agentTab='runs';persist();return navigateTo('A02',{agent:id});}
    if(action==='open-business'){const a=currentAgent(id);if(a.target==='I16'){SenlyBusinessV2.setRun(SenlyBusinessV2.ensureCaseRun().id);}return navigateTo(a.target,a.targetParams||{});}
    if(action==='agent-domain'){state().agentDomain=value;persist();return render();}
    if(action==='agent-clear'){state().agentDomain='全部';state().agentSearch='';persist();return render();}
    if(action==='agent-tab'){state().agentTab=value;persist();return render();}
    if(action==='preview-system')return systemPreview(currentAgent(id||state().agentId),element.dataset.system||currentAgent().systems[0]);
    if(action==='register-agent')return showModal('接入智能体',integrationForm(currentAgent(),true));
    if(action==='edit-integration')return showModal('编辑系统接入',integrationForm(currentAgent()));
    if(action==='skill-category'){state().skillCategory=value;persist();return render();}
    if(action==='skill-clear'){state().skillCategory='全部';state().skillSearch='';persist();return render();}
    if(action==='skill-file'){state().skillFile=value;persist();return render();}
    if(action==='skill-source'){state().skillSource=!state().skillSource;persist();return render();}
    if(action==='skill-read-version'){state().skillVersion=value;persist();return navigateTo('S02',{skill:s.slug,version:value});}
    if(action==='edit-skill')return showModal('编辑 SKILL.md',`<form id="product-skill-form" data-product-form data-contract-form><label class="field">技能说明<textarea name="instructions" class="product-code-input" rows="22" required>${esc(s.instructions)}</textarea></label><div class="product-inline-error" id="product-form-error" role="alert"></div><div class="form-actions"><span class="caption">保存为草稿，发布版本保持不变</span><button class="button primary" type="submit">保存草稿</button></div></form>`);
    if(action==='trial-skill'){state().trial=null;return showModal(s.name+' · 试运行',trialBody());}
    if(action==='view-trial'){const t=record().trialHistory.find(x=>x.id===id);if(t)return showModal(s.name+' · 运行记录',trialBody(t));return;}
    if(action==='fill-trial'){document.querySelector('#product-trial-form').elements.input.value=JSON.stringify(s.example.input,null,2);return;}
    if(action==='download-skill-file'){const name=state().skillFile||'SKILL.md';return download(s.slug+'-'+name.split('/').at(-1),filesFor(s)[name]||s.instructions,name.endsWith('.json')?'application/json;charset=utf-8':'text/markdown;charset=utf-8');}
    if(action==='download-skill-md')return download(s.slug+'-SKILL.md',s.instructions,'text/markdown;charset=utf-8');
    if(action==='download-template')return download(s.slug+'-result-template.md',s.template,'text/markdown;charset=utf-8');
    if(action==='download-result')return download(s.slug+'-result.md',templateResult(s),'text/markdown;charset=utf-8');
    if(action==='export-skill')return download(s.slug+'-'+(state().skillVersion==='draft'?'draft-r'+s.revision:s.version)+'.json',JSON.stringify(packageFor(),null,2),'application/json;charset=utf-8');
    if(action==='open-import'){pendingImport=null;return showModal('导入技能资产',importBody());}
    if(action==='commit-import'){if(!pendingImport)return;const created=importPackage(pendingImport);pendingImport=null;dialog.close();toast('已创建技能草稿：'+created.name);return navigateTo('S02',{skill:created.slug,version:'draft'});}
    if(action==='create-skill')return showModal('新建 Skill',`<form id="product-create-skill-form" data-product-form data-contract-form><div class="form-grid">${field('技能名称','name','','text','required placeholder="如 门店交接核查"')}${field('技能标识','slug','','text','required pattern="[a-z][a-z0-9-]{2,63}" placeholder="store-handover-review"')}${field('业务域','category','门店运营','text','required')}${field('负责人','owner',role(),'text','required')}<label class="field full">技能用途<textarea name="description" rows="3" required placeholder="说明使用场景、处理对象与交付结果"></textarea></label>${select('从已有结构开始','base',skillSeeds.map(s=>s.slug),'source-grounded-answer')}</div><div class="product-inline-error" id="product-form-error" role="alert"></div><div class="form-actions"><button class="button primary" type="submit">创建技能草稿</button></div></form>`);
    if(action==='fill-agent-prompt'){const n=document.querySelector('#chat-form')?.elements.message;if(n){n.value=currentAgent(id).prompt;n.focus();SenlyFeatures.syncConversation();persist();}}
  }
  async function handleSubmit(form){
    if(!canConfigure())throw new Error('当前工作台没有配置权限，请由开发或管理岗位处理');
    const f=Object.fromEntries(new FormData(form)),s=snapshot();
    if(form.id==='product-skill-form'){saveDraft(s.slug,{instructions:f.instructions});dialog.close();toast('技能说明已保存为草稿');navigateTo('S02',{skill:s.slug,version:'draft'});}
    if(form.id==='product-context-form'){
      const roles=text(f.roles).split(/[,，]/).map(x=>x.trim()).filter(Boolean);if(!roles.length||!text(f.scope).trim()||!(Number(f.budget)>0))throw new Error('请填写范围、使用岗位和正数预算');
      saveDraft(s.slug,{context:{scope:text(f.scope).trim(),roles,budget:Number(f.budget),sourcePolicy:text(f.sourcePolicy).trim(),retention:text(f.retention).trim()}});toast('上下文配置已保存为草稿');navigateTo('S03',{skill:s.slug,version:'draft'});
    }
    if(form.id==='product-binding-form'){
      if(!record(s.slug).releases.length)throw new Error('当前技能尚未发布，完成版本发布后才能绑定智能体');
      const selected=new FormData(form).getAll('agents');for(const a of agentSeeds){const base=state().bindings[a.id]||[a.skill],without=base.filter(x=>x!==s.slug);state().bindings[a.id]=selected.includes(a.id)?[...without,s.slug]:without;}persist();toast('智能体绑定已保存');render();
    }
    if(form.id==='product-template-form'){if(!f.template.trim())throw new Error('请填写输出模板');saveDraft(s.slug,{template:f.template});toast('输出模板已保存为草稿');navigateTo('S05',{skill:s.slug,version:'draft'});}
    if(form.id==='product-trial-form'){
      let value;try{value=JSON.parse(f.input);}catch{throw new Error('输入不是有效 JSON，请检查引号、逗号和括号');}
      const trial=runTrial(s.slug,value);document.querySelector('.product-modal').innerHTML=trialBody(trial);
    }
    if(form.id==='product-integration-form'||form.id==='product-register-form'){
      const a=currentAgent(f.agentId||state().agentId),system=text(f.system).trim();if(!system||!text(f.entry).trim()||!text(f.contextMapping).trim())throw new Error('请填写业务系统、入口位置与上下文映射');
      state().integrations[a.id]={...state().integrations[a.id],systems:[...new Set([system,...a.systems])],entry:text(f.entry).trim(),channel:f.channel,owner:text(f.owner).trim(),contextMapping:text(f.contextMapping).trim(),resultMode:text(f.resultMode).trim(),connectionChecks:{...(a.connectionChecks||{}),[system]:a.systems.includes(system)?'已接入':'待联调'}};state().agentId=a.id;state().agentTab='integration';persist();dialog.close();toast('接入配置已保存');navigateTo('A02',{agent:a.id});
    }
    if(form.id==='product-import-form'){
      const file=form.querySelector('input[type="file"]').files[0];let source=f.package;if(file){if(file.size>1024*1024)throw new Error('资产包超过 1 MB，请移除无关内容后重试');source=await file.text();}if(!text(source).trim())throw new Error('请选择文件或粘贴资产内容');
      let value;try{value=JSON.parse(source);}catch{throw new Error('无法读取资产 JSON，请检查文件格式');}const clean=validatePackage(value);pendingImport=value;form.querySelector('#product-import-preview').innerHTML=`<div class="product-import-card"><h3>${esc(clean.name)}</h3>${facts({技能标识:clean.slug,版本:clean.version,业务域:clean.category,负责人:clean.owner,输入:clean.inputs.length+' 项',步骤:clean.steps.length+' 个',依赖:clean.dependencies.length+' 项',保存方式:state().skills[clean.slug]?'创建副本，不覆盖当前资产':'创建新技能草稿'})}</div>`;form.querySelector('[data-product-action="commit-import"]').disabled=false;
    }
    if(form.id==='product-create-skill-form'){
      const slug=text(f.slug).trim();if(!/^[a-z][a-z0-9-]{2,63}$/.test(slug)||['constructor','prototype','__proto__'].includes(slug))throw new Error('请填写有效的技能标识');if(Object.hasOwn(state().skills,slug))throw new Error('该标识已存在，请使用另一个名称');
      const base=snapshot(f.base,record(f.base).releases.at(-1)?.version);const next={...clone(base),slug,name:text(f.name).trim(),description:text(f.description).trim(),category:text(f.category).trim(),owner:text(f.owner).trim(),version:'v0.1.0',agents:[]};next.instructions=skillMarkdown(next);const created=importPackage({schema_version:'senly.skill/v1',skill:next});dialog.close();toast('技能草稿已创建');navigateTo('S02',{skill:created.slug,version:'draft'});
    }
  }
  function reportError(error,form=null){
    let target=form?.querySelector('.product-inline-error');
    if(!target&&form?.isConnected){target=document.createElement('div');target.className='product-inline-error';target.setAttribute('role','alert');const actions=form.querySelector('.form-actions');form.insertBefore(target,actions||null);}
    if(!target&&dialog.open)target=dialog.querySelector('.product-modal .product-inline-error');
    if(target)target.textContent=error.message||text(error);else toast(error.message||text(error));
  }
  function mount(id){
    if(!bound){bound=true;
      document.addEventListener('click',event=>{const el=event.target.closest('[data-product-action]');if(!el)return;event.preventDefault();event.stopPropagation();try{handleAction(el);}catch(error){reportError(error);}},true);
      document.addEventListener('submit',event=>{
        const form=event.target;if(form.id==='chat-form'){event.preventDefault();event.stopImmediatePropagation();try{handleAgentChat(form);}catch(error){reportError(error);}return;}
        if(!form.hasAttribute('data-product-form'))return;event.preventDefault();event.stopImmediatePropagation();const errorBox=form.querySelector('.product-inline-error');if(errorBox)errorBox.textContent='';handleSubmit(form).catch(error=>reportError(error,form));
      },true);
      document.addEventListener('change',event=>{const n=event.target;
        if(n.closest('#chat-form')&&n.name==='capability')conversationCapability(n.value);
        if(n.id==='chat-file')attachConversationFile(n.files?.[0]);
        if(n.id==='product-period'){state().period=n.value;persist();render();}
        if(n.id==='product-skill-version'){state().skillVersion=n.value;persist();navigateTo(active.screen_id,{skill:state().skillId,version:n.value});}
        if(n.id==='product-import-file'||n.name==='package'&&n.closest('#product-import-form')){pendingImport=null;const form=n.closest('form');form.querySelector('[data-product-action="commit-import"]').disabled=true;form.querySelector('#product-import-preview').innerHTML='';}
      });
      document.addEventListener('input',event=>{const n=event.target;if(n.closest('#chat-form')){SenlyFeatures.syncConversation();persist();}if(n.id==='product-agent-search')updateSearch(n.id,'agentSearch',n.value);if(n.id==='product-skill-search')updateSearch(n.id,'skillSearch',n.value);if(n.name==='package'&&n.closest('#product-import-form')){pendingImport=null;n.closest('form').querySelector('[data-product-action="commit-import"]').disabled=true;}});
      dialog.addEventListener('close',()=>dialog.classList.remove('product-v3-dialog'));
    }
    if(!canConfigure()&&routes.has(id)){
      document.querySelectorAll('.product-v3 form[data-product-form]').forEach(form=>{form.querySelectorAll('input,textarea,select').forEach(control=>{if(control.tagName==='SELECT'||control.type==='checkbox')control.disabled=true;else control.readOnly=true;});form.querySelectorAll('button[type="submit"]').forEach(button=>button.remove());});
      document.querySelectorAll('.product-v3 [data-product-action="open-import"],.product-v3 [data-product-action="trial-skill"]').forEach(button=>button.remove());
    }
    if(id==='W02'||id==='W03')mountConversation();
  }
  function renderPage(id){if(!routes.has(id)&&id!=='S04')return null;const error=parseSelection(id);if(error)return error;if(id==='S04')return null;const renderers={A01:agentCenter,A02:agentDetail,S01:skillCenter,S02:skillDocument,S03:skillContext,S05:skillTemplate,S06:skillVersions};return renderers[id]();}
  function dispose(){/* Events are delegated; no per-route resources remain mounted. */}
  return {render:renderPage,mount,dispose,registerAssets,agents,skills,agentSummary,openAgent,openSkill,runAgent,clearConversationContext,messageHtml,runAgentId,runsFor,state,snapshot,record,evaluateSkill,runTrial,saveDraft,packageFor,validatePackage,importPackage,filesFor,templateResult,exportConversationContext,restoreConversationContext,captureConversationDraft,routeQuestion};
})();
if(typeof window!=='undefined')window.SenlyProductV3=SenlyProductV3;
