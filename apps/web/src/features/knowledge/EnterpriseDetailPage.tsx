import { useState } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import {
  addFavorite,
  createDocument,
  getDocument,
  getDocumentVersion,
  listVersions,
} from "./api";
import {
  AccessBand,
  documentStatusLabel,
  formatMoment,
  K7,
  MarkdownBody,
  newKey,
  openScreen,
  useLoad,
} from "./common";

export function EnterpriseDetailPage({ api, params }: ScreenProps) {
  const documentId = params.get("document");
  const requestedVersion = params.get("version");
  const [refresh, setRefresh] = useState(0);
  const [message, setMessage] = useState<string | null>(null);
  const data = useLoad(
    (signal) => {
      if (!documentId) return Promise.reject(new Error("缺少企业知识编号"));
      return Promise.all([
        requestedVersion
          ? getDocumentVersion(api, documentId, requestedVersion, signal)
          : getDocument(api, documentId, signal),
        listVersions(api, documentId, signal),
      ]);
    },
    [api, documentId, requestedVersion, refresh],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, versions] = data.data;
  const isCurrent = requestedVersion === null || requestedVersion === document.published_version;

  async function toggleFavorite() {
    if (!documentId) return;
    await addFavorite(api, documentId, new AbortController().signal);
    setMessage("已收藏当前企业版本");
    setRefresh((value) => value + 1);
  }

  async function copyToPersonal() {
    const created = await createDocument(
      api,
      {
        scope: "PERSONAL",
        title: `${document.title} · 个人笔记`,
        category: document.category,
        body: document.body,
        folder: "个人笔记",
        tags: ["个人笔记", ...document.tags],
        source_name: document.source_name,
        source_version: document.source_version,
        source_locator: document.source_locator,
      },
      newKey("knowledge-copy"),
      new AbortController().signal,
    );
    openScreen("K17", { personal: created.doc_id });
  }

  return (
    <K7>
      <PageHead
        title={document.title}
        actions={
          <>
            <ActionLink href="#K16" label="返回企业知识" />
            <button type="button" className="button" onClick={() => void toggleFavorite()}>
              收藏
            </button>
            <button type="button" className="button" onClick={() => void copyToPersonal()}>
              存为个人笔记
            </button>
          </>
        }
      />
      <AccessBand
        icon={<Icon name="lock-keyhole" />}
        title={`企业发布正文 · r${document.published_version ?? document.doc_version} · ${isCurrent ? "当前版本" : "历史版本"}`}
        detail={`${document.doc_id} · ${document.department_label} · ${document.allowed_roles}`}
        pill={<Pill value="只读" />}
      />
      {message ? (
        <div className="saved-status" role="status">
          <Icon name="shield-check" />
          {message}
        </div>
      ) : null}
      <div className="k7-detail-layout">
        <section>
          <Panel title="发布正文">
            <MarkdownBody body={document.body} />
          </Panel>
        </section>
        <aside className="k7-aside">
          <Panel
            title="版本与来源"
            action={<Pill value={documentStatusLabel(document.status)} />}
          >
            <dl className="facts">
              {[
                ["文档编号", document.doc_id],
                ["归属部门", document.department_label],
                ["保密等级", document.classification],
                ["发布版本", `r${document.published_version ?? document.doc_version}`],
                ["责任人", document.owner_name],
                ["发布时间", formatMoment(document.published_at)],
                ["有效期", `${formatMoment(document.valid_from)} 至 ${formatMoment(document.valid_until)}`],
                ["来源文件", document.source_name],
                ["来源版本", document.source_version],
                ["原文位置", document.source_locator],
              ].map(([name, value]) => (
                <div key={name}>
                  <dt>{name}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          </Panel>
          <Panel title="可查阅版本">
            <div className="k7-version-links">
              {versions.items.map((version) => (
                <button
                  key={version.doc_version}
                  type="button"
                  className={`button${version.doc_version === document.doc_version ? " selected" : ""}`}
                  onClick={() =>
                    openScreen("K19", {
                      document: document.doc_id,
                      version: version.doc_version,
                    })
                  }
                >
                  r{version.doc_version}
                </button>
              ))}
            </div>
          </Panel>
          <Panel title="使用方式">
            <p>可查阅和收藏企业版本；需要整理个人经验时，保存独立的个人笔记，再按上报流程提交。</p>
            <button type="button" className="button" onClick={() => void copyToPersonal()}>
              整理个人笔记
            </button>
          </Panel>
        </aside>
      </div>
    </K7>
  );
}
