import path from "node:path";
import { createHash } from "node:crypto";
import { cp, mkdtemp, readFile } from "node:fs/promises";
import { rmSync } from "node:fs";
import { preview } from "vite";

function requireNonEmpty(value, label) {
  if (!value || !value.trim()) {
    throw new Error(`缺少必需环境变量 ${label}`);
  }
  return value.trim();
}

const outputDir = path.resolve(
  requireNonEmpty(
    process.env.SENLY_C05_SIMULATION_OUTPUT,
    "SENLY_C05_SIMULATION_OUTPUT",
  ),
);
const webBuildDir = path.resolve(
  process.env.SENLY_C05_WEB_BUILD || "apps/web/dist/app",
);
const statePath = path.join(outputDir, "joint-state.json");
const dataset = JSON.parse(await readFile(statePath, "utf8"));
if (dataset.environment_mode !== "SIMULATED") {
  throw new Error("演示入口仅适用于 SIMULATED 环境");
}

const webOrigin = new URL(dataset.web_origin);
const backendOrigin = new URL(
  process.env.SENLY_C05_BACKEND_ORIGIN ??
    dataset.backend_origin ??
    "http://127.0.0.1:8768",
);
const certPath = path.resolve(
  process.env.SENLY_C05_TLS_CERT ??
    path.join(outputDir, "private", "localhost-cert.pem"),
);
const keyPath = path.resolve(
  process.env.SENLY_C05_TLS_KEY ??
    path.join(outputDir, "private", "localhost-key.pem"),
);
const bindHost = (process.env.SENLY_DEMO_BIND_HOST || webOrigin.hostname).trim();
const port = Number(webOrigin.port || "443");
const configurationSha256 = createHash("sha256")
  .update(
    JSON.stringify({
      outputDir,
      webBuildDir,
      webOrigin: webOrigin.origin,
      backendOrigin: backendOrigin.origin,
      bindHost,
      port,
    }),
  )
  .digest("hex");

const snapshot = await mkdtemp(path.join(outputDir, "web-build-"));
process.once("exit", () => rmSync(snapshot, { recursive: true, force: true }));
const entry = await readFile(path.join(webBuildDir, "index.html"));
await cp(webBuildDir, snapshot, { recursive: true, dereference: true });
if (!entry.equals(await readFile(path.join(snapshot, "index.html"))) ||
    !entry.equals(await readFile(path.join(webBuildDir, "index.html")))) {
  throw new Error("前端构建文件在启动期间发生变化，请在构建完成后启动服务");
}

const server = await preview({
  configFile: false,
  root: path.resolve("apps/web"),
  logLevel: "error",
  build: { outDir: snapshot },
  preview: {
    host: bindHost,
    port,
    strictPort: true,
    https: {
      cert: await readFile(certPath),
      key: await readFile(keyPath),
    },
    proxy: {
      "/api/v1": {
        target: backendOrigin.origin,
        changeOrigin: false,
        configure(proxy) {
          proxy.on("proxyRes", (upstream, _request, response) => {
            upstream.once("aborted", () => response.destroy());
            upstream.once("error", (error) => response.destroy(error));
            if (
              String(upstream.headers["content-type"]).startsWith(
                "text/event-stream",
              )
            ) {
              response.once("close", () => upstream.destroy());
              if (response.destroyed) upstream.destroy();
            }
          });
        },
      },
      "/__simulation/control": {
        target: backendOrigin.origin,
        changeOrigin: false,
      },
      "/__simulation/authorize": {
        target: backendOrigin.origin,
        changeOrigin: false,
      },
    },
  },
});

process.once("SIGTERM", () => void server.close());
process.once("SIGINT", () => void server.close());

console.log(
  JSON.stringify({
    environment: "SIMULATED",
    origin: webOrigin.origin,
    bind_host: bindHost,
    backend_origin: backendOrigin.origin,
    configuration_sha256: configurationSha256,
    ready_at: new Date().toISOString(),
  }),
);
