#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把模型给出的改动行 fixes JSON 补全锚点后转成 autotranslate.py apply 可吃的批次 JSON（不做二次标签拦截）。

用法::

    python merge_polish.py --pool batch_001.json --fixes fixes_001.json -o apply_001.json [--tl <tl目录>]

## 定位

- **只做格式适配，不做结构门**：模型交 ``{"file:line": "新译文"}``（只列改动行），
  这里按 ``(file, line)`` 从批次池补出 ``orig``/``char``/``type``，跳过与旧译文完全相同的行，
  输出 ``autotranslate.py apply --input`` 直接认的数组 JSON。
- **标签/变量保护只在 ``autotranslate.py apply`` 一处**：它拿原文核对核心标签、变量与 flag，
  且按当前规则允许省略节奏标签 ``{w}`` 等；这里不再另设「与旧译文全量守恒」的门，
  避免同一批在 merge 放行却在 apply 跳过、或在 merge 被误杀。
- **方向词软提醒（只打印，不拦截）**：新旧译文的「被 / 把」与「不 / 没 / 未 / 别」发生
  从无到有或从有到无变化时，打印 ``⚠`` 提醒供人工/AI 扫一眼；命中不等于改错，不影响退出码。
"""

import argparse
import json
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: 高信号方向词：只看「有无」翻转，不看出现次数（避免「不不」→「不」这类误报）。
DIRECTION_WORDS = ("被", "把", "不", "没", "未", "别")


def direction_delta(old, new):
    """返回新旧译文方向词的有无变化描述；无变化返回空串（纯提醒用）。"""
    added = [w for w in DIRECTION_WORDS if w not in (old or "") and w in (new or "")]
    removed = [w for w in DIRECTION_WORDS if w in (old or "") and w not in (new or "")]
    parts = []
    if added:
        parts.append("新增 " + "".join(f"「{w}」" for w in added))
    if removed:
        parts.append("去掉 " + "".join(f"「{w}」" for w in removed))
    return "、".join(parts)


def _norm_file(name):
    return str(name or "").strip().replace("\\", "/")


def load_fix_items(fixes_path):
    """读 fixes JSON，统一产 ``[(file, line_str, new_trans), ...]``。

    主契约是 ``{"file:line": "新译文"}``；同时容错接受
    ``[{"file": ..., "line": ..., "trans": ...}]`` 数组，方便模型偶尔换写法时不整批报废。
    """
    data = json.loads(Path(fixes_path).read_text(encoding="utf-8-sig"))
    items = []
    if isinstance(data, dict):
        for k, v in data.items():
            if not isinstance(k, str) or ":" not in k:
                continue
            fname, _, line_s = k.rpartition(":")
            items.append((fname.strip(), line_s.strip(), v))
    elif isinstance(data, list):
        for it in data:
            if not isinstance(it, dict):
                continue
            fname, line_s = it.get("file"), it.get("line")
            trans = it.get("trans")
            if fname is None or line_s is None:
                key = it.get("key")
                if isinstance(key, str) and ":" in key:
                    fname, _, line_s = key.rpartition(":")
            items.append((str(fname or "").strip(), str(line_s or "").strip(), trans))
    return items


def merge(pool_path, fixes_path):
    """返回 ``(apply_entries, stats_dict)``。"""
    pool = json.loads(Path(pool_path).read_text(encoding="utf-8-sig"))
    if not isinstance(pool, list):
        raise ValueError(f"批次池顶层必须是数组: {pool_path}")
    index = {}
    for e in pool:
        if isinstance(e, dict) and "file" in e and e.get("line") is not None:
            index[(_norm_file(e["file"]), str(int(e["line"])))] = e

    apply_entries, missing, bad, unchanged = [], [], [], []
    seen = set()
    for fname, line_s, new_trans in load_fix_items(fixes_path):
        try:
            line_int = int(line_s)
        except (TypeError, ValueError):
            bad.append((f"{fname}:{line_s}", "行号非整数"))
            continue
        key = (_norm_file(fname), str(line_int))
        if key in seen:
            continue
        seen.add(key)
        anchor = index.get(key)
        if anchor is None:
            missing.append(f"{fname}:{line_s}")
            continue
        new_s = "" if new_trans is None else str(new_trans).strip()
        if not new_s:
            bad.append((f"{fname}:{line_s}", "新译文为空"))
            continue
        old_s = (anchor.get("trans") or "").strip()
        if new_s == old_s:
            unchanged.append(f"{fname}:{line_s}")
            continue
        entry = {
            "file": anchor["file"],
            "line": int(anchor["line"]),
            "type": anchor.get("type", "tb"),
            "orig": anchor.get("orig") or "",
            "trans": new_s,
        }
        if anchor.get("char"):
            entry["char"] = anchor["char"]
        entry["_old_trans"] = anchor.get("trans") or ""  # 仅内存中算提醒，落盘前剥掉
        apply_entries.append(entry)

    warns = []
    for entry in apply_entries:
        d = direction_delta(entry["_old_trans"], entry["trans"])
        if d:
            warns.append(f"{entry['file']}:{entry['line']} {d}\n"
                         f"      旧：{entry['_old_trans'][:80]}\n      新：{entry['trans'][:80]}")
    for entry in apply_entries:
        entry.pop("_old_trans", None)

    stats = {"total_fixes": len(apply_entries) + len(missing) + len(bad) + len(unchanged),
             "missing": missing, "bad": bad, "unchanged": unchanged, "warns": warns}
    return apply_entries, stats


def main(argv=None):
    ap = argparse.ArgumentParser(description="fixes → autotranslate apply JSON 纯格式适配（不拦标签，软提醒方向词）")
    ap.add_argument("--pool", required=True, help="批次池 JSON（plan_batches.py 产出的 batch_NNN.json）")
    ap.add_argument("--fixes", required=True, help="模型给出的改动 JSON（通常为 {file:line: 新译文}）")
    ap.add_argument("-o", "--out", help="输出 apply JSON 路径（默认 <fixes同目录>/<fixes名>_apply.json）")
    ap.add_argument("--tl", help="可选：tl 目录路径，用于在输出末尾打印可直接复制的 autotranslate apply 命令")
    args = ap.parse_args(argv)

    out = Path(args.out) if args.out else Path(args.fixes).resolve().with_name(
        Path(args.fixes).stem + "_apply.json")
    try:
        entries, stats = merge(args.pool, args.fixes)
    except (OSError, ValueError) as exc:
        print(f"[ERROR] 读取失败：{exc}")
        return 2

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(out)

    print(f"生成 {len(entries)} 条待回填 -> {out}（未变跳过 {len(stats['unchanged'])} 条）")
    if stats["missing"]:
        print(f"[WARN] 锚点未在批次池中找到 {len(stats['missing'])} 条（已略过，请核对键名是否为 file:line）："
              + "，".join(stats["missing"][:5]) + ("…" if len(stats["missing"]) > 5 else ""))
    if stats["bad"]:
        print(f"[WARN] 格式无效已略过 {len(stats['bad'])} 条：" + "，".join(f"{k}({r})" for k, r in stats["bad"][:5]))
    if stats["warns"]:
        print(f"\n⚠ 方向词变化提醒 {len(stats['warns'])} 条（仅提示核对，不是错误判定，不拦截）：")
        for w in stats["warns"][:20]:
            print("  " + w)
        if len(stats["warns"]) > 20:
            print(f"  …另有 {len(stats['warns']) - 20} 条，直接看 apply JSON 前后对比即可。")

    cli_dir = Path(__file__).resolve().parent.parent
    apply_py = cli_dir / "translate" / "autotranslate.py"
    tl_part = f'"{args.tl}"' if args.tl else '"<tl目录>"'
    if not entries:
        print("\n本批没有有效改动需要回填：核对上面的 WARN（若有）后，可直接把该批标记 done。")
        return 0
    print("\n下一步（先 dry-run 看 [DRY] 与 [SKIP]，确认无误再去掉 --dry-run）：")
    print(f'  python "{apply_py}" apply {tl_part} --input "{out}" --overwrite --dry-run')
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
