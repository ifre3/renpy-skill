# -*- coding: utf-8 -*-
"""改动行语义抽检单：从 fixes 里定向抽样，补结构守恒门的语义盲区。

用法::

    python review_fixes.py --pool batch_096.json --fixes fixes_096.json \
        -o review_096.md [--n 5] [--seed 42] [--all] [--json review_096.json] \
        [--candidates candidates.json quality_candidates.json]

    # 控制样本审计：出改动率 + style/hard 分流，不写核对单
    python review_fixes.py --audit --pool control_001.json --fixes control_fixes.json \
        --compare-pool batch_004.json --compare-fixes fixes_004.json

为什么需要这一步（2026-11-24 Dissonance 0.14 实测）
----------------------------------------------------

结构守恒门只比对标签/插值/格式符/换行，**语义方向翻转它看不见**：实测抓到
批 096 把 "I start downing drinks"（主动）润成「轮到我**被**灌酒」（被动），
以及批 055 改后逻辑仍断裂的行——两条都穿过全部门禁落了盘。而「每批随机抽
10 行自审」在改动率仅 ~10% 的库里大概率抽不到改动行，语义回归恰好藏在改动
行里。所以抽检必须**从 fixes 改动行里抽**，不是从整批池子里抽。

两层机制，判定仍是 AI/人的活
------------------------------

1. **方向词信号**（确定性，零 token）：新旧译文比对被动/使役标记
   （被/把/让/使/令）与否定词（不/没/别/未/无/非）的**出现次数差**。
   有差异的行标 ⚠ 并**全部**进核对单——这是信号不是判决（「不错→挺好」
   也会命中），但「被+1」这类正是语义翻转的高发形态。
2. **随机补足**：其余改动行按种子抽样补到 ``--n`` 条，覆盖无方向词特征的
   逻辑断裂/信息增删。``--all`` 则全量列出（小批或终审用）。

核对单给出原文 + 旧译 + 新译 + 固定五项清单（主被动/主语人称/肯否/信息
增删/逻辑衔接）。AI 逐条判 pass / fix / revert；发现错误走**单行修正**
（改 fixes → merge_polish → apply），不是再润一轮——「润色只做一轮」不变。

本工具只读，不碰 tl 文件。退出码: 0=正常产出（含 0 改动）, 2=输入错误。
"""
import argparse
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shared"))
from polish_criteria import normalize_label  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 方向词清单：被动/使役标记 + 否定词。次数差 = 信号，不是判决。
# 增删规则在这里改，判定标准在输出模板 CHECKLIST。
VOICE_WORDS = ("被", "把", "让", "使", "令")
NEGATION_WORDS = ("不", "没", "别", "未", "无", "非")

CHECKLIST = (
    "主被动与施受方向：谁对谁做，与原文一致（对照 EN，不是只对照旧译）",
    "主语/人称/指代：没有偷换对象（你↔我↔她、老师↔学生）",
    "肯定否定：没有翻转（会↔不会、是↔不是）",
    "剧情信息：没有增删（数量、人名、因果、条件）",
    "逻辑衔接：条件/让步/转折关系成立，母语者读得通",
)

#: 改动分类：hard = 语义/完整性硬伤（外文残留、漏译、假名等），
#: style = 语体/流畅问题（书面词、AI 套话、翻译腔）。只做账本分流，
#: 不参与任何自动改稿；两者都命中记 mixed，没有信号记 unknown。
HARD_HIT_MARKERS = (
    "外文", "英文", "假名", "长度比", "未译", "漏译",
    "半角", "相似度", "拟声", "角色标记",
)
STYLE_HIT_MARKERS = (
    "书面词", "书面结构", "书面套语", "AI套话", "翻译腔",
    "被动句", "的连用", "作为一个", "对于…来说", "是否", "…的话",
    "将会", "这是强调句", "哦我的天", "不敢相信直译", "在这里",
    "happen to", "you know", "不是吗", "假设句式", "对此直译", "总而言之",
)
#: 控制样本没有筛行 hits 时的文本兜底：只认高精度信号，不追求全覆盖。
_HARD_TEXT_RE = re.compile(r"[A-Za-z]{3,}|[\u3041-\u30ff]")
_BOOKISH_TEXT_RE = re.compile(
    r"随即|不禁|顿时|颇为|愈发|愈加|着实|俨然|予以|加以|与此同时|然而|无疑|"
    r"诸如|倘若|并非|即便|想必|若是|凡是|旋即|陡然|骤然|蓦地|蓦然|倏地|倏然|"
    r"进行[\u4e00-\u9fff]{2}|在[\u4e00-\u9fff]{1,6}方面|"
    r"值得注意的是|总的来说|总体而言|此外[，,]|至关重要|深入探讨|深入剖析|"
    r"充满活力|勃勃生机|由此可见|不难看出|具有重要意义|"
    r"不仅[\u4e00-\u9fff]{2,12}而且|毋庸置疑|毫无疑问|众所周知|"
    r"深刻地|极大地|充分地|完美地"
)


