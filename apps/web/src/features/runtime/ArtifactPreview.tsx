import type { ScreenProps } from "../../app/SenlyApplication";
import { StatusPanel } from "../../components/screen";
import { ErrorPanel } from "../../components/States";
import { readResult, type ArtifactView } from "./api";
import { formatMoment, useLoad } from "./common";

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
  if (preview.status === "error") return <ErrorPanel error={preview.error} />;
  return (
    <>
      <p>
        结果引用 {artifact.result_ref} · {formatMoment(artifact.created_at)}
      </p>
      <pre>{JSON.stringify(preview.data, null, 2)}</pre>
    </>
  );
}
