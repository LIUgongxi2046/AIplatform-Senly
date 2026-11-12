import type { NativeRequest, NativeResponse } from "@senly/contracts/native";

export interface NativeRuntime {
  id: string;
  sendNativeMessage(
    host: string,
    message: NativeRequest,
  ): Promise<NativeResponse>;
}

export function createNativeBridge(
  runtime: NativeRuntime,
  allowedExtensionId: string,
) {
  if (!allowedExtensionId || runtime.id !== allowedExtensionId) {
    throw new Error("扩展身份未登记");
  }
  return Object.freeze({
    request: async (message: NativeRequest): Promise<NativeResponse> => {
      const response = await runtime.sendNativeMessage(
        "com.senly.executor",
        message,
      );
      if (
        response.protocol_version !== "1.0.0" ||
        response.message_id !== message.message_id ||
        response.device_session_id !== message.device_session_id ||
        response.action_id !== message.action_id ||
        response.deadline !== message.deadline
      )
        throw new Error("原生回执与请求不一致");
      return response;
    },
  });
}
