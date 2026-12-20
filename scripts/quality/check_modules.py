#!/usr/bin/env python3
"""检查实际导入关系以及已安装 wheel 中的工具代码、页面和资源。"""

import argparse
import ast
from collections import defaultdict
from graphlib import CycleError, TopologicalSorter
from importlib.util import resolve_name
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src"
PACKAGE = SOURCE / "voice_tools"


def modules():
    for folder, base in ((PACKAGE, SOURCE), (ROOT / "tests", ROOT)):
        for file in sorted(folder.rglob("*.py")):
            if "node_modules" in file.parts:
                continue
            name = ".".join(file.relative_to(base).with_suffix("").parts)
            yield name.removesuffix(".__init__"), file


def imports(name, file, files):
    parent = name if file.name == "__init__.py" else name.rpartition(".")[0]
    for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"), filename=str(file))):
        if isinstance(node, ast.Import):
            targets = [item.name for item in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = resolve_name("." * node.level + (node.module or ""), parent)
            targets = []
            for item in node.names:
                child = f"{module}.{item.name}"
                targets.append(child if child in files else module)
        else:
            continue
        for target in targets:
            if target != name and target in files:
                yield target, node.lineno


def area(name):
    return ".".join(name.split(".")[:3 if name.startswith("voice_tools.tools.") else 2])


def check_graphs(files):
    code, areas = defaultdict(set), defaultdict(set)
    for name, file in files.items():
        for target, line in imports(name, file, files):
            if target.startswith("tests.") and files[target].stem.startswith("test_"):
                raise SystemExit(f"{file}:{line} 引用了测试用例 {target}，请提取独立夹具")
            if not name.startswith("voice_tools."):
                continue
            if target.startswith("tests.") or (name.startswith(("voice_tools.core.", "voice_tools.audio."))
                                               and target.startswith("voice_tools.tools.")):
                raise SystemExit(f"{file}:{line} 不应依赖 {target}")
            code[name].add(target)
            if area(name) != area(target):
                areas[area(name)].add(area(target))
    for label, graph in (("模块", code), ("工具或公共层", areas)):
        try:
            TopologicalSorter(graph).prepare()
        except CycleError as error:
            raise SystemExit(f"{label}循环依赖 " + " → ".join(error.args[1])) from None
    print(f"已解析 {len(files)} 个源码与测试模块，未发现静态循环或测试用例互引")


def check_package(installed):
    if (installed / "voice_tools").resolve() == PACKAGE.resolve():
        raise SystemExit("请提供安装目录，不能用源码代替已安装的 wheel")
    count = 0
    for file in PACKAGE.rglob("*"):
        if not file.is_file() or file.suffix not in {".py", ".js", ".css", ".html", ".json", ".txt", ".patch"}:
            continue
        relative = file.relative_to(SOURCE)
        shipped = installed / relative
        if not shipped.is_file() or shipped.read_bytes() != file.read_bytes():
            raise SystemExit(f"安装包缺少文件或内容不符 {relative}")
        count += 1
    print(f"安装包与源码中的 {count} 份代码、页面及配套资源一致")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-root", type=Path, help="check_review.py 输出中的 package 目录")
    args = parser.parse_args()
    check_graphs(dict(modules()))
    if args.package_root:
        check_package(args.package_root)
