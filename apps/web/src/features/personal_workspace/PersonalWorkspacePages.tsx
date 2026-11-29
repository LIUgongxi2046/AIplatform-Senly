import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ValidateFunction } from "ajv";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
  ActionButton,
  ActionLink,
  ALL_FILTER,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Pagination,
  Panel,
  RecordTable,
  SectionNav,
  Toolbar,
} from "../../components/screen";
import { getDataProcessingPolicy } from "../context/api";
import { getAssistantSettings, saveAssistantSettings } from "../desktop/api";
import { applyDesktopToggleShortcut } from "../desktop/native";
import {
  createDocument,
  getDocument,
  listDocuments,
  removeDocument,
  revokeDocument,
  updateDocument,
} from "../knowledge/api";
import {
  listNotifications,
  listRuns,
  listTriggers,
  listTriggerStateHistory,
  setTriggerState,
} from "../runtime/api";

const WORKSPACE_SECTIONS = [
  { id: "W01", label: "工作空间" },
  { id: "W06", label: "个人计划" },
  { id: "W10", label: "个人记忆" },
  { id: "W14", label: "提醒设置" },
];

const PLAN_SUB_SECTIONS = [
  { id: "W06", label: "个人计划" },
  { id: "W07", label: "计划配置" },
  { id: "W08", label: "计划启用确认" },
  { id: "W09", label: "计划执行记录" },
];

const MEMORY_SUB_SECTIONS = [
  { id: "W10", label: "个人记忆" },
  { id: "W11", label: "记忆编辑与删除" },
];

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

interface NotificationSettingsPageView {
  items: {
    resource_id: string;
    kind: string;
    version: string;
    dispatch_state?: string;
    definition?: {
      enabled_event_types?: string[];
      channels?: string[];
      quiet_hours?: { start?: string; end?: string; timezone?: string };
    };
  }[];
  total_count?: string;
}

const settingsValidator = validated<NotificationSettingsPageView>(
  (value) => typeof value === "object" && value !== null && Array.isArray((value as { items?: unknown }).items),
);

function keyWithPrefix(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export function PersonalPlanListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [activeStatus, setActiveStatus] = useState(ALL_FILTER);
  const [searchText, setSearchText] = useState("");

  const triggersQuery = useQuery({
    queryKey: resourceKey(context, "personal-triggers"),
    queryFn: ({ signal }) => listTriggers(api, signal),
  });
  const runsQuery = useQuery({
    queryKey: resourceKey(context, "personal-plan-runs"),
    queryFn: ({ signal }) => listRuns(api, signal, { limit: 15 }),
  });

  const allTriggers = triggersQuery.data?.items ?? [];
  const filtered = allTriggers.filter((item) => {
    if (activeStatus === "已启用" && !item.enabled) return false;
    if (activeStatus === "已停用" && item.enabled) return false;
    if (searchText.trim()) {
      const q = searchText.trim().toLowerCase();
      return (
        item.node_key.toLowerCase().includes(q) ||
        item.application_id.toLowerCase().includes(q)
      );
    }
    return true;
  });

  return (
    <>
      <PageHead
        title="个人计划"
        back={{ id: "W01", label: "我的工作" }}
        actions={
          <ActionLink href="#W07" label="配置计划" kind="button primary" />
        }
      />
      <SectionNav items={WORKSPACE_SECTIONS} currentId="W06" />

      <Metrics
        items={[
          { label: "已登记触发计划", value: String(allTriggers.length) },
          {
            label: "已启用计划",
            value: String(allTriggers.filter((item) => item.enabled).length),
          },
          {
            label: "已停用计划",
            value: String(allTriggers.filter((item) => !item.enabled).length),
          },
          {
            label: "近期执行任务",
            value: String(runsQuery.data?.items.length ?? 0),
          },
        ]}
      />

      <Toolbar
        statuses={[ALL_FILTER, "已启用", "已停用"]}
        activeStatus={activeStatus}
        onStatusChange={setActiveStatus}
        query={searchText}
        onQueryChange={setSearchText}
        onExport={() => triggersQuery.refetch()}
        exportLabel="刷新"
        searchPlaceholder="搜索触发器或应用编号"
      />

      {triggersQuery.isPending ? <p className="caption">正在加载个人计划...</p> : null}
      {triggersQuery.error ? <ErrorPanel error={triggersQuery.error} /> : null}

      {triggersQuery.data && filtered.length === 0 ? (
        <EmptyState
          title="暂无匹配的个人计划"
          description="请调整筛选或前往开发工作台发布带定时触发器的应用。"
          onClear={() => {
            setActiveStatus(ALL_FILTER);
            setSearchText("");
          }}
        />
      ) : null}

      {filtered.length > 0 ? (
        <RecordTable
          columns={[
            { header: "计划节点" },
            { header: "所属应用" },
            { header: "执行周期 (Cron)" },
            { header: "时区" },
            { header: "下次执行" },
            { header: "状态", pill: true },
          ]}
          rows={filtered.map((item) => ({
            cells: [
              item.node_key,
              item.application_id,
              item.schedule?.cron ?? "按事件触发",
              item.schedule?.timezone ?? "-",
              item.schedule?.next_run_at ?? "未排期",
              item.enabled ? "已启用" : "已停用",
            ],
            record: item,
            target: `/W07?trigger=${encodeURIComponent(item.node_key)}&app=${encodeURIComponent(item.application_id)}`,
          }))}
          target="W07"
          onOpen={(row) => {
            if (row.target) navigate(row.target);
          }}
        />
      ) : null}
    </>
  );
}

