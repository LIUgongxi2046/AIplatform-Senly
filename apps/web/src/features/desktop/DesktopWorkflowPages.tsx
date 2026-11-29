import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { ApiError } from "../../lib/api";
import {
  ActionButton,
  ActionLink,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Panel,
  RecordTable,
} from "../../components/screen";
import { readCases } from "../cases/api";
import {
  createContextDraft,
  createContextGrant,
  getContextCapture,
  getContextTerms,
  getCurrentDeviceSessionId,
  getDataProcessingPolicy,
  idempotencyKey as contextKey,
  listContextGrants,
  listContextTargets,
  listVoiceSessions,
  requestContextGuidance,
  revokeContextGrant,
  type ContextCaptureView,
  type ContextGuidanceView,
} from "../context/api";
import {
  cancelRun,
  decideWait,
  getRun,
  listArtifacts,
  listNotifications,
  listRuns,
  listWaits,
} from "../runtime/api";
import {
  getAssistantSettings,
  getCurrentSession,
  idempotencyKey as desktopKey,
  revokeSession,
} from "./api";
import { DesktopStage } from "./DesktopStage";
import {
  hasNativeBridge,
  invokeNativeCapture,
  invokeNativeStopCapture,
  invokeNativeStopInput,
} from "./native";
import { StateView } from "./support";

function uuidKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

function isMissingSessionError(error: unknown): boolean {
  return (
    error instanceof ApiError &&
    error.status === 404 &&
    error.envelope.code === "DESKTOP_SESSION_UNAVAILABLE"
  );
}

function blockingSessionError(error: unknown): unknown {
  return isMissingSessionError(error) ? null : error;
}

function MissingSessionNotice() {
  return (
    <StatusPanel state="empty">
      <p>当前账号尚未激活受控桌面客户端会话，可先前往 Y01 安装配对 HeySenly 客户端。</p>
      <ActionLink href="#Y01" label="前往客户端安装与接入 (Y01)" kind="button" />
    </StatusPanel>
  );
}

