import { lazy, Suspense } from "react";
import type { ScreenProps } from "../../app/SenlyApplication";
import { StatusPanel } from "../../components/screen";
import { BusinessRunListPage } from "./RunListPage";

const WorkflowEditorPage = lazy(() => import("../catalog/WorkflowEditorPage"));

export default function FlowRunRecordsPage(screen: ScreenProps) {
  return screen.params.has("project") ? (
    <Suspense fallback={<StatusPanel state="loading" />}>
      <WorkflowEditorPage {...screen} />
    </Suspense>
  ) : (
    <BusinessRunListPage {...screen} />
  );
}
