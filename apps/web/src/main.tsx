import { ApiClient, SenlyApplication, mountApplication } from "./mount";
import { featureScreens } from "./app/screen-registry";

const container = document.getElementById("root");
if (!container) throw new Error("缺少应用容器");
const api = new ApiClient(async () => {
  if (!window.cookieStore) throw new Error("当前浏览器不支持Cookie Store API");
  return (await window.cookieStore.get("senly_csrf"))?.value ?? "";
});
mountApplication(
  container,
  <SenlyApplication api={api} modules={featureScreens} />,
);
