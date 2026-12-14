#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lm_verify.py — 表式线性补丁 (zzz_linear_mode.rpy) 三项结构审计

用法:
  python lm_verify.py <游戏目录> [--patch FILE]

默认在 <游戏目录>/game/ 下找 zzz_linear_mode.rpy 作为补丁。

审计项 (2026-12-07 AfterDark 两轮人工审计固化的方法, 方法见
renpy/references/sandbox_linear_design.md 与补丁 header 的"顺序变体说明"):

  A 表完整性  LM_STORY 无重复; 标签全存在 (label 与 menu X: 命名菜单双形式);
              LM_NOREDIRECT 存在且与 LM_STORY 零交集; LM_SIBLING 目标在表内;
              LM_ROUTER 目标存在 (不在表内的调度标签属预期, 交给游戏路由)
  B 顺序 hazard  场景读的 flag, 其写入场景也在 LM_STORY 且排在它之后, 且读场景
              之前没有任何保障 (表内更早写入 / boot 区初始化 / 被更早表内场景
              call 的嵌套 label 写入) → 线性顺序下 flag 未置位, 场景走"未发生"
              支。是否可接受需人工判定 (quest 文案变体/出口变体可接受), 结论应
              写进补丁 header。
  C 外部依赖  场景读的 flag 没有任何保障来源: 所有写入点都在被线性模式跳过的
              标签 (hangout/房间/地图) 里且无 default/define 初始化 → 线性模式
              下恒为初始值或变量缺失, 有分支失效/崩溃风险 (硬伤, 必须处理)。
  D FF 守卫语义  把补丁里的 _lm_cur/_lm_ff_allowed 提取到假 renpy 环境真实执行,
              断言四种场景: 前方目标跨未播弧线拦截 / 回跳拦截 / 已播放行 /
              表外调度目标放行 (抓过滤式 all(...) 恒真与回跳回归)

整个表式设计成立的前提是 C 类为 0 — 每次 LM_STORY 变更后跑一遍确认。

