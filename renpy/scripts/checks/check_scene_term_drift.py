#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_scene_term_drift.py — 同一场景内「同一个词译成两种样子」的检测（只读）

用法:
  python check_scene_term_drift.py <项目根或game目录> [--lang schinese] [--limit N] [--json]

为什么需要: 术语锁（check_term_lock）管的是**专名**，普通名词不在锁里；而普通名词
最常见的毛病是「同一场戏里前一句叫颗粒饲料、后一句叫颗粒」——整部看完才发现，
机器直译最容易出这种。AfterDark 0.26 实测样本: lily_zoofeed 里 pellets 三处译作
「颗粒饲料」、两处只剩「颗粒」，玩家单看那句会读成灰尘颗粒。

判据（全部是统计推断，不做词典匹配）:
  1. 词: 英文小写、词长 ≥ 4、纯字母，去掉停用词与常见动词/代词；去掉复数 s。
  2. 只在**同一个 label**（场景）里看；该词在场景内出现 ≥2 句、全项目 ≥4 句。
  3. 候选中文译法 = 该词出现句的译文里，支持率 ≥50% 且专指度 ≥70% 的 2~4 字片段
     （专指度 = 出现在该词句里的次数 / 该片段在全项目的次数）。
  4. 取最长的候选当「本场景规范译法」；若某些句子里只剩它的**真子串**
     （颗粒 ⊂ 颗粒饲料），报 DRIFT。
  5. 若两句的译法完全没有公共片段、且都很有专指度，报 SPLIT（两种译法）。

