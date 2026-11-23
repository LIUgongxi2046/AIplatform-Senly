import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import type { GovernanceExportResult } from "@senly/contracts/governance";
import type { IdentityDirectoryFilter } from "@senly/contracts/identity";
import type { ScreenProps } from "../../app/SenlyApplication";
import { ErrorPanel } from "../../components/States";
import { Dialog } from "../../components/Dialog";
import { validator } from "../../lib/schema";

const validate = validator<GovernanceExportResult>(
  "urn:senly:lld:governance:1.0.0",
  "GovernanceExportResult",
);

export function DirectoryExport({
  api,
  context,
  resource,
  filters,
  onClose,
}: {
  api: ScreenProps["api"];
  context: ScreenProps["context"];
  resource:
    | "organizations"
    | "identity-mappings"
    | "workspaces"
    | "credential-references";
  filters: IdentityDirectoryFilter;
  onClose: () => void;
}) {
  const [key, setKey] = useState<string>(() => crypto.randomUUID());
  const [result, setResult] = useState<GovernanceExportResult | null>(null);
  const [submitted, setSubmitted] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const generation = useRef(0);
  useEffect(() => {
    setKey(crypto.randomUUID());
    setResult(null);
    setSubmitted(false);
    return () => {
      generation.current += 1;
      controller.current?.abort();
    };
  }, [context.request_epoch, context.scope_version, context.purpose, resource]);
  const path = `/api/v1/${resource}/export`;
  const operation = useMutation({
    mutationFn: async (
      action: "create" | "lookup" | "refresh" | "download",
    ) => {
      controller.current = new AbortController();
      const signal = controller.current.signal;
      const currentGeneration = generation.current;
      if (action === "create") {
        if (!context.scope_version || !context.purpose)
          throw new Error("当前会话缺少范围版本或用途");
        const value = await api.write(
          path,
          {
            filters,
            selected_ids: [],
            purpose: context.purpose,
            expected_scope_version: context.scope_version,
          },
          key,
          validate,
          signal,
        );
        return { value, currentGeneration };
      }
      if (action === "lookup") {
        const value = await api.read(
          `${path}?${new URLSearchParams({ request_key: key })}`,
          validate,
          signal,
        );
        return { value, currentGeneration };
      }
      if (!result) throw new Error("尚未取得导出请求");
      const current = await api.read(
        `${path}/${encodeURIComponent(result.export_id)}`,
        validate,
        signal,
      );
      if (action === "download") {
        if (current.state !== "Ready")
          throw new Error(`导出当前状态为 ${current.state}`);
        const response = await api.response(
          `${path}/${encodeURIComponent(current.export_id)}/content`,
          signal,
        );
        const blob = await response.blob();
        signal.throwIfAborted();
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `identity-export-${current.export_id}.json`;
        link.click();
        URL.revokeObjectURL(url);
      }
      return { value: current, currentGeneration };
    },
    onSuccess: ({ value, currentGeneration }) => {
      if (currentGeneration === generation.current) setResult(value);
    },
    onError: () => setResult(null),
  });
  return (
    <Dialog title="导出记录" close={onClose}>
      <label>
        原请求编号
        <input
          value={key}
          disabled={operation.isPending}
          onChange={(event) => {
            setKey(event.target.value);
            setResult(null);
            setSubmitted(true);
          }}
        />
      </label>
      {result && (
        <div>
          <p>状态：{result.state}</p>
          <p>导出编号：{result.export_id}</p>
          <p>原 Run：{result.run_id}</p>
          <p>原 Job：{result.job_id}</p>
          {result.error && <p>{result.error.message}</p>}
        </div>
      )}
      {operation.isError && <ErrorPanel error={operation.error} />}
      <div className="actions">
        <button
          type="button"
          disabled={operation.isPending || submitted || !key}
          onClick={() => {
            setSubmitted(true);
            operation.mutate("create");
          }}
        >
          创建导出
        </button>
        <button
          type="button"
          disabled={operation.isPending || !key}
          onClick={() => operation.mutate("lookup")}
        >
          查询原请求
        </button>
        <button
          type="button"
          disabled={operation.isPending || !result}
          onClick={() => operation.mutate("refresh")}
        >
          刷新状态
        </button>
        <button
          type="button"
          disabled={operation.isPending || result?.state !== "Ready"}
          onClick={() => operation.mutate("download")}
        >
          下载 JSON
        </button>
      </div>
    </Dialog>
  );
}
