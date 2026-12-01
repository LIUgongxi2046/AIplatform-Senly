import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import test from "node:test";
import React from "react";
import tokens from "../../design/ui/new/Senly_AIplatform_v10/tokens.json";
import { DesktopHomePage } from "../../apps/web/src/features/desktop/DesktopHomePage";
import {
  CrossAppWorkPage,
  ErpGuidancePage,
  JianyingGuidancePage,
  TaxGuidancePage,
  WpsGuidancePage,
} from "../../apps/web/src/features/desktop/DesktopWorkflowPages";
import {
  DESKTOP_SESSION,
  ENVIRONMENT,
  installFetch,
  ORGANIZATION,
  PRINCIPAL,
  props,
  renderPage,
  session,
} from "./desktop-harness";

const PROTO_DIR = new URL("../../design/ui/new/Senly_AIplatform_v10/", import.meta.url);
const STYLE_PROTO_DIR = new URL("../../apps/web/src/styles/prototype/", import.meta.url);

function sha256(url: URL): string {
  return createHash("sha256").update(readFileSync(url)).digest("hex");
}

const HEYSENLY_FILES = [
  "apps/web/src/features/desktop/DesktopHomePage.tsx",
  "apps/web/src/features/desktop/DesktopStage.tsx",
  "apps/web/src/features/desktop/AssistantSettingsPage.tsx",
  "apps/web/src/features/desktop/LockShiftPage.tsx",
  "apps/web/src/features/desktop/DesktopWorkflowPages.tsx",
  "apps/web/src/features/desktop/TerminalFleetPages.tsx",
  "apps/web/src/features/desktop/TerminalOperationsPages.tsx",
  "apps/web/src/features/desktop/HeySenlyRecordsPages.tsx",
  "apps/web/src/features/context/ContextSelectionPage.tsx",
  "apps/web/src/features/context/ContextPreviewPage.tsx",
  "apps/web/src/features/context/CrossWindowConfirmPage.tsx",
  "apps/web/src/features/context/VoiceTargetPage.tsx",
  "apps/web/src/features/context/HelpSupportPage.tsx",
];

test("Step 4 Group 5: HeySenly 样式表、420×720 桌面端窗口配置与 Y01–Y23 源码保真一致", () => {
  for (const name of [
    "heysenly-v3.css",
    "workspace-refinement.css",
    "business.css",
    "features.css",
  ]) {
    assert.equal(
      sha256(new URL(name, STYLE_PROTO_DIR)),
      sha256(new URL(name, PROTO_DIR)),
      `样式表 ${name} 与原型不一致`,
    );
  }

  const themeCss = readFileSync(
    new URL("../../apps/web/src/app/theme.css", import.meta.url),
    "utf8",
  );
  assert.ok(themeCss.includes(".capture-preview"), "theme.css 必须定义 .capture-preview");
  assert.ok(themeCss.includes(".span-full"), "theme.css 必须定义 .span-full");

  assert.deepEqual(tokens.layout.assistant, [420, 720]);

  const mainTs = readFileSync(
    new URL("../../apps/desktop/src/main.ts", import.meta.url),
    "utf8",
  );
  assert.ok(mainTs.includes("width: 420"), "Electron 主窗口宽度须对齐 420");
  assert.ok(mainTs.includes("height: 720"), "Electron 主窗口高度须对齐 720");
  assert.ok(mainTs.includes("useContentSize: true"), "Electron 须启用 useContentSize: true");

  const senlyApp = readFileSync(
    new URL("../../apps/web/src/app/SenlyApplication.tsx", import.meta.url),
    "utf8",
  );
  const headingMatch = senlyApp.match(/screensWithOwnHeading\s*=\s*new Set\(\[([\s\S]*?)\]\)/);
  assert.ok(headingMatch, "未找到 screensWithOwnHeading 定义");
  for (let i = 1; i <= 23; i += 1) {
    const sid = `Y${String(i).padStart(2, "0")}`;
    assert.ok(
      headingMatch[1].includes(`"${sid}"`),
      `${sid} 必须登记在 screensWithOwnHeading 以避免双重标题`,
    );
  }

  for (const rel of HEYSENLY_FILES) {
    const source = readFileSync(new URL(`../../${rel}`, import.meta.url), "utf8");
    assert.equal(source.includes("status-banner"), false, `${rel} 不得保留 status-banner`);
    assert.equal(source.includes("field-full"), false, `${rel} 不得保留未定义类名 field-full`);
    assert.equal(source.includes("button--primary"), false, `${rel} 不得包含 button--primary`);
    assert.equal(source.includes("style={{"), false, `${rel} 不得保留内联 style={{}}`);
  }
});