export function PersonalPlanConfigPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const triggerParam = params.get("trigger");
  const appParam = params.get("app");

  const triggersQuery = useQuery({
    queryKey: resourceKey(context, "personal-triggers"),
    queryFn: ({ signal }) => listTriggers(api, signal),
  });
  const triggers = triggersQuery.data?.items ?? [];
  const selected =
    triggers.find(
      (item) =>
        (!triggerParam || item.node_key === triggerParam) &&
        (!appParam || item.application_id === appParam),
    ) ?? triggers[0] ?? null;

  return (
    <>
      <PageHead
        title="计划配置"
        back={{ id: "W06", label: "个人计划" }}
        actions={
          selected ? (
            <ActionLink
              href={`#W08?trigger=${encodeURIComponent(selected.node_key)}&app=${encodeURIComponent(selected.application_id)}`}
              label="进入启用确认"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={PLAN_SUB_SECTIONS} currentId="W07" />

      {triggersQuery.isPending ? <p className="caption">正在加载计划配置...</p> : null}
      {triggersQuery.error ? <ErrorPanel error={triggersQuery.error} /> : null}

      {selected ? (
        <div className="configuration">
          <Panel title="选择计划">
            <label className="field">
              <span>触发器与所属应用</span>
              <select
                value={`${selected.application_id}::${selected.node_key}`}
                onChange={(e) => {
                  const [appId, nodeKey] = e.target.value.split("::");
                  if (appId && nodeKey) {
                    navigate(
                      `/W07?trigger=${encodeURIComponent(nodeKey)}&app=${encodeURIComponent(appId)}`,
                    );
                  }
                }}
              >
                {triggers.map((item) => (
                  <option
                    key={`${item.application_id}::${item.node_key}`}
                    value={`${item.application_id}::${item.node_key}`}
                  >
                    {item.node_key} · {item.application_id}
                  </option>
                ))}
              </select>
            </label>
          </Panel>

          <Panel title="计划排期与触发参数">
            <Facts
              fields={{
                触发节点: selected.node_key,
                应用编号: selected.application_id,
                当前状态: selected.enabled ? "已启用" : "已停用",
                触发器版本: selected.schedule?.trigger_revision ?? "无",
                Cron表达式: selected.schedule?.cron ?? "手工/事件触发",
                执行时区: selected.schedule?.timezone ?? "-",
                下次执行时间: selected.schedule?.next_run_at ?? "暂无排期",
                最近调度结果: selected.schedule?.last_disposition ?? "尚未调度",
              }}
            />
            <div className="form-actions">
              <ActionLink
                href={`#W08?trigger=${encodeURIComponent(selected.node_key)}&app=${encodeURIComponent(selected.application_id)}`}
                label="确认启用或停用"
                kind="button primary"
              />
              <ActionLink
                href={`#W09?trigger=${encodeURIComponent(selected.node_key)}&app=${encodeURIComponent(selected.application_id)}`}
                label="查看执行与启停记录"
                kind="button"
              />
            </div>
          </Panel>
        </div>
      ) : (
        !triggersQuery.isPending && (
          <EmptyState
            title="暂无已登记计划"
            description="当前范围内没有可配置的定时触发器计划。"
            onClear={() => navigate("/W06")}
          />
        )
      )}
    </>
  );
}

export function PersonalPlanConfirmPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const triggerParam = params.get("trigger");
  const appParam = params.get("app");

  const triggersQuery = useQuery({
    queryKey: resourceKey(context, "personal-triggers"),
    queryFn: ({ signal }) => listTriggers(api, signal),
  });
  const triggers = triggersQuery.data?.items ?? [];
  const selected =
    triggers.find(
      (item) =>
        (!triggerParam || item.node_key === triggerParam) &&
        (!appParam || item.application_id === appParam),
    ) ?? triggers[0] ?? null;

  const [confirmedCheck, setConfirmedCheck] = useState(false);

  const toggleMutation = useMutation({
    mutationFn: (targetEnabled: boolean) =>
      setTriggerState(
        api,
        selected!.node_key,
        selected!.application_id,
        targetEnabled,
        keyWithPrefix("plan-state"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "personal-triggers") });
      triggersQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="计划启用确认"
        back={{ id: "W07", label: "计划配置" }}
        actions={
          selected ? (
            <ActionLink
              href={`#W09?trigger=${encodeURIComponent(selected.node_key)}&app=${encodeURIComponent(selected.application_id)}`}
              label="查看执行记录"
              kind="button"
            />
          ) : null
        }
      />
      <SectionNav items={PLAN_SUB_SECTIONS} currentId="W08" />

      {triggersQuery.error ? <ErrorPanel error={triggersQuery.error} /> : null}

      {selected ? (
        <Panel title="人工确认触发计划状态变更">
          <Facts
            fields={{
              触发节点: selected.node_key,
              所属应用: selected.application_id,
              当前启用状态: selected.enabled ? "已启用" : "已停用",
              执行周期: selected.schedule?.cron ?? "按事件触发",
              下次触发时间: selected.schedule?.next_run_at ?? "暂无",
            }}
          />
          <form
            className="form-grid one-column"
            onSubmit={(event) => {
              event.preventDefault();
              if (!confirmedCheck) return;
              toggleMutation.mutate(!selected.enabled);
            }}
          >
            <label className="field checkbox">
              <input
                type="checkbox"
                checked={confirmedCheck}
                onChange={(e) => setConfirmedCheck(e.target.checked)}
                required
              />
              <span>
                我已核对计划执行时间窗与预算约束，确认将状态切换为
                {selected.enabled ? "「已停用」" : "「已启用」"}
              </span>
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={toggleMutation.isPending || !confirmedCheck}
              >
                {toggleMutation.isPending
                  ? "提交中..."
                  : selected.enabled
                    ? "确认停用该计划"
                    : "确认启用该计划"}
              </button>
            </div>
          </form>
          {toggleMutation.error ? <ErrorPanel error={toggleMutation.error} /> : null}
        </Panel>
      ) : (
        !triggersQuery.isPending && (
          <EmptyState
            title="未找到待确认计划"
            description="请先返回个人计划列表选择具体计划。"
            onClear={() => navigate("/W06")}
          />
        )
      )}
    </>
  );
}

