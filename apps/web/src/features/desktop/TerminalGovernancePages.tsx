import { useEffect, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import type { ApiClient } from "../../lib/api";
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
import { listRuns } from "../runtime/api";
import {
  getDesktopSession,
  idempotencyKey as desktopKey,
  listClientReleases,
  listDesktopSessions,
  revokeSession,
  verifyClientRelease,
  type ClientReleaseVerifyView,
  type ClientReleaseView,
  type DesktopSessionView,
} from "./api";

const TERMINAL_SECTIONS = [
  { id: "Z01", label: "终端管理" },
  { id: "Z08", label: "终端兼容矩阵" },
  { id: "Z02", label: "兼容认证" },
  { id: "Z03", label: "安装与更新" },
  { id: "Z04", label: "终端详情" },
  { id: "Z05", label: "权限撤销" },
  { id: "Z06", label: "诊断与支持" },
  { id: "Z07", label: "卸载与清理" },
];

const HEYSENLY_SECTIONS = [
  { id: "Y22", label: "HeySenly 记录" },
  { id: "Y23", label: "HeySenly 记录详情" },
];

function selectSession(
  sessions: DesktopSessionView[],
  sessionParam: string | null,
  deviceParam: string | null,
): DesktopSessionView | null {
  if (sessionParam) {
    const direct = sessions.find((s) => s.desktop_session_id === sessionParam);
    if (direct) return direct;
  }
  if (deviceParam) {
    const byDevice = sessions.find((s) => s.device_id === deviceParam);
    if (byDevice) return byDevice;
  }
  return sessions[0] ?? null;
}

export function TerminalDirectoryPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("全部");
  const [searchText, setSearchText] = useState("");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-term-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const releasesQuery = useQuery({
    queryKey: resourceKey(context, "gov-term-releases"),
    queryFn: ({ signal }) => listClientReleases(api, signal),
  });
  const grantsQuery = useQuery({
    queryKey: resourceKey(context, "gov-term-grants"),
    queryFn: ({ signal }) => listContextGrants(api, { limit: 100 }, signal),
  });
  const supportQuery = useQuery({
    queryKey: resourceKey(context, "gov-term-support"),
    queryFn: ({ signal }) => listSupportItems(api, { limit: 50 }, signal),
  });

  const sessions = sessionsQuery.data?.items ?? [];
  const releases = releasesQuery.data?.items ?? [];
  const grants = grantsQuery.data?.items ?? [];
  const supportItems = (supportQuery.data?.items ?? []).filter(
    (s) => s.definition.category === "DEVICE" || s.definition.category === "PERMISSION",
  );

  const filtered = sessions.filter((s) => {
    if (statusFilter !== "全部" && s.state_label !== statusFilter) return false;
    const q = searchText.trim().toLowerCase();
    if (!q) return true;
    return [s.device_id, s.os_session_id, s.principal_id, s.state_label]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });

  const activeSessions = sessions.filter((s) => s.state === "Authenticated").length;
  const availableReleases = releases.filter((r) => r.state === "Available").length;

  return (
    <>
      <PageHead
        title="终端管理"
        back={{ id: "H01", label: "工作台" }}
        actions={
          <>
            <ActionLink href="#Z03" label="升级分发" kind="button" />
            <ActionLink href="#Z08" label="兼容性记录" kind="button" />
          </>
        }
      />
      <SectionNav items={TERMINAL_SECTIONS} currentId="Z01" />

      {sessionsQuery.error ? <ErrorPanel error={sessionsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "受管终端会话", value: String(sessions.length) },
          { label: "已认证在线终端", value: String(activeSessions) },
          { label: "有效上下文授权", value: String(grants.filter((g) => g.state === "Active").length) },
          { label: "可用客户端发行版", value: String(availableReleases) },
        ]}
      />

      <Toolbar
        statuses={["全部", "已认证", "已锁定", "已退出", "已撤销"]}
        activeStatus={statusFilter}
        onStatusChange={setStatusFilter}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => {
          void sessionsQuery.refetch();
          void grantsQuery.refetch();
        }}
        exportLabel="刷新终端状态"
        searchPlaceholder="搜索终端设备ID、OS会话或状态"
      />

      <Panel title="终端列表">
        {filtered.length > 0 ? (
          <RecordTable
            columns={[
              { header: "终端设备" },
              { header: "OS 会话" },
              { header: "版本 / 范围" },
              { header: "状态", pill: true },
              { header: "开始时间" },
            ]}
            rows={filtered.map((s) => ({
              cells: [
                s.device_id,
                s.os_session_id,
                `v${s.version} · 关联运行 ${s.run_ids.length}`,
                s.state_label,
                s.started_at,
              ],
              target: `/Z04?session=${encodeURIComponent(s.desktop_session_id)}&device=${encodeURIComponent(s.device_id)}`,
            }))}
            target="Z04"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无符合条件的终端会话"
            description="请重置筛选条件或等待终端建立受控会话。"
            onClear={() => {
              setStatusFilter("全部");
              setSearchText("");
            }}
          />
        )}
      </Panel>

      <Panel title="需要跟进的设备支持事项">
        {supportItems.length > 0 ? (
          <RecordTable
            columns={[
              { header: "类别" },
              { header: "问题与描述" },
              { header: "状态", pill: true },
              { header: "登记时间" },
            ]}
            rows={supportItems.map((item) => ({
              cells: [
                item.definition.category,
                item.definition.description,
                item.state,
                item.created_at,
              ],
            }))}
            target="Z06"
          />
        ) : (
          <p className="caption">当前无待处理终端支持事项。</p>
        )}
      </Panel>
    </>
  );
}

