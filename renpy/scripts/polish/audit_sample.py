# -*- coding: utf-8 -*-
"""译文人工抽样评分（筛行之外的「实测质量」）。

筛行器只能回答「被选中的行是否值得改」，回答不了两个更要紧的问题：

1. **筛行精度**：被标出来的行里，真正需要改的占多少（误报多不多）；
2. **筛行漏检**：没被标出来的行里，仍有多少是真的不合格（干净样本缺陷率）。

本工具用分层抽样把这两件事量化成可跨轮对比的数字：

* ``sample`` —— 从条目池里按 style / hard / clean 三层定额抽样，产出
  带锚点与英文原文的评分单（JSON + Markdown），供人工或 AI 逐条打分；
* ``score`` —— 读回填好的评分单，按 MQM 严重度加权，输出各层缺陷率、
  筛行精度、漏检率估计、千字罚分与 Wilson 95% 置信区间。

用法::

    # 1) 抽样（默认 20 style / 20 hard / 20 clean，种子 42）
    python scripts/polish/audit_sample.py sample <entries.json> \
        --style candidates.json --hard quality_candidates.json \
        --seed 42 -o .cache/polish/audit_001.json --sheet audit_001.md

    # 2) 人工/AI 把每条填上 verdict 与 dimension 后评分
    python scripts/polish/audit_sample.py score .cache/polish/audit_001.json \
        -o audit_report.md --json audit_report.json --project-chars 1167196

评级口径（与 tlcheck --score 的 MQM 映射一致）：
  pass 0 分 / minor 1 分 / major 5 分 / critical 10 分。
维度：accuracy（准确性）、fluency（流畅）、terminology（术语）、
style（语体/文风）、format（格式/标签）、pragmatics（语用/隐含）。

设计约束：纯标准库、确定性抽样（同种子同样本）、只读条目池、不碰 tl。
"""
import argparse
import json
import random
import re
import sys
from pathlib import Path

SEVERITY_WEIGHT = {"pass": 0, "minor": 1, "major": 5, "critical": 10}
DEFECT_VERDICTS = {"major", "critical"}
DIMENSIONS = ("accuracy", "fluency", "terminology", "style", "format", "pragmatics")
STRATA = ("style", "hard", "clean")
STRATUM_TAG = {"style": "S", "hard": "H", "clean": "C"}
#: 只有省略号/空白的译文没有可审内容（与 plan_batches 的占位判定同口径）
_PLACEHOLDER_CHARS = set(".… 。\u3000 \t\n")


def is_placeholder(text):
    """译文是否为空或纯占位（无可审内容）。"""
    s = (text or "").strip()
    return not s or set(s) <= _PLACEHOLDER_CHARS


def _load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def classify_entries(entries, style_keys, hard_keys):
    """把条目分成 style / hard / clean 三层，返回 {stratum: [entry, ...]}。

    hard 优先于 style：同时被硬筛与语体筛命中的行按 hard 计，避免同一行在
    两层里重复计算。空译文与纯占位行直接剔除。
    """
    buckets = {s: [] for s in STRATA}
    for e in entries:
        if is_placeholder(e.get("trans")):
            continue
        key = (e.get("file"), e.get("line"))
        if key in hard_keys:
            buckets["hard"].append(e)
        elif key in style_keys:
            buckets["style"].append(e)
        else:
            buckets["clean"].append(e)
    return buckets


def load_candidates(files):
    """读筛行结果，返回 {(file, line): [hits]}；同一行多份结果取并集。"""
    hits = {}
    for path in files or []:
        if not Path(path).is_file():
            print(f"[WARN] 筛行结果不存在，跳过: {path}")
            continue
        for item in _load_json(path):
            key = (item.get("file"), item.get("line"))
            got = list(item.get("hits") or [])
            if got:
                merged = hits.setdefault(key, [])
                for h in got:
                    if h not in merged:
                        merged.append(h)
            else:
                hits.setdefault(key, [])
    return hits


def _draw(pool, n, seed, per_file):
    """确定性定额抽样：先按 (file,line) 排序固定输入顺序，再按种子洗牌。"""
    if n <= 0 or not pool:
        return []
    ordered = sorted(pool, key=lambda e: (e["file"], e["line"]))
    rng = random.Random(f"{seed}")
    idx = list(range(len(ordered)))
    rng.shuffle(idx)
    picked, per = [], {}
    for i in idx:
        e = ordered[i]
        if per_file and per.get(e["file"], 0) >= per_file:
            continue
        per[e["file"]] = per.get(e["file"], 0) + 1
        picked.append(e)
        if len(picked) >= n:
            break
    return picked


