'use strict';

// Browser interaction contract. All desktop effects in this package are local previews.
// A native client must supply device identity, input leases and service receipts.
const SenlyDesktopContract = {
  now() { return Date.now(); },
  clone(value) { return JSON.parse(JSON.stringify(value)); },
  createGrant(context, id, now, ttl = 30 * 60 * 1000) {
    return {
      id, taskId: context.taskId, windowId: context.windowId,
      employeeId: context.employeeId, deviceId: context.deviceId,
      osSessionId: context.osSessionId, mode: context.mode || 'guide',
      purpose: context.purpose, scopeKey:context.scopeKey || '', status: 'active', revision: 1,
      issuedAt: now, expiresAt: now + ttl, revokedAt: null,
      source: context.source || 'explicit', isDemo: true
    };
  },
  status(grant, context, now) {
    if (!grant) return 'pending';
    if (['revoked', 'completed'].includes(grant.status)) return grant.status;
    if (now >= grant.expiresAt || grant.status === 'expired') return 'expired';
    const keys = ['taskId', 'windowId', 'employeeId', 'deviceId', 'osSessionId', 'mode', 'purpose', 'scopeKey'];
    if (keys.some(key => String(grant[key] || '') !== String(context[key] || ''))) return 'scope_changed';
    return grant.status;
  },
  transition(grant, action, context, now) {
    if (!grant) return {ok: false, message: '请先确认当前窗口和使用范围。'};
    const status = this.status(grant, context, now), next = {...grant};
    if (action === 'revoke') {
      next.status = 'revoked'; next.revokedAt = now; next.revision++;
      return {ok: true, grant: next};
    }
    if (action === 'complete' && status === 'active') {
      next.status = 'completed'; next.revision++;
      return {ok: true, grant: next};
    }
    if (action === 'pause' && status === 'active') {
      next.status = 'paused'; next.pausedAt = now; next.revision++;
      return {ok: true, grant: next};
    }
    if (action === 'resume' && status === 'paused') {
      next.status = 'active'; next.resumedAt = now; next.revision++;
      return {ok: true, grant: next};
    }
    const messages = {
      expired: '授权已到期，请重新确认当前范围。',
      revoked: '原授权已撤销，需要创建新的授权。',
      completed: '该任务已结束，请开始新的指导任务。',
      scope_changed: '窗口、账号或任务范围已变化，请确认新范围。'
    };
    return {ok: false, message: messages[status] || '当前状态不支持此操作。'};
  },
  acquireLease(existing, grant, context, now) {
    if (this.status(grant, context, now) !== 'active' || grant.mode !== 'action') {
      return {ok: false, message: '自动动作需要有效的独立执行授权。'};
    }
    if (existing && existing.status === 'active' && existing.expiresAt > now) {
      return {ok: false, message: '已有输入执行者占用当前设备，请先停止或交接。'};
    }
    return {ok: true, lease: {
      id: 'LEASE-' + grant.id, taskId: grant.taskId, grantId: grant.id,
      deviceId: grant.deviceId, osSessionId: grant.osSessionId,
      holder: 'HeySenly 本地预演', status: 'active',
      expiresAt: Math.min(grant.expiresAt, now + 10 * 60 * 1000)
    }};
  },
  actionSignature(context) {
    return JSON.stringify(['caseId', 'requestId', 'revision', 'product', 'store', 'unit', 'quantity', 'amount', 'approvalId', 'approvalRevision', 'approvalValid']
      .map(key => [key, context[key] ?? null]));
  },
  validateVoice(fields) {
    const errors = [];
    if (fields.quantity !== undefined && (!Number.isFinite(Number(fields.quantity)) || Number(fields.quantity) <= 0)) errors.push('数量必须大于 0');
    if (fields.amount !== undefined && (!Number.isFinite(Number(fields.amount)) || Number(fields.amount) < 0)) errors.push('金额必须为有效的非负数');
    for (const key of ['product', 'store', 'recipient']) {
      if (fields[key] !== undefined && !String(fields[key]).trim()) errors.push({product:'商品', store:'门店', recipient:'接收对象'}[key] + '不能为空');
    }
    return {ok: errors.length === 0, errors};
  },
  voiceOptions(mode) {
    return {lang: 'zh-CN', continuous: mode === 'conversation', interimResults: true, maxDurationMs: mode === 'conversation' ? 120000 : 30000};
  },
  usageRecord(session, end, reason) {
    return {
      id: session.id, taskId: session.taskId, employeeId: session.employeeId,
      mode: session.mode, engine: 'browser-speech', startedAt: session.startedAt,
      localDurationMs: Math.max(0, end - session.startedAt), durationUnit: 'ms',
      providerUsage: null, providerUnit: null, providerCost: null,
      meteringStatus: '等待服务计量回执', processingRegion: '浏览器服务未返回',
      endReason: reason
    };
  }
};