test("Step 4 Group 5: Y01、Y16–Y19 四个软件指导场景与 Y21 跨应用工作渲染符合原型桌面助手结构", async () => {
  const { screen, waitFor } = await import("@testing-library/react");

  const targetsPayload = {
    items: [
      {
        target_id: "10000000-0000-4000-8000-000000000016",
        target_name: "WPS 表格 · 11月门店经营汇总.xlsx",
        target_kind: "file",
        target_kind_label: "文件",
        application: "WPS 表格",
      },
      {
        target_id: "10000000-0000-4000-8000-000000000017",
        target_name: "ERP 门店补货申请",
        target_kind: "window",
        target_kind_label: "当前窗口",
        application: "ERP 系统",
      },
      {
        target_id: "10000000-0000-4000-8000-000000000018",
        target_name: "剪映门店宣教工程",
        target_kind: "window",
        target_kind_label: "当前窗口",
        application: "剪映专业版",
      },
      {
        target_id: "10000000-0000-4000-8000-000000000019",
        target_name: "电子税务局 · 增值税申报",
        target_kind: "window",
        target_kind_label: "当前窗口",
        application: "税务申报系统",
      },
    ],
    next_cursor: null,
    total: 4,
    as_of: "2026-11-26T00:00:00Z",
  };

  const policyPayload = {
    environment_id: ENVIRONMENT,
    organization_id: ORGANIZATION,
    policy_id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
    version: "1",
    updated_at: "2026-11-26T00:00:00Z",
    processing_region: "华南一区",
    provider: "企业统一模型网关",
    task_retention: "180 天",
    audit_retention: "365 天",
    personal_memory: "仅本人主动保存",
    export_permission: "授权岗位",
    effective_version: "POLICY-v1.8",
    frozen_retention: "进行中的质量处置与财务争议保留至结案后 365 天",
    export_record: "下载申请、原始范围和接收岗位分别留档",
    region_policy_version: "DATA-REGION-CN-SOUTH-v2.1",
  };

  installFetch((call) => {
    if (call.method === "GET" && call.path === "/api/v1/session") {
      return { body: session() };
    }
    if (call.method === "GET" && call.path === "/api/v1/context/targets") {
      return { body: targetsPayload };
    }
    if (call.method === "GET" && call.path === "/api/v1/desktop/session") {
      return { body: { desktop_session_id: DESKTOP_SESSION } };
    }
    if (call.method === "GET" && call.path === "/api/v1/context/data-processing-policy") {
      return { body: policyPayload };
    }
    return undefined;
  });

  // Y01 桌面助手首页与四软件入口
  const y01 = await renderPage(<DesktopHomePage {...props()} />, "/Y01");
  await waitFor(() => assert.ok(screen.getByText("你好，李晓晴")));
  assert.equal(y01.container.querySelector(".page-head h1")?.textContent, "桌面助手");
  const launcherLinks = Array.from(
    y01.container.querySelectorAll(".desktop-launchers a.desktop-launcher"),
  ).map((el) => el.getAttribute("href"));
  assert.deepEqual(launcherLinks, ["#Y16", "#Y17", "#Y18", "#Y19"]);
  assert.ok(y01.container.querySelector(".desktop-stage > .desktop-context"));
  assert.ok(y01.container.querySelector(".desktop-stage > section.assistant-panel"));
  assert.ok(y01.container.querySelector(".assistant-welcome"));
  assert.equal(y01.container.querySelectorAll(".assistant-option").length, 3);
  assert.ok(y01.container.querySelector("form#assistant-chat.composer"));
  y01.unmount();

  // Y16-Y19 四个软件工作指导与 Y21 跨应用工作
  const scenes: Array<{
    route: string;
    title: string;
    renderNode: () => React.ReactElement;
  }> = [
    {
      route: "/Y16",
      title: "WPS 工作指导",
      renderNode: () => (
        <WpsGuidancePage
          {...props()}
          context={{ ...props().context, principal_id: PRINCIPAL, screen_id: "Y16" }}
        />
      ),
    },
    {
      route: "/Y17",
      title: "ERP 工作指导",
      renderNode: () => (
        <ErpGuidancePage
          {...props()}
          context={{ ...props().context, principal_id: PRINCIPAL, screen_id: "Y17" }}
        />
      ),
    },
    {
      route: "/Y18",
      title: "剪映工作指导",
      renderNode: () => (
        <JianyingGuidancePage
          {...props()}
          context={{ ...props().context, principal_id: PRINCIPAL, screen_id: "Y18" }}
        />
      ),
    },
    {
      route: "/Y19",
      title: "税务工作指导",
      renderNode: () => (
        <TaxGuidancePage
          {...props()}
          context={{ ...props().context, principal_id: PRINCIPAL, screen_id: "Y19" }}
        />
      ),
    },
    {
      route: "/Y21",
      title: "跨应用工作",
      renderNode: () => (
        <CrossAppWorkPage
          {...props()}
          context={{ ...props().context, principal_id: PRINCIPAL, screen_id: "Y21" }}
        />
      ),
    },
  ];

  for (const scene of scenes) {
    const view = await renderPage(scene.renderNode(), scene.route);
    await waitFor(() =>
      assert.ok(view.container.querySelector("form#business-form")),
    );
    assert.equal(
      view.container.querySelector(".desktop-stage .assistant-panel h2.assistant-page-title")
        ?.textContent,
      scene.title,
    );
    assert.ok(view.container.querySelector(".form-grid.one-column"));
    assert.ok(view.container.querySelector(".form-actions button.button.primary"));
    view.unmount();
  }
});
