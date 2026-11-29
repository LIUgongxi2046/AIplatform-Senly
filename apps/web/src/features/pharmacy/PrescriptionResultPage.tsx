import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ActionLink, Facts, PageHead, Panel } from "../../components/screen";
import {
  archivePharmacyTask,
  getReviewContext,
  idempotencyKey,
  listTasks,
  type PharmacyExtractionFields,
} from "./api";
import { StateView } from "./support";

const ARCHIVABLE_STATUSES = new Set([
  "已完成",
  "退回补件",
  "暂停处理",
  "待专业复核",
]);

export function PrescriptionResultPage({
  context,
  api,
  params,
}: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const materialId = params.get("material");
  const [archiveError, setArchiveError] = useState<string | null>(null);

  const tasksQuery = useQuery({
    queryKey: resourceKey(context, "pharmacy-p06-list", {}),
    queryFn: ({ signal }) => listTasks(api, { limit: 20 }, signal),
    enabled: materialId === null,
  });

  const detailQuery = useQuery({
    queryKey: resourceKey(context, "pharmacy-p06-detail", { materialId }),
    queryFn: ({ signal }) => getReviewContext(api, materialId!, signal),
    enabled: materialId !== null,
  });

  const archiveMutation = useMutation({
    mutationFn: (taskId: string) =>
      archivePharmacyTask(
        api,
        taskId,
        idempotencyKey("pharmacy-archive"),
        new AbortController().signal,
      ),
    onSuccess: () => {
      setArchiveError(null);
      void queryClient.invalidateQueries({
        queryKey: ["scope", context.principal_id],
      });
      void detailQuery.refetch();
    },
    onError: (error) => {
      setArchiveError(error instanceof Error ? error.message : "归档失败");
    },
  });

  if (materialId === null) {
    return (
      <>
        <PageHead
          title="复核归档与结果回读"
          back={{ id: "P01", label: "药事台账", href: "#P01" }}
          actions={
            <ActionLink href="#P04" label="处方上传提取" kind="button" />
          }
        />
        <Panel title="处方与药事复核归档档案">
          {tasksQuery.isLoading || tasksQuery.error || !tasksQuery.data ? (
            <StateView pending={tasksQuery.isLoading} error={tasksQuery.error}>
              {null}
            </StateView>
          ) : tasksQuery.data.items.length === 0 ? (
            <p className="caption">暂无药事任务记录。</p>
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
                                `/P06?material=${encodeURIComponent(item.material_id!)}&task=${encodeURIComponent(item.task_id)}`,
                              )
                            }
                          >
                            查看档案
                          </button>
                        ) : (
                          <span>—</span>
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

  if (detailQuery.isLoading) {
    return <StateView pending error={null}>{null}</StateView>;
  }
  if (detailQuery.error) {
    return (
      <StateView pending={false} error={detailQuery.error}>
        {null}
      </StateView>
    );
  }

  const view = detailQuery.data;
  if (!view) {
    return (
      <StateView pending={false} empty error={null}>
        {null}
      </StateView>
    );
  }
  const extracted = (view.material.extracted_fields ??
    null) as PharmacyExtractionFields | null;
  const gaps = Array.isArray(extracted?.gaps) ? extracted.gaps : [];
  const medications = Array.isArray(extracted?.medications)
    ? extracted.medications
    : [];
  const canArchive =
    view.review !== null && ARCHIVABLE_STATUSES.has(view.task.status);

  return (
    <>
      <PageHead
        title="复核归档与结果回读"
        back={{ id: "P01", label: "药事台账", href: "#P01" }}
        actions={
          <ActionLink href="#P04" label="上传新处方" kind="button" />
        }
      />
      <div className="grid-two">
        <Panel title="处方档案与持久化状态">
          <Facts
            fields={{
              任务编号: view.task.task_number,
              当前持久化状态: view.task.status,
              联动事项ID: view.task.case_id ?? "未联动",
              材料名称: view.material.material_name,
              文档凭证: view.material.document_ref,
              缺口与冲突状态: view.material.conflict,
              指派执业药师: view.task.pharmacist_name,
              最后更新时间: view.task.updated_at,
            }}
          />
          {archiveError && (
            <p className="caption section-space" role="alert">
              错误：{archiveError}
            </p>
          )}
          <div className="form-actions section-space">
            {canArchive && (
              <button
                type="button"
                className="button primary"
                disabled={archiveMutation.isPending}
                onClick={() => archiveMutation.mutate(view.task.task_id)}
              >
                {archiveMutation.isPending ? "归档持久化中..." : "持久化归档"}
              </button>
            )}
            <button
              type="button"
              className="button"
              onClick={() => void detailQuery.refetch()}
            >
              刷新重读服务端状态
            </button>
          </div>
        </Panel>

        <Panel title="执业药师专业复核结论">
          {view.review ? (
            <Facts
              fields={{
                复核意见ID: view.review.review_id,
                复核结论: view.review.conclusion,
                处置决定: view.review.decision,
                转交岗位: view.review.transfer_position ?? "无需转交",
                复核药师: view.review.reviewer_name,
                复核时间: view.review.reviewed_at,
                复核专业依据: view.review.basis,
              }}
            />
          ) : (
            <div>
              <p className="caption">当前任务尚未提交药师专业复核意见。</p>
              <div className="form-actions section-space">
                <ActionLink
                  href={`#P05?material=${encodeURIComponent(view.material.material_id)}&task=${encodeURIComponent(view.task.task_id)}`}
                  label="前往 P05 提交复核"
                  kind="button primary"
                />
              </div>
            </div>
          )}
        </Panel>
      </div>

      {extracted && (
        <div className="section-space">
          <Panel title="真实大模型结构化提取留痕">
            <Facts
              fields={{
                患者: extracted.patient_name ?? "未写明",
                临床诊断: extracted.diagnosis ?? "未写明",
                开方医师: extracted.prescriber ?? "未写明",
                开方日期: extracted.prescription_date ?? "未写明",
                风险等级: extracted.risk_level ?? "未评估",
                模型版本与调用ID: extracted.model_call_id
                  ? `${extracted.model_version ?? ""} / ${extracted.model_call_id}`
                  : "无",
                审方摘要: extracted.summary ?? "无",
              }}
            />
            {gaps.length > 0 && (
              <div className="section-space">
                <strong>提取缺口明细：</strong>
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
          </Panel>
        </div>
      )}
    </>
  );
}
