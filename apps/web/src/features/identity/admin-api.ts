import type { ValidateFunction } from "ajv";
import type { ApiClient } from "../../lib/api";

export type WorkbenchName = "employee" | "developer" | "governance";

export interface PermissionDescriptor {
  action: string;
  label: string;
  category: string;
  workbench: WorkbenchName;
}

export interface AdminRoleView {
  role_id: string;
  code: string;
  name: string;
  description: string;
  workbenches: WorkbenchName[];
  actions: string[];
  is_builtin: boolean;
  version: string;
  updated_at: string;
}

export interface AdminUserView {
  principal_id: string;
  subject: string;
  display_name: string;
  enabled: boolean;
  role_ids: string[];
  roles: AdminRoleView[];
  extra_actions: string[];
  allowed_workbenches: WorkbenchName[];
  effective_actions: string[];
  is_multi_role: boolean;
  policy_version: string;
  version: string;
  updated_at: string;
}

export interface SessionWorkbenchRole {
  role_id: string;
  code: string;
  name: string;
  workbenches: WorkbenchName[];
}

export interface SessionWorkbenchProfile {
  principal_id: string;
  subject: string;
  display_name: string;
  roles: SessionWorkbenchRole[];
  allowed_workbenches: WorkbenchName[];
  default_workbench: WorkbenchName;
  is_multi_role: boolean;
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const isWorkbenchName = (value: unknown): value is WorkbenchName =>
  value === "employee" || value === "developer" || value === "governance";

export const workbenchProfileValidator = ((data: unknown): data is SessionWorkbenchProfile => {
  if (!isRecord(data)) return false;
  return (
    typeof data.principal_id === "string" &&
    typeof data.subject === "string" &&
    typeof data.display_name === "string" &&
    Array.isArray(data.allowed_workbenches) &&
    data.allowed_workbenches.every(isWorkbenchName) &&
    isWorkbenchName(data.default_workbench) &&
    typeof data.is_multi_role === "boolean"
  );
}) as ValidateFunction<SessionWorkbenchProfile>;

const permissionListValidator = ((data: unknown): data is PermissionDescriptor[] =>
  Array.isArray(data) &&
  data.every(
    (item) =>
      isRecord(item) &&
      typeof item.action === "string" &&
      typeof item.label === "string" &&
      typeof item.category === "string",
  )) as ValidateFunction<PermissionDescriptor[]>;

const roleValidator = ((data: unknown): data is AdminRoleView =>
  isRecord(data) &&
  typeof data.role_id === "string" &&
  typeof data.code === "string" &&
  typeof data.name === "string" &&
  Array.isArray(data.workbenches) &&
  Array.isArray(data.actions)) as ValidateFunction<AdminRoleView>;

const roleListValidator = ((data: unknown): data is AdminRoleView[] =>
  Array.isArray(data) && data.every((item) => roleValidator(item))) as ValidateFunction<AdminRoleView[]>;

const userValidator = ((data: unknown): data is AdminUserView =>
  isRecord(data) &&
  typeof data.principal_id === "string" &&
  typeof data.subject === "string" &&
  typeof data.display_name === "string" &&
  typeof data.enabled === "boolean" &&
  Array.isArray(data.role_ids)) as ValidateFunction<AdminUserView>;

const userListValidator = ((data: unknown): data is AdminUserView[] =>
  Array.isArray(data) && data.every((item) => userValidator(item))) as ValidateFunction<AdminUserView[]>;

export function listAdminPermissions(api: ApiClient, signal: AbortSignal) {
  return api.read("/api/v1/admin/permissions", permissionListValidator, signal);
}

export function listAdminRoles(api: ApiClient, signal: AbortSignal) {
  return api.read("/api/v1/admin/roles", roleListValidator, signal);
}

export function createAdminRole(
  api: ApiClient,
  body: {
    code: string;
    name: string;
    description: string;
    workbenches: WorkbenchName[];
    actions: string[];
  },
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/admin/roles",
    body,
    `admin-role-create-${crypto.randomUUID()}`,
    roleValidator,
    signal,
  );
}

export function updateAdminRole(
  api: ApiClient,
  roleId: string,
  body: {
    name?: string;
    description?: string;
    workbenches?: WorkbenchName[];
    actions?: string[];
    expected_version: string;
  },
  signal: AbortSignal,
) {
  return api.patchVersioned(
    `/api/v1/admin/roles/${encodeURIComponent(roleId)}`,
    body,
    `admin-role-update-${roleId}-${crypto.randomUUID()}`,
    body.expected_version,
    roleValidator,
    signal,
  );
}

export function listAdminUsers(api: ApiClient, signal: AbortSignal) {
  return api.read("/api/v1/admin/users", userListValidator, signal);
}

export function createAdminUser(
  api: ApiClient,
  body: {
    subject: string;
    display_name: string;
    password: string;
    enabled: boolean;
    role_ids: string[];
    extra_actions?: string[];
  },
  signal: AbortSignal,
) {
  return api.write(
    "/api/v1/admin/users",
    body,
    `admin-user-create-${crypto.randomUUID()}`,
    userValidator,
    signal,
  );
}

export function updateAdminUser(
  api: ApiClient,
  principalId: string,
  body: {
    display_name?: string;
    password?: string;
    enabled?: boolean;
    role_ids?: string[];
    extra_actions?: string[];
    expected_version: string;
  },
  signal: AbortSignal,
) {
  return api.patchVersioned(
    `/api/v1/admin/users/${encodeURIComponent(principalId)}`,
    body,
    `admin-user-update-${principalId}-${crypto.randomUUID()}`,
    body.expected_version,
    userValidator,
    signal,
  );
}
