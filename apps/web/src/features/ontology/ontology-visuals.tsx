import { useState } from "react";
import type {
  ActionTypeDefinition,
  InterfaceDefinition,
  LinkTypeDefinition,
  ObjectTypeDefinition,
  SecurityMarkingRule,
} from "@senly/contracts/governance-upgrade-v1.8.0";

const cardinalityLabels: Readonly<Record<LinkTypeDefinition["cardinality"], string>> = {
  ONE_TO_ONE: "1:1 一对一",
  ONE_TO_MANY: "1:N 一对多",
  MANY_TO_ONE: "N:1 多对一",
  MANY_TO_MANY: "N:N 多对多",
};

const shortCardinality: Readonly<Record<LinkTypeDefinition["cardinality"], string>> = {
  ONE_TO_ONE: "1:1",
  ONE_TO_MANY: "1:N",
  MANY_TO_ONE: "N:1",
  MANY_TO_MANY: "N:N",
};

function explainCardinality(
  cardinality: LinkTypeDefinition["cardinality"],
  sourceName: string,
  targetName: string,
): string {
  switch (cardinality) {
    case "ONE_TO_ONE":
      return `每个【${sourceName}】唯一对应一个【${targetName}】，用于一对一扩展业务属性。`;
    case "ONE_TO_MANY":
      return `一个【${sourceName}】可关联多个【${targetName}】，用于从主实体展开明细集合。`;
    case "MANY_TO_ONE":
      return `多个【${sourceName}】归属于同一个【${targetName}】，用于按上级主实体归集或鉴权。`;
    case "MANY_TO_MANY":
      return `【${sourceName}】与【${targetName}】之间为多对多关联，支持双向图谱遍历。`;
  }
}

const statusPills: Readonly<Record<string, { label: string; cls: string }>> = {
  Published: { label: "已发布", cls: "green" },
  Draft: { label: "草稿", cls: "amber" },
  Disabled: { label: "已停用", cls: "red" },
};

const CARD_WIDTH = 244;
const COL_GAP = 112;
const ROW_GAP = 24;
const HEADER_HEIGHT = 34;

function estimateCardHeight(item: ObjectTypeDefinition, boundActionsCount: number): number {
  const propRows = Math.min(3, item.properties.length);
  const tagCount = item.implements_interfaces.length + boundActionsCount;
  return 72 + propRows * 22 + 16 + (tagCount > 0 ? tagCount * 28 + 8 : 0) + 28;
}

function computeTopologicalLayers(
  types: ObjectTypeDefinition[],
  links: LinkTypeDefinition[],
): ObjectTypeDefinition[][] {
  if (types.length === 0) return [];
  const typeIds = new Set(types.map((item) => item.object_type_id));
  const layerById = new Map(types.map((item) => [item.object_type_id, 0]));
  const maxLayer = Math.max(0, types.length - 1);

  for (let pass = 0; pass < types.length; pass += 1) {
    let changed = false;
    for (const link of links) {
      if (
        !typeIds.has(link.source_object_type_id) ||
        !typeIds.has(link.target_object_type_id) ||
        link.source_object_type_id === link.target_object_type_id
      ) {
        continue;
      }
      const srcLayer = layerById.get(link.source_object_type_id) ?? 0;
      const dstLayer = layerById.get(link.target_object_type_id) ?? 0;
      if (dstLayer <= srcLayer && srcLayer < maxLayer) {
        layerById.set(link.target_object_type_id, srcLayer + 1);
        changed = true;
      }
    }
    if (!changed) break;
  }

  const maxFound = Math.max(...layerById.values(), 0);
  const columns: ObjectTypeDefinition[][] = Array.from({ length: maxFound + 1 }, () => []);
  for (const item of types) {
    const colIdx = layerById.get(item.object_type_id) ?? 0;
    columns[colIdx]?.push(item);
  }
  return columns.filter((col) => col.length > 0);
}

function layerTitle(colIndex: number, totalCols: number): string {
  if (totalCols === 1) return "对象实体";
  if (colIndex === 0) return "第 1 层 · 基础 / 来源实体";
  if (colIndex === totalCols - 1) return `第 ${colIndex + 1} 层 · 处置 / 衍生对象`;
  return `第 ${colIndex + 1} 层 · 核心业务对象`;
}