def _strip_markup(text: str) -> str:
    """剥 {标签} 与 [插值]：避免 `{size=16}` 里的 size 被当成外文残留。"""
    text = re.sub(r"\{[^}]*\}", "", text or "")
    return re.sub(r"\[[^\]]*\]", "", text)


def _reason_from_hits(hits) -> str:
    hard = any(any(m in str(h) for m in HARD_HIT_MARKERS) for h in hits)
    style = any(any(m in str(h) for m in STYLE_HIT_MARKERS) for h in hits)
    if hard and style:
        return "mixed"
    if hard:
        return "hard"
    if style:
        return "style"
    return ""


def classify_reason(old: str, new: str, hits=None) -> str:
    """把改动归到 style / hard / mixed，供账本看瓶颈。

    优先用筛行器 ``hits``（精确）；控制样本没有 hits 时退回旧译文的文本信号：
    ASCII/假名 → hard；书面词/AI 套话 → style；两者都无 → 仍按 style 计，
    因为「改了一个中文句、又没碰外文/假名」本质上就是语体/流畅改动。
    只做分流，不改判定。
    """
    reason = _reason_from_hits(hits or [])
    if reason:
        return reason
    text = _strip_markup(old)
    hard = bool(_HARD_TEXT_RE.search(text))
    style = bool(_BOOKISH_TEXT_RE.search(text))
    if hard and style:
        return "mixed"
    if hard:
        return "hard"
    return "style"


def direction_delta(old: str, new: str) -> list:
    """新旧译文的方向词次数差，如 ``["被+1", "不-1"]``；空列表 = 无信号。"""
    deltas = []
    for w in VOICE_WORDS + NEGATION_WORDS:
        d = new.count(w) - old.count(w)
        if d:
            deltas.append(f"{w}{d:+d}")
    return deltas


def changed_entries(pool: list, fixes: dict, hits_by_key=None):
    """返回 (改动行列表, 未改动键列表, 无锚点键列表)。

    改动行元素: {file, line, orig, old, new, flags, reason}。与 merge_polish
    同口径：值等于旧译文的键算未改动，不算抽检对象。``hits_by_key`` 可选，
    传入 ``(file, line) -> hits`` 时用筛行标签做 reason 分类，否则退回文本信号。
    """
    idx = {(e["file"], e["line"]): e for e in pool}
    hits_by_key = hits_by_key or {}
    changed, unchanged, missing = [], [], []
    for key, new in fixes.items():
        fname, _, line = key.rpartition(":")
        try:
            anchor = idx.get((fname, int(line)))
        except ValueError:
            anchor = None
        if anchor is None:
            missing.append(key)
            continue
        old = anchor.get("trans") or ""
        if new == old:
            unchanged.append(key)
            continue
        hits = hits_by_key.get((fname, int(line)))
        changed.append({"file": fname, "line": int(line),
                        "orig": anchor.get("orig") or "",
                        "old": old, "new": new,
                        "flags": direction_delta(old, new),
                        "reason": classify_reason(old, new, hits)})
    return changed, unchanged, missing


