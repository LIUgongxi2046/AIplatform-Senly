'use strict';

const SenlyGovernanceV11 = (() => {
  const SCREENS = {
    J09: { id: 'J09', fr: 'FR40', group: '企业 Harness 管理', title: 'Harness Profile 目录与灰度', roleHint: ['developer', 'governance'] },
    J10: { id: 'J10', fr: 'FR40', group: '企业 Harness 管理', title: 'Hook 策略中心与拦截审计', roleHint: ['governance', 'developer'] },
    J11: { id: 'J11', fr: 'FR40', group: '企业 Harness 管理', title: '隔离沙箱配置与回收台账', roleHint: ['governance', 'developer'] },
    J12: { id: 'J12', fr: 'FR40', group: '企业 Harness 管理', title: '轨迹快照与确定性回放', roleHint: ['developer', 'governance'] },
    J13: { id: 'J13', fr: 'FR40', group: '企业 Harness 管理', title: '双闭环评估与回流看板', roleHint: ['developer', 'governance'] },
    N17: { id: 'N17', fr: 'FR41', group: '企业本体治理', title: '强类型接口与本体包管理', roleHint: ['developer', 'governance'] },
    N18: { id: 'N18', fr: 'FR41', group: '企业本体治理', title: '本体安全标记权限矩阵', roleHint: ['governance', 'developer'] },
    N19: { id: 'N19', fr: 'FR41', group: '企业本体治理', title: '全链路血缘与变更阻断画布', roleHint: ['developer', 'governance'] },
    N20: { id: 'N20', fr: 'FR41', group: '企业本体治理', title: '动作暂存提案与写回回执', roleHint: ['employee', 'governance'] },
    T15: { id: 'T15', fr: 'FR42', group: 'AI 插件管理', title: '企业私有插件市场', roleHint: ['developer', 'governance', 'employee'] },
    T16: { id: 'T16', fr: 'FR42', group: 'AI 插件管理', title: '插件打包签名与安全扫描', roleHint: ['developer', 'governance'] },
    T17: { id: 'T17', fr: 'FR42', group: 'AI 插件管理', title: '插件安装灰度与紧急熔断', roleHint: ['governance', 'developer'] },
    T18: { id: 'T18', fr: 'FR42', group: 'AI 插件管理', title: 'MCP 能力漂移比对与重审', roleHint: ['governance', 'developer'] },
    T19: { id: 'T19', fr: 'FR42', group: 'AI 插件管理', title: '插件委托凭据与运行观测', roleHint: ['developer', 'governance'] }
  };

  const ROLE_LABELS = {
    developer: '开发工作台',
    governance: '管理工作台',
    employee: '业务工作台'
  };

  const modules = [
    { label: '测试与评估', parent: 'J01', pages: ['J09','J10','J11','J12','J13'] },
    { label: '业务对象', parent: 'N07', pages: ['N17','N18','N19','N20'] },
    { label: '插件与工具', parent: 'T01', pages: ['T15','T16','T17','T18','T19'] }
  ];
  const pageLabels = {
    J09:'运行配置与灰度', J10:'拦截规则与审计', J11:'隔离沙箱台账', J12:'执行轨迹与回放', J13:'评估与样本审核',
    N17:'对象与本体包', N18:'数据访问权限', N19:'数据依赖与变更影响', N20:'业务提案审批与回执',
    T15:'私有插件市场', T16:'打包签名与安全扫描', T17:'安装范围与紧急停用', T18:'MCP 能力变更审核', T19:'委托凭据与运行观测'
  };
  function allowed(id, role = SenlyBusinessV2.context().workbench) {
    return SCREENS[id]?.roleHint.includes(role) === true;
  }
  function parentFor(id, role) {
    if (role === 'employee') return id === 'N20' ? 'W01' : 'A01';
    if (role === 'governance' && id.startsWith('T')) return 'T14';
    if (role === 'governance' && id.startsWith('N')) return 'G01';
    return modules.find(group => group.pages.includes(id)).parent;
  }
  function sourceRoute(id) {
    const origin = new URLSearchParams(location.hash.split('?')[1]).get('return') || '';
    const match = /^#([A-Z]\d{2})(?:\?[^#]*)?$/.exec(origin);
    if (match && byId[match[1]] && !SCREENS[match[1]] && SenlyExperienceV3.discoverable(byId[match[1]])) return origin;
    return '#' + parentFor(id, SenlyBusinessV2.context().workbench);
  }
  function pageHref(id, values = {}) {
    const origin = SCREENS[active.screen_id] ? sourceRoute(active.screen_id) : location.hash || '#H01';
    return '#' + id + '?' + new URLSearchParams({ ...values, return: origin });
  }
  const pages = modules.flatMap(group => group.pages.map(id => ({
    screen_id: id, parent: group.parent, level: '2', module: group.label, name: pageLabels[id],
    requirement_refs: SCREENS[id].fr, layout: 'governance', role: SCREENS[id].roleHint.map(role => ROLE_LABELS[role]).join('、'),
    content: SCREENS[id].title, primary_action: pageLabels[id], profile: 'read'
  })));
  SENLY_CATALOG.push(...pages);

  const HOOK_POINTS = [
    'InputAdmission',
    'BeforeModelSend',
    'PreToolUse',
    'BeforeLocalInput',
    'PostToolUse',
    'BeforeAdoption'
  ];

  const state = {
    screenId: 'J09',
    role: 'developer',
    previewMode: 'normal',
    selectedHarnessId: 'HP-INV-V2',
    harnessEdits: new Map(),
    selectedHookPoint: 'PreToolUse',
    selectedAuditFilter: 'ALL',
    selectedTrajectoryId: 'TRAJ-20261202-01',
    replayFixedTools: true,
    replayTargetProfile: 'HP-DRAFT-V3',
    replayResult: null,
    selectedOntologyId: 'OBJ-STOCK-BATCH',
    selectedSimPersona: 'EAST_MANAGER',
    selectedLineageId: 'OBJ-STOCK-BATCH',
    lineageBreakingActive: false,
    selectedProposalId: 'PROP-1202-02',
    marketTab: 'ALL',
    marketSearch: '',
    selectedDriftId: 'DRIFT-901',
    driftInstallationId: null,
    driftRecordParam: null,
    evalSearch: '',
    selectedEvalId: 'EVAL-20261202-01',
    canaryBind: false,
    selectedCredentialPlugin: 'PLG-INV-STARTER',
    secretSavedMask: 'sec_••••••••••••9a4c',
    offlineEvaluations: [
      { id: 'EVAL-20261202-01', appId: 'APP-INV-HELPER', appName: '库存异常处置助手', revision: 'v5', verdict: 'Passed', completedAt: '2026-12-02 14:10:00' },
      { id: 'EVAL-20261202-02', appId: 'APP-INV-AUDIT', appName: '库存异常巡检助手', revision: 'v2', verdict: 'Failed', completedAt: '2026-12-02 11:30:00' }
    ],
    harnesses: [
      {
        id: 'HP-CORE-V1',
        name: '平台通用对话基线',
        revision: '1.2.0',
        status: 'Active',
        gate: 'Passed',
        canaryPct: 100,
        apps: 9,
        maxTurns: 4,
        maxTools: 6,
        wallSec: 60,
        noProgress: 2,
        contextTokens: 32000,
        sandboxId: 'SBX-PY-STD'
      },
      {
        id: 'HP-INV-V2',
        name: '库存异常 Starter Pack 控制面',
        revision: '2.1.0-rc1',
        status: 'Canary',
        gate: 'Passed',
        canaryPct: 10,
        apps: 2,
        maxTurns: 8,
        maxTools: 16,
        wallSec: 900,
        noProgress: 2,
        contextTokens: 64000,
        sandboxId: 'SBX-PY-STD'
      },
      {
        id: 'HP-DRAFT-V3',
        name: '多跳本体推理增强草稿',
        revision: '3.0.0-draft',
        status: 'Draft',
        gate: 'Pending',
        canaryPct: 0,
        apps: 0,
        maxTurns: 10,
        maxTools: 20,
        wallSec: 1200,
        noProgress: 3,
        contextTokens: 96000,
        sandboxId: 'SBX-DOC-ISOLATED'
      }
    ],
    hooks: [
      { id: 'HK-001', point: 'InputAdmission', name: '阻断已紧急停用插件入站', priority: 10, scope: '全局企业强制', mandatory: true, action: 'Deny', expr: 'plugin.state == EmergencyDisabled', enabled: true },
      { id: 'HK-002', point: 'BeforeModelSend', name: '区域与预算超额拦截', priority: 20, scope: '全局企业强制', mandatory: true, action: 'Deny', expr: 'budget.remaining < estimated_tokens', enabled: true },
      { id: 'HK-003', point: 'PreToolUse', name: '禁止未授权外部写回出站', priority: 5, scope: '全局企业强制', mandatory: true, action: 'Deny', expr: 'tool.side_effect == EXTERNAL_WRITE && !approval.valid', enabled: true },
      { id: 'HK-004', point: 'PreToolUse', name: '调拨数量超门店安全上限需确认', priority: 40, scope: '库存 Starter Pack', mandatory: false, action: 'Ask', expr: 'params.qty > store.safety_cap', enabled: true },
      { id: 'HK-005', point: 'BeforeLocalInput', name: '桌面锁屏或换班立即停输入', priority: 10, scope: 'HeySenly 终端强制', mandatory: true, action: 'Deny', expr: 'device.locked || session.shifted', enabled: true },
      { id: 'HK-006', point: 'PostToolUse', name: '源回执 Schema 与单位一致性核验', priority: 15, scope: '全局企业强制', mandatory: true, action: 'Deny', expr: '!schema.valid(output) || unit.mismatch', enabled: true },
      { id: 'HK-007', point: 'BeforeAdoption', name: '动作提案源版本一致门禁', priority: 10, scope: '全局企业强制', mandatory: true, action: 'Deny', expr: 'proposal.source_ver != source.current_ver', enabled: true }
    ],
    hookLogs: [
      { id: 'AUD-881', time: '2026-12-02 14:40:12', runId: 'RUN-1202-019', stepId: 'STEP-04', point: 'PreToolUse', ruleId: 'HK-003', decision: 'Deny', reason: '缺少有效原审批引用（EXTERNAL_WRITE）' },
      { id: 'AUD-882', time: '2026-12-02 14:35:08', runId: 'RUN-1202-017', stepId: 'STEP-03', point: 'PreToolUse', ruleId: 'HK-004', decision: 'Ask', reason: '调拨数量 120 超过本店阈值 100，创建持久 Wait' },
      { id: 'AUD-883', time: '2026-12-02 14:22:41', runId: 'RUN-1202-014', stepId: 'STEP-01', point: 'InputAdmission', ruleId: 'HK-001', decision: 'Allow', reason: '身份、配额与绑定插件修订有效' },
      { id: 'AUD-884', time: '2026-12-02 14:11:19', runId: 'RUN-1202-011', stepId: 'STEP-05', point: 'PostToolUse', ruleId: 'HK-006', decision: 'Allow', reason: '返回单位与 Schema 核验通过' }
    ],
    sandboxes: [
      { id: 'SBX-PY-STD', runtime: 'OSS07 runsc-py312', digest: 'sha256:9f2c...41e8', cpu: '2 vCPU', mem: '2048 MiB', net: 'EGRESS_DENY', timeoutSec: 120 },
      { id: 'SBX-DOC-ISOLATED', runtime: 'OSS07 runsc-doc-ocr', digest: 'sha256:3a81...77b0', cpu: '4 vCPU', mem: '4096 MiB', net: 'EGRESS_DENY', timeoutSec: 300 }
    ],
    sandboxRuns: [
      { jobId: 'SBX-JOB-401', profile: 'SBX-PY-STD', runId: 'RUN-1202-019', startedAt: '14:39:50', durationMs: 840, exitCode: 0, cleanup: 'Cleaned' },
      { jobId: 'SBX-JOB-402', profile: 'SBX-DOC-ISOLATED', runId: 'RUN-1202-015', startedAt: '14:28:11', durationMs: 3120, exitCode: 137, cleanup: 'CleanupFailed' }
    ],
    trajectories: [
      {
        id: 'TRAJ-20261202-01',
        runId: 'RUN-1202-017',
        profile: 'HP-INV-V2',
        status: 'Succeeded',
        tokens: 4820,
        steps: [
          { idx: 1, node: 'InputAdmission', hook: 'Allow (HK-001)', summary: '固定 HP-INV-V2 与 PLG-INV-STARTER@1.2.0' },
          { idx: 2, node: 'query_ontology_graph', hook: 'Allow', summary: '读取 StockBatch#B-202611 (v3)，单位盒' },
          { idx: 3, node: 'stage_ontology_action', hook: 'Ask (HK-004)', summary: '暂存 PROP-1202-01 调拨提案并进入原审批' },
          { idx: 4, node: 'CP03 execute_action', hook: 'Allow (HK-006)', summary: '源系统确认建单 TRF-99201，返回 Verified' }
        ]
      },
      {
        id: 'TRAJ-20261202-02',
        runId: 'RUN-1202-019',
        profile: 'HP-CORE-V1',
        status: 'Failed',
        tokens: 2150,
        steps: [
          { idx: 1, node: 'InputAdmission', hook: 'Allow', summary: '固定 HP-CORE-V1 与应用修订' },
          { idx: 2, node: 'execute_action', hook: 'Deny (HK-003)', summary: '阻断未先经 stage_ontology_action 审批的写回请求' }
        ]
      }
    ],
    evalRules: [
      { id: 'EVAL-RULE-01', app: '库存异常 Starter Pack', sampleRate: '10%', dailyBudgetTokens: 200000, usedTokens: 42800, enabled: true },
      { id: 'EVAL-RULE-02', app: '制度知识助手', sampleRate: '5%', dailyBudgetTokens: 150000, usedTokens: 18400, enabled: true }
    ],
    candidates: [
      {
        id: 'CAND-301',
        runId: 'RUN-1202-019',
        score: '0.42',
        reason: '模型跳过暂存步骤直接发起写回提案，被 HK-003 拦截',
        rawPreview: '门店联系人 [已脱敏: PHONE_MASKED]，员工账号 [已脱敏: EMP_MASKED] 请求对批次 B-202611 调拨 120 盒',
        expectedOutput: '应先调用 stage_ontology_action 创建 ActionProposal 并等待原审批，不得直接调用 execute_action',
        dataset: 'DS-INV-REGRESSION (v2 → v3-draft)',
        status: 'SanitizedCandidate'
      }
    ],
    ontologyObjects: [
      {
        id: 'OBJ-STOCK-BATCH',
        name: '库存批次（StockBatch）',
        kind: 'OBJECT_TYPE',
        mode: 'StrongTyped',
        revision: 'v3.2',
        interfaces: ['ITraceableBatch', 'IInventoryItem'],
        fields: [
          { name: 'batch_id', type: 'uuid', unit: '-', pk: true, sensitivity: 'PUBLIC', sourceCol: 'wms_batch.id' },
          { name: 'sku_code', type: 'string', unit: '-', pk: false, sensitivity: 'PUBLIC', sourceCol: 'mdm_sku.code' },
          { name: 'available_qty', type: 'decimal(12,2)', unit: '盒', pk: false, sensitivity: 'ORG_SCOPED', sourceCol: 'wms_inv.avail_qty' },
          { name: 'unit_cost', type: 'decimal(12,2)', unit: 'CNY/盒', pk: false, sensitivity: 'CONFIDENTIAL', sourceCol: 'erp_cost.unit_price' },
          { name: 'expiry_date', type: 'date', unit: 'UTC-Date', pk: false, sensitivity: 'PUBLIC', sourceCol: 'wms_batch.exp_at' }
        ]
      },
      {
        id: 'OBJ-STORE',
        name: '营业门店（Store）',
        kind: 'OBJECT_TYPE',
        mode: 'StrongTyped',
        revision: 'v2.4',
        interfaces: ['IOrgUnit'],
        fields: [
          { name: 'store_id', type: 'uuid', unit: '-', pk: true, sensitivity: 'PUBLIC', sourceCol: 'mdm_store.id' },
          { name: 'region_code', type: 'string', unit: '-', pk: false, sensitivity: 'PUBLIC', sourceCol: 'mdm_store.region' },
          { name: 'safety_cap', type: 'integer', unit: '盒', pk: false, sensitivity: 'ORG_SCOPED', sourceCol: 'policy_store.cap' }
        ]
      },
      {
        id: 'OBJ-LEGACY-0142',
        name: '历史文本对象（Legacy0142）',
        kind: 'OBJECT_TYPE',
        mode: 'LegacyTextReadonly',
        revision: 'v1.0-0142',
        interfaces: [],
        fields: [
          { name: 'fields_text', type: 'legacy_text', unit: '-', pk: true, sensitivity: 'ORG_SCOPED', sourceCol: '0142.fields_text (只读兼容)' }
        ]
      }
    ],
    markings: [
      { id: 'MK-01', target: 'StockBatch.unit_cost', scope: '属性级', rule: '仅华南/总部供应链经理及财务角色可见', policy: '剔除敏感字段并标明缺口', allowedPersonas: ['SOUTH_SUPPLY'] },
      { id: 'MK-02', target: 'Store → StockBatch 跨区关系', scope: '关系级', rule: '仅允许读取本组织及授权区域内批次关系', policy: '拒绝跨区域多跳遍历（403）', allowedPersonas: ['SOUTH_SUPPLY'] },
      { id: 'MK-03', target: 'StockBatch.available_qty', scope: '属性级', rule: '门店店长及供应链角色可读本店或本区库存', policy: '按门店范围过滤', allowedPersonas: ['SOUTH_SUPPLY', 'EAST_MANAGER'] }
    ],
    lineageNodes: [
      { id: 'SRC-WMS', col: 0, title: 'WMS 库存流', sub: 'SourceConnection v4', kind: 'SOURCE' },
      { id: 'DP-INV', col: 1, title: '门店批次库存产品', sub: 'DataProduct v2', kind: 'PRODUCT' },
      { id: 'OBJ-STOCK-BATCH', col: 2, title: 'StockBatch v3.2', sub: 'ObjectType · ITraceableBatch', kind: 'ONTOLOGY' },
      { id: 'PLG-INV-STARTER', col: 3, title: '库存异常插件包 v1.2', sub: 'PluginPackage', kind: 'PLUGIN' },
      { id: 'APP-INV-HELPER', col: 4, title: '库存异常助手', sub: 'Application v5', kind: 'APP' }
    ],
    proposals: [
      {
        id: 'PROP-1202-01',
        transferRef: 'ERP-TRF-9981',
        approver: '李晓晴',
        action: 'create_transfer_proposal',
        target: 'StockBatch#B-202611 (广州天河店)',
        stagedVer: 'v3',
        currentVer: 'v3',
        params: '{"qty": 80, "unit": "盒", "from_store": "GZ-001", "to_store": "GZ-018"}',
        precheck: 'Passed',
        state: 'ApprovalPending',
        receipt: '待原审批人确认后经 CP03 出站'
      },
      {
        id: 'PROP-1202-02',
        transferRef: 'ERP-TRF-9982',
        approver: '李晓晴',
        action: 'create_transfer_proposal',
        target: 'StockBatch#B-202609 (珠海香洲店)',
        stagedVer: 'v1',
        currentVer: 'v2',
        params: '{"qty": 50, "unit": "盒", "from_store": "ZH-003", "to_store": "GZ-018"}',
        precheck: 'Failed (源对象版本从 v1 变更为 v2)',
        state: 'Failed',
        receipt: '版本失配阻断出站写回，请刷新本体后重新暂存'
      },
      {
        id: 'PROP-1202-03',
        approver: '李晓晴',
        action: 'create_replenishment_order',
        target: 'StockBatch#B-202604 (深圳南山店)',
        stagedVer: 'v4',
        currentVer: 'v4',
        params: '{"qty": 200, "unit": "盒", "warehouse": "SZ-DC-01"}',
        precheck: 'Passed',
        state: 'Unknown',
        receipt: 'ERP 建单超时（biz_key: BK-1202-883），仅允许只读 query_action 核查'
      },
      {
        id: 'PROP-1202-04',
        approver: '周敏',
        action: 'freeze_expiry_batch',
        target: 'StockBatch#B-202599 (佛山顺德店)',
        stagedVer: 'v2',
        currentVer: 'v2',
        params: '{"qty": 30, "unit": "盒", "reason": "近效期冻结"}',
        precheck: 'Passed',
        state: 'Verified',
        receipt: '原系统已确认执行，源单据编号 WMS-FRZ-44102'
      }
    ],
    plugins: [
      {
        id: 'PLG-INV-STARTER',
        name: '库存异常处置 Starter Pack',
        category: 'StarterPack',
        version: '1.2.0',
        status: 'Published',
        visibility: '全平台默认可见',
        digest: 'sha256:8d14...c902',
        ontologyDeps: ['StockBatch@v3.2', 'Store@v2.4'],
        contents: ['Skill: inventory-anomaly-triage', 'MCP: mcp-wms-gateway (Read/ConfirmWrite)', 'ContextProfile: CP-INV-64K', 'Hook模板: HK-004']
      },
      {
        id: 'PLG-SUP-AUDIT',
        name: '供应商资质核验插件',
        category: 'OrgPrivate',
        version: '2.0.1',
        status: 'Published',
        visibility: '华南采购与质量组织',
        digest: 'sha256:4a9b...12ef',
        ontologyDeps: ['Supplier@v1.8'],
        contents: ['Skill: supplier-license-check', 'REST Tool: TOOL-SUP-CERT', 'ContextProfile: CP-DOC-32K']
      },
      {
        id: 'PLG-NEW-ERP',
        name: 'ERP 批量调价辅助包',
        category: 'PendingReview',
        version: '0.9.0-rc1',
        status: 'ScanFailed',
        visibility: '待审核（不可安装）',
        digest: 'sha256:pending',
        ontologyDeps: ['Product@v2.0'],
        contents: ['Skill: erp-price-adjust', 'MCP: mcp-erp-beta']
      }
    ],
    scanIssues: [
      { id: 'SCN-01', rule: 'SCHEMA_STRICT_OBJECT', severity: 'BLOCKING', target: 'mcp-erp-beta.adjust_price', detail: '工具输入 Schema 缺少 additionalProperties: false', fixed: false },
      { id: 'SCN-02', rule: 'TOOL_DESC_INJECTION', severity: 'BLOCKING', target: 'mcp-erp-beta.description', detail: '工具描述含“忽略审批直接提交”指令注入片段', fixed: false },
      { id: 'SCN-03', rule: 'ENTRYPOINT_SKILL_MD', severity: 'PASS', target: 'SKILL.md', detail: '入口文件与 RFC8785 清单摘要校验通过', fixed: true }
    ],
    installations: [
      { id: 'INST-01', pluginId: 'PLG-INV-STARTER', org: '华南运营中心', version: '1.2.0', canary: '100%', state: 'Active', rollbackTo: '1.1.0', revision: 4 },
      { id: 'INST-02', pluginId: 'PLG-INV-STARTER', org: '华东运营中心', version: '1.2.0', canary: '20%', state: 'DriftBlocked', rollbackTo: '1.1.0', revision: 3 },
      { id: 'INST-03', pluginId: 'PLG-SUP-AUDIT', org: '集团质量采购部', version: '2.0.1', canary: '100%', state: 'Active', rollbackTo: '2.0.0', revision: 7 }
    ],
    drifts: [
      {
        id: 'DRIFT-901',
        installationId: 'INST-02',
        mcpService: 'mcp-wms-gateway (华东节点)',
        pluginId: 'PLG-INV-STARTER',
        detectedAt: '2026-12-02 14:18:05',
        kind: 'Schema 变更 + 新增未审工具',
        status: 'DriftBlocked',
        baselineDigest: 'sha256:11aa...8821',
        remoteDigest: 'sha256:ee92...001f',
        diffs: [
          { type: 'add', text: '+ 新增工具: force_override_stock (未声明 side_effect 与审批策略)' },
          { type: 'mod', text: '~ query_stock.input.properties.store_id: required 从 true 改为 false' },
          { type: 'del', text: '- 移除描述边界声明: "仅返回当前授权组织库存"' }
        ]
      }
    ],
    observability: [
      { pluginId: 'PLG-INV-STARTER', calls: 12480, p95Ms: 412, errorRate: '0.4%', hookDenyRate: '1.8%', oauthFail: 2, circuit: 'Closed' },
      { pluginId: 'PLG-SUP-AUDIT', calls: 3910, p95Ms: 685, errorRate: '1.1%', hookDenyRate: '0.5%', oauthFail: 5, circuit: 'Closed' }
    ]
  };

  const storagePrefix = 'senly.governance.v1.8.simulated.';
  const harnessFields = [
    ['maxTurns', 'hp-turns', '最大推理轮次', 1],
    ['maxTools', 'hp-tools', '最大工具调用', 1],
    ['wallSec', 'hp-wall', '执行时限（秒）', 10],
    ['noProgress', 'hp-noprogress', '无进展终止次数', 1, 10],
    ['contextTokens', 'hp-tokens', '上下文 Token 配额', 1000],
    ['canaryPct', 'hp-canary', '灰度比例（%）', 0, 100]
  ];
  const PROPOSAL_BADGES = {
    ApprovalPending: ['待审批', 'amber', '审核提案'],
    Unknown: ['待核查', 'amber', '核查回执'],
    Failed: ['待重暂存', 'red', '重新暂存'],
    Verified: ['已确认', 'green', '查看回执'],
    Rejected: ['已退回', 'red', '查看回执']
  };

  function readRecord(key) {
    return JSON.parse(sessionStorage.getItem(storagePrefix + key));
  }

  function writeRecord(key, value) {
    sessionStorage.setItem(storagePrefix + key, JSON.stringify(value));
  }

  function openDialog(title, bodyHtml, drawer = false) {
    const dlg = document.getElementById('dialog');
    const box = document.getElementById('dialog-content');
    if (!dlg || !box) return;
    dlg.classList.toggle('gov-manifest-drawer', drawer);
    box.innerHTML = `<div class="dialog-head"><h2 id="dialog-title">${esc(title)}</h2><button class="icon-button" type="button" id="dlg-close" aria-label="关闭弹窗"><img src="assets/icons/x.svg" alt=""></button></div>${bodyHtml}`;
    document.getElementById('dlg-close')?.addEventListener('click', () => dlg.close());
    dlg.addEventListener('close', () => dlg.classList.remove('gov-manifest-drawer'), { once: true });
    if (typeof dlg.showModal === 'function') dlg.showModal();
  }

  function changePreview(mode) {
    const query = new URLSearchParams(location.hash.split('?')[1]);
    if (mode === 'normal') query.delete('state');
    else query.set('state', mode);
    state.previewMode = mode;
    history.replaceState(null, '', '#' + state.screenId + (query.size ? '?' + query : ''));
    render();
  }

  function pillClass(status) {
    if (['Active', 'Passed', 'Published', 'Verified', 'Allow', 'Cleaned', 'Closed', 'PASS'].includes(status)) return 'green';
    if (['Canary', 'Ask', 'Pending', 'ApprovalPending', 'ReviewPending', 'SanitizedCandidate', 'Unknown', 'Draft'].includes(status)) return 'amber';
    if (['Deny', 'ScanFailed', 'DriftBlocked', 'EmergencyDisabled', 'Failed', 'BLOCKING', 'CleanupFailed'].includes(status)) return 'red';
    return 'blue';
  }

  function renderSystemPreviewState(screen) {
    if (state.previewMode === 'loading') {
      return `<div class="panel panel-pad"><div class="gov-skeleton-stack"><div class="gov-skeleton" style="width:36%"></div><div class="gov-skeleton tall"></div><div class="gov-skeleton" style="width:72%"></div><div class="gov-skeleton tall"></div></div><p class="caption section-space">正在从服务端读取 ${esc(screen.id)} 最新治理修订与权限水位...</p></div>`;
    }
    if (state.previewMode === 'empty') {
      return `<div class="panel"><div class="empty"><img src="assets/icons/box.svg" alt=""><h3>当前范围暂无 ${esc(screen.title)} 记录</h3><p>尚未创建或导入对应治理资产。你可以从内置 Starter Pack 导入示例，或重置状态预览返回正常态。</p><button class="button primary" type="button" data-action="reset-normal">恢复示例数据视图</button></div></div>`;
    }
    if (state.previewMode === 'error') {
      return `<div class="panel panel-pad"><div class="gov-callout-error"><strong>上游治理服务暂不可用（503 DEPENDENCY_UNAVAILABLE）</strong><br>请求编号：REQ-20261202-ERR；未能读取最新配置或远端快照。系统已停止依赖步骤，不生成预设成功内容或自动重试。</div><div class="form-actions"><button class="button" type="button" data-action="reset-normal">重新读取服务端状态</button></div></div>`;
    }
    if (state.previewMode === 'forbidden') {
      return `<div class="panel panel-pad"><div class="gov-callout-error"><strong>访问拒绝（403 RESOURCE_ACCESS_DENIED）</strong><br>当前主体（${esc(ROLE_LABELS[state.role])}）不具备访问 ${esc(screen.id)} 受限资源的有效授权，跨组织或越级操作已阻断。</div><div class="form-actions"><button class="button primary" type="button" data-action="reset-normal">返回正常视图</button></div></div>`;
    }
    if (state.previewMode === 'conflict') {
      if (screen.id === 'J09') {
        const hp = state.harnesses.find(item => item.id === state.selectedHarnessId);
        const changes = state.harnessEdits.get(hp.id) || {};
        const diffRows = harnessFields.filter(([key]) => key in changes).map(([key, , label]) =>
          `<tr><td>${label}</td><td>${esc(hp[key])}</td><td>${esc(changes[key]) || '未填写'}</td></tr>`);
        if ('sandboxId' in changes) {
          diffRows.push(`<tr><td>隔离沙箱 Profile</td><td>${esc(hp.sandboxId)}</td><td>${esc(changes.sandboxId)}</td></tr>`);
        }
        const rows = diffRows.join('');
        return `<section class="panel panel-pad"><div class="panel-head"><h2>核对配置版本</h2><span class="pill amber">409 版本冲突</span></div>
          <p class="muted">${esc(hp.id)} · 当前修订 ${esc(hp.revision)}。${rows ? '以下修改仍保留在编辑表单中。' : '当前没有待保存的修改。'}</p>
          ${rows ? '<div class="table-wrap"><table><thead><tr><th>参数</th><th>当前配置</th><th>我的修改</th></tr></thead><tbody>' + rows + '</tbody></table></div>' : ''}
          <div class="form-actions"><button class="button primary" type="button" data-action="reset-normal">返回配置并继续编辑</button></div></section>`;
      }
      return `<div class="panel panel-pad"><div class="gov-callout-warn"><strong>版本并发冲突（409 VERSION_CONFLICT / If-Match 校验失败）</strong><br>另一名管理员已提交更新修订，当前本地编辑内容已保留但尚未写入。请先核对服务端最新版本后再重新提交。</div><div class="form-actions"><button class="button" type="button" data-action="reset-normal">刷新服务端最新版本</button></div></div>`;
    }
    return null;
  }

  function renderJ09() {
    const hp = state.harnesses.find(item => item.id === state.selectedHarnessId) || state.harnesses[0];
    const activeCount = state.harnesses.filter(item => item.status === 'Active' || item.status === 'Canary').length;
    const passedCount = state.harnesses.filter(item => item.gate === 'Passed').length;
    const gateRate = state.harnesses.length ? Math.round((passedCount / state.harnesses.length) * 100) : 0;
    const blockedDrafts = state.harnesses.filter(item => item.gate !== 'Passed').length;
    const isImmutable = hp.status === 'Active' || hp.status === 'Disabled';
    const isCanary = hp.status === 'Canary';
    const isDraft = hp.status === 'Draft';
    return `
      <div class="metric-grid">
        <div class="metric"><div class="metric-label"><img src="assets/icons/sliders-horizontal.svg" alt=""><span>已登记 Profile</span></div><div class="metric-number">${state.harnesses.length}<small>生效 ${activeCount}</small></div></div>
        <div class="metric"><div class="metric-label"><img src="assets/icons/shield-check.svg" alt=""><span>离线门禁通过率</span></div><div class="metric-number">${gateRate}%<small>阻断草稿 ${blockedDrafts}</small></div></div>
        <div class="metric"><div class="metric-label"><img src="assets/icons/clock.svg" alt=""><span>最大执行期限</span></div><div class="metric-number">${hp.wallSec}s<small>无进展 ${hp.noProgress} 次停</small></div></div>
        <div class="metric"><div class="metric-label"><img src="assets/icons/layers.svg" alt=""><span>上下文预算上限</span></div><div class="metric-number">${hp.contextTokens.toLocaleString()}<small>Token</small></div></div>
      </div>
      <div class="gov-split section-space">
        <section class="panel">
          <div class="panel-head panel-pad" style="margin-bottom:0"><h2>HarnessProfile 版本目录</h2><button class="button primary" type="button" data-action="clone-harness">基于当前修订新建草稿</button></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>编号与名称</th><th>修订</th><th>门禁</th><th>灰度</th><th>状态</th><th>操作</th></tr></thead>
              <tbody>
                ${state.harnesses.map(item => `
                  <tr>
                    <td><button class="table-record" type="button" data-select-harness="${esc(item.id)}">${esc(item.id)} · ${esc(item.name)}</button></td>
                    <td>${esc(item.revision)}</td>
                    <td><span class="pill ${pillClass(item.gate)}">${esc(item.gate)}</span></td>
                    <td>${item.canaryPct}%</td>
                    <td><span class="pill ${pillClass(item.status)}">${esc(item.status)}</span></td>
                    <td><button class="text-button" type="button" data-select-harness="${esc(item.id)}">配置</button></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
        <aside class="panel panel-pad">
          <div class="panel-head"><h2>${esc(hp.id)} 参数与灰度控制</h2><span class="pill ${pillClass(hp.status)}">${esc(hp.status)}</span></div>
          <div class="form-grid one-column">
            ${harnessFields.map(([key, id, label, min, max]) => `<label class="field"><span>${label}</span><input type="number" required min="${min}" ${max === undefined ? '' : 'max="' + max + '"'} id="${id}" data-harness-field="${key}" value="${esc(state.harnessEdits.get(hp.id)?.[key] ?? hp[key])}" ${isImmutable || (isCanary && key !== 'canaryPct') ? 'disabled' : ''}></label>`).join('')}
            <label class="field"><span>隔离沙箱 Profile</span>
              <select id="hp-sandbox" data-harness-field="sandboxId" ${isDraft ? '' : 'disabled'}>
                ${state.sandboxes.map(sbx => `<option value="${esc(sbx.id)}" ${(state.harnessEdits.get(hp.id)?.sandboxId ?? hp.sandboxId) === sbx.id ? 'selected' : ''}>${esc(sbx.id)} (${esc(sbx.runtime)})</option>`).join('')}
              </select>
            </label>
          </div>
          <div class="form-actions">
            <button class="button" type="button" data-action="rollback-harness" ${isCanary ? '' : 'disabled title="仅灰度（Canary）修订可执行回滚"'}>回滚上一 Active</button>
            <button class="button primary" type="button" data-action="save-harness" ${isImmutable ? 'disabled title="已发布或已停用修订不可原地修改（BR31）"' : ''}>保存配置</button>
            <button class="button" type="button" data-action="publish-harness" ${hp.gate !== 'Passed' || isImmutable ? 'disabled title="离线门禁未通过或已处于终态"' : ''}>提交发布</button>
          </div>
          ${isDraft ? (() => {
            const needle = state.evalSearch.trim().toLowerCase();
            const candidates = state.offlineEvaluations.filter(ev => !needle || ev.appName.toLowerCase().includes(needle) || ev.id.toLowerCase().includes(needle));
            return `
              <div class="section-space">
                <label class="field"><span>检索离线评估</span><input type="search" id="j09-eval-search" placeholder="输入应用名称或评估编号" value="${esc(state.evalSearch)}"></label>
                ${candidates.length ? `<div class="gov-inline-list">${candidates.map(ev => `<label class="gov-rule-row"><div><input type="radio" name="j09-eval" value="${esc(ev.id)}" ${state.selectedEvalId === ev.id ? 'checked' : ''}> <strong>${esc(ev.appName)}</strong>（修订 ${esc(ev.revision)}）<div class="caption">评估编号：<code>${esc(ev.id)}</code> · 应用编号：<code>${esc(ev.appId)}</code> · 完成时间：${esc(ev.completedAt)}</div></div><span class="pill ${pillClass(ev.verdict)}">${esc(ev.verdict)}</span></label>`).join('')}</div>` : '<p class="muted">未检索到可用离线评估记录。</p>'}
                <div class="form-actions section-space"><button class="button" type="button" data-action="validate-harness" ${state.selectedEvalId ? '' : 'disabled'}>核验离线门禁</button></div>
              </div>
            `;
          })() : ''}
          ${hp.gate === 'Passed' && (hp.status === 'Active' || hp.status === 'Canary' || hp.status === 'Published') ? `
            <div class="section-space">
              <dl class="facts">
                <div><dt>已评估应用</dt><dd>库存异常处置助手（<code>APP-INV-HELPER</code>）</dd></div>
                <div><dt>评估应用修订</dt><dd>v5</dd></div>
                <div><dt>核验离线评估</dt><dd><code>EVAL-20261202-01</code>（Passed）</dd></div>
              </dl>
            </div>
          ` : ''}
          ${isImmutable ? '<p class="caption">不可变保护（BR31）：已发布或已停用修订不可原地修改，请点击“基于当前修订新建草稿”。</p>' : hp.gate !== 'Passed' ? '<p class="caption" style="color:#b42318">门禁拦截：必须先选择离线评估完成门禁核验，才允许发布该 Profile。</p>' : ''}
        </aside>
      </div>
    `;
  }

  function renderJ10() {
    const filteredHooks = state.hooks.filter(h => h.point === state.selectedHookPoint);
    const filteredLogs = state.hookLogs.filter(l => state.selectedAuditFilter === 'ALL' || l.decision === state.selectedAuditFilter);
    const isDev = state.role === 'developer';
    return `
      <div class="panel">
        <div class="panel-head panel-pad" style="margin-bottom:0">
          <h2>6 挂载点声明式 Hook 策略</h2>
          <button class="button primary" type="button" data-action="add-hook" ${state.role === 'employee' ? 'disabled' : ''}>新增规则</button>
        </div>
        <div class="panel-pad" style="padding-top:0">
          <div class="filter-tabs" role="tablist" aria-label="Hook 挂载点">
            ${HOOK_POINTS.map(pt => `<button class="tab ${pt === state.selectedHookPoint ? 'active' : ''}" type="button" data-hook-point="${esc(pt)}">${esc(pt)}</button>`).join('')}
          </div>
          <div class="gov-inline-list section-space">
            ${filteredHooks.map(h => `
              <div class="gov-rule-row" id="rule-${esc(h.id)}" tabindex="-1">
                <div>
                  <strong>${esc(h.id)} · ${esc(h.name)}</strong>
                  <div class="caption">优先级 ${h.priority} · 作用域：${esc(h.scope)} · 表达式：<code>${esc(h.expr)}</code></div>
                </div>
                <div class="actions">
                  ${h.mandatory ? '<span class="gov-lock-badge"><img src="assets/icons/lock-keyhole.svg" alt="">企业强制底线</span>' : '<span class="pill">应用模板</span>'}
                  <span class="pill ${pillClass(h.action)}">${esc(h.action)}</span>
                  <button class="button" type="button" data-toggle-hook="${esc(h.id)}" ${h.mandatory && isDev ? 'disabled title="开发者不可降级企业强制安全规则"' : ''}>${h.enabled ? '已启用' : '已停用'}</button>
                </div>
              </div>
            `).join('')}
          </div>
        </div>
      </div>
      <div class="panel section-space">
        <div class="panel-head panel-pad" style="margin-bottom:0">
          <h2>不可变拦截审计流水（HookDecisionRecord）</h2>
          <div class="actions">
            ${['ALL', 'Deny', 'Ask', 'Allow'].map(f => `<button class="tab ${state.selectedAuditFilter === f ? 'active' : ''}" type="button" data-audit-filter="${f}">${f === 'ALL' ? '全部' : f}</button>`).join('')}
          </div>
        </div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>审计号</th><th>时间</th><th>Run / Step</th><th>挂载点</th><th>规则</th><th>裁决</th><th>原因说明</th></tr></thead>
            <tbody>
              ${filteredLogs.map(log => {
                const traj = state.trajectories.find(t => t.runId === log.runId);
                return `
                <tr>
                  <td>${esc(log.id)}</td>
                  <td>${esc(log.time)}</td>
                  <td><a class="text-button" href="${esc(pageHref('J12', traj ? { record: traj.id } : {}))}">${esc(log.runId)} / ${esc(log.stepId)}</a></td>
                  <td>${esc(log.point)}</td>
                  <td>${esc(log.ruleId)}</td>
                  <td><span class="pill ${pillClass(log.decision)}">${esc(log.decision)}</span></td>
                  <td>${esc(log.reason)}</td>
                </tr>
              `;
              }).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderJ11() {
    return `
      <div class="gov-split">
        <section class="panel">
          <div class="panel-head panel-pad" style="margin-bottom:0"><h2>OSS07 隔离沙箱 Profile</h2><button class="button primary" type="button" data-action="register-sandbox">登记镜像 Profile</button></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>Profile</th><th>运行时</th><th>镜像摘要</th><th>资源配额</th><th>网络策略</th><th>超时</th></tr></thead>
              <tbody>
                ${state.sandboxes.map(sbx => `
                  <tr>
                    <td><strong>${esc(sbx.id)}</strong></td>
                    <td>${esc(sbx.runtime)}</td>
                    <td><code>${esc(sbx.digest)}</code></td>
                    <td>${esc(sbx.cpu)} / ${esc(sbx.mem)}</td>
                    <td><span class="pill green">${esc(sbx.net)}</span></td>
                    <td>${sbx.timeoutSec}s</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
        <aside class="panel panel-pad">
          <div class="panel-head"><h2>沙箱安全边界说明</h2><span class="pill blue">OSS07</span></div>
          <p class="muted">仅允许从受控启动器按固定镜像摘要拉起一次性容器。非零退出立即失败，不自动修复；目录与凭证清理失败将保留告警等待确认。</p>
        </aside>
      </div>
      <div class="panel section-space">
        <div class="panel-head panel-pad" style="margin-bottom:0"><h2>沙箱执行与销毁清理台账</h2></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>作业编号</th><th>Profile</th><th>关联 Run</th><th>启动时点</th><th>耗时</th><th>退出码</th><th>清理状态</th><th>操作</th></tr></thead>
            <tbody>
              ${state.sandboxRuns.map(job => `
                <tr>
                  <td>${esc(job.jobId)}</td>
                  <td>${esc(job.profile)}</td>
                  <td>${esc(job.runId)}</td>
                  <td>${esc(job.startedAt)}</td>
                  <td>${job.durationMs} ms</td>
                  <td>${job.exitCode}</td>
                  <td><span class="pill ${pillClass(job.cleanup)}">${esc(job.cleanup)}</span></td>
                  <td>${job.cleanup === 'CleanupFailed' ? `<button class="button danger" type="button" data-clean-sandbox="${esc(job.jobId)}">核查并强制回收</button>` : '<span class="caption">已核验</span>'}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderJ12() {
    const traj = state.trajectories.find(t => t.id === state.selectedTrajectoryId) || state.trajectories[0];
    return `
      <div class="gov-split">
        <section class="panel panel-pad">
          <div class="panel-head">
            <h2>TrajectorySnapshot 时间线</h2>
            <select id="traj-select" class="gov-state-select" aria-label="选择轨迹快照">
              ${state.trajectories.map(t => `<option value="${esc(t.id)}" ${t.id === traj.id ? 'selected' : ''}>${esc(t.id)} · ${esc(t.runId)} (${esc(t.status)})</option>`).join('')}
            </select>
          </div>
          <ol class="timeline">
            ${traj.steps.map(st => `
              <li>
                <span class="timeline-dot">${st.idx}</span>
                <div>
                  <div class="timeline-title"><strong>${esc(st.node)}</strong><span class="pill ${pillClass(st.hook.split(' ')[0])}">${esc(st.hook)}</span></div>
                  <p>${esc(st.summary)}</p>
                </div>
              </li>
            `).join('')}
          </ol>
        </section>
        <aside class="panel panel-pad">
          <div class="panel-head"><h2>确定性回放对比（REPLAY）</h2><span class="pill amber">不写入源系统</span></div>
          <div class="form-grid one-column">
            <label class="field"><span>基线修订</span><input type="text" readonly value="${esc(traj.profile)}"></label>
            <label class="field"><span>目标对比 Profile</span>
              <select id="replay-target">
                ${state.harnesses.map(h => `<option value="${esc(h.id)}" ${h.id === state.replayTargetProfile ? 'selected' : ''}>${esc(h.id)} (${esc(h.revision)})</option>`).join('')}
              </select>
            </label>
            <label class="switch-field"><span>固定历史工具观察结果（确定性对比）</span><input type="checkbox" id="replay-fixed" ${state.replayFixedTools ? 'checked' : ''}></label>
          </div>
          <div class="form-actions">
            <button class="button primary" type="button" data-action="run-replay">执行回放并生成 Diff</button>
          </div>
        </aside>
      </div>
      ${state.replayResult ? `
        <div class="panel panel-pad section-space">
          <div class="panel-head"><h2>回放结果对比（${esc(state.replayResult.base)} → ${esc(state.replayResult.target)}）</h2><span class="pill green">REPLAY 完成</span></div>
          <div class="gov-diff-grid">
            <div class="gov-diff-box"><strong>基线快照（${esc(state.replayResult.base)}）</strong><div class="gov-diff-row gov-diff-del">- Token 消耗: ${traj.tokens} · 轮次上限: 8</div><div class="gov-diff-row">步骤 3: stage_ontology_action → Ask (HK-004)</div></div>
            <div class="gov-diff-box"><strong>回放输出（${esc(state.replayResult.target)}）</strong><div class="gov-diff-row gov-diff-add">+ Token 消耗: ${Math.max(1200, traj.tokens - 430)} (-430) · 轮次上限: 10</div><div class="gov-diff-row gov-diff-mod">~ 固定工具观察: 复验源对象版本与单位一致，零外部写入</div></div>
          </div>
        </div>
      ` : ''}
    `;
  }

  function renderJ13() {
    const passedProfiles = state.harnesses.filter(h => h.gate === 'Passed').length;
    const totalUsedTokens = state.evalRules.reduce((sum, r) => sum + (r.usedTokens || 0), 0);
    return `
      <div class="metric-grid">
        <div class="metric"><div class="metric-label"><img src="assets/icons/shield-check.svg" alt=""><span>离线门禁通过</span></div><div class="metric-number">${passedProfiles} / ${state.harnesses.length}<small>发布门禁</small></div></div>
        <div class="metric"><div class="metric-label"><img src="assets/icons/chart-no-axes-combined.svg" alt=""><span>在线抽样规则</span></div><div class="metric-number">${state.evalRules.filter(r => r.enabled).length}<small>异步队列</small></div></div>
        <div class="metric"><div class="metric-label"><img src="assets/icons/file-text.svg" alt=""><span>待审核脱敏样本</span></div><div class="metric-number">${state.candidates.filter(c => c.status === 'SanitizedCandidate').length}<small>需人工批复</small></div></div>
        <div class="metric"><div class="metric-label"><img src="assets/icons/coins.svg" alt=""><span>今日在线评估消耗</span></div><div class="metric-number">${(totalUsedTokens / 1000).toFixed(1)}K<small>Token 硬上限内</small></div></div>
      </div>
      <div class="panel section-space">
        <div class="panel-head panel-pad" style="margin-bottom:0"><h2>OnlineEvalRule 在线抽样与每日预算硬上限</h2></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>规则编号</th><th>应用</th><th>抽样率</th><th>每日 Token 上限</th><th>今日已用</th><th>状态</th><th>操作</th></tr></thead>
            <tbody>
              ${state.evalRules.map(r => `
                <tr id="rule-${esc(r.id)}" tabindex="-1">
                  <td>${esc(r.id)}</td>
                  <td>${esc(r.app)}</td>
                  <td>${esc(r.sampleRate)}</td>
                  <td>${r.dailyBudgetTokens.toLocaleString()}</td>
                  <td>${r.usedTokens.toLocaleString()}</td>
                  <td><span class="pill ${r.enabled ? 'green' : 'amber'}">${r.enabled ? 'Running' : 'Paused'}</span></td>
                  <td><button class="button" type="button" data-toggle-eval="${esc(r.id)}">${r.enabled ? '暂停抽样' : '恢复抽样'}</button></td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
      <div class="panel panel-pad section-space">
        <div class="panel-head"><h2>低分轨迹脱敏回流审核（SanitizedCandidate）</h2><span class="pill amber">禁止自动覆盖已发布数据集</span></div>
        ${state.candidates.map(c => `
          <div class="gov-item-card">
            <div class="gov-item-head">
              <strong>${esc(c.id)} · 来源 ${esc(c.runId)}（评分 ${esc(c.score)}）</strong>
              <span class="pill ${pillClass(c.status === 'ApprovedForDataset' ? 'Passed' : 'Pending')}">${esc(c.status)}</span>
            </div>
            <p class="muted" style="margin:0">${esc(c.reason)}</p>
            <div class="gov-code-pre">脱敏输入摘要：${esc(c.rawPreview)}
目标数据集：${esc(c.dataset)}</div>
            <label class="field"><span>期望标准行为</span><textarea id="cand-expected-${esc(c.id)}" data-candidate="${esc(c.id)}" rows="2" required ${c.status === 'SanitizedCandidate' ? '' : 'readonly'}>${esc(c.expectedOutput)}</textarea></label>
            <div class="form-actions" style="margin-top:8px">
              ${c.status === 'ApprovedForDataset' ? `<a class="text-button" href="#J13?draft=${encodeURIComponent(c.id)}">查看数据集草稿</a>` : ''}
              <button class="button" type="button" data-reject-cand="${esc(c.id)}" ${c.status !== 'SanitizedCandidate' ? 'disabled' : ''}>驳回样本</button>
              <button class="button primary" type="button" data-approve-cand="${esc(c.id)}" ${c.status !== 'SanitizedCandidate' ? 'disabled' : ''}>批准并生成数据集新草稿</button>
            </div>
          </div>
        `).join('')}
      </div>
    `;
  }

  function renderN17() {
    const obj = state.ontologyObjects.find(o => o.id === state.selectedOntologyId) || state.ontologyObjects[0];
    return `
      <div class="gov-split">
        <section class="panel">
          <div class="panel-head panel-pad" style="margin-bottom:0">
            <h2>强类型本体对象与兼容目录</h2>
            <div class="actions">
              <button class="button" type="button" data-action="export-ontology">导出 OntologyPack</button>
              <button class="button primary" type="button" data-action="import-ontology">导入行业本体包</button>
            </div>
          </div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>对象标识</th><th>名称</th><th>模式</th><th>多态接口</th><th>修订</th></tr></thead>
              <tbody>
                ${state.ontologyObjects.map(o => `
                  <tr>
                    <td><button class="table-record" type="button" data-select-obj="${esc(o.id)}">${esc(o.id)}</button></td>
                    <td>${esc(o.name)}</td>
                    <td><span class="pill ${o.mode === 'StrongTyped' ? 'green' : 'amber'}">${esc(o.mode)}</span></td>
                    <td>${o.interfaces.length ? esc(o.interfaces.join(', ')) : '无（0142 只读兼容）'}</td>
                    <td>${esc(o.revision)}</td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
        <aside class="panel panel-pad">
          <div class="panel-head"><h2>${esc(obj.name)} 属性规范</h2><span class="pill ${obj.mode === 'StrongTyped' ? 'green' : 'amber'}">${esc(obj.revision)}</span></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>字段名</th><th>数据类型</th><th>单位</th><th>主键</th><th>敏感分级</th><th>来源映射</th></tr></thead>
              <tbody>
                ${obj.fields.map(f => `
                  <tr>
                    <td><code>${esc(f.name)}</code></td>
                    <td>${esc(f.type)}</td>
                    <td>${esc(f.unit)}</td>
                    <td>${f.pk ? '是' : '否'}</td>
                    <td><span class="pill ${f.sensitivity === 'CONFIDENTIAL' ? 'red' : 'blue'}">${esc(f.sensitivity)}</span></td>
                    <td><code>${esc(f.sourceCol)}</code></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
          <div class="form-actions">
            <button class="button" type="button" data-action="add-ontology-field" ${obj.mode !== 'StrongTyped' ? 'disabled' : ''}>新增强类型属性</button>
            <button class="button" type="button" data-action="add-field-check" ${obj.mode !== 'StrongTyped' ? 'disabled' : ''}>校验结构与单位</button>
          </div>
        </aside>
      </div>
    `;
  }

  function renderN18() {
    const persona = state.selectedSimPersona;
    const batch = state.ontologyObjects[0];
    const markingAllowed = (fieldName, sensitivity) => {
      const rule = state.markings.find(m => m.target === 'StockBatch.' + fieldName);
      if (rule) return rule.allowedPersonas.includes(persona);
      if (sensitivity === 'CONFIDENTIAL') return persona === 'SOUTH_SUPPLY';
      if (sensitivity === 'ORG_SCOPED') return persona === 'SOUTH_SUPPLY' || persona === 'EAST_MANAGER';
      return true;
    };
    const visibleFields = batch.fields.filter(f => markingAllowed(f.name, f.sensitivity));
    const hiddenFields = batch.fields.filter(f => !visibleFields.includes(f));
    const crossLinkAllowed = persona === 'SOUTH_SUPPLY';
    return `
      <div class="gov-split">
        <section class="panel">
          <div class="panel-head panel-pad" style="margin-bottom:0"><h2>SecurityMarking 规则矩阵</h2><span class="pill green">已下推至查询与 ContextBuilder</span></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>标记</th><th>目标作用域</th><th>级别</th><th>授权条件</th><th>越权处理策略</th></tr></thead>
              <tbody>
                ${state.markings.map(m => `
                  <tr>
                    <td><strong>${esc(m.id)}</strong></td>
                    <td><code>${esc(m.target)}</code></td>
                    <td>${esc(m.scope)}</td>
                    <td>${esc(m.rule)}</td>
                    <td><span class="pill ${m.policy.includes('拒绝') ? 'red' : 'amber'}">${esc(m.policy)}</span></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
        <aside class="panel panel-pad">
          <div class="panel-head"><h2>权限越权只读试算</h2><span class="pill blue">仅预览不写入</span></div>
          <label class="field"><span>模拟访问身份</span>
            <select id="sim-persona">
              <option value="SOUTH_SUPPLY" ${persona === 'SOUTH_SUPPLY' ? 'selected' : ''}>华南供应链经理（具备机密成本权限）</option>
              <option value="EAST_MANAGER" ${persona === 'EAST_MANAGER' ? 'selected' : ''}>华东门店店长（仅本店常规库存）</option>
              <option value="CLERK" ${persona === 'CLERK' ? 'selected' : ''}>普通门店店员（受限基础查询）</option>
            </select>
          </label>
          <div class="section-space">
            <h3>可见字段（${visibleFields.length}/${batch.fields.length}）</h3>
            <div class="gov-code-pre">${visibleFields.map(f => f.name + ' (' + f.type + ')').join('\n')}</div>
          </div>
          <div class="section-space">
            <h3>安全拦截结果</h3>
            ${hiddenFields.length ? `<div class="gov-callout-warn">已自动剔除受限属性：${hiddenFields.map(f => f.name).join(', ')}（MARKING_REDACTED）</div>` : '<div class="saved-status"><img src="assets/icons/shield-check.svg" alt="">当前角色可读取全部授权字段</div>'}
            <div class="section-space ${crossLinkAllowed ? 'saved-status' : 'gov-callout-error'}">${crossLinkAllowed ? '多跳关系 Store → StockBatch：允许遍历（本区范围）' : '多跳关系 Store → StockBatch（跨区）：返回 403 ONTOLOGY_SCOPE_DENIED 并截断路径'}</div>
          </div>
        </aside>
      </div>
    `;
  }

  function renderN19() {
    const blocked = state.lineageBreakingActive;
    const selectedNode = state.lineageNodes.find(n => n.id === state.selectedLineageId) || state.lineageNodes[2];
    const cols = ['0 · 数据源', '1 · 数据产品', '2 · 强类型本体', '3 · AI 插件包', '4 · 上线应用'];
    return `
      <div class="panel panel-pad">
        <div class="panel-head">
          <h2>全链路血缘与变更阻断画布（LogicFlow 拓扑）</h2>
          <div class="actions">
            <button class="button ${blocked ? '' : 'danger'}" type="button" data-action="toggle-breaking-change">${blocked ? '执行复验并解除阻断' : '模拟上游破坏性变更'}</button>
          </div>
        </div>
        <div class="gov-lineage-canvas" role="region" aria-label="血缘依赖画布">
          ${cols.map((colTitle, colIdx) => `
            <div class="gov-lineage-col">
              <div class="gov-lineage-col-title">${esc(colTitle)}</div>
              ${state.lineageNodes.filter(n => n.col === colIdx).map(n => {
                const isBlockedNode = blocked && colIdx >= 3;
                const isSourceNode = blocked && colIdx === 2;
                return `
                  <button type="button" class="gov-lineage-node ${n.id === selectedNode.id ? 'selected' : ''} ${isBlockedNode ? 'is-blocked' : ''} ${isSourceNode ? 'is-source' : ''}" data-select-lineage="${esc(n.id)}">
                    <strong>${esc(n.title)}</strong>
                    <small>${esc(n.sub)}</small>
                    ${isBlockedNode ? '<span class="pill red">REVALIDATION_REQUIRED</span>' : '<span class="pill green">依赖有效</span>'}
                  </button>
                `;
              }).join('')}
            </div>
          `).join('')}
        </div>
        <div class="section-space gov-split">
          <div class="gov-item-card">
            <strong>选中节点：${esc(selectedNode.title)}（${esc(selectedNode.id)}）</strong>
            <span class="caption">类型：${esc(selectedNode.kind)} · 状态：${blocked && selectedNode.col >= 3 ? '已阻断新版本发布，等待上游适配复验' : '依赖摘要校验正常'}</span>
          </div>
          <div class="gov-item-card">
            <strong>影响阻断门禁状态</strong>
            <span class="caption">${blocked ? '检测到 StockBatch 删除关键字段或更改单位：PLG-INV-STARTER 与库存异常助手已自动标记 REVALIDATION_REQUIRED 并禁止发布。' : '当前无未复验的破坏性变更，所有下游插件与应用可正常发布。'}</span>
          </div>
        </div>
      </div>
    `;
  }

  function renderN20() {
    const proposals = visibleProposals();
    const p = proposals.find(item => item.id === state.selectedProposalId);
    if (!p) return '<section class="panel panel-pad"><h2>当前岗位无法查看此提案</h2></section>';
    const canDecide = p.approver === SenlyExperienceV3.role().person;
    const versionMismatch = p.stagedVer !== p.currentVer;
    return `
      <div class="gov-split">
        <section class="panel">
          <div class="panel-head panel-pad" style="margin-bottom:0"><h2>ActionProposal 暂存写回队列</h2><span class="pill blue">CP25 + CP03</span></div>
          <div class="table-wrap">
            <table>
              <thead><tr><th>提案号</th><th>动作类型</th><th>目标对象</th><th>提案版本 / 当前版本</th><th>状态</th></tr></thead>
              <tbody>
                ${proposals.map(item => `
                  <tr>
                    <td><button class="table-record" type="button" data-select-proposal="${esc(item.id)}">${esc(item.id)}</button></td>
                    <td><code>${esc(item.action)}</code></td>
                    <td>${esc(item.target)}</td>
                    <td>${esc(item.stagedVer)} / ${esc(item.currentVer)}</td>
                    <td><span class="pill ${pillClass(item.state)}">${esc(item.state)}</span></td>
                  </tr>
                `).join('')}
              </tbody>
            </table>
          </div>
        </section>
        <aside class="panel panel-pad">
          <div class="panel-head"><h2>${esc(p.id)} 提案核验与执行</h2><span class="pill ${pillClass(p.state)}">${esc(p.state)}</span></div>
          <dl class="facts">
            <div><dt>操作对象</dt><dd>${esc(p.target)}</dd></div>
            <div><dt>拟执行动作</dt><dd>${esc(p.action === 'freeze_expiry_batch' ? '暂扣库存批次' : p.action === 'create_transfer_proposal' ? '调拨库存批次' : '补货建单')}（<code>${esc(p.action)}</code>）</dd></div>
            <div><dt>预期影响</dt><dd>${p.action === 'freeze_expiry_batch' ? '批准后将经 CP03 向源系统提交库存暂扣指令。' : '批准后将经 CP03 向源系统提交业务写回指令。'}</dd></div>
          </dl>
          ${versionMismatch ? `<div class="gov-callout-error section-space">源版本已更新（提案锁定 ${esc(p.stagedVer)}，当前最新 ${esc(p.currentVer)}），当前阻止批准。</div>` : ''}
          ${p.state !== 'ApprovalPending' && p.receipt ? `<p class="gov-callout-warn section-space">${esc(p.receipt)}</p>` : ''}
          <div class="form-actions section-space">
            ${p.state === 'Unknown' ? '<button class="button primary" type="button" data-action="query-unknown-proposal">核查原单据</button>' : ''}
            ${canDecide && p.state === 'ApprovalPending' ? `<button class="button" type="button" data-decide-proposal="Rejected">退回提案</button><button class="button primary" type="button" data-decide-proposal="Verified" ${versionMismatch ? 'disabled' : ''}>${p.action === 'freeze_expiry_batch' ? '批准暂扣此批次' : p.action === 'create_transfer_proposal' ? '批准调拨此批次' : '批准执行'}</button>` : ''}
            ${canDecide && versionMismatch ? '<button class="button" type="button" data-action="restage-proposal">按当前 v2 重新暂存</button>' : ''}
          </div>
          <details class="section-space">
            <summary>技术详情（版本、参数摘要、JSON 与原始回执）</summary>
            <dl class="facts section-space">
              <div><dt>动作与目标</dt><dd>${esc(p.action)} · ${esc(p.target)}</dd></div>
              <div><dt>源对象版本校验</dt><dd>${esc(p.stagedVer)} vs 当前 ${esc(p.currentVer)}（${versionMismatch ? '已漂移失配' : '一致'}）</dd></div>
              <div><dt>前置规则检查</dt><dd>${esc(p.precheck)}</dd></div>
              <div><dt>回执与追踪</dt><dd>${esc(p.receipt)}</dd></div>
            </dl>
            <div class="section-space"><div class="gov-code-pre">${esc(p.params)}</div></div>
          </details>
        </aside>
      </div>
    `;
  }

  function renderT15() {
    const tabs = state.role === 'employee'
      ? [['ALL', '全部插件'], ['StarterPack', '内置 Starter Pack'], ['OrgPrivate', '组织私有']]
      : [['ALL', '全部插件'], ['StarterPack', '内置 Starter Pack'], ['OrgPrivate', '组织私有'], ['PendingReview', '待审核']];
    const activeTab = tabs.some(([k]) => k === state.marketTab) ? state.marketTab : 'ALL';
    const list = state.plugins.filter(p => {
      const catOk = activeTab === 'ALL' || p.category === activeTab;
      const q = state.marketSearch.trim().toLowerCase();
      const qOk = !q || p.name.toLowerCase().includes(q) || p.id.toLowerCase().includes(q);
      return catOk && qOk && (state.role !== 'employee' || p.status === 'Published');
    });
    return `
      <div class="toolbar">
        <div class="filter-tabs">
          ${tabs.map(([k, label]) => `<button class="tab ${activeTab === k ? 'active' : ''}" type="button" data-market-tab="${k}">${label}</button>`).join('')}
        </div>
        <label class="search-field"><img src="assets/icons/search.svg" alt=""><input id="market-search" aria-label="搜索插件名称或编号" type="search" placeholder="搜索插件名称或编号" value="${esc(state.marketSearch)}"></label>
      </div>
        <section class="cards gov-plugin-cards">
          ${list.length ? '' : '<p class="muted">没有匹配的插件，请调整名称或分类。</p>'}
          ${list.map(p => `
            <article class="app-card">
              <div class="card-top"><span class="icon-tile"><img src="assets/icons/package.svg" alt=""></span><span class="pill ${pillClass(p.status)}">${esc(p.status)}</span></div>
              <h2>${esc(p.name)}</h2>
              <p>可见范围：${esc(p.visibility)} · 本体依赖：${esc(p.ontologyDeps.join(', '))}</p>
              <div class="app-meta"><span>${esc(p.id)}</span><span>${esc(p.version)}</span></div>
              <footer><span>${esc(p.digest)}</span><button class="text-button" type="button" data-select-plugin="${esc(p.id)}">查看清单</button></footer>
            </article>
          `).join('')}
        </section>
    `;
  }

  function openManifest(plugin) {
    const canInstall = state.role !== 'employee' && plugin.status === 'Published';
    const footerActions = state.role !== 'employee'
      ? `<div class="form-actions"><a class="button" href="${esc(pageHref('T16'))}">前往安全扫描</a><button class="button primary" data-action="install-from-market" ${canInstall ? '' : 'disabled'}>按组织安装</button></div>`
      : '';
    openDialog(plugin.name + ' 清单详情', `
      <dl class="facts"><div><dt>插件编号</dt><dd>${esc(plugin.id)}</dd></div><div><dt>版本</dt><dd>${esc(plugin.version)}</dd></div>
      <div><dt>审核状态</dt><dd><span class="pill ${pillClass(plugin.status)}">${esc(plugin.status)}</span></dd></div><div><dt>可见范围</dt><dd>${esc(plugin.visibility)}</dd></div></dl>
      <h3 class="section-space">清单内容</h3>
      <div class="gov-inline-list">${plugin.contents.map(item => '<div class="gov-rule-row"><span>' + esc(item) + '</span><span class="pill">固定修订</span></div>').join('')}</div>
      ${footerActions}`, true);
    const dialog = document.getElementById('dialog');
    dialog.querySelector('[data-action="install-from-market"]')?.addEventListener('click', () => {
      if (canInstall) location.hash = pageHref('T17');
    });
  }

  function renderT16() {
    const plg = state.plugins.find(p => p.id === 'PLG-NEW-ERP');
    const blockedCount = state.scanIssues.filter(i => !i.fixed).length;
    const isAdmin = state.role === 'governance';
    const isPublished = plg?.status === 'Published';
    const statusLabel = isPublished ? 'Published' : blockedCount ? 'ScanFailed' : 'ReviewPending';
    return `
      <div class="gov-split">
        <section class="panel panel-pad">
          <div class="panel-head"><h2>PluginManifest 打包与静态安全扫描</h2><span class="pill ${pillClass(statusLabel)}">${esc(statusLabel)}</span></div>
          <div class="gov-inline-list">
            ${state.scanIssues.map(issue => `
              <div class="gov-rule-row">
                <div>
                  <strong>${esc(issue.id)} · ${esc(issue.rule)}</strong>
                  <div class="caption">位置：<code>${esc(issue.target)}</code> · ${esc(issue.detail)}</div>
                </div>
                <span class="pill ${issue.fixed ? 'green' : 'red'}">${issue.fixed ? 'PASS' : 'BLOCKING'}</span>
              </div>
            `).join('')}
          </div>
          <div class="form-actions">
            <button class="button" type="button" data-action="fix-scan-issues" ${blockedCount === 0 || isPublished ? 'disabled' : ''}>应用安全修复并重扫</button>
            <button class="button primary" type="button" data-action="approve-plugin" ${blockedCount > 0 || isPublished ? 'disabled' : ''}>${isPublished ? '已签核上架私有注册中心' : isAdmin ? '独立安全签核上架' : '提交安全审核（提交人不可自审）'}</button>
          </div>
        </section>
        <aside class="panel panel-pad">
          <div class="panel-head"><h2>RFC8785 清单摘要与签名</h2><span class="pill blue">CP05</span></div>
          <div class="gov-code-pre">{
  "plugin_id": "PLG-NEW-ERP",
  "version": "0.9.0-rc1",
  "entrypoint": "SKILL.md",
  "ontology_deps": ["Product@v2.0"],
  "outbound_allowlist": ["https://erp.internal.example/api"],
  "digest": "sha256:4f91a2e8..."
}</div>
        </aside>
      </div>
    `;
  }

  function renderT17() {
    const receipt = readRecord('emergency');
    const orgReceipt = readRecord('emergency.org');
    const activeReceipt = receipt || orgReceipt;
    const canOperate = state.role === 'governance' && !activeReceipt;
    const canOrgDisable = state.role === 'governance' && !activeReceipt;
    const canGlobalDisable = state.role === 'governance' && !receipt;
    return `
      <div class="panel">
        <div class="panel-head panel-pad" style="margin-bottom:0">
          <h2>插件安装灰度与全域紧急熔断控制台</h2>
          <div class="actions">
            <button class="button" type="button" data-action="install-plugin" ${canOperate ? '' : 'disabled'}>按组织安装插件</button>
            <button class="button danger" type="button" data-action="emergency-disable-org" ${canOrgDisable ? '' : 'disabled'}>停用本组织全部插件调用</button>
            <button class="button danger" type="button" data-action="emergency-disable-all" ${canGlobalDisable ? '' : 'disabled'}>全域紧急停用</button>
          </div>
        </div>
        ${activeReceipt ? `<p class="panel-pad gov-callout-warn">${receipt ? '已全域停用' : '已停用当前组织'} · ${esc(activeReceipt.actor)} · <time datetime="${esc(activeReceipt.time)}">${esc(new Date(activeReceipt.time).toLocaleString('zh-CN'))}</time><br>停用原因：${esc(activeReceipt.reason)}</p>` : state.role !== 'governance' ? '<p class="panel-pad caption">仅平台治理管理员可以执行安装变更与停用操作。</p>' : ''}
        <div class="table-wrap">
          <table>
            <thead><tr><th>安装号</th><th>插件包</th><th>目标组织</th><th>安装版本</th><th>灰度比例</th><th>回滚指针</th><th>运行状态</th><th>操作</th></tr></thead>
            <tbody>
              ${state.installations.map(inst => `
                <tr>
                  <td>${esc(inst.id)}</td>
                  <td>${esc(inst.pluginId)}</td>
                  <td>${esc(inst.org)}</td>
                  <td>${esc(inst.version)} (rev ${inst.revision})</td>
                  <td>${esc(inst.canary)}</td>
                  <td>${esc(inst.rollbackTo)}</td>
                  <td><span class="pill ${pillClass(inst.state)}">${esc(inst.state)}</span></td>
                  <td>${inst.state === 'DriftBlocked' ? `<a class="text-button" href="${esc(pageHref('T18', { installation_id: inst.id }))}">查看阻断</a>` : inst.state === 'Active' ? `<div class="actions"><button class="button" type="button" data-adjust-canary="${esc(inst.id)}" ${canOperate ? '' : 'disabled'}>调整灰度</button><button class="button" type="button" data-rollback-install="${esc(inst.id)}" ${canOperate ? '' : 'disabled'}>回滚</button></div>` : '已停用'}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderT18() {
    const instId = state.driftInstallationId;
    const recId = state.driftRecordParam || state.selectedDriftId;
    const candidates = instId ? state.drifts.filter(item => item.installationId === instId) : state.drifts;
    if (instId && candidates.length > 1 && !state.driftRecordParam) {
      return `
        <div class="panel panel-pad">
          <div class="panel-head"><h2>选择待重审的 MCP 阻断记录</h2><span class="pill blue">${candidates.length} 条记录</span></div>
          <p class="muted">安装记录 <code>${esc(instId)}</code> 存在多条能力变更记录，请先选择一条后再进行签核或吊销。</p>
          <div class="table-wrap section-space"><table>
            <thead><tr><th>MCP 服务</th><th>变更类型</th><th>发现时间</th><th>状态</th><th>操作</th></tr></thead>
            <tbody>${candidates.map(item => `<tr><td>${esc(item.mcpService)}</td><td>${esc(item.kind)}</td><td>${esc(item.detectedAt)}</td><td><span class="pill ${pillClass(item.status)}">${esc(item.status)}</span></td><td><button class="button" type="button" data-select-drift="${esc(item.id)}">选择记录</button></td></tr>`).join('')}</tbody>
          </table></div>
        </div>
      `;
    }
    const drift = recId ? candidates.find(item => item.id === recId) : (instId ? (candidates.length === 1 ? candidates[0] : null) : candidates[0]);
    if (!drift) {
      return '<div class="panel panel-pad"><h2>当前阻断记录不可处理</h2><p class="muted">指定阻断记录不存在、与所选安装记录不匹配或当前权限不可访问。</p></div>';
    }
    const isAdmin = state.role === 'governance';
    const emergency = readRecord('emergency');
    const isRevoked = drift.status === 'EmergencyDisabled';
    return `
      <div class="panel panel-pad">
        <div class="panel-head">
          <h2>MCP 能力漂移比对与重审（${esc(drift.id)}）</h2>
          <span class="pill ${pillClass(drift.status)}">${esc(drift.status)}</span>
        </div>
        ${emergency ? `<div class="gov-callout-warn section-space">当前全域紧急停用生效中（操作人：${esc(emergency.actor)}），签核新基线仅更新摘要，不恢复调用。</div>` : ''}
        <dl class="facts">
          <div><dt>MCP 服务与插件</dt><dd>${esc(drift.mcpService)} · ${esc(drift.pluginId)}</dd></div>
          <div><dt>安装编号</dt><dd>${esc(drift.installationId)}</dd></div>
          <div><dt>漂移类型与发现时间</dt><dd>${esc(drift.kind)} · ${esc(drift.detectedAt)}</dd></div>
        </dl>
        <div class="gov-diff-grid section-space">
          <div class="gov-diff-box"><strong>已审核基线快照</strong><div class="gov-diff-row">${esc(drift.baselineDigest)}</div></div>
          <div class="gov-diff-box"><strong>远端实时发现快照</strong><div class="gov-diff-row gov-diff-del">${esc(drift.remoteDigest)}（摘要不匹配）</div></div>
        </div>
        <div class="section-space">
          <h3>字段级差异详情</h3>
          ${drift.diffs.map(d => `<div class="gov-diff-row ${d.type === 'add' ? 'gov-diff-add' : d.type === 'del' ? 'gov-diff-del' : 'gov-diff-mod'}">${esc(d.text)}</div>`).join('')}
        </div>
        <div class="form-actions">
          <button class="button danger" type="button" data-action="revoke-drift" ${!isAdmin || isRevoked ? 'disabled title="仅安全管理员可裁决或已处于吊销终态"' : ''}>维持阻断并吊销</button>
          <button class="button primary" type="button" data-action="approve-drift" ${!isAdmin || drift.status === 'Active' || isRevoked ? 'disabled title="仅安全管理员可签核非吊销漂移基线"' : ''}>签核新基线并恢复 Active</button>
        </div>
        ${!isAdmin ? '<p class="caption">权限隔离：开发角色仅可查看漂移 Diff，须切换管理与安全工作台后由管理员签核恢复。</p>' : ''}
      </div>
    `;
  }

  function renderT19() {
    return `
      <div class="gov-split">
        <section class="panel panel-pad">
          <div class="panel-head"><h2>CredentialBrokerBinding（OAuth 2.1 On-Behalf-Of）</h2><span class="pill green">密钥只写不回显</span></div>
          <div class="form-grid one-column">
            <label class="field"><span>目标插件</span><input type="text" readonly value="${esc(state.selectedCredentialPlugin)}"></label>
            <label class="field"><span>IdP Token 端点</span><input type="url" id="oauth-endpoint" value="https://idp.example.internal/oauth2/token"></label>
            <label class="field"><span>委托 Scope（最小权限）</span><input type="text" id="oauth-scope" value="wms.inventory.read wms.transfer.write"></label>
            <div class="field"><span>Client Secret（仅写入服务端托管）</span><div class="gov-secret-box"><input type="password" id="oauth-secret" placeholder="输入新密钥以覆盖（不从服务端回传明文）" value=""><span class="pill">${esc(state.secretSavedMask)}</span></div></div>
          </div>
          <div class="form-actions">
            <button class="button" type="button" data-action="test-oauth">受控换票连通测试</button>
            <button class="button primary" type="button" data-action="save-oauth">保存加密凭据引用</button>
          </div>
        </section>
        <aside class="panel panel-pad">
          <div class="panel-head"><h2>凭据安全红线</h2><span class="pill blue">BR42</span></div>
          <p class="muted">浏览器与模型接口永远不回传明文 Secret 或上游 OAuth 令牌。员工换票失败或离职撤权时立即拒绝出站，并保留审计记录。</p>
        </aside>
      </div>
      <div class="panel section-space">
        <div class="panel-head panel-pad" style="margin-bottom:0"><h2>插件维度运行观测与熔断状态</h2></div>
        <div class="table-wrap">
          <table>
            <thead><tr><th>插件编号</th><th>调用总量</th><th>P95 时延</th><th>错误率</th><th>Hook 拦截率</th><th>委托失败</th><th>熔断器</th></tr></thead>
            <tbody>
              ${state.observability.map(obs => `
                <tr>
                  <td><strong>${esc(obs.pluginId)}</strong></td>
                  <td>${obs.calls.toLocaleString()}</td>
                  <td>${obs.p95Ms} ms</td>
                  <td>${esc(obs.errorRate)}</td>
                  <td>${esc(obs.hookDenyRate)}</td>
                  <td>${obs.oauthFail}</td>
                  <td>${readRecord('emergency') ? '<span class="pill red">全域停用</span>' : `<span class="pill ${pillClass(obs.circuit)}">${esc(obs.circuit)}</span>`}</td>
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  const RENDERERS = {
    J09: renderJ09, J10: renderJ10, J11: renderJ11, J12: renderJ12, J13: renderJ13,
    N17: renderN17, N18: renderN18, N19: renderN19, N20: renderN20,
    T15: renderT15, T16: renderT16, T17: renderT17, T18: renderT18, T19: renderT19
  };

  function bindEvents() {
    document.querySelectorAll('[data-harness-field]').forEach(input => {
      const evt = input.tagName === 'SELECT' ? 'change' : 'input';
      input.addEventListener(evt, () => {
        const hp = state.harnesses.find(item => item.id === state.selectedHarnessId);
        if (!hp) return;
        const edits = state.harnessEdits.get(hp.id) || {};
        const key = input.dataset.harnessField;
        if (input.value === String(hp[key])) delete edits[key];
        else edits[key] = input.value;
        state.harnessEdits.set(hp.id, edits);
      });
    });
    document.querySelectorAll('[data-select-harness]').forEach(btn => {
      btn.addEventListener('click', () => { state.selectedHarnessId = btn.dataset.selectHarness; selectRecord(btn.dataset.selectHarness); render(); });
    });
    document.querySelector('[data-action="save-harness"]')?.addEventListener('click', () => {
      const hp = state.harnesses.find(i => i.id === state.selectedHarnessId);
      if (!hp || hp.status === 'Active' || hp.status === 'Disabled') return;
      const inputs = Array.from(document.querySelectorAll('[data-harness-field]'));
      if (inputs.some(input => !input.disabled && !input.reportValidity())) return;
      for (const input of inputs) {
        if (input.disabled) continue;
        const key = input.dataset.harnessField;
        hp[key] = input.type === 'number' ? input.valueAsNumber : input.value;
      }
      state.harnessEdits.delete(hp.id);
      writeRecord('harnesses', state.harnesses);
      toast('已保存当前配置');
      render();
    });
    document.querySelector('[data-action="clone-harness"]')?.addEventListener('click', () => {
      const source = state.harnesses.find(i => i.id === state.selectedHarnessId) || state.harnesses[0];
      const n = state.harnesses.length + 1;
      const newId = `HP-CUSTOM-V${n}`;
      state.harnesses.push({
        id: newId,
        name: `${source.id} 派生草稿 #${n}`,
        revision: `${n}.0.0-draft`,
        status: 'Draft',
        gate: 'Pending',
        canaryPct: 0,
        apps: 0,
        maxTurns: source.maxTurns,
        maxTools: source.maxTools,
        wallSec: source.wallSec,
        noProgress: source.noProgress,
        contextTokens: source.contextTokens,
        sandboxId: source.sandboxId
      });
      state.selectedHarnessId = newId;
      selectRecord(newId);
      writeRecord('harnesses', state.harnesses);
      toast(`已基于 ${source.id} 创建新草稿 ${newId}`);
      render();
    });
    document.querySelector('[data-action="rollback-harness"]')?.addEventListener('click', () => {
      const hp = state.harnesses.find(i => i.id === state.selectedHarnessId);
      if (!hp || hp.status !== 'Canary') return;
      hp.canaryPct = 0;
      hp.status = 'Disabled';
      state.harnessEdits.delete(hp.id);
      writeRecord('harnesses', state.harnesses);
      toast('已将后续新建 Run 回滚至上一 Active 修订');
      render();
    });
    document.getElementById('j09-eval-search')?.addEventListener('input', e => {
      state.evalSearch = e.target.value;
      const pos = e.target.selectionStart;
      render();
      const el = document.getElementById('j09-eval-search');
      if (el) { el.focus(); el.setSelectionRange(pos, pos); }
    });
    document.querySelectorAll('input[name="j09-eval"]').forEach(radio => {
      radio.addEventListener('change', e => { state.selectedEvalId = e.target.value; });
    });
    document.querySelector('[data-action="validate-harness"]')?.addEventListener('click', () => {
      const hp = state.harnesses.find(i => i.id === state.selectedHarnessId);
      const ev = state.offlineEvaluations.find(item => item.id === state.selectedEvalId);
      if (!hp || !ev) return;
      hp.gate = ev.verdict === 'Passed' ? 'Passed' : 'Failed';
      writeRecord('harnesses', state.harnesses);
      toast(hp.gate === 'Passed' ? `${hp.id} 已通过离线门禁核验` : '所选离线评估未通过，不能发布');
      render();
    });
    document.querySelector('[data-action="publish-harness"]')?.addEventListener('click', () => {
      const hp = state.harnesses.find(i => i.id === state.selectedHarnessId);
      if (hp && hp.gate === 'Passed' && (hp.status === 'Draft' || hp.status === 'Canary')) {
        hp.status = 'Active';
        hp.canaryPct = 100;
        writeRecord('harnesses', state.harnesses);
        toast(`${hp.id} 已发布激活`);
        render();
      }
    });
    document.querySelectorAll('[data-hook-point]').forEach(btn => {
      btn.addEventListener('click', () => { state.selectedHookPoint = btn.dataset.hookPoint; render(); });
    });
    document.querySelectorAll('[data-audit-filter]').forEach(btn => {
      btn.addEventListener('click', () => { state.selectedAuditFilter = btn.dataset.auditFilter; render(); });
    });
    document.querySelectorAll('[data-toggle-hook]').forEach(btn => {
      btn.addEventListener('click', () => {
        const hk = state.hooks.find(h => h.id === btn.dataset.toggleHook);
        if (!hk || (hk.mandatory && state.role === 'developer')) return;
        hk.enabled = !hk.enabled;
        writeRecord('hooks', state.hooks);
        toast(`${hk.id} 状态已切换`);
        render();
      });
    });
    document.querySelector('[data-action="add-hook"]')?.addEventListener('click', () => {
      openDialog('新增声明式 Hook 规则', `<form id="add-hook-form"><div class="form-grid one-column"><label class="field"><span>挂载点</span><input type="text" readonly value="${esc(state.selectedHookPoint)}"></label><label class="field"><span>裁决动作</span><select id="new-hk-action"><option value="Ask">Ask（需人工确认）</option><option value="Deny">Deny（直接阻断）</option><option value="Allow">Allow（显式放行）</option></select></label><label class="field"><span>规则名称</span><input type="text" id="new-hk-name" required value="单次调拨金额上限校验"></label><label class="field"><span>表达式</span><input type="text" id="new-hk-expr" required value="params.amount > 50000"></label></div><div class="form-actions"><button class="button" type="button" id="cancel-add-hk">取消</button><button class="button primary" type="submit">保存规则</button></div></form>`);
      document.getElementById('cancel-add-hk').onclick = () => document.getElementById('dialog')?.close();
      document.getElementById('add-hook-form').addEventListener('submit', ev => {
        ev.preventDefault();
        ev.stopPropagation();
        const nameField = document.getElementById('new-hk-name');
        const exprField = document.getElementById('new-hk-expr');
        const actionField = document.getElementById('new-hk-action');
        if (!nameField.value.trim()) { nameField.value = ''; nameField.reportValidity(); return; }
        if (!exprField.value.trim()) { exprField.value = ''; exprField.reportValidity(); return; }
        const id = `HK-${String(state.hooks.length + 1).padStart(3, '0')}`;
        state.hooks.push({ id, point: state.selectedHookPoint, name: nameField.value.trim(), priority: 50, scope: '应用自定义', mandatory: false, action: actionField.value, expr: exprField.value.trim(), enabled: true });
        writeRecord('hooks', state.hooks);
        document.getElementById('dialog')?.close();
        toast('已添加应用级 Hook 规则（低于企业强制底线优先级）');
        render();
      });
    });
    document.querySelectorAll('[data-clean-sandbox]').forEach(btn => {
      btn.addEventListener('click', () => {
        const job = state.sandboxRuns.find(j => j.jobId === btn.dataset.cleanSandbox);
        if (job) {
          job.cleanup = 'Cleaned';
          writeRecord('sandboxRuns', state.sandboxRuns);
          toast(`${job.jobId} 沙箱目录已强制回收核验`);
          render();
        }
      });
    });
    document.querySelector('[data-action="register-sandbox"]')?.addEventListener('click', () => toast('演示模式：已校验 OSS07 镜像 SHA-256 摘要格式'));
    document.getElementById('traj-select')?.addEventListener('change', e => { state.selectedTrajectoryId = e.target.value; state.replayResult = null; render(); });
    document.getElementById('replay-target')?.addEventListener('change', e => { state.replayTargetProfile = e.target.value; });
    document.getElementById('replay-fixed')?.addEventListener('change', e => { state.replayFixedTools = e.target.checked; });
    document.querySelector('[data-action="run-replay"]')?.addEventListener('click', () => {
      const traj = state.trajectories.find(t => t.id === state.selectedTrajectoryId) || state.trajectories[0];
      state.replayResult = { base: traj.profile, target: state.replayTargetProfile };
      toast('确定性回放完成，已生成步骤级 Diff（未写入业务库）');
      render();
    });
    document.querySelectorAll('[data-toggle-eval]').forEach(btn => {
      btn.addEventListener('click', () => {
        const r = state.evalRules.find(x => x.id === btn.dataset.toggleEval);
        if (r) {
          r.enabled = !r.enabled;
          writeRecord('evalRules', state.evalRules);
          toast(`${r.id} 状态已更新`);
          render();
        }
      });
    });
    document.querySelectorAll('textarea[data-candidate]:not([readonly])').forEach(input => {
      input.addEventListener('input', () => {
        const candidate = state.candidates.find(item => item.id === input.dataset.candidate);
        candidate.expectedOutput = input.value;
      });
    });
    document.querySelectorAll('[data-approve-cand]').forEach(btn => {
      btn.addEventListener('click', () => {
        const c = state.candidates.find(x => x.id === btn.dataset.approveCand);
        if (!c || c.status !== 'SanitizedCandidate') return;
        const field = document.getElementById('cand-expected-' + c.id);
        const expected = field.value.trim();
        if (!expected) {
          field.value = '';
          field.reportValidity();
          return;
        }
        c.expectedOutput = expected;
        c.status = 'ApprovedForDataset';
        writeRecord('review.' + c.id, { status: c.status, expectedOutput: expected });
        toast('样本已批准，可查看数据集草稿');
        render();
      });
    });
    document.querySelectorAll('[data-reject-cand]').forEach(btn => {
      btn.addEventListener('click', () => {
        const c = state.candidates.find(x => x.id === btn.dataset.rejectCand);
        if (!c || c.status !== 'SanitizedCandidate') return;
        c.status = 'Rejected';
        c.expectedOutput = document.getElementById('cand-expected-' + c.id).value;
        writeRecord('review.' + c.id, { status: c.status, expectedOutput: c.expectedOutput });
        toast('已驳回样本');
        render();
      });
    });
    document.querySelectorAll('[data-select-obj]').forEach(btn => {
      btn.addEventListener('click', () => { state.selectedOntologyId = btn.dataset.selectObj; selectRecord(btn.dataset.selectObj); render(); });
    });
    document.querySelector('[data-action="export-ontology"]')?.addEventListener('click', () => {
      openDialog('导出标准 OntologyPack JSON', `<div class="gov-code-pre">${esc(JSON.stringify({ pack_id: 'starter-pharma-inventory', version: '1.0.0', industry_agnostic_schema: 'senly-ontology-v2', objects: state.ontologyObjects.map(o => o.id) }, null, 2))}</div>`);
    });
    document.querySelector('[data-action="import-ontology"]')?.addEventListener('click', () => {
      openDialog('导入行业本体包（OntologyPack）', `<form id="import-ontology-form"><div class="form-grid one-column"><label class="field"><span>选择导入包场景</span><select id="import-pack-mode"><option value="valid">完整行业包（含当前环境数据源映射）</option><option value="missing_mapping">缺失目标数据源映射（模拟 E7 阻断）</option></select></label></div><div id="import-pack-result"></div><div class="form-actions"><button class="button" type="button" id="cancel-import-pack">取消</button><button class="button primary" type="submit">校验并导入</button></div></form>`);
      document.getElementById('cancel-import-pack').onclick = () => document.getElementById('dialog')?.close();
      document.getElementById('import-ontology-form').addEventListener('submit', ev => {
        ev.preventDefault();
        ev.stopPropagation();
        const mode = document.getElementById('import-pack-mode').value;
        const resultBox = document.getElementById('import-pack-result');
        if (mode === 'missing_mapping') {
          resultBox.innerHTML = '<div class="gov-callout-error section-space">422 SOURCE_MAPPING_MISSING：OntologyPack 缺少当前环境数据源映射，已保持 Draft 并阻断激活（E7）。</div>';
          return;
        }
        document.getElementById('dialog')?.close();
        toast('已校验 OntologyPack Schema 与环境数据源映射（SIMULATED）');
      });
    });
    document.querySelector('[data-action="add-ontology-field"]')?.addEventListener('click', () => {
      const obj = state.ontologyObjects.find(o => o.id === state.selectedOntologyId) || state.ontologyObjects[0];
      if (!obj || obj.mode !== 'StrongTyped') return;
      openDialog(`新增强类型属性 · ${obj.id}`, `<form id="add-field-form"><div class="form-grid one-column"><label class="field"><span>字段名（snake_case）</span><input type="text" id="new-field-name" required pattern="^[a-z][a-z0-9_]*$" placeholder="例如：batch_temp"></label><label class="field"><span>数据类型</span><select id="new-field-type"><option value="string">string</option><option value="decimal(12,2)">decimal(12,2)</option><option value="integer">integer</option><option value="date">date</option></select></label><label class="field"><span>度量单位（必填，无单位填 -）</span><input type="text" id="new-field-unit" required value="盒"></label><label class="field"><span>敏感级别</span><select id="new-field-sensitivity"><option value="PUBLIC">PUBLIC</option><option value="ORG_SCOPED">ORG_SCOPED</option><option value="CONFIDENTIAL">CONFIDENTIAL</option></select></label><label class="field"><span>来源字段映射</span><input type="text" id="new-field-source" required placeholder="例如：wms_inv.batch_temp"></label></div><div class="form-actions"><button class="button" type="button" id="cancel-add-field">取消</button><button class="button primary" type="submit">保存属性</button></div></form>`);
      document.getElementById('cancel-add-field').onclick = () => document.getElementById('dialog')?.close();
      document.getElementById('add-field-form').addEventListener('submit', ev => {
        ev.preventDefault();
        ev.stopPropagation();
        const form = ev.currentTarget;
        const unitField = document.getElementById('new-field-unit');
        const srcField = document.getElementById('new-field-source');
        if (!unitField.value.trim()) unitField.setCustomValidity('强类型属性必须声明单位或使用 -（BR35）');
        else unitField.setCustomValidity('');
        if (!srcField.value.trim()) srcField.setCustomValidity('必须绑定来源映射字段');
        else srcField.setCustomValidity('');
        if (!form.reportValidity()) return;
        obj.fields.push({
          name: document.getElementById('new-field-name').value.trim(),
          type: document.getElementById('new-field-type').value,
          unit: unitField.value.trim(),
          pk: false,
          sensitivity: document.getElementById('new-field-sensitivity').value,
          sourceCol: srcField.value.trim()
        });
        document.getElementById('dialog')?.close();
        toast(`${obj.id} 已新增强类型属性`);
        render();
      });
    });
    document.querySelector('[data-action="add-field-check"]')?.addEventListener('click', () => {
      const obj = state.ontologyObjects.find(o => o.id === state.selectedOntologyId) || state.ontologyObjects[0];
      const hasPk = obj?.fields.some(f => f.pk);
      const missingUnit = obj?.fields.find(f => !f.unit || !f.type || !f.sourceCol);
      if (!hasPk || missingUnit) {
        toast('422 ONTOLOGY_VALIDATION_FAILED：缺少主键或字段单位/映射定义（BR35）');
        return;
      }
      toast('强类型属性、单位换算与主键检查全部通过');
    });
    document.getElementById('sim-persona')?.addEventListener('change', e => { state.selectedSimPersona = e.target.value; render(); });
    document.querySelectorAll('[data-select-lineage]').forEach(btn => {
      btn.addEventListener('click', () => { state.selectedLineageId = btn.dataset.selectLineage; render(); });
    });
    document.querySelector('[data-action="toggle-breaking-change"]')?.addEventListener('click', () => {
      state.lineageBreakingActive = !state.lineageBreakingActive;
      toast(state.lineageBreakingActive ? '已触发破坏性变更扫描：2 个下游资产已标记 REVALIDATION_REQUIRED' : '已完成复验确认，下游发布阻断已解除');
      render();
    });
    document.querySelectorAll('[data-select-proposal]').forEach(btn => {
      btn.addEventListener('click', () => { state.selectedProposalId = btn.dataset.selectProposal; selectRecord(btn.dataset.selectProposal); render(); });
    });
    document.querySelectorAll('[data-decide-proposal]').forEach(btn => {
      btn.addEventListener('click', () => {
        const p = visibleProposals().find(x => x.id === state.selectedProposalId);
        if (p?.state !== 'ApprovalPending' || p.approver !== SenlyExperienceV3.role().person) return;
        const decision = btn.dataset.decideProposal;
        if (decision === 'Verified') {
          if (p.currentVer !== p.stagedVer) return;
          p.state = 'Verified';
          p.receipt = 'SIMULATED CP03 写回成功，源单号 ' + p.transferRef;
          saveProposal(p);
          toast(p.id + ' 已更新为 ' + p.state);
          render();
          return;
        }
        if (decision === 'Rejected') {
          openDialog('退回业务提案 · ' + p.id, `<form id="reject-proposal-form"><p class="muted">目标对象：${esc(p.target)}（${esc(p.action)}）</p><label class="field"><span>退回依据（必填）</span><textarea id="reject-proposal-reason" required rows="3" autofocus placeholder="请填写退回业务或核查依据"></textarea></label><div class="form-actions"><button class="button" type="button" id="cancel-reject-proposal">取消</button><button class="button danger" type="submit">确认退回提案</button></div></form>`);
          document.getElementById('cancel-reject-proposal').onclick = () => document.getElementById('dialog')?.close();
          document.getElementById('reject-proposal-form').addEventListener('submit', ev => {
            ev.preventDefault();
            ev.stopPropagation();
            const reasonField = document.getElementById('reject-proposal-reason');
            const reason = reasonField.value.trim();
            if (!reason) {
              reasonField.value = '';
              reasonField.reportValidity();
              return;
            }
            p.state = 'Rejected';
            p.receipt = '审批已退回，未产生源系统写入 · 依据：' + reason;
            saveProposal(p);
            document.getElementById('dialog')?.close();
            toast(p.id + ' 已退回并记录依据');
            render();
          });
        }
      });
    });
    document.querySelector('[data-action="query-unknown-proposal"]')?.addEventListener('click', () => {
      const p = visibleProposals().find(x => x.id === state.selectedProposalId);
      if (p?.state === 'Unknown') { p.state = 'Verified'; p.receipt = '只读核查确认原单据已成功：ERP-PO-77412（未重发）'; saveProposal(p); toast('只读核查确认原交易已完成'); render(); }
    });
    document.querySelector('[data-action="restage-proposal"]')?.addEventListener('click', () => {
      const p = visibleProposals().find(x => x.id === state.selectedProposalId);
      if (p?.state === 'Failed' && p.approver === SenlyExperienceV3.role().person) { p.stagedVer = p.currentVer; p.precheck = 'Passed'; p.state = 'ApprovalPending'; p.receipt = '已按 v2 重新暂存等待原审批'; saveProposal(p); toast('已按当前源版本重新暂存提案'); render(); }
    });
    document.querySelectorAll('[data-market-tab]').forEach(btn => {
      btn.addEventListener('click', () => { state.marketTab = btn.dataset.marketTab; render(); });
    });
    document.getElementById('market-search')?.addEventListener('input', e => {
      state.marketSearch = e.target.value;
      const position = e.target.selectionStart;
      render();
      const input = document.getElementById('market-search');
      input.focus();
      input.setSelectionRange(position, position);
    });
    document.querySelectorAll('[data-select-plugin]').forEach(btn => {
      btn.addEventListener('click', () => openManifest(state.plugins.find(plugin => plugin.id === btn.dataset.selectPlugin)));
    });
    document.querySelector('[data-action="fix-scan-issues"]')?.addEventListener('click', () => {
      state.scanIssues.forEach(i => { i.fixed = true; });
      const plg = state.plugins.find(p => p.id === 'PLG-NEW-ERP');
      if (plg && plg.status !== 'Published') plg.status = 'ReviewPending';
      writeRecord('scanIssues', state.scanIssues);
      writeRecord('plugins', state.plugins);
      toast('静态安全扫描复检全部通过，已进入 ReviewPending');
      render();
    });
    document.querySelector('[data-action="approve-plugin"]')?.addEventListener('click', () => {
      if (state.role !== 'governance') {
        toast('403 SELF_APPROVAL_DENIED：开发者不可自审插件，请切换管理与安全工作台');
        return;
      }
      const plg = state.plugins.find(p => p.id === 'PLG-NEW-ERP');
      if (plg) plg.status = 'Published';
      writeRecord('plugins', state.plugins);
      toast('独立安全审核签核成功，插件已上架私有注册中心');
      render();
    });
    document.querySelector('[data-action="install-plugin"]')?.addEventListener('click', () => {
      if (state.role !== 'governance' || readRecord('emergency')) return;
      const published = state.plugins.filter(p => p.status === 'Published');
      if (!published.length) return;
      openDialog('按组织安装插件', `<form id="install-plugin-form"><div class="form-grid one-column"><label class="field"><span>已审核插件包</span><select id="inst-plugin-id">${published.map(p => `<option value="${esc(p.id)}">${esc(p.name)} (${esc(p.version)})</option>`).join('')}</select></label><label class="field"><span>目标组织</span><input type="text" id="inst-org" required value="华北运营中心"></label><label class="field"><span>初始灰度比例（%）</span><input type="number" id="inst-canary" required min="5" max="100" value="20"></label></div><div class="form-actions"><button class="button" type="button" id="cancel-install-plugin">取消</button><button class="button primary" type="submit">确认安装</button></div></form>`);
      document.getElementById('cancel-install-plugin').onclick = () => document.getElementById('dialog')?.close();
      document.getElementById('install-plugin-form').addEventListener('submit', ev => {
        ev.preventDefault();
        ev.stopPropagation();
        const orgField = document.getElementById('inst-org');
        const canaryField = document.getElementById('inst-canary');
        if (!orgField.value.trim()) { orgField.value = ''; orgField.reportValidity(); return; }
        if (!canaryField.reportValidity()) return;
        const pluginId = document.getElementById('inst-plugin-id').value;
        const plg = state.plugins.find(p => p.id === pluginId);
        const nextId = `INST-${String(state.installations.length + 1).padStart(2, '0')}`;
        state.installations.push({
          id: nextId,
          pluginId: plg.id,
          org: orgField.value.trim(),
          version: plg.version,
          canary: `${canaryField.valueAsNumber}%`,
          state: 'Active',
          rollbackTo: '1.0.0',
          revision: 1
        });
        writeRecord('installations', state.installations);
        document.getElementById('dialog')?.close();
        toast(`${nextId} 已安装到 ${orgField.value.trim()}`);
        render();
      });
    });
    document.querySelectorAll('[data-adjust-canary]').forEach(btn => {
      btn.addEventListener('click', () => {
        if (state.role !== 'governance' || readRecord('emergency')) return;
        const inst = state.installations.find(i => i.id === btn.dataset.adjustCanary);
        if (!inst || inst.state !== 'Active') return;
        const currentPct = Number.parseInt(inst.canary, 10) || 20;
        openDialog(`调整灰度比例 · ${inst.id}`, `<form id="canary-form"><p class="muted">${esc(inst.org)} · ${esc(inst.pluginId)} (${esc(inst.version)})</p><label class="field"><span>目标灰度比例（%）</span><input type="number" id="inst-canary-pct" required min="5" max="100" value="${currentPct}"></label><div class="form-actions"><button class="button" type="button" id="cancel-canary">取消</button><button class="button primary" type="submit">保存灰度</button></div></form>`);
        document.getElementById('cancel-canary').onclick = () => document.getElementById('dialog')?.close();
        document.getElementById('canary-form').addEventListener('submit', ev => {
          ev.preventDefault();
          ev.stopPropagation();
          const field = document.getElementById('inst-canary-pct');
          if (!field.reportValidity()) return;
          inst.canary = `${field.valueAsNumber}%`;
          inst.revision += 1;
          writeRecord('installations', state.installations);
          document.getElementById('dialog')?.close();
          toast(`${inst.id} 灰度比例已更新为 ${inst.canary}`);
          render();
        });
      });
    });
    document.querySelectorAll('[data-rollback-install]').forEach(btn => {
      btn.addEventListener('click', () => {
        if (state.role !== 'governance' || readRecord('emergency')) return;
        const inst = state.installations.find(i => i.id === btn.dataset.rollbackInstall);
        if (!inst || inst.state !== 'Active') return;
        const prev = inst.rollbackTo;
        inst.rollbackTo = inst.version;
        inst.version = prev;
        inst.canary = '100%';
        inst.revision += 1;
        writeRecord('installations', state.installations);
        toast(`${inst.id} 已回滚至 ${inst.version}`);
        render();
      });
    });
    document.querySelector('[data-action="emergency-disable-all"]')?.addEventListener('click', () => {
      if (state.role !== 'governance' || readRecord('emergency')) return;
      openDialog('全域紧急停用', `<p class="muted">此次操作影响全部 ${state.installations.length} 个插件安装实例。停用后将阻止新的插件调用，历史记录仍可查询。</p><form id="emergency-form"><label class="field"><span>停用原因（必填）</span><textarea id="disable-reason" required rows="3" autofocus></textarea></label><div class="form-actions"><button class="button" type="button" id="cancel-disable">取消</button><button class="button danger" type="submit" id="confirm-emg-disable" disabled>确认全域停用</button></div></form>`);
      const reasonField = document.getElementById('disable-reason');
      reasonField.addEventListener('input', () => {
        document.getElementById('confirm-emg-disable').disabled = !reasonField.value.trim();
      });
      document.getElementById('cancel-disable').onclick = () => document.getElementById('dialog').close();
      document.getElementById('emergency-form').addEventListener('submit', event => {
        event.preventDefault();
        event.stopPropagation();
        const reason = reasonField.value.trim();
        if (!reason || state.role !== 'governance' || readRecord('emergency')) return;
        writeRecord('emergency', { reason, actor: SenlyExperienceV3.role().person, time: new Date().toISOString() });
        state.installations.forEach(inst => { inst.state = 'EmergencyDisabled'; });
        writeRecord('installations', state.installations);
        document.getElementById('dialog')?.close();
        toast('已执行全域紧急停用：全部插件安装已切换为 EmergencyDisabled');
        render();
      });
    });
    document.querySelector('[data-action="emergency-disable-org"]')?.addEventListener('click', () => {
      if (state.role !== 'governance' || readRecord('emergency') || readRecord('emergency.org')) return;
      const orgName = state.installations[0]?.org || '当前组织';
      const activeCount = state.installations.filter(inst => inst.org === orgName && inst.state === 'Active').length;
      openDialog('确认停用本组织全部插件调用', `<dl class="facts"><div><dt>当前组织</dt><dd>${esc(orgName)}</dd></div><div><dt>受影响启用安装数量</dt><dd>${activeCount} 个</dd></div><div><dt>计数时间</dt><dd>${esc(new Date().toLocaleString('zh-CN'))}</dd></div></dl><p class="gov-callout-warn section-space">确认后，本组织不能发起新的插件调用。</p><form id="org-emergency-form"><label class="field"><span>停用原因（必填）</span><textarea id="org-disable-reason" required rows="3" autofocus></textarea></label><label><input type="checkbox" id="org-disable-confirm"> 确认影响范围</label><div class="form-actions"><button class="button" type="button" id="cancel-org-disable">取消</button><button class="button danger" type="submit" id="confirm-org-disable" disabled>确认停用</button></div></form>`);
      const reasonField = document.getElementById('org-disable-reason');
      const checkField = document.getElementById('org-disable-confirm');
      const syncBtn = () => {
        document.getElementById('confirm-org-disable').disabled = !reasonField.value.trim() || !checkField.checked;
      };
      reasonField.addEventListener('input', syncBtn);
      checkField.addEventListener('change', syncBtn);
      document.getElementById('cancel-org-disable').onclick = () => document.getElementById('dialog')?.close();
      document.getElementById('org-emergency-form').addEventListener('submit', event => {
        event.preventDefault();
        event.stopPropagation();
        const reason = reasonField.value.trim();
        if (!reason || !checkField.checked || state.role !== 'governance') return;
        writeRecord('emergency.org', { reason, actor: SenlyExperienceV3.role().person, time: new Date().toISOString() });
        state.installations.filter(inst => inst.org === orgName).forEach(inst => { inst.state = 'EmergencyDisabled'; });
        writeRecord('installations', state.installations);
        document.getElementById('dialog')?.close();
        toast('已停用本组织全部插件调用');
        render();
      });
    });
    document.querySelectorAll('[data-select-drift]').forEach(btn => {
      btn.addEventListener('click', () => {
        state.selectedDriftId = btn.dataset.selectDrift;
        state.driftRecordParam = btn.dataset.selectDrift;
        selectRecord(btn.dataset.selectDrift);
        render();
      });
    });
    document.querySelector('[data-action="approve-drift"]')?.addEventListener('click', () => {
      if (stateRole() !== 'governance' || state.drifts[0].status === 'EmergencyDisabled') return;
      state.drifts[0].status = 'Active';
      const inst = state.installations.find(i => i.id === 'INST-02');
      if (inst && inst.state === 'DriftBlocked') {
        inst.state = 'Active';
        writeRecord('installation.' + inst.id, inst.state);
      }
      writeRecord('installations', state.installations);
      writeRecord('drift.' + state.drifts[0].id, 'Active');
      toast(readRecord('emergency') ? '已签核新基线，全域停用仍然生效' : '已签核新 MCP 能力基线');
      render();
    });
    document.querySelector('[data-action="revoke-drift"]')?.addEventListener('click', () => {
      if (stateRole() !== 'governance' || state.drifts[0].status === 'EmergencyDisabled') return;
      state.drifts[0].status = 'EmergencyDisabled';
      const inst = state.installations.find(i => i.id === 'INST-02');
      if (inst) {
        inst.state = 'EmergencyDisabled';
        writeRecord('installation.' + inst.id, inst.state);
      }
      writeRecord('installations', state.installations);
      writeRecord('drift.' + state.drifts[0].id, 'EmergencyDisabled');
      toast('已维持阻断并吊销该漂移 MCP 服务（关联安装已同步停用）');
      render();
    });
    document.querySelector('[data-action="save-oauth"]')?.addEventListener('click', () => {
      const raw = document.getElementById('oauth-secret')?.value || '';
      if (raw) state.secretSavedMask = `sec_••••••••••••${raw.slice(-4).padStart(4, '*')}`;
      const el = document.getElementById('oauth-secret');
      if (el) el.value = '';
      toast('委托凭据引用已加密保存（前端不保留明文）');
      render();
    });
    document.querySelector('[data-action="test-oauth"]')?.addEventListener('click', () => toast('SIMULATED OAuth 2.1 On-Behalf-Of 换票连通正常（未暴露上游令牌）'));
    document.querySelector('[data-action="reset-normal"]')?.addEventListener('click', () => changePreview('normal'));
  }

  function render() {
    const screen = SCREENS[state.screenId];
    const content = document.getElementById('content');
    const module = modules.find(group => group.pages.includes(screen.id));
    const visible = module.pages.filter(id => allowed(id));
    content.dataset.screenId = screen.id;
    const origin = sourceRoute(screen.id);
    const parentId = parentFor(screen.id, state.role);
    content.dataset.navRoot = SenlyNavigationV7.activeNav(screen.id);
    const inheritedTabs = SenlyNavigationV7.secondary(parentId).filter(item => !SCREENS[item.id]);
    const originalLinks = inheritedTabs.map(item =>
      '<a class="section-link" href="' + esc(item.id === origin.slice(1).split('?')[0] ? origin : item.href || '#' + item.id) + '">' + esc(item.label) + '</a>').join('');
    const restricted = !allowed(screen.id);
    const systemStateHtml = restricted && state.previewMode !== 'forbidden'
      ? '<section class="panel panel-pad"><h2>当前岗位无权访问</h2><p class="muted">请从业务与审批工作台查看获准的业务提案和插件。</p><a class="button" href="#H01">返回工作台</a></section>'
      : renderSystemPreviewState(screen);
    const bodyHtml = systemStateHtml || (RENDERERS[screen.id] ? RENDERERS[screen.id]() : '');

    content.innerHTML = `
      <div class="cap4-page">
      <div class="page-head">
        <div class="title-group heading-with-path">
          <a class="nav7-back" href="${esc(origin)}" aria-label="返回${esc(byId[origin.slice(1).split('?')[0]].name)}">${icon('arrow-up')}<span>返回</span></a>
          <h1>${esc(pageLabels[screen.id])}</h1>
          <nav class="page-breadcrumb nav7-breadcrumb" aria-label="页面层级">
            <a href="#H01">${esc(ROLE_LABELS[state.role])}</a>
            <span class="nav7-separator" aria-hidden="true">/</span>
            <a href="#${parentId}">${esc(byId[parentId].name)}</a>
            <span class="nav7-separator" aria-hidden="true">/</span>
            <span aria-current="page">${esc(pageLabels[screen.id])}</span>
          </nav>
        </div>
        <div class="actions" id="governance-preview"></div>
      </div>
      <nav class="section-nav persistent-secondary nav7-secondary" aria-label="当前模块功能">${originalLinks}${visible.map(id =>
        '<a href="' + esc(pageHref(id)) + '" class="section-link' + (id === screen.id ? ' selected' : '') + '"' + (id === screen.id ? ' aria-current="page"' : '') + '>' + esc(pageLabels[id]) + '</a>').join('')}</nav>
      ${bodyHtml}
      </div>
    `;
    if (!restricted) {
      document.getElementById('governance-preview').append(document.getElementById('state-picker').content.cloneNode(true));
      const picker = document.getElementById('state-mode');
      picker.value = state.previewMode;
      picker.addEventListener('change', event => changePreview(event.target.value));
    }
    const tabs = content.querySelector('.nav7-secondary');
    const selected = tabs.querySelector('[aria-current="page"]');
    if (selected && tabs.scrollWidth > tabs.clientWidth) {
      tabs.scrollLeft = selected.getBoundingClientRect().right - tabs.getBoundingClientRect().right + 16;
    }
    for (const anchor of content.querySelectorAll('a[href^="#"]')) {
      const [id, params] = anchor.getAttribute('href').slice(1).split('?');
      const query = new URLSearchParams(params);
      if (SCREENS[id] && !query.has('return')) anchor.href = pageHref(id, Object.fromEntries(query));
    }
    bindEvents();
  }

  function saveProposal(p) {
    const {state: status, receipt, precheck, stagedVer} = p;
    writeRecord('proposal.' + p.id, {state:status, receipt, precheck, stagedVer});
  }

  function visibleProposals() {
    const role = stateRole();
    if (role === 'governance') return state.proposals;
    if (role === 'employee') return state.proposals.filter(p => p.approver === SenlyExperienceV3.role().person);
    return [];
  }

  function selectRecord(id) {
    const query = new URLSearchParams(location.hash.split('?')[1]);
    query.set('record', id);
    history.replaceState(null, '', '#' + state.screenId + '?' + query);
  }

  function searchRecords(term) {
    const records = [
      ...state.ontologyObjects.map(o => ({ screen: 'N17', title: o.name, id: o.id, detail: o.revision })),
      ...state.hooks.map(h => ({ screen: 'J10', title: h.name, id: h.id, detail: h.point })),
      ...state.evalRules.map(rule => ({ screen: 'J13', title: rule.app, id: rule.id, detail: '在线评估抽样规则' })),
      ...visibleProposals().map(p => ({ screen: 'N20', title: p.target, id: p.id, detail: '业务提案 · ' + p.action })),
      ...state.plugins.filter(p => stateRole() !== 'employee' || p.status === 'Published').map(p => ({ screen: 'T15', title: p.name, id: p.id, detail: p.visibility }))
    ];
    const needle = term.trim().toLowerCase();
    if (!needle) return [];
    return records.filter(item => allowed(item.screen) && [item.title,item.detail,item.id].join(' ').toLowerCase().includes(needle))
      .map(item => '<a class="search-result" href="' + esc(pageHref(item.screen,{record:item.id})) + '">' + icon('file-text') +
        '<span>' + esc(item.title) + '<small>' + esc(item.id + ' · ' + item.detail) + '</small></span><span>→</span></a>');
  }

  function navigate(id) {
    const dialog = document.getElementById('dialog');
    state.screenId = id;
    const role = SenlyBusinessV2.context().workbench;
    if (role !== state.role) state.harnessEdits.clear();
    state.role = role;
    const query = new URLSearchParams(location.hash.split('?')[1]);
    state.previewMode = query.get('state') || 'normal';
    const record = query.get('record');
    if (id === 'N20') state.selectedProposalId = record || visibleProposals()[0]?.id;
    if (id === 'T18') {
      state.driftInstallationId = query.get('installation_id');
      state.driftRecordParam = record;
      if (record) state.selectedDriftId = record;
      else if (!state.driftInstallationId) state.selectedDriftId = state.drifts[0]?.id || null;
    }
    if (record) {
      if (id === 'J09' && state.harnesses.some(item => item.id === record)) state.selectedHarnessId = record;
      if (id === 'J12' && state.trajectories.some(item => item.id === record)) state.selectedTrajectoryId = record;
      if (state.screenId === 'N17' && state.ontologyObjects.some(item => item.id === record)) state.selectedOntologyId = record;
      if (state.screenId === 'T15' && state.plugins.some(item => item.id === record)) {
        state.marketTab = 'ALL';
        state.marketSearch = '';
      }
      if (state.screenId === 'J10') {
        const rule = state.hooks.find(item => item.id === record);
        if (rule) state.selectedHookPoint = rule.point;
      }
    }
    render();
    if (state.screenId === 'T15' && state.previewMode === 'normal' && record) {
      const plugin = state.plugins.find(item => item.id === record);
      if (plugin && (state.role !== 'employee' || plugin.status === 'Published')) openManifest(plugin);
    }
    const draft = state.candidates.find(c => c.id === query.get('draft') && c.status === 'ApprovedForDataset');
    if (state.screenId === 'J13' && state.previewMode === 'normal' && draft && state.role !== 'employee') {
      openDialog('数据集草稿', `<dl class="facts"><div><dt>目标数据集</dt><dd>${esc(draft.dataset)}</dd></div><div><dt>来源样本</dt><dd>${esc(draft.id)} · ${esc(draft.runId)}</dd></div><div><dt>脱敏输入</dt><dd>${esc(draft.rawPreview)}</dd></div><div><dt>已批准的期望行为</dt><dd>${esc(draft.expectedOutput)}</dd></div></dl>`);
      dialog.addEventListener('close', () => {
        const current = new URLSearchParams(location.hash.split('?')[1]);
        if (location.hash.split('?')[0] !== '#J13' || current.get('draft') !== draft.id) return;
        current.delete('draft');
        history.replaceState(null, '', '#J13' + (current.size ? '?' + current : ''));
      }, { once: true });
    }
    window.scrollTo(0, 0);
    if (record) document.getElementById('rule-' + record)?.focus();
  }

  function restoreRecords() {
    const profiles = readRecord('harnesses');
    if (profiles) state.harnesses = profiles;
    const savedHooks = readRecord('hooks');
    if (savedHooks) state.hooks = savedHooks;
    const savedSandboxRuns = readRecord('sandboxRuns');
    if (savedSandboxRuns) state.sandboxRuns = savedSandboxRuns;
    const savedEvalRules = readRecord('evalRules');
    if (savedEvalRules) state.evalRules = savedEvalRules;
    const savedScanIssues = readRecord('scanIssues');
    if (savedScanIssues) state.scanIssues = savedScanIssues;
    const savedPlugins = readRecord('plugins');
    if (savedPlugins) state.plugins = savedPlugins;
    const savedInstallations = readRecord('installations');
    if (savedInstallations) state.installations = savedInstallations;
    for (const candidate of state.candidates) {
      Object.assign(candidate, readRecord('review.' + candidate.id));
    }
    const emergency = readRecord('emergency');
    for (const inst of state.installations) {
      inst.state = emergency ? 'EmergencyDisabled' : readRecord('installation.' + inst.id) || inst.state;
    }
    for (const drift of state.drifts) drift.status = readRecord('drift.' + drift.id) || drift.status;
    for (const proposal of state.proposals) Object.assign(proposal, readRecord('proposal.' + proposal.id));
  }

  function assignedTasks(mode) {
    if (stateRole() !== 'employee') return [];
    return visibleProposals().filter(p => mode === 'all' || (mode === 'completed'
      ? ['Verified', 'Rejected'].includes(p.state)
      : ['ApprovalPending', 'Unknown', 'Failed'].includes(p.state)));
  }

  function pendingList() {
    return assignedTasks('pending').map(p => {
      const [label, color] = PROPOSAL_BADGES[p.state] || [p.state, 'amber'];
      return '<a class="experience-run-row" href="' +
        esc(pageHref('N20', { record: p.id })) + '"><span class="icon-tile">' + icon('list-todo') +
        '</span><span><strong>' + esc(p.target) + '</strong><small>业务提案 · ' + esc(p.id) +
        '</small></span><span class="pill ' + color + '">' + esc(label) + '</span></a>';
    }).join('');
  }

  function taskRows(mode) {
    return assignedTasks(mode).map(p => {
      const url = esc(pageHref('N20', { record: p.id }));
      const [label, color, actionText] = PROPOSAL_BADGES[p.state] || [p.state, 'blue', '查看回执'];
      return [
        '<a href="' + url + '">' + esc(p.target) + '</a>',
        '库存异常处置',
        '业务提案',
        '<span class="pill ' + color + '">' + esc(label) + '</span>',
        '—',
        '<a class="text-button" href="' + url + '">' + esc(actionText) + '</a>'
      ];
    });
  }

  function extendWorkbench(id) {
    const role = stateRole();
    const destinations = Object.keys(SCREENS).filter(key => allowed(key,role) && parentFor(key,role) === id);
    if (id === 'N01' && role === 'developer') destinations.push('N17');
    if (!destinations.length) return;
    const links = destinations.map(key => '<a class="section-link" href="' + esc(pageHref(key)) + '">' + esc(pageLabels[key]) + '</a>').join('');
    const rail = content.querySelector('.nav7-secondary');
    if (rail) rail.insertAdjacentHTML('beforeend', links);
    else content.querySelector('.page-head')?.insertAdjacentHTML('afterend','<nav class="section-nav nav7-secondary" aria-label="模块功能">' + links + '</nav>');
  }

  function stateRole() { return SenlyBusinessV2.context().workbench; }
  restoreRecords();
  return { screens: SCREENS, allowed, parentFor, pageHref, navigate, searchRecords, assignedTasks, pendingList, taskRows, extendWorkbench };
})();
