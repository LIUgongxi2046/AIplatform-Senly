import type {
  ApplicationPatchInput,
  ApplicationPage,
  ApplicationSchemaDocument,
  ApplicationView,
  ApplicationWorkflowInput,
  ApplicationWorkflowView,
  AssetContentView,
  AssetRevisionPage,
  CatalogPublishInput,
  CatalogReviewInput,
  CatalogSubmitInput,
  ProjectCreateInput,
  ProjectPage,
  ProjectView,
  WorkflowPackage,
  WorkflowPackageCopy,
  WorkflowPackagePreview,
  WorkflowPackagePreviewInput,
  WorkflowPackageReplacement,
} from "@senly/contracts/catalog";
import type {
  StartEvaluationInput,
  StartEvaluationResult,
} from "@senly/contracts/core";
import type { EvaluationView } from "@senly/contracts/quality";
import type {
  SchemaDebugHistory,
  SchemaDebugInput,
  SchemaDebugView,
} from "@senly/contracts/runtime";
import type { ViewContext } from "../../app/context";
import type { ApiClient } from "../../lib/api";
import { checked, validator } from "../../lib/schema";
import { modelCallValidator, modelPageValidator } from "../model_gateway/api";

const catalog = "urn:senly:lld:catalog:1.0.0";
const core = "urn:senly:lld:core:1.0.0";
const quality = "urn:senly:lld:quality:1.0.0";
const runtime = "urn:senly:lld:runtime:1.0.0";
const projectView = validator<ProjectView>(catalog, "ProjectView");
const applicationView = validator<ApplicationView>(catalog, "ApplicationView");
const projectPage = validator<ProjectPage>(catalog, "ProjectPage");
const applicationPage = validator<ApplicationPage>(catalog, "ApplicationPage");
const assetRevisionPage = validator<AssetRevisionPage>(catalog, "AssetRevisionPage");
const startEvaluationResult = validator<StartEvaluationResult>(
  core,
  "StartEvaluationResult",
);
const evaluationView = validator<EvaluationView>(quality, "EvaluationView");
const assetContentView = validator<AssetContentView>(
  catalog,
  "AssetContentView",
);
const applicationSchema = validator<ApplicationSchemaDocument>(
  catalog,
  "ApplicationSchemaDocument",
);
const workflowView = validator<ApplicationWorkflowView>(
  catalog,
  "ApplicationWorkflowView",
);
const workflowInput = validator<ApplicationWorkflowInput>(
  catalog,
  "ApplicationWorkflowInput",
);
const workflowPackage = validator<WorkflowPackage>(catalog, "WorkflowPackage");
const workflowPackagePreviewInput = validator<WorkflowPackagePreviewInput>(
  catalog,
  "WorkflowPackagePreviewInput",
);
const workflowPackagePreview = validator<WorkflowPackagePreview>(
  catalog,
  "WorkflowPackagePreview",
);
const packageCopy = validator<WorkflowPackageCopy>(
  catalog,
  "WorkflowPackageCopy",
);
const packageReplacement = validator<WorkflowPackageReplacement>(
  catalog,
  "WorkflowPackageReplacement",
);

function workflowPackagePath(applicationId: string) {
  return `/api/v1/applications/${encodeURIComponent(applicationId)}/workflow-package`;
}

export function exportWorkflowPackage(
  api: ApiClient,
  applicationId: string,
  revision: string,
  signal: AbortSignal,
) {
  return api.read(
    workflowPackagePath(applicationId) +
      "?" +
      new URLSearchParams({ revision }),
    workflowPackage,
    signal,
  );
}

export function previewWorkflowPackage(
  api: ApiClient,
  applicationId: string,
  source: unknown,
  signal: AbortSignal,
) {
  return api.write(
    `/api/v1/applications/${encodeURIComponent(applicationId)}/preview-workflow-package`,
    checked(workflowPackagePreviewInput, source),
    crypto.randomUUID(),
    workflowPackagePreview,
    signal,
  );
}

export function replaceWorkflowPackage(
  api: ApiClient,
  applicationId: string,
  body: WorkflowPackageReplacement,
  key: string,
  revision: string,
  signal: AbortSignal,
) {
  return api.putVersioned(
    workflowPackagePath(applicationId),
    checked(packageReplacement, body),
    key,
    revision,
    workflowView,
    signal,
  );
}

