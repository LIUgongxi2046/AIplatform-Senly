# LLD验证记录

日期2026-11-10，能力类型DESIGN。范围为PRD/HLD需求归属、[四份详细设计](LLD索引.md)、共享Schema、页面映射、真实本地资料样本及跨层引用。评审决定及当前条件见[TRB评审报告](TRB评审报告.md)。

## 检查命令与范围

```bash
.doc-work/venv/bin/python design/validate_design_documents.py
node design/validate_design_mermaid.mjs .research_work/mermaid-check/package.json
git diff --check
```

Python使用jsonschema、pglast、markdown-it-py及标准csv/sqlite3；Node使用MarkdownIt、Mermaid官方parse接口和JSDOM提供解析环境，不生成图像。两个校验脚本保存在design目录；Node命令的最后一个参数指定已安装依赖的package.json位置。其他环境须使用具备同一依赖的Python解释器及Node依赖目录。中间文件保存在已被gitignore覆盖的`.research_work/lld-validation/`。

检查项包括四份文档的7/8/8/7节结构、JSON Schema有效性及引用、嵌入JSON/SQL语法、本地链接、RunState与PRD枚举、需求与页面映射、原型源码摘要、共享事件资源映射及输入/快照/业务状态约束声明、真实样本与原文/摘要一致、SQLite真实写入及重读、全部设计Mermaid语法，以及文档用词。Schema约束检查读取真实定义，不生成业务载荷或模型响应。

## 实际结果

| 检查 | 实际结果 |
|---|---|
| 文档结构 | PASS，四份文档分别7/8/8/7节 |
| SQL语法 | PASS，4个SQL代码块、26条PostgreSQL语句 |
| JSON Schema | PASS，2个Schema文件与1个文档内工具Schema；共享引用可解析 |
| 需求与页面映射 | PASS，39项FR、23项CP、17项NFR、10项AC可定位；288个唯一screen_id、428条页面关系、128条业务BDD |
| 原型来源摘要 | PASS，59个源码文件及单文件HTML均与登记基线一致 |
| 共享类型 | PASS，10种Run状态、7类事件资源映射；RunInput、RunSnapshot、MessageResult及BusinessState约束声明可检查 |
| 本地文件链接 | PASS，四份文档共35处引用均存在 |
| 真实本地样本 | PASS，2条原文、来源SHA-256、版本章节及SQLite写入后重新连接回读一致 |
| Mermaid | PASS，52幅图；PRD 38、HLD 6、DATA 2、BACK 1、AGENT 3、FRONT 2 |
| 工作区空白检查 | PASS，`git diff --check`退出码0 |

校验器实际使用jsonschema 4.26.0、pglast 8.7、markdown-it-py 4.2.0、markdown-it 15.0.3、Mermaid 12.3.0及JSDOM 26.1.0。原始结果位于`.research_work/lld-validation/result.json`及`mermaid-result.json`，记录输入文档/Schema/样本摘要和检查数量。SQLite验证副本位于同目录`sample-import.sqlite`，不包含企业业务记录。

| 评审输入 | SHA-256 |
|---|---|
| LLD-DATA.md | 9dd0a3a04a57dfe298b60a2911c65b5710bb754ba4f67d9091dbfe1b5b52bfe1 |
| LLD-BACK.md | 9fd1394282dbf581b0a5eddcc9eeaab6033c2f8bf644442875754d860cacb79b |
| LLD-AGENT.md | 667df46a6c2ef657ec0afcb30a86451ffe01634324364a65fe0acea08ea20193 |
| LLD-FRONT.md | 5d6e2946f00b1042df21aa43349e00a595a5a9b3545677deed77fa7fc37e8ec6 |
| lld/shared.schema.json | 4c62015fd1a4ffca07bd97bd8ec8d734134b3885054907f5a2e5da9bd86ee301 |

生产模型、企业API、PostgreSQL/向量查询、真实敏感资料、MinerU复杂PDF、原生客户端、性能、恢复和业务采用全部NOT_RUN。企业Golden Set交付BLOCKED，原因是企业来源、许可及真实样本尚未提供；当前本地文档样本不替代这些数据。

## 证据解释

SQL解析通过只能证明PostgreSQL语法；JSON Schema及约束声明检查通过不能证明真实接口已经实现，也不能代替跨字段、权限和原件语义校验；本地SQLite导入证明本次真实文档样本可写入并回读，不证明生产数据库或检索质量。页面映射数量验证设计输入范围，不能证明全部页面已接入服务。未执行视觉或浏览器业务验收。
