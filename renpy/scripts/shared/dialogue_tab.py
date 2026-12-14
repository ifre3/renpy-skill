# -*- coding: utf-8 -*-
"""dialogue.tab 交叉验证：用官方对白清单当权威口径，检查 tl 里有没有缺块。

## 为什么信它（2026-12-14）

`renpy.py <项目> dialogue <lang>` 由引擎自己遍历脚本产出 `dialogue.tab`，
列固定为 `Identifier / Character / Dialogue / Filename / Line Number / Ren'Py Script`。
第一列 `Identifier` 就是 translate 块 id（`start_496d9b91` 这种），与
`game/tl/<lang>/*.rpy` 的块头一一对应——这是引擎内部的同一份编号，不是猜的。

本 skill 的 `untranslated` / `tlcheck` 只看**已经存在的** tl 块，所以「源脚本里
有这句、tl 里连块都没有」这一类缺口它们看不见（`tlcoverage` 只判文件级）。
拿 tab 做交叉验证正好补这一段：清单有、块缺失 = 整句没进翻译流程。

## 边界

- 只读，不生成 tab（生成要跑游戏初始化，得 SDK 或游戏自带引擎）。
- tab **可能过期**：它反映的是生成那一刻的脚本。源文改过就会误报「缺块」，
  所以结论只当线索，重生成再判。
- `--strings` 导出的 tab 第一列为空（不是块 id），这里直接跳过，只认对白行。
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Set, Tuple

#: 表头首列（用来识别并跳过表头，而不是按行号硬跳）
HEADER_FIRST_FIELD = "Identifier"

#: `translate <lang> <id>:` 的块头。id 是 ASCII 标识符；`strings` / `python` /
#: `style` 是语句名不是块 id，收集时排除。
_TL_HEADER_RE = re.compile(r"^\s*translate\s+([A-Za-z_][\w-]*)\s+([\w.]+)\s*:")
_NON_BLOCK_IDS = {"strings", "python", "style"}


@dataclass(frozen=True)
class TabEntry:
    """dialogue.tab 的一行（只保留用得上的列）。"""

    identifier: str
    character: str
    dialogue: str
    filename: str
    line: str

    def where(self):
        return f"{self.filename}:{self.line}" if self.filename else self.line


def _unescape(field: str) -> str:
    """还原 tab 写出时的转义（`\\\\` → `\\`，`\\t` → 制表符，`\\n` → 换行）。"""
    out = []
    i = 0
    while i < len(field):
        ch = field[i]
        if ch == "\\" and i + 1 < len(field):
            nxt = field[i + 1]
            if nxt == "\\":
                out.append("\\")
                i += 2
                continue
            if nxt == "t":
                out.append("\t")
                i += 2
                continue
            if nxt == "n":
                out.append("\n")
                i += 2
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def load_tab(path) -> List[TabEntry]:
    """读 dialogue.tab。跳过表头与「第一列为空」的 strings 行。

    缺列的行按宽松处理：只有 id 也算一条（其余列留空），这样半截截断的 tab
    不会整份失效。
    """
    path = Path(path)
    entries: List[TabEntry] = []
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        for raw in f:
            raw = raw.rstrip("\n").rstrip("\r")
            if not raw.strip():
                continue
            fields = raw.split("\t", 5)
            if fields and fields[0].strip() == HEADER_FIRST_FIELD:
                continue
            identifier = fields[0].strip()
            if not identifier:
                continue
            padded = fields + [""] * (5 - len(fields))
            entries.append(
                TabEntry(
                    identifier=identifier,
                    character=_unescape(padded[1]),
                    dialogue=_unescape(padded[2]),
                    filename=padded[3],
                    line=padded[4],
                )
            )
    return entries


def default_tab_path(tl_dir) -> Optional[Path]:
    """`game/tl/<lang>` → `<项目根>/dialogue.tab`（存在才返回）。

    basedir 是 `game/` 的上一级，所以从 tl 目录往上三层。
    """
    tl_dir = Path(tl_dir)
    parents = tl_dir.parents
    if len(parents) < 3:
        return None
    tab = parents[2] / "dialogue.tab"
    return tab if tab.is_file() else None


def collect_block_ids(tl_dir) -> Set[str]:
    """扫 tl 目录下 `.rpy` 的 `translate <lang> <id>:` 块头，收集块 id 集合。"""
    ids: Set[str] = set()
    tl_dir = Path(tl_dir)
    if not tl_dir.is_dir():
        return ids
    for dirpath, dirnames, filenames in os.walk(tl_dir):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and not d.startswith("_")]
        for fn in filenames:
            if not fn.endswith(".rpy"):
                continue
            try:
                with open(Path(dirpath) / fn, "r", encoding="utf-8-sig",
                          errors="replace") as f:
                    for line in f:
                        m = _TL_HEADER_RE.match(line)
                        if m and m.group(2) not in _NON_BLOCK_IDS:
                            ids.add(m.group(2))
            except OSError:
                continue
    return ids


def cross_check(entries, block_ids) -> Tuple[int, List[TabEntry]]:
    """清单条目里，哪些在 tl 有对应块、哪些没有。返回 `(covered, missing)`。"""
    covered = 0
    missing: List[TabEntry] = []
    seen: Set[str] = set()
    for e in entries:
        if e.identifier in seen:
            continue
        seen.add(e.identifier)
        if e.identifier in block_ids:
            covered += 1
        else:
            missing.append(e)
    return covered, missing


def summarize(entries, block_ids, limit=15) -> Tuple[str, int]:
    """给人读的一段摘要。返回 `(文本, 缺块数)`；缺块数用于调用方决定是否提示。

    只读、不抛异常：tab 不可读时返回空串让调用方静默跳过。
    """
    covered, missing = cross_check(entries, block_ids)
    lines = [
        f"对白清单交叉验证（dialogue.tab）：清单 {len(entries)} 条，"
        f"tl 已有对应块 {covered}，缺块 {len(missing)}"
    ]
    if missing:
        lines.append("  * 以下 id 在清单里有、tl 里没有块（整句没进翻译流程）：")
        for e in missing[:limit]:
            text = e.dialogue.replace("\n", " ").strip()
            if len(text) > 60:
                text = text[:60] + "..."
            lines.append(f"    - {e.identifier}  {e.where()}  [{text}]")
        if len(missing) > limit:
            lines.append(f"    ……另有 {len(missing) - limit} 条")
        lines.append("  注：tab 反映生成那一刻的脚本；源文改过会误报缺块，"
                     "用 `renpy.py <项目> dialogue <lang>` 重生成再判。")
    return "\n".join(lines), len(missing)
