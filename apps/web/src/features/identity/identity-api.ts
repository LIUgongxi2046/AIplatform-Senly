import type {
  AuthorizationRoleDefinition,
  AuthorizationRolePage,
  AuthorizationRoleView,
  CredentialReferenceDefinition,
  CredentialReferencePage,
  CredentialReferenceView,
  CredentialRotationInput,
  CredentialVerificationInput,
  IdentityCorrectionInput,
  IdentityMappingPage,
  IdentityMappingPatchInput,
  IdentityMappingView,
  IdentityStateInput,
  IdentityVerifyInput,
  OrganizationDefinition,
  OrganizationPage,
  OrganizationView,
  ResourceAuthorizationInput,
  ResourceAuthorizationPage,
  ResourceAuthorizationView,
  ServiceDelegationInput,
  ServiceIdentityDefinition,
  ServiceIdentityPage,
  ServiceIdentityView,
  WorkspaceDefinition,
  WorkspacePage,
  WorkspaceView,
} from "@senly/contracts/identity";
import type {
  GrantDecisionInput,
  GrantEnableInput,
  GrantStateInput,
  GrantVerificationInput,
} from "@senly/contracts/capabilities";
import type { AuditPage } from "@senly/contracts/governance";
import type { ApiClient } from "../../lib/api";
import { validator } from "../../lib/schema";

const IDENTITY = "urn:senly:lld:identity:1.0.0";
const GOVERNANCE = "urn:senly:lld:governance:1.0.0";

export const organizationPageValidator = validator<OrganizationPage>(
  IDENTITY,
  "OrganizationPage",
);
export const organizationValidator = validator<OrganizationView>(
  IDENTITY,
  "OrganizationView",
);
export const identityMappingPageValidator = validator<IdentityMappingPage>(
  IDENTITY,
  "IdentityMappingPage",
);
export const identityMappingValidator = validator<IdentityMappingView>(
  IDENTITY,
  "IdentityMappingView",
);
export const authorizationRolePageValidator = validator<AuthorizationRolePage>(
  IDENTITY,
  "AuthorizationRolePage",
);
export const authorizationRoleValidator = validator<AuthorizationRoleView>(
  IDENTITY,
  "AuthorizationRoleView",
);
export const serviceIdentityPageValidator = validator<ServiceIdentityPage>(
  IDENTITY,
  "ServiceIdentityPage",
);
export const serviceIdentityValidator = validator<ServiceIdentityView>(
  IDENTITY,
  "ServiceIdentityView",
);
export const workspacePageValidator = validator<WorkspacePage>(
  IDENTITY,
  "WorkspacePage",
);
export const workspaceValidator = validator<WorkspaceView>(
  IDENTITY,
  "WorkspaceView",
);
export const resourceAuthorizationPageValidator =
  validator<ResourceAuthorizationPage>(IDENTITY, "ResourceAuthorizationPage");
export const resourceAuthorizationValidator =
  validator<ResourceAuthorizationView>(IDENTITY, "ResourceAuthorizationView");
export const credentialReferencePageValidator =
  validator<CredentialReferencePage>(IDENTITY, "CredentialReferencePage");
export const credentialReferenceValidator = validator<CredentialReferenceView>(
  IDENTITY,
  "CredentialReferenceView",
);
export const auditPageValidator = validator<AuditPage>(GOVERNANCE, "AuditPage");

export type DirectoryQuery = {
  cursor?: string | null;
  limit?: number;
  filters?: Record<string, string>;
};

export function directoryPath(resource: string, query: DirectoryQuery = {}) {
  const parameters = new URLSearchParams({ limit: String(query.limit ?? 20) });
  for (const [name, value] of Object.entries(query.filters ?? {})) {
    if (value) parameters.set(name, value);
  }
  if (query.cursor) parameters.set("cursor", query.cursor);
  return `/api/v1/${resource}?${parameters}`;
}

function detailPath(resource: string, id: string) {
  return `/api/v1/${resource}/${encodeURIComponent(id)}`;
}

