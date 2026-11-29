import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  EmptyState,
  Facts,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { getObjectImpact, resolveObject } from "./api";

export function DependencyImpactPage({ context, api, params }: ScreenProps) {
  const identifier = params.get("definition") ?? "";
  const object = useQuery({
    queryKey: resourceKey(context, "ontology-object-impact-src", { identifier }),
    queryFn: ({ signal }) => resolveObject(api, identifier, signal),
    enabled: identifier !== "",
  });
  const objectId = object.data?.object_id;
  const impact = useQuery({
    queryKey: resourceKey(context, "ontology-impact", { objectId }),
    queryFn: ({ signal }) =>
      objectId === undefined
        ? Promise.resolve(null)
        : getObjectImpact(api, objectId, signal),
    enabled: objectId !== undefined,
  });
  if (object.isLoading || impact.isLoading) return <StatusPanel state="loading" />;
  const failed = [object, impact].find((item) => item.isError);
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  const current = object.data;
  if (!current) {
    return (
      <section aria-label="依赖影响分析">
        <EmptyState title="当前范围没有记录" onClear={() => undefined} />
        <Link className="button" to="/N07">
          返回指标与对象目录
        </Link>
      </section>
    );
  }
  const data = impact.data;
  return (
    <section aria-label="依赖影响分析">
      <div className="grid-two">
        <Panel title="来源与定义">
          <Facts
            fields={{
              对象名称: current.name,
              标识: current.identifier,
              类型: current.kind_label,
              当前版本: data?.current_version ?? current.version,
              兼容性: data?.compatible === false ? "存在不兼容" : "字段向后兼容",
            }}
          />
        </Panel>
        <Panel title="影响范围">
          <Facts
            fields={{
              兼容说明: data?.compatibility_note ?? "未登记",
              开放事项: String(data?.open_work_count ?? 0),
              关系数量: String(data?.relations.length ?? 0),
              消费者数量: String(data?.consumers.length ?? 0),
            }}
          />
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="下游工具与项目">
          {!data || data.consumers.length === 0 ? (
            <p>当前范围没有记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">定义</th>
                    <th scope="col">类型</th>
                    <th scope="col">版本</th>
                    <th scope="col">影响</th>
                  </tr>
                </thead>
                <tbody>
                  {data.consumers.map((item) => (
                    <tr key={item.consumer_id}>
                      <td>{item.name}</td>
                      <td>{item.kind}</td>
                      <td>{item.revision}</td>
                      <td>{item.impact}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="同来源定义">
          {!data || data.relations.length === 0 ? (
            <p>当前范围没有记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">关系</th>
                    <th scope="col">基数</th>
                    <th scope="col">来源批次</th>
                    <th scope="col">状态</th>
                  </tr>
                </thead>
                <tbody>
                  {data.relations.map((item) => (
                    <tr key={item.relation_id}>
                      <td>{item.relation_label}</td>
                      <td>{item.cardinality}</td>
                      <td>{item.source_batch}</td>
                      <td>
                        <Pill value={item.status_label} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      <div className="actions">
        <Link className="button" to="/N07">
          返回指标与对象目录
        </Link>
        <Link
          className="button"
          to={`/N13?definition=${encodeURIComponent(identifier)}`}
        >
          查看来源依赖
        </Link>
      </div>
    </section>
  );
}
