import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  Facts,
  PageHead,
  Panel,
  SectionNav,
  type ScreenDefinition,
} from "../../components/screen";
import { createRecovery, getRecovery, idempotencyKey } from "./api";
import { StateView, formatTime } from "./support";

const screen: ScreenDefinition = {
  screen_id: "L15",
  title: "依赖服务恢复",
  module: "数据接入",
  layout: "detail",
  fields: [],
  sections: [
    { id: "N01", label: "数据接入", href: "#N01" },
    { id: "R07", label: "任务审计记录", href: "#R07" },
    { id: "I11", label: "履约与差异", href: "#I11" },
    { id: "V06", label: "恢复验证记录", href: "#V06" },
  ],
  primary_action: "恢复或创建关联任务",
  role: "授权员工",
};

const DECISIONS = [
  { label: "继续验证", value: "CONTINUE" },
  { label: "验证通过，等待恢复批准", value: "APPROVED" },
  { label: "退回处理", value: "RETURNED" },
];

export function RecoveryPage({ context, api, params }: ScreenProps) {
  const runId = params.get("run");
  const [reason, setReason] = useState("");
  const [decision, setDecision] = useState("CONTINUE");
  const [checked, setChecked] = useState(false);
  const query = useQuery({
    queryKey: resourceKey(context, "data-recovery", { runId }),
    queryFn: ({ signal }) => getRecovery(api, runId, signal),
  });
  const create = useMutation({
    mutationFn: () =>
      createRecovery(
        api,
        {
          run_id: runId ?? query.data?.runs[0]?.run_id ?? "",
          decision,
          reason: reason.trim(),
          checked,
        },
        idempotencyKey("data-recovery"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      void query.refetch();
    },
  });
  if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  const view = query.data;
  const activeRun =
    view.runs.find((item) => item.run_id === runId) ?? view.runs[0];
  return (
    <>
      <PageHead title={screen.title} back={{ id: "N01", label: "数据接入" }} />
      <SectionNav items={screen.sections} currentId="L15" />
      <div className="recovery-layout">
        <section className="panel panel-pad">
          <h2>依赖服务恢复</h2>
          <p>
            依赖服务暂不可用，已保留检查点与当前输入。核对原 Run 与业务回执后再恢复或创建关联任务。
          </p>
          {activeRun ? (
            <Facts
              fields={{
                Run: activeRun.run_id,
                任务: activeRun.purpose,
                执行状态: activeRun.execution_status,
                业务状态: activeRun.business_state,
                开始时间: formatTime(activeRun.started_at),
              }}
            />
          ) : (
            <p>当前范围没有可恢复的 Run。</p>
          )}
          <form
            id="recovery-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (create.isPending || checked === false) return;
              create.mutate();
            }}
          >
            <label className="field full">
              处理依据
              <textarea
                name="reason"
                rows={3}
                required
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                placeholder="已核对当前对象、资料版本与责任岗位"
              />
            </label>
            <label className="field">
              处理决定
              <select
                name="decision"
                value={decision}
                onChange={(event) => setDecision(event.target.value)}
              >
                {DECISIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <label className="review-checks">
              <input
                type="checkbox"
                checked={checked}
                onChange={(event) => setChecked(event.target.checked)}
                required
              />
              已核对原 Run 与业务回执
            </label>
            <div className="form-actions">
              <a className="button" href="#N05">
                查看关联批次
              </a>
              <button
                type="submit"
                className="button primary"
                disabled={create.isPending || !activeRun}
              >
                恢复或创建关联任务
              </button>
            </div>
            {create.error ? (
              <p className="error-message" role="alert">
                {create.error instanceof Error
                  ? create.error.message
                  : "保存恢复验证失败"}
              </p>
            ) : null}
          </form>
        </section>
        <aside>
          <Panel title="恢复处理记录">
            {view.records.length === 0 ? (
              <p>当前没有恢复处理记录。</p>
            ) : (
              <div className="related-links">
                {view.records.map((record) => (
                  <a
                    className="related-link"
                    key={record.recovery_id}
                    href={`#L15?run=${encodeURIComponent(record.run_id)}`}
                  >
                    {record.recovery_id} · {record.decision_label}
                    <small className="caption block">
                      {record.reason} · {formatTime(record.created_at)}
                    </small>
                  </a>
                ))}
              </div>
            )}
          </Panel>
          <Panel title="处理依据">
            <p>保留原始请求、当前版本和已完成步骤，后续操作关联当前记录。</p>
            <a className="text-button" href="#R07">
              查看审计记录
            </a>
          </Panel>
        </aside>
      </div>
    </>
  );
}
