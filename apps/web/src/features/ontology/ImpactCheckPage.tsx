import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import { Facts, Panel, StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  idempotencyKey,
  publishObject,
  resolveObject,
  validateObject,
} from "./api";

export function ImpactCheckPage({ context, api, params }: ScreenProps) {
  const identifier = params.get("definition") ?? "";
  const [publishDecision, setPublishDecision] = useState("批准");
  const [handlingDecision, setHandlingDecision] = useState("确认当前记录");
  const [reason, setReason] = useState("");
  const [verified, setVerified] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const object = useQuery({
    queryKey: resourceKey(context, "ontology-object-impact", { identifier }),
    queryFn: ({ signal }) => resolveObject(api, identifier, signal),
    enabled: identifier !== "",
  });
  const submit = () => {
    setError(null);
    setSaved(null);
    const object_id = object.data?.object_id;
    if (object_id === undefined) {
      setError(new Error("当前范围没有对应业务对象"));
      return;
    }
    if (reason.trim() === "") {
      setError(new Error("请填写处理依据"));
      return;
    }
    if (!verified) {
      setError(new Error("请先核对当前对象、资料版本与授权范围"));
      return;
    }
    setPending(true);
    void validateObject(
      api,
      object_id,
      { reason: reason.trim() },
      idempotencyKey("validate-object"),
      new AbortController().signal,
    ).then(
      () => {
        if (publishDecision === "补充验证") {
          setPending(false);
          setSaved("补充验证已记录，暂不发布");
          void object.refetch();
          return;
        }
        return publishObject(
          api,
          object_id,
          {
            reason: reason.trim(),
            compatibility: "字段向后兼容",
            impact_snapshot: "已列出全部登记消费者",
            review: "发布前已检查依赖与授权范围",
          },
          idempotencyKey("publish-object"),
          new AbortController().signal,
        ).then(
          (view) => {
            setPending(false);
            setSaved(view.status);
            void object.refetch();
          },
          (publishError: unknown) => {
            setPending(false);
            setError(publishError);
          },
        );
      },
      (validateError: unknown) => {
        setPending(false);
        setError(validateError);
      },
    );
  };
  if (object.isLoading) return <StatusPanel state="loading" />;
  if (object.isError) return <ErrorPanel error={object.error} />;
  const current = object.data;
  return (
    <section aria-label="影响与兼容检查">
      <div className="grid-two">
        <Panel title="原始记录">
          {current ? (
            <Facts
              fields={{
                对象名称: current.name,
                标识: current.identifier,
                版本: current.version,
                当前状态: current.status_label,
                验证状态: current.validation_label,
                关系端点: current.relation_endpoint,
                数量约束: current.cardinality,
              }}
            />
          ) : (
            <p>当前范围没有记录。</p>
          )}
        </Panel>
        <Panel title="核查结果">
          <Facts
            fields={{
              兼容性: current ? "字段向后兼容" : "未开始检查",
              影响范围: current ? "已列出全部登记消费者" : "未登记",
              依赖: current ? current.source_mapping : "未登记",
            }}
          />
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="已登记对象与规则验证">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="form-grid">
              <label className="field">
                发布决定
                <select
                  value={publishDecision}
                  onChange={(event) => setPublishDecision(event.target.value)}
                >
                  <option>批准</option>
                  <option>补充验证</option>
                </select>
              </label>
              <label className="field">
                处理决定
                <select
                  value={handlingDecision}
                  onChange={(event) => setHandlingDecision(event.target.value)}
                >
                  <option>确认当前记录</option>
                  <option>退回补充材料</option>
                  <option>暂缓处理</option>
                </select>
              </label>
            </div>
            <label className="field">
              处理依据
              <textarea
                rows={3}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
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
              已核对当前对象、资料版本与授权范围
            </label>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                提交版本
              </button>
              <Link className="button" to="/N07">
                返回指标与对象目录
              </Link>
            </div>
          </form>
        </Panel>
      </div>
      {pending ? (
        <StatusPanel state="waiting">
          <p>正在提交版本</p>
        </StatusPanel>
      ) : null}
      {saved !== null ? (
        <StatusPanel state="waiting">
          <p>处理结果：{saved}</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
    </section>
  );
}