export function copyWorkflowPackage(
  api: ApiClient,
  sourceId: string,
  body: WorkflowPackageCopy,
  key: string,
  revision: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/applications/${encodeURIComponent(sourceId)}/copy-workflow-package`,
    checked(packageCopy, body),
    key,
    revision,
    applicationView,
    signal,
  );
}

export function getApplicationWorkflow(
  api: ApiClient,
  applicationId: string,
  signal: AbortSignal,
  revision?: string,
) {
  return api.read(
    "/api/v1/applications/" +
      encodeURIComponent(applicationId) +
      "/workflow" +
      (revision ? "?" + new URLSearchParams({ revision }) : ""),
    workflowView,
    signal,
  );
}

export function saveApplicationWorkflow(
  api: ApiClient,
  applicationId: string,
  draft: ApplicationWorkflowInput,
  key: string,
  revision: string,
  signal: AbortSignal,
) {
  return api.putVersioned(
    "/api/v1/applications/" + encodeURIComponent(applicationId) + "/workflow",
    checked(workflowInput, draft),
    key,
    revision,
    workflowView,
    signal,
  );
}

export function scopeAllows(
  session: Awaited<ReturnType<ApiClient["session"]>>,
  context: ViewContext,
  resource: string,
  action: string,
) {
  return session.capabilities.some(
    (grant) =>
      grant.action === action &&
      grant.resource_id === resource &&
      grant.organization_id === context.organization_id &&
      grant.environment_id === context.environment_id &&
      grant.purpose === context.purpose,
  );
}

export async function readAll<T>(
  load: (query: string) => Promise<{ items: T[]; next_cursor: string | null }>,
): Promise<T[]> {
  const items: T[] = [];
  const cursors = new Set<string>();
  const query = new URLSearchParams({ limit: "100" });
  for (;;) {
    const page = await load(query.toString());
    items.push(...page.items);
    if (!page.next_cursor) return items;
    if (cursors.has(page.next_cursor))
      throw new Error("项目目录返回了重复游标");
    cursors.add(page.next_cursor);
    query.set("cursor", page.next_cursor);
  }
}

export async function loadProjectDirectory(
  api: ApiClient,
  context: ViewContext,
  signal: AbortSignal,
) {
  const session = await api.session(signal);
  const can = (action: string) =>
    scopeAllows(session, context, context.organization_id, action);
  const canReadApplications = can("application.read");
  const [projects, applications] = await Promise.all([
    readAll((query) =>
      api.read(`/api/v1/projects?${query}`, projectPage, signal),
    ),
    canReadApplications
      ? readAll((query) =>
          api.read(`/api/v1/applications?${query}`, applicationPage, signal),
        )
      : null,
  ]);
  return {
    projects,
    applications,
    principal: session.principal,
    canCreate: can("project.create") && can("application.create"),
  };
}

export async function loadProjectConfiguration(
  api: ApiClient,
  context: ViewContext,
  projectId: string,
  signal: AbortSignal,
  includeModels = true,
) {
  const [session, project] = await Promise.all([
    api.session(signal),
    api.read(
      `/api/v1/projects/${encodeURIComponent(projectId)}`,
      projectView,
      signal,
    ),
  ]);
  const has = (resource: string, action: string) =>
    scopeAllows(session, context, resource, action);
  const [projects, applications, models] = await Promise.all([
    has(context.organization_id, "project.read")
      ? readAll((query) =>
          api.read(`/api/v1/projects?${query}`, projectPage, signal),
        )
      : [project],
    has(context.organization_id, "application.read")
      ? readAll((query) =>
          api.read(
            `/api/v1/applications?${query}&project_id=${encodeURIComponent(projectId)}`,
            applicationPage,
            signal,
          ),
        )
      : [],
    includeModels
      ? readAll((query) =>
          api.read(`/api/v1/models?${query}`, modelPageValidator, signal),
        )
      : [],
  ]);
  return {
    project,
    projects,
    applications,
    models,
    canCreateApplication: has(context.organization_id, "application.create"),
    readableSchemaRefs: new Set(
      applications
        .flatMap(({ definition }) => [
          definition.input_schema_ref,
          definition.output_schema_ref,
        ])
        .filter((id) => has(id, "asset_content.read")),
    ),
    editable: applications
      .filter((app) => has(app.application_id, "application.update_draft"))
      .map((app) => app.application_id),
    exportable: new Set(
      applications
        .filter((app) => has(app.application_id, "application.export"))
        .map((app) => app.application_id),
    ),
    debuggable: new Set(
      applications
        .filter((app) => has(app.application_id, "application.debug"))
        .map((app) => app.application_id),
    ),
  };
}

function debugPath(applicationId: string) {
  return (
    "/api/v1/applications/" + encodeURIComponent(applicationId) + "/debug-runs"
  );
}

export function listSchemaDebug(
  api: ApiClient,
  applicationId: string,
  signal: AbortSignal,
  filters: { limit?: number; runId?: string; cursor?: string | null } = {},
) {
  const query = new URLSearchParams();
  if (filters.limit !== undefined) query.set("limit", String(filters.limit));
  if (filters.runId !== undefined) query.set("run_id", filters.runId);
  if (filters.cursor) query.set("cursor", filters.cursor);
  return api.read(
    debugPath(applicationId) + (query.size ? "?" + query.toString() : ""),
    validator<SchemaDebugHistory>(runtime, "SchemaDebugHistory"),
    signal,
  );
}

export function startSchemaDebug(
  api: ApiClient,
  applicationId: string,
  body: SchemaDebugInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    debugPath(applicationId),
    body,
    key,
    validator<SchemaDebugView>(runtime, "SchemaDebugView"),
    signal,
  );
}

export function resumeSchemaDebug(
  api: ApiClient,
  applicationId: string,
  runId: string,
  signal: AbortSignal,
) {
  return api.write(
    `${debugPath(applicationId)}/${encodeURIComponent(runId)}/resume`,
    {},
    crypto.randomUUID(),
    validator<SchemaDebugView>(runtime, "SchemaDebugView"),
    signal,
  );
}

export type WorkflowCallScope = {
  applicationId: string;
  runId: string;
  callId: string;
};

function workflowReceiptPath(scope: WorkflowCallScope) {
  return `${debugPath(scope.applicationId)}/${encodeURIComponent(scope.runId)}/calls/${encodeURIComponent(scope.callId)}/original-receipt`;
}

export function readWorkflowModelCall(
  api: ApiClient,
  scope: WorkflowCallScope,
  signal: AbortSignal,
) {
  return api.read(workflowReceiptPath(scope), modelCallValidator, signal);
}

export function reconcileWorkflowModelCall(
  api: ApiClient,
  scope: WorkflowCallScope,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    workflowReceiptPath(scope),
    {},
    key,
    modelCallValidator,
    signal,
    version,
  );
}

export async function readApplicationSchema(
  api: ApiClient,
  context: ViewContext,
  contentId: string,
  signal: AbortSignal,
) {
  const asset = await api.read(
    "/api/v1/asset-contents/" + encodeURIComponent(contentId),
    assetContentView,
    signal,
  );
  if (
    asset.kind !== "APPLICATION_SCHEMA" ||
    asset.schema_version !== "1.0.0" ||
    asset.content_id !== contentId ||
    asset.environment_id !== context.environment_id ||
    asset.organization_id !== context.organization_id ||
    !applicationSchema(asset.content)
  ) {
    throw new Error("应用 Schema 与固定引用不匹配");
  }
  return asset.content.schema;
}

export function createProject(
  api: ApiClient,
  body: ProjectCreateInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write("/api/v1/projects", body, key, projectView, signal);
}

export function readApplication(
  api: ApiClient,
  applicationId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/applications/${encodeURIComponent(applicationId)}`,
    applicationView,
    signal,
  );
}

