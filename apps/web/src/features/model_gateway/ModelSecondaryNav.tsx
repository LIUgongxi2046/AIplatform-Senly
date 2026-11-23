import { Link } from "react-router";

export type ModelWorkbench = "employee" | "developer" | "governance";

const roleNames: Record<ModelWorkbench, string> = {
  employee: "业务工作台",
  developer: "开发工作台",
  governance: "管理工作台",
};

export function modelRoleLabel(role: ModelWorkbench): string {
  return roleNames[role];
}

const links = [
  { id: "M01", label: "模型服务" },
  { id: "M02", label: "模型登记" },
  { id: "M03", label: "模型验证" },
  { id: "M05", label: "版本与启用" },
  { id: "M08", label: "服务凭证" },
  { id: "M12", label: "调用授权" },
];

export function ModelSecondaryNav({
  currentId,
  role,
  params,
}: {
  currentId: string;
  role: ModelWorkbench;
  params?: URLSearchParams;
}) {
  const query = params ? params.toString() : "";
  return (
    <nav className="section-nav" aria-label={`${roleNames[role]}二级导航`}>
      {links.map((item) => (
        <Link
          key={item.id}
          className={item.id === currentId ? "active" : undefined}
          aria-current={item.id === currentId ? "page" : undefined}
          to={`/${item.id}${query ? `?${query}` : ""}`}
        >
          {item.label}
        </Link>
      ))}
    </nav>
  );
}