export function ContinuousGuidancePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const grantParam = params.get("grant");
  const targetParam = params.get("target");
  const [selectedTarget, setSelectedTarget] = useState(targetParam ?? "");
  const [purpose, setPurpose] = useState("连续屏幕窗口工作指导与操作提示");
  const [confirmed, setConfirmed] = useState(false);
  const [question, setQuestion] = useState("请识别当前窗口业务界面并给出逐步操作建议与注意事项");
  const [textExcerpt, setTextExcerpt] = useState("");
  const [capturedFrame, setCapturedFrame] = useState<ContextCaptureView | null>(null);
  const [guidanceResult, setGuidanceResult] = useState<ContextGuidanceView | null>(null);
  const [stopNotice, setStopNotice] = useState<string | null>(null);

  const targetsQuery = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const sessionQuery = useQuery({
    queryKey: resourceKey(context, "context-device-session"),
    queryFn: ({ signal }) => getCurrentDeviceSessionId(api, signal),
  });
  const policyQuery = useQuery({
    queryKey: resourceKey(context, "context-policy"),
    queryFn: ({ signal }) => getDataProcessingPolicy(api, signal),
  });
  const termsQuery = useQuery({
    queryKey: resourceKey(context, "context-terms"),
    queryFn: ({ signal }) => getContextTerms(api, signal),
  });
  const settingsQuery = useQuery({
    queryKey: resourceKey(context, "desktop-assistant-settings"),
    queryFn: ({ signal }) => getAssistantSettings(api, signal),
  });
  const grantsQuery = useQuery({
    queryKey: resourceKey(context, "context-active-grants"),
    enabled: Boolean(sessionQuery.data?.desktop_session_id),
    queryFn: ({ signal }) =>
      listContextGrants(
        api,
        { device_session_id: sessionQuery.data!.desktop_session_id, state: "Active", limit: 10 },
        signal,
      ),
  });

  const targets = targetsQuery.data?.items ?? [];
  const activeTargetId = selectedTarget || targetParam || targets[0]?.target_id || "";

  const grantMutation = useMutation({
    mutationFn: () =>
      createContextGrant(
        api,
        {
          device_session_id: sessionQuery.data!.desktop_session_id,
          types: ["window", "selection"],
          targets: [activeTargetId],
          purpose: purpose.trim(),
          expires_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
        },
        contextKey("continuous-guidance"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      setStopNotice(null);
      void grantsQuery.refetch();
    },
  });

  const existingGrant =
    grantMutation.data ??
    (grantParam
      ? grantsQuery.data?.items.find((g) => g.context_grant_id === grantParam)
      : undefined) ??
    grantsQuery.data?.items[0] ??
    null;

  const captureMutation = useMutation({
    mutationFn: async () => {
      if (!existingGrant || !sessionQuery.data) {
        throw new Error("请先确认窗口上下文采集授权后再捕获画面");
      }
      const targetForGrant = existingGrant.targets[0] ?? activeTargetId;
      const nativeResponse = await invokeNativeCapture(
        sessionQuery.data.desktop_session_id,
        existingGrant.context_grant_id,
        targetForGrant,
      );
      if (!nativeResponse.result_ref) {
        throw new Error("本地采集服务未返回有效的截图引用");
      }
      return getContextCapture(
        api,
        nativeResponse.result_ref,
        new AbortController().signal,
      );
    },
    onSuccess: (frame) => {
      setCapturedFrame(frame);
      setStopNotice(null);
    },
  });

  const guidanceMutation = useMutation({
    mutationFn: () => {
      if (!existingGrant) {
        return Promise.reject(new Error("请先授予或选择有效的上下文采集授权"));
      }
      return requestContextGuidance(
        api,
        {
          context_grant_id: existingGrant.context_grant_id,
          target_ref: capturedFrame?.target_ref ?? existingGrant.targets[0] ?? activeTargetId,
          question: question.trim(),
          capture_ref: capturedFrame?.capture_ref ?? null,
          window_title: capturedFrame?.window_title ?? null,
          text_excerpt: textExcerpt.trim() || null,
        },
        contextKey("multimodal-guidance"),
        new AbortController().signal,
      );
    },
    onSuccess: (result) => {
      setGuidanceResult(result);
    },
  });

  const stopAllMutation = useMutation({
    mutationFn: async () => {
      if (hasNativeBridge() && sessionQuery.data) {
        await invokeNativeStopCapture(
          sessionQuery.data.desktop_session_id,
          "员工从 Y05 主动停止屏幕采帧并撤回授权",
        );
      }
      if (existingGrant) {
        await revokeContextGrant(
          api,
          existingGrant.context_grant_id,
          {
            expected_version: existingGrant.version,
            reason: "员工停止连续指导采集",
          },
          contextKey("revoke-y05"),
          new AbortController().signal,
        );
      }
    },
    onSuccess: () => {
      setCapturedFrame(null);
      setStopNotice("已发送独立停止采集指令并清理暂存窗口画面。");
      void grantsQuery.refetch();
    },
  });

  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">连续指导</h2>
          <StateView
            pending={targetsQuery.isPending || sessionQuery.isPending || policyQuery.isPending}
            error={targetsQuery.error ?? blockingSessionError(sessionQuery.error) ?? policyQuery.error}
          >
            {isMissingSessionError(sessionQuery.error) && <MissingSessionNotice />}
            <form
              id="business-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (confirmed && activeTargetId) grantMutation.mutate();
              }}
            >
              <div className="form-grid one-column">
                <Facts
                  fields={{
                    连续监听设置: settingsQuery.data?.continuous_listening ? "已开启" : "手动触发",
                    处理区域: policyQuery.data?.processing_region ?? "华南一区",
                    保留策略: policyQuery.data?.task_retention ?? "-",
                    服务条款: termsQuery.data?.version_label ?? "-",
                    原生通道: hasNativeBridge() ? "Electron 受控桌面端已就绪" : "浏览器预览模式",
                  }}
                />
                <label className="field">
                  <span>持续指导窗口目标</span>
                  <select
                    value={activeTargetId}
                    onChange={(e) => setSelectedTarget(e.target.value)}
                    required
                  >
                    {targets.map((target) => (
                      <option key={target.target_id} value={target.target_id}>
                        {target.target_name} ({target.application})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>指导任务用途</span>
                  <input
                    value={purpose}
                    onChange={(e) => setPurpose(e.target.value)}
                    required
                  />
                </label>
                <label className="review-checks">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    onChange={(e) => setConfirmed(e.target.checked)}
                    required
                  />{" "}
                  确认当前窗口在连续指导期间仅按授权范围采帧分析
                </label>
              </div>
              <div className="form-actions">
                <button
                  type="button"
                  className="button"
                  onClick={() => navigate("/Y01")}
                >
                  返回助手首页
                </button>
                <button
                  type="submit"
                  className="button primary"
                  disabled={grantMutation.isPending || !confirmed || !activeTargetId}
                >
                  {grantMutation.isPending ? "授权中..." : "开始连续指导"}
                </button>
              </div>
            </form>

            {existingGrant ? (
              <div className="panel panel-pad section-space">
                <Facts
                  fields={{
                    上下文授权ID: existingGrant.context_grant_id,
                    授权状态: existingGrant.state_label,
                    到期时间: existingGrant.expires_at,
                  }}
                />
                <div className="form-actions">
                  {hasNativeBridge() ? (
                    <ActionButton
                      action="native-capture"
                      label={captureMutation.isPending ? "捕获窗口中..." : "捕获受控窗口截图"}
                      primary
                      onClick={() => captureMutation.mutate()}
                    />
                  ) : null}
                  <ActionButton
                    action="stop-capture"
                    label={stopAllMutation.isPending ? "停止中..." : "停止采集并撤回授权"}
                    onClick={() => stopAllMutation.mutate()}
                  />
                </div>
                {captureMutation.error ? <ErrorPanel error={captureMutation.error} /> : null}
                {stopAllMutation.error ? <ErrorPanel error={stopAllMutation.error} /> : null}
                {stopNotice ? <p className="saved-status">{stopNotice}</p> : null}

                {capturedFrame ? (
                  <div className="section-space">
                    <p className="caption">
                      已授权截取：{capturedFrame.window_title} ({capturedFrame.width ?? "-"}×
                      {capturedFrame.height ?? "-"})
                    </p>
                    <img
                      src={capturedFrame.image_data_url}
                      alt={capturedFrame.window_title}
                      className="capture-preview"
                    />
                  </div>
                ) : null}

                <form
                  className="form-grid one-column section-space"
                  onSubmit={(e) => {
                    e.preventDefault();
                    guidanceMutation.mutate();
                  }}
                >
                  <label className="field">
                    <span>多模态操作指导问题</span>
                    <input
                      value={question}
                      onChange={(e) => setQuestion(e.target.value)}
                      required
                    />
                  </label>
                  <label className="field">
                    <span>窗口关键文本摘录（可选）</span>
                    <textarea
                      rows={2}
                      value={textExcerpt}
                      onChange={(e) => setTextExcerpt(e.target.value)}
                    />
                  </label>
                  <button
                    type="submit"
                    className="button primary"
                    disabled={guidanceMutation.isPending}
                  >
                    {guidanceMutation.isPending ? "分析中..." : "生成多模态指导标注"}
                  </button>
                </form>

                {guidanceMutation.error ? <ErrorPanel error={guidanceMutation.error} /> : null}

                {guidanceResult ? (
                  <div className="section-space">
                    <Facts
                      fields={{
                        指导摘要: guidanceResult.summary,
                        模型版本: guidanceResult.model_version,
                        调用ID: guidanceResult.model_call_id ?? "-",
                      }}
                    />
                    <RecordTable
                      columns={[
                        { header: "步骤" },
                        { header: "操作要点" },
                        { header: "界面标注区域" },
                        { header: "注意事项" },
                      ]}
                      rows={guidanceResult.steps.map((step) => ({
                        cells: [
                          String(step.step_index),
                          `${step.title}：${step.instruction}`,
                          step.highlight_region ?? "-",
                          step.caution ?? "-",
                        ],
                      }))}
                      target="Y05"
                    />
                  </div>
                ) : null}
              </div>
            ) : null}
            {grantMutation.error ? <ErrorPanel error={grantMutation.error} /> : null}
          </StateView>
        </>
      }
    />
  );
}

