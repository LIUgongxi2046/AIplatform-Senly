import { Link } from "react-router";
import { useQuery } from "@tanstack/react-query";
import type { ScreenProps } from "../../app/SenlyApplication";
import { resourceKey } from "../../app/context";
import { Pill, StatusPanel } from "../../components/screen";
import { readModel } from "./api";
import { statusNames } from "./labels";

export type Props = ScreenProps;

export function useModelId(params: URLSearchParams): string | null {
  return params.get("model");
}

export function MissingModel() {
  return (
    <StatusPanel state="empty">
      <p>请先从模型目录选择模型。</p>
      <Link className="button" to="/M01">
        返回模型服务
      </Link>
    </StatusPanel>
  );
}

export function useModel(
  api: Props["api"],
  context: Props["context"],
  id: string | null,
) {
  return useQuery({
    queryKey: resourceKey(context, "model", { id }),
    enabled: id !== null && id !== "",
    queryFn: ({ signal }) => {
      if (!id) throw new Error("请选择模型");
      return readModel(api, id, signal);
    },
  });
}

export function ModelState({
  model,
}: {
  model: NonNullable<ReturnType<typeof useModel>["data"]>;
}) {
  return (
    <div className="state-strip">
      <strong>{model.name}</strong>
      <code>
        {model.model_id} · 配置版本 {model.revision}
      </code>
      <Pill value={statusNames[model.status]} />
      <span>
        资源版本 {model.version} · {model.definition.provider} ·{" "}
        {model.definition.region}
      </span>
    </div>
  );
}
