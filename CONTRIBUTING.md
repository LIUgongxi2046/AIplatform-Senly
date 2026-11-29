# 参与 Senly 开发

在普通 Issue 中说明使用场景、操作步骤、预期结果、实际结果和提交版本。安全问题请使用[私密报告渠道](SECURITY.md)。

从最新 `main` 创建分支。初次运行项目可从[本机模拟平台](README.md#运行模拟平台)开始。业务需求查阅[实施任务](planning/implementation-tasks.md)，工程约定见[开发规则](AGENTS.md)。涉及页面或公共接口时，同时核对页面映射、共享 Schema 及其调用方。

使用 [.node-version](.node-version) 指定的 Node.js 及 npm 11.6.2 或兼容的 11.x 版本。在全新克隆中运行基础检查。

```bash
npm ci
npm run typecheck
npm test
npm run build
```

改动 Web 页面或接口消费时，另执行 `npm run test --workspace @senly/web`。

后端变更按[工程说明](docs/engineering.md)准备锁定的 Python 依赖，在独立数据库中执行对应领域的测试。接口、数据和操作步骤变化时更新[交付文档](docs/README.md)中的对应说明。提交 PR 时写明关联需求、受影响的入口、实际执行的命令与结果。提交前检查暂存文件，凭据通过环境变量或本机受限文件提供。

提交自有代码贡献前，请确认有权按仓库的 [Apache-2.0](LICENSE) 提交；引用第三方材料时保留原许可证与来源。
