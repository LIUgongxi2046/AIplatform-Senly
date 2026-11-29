import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import Decimal from "decimal.js";
import { Link } from "react-router";
import type {
  ModelStatus,
  ModelView,
  VerificationState,
} from "@senly/contracts/capabilities";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { parseRoute, routeHref } from "../../app/routes";
import { Icon } from "../../components/screen";
import { ErrorPanel, StatusPanel } from "../../components/States";
import { validator } from "../../lib/schema";
import { readModelUsage } from "./api";
import { isoRange } from "./labels";
import {
  ModelSecondaryNav,
  modelRoleLabel,
  type ModelWorkbench,
} from "./ModelSecondaryNav";

const modelValidator = validator<ModelView>(
  "urn:senly:lld:capabilities:1.0.0",
  "ModelView",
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

const verificationNames: Record<VerificationState, string> = {
  NOT_RUN: "未运行验证",
  Pending: "待验证",
  Passed: "验证通过",
  Failed: "验证未通过",
  Unknown: "验证状态未知",
};

export default function ModelDetailPage({
  api,
  context,
  params,
  workbench,
}: ScreenProps & { workbench: ModelWorkbench }) {
  const modelId = params.get("model");
  const revision = params.get("revision") ?? "";
  return (
    <ModelDetail
      key={JSON.stringify([
        resourceKey(context, "model-detail"),
        modelId,
        revision,
      ])}
      api={api}
      context={context}
      modelId={modelId}
      revision={revision}
      workbench={workbench}
      params={params}
    />
  );
}

function ModelDetail({
  api,
  context,
  modelId,
  revision,
  workbench,
  params,
}: Pick<ScreenProps, "api" | "context"> & {
  modelId: string | null;
  revision: string;
  workbench: ModelWorkbench;
  params: URLSearchParams;
}) {
  const model = useQuery({
    queryKey: resourceKey(context, "model-detail", {
      modelId,
      revision,
    }),
    enabled: modelId !== null && modelId !== "",
    queryFn: async ({ signal }) => {
      if (!modelId) throw new Error("请选择模型");
      const query = new URLSearchParams();
      if (revision) query.set("revision", revision);
      const suffix = query.size ? `?${query}` : "";
      const result = await api.read(
        `/api/v1/models/${encodeURIComponent(modelId)}${suffix}`,
        modelValidator,
        signal,
      );
      if (
        result.model_id !== modelId ||
        result.environment_id !== context.environment_id ||
        result.organization_id !== context.organization_id ||
        (revision !== "" && result.revision !== revision)
      ) {
        throw new Error("模型详情与当前范围或配置版本不一致");
      }
      return result;
    },
  });
  const [range] = useState(() => isoRange(1));
  const usage = useQuery({
    queryKey: resourceKey(context, "model-usage", { modelId, range }),
    enabled: modelId !== null && modelId !== "",
    queryFn: ({ signal }) => {
      if (!modelId) throw new Error("请选择模型");
      return readModelUsage(api, modelId, range.since, range.until, signal);
    },
  });
  if (!modelId) return <StatusPanel state="empty">请选择模型</StatusPanel>;

  const target = new URLSearchParams(params);
  target.set("model", modelId);
  if (revision) target.set("revision", revision);
  const source = parseRoute(params.get("return") ?? "#M01");
  return (
    <section className="cap4-page" aria-label="模型详情">
      {model.isLoading && <StatusPanel state="loading" />}
      {model.isError && <ErrorPanel error={model.error} onRead={model.refetch} />}
      {usage.isError && <ErrorPanel error={usage.error} onRead={usage.refetch} />}
      {model.data && (
        <>
          <div className="page-head">
            <div className="title-group heading-with-path">
              <Link
                className="nav7-back"
                to={routeHref(source.screen_id, source.params)}
              >
                {<Icon name="chevron-down" />}
                返回
              </Link>
              <h1>{model.data.name}</h1>
              <nav
                className="page-breadcrumb nav7-breadcrumb"
                aria-label="页面层级"
              >
                <Link to="/H01">{modelRoleLabel(workbench)}</Link>
                <span className="nav7-separator" aria-hidden="true">
                  /
                </span>
                <Link to="/M01">模型服务</Link>
                <span className="nav7-separator" aria-hidden="true">
                  /
                </span>
                <span aria-current="page">{model.data.name}</span>
              </nav>
            </div>
            <div className="actions">
              <Link className="button primary" to={`/M05?${target}`}>
                版本与启用
              </Link>
              <Link className="button dev7-model-grant" to={`/M12?${target}`}>
                调用授权
              </Link>
            </div>
          </div>
          <ModelSecondaryNav role={workbench} currentId="M04" params={params} />
          <div className="state-strip">
            <code>{model.data.model_id}</code>
            <span className={`pill ${statusTones[model.data.status]}`.trim()}>
              {statusNames[model.data.status]}
            </span>
            <span>
              {model.data.definition.provider} ·{" "}
              {model.data.definition.model_version}
            </span>
          </div>
          <div className="metric-grid">
            <article className="metric">
              <div className="metric-label">今日调用</div>
              <div className="metric-number">
                {usage.data ? usage.data.calls : "—"}
                <small>最近 24 小时</small>
              </div>
            </article>
            <article className="metric">
              <div className="metric-label">P95 响应</div>
              <div className="metric-number">
                —<small>接口未返回时延样本</small>
              </div>
            </article>
            <article className="metric">
              <div className="metric-label">累计确认费用</div>
              <div className="metric-number">
                {usage.data ? `${usage.data.currency} ${new Decimal(usage.data.confirmed_amount).toFixed(2)}` : "—"}
                <small>按已取得原生用量归集</small>
              </div>
            </article>
            <article className="metric">
              <div className="metric-label">环境</div>
              <div
                className="metric-number metric-reference"
                title={context.environment_id}
              >
                {context.environment_id}
              </div>
            </article>
          </div>
          <div className="configuration">
            <section>
              <section className="panel panel-pad">
                <div className="panel-head">
                  <h2>服务配置与版本</h2>
                </div>
                <dl className="facts">
                  <Fact label="服务标识" value={model.data.model_id} />
                  <Fact
                    label="能力类型"
                    value={model.data.definition.capabilities
                      .map((item) => item.name)
                      .join(" / ")}
                  />
                  <Fact
                    label="模型版本"
                    value={model.data.definition.model_version}
                  />
                  <Fact label="提供方" value={model.data.definition.provider} />
                  <Fact label="服务区域" value={model.data.definition.region} />
                  <Fact
                    label="端点标识"
                    value={model.data.definition.endpoint_ref}
                  />
                  <Fact
                    label="凭证引用"
                    value={model.data.definition.credential_ref}
                  />
                  <Fact
                    label="输入上限"
                    value={model.data.definition.input_limits_ref}
                  />
                  <Fact
                    label="输出上限"
                    value={model.data.definition.output_limits_ref}
                  />
                  <Fact
                    label="服务负责人"
                    value={model.data.owner_id ?? "未登记负责人"}
                  />
                  <Fact
                    label="数据策略"
                    value={model.data.definition.data_policy_ref}
                  />
                  <Fact
                    label="服务目标"
                    value={model.data.definition.service_objective_ref}
                  />
                  <Fact
                    label="配置版本"
                    value={`${model.data.revision} · 资源版本 ${model.data.version}`}
                  />
                  <Fact
                    label="价格规则"
                    value={model.data.definition.pricing_version}
                  />
                  <Fact
                    label="原生计量单位"
                    value={model.data.definition.native_unit}
                  />
                </dl>
              </section>
              <section className="panel panel-pad">
                <div className="panel-head">
                  <h2>路由策略</h2>
                </div>
                <div className="table-wrap">
                  <table className="cap4-table">
                    <thead>
                      <tr>
                        <th scope="col">策略 / 场景</th>
                        <th scope="col">主服务 / 后备</th>
                        <th scope="col">切换条件</th>
                        <th scope="col">重试约束</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td colSpan={4}>
                          尚未接入路由策略记录接口。能力列表只说明服务支持的能力类型，不代表路由记录；正式路由策略按模型版本登记后在此展示主服务、后备、切换条件与重试约束。
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
                <p className="route-pending">
                  路由策略、后备服务与切换条件保留在正式路由任务中，模型目录接口不提供这些字段。
                </p>
              </section>
              <section className="panel panel-pad">
                <div className="panel-head">
                  <h2>调用保护与恢复</h2>
                </div>
                <div className="table-wrap">
                  <table className="cap4-table">
                    <thead>
                      <tr>
                        <th scope="col">控制项</th>
                        <th scope="col">当前设置</th>
                        <th scope="col">触发后处理</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <td>总超时</td>
                        <td>
                          {model.data.definition.timeout_ms
                            ? `${model.data.definition.timeout_ms} ms`
                            : "未登记"}
                        </td>
                        <td>失败尝试保留 Trace 与费用回执</td>
                      </tr>
                      <tr>
                        <td>重试</td>
                        <td>关闭隐含自动重试</td>
                        <td>不重放来源状态不明的业务写入</td>
                      </tr>
                      <tr>
                        <td>隔离</td>
                        <td>环境 + 组织 + 模型授权范围</td>
                        <td>越权调用记录拒绝原因</td>
                      </tr>
                      <tr>
                        <td>退出</td>
                        <td>
                          {model.data.exit_plan
                            ? `生效于 ${model.data.exit_plan.effective_at}`
                            : "未登记退出计划"}
                        </td>
                        <td>禁止新请求；保留存量 Run 与回执</td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </section>
            </section>
            <aside>
              <section className="panel panel-pad">
                <div className="panel-head">
                  <h2>成本与预算</h2>
                </div>
                <dl className="facts">
                  <Fact label="计量周期" value="待计量接口提供" />
                  <Fact label="币种" value="待计量回执提供" />
                  <Fact label="已确认费用" value="— （无当前范围回执）" />
                  <Fact
                    label="价格规则"
                    value={model.data.definition.pricing_version}
                  />
                  <Fact label="预算归属" value="—" />
                  <Fact
                    label="输入核算单价"
                    value="按价格规则在计量回执中确认"
                  />
                  <Fact
                    label="输出核算单价"
                    value="按价格规则在计量回执中确认"
                  />
                </dl>
              </section>
              <section className="panel panel-pad">
                <div className="panel-head">
                  <h2>相关操作</h2>
                </div>
                <div className="cap4-links">
                  <Link to={`/M03?${target}`}>查看验证</Link>
                  <Link to={`/M08?${target}`}>凭证轮换</Link>
                  <Link to={`/M06?${target}`}>模型退出</Link>
                  <Link to={`/M07?${target}`}>紧急停用</Link>
                  <Link to={`/M12?${target}`}>调用授权</Link>
                  <Link to="/V01">节点与调用观测</Link>
                </div>
              </section>
              <section className="panel panel-pad">
                <div className="panel-head">
                  <h2>变更记录</h2>
                </div>
                <div className="cap4-note">
                  <div>
                    <strong>{model.data.updated_at}</strong>
                    <p>
                      当前配置版本 {model.data.revision} 登记；资源版本{" "}
                      {model.data.version}。
                    </p>
                  </div>
                  <span className="pill">已登记</span>
                </div>
                <div className="cap4-note">
                  <div>
                    <strong>
                      {model.data.verification_ref ?? "尚无验证记录"}
                    </strong>
                    <p>
                      {verificationNames[model.data.verification_state]}
                      {model.data.verification_revision
                        ? ` · 配置版本 ${model.data.verification_revision}`
                        : ""}
                    </p>
                  </div>
                  <span
                    className={`pill ${
                      model.data.verification_state === "Passed" ? "green" : ""
                    }`.trim()}
                  >
                    {verificationNames[model.data.verification_state]}
                  </span>
                </div>
                <div className="cap4-note">
                  <div>
                    <strong>启用配置</strong>
                    <p>
                      {model.data.active_configuration
                        ? `配置版本 ${model.data.active_configuration.revision} · 策略版本 ${model.data.active_configuration.policy_version} · 启用人 ${model.data.active_configuration.activated_by}`
                        : "尚未启用配置版本"}
                    </p>
                  </div>
                  <span
                    className={`pill ${
                      model.data.active_configuration ? "green" : ""
                    }`.trim()}
                  >
                    {model.data.active_configuration ? "已启用" : "未启用"}
                  </span>
                </div>
              </section>
            </aside>
          </div>
        </>
      )}
    </section>
  );
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
