import React from "react";
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "../../../apps/web/src/app/context";
import { parseRoute } from "../../../apps/web/src/app/routes";
import ProfilesPage from "../../../apps/web/src/features/harness/ProfilesPage";
import HooksPage from "../../../apps/web/src/features/harness/HooksPage";
import SandboxPage from "../../../apps/web/src/features/harness/SandboxPage";
import TrajectoryPage from "../../../apps/web/src/features/harness/TrajectoryPage";
import EvaluationPage from "../../../apps/web/src/features/harness/EvaluationPage";
import { ApiClient } from "../../../apps/web/src/lib/api";
import "../../../apps/web/src/styles/prototype/prototype.css";
import "../../../apps/web/src/app/theme.css";

const root = document.getElementById("root");
if (!root) throw new Error("页面缺少容器");
const reactRoot = createRoot(root);
const params = new URLSearchParams(location.search);
const organization = params.get("organization");
const role = params.get("role");
if (!organization || (role !== "developer" && role !== "governance" && role !== "employee")) {
  throw new Error("缺少模拟环境的组织和岗位");
}
const api = new ApiClient(() => "simulated-fr40-browser-test");
const screens = new Map([
  ["J09", ProfilesPage], ["J10", HooksPage], ["J11", SandboxPage],
  ["J12", TrajectoryPage], ["J13", EvaluationPage],
]);

function render() {
  const { screen_id, params } = parseRoute(location.hash);
  const Screen = screens.get(screen_id);
  if (!Screen) throw new Error("页面未登记");
  reactRoot.render(<QueryClientProvider client={queryClient}>
    <main id="content" data-screen-id={screen_id}>
      <Screen key={screen_id} api={api} params={params} workbench={role}
        context={{ screen_id, organization_id: organization, environment_id: "SIMULATED-FR40",
          principal_id: role, policy_version: "1", object_id: null, object_version: null,
          session_id: null, request_epoch: 1 }} />
    </main>
  </QueryClientProvider>);
}
window.addEventListener("hashchange", render);
render();
