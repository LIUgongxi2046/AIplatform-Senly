import { useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ActionLink, Facts, Panel, PageHead } from "../../components/screen";
import {
  createContextDraft,
  getCurrentDeviceSessionId,
  idempotencyKey,
  listContextTargets,
  listVoiceSessions,
} from "./api";
import { StateView } from "./support";

export function VoiceTargetPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [transcript, setTranscript] = useState("");
  const [targetId, setTargetId] = useState("");
  const [product, setProduct] = useState("");
  const [store, setStore] = useState("");
  const [quantity, setQuantity] = useState("");
  const [unit, setUnit] = useState("");
  const [amount, setAmount] = useState("");
  const [receiver, setReceiver] = useState("");
  const [checked, setChecked] = useState(false);
  const targets = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const voice = useQuery({
    queryKey: resourceKey(context, "context-voice"),
    queryFn: ({ signal }) => listVoiceSessions(api, signal),
  });
  const deviceSession = useQuery({
    queryKey: resourceKey(context, "context-device-session"),
    queryFn: ({ signal }) => getCurrentDeviceSessionId(api, signal),
  });
  const submit = useMutation({
    mutationFn: () =>
      createContextDraft(
        api,
        {
          device_session_id: deviceSession.data!.desktop_session_id,
          target_ref: targetId,
          purpose: transcript,
          transcript,
          key_fields: {
            商品: product,
            门店: store,
            数量: quantity,
            单位: unit,
            金额: amount,
            接收对象: receiver,
          },
          verified: checked,
        },
        idempotencyKey("draft"),
        new AbortController().signal,
      ),
    onSuccess: () => navigate("/Y08"),
  });
  const recent = voice.data?.items[0];
  return (
    <>
      <PageHead
        title="语音与目标确认"
        actions={<ActionLink href="#Y01" label="桌面助手" kind="button" />}
      />
      <StateView
        pending={targets.isPending || voice.isPending || deviceSession.isPending}
        error={targets.error ?? voice.error ?? deviceSession.error}
      >
        <div className="grid-two">
          <Panel title="工作目标">
            <form
              id="business-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (checked && targetId) submit.mutate();
              }}
            >
              <div className="form-grid one-column">
                <label className="field full">
                  识别文字 / 工作目标
                  <textarea
                    rows={3}
                    required
                    value={transcript}
                    onChange={(event) => setTranscript(event.target.value)}
                  />
                </label>
                <label className="field">
                  目标窗口
                  <select
                    value={targetId}
                    onChange={(event) => setTargetId(event.target.value)}
                    required
                  >
                    <option value="">请选择目标窗口</option>
                    {targets.data?.items.map((item) => (
                      <option key={item.target_id} value={item.target_id}>
                        {item.application}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="field">
                  药品 / 商品
                  <input
                    value={product}
                    onChange={(event) => setProduct(event.target.value)}
                  />
                </label>
                <label className="field">
                  门店
                  <input value={store} onChange={(event) => setStore(event.target.value)} />
                </label>
                <label className="field">
                  数量
                  <input
                    type="number"
                    min={0}
                    step="any"
                    value={quantity}
                    onChange={(event) => setQuantity(event.target.value)}
                  />
                </label>
                <label className="field">
                  单位
                  <input value={unit} onChange={(event) => setUnit(event.target.value)} />
                </label>
                <label className="field">
                  金额
                  <input
                    type="number"
                    min={0}
                    step="any"
                    value={amount}
                    onChange={(event) => setAmount(event.target.value)}
                  />
                </label>
                <label className="field">
                  接收对象
                  <input
                    value={receiver}
                    onChange={(event) => setReceiver(event.target.value)}
                  />
                </label>
                <label className="review-checks">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(event) => setChecked(event.target.checked)}
                  />{" "}
                  我已核对目标窗口与本次用途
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
                <button type="submit" className="button primary">
                  保存草稿并确认范围
                </button>
              </div>
            </form>
          </Panel>
          <Panel title="最近语音会话">
            {recent ? (
              <div className="voice-meter">
                <p>{recent.transcript}</p>
                <button
                  type="button"
                  className="button"
                  onClick={() => setTranscript(recent.transcript)}
                >
                  带入最近转写
                </button>
              </div>
            ) : (
              <p className="caption">当前没有语音会话</p>
            )}
          </Panel>
        </div>
        <div className="section-space">
          <Panel title="授权范围">
            <Facts
              fields={{
                员工: "李晓晴",
                工作空间: "广东运营中心",
                采集范围: "当前选择的窗口",
                有效时间: "本次工作",
                撤销方式: "停止指导或切换窗口",
              }}
            />
          </Panel>
        </div>
      </StateView>
    </>
  );
}
