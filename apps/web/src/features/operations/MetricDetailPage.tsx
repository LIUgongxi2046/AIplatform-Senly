import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  DetailScreen,
  type FieldEntry,
  type ScreenDefinition,
} from "../../components/screen";
import { getMetric } from "./api";
import { formatNumber, formatTime, StateView, unitValue } from "./support";

export function MetricDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const metricCode = params.get("metric") ?? "net_sales";
  const queryId = params.get("query") ?? undefined;
  const storeId = params.get("store");
  const query = useQuery({
    queryKey: resourceKey(context, "metric-detail", { metricCode, queryId }),
    queryFn: ({ signal }) => getMetric(api, metricCode, queryId, signal),
  });
  if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  const detail = query.data;
  const selected = detail.values.filter(
    (item) => storeId === null || item.store_id === storeId,
  );
  if (selected.length === 0)
    return <StateView pending={false} error={null} empty>{null}</StateView>;
  const value = selected.reduce((total, item) => total + Number(item.value), 0);
  const fields: FieldEntry[] = [
    { name: "指标标识", value: detail.metric_code },
    { name: "单位", value: detail.unit },
    { name: "当前值", value: unitValue(String(value), detail.unit) },
    { name: "公式", value: detail.formula },
    { name: "维度", value: detail.dimensions.join(" / ") },
    { name: "版本", value: detail.metric_version },
    { name: "来源", value: detail.source },
    { name: "更新时间", value: formatTime(detail.data_as_of) },
    { name: "质量状态", value: detail.quality_label },
    { name: "映射版本", value: detail.mapping_version },
  ];
  if (detail.missing_reason)
    fields.push({ name: "缺失说明", value: detail.missing_reason });
  fields.push({
    name: "覆盖门店",
    value: selected.map((item) => item.store_name).join(" / "),
  });
  fields.push({
    name: "数据依据",
    value: `查询 ${detail.query_id}；净销售额合计 ${formatNumber(String(value))} ${detail.unit}`,
  });
  const title = `广东运营中心 · ${detail.name}`;
  const screen: ScreenDefinition = {
    screen_id: "E02",
    title,
    module: "经营分析",
    layout: "detail",
    fields,
    sections: [
      { id: "E02", label: "指标详情", href: "#E02" },
      { id: "E03", label: "经营问题处理", href: "#E03" },
    ],
    primary_action: "登记经营问题",
    role: "经营人员",
  };
  return (
    <DetailScreen
      screen={screen}
      parent={{ id: "E01", label: "经营分析" }}
      primaryHref={`#E03?query=${encodeURIComponent(detail.query_id)}&metric=${encodeURIComponent(detail.metric_code)}`}
      fields={fields}
      activity={[
        {
          avatar: "李",
          name: "李晓晴",
          description: `查看当前记录 · ${formatTime(detail.data_as_of)}`,
        },
        {
          avatar: "系",
          name: "系统同步",
          description: `指标服务 ${detail.source} 返回 ${detail.quality_label}`,
        },
      ]}
      related={[
        { id: "E01", label: "返回经营分析", href: "#E01" },
      ]}
      sections={screen.sections}
      currentSection="E02"
      onPrimaryAction={() =>
        navigate(
          `/E03?query=${encodeURIComponent(detail.query_id)}&metric=${encodeURIComponent(detail.metric_code)}`,
        )
      }
    />
  );
}
