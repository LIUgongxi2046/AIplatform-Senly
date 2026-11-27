import { relative } from "node:path";
import { app } from "electron";
import { localExecutor } from "./executor.js";
import { startHeySenlyDesktop } from "./main.js";

const platformOrigin =
  process.env["SENLY_PLATFORM_ORIGIN"]?.trim() || "http://127.0.0.1:8000";
const rawSocketPath =
  process.env["SENLY_NATIVE_SOCKET"]?.trim() || ".s/executor.sock";
const socketPath =
  rawSocketPath.startsWith("/") &&
  Buffer.byteLength(relative(process.cwd(), rawSocketPath), "utf8") <
    Buffer.byteLength(rawSocketPath, "utf8")
    ? relative(process.cwd(), rawSocketPath)
    : rawSocketPath;
const startHash = process.env["SENLY_DESKTOP_START_HASH"]?.trim() || "#/L01";
const toggleShortcut =
  process.env["SENLY_DESKTOP_SHORTCUT"]?.trim() || "CommandOrControl+Shift+Space";
const stopShortcut =
  process.env["SENLY_DESKTOP_STOP_SHORTCUT"]?.trim() ||
  "CommandOrControl+Shift+Escape";
const deviceSessionId =
  process.env["SENLY_DEVICE_SESSION_ID"]?.trim() || undefined;

void app.whenReady().then(() =>
  startHeySenlyDesktop({
    platformOrigin,
    startHash,
    executor: localExecutor(socketPath),
    toggleShortcut,
    stopShortcut,
    ...(deviceSessionId ? { deviceSessionId } : {}),
    enableNativeCapture: process.env["SENLY_DESKTOP_NATIVE_CAPTURE"] !== "0",
    showWindow: process.env["SENLY_DESKTOP_HEADLESS"] !== "1",
  }),
);
