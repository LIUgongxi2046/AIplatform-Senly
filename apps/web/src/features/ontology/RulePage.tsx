import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  EmptyState,
  Facts,
  Panel,
  Pill,
  StatusPanel,
} from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { resourceKey } from "../../app/context";
import {
  createRule,
  idempotencyKey,
  listRules,
  type RuleInput,
  type RuleKind,
} from "./api";
import { RULE_KIND_LABELS } from "./support";

export function RulePage({ context, api, params }: ScreenProps) {
  const identifier = params.get("definition") ?? "";
  const [name, setName] = useState("门店归属与营业状态规则");
  const [kind, setKind] = useState<RuleKind>("COMPUTATION_RULE");
  const [description, setDescription] = useState("门店归属组织，营业状态按有效期管理");
  const [subject, setSubject] = useState("广东 / 华东组织");
  const [completionState, setCompletionState] = useState(
    "阻断当前对象并保留原因，不产生业务写入",
  );
  const [tool, setTool] = useState("CP03 受控动作");
  const [unit, setUnit] = useState("门店");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState<string | null>(null);
  const rules = useQuery({
    queryKey: resourceKey(context, "ontology-rules", { identifier }),
    queryFn: ({ signal }) => listRules(api, { limit: 50 }, signal),
  });
  const submit = () => {
    setError(null);
    setSaved(null);
    const body: RuleInput = {
      name: name.trim(),
      kind,
      inputs_text: `对象 ${identifier || "OBJ-STORE"} 的营业状态与组织归属`,
      outputs_text: "确定门店归属组织与营业状态有效性",
      unit: unit.trim(),
      subject: subject.trim(),
      approval: "领域负责人复核",
      tool: tool.trim(),
      unique_key: `rule-${crypto.randomUUID().slice(0, 8)}`,
      completion_state: completionState.trim(),
      description: description.trim(),
    };
    if (
      body.name === "" ||
      body.subject === "" ||
      body.description === "" ||
      body.completion_state === ""
    ) {
      setError(new Error("请填写规则名称、规则说明、授权范围与失败处理"));
      return;
    }
    setPending(true);
    void createRule(
      api,
      body,
      idempotencyKey("create-rule"),
      new AbortController().signal,
    ).then(
      (view) => {
        setPending(false);
        setSaved(view.rule_id);
        void rules.refetch();
      },
      (reason: unknown) => {
        setPending(false);
        setError(reason);
      },
    );
  };
  if (rules.isPending) return <StatusPanel state="loading" />;
  if (rules.isError) return <ErrorPanel error={rules.error} />;
  return (
    <section aria-label="规则与业务动作">
      <div className="grid-two">
        <Panel title="登记规则">
          <form
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="form-grid">
              <label className="field">
                规则名称
                <input
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                规则类型
                <select
                  value={kind}
                  onChange={(event) => setKind(event.target.value as RuleKind)}
                >
                  {(Object.keys(RULE_KIND_LABELS) as RuleKind[]).map((item) => (
                    <option key={item} value={item}>
                      {RULE_KIND_LABELS[item]}
                    </option>
                  ))}
                </select>
              </label>
              <label className="field">
                关联受控工具
                <input
                  value={tool}
                  onChange={(event) => setTool(event.target.value)}
                  required
                />
              </label>
              <label className="field">
                单位
                <input
                  value={unit}
                  onChange={(event) => setUnit(event.target.value)}
                  required
                />
              </label>
            </div>
            <label className="field">
              规则说明
              <textarea
                rows={2}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                required
              />
            </label>
            <label className="field">
              授权范围
              <input
                value={subject}
                onChange={(event) => setSubject(event.target.value)}
                required
              />
            </label>
            <label className="field">
              失败处理
              <textarea
                rows={2}
                value={completionState}
                onChange={(event) => setCompletionState(event.target.value)}
                required
              />
            </label>
            <div className="form-actions">
              <button type="submit" className="button primary" disabled={pending}>
                保存规则候选
              </button>
              <Link className="button" to="/N07">
                返回指标与对象目录
              </Link>
            </div>
          </form>
        </Panel>
        <Panel title="规则候选">
          {rules.data.items.length === 0 ? (
            <EmptyState
              title="当前范围没有记录"
              onClear={() => {
                setError(null);
              }}
            />
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th scope="col">工具</th>
                    <th scope="col">操作</th>
                    <th scope="col">权限范围</th>
                    <th scope="col">验证</th>
                  </tr>
                </thead>
                <tbody>
                  {rules.data.items.map((item) => (
                    <tr key={item.rule_id}>
                      <td>{item.tool}</td>
                      <td>{item.kind_label}</td>
                      <td>{item.subject}</td>
                      <td>
                        <Pill value={item.validation_label} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      </div>
      {rules.data.items.length > 0 ? (
        <div className="section-space">
          <Panel title="已登记规则">
            {rules.data.items.map((item) => (
              <Facts
                key={item.rule_id}
                fields={{
                  规则说明: item.description,
                  授权范围: item.subject,
                  失败处理: item.completion_state,
                  状态: item.status_label,
                }}
              />
            ))}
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
          <p>规则候选已保存：{saved}</p>
        </StatusPanel>
      ) : null}
      {error !== null ? <ErrorPanel error={error} /> : null}
    </section>
  );
}
