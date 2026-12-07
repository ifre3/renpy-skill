"""免检白名单的单一出处：探测、解析、命中判断。

白名单回答一个问题：「这个词**本来就该保留原文**，不是漏翻」。
刻意保留英文的人名（AfterDark 的 Autumn）、外文专名（Sumu）、拟声词
（koikatsu）都属此类；不豁免就会在三个地方各报一次误报：

- checks/tl_check.py       术语未保留检查
- names/make_glossary.py   未翻译报告
- polish/screen_quality.py 外文残留
- polish/plan_batches.py   Tier 分类（刻意保留项被升级成 Tier B）

文件约定（相对项目根，自动探测优先级 scene 前→后）::

    .cache/glossary_allowlist.json    数组 / {"src": [...]} / {"allow": [...]}
    .cache/glossary_allowlist.jsonl   每行一个字符串或 {"src": "..."}
    .cache/glossary_allowlist.txt     每行一个词，# 开头为注释

纯标准库；文件损坏/读不出返回空集，由调用方决定是否警告（不 fail-closed，
因为白名单是「减免」不是「门槛」）。
"""

import json
from pathlib import Path

#: `dst` 写这些值时，词条语义是「译文应保留 src 原样」而不是「译成某个名字」。
KEEP_DIRECTIVES = frozenset(
    {
        "保留原文",
        "保留原样",
        "保持原文",
        "保持原样",
        "原文保留",
        "保留",
        "不翻译",
        "不译",
        "不译出",
        "keep",
        "keep original",
        "keep as is",
        "keep_original",
        "keep english",
        "keep in english",
        "keep source",
    }
)

#: 白名单自动探测路径（相对项目根）
ALLOWLIST_REL = (
    ".cache/glossary_allowlist.json",
    ".cache/glossary_allowlist.jsonl",
    ".cache/glossary_allowlist.txt",
)

_ALLOW_KEYS = ("src", "source", "原文", "terms", "allow", "words")


def normalize(text):
    """命中比较用的归一形式：去首尾空白 + 折叠内部空白 + 小写。"""
    return " ".join((text or "").split()).lower()


def is_keep_directive(dst):
    """`dst` 是否是「保留原文」类指示词（而非某个具体译名）。"""
    return normalize(dst) in KEEP_DIRECTIVES


def _allowlist_values(obj):
    """从任意 JSON 形状里取出词条（数组 / 对象 / 字符串逐层下钻）。"""
    out = []
    if isinstance(obj, str):
        if obj.strip():
            out.append(obj.strip())
    elif isinstance(obj, dict):
        for key in _ALLOW_KEYS:
            if key in obj:
                out.extend(_allowlist_values(obj[key]))
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            out.extend(_allowlist_values(item))
    return out


def load_allowlist(path):
    """读白名单文件 → set(原词)（不归一）。坏文件返回空集。"""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8-sig")
    except OSError:
        return set()
    suffix = p.suffix.lower()
    if suffix == ".json":
        try:
            return {v for v in _allowlist_values(json.loads(text)) if v}
        except ValueError:
            return set()
    if suffix == ".jsonl":
        values = []
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            try:
                values.extend(_allowlist_values(json.loads(line)))
            except ValueError:
                values.append(line)  # 裸词一行也算
        return {v for v in values if v}
    # .txt：一行一个词，# 注释
    return {
        line.strip()
        for line in text.splitlines()
        if line.strip() and not line.strip().startswith("#")
    }


def find_allowlist_file(*dirs):
    """在给定目录里探测白名单，返回第一个命中的 Path；没有返回 None。"""
    for d in dirs:
        if not d:
            continue
        base = Path(d)
        if not base.is_dir():
            continue
        for rel in ALLOWLIST_REL:
            cand = base / rel
            if cand.is_file():
                return cand
    return None


def load_allowlist_set(*dirs_or_files):
    """探测并加载 → (归一后的小写 set, 命中的路径 or None)。

    参数可以是目录（按 ALLOWLIST_REL 探测）或直接的文件路径。
    """
    seen = set()
    for item in dirs_or_files:
        if not item:
            continue
        p = Path(item)
        if p.is_file():
            seen |= {normalize(v) for v in load_allowlist(p) if v}
    path = find_allowlist_file(*[d for d in dirs_or_files if d and Path(d).is_dir()])
    if path is not None:
        seen |= {normalize(v) for v in load_allowlist(path) if v}
    return {v for v in seen if v}, path


def is_allowed(text, allow):
    """`text` 是否在归一后的白名单里（allow 须来自 load_allowlist_set）。"""
    if not allow or not text:
        return False
    return normalize(text) in allow
