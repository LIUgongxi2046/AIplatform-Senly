import type { ReactNode } from "react";
import { Link } from "react-router";
import { PageBreadcrumb } from "../components/PageBreadcrumb";
import type { Workbench } from "./navigation";
import { groups, roleName, secondary } from "./navigation";

const ICONS: Record<string, string> = {
  H: "house",
  W: "list-todo",
  A: "layout-grid",
  B: "inbox",
  D: "box",
  F: "workflow",
  S: "layers",
  K: "book-open",
  T: "code-xml",
  N: "database",
  M: "zap",
  J: "chart-no-axes-combined",
  R: "clock",
  V: "scan",
  U: "coins",
  Y: "monitor",
  G: "users",
  Z: "panels-top-left",
  X: "settings-2",
  C: "messages-square",
  I: "package",
  O: "book-open",
  P: "shield-check",
  E: "chart-no-axes-combined",
  Q: "shield-check",
  L: "lock-keyhole",
};

export function icon(name: string, alt = "") {
  return (
    <img
      src={`/prototype/assets/icons/${name}.svg`}
      alt={alt}
      width={18}
      height={18}
    />
  );
}

export function moduleIcon(screenId: string) {
  return icon(ICONS[screenId.charAt(0)] ?? "layers");
}

export function ipArt(className: string) {
  return (
    <img
      className={className}
      src="/prototype/assets/master/ip-welcome.png"
      alt="Senly 助手"
    />
  );
}

export function ipHeadArt(className: string, alt = "Senly 助手") {
  return (
    <img
      className={className}
      src="/prototype/assets/master/ip-head.png"
      alt={alt}
    />
  );
}

export function Sidebar({
  role,
  currentId,
}: {
  role: Workbench;
  currentId: string;
}) {
  return (
    <aside id="sidebar" aria-label="主导航">
      <Link className="brand" to="/H01" aria-label="Senly 工作台">
        <span className="brand-head">{ipHeadArt("brand-character")}</span>
        <img
          className="brand-wordmark"
          src="/prototype/assets/master/brand-logo.png"
          alt="Senly"
        />
      </Link>
      <nav className="nav-scroll">
        {groups(role).map(([label, items]) => (
          <div className="nav-group" key={label}>
            <div className="nav-heading">{label}</div>
            {items.map((item) => (
              <Link
                key={item.id}
                className={
                  item.id === currentId ? "nav-link active" : "nav-link"
                }
                to={`/${item.id}`}
                aria-current={item.id === currentId ? "page" : undefined}
              >
                {moduleIcon(item.id)}
                <span>{item.label}</span>
              </Link>
            ))}
          </div>
        ))}
      </nav>
      <Link
        className={currentId === "Y01" ? "nav-bottom active" : "nav-bottom"}
        to="/Y01"
      >
        {icon("monitor")}
        <span>HeySenly</span>
        <span className="tiny-dot" />
      </Link>
    </aside>
  );
}

export function Topbar({
  role,
  onRoleChange,
  authenticated,
  displayName,
  organizationLabel,
  onSearch,
  onLogin,
  onAccount,
  onNotifications,
  menuOpen,
  onToggleMenu,
}: {
  role: Workbench;
  onRoleChange: (role: Workbench) => void;
  authenticated: boolean;
  displayName: string;
  organizationLabel: string;
  onSearch: () => void;
  onLogin: () => void;
  onAccount: () => void;
  onNotifications: () => void;
  menuOpen: boolean;
  onToggleMenu: () => void;
}) {
  const initial = displayName.slice(0, 1) || "李";
  return (
    <header className="topbar">
      <button
        className="icon-button"
        id="menu"
        type="button"
        aria-label="展开或收起导航"
        aria-expanded={menuOpen}
        onClick={onToggleMenu}
      >
        {icon("panel-left")}
      </button>
      <span className="organization">{organizationLabel}</span>
      <label className="workspace-view">
        <span className="sr-only">工作台</span>
        <select
          id="workbench-view"
          aria-label="工作台"
          value={role}
          onChange={(event) => onRoleChange(event.target.value as Workbench)}
        >
          <option value="employee">业务工作台</option>
          <option value="developer">开发工作台</option>
          <option value="governance">管理工作台</option>
        </select>
      </label>
      <button
        className="global-search"
        id="search-open"
        type="button"
        onClick={onSearch}
      >
        {icon("search")}
        <span>搜索智能体、知识与任务</span>
        <kbd>⌘ K</kbd>
      </button>
      <Link className="button primary" id="top-new-chat" to="/A01">
        {icon("plus")}
        新对话
      </Link>
      <div className="top-actions">
        <button
          className="icon-button"
          id="notifications"
          type="button"
          aria-label="通知"
          onClick={onNotifications}
        >
          {icon("bell")}
          <i className="notification-dot" />
        </button>
        <Link className="icon-button" id="help" aria-label="帮助" to="/X03">
          {icon("circle-help")}
        </Link>
        {authenticated ? (
          <button
            className="avatar"
            id="account"
            type="button"
            aria-label={`${displayName}的账户`}
            onClick={onAccount}
          >
            {initial}
          </button>
        ) : (
          <button className="button primary" type="button" onClick={onLogin}>
            企业登录
          </button>
        )}
      </div>
    </header>
  );
}

export function PageHead({
  title,
  breadcrumb,
  actions,
}: {
  title: string;
  breadcrumb: { id: string; label: string }[];
  actions?: ReactNode;
}) {
  return (
    <div className="page-head">
      <div
        className={
          breadcrumb.length ? "title-group heading-with-path" : "title-group"
        }
      >
        <h1>{title}</h1>
        {breadcrumb.length > 0 && <PageBreadcrumb items={breadcrumb} />}
      </div>
      <div className="actions">{actions}</div>
    </div>
  );
}

export function SecondaryNav({
  role,
  currentId,
  params,
}: {
  role: Workbench;
  currentId: string;
  params?: URLSearchParams;
}) {
  const items = secondary(currentId, role, params);
  if (items.length === 0) return null;
  return (
    <nav
      className="section-nav persistent-secondary nav7-secondary"
      aria-label="当前模块功能"
    >
      {items.map((item) => (
        <Link
          key={item.id}
          className={
            item.active || item.id === currentId
              ? "section-link selected"
              : "section-link"
          }
          to={
            item.query === undefined
              ? `/${item.id}`
              : `/${item.id}${item.query}`
          }
          aria-current={
            item.active || item.id === currentId ? "page" : undefined
          }
        >
          {item.label}
        </Link>
      ))}
    </nav>
  );
}

export function roleLabel(role: Workbench) {
  return roleName(role);
}
