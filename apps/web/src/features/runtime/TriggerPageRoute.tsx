import type { ScreenProps } from "../../app/SenlyApplication";
import WorkflowEditorPage from "../catalog/WorkflowEditorPage";
import TriggersPage from "./TriggersPage";

export default function TriggerPageRoute(screen: ScreenProps) {
  return screen.params.has("project") ? (
    <WorkflowEditorPage {...screen} />
  ) : (
    <TriggersPage {...screen} />
  );
}
