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
import {
  listObjectConsumers,
  listRelations,
  resolveObject,
} from "./api";
import { formatDateTime } from "./support";

export function ObjectRelationPage({ context, api, params }: ScreenProps) {
  const identifier = params.get("definition") ?? "";
  const object = useQuery({
    queryKey: resourceKey(context, "ontology-object-relation", { identifier }),
    queryFn: ({ signal }) => resolveObject(api, identifier, signal),
    enabled: identifier !== "",
  });
  const objectId = object.data?.object_id;
  const relations = useQuery({
    queryKey: resourceKey(context, "ontology-relations", { objectId }),
    queryFn: ({ signal }) => listRelations(api, signal),
    enabled: objectId !== undefined,
  });
  const consumers = useQuery({
    queryKey: resourceKey(context, "ontology-consumers", { objectId }),
    queryFn: ({ signal }) =>
      objectId === undefined
        ? Promise.resolve({ items: [], next_cursor: null })
        : listObjectConsumers(api, objectId, signal),
    enabled: objectId !== undefined,
  });
  if (object.isLoading || relations.isLoading || consumers.isLoading)
    return <StatusPanel state="loading" />;
  const failed = [object, relations, consumers].find((item) => item.isError);
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  const current = object.data;
  if (!current) {
    return (
      <section aria-label="对象关系">
        <EmptyState
          title="当前范围没有记录"
          onClear={() => undefined}
        />
        <Link className="button" to="/N07">
          返回指标与对象目录
        </Link>
      </section>
    );
  }
  const relationItems = relations.data?.items ?? [];
  const consumerItems = consumers.data?.items ?? [];
  const related = relationItems.filter(
    (item) => item.subject_id === current.object_id || item.object_id === current.object_id,
  );
  return (
    <section aria-label="对象关系">
      <div className="grid-two">
        <Panel title="来源与定义">
          <Facts
            fields={{
              对象名称: current.name,
              标识: current.identifier,
              类型: current.kind_label,
              版本: current.version,
              源映射: current.source_mapping,
              状态: current.status_label,
            }}
          />
        </Panel>
        <Panel title="同来源定义">
          {related.length === 0 ? (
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
                  {related.map((item) => (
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
      <div className="section-space">
        <Panel title="下游工具与项目">
          {consumerItems.length === 0 ? (
            <p>当前范围没有记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">消费者</th>
                    <th scope="col">类型</th>
                    <th scope="col">版本</th>
                    <th scope="col">影响</th>
                  </tr>
                </thead>
                <tbody>
                  {consumerItems.map((item) => (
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
        <Panel title="当前来源的字段变更">
          <Facts
            fields={{
              字段: current.fields_text,
              生效区间:
                current.valid_until === null
                  ? formatDateTime(current.valid_from)
                  : `${formatDateTime(current.valid_from)} 至 ${formatDateTime(current.valid_until)}`,
              权限: current.permission,
            }}
          />
        </Panel>
      </div>
      <div className="actions">
        <Link className="button" to="/N07">
          返回指标与对象目录
        </Link>
        <Link
          className="button"
          to={`/N14?definition=${encodeURIComponent(identifier)}`}
        >
          依赖影响
        </Link>
      </div>
    </section>
  );
}
