import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { fileURLToPath } from "node:url";
import { JSDOM } from "jsdom";

const GROUP3_FILES = [
  "apps/web/src/features/catalog/ApplicationPublishPage.tsx",
  "apps/web/src/features/assets/SkillDetailPage.tsx",
  "apps/web/src/features/assets/DependencyCheckPage.tsx",
  "apps/web/src/features/assets/AssetTransferPage.tsx",
  "apps/web/src/features/model_gateway/management-shared.tsx",
  "apps/web/src/features/model_gateway/ModelRegistrationPage.tsx",
  "apps/web/src/features/model_gateway/ModelVerificationPage.tsx",
  "apps/web/src/features/model_gateway/ModelEnablePage.tsx",
  "apps/web/src/features/model_gateway/ModelLifecyclePages.tsx",
  "apps/web/src/features/model_gateway/ModelDirectoryPage.tsx",
  "apps/web/src/features/model_gateway/UsagePages.tsx",
  "apps/web/src/features/runtime/PendingItemsPage.tsx",
  "apps/web/src/features/runtime/ObservabilityPages.tsx",
];

test("Step 4 Group 3: 开发工作台页面源码无失效样式类、内联样式与裸表", () => {
  for (const rel of GROUP3_FILES) {
    const source = readFileSync(
      new URL(`../../${rel}`, import.meta.url),
      "utf8",
    );
    assert.equal(
      source.includes("dev4-grid"),
      false,
      `${rel} 不得包含未定义类名 dev4-grid`,
    );
    assert.equal(
      source.includes("dev4-form-grid"),
      false,
      `${rel} 不得包含未定义类名 dev4-form-grid`,
    );
    assert.equal(
      source.includes("button--primary"),
      false,
      `${rel} 不得包含无效类名 button--primary`,
    );
    if (
      rel.endsWith("ApplicationPublishPage.tsx") ||
      rel.includes("/features/model_gateway/Model") ||
      rel.endsWith("management-shared.tsx")
    ) {
      assert.equal(
        source.includes("style={{"),
        false,
        `${rel} 不得保留内联 style={{}}`,
      );
    }
    if (source.includes("<table")) {
      assert.ok(
        source.includes("table-wrap") || source.includes("RecordTable"),
        `${rel} 的表格必须包裹在 .table-wrap 中`,
      );
    }
  }
});

