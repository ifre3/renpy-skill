#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_term_lock.py — 术语锁一致性检查（只读）。

解决三类只有「整部读完」才发现的错：
  1. LEAK    约定汉化的专名在译文里仍留英文（如 Bright / Cerberus 漏改）
  2. DRIFT   约定保留英文的人名被译成中文（如 Kitsune→九尾、Autumn→秋）
  3. MIXED   同一专名的两种处理落在同一文件（正文改了、UI 字符串没改）

判据来自「术语锁」JSON（默认 `<项目>/.cache/term_lock.json`，可用 --lock 指定）:

    {
      "translate": {"Bright": "觉醒者", "Cerberus": "刻耳柏洛斯"},
      "keep":      {"Kitsune": ["九尾", "狐妖"], "Autumn": ["秋", "秋天"]}
    }

  translate: 原词 → 唯一中文译名；原词出现在译文里即为 LEAK
  keep:      原词 → 禁止的中文译法；译文出现且原文含该名（或 ≥3 字符前缀）即为 DRIFT

刻意保留的行自动跳过：译文去标签后与原文相同（凯撒/ROT13 密文、`{cps}` 特效行、
纯符号行）。strings 段（`old`/`new` 配对）与正文字幕一并检查。

用法:
  python check_term_lock.py <项目根目录、game目录或game/tl/<lang>> [--lock <锁文件>] [--lang schinese]
  python check_term_lock.py <项目> --strict      # MIXED 也算失败

