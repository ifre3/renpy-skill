"""免检白名单的单一出处：探测、解析、命中判断。

白名单回答一个问题：「这个词**本来就该保留原文**，不是漏翻」。
刻意保留英文的人名（AfterDark 的 Autumn）、外文专名（Sumu）、拟声词
（koikatsu）都属此类；不豁免就会在三个地方各报一次误报：

- checks/tl_check.py       术语未保留检查
- names/make_glossary.py   未翻译报告
- checks/tl_check.py        未翻译豁免与硬保留判据
- names/make_glossary.py      术语候选抽取（跳过刻意保留不译词）

两条路，别混用：

- **词级**（本文件上半部）：`dst=保留原文` 的术语表词条、`.cache/glossary_allowlist.*`
  清单。需要**人裁决**——哪些名字/拟声词不译是作品口径问题。
- **行级**（``is_hard_preserve``）：hex / base64 / URL / 路径 / 命令 / 编号这类
  **不是语言**的内容。不需要裁决——把它们译成中文就是错的，所以由内容直接判定。
  玩家要自己解码的谜题彩蛋也走这条：正文零提示，连括注都不能加。

文件约定（相对项目根，自动探测优先级 scene 前→后）::

    .cache/glossary_allowlist.json    数组 / {"src": [...]} / {"allow": [...]}
    .cache/glossary_allowlist.jsonl   每行一个字符串或 {"src": "..."}
    .cache/glossary_allowlist.txt     每行一个词，# 开头为注释

纯标准库；文件损坏/读不出返回空集，由调用方决定是否警告（不 fail-closed，
因为白名单是「减免」不是「门槛」）。
"""

import json
import re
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


# ---------------------------------------------------------------------------
# 行级：硬保留（hex / base64 / URL / 路径 / 命令 / 编号）
# ---------------------------------------------------------------------------
#: 单个 token 命中即算「非自然语言」。刻意保守：宁可漏判（退回报未翻译），
#: 也不要把英文短句误豁免成漏翻——误豁免是静默的，误报只有噪音。
HARD_TOKEN_RES = (
    re.compile(r"0[xX][0-9A-Fa-f]+$"),              # 0x4E2D 字面量
    re.compile(r"(?=[0-9A-Fa-f]*\d)[0-9A-Fa-f]{8,}$"),  # 裸 hex 串；须含数字才能排除
                                                        # decade/deadbeef 这类纯字母英文词
    re.compile(r"[A-Za-z0-9+/]{12,}={1,2}$"),       # base64（带 = 填充；英文词不会以 = 结尾）
    re.compile(                                      # base64（无填充：长度 16+ 且数字/大/小写俱全）
        r"(?=[^\s]*\d)(?=[^\s]*[A-Z])(?=[^\s]*[a-z])[A-Za-z0-9+/]{16,}$"
    ),
    re.compile(r"(?:https?|ftp)://\S+$", re.I),     # 完整 URL
    re.compile(r"(?:www\.)\S+$", re.I),             # 省协议的网址
    re.compile(
        r"\S+\.(?:rpy|rpym|rpyc|txt|json|jsonl|csv|ini|log|png|jpe?g|webp"
        r"|ogg|opus|mp3|wav|webm|mp4|ttf|otf|zip|exe|dll|sav)$",
        re.I,
    ),                                              # 带已知扩展名的文件名
    re.compile(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}"
        r"-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
    ),                                              # UUID
    re.compile(r"(?:[A-Za-z]:[\\/]|/|\.{1,2}[\\/])\S*$"),  # 绝对/相对路径
    re.compile(r"\S+(?:[\\/]\S+){2,}$"),            # 3 段以上路径（and/or 只有 1 段，不中）
)

#: 整行判定的 token 边界上可以剥掉的标点（剥完为空 token 直接跳过）
_TOKEN_EDGE = "，。、；：！？…—,.;:!?\"'“”‘’()（）[]【】<>《》-–_/\\|"


def strip_markup(text):
    """剥掉 Ren'Py 文本标签 `{…}`、插值 `[x]`、转义 `[[`，只留自然文本。"""
    s = re.sub(r"\{[^{}]*\}", "", text or "")
    s = re.sub(r"\[\[[^\]]*\]\]", "", s)
    return re.sub(r"\[[^\]]*\]", "", s)


def is_hard_preserve(text):
    """整行是否由非自然语言构成（hex / URL / 路径 / 命令 / 编号）。

    判据是**整行**：剥掉标签与插值后，每个 token 要么是纯数字符号，要么命中
    ``HARD_TOKEN_RES``，且至少命中一个。夹了自然语言词（中文或英文单词）就
    返回 False——那种行要人看，不能自动免检。

    用途：译文与原文完全相同、又含拉丁字母时，`tl_check` 会报「未翻译」。
    `0x4E2D`、`https://…`、`game/tl/schinese` 这类内容照抄是**正解**，报出来
    是噪音，还会怂恿人去「翻译」它。
    """
    core = strip_markup(text).strip()
    if not core:
        return False
    hit = False
    for tok in core.split():
        tok = tok.strip(_TOKEN_EDGE)
        if not tok:
            continue
        if re.fullmatch(r"[\d\W]+", tok):   # 纯数字/纯符号不构成语言证据
            continue
        if not tok.isascii():               # 含汉字/假名/全角标点 = 自然语言，不自动免检
            return False
        if any(rx.fullmatch(tok) for rx in HARD_TOKEN_RES):
            hit = True
            continue
        return False
    return hit