export function CompatibilityCertificationPage({ context, api }: ScreenProps) {
  const releasesQuery = useQuery({
    queryKey: resourceKey(context, "gov-cert-releases"),
    queryFn: ({ signal }) => listClientReleases(api, signal),
  });
  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-cert-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 20 }, signal),
  });
  const supportQuery = useQuery({
    queryKey: resourceKey(context, "gov-cert-support"),
    queryFn: ({ signal }) => listSupportItems(api, { limit: 50 }, signal),
  });

  const releases = releasesQuery.data?.items ?? [];
  const firstSession = sessionsQuery.data?.items[0] ?? null;

  const [sampleScope, setSampleScope] = useState(
    releases[0] ? `${releases[0].platform} / ${releases[0].architecture ?? "通用"} / ${releases[0].client_version ?? "latest"}` : "Windows 11 / Chrome / 客户端",
  );
  const [decision, setDecision] = useState("确认当前记录");
  const [basis, setBasis] = useState("已完成桌面窗口采集与辅助边界核验");
  const [confirmed, setConfirmed] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const submitMutation = useMutation({
    mutationFn: () => {
      if (!confirmed) {
        return Promise.reject(new Error("请先勾选核对当前对象、资料版本与授权范围"));
      }
      const scopeRef = firstSession?.scope_ref ?? context.scope_id ?? context.organization_id;
      return createSupportItem(
        api,
        {
          category: "DEVICE",
          description: `[兼容认证] 范围=${sampleScope.trim()} | 结论=${decision} | 依据=${basis.trim()}`,
          scope_ref: scopeRef,
          run_id: firstSession?.run_ids[0] ?? null,
          device_id: firstSession?.device_id ?? null,
          task_cohort_id: null,
          evidence_permission_ref: null,
          contact_ref: context.principal_id,
        },
        adoptionKey("cert-device"),
        new AbortController().signal,
      );
    },
    onSuccess: (created) => {
      setConfirmed(false);
      setSavedMsg(`已登记兼容认证记录 (${created.resource_id.slice(0, 8)})`);
      void supportQuery.refetch();
    },
  });

  const certRecords = (supportQuery.data?.items ?? []).filter(
    (item) => item.definition.category === "DEVICE",
  );

  return (
    <>
      <PageHead
        title="兼容认证"
        back={{ id: "Z01", label: "终端管理" }}
      />
      <SectionNav items={TERMINAL_SECTIONS} currentId="Z02" />

      {releasesQuery.error ? <ErrorPanel error={releasesQuery.error} /> : null}
      {submitMutation.error ? <ErrorPanel error={submitMutation.error} /> : null}

      <Panel title="已发布客户端版本检查项">
        {releases.length > 0 ? (
          <RecordTable
            columns={[
              { header: "平台" },
              { header: "客户端版本" },
              { header: "架构" },
              { header: "状态", pill: true },
              { header: "签名主体" },
              { header: "校验摘要" },
            ]}
            rows={releases.map((rel) => ({
              cells: [
                rel.platform,
                rel.client_version ?? "-",
                rel.architecture ?? "-",
                rel.state_label,
                rel.signer ?? "-",
                rel.checksum ? rel.checksum.slice(0, 16) : "-",
              ],
            }))}
            target="Z02"
          />
        ) : (
          <p className="caption">暂无已登记客户端发行版。</p>
        )}
      </Panel>

      <Panel title="登记认证结果">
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
            <span>样本范围</span>
            <input
              value={sampleScope}
              onChange={(e) => setSampleScope(e.target.value)}
              required
            />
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
              {submitMutation.isPending ? "提交中..." : "提交认证记录"}
            </button>
          </div>
        </form>
      </Panel>

      <Panel title="终端检查记录">
        {certRecords.length > 0 ? (
          <RecordTable
            columns={[
              { header: "记录ID" },
              { header: "认证内容" },
              { header: "状态", pill: true },
              { header: "登记时间" },
            ]}
            rows={certRecords.map((r) => ({
              cells: [
                r.resource_id.slice(0, 8),
                r.definition.description,
                r.state,
                r.created_at,
              ],
            }))}
            target="Z02"
          />
        ) : (
          <p className="caption">尚无已提交的兼容认证记录。</p>
        )}
      </Panel>
    </>
  );
}

