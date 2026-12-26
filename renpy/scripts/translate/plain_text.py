#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plain_text.py — autotranslate 纯文本模式的内部辅助函数。

职责边界（模型只做纯文本翻译，其余全由脚本完成）：
- 模型输入：user 消息只含待翻纯文本行（{...} 格式标签原样保留；[...] 变量与换行转义由
  protect_rpy_tags 换成 {{Pn}} 占位）；
  本批命中的术语提示只追加在 system prompt 末尾，绝不混进待翻正文行。
- 模型输出：一行译文对应一行原文；脚本负责去代码块/空行/整批连续编号、
  行数对齐校验（不齐交上层二分拆批）、占位符容错还原。
"""

from __future__ import annotations

import re
from functools import lru_cache

# 超简纯文本提示词：只规定「语用语境自然 + 一行对一行 + 不增改标签」。
# 刻意不举 {i}/{color}/{s} 等具体标签例子——1.8B 模型会被示例带偏、给原文
# 没有对应标签的句子硬加 {color=...} 或合并相邻的成对标签。
# 不加行内说话人前缀（实测会把模型带成 {line} 幻觉标签、回显人名或漏行）。
PLAIN_TEXT_SYSTEM_PROMPT = (
    "把{source}游戏台词译成贴合语境、自然地道的{target}，一行对一行，不加序号或解释。"
    "只把原文里已有的花括号标签和 {{{{P1}}}} 变量占位原样照抄（包住对应意思），"
    "别加原文没有的标签。"
)

_KEEP_VALUES = ("保留原文", "保留原样", "keep", "keep original")


@lru_cache(maxsize=8192)
def _term_hint_re(src: str):
    return re.compile(r"\b" + re.escape(src) + r"\b", re.IGNORECASE)


def build_plain_system_prompt(source: str, target: str) -> str:
    return PLAIN_TEXT_SYSTEM_PROMPT.format(source=source, target=target)


def match_batch_terms(texts, glossary, max_terms=30):
    """返回本批命中的术语映射 dict（保持原 glossary 顺序，按词长降序稳定排列）。

    只在匹配到时才提示：没在本批原文中出现的词绝不发给模型。
    大小写不敏感匹配英文词边界，但查提示时以 glossary 原始 key 为准。
    """
    if not glossary:
        return {}
    joined = "\n".join(t for t in texts if t)
    if not joined:
        return {}
    hits = [
        src for src in glossary
        if src and _term_hint_re(src).search(joined)
    ]
    # 长词优先（如 Cool Dude Jude 在 Cool 之前），同长保持原顺序，截断防爆。
    order = {src: i for i, src in enumerate(glossary)}
    hits.sort(key=lambda s: (-len(s), order[s]))
    return {src: glossary[src] for src in hits[:max_terms]}


def append_term_hints(system_prompt: str, batch_terms: dict) -> str:
    """把本批命中的术语映射拼到 system prompt 末尾（不动 user 正文行）。"""
    if not batch_terms:
        return system_prompt
    lines = [system_prompt, "", "【本批专名译法】以下词若在句中出现，请使用指定译法："]
    for src, dst in batch_terms.items():
        if str(dst).strip().lower() in _KEEP_VALUES or dst in ("保留原文", "保留原样"):
            lines.append(f"- {src}：保留原文不译，原样写 {src}")
        else:
            lines.append(f"- {src} → {dst}")
    return "\n".join(lines)


def clean_plain_lines(text: str) -> list[str]:
    """去掉首尾空白、代码块围栏与纯分隔线，返回非空行列表（不剥编号）。"""
    if not text:
        return []
    s = text.strip()
    # 若整段被 ```...``` 包住，去掉首尾围栏行
    if s.startswith("```"):
        raw_lines = s.splitlines()
        raw_lines = raw_lines[1:]
        if raw_lines and raw_lines[-1].strip() == "```":
            raw_lines = raw_lines[:-1]
        s = "\n".join(raw_lines)
    out = []
    for line in s.splitlines():
        line = line.strip()
        if not line:
            continue
        if re.fullmatch(r"[-—=]{3,}", line):
            continue
        out.append(line)
    return out


_NUM_PREFIX_RE = re.compile(r"^(\d{1,3})\s*[\.、:：\)]\s*(.+)$")


def try_strip_numbering(lines: list[str]):
    """仅当所有行都带 1..N 或 0..N-1 连续编号前缀时才剥掉，否则返回 None。"""
    n = len(lines)
    if n == 0:
        return None
    bodies = []
    nums = []
    for line in lines:
        m = _NUM_PREFIX_RE.match(line)
        if not m:
            return None
        nums.append(int(m.group(1)))
        bodies.append(m.group(2).strip())
    if nums == list(range(1, n + 1)) or nums == list(range(0, n)):
        return bodies
    return None


def parse_plain_response(text: str, expected: int):
    """解析纯文本批次输出；行数与 expected 不一致时返回 None（交上层二分重试）。

    全批带 1..N 连续编号前缀时先剥编号（即使行数刚好相等，避免序号混进译文）。
    """
    if expected <= 0:
        return None
    lines = clean_plain_lines(text)
    numbered = try_strip_numbering(lines)
    if numbered is not None:
        lines = numbered
    return lines if len(lines) == expected else None


_PLACEHOLDER_LOOSE_RE = re.compile(r"\{\{?\s*(P\d+)\s*\}?\}", re.IGNORECASE)
_BRACKET_PLACEHOLDER_RE = re.compile(r"\[\s*(P\d+|\d+)\s*\]", re.IGNORECASE)


def normalize_placeholders(text: str, placeholder_map: dict) -> str:
    """把模型偶发写歪的占位（{P1}、{p1}、[P1]、[1]）规范回标准 {{P1}}。

    - 花括号幻觉占位（如 pmap 里没有的 {P9}、{P99}）直接剔除，pmap 为空也清；
    - 方括号兜底（用户允许必要时用 [n]）：只有对应 ``Pn`` 确实在 pmap 里才转回 {{Pn}}；
      pmap 里没有的 ``[数字]`` 原样保留（可能是原文正文里的序号），``[P9]`` 幻觉则清掉；
      变量的最终数量守恒仍由 validate_translation 把关（多吐会报新增变量）。
    """
    if not text:
        return text
    upper_keys = {k.upper(): k for k in (placeholder_map or {})}

    def _sub_curly(m):
        key = upper_keys.get(m.group(1).upper())
        return "{{" + key + "}}" if key else ""

    text = _PLACEHOLDER_LOOSE_RE.sub(_sub_curly, text)

    def _sub_bracket(m):
        raw = m.group(1).upper()
        if raw.startswith("P"):
            digits = raw[1:]
        else:
            digits = raw
        canonical = upper_keys.get("P" + str(int(digits)))
        if canonical:
            return "{{" + canonical + "}}"
        # [P9] 不在 pmap 中视为幻觉清掉；纯数字 [9] 不在 pmap 中原样保留正文
        return "" if raw.startswith("P") else m.group(0)

    return _BRACKET_PLACEHOLDER_RE.sub(_sub_bracket, text)
