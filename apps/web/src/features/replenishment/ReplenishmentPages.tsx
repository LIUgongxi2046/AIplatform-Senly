import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { ErrorPanel } from "../../components/States";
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
import { listFulfillments, type FulfillmentView } from "../fulfillment/api";
import {
  adoptPlan,
  createPlan,
  getForecastProfile,
  getPlan,
  idempotencyKey,
  invokeInactiveForecast,
  listPlans,
  refreshPlanSnapshot,
  updatePlan,
} from "./api";

const REPLENISHMENT_SECTIONS = [
  { id: "I16", label: "预测补货" },
  { id: "I17", label: "补货方案" },
  { id: "I18", label: "补货履约与效果" },
];

const STATUS_FILTERS: Record<string, string | undefined> = {
  [ALL_FILTER]: undefined,
  建议已生成: "Proposed",
  已调整: "Adjusted",
  已采纳转履约: "Adopted",
};

function useSelectedPlan(
  context: ScreenProps["context"],
  api: ScreenProps["api"],
  planParam: string | null,
) {
  const listQuery = useQuery({
    queryKey: resourceKey(context, "replenishment-plans-selector"),
    queryFn: ({ signal }) => listPlans(api, { limit: 20 }, signal),
  });
  const resolvedId = planParam || listQuery.data?.items[0]?.plan_id || null;
  const detailQuery = useQuery({
    queryKey: resourceKey(context, "replenishment-plan", resolvedId),
    enabled: Boolean(resolvedId),
    queryFn: ({ signal }) => getPlan(api, resolvedId!, signal),
  });
  return { listQuery, detailQuery, resolvedId };
}

