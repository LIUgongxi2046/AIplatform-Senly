import { useMemo } from "react";
import { SenlyApplication } from "../../apps/web/src/app/SenlyApplication";
import type { ScreenProps } from "../../apps/web/src/app/SenlyApplication";
import { ApiClient } from "../../apps/web/src/lib/api";
import { RunStreamContainer } from "../../apps/web/src/components/RunStreamContainer";
import { createResourceReader } from "../../apps/web/src/lib/resource-reader";
import { mountApplication } from "../../apps/web/src/mount";

function RunScreen({ context, api }: ScreenProps) {
  const run_id = context.object_id;
  if (!run_id) throw new Error("缺少SIMULATED联调任务编号");
  const read = useMemo(
    () => createResourceReader(api, context, run_id, {}),
    [api, context, run_id],
  );
  return (
    <>
      <p>SIMULATED仓库FR12同源联调</p>
      <RunStreamContainer
        api={api}
        context={context}
        run_id={run_id}
        read={read}
      />
    </>
  );
}

const container = document.getElementById("root");
if (!container) throw new Error("缺少SIMULATED联调容器");
const api = new ApiClient(async () => {
  if (!window.cookieStore) throw new Error("当前浏览器不支持Cookie Store API");
  return (await window.cookieStore.get("senly_csrf"))?.value ?? "";
});
const modules = { R02: async () => ({ default: RunScreen }) };
mountApplication(container, <SenlyApplication api={api} modules={modules} />);
