import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ActionLink, Facts, PageHead, Panel } from "../../components/screen";
import {
  archivePharmacyTask,
  createReview,
  getReviewContext,
  idempotencyKey,
  listTasks,
  type PharmacyExtractionFields,
} from "./api";
import { StateView } from "./support";

const CONCLUSION_OPTIONS = ["资料版本一致", "需补充资料", "转交专业岗位"];
const DECISION_OPTIONS = ["确认当前记录", "退回补充材料", "暂缓处理"];

export function PrescriptionReviewPage({
  context,
  api,
  params,
}: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const materialId = params.get("material");

  const tasksQuery = useQuery({
    queryKey: resourceKey(context, "pharmacy-p05-list", {}),
    queryFn: ({ signal }) => listTasks(api, { limit: 20 }, signal),
    enabled: materialId === null,
  });

  const reviewQuery = useQuery({
    queryKey: resourceKey(context, "pharmacy-p05-context", { materialId }),
    queryFn: ({ signal }) => getReviewContext(api, materialId!, signal),
    enabled: materialId !== null,
  });

  const [conclusion, setConclusion] = useState("需补充资料");
  const [decision, setDecision] = useState("退回补充材料");
  const [transferPosition, setTransferPosition] = useState("临床药学主任岗");
  const [basis, setBasis] = useState("");
  const [verified, setVerified] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const hasConflict =
    reviewQuery.data !== undefined &&
    reviewQuery.data.material.conflict !== "未发现版本冲突";

  useEffect(() => {
    if (!reviewQuery.data) return;
    if (reviewQuery.data.material.conflict !== "未发现版本冲突") {
      setConclusion("需补充资料");
      setDecision("退回补充材料");
    } else {
      setConclusion("资料版本一致");
      setDecision("确认当前记录");
    }
  }, [reviewQuery.data?.material.material_id, reviewQuery.data?.material.conflict]);

  const submitReview = useMutation({
    mutationFn: () => {
      if (!materialId) {
        throw new Error("缺少药事材料编号");
      }
      return createReview(
        api,
        {
          material_id: materialId,
          conclusion,
          decision,
          basis: basis.trim(),
          verified,
          transfer_position:
            conclusion === "转交专业岗位" ? transferPosition.trim() : null,
        },
        idempotencyKey("pharmacy-review"),
        new AbortController().signal,
      );
    },
    onSuccess: () => {
      setSubmitError(null);
      void queryClient.invalidateQueries({
        queryKey: ["scope", context.principal_id],
      });
      void reviewQuery.refetch();
    },
    onError: (error) => {
      setSubmitError(error instanceof Error ? error.message : "提交药师复核意见失败");
    },
  });

  const archiveMutation = useMutation({
    mutationFn: (taskId: string) =>
      archivePharmacyTask(
        api,
        taskId,
        idempotencyKey("pharmacy-archive"),
        new AbortController().signal,
      ),
    onSuccess: (task) => {
      setSubmitError(null);
      void queryClient.invalidateQueries({
        queryKey: ["scope", context.principal_id],
      });
      navigate(
        `/P06?material=${encodeURIComponent(task.material_id ?? materialId ?? "")}&task=${encodeURIComponent(task.task_id)}`,
      );
    },
    onError: (error) => {
      setSubmitError(error instanceof Error ? error.message : "归档失败");
    },
  });

  if (materialId === null) {
    return (
      <>
        <PageHead
          title="药师专业复核"
          back={{ id: "P01", label: "药事台账", href: "#P01" }}
          actions={
            <ActionLink href="#P04" label="处方上传提取" kind="button" />
          }
        />
        <Panel title="请选择待复核的处方或药事材料任务">
          {tasksQuery.isLoading || tasksQuery.error || !tasksQuery.data ? (
            <StateView pending={tasksQuery.isLoading} error={tasksQuery.error}>
              {null}
            </StateView>
          ) : tasksQuery.data.items.length === 0 ? (
            <p className="caption">暂无药事任务，请先在 P04 上传处方材料。</p>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>业务编号</th>
                    <th>主题</th>
                    <th>责任药师</th>
                    <th>状态</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {tasksQuery.data.items.map((item) => (
                    <tr key={item.task_id}>
                      <td>{item.task_number}</td>
                      <td>{item.subject}</td>
                      <td>{item.pharmacist_name}</td>
                      <td>{item.status}</td>
                      <td>
                        {item.material_id ? (
                          <button
                            type="button"
                            className="button primary"
                            onClick={() =>
                              navigate(
                                `/P05?material=${encodeURIComponent(item.material_id!)}&task=${encodeURIComponent(item.task_id)}`,
                              )
                            }
                          >
                            打开复核
                          </button>
                        ) : (
                          <span>无材料</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </>
    );
  }

  if (reviewQuery.isLoading) {
    return <StateView pending error={null}>{null}</StateView>;
  }
  if (reviewQuery.error) {
    return (
      <StateView pending={false} error={reviewQuery.error}>
        {null}
      </StateView>
    );
  }

  const view = reviewQuery.data;
  if (!view) {
    return (
      <StateView pending={false} empty error={null}>
        {null}
      </StateView>
    );
  }
  const extracted = (view.material.extracted_fields ??
    null) as PharmacyExtractionFields | null;
  const medications = Array.isArray(extracted?.medications)
    ? extracted.medications
    : [];
  const gaps = Array.isArray(extracted?.gaps) ? extracted.gaps : [];

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitError(null);
    if (!basis.trim()) {
      setSubmitError("请填写执业药师专业复核依据");
      return;
    }
    if (!verified) {
      setSubmitError("请先勾选确认核对当前处方原件与提取内容");
      return;
    }
    submitReview.mutate();
  };

  return (
    <>
      <PageHead
        title="药师专业复核"
        back={{ id: "P01", label: "药事台账", href: "#P01" }}
        actions={
          <ActionLink
            href={`#P06?material=${encodeURIComponent(view.material.material_id)}&task=${encodeURIComponent(view.task.task_id)}`}
            label="查看归档结果"
            kind="button"
          />
        }
      />

      <div className="review-layout">
        <div>
          <article className="document-paper">
            <span className="document-tag">{view.material.kind}</span>
            <h3>{view.material.material_name}</h3>
            <div className="document-source">
              {view.task.task_number} · {view.material.document_ref} · 状态：
              {view.task.status}
            </div>
            <div className="section-space">
              <Facts
                fields={{
                  指派执业药师: view.task.pharmacist_name,
                  联动事项ID: view.task.case_id ?? "未联动",
                  适用范围与文件: view.material.scope,
                  版本状态: view.material.version_status,
                  缺口与冲突提示: view.material.conflict,
                  患者: extracted?.patient_name ?? "未写明",
                  临床诊断: extracted?.diagnosis ?? "未写明",
                  开方医师: extracted?.prescriber ?? "未写明",
                  开方日期: extracted?.prescription_date ?? "未写明",
                  风险评估等级: extracted?.risk_level ?? "未评估",
                  真实模型调用ID: extracted?.model_call_id
                    ? `${extracted.model_version ?? ""} (${extracted.model_call_id})`
                    : "手工录入",
                }}
              />
            </div>
            {extracted?.summary && (
              <p className="section-space">
                <strong>AI 结构化提取摘要：</strong>
                {extracted.summary}
              </p>
            )}
            {gaps.length > 0 && (
              <div className="section-space">
                <strong>AI 识别缺口与风险提示：</strong>
                <ul>
                  {gaps.map((gap, index) => (
                    <li key={`${index}-${gap}`}>{gap}</li>
                  ))}
                </ul>
              </div>
            )}
            {medications.length > 0 && (
              <div className="table-wrap section-space">
                <table className="table">
                  <thead>
                    <tr>
                      <th>药品名称</th>
                      <th>剂量/规格</th>
                      <th>频次</th>
                      <th>疗程</th>
                    </tr>
                  </thead>
                  <tbody>
                    {medications.map((med, idx) => (
                      <tr key={`${idx}-${med.name}`}>
                        <td>{med.name}</td>
                        <td>{med.dosage}</td>
                        <td>{med.frequency}</td>
                        <td>{med.duration}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </article>
        </div>

        <div className="panel panel-pad">
          {view.review ? (
            <div>
              <h3>已提交执业药师复核意见</h3>
              <Facts
                fields={{
                  复核编号: view.review.review_id,
                  复核结论: view.review.conclusion,
                  处置决定: view.review.decision,
                  复核人: view.review.reviewer_name,
                  复核时间: view.review.reviewed_at,
                  专业依据: view.review.basis,
                  当前任务状态: view.task.status,
                }}
              />
              {submitError && (
                <p className="caption section-space" role="alert">
                  错误：{submitError}
                </p>
              )}
              <div className="form-actions section-space">
                {view.task.status !== "已归档" && (
                  <button
                    type="button"
                    className="button primary"
                    disabled={archiveMutation.isPending}
                    onClick={() => archiveMutation.mutate(view.task.task_id)}
                  >
                    {archiveMutation.isPending
                      ? "归档中..."
                      : "确认持久化归档"}
                  </button>
                )}
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    navigate(
                      `/P06?material=${encodeURIComponent(view.material.material_id)}&task=${encodeURIComponent(view.task.task_id)}`,
                    )
                  }
                >
                  前往 P06 查看归档记录
                </button>
              </div>
            </div>
          ) : (
            <form id="pharmacy-prescription-review-form" onSubmit={handleSubmit}>
              <h3>提交执业药师复核决定</h3>
              {hasConflict && (
                <p className="caption section-space" role="note">
                  提示：当前材料存在缺口或冲突（{view.material.conflict}
                  ），按规则不可确认“资料版本一致”，请选用“需补充资料”或“转交专业岗位”。
                </p>
              )}
              <div className="form-grid review-editable section-space">
                <label className="field">
                  <span>复核结论</span>
                  <select
                    value={conclusion}
                    onChange={(event) => setConclusion(event.target.value)}
                  >
                    {CONCLUSION_OPTIONS.map((item) => (
                      <option
                        key={item}
                        value={item}
                        disabled={hasConflict && item === "资料版本一致"}
                      >
                        {item}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  <span>处置决定</span>
                  <select
                    value={decision}
                    onChange={(event) => setDecision(event.target.value)}
                  >
                    {DECISION_OPTIONS.map((item) => (
                      <option key={item} value={item}>
                        {item}
                      </option>
                    ))}
                  </select>
                </label>
                {conclusion === "转交专业岗位" && (
                  <label className="field full">
                    <span>接收专业岗位</span>
                    <input
                      type="text"
                      value={transferPosition}
                      onChange={(event) =>
                        setTransferPosition(event.target.value)
                      }
                      required
                    />
                  </label>
                )}
                <label className="field full">
                  <span>执业药师专业复核依据与处理意见</span>
                  <textarea
                    rows={4}
                    value={basis}
                    onChange={(event) => setBasis(event.target.value)}
                    placeholder="请结合处方原件与大模型提取的缺口提示填写专业药学复核意见"
                    required
                  />
                </label>
              </div>
              <div className="review-checks section-space">
                <label>
                  <input
                    type="checkbox"
                    checked={verified}
                    onChange={(event) => setVerified(event.target.checked)}
                  />{" "}
                  确认已核对处方原件、模型提取字段与授权岗位（仅执业药师账号 senly.governance 可提交）
                </label>
              </div>
              {submitError && (
                <p className="caption section-space" role="alert">
                  错误：{submitError}
                </p>
              )}
              <div className="form-actions section-space">
                <button
                  type="submit"
                  className="button primary"
                  disabled={submitReview.isPending}
                >
                  {submitReview.isPending ? "提交中..." : "提交药师复核意见"}
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </>
  );
}
