import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { organizationName, resourceKey } from "../../app/context";
import {
  FormScreen,
  StatusPanel,
  type FieldEntry,
  type FieldValue,
  type ScreenDefinition,
} from "../../components/screen";
import {
  acceptCase,
  assignCase,
  commandKey,
  createCase,
  recordHrStage,
  type CaseOpenInput,
} from "./api";
import { commandError, formatTime, StateView } from "./shared";

const screen: ScreenDefinition = {
  screen_id: "B21",
  title: "人事服务申请",
  module: "需求与价值",
  layout: "form",
  fields: [],
  sections: [
    { id: "A01", label: "智能体中心", href: "#A01" },
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "B22", label: "人事服务进度", href: "#B22" },
  ],
  primary_action: "提交原人事流程",
  role: "员工",
};

export function HrApplicationPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const session = useQuery({
    queryKey: resourceKey(context, "session"),
    queryFn: ({ signal }) => api.session(signal),
  });
  const [values, setValues] = useState<Record<string, FieldValue>>({
    申请类型: "在职证明",
    申请用途: "个人事务",
    适用制度: "员工服务管理办法 v2.1",
    接收方式: "电子文件",
    材料范围: "本人身份与在职信息",
  });
  const key = useMemo(() => commandKey("hr-application"), []);
  const create = useMutation({
    mutationFn: async (input: CaseOpenInput) => {
      const created = await createCase(
        api,
        input,
        key,
        new AbortController().signal,
      );
      await assignCase(
        api,
        created.case_id,
        {
          receiver_id: context.principal_id,
          receiver_role: "人事服务",
          deadline_at: input.deadline_at,
          reason: "转交人事服务岗位",
        },
        commandKey("hr-assign"),
        created.version,
        new AbortController().signal,
      );
      await acceptCase(
        api,
        created.case_id,
        { reason: "人事服务岗位接收申请", result_refs: [] },
        commandKey("hr-accept"),
        "2",
        new AbortController().signal,
      );
      await recordHrStage(
        api,
        created.case_id,
        {
          stage: "已提交原人事流程",
          owner_id: context.principal_id,
          result: "原人事流程已接收申请",
          deadline_at: input.deadline_at,
          process_ref: "HR-" + created.case_id.slice(0, 8).toUpperCase(),
          evidence_refs: [],
        },
        commandKey("hr-submit"),
        "3",
        new AbortController().signal,
      );
      return created;
    },
  });
  const applicant = session.data?.principal.display_name ?? context.principal_id;
  const requestType = String(values["申请类型"] ?? "在职证明") as
    | "在职证明"
    | "收入证明"
    | "资料更正";
  const delivery = String(values["接收方式"] ?? "电子文件") as
    | "电子文件"
    | "纸质文件";
  const fields: FieldEntry[] = [
    {
      name: "申请类型",
      value: [
        requestType,
        ...["在职证明", "收入证明", "资料更正"].filter(
          (item) => item !== requestType,
        ),
      ],
    },
    { name: "申请人", value: applicant },
    { name: "组织", value: organizationName(context) },
    { name: "申请用途", value: String(values["申请用途"] ?? "") },
    { name: "适用制度", value: String(values["适用制度"] ?? "") },
    {
      name: "接收方式",
      value: [
        delivery,
        ...["电子文件", "纸质文件"].filter((item) => item !== delivery),
      ],
    },
    { name: "材料范围", value: String(values["材料范围"] ?? "") },
  ];
  return (
    <>
      <StateView pending={session.isPending} error={session.error}>
        <FormScreen
          screen={screen}
          parent={{ id: "B01", label: "业务场景" }}
          fields={fields}
          sections={screen.sections}
          onFieldChange={(name, value) =>
            setValues((current) => ({ ...current, [name]: value }))
          }
          onSubmit={() => {
            const purpose = String(values["申请用途"] ?? "").trim();
            const policy = String(values["适用制度"] ?? "").trim();
            const scope = String(values["材料范围"] ?? "").trim();
            if (!purpose || !policy || !scope) return;
            create.mutate(
              {
                mode: "hr_service",
                title: `${requestType} · ${applicant}`,
                business_key: key,
                owner_id: context.principal_id,
                priority: "Normal",
                deadline_at: new Date(
                  Date.now() + 24 * 60 * 60 * 1000,
                ).toISOString(),
                receiver_role: "人事服务",
                source_refs: [
                  `urn:senly:cases:hr-application:${context.principal_id}`,
                ],
                source_case_ref: null,
                completion_rule_id: null,
                profile: {
                  mode: "hr_service",
                  stage: "created",
                  decision: null,
                  request_type: requestType,
                  applicant,
                  applicant_id: context.principal_id,
                  organization: context.organization_id,
                  purpose,
                  policy,
                  delivery_method: delivery,
                  material_scope: scope,
                  materials: [
                    {
                      name: scope,
                      source: "身份目录",
                      version: "v1",
                      delivery_condition: "本人申请且用途有效",
                    },
                  ],
                  process_ref: null,
                  stages: [],
                  supplement_request: null,
                  receipt_state: "Pending",
                },
                work_items: [],
              },
              {
                onSuccess: (created) =>
                  navigate(
                    `/B22?case=${encodeURIComponent(created.case_id)}`,
                  ),
              },
            );
          }}
          onCancel={() => navigate("/A01")}
          operator={applicant}
          updatedAt={formatTime(new Date().toISOString())}
          objectTitle={`${requestType} · ${applicant}`}
          related={[
            { id: "A01", label: "智能体中心", href: "/A01" },
            { id: "B22", label: "人事服务进度", href: "/B22" },
          ]}
        />
      </StateView>
      {create.isPending && (
        <StatusPanel state="waiting">正在提交原人事流程</StatusPanel>
      )}
      {create.isError && (
        <p role="alert" className="form-error">
          {commandError(create.error)}
        </p>
      )}
      <p className="caption">
        当前组织 {organizationName(context)}；申请提交后由原人事流程维护处理状态。
      </p>
    </>
  );
}
