import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  Facts,
  PageHead,
  ReviewScreen,
  type ScreenDefinition,
} from "../../components/screen";
import {
  createSubmission,
  getSubmissionContext,
  idempotencyKey,
} from "./api";
import { StateView } from "./support";

const screen: ScreenDefinition = {
  screen_id: "I15",
  title: "采购资料提交",
  module: "库存供应链",
  layout: "review",
  fields: [],
  sections: [
    { id: "I14", label: "供应商资料核查", href: "#I14" },
    { id: "I15", label: "采购资料提交", href: "#I15" },
  ],
  primary_action: "提交原系统",
  role: "采购质量人员",
};

export function SupplierSubmissionPage({ context, api, params }: ScreenProps) {
  const supplierId = params.get("supplier");
  const materialId = params.get("material");
  const query = useQuery({
    queryKey: resourceKey(context, "suppliers-submission", {
      supplierId,
      materialId,
    }),
    queryFn: ({ signal }) =>
      getSubmissionContext(api, supplierId!, materialId!, signal),
    enabled: supplierId !== null && materialId !== null,
  });
  const submit = useMutation({
    mutationFn: (basis: string) =>
      createSubmission(
        api,
        {
          supplier_id: supplierId!,
          material_id: materialId!,
          scope: "确认当前提交范围",
          condition: basis,
        },
        idempotencyKey("supplier-submission"),
        new AbortController().signal,
      ),
  });
  if (supplierId === null || materialId === null)
    return (
      <StateView pending={false} error={new Error("缺少供应商或材料编号")}>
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
  const submission = submit.data ?? view.submission;
  if (submission) {
    return (
      <>
        <PageHead
          title="采购资料提交"
          back={{ id: "I14", label: "供应商资料核查", href: "#I14" }}
        />
        <div className="confirmation-card panel panel-pad">
          <span className="icon-tile">✓</span>
          <h2>{view.profile.supplier_name}</h2>
          <Facts
            fields={{
              供应商: view.profile.supplier_name,
              材料版本: view.material.material_version,
              确认人: submission.confirmant_name,
              核查结论: submission.conclusion,
              原申请: submission.original_application,
              请求编号: submission.request_number,
              当前状态: submission.status,
            }}
          />
        </div>
      </>
    );
  }
  const fields = [
    { name: "供应商", value: view.profile.supplier_name },
    { name: "材料版本", value: view.material.material_version },
    { name: "确认人", value: "张文博" },
    { name: "核查结论", value: "资料完整，有效期内" },
    { name: "原申请", value: "尚未创建" },
    { name: "请求编号", value: "尚未创建" },
    { name: "当前状态", value: "待提交" },
  ];
  return (
    <ReviewScreen
      screen={screen}
      parent={{ id: "I14", label: "供应商资料核查", href: "#I14" }}
      sections={screen.sections}
      currentSection="I15"
      fields={fields}
      documentSource={`${view.material.source_location} · 提交范围与处理条件待确认`}
      documentTag={view.material.material_version}
      documentTitle={view.profile.supplier_name}
      onSubmit={(form) => {
        const data = new FormData(form);
        const basis = String(data.get("依据") ?? "");
        submit.mutate(basis);
      }}
    />
  );
}
