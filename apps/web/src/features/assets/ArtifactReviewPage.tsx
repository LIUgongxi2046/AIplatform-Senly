import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenDefinition } from "../../components/screen";
import { Panel, ReviewScreen } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { pages } from "./page-meta";
import type { ScreenProps } from "../../app/SenlyApplication";
import { getArtifact, listDeliveries, receiveDelivery } from "./api";
import { label, shortId } from "./labels";

const page = pages.W13;
if (!page) throw new Error("页面目录缺少W13");

const screen: ScreenDefinition = {
  screen_id: "W13",
  title: page.page_name,
  module: page.module,
  layout: "review",
  fields: [],
  sections: [],
  primary_action: "确认接收当前成果",
  role: page.checked_role,
};

const sections = [
  { id: "W12", label: "成果文件", href: "#/W12" },
  { id: "W13", label: "成果复核与交付", href: "#/W13" },
];

export default function ArtifactReviewPage({ api, context, params }: ScreenProps) {
  const artifact_id = params.get("artifact") ?? "";
  const version = params.get("version");
  const client = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState<string | null>(null);
  const artifact = useQuery({
    queryKey: resourceKey(context, "artifact", { artifact_id, version }),
    queryFn: ({ signal }) => getArtifact(api, artifact_id, version, signal),
    enabled: artifact_id.length > 0,
  });
  const deliveries = useQuery({
    queryKey: resourceKey(context, "artifact-deliveries", { artifact_id }),
    queryFn: ({ signal }) => listDeliveries(api, { artifact_id }, signal),
    enabled: artifact_id.length > 0,
  });
  const pending = deliveries.data?.items.find(
    (item) => item.artifact_id === artifact_id && item.status === "Delivered",
  );
  const receive = useMutation({
    mutationFn: async () => {
      if (!pending) throw new Error("当前成果没有待接收的交付记录");
      return receiveDelivery(
        api,
        pending.delivery_id,
        {
          delivery_id: pending.delivery_id,
          revision: pending.origin_revision,
          receiver_id: context.principal_id,
          decision: "ACCEPT",
          reason: "已读取当前成果正文并确认接收",
          evidence_refs: ["SIMULATED-FR31-接收记录"],
        },
        crypto.randomUUID(),
        new AbortController().signal,
      );
    },
    onSuccess: (receipt) => {
      setError(null);
      setMessage("已接收 " + shortId(receipt.delivery_id));
      void client.invalidateQueries({
        queryKey: resourceKey(context, "artifact-deliveries", { artifact_id }),
      });
      void client.invalidateQueries({
        queryKey: resourceKey(context, "artifact", { artifact_id, version }),
      });
    },
    onError: (failure: unknown) => {
      setError(failure);
      setMessage(null);
    },
  });
  if (artifact_id.length === 0)
    return (
      <StatusPanel state="error">
        <p>缺少成果标识，请从成果文件进入</p>
      </StatusPanel>
    );
  if (artifact.isLoading || deliveries.isLoading)
    return <StatusPanel state="loading" />;
  if (artifact.isError) return <ErrorPanel error={artifact.error} />;
  if (deliveries.isError) return <ErrorPanel error={deliveries.error} />;
  const value = artifact.data;
  if (!value) return <StatusPanel state="empty" />;
  return (
    <>
      <ReviewScreen
        screen={{ ...screen, title: value.purpose }}
        parent={{ id: "W12", label: "成果文件", href: "#/W12" }}
        sections={sections}
        currentSection="W13"
        readOnly={pending === undefined}
        fields={[
          { name: "成果名称", value: value.purpose },
          { name: "版本", value: "v" + value.artifact_version },
          { name: "来源任务", value: shortId(value.source_run_id) },
          { name: "模板", value: value.template_ref === null ? "未绑定模板" : shortId(value.template_ref) },
          { name: "格式校验", value: label(value.validation_state) },
          { name: "审核状态", value: label(value.review_state) },
          { name: "交付状态", value: pending ? "待接收" : label(value.status) },
          { name: "接收人", value: context.principal_id },
        ]}
        documentTag={value.media_type}
        documentTitle={value.purpose}
        documentSource={
          "来源任务 " +
          value.source_run_id +
          " · 摘要 " +
          shortId(value.checksum) +
          " · 校验 " +
          label(value.validation_state)
        }
        onSubmit={() => receive.mutate()}
        related={[
          { id: "W12", label: "返回成果文件", href: "#/W12" },
          { id: "S06", label: "资产导入与导出", href: "#/S06" },
        ]}
      />
      {pending === undefined && (
        <StatusPanel state="waiting">
          <p>当前成果没有待接收的交付记录，复核与交付完成后才能接收。</p>
          <Link to="/W12">返回成果文件</Link>
        </StatusPanel>
      )}
      {message !== null && <StatusPanel state="waiting">{message}</StatusPanel>}
      {error !== null && <ErrorPanel error={error} />}
      <div className="section-space">
        <Panel title="交付记录">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">交付编号</th>
                  <th scope="col">交付版本</th>
                  <th scope="col">接收人</th>
                  <th scope="col">结果</th>
                </tr>
              </thead>
              <tbody>
                {(deliveries.data?.items ?? []).map((item) => (
                  <tr key={item.delivery_id}>
                    <td>{shortId(item.delivery_id)}</td>
                    <td>v{item.artifact_version}</td>
                    <td>{shortId(item.receiver_id)}</td>
                    <td>{label(item.status)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>
    </>
  );
}
