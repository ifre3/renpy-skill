#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""批次规划：按场景切连续剧本块（polish 润色 / review 审稿）并生成提示词（只写 -o 目录，不改 tl）。

用法::

    # 润色（默认只给译文，按场景切批；可直接传 tl 目录）
    python plan_batches.py --tl <tl目录> --mode polish -o <输出目录>
    # 审稿（原文 + 译文对照块，只挑错译/漏译/方向翻转）
    python plan_batches.py --tl <tl目录> --mode review -o <输出目录>

也可用统一 CLI：``python renpy-tools-cli.py polish --tl <tl目录> --mode review -o <目录>``。

## 设计要点

- **场景块不劈开**：以 ``translate <lang> <label>:`` 为场景边界合并相邻短场景到
  ``--batch-size``（默认 150 条）；单场景超上限才按条切，并在 prompt 标 ``split``。
- **不给原文瞎猜，也不让正则预筛漏行**：默认按全量有译文条目切批，不做词表预筛。
  润色默认只给译文（可加 ``--with-orig`` 附带原文）；审稿每行都给原文与译文。
- **唯一账本**：进度只走 ``shared/state_ledger.py``（原子写 + ``.bak`` + ``done`` 去重），
  润色用 ``flow=polish``（``<项目根>/.cache/polish_state.json``），审稿用 ``flow=review``
  （``<项目根>/.cache/review_state.json``），可直接用 ``renpy-tools-cli.py state`` 查看与推进。
- **防重润底线**：账本 ``done`` 里已完成的批次所覆盖的行，默认不再进入新批次；
  已发放但未标 ``done`` 的批次默认也不重发（``--reset`` 会把它们移到 ``_superseded/`` 重切）。
- **可选极简备注**：``glossary.json`` 同目录有 ``glossary_notes.json``（或 ``--notes``）时，只把本批命中的人名/说话人备注
  一行一条附进 prompt（仅作性别/关系/称呼参考）；没有该文件不出现此段。
- **不碰写入通道**：只写 ``batch_NNN.json`` / ``batch_NNN.prompt.md``；模型只交改动行
  ``fixes_NNN.json``，经 ``merge_polish.py`` 补锚点后用 ``autotranslate.py apply`` 回填。
