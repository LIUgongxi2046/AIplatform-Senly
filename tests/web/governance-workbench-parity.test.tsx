import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
import React from "react";
import { IdentityDetailPage } from "../../apps/web/src/features/identity/IdentityDetailPage";
import { RoleAuthorizationScreen } from "../../apps/web/src/features/identity/IdentityManagementScreens";
import {
  AuthorizationRolePage,
  ServiceIdentityPage,
} from "../../apps/web/src/features/identity/AccessGovernancePages";
import { baseContext, ids, renderIdentityScreen } from "./identity-render-harness";

const GROUP4_FILES = [
  "apps/web/src/features/identity/IdentityDirectoryPage.tsx",
  "apps/web/src/features/identity/IdentityDetailPage.tsx",
  "apps/web/src/features/identity/IdentityManagementScreens.tsx",
  "apps/web/src/features/identity/AccessGovernancePages.tsx",
  "apps/web/src/features/identity/WorkspaceCollaborationPage.tsx",
  "apps/web/src/features/desktop/terminal-shared.tsx",
  "apps/web/src/features/desktop/TerminalFleetPages.tsx",
  "apps/web/src/features/desktop/TerminalOperationsPages.tsx",
  "apps/web/src/features/desktop/HeySenlyRecordsPages.tsx",
  "apps/web/src/features/opportunities/ReadinessPages.tsx",
  "apps/web/src/features/model_gateway/UsagePages.tsx",
];

test("Step 4 Group 4: 管理工作台页面源码无未定义状态横幅、裸表、缺 scope 表头与裸按钮", () => {
  const themeCss = readFileSync(
    new URL("../../apps/web/src/app/theme.css", import.meta.url),
    "utf8",
  );
  assert.ok(themeCss.includes(".field.checkbox"), "theme.css 必须定义 .field.checkbox");
  assert.ok(themeCss.includes(".code-preview"), "theme.css 必须定义 .code-preview");

  for (const rel of GROUP4_FILES) {
    const source = readFileSync(new URL(`../../${rel}`, import.meta.url), "utf8");
    const lines = source.split("\n");

    assert.equal(
      source.includes("status-banner"),
      false,
      `${rel} 不得保留未定义类名 status-banner`,
    );
    assert.equal(
      source.includes("button--primary"),
      false,
      `${rel} 不得包含无效类名 button--primary`,
    );

    for (let i = 0; i < lines.length; i += 1) {
      const line = lines[i]!;
      if (line.includes("<table")) {
        const ctx = lines.slice(Math.max(0, i - 5), i + 1).join("\n");
        assert.ok(
          ctx.includes("table-wrap"),
          `${rel}:${i + 1} 的 <table> 必须包裹在 .table-wrap 中`,
        );
      }
      if (/<th(?:\s|>)/.test(line)) {
        const ctx = lines.slice(i, Math.min(lines.length, i + 3)).join(" ");
        assert.ok(
          ctx.includes('scope="col"'),
          `${rel}:${i + 1} 的 <th> 必须包含 scope="col"`,
        );
      }
      if (line.includes("<button")) {
        const ctx = lines.slice(i, Math.min(lines.length, i + 6)).join(" ");
        assert.ok(
          ctx.includes("className"),
          `${rel}:${i + 1} 的 <button> 必须显式指定原型按钮 className`,
        );
      }
    }
  }
});

test("Step 4 Group 4: G03、G04、G05 渲染结构与原型 1:1 一致", async (t) => {
  const mapping = {
    environment_id: ids.environment,
    organization_id: ids.organization,
    resource_id: ids.principal,
    version: "3",
    created_by: ids.principal,
    created_at: "2026-11-17T00:00:00Z",
    updated_at: "2026-11-17T00:00:00Z",
    principal_id: "00000000-0000-4000-8000-000000000202",
    status: "Active",
    authentication_version: "2",
    policy_version: "5",
    tokens_valid_after: "2026-11-17T00:00:00Z",
    verification_ref: "00000000-0000-4000-8000-000000000205",
    superseded_by: null,
    definition: {
      identity_provider_id: "00000000-0000-4000-8000-000000000203",
      external_subject: "SIMULATED-subject-g03",
      employee_id: "EMP-SIM-03",
      display_name: "SIMULATED王静",
      employment_state: "Active",
      memberships: [
        {
          membership_id: ids.membership,
          organization_id: ids.organization,
          position_id: ids.position,
          legal_entity_id: null,
          store_id: null,
          cost_center_id: null,
          role_ids: [],
          valid_from: "2026-01-01T00:00:00Z",
          valid_until: null,
          source: {
            source_system_id: "00000000-0000-4000-8000-000000000204",
            external_id: "SIMULATED-g03",
            source_version: "1",
            source_record_ref: "urn:senly:simulation:g03",
          },
          decision_ref: "00000000-0000-4000-8000-000000000206",
        },
      ],
      allowed_client_ids: ["senly-web-simulation"],
      source: {
        source_system_id: "00000000-0000-4000-8000-000000000204",
        external_id: "SIMULATED-g03",
        source_version: "1",
        source_record_ref: "urn:senly:simulation:g03",
      },
    },
  };

  const pendingRole = {
    environment_id: ids.environment,
    organization_id: ids.organization,
    resource_id: ids.principal,
    version: "1",
    created_by: ids.principal,
    created_at: "2026-11-26T00:00:00Z",
    updated_at: "2026-11-26T00:00:00Z",
    definition: {
      name: "SIMULATED治理角色",
      owner_id: ids.principal,
      permission_set_ref: ids.principal,
      separation_policy_ref: ids.principal,
      grantable_scope_ref: ids.organization,
      definition_revision: "1",
      reason: "SIMULATED校验角色授权表格",
    },
    status: "Pending",
    decision_ref: null,
    policy_version: null,
  };

  const renderResult = await renderIdentityScreen(
    t,
    <>
      <IdentityDetailPage
        {...baseContext("G03")}
        params={new URLSearchParams({ employee: ids.principal })}
      />
      <AuthorizationRolePage {...baseContext("G04")} />
      <ServiceIdentityPage {...baseContext("G05")} />
      <RoleAuthorizationScreen {...baseContext("G04")} />
    </>,
    (request) => {
      if (request.path.startsWith("/api/v1/identity-mappings/")) {
        return { body: mapping };
      }
      if (request.path === "/api/v1/authorization-roles") {
        return {
          body: {
            items: [pendingRole],
            next_cursor: null,
            as_of: "2026-11-26T00:00:00Z",
          },
        };
      }
      return {
        body: {
          items: [],
          next_cursor: null,
          as_of: "2026-11-26T00:00:00Z",
        },
      };
    },
  );

  await renderResult.waitFor(() => {
    assert.ok(renderResult.screen.getByText("SIMULATED王静"));
    assert.ok(renderResult.screen.getByRole("button", { name: "批准角色" }));
  });

  assert.ok(document.querySelector("nav.section-nav"));
  assert.ok(document.querySelector(".panel .facts"));
  assert.ok(document.querySelector('.panel .table-wrap table th[scope="col"]'));
  const approveBtn = renderResult.screen.getByRole("button", { name: "批准角色" });
  assert.ok(approveBtn.classList.contains("button"));
  assert.ok(approveBtn.classList.contains("primary"));
  const disableBtn = renderResult.screen.getByRole("button", { name: "停用" });
  assert.ok(disableBtn.classList.contains("button"));
  const roleTables = document.querySelectorAll('.table-wrap table th[scope="col"]');
  assert.ok(roleTables.length >= 19);
});
