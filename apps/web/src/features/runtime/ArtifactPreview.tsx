import type { ScreenProps } from "../../app/SenlyApplication";
import type { StepOutputView } from "@senly/contracts/runtime";
import { MarkdownView } from "../../components/MarkdownView";
import { StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { readResult, type ArtifactView } from "./api";
import { formatMoment, useLoad } from "./common";

export function StepOutputContent({ result }: { result: StepOutputView }) {
  if (result.schema_id === "urn:senly:lld:shared:1.0.0#/$defs/MessageResult") {
    if (typeof result.output !== "string") throw new Error("会话正文格式无效");
    return <MarkdownView text={result.output} label="会话答复" />;
  }
  return <pre>{JSON.stringify(result.output, null, 2)}</pre>;
}

export function ArtifactPreview({
  api,
  artifact,
}: {
  api: ScreenProps["api"];
  artifact: ArtifactView;
}) {
  const preview = useLoad(
    async (signal) => {
      const result = await readResult(api, artifact.result_ref, signal);
      if (
        result.result_ref !== artifact.result_ref ||
        result.schema_id !== artifact.schema_id ||
        result.schema_version !== artifact.schema_version
      ) {
        throw new Error("产物正文与原引用或类型版本不一致");
      }
      return result.content;
    },
    [api, artifact.result_ref, artifact.schema_id, artifact.schema_version],
  );
  if (preview.status === "loading") return <StatusPanel state="loading" />;
  if (preview.status === "error") return <ErrorPanel error={preview.error} onRead={preview.reload} />;
  return (
    <>
      <p>
        结果引用 {artifact.result_ref} · {formatMoment(artifact.created_at)}
      </p>
      <pre>{JSON.stringify(preview.data, null, 2)}</pre>
    </>
  );
}