输出按场景聚合，DRIFT 一行一条（带原文/译文/规范译法），SPLIT 只列词与两种译法。
这是启发式检查：宁可少报，不做模糊匹配；ERR 级别只给 DRIFT。
退出码: 0=无问题, 1=有 DRIFT（SPLIT 只提示，可用 --strict 也算失败）, 2=路径错误。
"""

import argparse
import io
import json
import os
import re
import sys
from collections import Counter, defaultdict

IDENT = r"[A-Za-z_]\w*"
BLOCK_RE = re.compile(r"^translate\s+(\w+)\s+(\S+):")
HASH_RE = re.compile(r"^(.*)_[0-9a-f]{8}(_\d+)?$")
EN_LINE_RE = re.compile(r'^\s*#\s*(?:' + IDENT + r'\s+)?"(.*)"\s*$')
ZH_LINE_RE = re.compile(r'^\s*(?:' + IDENT + r'(?:\s+\w+)?\s+)?"(.*)"\s*$')
CJK = re.compile(r"[\u4e00-\u9fff]")

STOP = set("""
that this with have from your they them there their what when which while would could should
about into over under then than also just like well really much very some more most only even
back off out away down again still here where why how who whom whose been being does did done
yeah okay alright gonna wanna kinda sorta something anything nothing everything someone anyone
because before after around through though although little bit lot lots thing things stuff
know think want need look seem feel tell talk come take give make get got say said go going
""".split())

# 功能字/虚词：出现在「规范译法」多出来的那截里，就说明那不是词的一部分，
# 只是同一个词配上了「你的 / 的 / 一个」这类修饰（aura -> 你的灵气 / 灵气），不是异译。
FUNC_CHARS = set("的了是在和与也都就还很把我你他她它们这那个一又再才更最吗呢吧啊着过被给对从向于为之所以其"
                 "只条张把块杯盒瓶本件位种次些副双群" + "点")

VERBISH = set("""
said says look looks looked looking feel feels felt seem seems seemed know knows knew think
thinks thought want wants wanted need needs needed tell tells told talk talks talked come
comes came take takes took give gives gave make makes made get gets got go goes went going
open opens opened begin begins began start starts started close closes closed stop stops
walk walks walked run runs ran sit sits sat stand stands stood turn turns turned move moves
pick picks picked drop drops dropped push pushes pushed pull pulls pulled hold holds held
catch catches caught smile smiles smiled laugh laughs laughed nod nods nodded shake shakes
wait waits waited watch watches watched hear hears heard listen listens listened read reads
eat eats ate drink drinks drank sleep sleeps slept wake wakes woke play plays played help
helps helped meet meets met follow follows followed leave leaves left arrive arrives arrived
enter enters entered jump jumps jumped climb climbs climbed throw throws threw hit hits beat
break breaks broke fix fixes fixed wear wears wore carry carries carried forget forgets
remember remembers looked looked sound sounds sounded guess guesses guessed mean means meant
""".split())


def project_game_dir(path):
    p = os.path.abspath(path)
    if os.path.isdir(os.path.join(p, "game")):
        return os.path.join(p, "game")
    return p


def parse_tl(game_dir, lang):
    """返回 [(label, en, zh)]，按 tl 文件里的 translate 块顺序。"""
    tl_dir = os.path.join(game_dir, "tl", lang)
    out = []
    if not os.path.isdir(tl_dir):
        return out
    for root, dirs, files in os.walk(tl_dir):
        for fn in files:
            if not fn.endswith(".rpy"):
                continue
            label = None
            pending = None
            try:
                with io.open(os.path.join(root, fn), encoding="utf-8-sig",
                             errors="replace") as fh:
                    for line in fh:
                        m = BLOCK_RE.match(line)
                        if m:
                            ident = m.group(2)
                            lm = HASH_RE.match(ident)
                            label = lm.group(1) if lm else ident
                            pending = None
                            continue
                        if line.lstrip().startswith("#"):
                            em = EN_LINE_RE.match(line)
                            if em and label:
                                pending = em.group(1)
                            continue
                        zm = ZH_LINE_RE.match(line)
                        if zm and pending is not None and label:
                            out.append((label, pending, zm.group(1)))
                            pending = None
            except OSError:
                continue
    return out


def norm_en(text):
    t = re.sub(r"\{[^}]*\}", " ", text)
    t = re.sub(r"\[[^\]]*\]", " ", t)
    t = re.sub(r"[^A-Za-z' ]", " ", t)
    return t.lower()


def content_words(text):
    out = []
    for w in norm_en(text).split():
        w = w.strip("'")
        if len(w) < 4 or w in STOP or w in VERBISH:
            continue
        if w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


def zh_ngrams(text, lo=2, hi=4):
    zh = "".join(CJK.findall(re.sub(r"\{[^}]*\}", "", text)))
    out = set()
    for n in range(lo, hi + 1):
        for i in range(0, max(0, len(zh) - n + 1)):
            out.add(zh[i:i + n])
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="同场景同词异译检测（实验性）")
    ap.add_argument("game_dir")
    ap.add_argument("--lang", default="schinese")
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--min-lines", type=int, default=3, help="场景内最少出现句数")
    ap.add_argument("--split", action="store_true", help="额外列出 SPLIT（两种译法都在用，噪声大，默认关）")
    ap.add_argument("--strict", action="store_true", help="SPLIT/DRIFT 都算失败")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    game_dir = project_game_dir(args.game_dir)
    if not os.path.isdir(game_dir):
        raise SystemExit("game 目录不存在: %s" % game_dir)

    pairs = parse_tl(game_dir, args.lang)
    if not pairs:
        raise SystemExit("没读到 tl/%s 的对话译文" % args.lang)

    # 全项目统计：ngram 出现次数 / 每个词出现句数
    ngram_all = Counter()
    word_lines = Counter()
    for _label, en, zh in pairs:
        for g in zh_ngrams(zh):
            ngram_all[g] += 1
        for w in set(content_words(en)):
            word_lines[w] += 1

    by_label = defaultdict(list)
    for label, en, zh in pairs:
        by_label[label].append((en, zh))

    drift, split = [], []
    for label, rows in by_label.items():
        # 场景内词 -> 出现的行号
        idx = defaultdict(list)
        for i, (en, _zh) in enumerate(rows):
            for w in set(content_words(en)):
                idx[w].append(i)
        for word, hits in idx.items():
            if len(hits) < args.min_lines or word_lines[word] < 4:
                continue
            support = Counter()
            for i in hits:
                for g in zh_ngrams(rows[i][1]):
                    support[g] += 1
            need = max(2, int(len(hits) * 0.4 + 0.999))
            cands = []
            for g, cnt in support.items():
                if cnt < need:
                    continue
                if cnt / float(ngram_all[g]) < 0.7:   # 专指度
                    continue
                if g[0] in FUNC_CHARS or g[-1] in FUNC_CHARS:
                    continue
                cands.append((len(g), cnt, g))
            if len(cands) < 2:
                continue
            # 只有「长短两个译法都在用，且短的是长的真子串、多出来那截没有虚词」
            # 才判异译；aura -> 你的灵气 / 灵气 这种修饰差异会被虚词规则挡掉。
            best = None
            for llen, lcnt, longer in cands:
                for slen, scnt, shorter in cands:
                    if slen >= llen or shorter not in longer:
                        continue
                    extra = longer.replace(shorter, "", 1)
                    if not extra or any(ch in FUNC_CHARS for ch in extra):
                        continue
                    if lcnt < len(hits) * 0.5 and scnt < len(hits) * 0.5:
                        continue
                    cand_pair = (-llen, -lcnt, longer, shorter)
                    if best is None or cand_pair < best[0]:
                        best = (cand_pair, longer, shorter)
            if best is None:
                continue
            canon, short_form = best[1], best[2]

            missing = [i for i in hits if canon not in rows[i][1]]
            for i in missing:
                zh = rows[i][1]
                # 短版必须**独立**成词：后面紧跟标点/空白/虚词才算，长在别的词里
                # （冰淇淋里的冰淇、新纹身里的新纹）不算 —— 否则全是假阳性。
                short = None
                for pos in range(0, len(zh) - len(short_form) + 1):
                    if zh[pos:pos + len(short_form)] != short_form:
                        continue
                    nxt = zh[pos + len(short_form):pos + len(short_form) + 1]
                    prv = zh[pos - 1:pos] if pos else ""
                    # 前后都必须是「词边界」：标点 / 空白 / 虚词 / 量词。实词粘着的
                    # 就是别的复合词（饲料颗粒、一盒果汁），不算短译。
                    ok_next = (not nxt) or (not CJK.match(nxt)) or nxt in FUNC_CHARS
                    ok_prev = (not prv) or (not CJK.match(prv)) or prv in FUNC_CHARS
                    if ok_next and ok_prev:
                        short = short_form
                        break
                if short:
                    drift.append({
                        "label": label, "word": word, "canon": canon,
                        "got": short, "en": rows[i][0], "zh": zh,
                    })
                elif args.split and len(missing) >= 2:
                    split.append({"label": label, "word": word,
                                  "canon": canon, "en": rows[i][0], "zh": zh})

    drift.sort(key=lambda d: (d["label"], d["word"]))
    split.sort(key=lambda d: (d["label"], d["word"]))

    if args.json:
        print(json.dumps({"drift": drift, "split": split}, ensure_ascii=False, indent=2))
        return 1 if drift or (args.strict and split) else 0

    print("同场景同词异译（%s）：DRIFT %d 条%s" % (
        args.lang, len(drift), ("  SPLIT %d 条" % len(split)) if args.split else ""))
    if drift:
        print("")
        print("[DRIFT] 同一场景里该词有规范译法，这几句只用了它的短版（多半是漏译/简写）:")
        for d in drift[:args.limit]:
            print("  %-24s %-10s 规范=%s 这里=%s" % (d["label"][:24], d["word"], d["canon"], d["got"]))
            print("      原: %s" % d["en"][:90])
            print("      译: %s" % d["zh"][:90])
    if split and args.limit:
        print("")
        print("[SPLIT] 同一场景里两种译法都有（可能是有意区分，需人工看一眼）:")
        for d in split[:args.limit]:
            print("  %-24s %-10s 规范=%s" % (d["label"][:24], d["word"], d["canon"]))
            print("      译: %s" % d["zh"][:90])

    bad = bool(drift) or (args.strict and bool(split))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())