export function ReplenishmentListPage({ context, api }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [activeStatus, setActiveStatus] = useState(ALL_FILTER);
  const [searchText, setSearchText] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(10);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [showCreate, setShowCreate] = useState(false);

  const [caseNumber, setCaseNumber] = useState("CASE-REP-2026-001");
  const [sku, setSku] = useState("SKU-VITC-100");
  const [productName, setProductName] = useState("维生素C泡腾片");
  const [storeId, setStoreId] = useState("STORE-001");
  const [storeName, setStoreName] = useState("中心人民路大药房");
  const [unit, setUnit] = useState("盒");
  const [unitPriceCny, setUnitPriceCny] = useState("28.50");
  const [leadTimeDays, setLeadTimeDays] = useState(3);
  const [dailySales, setDailySales] = useState("14.00");
  const [currentStock, setCurrentStock] = useState(12);
  const [inTransitStock, setInTransitStock] = useState(10);
  const [safetyStock, setSafetyStock] = useState(40);
  const [packSize, setPackSize] = useState(10);
  const [minOrderQty, setMinOrderQty] = useState(20);
  const [budgetLimitCny, setBudgetLimitCny] = useState("5000.00");
  const [baselineVersion, setBaselineVersion] = useState("HIST-BASE-2026Q4");
  const [useModel, setUseModel] = useState(true);

  const cursor = cursors[page - 1] ?? undefined;
  const forecastProfile = useQuery({
    queryKey: resourceKey(context, "replenishment-forecast-profile"),
    queryFn: ({ signal }) => getForecastProfile(api, signal),
  });

  const plans = useQuery({
    queryKey: resourceKey(context, "replenishment-plans", {
      activeStatus,
      searchText,
      cursor,
      pageSize,
    }),
    queryFn: ({ signal }) =>
      listPlans(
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
      createPlan(
        api,
        {
          case_number: caseNumber.trim(),
          sku: sku.trim(),
          product_name: productName.trim(),
          store_id: storeId.trim(),
          store_name: storeName.trim(),
          unit: unit.trim(),
          unit_price_cny: unitPriceCny.trim(),
          lead_time_days: Number(leadTimeDays),
          daily_sales: dailySales.trim(),
          current_stock: Number(currentStock),
          in_transit_stock: Number(inTransitStock),
          safety_stock: Number(safetyStock),
          pack_size: Number(packSize),
          min_order_qty: Number(minOrderQty),
          budget_limit_cny: budgetLimitCny.trim(),
          baseline_version: baselineVersion.trim(),
          use_independent_forecast_service: false,
          use_model: useModel,
        },
        idempotencyKey("rep-create"),
        new AbortController().signal,
      ),
    onSuccess: (created) => {
      setShowCreate(false);
      queryClient.invalidateQueries({ queryKey: resourceKey(context, "replenishment-plans") });
      navigate(`/I17?plan=${encodeURIComponent(created.plan_id)}`);
    },
  });

  const invokeDisabledForecastMutation = useMutation({
    mutationFn: () =>
      invokeInactiveForecast(api, idempotencyKey("forecast-check"), new AbortController().signal),
  });

  const items = plans.data?.items ?? [];
  const total = plans.data?.total ?? 0;

  return (
    <>
      <PageHead
        title="预测补货"
        actions={
          <ActionButton
            action="toggle-create"
            label={showCreate ? "收起生成" : "生成补货建议"}
            primary
            onClick={() => setShowCreate((prev) => !prev)}
          />
        }
      />
      <SectionNav items={REPLENISHMENT_SECTIONS} currentId="I16" />

      <Panel
        title="FR16 独立预测服务门禁状态"
        action={
          <ActionButton
            action="check-forecast"
            label="验证独立服务停用拦截"
            onClick={() => invokeDisabledForecastMutation.mutate()}
          />
        }
      >
        {forecastProfile.data ? (
          <Facts
            fields={{
              配置标识: forecastProfile.data.profile_code,
              当前服务状态: forecastProfile.data.service_status,
              门禁说明: forecastProfile.data.reason,
              更新时间: forecastProfile.data.updated_at,
            }}
          />
        ) : null}
        {forecastProfile.error ? <ErrorPanel error={forecastProfile.error} /> : null}
        {invokeDisabledForecastMutation.error ? (
          <ErrorPanel error={invokeDisabledForecastMutation.error} />
        ) : null}
      </Panel>

      {showCreate ? (
        <Panel title="按基准销量与约束测算补货建议">
          <form
            className="form-grid"
            onSubmit={(event) => {
              event.preventDefault();
              createMutation.mutate();
            }}
          >
            <label className="field">
              <span>关联异常单号</span>
              <input value={caseNumber} onChange={(e) => setCaseNumber(e.target.value)} required />
            </label>
            <label className="field">
              <span>SKU</span>
              <input value={sku} onChange={(e) => setSku(e.target.value)} required />
            </label>
            <label className="field">
              <span>商品名称</span>
              <input value={productName} onChange={(e) => setProductName(e.target.value)} required />
            </label>
            <label className="field">
              <span>门店编号</span>
              <input value={storeId} onChange={(e) => setStoreId(e.target.value)} required />
            </label>
            <label className="field">
              <span>门店名称</span>
              <input value={storeName} onChange={(e) => setStoreName(e.target.value)} required />
            </label>
            <label className="field">
              <span>计量单位</span>
              <input value={unit} onChange={(e) => setUnit(e.target.value)} required />
            </label>
            <label className="field">
              <span>采购单价 (元)</span>
              <input value={unitPriceCny} onChange={(e) => setUnitPriceCny(e.target.value)} required />
            </label>
            <label className="field">
              <span>日均销量</span>
              <input value={dailySales} onChange={(e) => setDailySales(e.target.value)} required />
            </label>
            <label className="field">
              <span>提前期 (天)</span>
              <input
                type="number"
                min={1}
                value={leadTimeDays}
                onChange={(e) => setLeadTimeDays(Number(e.target.value))}
                required
              />
            </label>
            <label className="field">
              <span>当前在库</span>
              <input
                type="number"
                min={0}
                value={currentStock}
                onChange={(e) => setCurrentStock(Number(e.target.value))}
                required
              />
            </label>
            <label className="field">
              <span>在途库存</span>
              <input
                type="number"
                min={0}
                value={inTransitStock}
                onChange={(e) => setInTransitStock(Number(e.target.value))}
                required
              />
            </label>
            <label className="field">
              <span>安全库存</span>
              <input
                type="number"
                min={0}
                value={safetyStock}
                onChange={(e) => setSafetyStock(Number(e.target.value))}
                required
              />
            </label>
            <label className="field">
              <span>装箱规整倍数</span>
              <input
                type="number"
                min={1}
                value={packSize}
                onChange={(e) => setPackSize(Number(e.target.value))}
                required
              />
            </label>
            <label className="field">
              <span>最小起订量</span>
              <input
                type="number"
                min={1}
                value={minOrderQty}
                onChange={(e) => setMinOrderQty(Number(e.target.value))}
                required
              />
            </label>
            <label className="field">
              <span>预算上限 (元)</span>
              <input value={budgetLimitCny} onChange={(e) => setBudgetLimitCny(e.target.value)} required />
            </label>
            <label className="field">
              <span>基准版本</span>
              <input value={baselineVersion} onChange={(e) => setBaselineVersion(e.target.value)} required />
            </label>
            <label className="field checkbox">
              <input
                type="checkbox"
                checked={useModel}
                onChange={(e) => setUseModel(e.target.checked)}
              />
              <span>通过 CP01 调用真实模型补充解释说明（独立预测服务保持停用）</span>
            </label>
            <div className="form-actions">
              <ActionButton action="cancel-create" label="取消" onClick={() => setShowCreate(false)} />
              <button
                type="submit"
                className="button primary"
                disabled={createMutation.isPending}
              >
                {createMutation.isPending ? "测算中..." : "生成补货建议"}
              </button>
            </div>
          </form>
          {createMutation.error ? <ErrorPanel error={createMutation.error} /> : null}
        </Panel>
      ) : null}

      <Metrics
        items={[
          { label: "补货方案总数", value: String(total) },
          {
            label: "满足约束方案",
            value: String(items.filter((item) => item.constraint_feasible).length),
          },
          {
            label: "已采纳转履约",
            value: String(items.filter((item) => item.status === "Adopted").length),
          },
          {
            label: "FR16 预测状态",
            value: forecastProfile.data?.service_status ?? "INACTIVE",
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
        onExport={() => plans.refetch()}
        exportLabel="刷新"
        searchPlaceholder="搜索方案编号、商品或门店"
      />

      {plans.isPending ? <p className="caption">正在加载补货方案...</p> : null}
      {plans.error ? <ErrorPanel error={plans.error} /> : null}

      {plans.data && items.length === 0 ? (
        <EmptyState
          title="暂无智能补货方案"
          description="请调整筛选条件，或基于业务基准参数生成补货方案。"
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
              { header: "方案编号" },
              { header: "商品与门店" },
              { header: "建议补货量" },
              { header: "预估金额(元)" },
              { header: "约束校验" },
              { header: "状态", pill: true },
            ]}
            rows={items.map((item) => ({
              cells: [
                item.plan_code,
                `${item.product_name} · ${item.store_name}`,
                `${item.recommended_qty} ${item.unit}`,
                item.estimated_cost_cny,
                item.constraint_feasible ? "满足" : "超限",
                item.status_label,
              ],
              record: item,
              target: `/I17?plan=${encodeURIComponent(item.plan_id)}`,
            }))}
            target="I17"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
          <Pagination
            total={total}
            page={page}
            pageSize={pageSize}
            hasNextPage={Boolean(plans.data?.next_cursor)}
            onPageChange={(nextPage) => {
              if (nextPage > cursors.length && plans.data?.next_cursor) {
                setCursors([...cursors, plans.data.next_cursor]);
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

export function ReplenishmentDetailPage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { listQuery, detailQuery, resolvedId } = useSelectedPlan(
    context,
    api,
    params.get("plan"),
  );
  const plan = detailQuery.data;

  const [recommendedQty, setRecommendedQty] = useState(0);
  const [adjustmentReason, setAdjustmentReason] = useState("结合门店促销计划微调补货箱数");
  const [newCurrentStock, setNewCurrentStock] = useState(0);
  const [newInTransitStock, setNewInTransitStock] = useState(0);
  const [adoptNote, setAdoptNote] = useState("已完成库存快照与约束核对，采纳并进入履约");

  useEffect(() => {
    if (!plan) return;
    setRecommendedQty(plan.recommended_qty);
    setNewCurrentStock(plan.current_stock);
    setNewInTransitStock(plan.in_transit_stock);
  }, [plan]);

  const updateMutation = useMutation({
    mutationFn: () =>
      updatePlan(
        api,
        plan!.plan_id,
        plan!.version,
        {
          recommended_qty: Number(recommendedQty),
          adjustment_reason: adjustmentReason.trim(),
          expected_snapshot_version: plan!.stock_snapshot_version,
        },
        idempotencyKey("rep-adjust"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "replenishment-plan", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  const refreshMutation = useMutation({
    mutationFn: () =>
      refreshPlanSnapshot(
        api,
        plan!.plan_id,
        {
          current_stock: Number(newCurrentStock),
          in_transit_stock: Number(newInTransitStock),
        },
        idempotencyKey("rep-refresh"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "replenishment-plan", resolvedId), updated);
      detailQuery.refetch();
    },
  });

  const adoptMutation = useMutation({
    mutationFn: () =>
      adoptPlan(
        api,
        plan!.plan_id,
        {
          expected_snapshot_version: plan!.stock_snapshot_version,
          note: adoptNote.trim(),
        },
        idempotencyKey("rep-adopt"),
        new AbortController().signal,
      ),
    onSuccess: (updated) => {
      queryClient.setQueryData(resourceKey(context, "replenishment-plan", resolvedId), updated);
      navigate(`/I18?plan=${encodeURIComponent(updated.plan_id)}`);
    },
  });

  return (
    <>
      <PageHead
        title="补货方案"
        back={{ id: "I16", label: "预测补货" }}
        actions={
          resolvedId ? (
            <ActionLink
              href={`#I18?plan=${encodeURIComponent(resolvedId)}`}
              label="查看履约效果"
              kind="button primary"
            />
          ) : null
        }
      />
      <SectionNav items={REPLENISHMENT_SECTIONS} currentId="I17" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="切换补货方案">
          <label className="field">
            <span>选择方案</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/I17?plan=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.plan_id} value={item.plan_id}>
                  {item.plan_code} · {item.product_name} ({item.store_name})
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {plan ? (
        <div className="configuration">
          <Panel title="方案计算明细与实时约束">
            <Facts
              fields={{
                方案编号: plan.plan_code,
                关联单号: plan.case_number,
                商品门店: `${plan.product_name} (${plan.sku}) · ${plan.store_name}`,
                当前库存与在途: `${plan.current_stock} / ${plan.in_transit_stock} ${plan.unit}`,
                安全库存与起订量: `安全 ${plan.safety_stock} / 起订 ${plan.min_order_qty} / 箱规 ${plan.pack_size}`,
                当前快照版本: `v${plan.stock_snapshot_version}`,
                对象版本号: `v${plan.version}`,
                建议数量与预估金额: `${plan.recommended_qty} ${plan.unit} / ¥${plan.estimated_cost_cny}`,
                约束结论: plan.constraint_message,
                测算依据: plan.calculation_basis,
                模型运行ID: plan.model_run_id ?? "纯规则测算",
                当前状态: plan.status_label,
              }}
            />

            <form
              className="form-grid"
              onSubmit={(event) => {
                event.preventDefault();
                updateMutation.mutate();
              }}
            >
              <label className="field">
                <span>调整后补货量 ({plan.unit})</span>
                <input
                  type="number"
                  min={1}
                  value={recommendedQty}
                  onChange={(e) => setRecommendedQty(Number(e.target.value))}
                  required
                />
              </label>
              <label className="field">
                <span>调整说明</span>
                <input
                  value={adjustmentReason}
                  onChange={(e) => setAdjustmentReason(e.target.value)}
                  required
                />
              </label>
              <div className="form-actions">
                <button
                  type="submit"
                  className="button primary"
                  disabled={updateMutation.isPending}
                >
                  {updateMutation.isPending ? "保存中..." : "按当前版本保存调整"}
                </button>
              </div>
            </form>
            {updateMutation.error ? <ErrorPanel error={updateMutation.error} /> : null}
          </Panel>

          <div className="side-panels">
            <Panel title="刷新实时库存快照">
              <form
                className="form-grid one-column"
                onSubmit={(event) => {
                  event.preventDefault();
                  refreshMutation.mutate();
                }}
              >
                <label className="field">
                  <span>最新在库库存</span>
                  <input
                    type="number"
                    min={0}
                    value={newCurrentStock}
                    onChange={(e) => setNewCurrentStock(Number(e.target.value))}
                    required
                  />
                </label>
                <label className="field">
                  <span>最新在途库存</span>
                  <input
                    type="number"
                    min={0}
                    value={newInTransitStock}
                    onChange={(e) => setNewInTransitStock(Number(e.target.value))}
                    required
                  />
                </label>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="button"
                    disabled={refreshMutation.isPending}
                  >
                    {refreshMutation.isPending ? "刷新中..." : "同步库存并重算建议"}
                  </button>
                </div>
              </form>
              {refreshMutation.error ? <ErrorPanel error={refreshMutation.error} /> : null}
            </Panel>

            <Panel title="采纳方案并转履约建单">
              <form
                className="form-grid one-column"
                onSubmit={(event) => {
                  event.preventDefault();
                  adoptMutation.mutate();
                }}
              >
                <label className="field">
                  <span>采纳备注</span>
                  <textarea
                    rows={3}
                    value={adoptNote}
                    onChange={(e) => setAdoptNote(e.target.value)}
                    required
                  />
                </label>
                <div className="form-actions">
                  <button
                    type="submit"
                    className="button primary"
                    disabled={adoptMutation.isPending || plan.status === "Adopted"}
                  >
                    {plan.status === "Adopted"
                      ? "已采纳并转入履约"
                      : adoptMutation.isPending
                        ? "提交中..."
                        : "确认采纳并生成履约记录"}
                  </button>
                </div>
              </form>
              {adoptMutation.error ? <ErrorPanel error={adoptMutation.error} /> : null}
            </Panel>
          </div>
        </div>
      ) : null}
    </>
  );
}

export function ReplenishmentOutcomePage({ context, api, params }: ScreenProps) {
  const navigate = useNavigate();
  const { listQuery, detailQuery, resolvedId } = useSelectedPlan(
    context,
    api,
    params.get("plan"),
  );
  const plan = detailQuery.data;

  const fulfillment = useQuery({
    queryKey: resourceKey(context, "replenishment-fulfillment", resolvedId),
    queryFn: ({ signal }) => listFulfillments(api, { limit: 10 }, signal),
  });

  const fulfillmentItems = fulfillment.data?.items ?? [];

  return (
    <>
      <PageHead
        title="补货履约与效果"
        back={{ id: "I17", label: "补货方案" }}
        actions={
          <ActionLink href="#I10" label="进入履约跟踪台账" kind="button" />
        }
      />
      <SectionNav items={REPLENISHMENT_SECTIONS} currentId="I18" />

      {listQuery.data && listQuery.data.items.length > 0 ? (
        <Panel title="切换方案">
          <label className="field">
            <span>补货方案</span>
            <select
              value={resolvedId ?? ""}
              onChange={(e) => navigate(`/I18?plan=${encodeURIComponent(e.target.value)}`)}
            >
              {listQuery.data.items.map((item) => (
                <option key={item.plan_id} value={item.plan_id}>
                  {item.plan_code} · {item.product_name}
                </option>
              ))}
            </select>
          </label>
        </Panel>
      ) : null}

      {detailQuery.error ? <ErrorPanel error={detailQuery.error} /> : null}

      {plan ? (
        <Panel title="补货采纳与履约关联">
          <Metrics
            items={[
              { label: "采纳状态", value: plan.status_label },
              { label: "建议补货量", value: `${plan.recommended_qty} ${plan.unit}` },
              { label: "预算占用", value: `¥${plan.estimated_cost_cny}` },
              { label: "基准版本", value: plan.baseline_version },
            ]}
          />
          <Facts
            fields={{
              方案编号: plan.plan_code,
              关联审批单号: plan.adopted_approval_id ?? "未关联或无需外部审批",
              关联履约申请: plan.adopted_fulfillment_id ?? "待生成",
              库存快照版本: `v${plan.stock_snapshot_version}`,
              测算依据: plan.calculation_basis,
            }}
          />
        </Panel>
      ) : null}

      <Panel title="近期补货履约收货追踪">
        {fulfillment.isPending ? <p className="caption">正在读取履约记录...</p> : null}
        {fulfillment.error ? <ErrorPanel error={fulfillment.error} /> : null}
        {fulfillmentItems.length > 0 ? (
          <RecordTable
            columns={[
              { header: "履约单号" },
              { header: "商品名称" },
              { header: "门店" },
              { header: "计划/实收" },
              { header: "履约状态", pill: true },
            ]}
            rows={fulfillmentItems.map((record: FulfillmentView) => ({
              cells: [
                record.fulfillment_number,
                record.product_name,
                record.store_name,
                `${record.ordered_quantity} / ${record.received_quantity} ${record.unit}`,
                record.status_label,
              ],
              record,
              target: `/I11?fulfillment=${encodeURIComponent(record.fulfillment_id)}`,
            }))}
            target="I11"
            onOpen={(row) => {
              if (row.target) navigate(row.target);
            }}
          />
        ) : (
          <p className="caption">暂无履约单据记录。</p>
        )}
      </Panel>
    </>
  );
}
