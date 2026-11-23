import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  Facts,
  PageHead,
  Panel,
  SectionNav,
  type ScreenDefinition,
} from "../../components/screen";
import { listTables } from "./api";
import { StateView, formatTime } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N15",
  title: "应用数据库",
  module: "数据接入",
  layout: "list",
  fields: [],
  sections: [
    { id: "N01", label: "数据接入", href: "#N01" },
    { id: "N04", label: "同步批次", href: "#N04" },
    { id: "N07", label: "指标与对象", href: "#N07" },
    { id: "N12", label: "依赖总览", href: "#N12" },
    { id: "N15", label: "应用数据库", href: "#N15" },
  ],
  primary_action: "保存配置",
  role: "授权员工",
};

export function AppDatabasePage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const query = useQuery({
    queryKey: resourceKey(context, "data-tables", {}),
    queryFn: ({ signal }) => listTables(api, signal),
  });
  if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  const view = query.data;
  const first = view.items[0];
  return (
    <>
      <PageHead title={screen.title} back={{ id: "N01", label: "数据接入" }} />
      <SectionNav items={screen.sections} currentId="N15" />
      <div className="studio-config-grid">
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>门店应用数据</h2>
            <span>当前版本</span>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">数据表</th>
                  <th scope="col">已加载记录</th>
                  <th scope="col">字段数</th>
                  <th scope="col">权限范围</th>
                  <th scope="col">来源</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {view.items.map((table) => (
                  <tr key={table.table_id}>
                    <td>{table.name}</td>
                    <td>{table.record_count}</td>
                    <td>{table.field_count}</td>
                    <td>{table.scope}</td>
                    <td>{table.source_name}</td>
                    <td>
                      <a
                        className="text-button"
                        href={`#N16?table=${encodeURIComponent(table.table_id)}`}
                        onClick={() =>
                          navigate(
                            `/N16?table=${encodeURIComponent(table.table_id)}`,
                          )
                        }
                      >
                        结构与记录
                      </a>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        <aside className="studio-context">
          <Panel title="资源信息">
            <Facts
              fields={{
                工作空间: "广东运营中心",
                负责人: first?.owner_name ?? "尚未登记",
                更新: first ? formatTime(first.updated_at) : "尚未同步",
                访问: "按岗位授权",
              }}
            />
          </Panel>
        </aside>
      </div>
    </>
  );
}