function commandPath(resource: string, id: string, command: string) {
  return `${detailPath(resource, id)}/${command}`;
}

function historyPath(resource: string, id: string, limit = 50) {
  return `${detailPath(resource, id)}/history?limit=${limit}`;
}

export function listOrganizations(
  api: ApiClient,
  query: DirectoryQuery,
  signal: AbortSignal,
) {
  return api.read(
    directoryPath("organizations", query),
    organizationPageValidator,
    signal,
  );
}

export function getOrganization(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
) {
  return api.read(
    detailPath("organizations", id),
    organizationValidator,
    signal,
  );
}

export function createOrganization(
  api: ApiClient,
  definition: OrganizationDefinition,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/organizations",
    definition,
    key,
    organizationValidator,
    signal,
  );
}

export function updateOrganization(
  api: ApiClient,
  id: string,
  definition: OrganizationDefinition,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.patchVersioned(
    detailPath("organizations", id),
    definition,
    key,
    version,
    organizationValidator,
    signal,
  );
}

export function disableOrganization(
  api: ApiClient,
  id: string,
  input: IdentityStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("organizations", id, "disable"),
    input,
    key,
    version,
    organizationValidator,
    signal,
  );
}

export function organizationHistory(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
  limit = 50,
) {
  return api.read(
    historyPath("organizations", id, limit),
    auditPageValidator,
    signal,
  );
}

export function listIdentityMappings(
  api: ApiClient,
  query: DirectoryQuery,
  signal: AbortSignal,
) {
  return api.read(
    directoryPath("identity-mappings", query),
    identityMappingPageValidator,
    signal,
  );
}

export function getIdentityMapping(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
) {
  return api.read(
    detailPath("identity-mappings", id),
    identityMappingValidator,
    signal,
  );
}

export function updateIdentityMapping(
  api: ApiClient,
  id: string,
  patch: IdentityMappingPatchInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.patchVersioned(
    detailPath("identity-mappings", id),
    patch,
    key,
    version,
    identityMappingValidator,
    signal,
  );
}

export function verifyIdentityMapping(
  api: ApiClient,
  id: string,
  input: IdentityVerifyInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("identity-mappings", id, "verify"),
    input,
    key,
    version,
    identityMappingValidator,
    signal,
  );
}

export function correctIdentityMapping(
  api: ApiClient,
  id: string,
  input: IdentityCorrectionInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("identity-mappings", id, "correct"),
    input,
    key,
    version,
    identityMappingValidator,
    signal,
  );
}

export function disableIdentityMapping(
  api: ApiClient,
  id: string,
  input: IdentityStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("identity-mappings", id, "disable"),
    input,
    key,
    version,
    identityMappingValidator,
    signal,
  );
}

export function identityMappingHistory(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
  limit = 50,
) {
  return api.read(
    historyPath("identity-mappings", id, limit),
    auditPageValidator,
    signal,
  );
}

export function listAuthorizationRoles(
  api: ApiClient,
  query: DirectoryQuery,
  signal: AbortSignal,
) {
  return api.read(
    directoryPath("authorization-roles", query),
    authorizationRolePageValidator,
    signal,
  );
}

export function getAuthorizationRole(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
) {
  return api.read(
    detailPath("authorization-roles", id),
    authorizationRoleValidator,
    signal,
  );
}

export function createAuthorizationRole(
  api: ApiClient,
  definition: AuthorizationRoleDefinition,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/authorization-roles",
    definition,
    key,
    authorizationRoleValidator,
    signal,
  );
}

export function updateAuthorizationRole(
  api: ApiClient,
  id: string,
  definition: AuthorizationRoleDefinition,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.patchVersioned(
    detailPath("authorization-roles", id),
    definition,
    key,
    version,
    authorizationRoleValidator,
    signal,
  );
}

