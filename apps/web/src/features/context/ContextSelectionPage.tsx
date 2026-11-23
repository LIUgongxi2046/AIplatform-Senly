import { useState } from "react";
import { useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { FieldControl, type FieldEntry } from "../../components/screen";
import { listContextTargets } from "./api";
import { DesktopStage } from "../desktop/DesktopStage";
import { StateView } from "./support";

const TYPE_OPTIONS = ["当前窗口", "选区", "文件", "语音"];

export function ContextSelectionPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [targetId, setTargetId] = useState("");
  const [purpose, setPurpose] = useState("");
  const [contentRange, setContentRange] = useState("");
  const targets = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const targetOptions = targets.data?.items ?? [];
  const fields: FieldEntry[] = [
    { name: "上下文类型", value: TYPE_OPTIONS },
    { name: "使用目的", value: purpose },
    { name: "授权期限", value: "本次任务" },
    { name: "内容范围", value: contentRange },
  ];
  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">上下文选择</h2>
          <StateView pending={targets.isPending} error={targets.error}>
            <form
              id="business-form"
              onSubmit={(event) => {
                event.preventDefault();
                navigate(`/Y04?target=${encodeURIComponent(targetId)}&purpose=${encodeURIComponent(purpose)}`);
              }}
            >
              <div className="form-grid one-column">
                <label className="field">
                  允许对象
                  <select
                    value={targetId}
                    onChange={(event) => setTargetId(event.target.value)}
                    required
                  >
                    <option value="">请选择目标窗口</option>
                    {targetOptions.map((item) => (
                      <option key={item.target_id} value={item.target_id}>
                        {item.target_name}
                      </option>
                    ))}
                  </select>
                </label>
                {fields.map((field, index) => (
                  <FieldControl
                    key={field.name}
                    field={field}
                    index={index}
                    onChange={(name, value) => {
                      if (name === "使用目的") setPurpose(String(value));
                      if (name === "内容范围") setContentRange(String(value));
                    }}
                  />
                ))}
              </div>
              <div className="form-actions">
                <button
                  type="button"
                  className="button"
                  onClick={() => navigate("/Y01")}
                >
                  返回
                </button>
                <button type="submit" className="button primary">
                  预览内容
                </button>
              </div>
            </form>
          </StateView>
        </>
      }
    />
  );
}
