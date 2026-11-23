import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { ApiClient } from "../../lib/api";
import { contextStore, queryClient } from "../../app/context";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { PageBreadcrumb } from "../../components/PageBreadcrumb";
import { Icon } from "../../components/screen/Icon";
import { SystemScreen } from "../../components/screen/SystemScreen";

export function LoginPage({
  navigation,
}: {
  navigation?: { breadcrumb: { id: string; label: string }[] } | undefined;
}) {
  useEffect(() => {
    const previous = document.title;
    document.title = "Senly · 员工登录";
    return () => {
      document.title = previous;
    };
  }, []);
  return (
    <SystemScreen
      screen={{ title: "登录 Senly", primary_action: "企业账号登录" }}
      variant="login"
      organization="大药业集团"
      primaryHref="/api/v1/auth/login"
      loginNavigation={navigation && {
        back: (
          <Link
            className="nav7-back"
            to="/H01"
            aria-label="返回上一级或来源列表"
          >
            <Icon name="arrow-up" />
            <span>返回</span>
          </Link>
        ),
        breadcrumb: <PageBreadcrumb items={navigation.breadcrumb} />,
      }}
    />
  );
}

export function MissingPage() {
  return (
    <section aria-label="页面未找到">
      <p>请通过工作台导航进入当前可用页面。</p>
      <Link to="/H01">返回工作台</Link>
      <Link to="/X03">联系支持</Link>
    </section>
  );
}

export function SystemSettingsPage() {
  return (
    <nav aria-label="系统设置">
      <Link to="/X04">账户与会话</Link>
      <Link to="/W14">通知与提醒</Link>
      <Link to="/X02">数据处理与保留策略</Link>
      <Link to="/G04">角色与权限</Link>
      <Link to="/Y02">助手设置</Link>
      <Link to="/X03">帮助与支持</Link>
    </nav>
  );
}

export function AccountPage({ api }: { api: ApiClient }) {
  const identity = useQuery({
    queryKey: ["session"],
    queryFn: ({ signal }) => api.session(signal),
    refetchOnMount: "always",
  });
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const action = useRef<AbortController | null>(null);
  const busy = useRef(false);
  useEffect(() => () => action.current?.abort(), []);
  const logout = () => {
    if (busy.current) return;
    busy.current = true;
    setPending(true);
    setError(null);
    const controller = new AbortController();
    action.current = controller;
    void api.logout(controller.signal).then(
      () => {
        if (controller.signal.aborted) return;
        contextStore.replace(null, null);
        queryClient.clear();
        window.location.assign("/#L01");
      },
      (failure: unknown) => {
        if (controller.signal.aborted) return;
        setError(failure);
        setPending(false);
        busy.current = false;
        void queryClient.invalidateQueries({ queryKey: ["session"] });
      },
    );
  };
  if (identity.isPending || identity.isFetching)
    return <StatusPanel state="loading" />;
  if (identity.isError) return <ErrorPanel error={identity.error} />;
  const session = identity.data;
  return (
    <section aria-label="账户与当前身份" aria-busy={pending}>
      <label>
        当前身份
        <input readOnly value={session.principal.display_name} />
      </label>
      <label>
        主体编号
        <input readOnly value={session.principal.principal_id} />
      </label>
      <label>
        主体类型
        <input readOnly value={session.principal.kind} />
      </label>
      <label>
        主体状态
        <input readOnly value={session.principal.status} />
      </label>
      <label>
        策略版本
        <input readOnly value={session.policy_version} />
      </label>
      <table>
        <caption>当前有效任职</caption>
        <thead>
          <tr>
            <th>组织编号</th>
            <th>任职编号</th>
            <th>岗位编号</th>
            <th>生效时间</th>
            <th>结束时间</th>
          </tr>
        </thead>
        <tbody>
          {session.memberships.map((membership, index) => (
            <tr
              key={`${membership.organization_id}:${membership.membership_id ?? index}`}
            >
              <td>{membership.organization_id}</td>
              <td>{membership.membership_id ?? "尚未提供"}</td>
              <td>{membership.position_id ?? "尚未提供"}</td>
              <td>{membership.valid_from}</td>
              <td>{membership.valid_until ?? "未提供结束时间"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl>
        <div>
          <dt>当前组织</dt>
          <dd>{session.current_scope?.organization_id ?? "尚未选择"}</dd>
        </div>
        <div>
          <dt>当前岗位</dt>
          <dd>{session.current_scope?.position_id ?? "尚未选择"}</dd>
        </div>
        <div>
          <dt>访问用途</dt>
          <dd>{session.current_scope?.purpose ?? "尚未选择"}</dd>
        </div>
      </dl>
      <Link to="/L02">选择组织与岗位</Link>
      <Link to="/U03">查看本人费用归属</Link>
      <section aria-label="当前设备会话">
        <p role="status">设备资料尚未接收</p>
      </section>
      {error !== null && <ErrorPanel error={error} />}
      <button type="button" disabled={pending} onClick={logout}>
        退出当前会话
      </button>
    </section>
  );
}
