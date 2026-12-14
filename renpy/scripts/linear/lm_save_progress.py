#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lm_save_progress.py — 不启动游戏，直接读存档看线性模式玩到哪、有没有卡住

用法:
  python lm_save_progress.py <游戏目录> [--save-dir DIR] [--last N] [--json] [--slots a,b]

为什么需要这条: 线性补丁的问题大多表现为「玩到某个点就掉回沙盒地图 / 原地打转」，
而光看代码看不出来——顺序表、门控、审计全绿，玩家还是卡。存档里其实什么都有：
lm_last / lm_pos / lm_done、totaldays、当前执行节点、最近若干句对话。把一堆存档
按时间排开，就能一眼看出「最远到哪」「哪几次是同一个位置」「卡在哪个场景」。

读法:
  · 存档 = zip（screenshot.png / json / log / renpy_version …），剧情状态在 log 里，
    是 pickle 过的 (store_dict, RollbackLog)。store 里的键带 "store." 前缀。
  · 直接 pickle 会缺 store 里的游戏类（person / class_click …），这里用宽容的
    Unpickler 把它们换成字典/列表/集合的子类桩，只为取标量变量，不执行游戏代码。
  · 当前执行节点在 log.current.context.current，是 (文件名, mtime, 行号) 三元组。

判卡口径（只提示，不下结论）:
  最近 N（默认 3）个不同时间的存档 lm_last 相同，且时间跨度 > 30 分钟 → 可能在
  同一处反复读了又停（真卡住，或者玩家在沙盒里闲逛）。
