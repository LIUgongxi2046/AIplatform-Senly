// 依据model-export.schema.json生成预览，通过文件编辑工具维护类型。
export type ModelExportId = string;
export type ModelExportVersion = string;
export type ModelExportTime = string;
export type ModelExportFilterValue = string | null;
export interface ModelDirectoryExportModel {
  model_id: ModelExportId;
  version: ModelExportVersion;
  document: {
    environment_id: string;
    organization_id: string;
    model_id: string;
    version: string;
    created_at: string;
    created_by: string;
    updated_at: string;
    name: string;
    owner_id: string;
    revision: string;
    definition: Definition;
    status: "Draft" | "Verified" | "Enabled" | "Retiring" | "Disabled";
    verification_state: "NOT_RUN" | "Pending" | "Passed" | "Failed" | "Unknown";
    verification_ref: string | null;
    verification_revision: string | null;
    active_configuration: {
      revision: string;
      definition: Definition;
      verification_ref: string;
      policy_version: string;
      activated_at: string;
      activated_by: string;
    } | null;
    exit_plan: {
      effective_at: string;
      existing_run_set_ref: string;
      continuation_policy_ref: string;
      owner_id: string;
      decision_ref: string;
    } | null;
    last_access_request_ref: string | null;
    impact_snapshot_ref: string | null;
  };
}
export interface Definition {
  provider: string;
  model_version: string;
  endpoint_ref: string;
  region: string;
  credential_ref: string;
  auth_policy_ref: string;
  capabilities: [
    {
      name: string;
      input_schema_ref: string;
      output_schema_ref: string;
      limits_ref: string;
    },
    ...{
      name: string;
      input_schema_ref: string;
      output_schema_ref: string;
      limits_ref: string;
    }[],
  ];
  input_limits_ref: string;
  output_limits_ref: string;
  usage_schema_ref: string;
  usage_mapping_ref: string;
  pricing_version: string;
  native_unit: string;
  data_policy_ref: string;
  retention_policy_id: string;
  service_objective_ref: string;
  timeout_ms: number;
}
export interface ModelDirectoryExportHistory {
  basis: string;
  prior_versions: ModelExportVersion[];
  note: string | null;
  backfilled: boolean;
}
export interface ModelDirectoryExportResult {
  schema_version: "1.0.0";
  environment_id: ModelExportId;
  organization_id: ModelExportId;
  export_id: ModelExportId;
  snapshot_id: ModelExportId;
  run_id: ModelExportId;
  step_id: ModelExportId;
  job_id: ModelExportId;
  scope_version: number;
  as_of: ModelExportTime;
  watermark: number;
  filters: {
    [k: string]: ModelExportFilterValue;
  };
  purpose: string;
  generated_at: ModelExportTime;
  models: ModelDirectoryExportModel[];
  history: ModelDirectoryExportHistory;
}