"""

import argparse
import json
import re
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_SHARED = _HERE.parent / "shared"
for _p in (str(_HERE), str(_SHARED)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from _say_parse import iter_say_entries  # noqa: E402
import state_ledger  # noqa: E402
from lang_names import prompt_lang_label, resolve_language  # noqa: E402
from polish_criteria import (banned_for_prompt, pragmatic_questions_for_prompt,
                             review_rubric_for_prompt)  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: `translate schinese foo_1234abcd:` —— 去掉末尾 8 位哈希得到场景名。
LABEL_RE = re.compile(r"^translate\s+\w+\s+([A-Za-z_][\w]*?)(?:_([0-9a-f]{8}))?\s*:\s*$")
BATCH_FILE_RE = re.compile(r"^batch_(\d+)\.json$")

DEFAULT_BATCH_SIZE = 150
PLACEHOLDER_CHARS = set(".… 　…~～-—")


def load_scene_map(tl_dir):
    """回扫 tl 目录，建立 ``(相对文件路径, label 行号) -> 场景名``。"""
    out = {}
    tl = Path(tl_dir)
    if not tl.is_dir():
        return out
    for f in sorted(tl.rglob("*.rpy")):
        try:
            lines = f.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            continue
        rel = f.relative_to(tl).as_posix()
        for i, line in enumerate(lines, 1):
            m = LABEL_RE.match(line.strip())
            if m:
                out[(rel, i)] = m.group(1)
    return out


def attach_scenes(entries, scene_map):
    """给条目补 ``scene``：从原文注释行向上找最近的 ``translate`` label。"""
    for e in entries:
        fname, line = e.get("file"), e.get("line")
        scene = ""
        if scene_map:
            for back in range(0, 6):
                hit = scene_map.get((fname, line - back))
                if hit:
                    scene = hit
                    break
        e["scene"] = scene or Path(str(fname)).stem
    return entries


def build_scene_segments(entries):
    """按 ``(file, scene)`` 的连续出现切段，保持原有顺序。"""
    segments, cur_key, cur = [], None, []
    for e in entries:
        key = (e.get("file"), e.get("scene", ""))
        if key != cur_key:
            if cur:
                segments.append((cur_key, cur))
            cur_key, cur = key, []
        cur.append(e)
    if cur:
        segments.append((cur_key, cur))
    return segments


def _char_weight(e):
    """体量权重：原文与译文字数合计（不含标签的粗略长度即可满足装批预算）。"""
    return len(e.get("orig") or "") + len(e.get("trans") or "")


def plan(segments, batch_size, max_chars=None):
    """把场景段装进批次：不劈开段，除非单段超限（标 ``split=True``）。"""
    batches = []
    cur, cur_scenes, cur_size, cur_chars = [], [], 0, 0
    hard_cap = batch_size * 2 if max_chars else batch_size

    def _flush():
        nonlocal cur, cur_scenes, cur_size, cur_chars
        if cur:
            batches.append((cur, cur_scenes, False))
        cur, cur_scenes, cur_size, cur_chars = [], [], 0, 0

    for (_fname, scene), items in segments:
        seg_chars = sum(_char_weight(e) for e in items)
        over_rows = bool(cur) and cur_size + len(items) > hard_cap
        over_budget = (max_chars is not None and bool(cur)
                       and cur_chars + seg_chars > max_chars)
        if over_rows or over_budget:
            _flush()
        big = len(items) > hard_cap or (max_chars is not None and seg_chars > max_chars)
        if big:
            _flush()
            chunks, chunk, chunk_chars = [], [], 0
            for e in items:
                w = _char_weight(e)
                if chunk and (len(chunk) >= batch_size
                              or (max_chars is not None and chunk_chars + w > max_chars)):
                    chunks.append(chunk)
                    chunk, chunk_chars = [], 0
                chunk.append(e)
                chunk_chars += w
            if chunk:
                chunks.append(chunk)
            for ch in chunks:
                batches.append((ch, [scene], len(chunks) > 1))
        else:
            cur.extend(items)
            if scene not in cur_scenes:
                cur_scenes.append(scene)
            cur_size += len(items)
            cur_chars += seg_chars
    _flush()
    return batches


def attach_context(entries, n=1):
    """可选：给条目补 ``ctx_prev`` / ``ctx_next``（仅参考，不产生回填锚点）。"""
    if n <= 0:
        return entries
    for i, e in enumerate(entries):
        prev_text, next_text = "", ""
        for step in range(1, n + 1):
            j = i - step
            if j < 0:
                break
            o = entries[j]
            if (o.get("file"), o.get("scene", "")) != (e.get("file"), e.get("scene", "")):
                break
            prev_text = (o.get("trans") or "").strip() or prev_text
        for step in range(1, n + 1):
            j = i + step
            if j >= len(entries):
                break
            o = entries[j]
            if (o.get("file"), o.get("scene", "")) != (e.get("file"), e.get("scene", "")):
                break
            next_text = (o.get("trans") or "").strip() or next_text
        if prev_text:
            e["ctx_prev"] = prev_text
        if next_text:
            e["ctx_next"] = next_text
    return entries


def _entry_for_apply(e, new_trans=None):
    """条目 → apply 格式锚点字典。"""
    out = {
        "file": e["file"],
        "line": e["line"],
        "type": e.get("type", "tb"),
        "orig": e.get("orig", ""),
        "trans": e.get("trans", "") if new_trans is None else new_trans,
    }
    if e.get("char"):
        out["char"] = e["char"]
    return out


def _oneline(text):
    """压成单行显示：真实换行写成 ``\\n``，原有反斜杠保持不变（避免把 ``\\n`` 显示成 ``\\\\n``）。"""
    return (text or "").replace("\r\n", "\\n").replace("\r", "\\n").replace("\n", "\\n")


def _script_block(items, mode="polish", with_orig=False):
    """渲染连续剧本块：润色默认只给译文（``with_orig=True`` 也给原文），审稿一律原文+译文。"""
    out, cur_scene = [], object()
    show_orig = (mode == "review") or with_orig
    for e in items:
        scene = e.get("scene", "")
        if scene != cur_scene:
            cur_scene = scene
            out.append(f"### 场景：`{scene or '(无场景名)'}`")
        anchor = f"`{e['file']}:{e['line']}`"
        who = f"`{e['char']}`" if e.get("char") else "旁白"
        orig, trans = _oneline(e.get("orig")), _oneline(e.get("trans"))
        if show_orig:
            out.append(f"- {anchor} {who}：")
            out.append(f"  原：{orig}")
            out.append(f"  译：{trans}")
        else:
            out.append(f"- {anchor} {who}：{trans}")
        if e.get("ctx_prev"):
            out.append(f"  （上句参考，勿改：{_oneline(e['ctx_prev'])}）")
        if e.get("ctx_next"):
            out.append(f"  （下句参考，勿改：{_oneline(e['ctx_next'])}）")
    return out


def render_prompt(batch_no, items, scenes, split, mode="polish",
                  glossary_hint=None, glossary_hits=None, target_lang=None,
                  style_card=None, fixes_path=None, batch_id=None,
                  term_notes=None, speaker_notes=None):
    """生成单批提示词：角色、判据、红线与输出契约一次写全，执行时不用再翻长文档。"""
    tlabel = prompt_lang_label(target_lang)
    kind = "润色" if mode == "polish" else "审稿"
    L = []

    L.append(f"# {kind}批次 {batch_no:03d}（{len(items)} 条）")
    L.append(f"- 批次 ID（`state advance --done` 用）：`{batch_id}`")
    if scenes:
        L.append(f"- 涉及场景：{', '.join(scenes[:8])}" + (f" 等 {len(scenes)} 个" if len(scenes) > 8 else ""))
    if split:
        L.append("- 本批是某场景被切开的一部分：与相邻批同属一场景，术语与角色口吻保持一致。")
    L.append("")

    if mode == "polish":
        L.append("## 你的角色与标准")
        L.append(f"你是这段剧本的**本地化润色者**（目标语：{tlabel}）。通读整段剧本，只改「读着不像母语者在这个场合会说的话」的行："
                 "翻译腔、语序生硬、语气/语域不符、AI 套话。已经自然的句子一律不动，**只做一轮**。")
        L.append("- 标准力度：不顺才改；改法是语序重组、换自然说法、补/删连接词，不是逐句重写。")
        L.append("- 默认口语化但**语域跟随角色**：教授/贵族/官僚/古人、书信或正式文书该书面就书面，别一刀切拉平。")
        L.append("- **隐含信息不显化**：反问、省略、反讽留白照旧；双关先等效重造，不加括注解释。")
        L.append("- **不要 AI 套话**：删『此外/值得注意的是/总的来说』、空排比、空泛程度副词。")
        L.append("- **不用网络热词**：不用短视频/弹幕时兴梗。")
    else:
        L.append("## 你的角色与标准")
        L.append(f"你是这段剧本的**本地化审稿员**（对照源语原文审 {tlabel} 译文）。每句都已给出原文与当前译文，只挑**意思层面的硬伤**：")
        L.append("- **查什么**：错译、漏译、肯定/否定或主动/被动方向翻反、主语/施受对象错、指代与称呼错、专名与术语表不一致、双关/文化梗/隐语翻错、漏翻外文残留。")
        L.append("- **英文高发逻辑陷阱**：重点核对 `not ... until`（直到…才）、`nothing but`、`rather than`（而不是）、`the last thing ... would`（最不可能…）、被动改主动导致施受颠倒、双重否定。")
        L.append("- **不改什么**：意思和语气基本正确的句子保持原样；**不为措辞审美或追求文采整段重写**（纯润色请走 polish 模式）。")
        L.append("- 拿不准的行宁可不改，不要臆测剧情；确需提示的可在回复里简短列出（不写进 fixes）。")

    L.append("")
    L.append("## 语用三问")
    L.extend(pragmatic_questions_for_prompt())

    if mode == "review":
        L.append("")
        L.append("## 裁决基准（拿不准时按顺位定）")
        L.extend(review_rubric_for_prompt())

    if style_card:
        L.append("")
        L.append("## 项目风格卡（优先于默认语体判断）")
        L.append(style_card.strip())

    L.append("")
    L.append("## 格式红线（回填时脚本会硬校验，违反的条目会被拒写）")
    L.append("- `[变量]`（含 `!t` 等转换标志）、`%%` 与核心标签（`{b}` `{color=…}` `{font=…}` `{size=…}` `{a}` `{s}` 等）原样保留，不改不增删。")
    if mode == "polish":
        L.append("- 节奏标签 `{w}`/`{nw}`/`{p}` 与斜体 `{i}` 允许顺语序省略或微调位置，但不要无故删光。")
    else:
        L.append("- 审稿以意思为准，标签原样保留，不要借审稿增删标签。")
    L.append(r"- 换行处理：原文中的换行在下方剧本块里以 `\n` 显示。写 `fixes_NNN.json` 时按 JSON 标准语法写转义 `\n`（单个反斜杠+n，json.load 后为真实换行符，apply 落盘会自动转回 Ren'Py 的 `\n`）；**严禁写双反斜杠 `\\n`**（会变成字面字符触发「新增格式标记」拒写）。原文含 `\n` 的地方译文要对应保留换行，别合并丢掉。")
    L.append("- 已否决的做法（永不执行）：")
    L.extend(banned_for_prompt())

    if glossary_hits or glossary_hint:
        L.append("")
        L.append("## 术语一致性")
        notes_used = False
        if glossary_hits:
            L.append("本批命中的专名对照（照此沿用）：")
            for src, dst in glossary_hits:
                shown = f"保留原文不译" if dst in ("保留原文", "保留原样", "") else dst
                line = f"- {src} → {shown if shown != '保留原文不译' else f'保留原文不译（{src}）'}"
                note = (term_notes or {}).get(src)
                if note:
                    line += f" ｜ {note}"
                    notes_used = True
                L.append(line)
        if notes_used:
            L.append("（备注只作语境参考——帮你判断性别、关系、称呼，不是改写依据；译文没硬伤就别动。）")
        if glossary_hint:
            L.append(f"未列出的不代表不存在；遇到本批未列专名以正本 `{glossary_hint}` 或上下文既有叫法为准。")

    sp_hits = speaker_notes_for_items(speaker_notes, items)
    if sp_hits:
        L.append("")
        L.append("## 本批说话人代号（只作称呼/性别参考）")
        for ch, note in sp_hits:
            L.append(f"- `{ch}`：{note}")

    L.append("")
    L.append("## 怎么读这批")
    if mode == "review":
        L.append("每行格式为「原：源语原文 / 译：当前译文」，前带锚点 `文件名:行号`（行号是原文注释行号，回填定位用）。")
    else:
        L.append("每行前是锚点 `文件名:行号`（原文注释行号）和说话人；给『上句/下句参考』的行只用来判断连贯，不要改它们。")
    L.append("")

    L.append("## 输出契约（只交改动行）")
    if fixes_path:
        L.append(f"把结果直接写入文件 `{fixes_path}`（UTF-8 编码），**只写一个 JSON 对象**，不要写 Markdown 代码围栏。")
    else:
        L.append("只输出一个 JSON 对象，不要写 Markdown 代码围栏。")
    L.append("- 键：原样照抄剧本块里的锚点（如 `\"ch1.rpy:123\"`），不要改文件名或行号。")
    L.append("- 值：改动后的**整行译文文本**（不要带外层英文双引号，不要带角色名前缀，不要重复写键里的行号）。")
    L.append("- **没改的行不要出现在 JSON 里**；本批如果都不需要改，就写 `{}`。")
    L.append("- 不要自己改 tl 文件、不要自己跑回填或改账本；产出 fixes 文件即完成本批任务。")
    L.append("")
    L.append("## 剧本")
    L.append("")
    L.extend(_script_block(items, mode=mode, with_orig=False))
    return "\n".join(L) + "\n"


def find_glossary(project_root):
    """探测项目根术语表：``glossary.json`` 优先，其次 ``术语表.xlsx``。"""
    for name in ("glossary.json", "术语表.xlsx"):
        p = Path(project_root) / name
        if p.is_file():
            return str(p)
    return None


STYLE_CARD_MAX_CHARS = 1200


def find_style_card(*roots):
    """向上探测项目风格卡 ``<项目根>/.cache/style.md``（可选，找不到不告警）。"""
    for r in roots:
        if not r:
            continue
        p = Path(r)
        base = p if p.is_dir() else p.parent
        for up in (base, base.parent, base.parent.parent):
            cand = up / ".cache" / "style.md"
            if cand.is_file():
                return cand
    return None


def read_style_card(path):
    """读风格卡正文并截到上限；读不到返回 None。"""
    if not path:
        return None
    try:
        text = Path(path).read_text(encoding="utf-8-sig").strip()
    except OSError:
        return None
    if not text:
        return None
    if len(text) > STYLE_CARD_MAX_CHARS:
        text = text[:STYLE_CARD_MAX_CHARS].rstrip() + "\n…（风格卡超长，已截断）"
    return text


def load_glossary_pairs(glossary_path):
    """读术语表为 ``[(原文, 译文)]``（支持扁平 ``glossary.json``；xlsx 需本机有 openpyxl）。"""
    if not glossary_path:
        return []
    low = str(glossary_path).lower()
    try:
        if low.endswith(".json"):
            raw = json.loads(Path(glossary_path).read_text(encoding="utf-8-sig")) or {}
            if not isinstance(raw, dict):
                return []
            return [(k.strip(), v.strip() if isinstance(v, str) else "")
                    for k, v in raw.items() if isinstance(k, str) and k.strip()]
        if low.endswith(".xlsx"):
            from openpyxl import load_workbook
            wb = load_workbook(glossary_path, read_only=True, data_only=True)
            ws = wb.active
            pairs = []
            for row in ws.iter_rows(min_row=2, values_only=True):
                if row and row[0]:
                    src = str(row[0]).strip()
                    dst = str(row[1]).strip() if len(row) > 1 and row[1] else ""
                    if src:
                        pairs.append((src, dst))
            wb.close()
            return pairs
    except Exception:
        return []
    return []


def glossary_hits_for_items(pairs, items, limit=None):
    """只取本批正文命中的术语（ASCII 原词按词界 >=3 字符，中文译名 >=2 字符）。"""
    blob = "\n".join((e.get("orig") or "") + "\n" + (e.get("trans") or "") for e in items)
    hits = []
    for src, dst in pairs:
        found = bool(len(src) >= 3 and re.search(
            r"(?<![A-Za-z])" + re.escape(src) + r"(?![A-Za-z])", blob))
        if not found and dst and len(dst) >= 2 and dst in blob:
            found = True
        if found:
            hits.append((src, dst or src))
    if limit is not None and len(hits) > limit:
        hits = hits[:limit]
    return hits


def find_glossary_notes(glossary_path):
    """探测与术语表同目录的 ``glossary_notes.json``（找不到返回 None，不报错）。"""
    if not glossary_path:
        return None
    p = Path(glossary_path).with_name("glossary_notes.json")
    return str(p) if p.is_file() else None


def load_glossary_notes(notes_path):
    """读极简备注 → ``(term_notes, speaker_notes)``。

    支持两种写法：扁平 ``{"词": "备注"}``；或 ``{"terms": {...}, "speakers": {...}}``
    （``speakers`` 键为剧本里的说话人代号，如 ``c_kurumi``）。读不到/格式不对返回空字典。
    """
    if not notes_path:
        return {}, {}
    try:
        raw = json.loads(Path(notes_path).read_text(encoding="utf-8-sig")) or {}
    except (OSError, ValueError):
        return {}, {}
    if not isinstance(raw, dict):
        return {}, {}

    def _clean(d):
        if not isinstance(d, dict):
            return {}
        return {k.strip(): v.strip() for k, v in d.items()
                if isinstance(k, str) and k.strip() and isinstance(v, str) and v.strip()}

    if isinstance(raw.get("terms"), dict) or isinstance(raw.get("speakers"), dict):
        return _clean(raw.get("terms") or {}), _clean(raw.get("speakers") or {})
    return _clean(raw), {}


def speaker_notes_for_items(speaker_notes, items):
    """按本批实际出现的说话人代号取备注（首次出现顺序去重，只给命中的）。"""
    if not speaker_notes:
        return []
    seen, out = set(), []
    for e in items:
        ch = (e.get("char") or "").strip()
        if ch and ch not in seen and ch in speaker_notes:
            seen.add(ch)
            out.append((ch, speaker_notes[ch]))
    return out


def _batch_id(items):
    first = items[0]
    return f"{first['file']}:{first['line']}"


def find_project_root(tl_dir=None, out_dir=None, explicit=None):
    """确定账本所属项目根（``.cache/<flow>_state.json`` 所在目录）。"""
    if explicit:
        return Path(explicit).resolve()
    if tl_dir:
        base = Path(tl_dir).resolve()
        candidates = [base] + list(base.parents)
        for p in candidates:
            try:
                rel = base.relative_to(p).parts
            except ValueError:
                continue
            if len(rel) >= 2 and rel[0] == "game" and rel[1] == "tl":
                return p
        for p in candidates:
            if (p / "game").is_dir():
                return p
    if out_dir:
        cur = Path(out_dir).resolve()
        for p in [cur] + list(cur.parents):
            if p.name == ".cache":
                return p.parent
    return None


def _atomic_write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def _collect_disk_batches(out):
    """扫描输出目录现有 ``batch_NNN.json``（不含 _superseded），返回 [(no, path, rows)]。"""
    found = []
    for p in sorted(out.glob("batch_*.json")):
        m = BATCH_FILE_RE.match(p.name)
        if not m:
            continue
        try:
            rows = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if isinstance(rows, list) and rows:
            found.append((int(m.group(1)), p, rows))
    found.sort(key=lambda x: x[0])
    return found


def main(argv=None):
    ap = argparse.ArgumentParser(description="批次规划：polish 润色 / review 审稿切批 + 提示词（不改 tl）")
    ap.add_argument("source", nargs="?", help="可选位置参数：tl 目录或条目池 JSON（等价于 --tl / --pool）")
    ap.add_argument("--tl", help="tl 目录（直接从这里抽取条目并回扫场景 label）")
    ap.add_argument("--pool", help="extract_say.py 输出的条目池 JSON（与 --tl 二选一）")
    ap.add_argument("--mode", choices=["polish", "review"], default="polish",
                    help="polish=润色（默认只给译文）/ review=审稿（每行给原文+译文对照）；默认 polish")
    ap.add_argument("--project", help="项目根目录（账本写到 <项目>/.cache/ 下；不给则自动推断）")
    ap.add_argument("-o", "--out", help="批次输出目录（默认 <项目根>/.cache/polish 或 .cache/review）")
    ap.add_argument("--lang", default=None, help="目标语言码或语言名（默认从 --tl 末段目录名推断）")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help=f"每批目标条数（默认 {DEFAULT_BATCH_SIZE}）")
    ap.add_argument("--max-chars", type=int, default=None, metavar="N", help="按批内原文+译文总字数预算装批（可选）")
    ap.add_argument("--with-orig", action="store_true", help="仅 polish 模式：每行也附上原文对照（默认只给译文）")
    ap.add_argument("--context-lines", type=int, default=0, metavar="N", help="给每行附同场景前后 N 条参考（默认 0 关闭）")
    ap.add_argument("--skip-placeholders", action="store_true", help="额外跳过 '...' 等纯标点占位行（空译文始终跳过）")
    ap.add_argument("--glossary", help="术语表路径（默认探测项目根 glossary.json）")
    ap.add_argument("--notes", help="角色/人名极简备注 JSON（默认探测 glossary.json 同目录 glossary_notes.json）")
    ap.add_argument("--style", help="风格卡路径（默认向上探测 .cache/style.md，找不到不报错）")
    ap.add_argument("--reset", action="store_true", help="重切未完成批次：旧未完成批次文件移入 _superseded/；已完成(done)批次仍跳过")
    ap.add_argument("--include-done", action="store_true", help="显式允许已完成(done)批次也重新入批（默认防重润跳过）")
    args = ap.parse_args(argv)

    # 位置参数 source 自动归到 --tl 或 --pool
    tl_dir, pool_path = args.tl, args.pool
    if args.source and not tl_dir and not pool_path:
        sp = Path(args.source)
        if sp.is_dir():
            tl_dir = str(sp)
        elif sp.suffix.lower() == ".json":
            pool_path = str(sp)
        else:
            print(f"[ERROR] source 既不是目录也不是 JSON 文件: {args.source}")
            return 2

    if not tl_dir and not pool_path:
        print("[ERROR] 请给 --tl <tl目录> 或 --pool <条目池JSON>（或位置参数传 tl 目录）")
        return 2
    if tl_dir and not Path(tl_dir).is_dir():
        print(f"[ERROR] tl 目录不存在: {tl_dir}")
        return 2

    out = Path(args.out).resolve() if args.out else None
    project_root = find_project_root(tl_dir, str(out) if out else None, args.project)
    if out is None:
        if project_root is None:
            print("[ERROR] 推断不出项目根，请显式传 -o <输出目录>（及 --project <项目根>）")
            return 2
        out = project_root / ".cache" / ("polish" if args.mode == "polish" else "review")
    out.mkdir(parents=True, exist_ok=True)
    if project_root is None:
        # 给了 -o 但找不到项目根：账本落在 <out>/ledger_root/.cache，不污染别处
        project_root = out
    ledger_flow = "polish" if args.mode == "polish" else "review"

    try:
        ledger = state_ledger.load(str(project_root), ledger_flow)
    except state_ledger.LedgerError as exc:
        print(f"[ERROR] 读账本失败：{exc}")
        return 2
    if ledger is None:
        ledger = state_ledger.empty_ledger(ledger_flow, phase="P1" if ledger_flow == "polish" else "R1")
    done_ids = set(ledger.get("done") or [])

    # 读取条目池
    if tl_dir:
        entries = list(iter_say_entries(tl_dir))
    else:
        if not Path(pool_path).is_file():
            print(f"[ERROR] 条目池文件不存在: {pool_path}")
            return 2
        try:
            entries = json.loads(Path(pool_path).read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as exc:
            print(f"[ERROR] 条目池读取失败: {exc}")
            return 2
        if not isinstance(entries, list):
            print("[ERROR] 条目池顶层必须是数组")
            return 2

    target_lang = resolve_language(args.lang) if args.lang else (
        resolve_language(Path(tl_dir).name) if tl_dir else None)
    if tl_dir:
        tl_dir = str(Path(tl_dir).resolve())
    scene_map = load_scene_map(tl_dir) if tl_dir else {}
    if tl_dir and not scene_map:
        print(f"[提示] {tl_dir} 未匹配到 translate 块标签，按文件顺序分场景切批")
    entries = attach_scenes(entries, scene_map)
    entries.sort(key=lambda e: (e.get("file", ""), e.get("line", 0)))

    # 扫描磁盘已有批次，与账本 done 对照确定跳过集
    disk_batches = _collect_disk_batches(out)
    skip_keys = set()
    superseded_dir = out / "_superseded"
    for _no, p, rows in disk_batches:
        bid = f"{rows[0]['file']}:{rows[0]['line']}"
        is_done = bid in done_ids
        will_reissue = (is_done and args.include_done) or (not is_done and args.reset)
        if will_reissue:
            # 被重发的旧批次统一移入 _superseded（不直接删），避免新旧两份批次文件并存重复计数
            superseded_dir.mkdir(parents=True, exist_ok=True)
            for f in (p, p.with_name(p.stem + ".prompt.md")):
                if f.exists():
                    f.replace(superseded_dir / f.name)
            print(f"[reset] 旧批次归档至 _superseded 后重切: {p.name}")
        else:
            # 不重发的批次（未完成的已发放批，或未开 include-done 的 done 批）→ 其行跳过防重
            for r in rows:
                skip_keys.add((r.get("file"), r.get("line")))

    before = len(entries)
    non_empty = [e for e in entries if (e.get("trans") or "").strip()]
    skipped_empty = before - len(non_empty)
    entries = [e for e in non_empty if (e.get("file"), e.get("line")) not in skip_keys]
    if args.skip_placeholders:
        entries = [e for e in entries if not set(e["trans"].strip()) <= PLACEHOLDER_CHARS]

    if skipped_empty:
        print(f"跳过空译文 {skipped_empty} 条（漏翻请先用 autotranslate 补齐，润色/审稿不填空）")
    if not entries:
        print("没有需要切批的条目（可能全部已完成、已发放或均为空译文）。账本保持不变。")
        return 0

    if args.context_lines > 0:
        # 在全量有译文池上取上下文（跳过集只是不重发，上下文仍应参考真实前后句）
        full_sorted = sorted(non_empty, key=lambda e: (e.get("file", ""), e.get("line", 0)))
        attach_context(full_sorted, args.context_lines)
        ctx_map = {(e["file"], e["line"]): (e.get("ctx_prev"), e.get("ctx_next")) for e in full_sorted}
        for e in entries:
            pv, nx = ctx_map.get((e["file"], e["line"]), (None, None))
            if pv:
                e["ctx_prev"] = pv
            if nx:
                e["ctx_next"] = nx

    glossary_hint = args.glossary or (find_glossary(project_root) if project_root else None)
    glossary_pairs = load_glossary_pairs(glossary_hint) if glossary_hint else []
    notes_path = args.notes or find_glossary_notes(glossary_hint)
    term_notes, speaker_notes = load_glossary_notes(notes_path)

    style_path = Path(args.style) if args.style else find_style_card(out, project_root, tl_dir)
    style_card = read_style_card(style_path)
    if args.style and not style_card:
        print(f"[ERROR] --style 指定的文件不存在或为空：{args.style}")
        return 2

    batches = plan(build_scene_segments(entries), args.batch_size, args.max_chars)
    next_no = (disk_batches[-1][0] if disk_batches else 0) + 1
    written = []
    for items, scenes, split in batches:
        no = next_no
        next_no += 1
        stem = f"batch_{no:03d}"
        bid = _batch_id(items)
        json_path = out / f"{stem}.json"
        prompt_path = out / f"{stem}.prompt.md"
        fixes_path = out / f"fixes_{no:03d}.json"

        _atomic_write_text(json_path, json.dumps(
            [_entry_for_apply(e) for e in items], ensure_ascii=False, indent=1) + "\n")
        _atomic_write_text(prompt_path, render_prompt(
            no, items, scenes, split, mode=args.mode,
            glossary_hint=glossary_hint,
            glossary_hits=glossary_hits_for_items(glossary_pairs, items) if glossary_pairs else None,
            target_lang=target_lang, style_card=style_card,
            fixes_path=str(fixes_path), batch_id=bid,
            term_notes=term_notes, speaker_notes=speaker_notes))

        state_ledger.decide(ledger, [(f"batch:{no:03d}", f"{bid} | {len(items)}条 | {stem}")])
        written.append((no, stem, bid, len(items)))

    # 计算 next：按编号顺序找第一个未标 done 的批次
    done_now = set(ledger.get("done") or [])
    pending_desc = []
    for no, p, rows in _collect_disk_batches(out):
        bid = f"{rows[0]['file']}:{rows[0]['line']}"
        if bid not in done_now:
            pending_desc.append(f"batch_{no:03d}.prompt.md（批ID {bid}）")
    next_step = (f"审下一批：{pending_desc[0]}" if pending_desc
                 else "全部批次均已标 done；跑 tcheck / 官方 lint 做终检")

    # 把「切批完成」本身记进 done：里程碑幂等去重，且让账本刚切完批即通过 validate（非空 done）
    state_ledger.advance(ledger, done=[f"切批({args.mode}):{out}"],
                         next_step=next_step, phase="P1" if ledger_flow == "polish" else "R1")
    try:
        ledger_file = state_ledger.save(str(project_root), ledger, ledger_flow)
    except state_ledger.LedgerError as exc:
        print(f"[ERROR] 写账本失败：{exc}")
        return 2

    print(f"模式: {args.mode} | 本次新切 {len(written)} 批 -> {out}")
    if written:
        first_stem = written[0][1]
        last_stem = written[-1][1]
        print(f"批次范围: {first_stem} ~ {last_stem}；对应提示词: {first_stem}.prompt.md 等")
    print(f"统一账本: {ledger_file}（用 renpy-tools-cli.py state show <项目> --flow {ledger_flow} 查看）")
    print("\n下一步（对每一批）：")
    verb = "审稿" if args.mode == "review" else "润色"
    print(f"  1. 按 batch_NNN.prompt.md {verb}，只把改动行写进同目录 fixes_NNN.json")
    print(f"  2. python merge_polish.py --pool \"{out / 'batch_NNN.json'}\" --fixes \"{out / 'fixes_NNN.json'}\" -o \"{out / 'apply_NNN.json'}\"")
    tl_for_cmd = tl_dir or "<tl目录>"
    cli_dir = _HERE.parent
    print(f"  3. python \"{cli_dir / 'translate' / 'autotranslate.py'}\" apply \"{tl_for_cmd}\" --input \"{out / 'apply_NNN.json'}\" --overwrite --dry-run")
    print(f"     核对 [SKIP] 后去掉 --dry-run 实写（自动 .bak、保留换行、校验标签与变量）")
    print(f"  4. 该批落盘无误后标完成（后续重跑不会再发这批）：")
    print(f"     python \"{cli_dir / 'renpy-tools-cli.py'}\" state advance \"{project_root}\" --flow {ledger_flow} --done \"<该批ID>\"")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
