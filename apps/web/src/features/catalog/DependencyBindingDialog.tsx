import { useRef, useState } from "react";
import type { FormEvent } from "react";
import { useMutation } from "@tanstack/react-query";
import type {
  ApplicationDependencyBindings,
  ApplicationView,
  CatalogDependencies,
} from "@senly/contracts/catalog";
import { Dialog } from "../../components/Dialog";
import { ErrorPanel } from "../../components/States";
import type { ApiClient } from "../../lib/api";
import { updateApplication } from "./api";
import type { DependencyChoice, DependencyOptions } from "./dependency-options";

function find(options: DependencyChoice[], id: string) {
  return options.find((item) => item.binding.resource_id === id);
}

function optionValue(
  options: DependencyChoice[],
  binding?: CatalogDependencies[number],
) {
  const choice = find(options, binding?.resource_id ?? "");
  return choice && choice.binding.version === binding?.version
    ? choice.binding.resource_id
    : "";
}

export function DependencyBindingDialog({
  api,
  application,
  choices,
  close,
  saved,
}: {
  api: ApiClient;
  application: ApplicationView;
  choices: DependencyOptions;
  close: () => void;
  saved: (result: ApplicationView) => Promise<void>;
}) {
  const previous = application.definition.dependency_bindings;
  const [documentId, setDocumentId] = useState(
    optionValue(choices.knowledge, previous?.knowledge),
  );
  const document = find(choices.knowledge, documentId);
  const command = useRef<{ signature: string; id: string }>(null);
  const mutation = useMutation({
    mutationFn: (fields: FormData) => {
      const skill = find(choices.skills, String(fields.get("skill")));
      const tool = choices.tools.find(
        (item) => item.binding.resource_id === fields.get("tool"),
      );
      if (!skill || !document || !tool)
        throw new Error("请选择当前可读取的 Skill、企业知识及只读工具");
      const dependency_bindings: ApplicationDependencyBindings = {
        skill: skill.binding,
        knowledge: document.binding,
        read_tool: tool.binding,
        tool_credential_ref: tool.credential,
      };
      const changed = new Set(
        previous
          ? [previous.skill, previous.knowledge, previous.read_tool].map(
              (item) => item.resource_id,
            )
          : [],
      );
      const references = new Map(
        application.definition.dependency_versions
          .filter((item) => !changed.has(item.resource_id))
          .map((item) => [item.resource_id, item]),
      );
      for (const item of [skill.binding, document.binding, tool.binding])
        references.set(item.resource_id, item);
      const [first, ...rest] = references.values();
      if (!first) throw new Error("应用须保留固定依赖");
      const dependency_versions: CatalogDependencies = [first, ...rest];
      const definition = {
        ...application.definition,
        dependency_bindings,
        dependency_versions,
      };
      const signature = JSON.stringify(definition);
      if (command.current?.signature !== signature)
        command.current = { signature, id: crypto.randomUUID() };
      return updateApplication(
        api,
        application,
        { definition },
        command.current.id,
        new AbortController().signal,
      );
    },
    onSuccess: async (result) => {
      await saved(result);
      close();
    },
  });

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!mutation.isPending) mutation.mutate(new FormData(event.currentTarget));
  }

  return (
    <Dialog
      title="绑定项目依赖"
      close={close}
      closeLabel="取消"
      closeDisabled={mutation.isPending}
    >
      <form onSubmit={submit}>
        {mutation.error && <ErrorPanel error={mutation.error} />}
        <label className="field">
          <span>Skill 固定版本</span>
          <select
            name="skill"
            defaultValue={optionValue(choices.skills, previous?.skill)}
            disabled={mutation.isPending}
            required
          >
            <option value="">选择 Skill 版本</option>
            {choices.skills.map(({ binding, name }) => (
              <option key={binding.resource_id} value={binding.resource_id}>
                {name} · r{binding.version}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>知识资产名称</span>
          <select
            name="knowledge"
            value={documentId}
            onChange={(event) => setDocumentId(event.target.value)}
            disabled={mutation.isPending}
            required
          >
            <option value="">选择企业知识</option>
            {choices.knowledge.map(({ binding, name }) => (
              <option key={binding.resource_id} value={binding.resource_id}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>知识版本</span>
          <input readOnly value={document?.binding.version ?? ""} />
        </label>
        <label className="field">
          <span>只读工具凭证引用</span>
          <select
            name="tool"
            defaultValue={optionValue(choices.tools, previous?.read_tool)}
            disabled={mutation.isPending}
            required
          >
            <option value="">选择只读工具凭证引用</option>
            {choices.tools.map(({ binding, name, credential }) => (
              <option key={binding.resource_id} value={binding.resource_id}>
                {credential} · {name} · r{binding.version}
              </option>
            ))}
          </select>
        </label>
        <div className="form-actions">
          <button
            className="button primary"
            type="submit"
            disabled={mutation.isPending}
          >
            {mutation.isPending ? "正在保存" : "保存依赖草稿"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
