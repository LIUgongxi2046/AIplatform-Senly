'use strict';

// Knowledge records in this HTML are local examples. Published snapshots,
// indexes, references and evaluation experiments deliberately have separate IDs.
const SenlyKnowledgeV2 = (() => {
  const clone = value => structuredClone(value);
  const today = () => new Date().toLocaleDateString('en-CA', {timeZone:'Asia/Shanghai'});
  const timestamp = () => new Date().toISOString();
  const displayTime = value => String(value || '').includes('T') && Number.isFinite(Date.parse(value)) ? new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',dateStyle:'short',timeStyle:'medium'}).format(new Date(value)) : value;
  const hash = value => {
    let result = 2166136261;
    for (const character of String(value)) result = Math.imul(result ^ character.charCodeAt(0), 16777619);
    return (result >>> 0).toString(16).padStart(8, '0');
  };
  const normalize = value => String(value || '').replace(/[\s，。；：！？、“”‘’"'`#>*|\-]/g, '').toLowerCase();
  const nextVersion = version => {
    const parts = String(version || 'v1.0').replace(/^v/, '').split('.').map(Number);
    return parts.every(Number.isFinite) ? 'v' + [parts[0], (parts[1] || 0) + 1].join('.') : 'v1.0';
  };
  const statusText = {clean:'与发布版本一致',draft:'编辑草稿',in_review:'待审核',approved:'审核通过 · 待发布',returned:'退回修改',held:'暂缓审核'};
  const documentMeta = {
    'engineering-code-review':{id:'DOC-ENG-REVIEW-202611',sourceId:'SRC-ENG-REVIEW-023',roles:['应用负责人','知识管理员']},
    'engineering-api-contract':{id:'DOC-ENG-API-202611',sourceId:'SRC-ENG-API-018',roles:['应用负责人','知识管理员']},
    'engineering-release-runbook':{id:'DOC-ENG-OPS-202611',sourceId:'SRC-ENG-OPS-031',roles:['应用负责人','知识管理员']},
    operations:{id:'DOC-OPS-202611',sourceId:'SRC-OPS-001',roles:['运营岗位','运营主管']},
    metrics:{id:'DOC-METRIC-202611',sourceId:'SRC-FINANCE-001',roles:['运营岗位','运营主管','财务岗位']},
    inventory:{id:'DOC-INVENTORY-202611',sourceId:'SRC-STOCK-001',roles:['库存岗位','运营主管']},
    member:{id:'DOC-MEMBER-202611',sourceId:'SRC-CRM-001',roles:['客服岗位','运营主管']},
    training:{id:'DOC-TRAINING-202611',sourceId:'SRC-TRAINING-001',roles:['运营岗位','运营主管']}
  };
  const defaultPipeline = {id:'PIPE-KNOWLEDGE',revision:1,parser:'Markdown 标题与段落',chunkSize:650,overlap:0,embedding:'待连接企业向量模型',reranker:'待连接企业重排模型'};
  const supportedPages = new Set(['K02','K03','K05','K06','K07','K08','K09','K10','K12','K13','K14','J02','J03','J04','J05','J06','J07','J08']);
  let editor = null;
  let pendingImportFiles = [];
  const currentActor = () => typeof SenlyBusinessV2!=='undefined' && typeof SenlyBusinessV2.actor==='function' ? SenlyBusinessV2.actor() : null;
  const workflowSignature = () => typeof WorkflowStudio!=='undefined' && typeof WorkflowContracts!=='undefined' && typeof WorkflowStudio.package==='function' ? WorkflowContracts.fingerprint(WorkflowStudio.package()) : null;
  const workflowIdentity = () => typeof WorkflowStudio!=='undefined' && typeof WorkflowStudio.package==='function' ? WorkflowStudio.package().app || {} : {};
  const evaluationFields=new Set(['dataset','evaluator','annotations','sampleHistory','datasetVersions','evaluatorVersions','selectedEvaluationId','selectedSampleId','annotationFilter','annotationPage','annotationPinned','baselineId','candidateId','onlineRule']);
  const evaluationProxies=new WeakMap();
  const evaluationParams=()=>new URLSearchParams(typeof location==='undefined'?'':location.hash.split('?')[1]||'');
  function evaluationProject(){
    const projects=saved.devV4?.projects||[],q=evaluationParams();
    if(q.has('project'))return projects.find(project=>project.id===q.get('project'))||null;
    if(typeof active!=='undefined'&&/^J0[1-8]$/.test(active.screen_id))return null;
    const identity=workflowIdentity();return projects.find(project=>project.workflowName===identity.name)||null;
  }
  function archiveEvaluationAssets(){const state=store();state.datasetVersions??={};state.evaluatorVersions??={};if(state.dataset&&!state.datasetVersions[state.dataset.version])state.datasetVersions[state.dataset.version]=clone(state.dataset);if(state.evaluator&&!state.evaluatorVersions[state.evaluator.version])state.evaluatorVersions[state.evaluator.version]=clone(state.evaluator);}

  // Release evidence binds an exact package. History additionally keeps the
  // workflow identity so that changing a draft does not hide its prior runs.
  function projectEvaluations() {
    const identity=workflowIdentity(),signature=workflowSignature(),project=evaluationProject();
    return store().evaluations.filter(run=>run.projectId?run.projectId===project?.id:run.workflowId
      ? run.workflowId===identity.id
      : (run.workflowSignature || null)===signature);
  }

  function currentEvaluation() {
    const runs=projectEvaluations(),selected=store().selectedEvaluationId,signature=workflowSignature();
    const q=evaluationParams();if(q.has('experiment'))return runs.find(run=>run.id===q.get('experiment'))||null;
    return runs.find(run=>run.id===selected) || runs.find(run=>(run.workflowSignature || null)===signature) || runs[0] || null;
  }

  function store() {
    saved.knowledgeV2 ??= {schemaVersion:2,documents:{},retrievalRuns:[],compiled:[],pipeline:clone(defaultPipeline),evaluations:[],annotations:[],counter:0};
    const state = saved.knowledgeV2;
    state.documents ??= {};
    state.retrievalRuns ??= [];
    state.compiled ??= [];
    state.pipeline ??= clone(defaultPipeline);
    state.evaluations ??= [];
    state.annotations ??= [];
    state.counter ??= 0;
    state.evaluator ??= {id:'citation-evidence',name:'引用证据核查',version:'v2.0',mode:'规则评估',passThreshold:0.85};
    const project=evaluationProject();if(!project)return state;
    state.evaluationScopes??={};
    const scope=state.evaluationScopes[project.id]??={projectId:project.id,annotations:[],sampleHistory:[],datasetVersions:{},evaluatorVersions:{},evaluator:{...clone(state.evaluator),id:'EVALUATOR-'+project.id,name:project.name+' · 引用证据核查',templateId:state.evaluator.id}};
    let proxies=evaluationProxies.get(state);if(!proxies){proxies=new Map();evaluationProxies.set(state,proxies);}
    if(!proxies.has(project.id))proxies.set(project.id,new Proxy(state,{get(target,key){return evaluationFields.has(key)?scope[key]:target[key];},set(target,key,value){if(evaluationFields.has(key))scope[key]=value;else target[key]=value;return true;}}));
    return proxies.get(project.id);
  }

  function recordId(prefix) {
    const state = store();
    state.counter += 1;
    return `${prefix}-${String(state.counter).padStart(6,'0')}`;
  }

  function directoryMeta(value={},defaults={}) {
    if(typeof value==='string')value=store().documents[value] || KnowledgeStudio.state().notes.find(note=>note.id===value) || {noteId:value};
    value=value || {};
    const catalog=typeof VAULT_DIRECTORY_META==='undefined'?{documents:{},sources:{},levels:{internal:'内部',sensitive:'敏感',confidential:'机密',unclassified:'待定级'}}:VAULT_DIRECTORY_META;
    const preset=catalog.documents[value.noteId || value.id] || catalog.sources[value.draft?.meta?.sourceId || value.meta?.sourceId || value.sourceId] || {};
    const explicit=value.directoryMeta || {},department=String(explicit.department ?? value.department ?? defaults.department ?? preset.department ?? '').trim();
    const requested=String(explicit.confidentiality ?? value.confidentiality ?? defaults.confidentiality ?? preset.confidentiality ?? 'unclassified');
    const confidentiality=Object.hasOwn(catalog.levels,requested)?requested:Object.keys(catalog.levels).find(key=>catalog.levels[key]===requested) || 'unclassified';
    return {department:department || '归属待确认',confidentiality,confidentialityLabel:catalog.levels[confidentiality]};
  }

  function directoryBadges(value) {
    const metadata=directoryMeta(value);
    return `<div class="k9-directory-meta" data-k9-department="${esc(metadata.department)}" data-k9-confidentiality="${esc(metadata.confidentiality)}"><span class="k9-department"><span>归属部门</span><strong>${esc(metadata.department)}</strong></span><span class="k9-confidentiality is-${metadata.confidentiality}" aria-label="保密等级：${esc(metadata.confidentialityLabel)}">保密等级：${esc(metadata.confidentialityLabel)}</span></div>`;
  }

  function metaFor(note) {
    const properties = typeof VAULT_PROPERTIES !== 'undefined' ? VAULT_PROPERTIES[note.id] || {} : {};
    const specific = documentMeta[note.id] || {};
    const scope=note.scope || properties.scope || '广东运营中心';
    const roleText=scope+' '+(note.folder || '');
    const roles=/药师|药事/.test(roleText)?['药师岗位']:/库存|供应链/.test(roleText)?['库存岗位','运营主管']:/财务/.test(roleText)?['财务岗位','运营主管']:/客服|客户服务/.test(roleText)?['客服岗位','运营主管']:/知识管理员|知识治理/.test(roleText)?['知识管理员','应用负责人']:/终端管理/.test(roleText)?['终端管理员']:/维护人员|Skills/.test(roleText)?['应用负责人']:['运营岗位','运营主管'];
    return {
      sourceId:specific.sourceId || 'SRC-' + hash(note.id),
      sourceSystem:'企业内部知识空间',
      sourceFile:note.title + '.md',
      owner:note.owner || properties.owner || '李晓晴',
      scope,
      roles:specific.roles || roles,
      effectiveAt:'2026-11-01',
      expiresAt:'2027-10-31',
      allowRetrieval:true,
      allowDownload:true,
      licence:'企业内部使用',
      parser:'Markdown 标题与段落'
    };
  }

  function fingerprint(draft) {
    return hash(JSON.stringify({title:draft.title,body:draft.body,meta:draft.meta}));
  }

  function draftFrom(note, metadata, baseVersionId, version) {
    return {revision:1,title:note.title,body:note.body,folder:note.folder,tags:note.tags,meta:clone(metadata),baseVersionId,version,status:'clean',updatedAt:timestamp()};
  }

  function splitSnapshot(snapshot, maxLength=650) {
    const lines = snapshot.body.split('\n');
    const segments = [];
    let current = [], start = 1, section = snapshot.title;
    function flush(end) {
      const text = current.join('\n').trim();
      const locator=/\.(md|txt)$/i.test(snapshot.meta.sourceFile)?`${snapshot.meta.sourceFile} · 第 ${start}–${end} 行`:`${snapshot.meta.sourceFile} · ${snapshot.meta.sourceLocator || '原文位置待补充'} · 提取文本第 ${start}–${end} 行`;
      if (text) segments.push({id:`${snapshot.id}#chunk-${String(segments.length+1).padStart(3,'0')}`,documentId:snapshot.documentId,versionId:snapshot.id,sourceId:snapshot.meta.sourceId,title:section,text,lineStart:start,lineEnd:end,locator,contentFingerprint:hash(text)});
      current = [];
    }
    lines.forEach((line, index) => {
      if (/^#{1,4}\s+/.test(line)) {
        flush(index);
        start = index + 1;
        section = line.replace(/^#+\s*/, '');
      } else if (current.join('\n').length + line.length > maxLength && current.length) {
        flush(index);
        start = index + 1;
      }
      if (!current.length) start = index + 1;
      current.push(line);
    });
    flush(lines.length);
    return segments;
  }

  function ensureDocument(noteOrId) {
    const note = typeof noteOrId === 'string' ? KnowledgeStudio.state().notes.find(item=>item.id===noteOrId) : noteOrId;
    if (!note) throw new Error('资料不存在，请重新选择知识文件。');
    const state = store();
    if (state.documents[note.id]) {
      const existing=state.documents[note.id];
      existing.directoryMeta ??= directoryMeta({...note,...existing});
      return existing;
    }
    const canonical = (typeof VAULT_LIBRARY !== 'undefined' && VAULT_LIBRARY.find(item=>item.id===note.id)) || (typeof VAULT_SEED !== 'undefined' && VAULT_SEED.find(item=>item.id===note.id));
    const properties = typeof VAULT_PROPERTIES !== 'undefined' ? VAULT_PROPERTIES[note.id] || {} : {};
    const knownPublished = canonical && !/草稿|待审核|待签收/.test(canonical.tags || '') && (canonical.version || properties.version || /已审核|已发布/.test(canonical.tags || ''));
    const sourceNote = knownPublished ? canonical : note;
    const metadata = metaFor(sourceNote);
    const documentId = documentMeta[note.id]?.id || 'DOC-' + hash(note.id).toUpperCase();
    const sourceVersion = sourceNote.version || properties.version || 'v1.0';
    const initialSnapshot = knownPublished ? {
      id:`${documentId}@${sourceVersion}`,documentId,noteId:note.id,version:sourceVersion,
      title:sourceNote.title,body:sourceNote.body,meta:clone(metadata),
      contentFingerprint:hash(sourceNote.body),publishedAt:sourceNote.updated || properties.updated || '2026-11-08 09:10',
      reviewId:'BASELINE-' + documentId,reviewer:'陈嘉宁',origin:'已发布示例基线'
    } : null;
    const draft = draftFrom(note,metaFor(note),initialSnapshot?.id || null,initialSnapshot ? nextVersion(sourceVersion) : 'v1.0');
    draft.status = initialSnapshot && note.body===initialSnapshot.body && note.title===initialSnapshot.title ? 'clean' : 'draft';
    const result = {
      id:documentId,noteId:note.id,sourceId:metadata.sourceId,directoryMeta:directoryMeta(note),versions:initialSnapshot?[initialSnapshot]:[],
      publishedVersionId:initialSnapshot?.id || null,draft,review:null,reviewHistory:[],withdrawn:false,audit:[],
      index:initialSnapshot?{id:`INDEX-${documentId}-${sourceVersion}`,versionId:initialSnapshot.id,pipelineRevision:state.pipeline.revision,status:'ready',kind:'本地全文索引',chunks:splitSnapshot(initialSnapshot,state.pipeline.chunkSize),builtAt:initialSnapshot.publishedAt}:null
    };
    state.documents[note.id] = result;
    return result;
  }

  function prepareNote(note) {
    const record = ensureDocument(note);
    // The legacy editor's body is the editable draft, never a published snapshot.
    note.body = record.draft.body;
    note.title = record.draft.title;
    note.version = record.draft.status==='clean' ? published(record)?.version || '草稿' : record.draft.version + ' · 草稿';
    note.tags = record.draft.tags || note.tags;
    return record;
  }

  function allDocuments() {
    return KnowledgeStudio.state().notes.map(ensureDocument);
  }

  const documentPages=new Set(['K03','K04','K05','K06','K07','K08','K09','K10','K11','K12','K13','K14']);
  let documentRouteHash=null,documentRouteError=null;
  function readDocumentRoute(page) {
    if(!documentPages.has(page))return null;
    if(documentRouteHash===location.hash)return documentRouteError;
    documentRouteHash=location.hash;documentRouteError=null;
    const query=new URLSearchParams(location.hash.split('?')[1]||''),requested=query.has('document')?query.get('document'):query.get('note');
    const notes=KnowledgeStudio.state().notes;
    let note;
    if(query.has('document')||query.has('note'))note=notes.find(item=>item.id===requested)||notes.find(item=>store().documents[item.id]?.id===requested);
    else note=notes.find(item=>item.id===(store().selectedDocumentId||saved.currentNoteId||KnowledgeStudio.selected))||notes[0];
    if(!note){documentRouteError=`<div data-knowledge-route-error>${head('知识资料不可用',link('K01','返回知识目录'))}${panel('资料记录未找到','<p>当前链接没有可用资料，请从知识目录选择对应文件。</p>')}</div>`;return documentRouteError;}
    const record=selectDocument(note.id);
    if(page==='K04')saved.selection.K04=[record.draft.title,note.folder||'知识资料',note.owner||record.draft.meta.owner||'资料责任人',String(record.index?.chunks.length||0),record.draft.version,record.draft.status,'2026-11-08'];
    return null;
  }
  function mountDocumentRoute(page) {
    if(!documentPages.has(page)||content.querySelector('[data-knowledge-route-error]'))return;
    const noteId=['K04','K11'].includes(page)?KnowledgeStudio.selected:store().selectedDocumentId;
    const note=KnowledgeStudio.state().notes.find(item=>item.id===noteId);if(!note)return;
    const record=selectDocument(note.id);
    if(page==='K04'){
      saved.selection.K04=[record.draft.title,note.folder||'知识资料',note.owner||record.draft.meta.owner||'资料责任人',String(record.index?.chunks.length||0),record.draft.version,record.draft.status,'2026-11-08'];
      KnowledgeStudio.selectionKey=JSON.stringify(saved.selection.K04);
    }
    const shortcuts=content.querySelector('.vault-context>.section-space');if(shortcuts&&!shortcuts.hasAttribute('data-document-shortcuts')){shortcuts.setAttribute('data-document-shortcuts','');shortcuts.insertAdjacentHTML('beforeend',link('K05','权限与生效')+link('K08','历史版本与引用')+link('K07','停用与删除'));}
    const query=new URLSearchParams(location.hash.split('?')[1]||'');query.delete('note');query.set('document',note.id);
    const hash='#'+page+'?'+query.toString();if(hash!==location.hash)history.replaceState(null,'',hash);documentRouteHash=hash;documentRouteError=null;
    for(const anchor of content.querySelectorAll('a[href^="#"]')){
      const raw=anchor.getAttribute('href').slice(1),split=raw.indexOf('?'),target=split<0?raw:raw.slice(0,split);if(!documentPages.has(target))continue;
      const params=new URLSearchParams(split<0?'':raw.slice(split+1));if(!params.has('document')){params.set('document',note.id);anchor.setAttribute('href','#'+target+'?'+params.toString());}
    }
  }

  function current() {
    const notes = KnowledgeStudio.state().notes;
    const id = store().selectedDocumentId || saved.currentNoteId || KnowledgeStudio.selected;
    const note = notes.find(item=>item.id===id) || notes[0];
    if (!note) throw new Error('知识空间没有资料。');
    store().selectedDocumentId = note.id;
    return ensureDocument(note);
  }

  function published(record) {
    return record.versions.find(version=>version.id===record.publishedVersionId) || null;
  }

  function updateDraft(id,patch) {
    const record = ensureDocument(id);
    const before = fingerprint(record.draft);
    const allowed = ['body','title','folder','tags'];
    for (const key of allowed) if (Object.hasOwn(patch,key)) record.draft[key] = String(patch[key] ?? '');
    if (Object.hasOwn(patch,'tags')) record.draft.tags=record.draft.tags.replace(/[,，]?\s*已审核|[,，]?\s*已发布/g,'').trim();
    if (patch.meta) record.draft.meta = {...record.draft.meta,...clone(patch.meta)};
    if (before!==fingerprint(record.draft)) {
      if (record.review) record.reviewHistory.push({...clone(record.review),status:'superseded',invalidatedAt:timestamp()});
      record.review = null;
      record.draft.revision += 1;
      record.draft.status = 'draft';
      record.draft.updatedAt = timestamp();
      record.draft.tags = String(record.draft.tags || '').replace(/[,，]?\s*已审核|[,，]?\s*已发布/g,'').trim() || '编辑草稿';
      record.audit.push({action:'修改草稿',revision:record.draft.revision,time:timestamp()});
    }
    const note = KnowledgeStudio.state().notes.find(item=>item.id===id);
    if (note) Object.assign(note,{title:record.draft.title,body:record.draft.body,folder:record.draft.folder,tags:record.draft.tags,owner:record.draft.meta.owner,scope:record.draft.meta.scope,version:record.draft.status==='clean'?published(record)?.version || '草稿':record.draft.version+' · 草稿'});
    persist();
    return record.draft;
  }

  function validateDraft(record) {
    const draft = record.draft;
    if (!draft.title.trim() || !draft.body.trim()) throw new Error('请补充文档名称与正文。');
    if (!/^v\d+(\.\d+){1,2}$/.test(draft.version)) throw new Error('资料版本请使用 v1.0 或 v1.0.0 的格式。');
    if (record.intake && record.intake.status!=='reviewed') throw new Error('请先核对本次导入的原文与提取结果。');
    if (!draft.meta.owner.trim() || !draft.meta.scope.trim() || !draft.meta.roles.length) throw new Error('请补充责任人、组织范围和可检索岗位。');
    if (!/^\d{4}-\d{2}-\d{2}$/.test(draft.meta.effectiveAt) || !/^\d{4}-\d{2}-\d{2}$/.test(draft.meta.expiresAt) || draft.meta.effectiveAt>draft.meta.expiresAt) throw new Error('生效与失效日期不正确。');
    return true;
  }

  function requestReview(id) {
    const record = ensureDocument(id);
    validateDraft(record);
    if (record.draft.status==='clean' && !record.withdrawn) throw new Error('草稿与发布版本一致，无需重复提交。');
    if (record.review?.status==='pending') throw new Error('该草稿正在审核，请等待处理。');
    if (record.review) record.reviewHistory.push(clone(record.review));
    record.review = {id:recordId('KREV'),documentId:record.id,draftRevision:record.draft.revision,fingerprint:fingerprint(record.draft),status:'pending',requestedBy:currentActor() || record.draft.meta.owner,requestedAt:timestamp(),decision:null};
    record.draft.status = 'in_review';
    persist();
    return clone(record.review);
  }

  function decideReview(id,decision,reason,reviewer) {
    const record = ensureDocument(id), review = record.review;
    if (!review || review.status!=='pending') throw new Error('当前草稿没有待处理审核。');
    if (review.fingerprint!==fingerprint(record.draft) || review.draftRevision!==record.draft.revision) throw new Error('草稿已变更，请重新提交审核。');
    if (!['approve','return','hold'].includes(decision)) throw new Error('请选择有效的审核决定。');
    if (!String(reason || '').trim()) throw new Error('请填写审核依据。');
    if (currentActor() && currentActor()!==reviewer) throw new Error('复核记录必须使用当前账户身份。');
    if (!String(reviewer || '').trim() || reviewer===review.requestedBy) throw new Error('复核人须与本次提交人不同。');
    Object.assign(review,{status:decision==='approve'?'approved':decision==='return'?'returned':'held',decision,reason:String(reason).trim(),reviewer,decidedAt:timestamp()});
    record.draft.status = decision==='approve'?'approved':decision==='return'?'returned':'held';
    record.audit.push({action:decision==='approve'?'通过审核':decision==='return'?'退回修改':'暂缓审核',reviewId:review.id,time:timestamp()});
    persist();
    return clone(review);
  }

  function publish(id) {
    const record = ensureDocument(id), review = record.review;
    validateDraft(record);
    if (!review || review.status!=='approved' || review.fingerprint!==fingerprint(record.draft) || review.draftRevision!==record.draft.revision) throw new Error('发布前须完成当前草稿的审核；旧审核不能用于新正文或新权限。');
    const version = record.draft.version;
    const versionId = `${record.id}@${version}-${hash(review.id)}`;
    const snapshot = {id:versionId,documentId:record.id,noteId:record.noteId,version,title:record.draft.title,body:record.draft.body,meta:clone(record.draft.meta),contentFingerprint:hash(record.draft.body),publishedAt:timestamp(),reviewId:review.id,reviewer:review.reviewer,origin:'审核发布'};
    record.versions.push(snapshot);
    record.publishedVersionId = snapshot.id;
    record.withdrawn = false;
    record.reviewHistory.push(clone(review));
    record.review = null;
    record.draft.baseVersionId = snapshot.id;
    record.draft.version = nextVersion(version);
    record.draft.status = 'clean';
    record.draft.tags = String(record.draft.tags || '').replace(/草稿|待审核/g,'').trim() + ', 已发布';
    if (record.index) record.index.status = 'stale';
    record.audit.push({action:'发布知识版本',versionId:snapshot.id,reviewId:snapshot.reviewId,time:snapshot.publishedAt});
    const note = KnowledgeStudio.state().notes.find(item=>item.id===id);
    if (note) Object.assign(note,{version:snapshot.version,tags:record.draft.tags});
    persist();
    return clone(snapshot);
  }

  function saveCheckpoint(id) {
    const record = ensureDocument(id);
    const state = KnowledgeStudio.state();
    state.versions[id] ??= [];
    state.versions[id].unshift({...clone(record.draft),id:recordId('DRAFT'),savedAt:timestamp(),documentId:record.id});
    persist();
    return state.versions[id][0];
  }

  function rebuildIndex(id) {
    const record = ensureDocument(id), snapshot = published(record), pipeline = store().pipeline;
    if (!snapshot) throw new Error('请先审核并发布当前文档。');
    if (record.withdrawn || !snapshot.meta.allowRetrieval) throw new Error('资料已停用或尚未允许检索。');
    if (/^外部/.test(pipeline.parser)) throw new Error('该解析器需要连接处理服务；当前可使用 Markdown 或纯文本分段。');
    record.index = {id:recordId('INDEX'),versionId:snapshot.id,pipelineRevision:pipeline.revision,status:'ready',kind:'本地全文索引',chunks:splitSnapshot(snapshot,pipeline.chunkSize),builtAt:timestamp()};
    record.audit.push({action:'重建全文索引',versionId:snapshot.id,indexId:record.index.id,time:record.index.builtAt});
    persist();
    return clone(record.index);
  }

  function withdraw(id,reason) {
    const record = ensureDocument(id);
    if (!String(reason || '').trim()) throw new Error('请填写停用原因。');
    record.withdrawn = true;
    record.withdrawal = {reason:String(reason).trim(),time:timestamp(),versionId:record.publishedVersionId};
    if (record.index) record.index.status = 'disabled';
    if (record.review) record.reviewHistory.push({...clone(record.review),status:'superseded'});
    record.review = null;
    record.draft.status = 'draft';
    record.draft.revision += 1;
    record.audit.push({action:'停用资料',versionId:record.publishedVersionId,time:timestamp(),reason});
    persist();
  }

  function resolveReference(reference) {
    const record = Object.values(store().documents).find(item=>item.id===reference.documentId);
    const snapshot = record?.versions.find(item=>item.id===reference.versionId);
    if (!record || !snapshot) return null;
    // Re-create the exact referenced version, independent of the latest index.
    const chunks = splitSnapshot(snapshot,reference.chunkSize || 650);
    const chunk = chunks.find(item=>item.id===reference.chunkId);
    if (!chunk || reference.contentFingerprint && reference.contentFingerprint!==chunk.contentFingerprint) return null;
    return {record,snapshot,chunk};
  }

  function accessCheck(record,snapshot,context={}) {
    if (record.withdrawn) return {code:'revoked',message:'资料已停用，检索不再返回其内容。'};
    if (!snapshot.meta.allowRetrieval) return {code:'access_denied',message:'该版本未允许检索。'};
    if (context.scope!==snapshot.meta.scope || !snapshot.meta.roles.includes(context.role)) return {code:'access_denied',message:'当前组织或岗位无权检索此版本。'};
    const at = context.at || today();
    if (at<snapshot.meta.effectiveAt) return {code:'not_effective',message:'该版本尚未生效。'};
    if (at>snapshot.meta.expiresAt) return {code:'expired',message:'该版本已过有效期，请等待责任人更新。'};
    return null;
  }

  function queryTokens(question) {
    const normalized = normalize(question);
    const tokens = new Set((question.toLowerCase().match(/[a-z0-9_]{2,}/g) || []));
    for (let i=0;i<normalized.length-1;i++) {
      const token = normalized.slice(i,i+2);
      if (!['如何','需要','什么','可以','请问','怎么','是谁','哪些','一下','是否'].includes(token)) tokens.add(token);
    }
    return [...tokens];
  }

  function retrieve(input) {
    const record = ensureDocument(input.noteId), snapshot = published(record);
    const request = {id:recordId('SEARCH'),documentId:record.id,noteId:record.noteId,question:String(input.question || '').trim(),role:input.role,scope:input.scope,at:input.at || today(),purpose:input.purpose || '工作资料查询',requestedVersionId:input.versionId || snapshot?.id || null,createdAt:timestamp(),results:[],steps:[]};
    if (!request.question) throw new Error('请输入需要检索的问题。');
    const finish = (status,message) => {
      request.status = status; request.message = message;
      store().retrievalRuns.unshift(clone(request));
      store().retrievalRuns = store().retrievalRuns.slice(0,60);
      store().lastRetrievalId = request.id;
      persist();return request;
    };
    request.steps.push({name:'确定文档与版本',documentId:record.id,versionId:snapshot?.id || null});
    if (!snapshot) return finish('unpublished','资料尚未发布，编辑草稿不会进入检索结果。');
    const access = accessCheck(record,snapshot,request);
    if (access) return finish(access.code,access.message);
    request.steps.push({name:'校验组织、岗位与有效期',status:'通过'});
    if (request.requestedVersionId!==snapshot.id) return finish('version_mismatch','所选版本已被后续版本替代，请选择当前发布版本。');
    if (!record.index || record.index.versionId!==snapshot.id || record.index.pipelineRevision!==store().pipeline.revision || record.index.status!=='ready') return finish('index_stale','正文版本或处理流水线已更新，请重建索引后检索。');
    const tokens = queryTokens(request.question);
    request.steps.push({name:'查询全文索引',indexId:record.index.id,pipelineRevision:record.index.pipelineRevision});
    request.results = record.index.chunks.map(chunk=>{
      const searchable = normalize(chunk.text), hits = tokens.filter(token=>searchable.includes(token));
      return {documentId:record.id,noteId:record.noteId,versionId:snapshot.id,version:snapshot.version,chunkId:chunk.id,chunkSize:store().pipeline.chunkSize,sourceId:chunk.sourceId,title:chunk.title,text:chunk.text,locator:chunk.locator,lineStart:chunk.lineStart,lineEnd:chunk.lineEnd,contentFingerprint:chunk.contentFingerprint,matchedTerms:hits,coverage:tokens.length?hits.length/tokens.length:0};
    }).filter(item=>item.matchedTerms.length>0).sort((a,b)=>b.coverage-a.coverage).slice(0,Math.min(10,Math.max(1,Number(input.topK) || 5)));
    request.steps.push({name:'返回可追溯片段',count:request.results.length});
    return finish(request.results.length?'ready':'no_evidence',request.results.length?`找到 ${request.results.length} 条来源片段。`:'当前有效资料没有相关证据。请调整问题或转交资料责任人。');
  }

  function sampleFingerprint(sample) {
    return hash(JSON.stringify({id:sample.id,question:sample.question,answer:sample.answer,references:sample.references,expectedDocumentId:sample.expectedDocumentId}));
  }

  function ensureDataset() {
    const state = store(),project=evaluationProject(),q=evaluationParams();
    if(q.has('project')&&!project)throw new Error('评估项目不存在，请重新选择项目。');
    if (state.dataset) {archiveEvaluationAssets();return state.dataset;}
    let available = allDocuments().filter(record=>published(record) && !record.withdrawn && record.index?.chunks.length);
    if(project){const aliases={'门店运营制度':'operations','经营指标口径手册':'metrics','会员服务政策':'member','门店开闭店操作':'opening-checklist'},names=new Set(project.knowledge.map(item=>item.name)),notes=new Set(project.knowledge.map(item=>aliases[item.name]).filter(Boolean));available=available.filter(record=>names.has(published(record).title)||names.has(record.draft.title)||notes.has(record.noteId));}
    const samples = [];
    for (let index=0;index<120;index++) {
      const record = available[index % available.length];
      if (!record) break;
      const snapshot = published(record);
      const chunks = record.index.chunks.filter(chunk=>chunk.text.split('\n').some(line=>line.trim() && !line.startsWith('#')));
      const chunk = chunks[index % chunks.length] || record.index.chunks[0];
      const quote = chunk.text.split('\n').find(line=>line.trim() && !line.startsWith('#') && !line.startsWith('|') && !line.startsWith('>')) || chunk.text;
      const sample = {id:'QA-'+(project?project.id.toUpperCase()+'-':'')+String(1001+index),question:`${project?project.name+'：':''}核对《${snapshot.title}》中的“${chunk.title}”依据`,answer:quote,traceId:'TRACE-KNOWLEDGE-'+(project?project.id+'-':'')+String(10248+index),model:'证据核查示例',expectedDocumentId:record.id,context:{scope:snapshot.meta.scope,role:snapshot.meta.roles[0],at:'2026-11-08'},references:[{documentId:record.id,noteId:record.noteId,versionId:snapshot.id,chunkId:chunk.id,chunkSize:state.pipeline.chunkSize,contentFingerprint:chunk.contentFingerprint}],sampleVersion:1};
      if (index===114) sample.references=[];
      if (index===115) sample.references[0].chunkId += '-not-found';
      if (index===116) sample.references[0].versionId += '-not-found';
      if (index===117) sample.expectedDocumentId='DOC-ANOTHER-SOURCE';
      if (index===118 || index===119) {sample.answer=`概括：该事项应按《${snapshot.title}》中的规定核查，并保留对应工作记录。`;sample.needsHuman=true;}
      samples.push(sample);
    }
    state.dataset = {id:project?'DATASET-'+project.id:'DATASET-KNOWLEDGE',name:project?project.name+' · 引用证据样本':'知识引用与证据核查',...(project?{projectId:project.id,templateId:'DATASET-KNOWLEDGE'}:{}),version:'v2.0',revision:1,threshold:95,thresholdSource:'质量评估标准 v2.0',samples,createdAt:timestamp()};
    archiveEvaluationAssets();
    return state.dataset;
  }

  function evaluationSelection(input=evaluationParams()){
    const q=input instanceof URLSearchParams?input:new URLSearchParams(input),state=store(),current=ensureDataset();archiveEvaluationAssets();
    const required=['dataset','datasetVersion','evaluator','evaluatorVersion','experiment','baseline','candidate','sample'];for(const key of required)if(q.has(key)&&!q.get(key))throw new Error('评估对象参数 '+key+' 不能为空。');
    const runs=projectEvaluations(),experiment=q.has('experiment')?runs.find(run=>run.id===q.get('experiment')):null;
    if(q.has('experiment')&&!experiment)throw new Error('实验编号不属于当前项目，请从本项目实验记录重新选择。');
    let dataset=current,evaluator=state.evaluator,readonlyDataset=false,readonlyEvaluator=false;
    if(experiment){
      dataset=clone(experiment.datasetSnapshot||{id:experiment.datasetId,name:'实验 '+experiment.id+' · 固定样本',version:experiment.datasetVersion,revision:null,threshold:experiment.threshold,thresholdSource:experiment.thresholdSource,samples:experiment.samples});
      evaluator=clone(experiment.evaluatorSnapshot||{id:experiment.evaluatorId||'citation-evidence',name:'实验 '+experiment.id+' · 固定评分规则',version:experiment.evaluatorVersion,mode:'规则评估',fingerprint:experiment.evaluatorFingerprint,snapshotMissing:true});readonlyDataset=true;readonlyEvaluator=true;
      if(q.has('dataset')&&q.get('dataset')!==dataset.id||q.has('datasetVersion')&&q.get('datasetVersion')!==dataset.version)throw new Error('样本集与所选实验快照不一致。');
      if(q.has('evaluator')&&q.get('evaluator')!==evaluator.id||q.has('evaluatorVersion')&&q.get('evaluatorVersion')!==evaluator.version)throw new Error('评分规则与所选实验快照不一致。');
    }else{
      if(q.has('dataset')&&q.get('dataset')!==current.id)throw new Error('样本集不属于当前项目。');
      if(q.has('datasetVersion')&&q.get('datasetVersion')!==current.version){dataset=state.datasetVersions[q.get('datasetVersion')];if(!dataset)throw new Error('样本集版本不存在。');readonlyDataset=true;}
      if(q.has('evaluator')&&q.get('evaluator')!==state.evaluator.id)throw new Error('评分规则不属于当前项目。');
      if(q.has('evaluatorVersion')&&q.get('evaluatorVersion')!==state.evaluator.version){evaluator=state.evaluatorVersions[q.get('evaluatorVersion')];if(!evaluator)throw new Error('评分规则版本不存在。');readonlyEvaluator=true;}
    }
    const baseline=q.has('baseline')?runs.find(run=>run.id===q.get('baseline')):runs.find(run=>run.id===state.baselineId)||runs[1]||null,candidate=q.has('candidate')?runs.find(run=>run.id===q.get('candidate')):runs.find(run=>run.id===state.candidateId)||runs[0]||null;
    if(q.has('baseline')&&!baseline||q.has('candidate')&&!candidate)throw new Error('比较实验不属于当前项目。');
    const sample=q.has('sample')?dataset.samples.find(sample=>sample.id===q.get('sample')):null;if(q.has('sample')&&!sample)throw new Error('样本不属于当前项目的所选样本快照。');
    if(q.has('filter')&&!['pending','failed','passed','all'].includes(q.get('filter')))throw new Error('样本筛选范围无效。');
    return {projectId:evaluationProject()?.id||null,dataset,evaluator,experiment,baseline,candidate,sample,readonlyDataset,readonlyEvaluator};
  }
  function evaluationGo(id,values={}){if(typeof SenlyDeveloperV7!=='undefined'&&SenlyDeveloperV7.evaluationHref){const target=SenlyDeveloperV7.evaluationHref(id,values);if(location.hash===target)render();else location.hash=target;}else go(id);}

  function evaluateSample(sample,options={}) {
    const references = Array.isArray(sample.references)?sample.references:[];
    const checks = {answerPresent:!!String(sample.answer || '').trim(),referencePresent:references.length>0,locationValid:false,versionCurrent:false,permissionValid:false,literalSupport:false};
    const resolved = references.map(resolveReference);
    checks.locationValid = references.length>0 && resolved.every(Boolean) && resolved.every(item=>item.record.id===sample.expectedDocumentId);
    checks.versionCurrent = checks.locationValid && resolved.every(item=>item.snapshot.id===item.record.publishedVersionId);
    checks.permissionValid = checks.locationValid && resolved.every(item=>!accessCheck(item.record,item.snapshot,sample.context));
    checks.literalSupport = checks.locationValid && resolved.some(item=>normalize(item.chunk.text).includes(normalize(sample.answer)));
    const basePassed = checks.answerPresent && checks.referencePresent && checks.locationValid && checks.versionCurrent && checks.permissionValid;
    const dataset=options.dataset||ensureDataset(),evaluator=options.evaluator||store().evaluator;
    const annotation = options.annotation || store().annotations.filter(item=>item.sampleId===sample.id && item.sampleFingerprint===sampleFingerprint(sample) && item.datasetId===dataset.id && item.datasetVersion===(options.datasetVersion || dataset.version) && (!item.evaluatorId||item.evaluatorId===evaluator.id) && item.evaluatorVersion===evaluator.version).at(-1);
    let status, score, reason;
    if (!basePassed) {status='failed';score=0;reason=!checks.answerPresent?'答案为空':!checks.referencePresent?'缺少引用':!checks.locationValid?'来源位置或文档关联无效':!checks.versionCurrent?'引用版本已失效':'引用超出组织、岗位或有效期';}
    else if (annotation) {
      status=annotation.support==='supported' && annotation.completeness>=4 && annotation.risk==='无显著风险'?'passed':annotation.support==='insufficient'?'pending':'failed';
      score=status==='passed'?1:status==='pending'?null:0;
      reason=`人工标注 ${annotation.id} · ${annotation.reason}`;
    } else if (checks.literalSupport) {status='passed';score=1;reason='来源位置、版本与范围有效；答案原句可在引用片段中定位';}
    else {status='pending';score=null;reason='引用存在，但改写内容是否得到证据支持仍需人工核查';}
    return {sampleId:sample.id,sampleFingerprint:sampleFingerprint(sample),status,score,reason,checks,annotationId:annotation?.id || null,sourceVersions:references.map(reference=>reference.versionId)};
  }

  function annotate(sampleId,fields) {
    const {dataset,evaluator}=evaluationSelection();
    const sample = dataset.samples.find(item=>item.id===sampleId);
    if (!sample) throw new Error('当前评估集没有该样本。');
    if (fields.sampleFingerprint && fields.sampleFingerprint!==sampleFingerprint(sample)) throw new Error('样本内容已变化，请刷新后重新标注。');
    if (!['supported','unsupported','insufficient'].includes(fields.support) || ![1,2,3,4,5].includes(Number(fields.completeness))) throw new Error('请选择引用支持程度和完整性分数。');
    if (!String(fields.reason || '').trim() || !String(fields.reviewer || '').trim()) throw new Error('请填写标注人及具体依据。');
    if (fields.support==='supported' && !sample.references.every(reference=>resolveReference(reference)) || fields.support==='supported' && !sample.references.length) throw new Error('无效引用不能标记为证据支持，请先修正样本。');
    if (currentActor() && currentActor()!==fields.reviewer) throw new Error('标注记录必须使用当前账户身份。');
    const annotation = {id:recordId('ANNOTATION'),projectId:evaluationProject()?.id||null,datasetId:dataset.id,datasetVersion:dataset.version,evaluatorId:evaluator.id,evaluatorVersion:evaluator.version,sampleId,sampleFingerprint:sampleFingerprint(sample),support:fields.support,completeness:Number(fields.completeness),risk:fields.risk || '无显著风险',reason:String(fields.reason).trim(),reviewer:String(fields.reviewer).trim(),createdAt:timestamp(),references:clone(sample.references)};
    store().annotations.push(annotation);
    persist();
    return clone(annotation);
  }

  function reviseSample(sampleId,fields) {
    if(evaluationSelection().readonlyDataset)throw new Error('当前为固定样本快照，请进入当前样本集后修订。');
    archiveEvaluationAssets();
    const dataset=ensureDataset(),sample=dataset.samples.find(item=>item.id===sampleId),record=ensureDocument(fields.noteId),snapshot=published(record);
    if (!sample) throw new Error('评估样本不存在。');
    if (fields.sampleFingerprint && fields.sampleFingerprint!==sampleFingerprint(sample)) throw new Error('样本已变更，请重新打开修订记录。');
    if (!snapshot || record.withdrawn || !record.index || record.index.versionId!==snapshot.id || record.index.status!=='ready' || record.index.pipelineRevision!==store().pipeline.revision) throw new Error('请选择有效发布版本及其当前索引。');
    const chunk=record.index.chunks.find(item=>item.id===fields.chunkId);
    if (!chunk || !String(fields.question || '').trim() || !String(fields.answer || '').trim() || !String(fields.reason || '').trim()) throw new Error('请填写问题、答案、有效引用和修订依据。');
    store().sampleHistory ??= [];
    store().sampleHistory.push({datasetVersion:dataset.version,sample:clone(sample),changedAt:timestamp()});
    Object.assign(sample,{question:String(fields.question).trim(),answer:String(fields.answer).trim(),expectedDocumentId:record.id,context:{scope:snapshot.meta.scope,role:snapshot.meta.roles[0],at:fields.at || '2026-11-08'},references:[{documentId:record.id,noteId:record.noteId,versionId:snapshot.id,chunkId:chunk.id,chunkSize:store().pipeline.chunkSize,contentFingerprint:chunk.contentFingerprint}],sampleVersion:(sample.sampleVersion || 1)+1,revisionReason:String(fields.reason).trim(),revisedAt:timestamp()});
    dataset.version=nextVersion(dataset.version);dataset.revision+=1;archiveEvaluationAssets();
    persist();return clone(sample);
  }

  function executeEvaluation() {
    const state=store(),{dataset,evaluator}=evaluationSelection();
    if(evaluator.snapshotMissing)throw new Error('该历史实验只记录评分版本和指纹，请选择当前评分规则后运行。');
    if (evaluator.mode!=='规则评估') throw new Error('当前评估器需要绑定执行环境；请选择已配置的规则评估。');
    if(!dataset.samples.length)throw new Error('当前样本集没有可执行样本，请先准备评估样本。');
    const results=dataset.samples.map(sample=>evaluateSample(sample,{dataset,evaluator,datasetVersion:dataset.version}));
    const knownVersions=new Set(allDocuments().flatMap(record=>record.versions.map(version=>version.id)));
    const sourceVersions=[...new Set(dataset.samples.flatMap(sample=>sample.references.map(reference=>reference.versionId)).filter(versionId=>knownVersions.has(versionId)))].sort();
    const identity=workflowIdentity();
    const experiment={id:recordId('EVAL'),...(evaluationProject()?{projectId:evaluationProject().id,datasetSnapshot:clone(dataset),evaluatorId:evaluator.id,evaluatorSnapshot:clone(evaluator)}:{}),datasetId:dataset.id,datasetVersion:dataset.version,datasetFingerprint:hash(JSON.stringify(dataset.samples)),evaluatorVersion:evaluator.version,evaluatorFingerprint:hash(JSON.stringify(evaluator)),workflowId:identity.id || null,workflowName:identity.name || null,workflowSignature:workflowSignature(),threshold:dataset.threshold,thresholdSource:dataset.thresholdSource,total:results.length,passed:results.filter(item=>item.status==='passed').length,failed:results.filter(item=>item.status==='failed').length,pending:results.filter(item=>item.status==='pending').length,results,samples:clone(dataset.samples),sourceVersions,sourceStateSignature:sourceStateSignature(dataset),mode:'本地规则回放',createdAt:timestamp(),cost:null};
    experiment.passRate=experiment.total?experiment.passed/experiment.total*100:0;
    experiment.status=experiment.total>0 && experiment.passRate>=experiment.threshold && experiment.pending===0?'passed':'failed';
    state.evaluations.unshift(experiment);
    state.selectedEvaluationId=experiment.id;
    persist();
    return clone(experiment);
  }

  function sourceStateSignature(dataset=store().dataset) {
    const used=new Set((dataset?.samples || []).flatMap(sample=>sample.references.map(reference=>reference.documentId)));
    return hash(JSON.stringify({pipeline:store().pipeline,documents:allDocuments().filter(record=>!used.size || used.has(record.id)).map(record=>({id:record.id,version:record.publishedVersionId,withdrawn:record.withdrawn,validAtToday:published(record)?published(record).meta.effectiveAt<=today()&&published(record).meta.expiresAt>=today():false})).sort((a,b)=>a.id.localeCompare(b.id))}));
  }

  function releaseEvidence() {
    const state=store(),dataset=ensureDataset(),currentWorkflow=workflowSignature();
    const run=projectEvaluations().find(item=>(item.workflowSignature || null)===currentWorkflow);
    const signature=hash(JSON.stringify({dataset:dataset.version,samples:dataset.samples,evaluator:state.evaluator,sourceState:sourceStateSignature(),workflow:currentWorkflow}));
    const current=!!run && run.datasetId===dataset.id && run.datasetVersion===dataset.version && run.datasetFingerprint===hash(JSON.stringify(dataset.samples)) && run.evaluatorFingerprint===hash(JSON.stringify(state.evaluator)) && run.sourceStateSignature===sourceStateSignature() && (run.workflowSignature || null)===currentWorkflow;
    return {datasetVersion:dataset.version,evaluatorVersion:state.evaluator.version,runId:run?.id || null,passed:run?.passed || 0,total:dataset.samples.length,passRate:run?.passRate || 0,pending:run?.pending ?? dataset.samples.length,status:current?run.status:'not_run',sourceVersions:run?.sourceVersions || [],workflowSignature:run?.workflowSignature || null,updatedAt:run?.createdAt || null,current,signature};
  }

  function documentKey(pageId,data={}) {
    const fields=data.fields || {};
    const stable=[fields.成果编号,fields.文件编号,fields.文件名称,fields.来源任务,fields.任务编号,fields.Run,fields.版本,data.title,saved.selection?.[pageId]].filter(Boolean);
    return 'document-'+pageId+'-'+hash(JSON.stringify(stable.length?stable:[pageId,fields]));
  }

  function noteIdForTitle(title) {
    const name=String(title || '');
    const record=allDocuments().find(item=>item.legacyCollectionTitle===name || item.draft.title===name || item.versions.some(version=>version.title===name));
    return record?.noteId || null;
  }

  function listingRows(rows) {
    return rows.map(source=>{
      const row=[...source],noteId=noteIdForTitle(row[0]);
      if (!noteId) {row[5]='待导入正文';return row;}
      const record=ensureDocument(noteId),snapshot=published(record);
      row[0]=snapshot?.title || record.draft.title;
      row[2]=snapshot?.meta.owner || record.draft.meta.owner;
      row[4]=snapshot?.version || record.draft.version+' · 草稿';
      row[5]=record.withdrawn?'已停用':snapshot?(record.draft.status==='clean'?'已发布':'已发布 · 有草稿'):record.intake?.status==='pending_parse'?'待导入正文':statusText[record.draft.status];
      row[6]=String(snapshot?.publishedAt || record.draft.updatedAt).slice(0,10);
      return row;
    });
  }

  function selectCollection(row) {
    const title=String(row[0] || '未命名资料');
    let noteId=noteIdForTitle(title);
    if (!noteId) {
      noteId='collection-'+hash(title);
      const note={id:noteId,title,body:'# '+title+'\n',folder:row[1] || '知识集合',owner:row[2] || '资料责任人',tags:'待导入正文',scope:'广东运营中心'};
      KnowledgeStudio.state().notes.push(note);
      const record=ensureDocument(note);
      record.legacyCollectionTitle=title;
      record.draft.version=/^v\d+(\.\d+){1,2}$/.test(String(row[4]))?String(row[4]):'v1.0';
      record.intake={id:recordId('IMPORT'),sourceType:'知识集合',fileName:title,fileSize:null,extraction:'等待提取',status:'pending_parse',sourceFingerprint:null,originalText:'',createdAt:timestamp()};
    }
    return selectDocument(noteId);
  }

  function importDraft(fields) {
    const id='import-'+recordId('DOC').toLowerCase();
    const note={id,title:fields.title,body:fields.body || '# '+fields.title+'\n',folder:fields.collection || '导入资料',tags:'待核查',owner:fields.owner || '周敏',scope:fields.scope || '广东运营中心'};
    KnowledgeStudio.state().notes.push(note);
    const record=ensureDocument(note);
    updateDraft(id,{meta:{sourceId:fields.sourceId || record.sourceId,sourceFile:fields.fileName || fields.title,sourceSystem:fields.sourceType || '本地文件',owner:note.owner,licence:fields.licence || '企业内部使用',scope:note.scope}});
    record.sourceId=record.draft.meta.sourceId;
    record.directoryMeta=directoryMeta({sourceId:record.sourceId,department:fields.department,confidentiality:fields.confidentiality});
    record.intake={id:recordId('IMPORT'),sourceType:fields.sourceType || '本地文件',fileName:fields.fileName || fields.title,fileSize:fields.fileSize || null,extraction:fields.body?'本地纯文本':'等待提取',status:fields.body?'pending_review':'pending_parse',sourceFingerprint:fields.body?hash(fields.body):null,originalText:fields.body || '',createdAt:timestamp()};
    record.draft.version=fields.version || 'v1.0';
    selectDocument(id);
    saved.created ??= [];
    saved.created.push({type:'knowledge',name:note.title,owner:note.owner,noteId:id});
    if (typeof hydrate==='function') hydrate();
    persist();
    return record;
  }

  function reviewImport(id,fields) {
    const record=ensureDocument(id);
    if (!record.intake) throw new Error('该文档没有待处理的导入记录。');
    if (!String(fields.reason || '').trim()) throw new Error('请填写原文核查依据。');
    if (!['approve','return','hold'].includes(fields.decision)) throw new Error('请选择提取核查结果。');
    if (fields.decision==='approve' && !String(fields.body || '').replace(/^#+.*$/gm,'').trim()) throw new Error('正文尚未提取，请连接解析服务或补充人工提取内容。');
    updateDraft(id,{body:fields.body || record.draft.body,meta:{sourceLocator:fields.sourceLocator || '全文',extractionMethod:record.intake.extraction==='等待提取'?'人工提取':record.intake.extraction}});
    record.intake.status=fields.decision==='approve'?'reviewed':fields.decision==='return'?'returned':'held';
    record.intake.reason=fields.reason;
    record.intake.reviewer=fields.reviewer || record.draft.meta.owner;
    record.intake.reviewedAt=timestamp();
    if (record.intake.extraction==='等待提取' && fields.body) record.intake.extraction='人工提取';
    record.intake.sourceLocator=fields.sourceLocator || '全文';
    record.audit.push({action:'导入原文核查',intakeId:record.intake.id,decision:fields.decision,time:timestamp()});
    persist();
    return record.intake;
  }

  function action(label,name,primary=false,disabled=false) {
    return `<button type="button" class="button${primary?' primary':''}" data-k2-action="${name}" ${disabled?'disabled':''}>${esc(label)}</button>`;
  }

  function field(label,control) {
    return `<label class="field">${esc(label)}${control}</label>`;
  }

  function textInput(name,value,extra='') {
    return `<input name="${esc(name)}" value="${esc(value)}" ${extra}>`;
  }

  function select(name,options,value,extra='') {
    return `<select name="${esc(name)}" ${extra}>${options.map(option=>{
      const [key,label]=Array.isArray(option)?option:[option,option];
      return `<option value="${esc(key)}" ${key===value?'selected':''}>${esc(label)}</option>`;
    }).join('')}</select>`;
  }

  function indexStatus(record) {
    if (record.withdrawn) return '已停用';
    if (!record.publishedVersionId) return '待发布';
    if (!record.index || record.index.versionId!==record.publishedVersionId || record.index.pipelineRevision!==store().pipeline.revision || record.index.status!=='ready') return '待重建索引';
    return `${record.index.chunks.length} 段已索引`;
  }

  function contextBar(record) {
    const snapshot=published(record);
    return `<div class="query-bar">${field('知识文档',select('document',allDocuments().map(item=>[item.noteId,item.draft.title]),record.noteId,'id="k2-document-select" aria-label="选择知识文档"'))}<span>${esc(record.id)}</span>${pill(record.withdrawn?'已停用':snapshot?`已发布 ${snapshot.version}`:'尚未发布')}${pill(statusText[record.draft.status])}${pill(indexStatus(record))}${directoryBadges(record)}</div>`;
  }

  function basePage(record,actions='') {
    return head(active.name,actions)+sections()+contextBar(record);
  }

  function referenceButton(reference,label='定位原文') {
    return `<button class="text-button" data-k2-reference="${esc(JSON.stringify(reference))}">${esc(label)}</button>`;
  }

  function sourceFacts(record,snapshot=published(record)) {
    const metadata=directoryMeta(record);
    return facts({文档编号:record.id,归属部门:metadata.department,保密等级:metadata.confidentialityLabel,来源编号:snapshot?.meta.sourceId || record.sourceId,来源文件:snapshot?.meta.sourceFile || record.draft.meta.sourceFile,已发布版本:snapshot?.version || '无',版本标识:snapshot?.id || '无',资料责任人:snapshot?.meta.owner || record.draft.meta.owner,组织范围:snapshot?.meta.scope || record.draft.meta.scope,有效期:snapshot?`${snapshot.meta.effectiveAt} 至 ${snapshot.meta.expiresAt}`:'审核后生效'});
  }

  function mountEditor(note) {
    const record=ensureDocument(note), snapshot=published(record);
    store().selectedDocumentId=note.id;
    const target=document.querySelector('#knowledge-lifecycle');
    if (target) target.innerHTML=`${pill(statusText[record.draft.status])}${pill(record.withdrawn?'资料已停用':snapshot?'已发布 '+snapshot.version:'尚未发布')}${pill(indexStatus(record))}${record.intake&&record.intake.status!=='reviewed'?link('K03','核对源资料','text-button'):link('K06','审核与发布','text-button')}${snapshot?`<button class="text-button" data-k2-version="${esc(snapshot.id)}" data-k2-note="${esc(note.id)}">查看发布正文</button>`:''}${directoryBadges(record)}`;
    const status=document.querySelector('#note-status');
    if (status) status.textContent=record.draft.status==='clean'?'发布版本保留 · 可继续编辑':'草稿已自动保存 · 未影响发布正文';
    const properties=document.querySelector('.note-properties');
    if (properties) properties.innerHTML=[['资料版本',record.draft.status==='clean'?snapshot?.version || '草稿':record.draft.version+' · 草稿'],['作者',record.draft.meta.owner],['范围',record.draft.meta.scope],['标签',record.draft.tags]].map(([name,value])=>`<span>${esc(name)} ${esc(value)}</span>`).join('');
    persist();
  }

  function importPage() {
    return head(active.name)+sections()+`<div class="configuration"><section class="panel panel-pad"><h2>导入知识资料</h2><form data-contract-form id="k2-import-form"><div class="form-grid section-space">${field('集合名称',textInput('collection','运营知识资料','required'))}${field('来源类型',select('sourceType',['本地文件','企业文档连接器'],'本地文件'))}${field('来源编号',textInput('sourceId','DOC-OPS-202611-NEW','required'))}${field('资料版本',textInput('version','v1.0','required pattern="v[0-9]+(\\.[0-9]+)+"'))}${field('资料责任人',textInput('owner','周敏','required'))}${field('组织范围',textInput('scope','广东运营中心','required'))}${field('使用许可',textInput('licence','企业内部使用','required'))}${field('处理区域',textInput('region','华南一区','required'))}<label class="upload-zone field full">选择资料文件<input type="file" id="k2-source-files" accept=".pdf,.docx,.xlsx,.txt,.md" multiple><span id="k2-source-summary" class="caption">${pendingImportFiles.length?esc(pendingImportFiles.map(file=>file.name).join('、')):'支持 Markdown、TXT、PDF、DOCX、XLSX'}</span></label></div><p class="caption">导入后核对资料正文、来源位置和访问范围，再提交审核。</p><div class="form-actions"><button class="button primary" type="submit">创建导入记录</button></div></form></section><aside>${panel('后续步骤','<ol><li>登记来源与文件信息</li><li>核对提取正文和原文位置</li><li>设置权限并完成审核</li><li>发布后建立检索索引</li></ol>')}${panel('最近导入',allDocuments().filter(record=>record.intake).slice(-5).reverse().map(record=>`<div class="studio-row"><span>${esc(record.draft.title)}</span><button class="text-button" data-k2-intake="${esc(record.noteId)}">查看提取</button></div>`).join('') || '<p>尚未建立导入记录。</p>')}</aside></div>`;
  }

  function extractionPage(record) {
    const intake=record.intake;
    if (!intake) return basePage(record,link('K02','导入资料','button primary'))+panel('来源核查',sourceFacts(record)+'<p>当前文档来自既有知识资料。新导入文件会在此显示独立的来源和提取记录。</p>');
    const stateLabel={pending_parse:'等待提取',pending_review:'待核查',reviewed:'提取已核查',returned:'退回补充',held:'暂缓处理'}[intake.status];
    return basePage(record)+`<div class="review-layout"><section>${panel('导入源文件',facts({导入编号:intake.id,文档编号:record.id,文件:intake.fileName,来源编号:record.draft.meta.sourceId,来源类型:intake.sourceType,文件大小:intake.fileSize?intake.fileSize+' 字节':'待连接来源',提取方式:intake.extraction,处理状态:stateLabel}))}${panel('原始内容',intake.originalText?`<pre class="code-preview">${esc(intake.originalText)}</pre>`:'<p>当前格式尚未连接解析服务。可先补充人工提取正文及原文位置，再完成核查。</p>')}</section><section>${panel('提取与核查',`<form data-contract-form id="k2-extraction-form" data-note-id="${esc(record.noteId)}"><label class="field">提取正文<textarea name="body" rows="12">${esc(record.draft.body)}</textarea></label><div class="form-grid section-space">${field('原文位置',textInput('sourceLocator',intake.sourceLocator || (intake.originalText?'全文，保留 Markdown 行号':''),'required placeholder="例如第 12 页第 3 节或全文"'))}${field('当前核查人',textInput('reviewer',currentActor() || record.draft.meta.owner,'readonly'))}${field('处理决定',select('decision',[['approve','核查通过'],['return','退回补充'],['hold','暂缓处理']],'approve'))}${field('核查依据',`<textarea name="reason" rows="3" required placeholder="说明提取正文与原文件一致的位置">${esc(intake.reason || '')}</textarea>`)}</div><label class="review-checks"><input type="checkbox" required> 已核对当前文件、提取正文及来源位置</label><div class="form-actions"><button class="button primary" type="submit">保存提取核查</button>${link('K11','编辑草稿')}</div></form>`)}</section></div>`;
  }

  function permissionsPage(record) {
    const metadata=record.draft.meta;
    return basePage(record,link('K06','审核与发布','button primary'))+`<div class="configuration"><section class="panel panel-pad"><h2>草稿权限与生效范围</h2><p class="caption">权限变更随新版本审核发布；当前已发布版本保持原授权记录。</p><form data-contract-form id="k2-permissions-form" data-note-id="${esc(record.noteId)}"><div class="form-grid">${field('组织范围',textInput('scope',metadata.scope,'required'))}${field('允许的岗位',textInput('roles',metadata.roles.join('，'),'required'))}${field('资料责任人',textInput('owner',metadata.owner,'required'))}${field('来源编号',textInput('sourceId',metadata.sourceId,'required'))}${field('生效日期',textInput('effectiveAt',metadata.effectiveAt,'type="date" required'))}${field('有效期限',textInput('expiresAt',metadata.expiresAt,'type="date" required'))}${field('使用许可',textInput('licence',metadata.licence,'required'))}${field('来源文件',textInput('sourceFile',metadata.sourceFile,'required'))}<label class="review-checks"><input type="checkbox" name="allowRetrieval" ${metadata.allowRetrieval?'checked':''}> 允许在授权范围内检索</label><label class="review-checks"><input type="checkbox" name="allowDownload" ${metadata.allowDownload?'checked':''}> 允许在授权范围内下载</label></div><div class="form-actions"><button class="button primary" type="submit">保存权限草稿</button></div></form></section><aside>${panel('当前发布记录',sourceFacts(record))}${panel('更改影响',`<p>组织、岗位、生效时间或正文发生变化后，原审核记录失效，需要重新提交。</p>${link('K08','查看版本与引用','text-button')}`)}</aside></div>`;
  }

  function reviewPage(record) {
    const snapshot=published(record), review=record.review, draft=record.draft;
    const differences=[];
    if (!snapshot) differences.push('首次发布');
    else {
      if (draft.body!==snapshot.body) differences.push('正文内容');
      if (draft.title!==snapshot.title) differences.push('文档名称');
      if (JSON.stringify(draft.meta)!==JSON.stringify(snapshot.meta)) differences.push('权限与生效信息');
      if (record.withdrawn) differences.push('重新启用资料');
    }
    const reviewForm=review?.status==='pending'?`<form data-contract-form id="k2-review-form" data-note-id="${esc(record.noteId)}"><div class="form-grid">${field('审核决定',select('decision',[['approve','通过'],['return','退回修改'],['hold','暂缓处理']],'approve'))}${field('当前复核人',textInput('reviewer',currentActor() || '陈嘉宁','readonly'))}${field('审核依据','<textarea name="reason" rows="3" required placeholder="填写核查的正文、版本与授权范围"></textarea>')}</div><p class="caption">${currentActor()===review.requestedBy?'当前账户是本次提交人，请由另一位授权人员复核。':'复核决定将绑定当前账户与本次草稿修订。'}</p><label class="review-checks"><input type="checkbox" required> 已核对本次草稿、来源记录与组织范围</label><div class="form-actions"><button class="button primary" type="submit">提交审核决定</button></div></form>`:review?`${facts({审核编号:review.id,决定:review.status==='approved'?'通过':review.status==='returned'?'退回修改':'暂缓处理',复核人:review.reviewer,依据:review.reason,对应草稿:'r'+review.draftRevision})}<div class="form-actions">${review.status==='approved'?action('发布当前审核版本','publish-confirm',true):action('重新提交审核','request-review',true)}</div>`:`<p>${draft.status==='clean'&&!record.withdrawn?'草稿与当前发布版本一致。编辑资料后，可提交新版本审核。':'当前草稿尚未提交审核。'}</p><div class="form-actions">${action('提交审核','request-review',true,draft.status==='clean'&&!record.withdrawn)}${link('K11','编辑资料')}</div>`;
    return basePage(record)+`<div class="review-layout"><section>${panel('本次审核对象',facts({资料:draft.title,文档编号:record.id,拟发布版本:draft.version,草稿修订:'r'+draft.revision,变更内容:differences.join('、') || '无变更',提交人:draft.meta.owner,组织范围:draft.meta.scope,允许岗位:draft.meta.roles.join('、')}))}${panel('正文预览',`<article class="markdown-prose">${SenlyEditors.renderMarkdown(draft.body)}</article>`)}</section><section>${panel('审核与发布',reviewForm)}${panel('当前发布版本',snapshot?sourceFacts(record,snapshot)+`<div class="form-actions"><button class="button" data-k2-version="${esc(snapshot.id)}" data-k2-note="${esc(record.noteId)}">查看原发布正文</button></div>`:'<p>尚无发布版本。</p>')}${panel('发布后续',`<p>新版本发布后重建索引，检索结果才能使用该版本。历史引用继续指向其原文快照。</p>${link('K09','分段与索引','text-button')}`)}</section></div>`;
  }

  function retirementPage(record) {
    const references=store().retrievalRuns.reduce((count,run)=>count+run.results.filter(result=>result.documentId===record.id).length,0);
    return basePage(record)+`<div class="configuration"><section class="panel panel-pad"><h2>${record.withdrawn?'资料已停用':'停用知识资料'}</h2><p>停用后立即退出当前检索；已生成的引用保留来源版本，供授权人员核查。</p>${facts({资料:record.draft.title,文档编号:record.id,当前状态:record.withdrawn?'已停用':'可按授权检索',已发布版本:published(record)?.version || '无',本地引用记录:references+' 条',历史版本:record.versions.length+' 份'})}${record.withdrawn?`<p>${esc(record.withdrawal?.reason || '已停用')}</p>${link('K06','重新审核并发布','button primary')}`:`<form data-contract-form id="k2-withdraw-form"><label class="field">停用原因<textarea name="reason" rows="3" required placeholder="记录停用原因和后续责任人"></textarea></label><label class="review-checks"><input type="checkbox" required> 已核查依赖应用和历史引用</label><div class="form-actions"><button class="button primary" type="submit">确认停用</button></div></form>`}</section><aside>${panel('历史证据',`<p>停用与文档删除分别记录。移动到回收站时，同样停止新检索，原版本证据保持可追溯。</p>${link('K08','查看历史版本')}${link('K11','知识工作空间')}`)}</aside></div>`;
  }

  function versionsPage(record) {
    const items=[...record.versions].reverse();
    return basePage(record,link('K11','编辑草稿'))+panel('发布版本',items.length?items.map(version=>{
      const references=store().retrievalRuns.flatMap(run=>run.results).filter(result=>result.versionId===version.id);
      return `<article class="version-card"><div><h3>${esc(version.version)} ${version.id===record.publishedVersionId?pill(record.withdrawn?'已停用':'当前发布'):pill('历史版本')}</h3><p>${esc(version.title)} · ${esc(displayTime(version.publishedAt))}</p><p>${esc(version.id)} · 审核 ${esc(version.reviewId)}</p></div><span>${references.length} 条本地引用</span><button class="button" data-k2-version="${esc(version.id)}" data-k2-note="${esc(record.noteId)}">查看原文快照</button></article>`;
    }).join(''):'<p>尚无发布记录。请先提交草稿审核。</p>')+`<div class="section-space">${panel('审核轨迹',[...record.reviewHistory,...(record.review?[record.review]:[])].reverse().map(item=>`<article class="studio-row"><span>${esc(item.id)}</span><span>草稿 r${item.draftRevision}</span>${pill({approved:'通过',returned:'退回',held:'暂缓',superseded:'变更后失效',pending:'待处理'}[item.status] || item.status)}<span>${esc(item.reason || '等待核查')}</span></article>`).join('') || '<p>当前发布基线的审核信息保留在版本记录中，尚未新增审核。</p>')}</div>`;
  }

  function segmentsPage(record) {
    const snapshot=published(record), index=record.index;
    const ready=index && index.versionId===snapshot?.id && index.pipelineRevision===store().pipeline.revision && index.status==='ready' && !record.withdrawn;
    const body=ready?index.chunks.map(chunk=>`<article class="segment-card panel panel-pad"><div class="panel-head"><h2>${esc(chunk.title)}</h2>${pill(snapshot.version)}</div><p>${esc(chunk.text)}</p><footer><span>${esc(chunk.locator)}</span>${referenceButton({documentId:record.id,versionId:snapshot.id,chunkId:chunk.id,chunkSize:store().pipeline.chunkSize,contentFingerprint:chunk.contentFingerprint})}</footer><p class="caption">${esc(chunk.id)}</p></article>`).join(''):`<section class="panel panel-pad"><h2>${esc(indexStatus(record))}</h2><p>${record.withdrawn?'资料已停用；重新审核发布后才能建立新索引。':snapshot?'已发布正文与当前索引尚未对齐。重建索引后显示当前版本分段。':'草稿内容不会进入检索。请先审核并发布。'}</p>${link(snapshot?'K09':'K06',snapshot?'查看当前索引':'审核与发布')}${snapshot&&!record.withdrawn?action('重建当前版本索引','rebuild-index',true):''}</section>`;
    return basePage(record,action('重建当前版本索引','rebuild-index',true,!snapshot||record.withdrawn))+`<div class="configuration"><section>${body}</section><aside>${panel('索引关联',facts({文档:record.draft.title,发布版本:snapshot?.version || '无',索引编号:index?.id || '未建立',索引版本:index?.versionId || '未建立',流水线版本:'r'+store().pipeline.revision,索引类型:'本地全文索引',向量索引:'待连接模型服务'})+link('K14','处理流水线'))}${panel('检索验证',`<p>片段来源、文档版本与原文行号一同保存。编辑正文后须重新审核发布。</p>${link('K10','检索当前文档','button primary')}`)}</aside></div>`;
  }

  function retrievalResults(run) {
    if (!run) return '<div class="empty"><h3>输入问题后运行检索</h3><p>结果将保留来源版本、片段位置与本次查询范围。</p></div>';
    const status=run.status==='ready'?'检索完成':run.status==='no_evidence'?'没有相关证据':run.status==='access_denied'?'访问受限':run.status==='revoked'?'资料已停用':run.status==='expired'?'资料已过期':run.status==='index_stale'?'索引待更新':'暂不可检索';
    return `<div class="section-space"><div class="panel-head"><h2>${esc(status)}</h2><span class="caption">${esc(run.id)}</span></div><p>${esc(run.message)}</p>${run.results.map(result=>`<article class="segment-card"><div class="panel-head"><h3>${esc(result.title)}</h3>${pill(result.version)}</div><p>${esc(result.text)}</p><p class="caption">词项覆盖 ${(result.coverage*100).toFixed(0)}% · 命中 ${esc(result.matchedTerms.slice(0,8).join('、'))}</p>${referenceButton(result,result.locator)}<p class="caption">${esc(result.documentId)} → ${esc(result.versionId)} → ${esc(result.chunkId)}</p></article>`).join('')}${link('K13','查看本次检索轨迹','text-button')}</div>`;
  }

  function retrievalPage(record) {
    const snapshot=published(record), previous=store().retrievalRuns.find(run=>run.noteId===record.noteId);
    const scope=snapshot?.meta.scope || record.draft.meta.scope, roles=snapshot?.meta.roles || record.draft.meta.roles;
    return basePage(record)+`<div class="configuration"><section class="panel panel-pad"><form data-contract-form id="k2-retrieval-form"><label class="field">测试问题<textarea name="question" rows="3" required>${esc(previous?.question || '这份资料的核查要求是什么？')}</textarea></label><div class="form-grid section-space">${field('文档版本',select('versionId',record.versions.map(item=>[item.id,item.version+(item.id===record.publishedVersionId?' · 当前发布':' · 历史')]),record.publishedVersionId || ''))}${field('岗位',select('role',[...new Set([...roles,'其他岗位'])],roles[0]))}${field('组织范围',select('scope',[scope,'其他组织'],scope))}${field('查询日期',textInput('at','2026-11-08','type="date" required'))}${field('用途',textInput('purpose','工作资料查询','required'))}${field('最多返回片段',select('topK',['3','5','10'],'5'))}</div><div class="form-actions"><button class="button primary" type="submit">运行检索</button></div></form><div id="k2-retrieval-results">${retrievalResults(previous)}</div></section><aside>${panel('当前来源',sourceFacts(record))}${panel('结果范围',`<p>当前回放使用本地全文索引。词项覆盖用于解释匹配原因，答案是否得到证据支持由评估与人工核查确认。</p>${link('K09','查看分段')}${link('J06','引用证据评估')}`)}</aside></div>`;
  }

  function tracePage(record) {
    const runs=store().retrievalRuns.filter(run=>run.noteId===record.noteId);
    return basePage(record,link('K10','运行新的检索','button primary'))+panel('检索记录',runs.length?runs.slice(0,12).map(run=>`<details class="trace-node" ${run.id===store().lastRetrievalId?'open':''}><summary>${esc(run.id)} · ${esc(run.question)} · ${esc(run.message)}</summary>${facts({文档:run.documentId,版本:run.requestedVersionId,岗位:run.role,组织:run.scope,时间:displayTime(run.createdAt),用途:run.purpose})}<ol class="timeline">${run.steps.map((step,index)=>`<li><span class="timeline-dot">${index+1}</span><div><strong>${esc(step.name)}</strong><p>${esc(Object.entries(step).filter(([name])=>name!=='name').map(([name,value])=>`${name}: ${value ?? '无'}`).join(' · '))}</p></div></li>`).join('')}</ol>${run.results.map(result=>`<div class="studio-row"><span>${esc(result.chunkId)}</span>${referenceButton(result)}</div>`).join('')}</details>`).join(''):'<div class="empty"><h3>尚无检索记录</h3><p>完成一次查询后，可查看版本校验、权限检查、匹配与引用过程。</p></div>');
  }

  function pipelinePage(record) {
    const pipeline=store().pipeline;
    return basePage(record)+`<div class="configuration"><section class="panel panel-pad"><h2>知识处理流水线 · r${pipeline.revision}</h2><form data-contract-form id="k2-pipeline-form"><div class="form-grid section-space">${field('解析器',select('parser',['Markdown 标题与段落','纯文本段落','外部结构化解析','外部 OCR'],pipeline.parser))}${field('分段长度上限',textInput('chunkSize',pipeline.chunkSize,'type="number" min="200" max="2000" required'))}${field('Embedding 模型',textInput('embedding',pipeline.embedding,'required'))}${field('重排模型',textInput('reranker',pipeline.reranker,'required'))}</div><p class="caption">Markdown 与纯文本在当前页面完成分段；结构化解析、OCR、向量化和重排通过接入服务执行。保存新流水线后，已发布文档需重新建立索引。</p><div class="form-actions"><button class="button primary" type="submit">保存流水线新版本</button>${action('重建当前文档索引','rebuild-index')}</div></form></section><aside>${panel('当前文档处理状态',facts({来源:published(record)?.meta.sourceFile || record.draft.meta.sourceFile,已发布版本:published(record)?.version || '无',全文分段:record.index?.chunks.length || 0,索引状态:indexStatus(record),向量模型状态:'未连接',重排服务状态:'未连接'}))}${panel('版本关联',`<p>新流水线配置不会改写历史索引及引用。历史检索保留当时的文档版本和分段方式。</p>${link('K09','查看分段与位置')}`)}</aside></div>`;
  }

  function compile(record,format) {
    const snapshot=published(record), index=record.index;
    if (!snapshot || record.withdrawn || !index || index.status!=='ready' || index.versionId!==snapshot.id || index.pipelineRevision!==store().pipeline.revision) throw new Error('请先准备有效发布版本及对应索引。');
    const artifact={id:recordId('COMPILED'),documentId:record.id,noteId:record.noteId,title:snapshot.title,format,sourceVersionId:snapshot.id,sourceVersion:snapshot.version,pipelineRevision:index.pipelineRevision,createdAt:timestamp(),items:index.chunks.map(chunk=>({title:chunk.title,text:chunk.text,sourceId:chunk.sourceId,documentId:record.id,versionId:snapshot.id,chunkId:chunk.id,chunkSize:store().pipeline.chunkSize,contentFingerprint:chunk.contentFingerprint,locator:chunk.locator}))};
    store().compiled.unshift(artifact);persist();return artifact;
  }

  function compiledPage(record) {
    const items=store().compiled.filter(item=>item.documentId===record.id);
    const artifact=items[0];
    return basePage(record)+`<form data-contract-form id="k2-compile-form" class="query-bar">${field('产物格式',select('format',['Wiki','Graph','Tree','PageIndex','思维导图','时间线','Skills'],artifact?.format || 'Wiki'))}<button type="submit" class="button primary">编译当前版本</button>${artifact?action('导出编译产物','export-compiled'):''}</form><div class="configuration"><section>${artifact?panel(`${artifact.format} · ${artifact.title}`,`<p class="caption">${esc(artifact.id)} · 来源 ${esc(artifact.sourceVersionId)}</p>${artifact.items.map((item,index)=>`<details class="trace-node" ${index===0?'open':''}><summary>${index+1}. ${esc(item.title)}</summary><p>${esc(item.text)}</p>${referenceButton(item,item.locator)}</details>`).join('')}`):panel('知识编译产物','<p>编译结果保留来源文档、发布版本与片段位置。选择格式后生成当前版本的结构化资料。</p>')}</section><aside>${panel('产物依据',sourceFacts(record))}${panel('生成记录',items.slice(0,6).map(item=>`<article class="studio-row"><span>${esc(item.id)} · ${esc(item.format)}</span><span>${esc(item.sourceVersion)}</span>${pill(item.sourceVersionId===record.publishedVersionId?'当前来源':'历史来源')}</article>`).join('') || '<p>尚未生成编译产物。</p>')}</aside></div>`;
  }

  function evaluationStatusLabel(status) {
    return {passed:'通过',failed:'未通过',pending:'待人工确认',not_run:'未运行'}[status] || status;
  }

  function datasetPage() {
    const {dataset,evaluator,readonlyDataset}=evaluationSelection();
    return head(active.name,link('J03','运行评估','button primary'))+sections()+`<div class="configuration"><section class="panel panel-pad"><h2>评估集配置</h2><form data-contract-form id="k2-dataset-form" data-dataset-id="${esc(dataset.id)}" data-dataset-version="${esc(dataset.version)}"><fieldset class="eval10-fields" ${readonlyDataset?'disabled':''}><div class="form-grid section-space">${field('评估集名称',textInput('name',dataset.name,'required'))}${field('当前版本',textInput('version',dataset.version,'readonly'))}${field('样本总数',textInput('count',dataset.samples.length,'readonly'))}${field('通过阈值（%）',textInput('threshold',dataset.threshold,'type="number" min="0" max="100" step="0.1" required'))}${field('阈值依据',textInput('thresholdSource',dataset.thresholdSource,'required'))}</div><p class="caption">失败、未标注和无效引用均保留在本次评估分母。配置变更生成新版本，历史实验保持原样本快照。</p><div class="form-actions"><button class="button primary" type="submit">保存评估集新版本</button>${action('导出样本集','export-dataset')}</div></fieldset></form></section><aside>${panel('样本组成',facts({样本数量:dataset.samples.length,来源:'已发布知识文档',引用字段:'文档 ID、版本 ID、片段 ID、原文位置',校验范围:'引用存在、位置有效、版本有效、岗位授权、原句或人工支持',人工队列:'改写、证据不足及风险样本'})+link('J07','查看人工标注队列'))}${panel('来源变更',`<p>资料更新或停用后需重新运行评估。旧实验不会自动变为当前发布依据。</p>${evaluationProject()?link('K16','查看企业知识'):link('K08','查看知识版本')}`)}</aside></div><div class="section-space">${panel('样本预览',sampleTable(dataset.samples.slice(0,8)))}</div>`;
  }

  function sampleTable(samples,results=[]) {
    const {dataset,evaluator}=evaluationSelection();
    return `<div class="table-wrap"><table><thead><tr><th>样本</th><th>问题</th><th>引用数</th><th>状态</th><th>操作</th></tr></thead><tbody>${samples.map(sample=>{
      const result=results.find(item=>item.sampleId===sample.id) || evaluateSample(sample,{dataset,evaluator,datasetVersion:dataset.version});
      return `<tr><td>${esc(sample.id)}</td><td>${esc(sample.question)}</td><td>${sample.references.length}</td><td>${pill(evaluationStatusLabel(result.status))}</td><td><button class="text-button" data-k2-sample="${esc(sample.id)}">查看并标注</button></td></tr>`;
    }).join('')}</tbody></table></div>`;
  }

  function runEvaluationPage() {
    const {dataset,evaluator}=evaluationSelection(), latest=projectEvaluations()[0];
    return head(active.name)+sections()+`<div class="review-layout"><section>${panel('本次评估',facts({评估集:dataset.name,样本版本:dataset.version,样本总数:dataset.samples.length,评估器:evaluator.name+' '+evaluator.version,执行方式:evaluator.mode==='规则评估'?'规则核查':'待绑定执行环境',通过阈值:dataset.threshold+'%',阈值依据:dataset.thresholdSource}))}${panel('核查规则','<p>引用存在、位置有效、版本当前及权限有效分别检查。原句可定位时自动通过证据核查；改写内容转入人工标注。</p>')}</section><section>${panel('开始评估',`<form data-contract-form id="k2-evaluation-form"><label class="review-checks"><input type="checkbox" required> 已确认样本版本与通过阈值</label><label class="review-checks"><input type="checkbox" required> 失败与待人工确认样本保留在分母内</label><div class="form-actions"><button class="button primary" type="submit" ${dataset.samples.length&&!evaluator.snapshotMissing?'':'disabled'}>开始评估</button>${evaluator.snapshotMissing?`<a class="button" href="${esc(SenlyDeveloperV7.evaluationCurrentHref('J03'))}">使用当前样本与评分规则</a>`:link('J02','调整评估集')}</div></form><p class="caption">本次使用已配置的证据核查规则，逐项固定来源、版本和判断依据。</p>`)}${panel('最近结果',latest?facts({项目:latest.workflowName || workflowIdentity().name || '当前流程',实验:latest.id,版本:latest.datasetVersion,通过:latest.passed+'/'+latest.total,待人工确认:latest.pending})+link('J04','查看评估报告'):'<p>当前项目尚未执行评估。</p>')}</section></div>`;
  }

  function evaluationReportPage() {
    const state=store(), runs=projectEvaluations(), run=currentEvaluation(), evidence=releaseEvidence();
    if (!run) return head(active.name,link('J03','运行评估','button primary'))+sections()+panel('评估报告','<div class="empty"><h3>当前项目尚无评估结果</h3><p>运行评估后生成本项目的样本级检查记录，报告会保留配置与来源版本。</p></div>');
    const issues=run.results.filter(item=>item.status!=='passed');
    return head(active.name,`${link('J03','重新运行评估','button primary')}${action('导出报告','export-evaluation')}`)+sections()+`<div class="query-bar">${field('评估实验',select('experiment',runs.map(item=>[item.id,item.id+' · '+item.datasetVersion]),run.id,'id="k2-evaluation-select"'))}${pill(evaluationStatusLabel(run.status))}${pill(evidence.current && evidence.runId===run.id?'当前配置证据':'历史实验快照')}</div>`+metrics([['固定样本分母',String(run.total)],['已通过',String(run.passed)],['未通过',String(run.failed)],['待人工确认',String(run.pending)]])+`<div class="grid-two section-space">${panel('发布质量结论',facts({项目:run.workflowName || workflowIdentity().name || '当前流程',实验:run.id,通过率:run.passRate.toFixed(1)+'%',批准阈值:run.threshold+'%',样本版本:run.datasetVersion,评估器版本:run.evaluatorVersion,运行时间:displayTime(run.createdAt),执行方式:run.mode,供应商费用:'未发生调用'}))}${panel('处理建议',`<p>${run.pending?'待人工确认样本完成标注后，请重新运行相同评估集。':run.status==='passed'?'本次实验达到当前阈值；发布前继续核查配置和依赖版本。':'当前结果未达到阈值，请查看失败样本并修正来源或答案。'}</p>${link('J07','处理待标注样本','button primary')}${link('J05','比较实验')}`)}</div><div class="section-space">${panel('需处理样本',issues.length?sampleTable(run.samples.filter(sample=>issues.some(result=>result.sampleId===sample.id)),run.results):'<p>本次实验没有未通过或待确认样本。</p>')}</div>`;
  }

  const evaluatorCode = `function evaluateEvidence(sample, sourceRegistry) {
  const presence = sample.references.length > 0;
  const locations = sample.references.map(ref => sourceRegistry.resolve(ref));
  const validLocations = presence && locations.every(Boolean);
  const current = validLocations && locations.every(s => s.isCurrent);
  const authorized = validLocations && locations.every(s => s.isAuthorized);
  const literal = validLocations && locations.some(s => s.text.includes(sample.answer));
  if (!presence || !validLocations || !current || !authorized) return {status: "failed", score: 0};
  if (literal) return {status: "passed", score: 1, method: "原句核查"};
  return {status: "pending", score: null, required: "人工核查改写内容的证据支持"};
}`;

  function evaluatorPage() {
    const {evaluator,readonlyEvaluator}=evaluationSelection();
    return head(active.name,action('运行核查样例','test-evaluator',true))+sections()+`<div class="studio-config-grid"><section class="panel panel-pad"><form data-contract-form id="k2-evaluator-form" data-evaluator-id="${esc(evaluator.id)}" data-evaluator-version="${esc(evaluator.version)}"><fieldset class="eval10-fields" ${readonlyEvaluator?'disabled':''}><div class="form-grid">${field('评估器名称',textInput('name',evaluator.name,'required'))}${field('执行方式',select('mode',['规则评估','代码评估','LLM Judge'],evaluator.mode))}${field('当前版本',textInput('version',evaluator.version,'readonly'))}${field('分值范围',textInput('range','0–1；待人工确认使用空值','readonly'))}</div><p class="caption">规则评估校验来源、位置、版本、授权及原句。引用数量不作为“准确性”分数；改写内容需人工确认。</p><div id="k2-evaluator-code"></div><div class="form-actions"><button class="button primary" type="submit">保存评估器新版本</button>${link('J07','人工标注队列')}</div></fieldset></form><div id="k2-evaluator-test" role="status"></div></section><aside>${panel('评估维度',facts({引用存在:'是否提供来源',位置有效:'文档、版本、片段可解析',版本有效:'当前生效且未停用',授权范围:'岗位、组织与日期匹配',内容支持:'原句核查或人工判断'}))}${panel('执行环境',`<p>${evaluator.mode==='规则评估'?'当前规则已配置，代码区展示固定规则说明。':'该类型需连接执行环境；保存的代码或模型配置不会在当前页面自动运行。'}</p>${link('J03','进入运行评估')}`)}</aside></div>`;
  }

  function annotationPage() {
    const state=store(),{dataset,evaluator,readonlyDataset}=evaluationSelection();
    const filter=state.annotationFilter || 'pending';
    const samples=dataset.samples.filter(sample=>filter==='all' || evaluateSample(sample,{dataset,evaluator,datasetVersion:dataset.version}).status===filter);
    const page=Math.max(1,Math.min(state.annotationPage || 1,Math.ceil(samples.length/8) || 1));
    const selected=dataset.samples.find(sample=>sample.id===state.selectedSampleId && (samples.some(item=>item.id===sample.id) || state.annotationPinned)) || samples[0];
    state.annotationPinned=false;
    if (selected) state.selectedSampleId=selected.id;
    const result=selected?evaluateSample(selected,{dataset,evaluator,datasetVersion:dataset.version}):null;
    const annotation=selected?state.annotations.filter(item=>item.sampleId===selected.id && item.datasetId===dataset.id && item.datasetVersion===dataset.version && item.sampleFingerprint===sampleFingerprint(selected) && (!item.evaluatorId||item.evaluatorId===evaluator.id) && item.evaluatorVersion===evaluator.version).at(-1):null;
    const review=selected?`${facts({样本:selected.id,样本版本:dataset.version,Trace:selected.traceId,问题:selected.question})}<h3 class="section-space">当前答案</h3><p>${esc(selected.answer)}</p><h3>引用证据</h3>${selected.references.length?selected.references.map(reference=>{
      const source=resolveReference(reference);
      return `<div class="segment-card"><p>${esc(source?.chunk.text || '该引用的位置或版本无法解析。')}</p>${referenceButton(reference,source?.chunk.locator || '核查引用')}<p class="caption">${esc(reference.versionId)} · ${esc(reference.chunkId)}</p></div>`;
    }).join(''):'<p>当前答案没有引用。</p>'}<p class="caption">自动核查：${esc(result.reason)}</p><form data-contract-form id="k2-annotation-form" data-sample-id="${esc(selected.id)}"><input type="hidden" name="sampleFingerprint" value="${esc(sampleFingerprint(selected))}"><div class="form-grid">${field('证据支持判断',select('support',[['supported','引用支持答案'],['unsupported','引用不支持答案'],['insufficient','信息不足，继续复核']],annotation?.support || 'insufficient'))}${field('答案完整性',select('completeness',['1','2','3','4','5'],String(annotation?.completeness || 4)))}${field('业务风险',select('risk',['无显著风险','需复核','不可采用'],annotation?.risk || '需复核'))}${field('当前标注人',textInput('reviewer',currentActor() || '陈嘉宁','readonly'))}${field('具体依据',`<textarea name="reason" rows="3" required placeholder="指出原文位置及其是否支持当前答案">${esc(annotation?.reason || '')}</textarea>`)}</div><div class="form-actions"><button class="button primary" type="submit">保存此样本标注</button>${readonlyDataset?'':`<button class="button" type="button" data-k2-revise-sample="${esc(selected.id)}">修订此样本</button>`}${link('J03','重新运行评估')}</div></form>${annotation?`<p class="caption">标注 ${esc(annotation.id)} · ${esc(displayTime(annotation.createdAt))}。历史实验保留原结果；重新运行后采用本次标注。</p>`:''}`:'<div class="empty"><h3>当前筛选下没有样本</h3><p>切换样本范围，或运行评估后处理需要人工确认的结果。</p></div>';
    return head(active.name,link('J04','查看评估报告'))+sections()+`<div class="query-bar">${field('样本范围',select('filter',[['pending','待人工确认'],['failed','未通过'],['passed','已通过'],['all','全部样本']],filter,'id="k2-annotation-filter"'))}<span>${dataset.name} · ${dataset.version} · 共 ${samples.length} 条</span></div><div class="grid-two"><section class="panel panel-pad"><h2>样本队列</h2>${sampleTable(samples.slice((page-1)*8,page*8))}<div class="table-footer"><span>第 ${page} / ${Math.ceil(samples.length/8) || 1} 页</span><div><button class="button" data-k2-annotation-page="${page-1}" ${page<=1?'disabled':''}>上一页</button><button class="button" data-k2-annotation-page="${page+1}" ${page*8>=samples.length?'disabled':''}>下一页</button></div></div></section>${panel(selected?'样本 '+selected.id:'样本详情',review)}</div>`;
  }

  function comparePage() {
    const state=store(),runs=projectEvaluations();
    if (runs.length<2) return head(active.name,link('J03','运行下一次实验','button primary'))+sections()+panel('实验比较','<div class="empty"><h3>至少需要两次实验</h3><p>在相同样本版本上运行两次评估后，可比较通过、失败及待确认样本的变化。</p></div>');
    const {baseline,candidate}=evaluationSelection();
    const same=baseline.datasetId===candidate.datasetId && baseline.datasetVersion===candidate.datasetVersion && baseline.datasetFingerprint===candidate.datasetFingerprint;
    return head(active.name)+sections()+`<div class="query-bar">${field('基准实验',select('baseline',runs.map(item=>[item.id,item.id+' · '+item.datasetVersion]),baseline.id,'id="k2-baseline-select"'))}${field('候选实验',select('candidate',runs.map(item=>[item.id,item.id+' · '+item.datasetVersion]),candidate.id,'id="k2-candidate-select"'))}${pill(same?'相同样本快照':'样本不同 · 不计算提升')}</div>`+`<div class="grid-two">${panel('基准实验',facts({实验:baseline.id,样本:baseline.datasetVersion,总数:baseline.total,通过:baseline.passed,未通过:baseline.failed,待确认:baseline.pending,通过率:baseline.passRate.toFixed(1)+'%'}))}${panel('候选实验',facts({实验:candidate.id,样本:candidate.datasetVersion,总数:candidate.total,通过:candidate.passed,未通过:candidate.failed,待确认:candidate.pending,通过率:candidate.passRate.toFixed(1)+'%'}))}</div><div class="section-space">${panel('样本结果变化',same?`<p>通过率变化 ${(candidate.passRate-baseline.passRate).toFixed(1)} 个百分点。分母 ${candidate.total} 项保持一致。</p><div class="table-wrap"><table><thead><tr><th>样本</th><th>基准</th><th>候选</th><th>依据</th></tr></thead><tbody>${candidate.results.filter(result=>baseline.results.find(item=>item.sampleId===result.sampleId)?.status!==result.status).map(result=>`<tr><td>${esc(result.sampleId)}</td><td>${pill(evaluationStatusLabel(baseline.results.find(item=>item.sampleId===result.sampleId)?.status))}</td><td>${pill(evaluationStatusLabel(result.status))}</td><td>${esc(result.reason)}</td></tr>`).join('') || '<tr><td colspan="4">两个实验的样本结论没有变化。</td></tr>'}</tbody></table></div>`:'<p>两个实验的样本版本或内容不同。选择同一评估集快照后，再比较配置变化的影响。</p>')}</div>`;
  }

  function onlineRulesPage() {
    const state=store(),rule=state.onlineRule || {name:'经营助手引用证据核查',sampleRate:10,trigger:'员工差评',target:'人工标注队列',enabled:false};
    return head(active.name)+sections()+`<div class="configuration"><section class="panel panel-pad"><h2>线上评估规则</h2><form data-contract-form id="k2-online-rule-form"><div class="form-grid section-space">${field('规则名称',textInput('name',rule.name,'required'))}${field('采样比例（%）',textInput('sampleRate',rule.sampleRate,'type="number" min="0" max="100" required'))}${field('触发条件',select('trigger',['每次完成','员工差评','费用异常'],rule.trigger))}${field('回流位置',select('target',['人工标注队列','评估数据集'],rule.target))}</div><label class="review-checks"><input type="checkbox" name="enabled" ${rule.enabled?'checked':''}> 启用已连接来源的采样规则</label><div class="form-actions"><button class="button primary" type="submit">保存线上规则</button></div></form><p class="caption">线上 Trace 来源尚未连接。连接后按已授权范围和采样比例处理，不回填历史通过数量。</p></section><aside>${panel('回流状态',facts({线上Trace:'未连接',线上采样:'0 条',本地检索记录:state.retrievalRuns.length+' 条',当前评估集:ensureDataset().version,人工标注:state.annotations.length+' 条'}))}${panel('本地样本回流',`<p>可将最近一次有来源证据的检索加入新评估集版本，保留检索编号及引用位置。</p>${action('回流最近检索','feedback-retrieval',true,!state.retrievalRuns.some(run=>run.status==='ready'))}${link('J07','查看样本队列')}`)}</aside></div>`;
  }

  function renderPage(id) {
    if (!supportedPages.has(id)) return null;
    if (id==='K02') return importPage();
    if (id==='J02') return datasetPage();
    if (id==='J03') return runEvaluationPage();
    if (id==='J04') return evaluationReportPage();
    if (id==='J05') return comparePage();
    if (id==='J06') return evaluatorPage();
    if (id==='J07') return annotationPage();
    if (id==='J08') return onlineRulesPage();
    const record=current();
    return ({K03:extractionPage,K05:permissionsPage,K06:reviewPage,K07:retirementPage,K08:versionsPage,K09:segmentsPage,K10:retrievalPage,K12:compiledPage,K13:tracePage,K14:pipelinePage})[id](record);
  }

  function mount(id) {
    dispose();
    if (id==='J06'&&document.querySelector('#k2-evaluator-code')) {
      const {evaluator,readonlyEvaluator}=evaluationSelection();
      if (evaluator.mode==='规则评估'||readonlyEvaluator) document.querySelector('#k2-evaluator-code').innerHTML=`<pre class="code-preview">${esc(evaluator.snapshotMissing?JSON.stringify({评分版本:evaluator.version,评分指纹:evaluator.fingerprint,记录:'历史实验仅记录版本和指纹，当前规则另行维护'},null,2):evaluator.customCode||evaluatorCode)}</pre>`;
      else editor=SenlyEditors.code(document.querySelector('#k2-evaluator-code'),evaluator.customCode || evaluatorCode,'javascript',()=>{});
    }
  }

  function dispose() {
    if (editor) {editor.destroy();editor=null;}
  }

  function showVersion(noteId,versionId) {
    const record=ensureDocument(noteId), snapshot=record.versions.find(item=>item.id===versionId);
    if (!snapshot) throw new Error('原文版本不存在，请重新选择记录。');
    modal('发布原文 · '+snapshot.version,sourceFacts(record,snapshot)+`<p class="caption">此处显示发布时的正文快照；编辑草稿与历史版本分开保存。</p><article class="markdown-prose">${SenlyEditors.renderMarkdown(snapshot.body)}</article>`);
  }

  function showReference(reference) {
    const source=resolveReference(reference);
    if (!source) throw new Error('该引用无法定位原文；请检查文档、版本与分段标识。');
    modal('引用原文 · '+source.snapshot.title,facts({来源编号:source.chunk.sourceId,文档编号:source.record.id,版本:source.snapshot.version,版本标识:source.snapshot.id,位置:source.chunk.locator,状态:source.record.withdrawn?'资料已停用 · 历史证据':source.snapshot.id===source.record.publishedVersionId?'当前发布版本':'历史发布版本'})+`<article class="markdown-prose">${SenlyEditors.renderMarkdown(source.chunk.text)}</article><div class="form-actions"><button class="button" data-k2-version="${esc(source.snapshot.id)}" data-k2-note="${esc(source.record.noteId)}">查看完整发布原文</button></div>`);
  }

  function sampleRevisionDialog(sampleId) {
    if(evaluationSelection().readonlyDataset)throw new Error('请进入当前样本集后修订，固定快照保持原样。');
    const dataset=ensureDataset(),sample=dataset.samples.find(item=>item.id===sampleId);
    if (!sample) throw new Error('评估样本不存在。');
    const records=allDocuments().filter(record=>published(record) && !record.withdrawn && record.index?.status==='ready' && record.index.versionId===record.publishedVersionId);
    if (!records.length) throw new Error('尚无可用的发布文档索引。');
    const record=records.find(item=>item.id===sample.expectedDocumentId) || records[0];
    const selected=record.index.chunks.find(item=>item.id===sample.references[0]?.chunkId) || record.index.chunks[0];
    modal('修订样本 · '+sample.id,`<p>本次修改创建新的评估集版本。旧实验、旧样本与标注记录保持原样。</p><form data-contract-form id="k2-sample-revision-form" data-sample-id="${esc(sample.id)}"><input type="hidden" name="sampleFingerprint" value="${esc(sampleFingerprint(sample))}"><div class="form-grid">${field('问题',`<textarea name="question" rows="2" required>${esc(sample.question)}</textarea>`)}${field('答案',`<textarea name="answer" rows="4" required>${esc(sample.answer)}</textarea>`)}${field('证据文档',select('noteId',records.map(item=>[item.noteId,item.draft.title+' · '+published(item).version]),record.noteId,'id="k2-sample-document"'))}${field('引用片段',select('chunkId',record.index.chunks.map(item=>[item.id,item.title]),selected.id,'id="k2-sample-chunk"'))}</div><div id="k2-sample-source" class="segment-card"><p>${esc(selected.text)}</p><span class="caption">${esc(selected.locator)}</span></div><label class="field">修订依据<textarea name="reason" rows="3" required placeholder="记录来源或答案修订的业务依据"></textarea></label><label class="review-checks"><input type="checkbox" required> 已核对当前样本与引用原文</label><div class="form-actions"><button class="button primary" type="submit">保存样本新版本</button></div></form>`);
  }

  function refreshSampleRevision() {
    const form=document.querySelector('#k2-sample-revision-form');
    if (!form) return;
    const record=ensureDocument(form.elements.noteId.value);
    const selected=record.index.chunks.find(item=>item.id===form.elements.chunkId.value) || record.index.chunks[0];
    form.elements.chunkId.innerHTML=record.index.chunks.map(item=>`<option value="${esc(item.id)}" ${item.id===selected.id?'selected':''}>${esc(item.title)}</option>`).join('');
    document.querySelector('#k2-sample-source').innerHTML=`<p>${esc(selected.text)}</p><span class="caption">${esc(selected.locator)}</span>`;
  }

  function selectDocument(noteId) {
    const record=ensureDocument(noteId);
    store().selectedDocumentId=noteId;
    saved.currentNoteId=noteId;
    KnowledgeStudio.selected=noteId;
    persist();
    return record;
  }

  function feedbackRetrieval() {
    const state=store(),run=state.retrievalRuns.find(item=>item.status==='ready');
    if (!run) throw new Error('尚无可回流的检索证据。');
    const dataset=ensureDataset();
    if (dataset.samples.some(item=>item.retrievalId===run.id)) throw new Error('该检索已经回流，避免重复扩大样本分母。');
    const reference=run.results[0];
    dataset.samples.push({id:'QA-LOCAL-'+recordId('SEARCH'),question:run.question,answer:reference.text,traceId:run.id,retrievalId:run.id,model:'本地检索回放',expectedDocumentId:run.documentId,context:{scope:run.scope,role:run.role,at:run.at},references:run.results.map(result=>({documentId:result.documentId,noteId:result.noteId,versionId:result.versionId,chunkId:result.chunkId,chunkSize:result.chunkSize,contentFingerprint:result.contentFingerprint})),sampleVersion:1});
    dataset.version=nextVersion(dataset.version);dataset.revision+=1;
    persist();
  }

  function getPublishedVersion(noteId,versionLabel) {
    const record=ensureDocument(noteId);
    const snapshot=record.versions.find(item=>item.id===versionLabel || item.version===versionLabel);
    return snapshot?{...clone(snapshot),isCurrent:snapshot.id===record.publishedVersionId,withdrawn:record.withdrawn}:null;
  }

  function isPublishedVersionAccessible(snapshot,context={}) {
    if (!snapshot) return {allowed:false,reason:'该发布版本不存在。'};
    if (snapshot.withdrawn) return {allowed:false,reason:'资料已停用。'};
    const result=accessCheck({withdrawn:snapshot.withdrawn},snapshot,{scope:context.scope,role:context.role,at:context.at || today()});
    return {allowed:!result,reason:result?.message || '当前身份处于授权范围内。'};
  }

  function handleAction(name) {
    const record=name.startsWith('export-')||['test-evaluator','feedback-retrieval'].includes(name)?null:current();
    if (name==='request-review') {requestReview(record.noteId);render();toast('当前草稿已提交审核');}
    if (name==='publish-confirm') modal('发布知识版本',facts({文档:record.draft.title,文档编号:record.id,拟发布版本:record.draft.version,审核编号:record.review?.id || '尚未通过',影响:'新检索需重建索引后使用；历史引用保留原文'})+`<form data-contract-form id="k2-publish-form"><label class="review-checks"><input type="checkbox" required> 确认发布当前已审核的正文与权限</label><div class="form-actions"><button class="button primary" type="submit">确认发布</button></div></form>`);
    if (name==='rebuild-index') {rebuildIndex(record.noteId);render();toast('当前发布版本的全文索引已重建');}
    if (name==='export-compiled') {const artifact=store().compiled.find(item=>item.documentId===current().id);if (!artifact) throw new Error('尚无可导出的产物。');SenlyStudio.download(artifact.id+'.json',JSON.stringify(artifact,null,2),'application/json');}
    if (name==='export-dataset') {const {dataset}=evaluationSelection();SenlyStudio.download('Senly-'+dataset.id+'-'+dataset.version+'.json',JSON.stringify(dataset,null,2),'application/json');}
    if (name==='export-evaluation') {const run=currentEvaluation();if (!run) throw new Error('当前项目尚无评估报告。');SenlyStudio.download(run.id+'.json',JSON.stringify(run,null,2),'application/json');}
    if (name==='test-evaluator') {
      const {dataset,evaluator}=evaluationSelection(),samples=dataset.samples;
      const cases=[samples[0],samples.find(sample=>!sample.references.length),samples.find(sample=>sample.needsHuman)].filter(Boolean);
      document.querySelector('#k2-evaluator-test').innerHTML=`<h3 class="section-space">规则核查样例</h3>${cases.map(sample=>{const result=evaluateSample(sample,{dataset,evaluator,datasetVersion:dataset.version});return `<div class="studio-row"><span>${esc(sample.id)}</span>${pill(evaluationStatusLabel(result.status))}<span>${esc(result.reason)}</span></div>`;}).join('')}`;
    }
    if (name==='feedback-retrieval') {feedbackRetrieval();render();toast('已加入新的评估集版本');}
  }

  document.addEventListener('click',event=>{
    const target=event.target.closest('button,a');
    if (!target) return;
    try {
      if (target.dataset.k2Action) {event.preventDefault();handleAction(target.dataset.k2Action);}
      if (target.dataset.k2Reference) {event.preventDefault();showReference(JSON.parse(target.dataset.k2Reference));}
      if (target.dataset.k2Version) {event.preventDefault();if (dialog.open) dialog.close();showVersion(target.dataset.k2Note,target.dataset.k2Version);}
      if (target.dataset.k2Sample) {event.preventDefault();evaluationGo('J07',{sample:target.dataset.k2Sample,filter:'all',page:1});}
      if (target.dataset.k2Intake) {selectDocument(target.dataset.k2Intake);if (active.screen_id==='K03') render();else go('K03');}
      if (target.dataset.k2ReviseSample) {event.preventDefault();sampleRevisionDialog(target.dataset.k2ReviseSample);}
      if (target.dataset.k2AnnotationPage) evaluationGo('J07',{page:target.dataset.k2AnnotationPage,sample:null});
    } catch (error) {toast(error.message);}
  });

  document.addEventListener('change',event=>{
    const target=event.target;
    try {
      if (target.id==='k2-document-select') {selectDocument(target.value);render();}
      if (target.id==='k2-evaluation-select') evaluationGo('J04',{experiment:target.value});
      if (target.id==='k2-annotation-filter') evaluationGo('J07',{filter:target.value,sample:null,page:1});
      if (target.id==='k2-baseline-select') evaluationGo('J05',{baseline:target.value});
      if (target.id==='k2-candidate-select') evaluationGo('J05',{candidate:target.value});
      if (target.id==='k2-sample-document' || target.id==='k2-sample-chunk') refreshSampleRevision();
      if (target.id==='k2-source-files') {
        const files=Array.from(target.files || []);
        if (files.some(file=>file.size>10*1024*1024)) {target.value='';pendingImportFiles=[];throw new Error('单份文件请控制在 10 MB 内。');}
        pendingImportFiles=files;
        document.querySelector('#k2-source-summary').textContent=files.map(file=>file.name).join('、') || '尚未选择文件';
      }
    } catch (error) {toast(error.message);}
  });

  document.addEventListener('submit',async event=>{
    const form=event.target;
    if (!form.id?.startsWith('k2-')) return;
    event.preventDefault();
    const fields=Object.fromEntries(new FormData(form));
    try {
      if (form.id==='k2-import-form') {
        const files=[...pendingImportFiles];
        if (!files.length && fields.sourceType==='本地文件') throw new Error('请先选择需要导入的资料文件。');
        const button=form.querySelector('button[type="submit"]');button.disabled=true;
        try {
          const imported=[];
          for (const file of files.length?files:[null]) {
            const textFile=file && /\.(md|txt)$/i.test(file.name);
            const body=textFile?await file.text():'';
            imported.push(importDraft({...fields,title:file?file.name.replace(/\.(md|txt|pdf|docx|xlsx)$/i,''):fields.collection,fileName:file?.name || fields.collection,fileSize:file?.size || null,body}));
          }
          pendingImportFiles=[];selectDocument(imported[0].noteId);go('K03');toast(`已创建 ${imported.length} 份导入记录，请核查当前原文`);
        } finally {if (button.isConnected) button.disabled=false;}
      }
      if (form.id==='k2-extraction-form') {reviewImport(form.dataset.noteId,{...fields,reviewer:currentActor() || fields.reviewer});render();toast(fields.decision==='approve'?'提取核查已保存，正文仍为待审核草稿':fields.decision==='return'?'已退回补充原文材料':'已暂缓提取核查');}
      if (form.id==='k2-permissions-form') {
        const meta={...fields,roles:fields.roles.split(/[,，]/).map(item=>item.trim()).filter(Boolean),allowRetrieval:form.elements.allowRetrieval.checked,allowDownload:form.elements.allowDownload.checked};
        if (meta.effectiveAt>meta.expiresAt) throw new Error('生效日期不能晚于有效期限。');
        updateDraft(form.dataset.noteId,{meta});render();toast('权限草稿已保存，需重新审核发布');
      }
      if (form.id==='k2-review-form') {decideReview(form.dataset.noteId,fields.decision,fields.reason,currentActor() || fields.reviewer);render();toast(fields.decision==='approve'?'审核通过，可以发布当前版本':fields.decision==='return'?'已退回修改，发布版本保持原样':'已暂缓审核');}
      if (form.id==='k2-publish-form') {publish(current().noteId);dialog.close();render();toast('新版本已发布，请重建索引');}
      if (form.id==='k2-withdraw-form') {withdraw(current().noteId,fields.reason);render();toast('资料已停用，新检索不再返回其内容');}
      if (form.id==='k2-retrieval-form') {retrieve({...fields,noteId:current().noteId});render();}
      if (form.id==='k2-pipeline-form') {
        const size=Number(fields.chunkSize);
        if (!Number.isInteger(size) || size<200 || size>2000) throw new Error('分段长度须为 200–2000 的整数。');
        store().pipeline={...store().pipeline,...fields,chunkSize:size,revision:store().pipeline.revision+1};persist();render();toast('流水线新版本已保存，现有索引需重建');
      }
      if (form.id==='k2-compile-form') {compile(current(),fields.format);render();toast('已生成保留来源引用的编译产物');}
      if (form.id==='k2-dataset-form') {
        const threshold=Number(fields.threshold);
        if (!Number.isFinite(threshold) || threshold<0 || threshold>100) throw new Error('通过阈值须在 0–100 之间。');
        if(evaluationSelection().readonlyDataset)throw new Error('固定样本快照不可修改，请进入当前样本集。');archiveEvaluationAssets();const dataset=ensureDataset();Object.assign(dataset,{name:fields.name,threshold,thresholdSource:fields.thresholdSource,version:nextVersion(dataset.version),revision:dataset.revision+1});archiveEvaluationAssets();persist();evaluationGo('J02',{dataset:dataset.id,datasetVersion:dataset.version,experiment:null});toast('评估集新版本已保存，需要重新运行评估');
      }
      if (form.id==='k2-evaluation-form') {const run=executeEvaluation();evaluationGo('J04',{experiment:run.id});toast('评估完成，已保留所有样本结果');}
      if (form.id==='k2-evaluator-form') {
        if(evaluationSelection().readonlyEvaluator)throw new Error('固定评分快照不可修改，请进入当前评分规则。');archiveEvaluationAssets();const evaluator=store().evaluator;Object.assign(evaluator,{name:fields.name,mode:fields.mode,version:nextVersion(evaluator.version),customCode:editor?.getText() || evaluatorCode});archiveEvaluationAssets();persist();evaluationGo('J06',{evaluator:evaluator.id,evaluatorVersion:evaluator.version,experiment:null});toast('评估器版本已保存，历史实验未被改写');
      }
      if (form.id==='k2-annotation-form') {annotate(form.dataset.sampleId,{...fields,reviewer:currentActor() || fields.reviewer});render();toast('已保存此样本标注；重新运行评估后生成新报告');}
      if (form.id==='k2-sample-revision-form') {reviseSample(form.dataset.sampleId,fields);dialog.close();evaluationGo('J07',{datasetVersion:ensureDataset().version,experiment:null,sample:form.dataset.sampleId});toast('已保存新的样本版本，需重新评估');}
      if (form.id==='k2-online-rule-form') {store().onlineRule={...fields,sampleRate:Number(fields.sampleRate),enabled:form.elements.enabled.checked,updatedAt:timestamp()};persist();render();toast('线上规则已保存，等待接入 Trace 来源');}
    } catch (error) {toast(error.message);}
  });

  return {
    render:renderPage,mount,dispose,prepareNote,mountEditor,documentKey,selectDocument,listingRows,selectCollection,noteIdForTitle,readDocumentRoute,mountDocumentRoute,
    updateDraft,saveCheckpoint,withdraw,releaseEvidence,getPublishedVersion,isPublishedVersionAccessible,directoryMeta,directoryBadges,
    core:{store,evaluationProject,evaluationSelection,archiveEvaluationAssets,projectEvaluations,currentEvaluation,ensureDocument,allDocuments,published,updateDraft,requestReview,decideReview,publish,rebuildIndex,withdraw,retrieve,resolveReference,splitSnapshot,ensureDataset,evaluateSample,annotate,executeEvaluation,releaseEvidence,fingerprint,sampleFingerprint,sourceStateSignature,compile,feedbackRetrieval,documentKey,importDraft,reviewImport,reviseSample}
  };
})();

