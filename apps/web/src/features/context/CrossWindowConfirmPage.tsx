import { useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Facts } from "../../components/screen";
import {
  createContextGrant,
  getCurrentDeviceSessionId,
  idempotencyKey,
  listContextTargets,
} from "./api";
import { DesktopStage } from "../desktop/DesktopStage";
import { StateView } from "./support";

export function CrossWindowConfirmPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const [targetId, setTargetId] = useState("");
  const targets = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const deviceSession = useQuery({
    queryKey: resourceKey(context, "context-device-session"),
    queryFn: ({ signal }) => getCurrentDeviceSessionId(api, signal),
  });
  const confirm = useMutation({
    mutationFn: () =>
      createContextGrant(
        api,
        {
          device_session_id: deviceSession.data!.desktop_session_id,
          types: ["window"],
          targets: [targetId],
          purpose: "核对补货参数并保存申请草稿",
          expires_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
        },
        idempotencyKey("grant"),
        new AbortController().signal,
      ),
    onSuccess: () => navigate("/Y05"),
  });
  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">跨窗口范围确认</h2>
          <StateView
            pending={targets.isPending || deviceSession.isPending}
            error={targets.error ?? deviceSession.error}
          >
            <form
              id="business-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (targetId) confirm.mutate();
              }}
            >
              <div className="form-grid one-column">
                <Facts
                  fields={{
                    原任务: "体育西店库存补货",
                    已确认步骤: "商品与数量核对完成",
                    新增内容: "审批岗位与人员名单",
                    授权期限: "当前任务",
                    原定位: "窗口切换后重新核验",
                  }}
                />
                <label className="field">
                  新增窗口
                  <select
                    value={targetId}
                    onChange={(event) => setTargetId(event.target.value)}
                    required
                  >
                    <option value="">请选择新增窗口</option>
                    {targets.data?.items.map((item) => (
                      <option key={item.target_id} value={item.target_id}>
                        {item.target_name}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="form-actions">
                <button
                  type="button"
                  className="button"
                  onClick={() => navigate("/Y05")}
                >
                  返回
                </button>
                <button type="submit" className="button primary">
                  确认新范围
                </button>
              </div>
            </form>
          </StateView>
        </>
      }
    />
  );
}