const SenlyDesktopV2 = {
  timer: null,
  labels: {active:'指导中', paused:'已暂停', revoked:'已撤销', expired:'已到期', pending:'等待授权', scope_changed:'范围已变化', completed:'已完成'},
  owned: ['Y03','Y04','Y05','Y06','Y07','Y08','Y09','Y10','Y11','Y12','Y13','Y20','Y21','Z08'],
  state() {
    saved.desktopV2 ??= {
      schema: 2, sequence: 0, seededDemoGrant: false, labs: {}, grants: {}, events: [],
      task: {id:'DESKTOP-DEMO-0001', title:'门店工作指导', employeeId:'EMP-DEMO-LXQ', employee:'李晓晴'},
      device: {id:'DEVICE-DEMO-0248', label:'当前示例设备', osSessionId:'OS-SESSION-DEMO-01', online:true, locked:false, nativeConnected:false},
      selectedScenario:'Y17', mode:'guide', purpose:'核对补货参数并保存申请草稿',
      voice: {mode:'dictation', autoRead:false, sessions:[], draft:null},
      inputLease:null, action:null, revocationQueue:[], certification:{}
    };
    const s = saved.desktopV2;
    const actor = typeof SenlyBusinessV2 !== 'undefined' && typeof SenlyBusinessV2.actor === 'function'?SenlyBusinessV2.actor():s.task.employee;
    if (actor && actor !== s.task.employee) {
      const previous = {task:SenlyDesktopContract.clone(s.task), deviceSession:s.device.osSessionId, labs:SenlyDesktopContract.clone(s.labs), changedAt:new Date().toISOString()};
      s.sessionHistory ??= []; s.sessionHistory.unshift(previous);
      s.task = {id:'DESKTOP-DEMO-' + String(++s.sequence).padStart(5,'0'), title:'门店工作指导',
        employeeId:({'李晓晴':'EMP-DEMO-LXQ','赵诚':'EMP-DEMO-ZC','陈嘉宁':'EMP-DEMO-CJN'})[actor] || 'EMP-DEMO-' + Array.from(actor).map(char=>char.codePointAt(0).toString(16)).join(''), employee:actor};
      s.device.osSessionId = 'OS-SESSION-DEMO-' + String(++s.sequence).padStart(5,'0');
      Object.values(s.grants).forEach(grant=>{
        if (!['active','paused'].includes(grant.status)) return;
        s.grants[grant.id] = SenlyDesktopContract.transition(grant,'revoke',grant,Date.now()).grant;
        s.revocationQueue.unshift({id:'REVOKE-' + String(++s.sequence).padStart(5,'0'), grantId:grant.id, reason:'演示身份与工作台已切换',
          localStatus:'本地已停止',status:s.device.online?'等待客户端回执':'待联网送达',issuedAt:new Date().toISOString()});
      });
      if (s.inputLease) s.inputLease.status = 'released';
      if (s.action) {
        if (['running','authorized'].includes(s.action.status)) s.action.status = 'stopped';
        s.actionHistory ??= []; s.actionHistory.unshift(SenlyDesktopContract.clone(s.action)); s.action = null;
      }
      s.labs = {}; s.seededDemoGrant = true;
      s.voice.draft = null; s.voice.latestTranscript = '';
      if (saved.continuous) saved.continuous = {active:false,completed:[]};
      if (typeof WorkspaceRefinement !== 'undefined' && WorkspaceRefinement.panel) {
        WorkspaceRefinement.closeAudio('演示身份已切换，语音与本地输入已停止');
        WorkspaceRefinement.markDraftChanged();
        const transcript = WorkspaceRefinement.panel.querySelector('#hey-transcript'); if (transcript) transcript.value = '';
        const response = WorkspaceRefinement.panel.querySelector('#hey-response'); if (response) response.textContent = '演示身份已切换。请重新确认本人会话、工作窗口与使用范围。';
        const actions = WorkspaceRefinement.panel.querySelector('#hey-goal-actions'); if (actions) actions.innerHTML = '';
      }
      s.events.unshift({id:'EVENT-' + String(++s.sequence).padStart(5,'0'),type:'device.demo_identity_changed',time:new Date().toISOString(),
        taskId:s.task.id,from:previous.task.employee,to:actor,priorTaskId:previous.task.id});
      persist();
    }
    return s;
  },
  id(prefix) { const s = this.state(); s.sequence++; return prefix + '-' + String(s.sequence).padStart(5, '0'); },
  event(type, fields = {}) {
    const s = this.state();
    s.events.unshift({id:this.id('EVENT'), type, time:new Date().toISOString(), taskId:s.task.id, ...fields});
    if (s.events.length > 100) s.events.length = 100;
    persist();
  },
  context(id, mode = 'guide') {
    const s = this.state(), scenario = DESKTOP_SCENARIOS[id] || DESKTOP_SCENARIOS[s.selectedScenario];
    const scope = s.labs[id]?.scope || (id === s.selectedScenario?{type:s.scope, selection:s.selection, purpose:s.purpose}:{});
    return {taskId:s.task.id, employeeId:s.task.employeeId, deviceId:s.device.id, osSessionId:s.device.osSessionId,
      windowId:'demo-window-' + (id || s.selectedScenario), mode, purpose:scope.purpose || scenario?.purpose || s.purpose,
      scopeKey:(scope.type || '当前窗口') + '|' + (scope.selection || '') + (id === 'Y17'?'|' + SenlyDesktopContract.actionSignature(this.businessContext()):'')};
  },
  activateScenario(id) {
    const s = this.state();
    if (s.selectedScenario !== id) {
      s.selectedScenario = id; s.purpose = s.labs[id]?.scope?.purpose || DESKTOP_SCENARIOS[id].purpose;
      s.scope = s.labs[id]?.scope?.type || '当前窗口'; s.selection = s.labs[id]?.scope?.selection || '';
      persist();
    }
    return this.labState(id);
  },
  grantFor(id) { const lab = this.state().labs[id]; return lab ? this.state().grants[lab.grantId] : null; },
  labState(id) {
    const s = this.state();
    if (!DESKTOP_SCENARIOS[id]) id = s.selectedScenario;
    if (!s.labs[id]) {
      const lab = {step:0, confirmed:[], done:false, stopped:false, paused:false, values:{}, grantId:null};
      s.labs[id] = lab;
      // Preserve the original first-window test experience. This grant is scoped to a
      // simulated window only; additional windows always require a separate choice.
      if (!s.seededDemoGrant && !Object.keys(s.grants).length && !s.device.locked && typeof active !== 'undefined' && active.layout === 'desktop-test') {
        const grant = SenlyDesktopContract.createGrant({...this.context(id), source:'first-window-demo'}, this.id('GRANT-DEMO'), Date.now());
        s.grants[grant.id] = grant; lab.grantId = grant.id; s.seededDemoGrant = true;
      }
      persist();
    }
    const lab = s.labs[id], grant = this.grantFor(id);
    if (id === 'Y17') {
      const business = this.businessContext(), signature = SenlyDesktopContract.actionSignature(business);
      if (lab.businessSignature && lab.businessSignature !== signature) {
        lab.history ??= [];
        lab.history.unshift({grantId:lab.grantId, step:lab.step, confirmed:[...lab.confirmed], done:lab.done, source:lab.businessSnapshot});
        lab.step = 0; lab.confirmed = []; lab.done = false; lab.values = {};
      }
      lab.businessSignature = signature; lab.businessSnapshot = SenlyDesktopContract.clone(business);
    }
    let status = SenlyDesktopContract.status(grant, this.context(id), Date.now());
    if (s.device.locked && !['revoked','completed'].includes(status)) status = 'revoked';
    if (grant && status === 'expired' && grant.status !== 'expired') { grant.status = 'expired'; persist(); }
    lab.authStatus = status; lab.authorized = status === 'active'; lab.paused = status === 'paused';
    lab.stopped = ['revoked','expired','scope_changed'].includes(status);
    SenlyFeatures.lab = s.labs;
    return lab;
  },
  authorize(id, source = 'explicit') {
    const s = this.state();
    if (s.device.locked) return {ok:false, message:'设备会话已锁定，请先确认本人身份。'};
    if (!s.device.online) return {ok:false, message:'设备离线，请先恢复本人设备会话。'};
    const lab = this.labState(id), prior = this.grantFor(id);
    if (prior && !['revoked','completed'].includes(prior.status)) {
      s.grants[prior.id] = SenlyDesktopContract.transition(prior, 'revoke', this.context(id), Date.now()).grant;
    }
    const grant = SenlyDesktopContract.createGrant({...this.context(id), source}, this.id('GRANT-DEMO'), Date.now());
    s.grants[grant.id] = grant; lab.grantId = grant.id; lab.done = false; lab.stopped = false; s.seededDemoGrant = true;
    this.event('context.authorized', {grantId:grant.id, windowId:grant.windowId});
    this.labState(id);
    return {ok:true, grant};
  },
  transition(id, action) {
    const s = this.state(), lab = this.labState(id), grant = this.grantFor(id);
    const result = SenlyDesktopContract.transition(grant, action, this.context(id), Date.now());
    if (!result.ok) return result;
    s.grants[grant.id] = result.grant;
    if (action === 'revoke') {
      if (s.inputLease?.status === 'active') s.inputLease.status = 'released';
      this.queueRevocation(grant.id, '员工停止指导');
    }
    if (action === 'complete') lab.done = true;
    this.event('context.' + action, {grantId:grant.id});
    this.labState(id);
    return result;
  },
  queueRevocation(grantId, reason) {
    const s = this.state();
    if (!s.revocationQueue.some(item => item.grantId === grantId && item.status !== '模拟确认')) {
      s.revocationQueue.unshift({id:this.id('REVOKE'), grantId, reason, localStatus:'本地已停止', status:s.device.online?'等待客户端回执':'待联网送达', issuedAt:new Date().toISOString()});
    }
  },
  stopAll(reason = '员工停止全部指导') {
    const s = this.state();
    Object.values(s.grants).forEach(grant => {
      if (['active','paused'].includes(grant.status)) {
        s.grants[grant.id] = SenlyDesktopContract.transition(grant, 'revoke', grant, Date.now()).grant;
        this.queueRevocation(grant.id, reason);
      }
    });
    if (s.inputLease) s.inputLease.status = 'released';
    if (s.action && ['running','authorized'].includes(s.action.status)) {
      s.action.status = 'stopped'; s.action.businessStatus = s.action.dispatched?'待核查（示例）':'未提交';
    }
    if (saved.continuous) saved.continuous.active = false;
    if (typeof WorkspaceRefinement !== 'undefined') WorkspaceRefinement.closeAudio(reason);
    this.event('device.local_stop', {reason, cloudStatus:s.device.online?'等待回执':'待联网送达'});
  },
  pauseAll(reason) {
    const s = this.state();
    Object.values(s.grants).forEach(grant => {
      if (grant.status === 'active' && grant.mode === 'guide') {
        const result = SenlyDesktopContract.transition(grant, 'pause', grant, Date.now());
        if (result.ok) s.grants[grant.id] = result.grant;
        else if (Date.now() >= grant.expiresAt) grant.status = 'expired';
      }
    });
    if (s.inputLease?.status === 'active') { s.inputLease.status = 'released'; this.stopAll(reason); }
    persist();
  },
  resetLab(id) {
    const s = this.state();
    const grant = this.grantFor(id);
    if (grant && ['active','paused'].includes(grant.status)) this.transition(id, 'revoke');
    s.labs[id] = {step:0, confirmed:[], done:false, stopped:false, paused:false, values:{}, grantId:null};
    this.event('guide.restarted', {windowId:'demo-window-' + id});
  },
  next(id) {
    const lab = this.labState(id), scenario = DESKTOP_SCENARIOS[id];
    if (!lab.authorized || lab.done) return {ok:false, message:'当前授权无效，请先处理授权状态。'};
    if (!lab.confirmed.includes(lab.step)) lab.confirmed.push(lab.step);
    if (lab.step === scenario.steps.length - 1) {
      this.transition(id, 'complete');
      saved.continuous ??= {active:false, completed:[]};
      if (!saved.continuous.completed.includes(id)) saved.continuous.completed.push(id);
      if (saved.continuous.completed.length === Object.keys(DESKTOP_SCENARIOS).length) saved.continuous.active = false;
    } else lab.step++;
    this.event('guide.step_confirmed', {windowId:'demo-window-' + id, step:lab.step, confirmed:[...lab.confirmed]});
    return {ok:true};
  },
  button(label, action, primary = false, extra = '') {
    return '<button type="button" class="button' + (primary?' primary':'') + '" data-desktop-action="' + action + '" ' + extra + '>' + esc(label) + '</button>';
  },
  scopeSummary(id) {
    const lab = this.labState(id), grant = this.grantFor(id), scenario = DESKTOP_SCENARIOS[id];
    return '<details class="desktop-scope-details"><summary>当前范围与授权</summary>' +
      facts({窗口:scenario.title, 用途:scenario.purpose, 模式:'仅看屏指导，不取得输入控制', 内容:'本次授权的窗口或选区',
        授权:grant?.id || '尚未授权', 状态:this.labels[lab.authStatus],
        到期:grant?new Date(grant.expiresAt).toLocaleTimeString('zh-CN', {hour12:false}):'—',
        结束条件:'任务完成、停止、锁屏或到期'}) + '</details>';
  },
  labCard(id) {
    const scenario = this.scenario(id), state = this.labState(id), step = scenario.steps[state.step];
    if (state.done) return '<h3>工作记录已保存</h3><p>已确认 ' + state.confirmed.length + ' 个步骤，窗口指导已结束。</p>' + link('Y21','查看工作进度','button primary');
    if (state.authStatus === 'paused') return '<h3>指导已暂停</h3><p>当前窗口与原授权仍有效，已确认的步骤保留。</p>' + this.button('继续指导','resume',true,'data-scenario="' + id + '"');
    if (!state.authorized) {
      const title = {pending:'确认当前窗口', revoked:'授权已撤销', expired:'授权已到期', scope_changed:'确认新的指导范围'}[state.authStatus] || '选择指导范围';
      return '<h3>' + title + '</h3><p>' + esc(scenario.app) + ' · ' + esc(scenario.purpose) + '</p>' +
        '<p>已确认的步骤保留。确认后创建新授权，仅用于本次任务的当前窗口。</p>' +
        '<label><input id="lab-consent" type="checkbox"> 我确认以上窗口、用途和范围</label>' +
        this.button('确认范围并开始','authorize',true,'data-scenario="' + id + '"');
    }
    return '<span class="caption">步骤 ' + (state.step + 1) + ' / ' + scenario.steps.length + '</span><h3>' + esc(step[0]) + '</h3><p>' + esc(step[1]) + '</p>' +
      this.button('定位当前步骤','locate',false,'data-scenario="' + id + '"') + this.button('我已完成，继续','next',true,'data-scenario="' + id + '"');
  },
  render(id) {
    if (DESKTOP_SCENARIOS[id] && this.state().device.locked) return this.devicePage('Y12');
    if (!this.owned.includes(id)) return null;
    if (id.startsWith('Y') && !['Y12','Y13'].includes(id) && this.state().device.locked) return this.devicePage('Y12');
    if (id === 'Z08') return this.compatibilityPage();
    if (id === 'Y20' || id === 'Y07') return this.voicePage(id);
    if (id === 'Y21') return this.continuousPage();
    if (['Y08','Y09','Y10','Y11'].includes(id)) return this.actionPage(id);
    if (id === 'Y12' || id === 'Y13') return this.devicePage(id);
    return this.contextPage(id);
  },
  mount(id) {
    if (this.timer) clearTimeout(this.timer);
    const s = this.state(), deadlines = [];
    const scenario = DESKTOP_SCENARIOS[id]?id:['Y03','Y04','Y05','Y06'].includes(id)?s.selectedScenario:null;
    const grant = scenario?this.grantFor(scenario):null;
    if (grant && ['active','paused'].includes(grant.status) && grant.expiresAt > Date.now()) deadlines.push(grant.expiresAt);
    if (id === 'Y10' && s.inputLease?.status === 'active' && s.inputLease.expiresAt > Date.now()) deadlines.push(s.inputLease.expiresAt);
    if (!deadlines.length || s.device.locked) return;
    const expiry = Math.min(...deadlines);
    this.timer = setTimeout(() => {
      if (active.screen_id !== id) return;
      if (id === 'Y10') this.stopAll('执行租约已到期');
      else if (typeof WorkspaceRefinement !== 'undefined') WorkspaceRefinement.closeAudio('当前窗口授权已到期');
      render();
    }, Math.min(expiry - Date.now() + 20, 2147483647));
  }
};

