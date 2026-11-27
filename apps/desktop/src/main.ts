import {
  app,
  BrowserWindow,
  desktopCapturer,
  globalShortcut,
  ipcMain,
  powerMonitor,
  session,
  systemPreferences,
} from "electron";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { rendererPreferences } from "./security.js";
import type {
  CaptureParameters,
  NativeRequest,
  NativeResponse,
} from "@senly/contracts/native";

export interface LocalExecutor {
  request(payload: unknown): Promise<NativeResponse>;
  invalidate(): Promise<void>;
}

const NATIVE_METHODS: NativeRequest["method"][] = [
  "getSessionStatus",
  "requestCapture",
  "stopCapture",
  "requestDictation",
  "stopSpeech",
  "stopInput",
  "subscribeDeviceEvents",
];

function registerSecurityDefaults(): void {
  session.defaultSession.setPermissionRequestHandler(
    (_contents, _permission, callback) => callback(false),
  );
}

function attachWindowSecurityGuards(
  window: BrowserWindow,
  allowNavigationOrigin: string | null,
): void {
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-attach-webview", (event) =>
    event.preventDefault(),
  );
  window.webContents.on("will-navigate", (event, targetUrl) => {
    if (allowNavigationOrigin === null) {
      event.preventDefault();
      return;
    }
    try {
      if (new URL(targetUrl).origin !== allowNavigationOrigin) {
        event.preventDefault();
      }
    } catch {
      event.preventDefault();
    }
  });
}

export async function startDesktop(
  rendererFile: string,
  executor: LocalExecutor,
  showWindow = true,
): Promise<BrowserWindow> {
  await app.whenReady();
  const rendererUrl = pathToFileURL(resolve(rendererFile)).href;
  const window = new BrowserWindow({
    show: false,
    webPreferences: {
      ...rendererPreferences,
      preload: resolve(import.meta.dirname, "preload.cjs"),
    },
  });
  registerSecurityDefaults();
  attachWindowSecurityGuards(window, null);

  for (const method of NATIVE_METHODS) {
    ipcMain.handle(`senly:${method}`, (event, payload: NativeRequest) => {
      if (
        event.sender !== window.webContents ||
        !event.senderFrame ||
        event.senderFrame !== window.webContents.mainFrame ||
        event.senderFrame.url.split("#")[0] !== rendererUrl ||
        payload.method !== method
      )
        throw new Error("原生IPC来源或方法无效");
      return executor.request(payload);
    });
  }
  powerMonitor.on("lock-screen", () => {
    window.hide();
    void executor.invalidate();
  });
  let stoppedForQuit = false;
  app.on("before-quit", (event) => {
    if (stoppedForQuit) return;
    event.preventDefault();
    void executor.invalidate().then(() => {
      stoppedForQuit = true;
      app.quit();
    });
  });
  window.on("closed", () => {
    for (const method of NATIVE_METHODS) ipcMain.removeHandler(`senly:${method}`);
  });
  await window.loadFile(rendererFile);
  if (showWindow) window.show();
  return window;
}

export interface HeySenlyDesktopOptions {
  platformOrigin: string;
  startHash?: string;
  executor: LocalExecutor;
  toggleShortcut?: string;
  stopShortcut?: string;
  deviceSessionId?: string;
  enableNativeCapture?: boolean;
  registerShortcuts?: boolean;
  showWindow?: boolean;
}

function validatePlatformOrigin(rawOrigin: string): string {
  const parsed = new URL(rawOrigin);
  if (
    parsed.protocol !== "https:" &&
    !(
      parsed.protocol === "http:" &&
      (parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost")
    )
  ) {
    throw new Error("受控桌面端仅允许连接受信任本机回环或 HTTPS 平台地址");
  }
  return parsed.origin;
}

async function stopNativeCapability(
  executor: LocalExecutor,
  deviceSessionId: string,
  method: "stopCapture" | "stopInput",
  reason: string,
): Promise<void> {
  if (!deviceSessionId) {
    await executor.invalidate();
    return;
  }
  const request: NativeRequest = {
    protocol_version: "1.0.0",
    message_id: randomUUID(),
    device_session_id: deviceSessionId,
    action_id: randomUUID(),
    deadline: new Date(Date.now() + 30_000).toISOString(),
    method,
    parameters: { reason },
  };
  await executor.request(request);
}

async function captureAndUploadWindow(
  window: BrowserWindow,
  executor: LocalExecutor,
  allowedOrigin: string,
  payload: NativeRequest,
  nativeResponse: NativeResponse,
): Promise<void> {
  if (!nativeResponse.result_ref) {
    throw new Error("本地执行服务未返回截图引用标识");
  }
  if (process.platform === "darwin") {
    const permission = systemPreferences.getMediaAccessStatus("screen");
    if (permission === "denied" || permission === "restricted") {
      await stopNativeCapability(
        executor,
        payload.device_session_id,
        "stopCapture",
        "macOS screen recording permission denied",
      );
      throw new Error(
        "macOS 录屏权限未开启，请在系统设置 -> 隐私与安全性 -> 录屏与系统录音中允许当前应用后重试",
      );
    }
  }
  const sources = await desktopCapturer.getSources({
    types: ["window", "screen"],
    thumbnailSize: { width: 960, height: 600 },
    fetchWindowIcons: false,
  });
  const usable = sources.filter((src) => !src.thumbnail.isEmpty());
  const selected =
    usable.find((src) => !src.name.includes("HeySenly")) ?? usable[0];
  if (!selected) {
    await stopNativeCapability(
      executor,
      payload.device_session_id,
      "stopCapture",
      "no usable capture source available",
    );
    throw new Error("未获取到可用的桌面窗口截图，请确认系统录屏权限后重试");
  }
  const jpegBuffer = selected.thumbnail.toJPEG(80);
  const imageDataUrl = `data:image/jpeg;base64,${jpegBuffer.toString("base64")}`;
  const size = selected.thumbnail.getSize();
  const params = payload.parameters as CaptureParameters;

  const csrfCookies = await window.webContents.session.cookies.get({
    url: allowedOrigin,
    name: "senly_csrf",
  });
  const csrfToken = csrfCookies[0]?.value ?? "";
  if (!csrfToken) {
    throw new Error("当前桌面会话缺少 CSRF 凭证，请重新登录后再采集窗口");
  }
  const uploadResponse = await window.webContents.session.fetch(
    `${allowedOrigin}/api/v1/context/captures`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Origin: allowedOrigin,
        "X-CSRF-Token": csrfToken,
        "Idempotency-Key": `capture-${randomUUID()}`,
      },
      body: JSON.stringify({
        capture_ref: nativeResponse.result_ref,
        context_grant_id: params.context_grant_id,
        target_ref: params.target_ref,
        window_title: (selected.name || "受控应用窗口").slice(0, 250),
        image_data_url: imageDataUrl,
        width: size.width > 0 ? size.width : null,
        height: size.height > 0 ? size.height : null,
      }),
    },
  );
  if (!uploadResponse.ok) {
    const errorText = await uploadResponse.text();
    throw new Error(
      `上传受控窗口画面失败 (${uploadResponse.status}): ${errorText.slice(0, 300)}`,
    );
  }
}

