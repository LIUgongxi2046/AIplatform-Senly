'use strict';

// Personal working copies, submitted snapshots and enterprise publications are
// distinct records. The existing enterprise knowledge/version store is read as
// a source and is never rewritten by a personal contribution.
const SenlyKnowledgeV7 = (() => {
  const clone = value => structuredClone(value);
  const E = value => esc(value);
  const TODAY = '2026-11-08';
  const STATUS = {draft:'个人草稿',pending:'审核中',returned:'退回修改',approved:'已入库',withdrawn:'已撤回'};
  const AUDIENCE = {business:'业务部门',developer:'开发部门',company:'企业内部'};
  const PERSONAL_LEVELS = {'经营复核':'sensitive','库存协作':'sensitive','客户服务':'sensitive','岗位协作':'internal','活动复盘':'sensitive','开发方法':'sensitive','接口实践':'sensitive','数据接入':'sensitive','质量方法':'internal','运行排查':'sensitive'};
  const PROFILES = {
    employee:{key:'employee',name:'李晓晴',department:'广东运营中心',roles:['运营主管','运营岗位'],scopes:['广东运营中心','广东直营门店','广州区域运营','区域财务与运营','广东库存管理岗位','广东客户服务岗位','运营岗位员工','客服与区域运营','运营岗位新员工']},
    developer:{key:'developer',name:'赵诚',department:'AI 平台研发组',roles:['应用负责人','运营岗位'],scopes:['AI 平台研发组','经营助手维护人员','知识管理员与内容责任人','知识管理员与应用负责人','广东运营中心','广东直营门店','广州区域运营','运营岗位员工','运营岗位新员工']},
    governance:{key:'governance',name:'陈嘉宁',department:'平台管理组',roles:['知识管理员'],scopes:[]}
  };
  const NEW_PAGES = [
    ['K15','K01','2','我的上报','list','提交版本、审核意见、入库记录与撤回'],
    ['K16','K01','2','企业知识','list','按当前组织与岗位查阅已发布知识'],
    ['K17','K01','2','个人知识编辑','editor','本人草稿、来源与修订记录'],
    ['K18','K15','3','知识上报详情','detail','固定提交版本、处理进度与复核意见'],
    ['K19','K16','3','企业知识详情','detail','发布正文、版本、来源与查阅权限'],
    ['K20','','1','企业知识审核','list','业务与开发上报、复核、入库与审计'],
    ['K21','K20','2','知识审核详情','review','核对提交快照、来源与建议范围']
  ];
  const LEGACY = new Set(Array.from({length:13},(_,i)=>'K'+String(i+2).padStart(2,'0')));
  let installed = false;
  const originalMethods = {};
  const now = () => new Date().toISOString();
  const validDate = value => {
    if(!/^\d{4}-\d{2}-\d{2}$/.test(value || ''))return false;
    const time=Date.parse(value+'T00:00:00Z');
    return Number.isFinite(time) && new Date(time).toISOString().slice(0,10)===value;
  };
  const displayTime = value => !value ? '—' : Number.isFinite(Date.parse(value)) ? new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'short'}).format(new Date(value)) : value;
  const role = () => SenlyBusinessV2.context().workbench;
  const actor = () => PROFILES[role()] || PROFILES.employee;
  const params = () => new URLSearchParams(location.hash.split('?')[1] || '');
  const deepFreeze = value => {if(value && typeof value==='object' && !Object.isFrozen(value)){Object.values(value).forEach(deepFreeze);Object.freeze(value);}return value;};
  const snapshotOf = doc => ({title:doc.title,category:doc.category,tags:doc.tags,body:doc.body,sourceName:doc.sourceName,sourceVersion:doc.sourceVersion,sourceLocator:doc.sourceLocator,revision:doc.revision,owner:doc.owner,ownerRole:doc.ownerRole,updatedAt:doc.updatedAt});
  const signature = value => JSON.stringify({title:value.title,category:value.category,tags:value.tags,body:value.body,sourceName:value.sourceName,sourceVersion:value.sourceVersion,sourceLocator:value.sourceLocator});
  const btn7 = (label,action,id='',primary=false,extra='') => `<button type="button" class="button${primary?' primary':''}" data-k7-action="${E(action)}" data-k7-id="${E(id)}" ${extra}>${E(label)}</button>`;
  const href = (id,values={}) => {const q=new URLSearchParams();Object.entries(values).forEach(([key,value])=>{if(value!==null && value!==undefined && value!=='')q.set(key,String(value));});return '#'+id+(q.toString()?'?'+q.toString():'');};
  const anchor = (id,label,values={},cls='button') => `<a class="${cls}" href="${E(href(id,values))}">${E(label)}</a>`;
  const go7 = (id,values={}) => {const target=href(id,values);dialog.close();if(location.hash===target)render();else location.hash=target;};
  const state = () => {
    if(!saved.knowledgeV7)seed();
    if(saved.knowledgeV7.directoryVersion!==VAULT_DIRECTORY_META.version){hydrateDirectoryMetadata(saved.knowledgeV7);persist();}
    return saved.knowledgeV7;
  };
  const nextId = prefix => prefix+'-'+String(++state().counter).padStart(5,'0');
  const currentProject = () => {const id=params().get('project');return id && typeof SenlyDevV4!=='undefined' ? SenlyDevV4.projects().find(project=>project.id===id) || null : null;};
  const table7 = (headers,rows,emptyText='当前范围没有记录') => `<div class="table-wrap k7-table"><table><thead><tr>${headers.map(h=>`<th scope="col">${E(h)}</th>`).join('')}</tr></thead><tbody>${rows.length?rows.map(row=>'<tr>'+row.map(cell=>'<td>'+cell+'</td>').join('')+'</tr>').join(''):`<tr><td colspan="${headers.length}"><div class="k7-empty">${E(emptyText)}</div></td></tr>`}</tbody></table></div>`;
  const statusPill = status => pill(STATUS[status] || status);
  const memberNotice = () => `<div class="k7-access-band">${icon('lock-keyhole')}<span><strong>${E(actor().name)} · ${E(actor().department)}</strong><small>个人知识仅本人编辑 · 上报版本由审核人复核 · 企业知识按授权查阅</small></span>${pill('企业正文只读')}</div>`;
  const directoryMeta = (record,defaults={}) => SenlyKnowledgeV2.directoryMeta(record,defaults);
  const directoryBadges = record => SenlyKnowledgeV2.directoryBadges(record);

  function hydrateDirectoryMetadata(s) {
    for(const doc of s.personal)doc.directoryMeta ??= directoryMeta(doc,{department:PROFILES[doc.ownerRole]?.department,confidentiality:PERSONAL_LEVELS[doc.category] || 'unclassified'});
    for(const sub of s.submissions)sub.directoryMeta ??= deepFreeze(directoryMeta({department:sub.department},{confidentiality:PERSONAL_LEVELS[sub.snapshot.category] || 'unclassified'}));
    for(const record of s.publications){
      record.directoryMetadata ??= {};
      for(const version of record.versions){
        const source=s.submissions.find(sub=>sub.id===version.reviewId);
        record.directoryMetadata[version.id] ??= deepFreeze(source?clone(source.directoryMeta):directoryMeta(version));
      }
    }
    s.directoryVersion=VAULT_DIRECTORY_META.version;
    return s;
  }

  function safeMarkdown(body) {
    const html=SenlyEditors.renderMarkdown(String(body || ''));
    const parsed=new DOMParser().parseFromString(html,'text/html');
    parsed.body.querySelectorAll('script,style,iframe,object,embed,form,input,button,textarea,select,link,meta,svg,math').forEach(node=>node.remove());
    parsed.body.querySelectorAll('*').forEach(node=>Array.from(node.attributes).forEach(attribute=>{
      const name=attribute.name.toLowerCase(),value=attribute.value.trim();
      if(name.startsWith('on') || ['srcdoc','style'].includes(name) || ((name==='href'||name==='src') && !/^(#|https:\/\/|data:image\/(png|jpeg|webp);base64,)/i.test(value)))node.removeAttribute(attribute.name);
    }));
    return parsed.body.innerHTML;
  }

  function templates() {
    return [
      {id:'PK-EMP-001',ownerRole:'employee',title:'经营日报人工补录要点',category:'经营复核',tags:'日报, 跨日退款, 来源批次',revision:3,status:'draft',sourceName:'经营指标口径',sourceVersion:'v2.4',sourceLocator:'净额与跨日退款',body:`# 经营日报人工补录要点\n\n## 资料准备\n\n11 月 7 日体育西店净销售额为 ¥86,420，退款 ¥1,760。补录前先核对门店、营业日和 ERP-20261108-0845 批次，跨日退款另列原订单日期。\n\n| 核对项 | 所需材料 | 当前处理 |\n| --- | --- | --- |\n| 销售与退款批次 | ERP 汇总与退款登记 | 同一统计截止点 |\n| 跨日退款 2 笔 | 原订单日期、退款日期 | 按现行口径单列 |\n| 1 笔晚到记录 | 来源更新时刻 | 待补充核查依据 |\n\n## 人工补录\n\n保留原值、修正值、原因和复核人。未拿到原始批次时先登记待补材料，不将上一日金额填入当日。\n\n## 待补充\n\n- 收集晚到记录的原始导出文件\n- 对照已发布口径复核原订单归属\n- 提交区域运营复核后归档`},
      {id:'PK-EMP-002',ownerRole:'employee',title:'冷链到货异常记录模板',category:'库存协作',tags:'到货, 批次, 温控记录',revision:2,status:'pending',sourceName:'库存异常处理',sourceVersion:'v2.3',sourceLocator:'到货核验与异常交接',audience:'business',body:`# 冷链到货异常记录模板\n\n## 记录字段\n\n| 字段 | 本次记录 | 依据 |\n| --- | --- | --- |\n| 原履约单 | FUL-1107-0036 | ERP 履约记录 |\n| 商品与批次 | 以原单商品、单位及批次为准 | 送货单 |\n| 外包装 | 1 箱封签需复核 | 现场照片 03 |\n| 温控附件 | 司机尚未补齐途中记录 | 交接登记 |\n\n## 交接动作\n\n先保留到货时间、承运人、签收人及附件编号；将待复核批次与可用库存区分。温控依据未完整前由质量岗位确认后续处理，门店记录人不自行改写验收结论。\n\n## 附件\n\n现场照片 3 张、送货单 1 份、待补温控记录 1 项。记录模板只整理交接字段，不替代已发布质量制度。`},
      {id:'PK-EMP-003',ownerRole:'employee',title:'会员回访未接通的交接记录',category:'客户服务',tags:'回访, 工单, 交接',revision:3,status:'returned',sourceName:'客服回访记录规范',sourceVersion:'v1.0',sourceLocator:'回访与责任交接',audience:'business',returnReason:'请补充回访时间、原工单和下一次责任岗位；正文中不要存放会员完整电话。',body:`# 会员回访未接通的交接记录\n\n## 当前工单\n\n关联 CS-1107-0066 的后续回访，原工单完成状态保持。会员联系信息在 CRM 中按岗位读取，知识正文只记录脱敏业务编号。\n\n| 尝试 | 时间 | 结果 | 后续责任 |\n| --- | --- | --- | --- |\n| 第 1 次 | 11-07 10:20 | 未接通 | 客服早班 |\n| 第 2 次 | 11-07 16:40 | 未接通 | 客服晚班 |\n| 第 3 次 | 11-08 09:30 | 已留工作提醒 | 何敏核查回执 |\n\n## 补充后的交接项\n\n保留关联后续单编号、回访时段、结果来源、下一次责任岗位及计划时间。禁止把未接通填为已联系；有新的物流信息时先更新后续单草稿再申请发送。`},
      {id:'PK-EMP-004',ownerRole:'employee',title:'门店双人交接核对表使用说明',category:'岗位协作',tags:'交接, 资料, 核对表',revision:2,status:'approved',sourceName:'门店交接班记录规范',sourceVersion:'v1.8',sourceLocator:'必填内容与接收核查',audience:'company',body:`# 门店双人交接核对表使用说明\n\n## 使用范围\n\n供门店员工交接未完成工作时核对字段。原业务记录保留在原系统，表格只汇总编号和下一步。\n\n| 事项 | 交出人填写 | 接收人核对 |\n| --- | --- | --- |\n| 原任务 | 编号、当前状态 | 能否打开同一条任务 |\n| 工作资料 | 版本、来源、附件清单 | 是否齐全且在有效期内 |\n| 下一步 | 动作、责任岗位、期限 | 是否接受责任与期限 |\n\n## 使用步骤\n\n交出人填写后三项，接收人逐项确认。资料不足时保留待接收，并列明缺少的文件或字段；不要通过新建同名任务掩盖原事项。\n\n## 归档\n\n归档记录保留两名员工、确认时间与资料版本，便于后续按原任务追溯。`},
      {id:'PK-EMP-005',ownerRole:'employee',title:'跨日退款核对的个人笔记',category:'经营复核',tags:'退款, 结算, 个人笔记',revision:4,status:'draft',sourceName:'退款与跨日核对流程',sourceVersion:'v1.6',sourceLocator:'退款归属核查',body:`# 跨日退款核对的个人笔记\n\n## 本周需要复核的记录\n\n| 原订单 | 退款登记 | 差异 | 当前依据 |\n| --- | --- | --- | --- |\n| SO-202610-0564 | RF-202611-019 | -100 元调整单独列示 | 财务调整说明 |\n| SO-202610-0566 | 尚无对应结算 | 待核对缺单 | 原销售明细 |\n| SO-202610-0568 | 结算金额相同 | 无差异 | 原结算批次 |\n\n## 个人检查顺序\n\n确认业务编号后再核对金额；整笔缺单与已有单据的金额调整分开处理。对于退回补充材料的事项，保留原退回原因和补充后的新版本。\n\n## 需要向财务确认\n\n哪些差异进入当期调整，哪些保持原账期追踪，均引用财务确认记录，不在个人笔记中作为正式口径发布。`},
      {id:'PK-EMP-006',ownerRole:'employee',title:'区域活动资料清单',category:'活动复盘',tags:'活动, 资料, 附件',revision:1,status:'withdrawn',sourceName:'会员日活动复盘模板',sourceVersion:'v2.0',sourceLocator:'活动资料范围',audience:'business',body:`# 区域活动资料清单\n\n## 范围\n\n广州区域 12 家门店的会员日资料整理。活动方案、费用依据、交易汇总和服务工单分别登记。\n\n| 材料 | 已收到 | 待补充 |\n| --- | --- | --- |\n| 已审核活动方案 | 1 份 | 无 |\n| 门店执行记录 | 10 家 | 2 家签收信息 |\n| 活动费用依据 | 4 项 | 1 项费用归属 |\n| 客服反馈记录 | 6 条 | 处理完成回执 |\n\n本次上报因两家门店资料未齐已撤回，补齐后重新提交独立版本。`},
      {id:'PK-EMP-007',ownerRole:'employee',title:'补货包装变更核查卡',category:'库存协作',tags:'包装变更, 审批版本, 单位',revision:3,status:'pending',sourceName:'补货申请复核清单',sourceVersion:'v2.2',sourceLocator:'申请变更与原批准版本',audience:'business',body:`# 补货包装变更核查卡\n\n## 核对对象\n\n原批准为 80 包、¥320；新草稿为 96 包、¥384。核查时保留商品编号、原单位、换算依据、草稿版本和审批记录。\n\n| 项目 | 原批准 r1 | 新草稿 r2 |\n| --- | --- | --- |\n| 数量 | 80 包 | 96 包 |\n| 金额 | ¥320 | ¥384 |\n| 包装依据 | 原包装记录 | 新包装换算待确认 |\n| 处理 | 只读保留 | 重新复核 |\n\n## 交接要求\n\n旧审批不自动适用新数量或单位。资料提交人补齐换算来源，原系统审核通过后再继续业务处理；保持旧请求与新草稿的版本关系。`},
      {id:'PK-EMP-008',ownerRole:'employee',title:'新店开业资料检查表',category:'岗位协作',tags:'开业, 排班, 设备',revision:2,status:'approved',snapshotRevision:1,sourceName:'开店与闭店检查表',sourceVersion:'v2.1',sourceLocator:'开店检查',audience:'business',body:`# 新店开业资料检查表\n\n## 已发布的检查项\n\n排班签到、收银设备、交接待办和价格标签四类资料按门店保存。\n\n| 检查项 | 当前准备情况 | 责任岗位 |\n| --- | --- | --- |\n| 当班排班 | 6 人计划已登记 | 值班店长 |\n| 收银设备 | 两台设备登录结果 | 终端支持 |\n| 工作交接 | 3 项已列出原编号 | 区域运营 |\n| 价格标签 | 促销区 12 项 | 门店运营 |\n\n## 本人新增修订\n\n增加开业前一天的资料完整性检查，以及未完成项的预计补齐时间。本段尚在个人修订中，入库版本保持 r1。`},
      {id:'PK-DEV-001',ownerRole:'developer',title:'Agent 发布变更清单',category:'开发方法',tags:'项目, 版本, 发布',revision:4,status:'draft',sourceName:'知识发布与版本管理',sourceVersion:'v2.0',sourceLocator:'版本固定与发布记录',body:`# Agent 发布变更清单\n\n## 本次包范围\n\n配置、工作流、Prompt、Skill、工具契约、知识版本和运行环境需要在同一项目中固定。\n\n| 检查项 | 核查内容 | 失败处理 |\n| --- | --- | --- |\n| 项目身份 | project_id 与工作流归属 | 阻止跨项目使用报告 |\n| 版本签名 | 当前配置与评估签名一致 | 重新执行评估 |\n| 运行环境 | 凭证引用、网络范围、预算 | 保持待配置状态 |\n| 回滚目标 | 同一环境的历史发布包 | 保留原部署历史 |\n\n## 当前待办\n\n库存项目测试环境凭证待映射；财务项目代码入口未与文件定义一致。这两项完成后再生成当前版本的验收证据。`},
      {id:'PK-DEV-002',ownerRole:'developer',title:'MCP 工具幂等响应排查记录',category:'接口实践',tags:'MCP, 请求记录, 幂等',revision:2,status:'pending',sourceName:'经营日报 Skill 输入与验收',sourceVersion:'v1.0',sourceLocator:'工具来源与回执',audience:'developer',body:`# MCP 工具幂等响应排查记录\n\n## 原请求关联\n\n调用方保留请求编号、业务对象、参数指纹与凭证引用。未知回执继续查询原请求，不能使用新的幂等键再次提交同一写入。\n\n| 分支 | 需要的证据 | 处理 |\n| --- | --- | --- |\n| 参数与原请求一致 | 原请求号、指纹 | 读取原结果 |\n| 相同幂等键但参数变化 | 差异字段 | 拒绝冲突 |\n| 调用超时且无回执 | 写入尝试记录 | 等待核查 |\n| 业务系统已接受 | 原单据与回执 | 返回同一业务编号 |\n\n## 日志字段\n\n项目、环境、工具版本、request_id、trace_id、业务对象、状态与耗时分别记录；凭证只保留引用，不记录明文密钥。`},
      {id:'PK-DEV-003',ownerRole:'developer',title:'SQL 数据源字段变更映射笔记',category:'数据接入',tags:'字段, 契约, 兼容',revision:3,status:'returned',sourceName:'知识检索验收题集',sourceVersion:'v1.0',sourceLocator:'输入与来源版本',audience:'developer',returnReason:'请补充字段类型、旧客户端行为与未通过用例；仅列字段名不足以复核兼容性。',body:`# SQL 数据源字段变更映射笔记\n\n## 新旧契约对照\n\n| 字段 | 旧类型 | 新类型 | 处理方式 |\n| --- | --- | --- | --- |\n| region_code | string | string | 保留原区域映射 |\n| source_snapshot | 无 | string | 新响应必填，旧客户端忽略 |\n| amount | number | decimal string | 不兼容，等待适配 |\n| request_revision | integer | integer | 保持业务版本核查 |\n\n## 补充用例\n\n金额包含小数、区域编号缺失、来源快照为空、旧客户端反序列化四类用例分别记录。金额字段的类型变化未通过兼容核查，不标为已发布。`},
      {id:'PK-DEV-004',ownerRole:'developer',title:'检索引用核查记录使用说明',category:'质量方法',tags:'检索, 引用, 样本',revision:2,status:'approved',sourceName:'知识检索验收题集',sourceVersion:'v1.0',sourceLocator:'引用证据字段',audience:'developer',body:`# 检索引用核查记录使用说明\n\n## 必须保留的来源字段\n\n文档编号、发布版本、片段编号、原文位置和内容指纹用于定位引用。只记录标题不能复现该次证据。\n\n| 核查 | 通过条件 | 待处理情况 |\n| --- | --- | --- |\n| 文档与版本 | 固定版本确实存在 | 版本缺失 |\n| 片段位置 | 能定位原文片段 | 位置过期或缺失 |\n| 使用范围 | 组织、岗位与有效期一致 | 越权或过期 |\n| 答案支持 | 可定位原句或有人工标注 | 改写待复核 |\n\n## 报告使用\n\n失败和待人工确认样本保留在评估分母中。文档或样本更新后，原报告继续作为历史记录，新发布使用当前版本的新结果。`},
      {id:'PK-DEV-005',ownerRole:'developer',title:'工作流断点复现笔记',category:'开发方法',tags:'调试, 快照, 节点',revision:2,status:'draft',sourceName:'Agent 开发项目配置',sourceVersion:'草稿 r4',sourceLocator:'测试环境与调试输入',body:`# 工作流断点复现笔记\n\n## 可复现输入\n\n固定输入 JSON、项目版本、运行环境及断点节点。暂停后的运行继续使用启动时的快照，不读取后来修改的凭证或Prompt。\n\n| 状态 | 操作 | 期望结果 |\n| --- | --- | --- |\n| 断点暂停 | 修改配置后继续 | 原Run仍读旧快照 |\n| 等待服务 | 查看工具请求 | 不生成成功回执 |\n| 人工复核 | 填写意见后确认 | 保存实际复核人 |\n| 已停止 | 再次点击继续 | 不重开原Run |\n\n记录中同时保留前一节点输出和当前节点输入，避免只看最终回复猜测失败位置。`},
      {id:'PK-DEV-006',ownerRole:'developer',title:'会话取消与恢复的事件约定',category:'接口实践',tags:'事件, 会话, 恢复',revision:1,status:'pending',sourceName:'Agent 运行记录',sourceVersion:'2026-11-07',sourceLocator:'取消、恢复与晚到回执',audience:'developer',body:`# 会话取消与恢复的事件约定\n\n## 事件关联\n\n每个事件保留 run_id、session_id、sequence 与业务对象。重复事件不重复触发后续动作；旧序号不覆盖较新的状态。\n\n| 事件 | 当前状态 | 处理 |\n| --- | --- | --- |\n| cancel | 运行中 | 记录取消请求与实际结果 |\n| resume | 等待人工 | 使用原Run和原输入快照 |\n| resume | 已结束 | 创建关联后续Run |\n| late_receipt | 已取消 | 关联原请求，保留审计 |\n\n## 用户反馈\n\n取消请求已发出与执行已停止分别显示，外部系统回执未知时保持待确认。`},
      {id:'PK-DEV-007',ownerRole:'developer',title:'评估样本重复识别笔记',category:'质量方法',tags:'评估集, 去重, 分母',revision:1,status:'draft',sourceName:'知识检索验收题集',sourceVersion:'v1.0',sourceLocator:'样本来源与内容版本',body:`# 评估样本重复识别笔记\n\n## 核查字段\n\n问题、答案、引用版本、岗位上下文和来源任务共同组成样本指纹。仅问题相同但岗位权限不同，应保留为独立权限用例。\n\n| 情况 | 是否合并 | 依据 |\n| --- | --- | --- |\n| 同一次检索重复回流 | 是 | retrieval_id 相同 |\n| 同问题，不同授权岗位 | 否 | 权限预期不同 |\n| 同问题，资料新版本 | 否 | 新版本建立新样本版本 |\n| 同来源，人工修正答案 | 否 | 保留历史实验快照 |\n\n报告需要同时给出样本总数、通过、未通过和待人工确认，不能通过删掉难例提高通过率。`},
      {id:'PK-DEV-008',ownerRole:'developer',title:'模型响应延迟归因步骤',category:'运行排查',tags:'模型, 节点, 延迟',revision:1,status:'approved',sourceName:'Agent 执行链路',sourceVersion:'2026-11-07',sourceLocator:'节点输入输出与计量记录',audience:'company',body:`# 模型响应延迟归因步骤\n\n## 查看顺序\n\n先定位原Run和时间范围，再查看各节点的开始、结束和等待状态。模型、知识检索、工具网络和人工等待分别统计。\n\n| 节点类型 | 需要的记录 | 不应混入 |\n| --- | --- | --- |\n| 模型 | 调用回执、开始结束时刻 | 人工等待时长 |\n| 检索 | 文档版本、索引、命中数 | 后续工具耗时 |\n| 外部工具 | request_id、重试、回执 | 上一轮调用 |\n| 人工确认 | 分配与确认事件 | 模型P95 |\n\n缺少真实计量回执时保留未知；本地规则处理记录不补造模型Token或供应商费用。`}
    ];
  }

  function seed() {
    if(saved.knowledgeV7?.schemaVersion===1)return hydrateDirectoryMetadata(saved.knowledgeV7);
    const s={schemaVersion:1,counter:100,personal:[],submissions:[],publications:[],views:{},bookmarks:{},retrievalRuns:[],audit:[]};
    saved.knowledgeV7=s;
    templates().forEach((t,index)=>{
      const p=PROFILES[t.ownerRole],at=`2026-11-${String(7-(index%4)).padStart(2,'0')}T${String(9+(index%8)).padStart(2,'0')}:20:00+08:00`;
      const doc={...clone(t),owner:p.name,createdAt:'2026-10-30T09:30:00+08:00',updatedAt:at,history:[]};
      delete doc.status;delete doc.returnReason;delete doc.audience;delete doc.snapshotRevision;
      doc.history.push(deepFreeze({...snapshotOf(doc),savedBy:p.name,reason:'整理个人工作记录'}));s.personal.push(doc);
      if(t.status==='draft')return;
      const snapshot=snapshotOf(doc);snapshot.revision=t.snapshotRevision || (t.status==='returned'?doc.revision-1:doc.revision);
      if(t.snapshotRevision)snapshot.body=snapshot.body.split('\n\n## 本人新增修订')[0];
      if(t.status==='returned')snapshot.body=snapshot.body.split('\n\n## 补充')[0]+'\n\n补充依据待整理。';
      const sub={id:'SUB-'+t.id.slice(3)+'-01',personalId:t.id,ownerRole:p.key,owner:p.name,department:p.department,snapshot:deepFreeze(snapshot),audience:t.audience || (p.key==='developer'?'developer':'business'),effectiveAt:TODAY,expiresAt:'2027-11-07',purpose:'供同岗位员工复用本次已核对的工作方法与记录字段。',status:t.status,submittedAt:at,events:[{at,actor:p.name,action:'提交知识',detail:'固定个人修订 r'+snapshot.revision+'，提交后原文不变'}]};
      if(t.status==='returned'){sub.decision=deepFreeze({type:'return',reviewer:'陈嘉宁',at:'2026-11-07T10:30:00+08:00',reason:t.returnReason});sub.events.push({at:sub.decision.at,actor:'陈嘉宁',action:'退回修改',detail:sub.decision.reason});}
      if(t.status==='withdrawn')sub.events.push({at:'2026-11-07T14:30:00+08:00',actor:p.name,action:'撤回上报',detail:'补齐资料后重新提交'});
      if(t.status==='approved'){
        sub.decision=deepFreeze({type:'approve',reviewer:'陈嘉宁',at:'2026-11-07T11:10:00+08:00',reason:'已核对正文、来源与适用范围，可按提交版本入库。'});
        const publication=publicationFrom(sub,'v1.0');s.publications.push({id:publication.documentId,personalId:doc.id,versions:[deepFreeze(publication)],currentVersionId:publication.id});sub.publishedId=publication.documentId;sub.publishedVersionId=publication.id;sub.events.push({at:sub.decision.at,actor:'陈嘉宁',action:'审核通过并入库',detail:publication.id});
      }
      s.submissions.push(sub);
    });
    hydrateDirectoryMetadata(s);persist();return s;
  }

  function publicationFrom(sub,version) {
    const id='ENT-'+sub.personalId;
    return {id:id+'@'+version,documentId:id,noteId:id,version,title:sub.snapshot.title,body:sub.snapshot.body,category:sub.snapshot.category,tags:sub.snapshot.tags,owner:sub.owner,audience:sub.audience,meta:{owner:sub.owner,scope:AUDIENCE[sub.audience],roles:[AUDIENCE[sub.audience]+'已授权员工'],sourceFile:sub.snapshot.sourceName,sourceVersion:sub.snapshot.sourceVersion,sourceLocator:sub.snapshot.sourceLocator,effectiveAt:sub.effectiveAt,expiresAt:sub.expiresAt,allowDownload:true,allowRetrieval:true},publishedAt:sub.decision?.at || now(),reviewer:sub.decision?.reviewer || actor().name,reviewId:sub.id,sourceRevision:sub.snapshot.revision,origin:'员工知识上报',legacy:false};
  }

  function ownDocument(id) {
    const doc=state().personal.find(item=>item.id===id);
    if(!doc || doc.ownerRole!==actor().key || doc.owner!==actor().name)throw new Error('当前账户无法访问这份个人知识。');
    return doc;
  }
  function submission(id,review=false) {
    const item=state().submissions.find(row=>row.id===id);
    if(!item || (review?role()!=='governance':item.ownerRole!==actor().key || item.owner!==actor().name))throw new Error('当前账户无法访问这条上报记录。');
    return item;
  }
  const mine = () => state().personal.filter(doc=>doc.ownerRole===actor().key && doc.owner===actor().name);
  const mySubmissions = () => state().submissions.filter(sub=>sub.ownerRole===actor().key && sub.owner===actor().name);
  const latestSubmission = doc => state().submissions.filter(sub=>sub.personalId===doc.id).sort((a,b)=>Date.parse(b.submittedAt)-Date.parse(a.submittedAt) || b.id.localeCompare(a.id))[0] || null;
  function personalStatus(doc) {const s=latestSubmission(doc);return s?.status || 'draft';}

  function savePersonal(id,fields) {
    const doc=ownDocument(id),patch={};
    ['title','category','tags','body','sourceName','sourceVersion','sourceLocator'].forEach(key=>patch[key]=String(fields[key] ?? doc[key] ?? '').trim());
    if(!patch.title || !patch.body)throw new Error('请填写知识标题与正文。');
    if(patch.title.length>100)throw new Error('知识标题请控制在100字以内。');
    if(signature(patch)!==signature(doc)){
      doc.history.push(deepFreeze({...snapshotOf(doc),savedBy:actor().name,reason:'保存前一版个人草稿'}));
      Object.assign(doc,patch,{revision:doc.revision+1,updatedAt:now()});persist();
    }
    return clone(doc);
  }
  function createFor(profile,fields={}) {
    const title=String(fields.title || '').trim();
    if(!title)throw new Error('请填写知识标题。');
    const doc={id:nextId('PK-'+profile.key.toUpperCase()),ownerRole:profile.key,owner:profile.name,title,category:String(fields.category || '工作笔记').trim(),tags:String(fields.tags || '').trim(),body:String(fields.body || '# '+title+'\n\n').trim(),sourceName:String(fields.sourceName || '个人工作记录').trim(),sourceVersion:String(fields.sourceVersion || '工作记录').trim(),sourceLocator:String(fields.sourceLocator || '正文').trim(),revision:1,createdAt:now(),updatedAt:now(),history:[]};
    doc.directoryMeta=directoryMeta({department:profile.department,confidentiality:fields.confidentiality || 'unclassified'});
    state().personal.unshift(doc);persist();return clone(doc);
  }
  const createPersonal = fields => createFor(actor(),fields);

  function submitPersonal(id,fields) {
    const doc=ownDocument(id),previous=latestSubmission(doc);
    if(previous?.status==='pending')throw new Error('这份知识已有待审核版本，请先查看或撤回原上报。');
    if(previous && previous.status!=='withdrawn' && signature(previous.snapshot)===signature(doc))throw new Error('个人内容与上次上报一致，请补充修订后再提交。');
    if(!doc.sourceName.trim() || !doc.sourceVersion.trim() || !doc.sourceLocator.trim())throw new Error('请补充来源名称、版本和位置。');
    if(!Object.hasOwn(AUDIENCE,fields.audience))throw new Error('请选择企业内的查阅范围。');
    if(!validDate(fields.effectiveAt) || !validDate(fields.expiresAt) || fields.effectiveAt>fields.expiresAt)throw new Error('请填写有效的生效日期与到期日期。');
    if(!String(fields.purpose || '').trim())throw new Error('请说明希望复用这份知识的工作场景。');
    if(!fields.confirmed)throw new Error('请确认本次正文、来源和建议查阅范围。');
    const at=now(),sub={id:nextId('SUB'),personalId:doc.id,ownerRole:actor().key,owner:actor().name,department:actor().department,snapshot:deepFreeze(snapshotOf(doc)),audience:fields.audience,effectiveAt:fields.effectiveAt,expiresAt:fields.expiresAt,purpose:String(fields.purpose).trim(),status:'pending',submittedAt:at,previousSubmissionId:previous?.id || null,events:[{at,actor:actor().name,action:'提交知识',detail:'固定个人修订 r'+doc.revision+'；原文与查阅范围一起复核'}]};
    sub.directoryMeta=deepFreeze(directoryMeta(doc));
    state().submissions.unshift(sub);persist();return clone(sub);
  }

  function withdrawSubmission(id,reason) {
    const sub=submission(id);
    if(sub.status!=='pending')throw new Error('只有审核中的上报可以撤回。');
    if(!String(reason || '').trim())throw new Error('请填写撤回原因。');
    sub.status='withdrawn';sub.events.push({at:now(),actor:actor().name,action:'撤回上报',detail:String(reason).trim()});persist();return clone(sub);
  }

  function reviewSubmission(id,fields) {
    const sub=submission(id,true);
    if(sub.status!=='pending')throw new Error('本条上报已经处理，请查看已有决定。');
    if(sub.owner===actor().name)throw new Error('本人提交的资料需要另一位知识审核人复核。');
    if(!['approve','return'].includes(fields.decision))throw new Error('请选择通过入库或退回修改。');
    if(!String(fields.reason || '').trim())throw new Error('请填写明确的审核意见。');
    if(!fields.confirmed)throw new Error('请确认已核对提交版本、来源和查阅范围。');
    const decision=deepFreeze({type:fields.decision,reviewer:actor().name,at:now(),reason:String(fields.reason).trim()});
    sub.decision=decision;sub.status=fields.decision==='approve'?'approved':'returned';
    if(fields.decision==='approve'){
      let record=state().publications.find(item=>item.personalId===sub.personalId);
      const version='v1.'+(record?.versions.length || 0),published=deepFreeze(publicationFrom(sub,version));
      if(!record){record={id:published.documentId,personalId:sub.personalId,versions:[],currentVersionId:null};state().publications.push(record);}
      record.versions.push(published);record.currentVersionId=published.id;sub.publishedId=record.id;sub.publishedVersionId=published.id;
      record.directoryMetadata ??= {};record.directoryMetadata[published.id]=deepFreeze(clone(sub.directoryMeta));
    }
    sub.events.push({at:decision.at,actor:decision.reviewer,action:fields.decision==='approve'?'审核通过并入库':'退回修改',detail:decision.reason});
    state().audit.push({id:nextId('AUDIT-KB'),submissionId:sub.id,actor:decision.reviewer,action:fields.decision,versionId:sub.publishedVersionId || null,at:decision.at});
    persist();return clone(sub);
  }

  function allEnterprise() {
    const legacy=SenlyKnowledgeV2.core.allDocuments().flatMap(record=>{
      const snapshot=SenlyKnowledgeV2.core.published(record);
      if(!snapshot)return [];
      const note=KnowledgeStudio.state().notes.find(item=>item.id===record.noteId);
      return [{...clone(snapshot),id:record.id,documentId:record.id,noteId:record.noteId,versionId:snapshot.id,versions:clone(record.versions),directoryMeta:directoryMeta(record),category:note?.folder || '企业资料',tags:note?.tags || '',owner:snapshot.meta.owner,legacy:true,withdrawn:record.withdrawn,indexStatus:record.index?.status || '未建立'}];
    });
    const submitted=state().publications.map(record=>{const snapshot=record.versions.find(version=>version.id===record.currentVersionId);return {...clone(snapshot),id:record.id,versionId:snapshot.id,versions:clone(record.versions),directoryMeta:directoryMeta({directoryMeta:record.directoryMetadata?.[snapshot.id]}),withdrawn:false,indexStatus:'企业空间可查阅'};});
    return [...legacy,...submitted];
  }

  function resolveEnterprise(id) {
    if(!id)return null;
    return allEnterprise().find(record=>record.id===id || record.noteId===id || record.versionId===id) || null;
  }

  function accessFor(recordOrId,profile=actor()) {
    const record=typeof recordOrId==='string'?resolveEnterprise(recordOrId):recordOrId;
    if(!record)return {allowed:false,reason:'企业知识记录不存在。',role:null,scope:null};
    if(profile.key==='governance')return {allowed:true,reason:'企业知识审核与管理范围',role:'知识管理员',scope:record.meta.scope};
    if(record.withdrawn)return {allowed:false,reason:'该资料已停用。',role:null,scope:record.meta.scope};
    if(TODAY<record.meta.effectiveAt || TODAY>record.meta.expiresAt)return {allowed:false,reason:'该版本当前不在生效期内。',role:null,scope:record.meta.scope};
    if(!record.legacy){const ok=record.audience==='company' || record.audience===(profile.key==='employee'?'business':'developer');return {allowed:ok,reason:ok?'已授权企业内部查阅':'当前部门不在这份资料的查阅范围内。',role:AUDIENCE[record.audience]+'已授权员工',scope:record.meta.scope};}
    const matchedRole=profile.roles.find(value=>record.meta.roles.includes(value));
    if(!matchedRole || !profile.scopes.includes(record.meta.scope))return {allowed:false,reason:'当前岗位或组织不在这份资料的查阅范围内。',role:matchedRole || null,scope:record.meta.scope};
    const snapshot={...record,id:record.versionId,isCurrent:true};
    const result=SenlyKnowledgeV2.isPublishedVersionAccessible(snapshot,{role:matchedRole,scope:record.meta.scope,at:TODAY});
    return {allowed:result.allowed,reason:result.reason,role:matchedRole,scope:record.meta.scope};
  }
  const enterpriseRecords = () => allEnterprise().map(record=>{const access=accessFor(record);return {...record,canRead:access.allowed,accessReason:access.reason};});
  function readEnterprise(id,versionId) {
    const record=resolveEnterprise(id),access=accessFor(record);
    if(!record || !access.allowed)throw new Error(access.reason);
    const snapshot=versionId!==undefined && versionId!==null?record.versions.find(value=>value.id===versionId || value.version===versionId):record.versions.find(value=>value.id===record.versionId);
    if(!snapshot)throw new Error('指定的企业知识版本不存在。');
    if(role()!=='governance'){
      const versionAccess=accessFor({...record,...snapshot,id:record.id,versionId:snapshot.id});
      if(!versionAccess.allowed)throw new Error(versionAccess.reason);
    }
    const metadata=record.legacy?directoryMeta(record):directoryMeta({directoryMeta:state().publications.find(item=>item.id===record.id)?.directoryMetadata?.[snapshot.id]});
    return {record,snapshot,access,directoryMeta:metadata};
  }

  function copyEnterprise(id,versionId) {
    const {record,snapshot,directoryMeta:metadata}=readEnterprise(id,versionId);
    return createPersonal({title:snapshot.title+' · 我的笔记',category:record.category,tags:'个人笔记, 企业资料参考',body:snapshot.body,sourceName:snapshot.title,sourceVersion:snapshot.version,sourceLocator:snapshot.id,confidentiality:metadata.confidentiality});
  }

  function view(id) {
    const key=actor().key+':'+id;
    state().views[key] ??= {query:'',status:'all',category:'all',department:'all',page:1};
    const v=state().views[key],q=params();
    v.department ??= 'all';
    if(id==='K16'){
      if(location.hash.split('?')[0]==='#K16' && ['status','category','department','q','query','page'].some(key=>q.has(key))){
        Object.assign(v,{status:q.get('status') || 'all',category:q.get('category') || 'all',department:q.get('department') || 'all',query:(q.get('q') ?? q.get('query') ?? '').trim(),page:Math.max(1,Math.floor(Number(q.get('page')) || 1))});
      }
      return v;
    }
    if(q.has('status'))v.status=q.get('status');
    if(q.has('category'))v.category=q.get('category');
    return v;
  }
  function enterpriseParams(v,overrides={}) {
    const selection={...v,...overrides},query={status:selection.status || 'all'};
    if(selection.department && selection.department!=='all')query.department=selection.department;
    if(selection.category && selection.category!=='all')query.category=selection.category;
    if(selection.query?.trim())query.q=selection.query.trim();
    if(Number(selection.page)>1)query.page=selection.page;
    return query;
  }
  function syncEnterpriseView(v,push=false) {
    const target=href('K16',enterpriseParams(v));
    if(location.hash!==target)history[push?'pushState':'replaceState'](null,'',target);
  }
  function enterpriseReturnParams() {
    const target=params().get('return');
    if(target && /^#K16(?:\?|$)/.test(target)){
      const q=new URLSearchParams(target.split('?')[1] || '');
      return enterpriseParams({status:q.get('status') || 'all',department:q.get('department') || 'all',category:q.get('category') || 'all',query:q.get('q') ?? q.get('query') ?? '',page:Math.max(1,Math.floor(Number(q.get('page')) || 1))});
    }
    return enterpriseParams(state().views[actor().key+':K16'] || {});
  }
  function filtered(rows,v,searcher) {return rows.filter(row=>(v.status==='all' || row.filterStatus===v.status || row.filterStatuses?.includes(v.status)) && (v.category==='all' || row.category===v.category) && (!v.department || v.department==='all' || directoryMeta(row).department===v.department) && searcher(row).toLowerCase().includes(v.query.toLowerCase()));}
  function pager(rows,v) {const pages=Math.max(1,Math.ceil(rows.length/8));v.page=Math.max(1,Math.min(Number(v.page)||1,pages));return {rows:rows.slice((v.page-1)*8,v.page*8),footer:`<div class="table-footer k7-pager"><span>共 ${rows.length} 条</span><div>${btn7('上一页','page',String(v.page-1),false,v.page===1?'disabled':'')}<span>${v.page} / ${pages}</span>${btn7('下一页','page',String(v.page+1),false,v.page===pages?'disabled':'')}</div></div>`};}
  function filters(id,v,statuses,categories=[],departments=null) {
    const options=(values,current)=>[...new Set([...values,...(current && current!=='all' && !values.includes(current)?[current]:[])])].map(value=>`<option value="${E(value)}"${current===value?' selected':''}>${E(value)}</option>`).join('');
    const enterprise=id==='K16';
    return `<div class="toolbar k7-toolbar${enterprise?' k9-enterprise-toolbar':''}"><div class="filter-tabs" aria-label="记录状态">${[['all','全部'],...statuses].map(([value,label])=>`<button type="button" class="tab${v.status===value?' active':''}" data-k7-filter="${E(value)}" aria-pressed="${v.status===value}">${E(label)}</button>`).join('')}</div><form data-k7-form="search" data-k7-page="${id}" class="k7-search${enterprise?' k9-enterprise-search':''}"><label class="search-field">${icon('search')}<input name="query" type="search" aria-label="搜索当前知识记录" placeholder="搜索标题、标签或编号" value="${E(v.query)}"></label>${departments!==null?`<label class="k9-filter-field" for="k9-department">归属部门<select id="k9-department" name="department" aria-label="归属部门"><option value="all">全部部门</option>${options(departments,v.department)}</select></label>`:''}${categories.length || enterprise?`${enterprise?'<label class="k9-filter-field" for="k7-category">业务分类':'<label class="sr-only" for="k7-category">知识主题</label>'}<select id="k7-category" name="category" aria-label="${enterprise?'业务分类':'知识主题'}"><option value="all">${enterprise?'全部分类':'全部主题'}</option>${options(categories,v.category)}</select>${enterprise?'</label>':''}`:''}<button type="submit" class="button">查询</button>${btn7('重置','reset')}</form></div>`;
  }
  function metricLinks(items) {return `<div class="metric-grid k7-metrics">${items.map(([label,value,target,values,detail])=>`<a class="metric k7-metric" href="${E(href(target,values))}" aria-label="查看${E(label)}明细"><span class="metric-label">${E(label)}<span aria-hidden="true">↗</span></span><strong class="metric-number">${E(value)}</strong><small>${E(detail || '查看明细')}</small></a>`).join('')}</div>`;}
  function pageHead(title,actions='') {return head(title,actions);}
  function wrap(body) {return `<div class="k7" data-knowledge-v7>${body}</div>`;}
  function unavailable(title,message,target='K01') {return wrap(pageHead(title,anchor(target,target==='K20'?'返回审核列表':'返回知识空间'))+panel('当前记录不可用',`<div class="k7-access-empty">${icon('lock-keyhole')}<h2>${E(message)}</h2><p>请从当前账户可访问的知识列表重新选择。</p></div>`));}

  function personalPage() {
    const v=view('K01'),docs=mine(),statuses=['draft','pending','returned','approved','withdrawn'];
    const rows=docs.map(doc=>({...doc,filterStatus:personalStatus(doc)})),selected=filtered(rows,v,doc=>[doc.id,doc.title,doc.tags,doc.category,doc.body].join(' ')),page=pager(selected,v);
    return wrap(pageHead('我的知识',`<label class="button k7-import-label">${icon('upload')}导入 Markdown<input type="file" data-k7-import accept=".md,.txt,text/markdown,text/plain" hidden></label>${btn7('新建知识','new','',true)}`)+memberNotice()+
      metricLinks([['我的知识',docs.length,'K01',{status:'all'},'仅本人可见'],['审核中',mySubmissions().filter(s=>s.status==='pending').length,'K15',{status:'pending'},'查看固定上报版本'],['退回修改',mySubmissions().filter(s=>s.status==='returned').length,'K15',{status:'returned'},'查看审核意见'],['已入库',mySubmissions().filter(s=>s.status==='approved').length,'K15',{status:'approved'},'查看发布版本']])+
      filters('K01',v,statuses.map(value=>[value,STATUS[value]]),[...new Set(docs.map(doc=>doc.category))])+
      `<section class="panel">${table7(['知识与标签','主题 / 归属','个人版本','上报进度','最近编辑','操作'],page.rows.map(doc=>{const sub=latestSubmission(doc),changed=sub && signature(sub.snapshot)!==signature(doc);return [anchor('K17',doc.title,{personal:doc.id},'table-record')+`<small class="k7-cell-meta">${E(doc.id)} · ${E(doc.tags)}</small>`,E(doc.category)+directoryBadges(doc),'r'+doc.revision,statusPill(doc.filterStatus)+(changed?'<small class="k7-cell-meta">个人有新修订</small>':''),E(displayTime(doc.updatedAt)),`<div class="k7-row-actions">${anchor('K17','编辑',{personal:doc.id},'text-button')}${sub?anchor('K18','上报记录',{submission:sub.id},'text-button'):btn7('上报','submit-open',doc.id)}</div>`];}),'还没有这类个人知识，可新建一份工作笔记。')}${page.footer}</section>`);
  }

  function personalEditor() {
    const q=params(),id=q.has('personal')?q.get('personal'):mine()[0]?.id;
    let doc;try{doc=ownDocument(id);}catch(error){return unavailable('个人知识不可用',error.message);}
    const sub=latestSubmission(doc),changed=sub && signature(sub.snapshot)!==signature(doc),metadata=directoryMeta(doc);
    const fields=[['知识标题','title',doc.title],['主题分类','category',doc.category],['标签','tags',doc.tags],['来源名称','sourceName',doc.sourceName],['来源版本','sourceVersion',doc.sourceVersion],['来源位置','sourceLocator',doc.sourceLocator]];
    return wrap(pageHead(doc.title,`${anchor('K01','返回我的知识')}${btn7('上报企业知识','submit-open',doc.id,true)}${btn7('导出 Markdown','export-personal',doc.id)}`)+
      `<div class="k7-access-band">${icon('file-text')}<span><strong>个人知识 · 仅 ${E(doc.owner)} 可编辑</strong><small>${E(doc.id)} · r${doc.revision} · <span data-k7-save-state>已保存 ${E(displayTime(doc.updatedAt))}</span></small></span>${sub?statusPill(sub.status):pill('个人草稿')}</div>${directoryBadges(metadata)}`+
      (sub?`<div class="k7-revision-note">${icon('clock')}<span>上报 ${E(sub.id)} 固定 r${sub.snapshot.revision}。${changed?'当前个人修订尚未纳入该次上报。':'后续编辑将保留独立的个人修订。'}</span>${anchor('K18','查看提交版本',{submission:sub.id},'text-button')}</div>`:'')+
      `<div class="k7-editor-layout"><section class="panel panel-pad"><form data-k7-form="personal" data-k7-id="${E(doc.id)}"><div class="form-grid">${fields.map(([label,name,value])=>`<label class="field">${E(label)}<input name="${name}" value="${E(value)}" ${['title','category'].includes(name)?'required':''}></label>`).join('')}</div><label class="field k7-body-field">知识正文<textarea name="body" rows="20" required>${E(doc.body)}</textarea></label><div class="form-actions"><button type="submit" class="button primary">保存个人修订</button>${btn7('预览正文','preview-personal',doc.id)}</div></form></section><aside class="k7-aside">${panel('当前资料',facts({所有者:doc.owner,可见范围:'仅本人',当前修订:'r'+doc.revision,企业入库:sub?.publishedVersionId || '尚未入库'}))}${panel('修订记录',`<div class="k7-timeline">${doc.history.slice().reverse().slice(0,5).map(item=>`<article><strong>r${item.revision} · ${E(item.savedBy)}</strong><p>${E(item.reason)}</p><small>${E(displayTime(item.updatedAt))}</small>${btn7('查看该版','personal-version',doc.id+'|'+item.revision)}</article>`).join('')}</div>`)}${panel('上报后可见范围','<p>审核人仅查看已提交的固定版本。个人后续修改、未提交笔记和其他个人资料保持私有。</p>')}</aside></div>`);
  }

  function submissionList(review=false) {
    if(review && role()!=='governance')return unavailable('知识审核不可用','企业知识审核由管理工作台的审核人处理。');
    const id=review?'K20':'K15',v=view(id),all=review?state().submissions:mySubmissions(),records=all.map(s=>({...s,filterStatus:s.status,category:s.department}));
    const selected=filtered(records,v,s=>[s.id,s.owner,s.department,s.snapshot.title,s.snapshot.tags].join(' ')).sort((a,b)=>Date.parse(b.submittedAt)-Date.parse(a.submittedAt)),page=pager(selected,v);
    return wrap(pageHead(review?'企业知识审核':'我的上报',anchor(review?'K16':'K01',review?'查阅企业知识':'返回我的知识'))+
      (review?`<div class="k7-access-band">${icon('shield-check')}<span><strong>陈嘉宁 · 知识审核人</strong><small>逐版本核对正文、来源与查阅范围；已处理记录保留原决定</small></span>${pill('企业入库权限')}</div>`:memberNotice())+
      metricLinks([['待审核',all.filter(s=>s.status==='pending').length,id,{status:'pending'},'按提交版本处理'],['已入库',all.filter(s=>s.status==='approved').length,id,{status:'approved'},'可追溯企业版本'],['退回修改',all.filter(s=>s.status==='returned').length,id,{status:'returned'},'保留原审核意见'],['全部上报',all.length,id,{status:'all'},'包含撤回与历史版本']])+
      filters(id,v,['pending','approved','returned','withdrawn'].map(s=>[s,STATUS[s]]),review?[...new Set(all.map(s=>s.department))]:[])+
      `<section class="panel">${table7(['上报知识','提交人 / 归属','建议查阅范围','进度','提交时间','操作'],page.rows.map(sub=>[anchor(review?'K21':'K18',sub.snapshot.title,{submission:sub.id},'table-record')+`<small class="k7-cell-meta">${E(sub.id)} · r${sub.snapshot.revision}</small>`,`${E(sub.owner)}${directoryBadges(sub)}`,E(AUDIENCE[sub.audience]),statusPill(sub.status),E(displayTime(sub.submittedAt)),anchor(review?'K21':'K18',review && sub.status==='pending'?'开始审核':'查看记录',{submission:sub.id},'text-button')]))}${page.footer}</section>`);
  }

  function submissionDetail(review=false) {
    const q=params(),id=q.has('submission')?q.get('submission'):(review?state().submissions.find(s=>s.status==='pending')?.id:mySubmissions()[0]?.id);
    let sub;try{sub=submission(id,review);}catch(error){return unavailable(review?'知识审核不可用':'上报记录不可用',error.message,review?'K20':'K15');}
    const bodyTitle='提交正文 · r'+sub.snapshot.revision;
    const decision=sub.decision?facts({审核人:sub.decision.reviewer,审核时间:displayTime(sub.decision.at),决定:sub.decision.type==='approve'?'通过入库':'退回修改',审核意见:sub.decision.reason}):'<p>等待知识审核人核对提交版本。</p>';
    const reviewForm=review && sub.status==='pending'?`<form data-k7-form="review" data-k7-id="${E(sub.id)}"><label class="field">审核决定<select name="decision"><option value="approve">通过并入库</option><option value="return">退回修改</option></select></label><label class="field">审核意见<textarea name="reason" rows="5" required placeholder="记录已核对的内容，或需要补充的具体材料"></textarea></label><label class="review-checks"><input name="confirmed" type="checkbox" required> 已核对提交版本、来源和建议查阅范围</label><div class="form-actions"><button type="submit" class="button primary">提交审核决定</button></div></form>`:decision;
    return wrap(pageHead(sub.snapshot.title,anchor(review?'K20':'K15',review?'返回审核列表':'返回我的上报'))+
      `<div class="k7-access-band">${icon('shield-check')}<span><strong>${E(sub.id)} · 固定 r${sub.snapshot.revision}</strong><small>${E(sub.owner)} · ${E(sub.department)} · ${E(displayTime(sub.submittedAt))}</small></span>${statusPill(sub.status)}</div>${directoryBadges(sub)}`+
      `<div class="k7-detail-layout"><section>${panel(bodyTitle,`<article class="markdown-prose k7-document">${safeMarkdown(sub.snapshot.body)}</article>`)}${panel('来源与建议范围',facts({来源:sub.snapshot.sourceName,来源版本:sub.snapshot.sourceVersion,位置:sub.snapshot.sourceLocator,复用场景:sub.purpose,建议查阅:AUDIENCE[sub.audience],有效期:sub.effectiveAt+' 至 '+sub.expiresAt}))}</section><aside class="k7-aside">${panel('审核处理',reviewForm)}${sub.status==='approved'?panel('企业入库记录',facts({企业知识:sub.publishedId,发布版本:sub.publishedVersionId,对应上报:sub.id})+anchor('K19','查看企业发布正文',{document:sub.publishedId,version:sub.publishedVersionId},'button primary')):''}${!review?panel('个人工作副本',`<p>个人工作副本可继续编辑，当前提交版本保持不变。</p>${anchor('K17','打开个人知识',{personal:sub.personalId})}${sub.status==='pending'?btn7('撤回上报','withdraw-open',sub.id):''}`):''}${panel('处理进度',`<div class="k7-timeline">${sub.events.map(event=>`<article><strong>${E(event.action)}</strong><p>${E(event.detail)}</p><small>${E(event.actor)} · ${E(displayTime(event.at))}</small></article>`).join('')}</div>`)}</aside></div>`);
  }

  function enterprisePage() {
    const v=view('K16'),records=enterpriseRecords().filter(record=>record.canRead),bookmarks=state().bookmarks[actor().key] || [];
    const prepared=records.map(record=>({...record,filterStatuses:['available',...(bookmarks.includes(record.id)?['bookmarked']:[]),...(!record.legacy && record.owner===actor().name?['contributed']:[])]}));
    const searcher=record=>[record.title,record.category,record.tags,record.id,record.body,record.directoryMeta.department,record.directoryMeta.confidentialityLabel].join(' ');
    const scope=filtered(prepared,{...v,status:'all'},searcher),selected=filtered(prepared,v,searcher),page=pager(selected,v);
    const presentDepartments=[...new Set(records.map(record=>record.directoryMeta.department))],departments=[...VAULT_DIRECTORY_META.departments.filter(name=>presentDepartments.includes(name)),...presentDepartments.filter(name=>!VAULT_DIRECTORY_META.departments.includes(name))];
    syncEnterpriseView(v);const returnTo=href('K16',enterpriseParams(v));persist();
    return wrap(pageHead('企业知识',role()==='governance'?anchor('K20','审核知识上报',{},'button primary'):anchor('K15','我的上报'))+
      `<div class="k7-access-band">${icon('book-open')}<span><strong>${E(actor().name)} · 已授权企业资料</strong><small>查阅已发布版本，草稿和个人笔记不进入本目录</small></span>${pill(role()==='governance'?'知识管理范围':'只读查阅')}</div>`+
      metricLinks([['可查阅资料',scope.length,'K16',enterpriseParams(v,{status:'all',page:1}),'当前部门、分类与搜索范围'],['我的收藏',scope.filter(record=>bookmarks.includes(record.id)).length,'K16',enterpriseParams(v,{status:'bookmarked',page:1}),'当前范围内的收藏资料'],['我的贡献',scope.filter(record=>!record.legacy && record.owner===actor().name).length,'K16',enterpriseParams(v,{status:'contributed',page:1}),'当前范围内已入库的上报'],['我的上报',mySubmissions().length,'K15',{status:'all'},'追踪审核与入库']])+
      filters('K16',v,[['bookmarked','我的收藏'],['contributed','我的贡献']],[...new Set(records.map(record=>record.category))],departments)+
      `<section class="panel k9-enterprise-table">${table7(['企业知识','业务分类','部门 / 保密等级','发布版本','责任人与查阅范围','生效期','操作'],page.rows.map(record=>[anchor('K19',record.title,{document:record.noteId,return:returnTo},'table-record')+`<small class="k7-cell-meta">${E(record.id)}</small>`,E(record.category),directoryBadges(record),pill(record.version),`${E(record.owner)}<small class="k7-cell-meta">${E(record.meta.scope)}</small>`,`${E(record.meta.effectiveAt)}<small class="k7-cell-meta">至 ${E(record.meta.expiresAt)}</small>`,`<div class="k7-row-actions">${anchor('K19','查阅',{document:record.noteId,return:returnTo},'text-button')}${btn7(bookmarks.includes(record.id)?'取消收藏':'收藏','bookmark',record.id)}</div>`]),'当前范围没有记录，请调整部门、业务分类或搜索条件。')}${page.footer}</section>`);
  }

  function referenceFor(project,requestedDoc) {
    if(!project)return null;
    const aliases={'门店运营制度':'operations','经营指标口径手册':'metrics','会员服务政策':'member','门店开闭店操作':'opening-checklist'};
    const refs=project.knowledge.map(dependency=>{
      if(typeof SenlyDeveloperV7!=='undefined' && SenlyDeveloperV7.knowledgeReference)return SenlyDeveloperV7.knowledgeReference(project.id,dependency);
      const id=SenlyKnowledgeV2.noteIdForTitle(dependency.name) || aliases[dependency.name],record=id?resolveEnterprise(id):null;
      return {documentId:record?.id || '',noteId:record?.noteId || '',requestedVersion:dependency.version,publishedVersion:record?.version || '',matched:!!record && record.version===dependency.version,reason:record?(record.version===dependency.version?'项目固定版本与企业发布版本一致':'项目固定版本与企业当前版本不一致'):'项目依赖尚未关联到企业文档',name:dependency.name};
    });
    return requestedDoc!==undefined && requestedDoc!==null?refs.find(ref=>ref.noteId===requestedDoc || ref.documentId===requestedDoc) || null:refs[0] || null;
  }

  function enterpriseDetail(legacyPage) {
    const q=params(),project=currentProject();
    if(q.has('project') && !project)return unavailable('开发项目不可用','当前链接的项目不存在。','K16');
    const id=q.has('document')?q.get('document'):q.has('note')?q.get('note'):(legacyPage?KnowledgeStudio.selected:null) || enterpriseRecords().find(record=>record.canRead)?.noteId;
    let result;try{result=readEnterprise(id,q.get('version'));}catch(error){return unavailable('企业知识不可用',error.message,'K16');}
    const {record,snapshot,directoryMeta:metadata}=result,bookmarks=state().bookmarks[actor().key] || [],ref=referenceFor(project,record.noteId),current=snapshot.id===record.versionId;
    const target=project?'D02':'K16',returnParams=project?{project:project.id}:enterpriseReturnParams();
    const versionNote=project?`<div class="k7-revision-note">${icon('layers')}<span>${E(project.name)} · 项目固定 ${E(ref?.requestedVersion || '尚未关联')} / 企业当前 ${E(record.version)}。${ref?.matched?'当前版本一致。':'查阅正文不改变项目知识绑定。'}</span>${anchor('D02','查看项目依赖',{project:project.id},'text-button')}</div>`:'';
    const versionLinks=record.versions.slice().reverse().map(version=>anchor('K19',version.version,{document:record.noteId,version:version.id,...(project?{project:project.id}:{return:href('K16',returnParams)})},'button'+(version.id===snapshot.id?' selected':''))).join('');
    return wrap(pageHead(snapshot.title,`${anchor(target,project?'返回项目配置':'返回企业知识',returnParams)}${btn7(bookmarks.includes(record.id)?'取消收藏':'收藏','bookmark',record.id)}${btn7('存为个人笔记','copy-enterprise',record.id+'|'+snapshot.id)}`)+
      `<div class="k7-access-band">${icon('lock-keyhole')}<span><strong>企业发布正文 · ${E(snapshot.version)} · ${current?'当前版本':'历史版本'}</strong><small>${E(record.id)} · ${E(snapshot.meta.scope)} · ${E(snapshot.meta.roles.join('、'))}</small></span>${pill('只读')}</div>${directoryBadges(metadata)}`+versionNote+
      `<div class="k7-detail-layout"><section>${panel('发布正文',`<article class="markdown-prose k7-document" data-k7-enterprise-body>${safeMarkdown(snapshot.body)}</article>`)}</section><aside class="k7-aside">${panel('版本与来源',facts({文档编号:record.id,归属部门:metadata.department,保密等级:metadata.confidentialityLabel,发布版本:snapshot.id,责任人:snapshot.meta.owner,发布人:snapshot.reviewer || '知识审核人',发布时间:displayTime(snapshot.publishedAt),有效期:snapshot.meta.effectiveAt+' 至 '+snapshot.meta.expiresAt,来源文件:snapshot.meta.sourceFile,来源版本:snapshot.meta.sourceVersion || snapshot.version,原文位置:snapshot.meta.sourceLocator || '发布正文'}))}${panel('可查阅版本',`<div class="k7-version-links">${versionLinks}</div>`)}${panel('使用方式',`<p>可查阅和收藏企业版本；需要整理个人经验时，保存独立的个人笔记，再按上报流程提交。</p>${btn7('整理个人笔记','copy-enterprise',record.id+'|'+snapshot.id)}`)}${project?panel('项目检索',`${anchor('K10','检索验证',{project:project.id,document:record.noteId,version:ref?.requestedVersion || ''})}${anchor('K13','检索记录',{project:project.id,document:record.noteId})}`):''}${role()==='governance'&&record.legacy?panel('企业版本管理',`${anchor('K06','审核与发布',{document:record.noteId})}${anchor('K05','权限与生效',{document:record.noteId})}${anchor('K08','历史引用',{document:record.noteId})}`):''}</aside></div>`);
  }

  function projectRetrievalPage(trace=false) {
    const project=currentProject(),q=params();
    if(role()!=='developer' && role()!=='governance')return unavailable('检索验证不可用','请在开发项目中使用已授权的企业知识。','K16');
    if(!project)return unavailable('开发项目不可用','请选择有效的开发项目后进入检索验证。','K16');
    const requested=q.has('document')?q.get('document'):q.get('note'),ref=referenceFor(project,requested),records=state().retrievalRuns.filter(run=>run.projectId===project.id && run.actor===actor().name && (requested===null || run.noteId===ref?.noteId)),selectedId=q.get('retrieval');
    if(trace && requested!==null && !ref)return unavailable('项目知识记录不可用','当前文档未关联到这个开发项目。','K16');
    if(q.has('retrieval') && !records.some(run=>run.id===selectedId))return unavailable('检索记录不可用','该检索记录不属于当前项目与账户。','K16');
    const record=ref?.noteId?resolveEnterprise(ref.noteId):null,access=accessFor(record),version=q.has('version')?q.get('version'):ref?.requestedVersion || '';
    const ready=!!ref?.matched && access.allowed && record?.legacy && version===ref.requestedVersion;
    const latest=trace?(selectedId?records.find(run=>run.id===selectedId):records[0]):ready?records[0]:null;
    const notice=!ref?'项目依赖未关联当前文档。':!ref.noteId?ref.reason:!ref.matched?`项目固定 ${ref.requestedVersion}，企业当前 ${ref.publishedVersion}；请在项目配置中核对版本。`:!access.allowed?access.reason:version!==ref.requestedVersion?'链接中的版本与项目固定版本不一致。':!record.legacy?'当前文档尚未接入项目检索索引。':'';
    const resultBody=run=>run?`<div class="k7-result-head">${pill(run.status==='ready'?'检索完成':run.status==='no_evidence'?'未找到证据':'检索受阻')}<strong>${E(run.id)}</strong><small>${E(displayTime(run.createdAt))}</small></div>${facts({项目:project.name,执行人:run.actor,知识版本:run.requestedVersionId,查询岗位:run.role,组织范围:run.scope,问题:run.question})}<ol class="k7-process">${run.steps.map(step=>`<li><strong>${E(step.name)}</strong><span>${E(step.status || (step.count!==undefined?'返回 '+step.count+' 条':step.versionId || step.indexId || ''))}</span></li>`).join('')}</ol>${run.results.map(item=>`<article class="k7-retrieval-result"><div><strong>${E(item.title)}</strong>${pill('词项覆盖 '+Math.round(item.coverage*100)+'%')}</div><p>${E(item.text)}</p><small>${E(item.locator)} · ${E(item.versionId)}</small>${anchor('K19','查阅引用版本',{project:project.id,document:run.noteId,version:item.versionId},'text-button')}</article>`).join('') || `<p>${E(run.message)}</p>`}`:`<div class="k7-empty">当前项目尚无本人的检索记录。${trace?anchor('K10','开始检索验证',{project:project.id,document:ref?.noteId,version:ref?.requestedVersion}):''}</div>`;
    const form=`<form data-k7-form="retrieval" data-k7-project="${E(project.id)}" data-k7-document="${E(record?.noteId || '')}" data-k7-version="${E(version)}"><label class="field">检索问题<textarea name="question" rows="4" required>${E(latest?.question || '这份资料的核查要求和责任交接是什么？')}</textarea></label>${facts({项目固定:ref?.requestedVersion || '尚未关联',企业当前:record?.version || '未关联',查询岗位:access.role || '无授权',组织范围:access.scope || '无授权'})}<label class="field">最多返回片段<select name="topK"><option value="3">3 条</option><option value="5" selected>5 条</option><option value="10">10 条</option></select></label><div class="form-actions"><button type="submit" class="button primary" ${ready?'':'disabled'}>运行检索</button>${record?anchor('K19','查阅企业正文',{project:project.id,document:record.noteId}):anchor('D02','关联项目知识',{project:project.id})}</div></form>`;
    const list=table7(['检索记录','问题','知识版本','结果','执行时间','操作'],records.map(run=>[E(run.id),E(run.question),E(run.requestedVersionId),pill(run.status==='ready'?'检索完成':run.status==='no_evidence'?'没有证据':'受阻'),E(displayTime(run.createdAt)),anchor('K13','查看片段',{project:project.id,document:run.noteId,retrieval:run.id},'text-button')]));
    return wrap(pageHead(trace?'项目检索记录':'项目检索验证',anchor('D02','返回项目配置',{project:project.id}))+`<div class="k7-access-band">${icon('shield-check')}<span><strong>${E(project.name)} · 企业知识只读检索</strong><small>固定已授权岗位、组织与项目版本；检索不修改企业正文</small></span>${pill('项目范围')}</div>`+(notice?`<div class="k7-revision-note is-warning">${icon('circle-help')}<span>${E(notice)}</span>${anchor('D02','核对项目依赖',{project:project.id},'text-button')}</div>`:'')+
      (trace?`<section class="panel">${list}</section><div class="section-space">${panel('选中检索的片段与依据',resultBody(latest))}</div>`:`<div class="k7-detail-layout"><section>${panel('只读检索',form)}${panel('本次结果',resultBody(latest))}</section><aside>${panel('项目记录',`${anchor('K13','查看当前项目检索记录',{project:project.id,document:record?.noteId})}`)}${panel('来源约束','<p>查询使用项目已固定且当前有效的企业文档版本。缺失版本、越权范围和过期来源会阻止继续检索。</p>')}</aside></div>`));
  }

  function runProjectRetrieval(projectId,documentId,version,fields) {
    if(!['developer','governance'].includes(role()))throw new Error('当前角色不能运行项目检索验证。');
    const project=SenlyDevV4.projects().find(item=>item.id===projectId);
    if(!project)throw new Error('开发项目不存在。');
    const ref=referenceFor(project,documentId),record=resolveEnterprise(documentId),access=accessFor(record);
    if(!ref || !ref.matched || version!==ref.requestedVersion || record?.version!==version)throw new Error('知识版本与项目固定版本不一致，请先核对项目依赖。');
    if(!record.legacy || !access.allowed)throw new Error(access.allowed?'当前文档尚未接入项目检索索引。':access.reason);
    const result=SenlyKnowledgeV2.core.retrieve({noteId:record.noteId,versionId:record.versionId,question:String(fields.question || ''),role:access.role,scope:access.scope,at:TODAY,purpose:project.name+' · 开发检索验证',topK:fields.topK});
    const copy=deepFreeze({...clone(result),projectId:project.id,projectName:project.name,actor:actor().name,projectKnowledgeVersion:ref.requestedVersion});
    state().retrievalRuns.unshift(copy);persist();return clone(copy);
  }

  function isEnterpriseObject(id) {
    const note=KnowledgeStudio.state().notes.find(item=>item.id===id || SenlyKnowledgeV2.core.store().documents[item.id]?.id===id);
    if(!note)return false;
    const record=SenlyKnowledgeV2.core.store().documents[note.id];
    return VAULT_LIBRARY.some(item=>item.id===note.id) || !!record?.versions.length || !!record?.intake;
  }
  function protectEnterpriseMethods() {
    const restricted=['updateDraft','requestReview','decideReview','publish','withdraw','rebuildIndex','reviewImport'];
    for(const name of restricted){
      const original=SenlyKnowledgeV2.core[name];if(!original)continue;originalMethods[name]=original;
      const guarded=function(id,...args){if(role()!=='governance' && isEnterpriseObject(typeof id==='string'?id:id?.noteId))throw new Error('企业知识仅可查阅。请先保存为个人笔记，再上报审核。');return original.call(this,id,...args);};
      SenlyKnowledgeV2.core[name]=guarded;if(SenlyKnowledgeV2[name]===original)SenlyKnowledgeV2[name]=guarded;
    }
    const original=SenlyKnowledgeV2.core.importDraft;originalMethods.importDraft=original;
    SenlyKnowledgeV2.core.importDraft=function(...args){if(role()!=='governance')throw new Error('请将资料导入我的知识，再按上报流程提交。');return original.apply(this,args);};
    const checkpoint=SenlyKnowledgeV2.saveCheckpoint;originalMethods.saveCheckpoint=checkpoint;
    SenlyKnowledgeV2.saveCheckpoint=function(id,...args){if(role()!=='governance' && isEnterpriseObject(id))throw new Error('当前账户不能保存企业知识草稿。');return checkpoint.call(this,id,...args);};
  }

  function enterpriseBoundary(id) {
    const q=params();
    if(['K10','K13'].includes(id) && q.has('project'))return projectRetrievalPage(id==='K13');
    if(['K04','K08','K11'].includes(id)){
      const selected=q.get('document') || q.get('note') || KnowledgeStudio.selected;
      if(id==='K11' && selected && !isEnterpriseObject(selected) && KnowledgeStudio.state().notes.some(note=>note.id===selected))return null;
      return enterpriseDetail(id);
    }
    return wrap(pageHead('企业知识管理权限',anchor('K16','返回企业知识'))+`<section class="panel panel-pad k7-boundary" data-knowledge-route-error>${icon('lock-keyhole')}<h2>当前账户可查阅企业知识</h2><p>企业资料的导入、审核、发布、权限和索引由知识管理员维护。个人经验可在“我的知识”中整理后上报。</p><div class="form-actions">${anchor('K01','管理我的知识',{},'button primary')}${anchor('K15','查看我的上报')}${anchor('K16','查阅企业知识')}</div></section>`);
  }

  function renderPage(id) {
    if(!installed)return null;
    if(id==='K01')return personalPage();
    if(id==='K15')return submissionList(false);
    if(id==='K16')return enterprisePage();
    if(id==='K17')return personalEditor();
    if(id==='K18')return submissionDetail(false);
    if(id==='K19')return enterpriseDetail();
    if(id==='K20')return submissionList(true);
    if(id==='K21')return submissionDetail(true);
    if(LEGACY.has(id) && role()!=='governance')return enterpriseBoundary(id);
    if(['K10','K13'].includes(id) && params().has('project'))return projectRetrievalPage(id==='K13');
    return null;
  }

  function navigation(id) {
    if(!/^K\d{2}$/.test(id))return null;
    const project=currentProject();
    if(project && ['K10','K13','K19'].includes(id)){
      if(typeof SenlyDeveloperV7!=='undefined' && SenlyDeveloperV7.projectNavigation)return SenlyDeveloperV7.projectNavigation(project.id,id);
      return [['D02','项目配置'],['K10','检索验证'],['K13','检索记录']].map(([page,label])=>({id:page,label,href:href(page,{project:project.id,document:params().get('document')}),active:page===id}));
    }
    if(['K20','K21'].includes(id) || (role()==='governance' && ['K16','K19'].includes(id)))return [['K20','知识上报审核'],['K16','企业知识']].map(([page,label])=>({id:page,label,href:href(page),active:page===(['K20','K21'].includes(id)?'K20':'K16')}));
    if(role()==='governance' && LEGACY.has(id))return null;
    const current=['K15','K18'].includes(id)?'K15':['K16','K19','K04','K08','K11'].includes(id)?'K16':'K01';
    return [['K01','我的知识'],['K15','我的上报'],['K16','企业知识']].map(([page,label])=>({id:page,label,href:href(page),active:page===current}));
  }

  function breadcrumbs(id) {
    if(!/^K\d{2}$/.test(id))return null;
    const project=currentProject(),q=params();
    if(project && ['K10','K13','K19'].includes(id))return [{id:'D01',label:'智能体开发',href:'#D01'},{id:'D02',label:project.name,href:href('D02',{project:project.id})},{id,label:id==='K19'?(resolveEnterprise(q.get('document'))?.title || '企业知识详情'):id==='K10'?'检索验证':'检索记录'}];
    if(['K20','K21'].includes(id))return id==='K20'?[{id,label:'企业知识审核'}]:[{id:'K20',label:'企业知识审核',href:'#K20'},{id,label:'知识审核详情'}];
    if(id==='K01')return [{id,label:'知识空间'}];
    if(id==='K17')return [{id:'K01',label:'知识空间',href:'#K01'},{id,label:'个人知识编辑'}];
    if(['K15','K18'].includes(id))return [{id:'K01',label:'知识空间',href:'#K01'},...(id==='K18'?[{id:'K15',label:'我的上报',href:'#K15'}]:[]),{id,label:id==='K15'?'我的上报':'上报详情'}];
    if(['K16','K19','K04','K08','K11'].includes(id) && (role()!=='governance' || ['K16','K19'].includes(id)))return [role()==='governance'?{id:'K20',label:'企业知识审核',href:'#K20'}:{id:'K01',label:'知识空间',href:'#K01'},...(id!=='K16'?[{id:'K16',label:'企业知识',href:href('K16',enterpriseReturnParams())}]:[]),{id,label:id==='K16'?'企业知识':'发布正文'}];
    if(role()!=='governance' && LEGACY.has(id))return [{id:'K01',label:'知识空间',href:'#K01'},{id,label:'企业知识管理权限'}];
    return null;
  }

  function activeNav(id) {
    if(!/^K\d{2}$/.test(id))return null;
    if(currentProject() && ['K10','K13','K19'].includes(id))return 'D01';
    return ['K20','K21'].includes(id) || role()==='governance'?'K20':'K01';
  }

  function openSubmit(id) {
    const doc=ownDocument(id),previous=latestSubmission(doc);
    if(previous?.status==='pending'){go7('K18',{submission:previous.id});return;}
    const form=document.querySelector('[data-k7-form="personal"]');
    if(form?.dataset.k7Id===id){const fields=Object.fromEntries(new FormData(form));if(signature(fields)!==signature(doc))throw new Error('当前正文有未保存修改，请先保存个人修订。');}
    modal('上报企业知识',`<form data-k7-form="submit" data-k7-id="${E(id)}"><div class="k7-submit-summary"><strong>${E(doc.title)}</strong><small>${E(doc.id)} · r${doc.revision} · ${E(doc.owner)}</small></div>${facts({来源:doc.sourceName,来源版本:doc.sourceVersion,位置:doc.sourceLocator})}<label class="field">复用场景<textarea name="purpose" rows="3" required placeholder="说明适用岗位、工作场景及希望解决的问题">${E(previous?.purpose || '')}</textarea></label><div class="form-grid"><label class="field">建议查阅范围<select name="audience">${Object.entries(AUDIENCE).map(([value,label])=>`<option value="${value}"${value===(previous?.audience || (role()==='developer'?'developer':'business'))?' selected':''}>${label}</option>`).join('')}</select></label><label class="field">生效日期<input name="effectiveAt" type="date" value="${TODAY}" required></label><label class="field">到期日期<input name="expiresAt" type="date" value="2027-11-07" required></label></div><label class="review-checks"><input type="checkbox" name="confirmed" required> 已核对本次正文、来源及建议查阅范围</label><p class="caption">本次提交固定 r${doc.revision}，后续个人修改单独保存。</p><div class="form-actions"><button type="submit" class="button primary">提交审核</button>${btn7('取消','close')}</div><p class="k7-form-error" data-k7-error role="alert"></p></form>`);
  }

  function handleAction(action,id) {
    if(action==='close'){dialog.close();return;}
    if(action==='new'){
      modal('新建个人知识',`<form data-k7-form="new"><label class="field">知识标题<input name="title" required maxlength="100" placeholder="例如：本周门店盘点复核笔记"></label><label class="field">主题分类<input name="category" value="工作笔记" required></label><p class="caption">保存到 ${E(actor().name)} 的个人知识，仅本人可见。</p><div class="form-actions"><button type="submit" class="button primary">创建并编辑</button></div><p data-k7-error class="k7-form-error" role="alert"></p></form>`);return;
    }
    if(action==='submit-open'){openSubmit(id);return;}
    if(action==='withdraw-open'){
      const sub=submission(id);if(sub.status!=='pending')throw new Error('该上报当前不能撤回。');
      modal('撤回知识上报',`<form data-k7-form="withdraw" data-k7-id="${E(id)}"><p>${E(sub.snapshot.title)} · 固定 r${sub.snapshot.revision}</p><label class="field">撤回原因<textarea name="reason" rows="3" required placeholder="说明需要补充或调整的内容"></textarea></label><div class="form-actions"><button type="submit" class="button primary">确认撤回</button>${btn7('取消','close')}</div><p data-k7-error class="k7-form-error" role="alert"></p></form>`);return;
    }
    if(action==='preview-personal'){
      const doc=ownDocument(id),form=document.querySelector('[data-k7-form="personal"]'),body=form?.dataset.k7Id===id?form.elements.body.value:doc.body;
      modal('个人正文预览',`<article class="markdown-prose k7-document">${safeMarkdown(body)}</article>`);return;
    }
    if(action==='personal-version'){
      const [docId,revision]=id.split('|'),doc=ownDocument(docId),version=doc.history.find(item=>String(item.revision)===revision);
      if(!version)throw new Error('个人历史修订不存在。');modal('个人历史 · r'+version.revision,`<article class="markdown-prose k7-document">${safeMarkdown(version.body)}</article>`);return;
    }
    if(action==='export-personal'){const doc=ownDocument(id);SenlyStudio.download(doc.title+'.md',doc.body,'text/markdown');return;}
    if(action==='copy-enterprise'){const [docId,version]=id.split('|'),copy=copyEnterprise(docId,version);go7('K17',{personal:copy.id});toast('已保存独立的个人笔记');return;}
    if(action==='bookmark'){
      const record=resolveEnterprise(id),access=accessFor(record);if(!access.allowed)throw new Error(access.reason);
      const list=state().bookmarks[actor().key]??=[];if(list.includes(record.id))list.splice(list.indexOf(record.id),1);else list.push(record.id);persist();render();return;
    }
    if(action==='page'){const v=view(active.screen_id);v.page=Number(id);if(active.screen_id==='K16')syncEnterpriseView(v,true);persist();render();return;}
    if(action==='reset'){
      const v=view(active.screen_id);Object.assign(v,{query:'',status:'all',category:'all',department:'all',page:1});if(active.screen_id==='K16')syncEnterpriseView(v,true);else history.replaceState(null,'',href(active.screen_id));persist();render();return;
    }
  }

  function showError(error,form) {const holder=form?.querySelector('[data-k7-error]');if(holder)holder.textContent=error.message;toast(error.message);}

  function interceptLegacy(event) {
    if(!installed || role()==='governance')return;
    const target=event.target.closest?.('button,a,form,input,select');if(!target)return;
    const selected=KnowledgeStudio.selected,isEnterprise=isEnterpriseObject(selected);
    if(event.type==='click' && target.dataset.noteId && isEnterpriseObject(target.dataset.noteId)){
      event.preventDefault();event.stopImmediatePropagation();go7('K19',{document:target.dataset.noteId});return;
    }
    const noteMutation=isEnterprise && ((target.dataset.action || '').startsWith('note-') || target.dataset.noteRestore!==undefined || target.dataset.noteUntrash!==undefined || target.id==='note-properties-form' || target.id==='note-title-form' || target.id==='note-import');
    const targetEnterprise=target.dataset.noteId?isEnterpriseObject(target.dataset.noteId):isEnterprise;
    const kMutation=target.id==='k2-import-form' || target.id==='k2-pipeline-form' || (targetEnterprise && ((target.dataset.k2Action && ['request-review','publish-confirm','rebuild-index'].includes(target.dataset.k2Action)) || ['k2-extraction-form','k2-permissions-form','k2-review-form','k2-publish-form','k2-withdraw-form'].includes(target.id)));
    if(noteMutation || kMutation){event.preventDefault();event.stopImmediatePropagation();toast('企业知识仅可查阅，请通过个人知识上报变更。');}
  }

  function setup() {
    if(installed)return;installed=true;
    for(const [id,parent,level,name,layout,description] of NEW_PAGES){
      if(byId[id])throw new Error('知识空间路由编号已被占用：'+id);
      const page={screen_id:id,parent,level,module:id==='K20'||id==='K21'?'企业知识审核':'知识空间',name,requirement_refs:'FR08;FR15',layout,role:id==='K20'||id==='K21'?'知识审核人':'业务与开发员工',content:description,primary_action:'查看记录',profile:'read',source_type:'INFERRED_USER_FEEDBACK_V7'};
      catalog.push(page);byId[id]=page;PAGE_DATA[id]={title:name,fields:{页面目标:description},body:description,metrics:[],actions:[]};
    }
    byId.K01.name='我的知识';byId.K01.module='知识空间';byId.K01.content='个人知识、知识上报和企业已发布知识分区';
    seed();
    state().submissions.forEach(sub=>{deepFreeze(sub.snapshot);if(sub.decision)deepFreeze(sub.decision);});state().publications.forEach(record=>record.versions.forEach(deepFreeze));state().retrievalRuns.forEach(deepFreeze);
    protectEnterpriseMethods();
    ['click','submit','change'].forEach(type=>document.addEventListener(type,interceptLegacy,true));
  }

  document.addEventListener('click',event=>{
    if(!installed)return;
    const button=event.target.closest('[data-k7-action],[data-k7-filter]');if(!button)return;
    try{
      if(button.dataset.k7Filter!==undefined){const v=view(active.screen_id);v.status=button.dataset.k7Filter;v.page=1;if(active.screen_id==='K16')syncEnterpriseView(v,true);else{const q=params();q.delete('status');q.delete('category');history.replaceState(null,'',href(active.screen_id,Object.fromEntries(q)));}persist();render();return;}
      handleAction(button.dataset.k7Action,button.dataset.k7Id || '');
    }catch(error){showError(error,button.closest('form'));}
  });
  document.addEventListener('input',event=>{if(event.target.closest('[data-k7-form="personal"]')){const status=document.querySelector('[data-k7-save-state]');if(status)status.textContent='有未保存修改';}});
  document.addEventListener('submit',event=>{
    const form=event.target;if(!form.matches?.('[data-k7-form]'))return;event.preventDefault();
    const fields=Object.fromEntries(new FormData(form)),kind=form.dataset.k7Form;
    try{
      if(kind==='new'){const doc=createPersonal(fields);go7('K17',{personal:doc.id});return;}
      if(kind==='personal'){savePersonal(form.dataset.k7Id,fields);render();toast('个人修订已保存');return;}
      if(kind==='submit'){const sub=submitPersonal(form.dataset.k7Id,{...fields,confirmed:form.elements.confirmed.checked});go7('K18',{submission:sub.id});toast('已提交固定版本，等待知识审核');return;}
      if(kind==='withdraw'){withdrawSubmission(form.dataset.k7Id,fields.reason);dialog.close();render();toast('上报已撤回，原提交记录保留');return;}
      if(kind==='review'){reviewSubmission(form.dataset.k7Id,{...fields,confirmed:form.elements.confirmed.checked});render();toast(fields.decision==='approve'?'已按提交版本入库':'已退回并保留审核意见');return;}
      if(kind==='search'){const v=view(form.dataset.k7Page);v.query=String(fields.query || '').trim();v.category=fields.category || 'all';v.department=fields.department || 'all';v.page=1;if(active.screen_id==='K16')syncEnterpriseView(v,true);else{const q=params();q.delete('category');q.delete('status');history.replaceState(null,'',href(active.screen_id,Object.fromEntries(q)));}persist();render();return;}
      if(kind==='retrieval'){const result=runProjectRetrieval(form.dataset.k7Project,form.dataset.k7Document,form.dataset.k7Version,fields);go7('K10',{project:result.projectId,document:result.noteId,version:result.projectKnowledgeVersion});toast(result.message);return;}
    }catch(error){showError(error,form);}
  });
  document.addEventListener('change',async event=>{
    const input=event.target;if(!input.matches?.('[data-k7-import]') || !input.files?.length)return;
    const profile=clone(actor()),files=Array.from(input.files);
    try{
      if(files.some(file=>file.size>1024*1024 || !/\.(md|txt)$/i.test(file.name)))throw new Error('请选择1 MB以内的Markdown或TXT文本文件。');
      const records=[];
      for(const file of files){const body=await file.text();if(!body.trim())throw new Error('文件正文为空：'+file.name);records.push(createFor(profile,{title:file.name.replace(/\.(md|txt)$/i,''),body,category:'导入资料',sourceName:file.name,sourceVersion:'导入原文',sourceLocator:'全文'}));}
      if(actor().key===profile.key)go7('K17',{personal:records[0].id});toast('已导入 '+records.length+' 份资料到 '+profile.name+' 的个人知识');
    }catch(error){showError(error);}finally{input.value='';}
  });

  return {setup,render:renderPage,mount(){},dispose(){},navigation,breadcrumbs,activeNav,enterpriseRecords,accessFor,
    state,personalRecords:()=>clone(mine()),submissionRecords:()=>clone(mySubmissions()),
    contracts:{createPersonal,savePersonal,submitPersonal,withdrawSubmission,reviewSubmission,copyEnterprise,readEnterprise,runProjectRetrieval},
    descriptors:()=>clone(NEW_PAGES),isEnterpriseObject};
})();
