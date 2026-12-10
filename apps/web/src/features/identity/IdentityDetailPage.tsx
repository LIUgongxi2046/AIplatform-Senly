import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { IdentityMappingView } from "@senly/contracts/identity";
import type { ScreenProps } from "../../app/SenlyApplication";
import { organizationName, resourceKey } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { validator } from "../../lib/schema";
import { AdminUsersPanel } from "./AdminRbacPanels";

const validate = validator<IdentityMappingView>(
  "urn:senly:lld:identity:1.0.0",
  "IdentityMappingView",
);

export function IdentityDetailPage({ context, api, params }: ScreenProps) {
  const employee = params.get("employee");
  const query = useQuery({
    queryKey: resourceKey(context, "identity-mapping", employee),
    enabled: Boolean(employee),
    queryFn: async ({ signal }) => {
      if (!employee) throw new Error("请选择员工身份映射");
      const result = await api.read(
        `/api/v1/identity-mappings/${encodeURIComponent(employee)}`,
        validate,
        signal,
      );
      if (
        result.resource_id !== employee ||
        result.environment_id !== context.environment_id ||
        result.organization_id !== context.organization_id
      )
        throw new Error("员工身份映射与当前范围不一致");
      return result;
    },
  });
  if (!employee)
    return <StatusPanel state="empty">请选择员工身份映射</StatusPanel>;
  return (
    <section aria-label="员工身份与组织映射">
      <nav aria-label="身份映射导航" className="section-nav">
        <Link to="/G02">成员与组织</Link>
        <Link to="/G04">角色</Link>
        <Link to="/G05">服务身份</Link>
        <Link to="/G08">工作空间</Link>
        <Link to="/G07">完整授权历史</Link>
      </nav>
      {(query.isLoading || query.isFetching) && <StatusPanel state="loading" />}
      {query.isError && <ErrorPanel error={query.error} />}
      {query.data && !query.isError && !query.isFetching && (
        <>
          <div className="panel panel-pad">
            <h2>{query.data.definition.display_name}</h2>
            <dl className="facts">
              <dt>员工编号</dt>
              <dd>{query.data.definition.employee_id}</dd>
              <dt>主体编号</dt>
              <dd>{query.data.principal_id}</dd>
              <dt>身份映射编号</dt>
              <dd>{query.data.resource_id}</dd>
              <dt>资源版本</dt>
              <dd>{query.data.version}</dd>
              <dt>任职状态</dt>
              <dd>{query.data.definition.employment_state}</dd>
              <dt>映射状态</dt>
              <dd>{query.data.status}</dd>
              <dt>认证版本</dt>
              <dd>{query.data.authentication_version}</dd>
              <dt>策略版本</dt>
              <dd>{query.data.policy_version}</dd>
              <dt>身份来源</dt>
              <dd>{query.data.definition.source.source_record_ref}</dd>
              <dt>来源版本</dt>
              <dd>{query.data.definition.source.source_version}</dd>
            </dl>
          </div>
          <div className="panel section-space">
            <div className="table-wrap">
              <table>
                <caption>当前记录的任职与岗位</caption>
                <thead>
                  <tr>
                    <th scope="col">组织</th>
                    <th scope="col">岗位</th>
                    <th scope="col">有效开始</th>
                    <th scope="col">有效结束</th>
                  </tr>
                </thead>
                <tbody>
                  {query.data.definition.memberships.map((item) => (
                    <tr key={item.membership_id}>
                      <td>{organizationName(context, item.organization_id)}</td>
                      <td>{item.position_id}</td>
                      <td>{item.valid_from}</td>
                      <td>{item.valid_until ?? "未提供结束时间"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {query.data.definition.memberships.length === 0 && (
              <p>当前记录没有任职</p>
            )}
            <p className="caption">历史调用归属及授权决定需要相应记录与权限。</p>
          </div>
          <AdminUsersPanel
            context={context}
            api={api}
            highlightPrincipalId={query.data.principal_id}
          />
        </>
      )}
    </section>
  );
}
