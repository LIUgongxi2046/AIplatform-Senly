import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
  ActionLink,
  Facts,
  Metrics,
  PageHead,
  Panel,
  RecordTable,
  SectionNav,
} from "../../components/screen";
import {
  createSupportItem,
  idempotencyKey as adoptionKey,
  listSupportItems,
} from "../adoption/api";
import {
  getDataProcessingPolicy,
  listContextGrants,
  revokeContextGrant,
} from "../context/api";
import {
  idempotencyKey as desktopKey,
  listClientReleases,
  listDesktopSessions,
  revokeSession,
} from "./api";
import { selectSession, TERMINAL_SECTIONS } from "./terminal-shared";

export function TerminalRevokePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sessionParam = params.get("session");
  const deviceParam = params.get("device");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-revoke-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const sessions = sessionsQuery.data?.items ?? [];
  const activeSession = selectSession(sessions, sessionParam, deviceParam);

  const grantsQuery = useQuery({
    queryKey: resourceKey(
      context,
      "gov-revoke-grants",
      activeSession?.desktop_session_id ?? null,
    ),
    enabled: Boolean(activeSession?.desktop_session_id),
    queryFn: ({ signal }) =>
      listContextGrants(
        api,
        { device_session_id: activeSession!.desktop_session_id, limit: 50 },
        signal,
      ),
  });

  const grants = grantsQuery.data?.items ?? [];
  const [revokeTarget, setRevokeTarget] = useState<"grant" | "session">("grant");
  const [selectedGrantId, setSelectedGrantId] = useState("");
  const [reason, setReason] = useState(
    "终端使用范围调整，保留历史业务任务与审计证据",
  );
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const activeGrant =
    (selectedGrantId
      ? grants.find((g) => g.context_grant_id === selectedGrantId)
      : undefined) ??
    grants.find((g) => g.state === "Active") ??
    grants[0] ??
    null;

  const revokeMutation = useMutation({
    mutationFn: async () => {
      if (!activeSession) throw new Error("请选择目标终端会话");
      const controller = new AbortController();
      if (revokeTarget === "grant" && activeGrant) {
        await revokeContextGrant(
          api,
          activeGrant.context_grant_id,
          {
            expected_version: activeGrant.version,
            reason: reason.trim(),
          },
          `revoke-grant-${crypto.randomUUID()}`,
          controller.signal,
        );
        return `已登记上下文授权撤销 (${activeGrant.context_grant_id.slice(0, 8)})`;
      }
      const revoked = await revokeSession(
        api,
        activeSession.desktop_session_id,
        {
          expected_version: activeSession.version,
          reason: reason.trim(),
        },
        desktopKey("revoke-device-session"),
        controller.signal,
      );
      return `已撤销终端全部授权 (${revoked.desktop_session_id.slice(0, 8)})`;
    },
    onSuccess: (msg) => {
      setSavedMsg(msg);
      void sessionsQuery.refetch();
      void grantsQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="权限撤销"
        back={{ id: "Z04", label: "终端详情" }}
      />
      <SectionNav items={TERMINAL_SECTIONS} currentId="Z05" />

      {sessionsQuery.error ? <ErrorPanel error={sessionsQuery.error} /> : null}
      {revokeMutation.error ? <ErrorPanel error={revokeMutation.error} /> : null}

      <Panel title="撤销范围与对象">
        {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
        <form
          className="form-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setSavedMsg(null);
            revokeMutation.mutate();
          }}
        >
          <label className="field">
            <span>目标终端会话</span>
            <select
              value={activeSession?.desktop_session_id ?? ""}
              onChange={(e) =>
                navigate(`/Z05?session=${encodeURIComponent(e.target.value)}`)
              }
            >
              {sessions.map((s) => (
                <option key={s.desktop_session_id} value={s.desktop_session_id}>
                  {s.device_id.slice(0, 8)} · {s.state_label} (v{s.version})
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>处理范围</span>
            <select
              value={revokeTarget}
              onChange={(e) =>
                setRevokeTarget(e.target.value as "grant" | "session")
              }
            >
              <option value="grant">当前任务上下文授权</option>
              <option value="session">该设备会话全部授权</option>
            </select>
          </label>
          {revokeTarget === "grant" && grants.length > 0 ? (
            <label className="field">
              <span>指定上下文授权</span>
              <select
                value={activeGrant?.context_grant_id ?? ""}
                onChange={(e) => setSelectedGrantId(e.target.value)}
              >
                {grants.map((g) => (
                  <option key={g.context_grant_id} value={g.context_grant_id}>
                    {g.purpose} ({g.state_label} · v{g.version})
                  </option>
                ))}
              </select>
            </label>
          ) : null}
          <label className="field">
            <span>处理依据</span>
            <textarea
              rows={2}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
              required
            />
          </label>
          <div className="actions">
            <button
              className="button primary"
              type="submit"
              disabled={revokeMutation.isPending || !activeSession}
            >
              {revokeMutation.isPending ? "执行中..." : "登记撤销并等待送达"}
            </button>
          </div>
        </form>
      </Panel>

      <Panel title="当前条件与撤销状态">
        {grants.length > 0 ? (
          <RecordTable
            columns={[
              { header: "授权ID" },
              { header: "用途" },
              { header: "状态", pill: true },
              { header: "停止回执" },
              { header: "撤销原因" },
            ]}
            rows={grants.map((g) => ({
              cells: [
                g.context_grant_id.slice(0, 8),
                g.purpose,
                g.state_label,
                g.capture_stopped_receipt_ref ?? "未停止",
                g.revoke_reason ?? "-",
              ],
            }))}
            target="Z05"
          />
        ) : (
          <p className="caption">当前终端无上下文授权记录。</p>
        )}
      </Panel>
    </>
  );
}

export function TerminalDiagnosticsPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sessionParam = params.get("session");
  const deviceParam = params.get("device");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-diag-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const sessions = sessionsQuery.data?.items ?? [];
  const activeSession = selectSession(sessions, sessionParam, deviceParam);

  const supportQuery = useQuery({
    queryKey: resourceKey(context, "gov-diag-support", activeSession?.device_id ?? null),
    queryFn: ({ signal }) =>
      listSupportItems(
        api,
        { device_id: activeSession?.device_id, limit: 50 },
        signal,
      ),
  });

  const [issueType, setIssueType] = useState("连接异常");
  const [decision, setDecision] = useState("确认当前记录");
  const [basis, setBasis] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const submitMutation = useMutation({
    mutationFn: () => {
      if (!confirmed) {
        return Promise.reject(new Error("请先勾选核对当前对象、资料版本与授权范围"));
      }
      const scopeRef = activeSession?.scope_ref ?? context.scope_id ?? context.organization_id;
      return createSupportItem(
        api,
        {
          category: issueType === "权限异常" ? "PERMISSION" : "DEVICE",
          description: `[终端支持:${issueType}] 结论=${decision} | 依据=${basis.trim()}`,
          scope_ref: scopeRef,
          run_id: activeSession?.run_ids[0] ?? null,
          device_id: activeSession?.device_id ?? null,
          task_cohort_id: null,
          evidence_permission_ref: null,
          contact_ref: context.principal_id,
        },
        adoptionKey("term-diag"),
        new AbortController().signal,
      );
    },
    onSuccess: (created) => {
      setBasis("");
      setConfirmed(false);
      setSavedMsg(`已登记支持与诊断记录 (${created.resource_id.slice(0, 8)})`);
      void supportQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="诊断与支持"
        back={{ id: "Z04", label: "终端详情" }}
      />
      <SectionNav items={TERMINAL_SECTIONS} currentId="Z06" />

      {sessionsQuery.error ? <ErrorPanel error={sessionsQuery.error} /> : null}
      {submitMutation.error ? <ErrorPanel error={submitMutation.error} /> : null}

      <Panel title="目标终端诊断">
        <label className="field">
          <span>目标终端</span>
          <select
            value={activeSession?.desktop_session_id ?? ""}
            onChange={(e) =>
              navigate(`/Z06?session=${encodeURIComponent(e.target.value)}`)
            }
          >
            {sessions.map((s) => (
              <option key={s.desktop_session_id} value={s.desktop_session_id}>
                {s.device_id} · {s.state_label}
              </option>
            ))}
          </select>
        </label>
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
            <span>问题类型</span>
            <select value={issueType} onChange={(e) => setIssueType(e.target.value)}>
              <option value="连接异常">连接异常</option>
              <option value="更新异常">更新异常</option>
              <option value="权限异常">权限异常</option>
            </select>
          </label>
          <label className="field">
            <span>处理决定</span>
            <select value={decision} onChange={(e) => setDecision(e.target.value)}>
              <option value="确认当前记录">确认当前记录</option>
              <option value="退回补充材料">退回补充材料</option>
              <option value="暂缓处理">暂缓处理</option>
            </select>
          </label>
          <label className="field">
            <span>处理依据</span>
            <textarea
              rows={2}
              value={basis}
              onChange={(e) => setBasis(e.target.value)}
              required
            />
          </label>
          <label className="field checkbox">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            <span>已核对当前对象、资料版本与授权范围</span>
          </label>
          <div className="actions">
            <button
              className="button primary"
              type="submit"
              disabled={submitMutation.isPending}
            >
              {submitMutation.isPending ? "提交中..." : "提交支持记录"}
            </button>
          </div>
        </form>
      </Panel>

      <Panel title="终端支持证据">
        <RecordTable
          columns={[
            { header: "支持编号" },
            { header: "类别" },
            { header: "记录详情" },
            { header: "处理状态", pill: true },
            { header: "创建时间" },
          ]}
          rows={(supportQuery.data?.items ?? []).map((item) => ({
            cells: [
              item.resource_id.slice(0, 8),
              item.definition.category,
              item.definition.description,
              item.state,
              item.created_at,
            ],
          }))}
          target="Z06"
        />
      </Panel>
    </>
  );
}

export function TerminalUninstallPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sessionParam = params.get("session");
  const deviceParam = params.get("device");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-uninst-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const policyQuery = useQuery({
    queryKey: resourceKey(context, "gov-uninst-policy"),
    queryFn: ({ signal }) => getDataProcessingPolicy(api, signal),
  });
  const sessions = sessionsQuery.data?.items ?? [];
  const activeSession = selectSession(sessions, sessionParam, deviceParam);

  const [cleanupReason, setCleanupReason] = useState(
    "设备退役与本地会话凭证清理，保留服务端审计档案",
  );
  const [confirmed, setConfirmed] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const decommissionMutation = useMutation({
    mutationFn: async () => {
      if (!activeSession) throw new Error("请选择待清理终端会话");
      if (!confirmed) throw new Error("请确认已核对本地清理与审计保留规则");
      const controller = new AbortController();
      if (activeSession.state !== "Revoked") {
        await revokeSession(
          api,
          activeSession.desktop_session_id,
          {
            expected_version: activeSession.version,
            reason: cleanupReason.trim(),
          },
          desktopKey("uninstall-revoke"),
          controller.signal,
        );
      }
      return createSupportItem(
        api,
        {
          category: "DEVICE",
          description: `[卸载与清理] 设备=${activeSession.device_id} | 说明=${cleanupReason.trim()}`,
          scope_ref: activeSession.scope_ref,
          run_id: activeSession.run_ids[0] ?? null,
          device_id: activeSession.device_id,
          task_cohort_id: null,
          evidence_permission_ref: null,
          contact_ref: context.principal_id,
        },
        adoptionKey("uninstall-record"),
        controller.signal,
      );
    },
    onSuccess: (created) => {
      setConfirmed(false);
      setSavedMsg(`已完成设备撤销与清理登记 (${created.resource_id.slice(0, 8)})`);
      void sessionsQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="卸载与清理"
        back={{ id: "Z04", label: "终端详情" }}
      />
      <SectionNav items={TERMINAL_SECTIONS} currentId="Z07" />

      {sessionsQuery.error ? <ErrorPanel error={sessionsQuery.error} /> : null}
      {decommissionMutation.error ? <ErrorPanel error={decommissionMutation.error} /> : null}

      <Panel title="数据处理保留基线">
        {policyQuery.data ? (
          <Facts
            fields={{
              处理区域: policyQuery.data.processing_region,
              任务正文保留: policyQuery.data.task_retention,
              审计日志保留: policyQuery.data.audit_retention,
              个人记忆控制: policyQuery.data.personal_memory,
              生效版本: policyQuery.data.effective_version,
            }}
          />
        ) : (
          <p className="caption">正在加载组织保留策略...</p>
        )}
      </Panel>

      <Panel title="执行终端退役与清理">
        {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
        <form
          className="form-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setSavedMsg(null);
            decommissionMutation.mutate();
          }}
        >
          <label className="field">
            <span>目标终端会话</span>
            <select
              value={activeSession?.desktop_session_id ?? ""}
              onChange={(e) =>
                navigate(`/Z07?session=${encodeURIComponent(e.target.value)}`)
              }
            >
              {sessions.map((s) => (
                <option key={s.desktop_session_id} value={s.desktop_session_id}>
                  {s.device_id} · {s.state_label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>卸载与清理依据</span>
            <textarea
              rows={2}
              value={cleanupReason}
              onChange={(e) => setCleanupReason(e.target.value)}
              required
            />
          </label>
          <label className="field checkbox">
            <input
              type="checkbox"
              checked={confirmed}
              onChange={(e) => setConfirmed(e.target.checked)}
            />
            <span>已核对当前设备、保留规则及审计档案不受删除影响</span>
          </label>
          <div className="actions">
            <button
              className="button primary"
              type="submit"
              disabled={decommissionMutation.isPending || !activeSession}
            >
              {decommissionMutation.isPending ? "清理中..." : "注销设备并登记清理"}
            </button>
          </div>
        </form>
      </Panel>
    </>
  );
}

export function TerminalCompatibilityMatrixPage({ context, api }: ScreenProps) {
  const releasesQuery = useQuery({
    queryKey: resourceKey(context, "gov-matrix-releases"),
    queryFn: ({ signal }) => listClientReleases(api, signal),
  });
  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-matrix-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const supportQuery = useQuery({
    queryKey: resourceKey(context, "gov-matrix-support"),
    queryFn: ({ signal }) => listSupportItems(api, { limit: 50 }, signal),
  });

  const releases = releasesQuery.data?.items ?? [];
  const sessions = sessionsQuery.data?.items ?? [];

  const [evidenceNote, setEvidenceNote] = useState("");
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const registerMutation = useMutation({
    mutationFn: () => {
      const firstSession = sessions[0] ?? null;
      return createSupportItem(
        api,
        {
          category: "DEVICE",
          description: `[兼容矩阵证据] ${evidenceNote.trim()}`,
          scope_ref: firstSession?.scope_ref ?? context.scope_id ?? context.organization_id,
          run_id: null,
          device_id: firstSession?.device_id ?? null,
          task_cohort_id: null,
          evidence_permission_ref: null,
          contact_ref: context.principal_id,
        },
        adoptionKey("matrix-evidence"),
        new AbortController().signal,
      );
    },
    onSuccess: (created) => {
      setEvidenceNote("");
      setSavedMsg(`已登记兼容矩阵核查证据 (${created.resource_id.slice(0, 8)})`);
      void supportQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="终端兼容矩阵"
        back={{ id: "Z01", label: "终端管理" }}
        actions={
          <>
            <ActionLink href="#Z06" label="终端维护" kind="button" />
            <ActionLink href="#Y10" label="执行与接管" kind="button" />
          </>
        }
      />
      <SectionNav items={TERMINAL_SECTIONS} currentId="Z08" />

      {releasesQuery.error ? <ErrorPanel error={releasesQuery.error} /> : null}
      {registerMutation.error ? <ErrorPanel error={registerMutation.error} /> : null}

      <Metrics
        items={[
          { label: "适配发行版组合", value: String(releases.length) },
          { label: "企业受管终端会话", value: String(sessions.length) },
          { label: "可下载平台", value: String(releases.filter((r) => r.state === "Available").length) },
          { label: "已登记证据数", value: String((supportQuery.data?.items ?? []).length) },
        ]}
      />

      <Panel title="系统、架构与能力支持矩阵">
        {releases.length > 0 ? (
          <RecordTable
            columns={[
              { header: "操作系统/平台" },
              { header: "客户端版本" },
              { header: "架构" },
              { header: "发行状态", pill: true },
              { header: "支持能力范围" },
              { header: "校验签名" },
            ]}
            rows={releases.map((r) => ({
              cells: [
                r.platform,
                r.client_version ?? "-",
                r.architecture ?? "-",
                r.state_label,
                "全局唤起 / 窗口识别与指导 / 口述录入 / 受控动作",
                r.signer ?? "-",
              ],
            }))}
            target="Z02"
          />
        ) : (
          <p className="caption">暂无客户端兼容矩阵发行记录。</p>
        )}
      </Panel>

      <Panel title="登记证据与提交复核">
        {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
        <form
          className="form-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setSavedMsg(null);
            registerMutation.mutate();
          }}
        >
          <label className="field">
            <span>客户端与系统实际版本 / 证据编号或地址</span>
            <input
              value={evidenceNote}
              onChange={(e) => setEvidenceNote(e.target.value)}
              placeholder="例如：macOS 15.1 / arm64 / HeySenly v2.4.1 / EVD-2026-01"
              required
            />
          </label>
          <div className="actions">
            <button
              className="button primary"
              type="submit"
              disabled={registerMutation.isPending}
            >
              {registerMutation.isPending ? "登记中..." : "登记证据"}
            </button>
            <Link className="button" to="/Z02">
              前往兼容认证
            </Link>
          </div>
        </form>
      </Panel>
    </>
  );
}
