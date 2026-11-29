import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import {
  ActionLink,
  Facts,
  Icon,
  PageHead,
  Panel,
} from "../../components/screen";
import { getTimeliness } from "./api";
import { formatTime, StateView } from "./support";

export function ApprovalTimelinessPage({ context, api, params }: ScreenProps) {
  const approvalId = params.get("approval");
  const [draft, setDraft] = useState("已核对当前对象、资料版本与责任岗位。");
  const [saved, setSaved] = useState<string | null>(null);
  const query = useQuery({
    queryKey: resourceKey(context, "inventory-timeliness", { approvalId }),
    queryFn: ({ signal }) => getTimeliness(api, approvalId!, signal),
    enabled: approvalId !== null,
  });
  if (approvalId === null)
    return (
      <StateView pending={false} error={new Error("缺少审批编号")}>
        {null}
      </StateView>
    );
  if (query.isLoading) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  if (!query.data)
    return <StateView pending={false} empty error={null}>{null}</StateView>;
  const item = query.data;
  const stale = item.state !== "Valid" && item.state !== "AwaitingDecision";
  const action = item.can_resubmit ? "重新发起审批" : "查看审批详情";
  const target = item.can_resubmit
    ? `#I05?recommendation=${encodeURIComponent(item.recommendation_id)}&case=${encodeURIComponent(item.case_id)}`
    : `#I06?approval=${encodeURIComponent(item.approval_id)}&case=${encodeURIComponent(item.case_id)}`;
  return (
    <>
      <PageHead title="审批时效核查" back={{ id: "I01", label: "库存供应链" }} />
      <div className="recovery-layout">
        <section className="panel panel-pad">
          <div className="recovery-icon">
            <Icon name={stale ? "circle-help" : "shield-check"} />
          </div>
          <h2>{item.label}</h2>
          <p>{item.description}</p>
          <Facts
            fields={{
              审批编号: item.approval_number,
              批准数量: item.approved_quantity
                ? `${item.approved_quantity}`
                : "尚未批准",
              当前库存: item.current_stock,
              安全库存: item.safety_stock,
              有效期: formatTime(item.expires_at),
              参数摘要: item.parameter_digest,
              当前摘要: item.current_digest ?? "无法计算",
              核查时间: formatTime(item.checked_at),
            }}
          />
          <form
            id="recovery-form"
            onSubmit={(event) => {
              event.preventDefault();
              setSaved("处理记录已保存在此设备草稿，尚未提交原审批。");
            }}
          >
            <label className="field">
              处理记录
              <textarea
                name="reason"
                rows={3}
                required
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
              />
            </label>
            <div className="form-actions">
              <ActionLink href={target} label="查看关联记录" />
              <ActionLink
                href={target}
                label={action}
                kind="button primary"
              />
              <button type="submit" className="button">
                保存处理记录
              </button>
            </div>
          </form>
          <div id="recovery-status" role="status">
            {saved ?? ""}
          </div>
        </section>
        <aside>
          <Panel title="处理依据">
            <p>
              保留原始请求、当前版本和已完成步骤，后续操作关联当前记录。
            </p>
            <ActionLink href="#R07" label="查看审计记录" />
          </Panel>
        </aside>
      </div>
    </>
  );
}