test("Step 4 Group 3: F07、S02、L14、L17 渲染结构与原型 1:1 一致", async (t) => {
  const id = "00000000-0000-4000-8000-000000000001";
  const digest = "0".repeat(64);
  const project = {
    environment_id: id,
    organization_id: id,
    project_id: id,
    name: "SIMULATED 研发项目",
    owner_id: id,
    created_by: id,
    status: "Draft",
    review_state: "Draft",
    review_ref: null,
    evaluation_ref: null,
    release_refs: [],
    version: "1",
    revision: "1",
    definition: {
      purpose: "用于验证发布工作台 1:1 原型结构",
      scope_ref: id,
      processing_region: "cn-south-1",
      budget_scope_id: id,
      service_objective_ref: id,
      onboarding_ref: id,
      business_domain_ref: null,
      business_domain_label: "经营分析",
      development_team: "AI研发组",
      description: "用于验证发布工作台 1:1 原型结构",
    },
    created_at: "2026-11-20T00:00:00Z",
    updated_at: "2026-11-26T00:00:00Z",
  };
  const application = {
    environment_id: id,
    organization_id: id,
    application_id: id,
    project_id: id,
    name: "SIMULATED 工作流应用",
    owner_id: id,
    created_by: id,
    status: "Draft",
    review_state: "Draft",
    version: "1",
    revision: "1",
    evaluation_manifest_id: null,
    evaluation_ref: null,
    review_ref: null,
    release_pointer: null,
    definition: {
      kind: "Workflow",
      purpose: "用于验证发布工作台 1:1 原型结构",
      configuration_revision_id: id,
      input_schema_ref: id,
      output_schema_ref: id,
      dependency_versions: [{ resource_id: id, version: "1" }],
      required_permissions: [],
      budget_scope_id: id,
      processing_region: "cn-south-1",
      service_objective_ref: id,
      channel_config_refs: [],
      sdk_compatibility_ref: id,
    },
    created_at: "2026-11-20T00:00:00Z",
    updated_at: "2026-11-26T00:00:00Z",
  };
  const skillDef = {
    purpose: "验证配套文件表格容器",
    allowed_roles: ["研发工程师"],
    instruction_ref: id,
    input_schema_ref: id,
    output_schema_ref: id,
    precondition_ref: id,
    workflow_ref: id,
    human_decision_ref: id,
    tool_versions: [],
    model_versions: [],
    knowledge_manifest: null,
    context_profile_ref: id,
    required_permissions: [],
    budget_scope_id: id,
    completion_rule: id,
    exception_rule_ref: id,
    output_template_ref: id,
    supporting_files: [],
    business_evidence_refs: [],
    sample_refs: [],
  };
  const skill = {
    environment_id: id,
    organization_id: id,
    skill_id: id,
    name: "SIMULATED 技能",
    status: "Draft",
    owner_id: id,
    created_by: id,
    version: "1",
    revision: "1",
    asset_revision_id: id,
    import_ref: null,
    checksum: digest,
    manifest_ref: id,
    evaluation_ref: null,
    export_result_ref: null,
    delivery_result_ref: null,
    definition: skillDef,
    created_at: "2026-11-20T00:00:00Z",
    updated_at: "2026-11-26T00:00:00Z",
  };
  const skillPkg = {
    format_version: "1.0.0",
    kind: "SKILL",
    source_environment_id: id,
    source_organization_id: id,
    skill_id: id,
    version: "1",
    owner: id,
    name: "SIMULATED 技能",
    ...skillDef,
    evaluation_ref: null,
    checksum: digest,
    context_profile: {
      format_version: "1.0.0",
      kind: "CONTEXT_PROFILE",
      source_environment_id: id,
      source_organization_id: id,
      profile_id: id,
      version: "1",
      owner: id,
      name: "SIMULATED 上下文",
      definition: {
        purpose: "验证配套文件表格容器",
        allowed_roles: ["研发工程师"],
        access_scope_ref: id,
        resource_versions: [],
        source_use_policy_ref: id,
        freshness_policy_ref: id,
        retention_policy_id: id,
        citation_policy_ref: id,
        sensitive_policy_ref: id,
        task_state_policy_ref: id,
        memory_policy_ref: null,
        budget_scope_id: id,
        max_context_tokens: 32000,
        output_reserved_tokens: 4000,
      },
      evaluation_ref: null,
      checksum: digest,
      files: [
        {
          path: "context-profile.json",
          resource_id: id,
          resource_version: "1",
          media_type: "application/json",
          encoding: "UTF8",
          byte_length: "2",
          checksum: digest,
          license_ref: id,
          content: "{}",
        },
      ],
    },
    entrypoint: "SKILL.md",
    files: [
      {
        path: "SKILL.md",
        resource_id: id,
        resource_version: "1",
        media_type: "text/markdown",
        encoding: "UTF8",
        byte_length: "7",
        checksum: digest,
        license_ref: id,
        content: "# Skill",
      },
    ],
  };

  const server = createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://localhost");
    response.setHeader("Content-Type", "application/json");
    if (url.pathname === "/api/v1/session") {
      response.end(
        JSON.stringify({
          principal: {
            principal_id: id,
            kind: "EMPLOYEE",
            display_name: "赵诚",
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
              action: "project.read",
              purpose: "development",
            },
            {
              environment_id: id,
              organization_id: id,
              resource_id: id,
              action: "application.read",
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
        }),
      );
      return;
    }
    if (url.pathname === "/api/v1/projects") {
      response.end(
        JSON.stringify({ items: [project], next_cursor: null, as_of: "2026-11-26T00:00:00Z" }),
      );
      return;
    }
    if (url.pathname === `/api/v1/projects/${id}`) {
      response.end(JSON.stringify(project));
      return;
    }
    if (url.pathname === "/api/v1/applications") {
      response.end(
        JSON.stringify({ items: [application], next_cursor: null, as_of: "2026-11-26T00:00:00Z" }),
      );
      return;
    }
    if (url.pathname === `/api/v1/skills/${id}`) {
      response.end(JSON.stringify(skill));
      return;
    }
    if (url.pathname === `/api/v1/skills/${id}/package`) {
      response.end(JSON.stringify(skillPkg));
      return;
    }
    if (url.pathname === "/api/v1/runs") {
      response.end(
        JSON.stringify({
          items: [
            {
              schema_version: "1.0.0",
              environment_id: id,
              organization_id: id,
              run_id: id,
              manifest_id: id,
              initiator_id: id,
              execution_state: "Running",
              business_state: { authority: "SIMULATED", state: "Running", object_id: null },
              metering_state: "Pending",
              audit_state: "Recorded",
              latest_checkpoint_version: "1",
              latest_event_cursor: "1",
              created_at: "2026-11-26T00:00:00Z",
              updated_at: "2026-11-26T00:00:00Z",
              resumed_from_run_id: null,
            },
          ],
          next_cursor: null,
          as_of: "2026-11-26T00:00:00Z",
        }),
      );
      return;
    }
    if (url.pathname === `/api/v1/runs/${id}/audit`) {
      response.end(
        JSON.stringify({
          items: [
            {
              environment_id: id,
              organization_id: id,
              resource_id: id,
              version: "1",
              created_by: id,
              created_at: "2026-11-26T00:00:00Z",
              run_id: id,
              event_id: id,
              sequence: "1",
              event_type: "RunStarted",
              outcome: "Succeeded",
              integrity_state: "Complete",
              object_ref: `run/${id}`,
              object_version: "1",
              actor_id: id,
              step_id: null,
              trace_id: "0".repeat(32),
              span_id: null,
              parent_span_id: null,
              retention_policy_id: id,
              evidence_refs: [],
              correction_of: null,
              correction_reason: null,
              occurred_at: "2026-11-26T00:00:00Z",
            },
          ],
          next_cursor: null,
          as_of: "2026-11-26T00:00:00Z",
        }),
      );
      return;
    }
    if (url.pathname === "/api/v1/waits") {
      response.end(
        JSON.stringify({
          items: [],
          next_cursor: "cursor-next",
          as_of: "2026-11-26T00:00:00Z",
        }),
      );
      return;
    }
    response.end(
      JSON.stringify({
        items: [],
        next_cursor: null,
        as_of: "2026-11-26T00:00:00Z",
      }),
    );
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address !== "string");
  const origin = `http://127.0.0.1:${address.port}`;

  const dom = new JSDOM("<!doctype html><html><body></body></html>", {
    url: `${origin}/`,
    pretendToBeVisual: true,
  });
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

  const { render, cleanup, waitFor } = await import("@testing-library/react");
  const { MemoryRouter } = await import("react-router");
  const { QueryClientProvider } = await import("@tanstack/react-query");
  const { ApiClient, queryClient } = await import("../../apps/web/src/mount");
  const ApplicationPublishPage = (
    await import("../../apps/web/src/features/catalog/ApplicationPublishPage")
  ).default;
  const SkillDetailPage = (
    await import("../../apps/web/src/features/assets/SkillDetailPage")
  ).default;
  const { AuditIntegrityPage } = await import(
    "../../apps/web/src/features/runtime/ObservabilityPages"
  );
  const PendingItemsPage = (
    await import("../../apps/web/src/features/runtime/PendingItemsPage")
  ).default;

  t.after(async () => {
    cleanup();
    await queryClient.cancelQueries();
    queryClient.clear();
    globalThis.fetch = originalFetch;
    server.closeAllConnections();
    server.close();
    dom.window.close();
    hooks.deregister();
  });

  const api = new ApiClient(() => "SIMULATED-CSRF");
  const baseContext = (screenId: string) => ({
    principal_id: id,
    policy_version: "1",
    environment_id: id,
    organization_id: id,
    screen_id: screenId,
    object_id: "",
    object_version: null,
    session_id: null,
    scope_source: "SESSION" as const,
    scope_id: id,
    scope_version: "1",
    membership_id: id,
    position_id: id,
    purpose: "development",
    request_epoch: 1,
  });

  const renderWithProviders = (node: React.ReactNode) =>
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>{node}</MemoryRouter>
      </QueryClientProvider>,
    );

  // F07
  const f07 = renderWithProviders(
    <ApplicationPublishPage
      api={api}
      context={baseContext("F07")}
      params={new URLSearchParams({ project: id })}
      workbench="developer"
    />,
  );
  await waitFor(() =>
    assert.ok(f07.container.querySelector(".dev4 > .dev4-two")),
  );
  assert.ok(f07.container.querySelector("dl.dev4-facts"));
  assert.ok(f07.container.querySelector(".form-grid"));
  assert.ok(f07.container.querySelector(".form-actions button.button.primary"));
  f07.unmount();

  // S02
  const s02 = renderWithProviders(
    <SkillDetailPage
      api={api}
      context={baseContext("S02")}
      params={new URLSearchParams({ skill: id })}
      workbench="developer"
    />,
  );
  await waitFor(() =>
    assert.ok(s02.container.querySelector('.table-wrap table th[scope="col"]')),
  );
  s02.unmount();

  // L14
  const l14 = renderWithProviders(
    <AuditIntegrityPage
      api={api}
      context={baseContext("L14")}
      params={new URLSearchParams({ run: id })}
      workbench="developer"
    />,
  );
  await waitFor(() =>
    assert.ok(l14.container.querySelector("section.panel.section-space .table-wrap")),
  );
  l14.unmount();

  // L17
  const l17 = renderWithProviders(
    <PendingItemsPage
      api={api}
      context={baseContext("L17")}
      params={new URLSearchParams()}
      workbench="developer"
    />,
  );
  await waitFor(() =>
    assert.ok(l17.container.querySelector(".form-actions button.button")),
  );
  l17.unmount();
});
