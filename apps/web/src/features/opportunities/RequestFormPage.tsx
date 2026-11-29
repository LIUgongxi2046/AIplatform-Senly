import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  Facts,
  FieldControl,
  Panel,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import type { FieldEntry, FieldValue } from "../../components/screen";
import { resourceKey } from "../../app/context";
import type { RequestPatchInput, ServiceRequestView } from "./api";
import {
  createRequest,
  getRequest,
  idempotencyKey,
  updateRequest,
} from "./api";
import { SYSTEMS, formatDateTime, scopeOf } from "./support";

interface FormState {
  title: string;
  system: string;
  department: string;
  scope: string;
  goal: string;
  acceptance: string;
  due_date: string;
  attachments: string;
}

const EMPTY_FORM: FormState = {
  title: "",
  system: "CRM 工单侧栏",
  department: "",
  scope: "",
  goal: "",
  acceptance: "",
  due_date: "2026-11-20",
  attachments: "",
};

function fromRequest(request: ServiceRequestView): FormState {
  return {
    title: request.title,
    system: request.system,
    department: request.department,
    scope: request.scope,
    goal: request.goal,
    acceptance: request.acceptance,
    due_date: request.due_date,
    attachments: request.attachments.join("；"),
  };
}

export function RequestFormPage({ context, api, params, workbench }: ScreenProps) {
  const navigate = useNavigate();
  const request_id = params.get("request");
  const scope = scopeOf(workbench);
  const request = useQuery({
    queryKey: resourceKey(context, "opportunity-request", { request_id }),
    queryFn: ({ signal }) =>
      getRequest(api, request_id ?? "", scope, signal),
    enabled: request_id !== null,
  });
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    if (request.data) setForm(fromRequest(request.data));
  }, [request.data]);
  const update = (name: string, value: FieldValue) => {
    const key =
      {
        "适用部门、门店与人群": "scope",
        "期望交付日期": "due_date",
        "当前问题与希望得到的结果": "goal",
        "如何验收": "acceptance",
        "材料名称或资料位置": "attachments",
      }[name] ?? name;
    setForm((current) => ({ ...current, [key]: String(value) }));
  };
  const submit = async (intent: "draft" | "submit") => {
    setError(null);
    const body = {
      title: form.title.trim(),
      system: form.system,
      scope: form.scope.trim(),
      goal: form.goal.trim(),
      acceptance: form.acceptance.trim(),
      due_date: form.due_date,
      attachments: form.attachments
        .split(/[；;\n]/)
        .map((item) => item.trim())
        .filter((item) => item.length > 0),
      intent,
    };
    if (
      body.title.length === 0 ||
      body.scope.length === 0 ||
      body.goal.length === 0 ||
      body.acceptance.length === 0 ||
      (request.data === undefined && form.department.trim().length === 0)
    ) {
      setError(
        new Error("请填写需求名称、所属部门、业务范围、目标与验收依据"),
      );
      return;
    }
    setPending(true);
    const controller = new AbortController();
    try {
      const saved = request.data
        ? await updateRequest(
            api,
            request.data.request_id,
            body satisfies RequestPatchInput,
            request.data.version,
            idempotencyKey("supplement-request"),
            controller.signal,
          )
        : await createRequest(
            api,
            {
              ...body,
              department: form.department.trim(),
              criteria: [],
            },
            idempotencyKey("create-request"),
            controller.signal,
          );
      navigate(`/B27?request=${encodeURIComponent(saved.request_id)}`);
    } catch (reason) {
      setError(reason);
    } finally {
      setPending(false);
    }
  };
  if (request_id !== null && request.isLoading)
    return <StatusPanel state="loading" />;
  if (request_id !== null && request.isError)
    return <ErrorPanel error={request.error} />;
  const current = request.data;
  if (current && current.owner_id !== context.principal_id) {
    return (
      <section aria-label="需求只读">
        <StatusPanel state="denied">
          <p>仅需求提交人可以补充材料</p>
          <Link to="/B01">返回我的需求</Link>
        </StatusPanel>
        <Panel title="当前需求">
          <Facts fields={requestFields(current)} />
        </Panel>
      </section>
    );
  }
  if (
    current &&
    !["Draft", "PendingMaterial", "Evaluating"].includes(current.status)
  ) {
    return (
      <section aria-label="需求只读">
        <StatusPanel state={current.status === "Cancelled" ? "cancelled" : "waiting"}>
          <p>
            当前状态为 {current.status_label}，不能再补充材料
          </p>
          <Link to={`/B27?request=${encodeURIComponent(current.request_id)}`}>
            查看需求进度
          </Link>
        </StatusPanel>
        <Panel title="当前需求">
          <Facts fields={requestFields(current)} />
        </Panel>
      </section>
    );
  }
  const fields: FieldEntry[] = [
    { name: "需求名称", value: form.title },
    { name: "适用部门、门店与人群", value: form.scope },
    { name: "期望交付日期", value: form.due_date },
    { name: "当前问题与希望得到的结果", value: form.goal },
    { name: "如何验收", value: form.acceptance },
    { name: "材料名称或资料位置", value: form.attachments },
  ];
  return (
    <section aria-label="提交需求">
      <div className="work7-form-grid">
        <section className="panel panel-pad">
          <form
            id="work7-request-form"
            onSubmit={(event) => {
              event.preventDefault();
              void submit("submit");
            }}
          >
            <h2 className="form-heading">
              {current ? "补充需求材料" : "提交需求"}
            </h2>
            <div className="form-grid">
              <label className="field">
                需求名称
                <input
                  name="title"
                  required
                  maxLength={200}
                  value={form.title}
                  onChange={(event) => update("title", event.target.value)}
                  placeholder="例如：补货审批前提示冻结批次"
                />
              </label>
              <label className="field">
                使用入口
                <select
                  name="system"
                  value={form.system}
                  onChange={(event) => update("system", event.target.value)}
                >
                  {SYSTEMS.map((system) => (
                    <option key={system}>{system}</option>
                  ))}
                </select>
              </label>
              <label className="field">
                所属部门
                <input
                  name="department"
                  required
                  value={form.department}
                  onChange={(event) =>
                    update("department", event.target.value)
                  }
                  placeholder="提交人当前所属部门"
                />
              </label>
              {fields
                .filter(
                  (field) =>
                    !["需求名称", "使用入口"].includes(field.name),
                )
                .map((field, index) => (
                  <FieldControl
                    key={field.name}
                    field={field}
                    index={index + 3}
                    onChange={update}
                  />
                ))}
            </div>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={pending}
              >
                {current ? "提交补充材料" : "提交需求"}
              </button>
              <button
                type="button"
                className="button"
                disabled={pending}
                onClick={() => void submit("draft")}
              >
                保存草稿
              </button>
              <Link className="button" to="/B01">
                返回我的需求
              </Link>
            </div>
            {pending ? <StatusPanel state="waiting"><p>正在提交</p></StatusPanel> : null}
            {error !== null ? <ErrorPanel error={error} /> : null}
          </form>
        </section>
        <aside>
          <Panel title="提交后会怎样">
            <ol className="work7-step-list">
              <li>
                <strong>需求评估</strong>
                <span>产品负责人核对范围、数据与可行性。</span>
              </li>
              <li>
                <strong>开发交付</strong>
                <span>处理人和计划时间会显示在需求进度里。</span>
              </li>
              <li>
                <strong>由你验收</strong>
                <span>按提交的样例确认结果，问题可退回补充。</span>
              </li>
            </ol>
          </Panel>
          {current ? (
            <Panel title="需要补充的事项">
              <p>{current.acceptance}</p>
              <p className="caption">
                最近更新 {formatDateTime(current.updated_at)}
              </p>
            </Panel>
          ) : null}
        </aside>
      </div>
    </section>
  );
}

function requestFields(request: ServiceRequestView): FieldEntry[] {
  return [
    { name: "需求编号", value: request.request_number },
    { name: "当前状态", value: request.status_label },
    { name: "提交人", value: request.owner_name },
    { name: "处理人", value: request.assignee_name ?? "待分配" },
    { name: "计划完成", value: request.due_date },
    { name: "业务入口", value: request.system },
    { name: "适用范围", value: request.scope },
    { name: "业务目标", value: request.goal },
    { name: "验收依据", value: request.acceptance },
  ];
}
