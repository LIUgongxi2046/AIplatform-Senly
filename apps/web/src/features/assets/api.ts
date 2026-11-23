import type {
  ArtifactCreateInput,
  ArtifactPage,
  ArtifactView,
  AssetDeliverInput,
  AssetDeliveryReceipt,
  AssetDeliveryReceiptPage,
  AssetReceiveInput,
  ContextProfileCreateInput,
  ContextProfilePage,
  ContextProfilePatchInput,
  ContextProfileView,
  SkillCreateInput,
  SkillPackage,
  SkillPage,
  SkillPatchInput,
  SkillView,
} from "@senly/contracts/assets";
import type {
  AssetRevisionPage,
  AssetRevisionPublishInput,
  AssetValidationInput,
  AssetValidationView,
} from "@senly/contracts/catalog";
import type { ApiClient } from "../../lib/api";
import { validator } from "../../lib/schema";

const skillView = validator<SkillView>("urn:senly:lld:assets:1.0.0", "SkillView");
const skillPage = validator<SkillPage>("urn:senly:lld:assets:1.0.0", "SkillPage");
const skillPackage = validator<SkillPackage>(
  "urn:senly:lld:assets:1.0.0",
  "SkillPackage",
);
const contextView = validator<ContextProfileView>(
  "urn:senly:lld:assets:1.0.0",
  "ContextProfileView",
);
const contextPage = validator<ContextProfilePage>(
  "urn:senly:lld:assets:1.0.0",
  "ContextProfilePage",
);
const artifactView = validator<ArtifactView>(
  "urn:senly:lld:assets:1.0.0",
  "ArtifactView",
);
const artifactPage = validator<ArtifactPage>(
  "urn:senly:lld:assets:1.0.0",
  "ArtifactPage",
);
const validationView = validator<AssetValidationView>(
  "urn:senly:lld:catalog:1.0.0",
  "AssetValidationView",
);
const revisionPage = validator<AssetRevisionPage>(
  "urn:senly:lld:catalog:1.0.0",
  "AssetRevisionPage",
);
const deliveryReceipt = validator<AssetDeliveryReceipt>(
  "urn:senly:lld:assets:1.0.0",
  "AssetDeliveryReceipt",
);
const deliveryPage = validator<AssetDeliveryReceiptPage>(
  "urn:senly:lld:assets:1.0.0",
  "AssetDeliveryReceiptPage",
);

export interface AssetListQuery {
  status?: string | undefined;
  owner_id?: string | undefined;
  q?: string | undefined;
  cursor?: string | undefined;
  limit?: number | undefined;
}

function queryString(query: AssetListQuery): string {
  const search = new URLSearchParams();
  for (const key of ["status", "owner_id", "q", "cursor"] as const) {
    const value = query[key];
    if (value !== undefined && value.length > 0) search.set(key, value);
  }
  search.set("limit", String(query.limit ?? 20));
  return "?" + search.toString();
}

export function listSkills(
  api: ApiClient,
  query: AssetListQuery,
  signal: AbortSignal,
) {
  return api.read("/api/v1/skills" + queryString(query), skillPage, signal);
}

export function getSkill(
  api: ApiClient,
  skill_id: string,
  revision: string | null,
  signal: AbortSignal,
) {
  const query = revision === null ? "" : "?revision=" + encodeURIComponent(revision);
  return api.read(
    `/api/v1/skills/${encodeURIComponent(skill_id)}${query}`,
    skillView,
    signal,
  );
}

export function createSkill(
  api: ApiClient,
  body: SkillCreateInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/skills", body, key, skillView, signal);
}

export function updateSkill(
  api: ApiClient,
  skill_id: string,
  body: SkillPatchInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/skills/${encodeURIComponent(skill_id)}`,
    body,
    key,
    skillView,
    signal,
  );
}

export function validateSkill(
  api: ApiClient,
  skill_id: string,
  body: AssetValidationInput,
  current_version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/skills/${encodeURIComponent(skill_id)}/validate`,
    body,
    key,
    current_version,
    validationView,
    signal,
  );
}

export function checkSkillDependencies(
  api: ApiClient,
  skill_id: string,
  current_version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/skills/${encodeURIComponent(skill_id)}/dependencies/check`,
    {},
    key,
    current_version,
    validationView,
    signal,
  );
}

export function publishSkill(
  api: ApiClient,
  skill_id: string,
  body: AssetRevisionPublishInput,
  current_version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/skills/${encodeURIComponent(skill_id)}/publish`,
    body,
    key,
    current_version,
    skillView,
    signal,
  );
}

export function getSkillPackage(
  api: ApiClient,
  skill_id: string,
  signal: AbortSignal,
  revision: string | null = null,
) {
  const query = revision === null ? "" : "?revision=" + encodeURIComponent(revision);
  return api.read(
    `/api/v1/skills/${encodeURIComponent(skill_id)}/package${query}`,
    skillPackage,
    signal,
  );
}

