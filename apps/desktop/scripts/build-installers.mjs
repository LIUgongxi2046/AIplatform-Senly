import { createHash } from "node:crypto";
import { execFileSync } from "node:child_process";
import {
  chmodSync,
  cpSync,
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  renameSync,
  rmSync,
  statSync,
  writeFileSync,
} from "node:fs";
import os from "node:os";
import path from "node:path";
import process from "node:process";
import { fileURLToPath } from "node:url";

const ELECTRON_VERSION = "45.2.3";
const __dirname = path.dirname(fileURLToPath(import.meta.url));
const desktopDir = path.resolve(__dirname, "..");
const rootDir = path.resolve(desktopDir, "../..");
const distDir = path.join(desktopDir, "dist");
const outDir = path.join(rootDir, ".research_work", "releases", "heysenly");

if (!existsSync(path.join(distDir, "cli.js"))) {
  throw new Error(`Desktop dist missing at ${distDir}. Run npm --prefix apps/desktop run build first.`);
}

const pkg = JSON.parse(readFileSync(path.join(desktopDir, "package.json"), "utf8"));
const clientVersion = String(pkg.version || "0.1.0");
const generatedAt = new Date().toISOString();

const targets = [
  {
    platform: "Windows",
    architecture: "x64",
    display_name: "HeySenly Windows (x64)",
    file_name: `HeySenly-${clientVersion}-win-x64.zip`,
    electron_asset: `electron-v${ELECTRON_VERSION}-win32-x64.zip`,
    executable: "HeySenly.exe",
    resources_app: "resources/app/dist/cli.js",
    notes: "解压后运行 install-win.ps1，或直接双击 HeySenly.exe 启动受控桌面客户端。",
  },
  {
    platform: "macOS-arm64",
    architecture: "arm64",
    display_name: "HeySenly macOS Apple Silicon (M系列 arm64)",
    file_name: `HeySenly-${clientVersion}-macos-arm64.zip`,
    electron_asset: `electron-v${ELECTRON_VERSION}-darwin-arm64.zip`,
    executable: "HeySenly.app/Contents/MacOS/HeySenly",
    resources_app: "HeySenly.app/Contents/Resources/app/dist/cli.js",
    ls_arch: "arm64",
    notes: "适用于 Apple Silicon (M1/M2/M3/M4) Mac，解压后执行 install-macos.sh 或直接打开 HeySenly.app。",
  },
  {
    platform: "macOS-x64",
    architecture: "x64",
    display_name: "HeySenly macOS Intel (x64)",
    file_name: `HeySenly-${clientVersion}-macos-x64.zip`,
    electron_asset: `electron-v${ELECTRON_VERSION}-darwin-x64.zip`,
    executable: "HeySenly.app/Contents/MacOS/HeySenly",
    resources_app: "HeySenly.app/Contents/Resources/app/dist/cli.js",
    ls_arch: "x86_64",
    notes: "适用于 Intel x86_64 Mac，解压后执行 install-macos.sh 或直接打开 HeySenly.app。",
  },
];

function findZipInCacheDir(cacheDir, assetName) {
  if (!cacheDir || !existsSync(cacheDir)) {
    return null;
  }
  const direct = path.join(cacheDir, assetName);
  if (existsSync(direct) && statSync(direct).size > 10_000_000) {
    return direct;
  }
  try {
    for (const entry of readdirSync(cacheDir, { withFileTypes: true })) {
      if (!entry.isDirectory()) continue;
      const nested = path.join(cacheDir, entry.name, assetName);
      if (existsSync(nested) && statSync(nested).size > 10_000_000) {
        return nested;
      }
    }
  } catch {
    return null;
  }
  return null;
}

function collectAncestorElectronCaches(startDir) {
  const dirs = [];
  let cursor = path.resolve(startDir);
  while (true) {
    dirs.push(path.join(cursor, ".research_work", "electron-cache"));
    const parent = path.dirname(cursor);
    if (parent === cursor) break;
    cursor = parent;
  }
  return dirs;
}

