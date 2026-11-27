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
    <section className="system-state" aria-label="页面未找到">
      <Icon name="clock" />
      <h2>页面暂不可用</h2>
      <p>请通过工作台导航进入当前可用页面。</p>
      <div className="actions">
        <Link className="button primary" to="/H01">
          返回工作台
        </Link>
        <Link className="button" to="/X03">
          联系支持
        </Link>
      </div>
    </section>
  );
}

const SETTINGS_ENTRIES = [
  {
    id: "X04",
    title: "账户与会话",
    description: "当前身份、任职范围与退出会话",
    icon: "users",
  },
  {
    id: "W14",
    title: "通知与提醒",
    description: "任务、预算与接收渠道",
    icon: "bell",
  },
  {
    id: "X02",
    title: "数据处理与保留策略",
    description: "处理区域、保留规则与授权",
    icon: "database",
  },
  {
    id: "G04",
    title: "角色与权限",
    description: "资源访问与有效期",
    icon: "lock-keyhole",
  },
  {
    id: "Y02",
    title: "助手设置",
    description: "快捷键、托盘与静默时段",
    icon: "monitor",
  },
  {
    id: "X03",
    title: "帮助与支持",
    description: "问题反馈与服务工单",
    icon: "circle-help",
  },
] as const;

export function SystemSettingsPage() {
  return (
    <nav className="settings-grid" aria-label="系统设置">
      {SETTINGS_ENTRIES.map((item) => (
        <Link
          key={item.id}
          className="setting-card"
          to={`/${item.id}`}
          aria-label={item.title}
        >
          <span className="icon-tile">
            <Icon name={item.icon} />
          </span>
          <div>
            <h2>{item.title}</h2>
            <p>{item.description}</p>
          </div>
          <span aria-hidden="true">→</span>
        </Link>
      ))}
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
    <section
      className="configuration"
      aria-label="账户与当前身份"
      aria-busy={pending}
    >
      <div>
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>身份基本信息</h2>
          </div>
          <div className="form-grid">
            <label className="field">
              当前身份
              <input readOnly value={session.principal.display_name} />
            </label>
            <label className="field">
              主体编号
              <input readOnly value={session.principal.principal_id} />
            </label>
            <label className="field">
              主体类型
              <input readOnly value={session.principal.kind} />
            </label>
            <label className="field">
              主体状态
              <input readOnly value={session.principal.status} />
            </label>
            <label className="field full">
              策略版本
              <input readOnly value={session.policy_version} />
            </label>
          </div>
          <div className="form-actions">
            <Link className="button" to="/L02">
              选择组织与岗位
            </Link>
            <Link className="button" to="/U03">
              查看本人费用归属
            </Link>
            <button
              type="button"
              className="button danger"
              disabled={pending}
              onClick={logout}
            >
              退出当前会话
            </button>
          </div>
          {error !== null && (
            <div className="section-space">
              <ErrorPanel error={error} />
            </div>
          )}
        </section>
        <section className="panel section-space">
          <div className="table-wrap">
            <table>
              <caption>当前有效任职</caption>
              <thead>
                <tr>
                  <th scope="col">组织编号</th>
                  <th scope="col">任职编号</th>
                  <th scope="col">岗位编号</th>
                  <th scope="col">生效时间</th>
                  <th scope="col">结束时间</th>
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
          </div>
        </section>
      </div>
      <aside>
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>当前工作范围</h2>
          </div>
          <dl className="facts">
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
        </section>
        <section
          className="panel panel-pad section-space"
          aria-label="当前设备会话"
        >
          <div className="panel-head">
            <h2>当前设备会话</h2>
          </div>
          <p className="caption" role="status">
            设备资料尚未接收
          </p>
        </section>
      </aside>
    </section>
  );
}
