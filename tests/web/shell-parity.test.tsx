import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { createHash } from "node:crypto";
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { basename } from "node:path";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";
import Papa from "papaparse";
import type { SessionView } from "@senly/contracts/core";
import tokens from "../../design/ui/new/Senly_AIplatform_v10/tokens.json";

const WORKSPACE_ROOT = new URL("../../", import.meta.url);
const PROTO_DIR = new URL(
  "../../design/ui/new/Senly_AIplatform_v10/",
  import.meta.url,
);
const STYLE_PROTO_DIR = new URL(
  "../../apps/web/src/styles/prototype/",
  import.meta.url,
);
const PUBLIC_PROTO_DIR = new URL(
  "../../apps/web/public/prototype/",
  import.meta.url,
);

function sha256(url: URL): string {
  return createHash("sha256").update(readFileSync(url)).digest("hex");
}

function parseRootVariables(css: string): Record<string, string> {
  const match = css.match(/:root\s*\{([\s\S]*?)\}/);
  assert.ok(match, "theme.css 缺少 :root 定义");
  const result: Record<string, string> = {};
  for (const decl of match[1].split(";")) {
    const trimmed = decl.trim();
    if (!trimmed) continue;
    const colon = trimmed.indexOf(":");
    if (colon < 0) continue;
    result[trimmed.slice(0, colon).trim()] = trimmed.slice(colon + 1).trim();
  }
  return result;
}

