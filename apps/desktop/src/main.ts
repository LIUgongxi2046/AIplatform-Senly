import electron from "electron";
import type { BrowserWindow as BrowserWindowInstance } from "electron";
import { randomUUID } from "node:crypto";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { rendererPreferences } from "./security.js";
import type {
  CaptureParameters,
  NativeRequest,
  NativeResponse,
} from "@senly/contracts/native";

const {
  app,
  BrowserWindow,
  desktopCapturer,
  globalShortcut,
  ipcMain,
  powerMonitor,
  session,
  systemPreferences,
} = electron;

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
  window: BrowserWindowInstance,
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
): Promise<BrowserWindowInstance> {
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

export interface CaptureSourceCandidate {
  id: string;
  name: string;
  thumbnailEmpty?: boolean;
}

export interface AuthorizedCaptureTarget {
  target_id: string;
  target_name: string;
  application: string;
}

export type WindowMatchResult =
  | { ok: true; source: CaptureSourceCandidate }
  | { ok: false; reason: "not_found" | "ambiguous"; candidates: string[] };

const GENERIC_TARGET_TOKENS = new Set(["窗口", "应用", "页面", "网页", "系统", "桌面", "工作台"]);

function normalizeTargetTokens(target: AuthorizedCaptureTarget): string[] {
  const rawParts = [
    target.application,
    ...target.target_name.split(/[·\-/|｜()（）\s]+/),
    ...target.application.split(/[·\-/|｜()（）\s]+/),
  ];
  const seen = new Set<string>();
  const tokens: string[] = [];
  for (const part of rawParts) {
    const trimmed = part.trim();
    if (trimmed.length < 2 || GENERIC_TARGET_TOKENS.has(trimmed)) continue;
    const lower = trimmed.toLowerCase();
    if (!seen.has(lower)) {
      seen.add(lower);
      tokens.push(lower);
    }
  }
  return tokens;
}

export function matchAuthorizedWindowSource(
  sources: CaptureSourceCandidate[],
  target: AuthorizedCaptureTarget,
): WindowMatchResult {
  const usable = sources.filter(
    (src) =>
      src.thumbnailEmpty !== true &&
      src.name.trim().length > 0 &&
      !src.name.toLowerCase().includes("heysenly"),
  );
  const fullTargetName = target.target_name.trim().toLowerCase();
  if (fullTargetName) {
    const exact = usable.filter((src) => {
      const normalized = src.name.trim().toLowerCase();
      return normalized === fullTargetName || normalized.includes(fullTargetName);
    });
    if (exact.length === 1) {
      return { ok: true, source: exact[0]! };
    }
    if (exact.length > 1) {
      return {
        ok: false,
        reason: "ambiguous",
        candidates: exact.map((src) => src.name),
      };
    }
  }
  const tokens = normalizeTargetTokens(target);
  const matched = usable.filter((src) => {
    const normalized = src.name.trim().toLowerCase();
    return tokens.some((token) => normalized.includes(token));
  });
  if (matched.length === 1) {
    return { ok: true, source: matched[0]! };
  }
  if (matched.length > 1) {
    return {
      ok: false,
      reason: "ambiguous",
      candidates: matched.map((src) => src.name),
    };
  }
  return {
    ok: false,
    reason: "not_found",
    candidates: usable.map((src) => src.name),
  };
}

async function fetchAuthorizedTarget(
  window: BrowserWindowInstance,
  allowedOrigin: string,
  targetRef: string,
): Promise<AuthorizedCaptureTarget | null> {
  const response = await window.webContents.session.fetch(
    `${allowedOrigin}/api/v1/context/targets`,
    {
      method: "GET",
      headers: { Origin: allowedOrigin },
    },
  );
  if (!response.ok) {
    throw new Error(`读取已授权目标窗口目录失败 (${response.status})`);
  }
  const payload = (await response.json()) as { items?: AuthorizedCaptureTarget[] };
  return payload.items?.find((item) => item.target_id === targetRef) ?? null;
}

async function captureAndUploadWindow(
  window: BrowserWindowInstance,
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
  const params = payload.parameters as CaptureParameters;
  const authorizedTarget = await fetchAuthorizedTarget(
    window,
    allowedOrigin,
    params.target_ref,
  ).catch(async (error: unknown) => {
    await stopNativeCapability(
      executor,
      payload.device_session_id,
      "stopCapture",
      "authorized capture target lookup failed",
    );
    throw error;
  });
  if (!authorizedTarget) {
    await stopNativeCapability(
      executor,
      payload.device_session_id,
      "stopCapture",
      "authorized capture target not found",
    );
    throw new Error("未找到已授权的目标窗口定义，已阻止采集其他窗口画面");
  }

  const sources = await desktopCapturer.getSources({
    types: ["window"],
    thumbnailSize: { width: 960, height: 600 },
    fetchWindowIcons: false,
  });
  const candidates: CaptureSourceCandidate[] = sources.map((src) => ({
    id: src.id,
    name: src.name,
    thumbnailEmpty: src.thumbnail.isEmpty(),
  }));
  const matched = matchAuthorizedWindowSource(candidates, authorizedTarget);
  if (!matched.ok) {
    await stopNativeCapability(
      executor,
      payload.device_session_id,
      "stopCapture",
      matched.reason === "ambiguous"
        ? "multiple candidate windows matched authorized target"
        : "authorized target window not found",
    );
    if (matched.reason === "ambiguous") {
      throw new Error(
        `检测到多个与「${authorizedTarget.target_name}」匹配的窗口（${matched.candidates.join("、")}），请关闭无关窗口后重试`,
      );
    }
    throw new Error(
      `未检测到已授权的目标窗口「${authorizedTarget.target_name}」，已拒绝上传其他窗口画面`,
    );
  }
  const selected = sources.find((src) => src.id === matched.source.id);
  if (!selected) {
    await stopNativeCapability(
      executor,
      payload.device_session_id,
      "stopCapture",
      "matched capture source disappeared",
    );
    throw new Error("已匹配的受控窗口画面不可用，请重试");
  }
  const jpegBuffer = selected.thumbnail.toJPEG(80);
  const imageDataUrl = `data:image/jpeg;base64,${jpegBuffer.toString("base64")}`;
  const size = selected.thumbnail.getSize();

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
        window_title: selected.name.trim().slice(0, 250),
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

const SHORTCUT_MODIFIERS: Record<string, string> = {
  ctrl: "Control",
  control: "Control",
  cmd: "Command",
  command: "Command",
  meta: "Super",
  super: "Super",
  commandorcontrol: "CommandOrControl",
  cmdorctrl: "CommandOrControl",
  alt: "Alt",
  option: "Alt",
  opt: "Alt",
  shift: "Shift",
};

const SHORTCUT_NAMED_KEYS: Record<string, string> = {
  space: "Space",
  tab: "Tab",
  enter: "Return",
  return: "Return",
  esc: "Escape",
  escape: "Escape",
  backspace: "Backspace",
  delete: "Delete",
  insert: "Insert",
  home: "Home",
  end: "End",
  pageup: "PageUp",
  pagedown: "PageDown",
  up: "Up",
  down: "Down",
  left: "Left",
  right: "Right",
  plus: "Plus",
  minus: "Minus",
};

export function normalizeDesktopShortcut(raw: string): string {
  const parts = raw
    .split("+")
    .map((part) => part.trim())
    .filter((part) => part.length > 0);
  if (parts.length === 0) {
    throw new Error("唤起快捷键不能为空");
  }
  const modifiers: string[] = [];
  const mainKeys: string[] = [];
  for (const part of parts) {
    const lower = part.toLowerCase();
    const mod = SHORTCUT_MODIFIERS[lower];
    if (mod) {
      if (!modifiers.includes(mod)) {
        modifiers.push(mod);
      }
      continue;
    }
    const named = SHORTCUT_NAMED_KEYS[lower];
    if (named) {
      mainKeys.push(named);
    } else if (/^[a-z0-9]$/.test(lower)) {
      mainKeys.push(lower.toUpperCase());
    } else if (/^f(?:[1-9]|1[0-9]|2[0-4])$/.test(lower)) {
      mainKeys.push(lower.toUpperCase());
    } else {
      throw new Error(`不支持的快捷键按键: ${part}`);
    }
  }
  if (modifiers.length === 0 || mainKeys.length !== 1) {
    throw new Error("快捷键必须包含至少一个修饰键（如 Ctrl/Cmd/Alt/Shift）与唯一主键");
  }
  return [...modifiers, mainKeys[0]!].join("+");
}

export async function startHeySenlyDesktop(
  options: HeySenlyDesktopOptions,
): Promise<BrowserWindowInstance> {
  await app.whenReady();
  const allowedOrigin = validatePlatformOrigin(options.platformOrigin);
  const hash = options.startHash ?? "#/L01";
  const normalizedHash = hash.startsWith("#") ? hash : `#${hash}`;
  const entryUrl = `${allowedOrigin}/${normalizedHash}`;
  let activeDeviceSessionId = options.deviceSessionId ?? "";
  let currentToggleShortcut = normalizeDesktopShortcut(
    options.toggleShortcut ?? "CommandOrControl+Shift+Space",
  );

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

  const isTrustedRendererEvent = (
    event: Electron.IpcMainInvokeEvent,
  ): boolean => {
    let frameOrigin = "";
    if (event.senderFrame) {
      try {
        frameOrigin = new URL(event.senderFrame.url).origin;
      } catch {
        frameOrigin = "";
      }
    }
    return (
      event.sender === window.webContents &&
      Boolean(event.senderFrame) &&
      event.senderFrame === window.webContents.mainFrame &&
      frameOrigin === allowedOrigin
    );
  };

  const handleToggleWindow = () => {
    if (window.isDestroyed()) return;
    if (window.isVisible() && window.isFocused()) {
      window.hide();
    } else {
      window.show();
      window.focus();
    }
  };

  const applyToggleShortcut = (
    rawShortcut: string,
  ): { applied: boolean; accelerator: string } => {
    const nextAccelerator = normalizeDesktopShortcut(rawShortcut);
    if (options.registerShortcuts === false) {
      currentToggleShortcut = nextAccelerator;
      return { applied: false, accelerator: currentToggleShortcut };
    }
    if (
      nextAccelerator === currentToggleShortcut &&
      globalShortcut.isRegistered(currentToggleShortcut)
    ) {
      return { applied: true, accelerator: currentToggleShortcut };
    }
    const previousAccelerator = currentToggleShortcut;
    if (globalShortcut.isRegistered(previousAccelerator)) {
      globalShortcut.unregister(previousAccelerator);
    }
    const registered = globalShortcut.register(
      nextAccelerator,
      handleToggleWindow,
    );
    if (!registered) {
      globalShortcut.register(previousAccelerator, handleToggleWindow);
      throw new Error(`全局唤起快捷键注册失败或已被系统占用: ${nextAccelerator}`);
    }
    currentToggleShortcut = nextAccelerator;
    return { applied: true, accelerator: currentToggleShortcut };
  };

  for (const method of NATIVE_METHODS) {
    ipcMain.handle(`senly:${method}`, async (event, payload: NativeRequest) => {
      if (!isTrustedRendererEvent(event) || payload.method !== method) {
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

  ipcMain.handle(
    "senlyDesktop:applyToggleShortcut",
    (event, shortcut: string) => {
      if (!isTrustedRendererEvent(event)) {
        throw new Error("原生桌面快捷键IPC来源无效");
      }
      return applyToggleShortcut(String(shortcut ?? ""));
    },
  );
  ipcMain.handle("senlyDesktop:getToggleShortcut", (event) => {
    if (!isTrustedRendererEvent(event)) {
      throw new Error("原生桌面快捷键IPC来源无效");
    }
    return currentToggleShortcut;
  });

  if (options.registerShortcuts !== false) {
    const toggleOk = globalShortcut.register(
      currentToggleShortcut,
      handleToggleWindow,
    );
    if (!toggleOk) {
      console.warn(`全局唤起快捷键注册未成功: ${currentToggleShortcut}`);
    }
    const stopKey = options.stopShortcut ?? "CommandOrControl+Shift+Escape";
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

  const syncSavedToggleShortcut = async () => {
    if (window.isDestroyed() || options.registerShortcuts === false) return;
    try {
      const response = await window.webContents.session.fetch(
        `${allowedOrigin}/api/v1/desktop/settings`,
        {
          method: "GET",
          headers: { Origin: allowedOrigin },
        },
      );
      if (!response.ok) return;
      const data = (await response.json()) as { shortcut_key?: unknown };
      if (typeof data.shortcut_key === "string" && data.shortcut_key.trim()) {
        applyToggleShortcut(data.shortcut_key);
      }
    } catch {
      // 未登录或网络不可达时保持现有已注册快捷键，避免中断界面加载
    }
  };

  if (options.registerShortcuts !== false) {
    window.webContents.on("did-finish-load", () => {
      void syncSavedToggleShortcut();
    });
    window.webContents.session.webRequest.onCompleted(
      {
        urls: [
          `${allowedOrigin}/api/v1/session*`,
          `${allowedOrigin}/api/v1/desktop/settings*`,
        ],
      },
      (details) => {
        if (details.statusCode === 200) {
          void syncSavedToggleShortcut();
        }
      },
    );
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
    ipcMain.removeHandler("senlyDesktop:applyToggleShortcut");
    ipcMain.removeHandler("senlyDesktop:getToggleShortcut");
  });

  await window.loadURL(entryUrl);
  if (options.showWindow !== false) window.show();
  return window;
}
