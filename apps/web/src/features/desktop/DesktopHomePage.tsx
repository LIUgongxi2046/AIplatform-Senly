import { useState } from "react";
import { useNavigate } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ActionButton, Icon } from "../../components/screen";
import {
  getAssistantSettings,
  listClientReleases,
  verifyClientRelease,
  type ClientReleaseVerifyView,
} from "./api";
import { hasNativeBridge } from "./native";
import { AssistantCharacter, AssistantOption, DesktopStage } from "./DesktopStage";
import { StateView } from "./support";

const SCENARIOS = [
  { icon: "monitor", title: "当前窗口指导", subtitle: "选择工作窗口，获取逐步指导", target: "Y03" },
  { icon: "list-todo", title: "我的任务", subtitle: "3 项待处理", target: "Y14" },
  { icon: "workflow", title: "动作计划", subtitle: "查看已登记的操作计划", target: "Y08" },
];

export function DesktopHomePage(props: ScreenProps) {
  const { context, api } = props;
  const navigate = useNavigate();
  const [downloadOpen, setDownloadOpen] = useState(false);
  const [verifyResults, setVerifyResults] = useState<
    Record<string, ClientReleaseVerifyView | { error: string }>
  >({});
  const handleVerify = async (releaseId: string) => {
    try {
      const result = await verifyClientRelease(
        api,
        releaseId,
        new AbortController().signal,
      );
      setVerifyResults((prev) => ({ ...prev, [releaseId]: result }));
    } catch (err) {
      setVerifyResults((prev) => ({
        ...prev,
        [releaseId]: {
          error: err instanceof Error ? err.message : "校验失败",
        },
      }));
    }
  };
  const session = useQuery({
    queryKey: resourceKey(context, "desktop-session"),
    queryFn: ({ signal }) => api.session(signal),
  });
  const releases = useQuery({
    queryKey: resourceKey(context, "desktop-releases"),
    queryFn: ({ signal }) => listClientReleases(api, signal),
    enabled: downloadOpen,
  });
  const settings = useQuery({
    queryKey: resourceKey(context, "desktop-settings"),
    queryFn: ({ signal }) => getAssistantSettings(api, signal),
  });
  const shortcutLabel = settings.data?.shortcut_key ?? "CommandOrControl+Shift+Space";
  const name = session.data?.principal.display_name ?? "员工";
  return (
    <DesktopStage
      launchers={
        <div className="desktop-launchers">
          <a className="desktop-launcher" href="#Y16">
            <span className="icon-tile">
              <Icon name="monitor" />
            </span>
            <span>
              <strong>打开 WPS</strong>
              <small>经营日报 · 工作指导</small>
            </span>
          </a>
          <a className="desktop-launcher" href="#Y17">
            <span className="icon-tile">
              <Icon name="monitor" />
            </span>
            <span>
              <strong>打开 ERP</strong>
              <small>门店补货 · 工作指导</small>
            </span>
          </a>
          <a className="desktop-launcher" href="#Y18">
            <span className="icon-tile">
              <Icon name="monitor" />
            </span>
            <span>
              <strong>打开 剪映</strong>
              <small>门店服务 · 工作指导</small>
            </span>
          </a>
          <a className="desktop-launcher" href="#Y19">
            <span className="icon-tile">
              <Icon name="monitor" />
            </span>
            <span>
              <strong>打开 税务系统</strong>
              <small>税费申报 · 工作指导</small>
            </span>
          </a>
        </div>
      }
      body={
        <>
          <div className="assistant-welcome">
            <AssistantCharacter />
            <h2>你好，{name}</h2>
            <p className="muted">广东运营中心 · 运营主管</p>
          </div>
          {SCENARIOS.map((item) => (
            <AssistantOption key={item.target} {...item} />
          ))}
          <div className="assistant-status">
            <Icon name="shield-check" />{" "}
            {hasNativeBridge()
              ? `HeySenly 受控桌面端已连接（全局唤起: ${shortcutLabel} · 独立停止: Cmd/Ctrl+Shift+Esc）`
              : "当前未采集窗口内容"}
          </div>
          <div className="section-space actions">
            <ActionButton
              label="下载客户端"
              action="download"
              primary
              onClick={() => setDownloadOpen((open) => !open)}
            />
            <ActionButton
              label="开始指导"
              action="primary"
              onClick={() => navigate("/Y03")}
            />
          </div>
          <form
            id="assistant-chat"
            className="composer"
            onSubmit={(event) => {
              event.preventDefault();
              navigate("/Y03");
            }}
          >
            <textarea
              name="message"
              aria-label="助手问题"
              placeholder="描述需要处理的工作"
              required
            />
            <div className="composer-footer">
              <span className="caption">senly 助手</span>
              <button className="button primary" type="submit">
                <Icon name="arrow-up" />
              </button>
            </div>
          </form>
          {downloadOpen ? (
            <section className="panel panel-pad section-space" aria-label="客户端下载">
              <h2 className="form-heading">下载 HeySenly 客户端</h2>
              <StateView
                pending={releases.isLoading}
                error={releases.error}
              >
                {releases.data?.items.length ? (
                  <dl className="facts">
                    {releases.data.items.map((item) => {
                      const verify = verifyResults[item.release_id];
                      return (
                        <div key={item.release_id}>
                          <dt>
                            {item.state === "Available"
                              ? (item.display_name ?? item.platform)
                              : item.platform}
                          </dt>
                          <dd>
                            <span>{item.state_label}</span>
                            {item.state === "Available" && (
                              <div className="actions">
                                <a
                                  className="button primary"
                                  href={
                                    item.download_url ??
                                    `/api/v1/desktop/client-releases/${encodeURIComponent(item.release_id)}/download`
                                  }
                                  download={item.file_name ?? undefined}
                                >
                                  下载 {item.file_name ?? item.platform}
                                </a>
                                <button
                                  type="button"
                                  className="button"
                                  onClick={() => void handleVerify(item.release_id)}
                                >
                                  校验完整性
                                </button>
                                {verify &&
                                  ("error" in verify ? (
                                    <span className="caption">校验失败：{verify.error}</span>
                                  ) : (
                                    <span className="caption">
                                      {verify.verified
                                        ? `校验通过 (${verify.file_count} 个文件, ${verify.size_bytes} B${verify.signature_detail ? ` · ${verify.signature_detail}` : ""})`
                                        : `校验未通过 (${verify.missing_entries.join(",")}${verify.signature_detail ? ` · ${verify.signature_detail}` : ""})`}
                                    </span>
                                  ))}
                              </div>
                            )}
                          </dd>
                        </div>
                      );
                    })}
                  </dl>
                ) : (
                  <p className="caption">当前没有可用安装包</p>
                )}
              </StateView>
            </section>
          ) : null}
        </>
      }
    />
  );
}