function resolveElectronZip(assetName) {
  const candidates = [
    process.env["SENLY_ELECTRON_CACHE_DIR"],
    ...collectAncestorElectronCaches(desktopDir),
    ...collectAncestorElectronCaches(process.cwd()),
    path.join(os.homedir(), "Library", "Caches", "electron"),
    path.join(process.env["XDG_CACHE_HOME"] || path.join(os.homedir(), ".cache"), "electron"),
    process.env["LOCALAPPDATA"]
      ? path.join(process.env["LOCALAPPDATA"], "electron", "Cache")
      : null,
  ];
  for (const dir of candidates) {
    const found = findZipInCacheDir(dir, assetName);
    if (found) return found;
  }
  const localCacheDir = path.join(rootDir, ".research_work", "electron-cache");
  mkdirSync(localCacheDir, { recursive: true });
  const targetZip = path.join(localCacheDir, assetName);
  const downloadUrl = `https://github.com/electron/electron/releases/download/v${ELECTRON_VERSION}/${assetName}`;
  execFileSync("curl", ["-fsSL", "-L", "-o", targetZip, downloadUrl], { stdio: "inherit" });
  return targetZip;
}

function extractArchive(zipPath, destDir) {
  if (process.platform === "darwin" && existsSync("/usr/bin/ditto")) {
    execFileSync("/usr/bin/ditto", ["-x", "-k", zipPath, destDir]);
    return;
  }
  execFileSync("unzip", ["-q", zipPath, "-d", destDir]);
}

function stageAppPayload(targetAppDir, appPackageJson) {
  mkdirSync(targetAppDir, { recursive: true });
  cpSync(distDir, path.join(targetAppDir, "dist"), { recursive: true });
  writeFileSync(path.join(targetAppDir, "package.json"), appPackageJson, "utf8");
}

function setPlistValue(plistPath, key, type, value) {
  const plistBuddy = "/usr/libexec/PlistBuddy";
  if (existsSync(plistBuddy)) {
    try {
      execFileSync(plistBuddy, ["-c", `Set :${key} ${value}`, plistPath]);
    } catch {
      execFileSync(plistBuddy, ["-c", `Add :${key} ${type} ${value}`, plistPath]);
    }
    return;
  }
  let xml = readFileSync(plistPath, "utf8");
  const pattern = new RegExp(`(<key>${key}</key>\\s*<string>)[^<]*(</string>)`);
  if (pattern.test(xml)) {
    xml = xml.replace(pattern, `$1${value}$2`);
  } else {
    xml = xml.replace("</dict>", `  <key>${key}</key>\n  <string>${value}</string>\n</dict>`);
  }
  writeFileSync(plistPath, xml, "utf8");
}

function setPlistArchPriority(plistPath, archValue) {
  const plistBuddy = "/usr/libexec/PlistBuddy";
  if (existsSync(plistBuddy)) {
    try {
      execFileSync(plistBuddy, ["-c", "Delete :LSArchitecturePriority", plistPath], {
        stdio: "ignore",
      });
    } catch {
      // ignore missing key
    }
    execFileSync(plistBuddy, ["-c", "Add :LSArchitecturePriority array", plistPath]);
    execFileSync(plistBuddy, ["-c", `Add :LSArchitecturePriority:0 string ${archValue}`, plistPath]);
    return;
  }
  let xml = readFileSync(plistPath, "utf8");
  xml = xml.replace(
    "</dict>",
    `  <key>LSArchitecturePriority</key>\n  <array>\n    <string>${archValue}</string>\n  </array>\n</dict>`,
  );
  writeFileSync(plistPath, xml, "utf8");
}

function writeCommonFiles(stagingDir, target, manifest) {
  const rootPkg = `${JSON.stringify(
    {
      name: "heysenly-desktop-release",
      version: clientVersion,
      private: true,
      type: "module",
      main: "app/dist/cli.js",
    },
    null,
    2,
  )}\n`;
  writeFileSync(path.join(stagingDir, "package.json"), rootPkg, "utf8");
  writeFileSync(path.join(stagingDir, "manifest.json"), `${JSON.stringify(manifest, null, 2)}\n`, "utf8");
  writeFileSync(
    path.join(stagingDir, "README.txt"),
    `${target.display_name}\nVersion: ${clientVersion}\nArchitecture: ${target.architecture}\nElectron: ${ELECTRON_VERSION}\nExecutable: ${target.executable}\nEntrypoint: app/dist/cli.js\n`,
    "utf8",
  );
}

