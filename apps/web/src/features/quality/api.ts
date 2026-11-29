import type {
  AssetContentInput,
  AssetContentView,
  AssetRevisionContentView,
  AssetRevisionCreateInput,
  AssetRevisionPage,
  AssetRevisionView,
} from "@senly/contracts/catalog";
import type {
  EvaluationConfigurationSnapshot,
  EvaluationSamplePage,
  EvaluationView,
  QualityAssetKind,
  VerificationItemState,
} from "@senly/contracts/quality";
import type { ApiClient } from "../../lib/api";
import { validator } from "../../lib/schema";

const catalog = "urn:senly:lld:catalog:1.0.0";
const quality = "urn:senly:lld:quality:1.0.0";

const assetRevisionPage = validator<AssetRevisionPage>(catalog, "AssetRevisionPage");
const assetRevisionContentView = validator<AssetRevisionContentView>(
  catalog,
  "AssetRevisionContentView",
);
const assetContentView = validator<AssetContentView>(catalog, "AssetContentView");
const assetRevisionView = validator<AssetRevisionView>(catalog, "AssetRevisionView");
const evaluationSnapshotValidator = validator<EvaluationConfigurationSnapshot>(
  quality,
  "EvaluationConfigurationSnapshot",
);
const evaluationSamplePageValidator = validator<EvaluationSamplePage>(
  quality,
  "EvaluationSamplePage",
);

export type {
  EvaluationConfigurationSnapshot,
  EvaluationSamplePage,
  EvaluationView,
  QualityAssetKind,
  VerificationItemState,
};

export function idempotencyKey(prefix: string): string {
  return `${prefix}-${crypto.randomUUID()}`;
}

export async function listQualityRevisions(
  api: ApiClient,
  kind: QualityAssetKind,
  signal: AbortSignal,
  project?: string,
  selected?: string | null,
): Promise<AssetRevisionPage> {
  const qs = new URLSearchParams({ kind, limit: "50" });
  if (project) qs.set("project_id", project);
  const read = () => api.read(`/api/v1/asset-revisions?${qs}`, assetRevisionPage, signal);
  let page = await read();
  if (!project || !selected) return page;
  const items = [...page.items];
  const visited = new Set<string>();
  while (page.next_cursor && !items.some(item => item.asset_revision_id === selected)) {
    if (visited.has(page.next_cursor)) throw new Error("资产目录返回重复游标");
    visited.add(page.next_cursor);
    qs.set("cursor", page.next_cursor);
    page = await read();
    items.push(...page.items);
  }
  return {...page, items};
}

export function getQualityRevisionContent(
  api: ApiClient,
  revisionId: string,
  signal: AbortSignal,
): Promise<AssetRevisionContentView> {
  return api.read(
    `/api/v1/asset-revisions/${encodeURIComponent(revisionId)}/content`,
    assetRevisionContentView,
    signal,
  );
}

export function createQualityAssetContent(
  api: ApiClient,
  body: AssetContentInput,
  key: string,
  signal: AbortSignal,
): Promise<AssetContentView> {
  return api.write("/api/v1/asset-contents", body, key, assetContentView, signal);
}

export function createQualityAssetRevision(
  api: ApiClient,
  body: AssetRevisionCreateInput,
  key: string,
  signal: AbortSignal,
): Promise<AssetRevisionView> {
  return api.write("/api/v1/asset-revisions", body, key, assetRevisionView, signal);
}

export function getEvaluationSnapshot(
  api: ApiClient,
  evaluationId: string,
  signal: AbortSignal,
): Promise<EvaluationConfigurationSnapshot> {
  return api.read(
    `/api/v1/evaluations/${encodeURIComponent(evaluationId)}/snapshot`,
    evaluationSnapshotValidator,
    signal,
  );
}

export function listEvaluationSamples(
  api: ApiClient,
  evaluationId: string,
  signal: AbortSignal,
  state?: VerificationItemState | undefined,
): Promise<EvaluationSamplePage> {
  const qs = new URLSearchParams({ limit: "50" });
  if (state) qs.set("state", state);
  return api.read(
    `/api/v1/evaluations/${encodeURIComponent(evaluationId)}/samples?${qs}`,
    evaluationSamplePageValidator,
    signal,
  );
}