"""

import argparse
import builtins as B
import glob
import importlib
import io
import json
import os
import pickle
import re
import sys
import time
import zipfile

LM_VARS = (
    "lm_last", "lm_pos", "lm_done", "lm_auto",
    "totaldays", "day",
)
FLAG_HINTS = (
    "firstfight", "firstdream", "storydream1", "storydream2", "pillowtrain",
    "yejin_train", "chromarkwarehouse", "izraclimaxevent", "graceinvest",
)


def _setstate(self, st):
    if isinstance(st, dict):
        self.__dict__.update(st)
    else:
        self.__dict__["_state"] = st


_cache = {}


def _dyn(name, base):
    key = (name, base)
    if key not in _cache:
        _cache[key] = type(name, (base,), {
            "__init__": lambda s, *a, **k: base.__init__(s),
            "__setstate__": _setstate,
        })
    return _cache[key]


_REAL = {("builtins", n): getattr(B, n) for n in dir(B)}


class _Unpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) in _REAL:
            return _REAL[(module, name)]
        low = name.lower()
        if "dict" in low or "array" in low:
            base = dict
        elif "list" in low:
            base = list
        elif "set" in low:
            base = set
        else:
            try:
                return getattr(importlib.import_module(module), name)
            except Exception:
                return _dyn(name, object)
        return _dyn(name, base)


def _store_plain(value):
    """取标量：集合/列表转成排序后的短列表，其余原样。"""
    if isinstance(value, (set, frozenset)):
        try:
            return sorted(value)
        except TypeError:
            return list(value)
    if isinstance(value, (list, tuple)):
        return list(value)
    return value


def table_size(game_root):
    """从表式补丁里数出 LM_STORY 条数，只为了在进度后面显示 98/154。"""
    for name in os.listdir(game_root):
        if name.startswith("zzz_linear_mode") and name.endswith(".rpy"):
            try:
                src = io.open(os.path.join(game_root, name), encoding="utf-8-sig",
                              errors="replace").read()
                body = src[src.index("LM_STORY = ["):src.index("LM_INDEX = {}")]
                return len(re.findall(r'\(\s*"[^"]+",\s*"[^"]*"\s*\)', body))
            except Exception:
                return None
    return None


def peek_save(path):
    """返回 {time, slot, vars, node, history}；读不出来时 raise。"""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        meta = {}
        if "json" in names:
            try:
                meta = json.loads(z.read("json").decode("utf-8"))
            except Exception:
                meta = {}
        if "log" not in names:
            raise ValueError("存档里没有 log（可能是旧格式 / 损坏）")
        roots = _Unpickler(io.BytesIO(z.read("log"))).load()

    store = roots[0] if isinstance(roots, (tuple, list)) and roots else {}
    log = roots[1] if isinstance(roots, (tuple, list)) and len(roots) > 1 else None

    out = {
        "time": meta.get("_ctime", 0),
        "slot": os.path.basename(path).replace("-LT1.save", ""),
        "vars": {},
        "node": None,
        "history": [],
    }
    for name in LM_VARS:
        if "store." + name in store:
            out["vars"][name] = _store_plain(store["store." + name])
    for name in FLAG_HINTS:
        if "store." + name in store:
            out["vars"][name] = _store_plain(store["store." + name])

    try:
        cur = log.current.context.current
        if isinstance(cur, tuple) and len(cur) == 3:
            out["node"] = (cur[0], cur[2])
    except Exception:
        pass

    hist = store.get("store._history_list") or []
    for entry in list(hist)[-6:]:
        who = getattr(entry, "who", None) or ""
        what = getattr(entry, "what", "") or ""
        out["history"].append((str(who)[:12], str(what).replace("\n", " ")[:56]))
    return out


def fmt_time(ts):
    if not ts:
        return "?"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def main(argv=None):
    ap = argparse.ArgumentParser(description="读存档看线性模式进度 / 是否卡住")
    ap.add_argument("game_dir")
    ap.add_argument("--save-dir", default=None, help="默认 <游戏>/game/saves")
    ap.add_argument("--last", type=int, default=12, help="只列最近 N 个存档（默认 12）")
    ap.add_argument("--slots", default=None, help="只看指定槽位，逗号分隔，如 4-5,auto-1")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--history", type=int, default=0, help="额外打印最近 N 句对话")
    args = ap.parse_args(argv)

    base = os.path.abspath(args.game_dir)
    if os.path.isdir(os.path.join(base, "game")):
        game_root = os.path.join(base, "game")
    else:
        game_root = base
    saves = args.save_dir or os.path.join(game_root, "saves")
    if not os.path.isdir(saves):
        raise SystemExit("找不到存档目录: %s" % saves)

    paths = sorted(glob.glob(os.path.join(saves, "*.save")))
    if not paths:
        raise SystemExit("存档目录是空的: %s" % saves)
    if args.slots:
        want = set(s.strip() for s in args.slots.split(","))
        paths = [p for p in paths
                 if os.path.basename(p).replace("-LT1.save", "") in want]

    rows, bad = [], []
    for p in paths:
        try:
            rows.append(peek_save(p))
        except Exception as exc:
            bad.append((os.path.basename(p), exc))
    rows.sort(key=lambda r: r["time"])
    size = table_size(game_root)

    if args.json:
        print(json.dumps({"saves": rows, "broken": [(n, str(e)) for n, e in bad]},
                         ensure_ascii=False, indent=2))
        return 0

    def pos_of(row):
        v = row["vars"].get("lm_pos")
        return v if isinstance(v, int) else None

    newest = [r for r in rows if r["vars"].get("lm_last")]

    print("存档目录: %s（%d 个 .save）" % (saves, len(rows)))
    if bad:
        print("读不出来 %d 个: %s" % (len(bad), ", ".join(n for n, _ in bad[:5])))
    print("")
    print("%-17s %-12s %-28s %-8s %-7s %s" % ("时间", "槽位", "lm_last", "lm_pos", "日历", "当前节点"))
    print("-" * 104)
    for r in rows[-args.last:]:
        v = r["vars"]
        last = str(v.get("lm_last") or "-")
        pos = v.get("lm_pos")
        pos_s = str(pos) if isinstance(pos, int) else "-"
        cal = ""
        if isinstance(v.get("totaldays"), int):
            cal = "d%d/%s" % (v["totaldays"], v.get("day", "?"))
        node = ""
        if r["node"]:
            node = "%s:%s" % (os.path.basename(r["node"][0]), r["node"][1])
        print("%-17s %-12s %-28s %-8s %-7s %s" % (
            fmt_time(r["time"]), r["slot"], last[:28], pos_s, cal, node))

    if newest:
        def key(r):
            p = pos_of(r)
            return p if p is not None else -1
        far = max(newest, key=key)
        far_pos = pos_of(far)
        print("")
        print("最远进度: %s  %s  %s  (lm_pos=%s%s)" % (
            fmt_time(far["time"]), far["slot"], far["vars"].get("lm_last"),
            far_pos, "/%d" % size if size else ""))

        tail = rows[-min(3, len(rows)):]
        lasts = [str(r["vars"].get("lm_last") or "") for r in tail]
        span = (tail[-1]["time"] - tail[0]["time"]) / 60.0 if len(tail) > 1 else 0
        if len(tail) >= 2 and len(set(lasts)) == 1 and span >= 30:
            print("⚠ 最近 %d 个存档都停在 %s（跨 %.0f 分钟）——可能在原地打转/卡住"
                  % (len(tail), lasts[-1], span))
            same = [r for r in newest if str(r["vars"].get("lm_last")) == lasts[-1]]
            if same:
                print("   最早一次停在这里: %s %s" % (fmt_time(same[0]["time"]), same[0]["slot"]))
        elif len(set(lasts)) == 1 and len(tail) >= 2:
            print("最近 %d 个存档位置相同（%s），但时间跨度仅 %.0f 分钟，可能只是连续存档"
                  % (len(tail), lasts[-1], span))

    if args.history:
        for r in rows[-min(len(rows), args.last):]:
            if not r["history"]:
                continue
            print("")
            print("== %s %s 最近对话 ==" % (fmt_time(r["time"]), r["slot"]))
            for who, what in r["history"][-args.history:]:
                print("   %-10s %s" % (who or "旁白", what))

    return 0


if __name__ == "__main__":
    sys.exit(main())