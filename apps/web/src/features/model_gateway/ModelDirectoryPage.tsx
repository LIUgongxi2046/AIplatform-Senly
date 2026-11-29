import { useState } from "react";
import Decimal from "decimal.js";
import { Link } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { GovernanceExportResult } from "@senly/contracts/governance";
import type { ModelDirectoryExportResult } from "@senly/contracts/model-export";
import type {
  ModelDirectoryExportInput,
  ModelPage,
  ModelStatus,
} from "@senly/contracts/capabilities";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Icon } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { validator } from "../../lib/schema";
import { readModelUsageTotals } from "./api";
import { isoRange } from "./labels";
import { ModelSecondaryNav, type ModelWorkbench } from "./ModelSecondaryNav";

const pageValidator = validator<ModelPage>(
  "urn:senly:lld:capabilities:1.0.0",
  "ModelPage",
);
const exportValidator = validator<GovernanceExportResult>(
  "urn:senly:lld:governance:1.0.0",
  "GovernanceExportResult",
);
const exportContentValidator = validator<ModelDirectoryExportResult>(
  "urn:senly:lld:model-export:1.0.0",
  "ModelDirectoryExportResult",
);

const statusNames: Record<ModelStatus, string> = {
  Draft: "草稿",
  Verified: "已验证",
  Enabled: "已启用",
  Retiring: "退出中",
  Disabled: "已停用",
};

const statusTones: Record<ModelStatus, string> = {
  Draft: "",
  Verified: "blue",
  Enabled: "green",
  Retiring: "amber",
  Disabled: "",
};

type ModelDirectoryProps = Pick<ScreenProps, "api" | "context"> & {
  workbench: ModelWorkbench;
};

export default function ModelDirectoryPage({
  api,
  context,
  workbench,
}: ScreenProps & { workbench: ModelWorkbench }) {
  return (
    <ModelDirectory
      key={JSON.stringify(resourceKey(context, "model-directory"))}
      api={api}
      context={context}
      workbench={workbench}
    />
  );
}