function ReleaseVerifyControls({
  api,
  releases,
}: {
  api: ApiClient;
  releases: ClientReleaseView[];
}) {
  const [results, setResults] = useState<
    Record<string, ClientReleaseVerifyView | { error: string }>
  >({});
  const available = releases.filter((r) => r.state === "Available");
  if (available.length === 0) return null;
  const runVerify = async (releaseId: string) => {
    try {
      const res = await verifyClientRelease(
        api,
        releaseId,
        new AbortController().signal,
      );
      setResults((prev) => ({ ...prev, [releaseId]: res }));
    } catch (err) {
      setResults((prev) => ({
        ...prev,
        [releaseId]: { error: err instanceof Error ? err.message : "校验失败" },
      }));
    }
  };
  return (
    <div className="section-space">
      <div className="actions">
        {available.map((r) => (
          <button
            key={r.release_id}
            type="button"
            className="button"
            onClick={() => void runVerify(r.release_id)}
          >
            校验 {r.platform} 安装包
          </button>
        ))}
      </div>
      {Object.entries(results).map(([rid, info]) => {
        const rel = available.find((item) => item.release_id === rid);
        return (
          <p key={rid} className="caption">
            {rel?.display_name ?? rel?.platform ?? rid}：{" "}
            {"error" in info
              ? `校验失败 (${info.error})`
              : info.verified
                ? `校验通过 (${info.file_count} 个文件, ${info.size_bytes} B${info.signature_detail ? ` · ${info.signature_detail}` : ""})`
                : `校验失败 (${info.missing_entries.join(", ")}${info.signature_detail ? ` · ${info.signature_detail}` : ""})`}
          </p>
        );
      })}
    </div>
  );
}