Object.assign(SenlyDesktopV2, {
  scenario(id) {
    const base = DESKTOP_SCENARIOS[id];
    if (id !== 'Y17') return base;
    const c = this.businessContext();
    return {...base, steps:[
      ['核对接收门店','确认门店为 ' + (c.store || '当前选择门店') + '，检查当前业务账号。','erp-store'],
      ['核对商品与数量','核对 ' + (c.product || '当前商品') + '、' + (c.quantity ?? '待确认') + ' ' + (c.unit || '') + ' 与参数版本 r' + c.revision + '。','erp-items'],
      ['检查审批依据',c.approvalValid?'核对 ' + c.approvalId + ' 覆盖当前参数版本，确认原业务审批依据。':'当前参数尚无有效审批。可保存草稿，提交前需完成业务复核。','erp-approval'],
      ['保存申请草稿','保存待人工复核的申请草稿，本场景不提交真实单据。','erp-save']
    ]};
  },
  updateDemoInput(node, state) {
    if (active.screen_id !== 'Y17') return;
    const c = this.businessContext(), amount = document.querySelector('#erp-draft-amount'), approval = document.querySelector('#erp-approval-status');
    const quantity = Number(state.values?.['ERP 补货数量'] ?? c.quantity), store = state.values?.['ERP 接收门店'] || c.store;
    const changed = quantity !== Number(c.quantity) || store !== c.store;
    if (amount) amount.textContent = changed?'待核对':c.amount == null?'待核对':'¥' + Number(c.amount).toFixed(2);
    if (approval) approval.textContent = changed?'窗口草稿参数已变化，需重新复核':c.approvalValid?'当前参数审批有效':'待业务复核';
    if (changed) {
      const target = document.querySelector('#erp-approval');
      if (target) target.dataset.parametersChanged = 'true';
    }
  },
  contextPage(id) {
    const s = this.state(), scenarioId = s.selectedScenario, scenario = DESKTOP_SCENARIOS[scenarioId];
    const lab = this.labState(scenarioId), grant = this.grantFor(scenarioId);
    const selection = id === 'Y03' || id === 'Y06';
    const options = Object.entries(DESKTOP_SCENARIOS).map(([key, item]) => '<option value="' + key + '"' + (key === scenarioId?' selected':'') + '>' + esc(item.app) + ' · ' + esc(item.title) + '</option>').join('');
    let body;
    if (selection) {
      body = '<form id="desktop-context-form" data-studio-form><label class="field">指导窗口<select name="scenario">' + options + '</select></label>' +
        '<label class="field section-space">本次用途<textarea name="purpose" rows="3" required>' + esc(s.purpose || scenario.purpose) + '</textarea></label>' +
        '<label class="field section-space">内容范围<select name="scope"><option>当前窗口</option><option' + (s.scope === '当前选区'?' selected':'') + '>当前选区</option></select></label>' +
        '<label class="field section-space">补充说明<textarea name="selection" rows="2" placeholder="选择选区时，说明本次需要查看的内容">' + esc(s.selection || '') + '</textarea></label>' +
        '<div class="desktop-inline-note">' + (id === 'Y06'?'新增范围会停用旧窗口标注。确认新范围后继续保留的工作进度。':'选择范围后先预览，再确认授权。同一窗口内的连续步骤沿用有效授权。') + '</div>' +
        '<div class="form-actions"><button type="submit" class="button primary">预览当前范围</button>' + link('Y20','语音与目标确认') + '</div></form>';
    } else if (id === 'Y04') {
      body = facts({窗口:scenario.title, 内容范围:s.scope || '当前窗口', 用途:s.purpose || scenario.purpose, 使用模式:'屏幕指导',
        范围边界:'只使用本次确认的窗口或选区',
        有效时间:'本次任务，最长 30 分钟', 结束方式:'任务完成、停止、锁屏或到期'}) +
        '<form id="desktop-grant-form" data-studio-form class="section-space"><label class="review-checks"><input name="scopeConfirmed" type="checkbox" required> 我已核对窗口、用途和范围</label>' +
        '<div class="form-actions">' + link('Y03','返回修改') + '<button type="submit" class="button primary">确认授权并开始指导</button></div></form>';
    } else {
      body = '<div class="state-strip">' + pill(this.labels[lab.authStatus]) + '<span>' + esc(scenario.app) + '</span><span>步骤 ' + (lab.step + 1) + ' / ' + scenario.steps.length + '</span></div>' +
        '<div class="guide-card">' + this.labCard(scenarioId) + '</div>' +
        '<div class="actions">' + link(scenarioId,'打开当前指导窗口','button primary') + link('Y06','确认新增范围') + link('Y07','口述内容确认') + '</div>' +
        '<div class="form-actions">' + this.button('暂停指导','pause',false,'data-scenario="' + scenarioId + '"') + this.button('停止并撤销授权','revoke',false,'data-scenario="' + scenarioId + '"') + '</div>';
    }
    return head(id === 'Y06'?'确认新增窗口范围':active.name, link('Y01','返回 HeySenly')) + sections() +
      '<div class="configuration desktop-contract-layout"><section>' + panel(selection?'选择工作范围':id === 'Y04'?'确认本次授权':'当前任务', body) + '</section><aside>' +
      panel('工作上下文', facts({任务:s.task.id, 员工:s.task.employee, 设备:s.device.id, 会话:s.device.locked?'已锁定':'本人会话', 当前授权:grant?.id || '未授权', 授权状态:this.labels[lab.authStatus]})) +
      panel('工作方式', '<p>屏幕指导只给出当前目标、定位和步骤。口述录入先核对文字与关键字段，自动动作另行核对业务审批与执行范围。</p>' + link('Z08','查看能力认证','text-button')) + '</aside></div>';
  },
  businessContext() {
    if (typeof SenlyBusinessV2 !== 'undefined' && typeof SenlyBusinessV2.desktopContext === 'function') {
      const context = SenlyBusinessV2.desktopContext();
      if (context) return context;
    }
    return {caseId:'DEMO-REPLENISHMENT', requestId:null, revision:1, product:'维生素C片', store:'广州天河体育西店', unit:'盒', quantity:56, amount:672, approvalId:null, approvalRevision:null, approvalValid:false};
  },
  plan() {
    const s = this.state(), context = this.businessContext(), signature = SenlyDesktopContract.actionSignature(context);
    if (!s.action) {
      s.action = {id:this.id('ACTION-DEMO'), revision:1, context:SenlyDesktopContract.clone(context), signature,
        status:'prepared', step:0, dispatched:false, businessStatus:'未提交', grantId:null, receipt:null};
      persist();
    } else if (s.action.signature !== signature) {
      const previous = s.action;
      if (previous.grantId && s.grants[previous.grantId]?.status === 'active') {
        s.grants[previous.grantId] = SenlyDesktopContract.transition(s.grants[previous.grantId], 'revoke', s.grants[previous.grantId], Date.now()).grant;
        this.queueRevocation(previous.grantId, '动作参数或业务对象已变化');
      }
      if (s.inputLease) s.inputLease.status = 'released';
      if (['running','authorized'].includes(previous.status)) previous.status = 'stopped';
      s.actionHistory ??= []; s.actionHistory.unshift(SenlyDesktopContract.clone(previous));
      s.action = {id:this.id('ACTION-DEMO'), previousPlanId:previous.id, revision:previous.context.caseId === context.caseId?previous.revision+1:1,
        context:SenlyDesktopContract.clone(context), signature, status:'prepared', sourceRevisionChanged:true,
        step:0, dispatched:false, businessStatus:'未提交', grantId:null, receipt:null};
      persist();
    }
    return s.action;
  },
  planFields(plan) {
    const c = plan.context;
    return {计划:plan.id, 业务对象:c.caseId || '未选择', 申请:c.requestId || '尚未生成', 参数版本:'r' + c.revision,
      商品:c.product || '未选择', 门店:c.store || '未选择', 数量:(c.quantity ?? '—') + ' ' + (c.unit || ''), 金额:c.amount == null?'待核对':'¥' + Number(c.amount).toFixed(2),
      审批:c.approvalId || '未审批', 审批参数版本:c.approvalRevision == null?'—':'r' + c.approvalRevision, 审批状态:c.approvalValid?'当前参数有效':'当前参数尚未取得有效审批'};
  },
  actionPage(id) {
    const s = this.state(), plan = this.plan(), c = plan.context;
    const status = {prepared:'待核对', authorized:'已授权', running:'逐步确认中', stopped:'已停止', completed:'步骤已确认', stale:'参数已变化'}[plan.status];
    const businessStatus = {'待核查（示例）':'待核查','示例已接收':'核查记录已保存，业务结果待回执'}[plan.businessStatus] || plan.businessStatus;
    const header = head(active.name, link('Y01','返回 HeySenly')) + sections();
    const strip = '<div class="state-strip">' + pill(status) + '<span>' + esc(plan.id) + '</span><span>业务状态：' + esc(businessStatus) + '</span></div>';
    let body = '';
    if (id === 'Y08') {
      body = panel('核对动作与业务依据', (plan.sourceRevisionChanged?'<div class="desktop-inline-note">业务对象或参数已变化，已生成新的待核对计划。历史计划保留，旧执行授权不再沿用。</div>':'') + facts(this.planFields(plan)) +
        '<ol class="desktop-action-steps"><li>核对当前业务对象与参数版本</li><li>核对原业务审批与目标账号</li><li>申请唯一输入控制并逐步执行</li><li>核查原请求结果，保留停止和接管记录</li></ol>' +
        '<div class="form-actions">' + (plan.status === 'stale'?this.button('读取最新参数，重新核对','refresh-plan',true):link('Y09','核对执行授权','button primary')) + link('I04','查看业务申请') + '</div>');
    } else if (id === 'Y09') {
      const eligible = c.approvalValid && c.requestId && plan.status !== 'stale' && !s.device.locked && s.device.online;
      body = panel('本次执行范围', facts({...this.planFields(plan), 目标账号:s.task.employee, 有效时间:'本次动作，最长 10 分钟',
        输入控制:s.inputLease?.status === 'active'?'已被占用':'未占用', 停止方式:'本地停止按钮；不等待模型返回'}) +
        '<form id="desktop-action-grant-form" data-studio-form class="section-space">' +
        '<label class="review-checks"><input type="checkbox" name="object" required> 当前商品、门店、数量、金额及版本已核对</label>' +
        '<label class="review-checks"><input type="checkbox" name="approval" required> 原业务审批覆盖当前参数，目标账号与窗口一致</label>' +
        '<label class="review-checks"><input type="checkbox" name="preview" required> 我确认本次执行范围，并逐步核对操作</label>' +
        (!eligible?'<div class="desktop-inline-note">当前条件未满足：请先完成有效的业务审批、核对最新参数并确认本人会话。</div>':'') +
        '<div class="form-actions">' + link('I05','查看业务审批') + '<button type="submit" class="button primary"' + (eligible?'':' disabled') + '>确认范围并开始</button></div></form>');
    } else if (id === 'Y10') {
      const lease = s.inputLease, hasLease = lease?.status === 'active' && lease.expiresAt > Date.now();
      if (plan.status === 'running' && !hasLease) { this.stopAll('执行租约已失效'); }
      const steps = ['核对目标账号与窗口','取得唯一输入控制','生成请求记录','等待原请求结果核查'];
      body = panel('执行与接管', '<div class="desktop-local-stop"><strong>本地停止始终可用</strong>' + this.button('立即停止后续动作','stop-action',true) + '</div>' +
        facts({当前步骤:steps[Math.min(plan.step,3)], 设备:s.device.online?'在线':'离线',
          输入控制:hasLease?lease.holder.replace(' 本地预演',''):'已释放', 租约:hasLease?lease.id:'无有效租约', 请求记录:plan.previewRequestId || '尚未生成', 业务回执:'待确认'}) +
        '<ol class="desktop-action-steps">' + steps.map((label,index)=>'<li>' + esc(label) + ' · ' + (index < plan.step?'已确认':index === plan.step?'当前':'待处理') + '</li>').join('') + '</ol>' +
        '<div class="form-actions">' + this.button('确认本步骤并继续','step-action',true, plan.status === 'running'&&hasLease?'':'disabled') + link('Y11','查看停止与结果核查') + '</div>');
    } else {
      body = panel('原请求结果核查', facts({计划:plan.id, 后续动作:plan.status === 'stopped'?'本地已停止':status, 请求记录:plan.previewRequestId || '尚未生成', 业务结果:businessStatus,
        核查键:plan.previewRequestId || '尚无请求', 核查记录:plan.receipt?.id || '尚未生成', 原系统回执:'待确认', 处理方式:'按原请求键查询，避免重复提交'}) +
        '<div class="form-actions">' + this.button('核查原请求结果','query-action',true,plan.dispatched?'':'disabled') + link('Y08','查看动作计划') + '</div>' +
        (plan.receipt?'<div class="desktop-inline-note">已保存本次核查记录 ' + esc(plan.receipt.id) + '。业务结果待原系统回执确认。</div>':'') +
        '<p class="caption">停止保留已确认步骤和已发请求。结果未知时继续核查原请求，不以重发替代查询。</p>');
    }
    return header + strip + '<div class="configuration desktop-contract-layout"><section>' + body + '</section><aside>' +
      panel('设备与授权', facts({设备:s.device.id, 会话:s.device.osSessionId, 员工:s.task.employee, 本地输入:s.inputLease?.status === 'active'?'由单一执行者持有':'已释放'})) + panel('可随时处理', '<div class="actions">' + link('Y12','锁屏与换班') + link('Y13','设备与撤权') + link('Z08','能力认证') + '</div>') + '</aside></div>';
  },
  voicePage(id) {
    const s = this.state(), draft = s.voice.draft || {transcript:'', fields:{}}, fields = draft.fields || {};
    const names = {product:'药品 / 商品', store:'门店', quantity:'数量', unit:'单位', amount:'金额', recipient:'接收对象'};
    const opts = Object.entries(DESKTOP_SCENARIOS).map(([key,item])=>'<option value="' + key + '"' + (key === (draft.scenario || s.selectedScenario)?' selected':'') + '>' + esc(item.app) + '</option>').join('');
    const inputsHtml = Object.entries(names).map(([key,label])=>'<div class="voice-key-field"><label class="field">' + label +
      '<input name="' + key + '" value="' + esc(fields[key] ?? '') + '" placeholder="不涉及可留空"' + (['quantity','amount'].includes(key)?' type="number" min="' + (key === 'quantity'?'0.001':'0') + '" step="any"':'') + '></label><label class="voice-field-confirm"><input type="checkbox" name="confirmed-' + key + '"> 已核对</label></div>').join('');
    return head(id === 'Y07'?'口述内容与录入目标确认':'语音与工作目标', link('Y01','返回 HeySenly')) + sections() +
      '<div class="configuration desktop-contract-layout"><section>' + panel('编辑转写与关键字段',
        '<form id="desktop-voice-draft-form" data-studio-form><label class="field">识别文字 / 工作目标<textarea name="transcript" rows="4" required placeholder="可使用 HeySenly 语音输入，也可以直接填写">' + esc(draft.transcript) + '</textarea></label>' +
        '<label class="field section-space">目标窗口<select name="scenario">' + opts + '</select></label><h3 class="section-space">关键字段</h3>' +
        '<p class="caption">填写本次涉及的字段并逐项核对。数量、金额或接收对象发生变化后，需要重新确认。</p><div class="voice-key-fields">' + inputsHtml + '</div>' +
        '<label class="review-checks section-space"><input name="targetConfirmed" type="checkbox" required> 我已核对目标窗口与本次用途</label>' +
        '<div id="voice-draft-error" class="desktop-inline-note" role="status" hidden></div><div class="form-actions"><button class="button primary" type="submit">保存草稿并确认范围</button>' + this.button('带入最近转写','use-transcript') + '</div></form>') +
        panel('最近语音会话', this.voiceUsageTable()) + '</section><aside>' +
        panel('语音模式', facts({短句输入:'点击开始；静音或 30 秒后结束', 持续会话:'员工主动开启；最长 2 分钟',
          计量:'保留本地时长；供应商用量与费用待回执', 提交:'转写可编辑；关键字段确认后生成草稿'})) +
        panel('录入与执行', '<p>确认草稿只保存本次内容和目标。正式录入需取得当前窗口的输入控制，创建业务申请仍需核对审批和参数版本。</p>' + link('Y08','查看动作计划','text-button')) + '</aside></div>';
  },
  voiceUsageTable() {
    const s = this.state(), sessions = s.voice.sessions.filter(item=>item.employeeId===s.task.employeeId).slice(0,5);
    if (!sessions.length) return '<p class="caption">尚未开始语音会话。文字输入可直接编辑并确认。</p>';
    return '<div class="table-wrap"><table><thead><tr><th>会话</th><th>关联任务</th><th>本地时长</th><th>供应商用量</th><th>费用</th></tr></thead><tbody>' +
      sessions.map(item=>'<tr><td>' + esc(item.id) + '</td><td>' + esc(item.taskId) + '</td><td>' + (item.localDurationMs/1000).toFixed(1) + ' s</td><td>待回执</td><td>待确认</td></tr>').join('') + '</tbody></table></div>';
  },
  continuousPage() {
    if (typeof SenlyHeyV3 !== 'undefined') {
      const drafts = SenlyHeyV3.drafts(), current = this.businessContext();
      return head('跨应用工作',link('Y01','打开 HeySenly','button primary')) + sections() +
        '<section class="panel panel-pad"><div class="panel-head"><h2>经营日报交付</h2>' + pill('工作草稿') + '</div><div class="cross-app-steps">' +
        Object.entries(DESKTOP_SCENARIOS).map(([id,item],index)=>{
          const draft=drafts[id], stale=id==='Y17'&&draft&&(draft.context?.caseId!==current.caseId||draft.context?.revision!==current.revision);
          const status=stale?'参数已更新，待重新核对':draft?.status||'待整理';
          return '<article><span class="step-badge">'+(index+1)+'</span><div><h3>'+esc(item.app)+'</h3><p>'+esc(item.purpose)+'</p>'+pill(status)+'</div>'+link(id,draft?'继续核对':'打开场景')+'</article>';
        }).join('')+'</div><p class="caption">保存后的草稿由对应岗位复核；正式提交、视频导出和税务申报在原业务系统完成。</p></section>';
    }
    const s = this.state(); saved.continuous ??= {active:false, completed:[]};
    const flow = saved.continuous;
    return head('跨应用工作', this.button(flow.active?'继续工作':'开始工作','continuous-start',true)) + sections() +
      '<section class="panel panel-pad"><div class="panel-head"><h2>经营日报交付</h2>' + pill(flow.active?'处理中':'待开始') + '</div>' +
      '<p class="caption">各窗口分别确认使用范围；同一窗口内连续步骤沿用有效授权。</p><div class="cross-app-steps">' +
      Object.entries(DESKTOP_SCENARIOS).map(([id,item],index)=>{
        const lab = s.labs[id], grant = lab?this.grantFor(id):null;
        const status = lab?.done?'已完成':grant?this.labels[SenlyDesktopContract.status(grant,this.context(id),Date.now())]:'等待确认范围';
        return '<article><span class="step-badge">' + (index+1) + '</span><div><h3>' + esc(item.app) + '</h3><p>' + esc(item.purpose) + '</p>' + pill(status) + '</div>' + link(id,lab?.done?'查看记录':'打开窗口') + '</article>';
      }).join('') + '</div><div class="form-actions">' + this.button('停止全部指导并撤销授权','stop-all') + link('Y13','设备与撤权记录') + '</div></section>';
  },
  devicePage(id) {
    const s = this.state(), d = s.device;
    const queue = s.revocationQueue.slice(0,6);
    const rows = queue.length?'<div class="table-wrap"><table><thead><tr><th>授权</th><th>本地状态</th><th>云端状态</th><th>原因</th></tr></thead><tbody>' +
      queue.map(item=>'<tr><td>' + esc(item.grantId) + '</td><td>' + esc(item.localStatus) + '</td><td>' + pill(item.status) + '</td><td>' + esc(item.reason) + '</td></tr>').join('') + '</tbody></table></div>':'<p class="caption">暂无撤权记录。</p>';
    const actions = id === 'Y12'?
      (d.locked?this.button('确认本人会话，重新开始','unlock',true):this.button('锁屏并撤销本地授权','lock',true)):
      this.button(d.online?'断开当前设备':'重新连接设备','toggle-offline',true);
    return head(id === 'Y12'?'锁屏与换班':'设备与撤权状态', link('Y01','返回 HeySenly')) + sections() +
      '<div class="grid-two">' + panel('当前设备会话', facts({设备:d.id, 会话:d.osSessionId, 员工:s.task.employee,
        登录状态:d.locked?'已锁定':'本人会话', 设备状态:d.online?'在线':'离线',
        本地输入:s.inputLease?.status === 'active'?'占用中':'已释放',
        云端任务:'与本地设备状态分别记录'}) +
        '<div class="form-actions">' + actions + this.button('立即停止本地指导与输入','stop-all') + '</div>') +
      panel('恢复条件', '<p>设备重新在线不自动恢复旧授权。本人会话、当前窗口与有效期核对通过后，才能开始新的指导或动作。</p><p>离线时立即停止本地采集和输入，撤权请求保留为“待联网送达”。只有收到客户端回执才更新送达状态。</p>' + link('Z08','查看能力认证','text-button')) + '</div>' +
      '<div class="section-space">' + panel('撤权记录', rows) + '</div>';
  },
  compatibilityPage() {
    const s = this.state();
    const platforms = [
      ['Windows 11','x64','Edge / Chrome','100%、125%、150%','单屏 / 双屏'],
      ['Windows 11','ARM64','Edge / Chrome','100%、150%','单屏 / 双屏'],
      ['macOS','Apple Silicon','Safari / Chrome','默认 / 缩放','单屏 / 双屏'],
      ['企业 VDI','按环境登记','Citrix / 浏览器','按会话登记','共享终端'],
      ['企业现有终端','按资产登记','按实际版本','按资产登记','换班 / 多账号']
    ];
    const capabilities = ['全局唤起','窗口识别与指导','口述录入','自动动作'];
    const rows = platforms.map((item,index)=>'<tr><td>' + esc(item[0]) + '</td><td>' + esc(item[1]) + '</td><td>' + esc(item[2]) + '</td><td>' + esc(item[3]) + '</td><td>' + esc(item[4]) + '</td>' +
      capabilities.map(capability=>'<td>' + pill(s.certification[index + ':' + capability]?.status || '待客户端验收') + '</td>').join('') + '</tr>').join('');
    return head('终端能力与兼容认证', link('Z04','设备详情')) + sections() +
      '<section class="panel panel-pad"><div class="panel-head"><h2>按能力分别验收</h2></div><div class="table-wrap"><table><thead><tr>' +
      ['系统','架构','浏览器 / VDI','缩放','设备组合',...capabilities].map(value=>'<th>' + value + '</th>').join('') + '</tr></thead><tbody>' + rows + '</tbody></table></div></section>' +
      '<div class="grid-two section-space">' +
      panel('必须关联的验收证据', '<form id="desktop-cert-form" data-studio-form><label class="field">测试环境<select name="platform">' + platforms.map((item,index)=>'<option value="' + index + '">' + esc(item[0] + ' · ' + item[1]) + '</option>').join('') + '</select></label>' +
        '<label class="field section-space">能力<select name="capability">' + capabilities.map(item=>'<option>' + item + '</option>').join('') + '</select></label>' +
        '<label class="field section-space">客户端与系统实际版本<input name="versions" required placeholder="完整版本号 / 构建号"></label>' +
        '<label class="field section-space">证据编号或地址<input name="evidence" required placeholder="客户端测试报告 / 录屏记录"></label>' +
        '<label class="field section-space">责任人<input name="owner" required value="终端支持组"></label>' +
        '<div class="form-actions"><button class="button primary" type="submit">登记证据，提交复核</button></div><p class="caption">登记后标记“待复核”，通过状态由实际认证结果决定。</p></form>') +
      panel('生命周期与本地保护', '<ul class="desktop-contract-list"><li>入口：系统全局唤起、焦点返回、共享设备换班。</li><li>指导：目标窗口变化、缩放、多屏和旧标注失效。</li><li>录入：唯一输入租约、焦点核验、口述草稿确认。</li><li>动作：已认证路径、原审批、参数版本与原请求键。</li><li>停止：本地立即停止，断网撤权保留待送达状态。</li><li>维护：签名分发、分批更新、回退及卸载后的任务交接。</li></ul>' +
        '<div class="actions">' + link('Y10','执行与接管') + link('Y13','设备与撤权') + link('Z06','终端维护') + '</div>') + '</div>';
  }
});

