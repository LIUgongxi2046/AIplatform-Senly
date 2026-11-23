import React from "react";
import assert from "node:assert/strict";
import test from "node:test";
import { DataTablePage } from "../../apps/web/src/features/data/DataTablePage";
import {
  appTableView,
  installFetch,
  props,
  recordPage,
  recordView,
  renderPage,
} from "./data-harness.tsx";

test("N16 读取数据表记录并保存结构候选", async () => {
  const calls = installFetch((call) => {
    if (
      call.method === "GET" &&
      call.path === "/api/v1/data/tables/DB-STORE-REPORT"
    ) {
      return { body: appTableView() };
    }
    if (
      call.method === "GET" &&
      call.path === "/api/v1/data/tables/DB-STORE-REPORT/records"
    ) {
      return { body: recordPage([recordView()]) };
    }
    if (
      call.method === "POST" &&
      call.path === "/api/v1/data/tables/DB-STORE-REPORT/structure-candidates"
    ) {
      return {
        status: 201,
        body: {
          candidate_id: "58000000-0000-4000-8000-000000000099",
          table_id: "DB-STORE-REPORT",
          primary_key: "report_id",
          row_policy: "record.organization = user.organization",
          field_definitions: "report_id:string",
          created_at: "2026-11-08T10:20:00Z",
          created_by: "11111111-1111-4111-8111-111111111111",
          version: "1",
        },
      };
    }
    return undefined;
  });
  await renderPage(
    <DataTablePage {...props("table=DB-STORE-REPORT")} />,
    "/N16",
  );
  const { screen, fireEvent, waitFor } = await import("@testing-library/react");
  await waitFor(() => assert.ok(screen.getByText("数据表与记录")));
  assert.ok(screen.getByDisplayValue("report_id"));
  assert.ok(screen.getByText("REP-2400"));
  fireEvent.click(screen.getByRole("button", { name: "保存结构候选" }));
  await waitFor(() =>
    assert.ok(
      calls.some(
        (call) =>
          call.method === "POST" &&
          call.path === "/api/v1/data/tables/DB-STORE-REPORT/structure-candidates",
      ),
    ),
  );
});