export function listSkillVersions(
  api: ApiClient,
  skill_id: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/skills/${encodeURIComponent(skill_id)}/versions`,
    revisionPage,
    signal,
  );
}

export function importSkill(
  api: ApiClient,
  body: SkillPackage,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/skills/import", body, key, skillView, signal);
}

export function saveSkillTemplate(
  api: ApiClient,
  skill_id: string,
  content: string,
  result: string | null,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/skills/${encodeURIComponent(skill_id)}/package`,
    { content, result },
    crypto.randomUUID(),
    skillPackage,
    signal,
  );
}

function csrfHeader(): Record<string, string> {
  const token = document.cookie.match(/(?:^|; )senly_csrf=([^;]+)/)?.[1];
  return token ? { "X-CSRF-Token": decodeURIComponent(token) } : {};
}

export async function exportSkill(
  api: ApiClient,
  skill_id: string,
  revision: string,
  format: "JSON_PACKAGE" | "SKILL_MD" | "TEMPLATE_MD" | "RESULT_MD",
  purpose: string,
  signal: AbortSignal,
) {
  return api.response(`/api/v1/skills/${encodeURIComponent(skill_id)}/export`, signal, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...csrfHeader() },
    body: JSON.stringify({ revision, format, purpose }),
  });
}

export function listContexts(
  api: ApiClient,
  query: AssetListQuery,
  signal: AbortSignal,
) {
  return api.read(
    "/api/v1/context-profiles" + queryString(query),
    contextPage,
    signal,
  );
}

export function getContextProfile(
  api: ApiClient,
  profile_id: string,
  revision: string | null,
  signal: AbortSignal,
) {
  const query = revision === null ? "" : "?revision=" + encodeURIComponent(revision);
  return api.read(
    `/api/v1/context-profiles/${encodeURIComponent(profile_id)}${query}`,
    contextView,
    signal,
  );
}

export function createContextProfile(
  api: ApiClient,
  body: ContextProfileCreateInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/context-profiles", body, key, contextView, signal);
}

export function updateContextProfile(
  api: ApiClient,
  profile_id: string,
  body: ContextProfilePatchInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/context-profiles/${encodeURIComponent(profile_id)}`,
    body,
    key,
    contextView,
    signal,
  );
}

export function listArtifacts(
  api: ApiClient,
  query: AssetListQuery & { source_run_id?: string | undefined },
  signal: AbortSignal,
) {
  const search = queryString(query);
  const source = query.source_run_id;
  const suffix =
    source === undefined || source.length === 0
      ? search
      : search + "&source_run_id=" + encodeURIComponent(source);
  return api.read("/api/v1/artifacts" + suffix, artifactPage, signal);
}

export function getArtifact(
  api: ApiClient,
  artifact_id: string,
  version: string | null,
  signal: AbortSignal,
) {
  const query =
    version === null ? "" : "?artifact_version=" + encodeURIComponent(version);
  return api.read(
    `/api/v1/artifacts/${encodeURIComponent(artifact_id)}${query}`,
    artifactView,
    signal,
  );
}

export function createArtifact(
  api: ApiClient,
  body: ArtifactCreateInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/artifacts", body, key, artifactView, signal);
}

export function validateArtifact(
  api: ApiClient,
  artifact_id: string,
  revision: string,
  current_version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/artifacts/${encodeURIComponent(artifact_id)}/validate`,
    { revision, dependency_versions: [] },
    key,
    current_version,
    validationView,
    signal,
  );
}

export function publishArtifact(
  api: ApiClient,
  artifact_id: string,
  body: AssetRevisionPublishInput,
  current_version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/artifacts/${encodeURIComponent(artifact_id)}/publish`,
    body,
    key,
    current_version,
    artifactView,
    signal,
  );
}

export function deliverArtifact(
  api: ApiClient,
  artifact_id: string,
  body: AssetDeliverInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/artifacts/${encodeURIComponent(artifact_id)}/deliver`,
    body,
    key,
    deliveryReceipt,
    signal,
  );
}

export function listDeliveries(
  api: ApiClient,
  query: { artifact_id?: string; origin_resource_id?: string; receiver_id?: string },
  signal: AbortSignal,
) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(query))
    if (value !== undefined && value.length > 0) search.set(key, value);
  search.set("limit", "100");
  return api.read(
    "/api/v1/asset-deliveries?" + search.toString(),
    deliveryPage,
    signal,
  );
}

export function receiveDelivery(
  api: ApiClient,
  delivery_id: string,
  body: AssetReceiveInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/asset-deliveries/${encodeURIComponent(delivery_id)}/receive`,
    body,
    key,
    deliveryReceipt,
    signal,
  );
}

export async function saveDownload(response: Response, filename: string) {
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}
