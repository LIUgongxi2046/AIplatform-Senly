import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { HandoffCreateInput } from "@senly/contracts/cases";
import type { IdentityMappingPage } from "@senly/contracts/identity";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  FormScreen,
  StatusPanel,
  type FieldEntry,
  type FieldValue,
  type ScreenDefinition,
} from "../../components/screen";
import { validator } from "../../lib/schema";
import { commandKey, createHandoff } from "./api";
import {
  allowed,
  commandError,
  formatTime,
  StateView,
  useWorkbench,
} from "./shared";

const screen: ScreenDefinition = {
  screen_id: "C12",
  title: "跨岗交接",
  module: "客户服务",
  layout: "form",
  fields: [],
  sections: [
    { id: "C11", label: "事项调查", href: "#C11" },
    { id: "H01", label: "业务工作台", href: "#H01" },
    { id: "A01", label: "智能体中心", href: "#A01" },
    { id: "C01", label: "服务工单", href: "#C01" },
    { id: "C10", label: "运营事项", href: "#C10" },
    { id: "C06", label: "会员触达", href: "#C06" },
    { id: "C13", label: "交接回执", href: "#C13" },
  ],
  primary_action: "提交交接",
  role: "获准业务岗位",
};

const identityMappingPage = validator<IdentityMappingPage>(
  "urn:senly:lld:identity:1.0.0",
  "IdentityMappingPage",
);

export function HandoffCreationPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const caseId = params.get("case") ?? "";
  const workbench = useWorkbench(api, context, caseId);
  const mappings = useQuery({
    queryKey: resourceKey(context, "identity-mappings", { limit: "100" }),
    queryFn: ({ signal }) =>
      api.read(
        "/api/v1/identity-mappings?limit=100",
        identityMappingPage,
        signal,
      ),
  });
  const receivers = useMemo(
    () =>
      (mappings.data?.items ?? []).map((item) => ({
        label: `${item.definition.display_name}（${item.definition.employee_id}）`,
        principal_id: item.principal_id,
      })),
    [mappings.data],
  );
  const [values, setValues] = useState<Record<string, FieldValue>>({
    接收岗位: "",
    授权范围: "订单与物流信息",
    处理期限: new Date(Date.now() + 8 * 60 * 60 * 1000)
      .toISOString()
      .slice(0, 10),
    证据: "物流节点记录",
    交接原因: "需要物流岗位核查运输状态",
  });
  const [receiver, setReceiver] = useState(receivers[0]?.label ?? "");
  const key = useMemo(() => commandKey("handoff"), [caseId]);
  const scopeRef = useMemo(() => crypto.randomUUID(), [caseId]);
  const create = useMutation({
    mutationFn: (input: HandoffCreateInput) =>
      createHandoff(api, input, key, new AbortController().signal),
  });
  const fieldValues: FieldEntry[] = [
    {
      name: "原事项",
      value: workbench.data?.case.title ?? caseId,
    },
    { name: "接收岗位", value: String(values["接收岗位"] ?? "") },
    {
      name: "接收人",
      value: [
        receiver || receivers[0]?.label || "当前范围没有可选接收人",
        ...receivers
          .map((item) => item.label)
          .filter((label) => label !== (receiver || receivers[0]?.label)),
      ],
    },
    { name: "授权范围", value: String(values["授权范围"] ?? "") },
    { name: "处理期限", value: String(values["处理期限"] ?? "") },
    { name: "证据", value: String(values["证据"] ?? "") },
    { name: "交接原因", value: String(values["交接原因"] ?? "") },
  ];
  const selectedReceiver =
    receivers.find((item) => item.label === receiver) ?? receivers[0];
  const canCreate = allowed(workbench.data, "handoff.create") && !!selectedReceiver;
  if (!caseId)
    return (
      <StatusPanel state="error">
        <p>缺少事项标识，请从运营事项进入</p>
        <Link to="/C10">返回运营事项</Link>
      </StatusPanel>
    );
  return (
    <>
      <StateView
        pending={workbench.isPending || mappings.isPending}
        error={workbench.error ?? mappings.error}
      >
        {workbench.data && !canCreate && (
          <StatusPanel state="denied">
            当前岗位没有交接创建权限，或当前范围没有可选接收人
          </StatusPanel>
        )}
        {workbench.data && canCreate && (
          <FormScreen
            screen={screen}
            parent={{ id: "C11", label: "事项调查" }}
            fields={fieldValues}
            sections={screen.sections}
            onFieldChange={(name, value) => {
              if (name === "接收人") {
                setReceiver(String(value));
                return;
              }
              setValues((current) => ({ ...current, [name]: value }));
            }}
            onSubmit={() => {
              if (!selectedReceiver) return;
              const reason = String(values["交接原因"] ?? "").trim();
              const scope = String(values["授权范围"] ?? "").trim();
              const evidence = String(values["证据"] ?? "")
                .split(/[,，\n、]/)
                .map((item) => item.trim())
                .filter((item) => item.length > 0);
              if (!reason || !scope || evidence.length === 0) return;
              const deadline = String(values["处理期限"] ?? "");
              create.mutate(
                {
                  case_id: caseId,
                  receiver_id: selectedReceiver.principal_id,
                  receiver_role: String(values["接收岗位"] ?? "").trim(),
                  scope_ref: scopeRef,
                  deadline_at: new Date(`${deadline}T18:00:00+08:00`).toISOString(),
                  reason: `授权范围：${scope}；${reason}`,
                  result_refs: evidence as [string, ...string[]],
                },
                {
                  onSuccess: (created) =>
                    navigate(
                      `/C13?handoff=${encodeURIComponent(created.handoff_id)}&case=${encodeURIComponent(caseId)}`,
                    ),
                },
              );
            }}
            onCancel={() => navigate(`/C11?case=${encodeURIComponent(caseId)}`)}
            operator={context.principal_id}
            updatedAt={formatTime(workbench.data.case.updated_at)}
            objectTitle={workbench.data.case.title}
            related={[
              { id: "C10", label: "运营事项", href: "/C10" },
              {
                id: "C11",
                label: "事项调查",
                href: `/C11?case=${encodeURIComponent(caseId)}`,
              },
            ]}
          />
        )}
      </StateView>
      {create.isPending && <StatusPanel state="waiting">正在提交交接</StatusPanel>}
      {create.isError && (
        <p role="alert" className="form-error">
          {commandError(create.error)}
        </p>
      )}
    </>
  );
}