def pick_review(changed: list, n: int = 5, seed: int = 42, all_rows=False) -> list:
    """方向词命中行全部优先入单，其余按种子随机补足到 n 条。

    命中行本身超过 n 时全部保留（信号行不设上限——它们正是要人看的）。
    """
    if all_rows:
        return list(changed)
    flagged = [c for c in changed if c["flags"]]
    rest = [c for c in changed if not c["flags"]]
    need = max(0, n - len(flagged))
    picked = random.Random(seed).sample(rest, min(need, len(rest)))
    return flagged + picked


def audit_counts(pool: list, fixes: dict, hits_by_key=None, judgements=None) -> dict:
    """控制样本/批次的改动率摘要，供 ``--audit`` 与跨批对比使用。

    ``not_output`` = 池里没出现在 fixes 的行（按约定视为不用改）；
    ``explicit_unchanged`` = 模型明确输出了等于旧译的值（merge 会剔除）。
    改动率的分母是**池条目数**，不是 fixes 键数。

    传 ``judgements``（模型交的 ``file:line -> {label, reason}``）时额外给出
    四列计数：原始候选 / 有效命中 / 拟改 / 保留，外加误报、待核、未标——

    - **有效命中** = 原始候选 − 误报 − 待核（判据确认确属问题的行）
    - **未标** = 有效命中 − 拟改 − 保留 − 待改：模型既没改也没给判定的行。
      它不该长期大于 0；大于 0 说明台账没交全，四列就不可信。
    """
    changed, explicit_unchanged, missing = changed_entries(
        pool, fixes, hits_by_key)
    pool_n = len(pool)
    reasons = {}
    for c in changed:
        key = c.get("reason") or "unknown"
        reasons[key] = reasons.get(key, 0) + 1
    out = {
        "pool": pool_n,
        "changed": len(changed),
        "not_output": max(0, pool_n - len(changed)),
        "explicit_unchanged": len(explicit_unchanged),
        "missing": len(missing),
        "change_rate": round(len(changed) / pool_n, 4) if pool_n else 0.0,
        "reasons": reasons,
    }
    if judgements:
        labels = {k: 0 for k in ("must", "may", "keep", "false", "hold")}
        invalid = 0
        for val in judgements.values():
            raw = val.get("label") if isinstance(val, dict) else val
            key, ok = normalize_label(raw)
            if not ok:
                invalid += 1
            labels[key] += 1
        effective = max(0, pool_n - labels["false"] - labels["hold"])
        pending = labels["must"] + labels["may"]   # 说该改却没落到 fixes
        out.update({
            "labels": labels,
            "invalid_labels": invalid,
            "candidates": pool_n,
            "effective": effective,
            "keep": labels["keep"],
            "false": labels["false"],
            "hold": labels["hold"],
            "pending": pending,
            "unlabeled": max(0, effective - len(changed) - labels["keep"] - pending),
        })
    return out


def render_sheet(rows: list, label: str, stats: dict) -> str:
    lines = [f"# 改动行语义核对单 {label}", ""]
    lines.append(f"改动 {stats['changed']} 条（未改动 {stats['unchanged']} / "
                 f"无锚点 {stats['missing']}），本单核对 {len(rows)} 条；"
                 f"⚠ = 方向词次数变化（信号，不是判决）。")
    lines.append("")
    lines.append("逐条对照 EN 判 **pass / fix / revert**。发现错误：单行修正走 "
                 "`merge_polish.py` → `autotranslate.py apply --overwrite`，"
                 "**不是再润一轮**。五项清单：")
    for i, c in enumerate(CHECKLIST, 1):
        lines.append(f"{i}. {c}")
    lines.append("")
    if not rows:
        lines.append("（本批无改动行，无需核对。）")
    for r in rows:
        mark = " ⚠ " + "、".join(r["flags"]) if r["flags"] else ""
        reason = f" 【{r['reason']}】" if r.get("reason") else ""
        lines.append(f"## `{r['file']}:{r['line']}`{reason}{mark}")
        lines.append(f"EN : {r['orig']}")
        lines.append(f"旧 : {r['old']}")
        lines.append(f"新 : {r['new']}")
        lines.append("")
    return "\n".join(lines) + "\n"