退出码: 0 = A/C/D 通过 (B 类是提示不是失败), 1 = A/C/D 有问题。
"""

import argparse
import os
import re
import sys
import textwrap

IDENT = r"[A-Za-z_]\w*"
# python 块内裸赋值要排除的关键字 (避免 if/for 等被当成变量名)
STMT_KW = {
    "if", "elif", "else", "for", "while", "return", "jump", "call", "pass",
    "with", "play", "queue", "stop", "scene", "show", "hide", "window",
    "pause", "label", "menu", "default", "define", "not", "and", "or",
    "python", "init", "transform", "screen", "style", "image",
}
# 条件表达式里不算 flag 的名字: 关键字 + Ren'Py 引擎内置变量
NON_FLAG = {
    "and", "or", "not", "in", "is", "True", "False", "None", "int", "len",
    "str", "min", "max", "abs", "range", "renpy", "config", "persistent",
    "totaldays", "day", "lm_pos", "lm_auto", "lm_done", "lm_last",
    "_in_replay", "_confirm_quit", "_return", "main_menu",
}


def read(path):
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def find_rpy(game_dir):
    out = []
    for root, dirs, files in os.walk(game_dir):
        dirs[:] = [d for d in dirs if d not in ("tl", "cache", "saves", ".git")]
        for f in sorted(files):
            if f.endswith(".rpy"):
                out.append(os.path.join(root, f))
    return out


def parse_patch(path):
    """解析表式补丁, 返回 (story, noredir, sibling, router)"""
    src = read(path)

    def block(pat):
        m = re.search(pat, src, re.S)
        return m.group(1) if m else ""

    story = re.findall(r'\("([A-Za-z0-9_]+)",\s*"[^"]*"\)', block(r"LM_STORY\s*=\s*\[(.*?)\n\s*\]"))
    noredir = re.findall(r'"([A-Za-z0-9_]+)"', block(r"LM_NOREDIRECT\s*=\s*set\(\[(.*?)\n\s*\]\)"))
    sibling = dict(re.findall(r'"([A-Za-z0-9_]+)"\s*:\s*"([A-Za-z0-9_]+)"',
                              block(r"LM_SIBLING\s*=\s*\{(.*?)\n\s*\}")))
    router = re.findall(r"^\s*\('(?:.*?)',\s*'([A-Za-z0-9_]+)'\),",
                        block(r"LM_ROUTER\s*=\s*\[(.*?)\n\s*\]"), re.M)
    return story, noredir, sibling, router


def idents_of(expr):
    """从条件表达式提取裸 flag 名: 剥字符串字面量、抹属性链、抹关键字参数"""
    expr = re.sub(r'"(?:[^"\\]|\\.)*"', " ", expr)          # "..." 字符串
    expr = re.sub(r"'(?:[^'\\]|\\.)*'", " ", expr)          # '...' 字符串
    expr = re.sub(r"\b" + IDENT + r"(?:\." + IDENT + r")+\b", " ", expr)  # X.Y(.Z) 属性链
    expr = re.sub(r"\b(" + IDENT + r")\s*=(?!=)", " ", expr)  # kw= 关键字参数
    expr = re.sub(r"\b" + IDENT + r"\s*\(", " ", expr)     # 函数调用名 foo( 不是 flag
    return [t for t in re.findall(IDENT, expr)
            if t not in NON_FLAG and t not in STMT_KW]


class GameScan:
    """扫描游戏源码: label/menu 边界、flag 写入点、call/jump 来源、条件读集"""

    def __init__(self, game_dir):
        self.writes = {}   # flag -> set((label, file, line)) ; "_init" = default/define
        self.labels = {}   # label -> (file, line)
        self.reads = {}    # label -> set(条件里读到的 flag)
        self.callers = {}  # label -> set(call/jump 它的来源 label)
        self._scan(find_rpy(game_dir))

    @staticmethod
    def _blocks(lines):
        """[(label名, 起始行idx, 结束行idx)] — label/menu 都是块边界"""
        bounds = []
        for i, ln in enumerate(lines):
            m = re.match(r"^\s*(?:label|menu)\s+([A-Za-z0-9_]+)\s*[:\(]", ln)
            if m:
                bounds.append((m.group(1), i))
        out = []
        for k, (name, start) in enumerate(bounds):
            end = bounds[k + 1][1] if k + 1 < len(bounds) else len(lines)
            out.append((name, start, end))
        return out

    def _scan(self, files):
        assign_re = re.compile(r"^\s*\$\s*(" + IDENT + r")\s*(?:=|\+=|-=)")
        py_assign_re = re.compile(r"^\s+(" + IDENT + r")\s*=[^=]")
        default_re = re.compile(r"^(?:default|define)\s+(" + IDENT + r")")
        cond_re = re.compile(r"^\s*(?:if|elif)\s+(.*?):\s*$")
        menu_cond_re = re.compile(r'^\s+"(?:[^"\\]|\\.)*"\s+if\s+(.*?):\s*$')
        jump_re = re.compile(r"^\s*(?:call|jump)\s+(" + IDENT + r")")
        def_re = re.compile(r"^\s*(?:label|menu)\s+([A-Za-z0-9_]+)\s*[:\(]", re.M)

        for path in files:
            text = read(path)
            lines = text.splitlines()
            rel = os.path.relpath(path)
            blocks = self._blocks(lines)

            for m in def_re.finditer(text):
                self.labels.setdefault(m.group(1), (rel, text[:m.start()].count("\n") + 1))
            for m in re.finditer(r"^(?:default|define)\s+(" + IDENT + r")", text, re.M):
                self.writes.setdefault(m.group(1), set()).add("_init")

            def owner(idx):
                for name, s, e in blocks:
                    if s <= idx < e:
                        return name
                return None

            def owner(idx):
                for name, s, e in blocks:
                    if s <= idx < e:
                        return name
                return None

            def process(i, name):
                ln = lines[i]
                hit = None
                is_set = True
                m = re.match(r"^\s*\$\s*(" + IDENT + r")\s*(\+=)\s*(.*)$", ln)
                if m and m.group(1) not in STMT_KW:
                    hit, is_set = m.group(1), True   # += 累加 = 置位写入
                else:
                    m = re.match(r"^\s*\$\s*(" + IDENT + r")\s*=\s*(.*)$", ln)
                    if m and m.group(1) not in STMT_KW:
                        # = 0/False/None/空串 是清零初始化, 只保证变量存在, 不是置位
                        val = m.group(2).strip()
                        hit, is_set = m.group(1), not re.match(r"^(0|False|None|\"\"|'')$", val)
                    else:
                        m = py_assign_re.match(ln)
                        if m and m.group(1) not in STMT_KW:
                            val = ln[m.end(1):].split("=", 1)[1].strip() if "=" in ln[m.end(1):] else ""
                            hit, is_set = m.group(1), not re.match(r"^(0|False|None|\"\"|'')$", val)
                if hit:
                    # 不属于任何 label/menu 的赋值 (init/default 区, unrpyc 反编译
                    # 常见) 归属 "_boot": 启动必经的全局初始化
                    self.writes.setdefault(hit, set()).add((name or "_boot", rel, i + 1, is_set))

                m = jump_re.match(ln)
                if m and name:
                    self.callers.setdefault(m.group(1), set()).add(name)

                expr = None
                m = cond_re.match(ln)
                if m:
                    expr = m.group(1)
                else:
                    m = menu_cond_re.match(ln)
                    if m:
                        expr = m.group(1)
                if expr and name:
                    for tok in idents_of(expr):
                        self.reads.setdefault(name, set()).add(tok)

            covered = [False] * len(lines)
            for name, s, e in blocks:
                for i in range(s, e):
                    covered[i] = True
                    process(i, name)
            # 块外行 (顶层 init/default 区): 同样扫赋值, 归 "_boot"
            for i, c in enumerate(covered):
                if not c:
                    process(i, None)


def main():
    ap = argparse.ArgumentParser(description="表式线性补丁三项结构审计")
    ap.add_argument("game_dir")
    ap.add_argument("--patch", default=None, help="补丁路径 (默认 game/zzz_linear_mode.rpy)")
    args = ap.parse_args()

    game_dir = args.game_dir
    patch = args.patch or os.path.join(game_dir, "game", "zzz_linear_mode.rpy")
    if not os.path.isfile(patch):
        print("补丁不存在: %s" % patch)
        return 1

    story, noredir, sibling, router = parse_patch(patch)
    with open(patch, encoding="utf-8-sig") as _f:
        patch_src = _f.read()
    scan = GameScan(game_dir)
    story_set = set(story)
    ok = True

    # ---- A 表完整性 ----
    print("== A 表完整性 ==")
    dup = sorted(l for l in set(story) if story.count(l) > 1)
    miss = [l for l in story if l not in scan.labels]
    inter = sorted(set(noredir) & set(story))
    nr_miss = [l for l in noredir if l not in scan.labels]
    sib_bad = ["%s->%s" % (k, v) for k, v in sibling.items()
               if k not in scan.labels or v not in story]
    r_bad = [l for l in router if l not in scan.labels]
    for tag, bad, hard in [
        ("LM_STORY 重复", dup, True),
        ("LM_STORY 缺标签", miss, True),
        ("NOREDIRECT ∩ STORY", inter, True),
        ("NOREDIRECT 缺标签", nr_miss, True),
        ("SIBLING 无效项", sib_bad, True),
        ("ROUTER 缺标签", r_bad, False),   # 调度标签不在表内属预期
    ]:
        if bad:
            print("  [FAIL] %s: %s" % (tag, bad))
            if hard:
                ok = False
        else:
            print("  [ok]   %s" % tag)
    print("  LM_STORY %d 条 / NOREDIRECT %d 条 / SIBLING %d 项 / ROUTER %d 条"
          % (len(story), len(noredir), len(sibling), len(router)))

    first_pos = scan.labels.get(story[0]) if story else None

    def guards(flag, i):
        """返回 (exists, set_before): 变量是否必有定义 / 读场景之前是否已有置位写入"""
        exists = set_before = False
        for key in scan.writes.get(flag, set()):
            lbl, is_set = key[0], key[3]
            if lbl in ("_init", "_boot"):
                exists = True
                if is_set:
                    set_before = True
                continue
            if lbl in story_set:
                exists = True
                j = story.index(lbl)
                if j <= i and is_set:
                    set_before = True
                continue
            for c in scan.callers.get(lbl, ()):  # 嵌套 label 被表内场景 call/jump
                if c in story_set:
                    exists = True
                    if story.index(c) <= i and is_set:
                        set_before = True
        return exists, set_before

    # ---- B 顺序 hazard ----
    print("== B 顺序 hazard (flag 写入场景排在读场景之后, 且读前无保障) ==")
    hazards = []
    for i, lbl in enumerate(story):
        for f in sorted(scan.reads.get(lbl, ())):
            ws = scan.writes.get(f, set())
            later = [k for k in ws
                     if k[0] in story_set and story.index(k[0]) > i and k[3]]
            if later and not guards(f, i)[1]:
                hazards.append((i, lbl, f, later[0], story.index(later[0][0])))
    if hazards:
        for i, lbl, f, k, j in hazards:
            print("  [hazard] #%d %s 读 %-18s -> 写入点 #%d %s" % (i, lbl, f, j, k[0]))
        print("  共 %d 处 — 是否可接受需人工判定 (变体类可接受, 结论写进 header)" % len(hazards))
    else:
        print("  [ok]   无")

    # ---- C 外部依赖 ----
    print("== C 外部依赖 (读的 flag 没有任何保障来源) ==")
    ext = []
    for i, lbl in enumerate(story):
        for f in sorted(scan.reads.get(lbl, ())):
            ws = scan.writes.get(f, set())
            exists, _ = guards(f, i)
            if exists:
                continue
            real = [k for k in ws if k[0] not in ("_init", "_boot")]
            if not real:
                ext.append((i, lbl, f, "未定义"))
            else:
                ext.append((i, lbl, f, "写入点全在表外: %s"
                            % ",".join(sorted({k[0] for k in real}))))
    if ext:
        ok = False
        for i, lbl, f, why in ext:
            print("  [HARD] #%d %s 读 %-18s (%s)" % (i, lbl, f, why))
        print("  共 %d 处 — 线性模式下恒为初始值或变量缺失, 必须处理" % len(ext))
    else:
        print("  [ok]   0 — 设计前提成立")

    # ---- D FF 守卫语义断言 (P0-1 过滤式恒真 / P0-2 回跳 的回归防护) ----
    print("== D FF 守卫 _lm_ff_allowed 语义 ==")

    def extract_func(name):
        lines = patch_src.splitlines()
        start = None
        for i, ln in enumerate(lines):
            if re.match(r"^    def %s\(" % re.escape(name), ln):
                start = i
                break
        if start is None:
            return None
        out = [lines[start]]
        for ln in lines[start + 1:]:
            if ln.strip() == "":
                out.append(ln)
                continue
            if re.match(r"^    def \w+", ln) or not ln.startswith("        "):
                break
            out.append(ln)
        while out and out[-1].strip() == "":
            out.pop()
        return "\n".join(out)

    class _FStore(object):
        pass

    class _FRenpy(object):
        store = _FStore()

    d_bad = []
    fsrc_cur = extract_func("_lm_cur")
    fsrc_ff = extract_func("_lm_ff_allowed")
    if not fsrc_cur or not fsrc_ff:
        d_bad.append("无法从补丁提取 _lm_cur/_lm_ff_allowed 源码")
    else:
        idx_map = {l: i for i, l in enumerate(story)}
        # 真实函数按 (label, title) 二元组迭代 LM_STORY, parse_patch 只给标签列
        ns = {"LM_STORY": [(l, "") for l in story], "LM_INDEX": idx_map, "renpy": _FRenpy()}
        # 函数体在补丁里是 init python 块内的 4 空格缩进, exec 前去公共前缀
        exec(compile(textwrap.dedent(fsrc_cur), "<_lm_cur>", "exec"), ns)
        exec(compile(textwrap.dedent(fsrc_ff), "<_lm_ff_allowed>", "exec"), ns)
        ff_allowed = ns["_lm_ff_allowed"]
        fst = _FRenpy.store

        def run_case(desc, target, cur_lbl, done_lbls, expect):
            fst.lm_pos = idx_map[cur_lbl]
            fst.lm_last = cur_lbl
            fst.lm_done = set(done_lbls)
            try:
                got = ff_allowed(target)
            except Exception as e:
                d_bad.append("%s -> 异常 %r" % (desc, e))
                return
            if got != expect:
                d_bad.append("%s -> 返回 %r, 期望 %r" % (desc, got, expect))

        # case1: 前方目标但中间有未播场景, 必须拦截
        # (过滤式 all(_l for ... if _l in _done) 在此恒为 True, 抓 P0-1 复发)
        # 起点与目标之间必须真的隔着一场未播: 目标紧邻起点时切片为空, 放行才是正确
        # 语义 (Grace 对质现已紧接 grace_poster_intro, 拿它当跳序样本会误报)
        c1 = idx_map.get("izraclimaxevent", 0)
        t1 = "Grace_confronts" if idx_map.get("Grace_confronts", 0) > c1 + 1 else None
        if t1 is None:
            t1 = story[min(c1 + 2, len(story) - 1)]
        if idx_map.get(t1, 0) > c1 + 1:
            run_case("跨过未播场景 (%s→%s)" % (story[c1], t1),
                     t1, story[c1], set(story[:c1 + 1]), False)
        else:
            t1 = next((story[i] for i in range(1, len(story)) if story[i] not in set(story[:1])), None)
            if t1:
                run_case("跨过未播场景 (%s)" % t1, t1, story[0], set(story[:1]), False)
        # case2: 目标在当前位置之前, 必须拦截 (空切片 all([]) 恒 True, 抓 P0-2 复发)
        c2 = idx_map.get("utami_beach_one", len(story) - 1)
        run_case("往回跳 (%s→izra_5_event)" % story[c2],
                 "izra_5_event", story[c2], set(), False)
        # case3: 前方目标且中间全部已播, 放行
        c3 = idx_map.get("izraclimaxevent", 0)
        if c3 + 1 < len(story):
            run_case("中间全已播 → 放行 (%s)" % story[c3 + 1],
                     story[c3 + 1], story[c3], set(story), True)
        # case3b: 紧邻的前方目标, 中间没有可跳过的场景 → 放行 (空切片语义) 
        c3b = idx_map.get("grace_poster_intro")
        if c3b is not None and c3b + 1 < len(story):
            run_case("紧邻目标 → 放行 (%s)" % story[c3b + 1],
                     story[c3b + 1], story[c3b], set(story[:c3b + 1]), True)
        # case4: 目标不在表内 (class_scene 等调度标签), 交给游戏路由
        t4 = next((l for l in router if l not in story_set), None)
        if t4:
            run_case("表外调度目标 (%s) → 放行" % t4, t4, story[0], set(), True)

    if d_bad:
        ok = False
        for b in d_bad:
            print("  [FAIL] %s" % b)
    else:
        print("  [ok]   跳序拦截 / 回跳拦截 / 已播放行 / 表外放行 全部通过")

    print("== 结果: %s ==" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
