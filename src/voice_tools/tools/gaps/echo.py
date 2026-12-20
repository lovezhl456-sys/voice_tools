"""Measure source audio age in a controlled echo recording."""
from pathlib import Path

import numpy as np

from voice_tools import __version__
from voice_tools.audio.io import read_wav
from voice_tools.core.files import new_output, sha256, write_json
from .echo_matching import (
    MATCH_RATE, MIN_CORRELATION, WINDOW_S, align_path, match_source, observation_times,
    quiet_intervals, resample, summarize_matches,
)


def analyze(path, output, reference_channel, pause_ms, silence_db, old_audio_ms, max_age_ms, capture=None):
    if not 50 <= pause_ms <= 10000 or not -90 <= silence_db <= -20:
        raise ValueError("暂停须为 50–10000 ms，近静音门限须为 −90 至 −20 dBFS")
    if not 50 <= old_audio_ms <= max_age_ms <= 60000 or max_age_ms < 250:
        raise ValueError("旧音门限须不大于搜索窗口，搜索窗口须为 250–60000 ms")
    path = Path(path)
    digest = sha256(path)
    audio = read_wav(path)
    if audio.samples.shape[1] != 2 or audio.duration_s < .5:
        raise ValueError("回声积压分析需要至少 0.5 秒的真实双声道 PCM16 WAV")
    if np.array_equal(audio.samples[:, 0], audio.samples[:, 1]):
        raise ValueError("左右轨完全相同，无法确认是独立原声和实际返听")
    tracks = audio.samples if reference_channel == "left" else audio.samples[:, ::-1]
    pauses = quiet_intervals(tracks, audio.sample_rate, pause_ms, silence_db)
    reference = resample(tracks[:, 0], audio.sample_rate)
    playback = resample(tracks[:, 1], audio.sample_rate)
    times = observation_times(audio.duration_s, (pause["end_s"] for pause in pauses))
    matches = []
    for at in times:
        start = int(at * MATCH_RATE + 1e-7)
        sample = playback[start:start + round(WINDOW_S * MATCH_RATE)]
        if len(sample) != round(WINDOW_S * MATCH_RATE):
            continue
        match = match_source(reference, sample, at, max_age_ms / 1000)
        if match:
            matches.append(match)
    result = {"schema_version": "1.0", "tool_version": __version__, "kind": "echo_audit",
              "audio": str(path.resolve()), "audio_sha256": digest,
              "duration_s": audio.duration_s, "reference_channel": reference_channel,
              "settings": {"pause_ms": pause_ms, "silence_db": silence_db, "old_audio_ms": old_audio_ms,
                           "max_age_ms": max_age_ms, "minimum_correlation": MIN_CORRELATION},
              "quiet_intervals": pauses, "playback": summarize_matches(matches, old_audio_ms, len(times))}
    if capture:
        from .echo_capture import observe_capture
        try:
            result["capture"] = observe_capture(reference, audio.duration_s, pause_ms, old_audio_ms, max_age_ms, capture)
            for flow in result["capture"]["flows"].values():
                if "content" in flow:
                    flow["aligned_old_audio"] = align_path(matches, flow["content"]["matches"], old_audio_ms)
        except (OSError, ValueError) as error:
            result["capture"] = {"status": "error", "error": str(error)}
    if sha256(path) != digest:
        raise ValueError("录音在分析期间发生变化")
    output = new_output(output)
    write_json(output / "echo.json", result)
    (output / "echo.md").write_text(render(result), encoding="utf-8")
    return result


def render(result):
    playback = result["playback"]
    lines = ["# 回声拨测积压分析", "", f"原声在{('左' if result['reference_channel'] == 'left' else '右')}轨。",
             f"实际返听找到 {playback['matched_windows']}/{playback['attempted_windows']} 段唯一波形匹配。"]
    if playback["matched_windows"]:
        worst = max(playback["matches"], key=lambda match: match["age_ms"])
        lines.append(f"匹配到的最旧返听在 {worst['observed_s']:.3f} 秒播出，来自原声 {worst['source_s']:.3f} 秒，"
                     f"相差 {worst['age_ms']:.1f} ms。")
    if result["quiet_intervals"]:
        lines.extend(["", "## 返听近静音", "", "| 起秒 | 止秒 | 时长（ms） |", "| ---: | ---: | ---: |"])
        for item in sorted(result["quiet_intervals"], key=lambda gap: -gap["duration_ms"])[:20]:
            lines.append(f"| {item['start_s']:.3f} | {item['end_s']:.3f} | {item['duration_ms']:.1f} |")
    capture = result.get("capture", {})
    if capture.get("error"):
        lines.extend(["", "## RTP 采集点观察", "", "抓包分析失败，录音结果已保留。错误明细见 echo.json。"])
    if "flows" in capture:
        lines.extend(["", "## RTP 采集点观察", "",
                      "| 流向 | RTP 包数 | 最长包间隔（ms） | 匹配到的最旧音频（ms） |",
                      "| --- | ---: | ---: | ---: |"])
        for name, flow in capture["flows"].items():
            age = flow.get("content", {}).get("max_age_ms")
            age_text = "未测得" if age is None else f"{age:.1f}"
            maximum = flow["max_interarrival_ms"]
            maximum_text = "未覆盖" if maximum is None else f"{maximum:.1f}"
            lines.append(f"| {name} | {flow['packets']} | {maximum_text} | {age_text} |")
        for name, flow in capture["flows"].items():
            if flow["gaps"]:
                gap = flow["gaps"][0]
                continuing = "、".join(f"{peer} {metrics['observed_packets']} 包"
                                      for peer, metrics in gap["other_flows"].items() if metrics["full_window"])
                lines.append(f"- {name} 最长间隔在 {gap['start_s']:.3f}–{gap['end_s']:.3f} 秒，"
                             f"相邻包序号增量 {gap['sequence_delta']}。"
                             + (f"同期 {continuing}。" if continuing else ""))
            if flow.get("aligned_old_audio"):
                item = flow["aligned_old_audio"][0]
                lines.append(f"- {name} 在 {item['captured_s']:.3f} 秒已看到来自原声 "
                             f"{item['source_s']:.3f} 秒的声音，当时已过 {item['age_at_capture_ms']:.1f} ms。"
                             f"实际返听在 {item['played_s']:.3f} 秒播放这一段。")
        lines.append("各流间隔与同期其他流到包数量见 echo.json。")
    lines.extend(["", "波形用已知原声匹配，未匹配时段的音频年龄未知。"
                  "RTP 到包间隔和序号是采集点观察，仍需线程或进程证据定位内部触发原因。"])
    return "\n".join(lines) + "\n"
