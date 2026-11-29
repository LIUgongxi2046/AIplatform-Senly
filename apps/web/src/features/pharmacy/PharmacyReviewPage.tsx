import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ReviewScreen,
  type ScreenDefinition,
} from "../../components/screen";
import { createReview, getReviewContext, idempotencyKey } from "./api";
import { StateView } from "./support";

const screen: ScreenDefinition = {
  screen_id: "P03",
  title: "药师资料复核",
  module: "药事服务",
  layout: "review",
  fields: [],
  sections: [
    { id: "P02", label: "药师资料查询", href: "#P02" },
    { id: "P01", label: "药事服务", href: "#P01" },
  ],
  primary_action: "确认复核",
  role: "药师",
};

export function PharmacyReviewPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const materialId = params.get("material");
  const query = useQuery({
    queryKey: resourceKey(context, "pharmacy-review", { materialId }),
    queryFn: ({ signal }) => getReviewContext(api, materialId!, signal),
    enabled: materialId !== null,
  });
  const submit = useMutation({
    mutationFn: (input: {
      conclusion: string;
      decision: string;
      basis: string;
      verified: boolean;
    }) =>
      createReview(
        api,
        {
          material_id: materialId!,
          conclusion: input.conclusion,
          decision: input.decision,
          basis: input.basis,
          verified: input.verified,
          transfer_position: input.conclusion === "转交专业岗位" ? "质量管理" : null,
        },
        idempotencyKey("pharmacy-review"),
        new AbortController().signal,
      ),
    onSuccess: () => navigate("/P01"),
  });
  if (materialId === null)
    return (
      <StateView pending={false} error={new Error("缺少药师资料编号")}>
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
  const fields = [
    { name: "资料名称", value: view.material.material_name },
    { name: "资料版本", value: view.material.material_version },
    { name: "适用范围", value: view.material.scope },
    { name: "来源", value: view.material.source },
    { name: "责任药师", value: view.material.pharmacist_name },
    { name: "核查结论", value: ["资料版本一致", "需补充资料", "转交专业岗位"] },
    { name: "转交岗位", value: "质量管理" },
  ];
  return (
    <ReviewScreen
      screen={screen}
      parent={{ id: "P02", label: "药师资料查询", href: "#P02" }}
      sections={screen.sections}
      currentSection="P03"
      fields={fields}
      documentSource={`${view.material.source} · 2026-11-07 09:20`}
      documentTag="已审核资料"
      documentTitle={view.material.material_name}
      onSubmit={(form) => {
        const data = new FormData(form);
        submit.mutate({
          conclusion: String(data.get("核查结论") ?? "资料版本一致"),
          decision: String(data.get("决定") ?? "确认当前记录"),
          basis: String(data.get("依据") ?? ""),
          verified: data.get("verified") === "on",
        });
      }}
    />
  );
}
