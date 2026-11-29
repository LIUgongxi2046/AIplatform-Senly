import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  Facts,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  createExit,
  createReview,
  getScene,
  idempotencyKey,
  listExits,
  listReviews,
  listScenes,
  recordExitReceipt,
  sceneHistory,
  type ExitInput,
  type ReviewDecision,
  type ReviewInput,
} from "./api";
import { SceneSelect, formatDateTime, splitRefs } from "./support";

const DECISIONS: ReviewDecision[] = [
  "CONTINUE",
  "REQUEST_CHANGES",
  "DEFER",
  "REJECT",
];

export function ReviewExitPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const scene_id = params.get("scene");
  const [exitScope, setExitScope] = useState("");
  const [openItems, setOpenItems] = useState("");
  const [receiver, setReceiver] = useState("");
  const [effectiveAt, setEffectiveAt] = useState("");
  const [exitEvidence, setExitEvidence] = useState("");
  const [exitReason, setExitReason] = useState("");
  const [handoffs, setHandoffs] = useState("");
  const [verified, setVerified] = useState(false);
  const [decision, setDecision] = useState<ReviewDecision>("CONTINUE");
  const [reviewScope, setReviewScope] = useState("");
  const [reviewEvidence, setReviewEvidence] = useState("");
  const [reviewReason, setReviewReason] = useState("");
  const [receiptTarget, setReceiptTarget] = useState<string | null>(null);
  const [stopRef, setStopRef] = useState("");
  const [openItemsRef, setOpenItemsRef] = useState("");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const scenes = useQuery({
    queryKey: resourceKey(context, "opportunity-scenes", { limit: 100 }),
    queryFn: ({ signal }) => listScenes(api, { limit: 100 }, signal),
  });
  const scene = useQuery({
    queryKey: resourceKey(context, "opportunity-scene", { scene_id }),
    queryFn: ({ signal }) => getScene(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  const exits = useQuery({
    queryKey: resourceKey(context, "opportunity-exits", { scene_id }),
    queryFn: ({ signal }) => listExits(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  const reviews = useQuery({
    queryKey: resourceKey(context, "opportunity-reviews", { scene_id }),
    queryFn: ({ signal }) => listReviews(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  const history = useQuery({
    queryKey: resourceKey(context, "opportunity-history", { scene_id }),
    queryFn: ({ signal }) => sceneHistory(api, scene_id ?? "", signal),
    enabled: scene_id !== null,
  });
  if (
    scenes.isPending ||
    (scene_id !== null &&
      (scene.isLoading ||
        exits.isLoading ||
        reviews.isLoading ||
        history.isLoading))
  )
    return <StatusPanel state="loading" />;
  const failed = [scenes, scene, exits, reviews, history].find(
    (query) => query.isError,
  );
  if (failed?.isError) return <ErrorPanel error={failed.error} />;
  if (!scenes.data) return <StatusPanel state="empty" />;
  if (scene_id === null) {
    return (
      <section aria-label="复审与退出">
        <Panel title="选择建设场景">
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th scope="col">场景</th>
                  <th scope="col">责任人</th>
                  <th scope="col">当前状态</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                {scenes.data.items.map((item) => (
                  <tr key={item.scene_id}>
                    <td>{item.title}</td>
                    <td>{item.owner_name}</td>
                    <td>
                      <Pill value={item.status_label} />
                    </td>
                    <td>
                      <Link
                        className="text-button"
                        to={`/B10?scene=${encodeURIComponent(item.scene_id)}`}
                      >
                        复审与退出
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      </section>
    );
  }
  if (!scene.data || !exits.data || !reviews.data || !history.data)
    return <StatusPanel state="loading" />;
  const current = scene.data;
  const submitExit = () => {
    setError(null);
    setSaved(null);
    const body: ExitInput = {
      scope: exitScope.trim(),
      open_items: openItems.trim(),
      receiver_id: receiver.trim(),
      effective_at:
        effectiveAt === "" ? "" : `${effectiveAt}T00:00:00Z`,
      readiness_ref: current.readiness_ref,
      value_record_ref: current.value_record_ref,
      evidence_refs: splitRefs(exitEvidence),
      reason: exitReason.trim(),
      handoff_refs: splitRefs(handoffs),
    };
    if (
      body.scope === "" ||
      body.open_items === "" ||
      body.receiver_id === "" ||
      body.effective_at === "" ||
      body.evidence_refs.length === 0 ||
      body.reason === "" ||
      body.handoff_refs.length === 0
    ) {
      setError(new Error("请填写申请范围、未完成事项、接收人、生效日期、证据与交接编号"));
      return;
    }
    if (!verified) {
      setError(new Error("请先核对当前对象、范围、材料版本与本次结论"));
      return;
    }
    setPending(true);
    void createExit(
      api,
      current.scene_id,
      body,
      current.version,
      idempotencyKey("create-exit"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.exit_id);
        void scene.refetch();
        void exits.refetch();
        void history.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  const submitReview = () => {
    setError(null);
    setSaved(null);
    const body: ReviewInput = {
      decision,
      scope: reviewScope.trim(),
      readiness_ref: current.readiness_ref,
      readiness_revision: current.readiness_revision,
      value_record_ref: current.value_record_ref,
      evidence_refs: splitRefs(reviewEvidence),
      reason: reviewReason.trim(),
    };
    if (
      body.scope === "" ||
      body.evidence_refs.length === 0 ||
      body.reason === ""
    ) {
      setError(new Error("请填写复审范围、证据编号与处理依据"));
      return;
    }
    setPending(true);
    void createReview(
      api,
      current.scene_id,
      body,
      current.version,
      idempotencyKey("create-review"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.review_id);
        void scene.refetch();
        void reviews.refetch();
        void history.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  const submitReceipt = (exit_id: string) => {
    setError(null);
    setSaved(null);
    if (stopRef.trim() === "" || openItemsRef.trim() === "") {
      setError(new Error("请提供停止新任务结果与未结事项接收结果编号"));
      return;
    }
    setPending(true);
    void recordExitReceipt(
      api,
      current.scene_id,
      exit_id,
      {
        stop_result_ref: stopRef.trim(),
        open_items_receipt_ref: openItemsRef.trim(),
      },
      idempotencyKey("exit-receipt"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.status);
        setReceiptTarget(null);
        setStopRef("");
        setOpenItemsRef("");
        void scene.refetch();
        void exits.refetch();
        void history.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  return (
    <section aria-label="复审与退出">
      <SceneSelect
        scenes={scenes.data.items}
        current={scene_id}
        onChange={(value) =>
          navigate(
            value === ""
              ? "/B10"
              : `/B10?scene=${encodeURIComponent(value)}`,
          )
        }
      />
      <div className="grid-two">
        <Panel title="原场景范围">
          <Facts
            fields={{
              业务目标: current.objective,
              批准范围: current.scope,
              当前发布版本: current.published_version,
              原就绪评分:
                current.latest_score === null
                  ? "未评分"
                  : `${current.latest_score} / 100`,
              准入状态: current.readiness_label,
              价值记录: current.value_record_ref ?? "未引用",
              预算: current.budget === null ? "未登记" : `¥${current.budget}`,
            }}
          />
        </Panel>
        <Panel title="退出申请记录">
          {exits.data.items.length === 0 ? (
            <p>当前场景尚无退出申请。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">申请</th>
                    <th scope="col">状态</th>
                    <th scope="col">生效日期</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {exits.data.items.map((item) => (
                    <tr key={item.exit_id}>
                      <td>
                        {item.receiver_name}
                        <small>{item.scope}</small>
                      </td>
                      <td>
                        <Pill value={item.status_label} />
                      </td>
                      <td>{formatDateTime(item.effective_at)}</td>
                      <td>
                        {item.status === "PendingHandoff" ? (
                          <button
                            type="button"
                            className="text-button"
                            onClick={() => setReceiptTarget(item.exit_id)}
                          >
                            记录交接回执
                          </button>
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      {receiptTarget !== null ? (
        <div className="section-space">
          <Panel title="退出交接回执">
            <div className="form-grid">
              <label className="field">
                停止新任务结果编号
                <input
                  value={stopRef}
                  onChange={(event) => setStopRef(event.target.value)}
                />
              </label>
              <label className="field">
                未结事项接收结果编号
                <input
                  value={openItemsRef}
                  onChange={(event) => setOpenItemsRef(event.target.value)}
                />
              </label>
            </div>
            <div className="form-actions">
              <button
                type="button"
                className="button primary"
                disabled={pending}
                onClick={() => submitReceipt(receiptTarget)}
              >
                确认退出完成
              </button>
              <button
                type="button"
                className="button"
                onClick={() => setReceiptTarget(null)}
              >
                返回
              </button>
            </div>
          </Panel>
        </div>
      ) : null}
      <div className="section-space grid-two">
        <Panel title="登记复审决定">
          {!current.can_manage ? (
            <StatusPanel state="waiting">
              <p>当前岗位只读，不能登记复审决定</p>
            </StatusPanel>
          ) : (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                submitReview();
              }}
            >
              <div className="form-grid">
                <label className="field">
                  复审决定
                  <select
                    value={decision}
                    onChange={(event) =>
                      setDecision(event.target.value as ReviewDecision)
                    }
                  >
                    {DECISIONS.map((item) => (
                      <option key={item}>{item}</option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  复审范围
                  <input
                    value={reviewScope}
                    onChange={(event) => setReviewScope(event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  证据编号或资料位置
                  <input
                    value={reviewEvidence}
                    onChange={(event) => setReviewEvidence(event.target.value)}
                    required
                  />
                </label>
              </div>
              <label className="field">
                处理依据与后续事项
                <textarea
                  rows={3}
                  value={reviewReason}
                  onChange={(event) => setReviewReason(event.target.value)}
                  required
                />
              </label>
              <div className="form-actions">
                <button type="submit" className="button primary" disabled={pending}>
                  保存复审决定
                </button>
              </div>
            </form>
          )}
        </Panel>
        <Panel title="登记复审与退出">
          {!current.can_manage ? (
            <StatusPanel state="waiting">
              <p>当前岗位只读，不能登记退出申请</p>
            </StatusPanel>
          ) : (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                submitExit();
              }}
            >
              <div className="form-grid">
                <label className="field">
                  申请范围
                  <input
                    value={exitScope}
                    onChange={(event) => setExitScope(event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  接收人编号
                  <input
                    value={receiver}
                    onChange={(event) => setReceiver(event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  计划生效日期
                  <input
                    type="date"
                    value={effectiveAt}
                    onChange={(event) => setEffectiveAt(event.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  证据编号或资料位置
                  <input
                    value={exitEvidence}
                    onChange={(event) => setExitEvidence(event.target.value)}
                    required
                  />
                </label>
              </div>
              <label className="field">
                未完成事项与接收人
                <textarea
                  rows={3}
                  value={openItems}
                  onChange={(event) => setOpenItems(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                未结事项交接编号
                <textarea
                  rows={2}
                  value={handoffs}
                  onChange={(event) => setHandoffs(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                处理依据与后续事项
                <textarea
                  rows={3}
                  value={exitReason}
                  onChange={(event) => setExitReason(event.target.value)}
                  required
                />
              </label>
              <label className="review-checks">
                <input
                  type="checkbox"
                  checked={verified}
                  onChange={(event) => setVerified(event.target.checked)}
                  required
                />
                已核对当前对象、范围、材料版本与本次结论
              </label>
              <div className="form-actions">
                <button type="submit" className="button primary" disabled={pending}>
                  登记退出申请
                </button>
                <Link className="button" to={`/B03?scene=${encodeURIComponent(current.scene_id)}`}>
                  返回场景
                </Link>
              </div>
            </form>
          )}
        </Panel>
      </div>
      {pending ? (
        <StatusPanel state="waiting">
          <p>正在保存</p>
        </StatusPanel>
      ) : null}
      {saved !== null ? (
        <StatusPanel state="waiting">
          <p>记录已保存：{saved}</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
      <div className="section-space">
        <Panel title="复审记录">
          {reviews.data.length === 0 ? (
            <p>当前场景尚无复审记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">决定</th>
                    <th scope="col">范围</th>
                    <th scope="col">依据</th>
                    <th scope="col">时间</th>
                  </tr>
                </thead>
                <tbody>
                  {reviews.data.map((item) => (
                    <tr key={item.review_id}>
                      <td>{item.decision_label}</td>
                      <td>{item.scope}</td>
                      <td>{item.reason}</td>
                      <td>{formatDateTime(item.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="建设处理记录">
          {history.data.items.length === 0 ? (
            <p>当前对象尚无新增处理记录。</p>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">记录 / 时间</th>
                    <th scope="col">类型</th>
                    <th scope="col">处理内容</th>
                  </tr>
                </thead>
                <tbody>
                  {history.data.items.map((item) => (
                    <tr key={`${item.kind}-${item.object_id}`}>
                      <td>
                        {item.object_id.slice(0, 8)}
                        <small>{formatDateTime(item.at)}</small>
                      </td>
                      <td>{item.kind}</td>
                      <td>{item.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
    </section>
  );
}