def sample_audit(entries, style_hits, hard_hits, n_style=20, n_hard=20,
                 n_clean=20, seed=42, per_file=0, min_chars=0):
    """分层抽样，返回评分单数据结构（dict）。

    ``min_chars`` 只作用于 style/clean 两层：短句（“哦”“嗯？”）看不出语体
    与流畅度，抽进来等于浪费样本；hard 层不设限——外文残留/漏翻恰恰常出现在
    短句里（如 ``{i}Sigh…..{/i}``）。
    """
    buckets = classify_entries(entries, set(style_hits), set(hard_hits))
    if min_chars > 0:
        for s in ("style", "clean"):
            buckets[s] = [e for e in buckets[s]
                          if len((e.get("trans") or "").strip()) >= min_chars]
    wanted = {"style": n_style, "hard": n_hard, "clean": n_clean}
    items, counts = [], {}
    for stratum in STRATA:
        picked = _draw(buckets[stratum], wanted[stratum], f"{seed}:{stratum}", per_file)
        counts[stratum] = {"requested": wanted[stratum],
                           "available": len(buckets[stratum]),
                           "sampled": len(picked)}
        for i, e in enumerate(picked, 1):
            items.append({
                "id": f"{STRATUM_TAG[stratum]}{i:03d}",
                "file": e["file"],
                "line": e["line"],
                "type": e.get("type", ""),
                "stratum": stratum,
                "hits": hard_hits.get((e["file"], e["line"]))
                        or style_hits.get((e["file"], e["line"])) or [],
                "orig": e.get("orig", ""),
                "trans": e.get("trans", ""),
                "verdict": None,
                "dimension": None,
                "note": "",
            })
    return {
        "meta": {"seed": seed, "per_file": per_file, "counts": counts},
        "items": items,
    }


def render_sheet(audit):
    """把评分单渲染成 Markdown（人工/AI 直接在这张单上判）。"""
    lines = [
        "# 译文人工抽样评分单",
        "",
        "抽样：" + " / ".join(
            f"{s} {audit['meta']['counts'][s]['sampled']}"
            f"（可选 {audit['meta']['counts'][s]['available']}）" for s in STRATA),
        f"种子：{audit['meta']['seed']}　共 {len(audit['items'])} 条",
        "",
        "## 判分口径",
        "",
        "- `verdict`：`pass`（无需改）/ `minor`（小瑕疵，读者能过）/ "
        "`major`（明显问题，影响理解或观感）/ `critical`（语义错、会误导或结构崩）",
        "- `dimension`：`accuracy` / `fluency` / `terminology` / `style` / "
        "`format` / `pragmatics`",
        "- 判 `pass` 时 dimension 留空；判缺陷时**必须**填 dimension，否则无法归因。",
        "- 以**英文原文**为准判语义；只给译文的行按母语者读感判。",
        "- 拿不准就判 `minor` 并在 note 写明疑点，不要为了凑缺陷硬判。",
        "",
        "## 待判条目",
        "",
    ]
    for it in audit["items"]:
        lines.append(f"### `{it['id']}`　`{it['file']}:{it['line']}`　【{it['stratum']}】")
        if it["hits"]:
            lines.append(f"命中：{', '.join(it['hits'])}")
        lines.append("")
        lines.append(f"EN：{it['orig']}")
        lines.append("")
        lines.append(f"ZH：{it['trans']}")
        lines.append("")
        lines.append("- [ ] 语义/剧情与原文一致")
        lines.append("- [ ] 语气/语体贴合角色与场合")
        lines.append("- [ ] 术语/专名与词表一致")
        lines.append("- [ ] 标签/标点/格式无异常")
        lines.append("")
        lines.append("verdict：______　dimension：______　note：")
        lines.append("")
    return "\n".join(lines)


def wilson_interval(k, n, z=1.96):
    """二项比例的 Wilson 95% 置信区间；n=0 返回 (0,0)。"""
    if n <= 0:
        return (0.0, 0.0)
    p = k / n
    denom = 1 + z * z / n
    center = p + z * z / (2 * n)
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5)
    return (max(0.0, (center - half) / denom),
            min(1.0, (center + half) / denom))


