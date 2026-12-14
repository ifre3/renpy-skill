# -*- coding: utf-8 -*-
"""脚本清单与数量统计的单一生成器（读者只有 AI，所以不手写目录树）。

为什么（2026-12-12）：过去「新增脚本」要在五处登记——scripts/README 目录树、
分组 README 子命令表、tool_registry、CHANGELOG、测试清单。五处里没有一处是
AI 真正会查的：AI 要的是「有什么工具、叫什么、干什么」，而这三件事在磁盘和
注册表里已经全有了。手抄的副本只会漂，不会增值。

现在：唯一出处 = 磁盘上的 .py + 门面注册表；`scripts/INDEX.md` 由本模块生成，
测试比对「重新生成 == 磁盘上的文件」，所以漏跑一次 `docs --write` 就会红，
而不再需要有人记得改五个地方。

数量（子命令数 / all 项数 / 用例数）一律不写进文档——它们随时在变，写一次就
多一个漂移点。要看就现算：

    python renpy-tools-cli.py docs            # 数量 + INDEX.md 是否最新
    python renpy-tools-cli.py docs --write    # 重新生成 INDEX.md
    python renpy-tools-cli.py docs --json     # 机器可读

用法::

    python renpy-tools-cli.py docs [--write] [--json]
"""

import argparse
import ast
import json
import os
import re
import sys
import warnings

_HERE = os.path.dirname(os.path.abspath(__file__))          # scripts/shared
_TOOLS = os.path.dirname(_HERE)                            # scripts
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import tool_registry as REG  # noqa: E402

INDEX_NAME = "INDEX.md"
_INDEX_PATH = os.path.join(_TOOLS, INDEX_NAME)
_REFS_DIR = os.path.join(os.path.dirname(_TOOLS), "references")

#: 分组标题。顺序 = 阅读顺序：入口 → 能力 → 库 → 测试。
GROUP_ORDER = ("", "sdk", "checks", "translate", "polish", "names", "linear",
               "setup", "shared", "tests")
GROUP_TITLES = {
    "": "顶层入口",
    "sdk": "SDK 封装（需 Ren'Py SDK）",
    "checks": "只读检查器",
    "translate": "翻译写入与修补",
    "polish": "译文润色管线",
    "names": "人名与术语表",
    "linear": "剧情线性模式",
    "setup": "项目适配（写入类）",
    "shared": "共享模块（库，无 CLI）",
    "tests": "契约测试（unittest）",
}


def _iter_py():
    """磁盘上的 .py，相对 scripts/ 的 posix 路径，按路径排序。"""
    out = []
    for root, dirs, files in os.walk(_TOOLS):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        for name in sorted(files):
            if name.endswith(".py"):
                rel = os.path.relpath(os.path.join(root, name), _TOOLS)
                out.append(rel.replace(os.sep, "/"))
    return sorted(out)