test("Step 4 Group 1: 设计 Token 与原型 CSS 样式表保持 1:1 一致", async () => {
  const themeCss = readFileSync(
    new URL("../../apps/web/src/app/theme.css", import.meta.url),
    "utf8",
  );
  const rootVars = parseRootVariables(themeCss);
  assert.equal(themeCss.includes("container-type: inline-size"), false);
  assert.equal(themeCss.includes("@container"), false);

  const { semanticTokens } = await import("../../apps/web/src/app/tokens");
  const expected: Record<string, string> = {
    "--font-sans": `${tokens.typography.family}, sans-serif`,
    "--color-brand-primary": tokens.color.brand.primary,
    "--color-action-primary": tokens.color.action.primary,
    "--color-action-hover": tokens.color.action.hover,
    "--color-action-pressed": tokens.color.action.pressed,
    "--color-feedback-success": tokens.color.feedback.success,
    "--color-feedback-warning": tokens.color.feedback.warning,
    "--color-feedback-error": tokens.color.feedback.error,
    "--color-feedback-info": tokens.color.feedback.info,
    "--color-surface-base": tokens.color.surface.base,
    "--color-surface-raised": tokens.color.surface.raised,
    "--color-surface-overlay": tokens.color.surface.overlay,
    "--color-surface-sidebar": tokens.color.surface.sidebar,
    "--color-surface-hover": tokens.color.surface.hover,
    "--color-surface-selected": tokens.color.surface.selected,
    "--color-text-primary": tokens.color.text.primary,
    "--color-text-secondary": tokens.color.text.secondary,
    "--color-text-muted": tokens.color.text.muted,
    "--color-text-disabled": tokens.color.text.disabled,
    "--color-text-inverse": tokens.color.text.inverse,
    "--color-border": tokens.color.border.default,
    "--color-border-control": tokens.color.border.control,
    "--color-border-focus": tokens.color.border.focus,
    "--space-1": `${tokens.space["1"]}px`,
    "--space-2": `${tokens.space["2"]}px`,
    "--space-3": `${tokens.space["3"]}px`,
    "--space-4": `${tokens.space["4"]}px`,
    "--space-5": `${tokens.space["5"]}px`,
    "--space-6": `${tokens.space["6"]}px`,
    "--space-7": `${tokens.space["7"]}px`,
    "--space-8": `${tokens.space["8"]}px`,
    "--space-9": `${tokens.space["9"]}px`,
    "--space-10": `${tokens.space["10"]}px`,
    "--space-11": `${tokens.space["11"]}px`,
    "--space-12": `${tokens.space["12"]}px`,
    "--radius-sm": `${tokens.radius.sm}px`,
    "--radius-md": `${tokens.radius.md}px`,
    "--radius-lg": `${tokens.radius.lg}px`,
    "--radius-pill": `${tokens.radius.pill}px`,
    "--shadow-sm": tokens.shadow.sm,
    "--shadow-md": tokens.shadow.md,
    "--shadow-overlay": tokens.shadow.overlay,
    "--motion-fast": `${tokens.motion.fast}ms`,
    "--motion-normal": `${tokens.motion.normal}ms`,
    "--motion-slow": `${tokens.motion.slow}ms`,
    "--sidebar-width": `${tokens.layout.sidebar}px`,
    "--sidebar-collapsed-width": `${tokens.layout.sidebarCollapsed}px`,
    "--topbar-height": `${tokens.layout.topbar}px`,
    "--page-padding": `${tokens.layout.pagePadding}px`,
    "--max-content-width": `${tokens.layout.maxContent}px`,
    "--mobile-padding": `${tokens.layout.mobilePadding}px`,
    "--viewport-desktop-width": `${tokens.layout.viewport[0]}px`,
    "--viewport-desktop-height": `${tokens.layout.viewport[1]}px`,
    "--viewport-assistant-width": `${tokens.layout.assistant[0]}px`,
    "--viewport-assistant-height": `${tokens.layout.assistant[1]}px`,
    "--breakpoint-compact": `${tokens.breakpoint.compact}px`,
    "--breakpoint-medium": `${tokens.breakpoint.medium}px`,
    "--breakpoint-wide": `${tokens.breakpoint.wide}px`,
  };
  for (const [key, value] of Object.entries(expected)) {
    assert.equal(semanticTokens[key as `--${string}`], value, `tokens.ts ${key}`);
    assert.equal(rootVars[key], value, `theme.css ${key}`);
  }

  const protoIndex = readFileSync(new URL("index.html", PROTO_DIR), "utf8");
  const expectedSheets = [...protoIndex.matchAll(/href="([^"]+\.css)"/g)]
    .map((m) => m[1])
    .filter((href) => href !== "assets/vendor/editors.css");
  assert.equal(expectedSheets.length, 22);

  const webIndex = readFileSync(
    new URL("../../apps/web/index.html", import.meta.url),
    "utf8",
  );
  const webSheets = [...webIndex.matchAll(/href="\/prototype\/([^"]+\.css)"/g)]
    .map((m) => m[1])
    .filter((href) => href !== "assets/vendor/editors.css");
  assert.deepEqual(webSheets, []);

  const protoCss = readFileSync(
    new URL("prototype.css", STYLE_PROTO_DIR),
    "utf8",
  );
  const importedSheets = [
    ...protoCss.matchAll(/@import\s+"([^"]+\.css)";/g),
  ].map((m) => m[1]);
  assert.deepEqual(importedSheets.map((path) => basename(path)), expectedSheets);

  for (const path of importedSheets) {
    const name = basename(path);
    const srcHash = sha256(new URL(name, PROTO_DIR));
    const deployed = new URL(path, STYLE_PROTO_DIR);
    assert.equal(
      sha256(deployed),
      srcHash,
      `apps/web/src/styles/prototype/${name} 与原型不一致`,
    );
    if (name === "governance-upgrade-v11.css") {
      assert.equal(deployed.href, new URL(name, PROTO_DIR).href);
      continue;
    }
    assert.equal(
      sha256(new URL(name, PUBLIC_PROTO_DIR)),
      srcHash,
      `apps/web/public/prototype/${name} 与原型不一致`,
    );
  }

  const businessCss = readFileSync(
    new URL("business.css", STYLE_PROTO_DIR),
    "utf8",
  );
  const shellV9Css = readFileSync(
    new URL("workspace-shell-v9.css", STYLE_PROTO_DIR),
    "utf8",
  );
  const layoutV9Css = readFileSync(
    new URL("layout-v9.css", STYLE_PROTO_DIR),
    "utf8",
  );
  assert.ok(businessCss.includes("@media(max-width:1280px)"));
  assert.ok(shellV9Css.includes("@media(max-width:1100px)"));
  assert.ok(businessCss.includes("@media(max-width:960px)"));
  assert.ok(layoutV9Css.includes("@media(max-width:760px)"));
  assert.ok(businessCss.includes("@media(max-width:600px)"));
});

