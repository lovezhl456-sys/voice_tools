"""检测与录音质检共用的 WAV 输入目录展开、去重和排序。"""
from pathlib import Path


def discover(inputs):
    paths = set()
    for raw in inputs:
        path = Path(raw)
        if not path.exists():
            raise ValueError(f"输入不存在：{path}")
        if path.is_dir():
            paths.update(p.resolve() for p in path.rglob("*") if p.is_file() and p.suffix.lower() == ".wav")
        elif path.suffix.lower() == ".wav":
            paths.add(path.resolve())
        else:
            raise ValueError(f"目前仅接收 PCM16 WAV：{path}")
    if not paths:
        raise ValueError("未找到 WAV 文件")
    return sorted(paths)
