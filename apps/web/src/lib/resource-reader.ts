import type {
  MessageContent,
  MessageResult,
  ResourcePointer,
} from "@senly/contracts";
import type { ValidateFunction } from "ajv";
import type { StepResult } from "@senly/contracts/runtime";
import type { ViewContext } from "../app/context";
import { ApiClient } from "./api";
import { checked, sharedValidator, runtimeValidator } from "./schema";
import type { ResourceReader, ResourceValue } from "./run-stream";

export interface ResultBinding {
  schema_id: string;
  schema_version: string;
  validate: ValidateFunction;
  verifyScope: (
    content: unknown,
    pointer: ResourcePointer,
    context: ViewContext,
    run_id: string,
  ) => void;
}

export function createResourceReader(
  api: ApiClient,
  context: ViewContext,
  run_id: string,
  bindings: Partial<Record<ResourcePointer["resource_type"], ResultBinding>>,
): ResourceReader {
  return async (pointer, signal): Promise<ResourceValue> => {
    const result = await api.result(pointer.result_ref, signal);
    if (result.result_ref !== pointer.result_ref)
      throw new Error("结果引用不匹配");
    if (pointer.resource_type === "step") {
      if (
        result.schema_id !== "urn:senly:lld:runtime:1.0.0#/$defs/StepResult" ||
        result.schema_version !== "1.0.0"
      )
        throw new Error("步骤结果Schema不匹配");
      const content = checked(
        runtimeValidator<StepResult>("StepResult"),
        result.content,
      );
      if (
        content.environment_id !== context.environment_id ||
        content.organization_id !== context.organization_id ||
        content.run_id !== run_id ||
        content.step_id !== pointer.object_id ||
        content.version !== pointer.version
      )
        throw new Error("步骤结果与当前范围、编号或版本不匹配");
      return { pointer, content };
    }
    if (pointer.resource_type !== "message") {
      const binding = bindings[pointer.resource_type];
      if (!binding) throw new Error("资源结果缺少发布Schema绑定");
      if (
        result.schema_id !== binding.schema_id ||
        result.schema_version !== binding.schema_version
      )
        throw new Error("结果Schema版本不匹配");
      const content = checked(binding.validate, result.content);
      binding.verifyScope(content, pointer, context, run_id);
      return { pointer, content };
    }
    if (
      result.schema_id !== "urn:senly:lld:shared:1.0.0#/$defs/MessageResult" ||
      result.schema_version !== "1.0.0"
    )
      throw new Error("消息结果Schema不匹配");
    const message = checked(
      sharedValidator<MessageResult>("MessageResult"),
      result.content,
    );
    if (message.message_id !== pointer.object_id)
      throw new Error("消息身份不匹配");
    const body = await api.result(message.content_ref, signal);
    if (
      body.result_ref !== message.content_ref ||
      body.schema_id !== "urn:senly:lld:shared:1.0.0#/$defs/MessageContent" ||
      body.schema_version !== "1.0.0"
    )
      throw new Error("消息正文Schema不匹配");
    const content = checked(
      sharedValidator<MessageContent>("MessageContent"),
      body.content,
    );
    if (
      content.environment_id !== context.environment_id ||
      content.organization_id !== context.organization_id ||
      content.run_id !== run_id ||
      content.message_id !== pointer.object_id ||
      content.message_version !== pointer.version ||
      content.next_part_index !== message.next_part_index
    )
      throw new Error("消息正文水位或范围不匹配");
    return {
      pointer,
      content: message,
      message: { result: message, text: content.text },
    };
  };
}
