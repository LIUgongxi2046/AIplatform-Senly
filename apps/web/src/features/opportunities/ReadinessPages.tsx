import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
  ActionLink,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Panel,
  RecordTable,
  SectionNav,
  Toolbar,
} from "../../components/screen";
import { listAcceptances } from "../acceptance/api";
import {
  idempotencyKey,
  listEvidence,
  listScenes,
  type SceneView,
} from "./api";
import {
  approveReadiness,
  createReadiness,
  createResourceDecision,
  createUseCase,
  listReadiness,
  listResourceDecisions,
  listUseCases,
  patchUseCase,
  reviewReadiness,
  type ReadinessCheckKind,
  type ReadinessCheckStatus,
  type ReadinessView,
  type UseCaseView,
} from "./readiness-api";
import { formatDateTime, splitRefs } from "./support";

const SCENE_SECTIONS = [
  { id: "B28", label: "场景建设" },
  { id: "B03", label: "场景概览" },
  { id: "B04", label: "证据资料" },
  { id: "B05", label: "建设评审" },
  { id: "B06", label: "建设计划" },
  { id: "B07", label: "用例诊断" },
  { id: "B08", label: "责任与资源" },
  { id: "B09", label: "就绪评审" },
  { id: "B11", label: "独立验收" },
  { id: "B15", label: "业务价值" },
];

const ALL_STATUS = "全部";

const CHECK_KINDS: Array<{ kind: ReadinessCheckKind; label: string }> = [
  { kind: "ACCOUNT_ENVIRONMENT", label: "账号与运行环境" },
  { kind: "DATA_LICENSE", label: "数据许可与授权范围" },
  { kind: "INTERFACE", label: "业务接口可用性" },
  { kind: "BUSINESS_BASELINE", label: "业务基线记录" },
  { kind: "REAL_SAMPLES", label: "真实任务样本" },
  { kind: "ACCEPTANCE_THRESHOLDS", label: "专属验收阈值" },
  { kind: "SUPPORT_PERSONNEL", label: "支持与维护人员" },
  { kind: "BUSINESS_RECEIVER", label: "业务接收人确认" },
  { kind: "COMMITTED_RESOURCES", label: "预算与工时投入承诺" },
];

function matchUseCaseForScene(
  scene: SceneView | null,
  useCases: UseCaseView[],
  paramUseCaseId: string | null,
): UseCaseView | null {
  if (paramUseCaseId) {
    const direct = useCases.find((item) => item.use_case_id === paramUseCaseId);
    if (direct) return direct;
  }
  if (scene) {
    const byScene = useCases.find((item) => item.opportunity_id === scene.scene_id);
    if (byScene) return byScene;
  }
  return useCases[0] ?? null;
}

