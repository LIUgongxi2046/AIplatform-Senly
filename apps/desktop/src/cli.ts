import { relative } from "node:path";

const args = new Set(process.argv.slice(1));
if (args.has("--help") || args.has("-h")) {
  process.stdout.write(
    [
      "HeySenly Desktop CLI (@senly/desktop v0.1.0)",
      "Usage:",
      "  HeySenly [options]        Launch HeySenly inside Electron runtime",
      "  node app/dist/cli.js --help      Show CLI usage",
      "  node app/dist/cli.js --version   Show client version",
      "",
      "Environment:",
      "  SENLY_PLATFORM_ORIGIN     Platform base URL (default: http://127.0.0.1:8000)",
      "  SENLY_NATIVE_SOCKET       Native executor socket/pipe path",
      "  SENLY_DESKTOP_START_HASH  Initial route hash (default: #/L01)",
      "  SENLY_DESKTOP_HEADLESS=1  Keep desktop window hidden on startup",
      "",
    ].join("\n"),
  );
  process.exit(0);
}

if (args.has("--version") || args.has("-v")) {
  process.stdout.write("0.1.0\n");
  process.exit(0);
}

if (!process.versions.electron) {
  process.stderr.write(
    "HeySenly 桌面端需要通过 Electron 运行时启动；在普通 Node.js 环境下仅支持 --help 与 --version 检查。\n",
  );
  process.exit(1);
}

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
const envShortcut = process.env["SENLY_DESKTOP_SHORTCUT"]?.trim();
const stopShortcut =
  process.env["SENLY_DESKTOP_STOP_SHORTCUT"]?.trim() ||
  "CommandOrControl+Shift+Escape";
const deviceSessionId =
  process.env["SENLY_DEVICE_SESSION_ID"]?.trim() || undefined;

const [{ default: electron }, { localExecutor }, { startHeySenlyDesktop }] =
  await Promise.all([
    import("electron"),
    import("./executor.js"),
    import("./main.js"),
  ]);

await electron.app.whenReady();
await startHeySenlyDesktop({
  platformOrigin,
  startHash,
  executor: localExecutor(socketPath),
  ...(envShortcut ? { toggleShortcut: envShortcut } : {}),
  stopShortcut,
  ...(deviceSessionId ? { deviceSessionId } : {}),
  enableNativeCapture: process.env["SENLY_DESKTOP_NATIVE_CAPTURE"] !== "0",
  showWindow: process.env["SENLY_DESKTOP_HEADLESS"] !== "1",
});
