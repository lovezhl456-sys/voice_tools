# Voice Tools · 源码地图

**查一个 QA 参数**。从 [CLI 装配](../../src/voice_tools/cli.py) 进入[工具注册表](../../src/voice_tools/tools/__init__.py)，找到 `recording_qa.cli.register` 和 `run_analyze`。按调用关系追到批处理、判定和报告。实际参数以运行时 schema 为准，静态快照用于比对。

**查一个输出**。先区分每条录音的检测结果、待人工确认的候选、整通自动评估以及人工标签。统一 JSON 出口见[命令结果](../../src/voice_tools/core/command.py)，人工流程见[复核手册](../manual.md)。

## 从问题定位文件

| 任务 | 阅读入口 | 核对方式 |
| --- | --- | --- |
| 双声道质检、整通评估 | [QA 命令](../../src/voice_tools/tools/recording_qa/cli.py) · [批处理](../../src/voice_tools/tools/recording_qa/batch.py) · [整通评估](../../src/voice_tools/tools/recording_qa/assessment.py) | 区分 `qa analyze` 与 `qa assess`。先核对声道角色和事件文件，再看候选和人工判定 |
| 检测、复核、汇总导出 | [检测](../../src/voice_tools/tools/detect/) · [复核组件](../../src/voice_tools/core/review/) · [工作台](../../src/voice_tools/tools/workbench/) | 用安装包打开、编辑、导出、移走目录后重开。核对[打包清单](../../pyproject.toml)与[复核基线](../review-acceptance.md) |
| 抓包、HOMER、SIP | [采集](../../src/voice_tools/tools/capture/) · [查询](../../src/voice_tools/tools/homer/) · [拨测](../sip-ai.md) | 先读离线样本。UUID 方式的 `capture start --dry-run` 仍可能通过 SSH 查询。远端采集、实拨和真实模型须先确认授权 |

先查看实际命令的 schema。文件和报告可能包含音频、绝对路径及通话信息，分享前脱敏。未得到人工复核结果时不要生成黄金标签。

[上手示例](usage.md) · [开发与验证](development.md)

[文档目录](README.md) · [项目约定](../../AGENTS.md) · [项目首页](../../README.md)