export async function startHeySenlyDesktop(
  options: HeySenlyDesktopOptions,
): Promise<BrowserWindow> {
  await app.whenReady();
  const allowedOrigin = validatePlatformOrigin(options.platformOrigin);
  const hash = options.startHash ?? "#/L01";
  const normalizedHash = hash.startsWith("#") ? hash : `#${hash}`;
  const entryUrl = `${allowedOrigin}/${normalizedHash}`;
  let activeDeviceSessionId = options.deviceSessionId ?? "";

  const window = new BrowserWindow({
    width: 420,
    height: 720,
    useContentSize: true,
    minWidth: 400,
    minHeight: 620,
    title: "HeySenly",
    show: false,
    webPreferences: {
      ...rendererPreferences,
      preload: resolve(import.meta.dirname, "preload.cjs"),
    },
  });
  registerSecurityDefaults();
  attachWindowSecurityGuards(window, allowedOrigin);

  for (const method of NATIVE_METHODS) {
    ipcMain.handle(`senly:${method}`, async (event, payload: NativeRequest) => {
      let frameOrigin = "";
      if (event.senderFrame) {
        try {
          frameOrigin = new URL(event.senderFrame.url).origin;
        } catch {
          frameOrigin = "";
        }
      }
      if (
        event.sender !== window.webContents ||
        !event.senderFrame ||
        event.senderFrame !== window.webContents.mainFrame ||
        frameOrigin !== allowedOrigin ||
        payload.method !== method
      ) {
        throw new Error("原生IPC来源或方法无效");
      }
      if (payload.device_session_id) {
        activeDeviceSessionId = payload.device_session_id;
      }
      const response = await options.executor.request(payload);
      if (
        method === "requestCapture" &&
        options.enableNativeCapture !== false &&
        response.status === "Succeeded"
      ) {
        await captureAndUploadWindow(
          window,
          options.executor,
          allowedOrigin,
          payload,
          response,
        );
      }
      return response;
    });
  }

  if (options.registerShortcuts !== false) {
    const toggleKey = options.toggleShortcut ?? "CommandOrControl+Shift+Space";
    const stopKey = options.stopShortcut ?? "CommandOrControl+Shift+Escape";
    const toggleOk = globalShortcut.register(toggleKey, () => {
      if (window.isDestroyed()) return;
      if (window.isVisible() && window.isFocused()) {
        window.hide();
      } else {
        window.show();
        window.focus();
      }
    });
    if (!toggleOk) {
      console.warn(`全局唤起快捷键注册未成功: ${toggleKey}`);
    }
    const stopOk = globalShortcut.register(stopKey, () => {
      void stopNativeCapability(
        options.executor,
        activeDeviceSessionId,
        "stopInput",
        "global shortcut independent stop",
      );
      if (activeDeviceSessionId) {
        void stopNativeCapability(
          options.executor,
          activeDeviceSessionId,
          "stopCapture",
          "global shortcut capture stop",
        );
      }
    });
    if (!stopOk) {
      console.warn(`全局独立停止快捷键注册未成功: ${stopKey}`);
    }
  }

  powerMonitor.on("lock-screen", () => {
    if (!window.isDestroyed()) window.hide();
    void options.executor.invalidate();
  });

  app.on("will-quit", () => {
    globalShortcut.unregisterAll();
  });

  let stoppedForQuit = false;
  app.on("before-quit", (event) => {
    if (stoppedForQuit) return;
    event.preventDefault();
    void options.executor.invalidate().then(() => {
      stoppedForQuit = true;
      app.quit();
    });
  });

  window.on("closed", () => {
    for (const method of NATIVE_METHODS) {
      ipcMain.removeHandler(`senly:${method}`);
    }
  });

  await window.loadURL(entryUrl);
  if (options.showWindow !== false) window.show();
  return window;
}