export function readPublishedApplication(
  api: ApiClient,
  applicationId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/applications/${encodeURIComponent(applicationId)}?published=true`,
    applicationView,
    signal,
  );
}

export function listPublishedApplications(api: ApiClient, signal: AbortSignal) {
  return readAll((query) =>
    api.read(`/api/v1/applications?${query}&status=Published`, applicationPage, signal),
  );
}

export function readAgentProject(api: ApiClient, projectId: string, signal: AbortSignal) {
  return api.read(`/api/v1/projects/${encodeURIComponent(projectId)}`, projectView, signal);
}

export function updateApplication(
  api: ApiClient,
  application: ApplicationView,
  body: ApplicationPatchInput,
  key: string,
  signal: AbortSignal,
) {
  return api.patchVersioned(
    `/api/v1/applications/${encodeURIComponent(application.application_id)}`,
    body,
    key,
    application.version,
    applicationView,
    signal,
  );
}

export function submitApplication(
  api: ApiClient,
  application: ApplicationView,
  body: CatalogSubmitInput,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/applications/${encodeURIComponent(application.application_id)}/submit`,
    body,
    key,
    application.version,
    applicationView,
    signal,
  );
}

export function reviewApplication(
  api: ApiClient,
  application: ApplicationView,
  body: CatalogReviewInput,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/applications/${encodeURIComponent(application.application_id)}/review`,
    body,
    key,
    application.version,
    applicationView,
    signal,
  );
}

export function publishApplication(
  api: ApiClient,
  application: ApplicationView,
  body: CatalogPublishInput,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    `/api/v1/applications/${encodeURIComponent(application.application_id)}/publish`,
    body,
    key,
    application.version,
    applicationView,
    signal,
  );
}

export function startEvaluation(
  api: ApiClient,
  body: StartEvaluationInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/evaluations",
    body,
    key,
    startEvaluationResult,
    signal,
  );
}

export function getEvaluation(
  api: ApiClient,
  evaluationId: string,
  signal: AbortSignal,
) {
  return api.read(
    `/api/v1/evaluations/${encodeURIComponent(evaluationId)}`,
    evaluationView,
    signal,
  );
}

export function listPublishedAssets(
  api: ApiClient,
  kind: string,
  signal: AbortSignal,
) {
  return readAll((query) =>
    api.read(
      `/api/v1/asset-revisions?${query}&kind=${encodeURIComponent(kind)}&status=Published`,
      assetRevisionPage,
      signal,
    ),
  );
}
