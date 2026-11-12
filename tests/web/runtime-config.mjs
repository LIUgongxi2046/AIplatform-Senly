import path from "node:path";
import { createHash } from "node:crypto";
import { readFile } from "node:fs/promises";

export function runtimePaths(environment = process.env) {
  const formal = environment.SENLY_C05_SIMULATION_OUTPUT !== undefined;
  if (formal && !environment.SENLY_C05_SIMULATION_OUTPUT.trim())
    throw new Error("SIMULATED输出目录不能为空");
  const output = path.resolve(
    formal
      ? environment.SENLY_C05_SIMULATION_OUTPUT
      : ".research_work/verification/S008-C04",
  );
  const relative = path.relative(path.resolve(".research_work"), output);
  if (relative.startsWith("..") || path.isAbsolute(relative))
    throw new Error("SIMULATED输出目录必须位于项目专用中间结果目录");
  const privateDirectory = path.join(
    output,
    formal ? "private" : "joint-private",
  );
  return {
    output,
    state_path: path.join(output, "joint-state.json"),
    session_path: path.join(privateDirectory, "browser-session.json"),
    certificate_path: path.resolve(
      environment.SENLY_C05_TLS_CERT ??
        path.join(privateDirectory, "localhost-cert.pem"),
    ),
    private_key_path: path.resolve(
      environment.SENLY_C05_TLS_KEY ??
        path.join(privateDirectory, "localhost-key.pem"),
    ),
    service_entry: formal
      ? path.resolve("deploy/simulation.py")
      : path.join(output, "run_joint_service.py"),
  };
}

export function runtimeOrigins(dataset, environment = process.env) {
  if (dataset.environment_mode !== "SIMULATED")
    throw new Error("联调数据必须明确标识SIMULATED");
  const web = new URL(dataset.web_origin);
  if (
    web.protocol !== "https:" ||
    web.hostname !== "localhost" ||
    web.href !== web.origin + "/"
  )
    throw new Error("SIMULATED浏览器入口需要HTTPS localhost来源");
  const backend = new URL(
    environment.SENLY_C05_BACKEND_ORIGIN ??
      dataset.backend_origin ??
      "http://127.0.0.1:8768",
  );
  if (
    backend.protocol !== "http:" ||
    backend.hostname !== "127.0.0.1" ||
    backend.href !== backend.origin + "/"
  )
    throw new Error("SIMULATED后端需要HTTP 127.0.0.1来源");
  if (
    dataset.backend_origin !== undefined &&
    backend.origin !== new URL(dataset.backend_origin).origin
  )
    throw new Error("后端地址与SIMULATED数据来源不一致");
  return { web_origin: web.origin, backend_origin: backend.origin };
}

export async function loadRuntimeConfig(environment = process.env) {
  const paths = runtimePaths(environment);
  const dataset = JSON.parse(await readFile(paths.state_path, "utf8"));
  const configuration = { ...paths, ...runtimeOrigins(dataset, environment) };
  const configuration_sha256 = createHash("sha256")
    .update(JSON.stringify(configuration))
    .digest("hex");
  return { configuration, configuration_sha256, dataset };
}
