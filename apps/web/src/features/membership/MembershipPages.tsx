import { useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel, SelectedRecordStatus, StatusPanel } from "../../components/States";
import {
  ActionButton,
  ActionLink,
  ALL_FILTER,
  EmptyState,
  Facts,
  Metrics,
  PageHead,
  Pagination,
  Panel,
  RecordTable,
  SectionNav,
  Toolbar,
} from "../../components/screen";
import {
  createCampaign,
  generateCopy,
  getCampaign,
  getOutreach,
  idempotencyKey,
  listCampaigns,
  queryOutreachReceipt,
  reviewCampaign,
  revokeMemberConsent,
  submitOutreach,
  updateContent,
  updateSegment,
} from "./api";
import type { CampaignView, OutreachView } from "./api";

const MEMBERSHIP_SECTIONS = [
  { id: "C06", label: "会员活动" },
  { id: "C07", label: "分群配置" },
  { id: "C08", label: "内容与审核" },
  { id: "C09", label: "触达申请与结果" },
];

function campaignSections(id: string | null) {
  return MEMBERSHIP_SECTIONS.map(item => id && item.id !== "C06"
    ? { ...item, href: `#/${item.id}?campaign=${encodeURIComponent(id)}` }
    : item);
}

const STATUS_FILTERS: Record<string, string | undefined> = {
  [ALL_FILTER]: undefined,
  草稿: "Draft",
  待审核: "PendingReview",
  已批准: "Approved",
  已退回: "Returned",
  已完成: "Completed",
  部分失败: "PartiallyFailed",
};

function campaignTarget(item: CampaignView): string {
  if (item.latest_outreach) {
    return `/C09?campaign=${encodeURIComponent(item.campaign_id)}&request=${encodeURIComponent(item.latest_outreach.request_id)}`;
  }
  if (item.status === "PendingReview") {
    return `/C08?campaign=${encodeURIComponent(item.campaign_id)}`;
  }
  return `/C07?campaign=${encodeURIComponent(item.campaign_id)}`;
}

