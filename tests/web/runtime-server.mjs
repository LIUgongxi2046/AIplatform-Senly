import path from "node:path";
import { readFile } from "node:fs/promises";
import { createServer, preview } from "vite";
import { loadRuntimeConfig } from "./runtime-config.mjs";
import { prototypeStyleLinks } from "./prototype-styles.mjs";

const { configuration, configuration_sha256 } = await loadRuntimeConfig();
const certPath = configuration.certificate_path;
const keyPath = configuration.private_key_path;
if (!certPath || !keyPath) throw new Error("缺少本次SIMULATED联调TLS文件路径");
const root = process.cwd();
const frontend = {
  configFile: false,
  root: path.join(root, "apps/web"),
  logLevel: "error",
};
const transport = {
  host: "localhost",
  port: Number(new URL(configuration.web_origin).port || "443"),
  strictPort: true,
  https: { cert: await readFile(certPath), key: await readFile(keyPath) },
  proxy: {
    "/api/v1": {
      target: configuration.backend_origin,
      changeOrigin: false,
      configure(proxy) {
        proxy.on("proxyRes", (upstream, _request, response) => {
          upstream.once("aborted", () => response.destroy());
          upstream.once("error", (error) => response.destroy(error));
          if (String(upstream.headers["content-type"]).startsWith("text/event-stream")) {
            response.once("close", () => upstream.destroy());
            if (response.destroyed) upstream.destroy();
          }
        });
      },
    },
    "/__simulation/control": {
      target: configuration.backend_origin,
      changeOrigin: false,
    },
    "/__simulation/authorize": {
      target: configuration.backend_origin,
      changeOrigin: false,
    },
  },
};

const build = process.env.SENLY_C05_WEB_BUILD;
const server = build === undefined ? await createServer({
  ...frontend,
  server: {
    ...transport,
    fs: {
      allow: [
        "apps/web",
        "tests/web",
        "packages/contracts",
        "design",
        "node_modules",
      ].map((directory) => path.join(root, directory)),
    },
  },
  plugins: [
    {
      name: "SIMULATED-C05-runtime",
      configureServer(instance) {
        instance.middlewares.use((request, response, next) => {
          if (request.url === "/__simulated-c05-config") {
            response.setHeader("Content-Type", "application/json");
            response.setHeader("Cache-Control", "no-store");
            response.end(
              JSON.stringify({
                environment: "SIMULATED",
                configuration_sha256,
              }),
            );
            return;
          }
          if (request.url !== "/__simulated-c05-runtime") return next();
          response.setHeader("X-Senly-Environment", "SIMULATED");
          response.setHeader("Content-Type", "text/html; charset=utf-8");
          response.setHeader("Cache-Control", "no-store");
          response.end(
            `<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">${prototypeStyleLinks()}</head><body><div id="root"></div><script type="module" src="/@vite/client"></script><script type="module" src="/@fs/${path.join(root, "tests/web/runtime-harness.tsx")}"></script></body></html>`,
          );
        });
      },
    },
  ],
}) : await preview({
  ...frontend,
  build: { outDir: build },
  preview: transport,
});
process.once("SIGTERM", () => void server.close());
process.once("SIGINT", () => void server.close());
if ("listen" in server) await server.listen();
console.log(
  JSON.stringify({
    environment: "SIMULATED",
    origin: configuration.web_origin,
    backend_origin: configuration.backend_origin,
    configuration_sha256,
    ready_at: new Date().toISOString(),
  }),
);
