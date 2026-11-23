import React, { useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { SenlyApplication } from "../../apps/web/src/app/SenlyApplication";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import { ApiClient } from "../../apps/web/src/lib/api";
import { Dialog } from "../../apps/web/src/components/Dialog";
import { MessageList } from "../../apps/web/src/components/MessageList";
import { VersionedForm } from "../../apps/web/src/components/VersionedForm";
import { mountApplication } from "../../apps/web/src/mount";
import { sharedValidator } from "../../apps/web/src/lib/schema";
import type { MessageContent } from "@senly/contracts";
import type { ResourceValue } from "../../apps/web/src/lib/run-stream";
import { RunStreamContainer } from "../../apps/web/src/components/RunStreamContainer";
import { createResourceReader } from "../../apps/web/src/lib/resource-reader";

const principal = "00000000-0000-4000-8000-000000000001";

function RunScreen({ context, api }: ScreenProps) {
  const run_id = context.object_id;
  if (!run_id) throw new Error("缺少SIMULATED任务编号");
  const read = useMemo(
    () => createResourceReader(api, context, run_id, {}),
    [api, context, run_id],
  );
  return (
    <RunStreamContainer
      api={api}
      context={context}
      run_id={run_id}
      read={read}
    />
  );
}

function RegisteredScreen(props: ScreenProps) {
  return props.params.has("run_version_check") ? (
    <RunScreen {...props} />
  ) : (
    <SimulationScreen {...props} />
  );
}

function SimulationScreen({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [dialog, setDialog] = useState(false);
  const [messages, setMessages] = useState<ResourceValue[]>(() =>
    Array.from({ length: 200 }, (_, index) => {
      const message_id = `00000000-0000-4000-8000-${String(index + 100).padStart(12, "0")}`;
      return {
        pointer: {
          object_id: message_id,
          resource_type: "message",
          version: "1",
          result_ref: `SIMULATED-message-${index}`,
        },
        content: null,
        message: {
          text: `SIMULATED消息${index}。` + "浏览器长内容检查。".repeat(8),
          result: {
            schema_version: "1.0.0",
            message_id,
            status: "Streaming",
            content_ref: `SIMULATED-content-${index}`,
            reference_ids: [],
            verified: false,
            summary: null,
            next_part_index: 1,
          },
        },
      };
    }),
  );
  const initial = {
    version: "1",
    value: {
      schema_version: "1.0.0" as const,
      environment_id: context.environment_id,
      organization_id: context.organization_id,
      run_id: principal,
      message_id: principal,
      message_version: "1",
      text: "SIMULATED初始正文",
      next_part_index: 0,
    },
  };
  return (
    <>
      <h1>SIMULATED共用组件开发验证</h1>
      <a href="#/W01">查看我的任务</a>
      <button type="button" onClick={() => setDialog(true)}>
        打开对话框
      </button>
      {dialog && (
        <Dialog title="SIMULATED键盘对话框" close={() => setDialog(false)}>
          <button type="button">确认操作</button>
          <a href="#/R02?run=SIMULATED-original">查看当前对象</a>
        </Dialog>
      )}
      <VersionedForm<MessageContent>
        initial={initial}
        identity={`SIMULATED-${context.object_id}`}
        schema={sharedValidator<MessageContent>("MessageContent")}
        save={async (value, version, key, signal) => {
          await api.response("/api/v1/simulated-form", signal, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "Idempotency-Key": key,
            },
            body: JSON.stringify({ value, version }),
          });
        }}
        read={async (signal) =>
          await (await api.response("/api/v1/simulated-form", signal)).json()
        }
        leave={() => navigate("/W01")}
      >
        {(form) => (
          <label>
            编辑正文
            <input {...form.register("text")} />
          </label>
        )}
      </VersionedForm>
      <div className="conversation-shell">
        <section
          className="conversation-main"
          style={{ gridColumn: "1 / -1" }}
          aria-label="SIMULATED长消息区域"
        >
          <h2>任务消息</h2>
          <button
            type="button"
            onClick={() =>
              setMessages((current) =>
                current.map((value, index) =>
                  index === current.length - 1
                    ? {
                        ...value,
                        message: {
                          ...value.message!,
                          text: value.message!.text + "新增内容。".repeat(30),
                        },
                      }
                    : value,
                ),
              )
            }
          >
            追加当前消息
          </button>
          <MessageList messages={messages} />
        </section>
      </div>
    </>
  );
}

const container = document.getElementById("root");
if (!container) throw new Error("缺少SIMULATED验证容器");
const api = new ApiClient(() => "SIMULATED-CSRF");
const modules = { R02: async () => ({ default: RegisteredScreen }) };
mountApplication(container, <SenlyApplication api={api} modules={modules} />);
