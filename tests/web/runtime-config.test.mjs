import assert from "node:assert/strict";
import path from "node:path";
import test from "node:test";
import { runtimeOrigins, runtimePaths } from "./runtime-config.mjs";

test("AC-C05 Given 正式SIMULATED输出目录 When 读取Web配置 Then 使用同一目录的状态、会话及TLS文件", () => {
  const output = ".research_work/verification/S008-C08/formal-web";
  const configuration = runtimePaths({ SENLY_C05_SIMULATION_OUTPUT: output });
  assert.equal(configuration.output, path.resolve(output));
  assert.equal(
    configuration.state_path,
    path.resolve(output, "joint-state.json"),
  );
  assert.equal(
    configuration.session_path,
    path.resolve(output, "private/browser-session.json"),
  );
  assert.equal(
    configuration.certificate_path,
    path.resolve(output, "private/localhost-cert.pem"),
  );
  assert.equal(
    configuration.private_key_path,
    path.resolve(output, "private/localhost-key.pem"),
  );
  assert.equal(
    configuration.service_entry,
    path.resolve("deploy/simulation.py"),
  );
});

test("AC-C05 Given 原有调用配置 When 未选择正式输出目录 Then 保留原路径及显式TLS配置", () => {
  const configuration = runtimePaths({
    SENLY_C05_TLS_CERT: "certificate.pem",
    SENLY_C05_TLS_KEY: "private-key.pem",
  });
  assert.equal(
    configuration.session_path,
    path.resolve(
      ".research_work/verification/S008-C04/joint-private/browser-session.json",
    ),
  );
  assert.equal(configuration.certificate_path, path.resolve("certificate.pem"));
  assert.equal(configuration.private_key_path, path.resolve("private-key.pem"));
});

test("AC-C05 Given 正式SIMULATED状态 When 后端及Web端口变化 Then 消费状态登记的实际地址", () => {
  const dataset = {
    environment_mode: "SIMULATED",
    web_origin: "https://localhost:5187",
    backend_origin: "http://127.0.0.1:8777",
  };
  assert.deepEqual(runtimeOrigins(dataset, {}), {
    web_origin: dataset.web_origin,
    backend_origin: dataset.backend_origin,
  });
  assert.deepEqual(
    runtimeOrigins(dataset, {
      SENLY_C05_BACKEND_ORIGIN: dataset.backend_origin,
    }),
    { web_origin: dataset.web_origin, backend_origin: dataset.backend_origin },
  );
  assert.throws(
    () =>
      runtimeOrigins(dataset, {
        SENLY_C05_BACKEND_ORIGIN: "http://127.0.0.1:8778",
      }),
    /不一致/,
  );
});

test("AC-C05 Given 原有SIMULATED状态 When 未登记backend_origin Then 保留原地址并支持显式配置", () => {
  const dataset = {
    environment_mode: "SIMULATED",
    web_origin: "https://localhost:5178",
  };
  assert.equal(
    runtimeOrigins(dataset, {}).backend_origin,
    "http://127.0.0.1:8768",
  );
  assert.equal(
    runtimeOrigins(dataset, {
      SENLY_C05_BACKEND_ORIGIN: "http://127.0.0.1:8777",
    }).backend_origin,
    "http://127.0.0.1:8777",
  );
});

test("AC-C05 Given 无效或外部配置 When 读取SIMULATED地址和目录 Then 立即拒绝", () => {
  assert.throws(
    () => runtimePaths({ SENLY_C05_SIMULATION_OUTPUT: "" }),
    /不能为空/,
  );
  assert.throws(
    () => runtimePaths({ SENLY_C05_SIMULATION_OUTPUT: "apps/web" }),
    /专用中间结果目录/,
  );
  for (const web_origin of [
    "http://localhost:5178",
    "https://example.com",
    "https://localhost/private",
    "https://localhost?query=1",
    "https://user@localhost",
  ]) {
    assert.throws(
      () => runtimeOrigins({ environment_mode: "SIMULATED", web_origin }, {}),
      /HTTPS localhost/,
    );
  }
  for (const backend_origin of [
    "https://127.0.0.1:8768",
    "http://example.com",
    "http://127.0.0.1/control",
    "http://user@127.0.0.1",
  ]) {
    assert.throws(
      () =>
        runtimeOrigins(
          {
            environment_mode: "SIMULATED",
            web_origin: "https://localhost:5178",
            backend_origin,
          },
          {},
        ),
      /HTTP 127.0.0.1/,
    );
  }
  assert.throws(
    () =>
      runtimeOrigins(
        {
          environment_mode: "PRODUCTION",
          web_origin: "https://localhost:5178",
        },
        {},
      ),
    /SIMULATED/,
  );
});