export function SceneConstructionOverviewPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState(ALL_STATUS);
  const [searchText, setSearchText] = useState("");

  const scenesQuery = useQuery({
    queryKey: resourceKey(context, "gov-scenes-overview"),
    queryFn: ({ signal }) => listScenes(api, { limit: 100 }, signal),
  });
  const evidenceQuery = useQuery({
    queryKey: resourceKey(context, "gov-evidence-count"),
    queryFn: ({ signal }) => listEvidence(api, { limit: 100 }, signal),
  });
  const acceptancesQuery = useQuery({
    queryKey: resourceKey(context, "gov-acceptance-count"),
    queryFn: ({ signal }) => listAcceptances(api, { limit: 100 }, signal),
  });
  const useCasesQuery = useQuery({
    queryKey: resourceKey(context, "gov-use-cases-overview"),
    queryFn: ({ signal }) => listUseCases(api, { limit: 100 }, signal),
  });

  const scenes = scenesQuery.data?.items ?? [];
  const useCases = useCasesQuery.data?.items ?? [];
  const operatingCount = scenes.filter(
    (item) => item.status_label === "运营中" || item.status === "Operating",
  ).length;
  const statuses = [
    ALL_STATUS,
    ...Array.from(new Set(scenes.map((item) => item.status_label))),
  ];
  const filtered = scenes.filter((item) => {
    if (statusFilter !== ALL_STATUS && item.status_label !== statusFilter) return false;
    const q = searchText.trim().toLowerCase();
    if (!q) return true;
    return [item.title, item.system, item.scope, item.owner_name, item.domain]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });

  return (
    <>
      <PageHead
        title="场景建设"
        back={{ id: "H01", label: "工作台" }}
        actions={
          <>
            <ActionLink href="#B04" label="全部证据资料" kind="button" />
            <ActionLink href="#B11" label="独立验收" kind="button" />
          </>
        }
      />
      <SectionNav items={SCENE_SECTIONS} currentId="B28" />

      {scenesQuery.error ? <ErrorPanel error={scenesQuery.error} /> : null}
      {useCasesQuery.error ? <ErrorPanel error={useCasesQuery.error} /> : null}

      <Metrics
        items={[
          { label: "建设场景", value: String(scenesQuery.data?.total ?? scenes.length) },
          { label: "运营中", value: String(operatingCount) },
          { label: "证据资料", value: String(evidenceQuery.data?.total ?? 0) },
          { label: "独立验收记录", value: String(acceptancesQuery.data?.items.length ?? 0) },
        ]}
      />

      <Toolbar
        statuses={statuses}
        activeStatus={statusFilter}
        onStatusChange={setStatusFilter}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => {
          void scenesQuery.refetch();
          void useCasesQuery.refetch();
        }}
        exportLabel="刷新目录"
        searchPlaceholder="搜索当前场景记录"
      />

      <Panel title="场景目录">
        {filtered.length > 0 ? (
          <RecordTable
            columns={[
              { header: "场景 / 编号" },
              { header: "业务系统与范围" },
              { header: "责任人" },
              { header: "版本 / 就绪评分" },
              { header: "当前状态", pill: true },
            ]}
            rows={filtered.map((item) => {
              const linked = useCases.find((uc) => uc.opportunity_id === item.scene_id);
              return {
                cells: [
                  `${item.title} (${item.published_version})`,
                  `${item.system} · ${item.scope}`,
                  item.owner_name,
                  linked?.status_label ?? item.latest_score ?? item.readiness_label,
                  item.status_label,
                ],
                target: `/B03?scene=${encodeURIComponent(item.scene_id)}`,
              };
            })}
            target="B03"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无符合条件的建设场景"
            description="请重置筛选条件或重新加载目录。"
            onClear={() => {
              setStatusFilter(ALL_STATUS);
              setSearchText("");
            }}
          />
        )}
      </Panel>

      <Panel title="建设环节快捷入口">
        <div className="actions">
          <Link className="button" to="/B07">
            进入用例诊断 (B07)
          </Link>
          <Link className="button" to="/B08">
            登记责任与资源 (B08)
          </Link>
          <Link className="button primary" to="/B09">
            开展就绪评审 (B09)
          </Link>
        </div>
      </Panel>
    </>
  );
}