export function DictationDraftConfirmPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const voiceQuery = useQuery({
    queryKey: resourceKey(context, "context-voice"),
    queryFn: ({ signal }) => listVoiceSessions(api, signal),
  });
  const targetsQuery = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const sessionQuery = useQuery({
    queryKey: resourceKey(context, "context-device-session"),
    queryFn: ({ signal }) => getCurrentDeviceSessionId(api, signal),
  });

  const voiceItems = voiceQuery.data?.items ?? [];
  const targetItems = targetsQuery.data?.items ?? [];
  const [selectedVoiceId, setSelectedVoiceId] = useState("");
  const [targetId, setTargetId] = useState("");
  const [transcript, setTranscript] = useState("");
  const [objectField, setObjectField] = useState("");
  const [quantityField, setQuantityField] = useState("");
  const [noteField, setNoteField] = useState("");
  const [verified, setVerified] = useState(false);

  const activeVoice =
    voiceItems.find((item) => item.voice_session_id === selectedVoiceId) ?? voiceItems[0];
  const activeTargetId = targetId || targetItems[0]?.target_id || "";

  useEffect(() => {
    if (!activeVoice) return;
    setTranscript((prev) => prev || activeVoice.transcript);
    const fields = activeVoice.key_fields ?? {};
    setObjectField((prev) => prev || String(fields["对象"] ?? fields["商品"] ?? ""));
    setQuantityField((prev) => prev || String(fields["数量"] ?? ""));
  }, [activeVoice]);

  const draftMutation = useMutation({
    mutationFn: () =>
      createContextDraft(
        api,
        {
          device_session_id: sessionQuery.data!.desktop_session_id,
          target_ref: activeTargetId,
          purpose: "口述草稿人工确认",
          transcript: transcript.trim(),
          key_fields: {
            对象: objectField,
            数量: quantityField,
            备注: noteField,
          },
          verified,
        },
        contextKey("dictation-confirm"),
        new AbortController().signal,
      ),
    onSuccess: () => navigate("/Y08"),
  });

  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">口述草稿确认</h2>
          <StateView
            pending={voiceQuery.isPending || targetsQuery.isPending || sessionQuery.isPending}
            error={voiceQuery.error ?? targetsQuery.error ?? blockingSessionError(sessionQuery.error)}
          >
            {isMissingSessionError(sessionQuery.error) && <MissingSessionNotice />}
            <form
              id="business-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (activeTargetId && transcript.trim()) draftMutation.mutate();
              }}
            >
              <div className="form-grid one-column">
                {voiceItems.length > 0 ? (
                  <label className="field">
                    <span>近期语音识别记录</span>
                    <select
                      value={selectedVoiceId || voiceItems[0]!.voice_session_id}
                      onChange={(e) => {
                        setSelectedVoiceId(e.target.value);
                        const chosen = voiceItems.find(
                          (item) => item.voice_session_id === e.target.value,
                        );
                        if (chosen) setTranscript(chosen.transcript);
                      }}
                    >
                      {voiceItems.map((item) => (
                        <option key={item.voice_session_id} value={item.voice_session_id}>
                          {item.target_name ?? "口述记录"} · {item.transcript.slice(0, 36)}
                        </option>
                      ))}
                    </select>
                  </label>
                ) : null}
                <label className="field">
                  <span>写入目标应用窗口</span>
                  <select
                    value={activeTargetId}
                    onChange={(e) => setTargetId(e.target.value)}
                    required
                  >
                    {targetItems.map((item) => (
                      <option key={item.target_id} value={item.target_id}>
                        {item.target_name} ({item.application})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>识别文本</span>
                  <textarea
                    rows={3}
                    value={transcript}
                    onChange={(e) => setTranscript(e.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  <span>关键业务对象</span>
                  <input
                    value={objectField}
                    onChange={(e) => setObjectField(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>数量/参数</span>
                  <input
                    value={quantityField}
                    onChange={(e) => setQuantityField(e.target.value)}
                  />
                </label>
                <label className="field">
                  <span>补充备注</span>
                  <input
                    value={noteField}
                    onChange={(e) => setNoteField(e.target.value)}
                  />
                </label>
                <label className="review-checks">
                  <input
                    type="checkbox"
                    checked={verified}
                    onChange={(e) => setVerified(e.target.checked)}
                    required
                  />{" "}
                  已逐字核对口述草稿字段与目标窗口
                </label>
              </div>
              <div className="form-actions">
                <ActionLink href="#Y20" label="返回语音目标" kind="button" />
                <button
                  type="submit"
                  className="button primary"
                  disabled={draftMutation.isPending || !verified}
                >
                  {draftMutation.isPending ? "保存草稿..." : "确认草稿并制定动作计划"}
                </button>
              </div>
            </form>
            {draftMutation.error ? <ErrorPanel error={draftMutation.error} /> : null}
          </StateView>
        </>
      }
    />
  );
}

export function ActionPlanPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const sessionQuery = useQuery({
    queryKey: resourceKey(context, "desktop-current-session"),
    queryFn: ({ signal }) => getCurrentSession(api, signal),
  });
  const targetsQuery = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "desktop-action-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 10 }),
  });

  const session = sessionQuery.data;
  const targets = targetsQuery.data?.items ?? [];
  const runs = runsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="动作计划"
        back={{ id: "Y01", label: "桌面助手" }}
        actions={
          <ActionLink href="#Y09" label="进入执行授权" kind="button primary" />
        }
      />

      {sessionQuery.error ? <ErrorPanel error={sessionQuery.error} /> : null}
      {targetsQuery.error ? <ErrorPanel error={targetsQuery.error} /> : null}
      {runsQuery.error ? <ErrorPanel error={runsQuery.error} /> : null}

      <div className="configuration">
        <Panel title="桌面执行租约与目标约束">
          <Facts
            fields={{
              当前桌面会话: session ? session.desktop_session_id.slice(0, 8) : "未连接",
              会话状态: session?.state_label ?? "待激活",
              可用目标窗口数: String(targets.length),
              前置门禁: "正式动作执行前必须通过员工目标核对与 CP03 权限检查",
            }}
          />
          <div className="form-actions">
            <ActionLink href="#Y07" label="核对口述草稿" kind="button" />
            <ActionLink href="#Y09" label="前往执行授权" kind="button primary" />
          </div>
        </Panel>

        <Panel title="最近桌面与业务运行计划">
          {runs.length > 0 ? (
            <RecordTable
              columns={[
                { header: "运行ID" },
                { header: "应用清单" },
                { header: "业务状态" },
                { header: "状态", pill: true },
              ]}
              rows={runs.map((run) => ({
                cells: [
                  run.run_id,
                  run.manifest_id.slice(0, 8),
                  run.business_state.state ?? run.metering_state,
                  run.execution_state,
                ],
                target: `/Y10?run=${encodeURIComponent(run.run_id)}`,
              }))}
              target="Y10"
              onOpen={(row) => {
                if (row.target) navigate(row.target);
              }}
            />
          ) : (
            <p className="caption">暂无关联运行记录。</p>
          )}
        </Panel>
      </div>
    </>
  );
}

