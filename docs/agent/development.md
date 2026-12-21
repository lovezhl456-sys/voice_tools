# Voice Tools · 开发与验证

## 示例改动 · 给复核列表增加一个已有指标

1. 开发前读[项目约定](../../AGENTS.md)与[迭代台账](../../CHANGELOG.md)，确认版本、现有能力和验收范围。先用[合成录音](usage.md)保存基线，对照 JSONL、CSV 和页面使用的字段。区分零值、缺失和未执行。
2. 沿[质检输出](../../src/voice_tools/tools/recording_qa/reports.py)找到负责展示的模块。如只是展示已有字段，保持 CLI 格式、机器错误码和历史报告读取语义。
3. 在根目录执行现有模块检查，确保导入方向与测试夹具仍然独立。

~~~sh
python3 scripts/quality/check_modules.py
~~~

4. 从真实安装包打开结果、保存标记、导出、移动目录后重新打开。核对 [R01–R08](../review-acceptance.md)、[安装包复核](../../scripts/check_review.py)、[检测工作区](../../scripts/check_detection.py) 与[多页汇总](../tabbed-workbench.md)。只从源码导入不能证明资源已打包。

## 验收边界

按[测试指南](../testing.md)选场景，优先端到端证据。代码交付前遵循根目录的全量回归约定。已下载的源码可做基础演示和模块检查。[跨版安装包检查](../../scripts/quality/check_upgrade.py)需要旧版与候选 wheel，若从历史构建旧版，按 [CI](../../.github/workflows/ci.yml) 取固定提交。

`capture start --dry-run` 的 UUID 用法仍可能通过 SSH 查询。不要用它做本地试用。抓包、远端动作、真实模型和电话回环各有独立环境与授权。

[查找源码](code-map.md) · [选择任务提示词](prompts.md)

[文档目录](README.md) · [项目约定](../../AGENTS.md) · [项目首页](../../README.md)
