import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionButton,
  ActionLink,
  FormScreen,
  type FieldEntry,
  type FieldValue,
  type ScreenDefinition,
} from "../../components/screen";
import {
  createDifference,
  idempotencyKey,
  registerReceipt,
  type DifferenceKind,
} from "./api";
import {
  DIFFERENCE_KIND_OPTIONS,
  resolveFulfillment,
  StateView,
  statusCode,
} from "./support";

const screen: ScreenDefinition = {
  screen_id: "I12",
  title: "差异与撤销申请",
  module: "库存供应链",
  layout: "form",
  fields: [],
  sections: [],
  primary_action: "保存收货核对",
  role: "供应链人员",
};

export function FulfillmentReceiptPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const value = params.get("fulfillment");
  const [fields, setFields] = useState<FieldEntry[]>([]);
  const [initialized, setInitialized] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const query = useQuery({
    queryKey: resourceKey(context, "fulfillment-receipt", { value }),
    queryFn: ({ signal }) => resolveFulfillment(api, value!, signal),
    enabled: value !== null,
  });
  const item = query.data;
  if (item && !initialized) {
    setInitialized(true);
    setFields([
      { name: `本次累计实收（${item.unit}）`, value: Number(item.received_quantity) },
      { name: "差异类型", value: DIFFERENCE_KIND_OPTIONS.map((option) => option.label) },
      { name: "差异数量", value: Number(item.ordered_quantity) - Number(item.received_quantity) },
      { name: "签收或差异依据", value: "" },
      { name: "原流程", value: "WMS 履约差异处理" },
      { name: "已核对原单据与批次", value: false },
    ]);
  }
  const next = () => {
    const search = new URLSearchParams({
      fulfillment: item?.fulfillment_number ?? "",
    });
    if (item?.case_id) search.set("case", item.case_id);
    navigate(`/I11?${search.toString()}`);
  };
  const receipt = useMutation({
    mutationFn: () => {
      if (!item) throw new Error("缺少履约单号");
      const received = Number(fieldValue(fields, "本次累计实收", item.unit));
      return registerReceipt(
        api,
        item.fulfillment_id,
        {
          received_quantity: String(received),
          reason: String(fieldValue(fields, "签收或差异依据")),
          verified: Boolean(fieldValue(fields, "已核对原单据与批次")),
          quality_state:
            kindLabel(fields) === "质量差异" ? "Failed" : null,
          quality_note: kindLabel(fields) === "质量差异" ? String(fieldValue(fields, "签收或差异依据")) : null,
          expected_version: item.version,
        },
        idempotencyKey("receipt"),
        new AbortController().signal,
      );
    },
    onSuccess: next,
    onError: (cause) =>
      setError(cause instanceof Error ? cause.message : "保存收货核对失败"),
  });
  const difference = useMutation({
    mutationFn: () => {
      if (!item) throw new Error("缺少履约单号");
      const kind = statusCode(DIFFERENCE_KIND_OPTIONS, kindLabel(fields));
      if (!kind) throw new Error("请选择差异类型");
      return createDifference(
        api,
        item.fulfillment_id,
        {
          kind: kind as DifferenceKind,
          quantity: String(Number(fieldValue(fields, "差异数量"))),
          unit: item.unit,
          reason: String(fieldValue(fields, "签收或差异依据")),
          verified: Boolean(fieldValue(fields, "已核对原单据与批次")),
          expected_version: item.version,
        },
        idempotencyKey("difference"),
        new AbortController().signal,
      );
    },
    onSuccess: next,
    onError: (cause) =>
      setError(cause instanceof Error ? cause.message : "提交差异申请失败"),
  });
  if (value === null)
    return (
      <StateView pending={false} error={new Error("缺少履约单号")}>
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
  if (!item) return <StateView pending={false} error={null} empty>{null}</StateView>;
  const change = (name: string, value: FieldValue) =>
    setFields((current) =>
      current.map((field) =>
        field.name === name
          ? {
              ...field,
              value:
                name === "差异类型"
                  ? [
                      String(value),
                      ...DIFFERENCE_KIND_OPTIONS.map((option) => option.label).filter(
                        (label) => label !== String(value),
                      ),
                    ]
                  : value,
            }
          : field,
      ),
    );
  return (
    <FormScreen
      screen={screen}
      fields={fields}
      onFieldChange={change}
      onSubmit={() => {
        setError(null);
        if (receipt.isPending || difference.isPending) return;
        receipt.mutate();
      }}
      onCancel={() => next()}
      operator={item.responsible_name}
      updatedAt={item.updated_at.slice(0, 16).replace("T", " ")}
      objectTitle={item.product_name}
      actions={
        <>
          <ActionLink
            href={`#I11?fulfillment=${encodeURIComponent(item.fulfillment_number)}${item.case_id ? `&case=${encodeURIComponent(item.case_id)}` : ""}`}
            label="返回履约详情"
          />
          <ActionButton
            label="提交差异申请"
            action="submit-difference"
            onClick={() => {
              setError(null);
              if (receipt.isPending || difference.isPending) return;
              difference.mutate();
            }}
          />
          {error ? (
            <span className="error-message" role="alert">
              {error}
            </span>
          ) : null}
        </>
      }
      related={[
        { id: "I11", label: "履约详情", href: "#I11" },
        { id: "I10", label: "履约记录", href: "#I10" },
      ]}
    />
  );
}

function fieldValue(fields: FieldEntry[], prefix: string, unit?: string): FieldValue {
  const field = fields.find((entry) =>
    unit ? entry.name.startsWith(prefix) : entry.name === prefix,
  );
  if (!field) return "";
  return field.value;
}

function kindLabel(fields: FieldEntry[]): string {
  const value = fieldValue(fields, "差异类型");
  return Array.isArray(value) ? String(value[0] ?? "") : String(value);
}
