import { Link } from "react-router";
import {modelTabs} from "../../app/routes";

export type ModelWorkbench = "employee" | "developer" | "governance";

const roleNames: Record<ModelWorkbench, string> = {
  employee: "业务工作台",
  developer: "开发工作台",
  governance: "管理工作台",
};

export function modelRoleLabel(role: ModelWorkbench): string {
  return roleNames[role];
}

export function ModelSecondaryNav({
  currentId,
  role,
  params,
}: {
  currentId: string;
  role: ModelWorkbench;
  params?: URLSearchParams;
}) {
  const links = modelTabs(currentId, params);
  return (
    <nav className="section-nav" aria-label={`${roleNames[role]}二级导航`}>
      {links.map((item) => (
        <Link
          key={item.id}
          className={item.id === currentId ? "active" : undefined}
          aria-current={item.id === currentId ? "page" : undefined}
          to={`/${item.id}${item.query ?? ""}`}
        >
          {item.label}
        </Link>
      ))}
    </nav>
  );
}
