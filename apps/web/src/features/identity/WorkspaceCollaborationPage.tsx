import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
  ActionButton,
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
  createWorkspace,
  disableWorkspace,
  listIdentityMappings,
  listOrganizations,
  listWorkspaces,
  verifyWorkspace,
  workspaceHistory,
} from "./identity-api";

const WORKSPACE_SECTIONS = [
  { id: "G01", label: "权限总览" },
  { id: "G02", label: "成员与组织" },
  { id: "G04", label: "角色" },
  { id: "G05", label: "服务身份" },
  { id: "G08", label: "工作空间协作" },
];

const STATUS_LABELS: Record<string, string> = {
  Pending: "待核验",
  Active: "有效",
  Disabled: "已停用",
  Revoked: "已撤销",
  Superseded: "已替代",
};

export function WorkspaceCollaborationPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const selectedParam = params.get("workspace");
  const [statusFilter, setStatusFilter] = useState("全部");
  const [searchText, setSearchText] = useState("");
  const [newName, setNewName] = useState("");
  const [newReason, setNewReason] = useState("建立跨部门业务协作工作空间");
  const [opReason, setOpReason] = useState("核验工作空间范围与成员权限状态");
  const [savedMsg, setSavedMsg] = useState<string | null>(null);

  const workspacesQuery = useQuery({
    queryKey: resourceKey(context, "gov-workspaces"),
    queryFn: ({ signal }) => listWorkspaces(api, { limit: 100 }, signal),
  });
  const orgsQuery = useQuery({
    queryKey: resourceKey(context, "gov-workspace-orgs"),
    queryFn: ({ signal }) => listOrganizations(api, { limit: 20 }, signal),
  });
  const membersQuery = useQuery({
    queryKey: resourceKey(context, "gov-workspace-members"),
    queryFn: ({ signal }) => listIdentityMappings(api, { limit: 20 }, signal),
  });

  const workspaces = workspacesQuery.data?.items ?? [];
  const activeWorkspace =
    (selectedParam
      ? workspaces.find((item) => item.resource_id === selectedParam)
      : undefined) ??
    workspaces[0] ??
    null;

  const historyQuery = useQuery({
    queryKey: resourceKey(
      context,
      "gov-workspace-history",
      activeWorkspace?.resource_id ?? null,
    ),
    enabled: Boolean(activeWorkspace?.resource_id),
    queryFn: ({ signal }) =>
      workspaceHistory(api, activeWorkspace!.resource_id, signal, 20),
  });

  const createMutation = useMutation({
    mutationFn: () => {
      const name = newName.trim();
      if (!name) {
        return Promise.reject(new Error("请填写工作空间名称"));
      }
      const orgId = orgsQuery.data?.items[0]?.resource_id ?? context.organization_id;
      const scopeRef = context.scope_id ?? orgId;
      const nowIso = new Date().toISOString();
      const firstMember = membersQuery.data?.items[0];
      const memberRoleIds = firstMember?.definition.memberships[0]?.role_ids ?? [scopeRef];
      const controller = new AbortController();
      return createWorkspace(
        api,
        {
          name,
          owner_id: context.principal_id,
          team_id: orgId,
          scope_ref: scopeRef,
          members: [
            {
              principal_id: context.principal_id,
              role_ids: memberRoleIds,
              valid_from: nowIso,
              valid_until: null,
              decision_ref: scopeRef,
            },
          ],
          sharing_policy_ref: scopeRef,
          change_policy_ref: scopeRef,
          reason: newReason.trim() || "新建工作空间",
        },
        `ws-create-${crypto.randomUUID()}`,
        controller.signal,
      );
    },
    onSuccess: (created) => {
      setNewName("");
      setSavedMsg(`已创建协作工作空间：${created.definition.name}`);
      void workspacesQuery.refetch();
      navigate(`/G08?workspace=${encodeURIComponent(created.resource_id)}`);
    },
  });

  const verifyMutation = useMutation({
    mutationFn: () => {
      if (!activeWorkspace) return Promise.reject(new Error("请先选择工作空间"));
      const refId = context.scope_id ?? activeWorkspace.definition.scope_ref;
      return verifyWorkspace(
        api,
        activeWorkspace.resource_id,
        {
          expected_version: activeWorkspace.version,
          source_record_ref: `workspace:${activeWorkspace.resource_id}`,
          verification_profile_ref: refId,
          reason: opReason.trim() || "管理台核验通过",
        },
        activeWorkspace.version,
        `ws-verify-${crypto.randomUUID()}`,
        new AbortController().signal,
      );
    },
    onSuccess: (updated) => {
      setSavedMsg(`已完成核验：${updated.definition.name}（v${updated.version}）`);
      void workspacesQuery.refetch();
      void historyQuery.refetch();
    },
  });

  const disableMutation = useMutation({
    mutationFn: () => {
      if (!activeWorkspace) return Promise.reject(new Error("请先选择工作空间"));
      const refId = context.scope_id ?? activeWorkspace.definition.scope_ref;
      return disableWorkspace(
        api,
        activeWorkspace.resource_id,
        {
          expected_version: activeWorkspace.version,
          decision_ref: refId,
          reason: opReason.trim() || "停用协作工作空间",
          evidence_refs: [`workspace:${activeWorkspace.resource_id}`],
        },
        activeWorkspace.version,
        `ws-disable-${crypto.randomUUID()}`,
        new AbortController().signal,
      );
    },
    onSuccess: (updated) => {
      setSavedMsg(`已停用工作空间：${updated.definition.name}（v${updated.version}）`);
      void workspacesQuery.refetch();
      void historyQuery.refetch();
    },
  });

  const filtered = workspaces.filter((item) => {
    const label = STATUS_LABELS[item.status] ?? item.status;
    if (statusFilter !== "全部" && label !== statusFilter) return false;
    const q = searchText.trim().toLowerCase();
    if (!q) return true;
    return [item.definition.name, item.resource_id, item.definition.reason]
      .join(" ")
      .toLowerCase()
      .includes(q);
  });

  const activeCount = workspaces.filter((w) => w.status === "Active").length;
  const pendingCount = workspaces.filter((w) => w.status === "Pending").length;
  const totalMembers = workspaces.reduce(
    (sum, item) => sum + Number(item.member_count || item.definition.members.length || 0),
    0,
  );

  return (
    <>
      <PageHead
        title="工作空间协作"
        back={{ id: "G01", label: "组织权限" }}
      />
      <SectionNav items={WORKSPACE_SECTIONS} currentId="G08" />

      {workspacesQuery.error ? <ErrorPanel error={workspacesQuery.error} /> : null}
      {createMutation.error ? <ErrorPanel error={createMutation.error} /> : null}
      {verifyMutation.error ? <ErrorPanel error={verifyMutation.error} /> : null}
      {disableMutation.error ? <ErrorPanel error={disableMutation.error} /> : null}

      <Metrics
        items={[
          { label: "工作空间总数", value: String(workspaces.length) },
          { label: "有效空间", value: String(activeCount) },
          { label: "待核验空间", value: String(pendingCount) },
          { label: "成员席位累计", value: String(totalMembers) },
        ]}
      />

      <Toolbar
        statuses={["全部", "有效", "待核验", "已停用"]}
        activeStatus={statusFilter}
        onStatusChange={setStatusFilter}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => void workspacesQuery.refetch()}
        exportLabel="刷新空间列表"
        searchPlaceholder="搜索工作空间名称、ID 或说明"
      />

      {savedMsg ? <p className="saved-status">{savedMsg}</p> : null}

      <Panel title="协作工作空间目录">
        {filtered.length > 0 ? (
          <RecordTable
            columns={[
              { header: "工作空间名称" },
              { header: "状态", pill: true },
              { header: "成员数" },
              { header: "版本" },
              { header: "更新时间" },
            ]}
            rows={filtered.map((item) => ({
              cells: [
                item.definition.name,
                STATUS_LABELS[item.status] ?? item.status,
                String(item.member_count),
                `v${item.version}`,
                item.updated_at,
              ],
              target: `/G08?workspace=${encodeURIComponent(item.resource_id)}`,
            }))}
            target="G08"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <EmptyState
            title="暂无符合条件的工作空间"
            description="可通过下方表单新建跨组织协作空间。"
            onClear={() => {
              setStatusFilter("全部");
              setSearchText("");
            }}
          />
        )}
      </Panel>

      {activeWorkspace ? (
        <Panel
          title={`空间详情 · ${activeWorkspace.definition.name}`}
          action={
            <div className="actions">
              <ActionButton
                label="核验空间"
                action="verify"
                onClick={() => {
                  setSavedMsg(null);
                  verifyMutation.mutate();
                }}
              />
              <ActionButton
                label="停用空间"
                action="disable"
                onClick={() => {
                  setSavedMsg(null);
                  disableMutation.mutate();
                }}
              />
            </div>
          }
        >
          <Facts
            fields={{
              工作空间ID: activeWorkspace.resource_id,
              状态: STATUS_LABELS[activeWorkspace.status] ?? activeWorkspace.status,
              版本: `v${activeWorkspace.version}`,
              负责主体: activeWorkspace.definition.owner_id,
              共享范围: activeWorkspace.definition.scope_ref,
              建立原因: activeWorkspace.definition.reason,
            }}
          />
          <label className="field">
            <span>核验/变更处理依据</span>
            <input
              value={opReason}
              onChange={(e) => setOpReason(e.target.value)}
            />
          </label>
          <h4>成员权限列表 ({activeWorkspace.definition.members.length})</h4>
          {activeWorkspace.definition.members.length > 0 ? (
            <RecordTable
              columns={[
                { header: "成员主体ID" },
                { header: "绑定角色数" },
                { header: "生效时间" },
                { header: "到期时间" },
              ]}
              rows={activeWorkspace.definition.members.map((m) => ({
                cells: [
                  m.principal_id,
                  String(m.role_ids.length),
                  m.valid_from,
                  m.valid_until ?? "长期有效",
                ],
              }))}
              target="G08"
            />
          ) : (
            <p className="caption">当前工作空间暂无成员。</p>
          )}
          {historyQuery.data && historyQuery.data.items.length > 0 ? (
            <>
              <h4>变更审计轨迹</h4>
              <RecordTable
                columns={[
                  { header: "事件类型" },
                  { header: "结果", pill: true },
                  { header: "操作者" },
                  { header: "发生时间" },
                ]}
                rows={historyQuery.data.items.map((ev) => ({
                  cells: [ev.event_type, ev.outcome, ev.actor_id, ev.occurred_at],
                }))}
                target="G08"
              />
            </>
          ) : null}
        </Panel>
      ) : null}

      <Panel title="新建协作工作空间">
        <form
          className="form-grid"
          onSubmit={(e) => {
            e.preventDefault();
            setSavedMsg(null);
            createMutation.mutate();
          }}
        >
          <label className="field">
            <span>工作空间名称</span>
            <input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="例如：华南区门店联合经营协作空间"
              required
            />
          </label>
          <label className="field">
            <span>创建理由</span>
            <input
              value={newReason}
              onChange={(e) => setNewReason(e.target.value)}
              required
            />
          </label>
          <div className="actions">
            <button
              className="button primary"
              type="submit"
              disabled={createMutation.isPending}
            >
              {createMutation.isPending ? "创建中..." : "创建工作空间"}
            </button>
          </div>
        </form>
      </Panel>
    </>
  );
}