def _parse(src):
    """ast.parse，但把源文件自身的 SyntaxWarning（如无效转义）压掉。"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        return ast.parse(src)


def _first_doc_line(rel):
    """模块 docstring 第一行；没有就返回空串（不执行脚本，只解析）。"""
    path = os.path.join(_TOOLS, *rel.split("/"))
    try:
        with open(path, encoding="utf-8") as fh:
            tree = _parse(fh.read())
    except (OSError, SyntaxError):
        return ""
    doc = ast.get_docstring(tree) or ""
    for line in doc.strip().splitlines():
        line = line.strip()
        if line:
            # 计数不进口径：docstring 里的「（9 用例）」只属于那一刻，抄进
            # INDEX.md 就是一个新漂移点（现算看 `docs --stats`）。
            return re.sub(r"\s*[（(]?\d+\s*用例[）)]?", "", line).strip()
    return ""


def _has_checker(rel):
    """模块顶层是否赋值 `CHECKER`（检查器契约，见 base_checker.py）。"""
    path = os.path.join(_TOOLS, *rel.split("/"))
    try:
        with open(path, encoding="utf-8") as fh:
            tree = _parse(fh.read())
    except (OSError, SyntaxError):
        return False
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(getattr(t, "id", None) == "CHECKER" for t in node.targets):
                return True
    return False


def _cli_names():
    """注册表反查：脚本相对路径 → 门面子命令名列表。"""
    out = {}
    for name, rel in REG.TOOL_SCRIPTS.items():
        key = rel.replace(os.sep, "/")
        out.setdefault(key, []).append(name)
    return {k: sorted(v) for k, v in out.items()}


def _cell(text):
    """Markdown 表格单元：`|` 会打断表格，换行压成空格。"""
    return text.replace("|", "\\|").replace("\n", " ").strip()


def render():
    """生成 INDEX.md 全文。纯函数式：同样输入永远同样输出。"""
    cli = _cli_names()
    groups = {}
    for rel in _iter_py():
        group = rel.split("/", 1)[0] if "/" in rel else ""
        groups.setdefault(group, []).append(rel)

    lines = [
        "# scripts/ 索引（自动生成，勿手改）",
        "",
        "> 生成：`python renpy-tools-cli.py docs --write`　·　"
        "数量：`python renpy-tools-cli.py docs`　·　"
        "子命令：`python renpy-tools-cli.py list`",
        "> 一致性由 `tests/test_repo_consistency.py` 比对：手改或新增脚本后不重新生成都会红。",
        "> 数量（子命令/检查项/用例）刻意不写在这里——现算，不抄。",
        "",
    ]

    ordered = [g for g in GROUP_ORDER if g in groups]
    ordered += sorted(g for g in groups if g not in GROUP_ORDER)
    for group in ordered:
        title = GROUP_TITLES.get(group, group)
        lines.append(f"## {group}/ — {title}" if group else f"## {title}")
        lines.append("")
        lines.append("| 文件 | 用途 | CLI |")
        lines.append("|------|------|-----|")
        for rel in groups[group]:
            name = rel.split("/", 1)[1] if "/" in rel else rel
            flags = []
            if _has_checker(rel):
                flags.append("检查器")
            if rel.startswith("tests/"):
                flags.append("测试")
            purpose = _first_doc_line(rel) or "（无 docstring）"
            if flags:
                purpose = f"{purpose}（{'/'.join(flags)}）"
            names = cli.get(rel, [])
            lines.append("| `{}` | {} | {} |".format(
                _cell(name), _cell(purpose), ", ".join(f"`{n}`" for n in names) or "—"))
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def stats():
    """现算数量。测试用例只发现不执行（discover + countTestCases）。"""
    import unittest

    tests_dir = os.path.join(_TOOLS, "tests")
    suite = unittest.defaultTestLoader.discover(start_dir=tests_dir,
                                                top_level_dir=tests_dir)
    refs = [f for f in os.listdir(_REFS_DIR)
            if f.endswith(".md") and f != "README.md"] if os.path.isdir(_REFS_DIR) else []
    py = _iter_py()
    return {
        "scripts": len(py),
        "groups": len({p.split("/", 1)[0] for p in py if "/" in p}),
        "subcommands": len(REG.TOOL_SCRIPTS),
        "all_checks": len(REG.ALL_GROUP),
        "checkers": len(REG.CHECKER_NAMES),
        "references": len(refs),
        "test_modules": len([p for p in py if p.startswith("tests/test_")]),
        "test_cases": suite.countTestCases(),
    }


def is_fresh():
    """磁盘上的 INDEX.md 是否等于重新生成的结果。"""
    if not os.path.isfile(_INDEX_PATH):
        return False
    with open(_INDEX_PATH, encoding="utf-8") as fh:
        return fh.read() == render()


def write():
    """写 INDEX.md（原子替换，避免中断留半个文件）。"""
    text = render()
    tmp = _INDEX_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, _INDEX_PATH)
    return _INDEX_PATH


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="renpy-tools-cli.py docs",
        description="生成/核对 scripts/INDEX.md，并现算数量统计（不写进文档）",
    )
    ap.add_argument("--write", action="store_true", help="重新生成 scripts/INDEX.md")
    ap.add_argument("--json", action="store_true", help="数量以 JSON 输出")
    args = ap.parse_args(argv)

    if args.write:
        print(f"[OK] 已生成 {write()}")

    counts = stats()
    if args.json:
        print(json.dumps(counts, ensure_ascii=False, indent=2))
        return 0

    print(f"脚本 {counts['scripts']} 个 / 分组 {counts['groups']} 个"
          f"；门面子命令 {counts['subcommands']} 个，其中检查器 {counts['checkers']} 个"
          f"（all 覆盖 {counts['all_checks']} 项）")
    print(f"references {counts['references']} 篇"
          f"；测试 {counts['test_modules']} 个模块 / {counts['test_cases']} 用例")
    if not args.write:
        print("INDEX.md：" + ("最新" if is_fresh() else "已过期——跑 `docs --write`"))
    return 0


if __name__ == "__main__":
    sys.exit(main())