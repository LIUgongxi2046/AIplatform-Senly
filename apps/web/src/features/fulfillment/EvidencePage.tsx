import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ActionLink, Facts, PageHead, Panel } from "../../components/screen";
import { getEvidence, getExecution } from "./api";
import {
  CheckList,
  EventTimeline,
  FlowSteps,
  formatTime,
  resolveSubmission,
  StateView,
} from "./support";

export function EvidencePage({ context, api, params }: ScreenProps) {
  const requestId = params.get("request");
  const caseNumber = params.get("case");
  const query = useQuery({
    queryKey: resourceKey(context, "fulfillment-evidence", {
      requestId,
      caseNumber,
    }),
    queryFn: async ({ signal }) => {
      const submission = await resolveSubmission(
        api,
        requestId,
        caseNumber,
        signal,
      );
      if (submission === null || submission.request_id === null) return null;
      const [evidence, execution] = await Promise.all([
        getEvidence(api, submission.request_id, signal),
        getExecution(api, submission.request_id, signal),
      ]);
      return { evidence, execution };
    },
  });
  if (query.isPending) return <StateView pending error={null}>{null}</StateView>;
  if (query.error)
    return (
      <StateView pending={false} error={query.error}>
        {null}
      </StateView>
    );
  if (query.data === null)
    return (
      <StateView pending={false} error={null} empty>
        <p>当前业务尚未取得原系统回执证据。</p>
        <ActionLink
          href={
            caseNumber === null
              ? "#I08"
              : `#I08?case=${encodeURIComponent(caseNumber)}`
          }
          label="返回单据执行记录"
        />
      </StateView>
    );
  const { evidence, execution } = query.data;
  const view = execution.request;
  return (
    <>
      <PageHead
        title="单据回执证据"
        back={{
          id: "I08",
          label: "单据执行记录",
          href: `#I08?request=${encodeURIComponent(view.request_id ?? "")}&case=${encodeURIComponent(view.case_number)}`,
        }}
        actions={<ActionLink href="#I01" label="返回异常列表" />}
      />
      <FlowSteps current="I09" caseNumber={view.case_number} approvalId={view.approval_id} />
      <div className="grid-two section-space">
        <Panel title="请求与业务回执">
          <Facts
            fields={{
              原请求: evidence.request_number,
              源事件: evidence.source_event_id,
              原单据: view.document?.document_number ?? "尚无确认单据",
              输入: evidence.input_summary,
              输出: evidence.output_summary,
              结果时点: formatTime(evidence.result_at),
              证据完整性: `${evidence.passed_count} / ${evidence.total_count} 项检查通过`,
              完整性状态: evidence.integrity_label,
              证据引用: evidence.evidence_ref,
            }}
          />
          <div className="form-actions section-space">
            <ActionLink href="#I08" label="返回执行记录" />
            <ActionLink href="#I10" label="查看履约进度" kind="button" />
            {view.document !== null ? (
              <ActionLink
                href={`#I11?fulfillment=${encodeURIComponent(view.document.document_number)}&case=${encodeURIComponent(view.case_id)}`}
                label="查看履约详情"
                kind="button primary"
              />
            ) : null}
          </div>
        </Panel>
        <div>
          <Panel title="完整事件链">
            <EventTimeline events={execution.events} />
          </Panel>
          <div className="section-space">
            <Panel title="证据完整性检查">
              <CheckList checks={evidence.checks} />
            </Panel>
          </div>
        </div>
      </div>
    </>
  );
}
