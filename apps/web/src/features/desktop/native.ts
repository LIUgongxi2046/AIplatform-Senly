import type { NativeRequest, NativeResponse } from "@senly/contracts/native";

type Payload = Omit<NativeRequest, "method">;

export interface SenlyNativeBridge {
  getSessionStatus(payload: Payload): Promise<NativeResponse>;
  requestCapture(payload: Payload): Promise<NativeResponse>;
  stopCapture(payload: Payload): Promise<NativeResponse>;
  requestDictation(payload: Payload): Promise<NativeResponse>;
  stopSpeech(payload: Payload): Promise<NativeResponse>;
  stopInput(payload: Payload): Promise<NativeResponse>;
  subscribeDeviceEvents(payload: Payload): Promise<NativeResponse>;
}

export interface SenlyDesktopBridge {
  applyToggleShortcut(shortcut: string): Promise<{ applied: boolean; accelerator: string }>;
  getToggleShortcut(): Promise<string>;
}

declare global {
  interface Window {
    senly?: SenlyNativeBridge;
    senlyDesktop?: SenlyDesktopBridge;
  }
}

export function hasNativeBridge(): boolean {
  return typeof window !== "undefined" && typeof window.senly === "object" && window.senly !== null;
}

export async function applyDesktopToggleShortcut(
  shortcut: string,
): Promise<{ applied: boolean; accelerator: string } | null> {
  if (typeof window === "undefined" || !window.senlyDesktop) {
    return null;
  }
  return window.senlyDesktop.applyToggleShortcut(shortcut);
}

export function buildNativePayload(
  deviceSessionId: string,
  parameters: NativeRequest["parameters"],
  ttlMs = 30_000,
): Payload {
  return {
    protocol_version: "1.0.0",
    message_id: crypto.randomUUID(),
    device_session_id: deviceSessionId,
    action_id: crypto.randomUUID(),
    deadline: new Date(Date.now() + ttlMs).toISOString(),
    parameters,
  };
}

function requireNativeBridge(): SenlyNativeBridge {
  if (!window.senly) {
    throw new Error("当前未运行在 HeySenly 独立桌面客户端环境，原生 IPC 不可用");
  }
  return window.senly;
}

export function invokeNativeStatus(deviceSessionId: string): Promise<NativeResponse> {
  return requireNativeBridge().getSessionStatus(
    buildNativePayload(deviceSessionId, {}),
  );
}

export function invokeNativeCapture(
  deviceSessionId: string,
  contextGrantId: string,
  targetRef: string,
): Promise<NativeResponse> {
  return requireNativeBridge().requestCapture(
    buildNativePayload(deviceSessionId, {
      context_grant_id: contextGrantId,
      target_ref: targetRef,
    }),
  );
}

export function invokeNativeStopCapture(
  deviceSessionId: string,
  reason: string,
): Promise<NativeResponse> {
  return requireNativeBridge().stopCapture(
    buildNativePayload(deviceSessionId, { reason }),
  );
}

export function invokeNativeStopInput(
  deviceSessionId: string,
  reason: string,
): Promise<NativeResponse> {
  return requireNativeBridge().stopInput(
    buildNativePayload(deviceSessionId, { reason }),
  );
}

export function invokeNativeSubscribe(
  deviceSessionId: string,
  cursor: string | null = null,
): Promise<NativeResponse> {
  return requireNativeBridge().subscribeDeviceEvents(
    buildNativePayload(deviceSessionId, { cursor }),
  );
}