export function approveAuthorizationRole(
  api: ApiClient,
  id: string,
  input: IdentityStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("authorization-roles", id, "approve"),
    input,
    key,
    version,
    authorizationRoleValidator,
    signal,
  );
}

export function disableAuthorizationRole(
  api: ApiClient,
  id: string,
  input: IdentityStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("authorization-roles", id, "disable"),
    input,
    key,
    version,
    authorizationRoleValidator,
    signal,
  );
}

export function authorizationRoleHistory(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
  limit = 50,
) {
  return api.read(
    historyPath("authorization-roles", id, limit),
    auditPageValidator,
    signal,
  );
}

export function listServiceIdentities(
  api: ApiClient,
  query: DirectoryQuery,
  signal: AbortSignal,
) {
  return api.read(
    directoryPath("service-identities", query),
    serviceIdentityPageValidator,
    signal,
  );
}

export function getServiceIdentity(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
) {
  return api.read(
    detailPath("service-identities", id),
    serviceIdentityValidator,
    signal,
  );
}

export function createServiceIdentity(
  api: ApiClient,
  definition: ServiceIdentityDefinition,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/service-identities",
    definition,
    key,
    serviceIdentityValidator,
    signal,
  );
}

export function updateServiceIdentity(
  api: ApiClient,
  id: string,
  definition: ServiceIdentityDefinition,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.patchVersioned(
    detailPath("service-identities", id),
    definition,
    key,
    version,
    serviceIdentityValidator,
    signal,
  );
}

export function verifyServiceIdentity(
  api: ApiClient,
  id: string,
  input: IdentityVerifyInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("service-identities", id, "verify"),
    input,
    key,
    version,
    serviceIdentityValidator,
    signal,
  );
}

export function delegateServiceIdentity(
  api: ApiClient,
  id: string,
  input: ServiceDelegationInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("service-identities", id, "delegate"),
    input,
    key,
    version,
    serviceIdentityValidator,
    signal,
  );
}

export function revokeServiceIdentity(
  api: ApiClient,
  id: string,
  input: IdentityStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("service-identities", id, "revoke"),
    input,
    key,
    version,
    serviceIdentityValidator,
    signal,
  );
}

export function serviceIdentityHistory(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
  limit = 50,
) {
  return api.read(
    historyPath("service-identities", id, limit),
    auditPageValidator,
    signal,
  );
}

export function listWorkspaces(
  api: ApiClient,
  query: DirectoryQuery,
  signal: AbortSignal,
) {
  return api.read(
    directoryPath("workspaces", query),
    workspacePageValidator,
    signal,
  );
}

export function getWorkspace(api: ApiClient, id: string, signal: AbortSignal) {
  return api.read(detailPath("workspaces", id), workspaceValidator, signal);
}

export function createWorkspace(
  api: ApiClient,
  definition: WorkspaceDefinition,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/workspaces",
    definition,
    key,
    workspaceValidator,
    signal,
  );
}

export function updateWorkspace(
  api: ApiClient,
  id: string,
  definition: WorkspaceDefinition,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.patchVersioned(
    detailPath("workspaces", id),
    definition,
    key,
    version,
    workspaceValidator,
    signal,
  );
}

export function verifyWorkspace(
  api: ApiClient,
  id: string,
  input: IdentityVerifyInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("workspaces", id, "verify"),
    input,
    key,
    version,
    workspaceValidator,
    signal,
  );
}

export function disableWorkspace(
  api: ApiClient,
  id: string,
  input: IdentityStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("workspaces", id, "disable"),
    input,
    key,
    version,
    workspaceValidator,
    signal,
  );
}

export function workspaceHistory(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
  limit = 50,
) {
  return api.read(
    historyPath("workspaces", id, limit),
    auditPageValidator,
    signal,
  );
}

export function listResourceAuthorizations(
  api: ApiClient,
  query: DirectoryQuery,
  signal: AbortSignal,
) {
  return api.read(
    directoryPath("resource-authorizations", query),
    resourceAuthorizationPageValidator,
    signal,
  );
}