export function UseCaseDiagnosisPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sceneParam = params.get("scene");
  const useCaseParam = params.get("use_case");

  const scenesQuery = useQuery({
    queryKey: resourceKey(context, "gov-diag-scenes"),
    queryFn: ({ signal }) => listScenes(api, { limit: 100 }, signal),
  });
  const useCasesQuery = useQuery({
    queryKey: resourceKey(context, "gov-diag-use-cases"),
    queryFn: ({ signal }) => listUseCases(api, { limit: 100 }, signal),
  });

  const scenes = scenesQuery.data?.items ?? [];
  const useCases = useCasesQuery.data?.items ?? [];
  const activeScene =
    (sceneParam ? scenes.find((s) => s.scene_id === sceneParam) : undefined) ??
    scenes[0] ??
    null;
  const activeUseCase = matchUseCaseForScene(activeScene, useCases, useCaseParam);

  const [trigger, setTrigger] = useState("");
  const [userType, setUserType] = useState("");
  const [iface, setIface] = useState("");
  const [decision, setDecision] = useState("");
  const [decisionInputs, setDecisionInputs] = useState("");
  const [action, setAction] = useState("");
  const [personnelFinding, setPersonnelFinding] = useState("");
  const [collabFinding, setCollabFinding] = useState("");
  const [techFinding, setTechFinding] = useState("");
  const [evidenceText, setEvidenceText] = useState("");
  const [notes, setNotes] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!activeUseCase) {
      setTrigger(activeScene ? `${activeScene.title} 触发条件与目标` : "");
      setUserType(activeScene?.domain ?? "");
      setIface(activeScene?.system ?? "");
      setDecision(activeScene?.objective ?? "");
      setDecisionInputs("");
      setAction("");
      setPersonnelFinding("");
      setCollabFinding("");
      setTechFinding("");
      setEvidenceText(activeScene?.evidence_refs.join(", ") ?? "");
      setNotes("");
      setConfirmed(false);
      return;
    }
    const def = activeUseCase.definition;
    setTrigger(def.trigger);
    setUserType(def.five_elements.user_type ?? "");
    setIface(def.five_elements.interface ?? "");
    setDecision(def.five_elements.decision ?? "");
    setDecisionInputs((def.five_elements.decision_inputs ?? []).join(", "));
    setAction(def.five_elements.action ?? "");
    setPersonnelFinding(def.diagnosis?.personnel.finding ?? "");
    setCollabFinding(def.diagnosis?.collaboration.finding ?? "");
    setTechFinding(def.diagnosis?.technology.finding ?? "");
    setEvidenceText(def.evidence_ref ?? "");
    setNotes(def.notes ?? "");
    setConfirmed(false);
  }, [activeUseCase?.use_case_id, activeUseCase?.version, activeScene?.scene_id]);

  const saveMutation = useMutation({
    mutationFn: () => {
      if (!confirmed) {
        return Promise.reject(new Error("请先勾选核对当前对象、范围、材料版本与结论"));
      }
      const evRefs = splitRefs(evidenceText);
      const parsedInputs = splitRefs(decisionInputs);
      const existingDef = activeUseCase?.definition;
      const definition = {
        five_elements: {
          user_type: userType.trim() || null,
          interface: iface.trim() || null,
          decision: decision.trim() || null,
          decision_inputs: parsedInputs.length > 0 ? parsedInputs : null,
          action: action.trim() || null,
        },
        trigger: trigger.trim() || "业务事件与定时触发",
        process_ref: existingDef?.process_ref ?? null,
        exception_rules_ref: existingDef?.exception_rules_ref ?? null,
        final_receiver_id: existingDef?.final_receiver_id ?? null,
        business_completion_ref: existingDef?.business_completion_ref ?? null,
        diagnosis: {
          personnel: {
            state: (personnelFinding.trim() ? "Known" : "Unknown") as "Known" | "Unknown",
            finding: personnelFinding.trim() || null,
            evidence_refs: evRefs,
          },
          collaboration: {
            state: (collabFinding.trim() ? "Known" : "Unknown") as "Known" | "Unknown",
            finding: collabFinding.trim() || null,
            evidence_refs: evRefs,
          },
          technology: {
            state: (techFinding.trim() ? "Known" : "Unknown") as "Known" | "Unknown",
            finding: techFinding.trim() || null,
            evidence_refs: evRefs,
          },
        },
        baseline_ref: existingDef?.baseline_ref ?? null,
        sample_dataset_ref: existingDef?.sample_dataset_ref ?? null,
        acceptance_scope_ref: existingDef?.acceptance_scope_ref ?? null,
        responsibility_ref: existingDef?.responsibility_ref ?? null,
        resource_plan_ref: existingDef?.resource_plan_ref ?? null,
        dev_maintainer: existingDef?.dev_maintainer ?? null,
        receiver_scope: existingDef?.receiver_scope ?? null,
        monthly_budget_yuan: existingDef?.monthly_budget_yuan ?? null,
        budget_basis: existingDef?.budget_basis ?? null,
        evidence_ref: evidenceText.trim() || null,
        notes: notes.trim() || null,
      };
      const controller = new AbortController();
      if (activeUseCase) {
        return patchUseCase(
          api,
          activeUseCase.use_case_id,
          { definition },
          activeUseCase.version,
          idempotencyKey("patch-use-case-diag"),
          controller.signal,
        );
      }
      if (!activeScene) {
        return Promise.reject(new Error("当前无可登记的场景"));
      }
      return createUseCase(
        api,
        {
          opportunity_id: activeScene.scene_id,
          scene_code: activeScene.title.slice(0, 32),
          title: `${activeScene.title} · 用例诊断`,
          owner_id: activeScene.owner_id,
          scope_ref: context.scope_id ?? activeScene.scene_id,
          definition,
        },
        idempotencyKey("create-use-case-diag"),
        controller.signal,
      );
    },
    onSuccess: (updated) => {
      setSavedMsg(`已保存用例诊断（版本 v${updated.version}）`);
      void useCasesQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="用例诊断"
        back={{ id: "B28", label: "场景建设" }}
      />
      <SectionNav items={SCENE_SECTIONS} currentId="B07" />

      {scenesQuery.error ? <ErrorPanel error={scenesQuery.error} /> : null}
      {useCasesQuery.error ? <ErrorPanel error={useCasesQuery.error} /> : null}
      {saveMutation.error ? <ErrorPanel error={saveMutation.error} /> : null}

      <Panel title="切换场景与用例上下文">
        <label className="field">
          <span>切换场景</span>
          <select
            value={activeScene?.scene_id ?? ""}
            onChange={(e) =>
              navigate(`/B07?scene=${encodeURIComponent(e.target.value)}`)
            }
          >
            {scenes.map((scene) => (
              <option key={scene.scene_id} value={scene.scene_id}>
                {scene.title} ({scene.system})
              </option>
            ))}
          </select>
        </label>
        {activeUseCase ? (
          <Facts
            fields={{
              关联用例: activeUseCase.title,
              当前状态: activeUseCase.status_label,
              记录版本: `v${activeUseCase.version}`,
              责任人: activeUseCase.owner_name,
              更新时间: formatDateTime(activeUseCase.updated_at),
            }}
          />
        ) : (
          <p className="caption">当前场景尚未创建正式用例记录，提交表单后将新建并关联用例。</p>
        )}
      </Panel>

      <Panel title="登记用例诊断">
        {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
        <form
          className="form-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setSavedMsg(null);
            saveMutation.mutate();
          }}
        >
          <label className="field">
            <span>任务目标与触发条件</span>
            <input value={trigger} onChange={(e) => setTrigger(e.target.value)} required />
          </label>
          <label className="field">
            <span>服务对象类型</span>
            <input value={userType} onChange={(e) => setUserType(e.target.value)} />
          </label>
          <label className="field">
            <span>输入与来源接口</span>
            <input value={iface} onChange={(e) => setIface(e.target.value)} />
          </label>
          <label className="field">
            <span>核心判断依据</span>
            <input value={decision} onChange={(e) => setDecision(e.target.value)} />
          </label>
          <label className="field">
            <span>输入条件清单（逗号分隔）</span>
            <input
              value={decisionInputs}
              onChange={(e) => setDecisionInputs(e.target.value)}
            />
          </label>
          <label className="field">
            <span>输出与接收岗位动作</span>
            <input value={action} onChange={(e) => setAction(e.target.value)} />
          </label>
          <label className="field">
            <span>人员维度诊断结论</span>
            <textarea
              rows={2}
              value={personnelFinding}
              onChange={(e) => setPersonnelFinding(e.target.value)}
            />
          </label>
          <label className="field">
            <span>协同流程诊断结论</span>
            <textarea
              rows={2}
              value={collabFinding}
              onChange={(e) => setCollabFinding(e.target.value)}
            />
          </label>
          <label className="field">
            <span>技术与系统边界结论</span>
            <textarea
              rows={2}
              value={techFinding}
              onChange={(e) => setTechFinding(e.target.value)}
            />
          </label>
          <label className="field">
            <span>证据编号或资料位置</span>
            <input value={evidenceText} onChange={(e) => setEvidenceText(e.target.value)} />
          </label>
          <label className="field">
            <span>处理依据与后续事项</span>
            <textarea
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </label>
          <label className="field checkbox">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            <span>已核对当前对象、范围、材料版本与本次结论</span>
          </label>
          <div className="actions">
            <button className="button primary" type="submit" disabled={saveMutation.isPending}>
              {saveMutation.isPending ? "保存中..." : "保存核查记录"}
            </button>
          </div>
        </form>
      </Panel>
    </>
  );
}

