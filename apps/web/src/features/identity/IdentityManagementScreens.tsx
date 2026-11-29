import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type {
  CredentialReferenceView,
  ResourceAuthorizationInput,
  ResourceAuthorizationView,
  ServiceIdentityDefinition,
  ServiceIdentityView,
} from "@senly/contracts/identity";
import type { ScreenProps } from "../../app/SenlyApplication";
import { AdminRolesPanel } from "./AdminRbacPanels";
import { DirectoryExport } from "./DirectoryExport";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  EmptyState,
  Facts,
  FormScreen,
  ListScreen,
  PageHead,
  Pagination,
  Panel,
  RecordTable,
  Toolbar,
  type FieldEntry,
  type FieldValue,
  type MetricItem,
  type ScreenDefinition,
  type SectionItem,
  type TableRow,
} from "../../components/screen";
import {
  approveAuthorizationRole,
  approveResourceAuthorization,
  createResourceAuthorization,
  disableAuthorizationRole,
  listAuthorizationRoles,
  listCredentialReferences,
  listResourceAuthorizations,
  listServiceIdentities,
  resourceAuthorizationHistory,
  revokeResourceAuthorization,
  updateServiceIdentity,
} from "./identity-api";
const SECTIONS: SectionItem[] = [
  { id: "G01", label: "权限总览", href: "#G01" },
  { id: "G02", label: "成员与组织", href: "#G02" },
  { id: "G04", label: "角色", href: "#G04" },
  { id: "G05", label: "服务身份", href: "#G05" },
  { id: "G08", label: "工作空间", href: "#G08" },
];

const LIFECYCLE: Record<string, string> = {
  Pending: "待激活",
  Active: "有效",
  Disabled: "已停用",
  Revoked: "已撤销",
  Superseded: "已替代",
};

const GRANT_STATUS: Record<string, string> = {
  Draft: "草稿",
  Pending: "待审批",
  Approved: "已授权",
  Rejected: "已拒绝",
  Revoked: "已收回",
  Expired: "已到期",
  Superseded: "已替代",
};

const CREDENTIAL_STATE: Record<string, string> = {
  Pending: "范围待复核",
  Active: "有效",
  RotationPending: "轮换待确认",
  Revoked: "已撤销",
  Unknown: "未知",
};

function stamped(value: string | null) {
  return value === null
    ? "未提供"
    : new Date(value).toLocaleString("zh-CN", { hour12: false });
}

function dateInput(value: string) {
  return new Date(value).toISOString().slice(0, 10);
}

function localInput(value: string) {
  const date = new Date(value);
  const offset = date.getTimezoneOffset() * 60000;
  return new Date(date.getTime() - offset).toISOString().slice(0, 16);
}

function pageSlice<T>(items: T[], page: number, pageSize: number) {
  const start = (page - 1) * pageSize;
  return items.slice(start, start + pageSize);
}

function usePageState() {
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  return {
    page,
    pageSize,
    setPage,
    setPageSize: (value: number) => {
      setPageSize(value);
      setPage(1);
    },
  };
}

function screenDefinition(
  screen_id: string,
  title: string,
  layout: ScreenDefinition["layout"],
  primary_action: string,
  fields: FieldEntry[] = [],
): ScreenDefinition {
  return {
    screen_id,
    title,
    module: "组织权限",
    layout,
    fields,
    sections: SECTIONS,
    primary_action,
    role: "身份管理员",
  };
}

