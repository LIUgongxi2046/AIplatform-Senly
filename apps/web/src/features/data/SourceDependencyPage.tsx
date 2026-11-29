import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { getSourceDependencies } from "./api";
import { StateView, formatTime } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N06",
  title: "来源与依赖",
  module: "数据接入",
  layout: "detail",
  fields: [],
  sections: [
    { id: "N01", label: "数据接入", href: "#N01" },
    { id: "N02", label: "连接配置", href: "#N02" },
    { id: "N03", label: "质量规则", href: "#N03" },
    { id: "N06", label: "来源依赖", href: "#N06" },
  ],
  primary_action: "查看消费对象",
  role: "数据人员",
};

export function SourceDependencyPage({ context, api, params }: ScreenProps) {
  const sourceId = params.get("source");
  const query = useQuery({
    queryKey: resourceKey(context, "data-source-dependencies", { sourceId }),
    queryFn: ({ signal }) => getSourceDependencies(api, sourceId!, signal),
    enabled: sourceId !== null,
  });
  if (sourceId === null)
    return (
      <StateView pending={false} error={null} empty>
        {null}
      </StateView>
    );
  if (query.isLoading) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  if (!query.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const view = query.data;
  const fields: FieldEntry[] = [
    { name: "源数据", value: view.source.name },
    { name: "源版本", value: view.source.schema_version },
    { name: "连接方式", value: view.source.kind_label },
    { name: "更新频率", value: view.source.frequency },
    { name: "许可", value: view.source.license },
    { name: "允许范围", value: view.source.scope },
    { name: "负责人", value: view.source.owner_name },
    { name: "当前状态", value: view.source.status_label },
    { name: "最近批次", value: view.source.last_batch_id ?? "尚未同步" },
    { name: "更新时间", value: formatTime(view.source.updated_at) },
  ];
  return (
    <DetailScreen
      screen={screen}
      parent={{ id: "N01", label: "数据接入" }}
      sections={screen.sections}
      currentSection="N06"
      fields={fields}
      primaryHref="#N07"
      activity={view.consumers.map((consumer) => ({
        avatar: consumer.owner_name.slice(0, 1),
        name: consumer.name,
        description: `${consumer.kind} · ${consumer.revision} · ${consumer.impact}`,
      }))}
      related={[
        ...view.changes.map((change) => ({
          id: change.change_id,
          label: `${change.field} · ${change.change}`,
          href: "#N12",
        })),
        { id: "batches", label: "查看同步批次", href: "#N04" },
      ]}
    />
  );
}
