"""用固定旧版命令生成输入，比较两个独立安装包的实际质检结果。"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def install(wheel, directory):
    subprocess.run([sys.executable, '-m', 'pip', 'install', '--disable-pip-version-check',
                    '--no-index', '--no-deps', '--target', directory, wheel], check=True)
    entry = directory / 'bin/voice-tools'
    require(entry.is_file(), f'{wheel.name} 没有安装 CLI')
    return entry


def invoke(entry, cwd, *args):
    # 不从当前源码或开发者 editable 安装加载其他版本。
    env = dict(os.environ, PYTHONPATH=str(entry.parents[1]), PYTHONNOUSERSITE='1')
    subprocess.run([sys.executable, entry, 'qa', *args], cwd=cwd, env=env,
                   check=True, timeout=180)


def read_results(root, version):
    path = root / 'results.jsonl'
    rows = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    require(len(rows) == 20, f'{version} 结果应为 20 行，实际 {len(rows)}')
    for row in rows:
        require(row.pop('tool_version') == version, f'{version} 加载到了错误版本')
    with (root / 'summary.csv').open(encoding='utf-8-sig', newline='') as stream:
        summary = list(csv.DictReader(stream))
    require(len(summary) == 20 and not any(r['error'] for r in summary), f'{version} 质检失败或漏行')
    require(sum(int(r['candidates']) for r in summary) == 11, f'{version} 候选数量变化')
    return rows


def exports(root):
    files = [root / 'summary.csv', root / 'review.csv', *sorted((root / 'audio').glob('*.wav'))]
    require(len(files) > 2, '缺少导出音频')
    return {str(f.relative_to(root)): digest(f) for f in files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--previous', type=Path, required=True, help='固定基线 wheel')
    parser.add_argument('--candidate', type=Path, required=True, help='待交付 wheel')
    parser.add_argument('--out', type=Path, required=True, help='新建证据目录')
    args = parser.parse_args()
    old, new = args.previous.resolve(), args.candidate.resolve()
    require(old.name.startswith('voice_tools-0.23.3-'), '基线必须是 0.23.3 wheel')
    require(new.name.startswith('voice_tools-') and new.name.endswith('.whl'), '候选必须是 wheel')
    version = new.name.split('-')[1]
    require(version != '0.23.3', '不得用基线代替候选')
    root = args.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    previous = install(old, root / 'previous')
    candidate = install(new, root / 'candidate')
    invoke(previous, root, 'generate', '--out', 'data')
    inputs = {p.name: digest(p) for p in sorted((root / 'data').iterdir())}
    require(len([name for name in inputs if name.endswith('.wav')]) == 20, '合成输入不完整')
    for entry, name in [(previous, 'before'), (candidate, 'after')]:
        invoke(entry, root, 'analyze', 'data', '--out', name, '--include-audio')
        require(inputs == {p.name: digest(p) for p in (root / 'data').iterdir()}, f'{name} 修改了输入')
    before, after = root / 'before', root / 'after'
    require(read_results(before, '0.23.3') == read_results(after, version), '逐行质检结果不同')
    hashes = exports(before)
    require(hashes == exports(after), '汇总、复核 CSV 或导出音频不一致')
    evidence = {
        'wheels': {p.name: digest(p) for p in (old, new)},
        'inputs': inputs, 'exports': hashes, 'results': {
            key: digest(root / key / 'results.jsonl') for key in ('before', 'after')},
        'compared_rows': 20, 'ignored_fields': ['tool_version'],
        'commands': ['qa generate --out data', 'qa analyze data --out <before|after> --include-audio']
    }
    (root / 'verification.json').write_text(json.dumps(evidence, indent=2) + '\n', encoding='utf-8')
    print(f'0.23.3 → {version}，20 份合成录音的结果、导出表格和音频一致')


if __name__ == '__main__':
    main()
