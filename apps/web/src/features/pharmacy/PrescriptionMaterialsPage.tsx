import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ActionLink, Facts, PageHead, Panel } from "../../components/screen";
import {
  idempotencyKey,
  intakePharmacyMaterial,
  listTasks,
  type IntakeResult,
  type PharmacyExtractionFields,
  uploadContentFile,
} from "./api";
import { StateView } from "./support";

export function PrescriptionMaterialsPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [subject, setSubject] = useState("门诊处方合规与完整性复核");
  const [materialKind, setMaterialKind] = useState<
    "处方材料完整性记录" | "商品说明书审核资料"
  >("处方材料完整性记录");
  const [notes, setNotes] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [stageText, setStageText] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [result, setResult] = useState<IntakeResult | null>(null);

  const recentTasks = useQuery({
    queryKey: resourceKey(context, "pharmacy-p04-tasks", {}),
    queryFn: ({ signal }) => listTasks(api, { limit: 12 }, signal),
  });

  const submit = useMutation({
    mutationFn: async () => {
      if (!selectedFile) {
        throw new Error("请先选择处方或药事材料文件（支持 .txt / .md / .pdf）");
      }
      const trimmedSubject = subject.trim();
      if (!trimmedSubject) {
        throw new Error("请填写处方/药事材料主题");
      }
      const controller = new AbortController();
      const purpose = context.purpose ?? "企业内部研发与测试";
      setStageText("1/3 正在上传处方文件至受控对象存储并完成安全校验...");
      const uploaded = await uploadContentFile(
        api,
        selectedFile,
        purpose,
        controller.signal,
      );
      setStageText(
        "2/3 正在调用真实大模型（CP01）提取处方结构化字段与缺口并生成药师复核任务...",
      );
      const intake = await intakePharmacyMaterial(
        api,
        {
          subject: trimmedSubject,
          material_kind: materialKind,
          document_id: uploaded.document_id,
          filename: uploaded.filename,
          notes: notes.trim() || null,
        },
        idempotencyKey("pharmacy-intake"),
        controller.signal,
      );
      return intake;
    },
    onSuccess: (data) => {
      setFormError(null);
      setStageText("3/3 已完成模型结构化提取并生成药师复核任务");
      setResult(data);
      void queryClient.invalidateQueries({
        queryKey: ["scope", context.principal_id],
      });
    },
    onError: (error) => {
      setStageText(null);
      setFormError(error instanceof Error ? error.message : "处方上传或提取失败");
    },
  });

  const onSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    submit.mutate();
  };

  const extracted = (result?.material.extracted_fields ??
    null) as PharmacyExtractionFields | null;
  const medications = Array.isArray(extracted?.medications)
    ? extracted.medications
    : [];
  const gaps = Array.isArray(extracted?.gaps) ? extracted.gaps : [];

  return (
    <>
      <PageHead
        title="处方上传与模型提取"
        back={{ id: "P01", label: "药事台账", href: "#P01" }}
        actions={
          <ActionLink href="#P05" label="进入药师复核" kind="button" />
        }
      />
      <div className="panel panel-pad">
        <form id="pharmacy-intake-form" onSubmit={onSubmit}>
          <div className="form-grid">
            <label className="field">
              <span>处方 / 药事资料主题</span>
              <input
                type="text"
                value={subject}
                onChange={(event) => setSubject(event.target.value)}
                placeholder="例如：张三门诊抗菌药物处方复核"
                required
              />
            </label>
            <label className="field">
              <span>材料分类</span>
              <select
                value={materialKind}
                onChange={(event) =>
                  setMaterialKind(
                    event.target.value as
                      | "处方材料完整性记录"
                      | "商品说明书审核资料",
                  )
                }
              >
                <option value="处方材料完整性记录">处方材料完整性记录</option>
                <option value="商品说明书审核资料">商品说明书审核资料</option>
              </select>
            </label>
            <label className="field full">
              <span>上传处方/药事材料文件（支持 .txt / .md / .pdf）</span>
              <input
                type="file"
                accept=".txt,.md,.pdf,text/plain,text/markdown,application/pdf"
                onChange={(event) => {
                  const file = event.target.files?.[0] ?? null;
                  setSelectedFile(file);
                }}
              />
            </label>
            <label className="field full">
              <span>补充说明（可选）</span>
              <textarea
                rows={3}
                value={notes}
                onChange={(event) => setNotes(event.target.value)}
                placeholder="例如：门店初审发现可能缺少过敏史或儿科剂量核对"
              />
            </label>
          </div>
          <div className="form-actions">
            <button
              type="submit"
              className="button primary"
              disabled={submit.isPending}
            >
              {submit.isPending ? "上传与模型提取中..." : "上传并启动模型提取"}
            </button>
          </div>
        </form>
        {stageText && (
          <p className="caption section-space" role="status">
            {stageText}
          </p>
        )}
        {formError && (
          <p className="caption section-space" role="alert">
            错误：{formError}
          </p>
        )}
      </div>

      {result && (
        <div className="grid-two section-space">
          <Panel title="生成药师复核任务与模型提取摘要">
            <Facts
              fields={{
                任务编号: result.task.task_number,
                任务状态: result.task.status,
                指派执业药师: result.task.pharmacist_name,
                联动事项ID: result.task.case_id ?? "未联动",
                文档凭证: result.material.document_ref,
                缺口核查结果: result.material.conflict,
                患者: extracted?.patient_name ?? "未写明",
                临床诊断: extracted?.diagnosis ?? "未写明",
                开方医师: extracted?.prescriber ?? "未写明",
                开方日期: extracted?.prescription_date ?? "未写明",
                风险等级: extracted?.risk_level ?? "未知",
                模型调用凭证: extracted?.model_call_id
                  ? `${extracted.model_version ?? ""} (${extracted.model_call_id})`
                  : "无",
                Token消耗:
                  extracted?.total_tokens != null
                    ? String(extracted.total_tokens)
                    : "未知",
              }}
            />
            {extracted?.summary && (
              <p className="section-space">
                <strong>审方摘要：</strong>
                {extracted.summary}
              </p>
            )}
            <div className="form-actions section-space">
              <button
                type="button"
                className="button primary"
                onClick={() =>
                  navigate(
                    `/P05?material=${encodeURIComponent(result.material.material_id)}&task=${encodeURIComponent(result.task.task_id)}`,
                  )
                }
              >
                前往 P05 药师专业复核
              </button>
            </div>
          </Panel>

          <Panel title="结构化用药明细与缺口识别">
            <h4>识别缺口与风险提示（{gaps.length} 项）</h4>
            {gaps.length === 0 ? (
              <p className="caption">未识别到缺失字段或明显用药风险</p>
            ) : (
              <ul>
                {gaps.map((item, idx) => (
                  <li key={`${idx}-${item}`}>{item}</li>
                ))}
              </ul>
            )}
            <h4 className="section-space">药品清单（{medications.length} 项）</h4>
            {medications.length === 0 ? (
              <p className="caption">未提取到具体药品条目</p>
            ) : (
              <div className="table-wrap">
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

      <div className="section-space">
        <Panel title="近期药事与处方复核任务">
          {recentTasks.isPending || recentTasks.error ? (
            <StateView
              pending={recentTasks.isPending}
              error={recentTasks.error}
            >
              {null}
            </StateView>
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
                  {recentTasks.data.items.map((item) => (
                    <tr key={item.task_id}>
                      <td>{item.task_number}</td>
                      <td>{item.subject}</td>
                      <td>{item.pharmacist_name}</td>
                      <td>{item.status}</td>
                      <td>
                        {item.material_id ? (
                          <ActionLink
                            href={
                              item.status === "已归档" ||
                              item.status === "已完成" ||
                              item.status === "退回补件"
                                ? `#P06?material=${encodeURIComponent(item.material_id)}&task=${encodeURIComponent(item.task_id)}`
                                : `#P05?material=${encodeURIComponent(item.material_id)}&task=${encodeURIComponent(item.task_id)}`
                            }
                            label={
                              item.status === "已归档"
                                ? "查看归档"
                                : item.status === "已完成" ||
                                    item.status === "退回补件"
                                  ? "归档确认"
                                  : "进入复核"
                            }
                            kind="button"
                          />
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
      </div>
    </>
  );
}
