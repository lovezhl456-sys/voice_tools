# Voice Tools · 上手与示例

## 先跑一批虚构录音

在仓库根用 Bash 和已安装 NumPy 的 Python 3 环境。依赖范围见 [pyproject.toml](../../pyproject.toml)，环境未准备好时对照[安装说明](../../README.md)。下列命令在子 Shell 中直接加载当前 `src/`，不修改全局导入路径，不需要 Git 历史、云账号或模型权重。

~~~sh
demo=$(mktemp -d "${TMPDIR:-/tmp}/voice-demo.XXXXXXXX")
(
  cd src || exit 1
  python3 -m voice_tools schema --tool qa > "$demo/schema.json" &&
  python3 -m voice_tools --json qa generate --out "$demo/audio" &&
  python3 -m voice_tools --json qa analyze "$demo/audio" --out "$demo/report" --include-audio
)
~~~

1. 看 `$demo/schema.json` 确认当前版本支持的参数。`--json` 放在工具名之前。机器调用应检查进程退出码和返回对象中的 `exit_code` 是否一致。
2. 默认生成 20 段合成录音。对照 `$demo/report/results.jsonl` 的每条结果、`summary.csv` 的汇总和 `review.csv` 的复核清单。在浏览器打开同目录的 `review.html` 可检查报告。`--include-audio` 会复制原音频。
3. QA 分析开启 `--fail-on-findings` 时，退出 1 可能只是发现候选。退出 2 先查输入和参数，退出 3 保留已成功的结果，再逐条检查失败文件。无可解码 JSON 时，另查启动、超时和进程信号。
4. 查看完保留需要的脱敏结论，清理本次 `$demo` 临时目录。合成样本可用于验证流程，业务准确率需要独立的真实标注集。

具体操作见[机器接入契约](../ai-usage.md)。HOMER 使用[独立协议](../homer/ai-usage.md)，不可套用上述 QA 退出码。

[查找源码](code-map.md) · [继续验证](development.md)

[文档目录](README.md) · [项目约定](../../AGENTS.md) · [项目首页](../../README.md)
