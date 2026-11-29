import { useEffect, useRef, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { IdentityMappingPage } from "@senly/contracts/identity";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { validator } from "../../lib/schema";
import { DirectoryExport } from "./DirectoryExport";
import { AdminUsersPanel } from "./AdminRbacPanels";
import { getOrganization } from "./identity-api";
import {
  EmptyState,
  PageHead,
  Pagination,
  Pill,
  Toolbar,
} from "../../components/screen";

const validate = validator<IdentityMappingPage>(
  "urn:senly:lld:identity:1.0.0",
  "IdentityMappingPage",
);

export function IdentityDirectoryPage({
  context,
  api,
  navigation,
}: ScreenProps) {
  const [search, setSearch] = useState("");
  const [employment, setEmployment] = useState("");
  const [limit, setLimit] = useState("8");
  const [exportOpen, setExportOpen] = useState(false);
  const [filters, setFilters] = useState({
    search: "",
    employment: "",
    limit: "8",
  });
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [page, setPage] = useState(0);
  const [jumpPending, setJumpPending] = useState(false);
  const [jumpError, setJumpError] = useState<unknown>(null);
  const jumpController = useRef<AbortController | null>(null);
  useEffect(() => () => jumpController.current?.abort(), []);
  const cursor = cursors[page];
  const readPage = async (position: string | null, signal: AbortSignal) => {
    const parameters = new URLSearchParams({ limit: filters.limit });
    if (filters.search) parameters.set("search", filters.search);
    if (filters.employment)
      parameters.set("employment_state", filters.employment);
    if (position) parameters.set("cursor", position);
    const result = await api.read(
      `/api/v1/identity-mappings?${parameters}`,
      validate,
      signal,
    );
    if (
      result.items.some(
        (item) =>
          item.environment_id !== context.environment_id ||
          item.organization_id !== context.organization_id,
      )
    )
      throw new Error("身份目录结果与当前范围不一致");
    return result;
  };
  const query = useQuery({
    queryKey: resourceKey(context, "identity-mappings", { ...filters, cursor }),
    queryFn: ({ signal }) => readPage(cursor ?? null, signal),
  });
  const organizationIds = [
    ...new Set(
      query.data?.items.flatMap((item) =>
        item.definition.memberships.map(
          (membership) => membership.organization_id,
        ),
      ) ?? [],
    ),
  ];
  const organizations = useQueries({
    queries: organizationIds.map((id) => ({
      queryKey: resourceKey(context, "organization", { id }),
      queryFn: ({ signal }: { signal: AbortSignal }) =>
        getOrganization(api, id, signal),
      retry: false,
    })),
  });
  const goTo = (target: number | null) => {
    jumpController.current?.abort();
    setJumpPending(false);
    setJumpError(null);
    if (target !== null && target <= cursors.length) {
      setPage(target - 1);
      return;
    }
    const controller = new AbortController();
    jumpController.current = controller;
    setJumpPending(true);
    const advance = async () => {
      const positions = [...cursors];
      while (target === null || positions.length < target) {
        const index = positions.length - 1;
        const current =
          index === page && query.data
            ? query.data
            : await readPage(positions[index] ?? null, controller.signal);
        if (!current.next_cursor) {
          if (target === null) break;
          throw new Error("目标页码超出当前结果范围");
        }
        if (positions.includes(current.next_cursor))
          throw new Error("身份目录游标重复，无法继续翻页");
        positions.push(current.next_cursor);
      }
      return positions;
    };
    void advance().then(
      (positions) => {
        if (controller.signal.aborted) return;
        setCursors(positions);
        setPage(target === null ? positions.length - 1 : target - 1);
        setJumpPending(false);
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setJumpError(error);
        setJumpPending(false);
      },
    );
  };
  return (
    <section aria-label="员工与组织目录">
      <PageHead
        title={context.screen_id === "G01" ? "组织与权限" : "员工与组织"}
        breadcrumb={navigation?.breadcrumb}
        backHref={context.screen_id === "G02" ? "#/G01" : undefined}
        actions={
          context.screen_id === "G01" ? (
            <Link className="button primary" to="/G02">
              查看主体
            </Link>
          ) : query.data?.items[0] ? (
            <Link
              className="button primary"
              to={`/G03?employee=${encodeURIComponent(query.data.items[0].resource_id)}`}
            >
              查看员工
            </Link>
          ) : (
            <button className="button primary" type="button" disabled>
              查看员工
            </button>
          )
        }
      />
      {navigation?.secondary}
      <Toolbar
        statuses={["在职", "试用期", "已离职", "待激活"]}
        activeStatus={
          (
            {
              Active: "在职",
              Probation: "试用期",
              Departed: "已离职",
              PendingActivation: "待激活",
            } as Record<string, string>
          )[employment] ?? "全部"
        }
        onStatusChange={(value) => {
          jumpController.current?.abort();
          setJumpPending(false);
          const selected =
            (
              {
                在职: "Active",
                试用期: "Probation",
                已离职: "Departed",
                待激活: "PendingActivation",
              } as Record<string, string>
            )[value] ?? "";
          setEmployment(selected);
          setCursors([null]);
          setPage(0);
          setFilters({ search: search.trim(), employment: selected, limit });
        }}
        query={search}
        onQueryChange={(value) => {
          jumpController.current?.abort();
          setJumpPending(false);
          setSearch(value);
          setCursors([null]);
          setPage(0);
          setFilters({ search: value.trim(), employment, limit });
        }}
        onExport={() => setExportOpen(true)}
      />
      {exportOpen && (
        <DirectoryExport
          key={context.request_epoch}
          api={api}
          context={context}
          resource="identity-mappings"
          filters={{
            ...(filters.search ? { search: filters.search } : {}),
            ...(filters.employment
              ? {
                  employment_state: filters.employment as
                    | "Active"
                    | "Probation"
                    | "Departed"
                    | "PendingActivation",
                }
              : {}),
          }}
          onClose={() => setExportOpen(false)}
        />
      )}
      {query.isLoading && <StatusPanel state="loading" />}
      {query.isError && <ErrorPanel error={query.error} onRead={query.refetch} />}
      {organizations.map((organization, index) =>
        organization.isError ? (
          <ErrorPanel key={organizationIds[index]} error={organization.error} onRead={organization.refetch} />
        ) : null,
      )}
      {query.data && !query.isError && (
        <>
          {query.data.items.length === 0 ? (
            <EmptyState
              title="没有找到相关记录"
              onClear={() => {
                setSearch("");
                setEmployment("");
                setCursors([null]);
                setPage(0);
                setFilters({ search: "", employment: "", limit });
              }}
            />
          ) : (
            <div className="panel">
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th scope="col">员工</th>
                      <th scope="col">员工编号</th>
                      <th scope="col">组织</th>
                      <th scope="col">岗位</th>
                      <th scope="col">状态</th>
                      <th scope="col">地区</th>
                      <th scope="col">
                        <span className="sr-only">操作</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {query.data.items.map((item) => (
                      <tr key={item.resource_id}>
                        <td>
                          <Link
                            className="table-record"
                            to={
                              context.screen_id === "G01"
                                ? "/G02"
                                : `/G03?employee=${encodeURIComponent(item.resource_id)}`
                            }
                          >
                            {item.definition.display_name}
                          </Link>
                        </td>
                        <td>{item.definition.employee_id}</td>
                        <td>
                          {item.definition.memberships
                            .map(
                              (membership) =>
                                organizations[
                                  organizationIds.indexOf(
                                    membership.organization_id,
                                  )
                                ]?.data?.definition.name ?? "未提供",
                            )
                            .join("、") || "未提供"}
                        </td>
                        <td>未提供</td>
                        <td>
                          <Pill
                            value={
                              (
                                {
                                  Active: "在职",
                                  Probation: "试用期",
                                  Departed: "已离职",
                                  PendingActivation: "待激活",
                                } as Record<string, string>
                              )[item.definition.employment_state] ??
                              item.definition.employment_state
                            }
                          />
                        </td>
                        <td>未提供</td>
                        <td>
                          <Link
                            className="row-arrow"
                            aria-label={`查看${item.definition.display_name}`}
                            to={
                              context.screen_id === "G01"
                                ? "/G02"
                                : `/G03?employee=${encodeURIComponent(item.resource_id)}`
                            }
                          >
                            →
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination
                total={query.data.total_count ?? null}
                page={page + 1}
                pageSize={Number(limit)}
                hasNextPage={Boolean(query.data.next_cursor)}
                onLastPage={() => goTo(null)}
                onPageChange={goTo}
                onPageSizeChange={(value) => {
                  jumpController.current?.abort();
                  setJumpPending(false);
                  const size = String(value);
                  setLimit(size);
                  setCursors([null]);
                  setPage(0);
                  setFilters({
                    search: search.trim(),
                    employment,
                    limit: size,
                  });
                }}
              />
            </div>
          )}
          {jumpPending && <StatusPanel state="loading" />}
          {jumpError !== null && <ErrorPanel error={jumpError} />}
        </>
      )}
      <AdminUsersPanel context={context} api={api} />
    </section>
  );
}
