import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ValidateFunction } from "ajv";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
import {
  ActionButton,
  ActionLink,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Panel,
  RecordTable,
} from "../../components/screen";
import { listClientReleases } from "../desktop/api";
import { getContextTerms, idempotencyKey } from "./api";

type SupportCategory =
  | "USAGE"
  | "DEVICE"
  | "VOICE"
  | "PERMISSION"
  | "CONTENT"
  | "DATA"
  | "RULE"
  | "INTERFACE"
  | "PRODUCT"
  | "TRAINING";

interface SupportItemView {
  resource_id: string;
  version: string;
  created_at: string;
  state: string;
  requester_id: string;
  owner_id: string | null;
  definition: {
    category: string;
    description: string;
    scope_ref: string;
    run_id: string | null;
    device_id: string | null;
    task_cohort_id: string | null;
    contact_ref: string;
  };
}

interface SupportItemPage {
  items: SupportItemView[];
  next_cursor: string | null;
  as_of: string;
}

function validated<T>(check: (value: unknown) => boolean): ValidateFunction<T> {
  return ((value: unknown) => check(value)) as unknown as ValidateFunction<T>;
}

const supportItemValidator = validated<SupportItemView>(
  (value) =>
    typeof value === "object" &&
    value !== null &&
    typeof (value as { resource_id?: unknown }).resource_id === "string",
);

const supportPageValidator = validated<SupportItemPage>(
  (value) =>
    typeof value === "object" &&
    value !== null &&
    Array.isArray((value as { items?: unknown }).items),
);

export function HelpSupportPage({ context, api, workbench }: ScreenProps) {
  const queryClient = useQueryClient();
  const [category, setCategory] = useState<SupportCategory>("USAGE");
  const [description, setDescription] = useState("");
  const [runIdText, setRunIdText] = useState("");

  const supportQuery = useQuery({
    queryKey: resourceKey(context, "help-support-items"),
    queryFn: ({ signal }) =>
      api.read("/api/v1/support-items?limit=20", supportPageValidator, signal),
  });

  const termsQuery = useQuery({
    queryKey: resourceKey(context, "help-terms"),
    queryFn: ({ signal }) => getContextTerms(api, signal),
  });

  const releasesQuery = useQuery({
    queryKey: resourceKey(context, "help-client-releases"),
    queryFn: ({ signal }) => listClientReleases(api, signal),
  });

  const submitMutation = useMutation({
    mutationFn: () =>
      api.write(
        "/api/v1/support-items",
        {
          category,
          description: description.trim(),
          scope_ref: context.organization_id,
          run_id: runIdText.trim() || null,
          device_id: null,
          task_cohort_id: null,
          evidence_permission_ref: null,
          contact_ref: context.principal_id,
        },
        idempotencyKey("help-support"),
        supportItemValidator,
        new AbortController().signal,
      ),
    onSuccess: () => {
      setDescription("");
      setRunIdText("");
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "help-support-items") });
      supportQuery.refetch();
    },
  });

  const items = supportQuery.data?.items ?? [];
  const latestRelease = releasesQuery.data?.items[0] ?? null;

  return (
    <>
      <PageHead
        title="帮助与支持"
        back={{ id: "H01", label: "业务工作台" }}
        actions={
          <>
            <ActionLink href="#L05" label="处理条款与声明" kind="button" />
            <ActionLink href="#C01" label="客户支持台账" kind="button" />
          </>
        }
      />

      <Metrics
        items={[
          { label: "我的支持事项", value: String(items.length) },
          {
            label: "处理中/待闭环",
            value: String(items.filter((item) => item.state !== "Closed").length),
          },
          {
            label: "桌面客户端版本",
            value: latestRelease ? (latestRelease.client_version ?? latestRelease.version) : "未发布",
          },
          {
            label: "服务条款版本",
            value: termsQuery.data ? termsQuery.data.version_label : "-",
          },
        ]}
      />

      <div className="configuration">
        <Panel title="发起平台帮助与问题求助">
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              submitMutation.mutate();
            }}
          >
            <label className="field">
              <span>问题分类</span>
              <select
                value={category}
                onChange={(e) => setCategory(e.target.value as SupportCategory)}
              >
                <option value="USAGE">使用指导与操作 (USAGE)</option>
                <option value="DEVICE">桌面设备与快捷键 (DEVICE)</option>
                <option value="VOICE">语音口述录入 (VOICE)</option>
                <option value="PERMISSION">权限与授权 (PERMISSION)</option>
                <option value="DATA">指标或业务数据 (DATA)</option>
                <option value="PRODUCT">产品功能建议 (PRODUCT)</option>
              </select>
            </label>
            <label className="field">
              <span>关联运行ID（选填 UUID）</span>
              <input
                value={runIdText}
                onChange={(e) => setRunIdText(e.target.value)}
                placeholder="例如出问题的 Run UUID"
              />
            </label>
            <label className="field span-full">
              <span>问题描述与现场信息</span>
              <textarea
                rows={4}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="请描述遇到的问题、期望结果或错误提示（禁止粘贴密码与密钥）"
                required
              />
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={submitMutation.isPending}
              >
                {submitMutation.isPending ? "提交中..." : "提交支持工单"}
              </button>
            </div>
          </form>
          {submitMutation.error ? <ErrorPanel error={submitMutation.error} /> : null}
        </Panel>

        <Panel title="系统服务依据与客户端指引">
          <Facts
            fields={{
              当前工作台角色: workbench,
              环境标识: context.environment_id,
              条款名称: termsQuery.data?.title ?? "Senly 工作空间数据处理与使用规范",
              条款版本: termsQuery.data?.version_label ?? "-",
              桌面发行说明: latestRelease?.install_doc_ref ?? latestRelease?.state_label ?? "暂无更新说明",
            }}
          />
        </Panel>
      </div>

      <Panel
        title="已登记支持记录"
        action={
          <ActionButton action="refresh-support" label="刷新记录" onClick={() => supportQuery.refetch()} />
        }
      >
        {supportQuery.isPending ? <p className="caption">正在读取支持记录...</p> : null}
        {supportQuery.error ? <ErrorPanel error={supportQuery.error} /> : null}

        {supportQuery.data && items.length === 0 ? (
          <EmptyState
            title="暂无帮助支持工单"
            description="如有界面异常、设备连接或规则疑问，请在上方提交求助。"
            onClear={() => supportQuery.refetch()}
          />
        ) : null}

        {items.length > 0 ? (
          <RecordTable
            columns={[
              { header: "支持单号" },
              { header: "分类" },
              { header: "问题说明" },
              { header: "状态", pill: true },
              { header: "创建时间" },
            ]}
            rows={items.map((item) => ({
              cells: [
                item.resource_id.slice(0, 8),
                item.definition.category,
                item.definition.description,
                item.state,
                item.created_at,
              ],
            }))}
            target="X03"
          />
        ) : null}
      </Panel>
    </>
  );
}