退出码: 0=无问题, 1=查出了问题, 2=路径错误/锁文件缺失
"""

import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

_SHARED_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "../shared")
if _SHARED_DIR not in sys.path:
    sys.path.insert(0, _SHARED_DIR)

from base_checker import PROJECT, BaseChecker, find_game_dir  # noqa: E402
from lang_names import DEFAULT_LANG, TLDirError, resolve_tl_context  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ── 行解析 ──
COMMENT_SAY_RE = re.compile(r'^\s*#\s*(?:([A-Za-z_][A-Za-z_0-9]*)\s+)?"(.*)"\s*$')
SAY_RE = re.compile(r'^\s*(?:([A-Za-z_][A-Za-z_0-9]*)\s+)?"(.*)"\s*$')
OLD_RE = re.compile(r'^\s*old\s+"(.*)"\s*$')
NEW_RE = re.compile(r'^\s*new\s+"(.*)"\s*$')
TAG_RE = re.compile(r'\{[^}]*\}|\[[^\]]*\]')
CJK_RE = re.compile(r'[\u4e00-\u9fff]')


class TermLockChecker(BaseChecker):
    """术语锁一致性检查。"""

    name = "termlock"
    summary = "术语锁：专名漏汉化 / 人名被译中文 / 同一专名混用"
    takes = PROJECT
    requires_tl = True


CHECKER = TermLockChecker()


def _strip_tags(s):
    return TAG_RE.sub("", s or "")


def _squash(s):
    return re.sub(r"\s+", "", s)


def _iter_units(paths):
    """产出 (file, lineno, kind, orig, trans)。kind ∈ dialog/strings。"""
    for path in paths:
        try:
            lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        pending = None       # 上一条注释里的原文
        old_pending = None   # strings 段 old 原文
        for i, line in enumerate(lines, 1):
            m = COMMENT_SAY_RE.match(line)
            if m:
                pending = m.group(2)
                continue
            m = OLD_RE.match(line)
            if m:
                old_pending = m.group(1)
                continue
            m = NEW_RE.match(line)
            if m:
                yield path, i, "strings", old_pending, m.group(1)
                continue
            m = SAY_RE.match(line)
            if m:
                yield path, i, "dialog", pending, m.group(2)
                pending = None
                continue
            s = line.strip()
            if s and not s.startswith("translate"):
                pending = None


def _lock_from_glossary(path):
    """把扁平 glossary.json（{原词: 中文译名 或 "保留原文"}）转成术语锁结构。"""
    with open(path, encoding="utf-8") as f:
        raw = json.load(f) or {}
    trans = {}
    for src, dst in raw.items():
        if not isinstance(dst, str) or not dst.strip():
            continue
        if dst.strip().lower() in ("keep", "keep original", "保留原文", "保留原样"):
            continue
        trans[src] = dst
    return {"translate": trans, "keep": {}}


def _load_lock(project, explicit):
    path = explicit or os.path.join(str(project), ".cache", "term_lock.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f) or {}
        data.setdefault("translate", {})
        data.setdefault("keep", {})
        return data, path
    if not explicit:
        # 未单独建 .cache/term_lock.json 时，直接复用根目录 glossary.json
        gloss = os.path.join(str(project), "glossary.json")
        if os.path.isfile(gloss):
            return _lock_from_glossary(gloss), gloss
    return None, path


def _name_in_orig(name, orig):
    """原文里是否真的提到这个名字（含 Aut... 这类截断前缀）。"""
    if not orig:
        return False
    if name in orig:
        return True
    stem = name[:3]
    return len(stem) == 3 and stem in orig


def main(argv=None):
    ap = argparse.ArgumentParser(description="术语锁一致性检查（只读）")
    ap.add_argument("project", nargs="?", help="项目根目录、game 目录或 game/tl/<lang> 目录")
    ap.add_argument("--lock", help="术语锁 JSON 路径（默认 <项目>/.cache/term_lock.json；无锁文件时回退根目录 glossary.json）")
    ap.add_argument("-l", "--lang", default=None, help="目标语言码（不传时单语言目录自动识别）")
    ap.add_argument("--strict", action="store_true", help="MIXED 也算失败")
    args = ap.parse_args(argv)

    try:
        project, game, tl_dir, _lang = resolve_tl_context(args.project or ".", args.lang)
    except TLDirError as exc:
        print(f"路径/语言错误：{exc}")
        return 2

    lock, lock_path = _load_lock(project, args.lock)
    if lock is None:
        print(f"缺少术语锁文件：{lock_path}（也没有根目录 glossary.json 可复用）")
        print('格式：{"translate": {"Bright": "觉醒者"}, "keep": {"Kitsune": ["九尾"]}}')
        print('或根目录 glossary.json：{"Bright": "觉醒者", "Kitsune": "保留原文"}')
        return 2

    files = sorted(str(p) for p in tl_dir.rglob("*.rpy"))
    leaks, drifts = [], []
    skipped = 0
    src_hit_files = defaultdict(set)   # translate 原词 → 仍留英文的文件
    dst_hit_files = defaultdict(set)   # translate 译名  → 已汉化的文件

    for path, lineno, kind, orig, trans in _iter_units(files):
        body = _strip_tags(trans)
        if not body.strip():
            continue
        if orig is not None and _squash(body) == _squash(_strip_tags(orig)):
            skipped += 1        # 密文/特效行：刻意与原文相同
            continue
        fname = os.path.basename(path)

        for src, dst in lock["translate"].items():
            leak_body = body
            if dst and dst in leak_body and src:
                # 紧跟定稿译名的原文括注（如「世界（Sekai）」「奈美酱（Nami-chan）」）
                # 属合理对照写法，不计 LEAK；与 tl_check 的括注政策一致。
                leak_body = re.sub(
                    re.escape(dst) + r"[^（）()\n]{0,4}[（(][A-Za-z0-9\-'’\s.]+[）)]",
                    dst,
                    leak_body,
                )
            if re.search(r"(?<![A-Za-z])" + re.escape(src) + r"(?![A-Za-z])", leak_body):
                leaks.append((path, lineno, kind, src, dst, body[:70]))
                src_hit_files[src].add(fname)
            if dst and dst in body:
                dst_hit_files[src].add(fname)

        if not CJK_RE.search(body):
            continue
        for keep_name, banned in lock["keep"].items():
            if not _name_in_orig(keep_name, _strip_tags(orig)):
                continue
            for bad in banned:
                if bad in body:
                    drifts.append((path, lineno, kind, keep_name, bad, body[:70]))

    mixed = []
    for src, dst in lock["translate"].items():
        for f in sorted(src_hit_files[src] & dst_hit_files[src]):
            mixed.append((f, src, dst))

    def rel(p):
        try:
            return os.path.relpath(p, str(project))
        except ValueError:
            return p

    total = 0
    if leaks:
        print(f"\n[LEAK] 应汉化的专名仍留英文（{len(leaks)} 处）")
        for p, ln, kind, src, dst, ctx in leaks:
            print(f"  {rel(p)}:{ln}  {src} → 应为「{dst}」  | {ctx}")
        total += len(leaks)
    if drifts:
        print(f"\n[DRIFT] 应保留英文的人名被译成中文（{len(drifts)} 处）")
        for p, ln, kind, name, bad, ctx in drifts:
            print(f"  {rel(p)}:{ln}  {name} 被译为「{bad}」  | {ctx}")
        total += len(drifts)
    if mixed:
        print(f"\n[MIXED] 同一专名的两种处理落在同一文件（{len(mixed)} 组）")
        for f, src, dst in mixed:
            n = sum(1 for p, ln, kind, s, d, ctx in leaks
                    if os.path.basename(p) == f and s == src)
            print(f"  {f}: {src} 仍有 {n} 处英文，同时已出现「{dst}」")
        if args.strict:
            total += len(mixed)

    if not total:
        print(f"术语锁检查通过（扫描 {len(files)} 个 tl 文件，跳过刻意保留 {skipped} 行）")
        return 0
    print(f"\n合计 {total} 处问题（跳过刻意保留 {skipped} 行）")
    print("修法：要改就整批改——正文与 strings 段一并替换，别留半英文半中文。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