test("Step 4 Group 1: 公共外壳 DOM、Dialog、断点类切换与标题去重清单一览一致", async (t) => {
  const id = "00000000-0000-4000-8000-000000000001";
  const session: SessionView = {
    principal: {
      principal_id: id,
      kind: "EMPLOYEE",
      display_name: "李晓晴",
      status: "ACTIVE",
    },
    memberships: [
      {
        organization_id: id,
        membership_id: id,
        position_id: id,
        role_ids: [],
        valid_from: "2026-01-01T00:00:00Z",
        valid_until: null,
      },
    ],
    capabilities: [
      {
        environment_id: id,
        organization_id: id,
        resource_id: id,
        action: "read",
        purpose: "development",
      },
    ],
    policy_version: "1",
    current_scope: {
      scope_id: id,
      scope_version: "1",
      organization_id: id,
      environment_id: id,
      membership_id: id,
      position_id: id,
      purpose: "development",
      policy_version: "1",
      selected_at: "2026-11-17T00:00:00Z",
      expires_at: "2099-01-01T00:00:00Z",
    },
  };

  const server = createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://localhost");
    if (url.pathname === "/api/v1/notifications/stream") {
      response.setHeader("Content-Type", "text/event-stream");
      response.flushHeaders();
      return;
    }
    response.setHeader("Content-Type", "application/json");
    if (url.pathname === "/api/v1/session") {
      response.end(JSON.stringify(session));
      return;
    }
    response.end(
      JSON.stringify({
        items: [],
        next_cursor: null,
        as_of: "2026-11-17T00:00:00Z",
      }),
    );
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const origin = `http://127.0.0.1:${address.port}`;

  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: `${origin}/#H01`,
    pretendToBeVisual: true,
  });
  Object.defineProperty(dom.window, "innerWidth", {
    configurable: true,
    writable: true,
    value: 1440,
  });
  const dialogProto = dom.window.HTMLDialogElement.prototype;
  if (typeof dialogProto.showModal !== "function") {
    dialogProto.showModal = function showModal() {
      this.setAttribute("open", "");
    };
  }
  if (typeof dialogProto.close !== "function") {
    dialogProto.close = function close() {
      this.removeAttribute("open");
    };
  }

  const rect = {
    x: 0,
    y: 0,
    width: 10,
    height: 10,
    top: 0,
    left: 0,
    right: 10,
    bottom: 10,
    toJSON: () => ({}),
  };
  dom.window.HTMLElement.prototype.getClientRects =
    function getClientRects() {
      return [rect] as unknown as DOMRectList;
    };

  Object.assign(globalThis, {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    HTMLDialogElement: dom.window.HTMLDialogElement,
    Element: dom.window.Element,
    Node: dom.window.Node,
    MutationObserver: dom.window.MutationObserver,
    requestAnimationFrame: dom.window.requestAnimationFrame.bind(dom.window),
    cancelAnimationFrame: dom.window.cancelAnimationFrame.bind(dom.window),
    getComputedStyle: dom.window.getComputedStyle.bind(dom.window),
    IS_REACT_ACT_ENVIRONMENT: true,
  });
  const originalFetch = globalThis.fetch;
  globalThis.fetch = (input, init) =>
    originalFetch(new URL(String(input), origin), init);

  const hooks = registerHooks({
    load(url, context, nextLoad) {
      if (url.endsWith(".csv?raw")) {
        return {
          format: "module",
          shortCircuit: true,
          source: `export default ${JSON.stringify(readFileSync(fileURLToPath(new URL(url)), "utf8"))}`,
        };
      }
      if (url.endsWith(".css")) {
        return { format: "module", shortCircuit: true, source: "export {};" };
      }
      return nextLoad(url, context);
    },
  });

  const { render, screen, cleanup, act, fireEvent, waitFor } = await import(
    "@testing-library/react"
  );
  const { SenlyApplication, ApiClient, queryClient } = await import(
    "../../apps/web/src/mount"
  );
  const { screensWithOwnHeading, screensWithOwnSecondaryNav } = await import(
    "../../apps/web/src/app/SenlyApplication"
  );

  t.after(async () => {
    const queries = queryClient.getQueryCache().getAll();
    cleanup();
    await queryClient.cancelQueries();
    for (const query of queries) query.destroy();
    queryClient.clear();
    globalThis.fetch = originalFetch;
    server.closeAllConnections();
    server.close();
    dom.window.close();
    hooks.deregister();
  });

  // 核对 288 页去重集合只包含正式登记页且无缺漏
  const csv = Papa.parse<{ screen_id: string }>(
    readFileSync(
      new URL("design/prd-prototype-map.csv", WORKSPACE_ROOT),
      "utf8",
    ),
    { header: true, skipEmptyLines: true },
  );
  assert.deepEqual(csv.errors, []);
  const registered = new Set(csv.data.map((row) => row.screen_id));
  assert.equal(registered.size, 288);
  assert.equal(screensWithOwnHeading.size, 225);
  assert.equal(screensWithOwnSecondaryNav.size, 112);
  for (const idItem of screensWithOwnHeading) assert.ok(registered.has(idItem));
  for (const idItem of screensWithOwnSecondaryNav)
    assert.ok(registered.has(idItem));

  const view = render(
    React.createElement(SenlyApplication, {
      api: new ApiClient(() => "SIMULATED-CSRF"),
      modules: {
        H01: async () => ({
          default: () =>
            React.createElement(
              "section",
              { className: "home-hero" },
              React.createElement("h1", null, "业务工作台"),
            ),
        }),
      },
    }),
  );

  await screen.findByRole("heading", { name: "业务工作台", level: 1 });
  const brandImg = view.container.querySelector<HTMLImageElement>(
    ".brand-head img.brand-character",
  );
  assert.equal(brandImg?.getAttribute("src"), "/prototype/assets/master/ip-head.png");

  const main = view.container.querySelector("main#content");
  assert.equal(main?.getAttribute("data-page"), "H01");
  assert.equal(main?.getAttribute("data-workspace-shell-v9"), "employee");
  assert.equal(main?.getAttribute("data-workspace-section-v9"), "H01");
  assert.ok(document.title.startsWith("Senly · "));
  const toastNode = view.container.querySelector("#toast");
  assert.equal(toastNode?.getAttribute("role"), "status");
  assert.equal(toastNode?.getAttribute("aria-live"), "polite");

  // 1440px 桌面视口点击 #menu 仅切换 body.compact，不进入 mobile-open
  const menuButton = document.getElementById("menu");
  assert.ok(menuButton);
  fireEvent.click(menuButton);
  assert.equal(document.body.classList.contains("compact"), true);
  assert.equal(document.body.classList.contains("mobile-open"), false);
  fireEvent.click(menuButton);
  assert.equal(document.body.classList.contains("compact"), false);

  // <=960px 移动视口点击 #menu 仅切换 body.mobile-open
  dom.window.innerWidth = 600;
  fireEvent.click(menuButton);
  assert.equal(document.body.classList.contains("mobile-open"), true);
  assert.equal(document.body.classList.contains("compact"), false);

  // 搜索弹窗采用 #dialog-content > .dialog-head > icon-button 关闭结构
  const searchOpen = document.getElementById("search-open");
  assert.ok(searchOpen);
  fireEvent.click(searchOpen);
  const dialog = document.querySelector("dialog");
  assert.ok(dialog?.querySelector("#dialog-content > .dialog-head > h2"));
  const closeBtn = dialog?.querySelector(
    '#dialog-content > .dialog-head > button.icon-button[data-action="close"]',
  );
  assert.equal(closeBtn?.getAttribute("aria-label"), "关闭窗口");
  assert.equal(
    closeBtn?.querySelector("img")?.getAttribute("src"),
    "/prototype/assets/icons/x.svg",
  );
  fireEvent.click(closeBtn!);

  // 跳转 L01 应添加 body.auth-page 且路由切换清除 mobile-open
  await act(async () => {
    window.location.hash = "/L01";
  });
  await waitFor(() =>
    assert.equal(document.body.classList.contains("auth-page"), true),
  );
  assert.equal(document.body.classList.contains("mobile-open"), false);

  await act(async () => {
    window.location.hash = "/H01";
  });
  await waitFor(() =>
    assert.equal(document.body.classList.contains("auth-page"), false),
  );
});