export function ExecutionGrantPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const sessionQuery = useQuery({
    queryKey: resourceKey(context, "context-device-session"),
    queryFn: ({ signal }) => getCurrentDeviceSessionId(api, signal),
  });
  const targetsQuery = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const policyQuery = useQuery({
    queryKey: resourceKey(context, "context-policy"),
    queryFn: ({ signal }) => getDataProcessingPolicy(api, signal),
  });

  const targets = targetsQuery.data?.items ?? [];
  const [selectedTarget, setSelectedTarget] = useState("");
  const [purpose, setPurpose] = useState("受控桌面执行单步录入");
  const [durationMinutes, setDurationMinutes] = useState(15);
  const [verified, setVerified] = useState(false);

  const activeTargetId = selectedTarget || targets[0]?.target_id || "";

  const grantMutation = useMutation({
    mutationFn: () =>
      createContextGrant(
        api,
        {
          device_session_id: sessionQuery.data!.desktop_session_id,
          types: ["window", "selection"],
          targets: [activeTargetId],
          purpose: purpose.trim(),
          expires_at: new Date(Date.now() + Number(durationMinutes) * 60 * 1000).toISOString(),
        },
        contextKey("exec-grant"),
        new AbortController().signal,
      ),
    onSuccess: () => navigate("/Y10"),
  });

  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">执行授权</h2>
          <StateView
            pending={sessionQuery.isPending || targetsQuery.isPending || policyQuery.isPending}
            error={blockingSessionError(sessionQuery.error) ?? targetsQuery.error ?? policyQuery.error}
          >
            {isMissingSessionError(sessionQuery.error) && <MissingSessionNotice />}
            <form
              id="business-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (verified && activeTargetId) grantMutation.mutate();
              }}
            >
              <div className="form-grid one-column">
                <Facts
                  fields={{
                    桌面会话: sessionQuery.data?.desktop_session_id.slice(0, 8) ?? "-",
                    处理区域: policyQuery.data?.processing_region ?? "-",
                    权限校验原则: "仅限本人当前OS会话与所选目标，可随时一键停止",
                  }}
                />
                <label className="field">
                  <span>授权目标应用窗口</span>
                  <select
                    value={activeTargetId}
                    onChange={(e) => setSelectedTarget(e.target.value)}
                    required
                  >
                    {targets.map((target) => (
                      <option key={target.target_id} value={target.target_id}>
                        {target.target_name} ({target.application})
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>授权执行目的</span>
                  <input
                    value={purpose}
                    onChange={(e) => setPurpose(e.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  <span>租约有效时长 (分钟)</span>
                  <input
                    type="number"
                    min={1}
                    max={120}
                    value={durationMinutes}
                    onChange={(e) => setDurationMinutes(Number(e.target.value))}
                    required
                  />
                </label>
                <label className="review-checks">
                  <input
                    type="checkbox"
                    checked={verified}
                    onChange={(e) => setVerified(e.target.checked)}
                    required
                  />{" "}
                  确认在目标切换或锁屏时立即收回本地输入能力
                </label>
              </div>
              <div className="form-actions">
                <ActionLink href="#Y08" label="返回动作计划" kind="button" />
                <button
                  type="submit"
                  className="button primary"
                  disabled={grantMutation.isPending || !verified || !activeTargetId}
                >
                  {grantMutation.isPending ? "授予中..." : "授予受控执行租约"}
                </button>
              </div>
            </form>
            {grantMutation.error ? <ErrorPanel error={grantMutation.error} /> : null}
          </StateView>
        </>
      }
    />
  );
}

export function ExecutionTakeoverPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runParam = params.get("run");

  const sessionQuery = useQuery({
    queryKey: resourceKey(context, "desktop-current-session"),
    queryFn: ({ signal }) => getCurrentSession(api, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "desktop-takeover-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 10 }),
  });
  const waitsQuery = useQuery({
    queryKey: resourceKey(context, "desktop-takeover-waits"),
    queryFn: ({ signal }) => listWaits(api, signal, { status: "Pending", limit: 10 }),
  });

  const runs = runsQuery.data?.items ?? [];
  const activeRun =
    (runParam ? runs.find((item) => item.run_id === runParam) : undefined) ?? runs[0] ?? null;

  const stopRunMutation = useMutation({
    mutationFn: async () => {
      if (hasNativeBridge() && sessionQuery.data?.desktop_session_id) {
        await invokeNativeStopInput(
          sessionQuery.data.desktop_session_id,
          "员工从 Y10 执行与接管页触发本地独立停止",
        );
      }
      return cancelRun(
        api,
        activeRun!.run_id,
        activeRun!.version,
        "员工从执行与接管页触发独立停止",
        uuidKey("takeover-stop"),
        new AbortController().signal,
      );
    },
    onSuccess: () => {
      runsQuery.refetch();
      navigate(`/Y11?run=${encodeURIComponent(activeRun!.run_id)}`);
    },
  });

  const revokeDesktopMutation = useMutation({
    mutationFn: async () => {
      if (hasNativeBridge() && sessionQuery.data?.desktop_session_id) {
        await invokeNativeStopInput(
          sessionQuery.data.desktop_session_id,
          "员工人工接管撤回本地桌面执行租约",
        );
      }
      return revokeSession(
        api,
        sessionQuery.data!.desktop_session_id,
        {
          expected_version: sessionQuery.data!.version,
          reason: "员工人工接管并撤回桌面执行授权",
        },
        desktopKey("takeover-revoke"),
        new AbortController().signal,
      );
    },
    onSuccess: () => {
      sessionQuery.refetch();
      navigate("/Y11");
    },
  });

  return (
    <>
      <PageHead
        title="执行与接管"
        back={{ id: "Y09", label: "执行授权" }}
        actions={
          <ActionLink href="#Y11" label="核查停止后结果" kind="button" />
        }
      />

      {sessionQuery.error ? <ErrorPanel error={sessionQuery.error} /> : null}
      {runsQuery.error ? <ErrorPanel error={runsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "桌面会话状态", value: sessionQuery.data?.state_label ?? "待认证" },
          { label: "当前活跃任务", value: String(runs.length) },
          { label: "待人工接管项", value: String(waitsQuery.data?.items.length ?? 0) },
          { label: "独立停止信号", value: "就绪" },
        ]}
      />

      <div className="configuration">
        <Panel title="人工接管与独立停止控制">
          {activeRun ? (
            <Facts
              fields={{
                当前跟踪运行ID: activeRun.run_id,
                执行状态: activeRun.execution_state,
                当前版本: activeRun.version,
                应用清单: activeRun.manifest_id.slice(0, 8),
                业务状态: activeRun.business_state.state ?? activeRun.metering_state,
              }}
            />
          ) : (
            <p className="caption">当前无运行中任务。</p>
          )}
          <div className="form-actions">
            {activeRun && !["Succeeded", "Failed", "Cancelled"].includes(activeRun.execution_state) ? (
              <ActionButton
                action="stop-run"
                label={stopRunMutation.isPending ? "正在停止..." : "停止当前运行任务"}
                primary
                onClick={() => stopRunMutation.mutate()}
              />
            ) : null}
            {sessionQuery.data && sessionQuery.data.state === "Authenticated" ? (
              <ActionButton
                action="revoke-desktop"
                label={revokeDesktopMutation.isPending ? "撤回中..." : "立即撤回桌面执行租约"}
                onClick={() => revokeDesktopMutation.mutate()}
              />
            ) : null}
          </div>
          {stopRunMutation.error ? <ErrorPanel error={stopRunMutation.error} /> : null}
          {revokeDesktopMutation.error ? <ErrorPanel error={revokeDesktopMutation.error} /> : null}
        </Panel>

        <Panel title="等待接管队列">
          {waitsQuery.data && waitsQuery.data.items.length > 0 ? (
            <RecordTable
              columns={[
                { header: "等待ID" },
                { header: "类型" },
                { header: "说明" },
                { header: "状态", pill: true },
              ]}
              rows={waitsQuery.data.items.map((wait) => ({
                cells: [
                  wait.wait_id.slice(0, 8),
                  wait.kind,
                  wait.question ?? wait.purpose,
                  wait.status,
                ],
                target: `/R03?run=${encodeURIComponent(wait.run_id)}&wait=${encodeURIComponent(wait.wait_id)}`,
              }))}
              target="R03"
              onOpen={(row) => {
                if (row.target) navigate(row.target);
              }}
            />
          ) : (
            <p className="caption">暂无待人工接管事项。</p>
          )}
        </Panel>
      </div>
    </>
  );
}

export function StoppedOutcomeCheckPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runParam = params.get("run");

  const runsQuery = useQuery({
    queryKey: resourceKey(context, "stopped-check-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 15 }),
  });

  const runs = runsQuery.data?.items ?? [];
  const selectedRunId = runParam || runs[0]?.run_id || null;

  const detailRunQuery = useQuery({
    queryKey: resourceKey(context, "stopped-check-run", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => getRun(api, selectedRunId!, signal),
  });
  const artifactsQuery = useQuery({
    queryKey: resourceKey(context, "stopped-check-artifacts", selectedRunId),
    enabled: Boolean(selectedRunId),
    queryFn: ({ signal }) => listArtifacts(api, selectedRunId!, signal),
  });

  const run = detailRunQuery.data;
  const artifacts = artifactsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="停止后的结果核查"
        back={{ id: "Y10", label: "执行与接管" }}
        actions={
          selectedRunId ? (
            <ActionLink
              href={`#R02?run=${encodeURIComponent(selectedRunId)}`}
              label="查看完整运行详情"
              kind="button primary"
            />
          ) : null
        }
      />

      {runsQuery.error ? <ErrorPanel error={runsQuery.error} /> : null}
      {detailRunQuery.error ? <ErrorPanel error={detailRunQuery.error} /> : null}

      {runs.length > 0 ? (
        <Panel title="选择已停止或已完成任务">
          <label className="field">
            <span>运行记录</span>
            <select
              value={selectedRunId ?? ""}
              onChange={(e) => navigate(`/Y11?run=${encodeURIComponent(e.target.value)}`)}
            >
              {runs.map((item) => (
                <option key={item.run_id} value={item.run_id}>
                  {item.run_id.slice(0, 8)} · {item.execution_state} · {item.created_at}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {run ? (
        <Panel title="目标端停止后状态核查">
          <Facts
            fields={{
              运行ID: run.run_id,
              最终执行状态: run.execution_state,
              版本号: run.version,
              应用清单: run.manifest_id.slice(0, 8),
              业务状态: run.business_state.state ?? "已终止",
              产物数量: String(artifacts.length),
            }}
          />
        </Panel>
      ) : null}

      <Panel title="已保存中间与最终产物">
        {artifacts.length > 0 ? (
          <RecordTable
            columns={[
              { header: "产物名称" },
              { header: "资源类型" },
              { header: "对象ID" },
              { header: "版本" },
              { header: "生成时间" },
            ]}
            rows={artifacts.map((art) => ({
              cells: [art.label, art.resource_type, art.object_id, art.version, art.created_at],
            }))}
            target="R02"
          />
        ) : (
          <p className="caption">该运行任务在停止前未写入持久化产物。</p>
        )}
      </Panel>
    </>
  );
}

export function DeviceWaitPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const sessionQuery = useQuery({
    queryKey: resourceKey(context, "desktop-current-session"),
    queryFn: ({ signal }) => getCurrentSession(api, signal),
  });
  const waitsQuery = useQuery({
    queryKey: resourceKey(context, "desktop-pending-waits"),
    queryFn: ({ signal }) => listWaits(api, signal, { status: "Pending", limit: 15 }),
  });

  const waits = waitsQuery.data?.items ?? [];
  const firstWait = waits[0] ?? null;
  const [comment, setComment] = useState("本机已确认授权并完成校验，恢复任务执行");

  const confirmWaitMutation = useMutation({
    mutationFn: () =>
      decideWait(
        api,
        firstWait!.wait_id,
        {
          decision:
            firstWait!.question !== null
              ? { kind: "ANSWER", answer: { note: comment.trim() } }
              : { kind: "APPROVE" },
          parameter_hash: firstWait!.parameter_hash,
          expected_version: firstWait!.version,
          evidence_refs: [],
        },
        uuidKey("device-wait-approve"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      waitsQuery.refetch();
      navigate(`/R02?run=${encodeURIComponent(firstWait!.run_id)}`);
    },
  });

  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">等待设备</h2>
          <StateView
            pending={sessionQuery.isPending || waitsQuery.isPending}
            error={blockingSessionError(sessionQuery.error) ?? waitsQuery.error}
          >
            {isMissingSessionError(sessionQuery.error) && <MissingSessionNotice />}
            <Facts
              fields={{
                设备连接状态: sessionQuery.data ? sessionQuery.data.state_label : "离线或未连接",
                设备ID: sessionQuery.data?.device_id.slice(0, 8) ?? "未绑定",
                待本机确认任务数: String(waits.length),
              }}
            />
            {firstWait ? (
              <form
                id="business-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  confirmWaitMutation.mutate();
                }}
              >
                <div className="form-grid one-column">
                  <Facts
                    fields={{
                      等待编号: firstWait.wait_id.slice(0, 8),
                      所属运行: firstWait.run_id.slice(0, 8),
                      等待原因: firstWait.question ?? firstWait.purpose,
                      过期时间: firstWait.expires_at,
                    }}
                  />
                  <label className="field">
                    <span>设备现场确认说明</span>
                    <input
                      value={comment}
                      onChange={(e) => setComment(e.target.value)}
                      required
                    />
                  </label>
                </div>
                <div className="form-actions">
                  <ActionLink href="#Z04" label="检查设备状态" kind="button" />
                  <button
                    type="submit"
                    className="button primary"
                    disabled={confirmWaitMutation.isPending}
                  >
                    {confirmWaitMutation.isPending ? "确认中..." : "确认设备就绪并恢复任务"}
                  </button>
                </div>
              </form>
            ) : (
              <div className="form-actions">
                <ActionLink href="#Z04" label="查看设备接入状态" kind="button" />
                <ActionLink href="#Y01" label="返回桌面首页" kind="button primary" />
              </div>
            )}
            {confirmWaitMutation.error ? <ErrorPanel error={confirmWaitMutation.error} /> : null}
          </StateView>
        </>
      }
    />
  );
}

export function MobileEntryPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const casesQuery = useQuery({
    queryKey: resourceKey(context, "mobile-cases"),
    queryFn: ({ signal }) => readCases(api, signal, { limit: 10 }),
  });
  const waitsQuery = useQuery({
    queryKey: resourceKey(context, "mobile-waits"),
    queryFn: ({ signal }) => listWaits(api, signal, { status: "Pending", limit: 10 }),
  });
  const notificationsQuery = useQuery({
    queryKey: resourceKey(context, "mobile-notifications"),
    queryFn: ({ signal }) => listNotifications(api, context, signal, { limit: 10 }),
  });

  const cases = casesQuery.data?.items ?? [];
  const waits = waitsQuery.data?.items ?? [];
  const notifications = notificationsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="个人任务移动入口"
        back={{ id: "W01", label: "我的工作" }}
        actions={
          <ActionLink href="#Y15" label="移动任务与成果" kind="button primary" />
        }
      />

      {casesQuery.error ? <ErrorPanel error={casesQuery.error} /> : null}
      {waitsQuery.error ? <ErrorPanel error={waitsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "我的待办事项", value: String(cases.length) },
          { label: "待确认审批", value: String(waits.length) },
          { label: "工作台提醒", value: String(notifications.length) },
          { label: "云端同步", value: "实时" },
        ]}
      />

      <Panel title="移动端快速处理事项">
        {cases.length > 0 ? (
          <RecordTable
            columns={[
              { header: "事项编号" },
              { header: "标题" },
              { header: "状态", pill: true },
              { header: "负责人" },
            ]}
            rows={cases.map((item) => ({
              cells: [
                item.case_id.slice(0, 8),
                item.title,
                item.status,
                item.owner_id.slice(0, 8),
              ],
              target: `/W01`,
            }))}
            target="W01"
            onOpen={() => navigate("/W01")}
          />
        ) : (
          <EmptyState
            title="暂无移动端待处理事项"
            description="个人云端任务与移动端已保持同步。"
            onClear={() => casesQuery.refetch()}
          />
        )}
      </Panel>
    </>
  );
}

