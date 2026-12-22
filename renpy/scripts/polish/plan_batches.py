#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""润色批次规划：切批 + 场景边界 + 提示词装上下文 + 批次账本。

用法::

    python plan_batches.py --pool entries.json --tl <tl目录> \\
        [--candidates cand.json qcand.json] [--batch-size 200] \\
        [--control-sample 20 --control-seed 42] \\
        -o <项目根>/.cache/polish/

为什么需要这个脚本（2026-10-11，Dissonance 0.14 实测 44,387 条 say 条目）:
``references/translation_polish.md`` 的策略一写了「~200 句/批」「在
polish_state.json 维护批次状态」，但没有任何脚本产出它们——切批、场景分组、
提示词装上下文、账本全靠人手工做。本脚本把这几件事合成一次遍历。

## 三条硬约束（写进工具本身，不靠人自觉）

1. **场景段不被劈开**：以 `translate <lang> <label>_<hash>:` 的 label 为边界，
   按 ~150 条上限合并**相邻**场景（默认 150；100/150/200/300 四档实测对比见
   references/translation_polish.md「批次大小实测」：200 偏大、150 平衡、100 质量优先）。
   实测：连续同场景段共 3,637 个，最长 223 条、中位数仅 1 条——所以「每场景一批」
   会切出数千批，比不切还糟。只有单场景超过上限才按条切，并标 ``split: true``
   让下一批从同一场景续。
2. **已 consumed 的批次不再产出**：落实「润色只做一轮，越润越差」的实测结论。
   重跑同一命令，已完成的批次不会被重新生成。
3. **不碰写入通道**：本脚本只产出批次 JSON / 提示词 / 账本；回填仍走
   ``merge_polish.py`` + ``autotranslate.py apply --overwrite``。

## 刻意保持简单（2026-10-18）

曾经提供 ``--auto-screen``（内置跑两个筛行器）与 ``--direct-fixes``（预载规则层
改写结果）。两者都删了，因为各自都有一条更简单的等价路径：

- 要筛行：``screen_suspicious.py`` / ``screen_quality.py`` 各自产出 JSON，再
  ``--candidates a.json b.json`` 传入——筛行规则因此只有一个维护处。
- 要先过规则层：``direct_polish.py --apply`` 写回 tl，重新 ``extract_say.py``
  抽条目，再跑本脚本。多一次抽取，换来不必在切批器里维护第二份改写状态。

留下的选项各司其职，没有第二条路做同一件事。

产出（都在 ``-o`` 目录）：

- ``batch_NNN.json``      —— 锚点齐全，可直接进 merge_polish / apply
- ``batch_NNN.prompt.md`` —— 每批自带角色表、禁改清单、术语表指向（xlsx 术语表时只注入本批命中的术语）+ 连续剧本
- ``polish_state.json``   —— 批次号 / file 范围 / 行数 / consumed，跨会话续跑
- ``control_001.json`` / ``control_001.prompt.md`` —— 可选控制样本（--control-sample），
  从候选同文件的非候选行里抽 N 条，用于对比改动率、估筛行漏检率；不进 batches 账本
