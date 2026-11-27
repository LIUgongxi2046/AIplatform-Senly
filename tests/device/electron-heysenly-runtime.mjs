import assert from "node:assert/strict";
import { createServer } from "node:http";
import { mkdirSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { app } from "electron";
import { localExecutor } from "../../apps/desktop/dist/executor.js";
import { startHeySenlyDesktop } from "../../apps/desktop/dist/main.js";

const [socketPath, payloadFile] = process.argv.slice(2);
const profile = join(dirname(payloadFile), "electron-heysenly-profile");
mkdirSync(profile, { recursive: true, mode: 0o700 });
app.setPath("userData", profile);
app.setPath("sessionData", profile);

async function run() {
  const payload = JSON.parse(await readFile(payloadFile, "utf8"));
  const server = createServer((req, res) => {
    if (req.url === "/__simulation/authorize") {
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
      res.end("<!doctype html><html><body><h1 id='login'>SIMULATED</h1></body></html>");
      return;
    }
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8" });
    res.end("<!doctype html><html><body><h1 id='app'>HeySenly Shell</h1></body></html>");
  });
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const address = server.address();
  assert.ok(address && typeof address === "object");
  const platformOrigin = `http://127.0.0.1:${address.port}`;

  try {
    const window = await startHeySenlyDesktop({
      platformOrigin,
      startHash: "#/L01",
      executor: localExecutor(socketPath),
      deviceSessionId: payload.device_session_id,
      enableNativeCapture: false,
      registerShortcuts: false,
      showWindow: false,
    });
    assert.equal(window.isVisible(), false);
    const prefs = window.webContents.getLastWebPreferences();
    assert.equal(prefs.nodeIntegration, false);
    assert.equal(prefs.contextIsolation, true);
    assert.equal(prefs.sandbox, true);
    assert.equal(prefs.webSecurity, true);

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

    const statusResp = await window.webContents.executeJavaScript(
      `window.senly.getSessionStatus(${JSON.stringify(payload.statusPayload)})`,
    );
    assert.equal(statusResp.status, "Succeeded");
    assert.equal(statusResp.message_id, payload.statusPayload.message_id);

    const stopResp = await window.webContents.executeJavaScript(
      `window.senly.stopInput(${JSON.stringify(payload.stopPayload)})`,
    );
    assert.equal(stopResp.status, "Succeeded");
    assert.equal(stopResp.message_id, payload.stopPayload.message_id);

    // Same-origin navigation (FR14 /__simulation/authorize) must succeed
    await window.loadURL(`${platformOrigin}/__simulation/authorize`);
    const loginHeading = await window.webContents.executeJavaScript(
      "document.getElementById('login')?.textContent",
    );
    assert.equal(loginHeading, "SIMULATED");

    // External renderer navigation must be blocked by will-navigate guard
    await window.webContents.executeJavaScript(
      "window.location.href = 'https://example.invalid/'",
    );
    await new Promise((resolve) => setTimeout(resolve, 250));
    const finalOrigin = new URL(window.webContents.getURL()).origin;
    assert.equal(finalOrigin, platformOrigin);

    console.log(
      JSON.stringify({
        electron_version: process.versions.electron,
        platform_origin: platformOrigin,
        security_isolated: true,
        status_succeeded: statusResp.status === "Succeeded",
        stop_succeeded: stopResp.status === "Succeeded",
        same_origin_nav_ok: true,
        external_nav_blocked: finalOrigin === platformOrigin,
      }),
    );
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  } finally {
    server.close();
    app.quit();
  }
}

void app.whenReady().then(run).catch((error) => {
  console.error(error);
  process.exitCode = 1;
  app.quit();
});