export function MobileTaskResultsPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const runParam = params.get("run");
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "mobile-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 10 }),
  });
  const runs = runsQuery.data?.items ?? [];
  const activeRunId = runParam || runs[0]?.run_id || null;

  const artifactsQuery = useQuery({
    queryKey: resourceKey(context, "mobile-run-artifacts", activeRunId),
    enabled: Boolean(activeRunId),
    queryFn: ({ signal }) => listArtifacts(api, activeRunId!, signal),
  });

  const artifacts = artifactsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="移动任务与成果"
        back={{ id: "Y14", label: "个人任务移动入口" }}
        actions={
          activeRunId ? (
            <ActionLink
              href={`#R02?run=${encodeURIComponent(activeRunId)}`}
              label="查看完整运行"
              kind="button"
            />
          ) : null
        }
      />

      {runsQuery.error ? <ErrorPanel error={runsQuery.error} /> : null}
      {artifactsQuery.error ? <ErrorPanel error={artifactsQuery.error} /> : null}

      {runs.length > 0 ? (
        <Panel title="按运行查看云端同步成果">
          <label className="field">
            <span>选择个人任务</span>
            <select
              value={activeRunId ?? ""}
              onChange={(e) => navigate(`/Y15?run=${encodeURIComponent(e.target.value)}`)}
            >
              {runs.map((run) => (
                <option key={run.run_id} value={run.run_id}>
                  {run.run_id.slice(0, 8)} · {run.execution_state} · {run.created_at}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <Panel title="可离线阅读的业务成果列表">
        {artifacts.length > 0 ? (
          <RecordTable
            columns={[
              { header: "成果标题" },
              { header: "类型" },
              { header: "版本" },
              { header: "生成时间" },
            ]}
            rows={artifacts.map((art) => ({
              cells: [art.label, art.resource_type, art.version, art.created_at],
              target: `/R02?run=${encodeURIComponent(art.run_id)}`,
            }))}
            target="R02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">所选任务暂无可读成果产物。</p>
        )}
      </Panel>
    </>
  );
}

function AppGuidancePage({
  context,
  api,
  title,
  keyword,
  defaultInstruction,
  multiSelect = false,
}: ScreenProps & {
  title: string;
  keyword: string;
  defaultInstruction: string;
  multiSelect?: boolean;
}) {
  const navigate = useNavigate();
  const targetsQuery = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const sessionQuery = useQuery({
    queryKey: resourceKey(context, "context-device-session"),
    queryFn: ({ signal }) => getCurrentDeviceSessionId(api, signal),
  });
  const policyQuery = useQuery({
    queryKey: resourceKey(context, "context-policy"),
    queryFn: ({ signal }) => getDataProcessingPolicy(api, signal),
  });

  const allTargets = targetsQuery.data?.items ?? [];
  const matchedTargets = allTargets.filter(
    (item) =>
      item.target_name.toLowerCase().includes(keyword.toLowerCase()) ||
      item.application.toLowerCase().includes(keyword.toLowerCase()),
  );
  const candidateTargets = matchedTargets.length > 0 ? matchedTargets : allTargets;

  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [instruction, setInstruction] = useState(defaultInstruction);
  const [confirmed, setConfirmed] = useState(false);

  const effectiveTargetIds =
    selectedIds.length > 0
      ? selectedIds
      : candidateTargets[0]
        ? [candidateTargets[0].target_id]
        : [];

  const grantAndDraftMutation = useMutation({
    mutationFn: async () => {
      const signal = new AbortController().signal;
      const grant = await createContextGrant(
        api,
        {
          device_session_id: sessionQuery.data!.desktop_session_id,
          types: ["window", "selection"],
          targets: effectiveTargetIds,
          purpose: title,
          expires_at: new Date(Date.now() + 30 * 60 * 1000).toISOString(),
        },
        contextKey(`app-grant-${keyword}`),
        signal,
      );
      const draft = await createContextDraft(
        api,
        {
          device_session_id: sessionQuery.data!.desktop_session_id,
          target_ref: effectiveTargetIds[0]!,
          purpose: title,
          transcript: instruction.trim(),
          key_fields: {
            场景: title,
            授权ID: grant.context_grant_id,
            处理区域: policyQuery.data?.processing_region ?? "华南一区",
          },
          verified: confirmed,
        },
        contextKey(`app-draft-${keyword}`),
        signal,
      );
      return { grant, draft };
    },
  });

  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">{title}</h2>
          <StateView
            pending={targetsQuery.isPending || sessionQuery.isPending || policyQuery.isPending}
            error={targetsQuery.error ?? blockingSessionError(sessionQuery.error) ?? policyQuery.error}
          >
            {isMissingSessionError(sessionQuery.error) && <MissingSessionNotice />}
            <form
              id="business-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (confirmed && effectiveTargetIds.length > 0) {
                  grantAndDraftMutation.mutate();
                }
              }}
            >
              <div className="form-grid one-column">
                <Facts
                  fields={{
                    识别应用环境: keyword || "多应用协同",
                    数据处理区域: policyQuery.data?.processing_region ?? "-",
                    匹配窗口数: String(candidateTargets.length),
                  }}
                />
                {multiSelect ? (
                  <div className="form-grid one-column">
                    <span className="caption">勾选需要跨应用协同读取的目标窗口</span>
                    {candidateTargets.map((target) => (
                      <label key={target.target_id} className="review-checks">
                        <input
                          type="checkbox"
                          checked={effectiveTargetIds.includes(target.target_id)}
                          onChange={() => {
                            setSelectedIds((prev) => {
                              const current = prev.length > 0 ? prev : effectiveTargetIds;
                              return current.includes(target.target_id)
                                ? current.filter((id) => id !== target.target_id)
                                : [...current, target.target_id];
                            });
                          }}
                        />{" "}
                        {target.target_name} ({target.application})
                      </label>
                    ))}
                  </div>
                ) : (
                  <label className="field">
                    <span>当前授权应用窗口</span>
                    <select
                      value={effectiveTargetIds[0] ?? ""}
                      onChange={(e) => setSelectedIds([e.target.value])}
                      required
                    >
                      {candidateTargets.map((target) => (
                        <option key={target.target_id} value={target.target_id}>
                          {target.target_name} ({target.application})
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                <label className="field">
                  <span>工作指导要求</span>
                  <textarea
                    rows={3}
                    value={instruction}
                    onChange={(e) => setInstruction(e.target.value)}
                    required
                  />
                </label>
                <label className="review-checks">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    onChange={(e) => setConfirmed(e.target.checked)}
                    required
                  />{" "}
                  仅对当前选定窗口采集上下文，人工确认后再执行写入
                </label>
              </div>
              <div className="form-actions">
                <button
                  type="button"
                  className="button"
                  onClick={() => navigate("/Y01")}
                >
                  返回
                </button>
                <button
                  type="submit"
                  className="button primary"
                  disabled={
                    grantAndDraftMutation.isPending ||
                    !confirmed ||
                    effectiveTargetIds.length === 0
                  }
                >
                  {grantAndDraftMutation.isPending ? "生成指导草稿..." : "授权读取并生成操作指引"}
                </button>
              </div>
            </form>
            {grantAndDraftMutation.data ? (
              <Facts
                fields={{
                  上下文授权ID: grantAndDraftMutation.data.grant.context_grant_id,
                  生成草稿ID: grantAndDraftMutation.data.draft.draft_id,
                  授权状态: grantAndDraftMutation.data.grant.state_label,
                }}
              />
            ) : null}
            {grantAndDraftMutation.error ? (
              <ErrorPanel error={grantAndDraftMutation.error} />
            ) : null}
          </StateView>
        </>
      }
    />
  );
}

export function WpsGuidancePage(props: ScreenProps) {
  return (
    <AppGuidancePage
      {...props}
      title="WPS 工作指导"
      keyword="WPS"
      defaultInstruction="提取当前WPS文档核心要点并生成规范核对清单"
    />
  );
}

export function ErpGuidancePage(props: ScreenProps) {
  return (
    <AppGuidancePage
      {...props}
      title="ERP 工作指导"
      keyword="ERP"
      defaultInstruction="核对当前ERP采购补货表单字段、单价及库存基准"
    />
  );
}

export function JianyingGuidancePage(props: ScreenProps) {
  return (
    <AppGuidancePage
      {...props}
      title="剪映工作指导"
      keyword="剪映"
      defaultInstruction="检查门店宣教视频字幕医药合规关键词并提示修改位点"
    />
  );
}

export function TaxGuidancePage(props: ScreenProps) {
  return (
    <AppGuidancePage
      {...props}
      title="税务工作指导"
      keyword="税"
      defaultInstruction="核对税务申报表科目余额与进项发票抵扣明细差异"
    />
  );
}

export function CrossAppWorkPage(props: ScreenProps) {
  return (
    <AppGuidancePage
      {...props}
      title="跨应用工作"
      keyword=""
      multiSelect
      defaultInstruction="从上游表格读取待补货明细，经员工核对后同步至目标ERP窗口"
    />
  );
}
