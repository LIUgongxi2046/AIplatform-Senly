import { useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { FieldControl, type FieldEntry } from "../../components/screen";
import {
  getAssistantSettings,
  idempotencyKey,
  saveAssistantSettings,
  type AssistantSettingsInput,
} from "./api";
import { applyDesktopToggleShortcut } from "./native";
import { DesktopStage } from "./DesktopStage";
import { ErrorPanel } from "../../components/States";
import { StateView } from "./support";

const READING_SPEEDS = ["舒缓", "自然", "轻快"];

const FIELD_LABELS: { key: keyof AssistantSettingsInput; label: string }[] = [
  { key: "shortcut_key", label: "唤起快捷键" },
  { key: "tray_entry", label: "托盘入口" },
  { key: "floating_entry", label: "悬浮入口" },
  { key: "voice_input", label: "语音输入" },
  { key: "voice_output", label: "语音输出" },
  { key: "default_authorization", label: "默认授权" },
  { key: "quiet_period", label: "静默时段" },
  { key: "lock_screen_hide", label: "锁屏隐藏" },
  { key: "auto_read", label: "语音回答自动朗读" },
  { key: "continuous_listening", label: "连续听取一段话" },
];

export function AssistantSettingsPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [draft, setDraft] = useState<AssistantSettingsInput | null>(null);
  const settings = useQuery({
    queryKey: resourceKey(context, "desktop-settings"),
    queryFn: ({ signal }) => getAssistantSettings(api, signal),
  });
  const save = useMutation({
    mutationFn: async (body: AssistantSettingsInput) => {
      const saved = await saveAssistantSettings(
        api,
        body,
        idempotencyKey("settings"),
        new AbortController().signal,
      );
      await applyDesktopToggleShortcut(saved.shortcut_key);
      return saved;
    },
    onSuccess: () => navigate("/Y01"),
  });
  const current = draft ?? settings.data;
  const fields: FieldEntry[] = current
    ? FIELD_LABELS.map(({ key, label }) => ({
        name: label,
        value: current[key] as string | boolean,
      }))
    : [];
  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">助手设置</h2>
          <StateView pending={settings.isPending} error={settings.error}>
            {current ? (
              <form
                id="business-form"
                onSubmit={(event) => {
                  event.preventDefault();
                  if (current) save.mutate(current);
                }}
              >
                <div className="form-grid one-column">
                  {fields.map((field, index) => (
                    <FieldControl
                      key={field.name}
                      field={field}
                      index={index}
                      onChange={(name, value) => {
                        const key = FIELD_LABELS.find((item) => item.label === name)?.key;
                        if (key && current)
                          setDraft({ ...current, [key]: value });
                      }}
                    />
                  ))}
                  <label className="field">
                    朗读速度
                    <select
                      value={current.reading_speed}
                      onChange={(event) =>
                        setDraft({ ...current, reading_speed: event.target.value })
                      }
                    >
                      {READING_SPEEDS.map((speed) => (
                        <option key={speed}>{speed}</option>
                      ))}
                    </select>
                  </label>
                </div>
                <div className="form-actions">
                  <button
                    type="button"
                    className="button"
                    onClick={() => navigate("/Y01")}
                  >
                    返回
                  </button>
                  <button type="submit" className="button primary" disabled={save.isPending}>
                    保存设置
                  </button>
                </div>
                {save.error ? <ErrorPanel error={save.error} /> : null}
              </form>
            ) : null}
          </StateView>
        </>
      }
    />
  );
}