export function ResponsibilityResourcesPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sceneParam = params.get("scene");
  const useCaseParam = params.get("use_case");

  const scenesQuery = useQuery({
    queryKey: resourceKey(context, "gov-res-scenes"),
    queryFn: ({ signal }) => listScenes(api, { limit: 100 }, signal),
  });
  const useCasesQuery = useQuery({
    queryKey: resourceKey(context, "gov-res-use-cases"),
    queryFn: ({ signal }) => listUseCases(api, { limit: 100 }, signal),
  });

  const scenes = scenesQuery.data?.items ?? [];
  const useCases = useCasesQuery.data?.items ?? [];
  const activeScene =
    (sceneParam ? scenes.find((s) => s.scene_id === sceneParam) : undefined) ??
    scenes[0] ??
    null;
  const activeUseCase = matchUseCaseForScene(activeScene, useCases, useCaseParam);

  const decisionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-res-decisions", activeUseCase?.use_case_id ?? null),
    enabled: Boolean(activeUseCase?.use_case_id),
    queryFn: ({ signal }) => listResourceDecisions(api, activeUseCase!.use_case_id, signal),
  });

  const [devMaintainer, setDevMaintainer] = useState("");
  const [receiverScope, setReceiverScope] = useState("");
  const [monthlyBudget, setMonthlyBudget] = useState("");
  const [budgetBasis, setBudgetBasis] = useState("");
  const [evidenceText, setEvidenceText] = useState("");
  const [notes, setNotes] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!activeUseCase) return;
    const def = activeUseCase.definition;
    setDevMaintainer(def.dev_maintainer ?? "");
    setReceiverScope(def.receiver_scope ?? "");
    setMonthlyBudget(
      def.monthly_budget_yuan !== null && def.monthly_budget_yuan !== undefined
        ? String(def.monthly_budget_yuan)
        : "",
    );
    setBudgetBasis(def.budget_basis ?? "");
    setEvidenceText(def.evidence_ref ?? "");
    setNotes(def.notes ?? "");
    setConfirmed(false);
  }, [activeUseCase?.use_case_id, activeUseCase?.version]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!activeUseCase) {
        throw new Error("请先在用例诊断(B07)创建并选择建设用例");
      }
      if (!confirmed) {
        throw new Error("请先勾选核对当前对象、范围、材料版本与本次结论");
      }
      const controller = new AbortController();
      const parsedBudget = monthlyBudget.trim() ? Number(monthlyBudget.trim()) : null;
      if (parsedBudget !== null && (Number.isNaN(parsedBudget) || parsedBudget < 0)) {
        throw new Error("月度预算金额必须为非负数值");
      }
      const patched = await patchUseCase(
        api,
        activeUseCase.use_case_id,
        {
          definition: {
            ...activeUseCase.definition,
            dev_maintainer: devMaintainer.trim() || null,
            receiver_scope: receiverScope.trim() || null,
            monthly_budget_yuan: parsedBudget,
            budget_basis: budgetBasis.trim() || null,
            evidence_ref: evidenceText.trim() || null,
            notes: notes.trim() || null,
          },
        },
        activeUseCase.version,
        idempotencyKey("patch-use-case-res"),
        controller.signal,
      );
      const evRefs = splitRefs(evidenceText);
      await createResourceDecision(
        api,
        activeUseCase.use_case_id,
        {
          affected_use_case_ids: [activeUseCase.use_case_id],
          decision_type: "ALLOCATE",
          allocation_summary: `开发与维护岗位: ${devMaintainer.trim() || "待定"} · 接收范围: ${receiverScope.trim() || "全范围"} · 月度预算: ${parsedBudget ?? "未知"}`,
          reason: budgetBasis.trim() || notes.trim() || "登记责任分工与资源投入基线",
          evidence_refs: evRefs.length > 0 ? evRefs : ["evidence:responsibility-register"],
        },
        idempotencyKey("resource-decision"),
        controller.signal,
      );
      return patched;
    },
    onSuccess: (updated) => {
      setSavedMsg(`已登记责任与资源安排（用例版本 v${updated.version}）`);
      void useCasesQuery.refetch();
      void decisionsQuery.refetch();
    },
  });

  const decisions = decisionsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="责任与资源"
        back={{ id: "B07", label: "用例诊断" }}
      />
      <SectionNav items={SCENE_SECTIONS} currentId="B08" />

      {useCasesQuery.error ? <ErrorPanel error={useCasesQuery.error} /> : null}
      {decisionsQuery.error ? <ErrorPanel error={decisionsQuery.error} /> : null}
      {saveMutation.error ? <ErrorPanel error={saveMutation.error} /> : null}

      <Panel title="切换建设用例">
        <label className="field">
          <span>目标场景</span>
          <select
            value={activeScene?.scene_id ?? ""}
            onChange={(e) =>
              navigate(`/B08?scene=${encodeURIComponent(e.target.value)}`)
            }
          >
            {scenes.map((scene) => (
              <option key={scene.scene_id} value={scene.scene_id}>
                {scene.title}
              </option>
            ))}
          </select>
        </label>
        {activeUseCase ? (
          <Facts
            fields={{
              业务负责人: activeUseCase.owner_name,
              用例状态: activeUseCase.status_label,
              开发维护岗位: activeUseCase.definition.dev_maintainer ?? "未登记",
              接收范围: activeUseCase.definition.receiver_scope ?? "未登记",
              月度预算元:
                activeUseCase.definition.monthly_budget_yuan !== null
                  ? String(activeUseCase.definition.monthly_budget_yuan)
                  : "未知",
            }}
          />
        ) : (
          <p className="caption">暂无关联建设用例，请先前往 B07 建立用例。</p>
        )}
      </Panel>

      <Panel title="登记责任与资源">
        {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
        <form
          className="form-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setSavedMsg(null);
            saveMutation.mutate();
          }}
        >
          <label className="field">
            <span>开发与维护岗位</span>
            <input
              value={devMaintainer}
              onChange={(e) => setDevMaintainer(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>接收范围</span>
            <input
              value={receiverScope}
              onChange={(e) => setReceiverScope(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>月度预算（元）</span>
            <input
              type="number"
              min="0"
              step="0.01"
              value={monthlyBudget}
              onChange={(e) => setMonthlyBudget(e.target.value)}
            />
          </label>
          <label className="field">
            <span>证据编号或资料位置</span>
            <input
              value={evidenceText}
              onChange={(e) => setEvidenceText(e.target.value)}
            />
          </label>
          <label className="field">
            <span>预算与投入依据</span>
            <textarea
              rows={2}
              value={budgetBasis}
              onChange={(e) => setBudgetBasis(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>处理依据与后续事项</span>
            <textarea
              rows={2}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </label>
          <label className="field checkbox">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            <span>已核对当前对象、范围、材料版本与本次结论</span>
          </label>
          <div className="actions">
            <button
              className="button primary"
              type="submit"
              disabled={saveMutation.isPending || !activeUseCase}
            >
              {saveMutation.isPending ? "保存中..." : "保存核查记录"}
            </button>
          </div>
        </form>
      </Panel>

      <Panel title="建设处理与资源决定记录">
        {decisions.length > 0 ? (
          <RecordTable
            columns={[
              { header: "决定类型" },
              { header: "配置摘要" },
              { header: "依据说明" },
              { header: "决定人" },
              { header: "记录时间" },
            ]}
            rows={decisions.map((item) => ({
              cells: [
                item.decision_type,
                item.allocation_summary,
                item.reason,
                item.decided_by_name,
                formatDateTime(item.decided_at),
              ],
            }))}
            target="B08"
          />
        ) : (
          <p className="caption">当前用例尚无资源配置决定记录。</p>
        )}
      </Panel>
    </>
  );
}

export function ReadinessReviewPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sceneParam = params.get("scene");
  const useCaseParam = params.get("use_case");

  const scenesQuery = useQuery({
    queryKey: resourceKey(context, "gov-ready-scenes"),
    queryFn: ({ signal }) => listScenes(api, { limit: 100 }, signal),
  });
  const useCasesQuery = useQuery({
    queryKey: resourceKey(context, "gov-ready-use-cases"),
    queryFn: ({ signal }) => listUseCases(api, { limit: 100 }, signal),
  });
  const readinessQuery = useQuery({
    queryKey: resourceKey(context, "gov-ready-list"),
    queryFn: ({ signal }) => listReadiness(api, { limit: 100 }, signal),
  });

  const scenes = scenesQuery.data?.items ?? [];
  const useCases = useCasesQuery.data?.items ?? [];
  const readinessList = readinessQuery.data?.items ?? [];

  const activeScene =
    (sceneParam ? scenes.find((s) => s.scene_id === sceneParam) : undefined) ??
    scenes[0] ??
    null;
  const activeUseCase = matchUseCaseForScene(activeScene, useCases, useCaseParam);
  const activeReadiness: ReadinessView | null =
    (activeUseCase
      ? readinessList.find((r) => r.use_case_id === activeUseCase.use_case_id)
      : undefined) ??
    readinessList[0] ??
    null;

  const [reviewDecision, setReviewDecision] = useState<
    "CONTINUE" | "REQUEST_CHANGES" | "DEFER" | "REJECT"
  >("CONTINUE");
  const [scopeVersionLabel, setScopeVersionLabel] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const [evidenceText, setEvidenceText] = useState("");
  const [reason, setReason] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [actionMode, setActionMode] = useState<"review" | "approve" | "create">("review");
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!activeReadiness) {
      setScopeVersionLabel("v1.0");
      setValidUntil("");
      setEvidenceText("");
      setReason("");
      setConfirmed(false);
      return;
    }
    setScopeVersionLabel(activeReadiness.scope_version_label ?? `v${activeReadiness.revision}`);
    setValidUntil(
      activeReadiness.valid_until ? activeReadiness.valid_until.slice(0, 10) : "",
    );
    setEvidenceText(activeReadiness.evidence_ref);
    setReason(activeReadiness.reason ?? "");
    setConfirmed(false);
  }, [activeReadiness?.readiness_id, activeReadiness?.version]);

  const submitMutation = useMutation({
    mutationFn: async () => {
      if (!confirmed) {
        throw new Error("请先勾选核对当前对象、范围、材料版本与本次结论");
      }
      const controller = new AbortController();
      const evRefs = splitRefs(evidenceText);
      if (actionMode === "create" || !activeReadiness) {
        if (!activeUseCase) throw new Error("请先选择有效的建设用例");
        return createReadiness(
          api,
          {
            use_case_id: activeUseCase.use_case_id,
            revision: "1",
            owner_id: activeUseCase.owner_id,
            scope_ref: activeUseCase.scope_ref,
            evidence_ref: activeUseCase.scope_ref,
            checks: CHECK_KINDS.map((item) => ({
              kind: item.kind,
              evidence_refs:
                evRefs.length > 0 ? evRefs : ["evidence:readiness-checklist"],
              status: "SATISFIED" as ReadinessCheckStatus,
              reason: reason.trim() || `${item.label}核查通过`,
            })),
            scope_version_label: scopeVersionLabel.trim() || "v1.0",
            valid_until: validUntil ? `${validUntil}T23:59:59Z` : null,
          },
          idempotencyKey("create-readiness"),
          controller.signal,
        );
      }
      if (actionMode === "approve") {
        return approveReadiness(
          api,
          activeReadiness.readiness_id,
          {
            readiness_ref: activeReadiness.readiness_id,
            readiness_revision: activeReadiness.revision,
            evidence_refs:
              evRefs.length > 0 ? evRefs : [activeReadiness.evidence_ref],
            owner_id: activeReadiness.owner_id,
            scope_ref: activeReadiness.scope_ref,
            reason: reason.trim() || "九项就绪条件已满足，准入通过",
            scope_version_label: scopeVersionLabel.trim() || null,
            valid_until: validUntil ? `${validUntil}T23:59:59Z` : null,
          },
          activeReadiness.version,
          idempotencyKey("approve-readiness"),
          controller.signal,
        );
      }
      return reviewReadiness(
        api,
        activeReadiness.readiness_id,
        {
          decision: reviewDecision,
          evidence_refs:
            evRefs.length > 0 ? evRefs : [activeReadiness.evidence_ref],
          owner_id: activeReadiness.owner_id,
          scope_ref: activeReadiness.scope_ref,
          reason: reason.trim() || "记录就绪评审结论",
        },
        activeReadiness.version,
        idempotencyKey("review-readiness"),
        controller.signal,
      );
    },
    onSuccess: (view) => {
      setSavedMsg(`就绪评审已保存：${view.decision_label}（v${view.version}）`);
      void readinessQuery.refetch();
      void useCasesQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="就绪评审"
        back={{ id: "B08", label: "责任与资源" }}
      />
      <SectionNav items={SCENE_SECTIONS} currentId="B09" />

      {readinessQuery.error ? <ErrorPanel error={readinessQuery.error} /> : null}
      {submitMutation.error ? <ErrorPanel error={submitMutation.error} /> : null}

      <Panel title="选择评审场景与就绪记录">
        <label className="field">
          <span>切换场景</span>
          <select
            value={activeScene?.scene_id ?? ""}
            onChange={(e) =>
              navigate(`/B09?scene=${encodeURIComponent(e.target.value)}`)
            }
          >
            {scenes.map((scene) => (
              <option key={scene.scene_id} value={scene.scene_id}>
                {scene.title}
              </option>
            ))}
          </select>
        </label>
        {activeReadiness ? (
          <Facts
            fields={{
              就绪编号: activeReadiness.readiness_id,
              评审结论: activeReadiness.decision_label,
              当前有效: activeReadiness.effective ? "是" : "否",
              适用范围版本: activeReadiness.scope_version_label ?? "未标注",
              有效期至: activeReadiness.valid_until
                ? formatDateTime(activeReadiness.valid_until)
                : "长期有效",
              缺口条件数: String(activeReadiness.missing_conditions.length),
            }}
          />
        ) : (
          <p className="caption">当前用例尚无就绪评审单，可填写下方表单创建九项核查单。</p>
        )}
      </Panel>

      {activeReadiness ? (
        <Panel title="九项就绪检查项详情">
          <RecordTable
            columns={[
              { header: "检查项" },
              { header: "状态", pill: true },
              { header: "证据数量" },
              { header: "说明" },
            ]}
            rows={activeReadiness.checks.map((item) => ({
              cells: [
                item.kind_label,
                item.status,
                String(item.evidence_refs.length),
                item.reason,
              ],
            }))}
            target="B09"
          />
        </Panel>
      ) : null}

      <Panel title="登记就绪评审">
        {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
        <form
          className="form-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setSavedMsg(null);
            submitMutation.mutate();
          }}
        >
          <label className="field">
            <span>处理方式</span>
            <select
              value={activeReadiness ? actionMode : "create"}
              onChange={(e) =>
                setActionMode(e.target.value as "review" | "approve" | "create")
              }
            >
              {activeReadiness ? (
                <>
                  <option value="review">登记阶段评审决定</option>
                  <option value="approve">批准正式准入</option>
                  <option value="create">发起新一轮就绪核查</option>
                </>
              ) : (
                <option value="create">创建就绪核查单</option>
              )}
            </select>
          </label>
          <label className="field">
            <span>评审决定</span>
            <select
              value={reviewDecision}
              onChange={(e) =>
                setReviewDecision(
                  e.target.value as "CONTINUE" | "REQUEST_CHANGES" | "DEFER" | "REJECT",
                )
              }
            >
              <option value="CONTINUE">通过 / 继续推进</option>
              <option value="REQUEST_CHANGES">补充材料</option>
              <option value="DEFER">暂缓</option>
              <option value="REJECT">不通过</option>
            </select>
          </label>
          <label className="field">
            <span>适用范围与版本</span>
            <input
              value={scopeVersionLabel}
              onChange={(e) => setScopeVersionLabel(e.target.value)}
            />
          </label>
          <label className="field">
            <span>有效期</span>
            <input
              type="date"
              value={validUntil}
              onChange={(e) => setValidUntil(e.target.value)}
            />
          </label>
          <label className="field">
            <span>证据编号或资料位置</span>
            <input
              value={evidenceText}
              onChange={(e) => setEvidenceText(e.target.value)}
            />
          </label>
          <label className="field">
            <span>处理依据与后续事项</span>
            <textarea
              rows={2}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
            />
          </label>
          <label className="field checkbox">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            <span>已核对当前对象、范围、材料版本与本次结论</span>
          </label>
          <div className="actions">
            <button className="button primary" type="submit" disabled={submitMutation.isPending}>
              {submitMutation.isPending ? "保存中..." : "保存核查记录"}
            </button>
          </div>
        </form>
      </Panel>
    </>
  );
}
