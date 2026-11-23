import { useMemo } from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "../../app/context";
import { createResourceReader } from "../../lib/resource-reader";
import { RunStreamContainer } from "../../components/RunStreamContainer";
import { ActionLink, PageHead, Panel, StatusPanel } from "../../components/screen";
import type { ScreenProps } from "../../app/SenlyApplication";
import { screenDefinition } from "./screens-data";

export default function ConnectionPage({ api, context, params }: ScreenProps) {
  const screen = screenDefinition("L07");
  const run_id = params.get("run") ?? context.object_id;
  const read = useMemo(
    () => (run_id ? createResourceReader(api, context, run_id, {}) : null),
    [api, context, run_id],
  );
  if (!run_id || read === null)
    return (
      <StatusPanel state="error">
        <p>缺少需要恢复的任务编号。</p>
        <ActionLink href="#R01" label="返回运行记录" kind="button" />
      </StatusPanel>
    );
  return (
    <>
      <PageHead title={screen.title} />
      <p className="dev7-intro">
        连接中断后使用原 RunSnapshot 与持久 cursor 恢复，按事件顺序更新当前任务。
        处理记录已核对当前对象、资料版本与责任岗位。
      </p>
      <div className="grid-two">
        <Panel title="连接状态">
          <QueryClientProvider client={queryClient}>
            <RunStreamContainer
              api={api}
              context={context}
              run_id={run_id}
              read={read}
            />
          </QueryClientProvider>
        </Panel>
        <Panel title="处理依据">
          <ul className="insight-list">
            <li className="insight-row">
              <div>
                <strong>当前任务</strong>
                <p>{run_id}</p>
              </div>
            </li>
            <li className="insight-row">
              <div>
                <strong>恢复方式</strong>
                <p>服务端快照与 cursor，重连时从原水位继续接收事件</p>
              </div>
            </li>
            <li className="insight-row">
              <div>
                <strong>检查连接</strong>
                <p>重新读取 Snapshot，并复验 cursor 是否仍在保留期限内</p>
              </div>
            </li>
          </ul>
          <ActionLink
            href={`#R02?run=${encodeURIComponent(run_id)}`}
            label="查看关联记录"
            kind="button"
          />
          <ActionLink
            href={`#R05?run=${encodeURIComponent(run_id)}`}
            label="查看审计记录"
            kind="button"
          />
        </Panel>
      </div>
    </>
  );
}