def score_audit(audit, project_chars=0, project_entries=0, allow_incomplete=False):
    """按 MQM 口径汇总评分单，返回报告数据结构。"""
    items = audit.get("items", [])
    scored, missing, bad = [], [], []
    for it in items:
        v = (it.get("verdict") or "").strip().lower()
        if not v:
            missing.append(it.get("id"))
            continue
        if v not in SEVERITY_WEIGHT:
            bad.append((it.get("id"), v))
            continue
        if v != "pass" and not it.get("dimension"):
            bad.append((it.get("id"), "缺 dimension"))
            continue
        scored.append(dict(it, verdict=v))
    if bad:
        raise ValueError("评分单有无法识别的条目：" + "; ".join(f"{i}={v}" for i, v in bad))
    if missing and not allow_incomplete:
        raise ValueError(f"还有 {len(missing)} 条未判（{', '.join(missing[:8])}…）；"
                         f"补完或加 --allow-incomplete")

    def summarize(group):
        n = len(group)
        defects = sum(1 for x in group if x["verdict"] in DEFECT_VERDICTS)
        changes = sum(1 for x in group if x["verdict"] != "pass")
        points = sum(SEVERITY_WEIGHT[x["verdict"]] for x in group)
        lo, hi = wilson_interval(defects, n)
        lo2, hi2 = wilson_interval(changes, n)
        return {"n": n, "defects": defects, "changes": changes,
                "defect_rate": (defects / n) if n else 0.0,
                "change_rate": (changes / n) if n else 0.0,
                "ci95": [round(lo, 4), round(hi, 4)],
                "change_ci95": [round(lo2, 4), round(hi2, 4)],
                "points": points}

    overall = summarize(scored)
    by_stratum = {s: summarize([x for x in scored if x["stratum"] == s]) for s in STRATA}
    by_dim = {}
    for d in DIMENSIONS:
        group = [x for x in scored if x.get("dimension") == d]
        by_dim[d] = summarize(group)
    severity = {k: sum(1 for x in scored if x["verdict"] == k) for k in SEVERITY_WEIGHT}
    chars = sum(len(x.get("trans") or "") for x in scored)
    per_1k = (overall["points"] / chars * 1000) if chars else 0.0

    est = {}
    if project_chars and chars:
        est["points"] = overall["points"] / chars * project_chars
        est["per_1k"] = per_1k
    if project_entries:
        est["defect_entries"] = overall["defect_rate"] * project_entries
        # 用缺陷率区间把估计也区间化，避免给出一个假精确的数字
        est["defect_entries_range"] = [
            overall["ci95"][0] * project_entries,
            overall["ci95"][1] * project_entries,
        ]
    return {
        "scored": len(scored),
        "missing": len(missing),
        "chars": chars,
        "overall": overall,
        "severity": severity,
        "by_stratum": by_stratum,
        "by_dimension": by_dim,
        "per_1k_chars": per_1k,
        "projected": est,
    }


def render_report(result, title="译文人工抽样评分报告"):
    o = result["overall"]
    lines = [
        f"# {title}",
        "",
        f"- 已判：{result['scored']} 条（未判 {result['missing']}）"
        f"　样本字数：{result['chars']}",
        f"- **应改率**（minor 及以上）：{o['changes']}/{o['n']} = "
        f"{o['change_rate']*100:.1f}%"
        f"（95% CI {o['change_ci95'][0]*100:.1f}%–{o['change_ci95'][1]*100:.1f}%）",
        f"- **缺陷率**（major+critical）：{o['defects']}/{o['n']} = "
        f"{o['defect_rate']*100:.1f}%"
        f"（95% CI {o['ci95'][0]*100:.1f}%–{o['ci95'][1]*100:.1f}%）",
        f"- MQM 加权罚分：{o['points']} 分"
        f"（样本口径 {result['per_1k_chars']:.2f} 分/千字）",
        f"- 严重度：pass {result['severity']['pass']} / minor {result['severity']['minor']} / "
        f"major {result['severity']['major']} / critical {result['severity']['critical']}",
        "",
        "## 分层结果",
        "",
        "| 层 | 样本 | 应改率(minor+) | 缺陷率(major+) | 加权分 | 读法 |",
        "|---|---:|---:|---:|---:|---|",
    ]
    meaning = {
        "style": "筛行精度：被标出的行里值得动笔的比例（应改率）",
        "hard": "硬筛精度：外文/漏翻命中里真成立的比例",
        "clean": "漏检：没被标出的行里仍有问题的比例",
    }
    for s in STRATA:
        r = result["by_stratum"][s]
        if not r["n"]:
            lines.append(f"| {s} | 0 | – | – | – | {meaning[s]} |")
            continue
        lines.append(
            f"| {s} | {r['n']} | {r['change_rate']*100:.1f}% | "
            f"{r['defect_rate']*100:.1f}% | {r['points']} | {meaning[s]} |")
    lines += ["", "## 维度分布", "",
              "| 维度 | 条数 | 加权分 |", "|---|---:|---:|"]
    for d in DIMENSIONS:
        r = result["by_dimension"][d]
        lines.append(f"| {d} | {r['n']} | {r['points']} |")
    if result["projected"]:
        lines += ["", "## 外推（仅作量级参考）", ""]
        p = result["projected"]
        if "defect_entries" in p:
            lines.append(
                f"- 按缺陷率外推：约 **{p['defect_entries']:.0f}** 条"
                f"（区间 {p['defect_entries_range'][0]:.0f}–{p['defect_entries_range'][1]:.0f}）")
        if "points" in p:
            lines.append(f"- 按样本文数比例外推罚分：约 {p['points']:.0f} 分"
                         f"（样本行普遍偏长，此数只作量级参考；跨轮比较请用同一抽样口径）")
    lines += ["", "## 判读", "",
              "- `style` 精度低（< 40%）→ 提示词/档位偏激进，误报多；"
              "先看 dimension 里 style 占多少，别急着加词表。",
              "- `clean` 缺陷率高（> 15%）→ 筛行漏检明显；先试 `--min-score 1` "
              "或扩大候选池，再考虑全量审。",
              "- `clean` 缺陷率低且 `style` 精度高 → 当前筛行与审稿标准匹配，维持即可。",
              "- 20~60 条只做趋势；跨 3~5 次抽样看方向，不单次定生死。"]
    return "\n".join(lines)