function useSelectedCampaign(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  campaignIdParam: string | null,
) {
  const listQuery = useQuery({
    queryKey: resourceKey(context, "membership-campaigns-selector"),
    queryFn: ({ signal }) => listCampaigns(api, { limit: 20 }, signal),
  });
  const resolvedId = campaignIdParam || listQuery.data?.items[0]?.campaign_id || null;
  const detailQuery = useQuery({
    queryKey: resourceKey(context, "membership-campaign", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => getCampaign(api, resolvedId!, signal),
  });
  return { listQuery, detailQuery, resolvedId };
}

export function CampaignListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [activeStatus, setActiveStatus] = useState(ALL_FILTER);
  const [searchText, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [showCreate, setShowCreate] = useState(false);

  const [title, setTitle] = useState("春季慢病复购关爱活动");
  const [purpose, setPurpose] = useState("慢病用药到期提醒与复购关怀");
  const [crmGrantRef, setCrmGrantRef] = useState("CRM-GRANT-2026-001");
  const [segmentCondition, setSegmentCondition] = useState("近90天购药且已签署企微触达授权");
  const [targetRegion, setTargetRegion] = useState("华东一区");
  const [channel, setChannel] = useState<"企业微信" | "短信">("企业微信");
  const [unsubscribeRule, setUnsubscribeRule] = useState("回复TD或点击退订立即生效");
  const [plannedDate, setPlannedDate] = useState("2026-12-01");
  const [draftContent, setDraftContent] = useState("尊敬的会员，您的慢病用药周期临近，可前往门店免费复测。回复TD退订。");

  const cursor = cursors[page - 1] ?? undefined;
  const campaigns = useQuery({
    queryKey: resourceKey(context, "membership-campaigns", {
      activeStatus,
      searchText,
      cursor,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listCampaigns(
        api,
        {
          status: STATUS_FILTERS[activeStatus],
          query: searchText.trim() || undefined,
          cursor,
          limit: pageSize,
        },
        signal,
      ),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      createCampaign(
        api,
        {
          title: title.trim(),
          purpose: purpose.trim(),
          crm_grant_ref: crmGrantRef.trim(),
          segment_condition: segmentCondition.trim(),
          target_region: targetRegion.trim(),
          channel,
          unsubscribe_rule: unsubscribeRule.trim(),
          planned_date: plannedDate,
          draft_content: draftContent.trim(),
        },
        idempotencyKey("campaign-create"),
        new AbortController().signal,
      ),
    onSuccess: (created) => {
      setShowCreate(false);
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "membership-campaigns") });
      navigate(`/C07?campaign=${encodeURIComponent(created.campaign_id)}`);
    },
  });

  const items = campaigns.data?.items ?? [];
  const total = campaigns.data?.total ?? 0;

  return (
    <>
      <PageHead
        title="会员活动"
        actions={
          <ActionButton
            action="toggle-create"
            label={showCreate ? "收起新建" : "新建会员活动"}
            primary
            onClick={() => setShowCreate((prev) => !prev)}
          />
        }
      />
      <SectionNav items={MEMBERSHIP_SECTIONS} currentId="C06" />

      {showCreate ? (
        <Panel title="新建会员触达活动">
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              createMutation.mutate();
            }}
          >
            <label className="field">
              <span>活动名称</span>
              <input value={title} onChange={(e) => setTitle(e.target.value)} required />
            </label>
            <label className="field">
              <span>活动目的</span>
              <input value={purpose} onChange={(e) => setPurpose(e.target.value)} required />
            </label>
            <label className="field">
              <span>CRM 授权编号</span>
              <input value={crmGrantRef} onChange={(e) => setCrmGrantRef(e.target.value)} required />
            </label>
            <label className="field">
              <span>目标区域</span>
              <input value={targetRegion} onChange={(e) => setTargetRegion(e.target.value)} required />
            </label>
            <label className="field">
              <span>分群条件</span>
              <input
                value={segmentCondition}
                onChange={(e) => setSegmentCondition(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>触达渠道</span>
              <select
                value={channel}
                onChange={(e) => setChannel(e.target.value as "企业微信" | "短信")}
              >
                <option value="企业微信">企业微信</option>
                <option value="短信">短信</option>
              </select>
            </label>
            <label className="field">
              <span>退订规则</span>
              <input
                value={unsubscribeRule}
                onChange={(e) => setUnsubscribeRule(e.target.value)}
                required
              />
            </label>
            <label className="field">
              <span>计划触达日期</span>
              <input
                type="date"
                value={plannedDate}
                onChange={(e) => setPlannedDate(e.target.value)}
                required
              />
            </label>
            <label className="field field-full">
              <span>初始文案内容</span>
              <textarea
                rows={3}
                value={draftContent}
                onChange={(e) => setDraftContent(e.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <ActionButton action="cancel-create" label="取消" onClick={() => setShowCreate(false)} />
              <button
                type="submit"
                className="button primary"
                disabled={createMutation.isPending}
              >
                {createMutation.isPending ? "创建中..." : "创建并进入分群配置"}
              </button>
            </div>
          </form>
          {createMutation.error ? <ErrorPanel error={createMutation.error} operation="write" /> : null}
        </Panel>
      ) : null}

      <Metrics
        items={[
          { label: "活动总数", value: String(total) },
          { label: "当前页条数", value: String(items.length) },
          {
            label: "累计可触达人数",
            value: String(items.reduce((acc, item) => acc + item.reachable_count, 0)),
          },
          {
            label: "合规排除人数",
            value: String(items.reduce((acc, item) => acc + item.excluded_count, 0)),
          },
        ]}
      />

      <Toolbar
        statuses={Object.keys(STATUS_FILTERS)}
        activeStatus={activeStatus}
        onStatusChange={(next) => {
          setActiveStatus(next);
          setCursors([null]);
          setPage(1);
        }}
        query={searchText}
        onQueryChange={(next) => {
          setSearchText(next);
          setCursors([null]);
          setPage(1);
        }}
        onExport={() => campaigns.refetch()}
        exportLabel="刷新"
        searchPlaceholder="搜索活动名称或编号"
      />

      {campaigns.isLoading && <StatusPanel state="loading">正在读取会员活动</StatusPanel>}
      {campaigns.error && <ErrorPanel error={campaigns.error} onRead={campaigns.refetch} />}

      {campaigns.data && items.length === 0 ? (
        <EmptyState
          title="暂无符合条件的会员活动"
          description="请调整筛选条件，或点击右上角新建会员活动。"
          onClear={() => {
            setActiveStatus(ALL_FILTER);
            setSearchText("");
            setCursors([null]);
            setPage(1);
          }}
        />
      ) : null}

      {items.length > 0 ? (
        <>
          <RecordTable
            columns={[
              { header: "活动编号" },
              { header: "活动名称" },
              { header: "触达渠道" },
              { header: "可触达人数" },
              { header: "状态", pill: true },
              { header: "计划日期" },
            ]}
            rows={items.map((item) => ({
              cells: [
                item.campaign_code,
                item.title,
                item.channel,
                item.reachable_count,
                item.status_label,
                item.planned_date,
              ],
              record: item,
              target: campaignTarget(item),
            }))}
            target="C07"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
          <Pagination
            total={total}
            page={page}
            pageSize={pageSize}
            hasNextPage={Boolean(campaigns.data?.next_cursor)}
            onPageChange={(nextPage) => {
              if (nextPage > cursors.length && campaigns.data?.next_cursor) {
                setCursors([...cursors, campaigns.data.next_cursor]);
              }
              setPage(nextPage);
            }}
            onPageSizeChange={(size) => {
              setPageSize(size);
              setCursors([null]);
              setPage(1);
            }}
          />
        </>
      ) : null}
    </>
  );
}

export function SegmentConfigPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const campaignParam = params.get("campaign");
  const { listQuery, detailQuery, resolvedId } = useSelectedCampaign(
    context,
    api,
    campaignParam,
  );
  const campaign = detailQuery.data;

  const [segmentCondition, setSegmentCondition] = useState("");
  const [targetRegion, setTargetRegion] = useState("");
  const [channel, setChannel] = useState<"企业微信" | "短信">("企业微信");
  const [unsubscribeRule, setUnsubscribeRule] = useState("");
  const [syncedId, setSyncedId] = useState<string | null>(null);

  const [revokeMemberId, setRevokeMemberId] = useState("member-demo-001");
  const [revokeReason, setRevokeReason] = useState("会员主动申请退订营销短信");

  if (campaign && syncedId !== campaign.campaign_id) {
    setSyncedId(campaign.campaign_id);
    setSegmentCondition(campaign.segment_condition);
    setTargetRegion(campaign.target_region);
    setChannel(campaign.channel === "短信" ? "短信" : "企业微信");
    setUnsubscribeRule(campaign.unsubscribe_rule);
  }

  const segmentMutation = useMutation({
    mutationFn: () =>
      updateSegment(
        api,
        resolvedId!,
        {
          segment_condition: segmentCondition,
          target_region: targetRegion,
          channel,
          unsubscribe_rule: unsubscribeRule,
        },
        idempotencyKey("segment-update"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "membership-campaign", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  const revokeMutation = useMutation({
    mutationFn: () =>
      revokeMemberConsent(
        api,
        revokeMemberId.trim(),
        revokeReason.trim(),
        idempotencyKey("consent-revoke"),
        new AbortController().signal,
      ),
    onSuccess: () => detailQuery.refetch(),
  });

  return (
    <>
      <PageHead
        title="分群配置"
        back={{ id: "C06", label: "会员活动" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#C08?campaign=${encodeURIComponent(resolvedId)}`}
              label="进入内容与审核"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={campaignSections(resolvedId)} currentId="C07" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="当前活动">
          <div className="toolbar">
            <label className="field">
              <span>切换活动</span>
              <select
                value={resolvedId ?? ""}
                onChange={(e) => navigate(`/C07?campaign=${encodeURIComponent(e.target.value)}`)}
              >
                {listQuery.data.items.map((item) => (
                  <option key={item.campaign_id} value={item.campaign_id}>
                    {item.campaign_code} · {item.title}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </Panel>
      ) : null}

      <SelectedRecordStatus list={listQuery} detail={detailQuery} selected={resolvedId} emptyText="当前范围没有会员活动。" />

      {campaign ? (
        <div className="configuration">
          <Panel title="人群规则与渠道配置">
            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                segmentMutation.mutate();
              }}
            >
              <label className="field field-full">
                <span>分群条件</span>
                <input
                  value={segmentCondition}
                  onChange={(e) => setSegmentCondition(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>目标区域</span>
                <input
                  value={targetRegion}
                  onChange={(e) => setTargetRegion(e.target.value)}
                  required
                />
              </label>
              <label className="field">
                <span>触达渠道</span>
                <select
                  value={channel}
                  onChange={(e) => setChannel(e.target.value as "企业微信" | "短信")}
                >
                  <option value="企业微信">企业微信</option>
                  <option value="短信">短信</option>
                </select>
              </label>
              <label className="field field-full">
                <span>退订与频控规则</span>
                <input
                  value={unsubscribeRule}
                  onChange={(e) => setUnsubscribeRule(e.target.value)}
                  required
                />
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={segmentMutation.isPending}
                >
                  {segmentMutation.isPending ? "计算中..." : "保存并重新核算人群"}
                </button>
              </div>
            </form>
            {segmentMutation.error ? <ErrorPanel error={segmentMutation.error} /> : null}
          </Panel>

          <div className="side-panels">
            <Panel title="分群核算快照">
              <Facts
                fields={{
                  活动编号: campaign.campaign_code,
                  CRM授权来源: campaign.crm_grant_ref,
                  核算时点: campaign.scope_as_of,
                  可触达人数: String(campaign.reachable_count),
                  合规排除人数: String(campaign.excluded_count),
                  当前状态: campaign.status_label,
                }}
              />
            </Panel>

            <Panel title="会员退订/撤权登记">
              <form
                className="form-grid one-column"
                onSubmit={(event) => {
                  event.preventDefault();
                  revokeMutation.mutate();
                }}
              >
                <label className="field">
                  <span>会员编号</span>
                  <input
                    value={revokeMemberId}
                    onChange={(e) => setRevokeMemberId(e.target.value)}
                    required
                  />
                </label>
                <label className="field">
                  <span>撤权原因</span>
                  <input
                    value={revokeReason}
                    onChange={(e) => setRevokeReason(e.target.value)}
                    required
                  />
                </label>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="button"
                    disabled={revokeMutation.isPending}
                  >
                    {revokeMutation.isPending ? "登记中..." : "登记退订并排除"}
                  </button>
                </div>
              </form>
              {revokeMutation.data ? (
                <p className="caption">
                  已生效：{revokeMutation.data.member_name}（退订状态：
                  {revokeMutation.data.unsubscribed ? "已退订" : "未退订"}）
                </p>
              ) : null}
              {revokeMutation.error ? <ErrorPanel error={revokeMutation.error} /> : null}
            </Panel>
          </div>
        </div>
      ) : null}
    </>
  );
}

export function ContentReviewPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const campaignParam = params.get("campaign");
  const { listQuery, detailQuery, resolvedId } = useSelectedCampaign(
    context,
    api,
    campaignParam,
  );
  const campaign = detailQuery.data;

  const [instruction, setInstruction] = useState("结合当季慢病复查活动生成温和提醒文案并附带退订提示");
  const [contentVersion, setContentVersion] = useState("");
  const [draftContent, setDraftContent] = useState("");
  const [decision, setDecision] = useState<"确认当前记录" | "退回补充材料" | "暂缓处理">("确认当前记录");
  const [basis, setBasis] = useState("");
  const [verified, setVerified] = useState(false);
  const [syncedKey, setSyncedKey] = useState<string | null>(null);

  if (campaign && syncedKey !== `${campaign.campaign_id}:${campaign.version}`) {
    setSyncedKey(`${campaign.campaign_id}:${campaign.version}`);
    setContentVersion(campaign.content_version);
    setDraftContent(campaign.draft_content);
  }

  const copyMutation = useMutation({
    mutationFn: () =>
      generateCopy(
        api,
        resolvedId!,
        instruction.trim(),
        idempotencyKey("copy-gen"),
        new AbortController().signal,
      ),
    onSuccess: (generated) => {
      setDraftContent(generated.draft_content);
    },
  });

  const saveContentMutation = useMutation({
    mutationFn: () =>
      updateContent(
        api,
        resolvedId!,
        {
          draft_content: draftContent.trim(),
          content_version: contentVersion.trim(),
        },
        idempotencyKey("content-save"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "membership-campaign", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  const reviewMutation = useMutation({
    mutationFn: () =>
      reviewCampaign(
        api,
        resolvedId!,
        {
          decision,
          basis: basis.trim(),
          verified,
        },
        idempotencyKey("campaign-review"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "membership-campaign", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  return (
    <>
      <PageHead
        title="内容与审核"
        back={{ id: "C07", label: "分群配置" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#C09?campaign=${encodeURIComponent(resolvedId)}`}
              label="进入触达申请"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={campaignSections(resolvedId)} currentId="C08" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="选择活动">
          <label className="field">
            <span>当前活动</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/C08?campaign=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.campaign_id} value={item.campaign_id}>
                  {item.campaign_code} · {item.title}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <SelectedRecordStatus list={listQuery} detail={detailQuery} selected={resolvedId} emptyText="当前范围没有会员活动。" />

      {campaign ? (
        <div className="configuration">
          <Panel title="触达文案编辑与模型辅助">
            <div className="form-grid">
              <label className="field field-full">
                <span>模型文案生成提示</span>
                <input
                  value={instruction}
                  onChange={(e) => setInstruction(e.target.value)}
                />
              </label>
              <div className="form-actions">
                <ActionButton
                  action="generate-copy"
                  label={copyMutation.isPending ? "模型生成中..." : "调用模型生成文案草稿"}
                  onClick={() => copyMutation.mutate()}
                />
              </div>
            </div>
            {copyMutation.data ? (
              <Facts
                fields={{
                  模型运行ID: copyMutation.data.model_run_id ?? "未提供",
                  调用ID: copyMutation.data.model_call_id ?? "未提供",
                  模型版本: copyMutation.data.model_version ?? "未提供",
                  生成说明: copyMutation.data.basis,
                }}
              />
            ) : null}
            {copyMutation.error ? <ErrorPanel error={copyMutation.error} /> : null}

            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                saveContentMutation.mutate();
              }}
            >
              <label className="field">
                <span>文案版本号</span>
                <input
                  value={contentVersion}
                  onChange={(e) => setContentVersion(e.target.value)}
                  required
                />
              </label>
              <label className="field field-full">
                <span>触达正文内容</span>
                <textarea
                  rows={5}
                  value={draftContent}
                  onChange={(e) => setDraftContent(e.target.value)}
                  required
                />
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={saveContentMutation.isPending}
                >
                  {saveContentMutation.isPending ? "保存中..." : "保存文案版本"}
                </button>
              </div>
            </form>
            {saveContentMutation.error ? <ErrorPanel error={saveContentMutation.error} operation="write" /> : null}
          </Panel>

          <Panel title="合规与运营复核">
            <Facts
              fields={{
                活动状态: campaign.status_label,
                当前文案版本: campaign.content_version,
                已批准版本: campaign.approved_content_version ?? "待批准",
                历史复核人: campaign.reviewer_name ?? "未复核",
                历史决定: campaign.review_decision ?? "无",
                复核依据: campaign.review_basis ?? "无",
              }}
            />
            <form
              className="form-grid one-column"
              onSubmit={(event) => {
                event.preventDefault();
                reviewMutation.mutate();
              }}
            >
              <label className="field">
                <span>审核决定</span>
                <select
                  value={decision}
                  onChange={(e) =>
                    setDecision(e.target.value as "确认当前记录" | "退回补充材料" | "暂缓处理")
                  }
                >
                  <option value="确认当前记录">确认当前记录</option>
                  <option value="退回补充材料">退回补充材料</option>
                  <option value="暂缓处理">暂缓处理</option>
                </select>
              </label>
              <label className="field">
                <span>审核依据说明</span>
                <textarea
                  rows={3}
                  value={basis}
                  onChange={(e) => setBasis(e.target.value)}
                  required
                />
              </label>
              <label className="field checkbox">
                <input
                  type="checkbox"
                  checked={verified}
                  onChange={(e) => setVerified(e.target.checked)}
                />
                <span>已核验CRM授权范围与退订条款一致性</span>
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={reviewMutation.isPending}
                >
                  {reviewMutation.isPending ? "提交中..." : "提交审核结论"}
                </button>
              </div>
            </form>
            {reviewMutation.error ? <ErrorPanel error={reviewMutation.error} /> : null}
          </Panel>
        </div>
      ) : null}
    </>
  );
}

export function OutreachResultPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const campaignParam = params.get("campaign");
  const requestParam = params.get("request");
  const { listQuery, detailQuery, resolvedId } = useSelectedCampaign(
    context,
    api,
    campaignParam,
  );
  const campaign = detailQuery.data;

  const activeRequestId = requestParam || campaign?.latest_outreach?.request_id || null;
  const outreachQuery = useQuery({
    queryKey: resourceKey(context, "membership-outreach", activeRequestId),
    enabled: Boolean(activeRequestId),
    queryFn: ({ signal }) => getOutreach(api, activeRequestId!, signal),
  });

  const [simulateOutcome, setSimulateOutcome] = useState<
    "delivered" | "partial_failure" | "unknown"
  >("delivered");

  const submitMutation = useMutation({
    mutationFn: () =>
      submitOutreach(
        api,
        resolvedId!,
        {
          content_version: campaign!.approved_content_version || campaign!.content_version,
          simulate_outcome: simulateOutcome,
        },
        idempotencyKey("outreach-submit"),
        new AbortController().signal,
      ),
    onSuccess: (created: OutreachView) => {
      navigate(
        `/C09?campaign=${encodeURIComponent(created.campaign_id)}&request=${encodeURIComponent(created.request_id)}`,
      );
      detailQuery.refetch();
      outreachQuery.refetch();
    },
  });

  const receiptMutation = useMutation({
    mutationFn: () =>
      queryOutreachReceipt(
        api,
        activeRequestId!,
        idempotencyKey("outreach-receipt"),
        new AbortController().signal,
      ),
    onSuccess: () => outreachQuery.refetch(),
  });

  const outreach = outreachQuery.data ?? campaign?.latest_outreach ?? null;

  return (
    <>
      <PageHead
        title="触达申请与结果"
        back={{ id: "C08", label: "内容与审核" }}
      />
      <SectionNav items={campaignSections(resolvedId)} currentId="C09" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="切换活动">
          <label className="field">
            <span>活动</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/C09?campaign=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.campaign_id} value={item.campaign_id}>
                  {item.campaign_code} · {item.title}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      <SelectedRecordStatus list={listQuery} detail={detailQuery} selected={resolvedId} emptyText="当前范围没有会员活动。" />

      {campaign ? (
        <Panel title="向 CRM 提交触达申请">
          <Facts
            fields={{
              活动编号: campaign.campaign_code,
              已批准文案版本: campaign.approved_content_version ?? "尚未批准",
              触达渠道: campaign.channel,
              可触达人数: String(campaign.reachable_count),
              合规排除人数: String(campaign.excluded_count),
              当前状态: campaign.status_label,
            }}
          />
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              submitMutation.mutate();
            }}
          >
            <label className="field">
              <span>SIMULATED 渠道回执场景</span>
              <select
                value={simulateOutcome}
                onChange={(e) =>
                  setSimulateOutcome(
                    e.target.value as "delivered" | "partial_failure" | "unknown",
                  )
                }
              >
                <option value="delivered">全部送达 (delivered)</option>
                <option value="partial_failure">部分失败 (partial_failure)</option>
                <option value="unknown">原系统超时结果未知 (unknown)</option>
              </select>
            </label>
            <div className="form-actions">
              <button
                type="submit"
                className="button primary"
                disabled={submitMutation.isPending}
              >
                {submitMutation.isPending ? "提交中..." : "提交触达申请"}
              </button>
            </div>
          </form>
          {submitMutation.error ? <ErrorPanel error={submitMutation.error} /> : null}
        </Panel>
      ) : null}

      {outreach ? (
        <Panel
          title="触达执行回执"
          action={
            <ActionButton
              action="query-receipt"
              label={receiptMutation.isPending ? "查询中..." : "查询原系统回执"}
              onClick={() => receiptMutation.mutate()}
            />
          }
        >
          <Metrics
            items={[
              { label: "CRM申请单号", value: outreach.crm_application_number },
              { label: "成功送达", value: String(outreach.sent_count) },
              { label: "排除人数", value: String(outreach.excluded_count) },
              { label: "失败/未知", value: `${outreach.failed_count} / ${outreach.unknown_count}` },
            ]}
          />
          <Facts
            fields={{
              执行状态: outreach.state,
              文案版本: outreach.content_version,
              触达渠道: outreach.channel,
              计划人数: String(outreach.intended_count),
              原回执说明: outreach.source_receipt
                ? Object.entries(outreach.source_receipt).map(([name, value]) => `${name}：${value}`).join("；")
                : "尚未收到",
            }}
          />
          {receiptMutation.error ? <ErrorPanel error={receiptMutation.error} /> : null}
          {outreach.recipient_receipts.length > 0 ? (
            <RecordTable
              columns={[
                { header: "会员编号" },
                { header: "会员姓名" },
                { header: "送达状态", pill: true },
                { header: "回执说明" },
              ]}
              rows={outreach.recipient_receipts.map((item) => ({
                cells: [
                  item.member_id,
                  item.member_name,
                  item.status,
                  item.reason ?? "-",
                ],
              }))}
              target="C09"
            />
          ) : null}
        </Panel>
      ) : null}
    </>
  );
}
