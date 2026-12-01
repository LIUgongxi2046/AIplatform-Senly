# 参与 Senly 开发

感谢参与 Senly 贡献。在普通 Issue 中说明使用场景、操作步骤、预期结果、实际结果和提交版本；安全问题请使用[私密报告渠道](SECURITY.md)。提交和交流请遵守[行为准则](CODE_OF_CONDUCT.md)。

## 外部贡献者快速流程

1. 从最新 `main` 创建分支；初次体验或本地调试可从[快速体验](README.md#快速体验模拟平台)开始。
2. 涉及前端与共享类型改动时，使用 [.node-version](.node-version) 指定的 Node.js（24.13.0）及 npm 11.x 执行公开 PR 门禁对应的检查：

```bash
ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci
npm run lint
npm run typecheck
npm test
npm run build
```

改动 Web 页面或接口消费时，另执行 `npm run test --workspace @senly/web`。

3. 涉及 Python 后端或设备执行改动时，按[工程说明](docs/engineering.md)使用 `uv sync --frozen` 准备环境，并执行：

```bash
mkdir -p .research_work/temp
export TMPDIR="$PWD/.research_work/temp"
uv run --frozen ruff check --select E9,B services/platform/src services/device-executor tests/engineering tests/device
uv run --frozen python -m pytest -q tests/engineering
uv run --frozen python planning/validate_plan.py
uv run --frozen python design/validate_design_documents.py
```

4. 提交 PR 时按照 Pull Request 模板填写变更范围、影响页面或接口以及自测命令结果；提交前检查暂存文件，禁止提交任何凭据、Cookie 或真实企业数据。

## 内部维护与多窗口协作规范

项目全量需求、页面映射（288 页）、开发记录索引及跨工单验收准则维护于[实施任务](planning/implementation-tasks.md)与[开发规则](AGENTS.md)。仅在承接正式项目工单时需遵循其中的逐项开发记录与全链路核查流程；外部社区 PR 只需通过上述公开检查项。

提交自有代码贡献前，请确认有权按仓库的 [Apache-2.0](LICENSE) 提交；引用第三方材料时保留原许可证与来源。
