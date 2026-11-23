import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ReviewScreen,
  type ScreenDefinition,
} from "../../components/screen";
import { createReview, getProfile, idempotencyKey, listMaterials } from "./api";
import { StateView } from "./support";

const screen: ScreenDefinition = {
  screen_id: "I14",
  title: "供应商资料核查",
  module: "库存供应链",
  layout: "review",
  fields: [],
  sections: [
    { id: "I13", label: "供应商资料", href: "#I13" },
    { id: "I14", label: "资料核查", href: "#I14" },
    { id: "I15", label: "采购资料提交", href: "#I15" },
  ],
  primary_action: "确认复核",
  role: "采购质量人员",
};

export function SupplierReviewPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const supplierId = params.get("supplier");
  const query = useQuery({
    queryKey: resourceKey(context, "suppliers-review", { supplierId }),
    queryFn: async ({ signal }) => {
      const profile = await getProfile(api, supplierId!, signal);
      const materials = await listMaterials(api, supplierId!, signal);
      return { profile, material: materials.items[0] ?? null };
    },
    enabled: supplierId !== null,
  });
  const submit = useMutation({
    mutationFn: (input: { decision: string; basis: string }) =>
      createReview(
        api,
        {
          material_id: query.data?.material?.material_id ?? "",
          decision: input.decision,
          basis: input.basis,
        },
        idempotencyKey("supplier-review"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      const material = query.data?.material;
      navigate(
        `/I15?supplier=${encodeURIComponent(supplierId ?? "")}&material=${encodeURIComponent(material?.material_id ?? "")}`,
      );
    },
  });
  if (supplierId === null)
    return (
      <StateView pending={false} error={new Error("缺少供应商档案编号")}>
        {null}
      </StateView>
    );
  if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  if (query.data?.material === null)
    return (
      <StateView pending={false} error={null} empty>
        {null}
      </StateView>
    );
  const material = query.data.material;
  const fields = [
    { name: "供应商", value: material.supplier_name },
    { name: "档案编号", value: material.archive_number },
    { name: "材料版本", value: material.material_version },
    { name: "资质到期", value: material.expiry },
    { name: "核查结果", value: material.check_result },
    { name: "原文位置", value: material.source_location },
    { name: "提取值", value: material.extracted_value },
    { name: "审核值", value: material.audited_value },
  ];
  return (
    <ReviewScreen
      screen={screen}
      parent={{ id: "I13", label: "供应商资料", href: "#I13" }}
      sections={screen.sections}
      currentSection="I14"
      fields={fields}
      documentSource={material.source_location}
      documentTag={material.material_version}
      documentTitle={material.supplier_name}
      onSubmit={(form) => {
        const data = new FormData(form);
        submit.mutate({
          decision: String(data.get("决定") ?? "确认当前记录"),
          basis: String(data.get("依据") ?? ""),
        });
      }}
    />
  );
}