function ModelDirectory({ api, context, workbench }: ModelDirectoryProps) {
  const [status, setStatus] = useState<ModelStatus | "">("");
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [positions, setPositions] = useState<(string | null)[]>([null]);
  const [index, setIndex] = useState(0);
  const [exportOpen, setExportOpen] = useState(false);
  const cursor = positions[index];
  const models = useQuery({
    queryKey: resourceKey(context, "model-directory", {
      status,
      search,
      cursor,
    }),
    queryFn: async ({ signal }) => {
      const query = new URLSearchParams({ limit: "20" });
      if (status) query.set("status", status);
      if (search) query.set("search", search);
      if (cursor) query.set("cursor", cursor);
      const page = await api.read(
        `/api/v1/models?${query}`,
        pageValidator,
        signal,
      );
      if (
        page.items.some(
          (item) =>
            item.environment_id !== context.environment_id ||
            item.organization_id !== context.organization_id,
        )
      ) {
        throw new Error("模型列表与当前范围不一致");
      }
      return page;
    },
  });

  const items = models.data?.items ?? [];
  const [range] = useState(() => isoRange(1));
  const usage = useQuery({
    queryKey: resourceKey(context, "model-usage-totals", range),
    queryFn: ({ signal }) =>
      readModelUsageTotals(api, range.since, range.until, signal),
  });
  const usageByModel = new Map(
    (usage.data ?? []).map((item) => [item.model_id, item]),
  );
  const providers = new Set(items.map((item) => item.definition.provider)).size;
  const attention = items.filter(
    (item) => item.status === "Retiring" || item.status === "Disabled",
  ).length;
  const calls = (usage.data ?? []).reduce(
    (total, item) => total + item.calls,
    0,
  );
  const amounts = new Map<string, Decimal>();
  for (const item of usage.data ?? []) {
    amounts.set(item.currency, (amounts.get(item.currency) ?? new Decimal(0)).plus(item.confirmed_amount));
  }
  const confirmed = [...amounts].map(([currency, amount]) => `${currency} ${amount.toFixed(2)}`).join(" · ");

  return (
    <section className="cap4-page" aria-label="模型服务">
      <div className="page-head">
        <div className="title-group">
          <h1>模型服务</h1>
        </div>
        <div className="actions">
          <Link className="button primary" to="/M02">
            登记模型
          </Link>
          <Link className="button dev7-model-grant" to="/M12">
            调用授权
          </Link>
        </div>
      </div>
      <ModelSecondaryNav role={workbench} currentId="M01" />
      <div className="metric-grid">
        <article className="metric">
          <div className="metric-label">已登记服务</div>
          <div className="metric-number">
            {models.data ? items.length : "—"}
            <small>
              {models.data ? `${providers} 个提供方 · 当前页` : "正在读取目录"}
            </small>
          </div>
        </article>
        <article className="metric">
          <div className="metric-label">今日调用</div>
          <div className="metric-number">
            {usage.data ? calls : "—"}
            <small>{usage.isError ? "计量暂时无法读取" : usage.data ? "最近 24 小时实际调用" : "正在读取计量"}</small>
          </div>
        </article>
        <article className="metric">
          <div className="metric-label">累计确认费用</div>
          <div className="metric-number">
            {confirmed || "—"}
            <small>{usage.data ? "按已取得原生用量归集" : "按调用回执归集"}</small>
          </div>
        </article>
        <article className="metric">
          <div className="metric-label">需关注</div>
          <div className="metric-number">
            {models.data ? attention : "—"}
            <small>当前页停用 / 退出中</small>
          </div>
        </article>
      </div>
      {usage.isError && <ErrorPanel error={usage.error} onRead={usage.refetch} />}
      <form
        className="cap4-filter"
        onSubmit={(event) => {
          event.preventDefault();
          setSearch(searchInput.trim());
          setPositions([null]);
          setIndex(0);
        }}
      >
        <label className="cap4-search">
          <Icon name="search" />
          <input
            name="query"
            aria-label="搜索模型、提供方、版本或服务编号"
            placeholder="搜索模型、提供方、版本或服务编号"
            value={searchInput}
            maxLength={200}
            onChange={(event) => setSearchInput(event.target.value)}
          />
        </label>
        <select
          name="status"
          aria-label="模型状态筛选"
          value={status}
          onChange={(event) => {
            setStatus(event.target.value as ModelStatus | "");
            setPositions([null]);
            setIndex(0);
          }}
        >
          <option value="">全部状态</option>
          {Object.entries(statusNames).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <button className="button" type="submit">
          查询
        </button>
        <button
          className="button"
          type="button"
          onClick={() => {
            setSearchInput("");
            setSearch("");
            setStatus("");
            setPositions([null]);
            setIndex(0);
          }}
        >
          重置
        </button>
        <button
          className="button"
          type="button"
          disabled={!models.data}
          onClick={() => setExportOpen(true)}
        >
          导出记录
        </button>
      </form>
      <section className="panel">
        {models.isPending && (
          <div className="panel-pad">
            <StatusPanel state="loading" />
          </div>
        )}
        {models.isError && (
          <div className="panel-pad">
            <ErrorPanel error={models.error} onRead={models.refetch} />
          </div>
        )}
        {models.data && items.length === 0 && (
          <div className="panel-pad cap4-empty">
            <h3>没有匹配的记录</h3>
            <p>调整关键词或状态后重新查询。</p>
          </div>
        )}
        {models.data && items.length > 0 && (
          <>
            <div className="table-wrap">
              <table className="cap4-table">
                <thead>
                  <tr>
                    <th scope="col">服务 / 版本</th>
                    <th scope="col">提供方 / 区域</th>
                    <th scope="col">能力</th>
                    <th scope="col">请求 / P95</th>
                    <th scope="col">累计费用</th>
                    <th scope="col">状态</th>
                    <th scope="col">操作</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((model) => (
                    <tr key={model.model_id}>
                      <td>
                        <Link
                          className="text-button"
                          to={`/M04?model=${encodeURIComponent(model.model_id)}`}
                        >
                          {model.name}
                        </Link>
                        <small>
                          {model.model_id} · {model.definition.model_version}
                        </small>
                      </td>
                      <td>
                        {model.definition.provider}
                        <small>{model.definition.region}</small>
                      </td>
                      <td>
                        <span
                          className={`pill ${statusTones[model.status]}`.trim()}
                        >
                          {model.definition.capabilities
                            .map((item) => item.name)
                            .join(" / ")}
                        </span>
                      </td>
                      <td>
                        {usageByModel.get(model.model_id)?.calls ?? "—"}
                        <small>最近 24 小时</small>
                      </td>
                      <td>
                        {usageByModel.get(model.model_id)
                          ? `${usageByModel.get(model.model_id)!.currency} ${new Decimal(usageByModel.get(model.model_id)!.confirmed_amount).toFixed(2)}`
                          : "—"}
                        <small>确认费用</small>
                      </td>
                      <td>
                        <span
                          className={`pill ${statusTones[model.status]}`.trim()}
                        >
                          {statusNames[model.status]}
                        </span>
                      </td>
                      <td>
                        <Link
                          className="text-button"
                          to={`/M04?model=${encodeURIComponent(model.model_id)}`}
                        >
                          查看路由
                        </Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="table-footer">
              <span>
                当前目录快照 {models.data.as_of} · 共 {items.length} 条
              </span>
              <div>
                <button
                  className="button"
                  type="button"
                  disabled={index === 0 || models.isFetching}
                  onClick={() => setIndex(index - 1)}
                >
                  上一页
                </button>
                <button
                  className="button"
                  type="button"
                  disabled={!models.data.next_cursor || models.isFetching}
                  onClick={() => {
                    const next = models.data?.next_cursor;
                    if (next) {
                      setPositions([...positions.slice(0, index + 1), next]);
                      setIndex(index + 1);
                    }
                  }}
                >
                  下一页
                </button>
              </div>
            </div>
          </>
        )}
      </section>
      <div className="cap4-grid section-space">
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>任务路由与降级</h2>
          </div>
          <div className="table-wrap">
            <table className="cap4-table">
              <thead>
                <tr>
                  <th scope="col">策略 / 场景</th>
                  <th scope="col">主服务</th>
                  <th scope="col">降级目标</th>
                  <th scope="col">触发条件</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td colSpan={4}>
                    任务路由与降级尚未接入正式路由记录接口；此处不展示推测的后备服务与触发条件。
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </section>
        <section className="panel panel-pad">
          <div className="panel-head">
            <h2>运行中的限制</h2>
          </div>
          {items.length === 0 ? (
            <div className="cap4-empty">当前筛选没有模型服务。</div>
          ) : (
            <>
              {items
                .filter((item) => item.status === "Retiring")
                .map((item) => (
                  <article
                    className="cap4-note"
                    key={`retire-${item.model_id}`}
                  >
                    <div>
                      <strong>{item.name} 退出中</strong>
                      <p>
                        已登记退出计划；禁止新请求，存量 Run 按退出计划处理。
                      </p>
                    </div>
                    <span className="pill amber">退出中</span>
                  </article>
                ))}
              {items
                .filter((item) => item.status === "Disabled")
                .map((item) => (
                  <article
                    className="cap4-note"
                    key={`disabled-${item.model_id}`}
                  >
                    <div>
                      <strong>{item.name} 已停用</strong>
                      <p>当前范围不接受新的模型调用，原有记录继续保留。</p>
                    </div>
                    <span className="pill">已停用</span>
                  </article>
                ))}
              <article className="cap4-note">
                <div>
                  <strong>调用与费用分开确认</strong>
                  <p>
                    列表不返回调用量与费用聚合；未知用量不会记为 0
                    元，需按调用回执核对。
                  </p>
                </div>
                <span className="pill">核算规则</span>
              </article>
            </>
          )}
        </section>
      </div>
      {models.data && exportOpen && (
        <ExportDialog
          api={api}
          context={context}
          asOf={models.data.as_of}
          search={search}
          status={status}
          onClose={() => setExportOpen(false)}
        />
      )}
    </section>
  );
}

function ExportDialog({
  api,
  context,
  asOf,
  search,
  status,
  onClose,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  asOf: string;
  search: string;
  status: ModelStatus | "";
  onClose: () => void;
}) {
  const [result, setResult] = useState<GovernanceExportResult | null>(null);
  const [content, setContent] = useState<ModelDirectoryExportResult | null>(
    null,
  );
  const filters: NonNullable<ModelDirectoryExportInput["filters"]> = {};
  if (search) filters.search = search;
  if (status) filters.status = status;
  const create = useMutation({
    mutationFn: async () => {
      if (!context.scope_version)
        throw new Error("当前会话没有可验证的范围版本，目录导出不可用");
      if (!context.purpose) throw new Error("当前会话没有可验证的用途");
      const input: ModelDirectoryExportInput = {
        filters,
        as_of: asOf,
        purpose: context.purpose,
        expected_scope_version: context.scope_version,
      };
      return api.write<GovernanceExportResult>(
        "/api/v1/models/export",
        input,
        crypto.randomUUID(),
        exportValidator,
        new AbortController().signal,
      );
    },
    onSuccess: (value) => {
      setResult(value);
      setContent(null);
    },
  });
  const refresh = useMutation({
    mutationFn: async (exportId: string) =>
      api.read(
        `/api/v1/models/export/${exportId}`,
        exportValidator,
        new AbortController().signal,
      ),
    onSuccess: (value) => setResult(value),
  });
  const read = useMutation({
    mutationFn: async () => {
      if (!result) throw new Error("尚未创建导出任务");
      const signal = new AbortController().signal;
      const envelope = await api.read(
        `/api/v1/models/export/${result.export_id}`,
        exportValidator,
        signal,
      );
      setResult(envelope);
      if (envelope.state !== "Ready") {
        throw new Error(
          `导出尚未完成，当前状态 ${envelope.state}，未读取结果内容`,
        );
      }
      return api.read(
        `/api/v1/models/export/${result.export_id}/content`,
        exportContentValidator,
        signal,
      );
    },
    onSuccess: (body) => setContent(body),
  });
  return (
    <dialog open aria-label="导出记录">
      <h2>导出记录</h2>
      <p className="export-note">
        导出固定当前目录快照 {asOf} 与服务版本集合，并登记原 Run / Step /
        Job。撤销授权或范围变化后无法读取结果。
      </p>
      {result && (
        <div className="export-result">
          <span>导出编号：{result.export_id}</span>
          <span>状态：{result.state}</span>
          <span>原 Run：{result.run_id}</span>
          <span>原 Job：{result.job_id}</span>
          <span>结果引用：{result.result_ref ?? "尚未生成"}</span>
          <span>内容校验和：{result.checksum ?? "尚未生成"}</span>
          {result.error && <span>错误：{result.error.message}</span>}
        </div>
      )}
      {content && (
        <pre className="export-result" aria-label="导出内容">
          {JSON.stringify(content, null, 2)}
        </pre>
      )}
      {create.isError && <ErrorPanel error={create.error} />}
      {refresh.isError && <ErrorPanel error={refresh.error} />}
      {read.isError && <ErrorPanel error={read.error} />}
      <div className="actions section-space">
        <button
          className="button"
          type="button"
          disabled={create.isPending}
          onClick={() => create.mutate()}
        >
          导出当前目录
        </button>
        <button
          className="button"
          type="button"
          disabled={!result || refresh.isPending}
          onClick={() => {
            if (result) refresh.mutate(result.export_id);
          }}
        >
          刷新状态
        </button>
        <button
          className="button"
          type="button"
          disabled={!result || read.isPending}
          onClick={() => read.mutate()}
        >
          读取结果
        </button>
        <button className="button" type="button" onClick={onClose}>
          关闭
        </button>
      </div>
    </dialog>
  );
}
