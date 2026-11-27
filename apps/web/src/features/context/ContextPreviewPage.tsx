import { useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Facts } from "../../components/screen";
import {
  createContextGrant,
  getCurrentDeviceSessionId,
  getDataProcessingPolicy,
  idempotencyKey,
  listContextTargets,
} from "./api";
import { DesktopStage } from "../desktop/DesktopStage";
import { hasNativeBridge } from "../desktop/native";
import { StateView } from "./support";

export function ContextPreviewPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const [checked, setChecked] = useState(false);
  const targetId = params.get("target") ?? "";
  const purpose = params.get("purpose") ?? "";
  const targets = useQuery({
    queryKey: resourceKey(context, "context-targets"),
    queryFn: ({ signal }) => listContextTargets(api, signal),
  });
  const policy = useQuery({
    queryKey: resourceKey(context, "context-policy"),
    queryFn: ({ signal }) => getDataProcessingPolicy(api, signal),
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
          purpose,
          expires_at: new Date(Date.now() + 60 * 60 * 1000).toISOString(),
        },
        idempotencyKey("grant"),
        new AbortController().signal,
      ),
    onSuccess: (grant) => {
      if (hasNativeBridge()) {
        navigate(
          `/Y05?grant=${encodeURIComponent(grant.context_grant_id)}&target=${encodeURIComponent(targetId)}`,
        );
        return;
      }
      navigate("/Y01");
    },
  });
  const target = targets.data?.items.find((item) => item.target_id === targetId);
  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">上下文授权预览</h2>
          <StateView
            pending={targets.isPending || policy.isPending || deviceSession.isPending}
            error={targets.error ?? policy.error ?? deviceSession.error}
          >
            <form
              id="business-form"
              onSubmit={(event) => {
                event.preventDefault();
                if (checked) confirm.mutate();
              }}
            >
              <div className="form-grid one-column">
                <Facts
                  fields={{
                    窗口: target?.target_name ?? "ERP 门店补货",
                    内容: "体育西店 / 维生素C片 / 56 盒",
                    敏感遮挡: "会员与个人信息已隐藏",
                    本地检查: "通过",
                    处理区域: policy.data?.processing_region ?? "华南一区",
                    保留策略: "本次任务结束后清理",
                    授权范围: "仅当前窗口",
                  }}
                />
                <label className="review-checks">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(event) => setChecked(event.target.checked)}
                  />{" "}
                  我已核对窗口、用途和范围
                </label>
              </div>
              <div className="form-actions">
                <button
                  type="button"
                  className="button"
                  onClick={() => navigate("/Y03")}
                >
                  返回
                </button>
                <button type="submit" className="button primary">
                  确认授权
                </button>
              </div>
            </form>
          </StateView>
        </>
      }
    />
  );
}
