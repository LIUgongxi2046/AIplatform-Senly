# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- 正式平台应用装配入口 `senly.app:create_platform_app`（含 `DomainInstallerEntry` 与 `/healthz` 就绪探针），并将真实模型适配器迁入 `services/platform/src/senly/model_gateway/real_adapter.py`（保留 `deploy/real_model_adapter.py` 兼容导出）。
- 中英文双语首页文档（`README.md`、`README_EN.md`），补充 Mermaid 系统架构图、界面预览与路线图。
- 容器化模拟演示入口（`Dockerfile`、`docker-compose.yml`、`.dockerignore`）与独立演示代理脚本 `deploy/web-proxy.mjs`，支持自定义端口与 socket 目录。
- 公开 PR CI 流水线（`.github/workflows/pull-request.yml`）扩展，增加 `eslint`、`@senly/web` 行为测试、Python 工程测试、纯 Python 设备单元测试、核心文件 `pyright` 检查及设计/规划校验。
- 社区协作规范与模板（`CODE_OF_CONDUCT.md`、`.github/ISSUE_TEMPLATE/`、`.github/pull_request_template.md`、`.github/dependabot.yml`）。

### Changed

- 消除 `apps/web/index.html` 中与 Vite 打包重复的 22 条原型样式 `<link>`，清理 `apps/web/public` 中未被引用的冗余图片副本，并同步更新 `tests/web/shell-parity.test.tsx`。
- 修复 `services/platform/src/senly/context/service.py` 在仅提供 `capture_ref` 时的窗口标题空值校验异常。
- 从仓库清理第三方商业 PDF 原文与网页快照，保留 `research/inventory.json` 来源索引与开源项目许可快照。
- 移除重复的原型构建产物与历史基线目录，清理文档与测试脚本中的本机绝对路径及个人背景表述。
- 更新 `CONTRIBUTING.md` 与 `docs/engineering.md`，区分外部贡献者最小检查流程与内部协作规范。
- 模块化整理超长核心文件并保持对外导出兼容：`services/platform/src/senly/tooling/service.py`（分离出 `transport.py`、`seed.py`）、`services/platform/src/senly/cases/api.py`（分离出 `schemas.py`、`work_item_completions.py`、`notification_center.py`）、`apps/web/src/features/model_gateway/ManagementPages.tsx`（分离出 `management-shared.tsx` 与 4 个页面模块并更新 `screens.ts`）以及 `apps/web/src/features/desktop/TerminalGovernancePages.tsx`（分离出 `terminal-shared.tsx`、`TerminalFleetPages.tsx`、`TerminalOperationsPages.tsx`、`HeySenlyRecordsPages.tsx` 并更新 `screens.ts`）。

## [0.1.0] - 2026-11-29

### Added

- 初次公开 Senly 平台服务、三大 Web 工作台（288 页）、HeySenly Electron 桌面助手、浏览器扩展与本地设备执行服务（覆盖 SIMULATED 环境验证）。
- 提供 `Apache-2.0` 开源许可证、`SECURITY.md`、`THIRD_PARTY.md`、`deploy/simulation-demo.sh` 与知识审核示例。
- 规划后续在 GitHub Release 中附带离线阅读包（如产品功能说明书与静态原型压缩包）。
