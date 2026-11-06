**企业 AI 中台调研资料入口**

资料整理日期：2026 年 11 月 6 日。覆盖九家国内企业、八个应用或知识与任务平台、两个观测评估项目。

| 文件 | 内容 | 建议用途 |
|---|---|---|
| [大参林 AI 中台与业务场景规划](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/大参林AI中台规划.md>) | 场景优先级、共享能力、建设周期、验收、资源与执行工单 | 组织业务和技术规划评审 |
| [业务目标与价值测算](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/planning/业务目标与价值测算.md>) | 面试用途的战略蓝图、信息系统模拟设计、容量与价值公式、入职后核验清单 | 使用明确假设准备面试，并作为 PRD/HLD 的设计输入 |
| [企业方案比较报告](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/competitive-benchmark.md>) | 国内方案、开源平台、许可证、选型与交付边界 | 建立候选集合 |
| [搭建准备与技术分析](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/research/搭建准备与技术分析.md>) | 服务划分、数据对象、接口、任务执行、权限、知识、部署、容量、费用、验收 | 编写企业架构和实施要求 |
| [公开方案阅读笔记](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/research/公开方案阅读笔记.md>) | PDF 阅读位置、网页资料价值、版本信息和待取得材料 | 阅读原始方案 |
| [公开资料下载目录](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/research/资料目录.md>) | 每份资料的本地路径、来源、文件类型、页数与文本数量 | 查找下载资料 |
| [机器可读目录](</Users/liuhaoxian/Downloads/我的/AI项目/AI中台/research/inventory.json>) | URL、下载时间、SHA-256、commit、PDF 页数与文本检查结果 | 校验文件与追踪版本 |

**已下载内容**

共 71 份原始资料，约 62.9 MB；该数字不重复计算提取文本和元数据文件。其中六份 PDF 合计 165 页，分别为腾讯 ADP 产品简介、腾讯 ADP 英文入门指南、百度千帆 RAG 材料、用友 YonWork 产品折页、JDGenie 论文、MaxKB 历史产品介绍。

开源项目包括 Dify、Coze Studio、FastGPT、MaxKB、BISHENG、Astron Agent、RAGFlow、JoyAgent-JDGenie、Coze Loop、Langfuse。已保存 README、许可证和能够取得的部署／配置文档。保存的是调研文档与许可资料，源码、安装镜像、模型权重和企业业务数据不在本次下载范围。

| 目录 | 内容 |
|---|---|
| research/library/pdf | 原始 PDF、逐页提取文本、来源与文件校验信息 |
| research/library/web | 官方网页快照、正文文本、页面链接与来源信息 |
| research/library/opensource | 固定 commit 的仓库文档与许可证 |
| research/scripts | 下载、校验与打包脚本 |
| .research_work | 本地中间结果与依赖环境，已加入 .gitignore，未加入资料包 |

**阅读与使用顺序**

1. 阅读比较报告，确定企业需要评估的应用开发、知识处理、任务执行和观测服务。
2. 阅读搭建分析中的服务划分、权限、任务执行与验收部分，形成企业自己的需求清单。
3. 阅读腾讯 ADP、用友 YonWork 与百度 RAG 的资料，研究应用模式、业务动作授权和知识处理。
4. 阅读候选开源平台的 LICENSE 与部署文档，确定授权、运行依赖和维护责任。
5. 使用搭建分析末尾的输入材料表收集企业环境，形成具体容量、接口与验收方案。

**资料质量与范围**

PDF 均检查了文件标识、页数和可提取文本；全部原始文件记录 SHA-256。按照本次使用要求，没有执行视觉检查或 OCR。图示、扫描内容和复杂表格可能无法完整体现在文本版本中，阅读笔记列出了文字较少的 PDF 页面。

HTML 为公开页面快照，图片、CSS 和脚本可能依赖网络。文本版本便于本地检索；文档入口页面不等于完整手册。原始资料中的安装命令、默认配置和版本示例需要结合指定 release 核查，本次没有运行这些命令。

阿里云产品手册下载需要登录；华为 AgentArts PDF 的本地请求遇到访问验证。两者均记录了可核验的公开入口，没有计入已下载 PDF。HiAgent 私有交付、厂商报价和部分商业版功能仍待取得证据。

MaxKB 的 PDF 路径标注 2025-06，JDGenie 论文为 2025 年资料，百度 RAG 材料未确认发布日期。最新产品判断结合当前官网、部署文档与安全公告；资料的下载日期不代表原文发布日期。

**文件校验与再次下载**

脚本使用 Python 3.12，依赖列在 requirements.txt。当前环境位于工作目录的 .research_work/venv。脚本直接报告下载或校验失败，不将访问验证页面计为正式资料。

在资料根目录执行：

```bash
.research_work/venv/bin/python research/scripts/archive_sources.py inventory
```

根据已保存的原始地址下载缺少的文件：

```bash
.research_work/venv/bin/python research/scripts/archive_sources.py batch research/inventory.json
```

已有文件会验证 SHA-256；源文件使用固定 commit 的部分可以追踪到调研版本。网页和部分 PDF 地址会随厂商更新而变化，因此应保留当前文件与元数据。

资料包内保留完整目录结构。Markdown 中的本地链接针对当前工作目录；把资料包移到其他设备后，可以根据表格中的文件名和 library 目录查找原件。