Object.assign(SenlyDesktopV2, {
  updateScope(fields) {
    const s = this.state(), id = fields.scenario;
    if (!DESKTOP_SCENARIOS[id]) return {ok:false, message:'请选择有效的工作窗口。'};
    if (fields.scope === '当前选区' && !String(fields.selection || '').trim()) return {ok:false, message:'请说明本次需要查看的选区内容。'};
    s.selectedScenario = id; s.purpose = fields.purpose || DESKTOP_SCENARIOS[id].purpose;
    s.scope = fields.scope || '当前窗口'; s.selection = fields.selection || '';
    const lab = this.labState(id);
    lab.scope = {type:s.scope, selection:s.selection, purpose:s.purpose};
    this.event('context.previewed', {windowId:'demo-window-' + id, scope:lab.scope});
    return {ok:true};
  },
  authorizeAction() {
    const s = this.state(), plan = this.plan(), current = this.businessContext();
    if (plan.status === 'stale' || plan.signature !== SenlyDesktopContract.actionSignature(current)) return {ok:false, message:'参数版本已变化，请重新核对动作计划。'};
    if (!current.approvalValid || !current.requestId) return {ok:false, message:'当前业务参数尚未获得有效审批。'};
    if (s.device.locked || !s.device.online) return {ok:false, message:'请先恢复本人设备会话。'};
    if (s.inputLease?.status === 'active' && s.inputLease.expiresAt > Date.now()) return {ok:false, message:'当前设备已有输入执行者。请先停止或交接。'};
    const context = {...this.context('Y17','action'), purpose:'动作计划 ' + plan.id + ' · r' + plan.revision, scopeKey:plan.signature};
    const grant = SenlyDesktopContract.createGrant(context,this.id('ACTION-GRANT-DEMO'),Date.now(),10*60*1000);
    const result = SenlyDesktopContract.acquireLease(s.inputLease,grant,context,Date.now());
    if (!result.ok) return result;
    s.grants[grant.id] = grant; s.inputLease = result.lease;
    plan.grantId = grant.id; plan.status = 'running'; plan.step = 0; plan.dispatched = false; plan.businessStatus = '未提交';
    this.event('action.preview_authorized', {planId:plan.id, grantId:grant.id, revision:current.revision});
    return {ok:true};
  },
  stepAction() {
    const s = this.state(), plan = this.plan(), grant = s.grants[plan.grantId];
    const valid = plan.status === 'running' && grant && grant.status === 'active' && grant.expiresAt > Date.now() &&
      s.inputLease?.status === 'active' && s.inputLease.expiresAt > Date.now() && s.device.online && !s.device.locked &&
      plan.signature === SenlyDesktopContract.actionSignature(this.businessContext());
    if (!valid) { this.stopAll('参数、授权或输入租约已变化'); return {ok:false, message:'执行条件已变化，已停止本地输入。'}; }
    plan.step++;
    if (plan.step === 2) {
      plan.previewRequestId = 'PREVIEW-' + plan.context.requestId; plan.dispatched = true; plan.businessStatus = '待核查（示例）';
    }
    if (plan.step >= 3) {
      plan.status = 'completed'; s.inputLease.status = 'released';
      s.grants[grant.id] = SenlyDesktopContract.transition(grant,'complete',grant,Date.now()).grant;
    }
    this.event('action.preview_step', {planId:plan.id, step:plan.step, requestId:plan.previewRequestId || null});
    return {ok:true};
  },
  refreshPlan() {
    const s = this.state(), old = this.plan();
    this.stopAll('动作参数重新核对');
    const context = this.businessContext();
    s.action = {id:this.id('ACTION-DEMO'), previousPlanId:old.id, revision:old.revision+1, context:SenlyDesktopContract.clone(context),
      signature:SenlyDesktopContract.actionSignature(context), status:'prepared', step:0, dispatched:false, businessStatus:'未提交', grantId:null, receipt:null};
    this.event('action.revised', {planId:s.action.id, previousPlanId:old.id});
  },
  recordVoiceSession(session, reason) {
    const s = this.state(), record = SenlyDesktopContract.usageRecord(session,Date.now(),reason);
    if (!s.voice.sessions.some(item=>item.id===record.id)) s.voice.sessions.unshift(record);
    if (s.voice.sessions.length > 50) s.voice.sessions.length = 50;
    persist();
  },
  storeVoiceDraft(transcript, fields = {}, confirmed = false) {
    const s = this.state();
    s.voice.draft = {id:this.id('VOICE-DRAFT'), transcript, fields, confirmed, scenario:s.selectedScenario, taskId:s.task.id, revision:(s.voice.draft?.revision || 0)+1};
    s.voice.latestTranscript = transcript;
    persist();
    return s.voice.draft;
  }
});

