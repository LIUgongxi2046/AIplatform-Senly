import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  Facts,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  createObject,
  idempotencyKey,
  listObjects,
  publishObject,
  validateObject,
  type ObjectInput,
  type ObjectKind,
} from "./api";
import { OBJECT_KIND_LABELS } from "./support";

export function ObjectDefinitionPage({
  context,
  api,
  params,
}: ScreenProps) {
  const identifier = params.get("definition") ?? "";
  const [name, setName] = useState("门店");
  const [kind, setKind] = useState<ObjectKind>("OBJECT_TYPE");
  const [fieldsText, setFieldsText] = useState("store_id");
  const [relationEndpoint, setRelationEndpoint] = useState(
    "Store → StockBatch → ReplenishmentDraft",
  );
  const [cardinality, setCardinality] = useState(
    "门店与商品对应多个批次，草稿绑定一个来源快照",
  );
  const [validFrom, setValidFrom] = useState("2026-11-01");
  const [validUntil, setValidUntil] = useState("2027-10-31");
  const [sourceMapping, setSourceMapping] = useState("SRC-MDM");
  const [permission, setPermission] = useState("组织 + 岗位 + 业务对象范围");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const existing = useQuery({
    queryKey: resourceKey(context, "ontology-object-lookup", { identifier }),
    queryFn: ({ signal }) =>
      listObjects(api, { query: identifier || undefined, limit: 5 }, signal),
    enabled: identifier !== "",
  });
  const submit = () => {
    setError(null);
    setSaved(null);
    const body: ObjectInput = {
      name: name.trim(),
      kind,
      identifier: (identifier.trim() || `OBJ-${crypto.randomUUID().slice(0, 8)}`),
      fields_text: fieldsText.trim(),
      relation_endpoint: relationEndpoint.trim(),
      cardinality: cardinality.trim(),
      valid_from: `${validFrom}T00:00:00Z`,
      valid_until:
        validUntil.trim() === "" ? null : `${validUntil}T00:00:00Z`,
      source_mapping: sourceMapping.trim(),
      permission: permission.trim(),
    };
    if (
      body.name === "" ||
      body.identifier === "" ||
      body.fields_text === "" ||
      body.relation_endpoint === "" ||
      body.cardinality === "" ||
      body.source_mapping === "" ||
      body.permission === ""
    ) {
      setError(new Error("请填写对象名称、标识、字段、关系端点、数量约束、源映射与权限"));
      return;
    }
    setPending(true);
    void createObject(
      api,
      body,
      idempotencyKey("create-object"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.object_id);
        void existing.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  if (existing.isPending) return <StatusPanel state="loading" />;
  if (existing.isError) return <ErrorPanel error={existing.error} />;
  const matched = existing.data?.items.find(
    (item) => item.identifier === identifier,
  );
  const validate = (object_id: string) => {
    setPending(true);
    setError(null);
    void validateObject(
      api,
      object_id,
      { reason: "核对对象、关系端点、数量约束与生效区间" },
      idempotencyKey("validate-object"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.status);
        void existing.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  const publish = (object_id: string) => {
    setPending(true);
    setError(null);
    void publishObject(
      api,
      object_id,
      {
        reason: "对象与关系定义已核对",
        compatibility: "字段向后兼容",
        impact_snapshot: "无登记消费者变更",
        review: "发布前已检查依赖",
      },
      idempotencyKey("publish-object"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.status);
        void existing.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  return (
    <section aria-label="对象与关系定义">
      {matched ? (
        <div className="grid-two">
          <Panel title="当前对象">
            <Facts
              fields={{
                对象名称: matched.name,
                标识: matched.identifier,
                类型: matched.kind_label,
                版本: matched.version,
                状态: matched.status_label,
              }}
            />
            <div className="actions">
              <Pill value={matched.status_label} />
              {matched.status === "Draft" || matched.status === "Failed" ? (
                <button
                  type="button"
                  className="button primary"
                  disabled={pending}
                  onClick={() => validate(matched.object_id)}
                >
                  验证对象
                </button>
              ) : null}
              {matched.status === "Ready" ? (
                <button
                  type="button"
                  className="button primary"
                  disabled={pending}
                  onClick={() => publish(matched.object_id)}
                >
                  发布对象
                </button>
              ) : null}
            </div>
          </Panel>
          <Panel title="已登记对象与规则验证">
            <Facts
              fields={{
                关系端点: matched.relation_endpoint,
                数量约束: matched.cardinality,
                生效区间:
                  matched.valid_until === null
                    ? matched.valid_from
                    : `${matched.valid_from} 至 ${matched.valid_until}`,
                源映射: matched.source_mapping,
                权限: matched.permission,
                验证状态: matched.validation_label,
              }}
            />
          </Panel>
        </div>
      ) : null}
      <div className="section-space">
        <Panel title={matched ? "编辑对象与关系定义" : "登记对象与关系定义"}>
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="form-grid">
              <label className="field">
                对象名称
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                标识
                <input
                  value={identifier}
                  disabled={identifier !== ""}
                  placeholder="OBJ-STORE"
                  required
                />
              </label>
              <label className="field">
                类型
                <select
                  value={kind}
                  onChange={(event) => setKind(event.target.value as ObjectKind)}
                >
                  {(Object.keys(OBJECT_KIND_LABELS) as ObjectKind[]).map(
                    (item) => (
                      <option key={item} value={item}>
                        {OBJECT_KIND_LABELS[item]}
                      </option>
                    ),
                  )}
                </select>
              </label>
              <label className="field">
                字段
                <input
                  value={fieldsText}
                  onChange={(event) => setFieldsText(event.target.value)}
                  required
                />
              </label>
            </div>
            <label className="field">
              关系端点
              <textarea
                rows={2}
                value={relationEndpoint}
                onChange={(event) => setRelationEndpoint(event.target.value)}
                required
              />
            </label>
            <label className="field">
              数量约束
              <textarea
                rows={2}
                value={cardinality}
                onChange={(event) => setCardinality(event.target.value)}
                required
              />
            </label>
            <div className="form-grid">
              <label className="field">
                生效区间起
                <input
                  type="date"
                  value={validFrom}
                  onChange={(event) => setValidFrom(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                生效区间止
                <input
                  type="date"
                  value={validUntil}
                  onChange={(event) => setValidUntil(event.target.value)}
                />
              </label>
              <label className="field">
                源映射
                <input
                  value={sourceMapping}
                  onChange={(event) => setSourceMapping(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                权限
                <input
                  value={permission}
                  onChange={(event) => setPermission(event.target.value)}
                  required
                />
              </label>
            </div>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                保存定义
              </button>
              <Link className="button" to="/N07">
                返回指标与对象目录
              </Link>
            </div>
          </form>
        </Panel>
      </div>
      {matched ? (
        <div className="section-space">
          <Panel title="相关记录">
            <div className="actions">
              <Link
                className="text-button"
                to={`/N10?definition=${encodeURIComponent(matched.identifier)}`}
              >
                规则与业务动作
              </Link>
              <Link
                className="text-button"
                to={`/N11?definition=${encodeURIComponent(matched.identifier)}`}
              >
                兼容检查
              </Link>
              <Link
                className="text-button"
                to={`/N13?definition=${encodeURIComponent(matched.identifier)}`}
              >
                查看对象关系
              </Link>
              <Link
                className="text-button"
                to={`/N14?definition=${encodeURIComponent(matched.identifier)}`}
              >
                依赖影响
              </Link>
            </div>
          </Panel>
        </div>
      ) : null}
      {pending ? (
        <StatusPanel state="waiting">
          <p>正在保存</p>
        </StatusPanel>
      ) : null}
      {saved !== null ? (
        <StatusPanel state="waiting">
          <p>记录已保存：{saved}</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
    </section>
  );
}