def format_audit(label: str, stats: dict) -> str:
    """一行审计摘要：改动率 + reason 分流，便于贴进 run_log。"""
    reasons = " / ".join(f"{k} {v}" for k, v in sorted(stats["reasons"].items()))
    line = (f"{label}：池 {stats['pool']} 条，改动 {stats['changed']}，"
            f"未输出 {stats['not_output']}，显式未改 {stats['explicit_unchanged']}，"
            f"无锚点 {stats['missing']}，改动率 {stats['change_rate']*100:.1f}%；"
            f"reason: {reasons or '无改动'}")
    if "labels" in stats:
        line += (f"\n  四列：原始候选 {stats['candidates']} / 有效命中 {stats['effective']}"
                 f" / 拟改 {stats['changed']} / 保留 {stats['keep']}"
                 f"（误报 {stats['false']}，待核 {stats['hold']}，"
                 f"未标 {stats['unlabeled']}，说改未改 {stats['pending']}）")
        if stats["unlabeled"]:
            line += "\n  ⚠ 未标 > 0：judgements 没交全，四列此刻不可信"
        if stats["invalid_labels"]:
            line += (f"\n  ⚠ {stats['invalid_labels']} 条标签不在封闭集内，"
                     f"已归入「待核」")
    return line


def _batch_no_from(path) -> int:
    """`batch_096.json` → 96；认不出返回 -1（由调用方报错）。"""
    m = re.search(r"(\d+)", Path(path).stem)
    return int(m.group(1)) if m else -1


def _write_counts(state_path, batch_no, stats) -> int:
    """把四列计数回填进 polish_state.json 对应批次（唯一写账本入口）。"""
    p = Path(state_path)
    try:
        state = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[错误] 账本读取失败: {exc}")
        return 2
    for b in state.get("batches", []):
        if b.get("no") == batch_no:
            b["counts"] = {
                "candidates": stats["candidates"],
                "changed": stats["changed"],
                "keep": stats["keep"],
                "false": stats["false"],
                "hold": stats["hold"],
                "unlabeled": stats["unlabeled"],
            }
            p.write_text(json.dumps(state, ensure_ascii=False, indent=1),
                         encoding="utf-8")
            print(f"账本已回填批次 {batch_no:03d}: {b['counts']}")
            return 0
    print(f"[错误] 账本里没有批次 {batch_no}（--batch-no 指定?)")
    return 2


