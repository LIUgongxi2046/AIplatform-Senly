import { request, type IncomingMessage } from "node:http";
import type { NativeResponse } from "@senly/contracts/native";
import type { LocalExecutor } from "./main.js";

export function localExecutor(socketPath: string): LocalExecutor {
  const send = async (
    path: string,
    payload: unknown,
  ): Promise<NativeResponse> => {
    const response = await new Promise<IncomingMessage>((resolve, reject) => {
      const outgoing = request(
        {
          socketPath,
          path,
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-Native-Origin": "senly://desktop",
          },
        },
        resolve,
      );
      outgoing.on("error", reject);
      outgoing.setTimeout(5000, () =>
        outgoing.destroy(new Error("本地执行服务响应超时")),
      );
      outgoing.end(JSON.stringify(payload));
    });
    if (response.statusCode !== 200) {
      response.destroy();
      throw new Error(`本地执行服务拒绝请求 ${response.statusCode}`);
    }
    response.setEncoding("utf8");
    let content = "";
    for await (const chunk of response) {
      content += chunk;
      if (content.length > 1_048_576) {
        response.destroy();
        throw new Error("本地执行服务响应超过上限");
      }
    }
    return JSON.parse(content) as NativeResponse;
  };
  return {
    request: (payload) => send("/native", payload),
    invalidate: async () => {
      await send("/invalidate", {});
    },
  };
}
