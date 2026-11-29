const { contextBridge, ipcRenderer } =
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- sandbox preload使用Electron提供的CommonJS入口。
  require("electron") as typeof import("electron");
import type { NativeRequest, NativeResponse } from "@senly/contracts/native";

type Payload = Omit<NativeRequest, "method">;

const invoke = (
  method: NativeRequest["method"],
  payload: Payload,
): Promise<NativeResponse> =>
  ipcRenderer.invoke(`senly:${method}`, { ...payload, method });

contextBridge.exposeInMainWorld(
  "senly",
  Object.freeze({
    getSessionStatus: (payload: Payload) => invoke("getSessionStatus", payload),
    requestCapture: (payload: Payload) => invoke("requestCapture", payload),
    stopCapture: (payload: Payload) => invoke("stopCapture", payload),
    requestDictation: (payload: Payload) => invoke("requestDictation", payload),
    stopSpeech: (payload: Payload) => invoke("stopSpeech", payload),
    stopInput: (payload: Payload) => invoke("stopInput", payload),
    subscribeDeviceEvents: (payload: Payload) =>
      invoke("subscribeDeviceEvents", payload),
  }),
);

contextBridge.exposeInMainWorld(
  "senlyDesktop",
  Object.freeze({
    applyToggleShortcut: (shortcut: string): Promise<{ applied: boolean; accelerator: string }> =>
      ipcRenderer.invoke("senlyDesktop:applyToggleShortcut", shortcut),
    getToggleShortcut: (): Promise<string> =>
      ipcRenderer.invoke("senlyDesktop:getToggleShortcut"),
  }),
);