export function getResourceAuthorization(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
) {
  return api.read(
    detailPath("resource-authorizations", id),
    resourceAuthorizationValidator,
    signal,
  );
}

export function createResourceAuthorization(
  api: ApiClient,
  definition: ResourceAuthorizationInput,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/resource-authorizations",
    definition,
    key,
    resourceAuthorizationValidator,
    signal,
  );
}

export function approveResourceAuthorization(
  api: ApiClient,
  id: string,
  input: GrantDecisionInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("resource-authorizations", id, "approve"),
    input,
    key,
    version,
    resourceAuthorizationValidator,
    signal,
  );
}

export function verifyResourceAuthorization(
  api: ApiClient,
  id: string,
  input: GrantVerificationInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("resource-authorizations", id, "verify"),
    input,
    key,
    version,
    resourceAuthorizationValidator,
    signal,
  );
}

export function enableResourceAuthorization(
  api: ApiClient,
  id: string,
  input: GrantEnableInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("resource-authorizations", id, "enable"),
    input,
    key,
    version,
    resourceAuthorizationValidator,
    signal,
  );
}

export function disableResourceAuthorization(
  api: ApiClient,
  id: string,
  input: GrantStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("resource-authorizations", id, "disable"),
    input,
    key,
    version,
    resourceAuthorizationValidator,
    signal,
  );
}

export function revokeResourceAuthorization(
  api: ApiClient,
  id: string,
  input: GrantStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("resource-authorizations", id, "revoke"),
    input,
    key,
    version,
    resourceAuthorizationValidator,
    signal,
  );
}

export function resourceAuthorizationHistory(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
  limit = 50,
) {
  return api.read(
    historyPath("resource-authorizations", id, limit),
    auditPageValidator,
    signal,
  );
}

export function listCredentialReferences(
  api: ApiClient,
  query: DirectoryQuery,
  signal: AbortSignal,
) {
  return api.read(
    directoryPath("credential-references", query),
    credentialReferencePageValidator,
    signal,
  );
}

export function getCredentialReference(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
) {
  return api.read(
    detailPath("credential-references", id),
    credentialReferenceValidator,
    signal,
  );
}

export function createCredentialReference(
  api: ApiClient,
  definition: CredentialReferenceDefinition,
  key: string,
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/credential-references",
    definition,
    key,
    credentialReferenceValidator,
    signal,
  );
}

export function updateCredentialReference(
  api: ApiClient,
  id: string,
  definition: CredentialReferenceDefinition,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.patchVersioned(
    detailPath("credential-references", id),
    definition,
    key,
    version,
    credentialReferenceValidator,
    signal,
  );
}

export function rotateCredentialReference(
  api: ApiClient,
  id: string,
  input: CredentialRotationInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("credential-references", id, "rotate"),
    input,
    key,
    version,
    credentialReferenceValidator,
    signal,
  );
}

export function verifyCredentialReference(
  api: ApiClient,
  id: string,
  input: CredentialVerificationInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("credential-references", id, "verify"),
    input,
    key,
    version,
    credentialReferenceValidator,
    signal,
  );
}

export function recoverCredentialReference(
  api: ApiClient,
  id: string,
  input: CredentialRotationInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("credential-references", id, "recover"),
    input,
    key,
    version,
    credentialReferenceValidator,
    signal,
  );
}

export function revokeCredentialReference(
  api: ApiClient,
  id: string,
  input: IdentityStateInput,
  version: string,
  key: string,
  signal: AbortSignal,
) {
  return api.writeVersioned(
    commandPath("credential-references", id, "revoke"),
    input,
    key,
    version,
    credentialReferenceValidator,
    signal,
  );
}

export function credentialReferenceHistory(
  api: ApiClient,
  id: string,
  signal: AbortSignal,
  limit = 50,
) {
  return api.read(
    historyPath("credential-references", id, limit),
    auditPageValidator,
    signal,
  );
}
