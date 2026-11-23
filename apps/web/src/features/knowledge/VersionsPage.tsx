import type { ScreenProps } from "../../app/SenlyApplication";
import { ActionLink, Icon, PageHead, Panel, Pill } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { getDocument, listReferences, listVersions } from "./api";
import {
  AccessBand,
  documentStatusLabel,
  formatMoment,
  K7,
  openScreen,
  useLoad,
} from "./common";

export function VersionsPage({ api, params }: ScreenProps) {
  const documentId = params.get("document");
  const data = useLoad(
    (signal) => {
      if (!documentId) return Promise.reject(new Error("缺少资料编号"));
      return Promise.all([
        getDocument(api, documentId, signal),
        listVersions(api, documentId, signal),
        listReferences(api, documentId, signal),
      ]);
    },
    [api, documentId],
  );

  if (data.status === "loading") return <StatusPanel state="loading" />;
  if (data.status === "error") return <ErrorPanel error={data.error} />;
  const [document, versions, references] = data.data;

  return (
    <K7>
      <PageHead
        title="历史版本与引用"
        actions={<ActionLink href="#K04" label="资料详情" />}
      />
      <AccessBand
        icon={<Icon name="file-text" />}
        title={`${document.title} · ${documentStatusLabel(document.status)}`}
        detail={`${document.doc_id} · 当前 r${document.doc_version} · ${document.owner_name}`}
        pill={<Pill value={document.published_version ? `已发布 r${document.published_version}` : "尚未发布"} />}
      />
      <Panel title="发布版本">
        {versions.items.length === 0 ? (
          <p>尚无发布记录。请先提交草稿审核。</p>
        ) : (
          versions.items.map((version) => {
            const related = references.items.filter(
              (item) => item.doc_version === version.doc_version,
            );
            return (
              <article key={version.doc_version} className="version-card">
                <div>
                  <h3>
                    r{version.doc_version}{" "}
                    {version.doc_version === document.doc_version ? (
                      <Pill value="当前版本" />
                    ) : (
                      <Pill value="历史版本" />
                    )}
                  </h3>
                  <p>
                    {version.title} · {formatMoment(version.created_at)}
                  </p>
                  <p>{version.reason}</p>
                </div>
                <span>{related.length} 条引用</span>
                <button
                  type="button"
                  className="button"
                  onClick={() =>
                    openScreen("K19", {
                      document: document.doc_id,
                      version: version.doc_version,
                    })
                  }
                >
                  查看原文快照
                </button>
              </article>
            );
          })
        )}
      </Panel>
      <div className="section-space">
        <Panel title="审核轨迹">
          {versions.items.map((version) => (
            <article key={`audit-${version.doc_version}`} className="studio-row">
              <span>r{version.doc_version}</span>
              <span>{version.created_by}</span>
              <Pill value={documentStatusLabel(version.status)} />
              <span>{version.reason}</span>
            </article>
          ))}
        </Panel>
      </div>
      <div className="section-space">
        <Panel title="引用记录">
          {references.items.length === 0 ? (
            <p>当前没有已登记的引用记录。编译产物会登记引用来源。</p>
          ) : (
            references.items.map((reference) => (
              <article key={reference.reference_id} className="studio-row">
                <span>{reference.locator}</span>
                <span>{reference.used_by}</span>
                <span>r{reference.doc_version}</span>
                <Pill value={reference.authorized ? "当前可访问" : "已受限"} />
              </article>
            ))
          )}
        </Panel>
      </div>
    </K7>
  );
}
