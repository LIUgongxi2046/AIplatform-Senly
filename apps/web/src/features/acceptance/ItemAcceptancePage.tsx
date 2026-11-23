import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  EmptyState,
  Metrics,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  getAcceptance,
  idempotencyKey,
  listItems,
  recordItems,
  type Independence,
  type ItemState,
} from "./api";
import { ITEM_STATE_LABELS, splitRefs } from "./support";

const STATES: ItemState[] = [
  "Passed",
  "Failed",
  "NOT_RUN",
  "PendingReview",
  "Blocked",
  "NOT_APPLICABLE",
];

export function ItemAcceptancePage({ context, api, params }: ScreenProps) {
  const acceptance_id = params.get("acceptance") ?? "";
  const [assertion, setAssertion] = useState("");
  const [state, setState] = useState<ItemState>("Passed");
  const [actualResult, setActualResult] = useState("");
  const [evidence, setEvidence] = useState("");
  const [notes, setNotes] = useState("");
  const [independence, setIndependence] = useState<Independence>("Independent");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const acceptance = useQuery({
    queryKey: resourceKey(context, "acceptance-item-view", { acceptance_id }),
    queryFn: ({ signal }) => getAcceptance(api, acceptance_id, signal),
    enabled: acceptance_id !== "",
  });
  const items = useQuery({
    queryKey: resourceKey(context, "acceptance-items-view", { acceptance_id }),
    queryFn: ({ signal }) => listItems(api, acceptance_id, signal),
    enabled: acceptance_id !== "",
  });
  const submit = () => {
    setError(null);
    setSaved(null);
    if (assertion.trim() === "") {
      setError(new Error("请填写断言"));
      return;
    }
    setPending(true);
    void recordItems(
      api,
      acceptance_id,
      {
        items: [
          {
            assertion: assertion.trim(),
            requested_result: state,
            actual_result_ref:
              actualResult.trim() === "" ? null : actualResult.trim(),
            evidence_refs: splitRefs(evidence),
            notes: notes.trim() === "" ? null : notes.trim(),
            independence,
          },
        ],
      },
      idempotencyKey("record-item"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(String(view.items.length));
        setAssertion("");
        setActualResult("");
        setEvidence("");
        setNotes("");
        void items.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  if (acceptance.isPending || items.isPending) return <StatusPanel state="loading" />;
  const failed = [acceptance, items].find((item) => item.isError);
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  if (!acceptance.data || !items.data) return <StatusPanel state="loading" />;
  const current = acceptance.data;
  const list = items.data.items;
  const passed = list.filter((item) => item.requested_result === "Passed").length;
  const notRun = list.filter((item) => item.requested_result === "NOT_RUN").length;
  const recorded = list.filter(
    (item) => item.requested_result !== "NOT_RUN",
  ).length;
  return (
    <section aria-label="逐项验收">
      <Metrics
        items={[
          { label: "原始断言", value: String(list.length), icon: "list" },
          { label: "原结果通过", value: String(passed), icon: "shield-check" },
          { label: "原结果待执行", value: String(notRun), icon: "clock" },
          { label: "核查记录", value: String(recorded), icon: "file-text" },
        ]}
      />
      <div className="section-space grid-two">
        <Panel title="逐条核查记录">
          {list.length === 0 ? (
            <EmptyState title="当前范围没有记录" onClear={() => setError(null)} />
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">断言</th>
                    <th scope="col">原结果</th>
                    <th scope="col">证据</th>
                    <th scope="col">核查</th>
                  </tr>
                </thead>
                <tbody>
                  {list.map((item) => (
                    <tr key={item.item_id}>
                      <td>{item.assertion}</td>
                      <td>
                        <Pill value={item.requested_result_label} />
                      </td>
                      <td>{item.evidence_refs.join("、") || "未登记"}</td>
                      <td>{item.notes ?? ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
        <Panel title="追加核查意见">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <label className="field">
              断言
              <textarea
                rows={3}
                value={assertion}
                onChange={(event) => setAssertion(event.target.value)}
                required
              />
            </label>
            <div className="form-grid">
              <label className="field">
                核查结果
                <select
                  value={state}
                  onChange={(event) => setState(event.target.value as ItemState)}
                >
                  {STATES.map((item) => (
                    <option key={item} value={item}>
                      {ITEM_STATE_LABELS[item]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                独立性
                <select
                  value={independence}
                  onChange={(event) =>
                    setIndependence(event.target.value as Independence)
                  }
                >
                  <option value="Independent">独立执行</option>
                  <option value="Assisted">协助执行</option>
                  <option value="SharedAccount">共享账号</option>
                  <option value="Unknown">未知</option>
                  <option value="NOT_RUN">未执行</option>
                </select>
              </label>
            </div>
            <label className="field">
              实际结果或证据编号
              <input
                value={actualResult}
                onChange={(event) => setActualResult(event.target.value)}
              />
            </label>
            <label className="field">
              证据编号或资料位置
              <input
                value={evidence}
                onChange={(event) => setEvidence(event.target.value)}
              />
            </label>
            <label className="field">
              核查备注
              <textarea
                rows={2}
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                追加核查记录
              </button>
              <Link
                className="button"
                to={`/B13?scene=${encodeURIComponent(current.scene_id)}&acceptance=${encodeURIComponent(current.acceptance_id)}`}
              >
                返回验收记录
              </Link>
            </div>
          </form>
        </Panel>
      </div>
      {pending ? (
        <StatusPanel state="waiting">
          <p>正在保存核查记录</p>
        </StatusPanel>
      ) : null}
      {saved !== null ? (
        <StatusPanel state="waiting">
          <p>核查记录已保存：{saved} 条</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
    </section>
  );
}
