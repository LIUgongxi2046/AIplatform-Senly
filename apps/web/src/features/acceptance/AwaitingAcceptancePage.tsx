import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { Facts, Panel, StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import { acceptRequest, getRequest, idempotencyKey } from "../opportunities/api";

export function AwaitingAcceptancePage({ context, api, params }: ScreenProps) {
  const request_id = params.get("request") ?? "";
  const [note, setNote] = useState("");
  const [checks, setChecks] = useState<boolean[]>([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const request = useQuery({
    queryKey: resourceKey(context, "awaiting-acceptance", { request_id }),
    queryFn: ({ signal }) => getRequest(api, request_id, "mine", signal),
    enabled: request_id !== "",
  });
  const submit = (decision: "accept" | "return") => {
    setError(null);
    setSaved(null);
    if (note.trim() === "") {
      setError(new Error("请填写验收意见"));
      return;
    }
    const current = request.data;
    if (!current) return;
    const criteria = current.criteria.map((_, index) => checks[index] ?? false);
    if (decision === "accept" && criteria.some((item) => !item)) {
      setError(new Error("请先勾选全部验收条件"));
      return;
    }
    setPending(true);
    void acceptRequest(
      api,
      current.request_id,
      { decision, note: note.trim(), criteria },
      current.version,
      idempotencyKey("accept-request"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.status);
        void request.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  if (request.isLoading) return <StatusPanel state="loading" />;
  if (request.isError) return <ErrorPanel error={request.error} />;
  const current = request.data;
  if (!current) return <StatusPanel state="empty" />;
  const toggle = (index: number, checked: boolean) => {
    setChecks((previous) => {
      const next = [...previous];
      next[index] = checked;
      return next;
    });
  };
  return (
    <section aria-label="确认需求验收" data-workspace-v7="">
      <Panel title={current.title}>
        <Facts
          fields={{
            需求编号: current.request_number,
            业务入口: current.system,
            范围: current.scope,
            目标: current.goal,
            验收标准: current.acceptance,
            当前状态: current.status_label,
          }}
        />
      </Panel>
      <div className="section-space">
        <Panel title="验收条件">
          <div className="work7-checks">
            {current.criteria.map((criterion, index) => (
              <label key={criterion.label}>
                <input
                  type="checkbox"
                  checked={checks[index] ?? false}
                  onChange={(event) => toggle(index, event.target.checked)}
                />
                {criterion.label}
              </label>
            ))}
          </div>
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="验收意见">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit("accept");
            }}
          >
            <label className="field">
              验收意见
              <textarea
                rows={4}
                value={note}
                onChange={(event) => setNote(event.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                确认验收通过
              </button>
              <button
                type="button"
                className="button"
                disabled={pending}
                onClick={() => submit("return")}
              >
                退回继续修改
              </button>
              <Link className="button" to="/B27">
                返回提交需求
              </Link>
            </div>
          </form>
        </Panel>
      </div>
      {pending ? (
        <StatusPanel state="waiting">
          <p>正在提交验收意见</p>
        </StatusPanel>
      ) : null}
      {saved !== null ? (
        <StatusPanel state="waiting">
          <p>验收意见已提交：{saved}</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
    </section>
  );
}