def _cmd_sample(args):
    src = Path(args.pool)
    entries = _load_json(src) if src.suffix == ".json" else None
    if entries is None:
        raise SystemExit("sample 需要 extract_say 输出的 JSON 条目池（.json）")
    style_hits = load_candidates(args.style)
    hard_hits = load_candidates(args.hard)
    audit = sample_audit(entries, style_hits, hard_hits,
                         n_style=args.n_style, n_hard=args.n_hard,
                         n_clean=args.n_clean, seed=args.seed,
                         per_file=args.per_file, min_chars=args.min_chars)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(audit, ensure_ascii=False, indent=1), encoding="utf-8")
    sheet = Path(args.sheet) if args.sheet else out.with_suffix(".md")
    sheet.write_text(render_sheet(audit), encoding="utf-8")
    c = audit["meta"]["counts"]
    print(f"抽样 {len(audit['items'])} 条 "
          f"(style {c['style']['sampled']}/{c['style']['available']}, "
          f"hard {c['hard']['sampled']}/{c['hard']['available']}, "
          f"clean {c['clean']['sampled']}/{c['clean']['available']})")
    print(f"评分单 -> {out}")
    print(f"待判表 -> {sheet}")


def _cmd_score(args):
    audit = _load_json(args.audit)
    result = score_audit(audit, project_chars=args.project_chars,
                         project_entries=args.project_entries,
                         allow_incomplete=args.allow_incomplete)
    report = render_report(result)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    if args.json:
        Path(args.json).write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                   encoding="utf-8")
    print(report)
    print(f"\n报告 -> {out}")


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="译文人工抽样评分（分层抽样 + MQM 汇总）")
    sub = ap.add_subparsers(dest="cmd")

    sp = sub.add_parser("sample", help="分层抽样并生成评分单")
    sp.add_argument("pool", help="extract_say 输出的条目池 JSON")
    sp.add_argument("--style", nargs="*", default=[],
                    help="语体筛行结果（screen_suspicious 的 JSON）")
    sp.add_argument("--hard", nargs="*", default=[],
                    help="硬性质筛行结果（screen_quality 的 JSON）")
    sp.add_argument("--n-style", type=int, default=20)
    sp.add_argument("--n-hard", type=int, default=20)
    sp.add_argument("--n-clean", type=int, default=20)
    sp.add_argument("--seed", type=int, default=42)
    sp.add_argument("--per-file", type=int, default=0,
                    help="同一文件最多抽几条（0 = 不限）")
    sp.add_argument("--min-chars", type=int, default=8,
                    help="style/clean 层跳过译文短于 N 字的行（hard 层不限；0 = 不过滤）")
    sp.add_argument("-o", "--out", default="audit_001.json")
    sp.add_argument("--sheet", default="", help="评分单 Markdown 路径（默认与 -o 同名 .md）")
    sp.set_defaults(func=_cmd_sample)

    sp2 = sub.add_parser("score", help="读回填后的评分单并汇总")
    sp2.add_argument("audit", help="已填 verdict/dimension 的评分单 JSON")
    sp2.add_argument("-o", "--out", default="audit_report.md")
    sp2.add_argument("--json", default="", help="结果 JSON 输出路径")
    sp2.add_argument("--project-chars", type=int, default=0,
                     help="全库译文字数（用于外推千字罚分）")
    sp2.add_argument("--project-entries", type=int, default=0,
                     help="全库条目数（用于外推缺陷条数）")
    sp2.add_argument("--allow-incomplete", action="store_true",
                     help="允许部分条目未判（按已判条目汇总）")
    sp2.set_defaults(func=_cmd_score)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 2
    try:
        args.func(args)
    except (ValueError, SystemExit) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