def main(argv=None):
    ap = argparse.ArgumentParser(description="改动行语义抽检单（只读，不碰 tl）")
    ap.add_argument("--pool", required=True,
                    help="条目池 JSON（batch_NNN.json 或 entries.json 均可）")
    ap.add_argument("--fixes", required=True, help="file:line -> 新译文 JSON")
    ap.add_argument("-o", "--out", default="review.md", help="核对单 md 输出")
    ap.add_argument("--json", dest="json_out", default=None,
                    help="可选：核对行机器可读 JSON")
    ap.add_argument("--n", type=int, default=5, help="随机补足条数（默认 5）")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--all", action="store_true", help="全量列出改动行")
    ap.add_argument("--candidates", nargs="*", default=[],
                    help="筛行器 JSON（可多个）：有 hits 就用它做 style/hard 分类；"
                         "控制样本一般传空")
    ap.add_argument("--audit", action="store_true",
                    help="只输出控制样本/批次的改动率与 reason 摘要，不写核对单")
    ap.add_argument("--compare-pool", default=None,
                    help="对照批次的 pool（与 --compare-fixes 搭配）")
    ap.add_argument("--compare-fixes", default=None,
                    help="对照批次的 fixes（与 --compare-pool 搭配）")
    ap.add_argument("--audit-json", default=None,
                    help="审计摘要 JSON 输出路径（可选）")
    ap.add_argument("--judgements", default=None,
                    help="模型交的判定台账 JSON（file:line -> {label, reason}）："
                         "有它才出「原始候选/有效命中/拟改/保留」四列")
    ap.add_argument("--write-state", default=None, metavar="POLISH_STATE_JSON",
                    help="把四列计数回填进账本对应批次（唯一写账本的入口）")
    ap.add_argument("--batch-no", type=int, default=None,
                    help="回填批次号（默认从 pool 文件名 batch_NNN 推断）")
    args = ap.parse_args(argv)

    try:
        pool = json.loads(Path(args.pool).read_text(encoding="utf-8"))
        fixes = json.loads(Path(args.fixes).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[错误] 输入读取失败: {exc}")
        return 2
    if not isinstance(pool, list) or not isinstance(fixes, dict):
        print("[错误] pool 须为条目列表，fixes 须为 {file:line: 新译文} 对象")
        return 2

    judgements = None
    if args.judgements:
        try:
            judgements = json.loads(Path(args.judgements).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[错误] 判定台账读取失败: {exc}")
            return 2
        if not isinstance(judgements, dict):
            print("[错误] judgements 须为 {file:line: {label, reason}} 对象")
            return 2

    hits_by_key = {}
    for c in args.candidates:
        p = Path(c)
        if not p.is_file():
            print(f"[警告] 筛行结果不存在，忽略: {c}")
            continue
        try:
            items = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"[警告] 筛行结果读取失败，忽略: {c}: {exc}")
            continue
        for item in items:
            if item.get("hits"):
                hits_by_key.setdefault(
                    (item.get("file"), item.get("line")), []).extend(item["hits"])

    changed, unchanged, missing = changed_entries(pool, fixes, hits_by_key)

    if args.audit or args.write_state:
        summary = audit_counts(pool, fixes, hits_by_key, judgements)
        print(format_audit("本批/控制样本", summary))
        compare = None
        if args.compare_pool and args.compare_fixes:
            try:
                cp = json.loads(Path(args.compare_pool).read_text(encoding="utf-8"))
                cf = json.loads(Path(args.compare_fixes).read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                print(f"[警告] 对照批次读取失败，跳过对比: {exc}")
            else:
                if isinstance(cp, list) and isinstance(cf, dict):
                    compare = audit_counts(cp, cf, hits_by_key)
                    print(format_audit("对照批次", compare))
                    diff = (summary["change_rate"] - compare["change_rate"]) * 100
                    print(f"差值：{diff:+.1f}pp（本批/控制 - 对照；负值 = 筛行有过滤价值，"
                          "接近 0 = 筛行几乎没筛掉东西）")
                else:
                    print("[警告] 对照批次格式不对，跳过对比")
        if args.audit_json:
            Path(args.audit_json).write_text(json.dumps(
                {"target": summary, "compare": compare}, ensure_ascii=False,
                indent=1), encoding="utf-8")
        if args.write_state:
            if "candidates" not in summary:
                print("[错误] --write-state 需要 --judgements：没有判定台账就没有四列")
                return 2
            no = args.batch_no if args.batch_no is not None else _batch_no_from(args.pool)
            if no < 0:
                print("[错误] 推断不出批次号，用 --batch-no 指定")
                return 2
            rc = _write_counts(args.write_state, no, summary)
            if rc:
                return rc
        return 0
    rows = pick_review(changed, n=args.n, seed=args.seed, all_rows=args.all)
    stats = {"changed": len(changed), "unchanged": len(unchanged),
             "missing": len(missing)}
    label = Path(args.fixes).stem
    Path(args.out).write_text(render_sheet(rows, label, stats), encoding="utf-8")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    flagged = sum(1 for c in changed if c["flags"])
    reason_counts = {}
    for c in changed:
        key = c.get("reason") or "unknown"
        reason_counts[key] = reason_counts.get(key, 0) + 1
    reason_txt = " / ".join(f"{k} {v}" for k, v in sorted(reason_counts.items()))
    print(f"改动 {len(changed)} 条，方向词信号 {flagged} 条；"
          f"reason: {reason_txt or '无'}；核对单 {len(rows)} 条 -> {args.out}")
    if missing:
        print(f"[警告] {len(missing)} 条无锚点（fixes 键对不上池）: "
              + "、".join(missing[:5]))
    return 0


if __name__ == "__main__":
    sys.exit(main())