if (typeof document !== 'undefined') {
  document.addEventListener('click', event => {
    const element = event.target.closest('[data-desktop-action]');
    if (!element) return;
    event.preventDefault();
    const action = element.dataset.desktopAction, s = SenlyDesktopV2.state();
    const id = element.dataset.scenario || (DESKTOP_SCENARIOS[active.screen_id]?active.screen_id:s.selectedScenario);
    let result;
    if (action === 'authorize') {
      if (!document.querySelector('#lab-consent')?.checked) { toast('请先确认当前窗口、用途与范围'); return; }
      result = SenlyDesktopV2.authorize(id);
    }
    if (action === 'pause' || action === 'resume' || action === 'revoke') {
      result = SenlyDesktopV2.transition(id,action);
      if (action !== 'resume') WorkspaceRefinement.closeAudio('指导已' + (action === 'pause'?'暂停':'停止'));
    }
    if (action === 'next') result = SenlyDesktopV2.next(id);
    if (action === 'reset') SenlyDesktopV2.resetLab(id);
    if (action === 'locate') { document.querySelector('.guide-highlight')?.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'}); return; }
    if (action === 'stop-all' || action === 'stop-action') {
      SenlyDesktopV2.stopAll(action === 'stop-action'?'员工接管，停止后续动作':'员工停止全部指导');
      if (action === 'stop-action') { go('Y11'); return; }
    }
    if (action === 'step-action') {
      result = SenlyDesktopV2.stepAction();
      if (result.ok && s.action.status === 'completed') { go('Y11'); return; }
    }
    if (action === 'refresh-plan') SenlyDesktopV2.refreshPlan();
    if (action === 'query-action') {
      const plan = SenlyDesktopV2.plan();
      if (plan.dispatched) {
        plan.receipt ??= {id:'DEMO-ACK-' + plan.id, requestId:plan.previewRequestId, status:'示例已接收'};
        plan.businessStatus = '示例已接收';
        SenlyDesktopV2.event('action.preview_queried',{planId:plan.id,requestId:plan.previewRequestId,receiptId:plan.receipt.id});
      }
    }
    if (action === 'lock') {
      s.device.locked = true; SenlyDesktopV2.stopAll('设备锁屏或换班');
      s.voice.draft = null; s.voice.latestTranscript = '';
      const transcript = document.querySelector('#hey-transcript'); if (transcript) transcript.value = '';
      const response = document.querySelector('#hey-response'); if (response) response.textContent = '会话已锁定，当前采集和本地输入均已停止。';
      WorkspaceRefinement.markDraftChanged();
      const actions = document.querySelector('#hey-goal-actions'); if (actions) actions.innerHTML = '';
      persist();
    }
    if (action === 'unlock') {
      s.device.locked = false; s.device.osSessionId = SenlyDesktopV2.id('OS-SESSION-DEMO');
      SenlyDesktopV2.event('device.demo_identity_confirmed',{sessionId:s.device.osSessionId});
      go('Y03'); return;
    }
    if (action === 'toggle-offline') {
      s.device.online = !s.device.online;
      if (!s.device.online) SenlyDesktopV2.stopAll('设备离线');
      else {
        s.revocationQueue.forEach(item=>{if(item.status==='待联网送达')item.status='等待客户端回执';});
        SenlyDesktopV2.event('device.demo_online',{cloudStatus:'等待客户端回执'});
      }
    }
    if (action === 'continuous-start') {
      saved.continuous ??= {active:false, completed:[]};
      saved.continuous.active = true; persist();
      const next = Object.keys(DESKTOP_SCENARIOS).find(key=>!s.labs[key]?.done);
      if (next) { go(next); return; }
      toast('全部窗口步骤已完成，可查看工作记录'); return;
    }
    if (action === 'use-transcript') {
      const form = document.querySelector('#desktop-voice-draft-form');
      form.elements.transcript.value = document.querySelector('#hey-transcript')?.value || s.voice.latestTranscript || '';
      form.querySelectorAll('input[type="checkbox"]').forEach(input=>input.checked=false);
      toast('已带入转写，请核对目标与关键字段'); return;
    }
    if (result && !result.ok) toast(result.message);
    persist(); render();
  });

  document.addEventListener('submit', event => {
    const form = event.target, ids = ['desktop-context-form','desktop-grant-form','desktop-action-grant-form','desktop-voice-draft-form','desktop-cert-form'];
    if (!ids.includes(form.id)) return;
    event.preventDefault();
    if (!form.reportValidity()) return;
    const fields = Object.fromEntries(new FormData(form)), s = SenlyDesktopV2.state();
    if (form.id === 'desktop-context-form') {
      const result = SenlyDesktopV2.updateScope(fields);
      if (!result.ok) { toast(result.message); return; }
      go('Y04'); return;
    }
    if (form.id === 'desktop-grant-form') {
      const result = SenlyDesktopV2.authorize(s.selectedScenario);
      if (!result.ok) { toast(result.message); return; }
      go(s.selectedScenario); return;
    }
    if (form.id === 'desktop-action-grant-form') {
      const result = SenlyDesktopV2.authorizeAction();
      if (!result.ok) { toast(result.message); return; }
      go('Y10'); return;
    }
    if (form.id === 'desktop-voice-draft-form') {
      const payload = {}, labels = {product:'商品',store:'门店',quantity:'数量',unit:'单位',amount:'金额',recipient:'接收对象'};
      const errors = [];
      Object.entries(labels).forEach(([key,label])=>{
        if (String(fields[key] || '').trim()) {
          payload[key] = fields[key];
          if (!fields['confirmed-' + key]) errors.push('请确认' + label);
        }
      });
      if (payload.quantity && !payload.unit) errors.push('填写数量时需要确认单位');
      const validation = SenlyDesktopContract.validateVoice(payload); errors.push(...validation.errors);
      if (errors.length) {
        const node = document.querySelector('#voice-draft-error'); node.hidden = false; node.textContent = errors.join('；'); return;
      }
      SenlyDesktopV2.storeVoiceDraft(fields.transcript,payload,true);
      SenlyDesktopV2.updateScope({scenario:fields.scenario,purpose:fields.transcript,scope:'当前窗口',selection:''});
      s.voice.draft.scenario = fields.scenario; persist();
      go('Y04'); return;
    }
    if (form.id === 'desktop-cert-form') {
      s.certification[fields.platform + ':' + fields.capability] = {...fields, status:'待复核', recordedAt:new Date().toISOString()};
      SenlyDesktopV2.event('device.evidence_registered',{capability:fields.capability,platform:fields.platform});
      render(); toast('验收证据已登记，等待复核');
    }
  });

  document.addEventListener('input', event => {
    const form = event.target.closest('#desktop-voice-draft-form');
    if (!form || event.target.type === 'checkbox') return;
    const confirmation = form.elements['confirmed-' + event.target.name];
    if (confirmation) confirmation.checked = false;
    if (event.target.name === 'transcript' || event.target.name === 'scenario') {
      form.querySelectorAll('input[type="checkbox"]').forEach(input=>input.checked=false);
    }
  });
}