export function InstallUpdatePage({ context, api }: ScreenProps) {
  const releasesQuery = useQuery({
    queryKey: resourceKey(context, "gov-upd-releases"),
    queryFn: ({ signal }) => listClientReleases(api, signal),
  });
  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-upd-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 50 }, signal),
  });
  const supportQuery = useQuery({
    queryKey: resourceKey(context, "gov-upd-support"),
    queryFn: ({ signal }) => listSupportItems(api, { limit: 50 }, signal),
  });

  const releases = releasesQuery.data?.items ?? [];
  const sessions = sessionsQuery.data?.items ?? [];
  const supportItems = supportQuery.data?.items ?? [];

  const [selectedReleaseId, setSelectedReleaseId] = useState("");
  const [targetScope, setTargetScope] = useState("全部受管门店与运营中心终端");
  const [planDate, setPlanDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const activeRelease =
    (selectedReleaseId
      ? releases.find((r) => r.release_id === selectedReleaseId)
      : undefined) ??
    releases[0] ??
    null;

  const createBatchMutation = useMutation({
    mutationFn: () => {
      if (!activeRelease) {
        return Promise.reject(new Error("当前无可用客户端发行包"));
      }
      const firstSession = sessions[0] ?? null;
      return createSupportItem(
        api,
        {
          category: "DEVICE",
          description: `[安装分发批次] 发行包=${activeRelease.platform} ${activeRelease.client_version ?? ""} | 范围=${targetScope.trim()} | 计划日期=${planDate}`,
          scope_ref: firstSession?.scope_ref ?? context.scope_id ?? context.organization_id,
          run_id: null,
          device_id: firstSession?.device_id ?? null,
          task_cohort_id: null,
          evidence_permission_ref: null,
          contact_ref: context.principal_id,
        },
        adoptionKey("release-rollout"),
        new AbortController().signal,
      );
    },
    onSuccess: (item) => {
      setSavedMsg(`已创建升级分发任务 (${item.resource_id.slice(0, 8)})`);
      void supportQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="安装与更新"
        back={{ id: "Z01", label: "终端管理" }}
      />
      <SectionNav items={TERMINAL_SECTIONS} currentId="Z03" />

      {releasesQuery.error ? <ErrorPanel error={releasesQuery.error} /> : null}
      {createBatchMutation.error ? <ErrorPanel error={createBatchMutation.error} /> : null}

      <Panel title="已批准安装包目录">
        {releases.length > 0 ? (
          <>
            <RecordTable
              columns={[
                { header: "平台" },
                { header: "版本号" },
                { header: "状态", pill: true },
                { header: "签名方" },
                { header: "安装包索引" },
              ]}
              rows={releases.map((r) => ({
                cells: [
                  r.display_name ?? r.platform,
                  `${r.client_version ?? "-"} (${r.architecture ?? "-"})`,
                  r.state_label,
                  r.signer ?? "-",
                  r.checksum ? `sha256:${r.checksum.slice(0, 12)}...` : (r.install_doc_ref ?? "-"),
                ],
              }))}
              target="Z03"
            />
            <div className="actions section-space">
              {releases
                .filter((r) => r.state === "Available")
                .map((r) => (
                  <a
                    key={r.release_id}
                    className="button"
                    href={r.download_url ?? `/api/v1/desktop/client-releases/${encodeURIComponent(r.release_id)}/download`}
                    download={r.file_name ?? undefined}
                  >
                    下载 {r.display_name ?? r.platform}
                  </a>
                ))}
            </div>
            <ReleaseVerifyControls api={api} releases={releases} />
          </>
        ) : (
          <p className="caption">暂无可用客户端安装包。</p>
        )}
      </Panel>

      <Panel title="创建分发任务">
        {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
        <form
          className="form-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setSavedMsg(null);
            createBatchMutation.mutate();
          }}
        >
          <label className="field">
            <span>批准包版本</span>
            <select
              value={activeRelease?.release_id ?? ""}
              onChange={(e) => setSelectedReleaseId(e.target.value)}
            >
              {releases.map((r) => (
                <option key={r.release_id} value={r.release_id}>
                  {r.platform} · {r.client_version ?? "v1"} ({r.state_label})
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>分发范围</span>
            <input
              value={targetScope}
              onChange={(e) => setTargetScope(e.target.value)}
              required
            />
          </label>
          <label className="field">
            <span>计划日期</span>
            <input
              type="date"
              value={planDate}
              onChange={(e) => setPlanDate(e.target.value)}
              required
            />
          </label>
          <div className="actions">
            <button
              className="button primary"
              type="submit"
              disabled={createBatchMutation.isPending || !activeRelease}
            >
              {createBatchMutation.isPending ? "创建中..." : "创建分发任务"}
            </button>
          </div>
        </form>
      </Panel>

      <Panel title="分发批次与终端支持列表">
        <RecordTable
          columns={[
            { header: "任务内容" },
            { header: "处理状态", pill: true },
            { header: "创建时间" },
          ]}
          rows={supportItems.map((item) => ({
            cells: [item.definition.description, item.state, item.created_at],
          }))}
          target="Z03"
        />
      </Panel>
    </>
  );
}

export function TerminalDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sessionParam = params.get("session");
  const deviceParam = params.get("device");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-td-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const sessions = sessionsQuery.data?.items ?? [];
  const activeSession = selectSession(sessions, sessionParam, deviceParam);

  const grantsQuery = useQuery({
    queryKey: resourceKey(
      context,
      "gov-td-grants",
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
  const supportQuery = useQuery({
    queryKey: resourceKey(context, "gov-td-support", activeSession?.device_id ?? null),
    enabled: Boolean(activeSession?.device_id),
    queryFn: ({ signal }) =>
      listSupportItems(api, { device_id: activeSession!.device_id, limit: 50 }, signal),
  });

  return (
    <>
      <PageHead
        title="终端详情"
        back={{ id: "Z01", label: "终端管理" }}
        actions={
          activeSession ? (
            <>
              <ActionLink
                href={`#Z05?session=${encodeURIComponent(activeSession.desktop_session_id)}`}
                label="调整设备授权"
                kind="button"
              />
              <ActionLink
                href={`#Z06?session=${encodeURIComponent(activeSession.desktop_session_id)}&device=${encodeURIComponent(activeSession.device_id)}`}
                label="登记支持事项"
                kind="button"
              />
              <ActionLink
                href={`#Z07?session=${encodeURIComponent(activeSession.desktop_session_id)}&device=${encodeURIComponent(activeSession.device_id)}`}
                label="设备退役"
                kind="button"
              />
            </>
          ) : undefined
        }
      />
      <SectionNav items={TERMINAL_SECTIONS} currentId="Z04" />

      {sessionsQuery.error ? <ErrorPanel error={sessionsQuery.error} /> : null}

      {sessions.length > 0 ? (
        <Panel title="设备、身份与策略">
          <label className="field">
            <span>选择终端会话</span>
            <select
              value={activeSession?.desktop_session_id ?? ""}
              onChange={(e) =>
                navigate(`/Z04?session=${encodeURIComponent(e.target.value)}`)
              }
            >
              {sessions.map((s) => (
                <option key={s.desktop_session_id} value={s.desktop_session_id}>
                  {s.device_id.slice(0, 8)} · {s.os_session_id} ({s.state_label})
                </option>
              ))}
            </select>
          </label>
          {activeSession ? (
            <Facts
              fields={{
                设备标识: activeSession.device_id,
                会话编号: activeSession.desktop_session_id,
                归属员工主体: activeSession.principal_id,
                OS会话标识: activeSession.os_session_id,
                当前状态: activeSession.state_label,
                保留策略ID: activeSession.retention_policy_id,
                关联运行数: String(activeSession.run_ids.length),
                开始时间: activeSession.started_at,
                撤销原因: activeSession.revoke_reason ?? "无",
              }}
            />
          ) : null}
        </Panel>
      ) : (
        <EmptyState
          title="暂无受管终端会话"
          description="当前组织尚无登记终端会话。"
          clearLabel="重新加载"
          onClear={() => void sessionsQuery.refetch()}
        />
      )}

      <Panel title="当前授权与运行边界">
        {(grantsQuery.data?.items ?? []).length > 0 ? (
          <RecordTable
            columns={[
              { header: "授权ID" },
              { header: "类型" },
              { header: "用途说明" },
              { header: "状态", pill: true },
              { header: "处理区域" },
            ]}
            rows={(grantsQuery.data?.items ?? []).map((g) => ({
              cells: [
                g.context_grant_id.slice(0, 8),
                g.types.join(", "),
                g.purpose,
                g.state_label,
                g.processing_region,
              ],
            }))}
            target="Z05"
          />
        ) : (
          <p className="caption">该终端会话暂无活跃上下文捕获授权。</p>
        )}
      </Panel>

      <Panel title="终端支持与事件记录">
        {(supportQuery.data?.items ?? []).length > 0 ? (
          <RecordTable
            columns={[
              { header: "类别" },
              { header: "描述" },
              { header: "状态", pill: true },
              { header: "登记时间" },
            ]}
            rows={(supportQuery.data?.items ?? []).map((item) => ({
              cells: [
                item.definition.category,
                item.definition.description,
                item.state,
                item.created_at,
              ],
            }))}
            target="Z06"
          />
        ) : (
          <p className="caption">该终端暂无关联支持事件。</p>
        )}
      </Panel>
    </>
  );
}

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

export function HeySenlyRecordsPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [stateFilter, setStateFilter] = useState("全部");
  const [searchText, setSearchText] = useState("");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-sessions"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const grantsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-grants"),
    queryFn: ({ signal }) => listContextGrants(api, { limit: 100 }, signal),
  });

  const sessions = sessionsQuery.data?.items ?? [];
  const grantCountBySession = new Map<string, number>();
  for (const g of grantsQuery.data?.items ?? []) {
    grantCountBySession.set(
      g.device_session_id,
      (grantCountBySession.get(g.device_session_id) ?? 0) + 1,
    );
  }

  const savedDraftCount = sessions.filter(
    (s) => s.draft_state === "SAVED" || s.outcome === "DraftSaved",
  ).length;
  const abortedCount = sessions.filter(
    (s) => s.outcome === "Interrupted" || s.state === "Revoked",
  ).length;
  const pendingReviewCount = sessions.filter(
    (s) => s.review_state !== "CHECKED",
  ).length;

  const filtered = sessions.filter((s) => {
    if (stateFilter === "已保存草稿" && s.draft_state !== "SAVED") return false;
    if (stateFilter === "已中止" && s.outcome !== "Interrupted" && s.state !== "Revoked")
      return false;
    if (stateFilter === "待复核" && s.review_state === "CHECKED") return false;
    const q = searchText.trim().toLowerCase();
    if (!q) return true;
    return [
      s.desktop_session_id,
      s.os_session_id,
      s.question_ref ?? "",
      s.outcome ?? "",
      s.review_state ?? "",
    ]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });

  return (
    <>
      <PageHead
        title="HeySenly 记录"
        back={{ id: "H01", label: "工作台" }}
      />
      <SectionNav items={HEYSENLY_SECTIONS} currentId="Y22" />

      {sessionsQuery.error ? <ErrorPanel error={sessionsQuery.error} /> : null}

      <Metrics
        items={[
          { label: "全部会话", value: String(sessions.length) },
          { label: "已保存草稿", value: String(savedDraftCount) },
          { label: "中止 / 撤销记录", value: String(abortedCount) },
          { label: "待复核", value: String(pendingReviewCount) },
        ]}
      />

      <Toolbar
        statuses={["全部", "已保存草稿", "已中止", "待复核"]}
        activeStatus={stateFilter}
        onStatusChange={setStateFilter}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => void sessionsQuery.refetch()}
        exportLabel="刷新当前范围"
        searchPlaceholder="搜索会话编号、问题引用或状态"
      />

      <Panel title="会话与指导记录明细">
        {filtered.length > 0 ? (
          <RecordTable
            columns={[
              { header: "会话 / 员工" },
              { header: "问题引用 / 目标应用" },
              { header: "结果状态", pill: true },
              { header: "开始时间" },
              { header: "复核状态", pill: true },
            ]}
            rows={filtered.map((s) => ({
              cells: [
                `${s.desktop_session_id.slice(0, 8)} · ${s.principal_id.slice(0, 8)}`,
                s.question_ref ?? s.target_application_ref ?? s.os_session_id,
                s.outcome ?? s.state_label,
                s.started_at,
                s.review_state ?? "UNREVIEWED",
              ],
              target: `/Y23?session=${encodeURIComponent(s.desktop_session_id)}`,
            }))}
            target="Y23"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无符合条件的 HeySenly 会话记录"
            description="请重置筛选条件或等待桌面端产生新会话。"
            onClear={() => {
              setStateFilter("全部");
              setSearchText("");
            }}
          />
        )}
      </Panel>
    </>
  );
}

export function HeySenlyRecordDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const sessionParam = params.get("session");

  const sessionsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-list"),
    queryFn: ({ signal }) => listDesktopSessions(api, { limit: 100 }, signal),
  });
  const sessions = sessionsQuery.data?.items ?? [];
  const activeId = sessionParam || sessions[0]?.desktop_session_id || null;

  const detailQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-detail", activeId),
    enabled: Boolean(activeId),
    queryFn: ({ signal }) => getDesktopSession(api, activeId!, signal),
  });
  const grantsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-detail-grants", activeId),
    enabled: Boolean(activeId),
    queryFn: ({ signal }) =>
      listContextGrants(api, { device_session_id: activeId!, limit: 50 }, signal),
  });
  const detail = detailQuery.data ?? sessions.find((s) => s.desktop_session_id === activeId) ?? null;

  const supportQuery = useQuery({
    queryKey: resourceKey(
      context,
      "gov-heysenly-detail-support",
      detail?.device_id ?? null,
    ),
    enabled: Boolean(detail?.device_id),
    queryFn: ({ signal }) =>
      listSupportItems(api, { device_id: detail!.device_id, limit: 50 }, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "gov-heysenly-detail-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 20 }),
  });

  const [reviewConclusion, setReviewConclusion] = useState("已核查");
  const [opinion, setOpinion] = useState("已核验桌面指导时间线、草稿快照与停止边界");
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  useEffect(() => {
    if (detail?.review_state === "FOLLOW_UP") setReviewConclusion("需跟进");
    else if (detail?.review_state === "CHECKED") setReviewConclusion("已核查");
    else setReviewConclusion("未复核");
  }, [detail?.desktop_session_id]);

  const saveReviewMutation = useMutation({
    mutationFn: () => {
      if (!detail) return Promise.reject(new Error("当前无选中的桌面会话记录"));
      return createSupportItem(
        api,
        {
          category: "USAGE",
          description: `[HeySenly复核:${reviewConclusion}] 会话=${detail.desktop_session_id} | 意见=${opinion.trim()}`,
          scope_ref: detail.scope_ref,
          run_id: detail.run_ids[0] ?? null,
          device_id: detail.device_id,
          task_cohort_id: null,
          evidence_permission_ref: null,
          contact_ref: context.principal_id,
        },
        adoptionKey("heysenly-review"),
        new AbortController().signal,
      );
    },
    onSuccess: (created) => {
      setSavedMsg(`已保存 HeySenly 记录复核 (${created.resource_id.slice(0, 8)})`);
      void supportQuery.refetch();
    },
  });

  const linkedRuns = (runsQuery.data?.items ?? []).filter((r) =>
    detail?.run_ids.includes(r.run_id),
  );

  return (
    <>
      <PageHead
        title="HeySenly 记录详情"
        back={{ id: "Y22", label: "HeySenly 记录" }}
      />
      <SectionNav items={HEYSENLY_SECTIONS} currentId="Y23" />

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}
      {saveReviewMutation.error ? <ErrorPanel error={saveReviewMutation.error} /> : null}

      {sessions.length > 0 ? (
        <Panel title="选择会话记录">
          <label className="field">
            <span>桌面会话ID</span>
            <select
              value={activeId ?? ""}
              onChange={(e) =>
                navigate(`/Y23?session=${encodeURIComponent(e.target.value)}`)
              }
            >
              {sessions.map((s) => (
                <option key={s.desktop_session_id} value={s.desktop_session_id}>
                  {s.desktop_session_id} · {s.state_label}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detail ? (
        <>
          <Panel title="用户问题与指导草稿快照">
            <Facts
              fields={{
                会话编号: detail.desktop_session_id,
                终端设备: detail.device_id,
                员工主体: detail.principal_id,
                当前状态: detail.state_label,
                执行结果: detail.outcome ?? "未知",
                复核状态: detail.review_state ?? "UNREVIEWED",
                草稿状态: detail.draft_state ?? "NONE",
                问题引用: detail.question_ref ?? "未记录",
                指导时间线引用: detail.guidance_timeline_ref ?? "未记录",
                草稿快照引用: detail.draft_snapshot_ref ?? "未记录",
              }}
            />
          </Panel>

          <Panel title="指导与操作上下文授权">
            {(grantsQuery.data?.items ?? []).length > 0 ? (
              <RecordTable
                columns={[
                  { header: "授权ID" },
                  { header: "采集类型" },
                  { header: "用途" },
                  { header: "状态", pill: true },
                  { header: "到期时间" },
                ]}
                rows={(grantsQuery.data?.items ?? []).map((g) => ({
                  cells: [
                    g.context_grant_id.slice(0, 8),
                    g.types.join(", "),
                    g.purpose,
                    g.state_label,
                    g.expires_at,
                  ],
                }))}
                target="Y23"
              />
            ) : (
              <p className="caption">该会话暂无关联的上下文采集授权记录。</p>
            )}
            {linkedRuns.length > 0 ? (
              <div className="actions">
                {linkedRuns.map((r) => (
                  <Link
                    key={r.run_id}
                    className="text-button"
                    to={`/R02?run=${encodeURIComponent(r.run_id)}`}
                  >
                    查看关联运行 {r.run_id.slice(0, 8)} ({r.execution_state})
                  </Link>
                ))}
              </div>
            ) : null}
          </Panel>

          <Panel title="记录复核">
            {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}
            <form
              className="form-grid"
              onSubmit={(e) => {
                e.preventDefault();
                setSavedMsg(null);
                saveReviewMutation.mutate();
              }}
            >
              <label className="field">
                <span>复核结论</span>
                <select
                  value={reviewConclusion}
                  onChange={(e) => setReviewConclusion(e.target.value)}
                >
                  <option value="未复核">未复核</option>
                  <option value="需跟进">需跟进</option>
                  <option value="已核查">已核查</option>
                </select>
              </label>
              <label className="field">
                <span>处理意见</span>
                <textarea
                  rows={2}
                  value={opinion}
                  onChange={(e) => setOpinion(e.target.value)}
                  required
                />
              </label>
              <div className="actions">
                <button
                  className="button primary"
                  type="submit"
                  disabled={saveReviewMutation.isPending}
                >
                  {saveReviewMutation.isPending ? "保存中..." : "保存复核记录"}
                </button>
              </div>
            </form>
            {(supportQuery.data?.items ?? []).length > 0 ? (
              <RecordTable
                columns={[
                  { header: "复核记录ID" },
                  { header: "说明" },
                  { header: "状态", pill: true },
                  { header: "时间" },
                ]}
                rows={(supportQuery.data?.items ?? []).map((item) => ({
                  cells: [
                    item.resource_id.slice(0, 8),
                    item.definition.description,
                    item.state,
                    item.created_at,
                  ],
                }))}
                target="Y23"
              />
            ) : null}
          </Panel>
        </>
      ) : (
        <EmptyState
          title="暂无 HeySenly 会话详情"
          description="请先从 Y22 列表选择会话记录。"
          clearLabel="返回记录列表"
          onClear={() => navigate("/Y22")}
        />
      )}
    </>
  );
}
