"""计算信号匹配度、延迟及两条路径的对齐结果。支持来自录音或 RTP 抓包的输入。"""
from bisect import bisect_left, bisect_right

import numpy as np

MATCH_RATE = 4000
WINDOW_S = .22
MIN_CORRELATION = .77
MIN_RMS = .003
MAX_WINDOWS = 2000


def resample(samples, rate):
    """Average time bins before decimation, including non-integer ratios."""
    if rate % MATCH_RATE == 0:
        width = rate // MATCH_RATE
        usable = len(samples) // width * width
        return samples[:usable].reshape(-1, width).mean(axis=1, dtype=np.float64)
    edges = np.arange(len(samples) * MATCH_RATE // rate + 1, dtype=np.float64) * (rate / MATCH_RATE)
    cumulative = np.r_[0, np.cumsum(samples, dtype=np.float64)]
    indices = np.minimum(edges.astype(np.intp), len(samples))
    fractional = (edges - indices) * samples[np.minimum(indices, len(samples) - 1)]
    return np.diff(cumulative[indices] + fractional) * (MATCH_RATE / rate)


def quiet_intervals(tracks, rate, pause_ms, silence_db):
    frame = round(rate * .005)
    usable = len(tracks) // frame
    if not usable:
        return []
    windows = tracks[:usable * frame].reshape(usable, frame, 2)
    levels = np.empty((usable, 2), dtype=np.float32)
    for start in range(0, usable, 1000):
        block = windows[start:start + 1000]
        levels[start:start + len(block)] = np.std(block, axis=1)
    quiet = levels[:, 1] < 10 ** (silence_db / 20)
    changes = np.flatnonzero(np.diff(np.r_[False, quiet, False]))
    pauses = []
    for start, end in changes.reshape(-1, 2):
        duration = (end - start) * frame * 1000 / rate
        if start == 0 or end == usable or duration < pause_ms:
            continue
        if float(np.median(levels[start:end, 0])) >= MIN_RMS:
            pauses.append({"start_s": round(start * frame / rate, 6), "end_s": round(end * frame / rate, 6),
                           "duration_ms": round(duration, 3)})
    return pauses


def match_source(reference, target, at_s, max_age_s):
    size = len(target)
    at = int(at_s * MATCH_RATE + 1e-7)
    last = min(at, len(reference) - size)
    first = max(0, at - round(max_age_s * MATCH_RATE))
    if size < 32 or last < first:
        return None
    target = target - target.mean()
    energy = float(target @ target)
    if energy < size * MIN_RMS ** 2:
        return None
    search = reference[first:last + size]
    padded = 1 << (len(search) + size - 1).bit_length()
    dots = np.fft.irfft(np.fft.rfft(search, padded) * np.fft.rfft(target[::-1], padded), padded)
    sums = np.r_[0., np.cumsum(search)]
    squares = np.r_[0., np.cumsum(search ** 2)]
    source_energy = squares[size:] - squares[:-size] - (sums[size:] - sums[:-size]) ** 2 / size
    scores = dots[size - 1:len(search)] / np.sqrt(energy * np.maximum(source_energy, 1e-10))
    scores[source_energy < size * MIN_RMS ** 2] = -1
    best = int(np.argmax(scores))
    score = float(scores[best])
    if score < MIN_CORRELATION:
        return None
    # Adjacent samples represent the same match. Distant near-equal peaks are ambiguous.
    radius = MATCH_RATE // 50
    second = max(float(np.max(scores[:max(0, best - radius)], initial=-1)),
                 float(np.max(scores[best + radius + 1:], initial=-1)))
    if second >= score - .035:
        return None
    source_s = (first + best) / MATCH_RATE
    return {"observed_s": round(at_s, 6), "source_s": round(source_s, 6),
            "age_ms": round((at_s - source_s) * 1000, 3), "correlation": round(min(1., score), 4)}


def observation_times(duration, edges=()):
    times = set(np.arange(.25, duration - WINDOW_S, .5))
    for end in edges:
        times.update(end + offset for offset in (.05, .25, .75, 1.5) if end + offset + WINDOW_S <= duration)
    ordered = sorted(times)
    if len(ordered) > MAX_WINDOWS:
        selector = np.linspace(0, len(ordered) - 1, MAX_WINDOWS, dtype=int)
        ordered = [ordered[i] for i in selector]
    return [float(at) for at in ordered]


def summarize_matches(matches, old_audio_ms, attempted):
    return {"status": "matched" if matches else "insufficient_match",
            "attempted_windows": attempted, "matched_windows": len(matches),
            "max_age_ms": max((item["age_ms"] for item in matches), default=None),
            "old_audio_windows": sum(item["age_ms"] >= old_audio_ms for item in matches), "matches": matches}



def align_path(playback, observed, old_audio_ms):
    """Join overlapping matched source windows, independent of packet timestamps."""
    by_source = sorted(playback, key=lambda row: row["source_s"])
    origins = [item["source_s"] for item in by_source]
    result = []
    for hop in observed:
        origin = hop["source_s"]
        tolerance = WINDOW_S / 2
        first = bisect_left(origins, origin - tolerance)
        last = bisect_right(origins, origin + tolerance)
        for heard in by_source[first:last]:
            source_s = max(origin, heard["source_s"])
            capture_s = hop["observed_s"] + source_s - origin
            playback_s = heard["observed_s"] + source_s - heard["source_s"]
            if capture_s > playback_s or heard["age_ms"] < old_audio_ms:
                continue
            result.append({"source_s": round(source_s, 6), "captured_s": round(capture_s, 6),
                           "played_s": round(playback_s, 6), "age_at_capture_ms": hop["age_ms"],
                           "age_at_playback_ms": heard["age_ms"]})
    return sorted(result, key=lambda row: -row["age_at_playback_ms"])[:20]
