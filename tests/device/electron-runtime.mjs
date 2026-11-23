import assert from "node:assert/strict";
import { mkdirSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { app } from "electron";
import { startDesktop } from "../../apps/desktop/dist/main.js";
import { localExecutor } from "../../apps/desktop/dist/executor.js";

const profile = join(dirname(process.argv[4]), "electron-profile");
mkdirSync(profile, { recursive: true, mode: 0o700 });
app.setPath("userData", profile);
app.setPath("sessionData", profile);

async function verifyRuntime() {
  const [socketPath, rendererFile, payloadFile] = process.argv.slice(2);
  const payload = JSON.parse(await readFile(payloadFile, "utf8"));
  const window = await startDesktop(
    rendererFile,
    localExecutor(socketPath),
    false,
  );
  assert.equal(window.isVisible(), false);
  const preferences = window.webContents.getLastWebPreferences();
  assert.equal(preferences.contextIsolation, true);
  assert.equal(preferences.sandbox, true);
  assert.equal(preferences.nodeIntegration, false);
  const isolation = await window.webContents.executeJavaScript(`({
  methods: Object.keys(window.senly).sort(),
  requireType: typeof require,
  processType: typeof process
})`);
  assert.equal(isolation.requireType, "undefined");
  assert.equal(isolation.processType, "undefined");
  assert.deepEqual(isolation.methods, [
    "getSessionStatus",
    "requestCapture",
    "requestDictation",
    "stopCapture",
    "stopInput",
    "stopSpeech",
    "subscribeDeviceEvents",
  ]);
  const response = await window.webContents.executeJavaScript(
    `window.senly.getSessionStatus(${JSON.stringify(payload)})`,
  );
  assert.equal(response.message_id, payload.message_id);
  assert.equal(response.device_session_id, payload.device_session_id);
  assert.ok(response.result_ref);
  console.log(
    JSON.stringify({
      environment_mode: "SIMULATED",
      electron_version: process.versions.electron,
      renderer_isolated: true,
      visible: window.isVisible(),
      current_session_received: true,
    }),
  );
  app.quit();
}

void app.whenReady().then(verifyRuntime);
