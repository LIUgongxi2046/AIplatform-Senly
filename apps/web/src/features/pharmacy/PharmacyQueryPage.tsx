import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import {
  ActionLink,
  Facts,
  InsightRow,
  PageHead,
  Panel,
} from "../../components/screen";
import { queryMaterial, type QueryResult } from "./api";
import { StateView } from "./support";

const MATERIAL_KINDS = ["商品说明书审核资料", "处方材料完整性记录"];
const PURPOSES = ["资料版本核查", "材料完整性核查"];

export function PharmacyQueryPage({ api }: ScreenProps) {
  const [kind, setKind] = useState(MATERIAL_KINDS[0] ?? "");
  const [purpose, setPurpose] = useState(PURPOSES[0] ?? "");
  const [question, setQuestion] = useState("核对当前资料版本、适用范围与核查记录");
  const query = useMutation({
    mutationFn: (signal: AbortSignal) =>
      queryMaterial(
        api,
        { material_kind: kind, purpose, query_text: question.trim() },
        signal,
      ),
  });
  const result: QueryResult | undefined = query.data;
  return (
    <>
      <PageHead
        title="药师资料查询"
        back={{ id: "P01", label: "药事服务", href: "#P01" }}
        actions={
          <ActionLink
            href={result?.material ? `#P03?material=${encodeURIComponent(result.material.material_id)}` : "#P03"}
            label="专业复核"
            kind="button primary"
          />
        }
      />
      <div className="pharmacy-query panel panel-pad">
        <form
          id="pharmacy-search"
          onSubmit={(event) => {
            event.preventDefault();
            query.mutate(new AbortController().signal);
          }}
        >
          <div className="form-grid">
            <label className="field">
              资料对象
              <select
                name="商品"
                value={kind}
                onChange={(event) => setKind(event.target.value)}
              >
                {MATERIAL_KINDS.map((option) => (
                  <option key={option}>{option}</option>
                ))}
              </select>
            </label>
            <label className="field">
              专业用途
              <select
                name="用途"
                value={purpose}
                onChange={(event) => setPurpose(event.target.value)}
              >
                {PURPOSES.map((option) => (
                  <option key={option}>{option}</option>
                ))}
              </select>
            </label>
            <label className="field full">
              查询内容
              <textarea
                name="问题"
                rows={3}
                required
                value={question}
                onChange={(event) => setQuestion(event.target.value)}
              />
            </label>
          </div>
          <div className="form-actions">
            <button type="submit" className="button primary">
              查询资料
            </button>
          </div>
        </form>
      </div>
      {query.isPending ? <StateView pending error={null}>{null}</StateView> : null}
      {query.error ? (
        <StateView pending={false} error={query.error}>
          {null}
        </StateView>
      ) : null}
      {result && result.material ? (
        <div className="grid-two section-space">
          <Panel title="检索结果">
            <div className="document-paper">
              <span className="document-tag">已审核资料</span>
              <h2>{result.material.material_name}</h2>
              <Facts
                fields={{
                  资料版本: result.material.material_version,
                  适用范围: result.material.scope,
                  来源: result.material.source,
                  更新时间: result.material.updated_at.slice(0, 16).replace("T", " "),
                  责任药师: result.material.pharmacist_name,
                }}
              />
              <ActionLink
                href={`#P03?material=${encodeURIComponent(result.material.material_id)}`}
                label="查看资料与复核 →"
                kind="citation"
              />
            </div>
          </Panel>
          <Panel title="来源与核查">
            <InsightRow
              label={result.material.source}
              text={`当前结果关联审核版本 ${result.material.material_version}，引用与专业核查记录可继续查看。`}
              href="#K04"
            />
            <Facts
              fields={Object.fromEntries(
                result.checks.map((check) => [check.name, check.detail]),
              )}
            />
          </Panel>
        </div>
      ) : result ? (
        <StateView pending={false} error={null} empty>
          {null}
        </StateView>
      ) : null}
    </>
  );
}
