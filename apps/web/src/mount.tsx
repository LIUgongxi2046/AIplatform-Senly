import type { ReactNode } from "react";
import { createRoot } from "react-dom/client";
export { SenlyApplication, contextStore } from "./app/SenlyApplication";
export type { ScreenModules, ScreenProps } from "./app/SenlyApplication";
export { ApiClient } from "./lib/api";
export { queryClient } from "./app/context";
export { RunStream } from "./lib/run-stream";
export { createResourceReader } from "./lib/resource-reader";
export { VersionedForm } from "./components/VersionedForm";
export { Composer } from "./components/Composer";
export { RunStreamContainer } from "./components/RunStreamContainer";
export { MarkdownView } from "./components/MarkdownView";
export { FourStatePanel, StatusPanel, ErrorPanel } from "./components/States";

export function mountApplication(
  container: HTMLElement,
  application: ReactNode,
) {
  const root = createRoot(container);
  root.render(application);
  return () => {
    root.unmount();
  };
}
