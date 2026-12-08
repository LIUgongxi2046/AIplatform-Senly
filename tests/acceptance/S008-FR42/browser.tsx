import React, { useEffect, useMemo, useState, type ComponentType } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter, useLocation } from "react-router";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "../../../apps/web/src/app/context";
import type { ScreenProps } from "../../../apps/web/src/app/SenlyApplication";
import { StatusPanel } from "../../../apps/web/src/components/States";
import { screens } from "../../../apps/web/src/features/plugins/screens";
import { ApiClient } from "../../../apps/web/src/lib/api";
import "../../../apps/web/src/styles/prototype/prototype.css";
import "../../../apps/web/src/app/theme.css";

const root = document.getElementById("root");
if (!root) throw new Error("页面缺少容器");
const settings = new URLSearchParams(location.search);
const organization = settings.get("org");
if (!organization) throw new Error("缺少当前组织");
const workbench = settings.get("role");
if (workbench !== "employee" && workbench !== "governance" && workbench !== "developer")
  throw new Error("无效岗位");
const reactRoot = createRoot(root);
const api = new ApiClient(() => "simulated-browser-csrf");

function HarnessRoute({ org, role }: { org: string; role: "employee" | "governance" | "developer" }) {
  const location = useLocation();
  const screen_id = location.pathname.replace(/^\//, "") || "T15";
  const params = useMemo(() => new URLSearchParams(location.search), [location.search]);
  const [Screen, setScreen] = useState<ComponentType<ScreenProps> | null>(null);

  useEffect(() => {
    let mounted = true;
    setScreen(null);
    const load = screens[screen_id];
    if (!load) throw new Error("页面未登记");
    void load().then((module) => {
      if (mounted) setScreen(() => module.default);
    });
    return () => { mounted = false; };
  }, [screen_id]);

  if (!Screen) return <StatusPanel state="loading" />;
  return <main id="content" data-screen-id={screen_id}>
    <Screen key={screen_id} api={api} params={params} workbench={role}
      context={{ screen_id, organization_id: org, environment_id: "SIMULATED-FR42",
        principal_id: role, policy_version: "1", object_id: null, object_version: null,
        session_id: null, request_epoch: 1 }} />
  </main>;
}

reactRoot.render(<QueryClientProvider client={queryClient}>
  <HashRouter><HarnessRoute org={organization} role={workbench} /></HashRouter>
</QueryClientProvider>);