export function OntologyGraphView({
  types,
  links,
  interfaces,
  actions,
  selectedId,
  onSelect,
  linkError,
}: {
  types: ObjectTypeDefinition[];
  links: LinkTypeDefinition[];
  interfaces: InterfaceDefinition[];
  actions: ActionTypeDefinition[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  linkError?: unknown;
}) {
  const [selectedLinkId, setSelectedLinkId] = useState<string | null>(null);
  const typeById = new Map(types.map((item) => [item.object_type_id, item]));
  const interfaceByCode = new Map(interfaces.map((item) => [item.code, item]));
  const relatedIds = new Set<string>();
  if (selectedId) {
    for (const link of links) {
      if (link.source_object_type_id === selectedId) relatedIds.add(link.target_object_type_id);
      if (link.target_object_type_id === selectedId) relatedIds.add(link.source_object_type_id);
    }
  }

  const columns = computeTopologicalLayers(types, links);
  const colHeights = columns.map((col) => {
    const cardTotal = col.reduce((sum, item) => {
      const boundCount = actions.filter((a) => a.target_object_type_id === item.object_type_id).length;
      return sum + estimateCardHeight(item, boundCount);
    }, 0);
    return cardTotal + Math.max(0, col.length - 1) * ROW_GAP;
  });
  const maxColHeight = Math.max(...colHeights, 160);
  const canvasWidth = columns.length * CARD_WIDTH + Math.max(0, columns.length - 1) * COL_GAP;
  const canvasHeight = HEADER_HEIGHT + maxColHeight;

  const posById = new Map<
    string,
    { x: number; y: number; w: number; h: number; col: number }
  >();
  columns.forEach((col, colIndex) => {
    const colHeight = colHeights[colIndex] ?? 0;
    let curY = HEADER_HEIGHT + Math.max(0, Math.round((maxColHeight - colHeight) / 2));
    const x = colIndex * (CARD_WIDTH + COL_GAP);
    for (const item of col) {
      const boundCount = actions.filter((a) => a.target_object_type_id === item.object_type_id).length;
      const h = estimateCardHeight(item, boundCount);
      posById.set(item.object_type_id, { x, y: curY, w: CARD_WIDTH, h, col: colIndex });
      curY += h + ROW_GAP;
    }
  });

  const edgeGeometry = links
    .map((link, index) => {
      const fromPos = posById.get(link.source_object_type_id);
      const toPos = posById.get(link.target_object_type_id);
      if (!fromPos || !toPos) return null;
      if (fromPos.col < toPos.col) {
        const sx = fromPos.x + fromPos.w;
        const sy = fromPos.y + fromPos.h / 2;
        const tx = toPos.x;
        const ty = toPos.y + toPos.h / 2;
        const dx = Math.max(40, tx - sx);
        const path = `M ${sx} ${sy} C ${sx + dx * 0.48} ${sy}, ${tx - dx * 0.48} ${ty}, ${tx} ${ty}`;
        const labelX = (sx + tx) / 2;
        const labelY = (sy + ty) / 2;
        return { link, path, labelX, labelY };
      }
      const sx = fromPos.x + fromPos.w / 2;
      const sy = fromPos.y + fromPos.h;
      const tx = toPos.x + toPos.w / 2;
      const ty = toPos.y;
      const bend = ((index % 2) * 2 - 1) * 32;
      const mx = (sx + tx) / 2 + bend;
      const my = (sy + ty) / 2;
      const path = `M ${sx} ${sy} Q ${mx} ${my} ${tx} ${ty}`;
      const labelX = (sx + 2 * mx + tx) / 4;
      const labelY = (sy + 2 * my + ty) / 4;
      return { link, path, labelX, labelY };
    })
    .filter((entry): entry is NonNullable<typeof entry> => entry !== null);

  const selectedLink = links.find((item) => item.link_type_id === selectedLinkId) ?? null;
  const inspectedObject = types.find((item) => item.object_type_id === selectedId) ?? types[0] ?? null;

  return (
    <div className="gov-ontology-graph" role="region" aria-label="本体对象关系图谱">
      <div className="gov-viz-toolbar">
        <div className="gov-viz-legend">
          <span className="gov-viz-legend-item">
            <span className="gov-viz-dot green" />已选中对象
          </span>
          <span className="gov-viz-legend-item">
            <span className="gov-viz-dot blue" />关联上下游对象或接口
          </span>
          <span className="gov-viz-legend-item">
            <span className="gov-viz-dot amber" />需审批业务动作
          </span>
        </div>
        <span className="caption">
          共 {types.length} 个对象 · {links.length} 条关系 · {actions.length} 个动作
        </span>
      </div>

      {linkError !== undefined && linkError !== null && (
        <div className="gov-callout-warn">关联关系或动作定义暂未加载，当前仅展示本体对象与多态接口节点。</div>
      )}

      {interfaces.length > 0 && (
        <div className="gov-er-interfaces" aria-label="多态接口抽象层">
          {interfaces.map((iface) => {
            const implementers = types.filter((item) =>
              item.implements_interfaces.includes(iface.code),
            );
            return (
              <div className="gov-er-interface-node" key={iface.interface_id}>
                <strong>接口 · {iface.name} ({iface.code})</strong>
                <span>
                  约束 {iface.required_fields.length} 个必填字段 · 被{" "}
                  {implementers.length > 0
                    ? implementers.map((item) => item.name).join("、")
                    : "暂未绑定对象"}{" "}
                  实现
                </span>
              </div>
            );
          })}
        </div>
      )}

      <div className="gov-er-stage">
        <div
          className="gov-er-canvas"
          style={{ width: canvasWidth, height: canvasHeight }}
        >
          {columns.map((_, colIndex) => (
            <div
              key={`layer-${colIndex}`}
              className="gov-er-layer-title"
              style={{ left: colIndex * (CARD_WIDTH + COL_GAP), width: CARD_WIDTH }}
            >
              {layerTitle(colIndex, columns.length)}
            </div>
          ))}
          <svg
            className="gov-er-svg"
            width={canvasWidth}
            height={canvasHeight}
            aria-label="实体关系连线画布"
          >
            <defs>
              <marker
                id="er-arrow-default"
                markerWidth="8"
                markerHeight="8"
                refX="7"
                refY="4"
                orient="auto"
              >
                <path d="M 0 0 L 8 4 L 0 8 z" fill="#8b9991" />
              </marker>
              <marker
                id="er-arrow-active"
                markerWidth="8"
                markerHeight="8"
                refX="7"
                refY="4"
                orient="auto"
              >
                <path d="M 0 0 L 8 4 L 0 8 z" fill="#08704f" />
              </marker>
            </defs>
            {edgeGeometry.map(({ link, path }) => {
              const active =
                selectedLinkId === link.link_type_id ||
                (selectedId !== null &&
                  (link.source_object_type_id === selectedId ||
                    link.target_object_type_id === selectedId));
              return (
                <path
                  key={link.link_type_id}
                  d={path}
                  fill="none"
                  stroke={active ? "#08704f" : "#9aa8a0"}
                  strokeWidth={active ? 2.2 : 1.4}
                  markerEnd={active ? "url(#er-arrow-active)" : "url(#er-arrow-default)"}
                />
              );
            })}
          </svg>

          <div className="gov-er-entity-layer">
            {types.map((item) => {
              const pos = posById.get(item.object_type_id) ?? {
                x: 0,
                y: HEADER_HEIGHT,
                w: CARD_WIDTH,
                h: 160,
                col: 0,
              };
              const isSelected = item.object_type_id === selectedId;
              const isRelated = !isSelected && relatedIds.has(item.object_type_id);
              const isDimmed = selectedId !== null && !isSelected && !isRelated;
              const cardClass = [
                "gov-graph-card",
                isSelected ? "selected" : "",
                isRelated ? "related" : "",
                isDimmed ? "dimmed" : "",
              ]
                .filter(Boolean)
                .join(" ");
              const boundActions = actions.filter(
                (act) => act.target_object_type_id === item.object_type_id,
              );
              const statusInfo = statusPills[item.status] ?? { label: item.status, cls: "" };

              return (
                <button
                  key={item.object_type_id}
                  type="button"
                  className={cardClass}
                  style={{ left: pos.x, top: pos.y, width: pos.w, height: pos.h }}
                  aria-pressed={isSelected}
                  onClick={() => {
                    setSelectedLinkId(null);
                    onSelect(item.object_type_id);
                  }}
                >
                  <div>
                    <div className="gov-item-head">
                      <strong>{item.name}</strong>
                      <span className={`pill ${statusInfo.cls}`}>{statusInfo.label}</span>
                    </div>
                    <div className="gov-graph-meta">
                      <code>{item.code}</code>
                      <span>修订 {item.revision}</span>
                    </div>
                  </div>
                  <div className="gov-er-props">
                    {item.properties.slice(0, 3).map((prop) => (
                      <div className="gov-er-prop-row" key={prop.field_name}>
                        <span>
                          <code>{prop.field_name}</code>{" "}
                          <span className="caption">({prop.data_type})</span>
                        </span>
                        <span>
                          {prop.is_primary_key && <span className="gov-er-badge">PK</span>}{" "}
                          {prop.is_temporal && <span className="gov-er-badge temporal">时态</span>}{" "}
                          {prop.sensitivity_level === "CONFIDENTIAL" && (
                            <span className="gov-er-badge secret">机密</span>
                          )}
                        </span>
                      </div>
                    ))}
                  </div>
                  {(item.implements_interfaces.length > 0 || boundActions.length > 0) && (
                    <div className="gov-graph-tags">
                      {item.implements_interfaces.map((ifaceCode) => (
                        <span key={ifaceCode} className="pill blue">
                          接口：{interfaceByCode.get(ifaceCode)?.name ?? ifaceCode}
                        </span>
                      ))}
                      {boundActions.map((act) => (
                        <span
                          key={act.action_type_id}
                          className={`pill ${act.requires_approval ? "amber" : "green"}`}
                        >
                          动作：{act.code}
                          {act.requires_approval ? "（需审批）" : "（自动）"}
                        </span>
                      ))}
                    </div>
                  )}
                </button>
              );
            })}
          </div>

          {edgeGeometry.map(({ link, labelX, labelY }) => (
            <button
              key={`${link.link_type_id}-label`}
              type="button"
              className={`gov-er-link-label${selectedLinkId === link.link_type_id ? " active" : ""}`}
              style={{ left: labelX, top: labelY }}
              onClick={() => setSelectedLinkId(link.link_type_id)}
            >
              {link.code} · {shortCardinality[link.cardinality]}
            </button>
          ))}
        </div>
      </div>

      {selectedLink ? (
        <div className="gov-design-inspector" role="region" aria-label="关系详情">
          <div className="gov-item-head">
            <strong>关系详情 · {selectedLink.code}</strong>
            <button type="button" className="button" onClick={() => setSelectedLinkId(null)}>
              返回对象概览
            </button>
          </div>
          <p style={{ margin: 0 }}>
            {explainCardinality(
              selectedLink.cardinality,
              typeById.get(selectedLink.source_object_type_id)?.name ?? selectedLink.source_object_type_id,
              typeById.get(selectedLink.target_object_type_id)?.name ?? selectedLink.target_object_type_id,
            )}
          </p>
          <div className="gov-viz-toolbar" style={{ marginBottom: 0 }}>
            <span className="caption">
              关系基数：{cardinalityLabels[selectedLink.cardinality]} · 修订版本 v{selectedLink.version}
            </span>
            <div className="actions">
              <button
                type="button"
                className="text-button"
                onClick={() => {
                  setSelectedLinkId(null);
                  onSelect(selectedLink.source_object_type_id);
                }}
              >
                查看源对象：{typeById.get(selectedLink.source_object_type_id)?.name ?? "源对象"}
              </button>
              <button
                type="button"
                className="text-button"
                onClick={() => {
                  setSelectedLinkId(null);
                  onSelect(selectedLink.target_object_type_id);
                }}
              >
                查看目标对象：{typeById.get(selectedLink.target_object_type_id)?.name ?? "目标对象"}
              </button>
            </div>
          </div>
        </div>
      ) : (
        inspectedObject && (
          <div className="gov-design-inspector" role="region" aria-label="对象概览">
            <div className="gov-item-head">
              <strong>
                对象概览 · {inspectedObject.name} ({inspectedObject.code})
              </strong>
              <span className="caption">
                共 {inspectedObject.properties.length} 个强类型属性
              </span>
            </div>
            <p className="caption" style={{ margin: 0 }}>
              主键标识：
              {inspectedObject.properties
                .filter((prop) => prop.is_primary_key)
                .map((prop) => prop.field_name)
                .join("、") || "未指定"}
              {" · "}来源表：
              {[
                ...new Set(
                  inspectedObject.properties.map((prop) => prop.source_column.split(".", 1)[0]),
                ),
              ].join("、")}
              {" · "}关联出边 {links.filter((l) => l.source_object_type_id === inspectedObject.object_type_id).length} 条、
              入边 {links.filter((l) => l.target_object_type_id === inspectedObject.object_type_id).length} 条、
              挂载动作 {actions.filter((a) => a.target_object_type_id === inspectedObject.object_type_id).length} 个
              （其中{" "}
              {
                actions.filter(
                  (a) => a.target_object_type_id === inspectedObject.object_type_id && a.requires_approval,
                ).length
              }{" "}
              个需经 CP03 人工审批）
            </p>
          </div>
        )
      )}

      <div className="gov-graph-edges">
        <span className="caption">对象关联连线</span>
        {links.length === 0 ? (
          <span className="caption">当前范围暂无已登记的对象关系连线。</span>
        ) : (
          links.map((link) => {
            const source = typeById.get(link.source_object_type_id);
            const target = typeById.get(link.target_object_type_id);
            const highlighted =
              selectedId !== null &&
              (link.source_object_type_id === selectedId ||
                link.target_object_type_id === selectedId);
            const statusInfo = statusPills[link.status] ?? { label: link.status, cls: "" };
            return (
              <div
                key={link.link_type_id}
                className={`gov-graph-edge-row${highlighted ? " highlighted" : ""}`}
              >
                <div>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => {
                      setSelectedLinkId(null);
                      onSelect(link.source_object_type_id);
                    }}
                  >
                    {source ? `${source.name} (${source.code})` : link.source_object_type_id}
                  </button>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => setSelectedLinkId(link.link_type_id)}
                  >
                    {" "}
                    ──[{link.code} · {cardinalityLabels[link.cardinality]}]──▶{" "}
                  </button>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => {
                      setSelectedLinkId(null);
                      onSelect(link.target_object_type_id);
                    }}
                  >
                    {target ? `${target.name} (${target.code})` : link.target_object_type_id}
                  </button>
                </div>
                <span className={`pill ${statusInfo.cls}`}>{statusInfo.label}</span>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}

function matchPropertyRules(
  object: ObjectTypeDefinition,
  fieldName: string,
  rules: SecurityMarkingRule[],
) {
  const fieldRefs = new Set([
    `${object.code}.${fieldName}`,
    `${object.object_type_id}.${fieldName}`,
    fieldName,
  ]);
  const objectRefs = new Set([object.code, object.object_type_id]);
  return rules.filter(
    (rule) =>
      (rule.target_scope === "PROPERTY" && fieldRefs.has(rule.target_ref)) ||
      (rule.target_scope === "OBJECT" && objectRefs.has(rule.target_ref)),
  );
}

function matchLinkRules(object: ObjectTypeDefinition, rules: SecurityMarkingRule[]) {
  const objectRefs = new Set([object.code, object.object_type_id]);
  return rules.filter(
    (rule) =>
      (rule.target_scope === "LINK" &&
        (objectRefs.has(rule.target_ref) ||
          rule.target_ref.startsWith(`${object.code}.`) ||
          rule.target_ref.startsWith(`${object.object_type_id}.`))) ||
      (rule.target_scope === "OBJECT" && objectRefs.has(rule.target_ref)),
  );
}

function pickDenyingRule(
  matched: SecurityMarkingRule[],
  personaCode: string,
): SecurityMarkingRule | undefined {
  const denied = matched.filter((rule) => !rule.allowed_roles.includes(personaCode));
  if (denied.length === 0) return undefined;
  return denied.find((rule) => rule.deny_policy === "DENY_403_TRUNCATE") ?? denied[0];
}

export function SecurityPermissionMatrix({
  object,
  rules,
  personas,
  selectedPersona,
  onSelectPersona,
  onSelectRule,
}: {
  object: ObjectTypeDefinition;
  rules: SecurityMarkingRule[];
  personas: readonly (readonly [string, string])[];
  selectedPersona: string;
  onSelectPersona: (code: string) => void;
  onSelectRule: (rule: SecurityMarkingRule) => void;
}) {
  const linkRules = matchLinkRules(object, rules);

  return (
    <section className="panel" aria-label="岗位与字段权限矩阵">
      <div className="panel-head panel-pad" style={{ marginBottom: 0 }}>
        <div>
          <h2>岗位 × 字段权限矩阵（{object.name}）</h2>
          <p className="caption">点击岗位切换右侧只读试算，点击受限状态可直接编辑对应安全标记。</p>
        </div>
        <div className="gov-viz-legend">
          <span className="gov-viz-legend-item">
            <span className="gov-viz-dot green" />允许访问
          </span>
          <span className="gov-viz-legend-item">
            <span className="gov-viz-dot amber" />敏感脱敏
          </span>
          <span className="gov-viz-legend-item">
            <span className="gov-viz-dot red" />403 拒绝
          </span>
        </div>
      </div>
      <div className="table-wrap">
        <table className="gov-matrix-table">
          <thead>
            <tr>
              <th scope="col">字段 / 范围</th>
              <th scope="col">敏感分级</th>
              {personas.map(([code, label]) => (
                <th key={code} scope="col">
                  <button
                    type="button"
                    className={`text-button${selectedPersona === code ? " active" : ""}`}
                    onClick={() => onSelectPersona(code)}
                  >
                    {label.split("（", 1)[0]}
                    {selectedPersona === code ? "（试算中）" : ""}
                  </button>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {object.properties.map((prop) => {
              const matched = matchPropertyRules(object, prop.field_name, rules);
              return (
                <tr key={prop.field_name}>
                  <td>
                    <code>{prop.field_name}</code>{" "}
                    <span className="caption">({prop.data_type})</span>
                  </td>
                  <td>
                    <span
                      className={`pill ${
                        prop.sensitivity_level === "CONFIDENTIAL" ? "red" : "blue"
                      }`}
                    >
                      {prop.sensitivity_level}
                    </span>
                  </td>
                  {personas.map(([code]) => {
                    const blocker = pickDenyingRule(matched, code);
                    if (!blocker) {
                      return (
                        <td key={code}>
                          <span className="gov-matrix-badge allow">允许访问</span>
                        </td>
                      );
                    }
                    const isRedact = blocker.deny_policy === "REDACT_FIELD";
                    return (
                      <td key={code}>
                        <button
                          type="button"
                          className={`gov-matrix-badge ${isRedact ? "redact" : "deny"}`}
                          onClick={() => onSelectRule(blocker)}
                        >
                          {isRedact ? "敏感脱敏" : "403 拒绝"}
                        </button>
                      </td>
                    );
                  })}
                </tr>
              );
            })}
            <tr>
              <td>
                <strong>关系遍历（跨对象连接）</strong>
              </td>
              <td>
                <span className="pill">LINK</span>
              </td>
              {personas.map(([code]) => {
                const blocker = pickDenyingRule(linkRules, code);
                if (!blocker) {
                  return (
                    <td key={code}>
                      <span className="gov-matrix-badge allow">允许遍历</span>
                    </td>
                  );
                }
                const isRedact = blocker.deny_policy === "REDACT_FIELD";
                return (
                  <td key={code}>
                    <button
                      type="button"
                      className={`gov-matrix-badge ${isRedact ? "redact" : "deny"}`}
                      onClick={() => onSelectRule(blocker)}
                    >
                      {isRedact ? "敏感脱敏" : "403 截断"}
                    </button>
                  </td>
                );
              })}
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}
