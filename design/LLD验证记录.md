# LLD验证记录

日期2026-11-17，能力类型DESIGN。范围为PRD/HLD V1.1.0需求归属、[四份详细设计V1.1.0](LLD索引.md)、组件采用关系、共享Schema、页面映射、真实本地文档样本及跨层引用。评审决定及当前条件见[TRB评审报告](TRB评审报告.md)。

## 检查命令与范围

```bash
TMPDIR="$PWD/.research_work/tmp" uv run --frozen python design/validate_design_documents.py
node .research_work/mermaid-check/check-hld.mjs
node design/validate_design_mermaid.mjs .research_work/mermaid-check/package.json
.venv/bin/python -m ruff check design/validate_design_documents.py
TMPDIR="$PWD/.research_work/tmp" uv run --frozen pytest tests/engineering/test_bound_payloads.py tests/engineering/test_message_content.py tests/engineering/test_schema_registry.py tests/engineering/test_message_events.py tests/engineering/test_reference_locators.py tests/engineering/test_definition_bindings.py -q
git diff --check
```

Python使用jsonschema、pglast、markdown-it-py及标准csv/sqlite3；Node使用MarkdownIt、Mermaid官方parse接口和JSDOM提供解析环境，不生成图像。两个校验脚本保存在design目录；Node命令的最后一个参数指定已安装依赖的package.json位置。其他环境须使用具备同一依赖的Python解释器及Node依赖目录。中间文件保存在已被gitignore覆盖的`.research_work/lld-validation/`。

检查项包括四份文档的7/8/8/7节结构、JSON Schema有效性及引用、嵌入JSON/SQL语法、本地链接、RunState与PRD枚举、需求与页面映射、原型源码摘要、共享事件资源映射及输入/快照/业务状态约束声明、真实样本与原文/摘要一致、SQLite真实写入及重读、全部设计Mermaid语法，以及文档用词。增加HLD八节及10项ADR、10行唯一组件ID、四份LLD适用组件引用、索引及本记录引用的HLD摘要检查。Schema约束检查读取真实定义，不生成业务载荷或模型响应。

## 实际结果

| 检查 | 实际结果 |
|---|---|
| 文档结构 | PASS，四份文档分别7/8/8/7节 |
| 组件引用 | PASS，OSS01—OSS10共10项，4份LLD具备适用组件引用；HLD保留8节和10项ADR |
| SQL语法 | PASS，4个SQL代码块、26条PostgreSQL语句 |
| JSON Schema | PASS，2个Schema文件与1个文档内工具Schema；共享引用可解析 |
| 需求与页面映射 | PASS，39项FR、23项CP、17项NFR、10项AC可定位；288个唯一screen_id、428条页面关系、128条业务BDD |
| 原型来源摘要 | PASS，59个源码文件及单文件HTML均与登记基线一致 |
| 共享类型 | PASS，10种Run状态、9条事件到7类资源的映射；RunInput、RunSnapshot、MessageResult及BusinessState约束声明可检查 |
| 本地文件链接 | PASS，四份LLD共39处，索引/验证/TRB共54处，HLD另有8处，引用目标存在 |
| 真实本地样本 | PASS，2条HLD V1.1.0原文、来源SHA-256、版本章节及SQLite写入后重新连接回读一致 |
| Mermaid | PASS，52幅图；PRD 38、HLD 6、DATA 2、BACK 1、AGENT 3、FRONT 2 |
| 工作区空白检查 | PASS，`git diff --check`退出码0 |
| 校验器静态检查 | PASS，Ruff退出码0 |
| 样本实际消费者 | PASS，58项通过，58.46秒，退出码0，覆盖结果绑定、消息、Schema注册、引用码点及定义绑定 |

校验器使用当前锁文件中的Python依赖及独立Node环境中的markdown-it 15.0.3、Mermaid 12.3.0、JSDOM 26.1.0。原始结果位于`.research_work/lld-validation/result.json`、`hld-20261117.json`及`mermaid-result.json`，记录输入文档/Schema/样本摘要和检查数量。SQLite验证副本位于同目录`sample-import.sqlite`，仅包含获准本地文档内容。实际命令输出位于同目录`documents-20261117.log`、`mermaid-20261117.log`、`ruff-20261117.log`及`whitespace-20261117.log`，全部退出码0。

HLD来源版本及摘要更新后的既有工程消费者使用实际本地文档执行，输出为同目录`sample-consumers-final-20261117.log`。这58项检查验证现有Schema和原文消费，不作为新增组件运行接入证据。

| 当时的评审输入 | SHA-256 |
|---|---|
| HLD.md | ae68fed508e9420e0e7c928b821bf76568bec34b9ccceb91514879e4914b16f7 |
| LLD-DATA.md | c7e35319f2f4683fec12475bb53bc0664d15f9113b60ffa8dd755c42533ac53f |
| LLD-BACK.md | c097505d446e782208325f3ef666f9c8c4c30183c7e5dfa6b9335d0d922340bb |
| LLD-AGENT.md | c1693c6c7e1f9c9f739755d62113c5022f9864c85a3bdc5bbf41f427d636f3cd |
| LLD-FRONT.md | b40f1fe8d65aba6f38487c36ccf3bba42f43c7b618c342a78ca740c80e7d0f00 |
| lld/shared.schema.json | 5443aa8090b81439671069019ade2291022c096e05dc6120392e7833c1baa07d |

2026-11-29 文档目录整理后，HLD 的 SHA-256 为 `049cb0f7412db2efc58418868731b458027b87dd8eb97c13cb4e27139ddbcf3a`。样本引用使用该摘要。

新增组件工程接入、生产模型、企业API、生产检索、真实敏感资料、复杂PDF、原生设备、性能和业务采用保持NOT_RUN。当前工程各任务证据引用开发记录及唯一实施任务。企业Golden Set需要企业来源、许可及真实样本，本地文档样本只验证设计资料处理。

## 证据解释

SQL解析通过只能证明PostgreSQL语法；JSON Schema及约束声明检查通过不能证明真实接口已经实现，也不能代替跨字段、权限和原件语义校验；本地SQLite导入证明本次真实文档样本可写入并回读，不证明生产数据库或检索质量。页面映射数量验证设计输入范围，不能证明全部页面已接入服务。未执行视觉或浏览器业务验收。

## 组件设计内容核查

人工核查HLD ADR-009/010与四份LLD的配置生产者、存储、读取时机、版本失效、权限及终态责任。编辑器进入原资产修订/审核/发布，中文查询与索引固定同一词典，MCP调用经过CP03，LangGraph只执行Step内图计算，Linux程序按gVisor Profile分别认证，UI-TARS单步提案经过CP01/CP21，OpenTelemetry字段与导出故障独立记录。

新增运行断言DATA-08、BACK-09、AGENT-07/08、FRONT-09/10及HLD-V13均为NOT_RUN。组件版本、许可证、传递依赖、模型权重、实际配置读取及后续消费者接收按所属工单完成。S007和其他阶段文档由用户后续维护，组件交接关系见LLD索引。
