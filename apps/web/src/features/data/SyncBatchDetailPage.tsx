import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  TraceScreen,
  type FieldEntry,
  type PhaseState,
  type ScreenDefinition,
} from "../../components/screen";
import { getBatch } from "./api";
import { StateView, formatTime } from "./support";

const screen: ScreenDefinition = {
  screen_id: "N05",
  title: "同步批次详情",
  module: "数据接入",
  layout: "trace",
  fields: [],
  sections: [
    { id: "N04", label: "同步批次", href: "#N04" },
    { id: "N01", label: "数据源", href: "#N01" },
    { id: "N07", label: "指标与对象", href: "#N07" },
    { id: "N12", label: "依赖总览", href: "#N12" },
    { id: "N15", label: "应用数据库", href: "#N15" },
  ],
  primary_action: "核验后继续同步",
  role: "数据人员",
};

function phaseState(state: string): PhaseState["state"] {
  if (/阻断|隔离|部分|失败/.test(state)) return "failed";
  if (/等待|补充/.test(state)) return "waiting";
  return "completed";
}

export function SyncBatchDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const batchId = params.get("batch");
  const query = useQuery({
    queryKey: resourceKey(context, "data-batch", { batchId }),
    queryFn: ({ signal }) => getBatch(api, batchId!, signal),
    enabled: batchId !== null,
  });
  if (batchId === null)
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
  const phases: PhaseState[] = view.steps.map((step, index) => ({
    id: `step-${index}`,
    label: step.label,
    state: phaseState(step.state),
    ...(index === 0 ? { at: formatTime(view.started_at) } : {}),
    description: `${step.detail} · ${step.state}`,
  }));
  const fields: FieldEntry[] = [
    { name: "批次", value: view.batch_id },
    { name: "来源", value: view.source_name },
    { name: "方式", value: view.mode },
    { name: "检查点", value: view.watermark },
    { name: "源数量", value: view.read },
    { name: "接收数量", value: view.accepted },
    { name: "隔离数量", value: view.quarantined },
    { name: "去重数量", value: view.deduplicated },
    { name: "完成时间", value: formatTime(view.finished_at) },
    { name: "异常原因", value: view.reason },
    { name: "负责人", value: view.source_owner },
  ];
  return (
    <TraceScreen
      screen={screen}
      parent={{ id: "N04", label: "同步批次" }}
      sections={screen.sections}
      currentSection="N05"
      phases={phases}
      recordHref="#N01"
      fields={fields}
      onExport={() => navigate(`/N04`)}
    />
  );
}
