import { useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Facts, Icon } from "../../components/screen";
import { getCurrentSession, idempotencyKey, revokeSession } from "./api";
import { DesktopStage } from "./DesktopStage";
import { StateView } from "./support";

export function LockShiftPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const session = useQuery({
    queryKey: resourceKey(context, "desktop-current-session"),
    queryFn: ({ signal }) => getCurrentSession(api, signal),
  });
  const revoke = useMutation({
    mutationFn: (input: { id: string; version: string }) =>
      revokeSession(
        api,
        input.id,
        { expected_version: input.version, reason: "锁屏并撤销本地授权" },
        idempotencyKey("revoke"),
        new AbortController().signal,
      ),
    onSuccess: () => session.refetch(),
  });
  const view = session.data;
  const locked = view == null || view.state !== "Authenticated";
  return (
    <DesktopStage
      body={
        <>
          <h2 className="assistant-page-title">锁屏与换班</h2>
          {locked ? (
            <div className="lock-state">
              <Icon name="lock-keyhole" />
              <h3>会话已锁定</h3>
              <p>请完成企业认证后继续</p>
            </div>
          ) : null}
          <StateView pending={session.isPending} error={session.error}>
            {view ? (
              <form id="business-form">
                <div className="form-grid one-column">
                  <Facts
                    fields={{
                      终端: view.device_id.slice(0, 8),
                      会话: view.state_label,
                      本地授权: view.state === "Revoked" ? "已撤销" : "已授权",
                      目标账号: locked ? "认证后重新核验" : view.principal_id.slice(0, 8),
                    }}
                  />
                </div>
                <div className="form-actions">
                  <button
                    type="button"
                    className="button"
                    onClick={() => navigate("/Y01")}
                  >
                    返回
                  </button>
                  {!locked ? (
                    <button
                      type="button"
                      className="button primary"
                      onClick={() =>
                        revoke.mutate({ id: view.desktop_session_id, version: view.version })
                      }
                    >
                      锁屏并撤销本地授权
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="button primary"
                      onClick={() => window.location.assign("/api/v1/auth/login")}
                    >
                      重新认证
                    </button>
                  )}
                </div>
              </form>
            ) : (
              <div className="form-actions">
                <button
                  type="button"
                  className="button"
                  onClick={() => navigate("/Y01")}
                >
                  返回
                </button>
                <button
                  type="button"
                  className="button primary"
                  onClick={() => window.location.assign("/api/v1/auth/login")}
                >
                  重新认证
                </button>
              </div>
            )}
          </StateView>
        </>
      }
    />
  );
}