"""

import argparse
import hashlib
import io
import json
import os
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "shared"))
from allowlist import is_allowed, load_allowlist_set  # noqa: E402
from polish_criteria import (  # noqa: E402
    banned_for_prompt,
    labels_for_prompt,
    pragmatics_for_prompt,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
else:  # pragma: no cover
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

#: `translate schinese foo_1234abcd:` —— 去掉末尾 8 位哈希得到场景名。
LABEL_RE = re.compile(r"^translate\s+\w+\s+([A-Za-z_][\w]*?)(?:_([0-9a-f]{8}))?\s*:\s*$")

DEFAULT_BATCH_SIZE = 150
DEFAULT_CONTROL_SEED = 42

#: 按批自适应审稿力度（2026-11-29）。判据 = 批内带 hits 的条目里命中「书面词」的占比：
#: 书面腔是段级问题，大片命中说明整段口吻都偏书面，逐行微调改不动，才放开整段重写；
#: 零散命中只需防守式最小改动。阈值是初值，待项目实测校准；无 hits 信号一律 normal。
INTENSITY_DENSE_RATIO = 0.6   # ≥ 此占比 → dense（整段重写口吻）
INTENSITY_LOW_RATIO = 0.2     # ≤ 此占比 → low（只改真别扭行）
INTENSITY_LEVELS = ("low", "normal", "dense")


def classify_intensity(items):
    """按批内书面词命中密度定审稿档位，返回 ``(level, diag)``。

    只读取筛行器现成的 ``hits`` 标签（screen_suspicious 写入），不引入新数据源；
    screen_quality 的无 hits 条目不计入分母。无任何 hits 信号时回 normal（不擅自改力度）。
    diag 供账本/stdout 复盘，不进 prompt。
    """
    tagged = [e for e in items if isinstance(e.get("hits"), list)]
    if not tagged:
        return "normal", {"signal": "none"}
    written = sum(1 for e in tagged
                  if any(str(h).startswith("书面词") for h in e["hits"]))
    ratio = written / len(tagged)
    diag = {"ratio": round(ratio, 3), "written": written, "tagged": len(tagged)}
    if ratio >= INTENSITY_DENSE_RATIO:
        return "dense", diag
    if ratio <= INTENSITY_LOW_RATIO:
        return "low", diag
    return "normal", diag

#: 提示词里必须写死的禁改清单。来源：translation_polish.md 策略一步骤 3 +
#: polish/README.md 实测注意（裸 % 在 safe_text=False 下直接崩溃）。
DO_NOT_TOUCH = [
    "`{tag}` 文本标签（`{i}` `{b}` `{w}` `{cps=…}` 等）—— 一个字符都不许动",
    "`[var]` / `[var!t]` 插值及其转换标志 —— 不许改写、不许增删",
    "`%%`（百分号必须成对）—— 裸 `%` 在 `config.safe_text=False` 下显示到该行直接崩溃",
    "`\\n` `\\\"` `[[` 等转义符 —— 不许擅自展开或删除",
    "行号、`# game/...` 路径注释、`translate` 块结构 —— 只改译文内容",
]


def load_scene_map(tl_dir):
    """回扫 tl 目录，建立 ``(文件名, 行号) -> 场景名``。

    ``extract_say.py`` 的条目没有场景字段，这是当前数据结构唯一的硬缺口。
    返回 dict；tl 目录不可读时返回空 dict（调用方降级为按文件顺序切批）。
    """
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
            m = LABEL_RE.match(line)
            if m:
                out[(rel, i)] = m.group(1)
    return out


def attach_scenes(entries, scene_map):
    """给条目补 ``scene`` 字段。

    条目的 ``line`` 是原文注释行号，而场景 label 在它上面 1~2 行
    （`translate` 行 → 空行 → 原文注释）。从 line 往上找最近的 label。
    """
    if not scene_map:
        for e in entries:
            e["scene"] = ""
        return entries
    for e in entries:
        fname, line = e.get("file"), e.get("line")
        scene = ""
        for back in range(0, 6):  # label 行到原文注释行最多隔几行空行/注释
            hit = scene_map.get((fname, line - back))
            if hit:
                scene = hit
                break
        e["scene"] = scene or Path(fname).stem
    return entries


def build_scene_segments(entries):
    """按 (file, scene) 的**连续**出现切成段，保持原有顺序。

    同一场景在文件里出现多次（如 menu 复用）会成为多个段，这是对的——
    它们本来就不连续，硬合并会把无关文本塞进同一批。
    """
    segments = []
    cur_key, cur = None, []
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


def plan(segments, batch_size, max_chars=None):
    """把场景段装进批次：不劈开段，除非单段超限。

    超过上限的段按条切，且每个被切开的子批都标 ``split: true``
    （提示：本批与相邻批属于同一场景，术语与语气要一致）。

    2026-11-23 新增 ``max_chars``（批内译文总字数预算）。固定 150 行的问题
    是「行数」而不是「体量」在驱动开销：短对白批只占长批三分之一的 token。
    给了预算就按体量装批（行数上限放宽到 ``batch_size*2`` 防单批过大），
    段仍不劈开；单段自己超预算时按条切。``None`` 保持纯行数旧行为。
    """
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
        over_rows = cur and cur_size + len(items) > hard_cap
        over_budget = (max_chars is not None and cur
                       and cur_chars + seg_chars > max_chars)
        if over_rows or over_budget:
            _flush()
        big = len(items) > hard_cap or (max_chars is not None and seg_chars > max_chars)
        if big:
            # 单场景本身超限：按条切成若干子批（行数与字数两个约束同时生效）
            _flush()
            chunks, chunk, chunk_chars = [], [], 0
            for e in items:
                w = _char_weight(e)
                if chunk and (len(chunk) >= batch_size
                              or (max_chars is not None
                                  and chunk_chars + w > max_chars)):
                    chunks.append(chunk)
                    chunk, chunk_chars = [], 0
                chunk.append(e)
                chunk_chars += w
            if chunk:
                chunks.append(chunk)
            for ch in chunks:
                # len(chunks) > 1 表示本场景被切开，标记提示 AI 保持术语/语气一致
                batches.append((ch, [scene], len(chunks) > 1))
        else:
            cur.extend(items)
            if scene not in cur_scenes:
                cur_scenes.append(scene)
            cur_size += len(items)
            cur_chars += seg_chars
    _flush()
    return batches


def _char_weight(e):
    """条目的体量权重：译文长度（按剧本块截断上限封顶，避免超长行独占预算）。"""
    return min(len(e.get("trans") or ""), SCRIPT_MAX_CHARS)


def file_digests(entries):
    """按文件分组的条目指纹（file → sha1(行号+原文+译文)）。

    增量续跑的判据：**文件内容没变 + 该文件的批次都已 consumed** → 这一轮
    不必重排。全量重跑一个 4 万字项目时，靠它跳过已润过的章节。
    """
    buckets = {}
    for e in entries:
        buckets.setdefault(e.get("file"), []).append(
            (e.get("line"), e.get("orig") or "", e.get("trans") or "")
        )
    out = {}
    for fname, rows in buckets.items():
        rows.sort()
        h = hashlib.sha1()
        for line, orig, trans in rows:
            h.update(f"{line}\x1f{orig}\x1f{trans}\x1e".encode("utf-8"))
        out[fname] = h.hexdigest()
    return out


def attach_context(entries, n=1):
    """给条目补 ``ctx_prev`` / ``ctx_next``：同文件同场景相邻的 n 条译文。

    候选模式（--candidates）只润可疑行，行与行在剧本里原本相连，筛行后
    却成了散点——审稿者看不到「这句接上一句」，连贯性问题就判不出来。
    上下文只作为参考文本嵌进候选行，**不进批次条目**（不扩大批次体积、
    不产生新的回填锚点）。
    """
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
            e["ctx_prev"] = prev_text[:120]
        if next_text:
            e["ctx_next"] = next_text[:120]
    return entries


def _is_reviewable_entry(e):
    """控制样本只抽有译文、非纯占位的行；空行/“...”没有审稿价值。"""
    trans = (e.get("trans") or "").strip()
    return bool(trans) and not set(trans) <= set(".… 　")


def select_control_sample(entries, wanted=None, n=20, seed=DEFAULT_CONTROL_SEED):
    """从候选同文件的非候选行里确定性抽 n 条，用于估计筛行漏检率。

    控制样本不是批次：不进 ``polish_state.json`` 的 ``batches``，单独记在
    ``control`` 键下。抽法按 (file,line) 排序后 ``random.Random(seed).sample``，
    同种子同样本，便于跨轮比较；候选同文件限定让控制组与候选组同源，避免
    拿「剧本区」的候选去对比「UI 区」的非候选。
    """
    if n <= 0:
        return []
    wanted = wanted or set()
    scope_files = {f for f, _line in wanted} if wanted else None
    pool = []
    for e in entries:
        key = (e.get("file"), e.get("line"))
        if key in wanted:
            continue
        if scope_files is not None and e.get("file") not in scope_files:
            continue
        if not _is_reviewable_entry(e):
            continue
        pool.append(e)
    pool.sort(key=lambda e: (e.get("file", ""), e.get("line", 0)))
    picked = random.Random(seed).sample(pool, min(n, len(pool)))
    picked.sort(key=lambda e: (e.get("file", ""), e.get("line", 0)))
    return picked


def _entry_for_apply(e, new_trans=None):
    """条目 → apply 批次条目（锚点齐全）。"""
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


def load_state(out_dir):
    p = Path(out_dir) / "polish_state.json"
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            pass
    return {"batches": [], "version": 1}


#: 剧本块里单行原文/译文超过此长度才截断。审稿要读完整句子才谈得上"通不通顺"，
#: 旧版一律截到 90 字，实测 39.4% 的行原文被砍断（44,387 条里 17,485 条），
#: 模型看到半句既判断不了语病，也判断不了前后衔接。
SCRIPT_MAX_CHARS = 400

#: Tier B —— 这些行**只看译文改不动**，必须对照原文，否则只能瞎猜。
#: 实测（Dissonance 0.14，44,387 条）命中约 350 条 ≈ 0.8%；其余 99% 只给译文即可，
#: 省一半 prompt 体积。取向是「宁可漏标不可误标」：误标只是多看一眼原文，
#: 漏标则会让审稿者在没有依据的情况下改写语义（实测教训：把 `私室` 猜成「包厢」）。
TIER_B_RULES = [
    (re.compile(r"[A-Za-z]{3,}"), "外文残留：可能漏翻，也可能是刻意的原文保留"),
    (re.compile(r"[\u3041-\u30ff]"), "假名残片：日文残留"),
    (re.compile(r"[（(]\s*[?？]+\s*[)）]"), "译者留下的疑虑标记"),
]

#: 长度比下界：英文词数 → 中文字数的期望倍率约 1.2；低于 0.8 视为疑似漏译。
_LEN_RATIO_MIN = 0.8
_EN_WORD_MIN = 6


def _strip_markup(text):
    """剥掉 {标签} 与 [插值]，避免把结构当外文残留、或把标签算进长度比。"""
    text = re.sub(r"\{[^}]*\}", "", text)
    return re.sub(r"\[[^\]]*\]", "", text)


def classify_entry(e, allow=frozenset()):
    """判定该行是 Tier A（只看译文）还是 Tier B（须对照原文）。

    返回 ``("A", [])`` 或 ``("B", [信号, ...])``。

    分层依据：语病、语序、冗余、语气一律 Tier A——中文母语审稿人读译文就能判断；
    只有**语义、术语、完整性**存疑时才升级到 B，因为那正是「看译文硬改」会出事
    的地方。纯占位行（``...``）归 A 但无可审内容。

    ``allow``（``shared/allowlist`` 的归一集合）里的外文专名是**刻意保留原文**：
    残留全部命中白名单时，外文残留不再是升级信号（避免 MMORPG/FF14 这类
    保留原文的专名把整批行误标成 Tier B）。
    """
    orig = e.get("orig") or ""
    trans = e.get("trans") or ""
    if not trans.strip() or set(trans.strip()) <= set(".… 　"):
        return "A", []

    natural = _strip_markup(trans)
    reasons = []
    for pat, msg in TIER_B_RULES:
        if not pat.search(natural):
            continue
        if allow and msg.startswith("外文残留"):
            left = [f for f in re.findall(r"[A-Za-z]{3,}", natural)
                    if not is_allowed(f, allow)]
            if not left:      # 残留全是刻意保留的专名
                continue
        reasons.append(msg)

    words = len(re.findall(r"[A-Za-z']+", orig))
    if words >= _EN_WORD_MIN:
        ratio = len(_strip_markup(trans)) / words
        if ratio < _LEN_RATIO_MIN:
            reasons.append(f"长度比 {ratio:.2f}（疑似漏译或过度压缩）")

    return ("B", reasons) if reasons else ("A", [])


def _one_line(text):
    """把可能含换行/竖线的文本压成单行可读形式（剧本块不是 markdown 表格了）。"""
    return (text or "").replace("\\", "\\\\").replace("\n", "\\n")


def _script_block(items, allow=frozenset()):
    """把条目渲染成连续剧本块，按 Tier 分层给料。

    Tier A（语病/语序/冗余/语气）—— 只给译文。这类问题中文母语读译文就能判断，
    原文是多余的，占一半 prompt 体积。实测占全库 99%。
    Tier B（外文残留/假名/长度比异常）—— 给原文+译文。这类是语义与完整性问题，
    只看译文改就是瞎猜（实测教训：把 `私室` 猜成「包厢」）。

    为什么不是表格：表格把每行变成独立四元组，审稿者看不到"这句接上一句"，
    也看不到同一个人在连续对白里的语气变化——那恰恰是"上下文流畅"的全部。
    剧本块按原始出现顺序排列，保留 `file:line` 锚点以便回填。
    """
    out = []
    cur_scene = object()   # 哨兵：保证第一个场景一定打印标题
    for e in items:
        scene = e.get("scene", "")
        if scene != cur_scene:
            cur_scene = scene
            title = scene or "(无场景名)"
            out.append(f"### 场景：`{title}`")
        anchor = f"`{e['file']}:{e['line']}`"
        tier, reasons = classify_entry(e, allow)
        orig = _one_line(e.get("orig"))
        trans = _one_line(e.get("trans"))
        if len(orig) > SCRIPT_MAX_CHARS:
            orig = orig[:SCRIPT_MAX_CHARS] + "…"
        if len(trans) > SCRIPT_MAX_CHARS:
            trans = trans[:SCRIPT_MAX_CHARS] + "…"
        char = e.get("char") or ""
        who = char if char else "旁白"
        prev_ctx = _one_line(e.get("ctx_prev"))
        next_ctx = _one_line(e.get("ctx_next"))
        if tier == "B":
            out.append(f"{anchor} {who}：  ⚠ {reasons[0]}")
            out.append(f"  原：{orig}")
            out.append(f"  译：{trans}")
        else:
            out.append(f"{anchor} {who}：")
            out.append(f"  {trans}")
        # 候选模式的相邻台词：只作连贯性参考，不是待改行
        if prev_ctx:
            out.append(f"  ⤴ 前：{prev_ctx}")
        if next_ctx:
            out.append(f"  ⤵ 后：{next_ctx}")
    return out


def find_glossary(project_root):
    """探测术语表：术语表.xlsx（make_glossary.py 产物）优先于 翻译结果.md。

    实测教训：拿 .cache 里的 glossary_draft 核对覆盖会漏掉 2/3 条目（16 vs 47），
    因为 draft 只是取证中间产物，定稿在 xlsx。润色必须看定稿。
    """
    for name in ("术语表.xlsx", "翻译结果.md"):
        p = Path(project_root) / name
        if p.is_file():
            return str(p)
    return None


#: 风格卡注入上限（字符）。五条规则实测 200~400 字，超过说明用户把整份设定
#: 书塞进来了——截断保住前五条，提示词里不留半截长文。
STYLE_CARD_MAX_CHARS = 1200


def find_style_card(*roots):
    """探测项目风格卡 `<项目根>/.cache/style.md`（translation_workflow.md 第 1 节）。

    风格是规则不是词条：称谓敬语 / 脏话强度 / 语体 / 成语与网络语 / 数字格式。
    它回答的是「这个项目该口语到什么程度」——不进术语表（那是译名），也不进账本
    （那是进度），但每批提示词都要带上，否则同一 agent 换项目会沿用上一轮的隐式
    习惯：A 项目贵族腔、B 项目全口语，两边的默认判断互相污染。

    2026-12-06 补：此前文档声称「每批提示词注入」，实际 render_prompt 没有任何
    style 入口，风格卡只躺在文档里，语域跟随角色只能靠模型从上下文自己猜说话人。
    """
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
    """读风格卡正文，去掉空行噪音并截到上限；读不到返回 ``None``。"""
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
    """读术语表为 [(原文, 译文)]，供「本批命中术语」注入用。

    只认 AiNiee 三栏 xlsx（make_glossary.py 产物：原文|译文|备注，第 1 行表头）。
    文件不是 .xlsx、openpyxl 缺失或读失败都返回 []——调用方退回「指向术语表文件」
    的老行为，不因术语表不可读而中断切批。
    """
    if not glossary_path or not str(glossary_path).lower().endswith(".xlsx"):
        return []
    try:
        from openpyxl import load_workbook
    except Exception:
        return []
    try:
        wb = load_workbook(glossary_path, read_only=True, data_only=True)
        ws = wb.active
        pairs = []
        for row in ws.iter_rows(min_row=2, values_only=True):
            if not row or not row[0]:
                continue
            src = str(row[0]).strip()
            dst = str(row[1]).strip() if len(row) > 1 and row[1] else ""
            if src:
                pairs.append((src, dst if dst and dst != src else ""))
        wb.close()
        return pairs
    except Exception:
        return []


def glossary_hits_for_items(pairs, items, limit=None):
    """本批命中的术语：原词出现在 orig 或译名出现在 trans。

    长词才算（ASCII 原词 ≥ 3 字符且按词界匹配，中文译名 ≥ 2 字符），避开 "a"/"I"
    这类短词命中一片。只用于提示词「本批先看这些」，不是判定；不全也不判错。
    """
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


def render_prompt(batch_no, items, scenes, split, chars, prev_terms,
                  glossary_hint, context_hint=None, allow=frozenset(),
                  tl_hint=None, intensity="normal", control=False,
                  style_card=None, glossary_hits=None):
    """生成一批的提示词：AI 拿到就能直接开工，不用再去翻流程文档。

    2026-10-18 从"机翻矫正表"改为"连续剧本审稿"。旧版把每行渲染成
    `| file:line | 角色 | 原文 | 译文 |` 表格且一律截断到 90 字，并要求
    "去翻译腔/改口语/修正语法"三件事——等于鼓励逐行找茬，违背本项目自己的
    实测结论"润色只做一轮、越润越差"。新版按场景连成剧本块、不截断长句、
    并明确允许"不改"。

    2026-10-27 升级为**母语流畅档**（translation_polish.md 策略一，新默认）：
    标准 = 简体中文母语者读着流畅，无文学性要求；读着不像母语者写的才改，
    且允许更主动的重写（语序重组/增删连接词/拆分长句）；只做一轮。
    若传入 ``context_hint``（<项目根>/.cache/polish/context.md 的路径），
    prompt 会指示先读其中的章节核心再通读剧本。低扰动审校档（策略一B）未单独
    设模板：需要时把本函数"标准"段手改为"大部分保持原样"即可。
    """
    lines = []
    if control:
        lines.append(f"# 审稿控制样本（{len(items)} 条）\n")
        lines.append("> **控制样本**：这些行**没有**被筛行器选中，用于估计筛行漏检率。")
        lines.append("> 请按与普通批次完全相同的标准判断；不要因为它们是控制样本就"
                     "放宽或收紧。只输出真正需要改的行。\n")
    else:
        lines.append(f"# 审稿批次 {batch_no:03d}（{len(items)} 条）\n")
    if scenes:
        lines.append(f"涉及场景：{', '.join(scenes[:8])}"
                     + (f" 等 {len(scenes)} 个" if len(scenes) > 8 else ""))
    if split:
        lines.append("⚠️ 本批是某场景被切开的一部分：与相邻批属同一场景，"
                     "术语与角色语气必须保持一致。")
    lines.append("")
    lines.append("## 重读节拍（每 2 批，防长会话漂移）")
    lines.append("本文件是本批唯一的判断依据。同一会话连跑时，**每审完 2 批就回到本文件"
                 "重读三处：「你的角色」+「标准」两段、"
                 "下方「语义方向 / 口语化 / 语域 / 梗」那组红线、「禁止改动」段**"
                 "（重读，不是扫一眼标题）再开下一批。")
    lines.append("长会话会往三个方向漂：读着别扭才改 → 逐行找茬；口语基调 → 书面腔回流；"
                 "拿不准就不改 → 凑改动。发现自己往任一方向漂，先按本文件的标准复位再动笔。")
    lines.append("重读只算判断材料，不额外产出内容：仍然只交 fixes.json。\n")
    if context_hint:
        lines.append("## 全局上下文")
        lines.append(f"先读 `{context_hint}` 的「章节核心」（每章 2-4 条：主线/情节/"
                     "人物/专名/语气），用它把握全篇口吻与专名，再读本批剧本；")
        lines.append("未出现的章节不要据此增删内容。\n")
    lines.append("## 你的角色")
    lines.append("你是这段剧本的**本地化译者**（英→中），不是给中文挑刺的审稿人。"
                 "判断标准不是「中文写得好不好」，而是「这句话在中文里、对这个角色、"
                 "在这个场合，会不会这么说」——语用对等优先于文字漂亮。下面按场景给出"
                 "连续对白，请像排戏一样通读，判断哪里**本地化没做到位**。")
    lines.append("")
    level = intensity if intensity in INTENSITY_LEVELS else "normal"
    if level == "dense":
        lines.append("**标准（本批翻译腔密集）**：这批里大片句子带着同一种书面/翻译腔，"
                     "是**段级问题**——逐行微调改不动整段口吻，允许按场景**整段重写**"
                     "措辞与语序，让它读起来是自然口语。")
        lines.append("- 放开的是「改多少」，不是「能不能改语义」：语义方向、剧情信息、"
                     "术语、角色语域、只做一轮的底线**全部不变**。")
    elif level == "low":
        lines.append("**标准（本批仅零星疑点）**：大部分句子是好的，**保持原样**；"
                     "只改确实读着别扭的少数行，拿不准就不改。")
        lines.append("- 这是防守式最小改动档，宁可少改——禁止为了「显得在干活」而凑改动。")
    else:
        lines.append("**标准：读着别扭、不像母语者写的才改——先求流畅，再求语用对位。**")
        lines.append("- 不顺（语序生硬、词不达意、冗余、语气与角色不符、和前后句不连贯）"
                     "→ 主动改：语序重组、增删连接词、拆分过长的句子都可以。")
        lines.append("- 已经顺、像母语者写的 → **保持原样**，不要为了文采去动它。")
        lines.append("- 逐句找茬式改写会让通顺的句子变差——这是润色的头号副作用。")
    lines.append("")
    lines.append("## 语用检查（挑不出语病、但仍然不对位的地方）")
    lines.append("本地化的判据不只是通顺。下面这几类错位**读着很顺但意思或关系变了**，"
                 "是审稿人视角最容易漏的：")
    lines.extend(pragmatics_for_prompt())
    if style_card:
        lines.append("")
        lines.append("## 风格卡（本项目硬规则，压过下面的默认判断）")
        lines.append("以下是用户为本项目定下的文风规则。与下面「默认口语化」等默认判断"
                     "冲突时**以本卡为准**，尤其是「语体」「称谓与敬语」两条——"
                     "本卡说了算，不要用通用口味覆盖它：")
        lines.append("")
        lines.append(style_card.strip())
        lines.append("")
    lines.append("- **语义方向不得翻转**：主动↔被动、肯定↔否定、主语/施受对象"
                  "必须与旧译文一致——旧译文措辞可以别扭，语义方向默认是对的。")
    lines.append("- **默认口语化**：台词和旁白都优先按口语翻译，语气词/短句是味道，不要抹掉；"
                  "不要把口语台词写得文绉绉（“随即/不禁/顿时”这类没必要的书面词、四字格堆叠、"
                  "顺滑化改写都算）；原文本身书面（正式文书、系统文案）才跟随书面语体，不算文绉绉。")
    lines.append("- 例：『随即』→『马上』；『进行确认』→『确认』；"
                  "『对于…来说』→『对…来说』；『值得注意的是』→直接删。")
    lines.append("- **语域跟随角色**：口语化是对白的默认基调，不是一刀切。教授、贵族、"
                  "官僚、古人等角色，或书信/独白/正式文书语境，本就该用书面语——命中"
                  "书面词候选也应判「不用改」，看说话人是谁、什么场合，别机械改口语。")
    lines.append("- **口语化 ≠ 网络梗**：用自然的日常口语，不要改用短视频热词、弹幕腔、"
                  "时下流行梗（游戏是长线产品，梗过期很快，两年后就尬）。")
    lines.append("- **习语不逐字直译**：英语习语/俚语/口语套话（so what are we thinking、"
                  "gets the better of you、no promises 这类）必须对照原意意译成等效中文说法；"
                  "逐字硬翻产出的是「语法通顺但语境错位」的句子——中文侧读着顺，筛行器抓不到，"
                  "最容易漏改，遇到口语套话多想一层它在说什么。")
    lines.append("- **隐含信息不显化**：原文靠语气、反问、省略、反讽让读者自己判断的，"
                  "不要改成明说；作者故意留的模糊不要锁定成单一解读；双关先想等效重造，"
                  "实在不行在同场景别行补偿，不要只译一层意思。也不加原文没有的情绪点评。")
    lines.append("- **不要 AI 套话**：删掉「此外/至关重要/值得注意的是/总的来说/由此可见」"
                  "这类衔接与总结；不要「不仅…而且…」「不是…而是…」的空排比；不要给普通"
                  "动作加「深刻/极大/充分」这类副词。句子长短可以不齐，不必每句都写完整主谓。")
    guard = ("- **语义敏感改动先读原文**：要改写方向、方位、施受、肯否、指代相关"
             "的措辞，或怀疑语义本身有错时，先到 tl 文件读该行上方 `#` 注释里的"
             "英文原文核对再动笔；无把握就跳过，语义兜底交给轮末全量审计。")
    if tl_hint:
        guard += f"tl 根目录：`{tl_hint}`。"
    lines.append(guard)
    lines.append("- **只做一轮**：通读完全批后一次性输出，不要反复推敲旧译文。")
    lines.append("禁止增删剧情信息（不要加原文没有的细节，也不要丢原文有的）。\n")
    lines.append("## 已否决的做法（实测推翻，永不执行）")
    lines.append("下面这些写法看起来都像在「去翻译腔 / 去 AI 味」，实际把稿子改坏，"
                 "已在实测里被推翻。**不是建议，是禁令**；依据等级标在括号里"
                 "（实测 / 经验），别自行放宽：")
    lines.extend(banned_for_prompt())
    lines.append("")
    lines.append("## 怎么读这批")
    lines.append("每条只给**译文**——语病、语序、冗余、语气这类问题，读中文就能判断。")
    lines.append("标了 `⚠` 的那几条额外给了**原文**：它们有外文残留或长度异常，"
                 "属于语义与完整性问题，**必须对照原文改，不要猜**。")
    lines.append("没标 `⚠` 的行若你觉得信息不足以判断，就跳过它，不要硬改。")
    lines.append("行尾带 `⤴ 前` / `⤵ 后` 的是**上下文台词**（相邻行，不是本批待改行）："
                 "只用来判断这句接得顺不顺，**不要**给上下文行产出改动。\n")
    lines.append("## 可以做的")
    lines.append("- 让别扭的句子自然、符合中文口语")
    lines.append("- 让语气贴合说话人（角色性格、身份、亲疏远近）")
    lines.append("- 让相邻两句**连贯**：承接、递进、语气呼应，读下来一气呵成")
    lines.append("- 修正语法与用词错误")
    lines.append("")
    lines.append("## 禁止改动（改了就会崩或显示错）")
    for d in DO_NOT_TOUCH:
        lines.append(f"- {d}")
    lines.append("")
    if chars:
        lines.append("## 本批出现的角色")
        for c, n in chars[:20]:
            lines.append(f"- `{c}`（{n} 条）")
        lines.append("")
    if prev_terms:
        lines.append("## 前批已定术语（本批必须沿用）")
        for term in prev_terms:
            lines.append(f"- {term}")
        lines.append("以上是**切批时点的快照**，可能与项目术语正本有出入：冲突时以"
                     "正本为准（术语表/翻译结果.md），不要照抄过时条目。")
        lines.append("")
    if glossary_hint:
        lines.append("## 术语一致性")
        if glossary_hits:
            # 只发本批命中的术语（省 AI 读整份术语表的 token）；命中不到的用提示
            # 语兜底——「未列出不代表不存在」，遇新专名再查正本。
            lines.append("本批正文命中的术语（按原词/译名从术语表匹配，命中的照此用）：")
            for src, dst in glossary_hits:
                lines.append(f"- {src} → {dst}")
            lines.append(f"未列出的不代表不存在；本批遇到新专名再查 `{glossary_hint}` 正本。")
        else:
            lines.append(f"润色前先读 {glossary_hint} 的「专有名词」章；")
        lines.append("本批改了人名/专名时，把新术语记下来回写进去。\n")
    lines.append("## 输出格式")
    lines.append("只给 `fixes.json` 的内容——一个 JSON 对象，键是 `file:line`，"
                 "值是**改动后**的整行译文。")
    lines.append("")
    lines.append("**只列出真正改动过的行；判断为「不用改」的句子不要出现。**"
                 "（`merge_polish.py` 用条目池补齐锚点，漏掉的行默认保持原样。）")
    lines.append("")
    lines.append("```json")
    lines.append("{")
    for e in items[:3]:
        lines.append(f'  "{e["file"]}:{e["line"]}": "...",')
    lines.append("  ...")
    lines.append("}")
    lines.append("```")
    lines.append("")
    lines.append("### 另交 judgements.json（判定台账）")
    lines.append("凡你判过但**没改**的行，写进第二份 JSON：键同为 `file:line`，"
                 "值是 `{\"label\": \"...\", \"reason\": \"一句话\"}`。label 只能从"
                 "下面五个里选——自造类别一律归入「待核」，不落成新类别"
                 "（否则保留率/误报率这些数就不可比了）：")
    lines.extend(labels_for_prompt())
    lines.append("`fixes.json` 只放改动行，`judgements.json` 只放未改动判定，两者不要混。"
                 "缺这份台账也能回填，但「误报率 / 保留率」就统计不出来，"
                 "下一轮无法判断筛行器准不准。")
    lines.append("")
    lines.append(f"共 {len(items)} 条待读。**你只产出 fixes.json（+ 可选 judgements.json）**"
                 "——结构门"
                 "（merge_polish）→ 语义抽检（review_fixes）→ 回填（apply）→ 账本，"
                 "全部由分发者统一执行。不要自己跑 apply、不要改账本、不要动 tl 文件，"
                 "也不需要读技能文档：本 prompt 已含全部所需指令。")
    lines.append("")
    lines.append("## 剧本")
    lines.append("")
    lines.extend(_script_block(items, allow))
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(
        description="润色批次规划：场景感知切批 + 提示词 + 账本")
    ap.add_argument("--pool", required=True,
                    help="extract_say.py 输出的条目池 JSON")
    ap.add_argument("--tl", help="tl 目录（用于回扫场景 label；不给则按文件顺序切批）")
    ap.add_argument("--candidates", nargs="*", default=[],
                    help="筛行器输出的 JSON（只润这些行）；不给则润整个池")
    ap.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    ap.add_argument("--skip-placeholders", action="store_true",
                    help="跳过译文为 '...' 之类纯占位的行（实测占 5.5%%，无可审内容）")
    ap.add_argument("--tier-report", metavar="PATH",
                    help="把 Tier A/B 分层结果写成 JSON：哪些行必须对照原文")
    ap.add_argument("-o", "--out", required=True, help="输出目录（建议 <项目根>/.cache/polish/）")
    ap.add_argument("--glossary",
                    help="术语表路径，写进提示词（默认按 术语表.xlsx > 翻译结果.md 探测项目根）")
    ap.add_argument("--style",
                    help="风格卡路径（translation_workflow.md 第 1 节的文风规则）；"
                         "不给则从输出目录/条目池/tl 向上探测 <项目根>/.cache/style.md，"
                         "命中即整段注入每批提示词（语体/称谓/脏话强度由此决定）")
    ap.add_argument("--reset", action="store_true", help="忽略账本重排（会覆盖已产出批次）")
    ap.add_argument("--max-chars", type=int, default=None, metavar="N",
                    help="批内译文总字数预算：按体量装批，短批自动扩到更多行。"
                         "不给则维持纯行数（150）")
    ap.add_argument("--context-lines", type=int, default=1, metavar="N",
                    help="候选模式下每条待改行附前后 N 条相邻台词作连贯参考（0 关闭）")
    ap.add_argument("--control-sample", type=int, default=0, metavar="N",
                    help="从候选同文件的非候选行里抽 N 条做控制样本，"
                         "估计筛行漏检率（0 关闭；需配合 --candidates）")
    ap.add_argument("--control-seed", type=int, default=DEFAULT_CONTROL_SEED,
                    help="控制样本抽样种子（默认 42；同种子同样本）")
    ap.add_argument("--glossary-allow", default=None, metavar="PATH",
                    help="免检白名单：刻意保留原文的专名不算外文残留（不升级 Tier B）。"
                         "默认从 tl/条目池/输出目录向上探测 .cache/glossary_allowlist.*")
    ap.add_argument("--no-skip-unchanged", action="store_true",
                    help="关闭增量续跑：默认跳过「内容未变、且批次已全部 consumed」的文件")
    args = ap.parse_args()

    entries = json.loads(Path(args.pool).read_text(encoding="utf-8-sig"))
    if not isinstance(entries, list):
        print("[ERROR] 条目池顶层必须是数组")
        return 2

    # 场景与顺序先补齐：候选模式的上下文要从整池取相邻台词
    scene_map = load_scene_map(args.tl) if args.tl else {}
    if args.tl and not scene_map:
        print(f"[WARN] {args.tl} 里没解析到 translate 块，降级为按文件顺序切批")
    entries = attach_scenes(entries, scene_map)
    # 保序：先按文件、再按行号，保证同场景连续
    entries.sort(key=lambda e: (e.get("file", ""), e.get("line", 0)))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    state = {"batches": [], "version": 1} if args.reset else load_state(out)

    # ── 增量续跑：文件内容未变 + 该文件的批次都已 consumed → 本轮不重排 ──
    # 全量重跑一个 4 万字项目时，靠它跳过已经润过的章节（改一章不必重切全书）。
    digests = file_digests(entries)
    skipped_files = set()
    if state.get("files") and not args.no_skip_unchanged:
        pending = {f for b in state.get("batches", [])
                   if not b.get("consumed") for f in b.get("files", [])}
        skipped_files = {f for f, h in digests.items()
                         if (state["files"] or {}).get(f) == h and f not in pending}
        if skipped_files:
            entries = [e for e in entries if e.get("file") not in skipped_files]
            print(f"增量：跳过 {len(skipped_files)} 个未变更且已完成的文件")

    full_entries = entries  # 上下文取整池（含未被筛中的邻居台词）

    # ── 候选行筛选（唯一入口：--candidates 传筛行器产物；不传则润整个池）──
    wanted = set()
    cand_hits = {}   # (file,line) → hits 列表，供按批分档（见 classify_intensity）
    if args.candidates:
        for c in args.candidates:
            p = Path(c)
            if not p.is_file():
                print(f"[WARN] 筛行结果不存在，跳过: {c}")
                continue
            for item in json.loads(p.read_text(encoding="utf-8-sig")):
                key = (item.get("file"), item.get("line"))
                wanted.add(key)
                if item.get("hits"):
                    cand_hits.setdefault(key, []).extend(item["hits"])
        # 已消费批次的「逐行锚点」必须从候选里剔除：批级按 first_file/first_line
        # 去重挡不住行级重叠，重筛后同一条候选会再次进批，等于重润。
        # 2026-11-30 FriendshipClub 实测：1,569 条候选里 197 条是已消费行。
        consumed_keys = set()
        for b in state.get("batches", []):
            if not b.get("consumed"):
                continue
            bp = Path(b.get("json") or "")
            if not bp.is_absolute():
                bp = out / bp
            if bp.is_file():
                for x in json.loads(bp.read_text(encoding="utf-8-sig")):
                    consumed_keys.add((x.get("file"), x.get("line")))
        if consumed_keys:
            before_dedupe = len(wanted)
            wanted -= consumed_keys
            print(f"剔除已消费锚点 {before_dedupe - len(wanted)} 条"
                  f"（候选 {before_dedupe} → {len(wanted)}）")
        before = len(entries)
        entries = [e for e in entries if (e.get("file"), e.get("line")) in wanted]
        # 把筛行器的命中标签合并回条目：分档只读 hits，不进 _entry_for_apply 锚点
        for e in entries:
            h = cand_hits.get((e.get("file"), e.get("line")))
            if h:
                e["hits"] = h
        print(f"筛行后 {len(entries)} 条（池里共 {before} 条）")
        # 上下文：候选行在剧本里是散点，补上前后邻句才能判断连贯
        if args.context_lines > 0:
            attach_context(full_entries, args.context_lines)

    if not entries:
        if skipped_files:
            print("全部章节内容未变且已润完，无新增批次。")
            return 0
        print("[ERROR] 没有待润色条目")
        return 1

    # ── 免检白名单（显式优先；否则从输出目录/tl/池向上探测项目根）──
    allow_roots = [out.parent, Path(args.pool).resolve()]
    if args.tl:
        allow_roots.append(Path(args.tl).resolve())
    if args.glossary_allow:
        allow_roots.append(args.glossary_allow)
    allow, allow_path = load_allowlist_set(*allow_roots)
    if allow_path:
        print(f"免检白名单: {allow_path}（{len(allow)} 条）")

    # Tier A/B 分层：Tier B 才有原文，Tier A 只给译文。分层统计先打出来，
    # 让调用方知道这批里有多少行是"必须对照原文"的。
    tier_b = [e for e in entries if classify_entry(e, allow)[0] == "B"]
    if tier_b:
        print(f"分层：Tier B（须对照原文）{len(tier_b)} / {len(entries)} 条 "
              f"({len(tier_b)/len(entries)*100:.1f}%)")
    if args.tier_report:
        Path(args.tier_report).write_text(json.dumps(
            [{"file": e["file"], "line": e["line"],
              "reasons": classify_entry(e, allow)[1],
              "orig": e.get("orig", ""), "trans": e.get("trans", "")}
             for e in tier_b], ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Tier B 清单 -> {args.tier_report}")

    segments = build_scene_segments(entries)
    if args.skip_placeholders:
        segments = [(k, [e for e in items
                         if not set((e.get("trans") or "").strip()) <= set(".… 　")])
                    for k, items in segments]
        segments = [(k, items) for k, items in segments if items]
    batches = plan(segments, args.batch_size, args.max_chars)

    # 账本只保留「已 consumed」的批：重跑时未消费的批会被重排（条目集合可能
    # 因为筛行结果变化而变了），已消费的按首条目锚点去重，不再产出。
    # 编号在保留下来的批之后顺延，保证批次号与 JSON 文件名一一对应。
    kept = [b for b in state.get("batches", []) if b.get("consumed")]
    state["batches"] = kept
    done_keys = {(b.get("first_file"), b.get("first_line")) for b in kept}
    if done_keys:
        print(f"账本保留 {len(done_keys)} 个已完成批次，不会重复产出")

    # ── 术语表：显式 --glossary 优先，否则探测项目根 ──
    glossary_hint = args.glossary
    if not glossary_hint:
        root = Path(args.out).parent.parent if args.out else Path(".")
        glossary_hint = find_glossary(root)
        if glossary_hint is None:
            print("[提示] 项目根未找到 术语表.xlsx / 翻译结果.md；"
                  "润色前应先定术语，否则 AI 只能凭上下文猜译名：\n"
                  f"    python names/make_glossary.py {root} "
                  "--lang schinese -o glossary.json")
        else:
            print(f"术语表: {glossary_hint}")

    # 本批命中术语（只发本批用到的条目；术语表不可读时为 []，退回旧行为）
    glossary_pairs = load_glossary_pairs(glossary_hint) if glossary_hint else []
    if glossary_pairs:
        print(f"术语表可读: {len(glossary_pairs)} 条（每批只注入命中的）")

    # ── 风格卡：显式 --style 优先，否则探测 <项目根>/.cache/style.md ──
    # 风格卡决定「本项目该口语到什么程度」，比术语表更影响口吻：缺少它时，
    # 「语域跟随角色」只能靠模型从上下文自己认说话人（教授也会被改成学生腔）。
    if args.style and not Path(args.style).is_file():
        print(f"[ERROR] --style 指向的文件不存在：{args.style}")
        return 2
    style_path = Path(args.style) if args.style else find_style_card(
        out, out.parent, Path(args.pool), args.tl)
    style_card = read_style_card(style_path)
    if style_card:
        print(f"风格卡: {style_path}（{len(style_card)} 字，注入每批提示词）")
    else:
        print("[WARN] 未找到风格卡 <项目根>/.cache/style.md：语体/称谓/脏话强度只能"
              "靠 prompt 默认判断（5 条约 1 分钟可定，见 translation_workflow.md 第 1 节）")

    # 跨批术语：前批回写进账本 new_terms 的术语要带进后续提示词，否则术语会漂。
    prev_terms = []
    for b in state.get("batches", []):
        for term in b.get("new_terms", []):
            if term not in prev_terms:
                prev_terms.append(term)

    written = 0
    idx = len(kept)

    # ── 全局上下文（母语流畅档）：<项目根>/.cache/polish/context.md 存在则带进
    # prompt，让 AI 先读章节核心（主线/情节/人物/专名/语气）再通读本批剧本。
    context_hint = None
    for cand in (out / "context.md",
                 Path(args.out).parent.parent / "context.md"):
        if cand.is_file():
            context_hint = str(cand)
            break
    if context_hint:
        print(f"全局上下文: {context_hint}")
    else:
        print("[WARN] 未找到 context.md（translation_polish.md §9 第 2 步的全书"
              "章节核心）：批次 prompt 将缺少全局语境，建议先产出再切批")

    for items, scenes, split in batches:
        first = items[0]
        key = (first.get("file"), first.get("line"))
        if key in done_keys:
            continue
        idx += 1
        no = idx
        stem = f"batch_{no:03d}"
        (out / f"{stem}.json").write_text(
            json.dumps([_entry_for_apply(e) for e in items],
                       ensure_ascii=False, indent=1),
            encoding="utf-8")

        counts = {}
        for e in items:
            if e.get("char"):
                counts[e["char"]] = counts.get(e["char"], 0) + 1
        chars = sorted(counts.items(), key=lambda kv: -kv[1])

        files = sorted({e["file"] for e in items})
        level, intensity_diag = classify_intensity(items)
        hits = glossary_hits_for_items(glossary_pairs, items)
        (out / f"{stem}.prompt.md").write_text(
            render_prompt(no, items, scenes, split, chars, prev_terms,
                          glossary_hint, context_hint, allow,
                          tl_hint=str(args.tl) if args.tl else None,
                          intensity=level, style_card=style_card,
                          glossary_hits=hits or None),
            encoding="utf-8")

        state.setdefault("batches", []).append({
            "no": no,
            "json": f"{stem}.json",
            "prompt": f"{stem}.prompt.md",
            "count": len(items),
            # 四列计数（原始候选 / 拟改 / 保留 / 误报）初值；由
            # `review_fixes.py --stats --write-state` 回填，账本因此可跨轮比。
            "counts": {"candidates": len(items), "changed": 0,
                       "keep": 0, "false": 0, "hold": 0, "unlabeled": 0},
            "files": files,
            "scenes": scenes,
            "split": bool(split),
            "intensity": level,
            "intensity_diag": intensity_diag,
            "first_file": first.get("file"),
            "first_line": first.get("line"),
            "consumed": False,
            "new_terms": [],
        })
        written += 1

    # ── 控制样本：从候选同文件的非候选行里抽 N 条，估计筛行漏检率 ──
    # 控制样本不进 batches 账本（不影响批号/consumed），单独记 control；
    # 它用于和候选批的改动率对比，不改变本轮实际回填批次。
    if args.control_sample > 0:
        if not args.candidates:
            print("[WARN] --control-sample 需要配合 --candidates："
                  "没有候选池就没有“非候选”对照，已跳过")
        elif state.get("control") and not args.reset:
            print(f"控制样本已存在，跳过：{state['control'].get('json')}"
                  "（--reset 可重抽）")
        else:
            if not wanted:
                print("[WARN] 候选池为空，控制样本退化为全池抽样（仅供粗估）")
            control = select_control_sample(full_entries, wanted,
                                            args.control_sample, args.control_seed)
            if not control:
                print("[WARN] 控制样本为空：候选同文件里没有可用的非候选行")
            else:
                stem = "control_001"
                (out / f"{stem}.json").write_text(
                    json.dumps([_entry_for_apply(e) for e in control],
                               ensure_ascii=False, indent=1),
                    encoding="utf-8")
                ccounts = {}
                for e in control:
                    if e.get("char"):
                        ccounts[e["char"]] = ccounts.get(e["char"], 0) + 1
                cchars = sorted(ccounts.items(), key=lambda kv: -kv[1])
                cscenes = []
                for e in control:
                    scene = e.get("scene", "")
                    if scene and scene not in cscenes:
                        cscenes.append(scene)
                (out / f"{stem}.prompt.md").write_text(
                    render_prompt(0, control, cscenes, False, cchars, prev_terms,
                                  glossary_hint, context_hint, allow,
                                  tl_hint=str(args.tl) if args.tl else None,
                                  intensity="normal", control=True,
                                  style_card=style_card),
                    encoding="utf-8")
                state["control"] = {
                    "json": f"{stem}.json",
                    "prompt": f"{stem}.prompt.md",
                    "count": len(control),
                    "files": sorted({e["file"] for e in control}),
                    "seed": args.control_seed,
                    "scope_files": sorted({f for f, _line in wanted}),
                    "consumed": False,
                }
                print(f"控制样本 {len(control)} 条 -> {out / (stem + '.json')}")

    state["files"] = digests
    state["style_card"] = str(style_path) if style_card else None
    (out / "polish_state.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"产出 {written} 批 -> {out}")
    print(f"账本: {out / 'polish_state.json'}"
          f"（共 {len(state.get('batches', []))} 批记录）")
    print("\n下一步：")
    print("  1. 读 batch_NNN.prompt.md，AI 产出 fixes.json")
    print("  2. python merge_polish.py --pool entries.json --fixes fixes.json "
          "-o polish_batch.json")
    print("  3. python ../translate/autotranslate.py apply <tl目录> "
          "--input polish_batch.json --overwrite --dry-run")
    print("  4. 核对 SKIP 数后去掉 --dry-run 实写（自动 .bak）")
    print("  5. 把该批在 polish_state.json 里标 consumed=true，再跑下一批")
    if state.get("control"):
        print("\n控制样本审计（与任一候选批对比改动率）：")
        print("  python review_fixes.py --audit --pool control_001.json "
              "--fixes control_fixes.json --compare-pool batch_NNN.json "
              "--compare-fixes fixes_NNN.json")
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
