#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lm_jump_scan.py — 扫「场景体内的 jump 会不会被线性回调劫持」

用法:
  python lm_jump_scan.py <游戏目录> [--patch FILE] [--fan-in N] [--json]

为什么需要这条: 表式补丁的回调规则是「进了不在表内的标签 = 上一场演完了, 跳到
下一个表项」。所以剧情场景内部 `jump` 到一个未登记的子标签 (解谜菜单回跳、QTE
失败重试、分支收束) 时, 回调会当场把玩家甩到下一场, 中间整段静默跳过。
`linear_mode.py lint` 的第 8 项只覆盖「落穿」与「screen 里的 Jump()」, 覆盖不到
菜单选项里的 jump 和场景体内的普通 jump —— 这条就是补这个口子。

判定口径:
  可疑 = 目标既不在顺序表, 也不在跳过集 (LM_NOREDIRECT/LIN_NOREDIRECT/LM_SKIP),
         且目标自带台词 (无台词的是纯导航, 本来就该被重定向),
         且目标的入度 < --fan-in (入度高的标签是时间/日程调度中心, 几十个场景
         都 jump 它, 属设计内出口)。
  `jump expression` / `jump (变量)` 这类动态出口无法静态判定, 单列为「需人工」。

退出码: 0 = 无可疑; 1 = 有可疑或动态出口。
"""

import argparse
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import linear_mode as lm  # noqa: E402

IDENT = r"[A-Za-z_]\w*"
JUMP_RE = re.compile(r"^\s*jump\s+(%s)\s*$" % IDENT)
DYN_JUMP_RE = re.compile(r"^\s*jump\s+(?!%s\s*$)\.+" % IDENT)
REF_RE = re.compile(r'\b(?:jump|call)\s+(%s)\b|Jump\(\s*[\'"](%s)[\'"]' % (IDENT, IDENT))


def _body(info, cache):
    if info.file not in cache:
        with io.open(info.file, encoding="utf-8-sig", errors="replace") as fh:
            cache[info.file] = fh.read().splitlines()
    return cache[info.file][info.line:info.end]


def _refs(rpy_files, labels, in_table):
    """每个标签的引用来源: {target: {"all": n, "outside": set(表外引用者)}}"""
    by_file = {}
    for name, info in labels.items():
        by_file.setdefault(info.file, []).append((info.line, info.end, name))
    for spans in by_file.values():
        spans.sort()

    def enclosing(path, lineno):
        for start, end, name in by_file.get(path, ()):
            if start <= lineno < end:
                return name
        return None

    out = {}
    for path in rpy_files:
        try:
            with io.open(path, encoding="utf-8-sig", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue
        offset = 0
        for raw in text.splitlines(True):
            for m in REF_RE.finditer(raw):
                tgt = m.group(1) or m.group(2)
                if tgt not in labels:
                    continue
                rec = out.setdefault(tgt, {"all": 0, "outside": set()})
                rec["all"] += 1
                src = enclosing(path, offset)
                if src is None or src not in in_table:
                    rec["outside"].add(src or "?")
            offset += 1
    return out


def scan(game_dir, patch=None, fan_in=4):
    game_dir = lm.resolve_game_dir(game_dir)   # 统一返回 game/ 目录
    gdir = game_dir
    if patch is None:
        patches = lm.find_table_patches(game_dir)
        if not patches:
            raise SystemExit("没找到表驱动线性补丁 (LM_STORY/LIN_ORDER)")
        # find_table_patches 返回 [(路径, 全文), ...]
        patch, text = patches[0]
    else:
        with io.open(patch, encoding="utf-8-sig", errors="replace") as fh:
            text = fh.read()
    parsed = lm.parse_linear_table(text)
    if not parsed:
        raise SystemExit("补丁不是表驱动格式, 无法解析顺序表")
    order, _flags, _ends = parsed
    # 跳过集按补丁里真实的 set 名取 (LM_NOREDIRECT / LIN_NOREDIRECT / LM_SKIP),
    # parse_linear_table 的 ends 只认 LM_PROTECT 那一类, 不能当跳过集用
    ends = lm._skip_names(text)

    labels, rpy_files, _dups = lm.parse_game(gdir)
    # parse_game 跳过补丁文件本身, 但补丁里定义的标签 (时间过渡旁白 lm_time_* /
    # lm_day_between_dreams 等) 确实存在: 不算缺标签, 也不参与 jump 扫描 —— 它们
    # 由一个统一出口 (lm_leave_transition) 收束, 不存在被回调劫持的分支。
    patch_labels = set(re.findall(r"^label\s+(%s)\s*:" % IDENT, text, re.M))
    cache = {}
    in_table = set(order)
    refs = _refs(rpy_files, labels, in_table)

    suspicious, dynamic, hubs, missing = [], [], [], []
    for lbl in order:
        info = labels.get(lbl)
        if info is None:
            if lbl not in patch_labels:
                missing.append(lbl)
            continue
        for i, line in enumerate(_body(info, cache)):
            m = JUMP_RE.match(line)
            if m:
                tgt = m.group(1)
                if tgt in in_table or tgt in ends or tgt.startswith("_"):
                    continue
                tinfo = labels.get(tgt)
                if tinfo is None:
                    continue
                if not lm._has_dialogue("\n".join(_body(tinfo, cache))):
                    continue
                rec = refs.get(tgt, {"all": 0, "outside": set()})
                out_n = len(rec["outside"])
                rec_row = (lbl, tgt, info.line + i + 1, tinfo.hint, rec["all"], out_n)
                # 表外还有 ≥3 个标签 jump 它 = 时间/日程调度中心, 设计内出口
                if rec["all"] >= fan_in or out_n >= 3:
                    hubs.append(rec_row)
                else:
                    suspicious.append(rec_row)
            elif DYN_JUMP_RE.match(line):
                dynamic.append((lbl, info.line + i + 1, line.strip()))

    return {
        "patch": patch,
        "table_size": len(order),
        "missing_labels": missing,
        "suspicious": suspicious,
        "dynamic": dynamic,
        "hubs": hubs,
        "fan_in": fan_in,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="扫场景体内 jump 的线性劫持风险")
    ap.add_argument("game_dir")
    ap.add_argument("--patch", default=None)
    ap.add_argument("--fan-in", type=int, default=4,
                    help="入度 ≥ 该值的标签视为调度中心, 不算可疑 (默认 4)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    res = scan(args.game_dir, args.patch, args.fan_in)

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print("补丁: %s" % res["patch"])
        print("顺序表 %d 条 | 可疑 %d | 动态出口 %d | 调度中心 %d | 缺标签 %d"
              % (res["table_size"], len(res["suspicious"]), len(res["dynamic"]),
                 len(res["hubs"]), len(res["missing_labels"])))
        if res["missing_labels"]:
            print("\n[缺标签] 表里有、源码里没有:")
            for n in res["missing_labels"]:
                print("  %s" % n)
        if res["suspicious"]:
            print("\n[可疑] 场景体内 jump 到未登记、自带台词、低入度的标签:")
            for lbl, tgt, line, hint, fi, on in res["suspicious"]:
                print("  %s:%d -> %s (%s, 入度 %d, 表外引用 %d)" % (lbl, line, tgt, hint, fi, on))
            print("  处理: 目标登记进 LM_NOREDIRECT (它是场景内分支), 或确认该 jump")
            print("        本该结束本场 (那就在表里给目标建条目)。")
        if res["hubs"]:
            print("\n[调度中心] 入度够高, 视为设计内出口 (不报):")
            for lbl, tgt, line, hint, fi, on in res["hubs"]:
                print("  %s:%d -> %s (入度 %d, 表外引用 %d)" % (lbl, line, tgt, fi, on))
        if res["dynamic"]:
            print("\n[需人工] 动态 jump, 静态看不出来, 运行时自己确认:")
            for lbl, line, src in res["dynamic"]:
                print("  %s:%d  %s" % (lbl, line, src))

    bad = res["suspicious"] or res["dynamic"] or res["missing_labels"]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())