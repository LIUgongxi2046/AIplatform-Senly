import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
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
import { listContextGrants } from "../context/api";
import {
  listClientReleases,
  listDesktopSessions,
  verifyClientRelease,
  type ClientReleaseVerifyView,
  type ClientReleaseView,
} from "./api";
import { selectSession, TERMINAL_SECTIONS } from "./terminal-shared";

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