mkdirSync(outDir, { recursive: true });

const appPackageJson = `${JSON.stringify(
  {
    name: pkg.name,
    version: clientVersion,
    private: true,
    type: "module",
    main: "dist/cli.js",
  },
  null,
  2,
)}\n`;

const configuredMacosIdentity =
  process.env["SENLY_MACOS_CODESIGN_IDENTITY"]?.trim() || "";

function resolveSigningMetadata(platform) {
  if (platform === "Windows") {
    return {
      signer: "未签名 (待企业代码签名)",
      signature_mode: "unsigned",
    };
  }
  if (process.platform === "darwin" && existsSync("/usr/bin/codesign")) {
    if (configuredMacosIdentity && configuredMacosIdentity !== "-") {
      return {
        signer: configuredMacosIdentity,
        signature_mode: "enterprise_codesign",
      };
    }
    return {
      signer: "ad-hoc (未配置企业证书)",
      signature_mode: "ad_hoc",
    };
  }
  return {
    signer: "未签名 (无可用代码签名工具)",
    signature_mode: "unsigned",
  };
}

const indexEntries = [];
for (const target of targets) {
  const electronZip = resolveElectronZip(target.electron_asset);
  const stagingDir = path.join(outDir, `.staging-${target.platform}-${process.pid}`);
  rmSync(stagingDir, { recursive: true, force: true });
  mkdirSync(stagingDir, { recursive: true });

  const outPath = path.join(outDir, target.file_name);
  rmSync(outPath, { force: true });

  const signing = resolveSigningMetadata(target.platform);
  const manifest = {
    schema_version: "1.0",
    platform: target.platform,
    architecture: target.architecture,
    display_name: target.display_name,
    client_version: clientVersion,
    electron_version: ELECTRON_VERSION,
    package_format: "zip",
    entrypoint: "app/dist/cli.js",
    main: "app/dist/main.js",
    preload: "app/dist/preload.cjs",
    executable: target.executable,
    resources_app: target.resources_app,
    signer: signing.signer,
    signature_mode: signing.signature_mode,
    generated_at: generatedAt,
    notes: target.notes,
  };

  try {
    extractArchive(electronZip, stagingDir);
    stageAppPayload(path.join(stagingDir, "app"), appPackageJson);
    writeCommonFiles(stagingDir, target, manifest);

    if (target.platform === "Windows") {
      const electronExe = path.join(stagingDir, "electron.exe");
      const targetExe = path.join(stagingDir, "HeySenly.exe");
      if (!existsSync(electronExe)) {
        throw new Error(`Expected ${electronExe} in ${electronZip}`);
      }
      renameSync(electronExe, targetExe);
      const defaultAsar = path.join(stagingDir, "resources", "default_app.asar");
      if (existsSync(defaultAsar)) {
        rmSync(defaultAsar, { force: true });
      }
      stageAppPayload(path.join(stagingDir, "resources", "app"), appPackageJson);
      writeFileSync(
        path.join(stagingDir, "install-win.ps1"),
        [
          "$ErrorActionPreference = 'Stop'",
          "$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path",
          "if ($env:INSTALL_ROOT) {",
          "  New-Item -ItemType Directory -Force -Path $env:INSTALL_ROOT | Out-Null",
          "  Copy-Item -Recurse -Force (Join-Path $ScriptDir '*') $env:INSTALL_ROOT",
          "}",
          `Write-Host "Prepared ${target.display_name} v${clientVersion} (HeySenly.exe)..."`,
          "node app/dist/cli.js --help",
        ].join("\n") + "\n",
        "utf8",
      );
      execFileSync("zip", ["-1", "-r", "-q", outPath, "."], { cwd: stagingDir });
    } else {
      const electronApp = path.join(stagingDir, "Electron.app");
      const appBundle = path.join(stagingDir, "HeySenly.app");
      if (!existsSync(electronApp)) {
        throw new Error(`Expected ${electronApp} in ${electronZip}`);
      }
      renameSync(electronApp, appBundle);
      const contentsDir = path.join(appBundle, "Contents");
      const oldExec = path.join(contentsDir, "MacOS", "Electron");
      const newExec = path.join(contentsDir, "MacOS", "HeySenly");
      if (!existsSync(oldExec)) {
        throw new Error(`Expected ${oldExec} inside ${appBundle}`);
      }
      renameSync(oldExec, newExec);
      chmodSync(newExec, 0o755);

      const defaultAsar = path.join(contentsDir, "Resources", "default_app.asar");
      if (existsSync(defaultAsar)) {
        rmSync(defaultAsar, { force: true });
      }
      stageAppPayload(path.join(contentsDir, "Resources", "app"), appPackageJson);

      const infoPlist = path.join(contentsDir, "Info.plist");
      setPlistValue(infoPlist, "CFBundleExecutable", "string", "HeySenly");
      setPlistValue(infoPlist, "CFBundleName", "string", "HeySenly");
      setPlistValue(infoPlist, "CFBundleDisplayName", "string", "HeySenly");
      setPlistValue(infoPlist, "CFBundleIdentifier", "string", "com.senly.heysenly");
      setPlistValue(infoPlist, "CFBundleShortVersionString", "string", clientVersion);
      setPlistValue(infoPlist, "CFBundleVersion", "string", clientVersion);
      if (target.ls_arch) {
        setPlistArchPriority(infoPlist, target.ls_arch);
      }

      if (process.platform === "darwin" && existsSync("/usr/bin/codesign")) {
        if (signing.signature_mode === "enterprise_codesign") {
          execFileSync(
            "/usr/bin/codesign",
            ["--force", "--deep", "--options", "runtime", "--sign", signing.signer, appBundle],
          );
        } else {
          execFileSync("/usr/bin/codesign", ["--force", "--deep", "--sign", "-", appBundle]);
        }
      }

      const installScript = path.join(stagingDir, "install-macos.sh");
      writeFileSync(
        installScript,
        [
          "#!/usr/bin/env bash",
          "set -euo pipefail",
          'SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"',
          'APP_SRC="${SCRIPT_DIR}/HeySenly.app"',
          'chmod +x "${APP_SRC}/Contents/MacOS/HeySenly"',
          'if [ -n "${INSTALL_ROOT:-}" ]; then',
          '  mkdir -p "${INSTALL_ROOT}"',
          '  APP_DST="${INSTALL_ROOT}/HeySenly.app"',
          '  rm -rf "${APP_DST}"',
          '  if command -v ditto >/dev/null 2>&1; then',
          '    ditto "${APP_SRC}" "${APP_DST}"',
          "  else",
          '    cp -R "${APP_SRC}" "${APP_DST}"',
          "  fi",
          '  echo "Installed HeySenly.app to ${APP_DST}"',
          "else",
          '  echo "Verified HeySenly.app at ${APP_SRC}"',
          "fi",
        ].join("\n") + "\n",
        "utf8",
      );
      chmodSync(installScript, 0o755);
      execFileSync("zip", ["-1", "-r", "-y", "-q", outPath, "."], { cwd: stagingDir });
    }
  } finally {
    rmSync(stagingDir, { recursive: true, force: true });
  }

  const zipBytes = readFileSync(outPath);
  const sha256 = createHash("sha256").update(zipBytes).digest("hex");
  const sizeBytes = statSync(outPath).size;
  indexEntries.push({
    platform: target.platform,
    architecture: target.architecture,
    display_name: target.display_name,
    client_version: clientVersion,
    package_format: "zip",
    file_name: target.file_name,
    sha256,
    size_bytes: sizeBytes,
    signer: signing.signer,
    signature_mode: signing.signature_mode,
    generated_at: generatedAt,
    notes: target.notes,
  });
}

const indexPath = path.join(outDir, "releases-index.json");
writeFileSync(
  indexPath,
  `${JSON.stringify({ generated_at: generatedAt, releases: indexEntries }, null, 2)}\n`,
  "utf8",
);
process.stdout.write(`${JSON.stringify({ outDir, releases: indexEntries }, null, 2)}\n`);
