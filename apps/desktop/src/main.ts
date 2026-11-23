import { app, BrowserWindow, ipcMain, powerMonitor, session } from "electron";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { rendererPreferences } from "./security.js";
import type { NativeRequest, NativeResponse } from "@senly/contracts/native";

export interface LocalExecutor {
  request(payload: unknown): Promise<NativeResponse>;
  invalidate(): Promise<void>;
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
  session.defaultSession.setPermissionRequestHandler(
    (_contents, _permission, callback) => callback(false),
  );
  window.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  window.webContents.on("will-navigate", (event) => event.preventDefault());
  window.webContents.on("will-attach-webview", (event) =>
    event.preventDefault(),
  );
  const methods: NativeRequest["method"][] = [
    "getSessionStatus",
    "requestCapture",
    "stopCapture",
    "requestDictation",
    "stopSpeech",
    "stopInput",
    "subscribeDeviceEvents",
  ];
  for (const method of methods) {
    ipcMain.handle(`senly:${method}`, (event, payload: NativeRequest) => {
      if (
        event.sender !== window.webContents ||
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
    for (const method of methods) ipcMain.removeHandler(`senly:${method}`);
  });
  await window.loadFile(rendererFile);
  if (showWindow) window.show();
  return window;
}
