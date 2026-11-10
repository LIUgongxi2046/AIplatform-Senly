'use strict';
const KnowledgeStudio={
  editor:null,selected:'operations',mode:'split',search:'',graph:null,
  state(){
    saved.vault??={notes:structuredClone(VAULT_SEED),versions:{},trash:[]};
    const state=saved.vault;
    if(state.libraryVersion!==VAULT_LIBRARY_VERSION){
      for(const source of VAULT_LIBRARY){
        if(state.trash.some(note=>note.id===source.id))continue;
        const existing=state.notes.find(note=>note.id===source.id);
        if(!existing)state.notes.push(structuredClone(source));
        else{const original=VAULT_SEED.find(note=>note.id===source.id);if(original&&Object.entries(original).every(([key,value])=>existing[key]===value))Object.assign(existing,structuredClone(source));}
      }
      state.libraryVersion=VAULT_LIBRARY_VERSION;persist();
    }
    return state;
  },
  note(){const note=this.state().notes.find(item=>item.id===this.selected);if(!note)throw new Error('资料不存在：'+this.selected);return note;},
  render(){
    const selectionKey=active.screen_id==='K04'?JSON.stringify(saved.selection.K04||null):'';
    if(this.route!==active.screen_id||this.selectionKey!==selectionKey){
      if(active.screen_id==='K04'){const data=dataFor('K04'),title=data.fields.资料名称||data.title||'门店运营手册';const resolvedId=typeof SenlyKnowledgeV2!=='undefined'?SenlyKnowledgeV2.noteIdForTitle(title):null;const existing=this.state().notes.find(n=>resolvedId?n.id===resolvedId:n.title===title);if(existing)this.selected=existing.id;else{const id='resource-'+encodeURIComponent(title);this.state().notes.push({id,folder:'知识集合',title,tags:data.fields.分类||'资料',body:'# '+title+'\n\n'+(data.body||'资料责任人：'+(data.fields.负责人||'李晓晴')+'。\n\n关联 [[门店运营手册]]。')});this.selected=id;}}
      if(active.screen_id==='K11'&&saved.currentNoteId)this.selected=saved.currentNoteId;
      if(['S02','S05'].includes(active.screen_id))this.selected='skill';
      if(active.screen_id==='O03')this.selected='training';
      if(['W13','B23'].includes(active.screen_id)){
        const data=dataFor(active.screen_id),id=typeof SenlyKnowledgeV2!=='undefined'?SenlyKnowledgeV2.documentKey(active.screen_id,data):'document-'+active.screen_id;
        if(!this.state().notes.some(n=>n.id===id))this.state().notes.push({id,folder:'工作文档',title:data.fields.文件名称||data.title||active.name,tags:'工作成果',body:data.body||'# '+active.name+'\n\n## 工作内容\n\n门店经营数据已完成核对，资料引用关联运营手册 v3.2。\n\n## 交付记录\n\n责任人：李晓晴。接收人：陈嘉宁。'});
        this.selected=id;
      }
      this.route=active.screen_id;this.selectionKey=selectionKey;
    }
    const note=this.note();if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.prepareNote(note);const notes=this.state().notes.filter(item=>[item.title,item.body,item.folder,item.tags,item.owner].join(' ').toLowerCase().includes(this.search.toLowerCase()));
    return head(active.screen_id==='K04'?'知识正文':active.name,`${btn('版本记录','note-history')}${btn('导出 Markdown','note-export')}${btn('保存草稿版本','note-save',true)}${link('K06','审核与发布')}`)+sections()+`<div class="vault-layout"><aside class="vault-files"><div class="vault-heading"><strong>运营知识空间</strong>${btn('新建','note-new')}</div><input id="vault-search" aria-label="搜索知识文件" placeholder="搜索文件与内容" value="${esc(this.search)}"><div class="vault-tree">${[...new Set(notes.map(n=>n.folder))].map(folder=>`<details open><summary>${icon('book-open')}${esc(folder)}</summary>${notes.filter(n=>n.folder===folder).map(n=>`<button data-note-id="${n.id}" class="${n.id===note.id?'selected':''}">${icon('file-text')}<span>${esc(n.title)}</span></button>`).join('')}</details>`).join('')}</div><div class="vault-bottom"><label class="button">导入 Markdown<input type="file" accept=".md,.txt" id="note-import" hidden></label>${btn('关系图谱','note-graph')}${btn('回收站','note-trash')}</div></aside><section class="vault-document"><div class="vault-tabs"><span>${icon('file-text')}${esc(note.title)}.md</span><span id="note-status">草稿已自动保存</span></div><div class="vault-tools"><div>${['source','split','reading'].map((mode,i)=>`<button class="button ${mode===this.mode?'selected':''}" data-note-mode="${mode}">${['编辑','分栏','阅读'][i]}</button>`).join('')}</div><div>${btn('重命名','note-rename')}${btn('移至回收站','note-delete')}</div></div><div class="note-properties"><span>${esc(note.version||'草稿')}</span><span>${esc(note.owner||'当前编辑人')}</span><span>${esc(note.tags)}</span></div><div id="knowledge-lifecycle" class="state-strip"></div><div class="note-panes mode-${this.mode}"><div id="note-editor" ${this.mode==='reading'?'hidden':''}></div><article id="note-reading" class="markdown-prose" ${this.mode==='source'?'hidden':''}>${SenlyEditors.renderMarkdown(note.body)}</article></div><footer class="note-footer"><span id="note-count">${note.body.length} 字符</span><span>Markdown · UTF-8</span><span>广东运营中心</span></footer></section><aside class="vault-context"><h3>文档目录</h3><div id="note-outline"></div><h3>反向链接</h3><div id="note-backlinks"></div><h3>资料属性</h3><form data-studio-form id="note-properties-form"><label class="field">文件夹<input name="folder" value="${esc(note.folder)}" required></label><label class="field">标签<input name="tags" value="${esc(note.tags)}"></label><button class="button" type="submit">保存属性</button></form><div class="section-space">${link('K09','分段与索引')}${link('K10','检索测试')}</div></aside></div>`;
  },
  mount(){
    saved.currentNoteId=this.selected;persist();
    const note=this.note(),properties=VAULT_PROPERTIES[note.id]||{};if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.mountEditor(note);
    document.querySelector('.note-properties').innerHTML=[['资料版本',note.version||properties.version||'草稿'],['作者',note.owner||properties.owner||'当前编辑人'],['更新',note.updated||properties.updated||'当前编辑会话'],['范围',note.scope||properties.scope||'当前知识空间']].map(([label,value])=>`<span>${label} ${esc(value)}</span>`).join('')+`<span>${esc(note.tags)}</span>`;
    const tree=document.querySelector('.vault-tree'),count=tree.querySelectorAll('[data-note-id]').length;
    tree.insertAdjacentHTML('beforebegin',`<div class="vault-summary"><span>${this.search?'匹配 '+count+' / ':''}${this.state().notes.length} 份资料</span><span>${new Set(this.state().notes.map(item=>item.folder)).size} 个文件夹</span></div>`);
    tree.querySelectorAll('details').forEach(folder=>folder.querySelector('summary').insertAdjacentHTML('beforeend',`<small>${folder.querySelectorAll('[data-note-id]').length}</small>`));
    if(!count)tree.innerHTML='<p class="vault-empty">没有匹配资料，请调整关键词。</p>';
    this.editor=SenlyEditors.code(document.querySelector('#note-editor'),this.note().body,'markdown',value=>{if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.updateDraft(this.selected,{body:value});else{this.note().body=value;persist();}document.querySelector('#note-reading').innerHTML=SenlyEditors.renderMarkdown(value);document.querySelector('#note-count').textContent=value.length+' 字符';document.querySelector('#note-status').textContent='草稿已自动保存';if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.mountEditor(this.note());this.updateContext();});
    this.updateContext();
  },
  updateContext(){
    const tokens=SenlyEditors.markdownTokens(this.note().body),headings=[];
    tokens.forEach((token,i)=>{if(token.type==='heading_open')headings.push({level:token.tag,text:tokens[i+1].content});});
    document.querySelector('#note-outline').innerHTML=headings.map((item,i)=>`<button data-note-heading="${i}" class="outline-${item.level}">${esc(item.text)}</button>`).join('');
    const backlinks=this.state().notes.filter(item=>item.id!==this.selected&&[...new DOMParser().parseFromString(SenlyEditors.renderMarkdown(item.body),'text/html').querySelectorAll('.note-link')].some(link=>link.textContent===this.note().title));
    document.querySelector('#note-backlinks').innerHTML=backlinks.length?backlinks.map(item=>`<button data-note-id="${item.id}">${icon('file-text')}${esc(item.title)}</button>`).join(''):'<p class="caption">暂无引用此文档的资料</p>';
  },
  select(id){if(!this.state().notes.some(note=>note.id===id))throw new Error('文件不存在');this.selected=id;saved.currentNoteId=id;persist();render();},
  action(action){
    const state=this.state(),note=this.note();
    if(action==='note-save'){if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.saveCheckpoint(note.id);else{state.versions[note.id]??=[];state.versions[note.id].unshift({...structuredClone(note),savedAt:new Date().toLocaleString('zh-CN')});persist();}toast('草稿版本已保存；审核发布后进入检索');}
    if(action==='note-export')SenlyStudio.download(note.title+'.md',note.body,'text/markdown');
    if(action==='note-history'){const versions=state.versions[note.id]||[];modal('版本记录',versions.length?versions.map((version,i)=>`<div class="studio-row"><span>${esc(version.savedAt)}</span><span>${version.body.length} 字符</span><button class="button" data-note-restore="${i}">恢复为编辑草稿</button></div>`).join(''):'<p>编辑草稿自动保存。保存草稿版本可建立恢复点，审核与发布记录见知识版本页面。</p>');}
    if(action==='note-new'||action==='note-rename')modal(action==='note-new'?'新建 Markdown 文件':'重命名文件',`<form data-studio-form id="note-title-form" data-operation="${action}"><label class="field">文件名称<input name="title" required value="${action==='note-rename'?esc(note.title):''}"></label><button type="submit" class="button primary">保存名称</button></form>`);
    if(action==='note-delete')modal('移至回收站',`<p>${esc(note.title)} 将保留在回收站。</p>${state.notes.length>1?btn('确认移动','note-delete-confirm',true):'<p>知识空间至少需要保留一份资料。</p>'}`);
    if(action==='note-delete-confirm'){if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.withdraw(note.id,'移至回收站');state.trash.push(state.notes.splice(state.notes.findIndex(n=>n.id===note.id),1)[0]);this.selected=state.notes[0].id;persist();dialog.close();render();}
    if(action==='note-trash')modal('回收站',state.trash.length?state.trash.map((item,i)=>`<div class="studio-row">${esc(item.title)}<button class="button" data-note-untrash="${i}">恢复文件</button></div>`).join(''):'<p>回收站为空</p>');
    if(action==='note-graph'){
      modal('知识关系图','<div id="note-graph" class="knowledge-graph"></div>');
      const nodes=state.notes.map((n,i)=>({id:n.id,type:'rect',x:110+(i%3)*200,y:70+Math.floor(i/3)*130,text:n.title}));
      const edges=state.notes.flatMap(n=>state.notes.filter(target=>n.id!==target.id&&n.body.includes('[['+target.title+']]')).map(target=>({id:n.id+'-'+target.id,type:'polyline',sourceNodeId:n.id,targetNodeId:target.id})));
      this.graph=SenlyEditors.diagram(document.querySelector('#note-graph'),{nodes,edges},node=>{dialog.close();this.select(node.id);},()=>{});this.graph.graph.fitView(30,30);
    }
  },
  dispose(){if(this.editor){this.editor.destroy();this.editor=null;}if(this.graph){this.graph.destroy();this.graph=null;}}
};
document.addEventListener('click',event=>{
  const target=event.target.closest('button,a');if(!target)return;
  if(target.dataset.noteId)KnowledgeStudio.select(target.dataset.noteId);
  if(target.dataset.noteMode){KnowledgeStudio.mode=target.dataset.noteMode;render();}
  if(target.dataset.action?.startsWith('note-'))KnowledgeStudio.action(target.dataset.action);
  if(target.matches('.note-link')){event.preventDefault();const note=KnowledgeStudio.state().notes.find(n=>n.title===target.textContent);if(note)KnowledgeStudio.select(note.id);else toast('知识空间尚未建立该资料');}
  if(target.dataset.noteHeading!==undefined){const heading=document.querySelectorAll('#note-reading h1,#note-reading h2,#note-reading h3')[Number(target.dataset.noteHeading)];if(heading)heading.scrollIntoView({block:'center'});}
  if(target.dataset.noteRestore!==undefined){const version=KnowledgeStudio.state().versions[KnowledgeStudio.selected][Number(target.dataset.noteRestore)];if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.updateDraft(KnowledgeStudio.selected,{body:version.body,title:version.title,folder:version.folder,tags:version.tags});else Object.assign(KnowledgeStudio.note(),version);persist();dialog.close();render();}
  if(target.dataset.noteUntrash!==undefined){KnowledgeStudio.state().notes.push(KnowledgeStudio.state().trash.splice(Number(target.dataset.noteUntrash),1)[0]);persist();dialog.close();render();}
});
document.addEventListener('input',event=>{if(event.target.id==='vault-search'){KnowledgeStudio.search=event.target.value;const position=event.target.selectionStart;render();const input=document.querySelector('#vault-search');input.focus();input.setSelectionRange(position,position);}});
document.addEventListener('change',async event=>{if(event.target.id==='note-import'&&event.target.files.length){const file=event.target.files[0],body=await file.text(),id='note-'+Date.now();KnowledgeStudio.state().notes.push({id,title:file.name.replace(/\.(md|txt)$/i,''),folder:'导入资料',tags:'待审核',body});KnowledgeStudio.selected=id;persist();render();}});
document.addEventListener('submit',event=>{
  const form=event.target;if(form.id==='note-properties-form'){event.preventDefault();const fields=Object.fromEntries(new FormData(form));if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.updateDraft(KnowledgeStudio.selected,fields);else Object.assign(KnowledgeStudio.note(),fields);persist();render();}
  if(form.id==='note-title-form'){event.preventDefault();const title=new FormData(form).get('title').trim();if(!title)throw new Error('文件名称不能为空');if(form.dataset.operation==='note-new'){const id='note-'+Date.now();KnowledgeStudio.state().notes.push({id,title,folder:'运营手册',tags:'草稿',body:'# '+title+'\n'});KnowledgeStudio.selected=id;}else if(typeof SenlyKnowledgeV2!=='undefined')SenlyKnowledgeV2.updateDraft(KnowledgeStudio.selected,{title});else KnowledgeStudio.note().title=title;persist();dialog.close();render();}
});