export function PersonalPlanRecordsPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const triggerParam = params.get("trigger");
  const appParam = params.get("app");

  const triggersQuery = useQuery({
    queryKey: resourceKey(context, "personal-triggers"),
    queryFn: ({ signal }) => listTriggers(api, signal),
  });
  const triggers = triggersQuery.data?.items ?? [];
  const selected =
    triggers.find(
      (item) =>
        (!triggerParam || item.node_key === triggerParam) &&
        (!appParam || item.application_id === appParam),
    ) ?? triggers[0] ?? null;

  const historyQuery = useQuery({
    queryKey: resourceKey(
      context,
      "personal-trigger-history",
      selected ? `${selected.application_id}:${selected.node_key}` : null,
    ),
    enabled: Boolean(selected),
    queryFn: ({ signal }) => listTriggerStateHistory(api, selected!, null, signal),
  });

  const runsQuery = useQuery({
    queryKey: resourceKey(context, "personal-trigger-runs", selected?.application_id ?? null),
    queryFn: ({ signal }) =>
      listRuns(
        api,
        signal,
        selected ? { application_id: selected.application_id, limit: 20 } : { limit: 20 },
      ),
  });

  return (
    <>
      <PageHead
        title="计划执行记录"
        back={{ id: "W06", label: "个人计划" }}
      />
      <SectionNav items={PLAN_SUB_SECTIONS} currentId="W09" />

      {triggers.length > 0 && selected ? (
        <Panel title="筛选计划">
          <label className="field">
            <span>计划节点</span>
            <select
              value={`${selected.application_id}::${selected.node_key}`}
              onChange={(e) => {
                const [appId, nodeKey] = e.target.value.split("::");
                if (appId && nodeKey) {
                  navigate(
                    `/W09?trigger=${encodeURIComponent(nodeKey)}&app=${encodeURIComponent(appId)}`,
                  );
                }
              }}
            >
              {triggers.map((item) => (
                <option
                  key={`${item.application_id}::${item.node_key}`}
                  value={`${item.application_id}::${item.node_key}`}
                >
                  {item.node_key} · {item.application_id}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <Panel title="启停变更历史">
        {historyQuery.error ? <ErrorPanel error={historyQuery.error} /> : null}
        {historyQuery.data && historyQuery.data.items.length > 0 ? (
          <RecordTable
            columns={[
              { header: "发生时间" },
              { header: "状态", pill: true },
              { header: "来源运行" },
            ]}
            rows={historyQuery.data.items.map((item) => ({
              cells: [
                item.occurred_at,
                item.enabled ? "已启用" : "已停用",
                item.source_run_id,
              ],
              target: `/R02?run=${encodeURIComponent(item.source_run_id)}`,
            }))}
            target="R02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">暂无触发器启停变更记录。</p>
        )}
      </Panel>

      <Panel title="关联任务运行记录">
        {runsQuery.error ? <ErrorPanel error={runsQuery.error} /> : null}
        {runsQuery.data && runsQuery.data.items.length > 0 ? (
          <RecordTable
            columns={[
              { header: "运行ID" },
              { header: "应用清单" },
              { header: "执行状态", pill: true },
              { header: "创建时间" },
            ]}
            rows={runsQuery.data.items.map((run) => ({
              cells: [run.run_id, run.manifest_id.slice(0, 8), run.execution_state, run.created_at],
              record: run,
              target: `/R02?run=${encodeURIComponent(run.run_id)}`,
            }))}
            target="R02"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">暂无计划执行记录。</p>
        )}
      </Panel>
    </>
  );
}

export function PersonalMemoryListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [searchText, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);

  const cursor = cursors[page - 1] ?? undefined;
  const docsQuery = useQuery({
    queryKey: resourceKey(context, "personal-memories", { searchText, cursor, pageSize }),
    queryFn: ({ signal }) =>
      listDocuments(api, signal, {
        scope: "PERSONAL",
        query: searchText.trim() || null,
        cursor: cursor ?? null,
        limit: pageSize,
      }),
  });

  const policyQuery = useQuery({
    queryKey: resourceKey(context, "context-policy"),
    queryFn: ({ signal }) => getDataProcessingPolicy(api, signal),
  });

  const items = docsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="个人记忆"
        back={{ id: "W01", label: "我的工作" }}
        actions={
          <ActionLink href="#W11" label="新建个人记忆" kind="button primary" />
        }
      />
      <SectionNav items={WORKSPACE_SECTIONS} currentId="W10" />

      {policyQuery.data ? (
        <Panel title="当前数据处理与个人记忆范围政策">
          <Facts
            fields={{
              个人记忆允许级别: policyQuery.data.personal_memory,
              任务保留策略: policyQuery.data.task_retention,
              模型服务提供方: policyQuery.data.provider,
              策略版本: policyQuery.data.version,
            }}
          />
        </Panel>
      ) : null}

      <Toolbar
        statuses={[ALL_FILTER]}
        activeStatus={ALL_FILTER}
        onStatusChange={() => {}}
        query={searchText}
        onQueryChange={(next) => {
          setSearchText(next);
          setCursors([null]);
          setPage(1);
        }}
        onExport={() => docsQuery.refetch()}
        exportLabel="刷新"
        searchPlaceholder="搜索个人记忆标题或标签"
      />

      {docsQuery.isPending ? <p className="caption">正在加载个人记忆...</p> : null}
      {docsQuery.error ? <ErrorPanel error={docsQuery.error} /> : null}

      {docsQuery.data && items.length === 0 ? (
        <EmptyState
          title="暂无个人记忆条目"
          description="请点击右上角新建个人记忆，或前往个人知识库录入。"
          onClear={() => setSearchText("")}
        />
      ) : null}

      {items.length > 0 ? (
        <>
          <RecordTable
            columns={[
              { header: "记忆标题" },
              { header: "分类" },
              { header: "来源标注" },
              { header: "版本" },
              { header: "状态", pill: true },
              { header: "更新时间" },
            ]}
            rows={items.map((doc) => ({
              cells: [
                doc.title,
                doc.category,
                doc.source_name || "-",
                `v${doc.doc_version}`,
                doc.status,
                doc.updated_at,
              ],
              record: doc,
              target: `/W11?doc=${encodeURIComponent(doc.doc_id)}`,
            }))}
            target="W11"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
          <Pagination
            total={docsQuery.data?.summary.total ?? items.length}
            page={page}
            pageSize={pageSize}
            hasNextPage={Boolean(docsQuery.data?.next_cursor)}
            onPageChange={(nextPage) => {
              if (nextPage > cursors.length && docsQuery.data?.next_cursor) {
                setCursors([...cursors, docsQuery.data.next_cursor]);
              }
              setPage(nextPage);
            }}
            onPageSizeChange={(size) => {
              setPageSize(size);
              setCursors([null]);
              setPage(1);
            }}
          />
        </>
      ) : null}
    </>
  );
}

export function PersonalMemoryEditPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const docParam = params.get("doc");

  const listQuery = useQuery({
    queryKey: resourceKey(context, "personal-memories-selector"),
    queryFn: ({ signal }) => listDocuments(api, signal, { scope: "PERSONAL", limit: 20 }),
  });
  const resolvedDocId = docParam || null;
  const docQuery = useQuery({
    queryKey: resourceKey(context, "personal-memory", resolvedDocId),
    enabled: Boolean(resolvedDocId),
    queryFn: ({ signal }) => getDocument(api, resolvedDocId!, signal),
  });
  const doc = docQuery.data ?? null;

  const [title, setTitle] = useState("常用门店核对习惯与日报关注点");
  const [category, setCategory] = useState("个人记忆");
  const [folder, setFolder] = useState("个人记忆");
  const [tagsText, setTagsText] = useState("日报, 门店核查");
  const [sourceName, setSourceName] = useState("员工个人工作台");
  const [sourceVersion, setSourceVersion] = useState("v1.0");
  const [sourceLocator, setSourceLocator] = useState("W10-W11");
  const [body, setBody] = useState("每日开班优先核对缺货预警与慢病复购随访名单。");
  const [removeReason, setRemoveReason] = useState("记忆已过期或不再需要保留");

  useEffect(() => {
    if (!doc) return;
    setTitle(doc.title);
    setCategory(doc.category);
    setFolder(doc.folder);
    setTagsText(doc.tags.join(", "));
    setSourceName(doc.source_name);
    setSourceVersion(doc.source_version);
    setSourceLocator(doc.source_locator);
    setBody(doc.body);
  }, [doc]);

  const saveMutation = useMutation({
    mutationFn: () => {
      const tags = tagsText
        .split(/[,，]/)
        .map((item) => item.trim())
        .filter(Boolean);
      if (!doc) {
        return createDocument(
          api,
          {
            scope: "PERSONAL",
            title: title.trim(),
            category: category.trim(),
            body: body.trim(),
            folder: folder.trim(),
            tags,
            source_name: sourceName.trim(),
            source_version: sourceVersion.trim(),
            source_locator: sourceLocator.trim(),
          },
          keyWithPrefix("memory-create"),
          new AbortController().signal,
        );
      }
      return updateDocument(
        api,
        doc.doc_id,
        {
          doc_version: doc.doc_version,
          title: title.trim(),
          category: category.trim(),
          body: body.trim(),
          folder: folder.trim(),
          tags,
          source_name: sourceName.trim(),
          source_version: sourceVersion.trim(),
          source_locator: sourceLocator.trim(),
          reason: "个人工作台更新记忆内容",
        },
        keyWithPrefix("memory-update"),
        new AbortController().signal,
      );
    },
    onSuccess: (saved) => {
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "personal-memories") });
      navigate(`/W11?doc=${encodeURIComponent(saved.doc_id)}`);
      docQuery.refetch();
    },
  });

  const revokeMutation = useMutation({
    mutationFn: () =>
      revokeDocument(
        api,
        doc!.doc_id,
        { doc_version: doc!.doc_version, reason: removeReason.trim() },
        keyWithPrefix("memory-revoke"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "personal-memories") });
      navigate("/W10");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: () =>
      removeDocument(
        api,
        doc!.doc_id,
        { doc_version: doc!.doc_version, reason: removeReason.trim() },
        keyWithPrefix("memory-remove"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "personal-memories") });
      navigate("/W10");
    },
  });

  return (
    <>
      <PageHead
        title="记忆编辑与删除"
        back={{ id: "W10", label: "个人记忆" }}
        actions={
          <ActionLink href="#W11" label="新建空白记忆" kind="button" />
        }
      />
      <SectionNav items={MEMORY_SUB_SECTIONS} currentId="W11" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="切换已有个人记忆">
          <label className="field">
            <span>个人记忆条目</span>
            <select
              value={resolvedDocId ?? ""}
              onChange={(e) => {
                if (e.target.value) {
                  navigate(`/W11?doc=${encodeURIComponent(e.target.value)}`);
                } else {
                  navigate("/W11");
                }
              }}
            >
              <option value="">-- 新建个人记忆 --</option>
              {listQuery.data.items.map((item) => (
                <option key={item.doc_id} value={item.doc_id}>
                  {item.title} (v{item.doc_version})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {docQuery.error ? <ErrorPanel error={docQuery.error} /> : null}

      <div className="configuration">
        <Panel title={doc ? `编辑记忆：${doc.title}` : "新建个人记忆"}>
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              saveMutation.mutate();
            }}
          >
            <label className="field">
              <span>记忆标题</span>
              <input value={title} onChange={(e) => setTitle(e.target.value)} required />
            </label>
            <label className="field">
              <span>分类</span>
              <input value={category} onChange={(e) => setCategory(e.target.value)} required />
            </label>
            <label className="field">
              <span>目录</span>
              <input value={folder} onChange={(e) => setFolder(e.target.value)} required />
            </label>
            <label className="field">
              <span>标签（逗号分隔）</span>
              <input value={tagsText} onChange={(e) => setTagsText(e.target.value)} />
            </label>
            <label className="field">
              <span>来源名称</span>
              <input value={sourceName} onChange={(e) => setSourceName(e.target.value)} required />
            </label>
            <label className="field">
              <span>来源定位</span>
              <input
                value={sourceLocator}
                onChange={(e) => setSourceLocator(e.target.value)}
                required
              />
            </label>
            <label className="field field-full">
              <span>记忆正文内容</span>
              <textarea
                rows={5}
                value={body}
                onChange={(e) => setBody(e.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={saveMutation.isPending}
              >
                {saveMutation.isPending ? "保存中..." : doc ? "保存新版本" : "创建个人记忆"}
              </button>
            </div>
          </form>
          {saveMutation.error ? <ErrorPanel error={saveMutation.error} /> : null}
        </Panel>

        {doc ? (
          <Panel title="撤回或永久删除记忆">
            <Facts
              fields={{
                文档编号: doc.doc_id,
                当前版本: `v${doc.doc_version}`,
                当前状态: doc.status,
                最近更新: doc.updated_at,
              }}
            />
            <form
              className="form-grid one-column"
              onSubmit={(event) => {
                event.preventDefault();
                deleteMutation.mutate();
              }}
            >
              <label className="field">
                <span>撤回/删除原因说明</span>
                <input
                  value={removeReason}
                  onChange={(e) => setRemoveReason(e.target.value)}
                  required
                />
              </label>
              <div className="form-actions">
                <ActionButton
                  action="revoke-memory"
                  label={revokeMutation.isPending ? "撤回中..." : "撤回使用权限"}
                  onClick={() => revokeMutation.mutate()}
                />
                <button
                  type="submit"
                  className="button primary"
                  disabled={deleteMutation.isPending}
                >
                  {deleteMutation.isPending ? "删除中..." : "确认删除该记忆"}
                </button>
              </div>
            </form>
            {revokeMutation.error ? <ErrorPanel error={revokeMutation.error} /> : null}
            {deleteMutation.error ? <ErrorPanel error={deleteMutation.error} /> : null}
          </Panel>
        ) : null}
      </div>
    </>
  );
}

export function ReminderSettingsPage({ context, api }: ScreenProps) {
  const settingsQuery = useQuery({
    queryKey: resourceKey(context, "assistant-reminder-settings"),
    queryFn: ({ signal }) => getAssistantSettings(api, signal),
  });
  const notificationsQuery = useQuery({
    queryKey: resourceKey(context, "reminder-notifications"),
    queryFn: ({ signal }) => listNotifications(api, context, signal, { limit: 10 }),
  });
  const policySettingsQuery = useQuery({
    queryKey: resourceKey(context, "personal-notification-settings"),
    queryFn: ({ signal }) =>
      api.read("/api/v1/notifications?kind=NOTIFICATION_SETTINGS&limit=20", settingsValidator, signal),
  });

  const [shortcutKey, setShortcutKey] = useState("CommandOrControl+Shift+Space");
  const [quietPeriod, setQuietPeriod] = useState("22:00-08:00");
  const [trayEntry, setTrayEntry] = useState(true);
  const [floatingEntry, setFloatingEntry] = useState(true);
  const [voiceInput, setVoiceInput] = useState(true);
  const [voiceOutput, setVoiceOutput] = useState(true);
  const [defaultAuthorization, setDefaultAuthorization] = useState(false);
  const [lockScreenHide, setLockScreenHide] = useState(true);
  const [autoRead, setAutoRead] = useState(false);
  const [continuousListening, setContinuousListening] = useState(false);
  const [readingSpeed, setReadingSpeed] = useState("正常");

  useEffect(() => {
    const view = settingsQuery.data;
    if (!view) return;
    setShortcutKey(view.shortcut_key);
    setQuietPeriod(view.quiet_period);
    setTrayEntry(view.tray_entry);
    setFloatingEntry(view.floating_entry);
    setVoiceInput(view.voice_input);
    setVoiceOutput(view.voice_output);
    setDefaultAuthorization(view.default_authorization);
    setLockScreenHide(view.lock_screen_hide);
    setAutoRead(view.auto_read);
    setContinuousListening(view.continuous_listening);
    setReadingSpeed(view.reading_speed);
  }, [settingsQuery.data]);

  const saveMutation = useMutation({
    mutationFn: async () => {
      const saved = await saveAssistantSettings(
        api,
        {
          shortcut_key: shortcutKey,
          tray_entry: trayEntry,
          floating_entry: floatingEntry,
          voice_input: voiceInput,
          voice_output: voiceOutput,
          default_authorization: defaultAuthorization,
          quiet_period: quietPeriod,
          lock_screen_hide: lockScreenHide,
          auto_read: autoRead,
          continuous_listening: continuousListening,
          reading_speed: readingSpeed,
        },
        keyWithPrefix("reminder-save"),
        new AbortController().signal,
      );
      await applyDesktopToggleShortcut(saved.shortcut_key);
      return saved;
    },
    onSuccess: () => settingsQuery.refetch(),
  });

  const policyItems = policySettingsQuery.data?.items ?? [];

  return (
    <>
      <PageHead
        title="提醒设置"
        back={{ id: "W01", label: "我的工作" }}
        actions={
          <ActionLink href="#L04" label="查看通知中心" kind="button" />
        }
      />
      <SectionNav items={WORKSPACE_SECTIONS} currentId="W14" />

      {settingsQuery.isPending ? <p className="caption">正在加载提醒配置...</p> : null}
      {settingsQuery.error ? <ErrorPanel error={settingsQuery.error} /> : null}

      <div className="configuration">
        {settingsQuery.data ? (
          <Panel title="桌面与工作台提醒配置">
            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                saveMutation.mutate();
              }}
            >
              <label className="field">
                <span>免打扰时段</span>
                <input
                  value={quietPeriod}
                  onChange={(e) => setQuietPeriod(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>呼出快捷键</span>
                <input
                  value={shortcutKey}
                  onChange={(e) => setShortcutKey(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>语音播报语速</span>
                <select
                  value={readingSpeed}
                  onChange={(e) => setReadingSpeed(e.target.value)}
                >
                  <option value="慢速">慢速</option>
                  <option value="正常">正常</option>
                  <option value="快速">快速</option>
                </select>
              </label>
              <label className="field checkbox">
                <input
                  type="checkbox"
                  checked={trayEntry}
                  onChange={(e) => setTrayEntry(e.target.checked)}
                />
                <span>托盘提醒入口</span>
              </label>
              <label className="field checkbox">
                <input
                  type="checkbox"
                  checked={floatingEntry}
                  onChange={(e) => setFloatingEntry(e.target.checked)}
                />
                <span>悬浮通知入口</span>
              </label>
              <label className="field checkbox">
                <input
                  type="checkbox"
                  checked={autoRead}
                  onChange={(e) => setAutoRead(e.target.checked)}
                />
                <span>自动语音播报</span>
              </label>
              <label className="field checkbox">
                <input
                  type="checkbox"
                  checked={lockScreenHide}
                  onChange={(e) => setLockScreenHide(e.target.checked)}
                />
                <span>锁屏时隐藏提醒正文</span>
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={saveMutation.isPending}
                >
                  {saveMutation.isPending ? "保存中..." : "保存提醒设置"}
                </button>
              </div>
            </form>
            {saveMutation.error ? <ErrorPanel error={saveMutation.error} /> : null}
          </Panel>
        ) : null}

        <Panel title="通知渠道策略与最新消息">
          <Facts
            fields={{
              已登记策略条目: String(policyItems.length),
              工作台通知数: String(notificationsQuery.data?.items.length ?? 0),
              锁屏隐藏正文: "已强制开启",
              公共设备仅显示存在性: "已强制开启",
            }}
          />
          {notificationsQuery.error ? <ErrorPanel error={notificationsQuery.error} /> : null}
        </Panel>
      </div>
    </>
  );
}