export function RoleAuthorizationScreen({ context, api }: ScreenProps) {
  const client = useQueryClient();
  const roles = useQuery({
    queryKey: resourceKey(context, "authorization-roles"),
    queryFn: ({ signal }) =>
      listAuthorizationRoles(api, { limit: 100 }, signal),
  });
  const [fields, setFields] = useState<FieldEntry[]>([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState<string | null>(null);

  if (roles.isPending) return <StatusPanel state="loading" />;
  if (roles.isError) return <ErrorPanel error={roles.error} />;
  if (!roles.data) return null;

  const initial = roles.data.items[0] ?? null;
  const baseFields: FieldEntry[] = [
    { name: "授权主体", value: context.principal_id },
    {
      name: "资源",
      value:
        roles.data.items.length > 0
          ? roles.data.items.map((item) => item.resource_id)
          : [""],
    },
    { name: "动作", value: ["read", "approve", "update", "disable", "verify"] },
    {
      name: "范围",
      value: initial?.definition.grantable_scope_ref ?? context.scope_id ?? "",
    },
    { name: "用途", value: context.purpose ?? "" },
    {
      name: "有效期限",
      value: dateInput(new Date(Date.now() + 365 * 86400000).toISOString()),
    },
    { name: "原决定", value: initial?.decision_ref ?? "未提供" },
    { name: "变更原因", value: "" },
  ];
  const shown = fields.length === 0 ? baseFields : fields;
  const values = Object.fromEntries(
    shown.map((field) => [field.name, field.value]),
  );
  const roleId = String(values["资源"] ?? "");
  const selected =
    roles.data.items.find((item) => item.resource_id === roleId) ?? initial;
  const change = (name: string, value: FieldValue) => {
    const next =
      fields.length === 0 ? baseFields : fields;
    const updated = next.map((field) =>
      field.name === name ? { ...field, value } : field,
    );
    if (name === "资源") {
      const item = roles.data?.items.find(
        (role) => role.resource_id === value,
      );
      if (item) {
        for (const field of updated) {
          if (field.name === "范围")
            field.value = item.definition.grantable_scope_ref;
          if (field.name === "原决定")
            field.value = item.decision_ref ?? "未提供";
        }
      }
    }
    setFields(updated);
  };
  const submit = () => {
    if (!selected) {
      setError(new Error("请选择当前角色"));
      return;
    }
    const expires = String(values["有效期限"] ?? "");
    const reason = String(values["变更原因"] ?? "").trim();
    if (!reason) {
      setError(new Error("请填写变更原因"));
      return;
    }
    setPending(true);
    setError(null);
    setMessage(null);
    const actions = Array.isArray(values["动作"])
      ? values["动作"].map(String)
      : String(values["动作"] ?? "read")
          .split(",")
          .map((item) => item.trim())
          .filter(Boolean);
    const expiresAt = new Date(`${expires}T23:59:59Z`);
    if (Number.isNaN(expiresAt.getTime())) {
      setPending(false);
      setError(new Error("有效期限格式无效"));
      return;
    }
    if (actions.length === 0) {
      setPending(false);
      setError(new Error("请选择至少一个动作"));
      return;
    }
    const actionTuple: [string, ...string[]] = [
      actions[0]!,
      ...actions.slice(1),
    ];
    const definition: ResourceAuthorizationInput = {
      boundary: {
        subject_kind: "EMPLOYEE",
        subject_id: context.principal_id,
        resource_kind: "ORGANIZATION",
        resource_id: selected.definition.grantable_scope_ref,
        resource_revision: "1",
        actions: actionTuple,
        scope_ref: selected.definition.grantable_scope_ref,
        purpose: String(values["用途"] ?? ""),
        valid_from: new Date().toISOString(),
        expires_at: expiresAt.toISOString(),
        source_permission_ref: null,
      },
      approver_id: selected.definition.owner_id,
      policy_ref: selected.definition.permission_set_ref,
      separation_policy_ref: selected.definition.separation_policy_ref,
      replaces_grant_id: null,
      reason,
    };
    void createResourceAuthorization(
      api,
      definition,
      crypto.randomUUID(),
      new AbortController().signal,
    )
      .then(async (grant) => {
        setMessage(
          `授权变更已提交，记录 ${grant.resource_id}，状态 ${GRANT_STATUS[grant.status] ?? grant.status}`,
        );
        await client.invalidateQueries({
          queryKey: resourceKey(context, "resource-authorizations"),
        });
        setFields([]);
      }, setError)
      .finally(() => setPending(false));
  };

  const rows: TableRow[] = roles.data.items.map((item) => ({
    cells: [
      item.definition.name,
      item.definition.owner_id,
      item.definition.grantable_scope_ref,
      item.definition.definition_revision,
      LIFECYCLE[item.status] ?? item.status,
    ],
    record: item,
    target: "G04",
  }));

  return (
    <>
      <FormScreen
        screen={screenDefinition(
          "G04",
          "角色授权",
          "form",
          "提交授权变更",
          shown,
        )}
        fields={shown}
        onFieldChange={change}
        onSubmit={submit}
        onCancel={() => setFields([])}
        operator={context.principal_id}
        updatedAt="当前"
        objectTitle={selected?.definition.name ?? "角色授权"}
        sections={SECTIONS}
        currentSection="G04"
      />
      {pending && <StatusPanel state="loading" />}
      {error !== null && <ErrorPanel error={error} />}
      {message && (
        <section role="status" aria-live="polite">
          <p>{message}</p>
        </section>
      )}
      <Panel title="当前角色">
        {roles.data.items.length === 0 ? (
          <EmptyState
            title="没有可授权的角色"
            description="先由角色负责人登记角色，再提交授权变更。"
            onClear={() => undefined}
          />
        ) : (
          <>
            <div className="table-wrap">
              <table>
                <caption>角色授权</caption>
                <thead>
                  <tr>
                    <th scope="col">角色名称</th>
                    <th scope="col">负责人</th>
                    <th scope="col">可授范围</th>
                    <th scope="col">定义版本</th>
                    <th scope="col">状态</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((row, index) => {
                    const role = roles.data!.items[index]!;
                    return (
                      <tr key={role.resource_id}>
                        {row.cells.map((cell) => (
                          <td key={String(cell)}>{cell}</td>
                        ))}
                        <td>
                          <div className="actions">
                            <button
                              type="button"
                              className="button primary"
                              onClick={() => {
                                setPending(true);
                                setError(null);
                                void approveAuthorizationRole(
                                  api,
                                  role.resource_id,
                                  {
                                    expected_version: role.version,
                                    decision_ref: crypto.randomUUID(),
                                    reason: "SIMULATED审批角色授权",
                                    evidence_refs: [
                                      "urn:senly:simulation:role-approval",
                                    ],
                                  },
                                  role.version,
                                  crypto.randomUUID(),
                                  new AbortController().signal,
                                ).then(
                                  async () => {
                                    await client.invalidateQueries({
                                      queryKey: resourceKey(
                                        context,
                                        "authorization-roles",
                                      ),
                                    });
                                  },
                                  setError,
                                ).finally(() => setPending(false));
                              }}
                              disabled={role.status !== "Pending"}
                            >
                              批准角色
                            </button>
                            <button
                              type="button"
                              className="button"
                              onClick={() => {
                                setPending(true);
                                setError(null);
                                void disableAuthorizationRole(
                                  api,
                                  role.resource_id,
                                  {
                                    expected_version: role.version,
                                    decision_ref: crypto.randomUUID(),
                                    reason: "SIMULATED停用当前角色",
                                    evidence_refs: [
                                      "urn:senly:simulation:role-disable",
                                    ],
                                  },
                                  role.version,
                                  crypto.randomUUID(),
                                  new AbortController().signal,
                                ).then(
                                  async () => {
                                    await client.invalidateQueries({
                                      queryKey: resourceKey(
                                        context,
                                        "authorization-roles",
                                      ),
                                    });
                                  },
                                  setError,
                                ).finally(() => setPending(false));
                              }}
                            >
                              停用
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <p>数据时点 {stamped(roles.data.as_of)}</p>
          </>
        )}
      </Panel>
      <AdminRolesPanel context={context} api={api} />
    </>
  );
}

export function ServiceIdentityConfigScreen({ context, api }: ScreenProps) {
  const client = useQueryClient();
  const query = useQuery({
    queryKey: resourceKey(context, "service-identities"),
    queryFn: ({ signal }) => listServiceIdentities(api, { limit: 100 }, signal),
  });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [fields, setFields] = useState<FieldEntry[]>([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState<string | null>(null);
  if (query.isPending) return <StatusPanel state="loading" />;
  if (query.isError) return <ErrorPanel error={query.error} />;
  if (!query.data) return null;
  const selected: ServiceIdentityView | undefined =
    query.data.items.find((item) => item.resource_id === selectedId) ??
    query.data.items[0];
  if (!selected) {
    return (
      <EmptyState
        title="没有服务身份"
        description="当前范围尚未登记服务身份，请先由责任部门登记。"
        onClear={() => undefined}
      />
    );
  }
  const base: FieldEntry[] = [
    { name: "身份名称", value: selected.definition.name },
    { name: "用途", value: selected.definition.purpose },
    { name: "责任部门", value: selected.definition.department_id },
    { name: "负责人", value: selected.definition.responsible_employee_id },
    { name: "有效期", value: dateInput(selected.definition.valid_until) },
    { name: "成本中心", value: selected.definition.cost_center_id },
    { name: "服务主体", value: selected.definition.external_subject },
  ];
  const shown = fields.length === 0 ? base : fields;
  const value = (name: string) =>
    shown.find((field) => field.name === name)?.value;
  const change = (name: string, next: FieldValue) => {
    const start = fields.length === 0 ? base : fields;
    setFields(
      start.map((field) =>
        field.name === name ? { ...field, value: next } : field,
      ),
    );
  };
  const submit = () => {
    const definition: ServiceIdentityDefinition = {
      ...selected.definition,
      name: String(value("身份名称") ?? ""),
      purpose: String(value("用途") ?? ""),
      department_id: String(value("责任部门") ?? ""),
      responsible_employee_id: String(value("负责人") ?? ""),
      cost_center_id: String(value("成本中心") ?? ""),
      external_subject: String(value("服务主体") ?? ""),
      valid_until: new Date(String(value("有效期") ?? "")).toISOString(),
    };
    setPending(true);
    setError(null);
    setMessage(null);
    void updateServiceIdentity(
      api,
      selected.resource_id,
      definition,
      selected.version,
      crypto.randomUUID(),
      new AbortController().signal,
    ).then(
      async (view) => {
        setMessage(`服务身份已保存，当前版本 ${view.version}`);
        await client.invalidateQueries({
          queryKey: resourceKey(context, "service-identities"),
        });
        setFields([]);
      },
      (failure: unknown) => setError(failure),
    ).finally(() => setPending(false));
  };
  return (
    <>
      <FormScreen
        screen={screenDefinition(
          "G05",
          "服务身份",
          "form",
          "保存配置",
          shown,
        )}
        fields={shown}
        onFieldChange={change}
        onSubmit={submit}
        onCancel={() => setFields([])}
        operator={context.principal_id}
        updatedAt="当前"
        objectTitle={selected.definition.name}
        sections={SECTIONS}
        currentSection="G05"
        actions={
          <div className="actions">
              <Link className="button" to="/G06">
                查看凭证引用
              </Link>
          </div>
        }
      />
      <Panel title="当前对象">
        <label>
          选择服务身份
          <select
            value={selected.resource_id}
            onChange={(event) => {
              setSelectedId(event.target.value);
              setFields([]);
            }}
          >
            {query.data.items.map((item) => (
              <option key={item.resource_id} value={item.resource_id}>
                {item.definition.name}
              </option>
            ))}
          </select>
        </label>
        <Facts
          fields={[
            { name: "服务主体", value: selected.principal_id },
            { name: "状态", value: LIFECYCLE[selected.status] ?? selected.status },
            { name: "认证版本", value: selected.authentication_version },
            { name: "委托数量", value: String(selected.delegations.length) },
          ]}
        />
      </Panel>
      {pending && <StatusPanel state="loading" />}
      {error !== null && <ErrorPanel error={error} />}
      {message && (
        <section role="status" aria-live="polite">
          <p>{message}</p>
        </section>
      )}
    </>
  );
}

export function CredentialReferenceScreen({
  context,
  api,
  navigation,
}: ScreenProps) {
  const navigate = useNavigate();
  const [status, setStatus] = useState("全部");
  const [text, setText] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(8);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [exportOpen, setExportOpen] = useState(false);
  const [pageError, setPageError] = useState<unknown>(null);
  const pageController = useRef<AbortController | null>(null);
  useEffect(() => () => pageController.current?.abort(), []);
  const state = Object.entries(CREDENTIAL_STATE).find(
    ([, label]) => label === status,
  )?.[0];
  const filters = {
    ...(text.trim() ? { search: text.trim() } : {}),
    ...(state ? { state: state as CredentialReferenceView["state"] } : {}),
  };
  const readPage = (cursor: string | null, signal: AbortSignal) =>
    listCredentialReferences(api, { limit: pageSize, cursor, filters }, signal);
  const query = useQuery({
    queryKey: resourceKey(context, "credential-references", {
      ...filters,
      pageSize,
      cursor: cursors[page - 1],
    }),
    queryFn: ({ signal }) => readPage(cursors[page - 1] ?? null, signal),
  });
  const reset = () => {
    pageController.current?.abort();
    setCursors([null]);
    setPage(1);
    setPageError(null);
  };
  const goTo = (target: number | null) => {
    pageController.current?.abort();
    const controller = new AbortController();
    pageController.current = controller;
    setPageError(null);
    const advance = async () => {
      const positions = [...cursors];
      while (target === null || positions.length < target) {
        const index = positions.length - 1;
        const current =
          index === page - 1 && query.data
            ? query.data
            : await readPage(positions[index] ?? null, controller.signal);
        if (!current.next_cursor) {
          if (target === null) break;
          throw new Error("目标页码超出当前结果范围");
        }
        if (positions.includes(current.next_cursor))
          throw new Error("凭证目录游标重复");
        positions.push(current.next_cursor);
      }
      return positions;
    };
    void advance().then(
      (positions) => {
        if (controller.signal.aborted) return;
        setCursors(positions);
        setPage(target ?? positions.length);
      },
      (error: unknown) => {
        if (!controller.signal.aborted) setPageError(error);
      },
    );
  };
  if (query.isPending) return <StatusPanel state="loading" />;
  if (query.isError) return <ErrorPanel error={query.error} />;
  if (!query.data) return null;
  const statuses = Object.values(CREDENTIAL_STATE);
  const rows: TableRow[] = query.data.items.map(
    (item: CredentialReferenceView) => ({
      cells: [
        item.definition.name,
        "未提供",
        "未提供",
        stamped(item.last_rotated_at),
        CREDENTIAL_STATE[item.state] ?? item.state,
      ],
      record: item,
      target: "M08",
    }),
  );
  return (
    <>
      {exportOpen && (
        <DirectoryExport
          key={context.request_epoch}
          api={api}
          context={context}
          resource="credential-references"
          filters={filters}
          onClose={() => setExportOpen(false)}
        />
      )}
      {pageError !== null && <ErrorPanel error={pageError} />}
      <PageHead
        title="凭证引用"
        breadcrumb={navigation?.breadcrumb}
        backHref="#/G01"
        actions={
          query.data.items[0] ? (
            <Link
              className="button primary"
              to={`/M08?credential_ref=${encodeURIComponent(query.data.items[0].definition.credential_ref)}`}
            >
              查看引用
            </Link>
          ) : (
            <button className="button primary" type="button" disabled>
              查看引用
            </button>
          )
        }
      />
      {navigation?.secondary}
      <Toolbar
        statuses={statuses}
        activeStatus={status}
        onStatusChange={(value) => {
          setStatus(value);
          reset();
        }}
        query={text}
        onQueryChange={(value) => {
          setText(value);
          reset();
        }}
        onExport={() => setExportOpen(true)}
        searchPlaceholder="搜索凭证引用、绑定服务"
      />
      {rows.length === 0 ? (
        <EmptyState
          title="没有找到相关记录"
          onClear={() => {
            setStatus("全部");
            setText("");
            reset();
          }}
        />
      ) : (
        <div className="panel">
          <RecordTable
            columns={[
              { header: "凭证引用" },
              { header: "环境" },
              { header: "绑定服务" },
              { header: "最近轮换" },
              { header: "状态", pill: true },
            ]}
            rows={rows}
            target="M08"
            onOpen={(row) =>
              navigate(
                `/M08?credential_ref=${encodeURIComponent((row.record as CredentialReferenceView).definition.credential_ref)}`,
              )
            }
          />
          <Pagination
            total={query.data.total_count ?? null}
            page={page}
            pageSize={pageSize}
            hasNextPage={Boolean(query.data.next_cursor)}
            onLastPage={() => goTo(null)}
            onPageChange={goTo}
            onPageSizeChange={(value) => {
              setPageSize(value);
              reset();
            }}
          />
        </div>
      )}
    </>
  );
}

export function AuthorizationChangeScreen({ context, api }: ScreenProps) {
  const query = useQuery({
    queryKey: resourceKey(context, "resource-authorizations"),
    queryFn: ({ signal }) =>
      listResourceAuthorizations(api, { limit: 100 }, signal),
  });
  const [status, setStatus] = useState("全部");
  const [text, setText] = useState("");
  const [selected, setSelected] = useState<ResourceAuthorizationView | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const history = useQuery({
    queryKey: resourceKey(context, "resource-authorization-history", {
      id: selected?.resource_id ?? null,
    }),
    enabled: selected !== null,
    queryFn: ({ signal }) =>
      resourceAuthorizationHistory(api, selected!.resource_id, signal),
  });
  const pagination = usePageState();
  if (query.isPending) return <StatusPanel state="loading" />;
  if (query.isError) return <ErrorPanel error={query.error} />;
  if (!query.data) return null;
  const statuses = [
    ...new Set(
      query.data.items.map((item) => GRANT_STATUS[item.status] ?? item.status),
    ),
  ];
  const filtered = query.data.items.filter((item) => {
    const label = GRANT_STATUS[item.status] ?? item.status;
    return (
      (status === "全部" || status === label) &&
      (item.resource_id.includes(text) ||
        item.definition.boundary.resource_id.includes(text) ||
        item.definition.boundary.purpose.includes(text))
    );
  });
  const metrics: MetricItem[] = [
    { label: "全部授权记录", value: String(query.data.items.length) },
    {
      label: "已授权",
      value: String(
        query.data.items.filter((item) => item.status === "Approved").length,
      ),
    },
    {
      label: "待审批",
      value: String(
        query.data.items.filter((item) => item.status === "Pending").length,
      ),
    },
    {
      label: "已到期",
      value: String(
        query.data.items.filter((item) => item.status === "Expired").length,
      ),
    },
  ];
  const rows: TableRow[] = pageSlice(
    filtered,
    pagination.page,
    pagination.pageSize,
  ).map((item) => ({
    cells: [
      stamped(item.decided_at),
      item.definition.boundary.subject_id,
      item.definition.boundary.actions.join("、"),
      item.definition.boundary.scope_ref,
      `${stamped(item.definition.boundary.valid_from)} 至 ${stamped(
        item.definition.boundary.expires_at,
      )}`,
      item.effective ? "已生效" : GRANT_STATUS[item.status] ?? item.status,
      item.decided_by ?? "未决定",
      item.decision_ref ?? "未提供",
    ],
    record: item,
    target: "G07",
  }));
  return (
    <>
      <ListScreen
        screen={screenDefinition(
          "G07",
          "授权变更记录",
          "trace",
          "查看变更证据",
        )}
        metrics={metrics}
        sections={SECTIONS}
        currentSection="G07"
        primaryHref="#/G04"
        toolbar={{
          statuses,
          activeStatus: status,
          onStatusChange: setStatus,
          query: text,
          onQueryChange: setText,
          onExport: () => undefined,
          searchPlaceholder: "搜索主体、资源、用途",
        }}
        table={{
          columns: [
            { header: "决定 / 时间" },
            { header: "主体" },
            { header: "动作与资源" },
            { header: "作用范围" },
            { header: "有效期" },
            { header: "生效状态", pill: true },
            { header: "决定人" },
            { header: "证据" },
          ],
          rows,
          target: "G07",
          onOpen: (row) =>
            setSelected(row.record as ResourceAuthorizationView),
        }}
        pagination={{
          total: filtered.length,
          page: pagination.page,
          pageSize: pagination.pageSize,
          onPageChange: pagination.setPage,
          onPageSizeChange: pagination.setPageSize,
        }}
        empty={{
          onClear: () => {
            setStatus("全部");
            setText("");
          },
        }}
      />
      <Panel title="授权事件链">
        {selected === null ? (
          <EmptyState
            title="选择一条授权记录"
            description="查看该授权的决定、执行与撤权事件。"
            onClear={() => undefined}
          />
        ) : (
          <>
            <p>
              当前授权 {selected.resource_id} ·{" "}
              {GRANT_STATUS[selected.status] ?? selected.status}
            </p>
            <div className="actions section-space">
              {selected.status === "Pending" && (
                <button
                  type="button"
                  className="button primary"
                  disabled={pending}
                  onClick={() => {
                    setPending(true);
                    setError(null);
                    void approveResourceAuthorization(
                      api,
                      selected.resource_id,
                      {
                        grant_id: selected.grant_id,
                        request_version: selected.version,
                        resource_revision: selected.version,
                        decision: "APPROVE",
                        scope_ref: selected.definition.boundary.scope_ref,
                        expires_at: selected.definition.boundary.expires_at,
                        reason: "SIMULATED管理岗位批准",
                        evidence_refs: [
                          "urn:senly:simulation:access-approval",
                        ],
                      },
                      selected.version,
                      crypto.randomUUID(),
                      new AbortController().signal,
                    ).then(
                      (view) => setSelected(view),
                      (failure: unknown) => setError(failure),
                    ).finally(() => setPending(false));
                  }}
                >
                  批准待处理申请
                </button>
              )}
              {selected.status === "Approved" && selected.effective && (
                <button
                  type="button"
                  className="button"
                  disabled={pending}
                  onClick={() => {
                    setPending(true);
                    setError(null);
                    void revokeResourceAuthorization(
                      api,
                      selected.resource_id,
                      {
                        grant_id: selected.grant_id,
                        request_version: selected.version,
                        scope_ref:
                          selected.approved_scope_ref ??
                          selected.definition.boundary.scope_ref,
                        policy_ref:
                          selected.definition.separation_policy_ref,
                        reason: "SIMULATED撤权",
                      },
                      selected.version,
                      crypto.randomUUID(),
                      new AbortController().signal,
                    ).then(
                      (view) => setSelected(view),
                      (failure: unknown) => setError(failure),
                    ).finally(() => setPending(false));
                  }}
                >
                  收回当前授权
                </button>
              )}
            </div>
            {pending && <StatusPanel state="loading" />}
            {error !== null && <ErrorPanel error={error} />}
            {history.isLoading && <StatusPanel state="loading" />}
            {history.isError && <ErrorPanel error={history.error} />}
            {history.data && (
              <ol>
                {history.data.items.map((event) => (
                  <li key={event.event_id}>
                    {event.event_type} · {event.outcome} ·{" "}
                    {stamped(event.occurred_at)}
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
      </Panel>
    </>
  );
}

export function AccessRequestScreen({ context, api, params }: ScreenProps) {
  const client = useQueryClient();
  const requestedKind = params.get("kind") === "API" ? "接口" : "业务对象";
  const requestedApi = params.get("api") ?? "";
  const [fields, setFields] = useState<FieldEntry[]>([
    {
      name: "业务对象类型",
      value: [
        requestedKind,
        ...["业务对象", "接口", "知识库", "文件"].filter(
          (item) => item !== requestedKind,
        ),
      ],
    },
    { name: "业务对象编号", value: requestedApi },
    { name: "申请动作", value: "read" },
    { name: "作用范围", value: context.scope_id ?? context.organization_id },
    { name: "用途", value: context.purpose ?? "" },
    { name: "审批人", value: "" },
    { name: "政策引用", value: "" },
    { name: "职责分离策略", value: "" },
    {
      name: "有效期至",
      value: localInput(new Date(Date.now() + 86400000).toISOString()),
    },
    { name: "申请理由", value: "" },
  ]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<ResourceAuthorizationView | null>(null);
  const value = (name: string) =>
    fields.find((field) => field.name === name)?.value;
  const change = (name: string, next: FieldValue) => {
    setFields((current) =>
      current.map((field) =>
        field.name === name ? { ...field, value: next } : field,
      ),
    );
  };
  const submit = () => {
    const kindLabel = String(value("业务对象类型") ?? "业务对象");
    const kind =
      kindLabel === "接口"
        ? "API"
        : kindLabel === "知识库"
          ? "KNOWLEDGE"
          : kindLabel === "文件"
            ? "FILE"
            : "BUSINESS_OBJECT";
    const expires = new Date(String(value("有效期至") ?? ""));
    if (Number.isNaN(expires.getTime())) {
      setError(new Error("有效期格式无效"));
      return;
    }
    setPending(true);
    setError(null);
    setSaved(null);
    const actions = String(value("申请动作") ?? "read")
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean);
    if (actions.length === 0) {
      setPending(false);
      setError(new Error("请填写至少一个申请动作"));
      return;
    }
    const actionTuple: [string, ...string[]] = [
      actions[0]!,
      ...actions.slice(1),
    ];
    const definition: ResourceAuthorizationInput = {
      boundary: {
        subject_kind: "EMPLOYEE",
        subject_id: context.principal_id,
        resource_kind: kind,
        resource_id: String(value("业务对象编号") ?? ""),
        resource_revision: "1",
        actions: actionTuple,
        scope_ref: String(value("作用范围") ?? ""),
        purpose: String(value("用途") ?? ""),
        valid_from: new Date().toISOString(),
        expires_at: expires.toISOString(),
        source_permission_ref: null,
      },
      approver_id: String(value("审批人") ?? ""),
      policy_ref: String(value("政策引用") ?? ""),
      separation_policy_ref: String(value("职责分离策略") ?? ""),
      replaces_grant_id: null,
      reason: String(value("申请理由") ?? ""),
    };
    void createResourceAuthorization(
      api,
      definition,
      crypto.randomUUID(),
      new AbortController().signal,
    ).then(
      async (view) => {
        setSaved(view);
        await client.invalidateQueries({
          queryKey: resourceKey(context, "resource-authorizations"),
        });
      },
      (failure: unknown) => setError(failure),
    ).finally(() => setPending(false));
  };
  const screen = screenDefinition(
    context.screen_id,
    "资源访问申请",
    "form",
    "登记访问申请",
    fields,
  );
  return (
    <>
      <FormScreen
        screen={screen}
        fields={fields}
        onFieldChange={change}
        onSubmit={submit}
        onCancel={() => setFields((current) => current.map((field) => ({
          ...field,
          value: field.name === "申请理由" ? "" : field.value,
        })))}
        operator={context.principal_id}
        updatedAt="当前"
        sections={SECTIONS}
        currentSection="L08"
      />
      {pending && <StatusPanel state="loading" />}
      {error !== null && <ErrorPanel error={error} />}
      {saved && (
        <section role="status" aria-live="polite">
          <p>
            访问申请已登记，编号 {saved.resource_id}，状态{" "}
            {GRANT_STATUS[saved.status] ?? saved.status}
          </p>
          <Link to="/G07">在授权变更记录中查看</Link>
        </section>
      )}
    </>
  );
}
