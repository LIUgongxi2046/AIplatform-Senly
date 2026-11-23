import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  Facts,
  PageHead,
  Panel,
  SectionNav,
  type ScreenDefinition,
} from "../../components/screen";
import { getLineage } from "./api";
import { StateView } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N12",
  title: "依赖关系",
  module: "数据接入",
  layout: "detail",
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

export function LineagePage({ context, api }: ScreenProps) {
  const query = useQuery({
    queryKey: resourceKey(context, "data-lineage", {}),
    queryFn: ({ signal }) => getLineage(api, signal),
  });
  if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  const view = query.data;
  const firstNode = view.nodes[0];
  return (
    <>
      <PageHead title={screen.title} back={{ id: "N01", label: "数据接入" }} />
      <SectionNav items={screen.sections} currentId="N12" />
      <div className="graph-workspace">
        <section className="panel">
          <div id="lineage-graph" aria-label="资源关系图">
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">来源节点</th>
                    <th scope="col">关系</th>
                    <th scope="col">消费节点</th>
                  </tr>
                </thead>
                <tbody>
                  {view.edges.map((edge) => {
                    const source = view.nodes.find(
                      (node) => node.node_id === edge.source,
                    );
                    const target = view.nodes.find(
                      (node) => node.node_id === edge.target,
                    );
                    return (
                      <tr key={`${edge.source}-${edge.target}`}>
                        <td>{source?.label ?? edge.source}</td>
                        <td>
                          {edge.label}
                          <small className="caption block">{edge.cardinality}</small>
                        </td>
                        <td>{target?.label ?? edge.target}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </section>
        <aside>
          <Panel title="对象信息">
            {firstNode ? (
              <Facts
                fields={{
                  名称: firstNode.label,
                  类型: firstNode.kind,
                  版本: firstNode.detail,
                  状态: firstNode.status,
                }}
              />
            ) : (
              <p>当前范围没有登记来源关系。</p>
            )}
          </Panel>
          <Panel title="影响范围">
            <Facts
              fields={{
                关系实例: view.instances.length,
                结构变更: view.changes.length,
                变更策略: "发布前完成依赖核查",
              }}
            />
          </Panel>
        </aside>
      </div>
    </>
  );
}
