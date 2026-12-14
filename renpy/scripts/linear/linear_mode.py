#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""linear_mode.py — Ren'Py 游戏线性模式分析 / 添加 / 修改工具

针对三类游戏提供不同入口:

  analyze <游戏目录>
      分析游戏是否内置线性模式（game_mode / get_event_list / 切换按钮等），
      统计剧情场景候选与导航标签，给出后续命令建议。

  add <游戏目录> [--force] [--min-says N] [--include LBL] [--exclude LBL] [--list FILE]
      给未内置线性模式的游戏（纯沙盒）生成 zzz_linear_mode.rpy 补丁:
        * 悬浮按钮: 仅一个 Linear 开关 (自动线性播放)
        * 自动线性播放: 场景结束进入导航标签时自动跳到下一个剧情场景
        * Shift+L 打开场景目录: 手动上一/下一/跳转、变量助手都在目录里
        * lm_done 进度标记: 已播场景目录标灰删除线, 重进线性可续播
        * LM_GATES 补偿表: 进入门控事件前自动补齐 totaldays/好感 (按游戏调度链手动填)
      UI 文本为英文（避免部分游戏无中文字体显示方块），注释为中文。
      设计原则: 半自动线性 — 选项与分支保留 (剧情内 menu 玩家自选), 沙盒机制跳过。

  modify <游戏目录> [--csv FILE] [--append-new] [--yes]
      针对已内置线性模式（get_event_list 事件表）的游戏:
        * 校验事件表: 表内事件标签是否存在、是否有 event_* 标签未入表
        * --csv 导出线性顺序
        * --append-new 把未入表的事件追加到列表尾部（带 .bak 备份）

  lint <游戏目录> [--chain FILE] [--table] [--txt PATH] [--json]
      对线性补丁做体检, 自动识别两种写法:

      (a) 链式补丁 (一长串 if flag == False -> jump 事件):
        * 幽灵门控 flag: 链里判断、全项目从未置 True -> 条件永远成立/重复回跳
        * 编号错位: me19 却判断 mainevent17flag 这类 name/number 漂移
        * 日期算术: totaldays 增量与 show/hide 的星期贴图是否对得上
        * 重复块 / 目标标签不存在 / 入口无返回钩子 / 链外剧情覆盖

      (b) 表驱动补丁 (LIN_ORDER / LM_STORY 顺序表 + 回调; 2026-11 新增):
        * 表项在游戏里是否存在、是否重复
        * 完成 flag 映射: 键是否在表里、flag 是否全项目真被置 True (幽灵 flag)
        * 出口覆盖: 每项是否有回到链条的钩子 / 跳转; 结束标签是否真实存在
        * 主线编号回退、内部跳向更靠后表项 (会跳过中间事件)
        * 表外仍带线性钩子的 label (可能是漏排的独立事件)

      两种写法在新增/改动之后都该跑一遍。

  trace <游戏目录> [--report] [--remove] [--log FILE] [--json]
      运行时埋点, 补上静态检查给不了的那一半:

        * 无参数: 装 game/zzz_linear_trace.rpy, 每进一个 label 追加一行
          JSON 到 <游戏>/.cache/linear_trace.jsonl (label / totaldays / day /
          模式变量 / 是否在 call 栈)。只写文件, 不改游戏状态, 异常自禁用。
        * --report: 读日志, 与顺序表(LM_STORY/LIN_ORDER)对照, 列出
          重复播放 / 顺序颠倒 / 表外剧情 / totaldays 回退 / day 停滞 / 未播覆盖。
          退出码 0 = 没查出偏差, 1 = 有偏差, 2 = 没日志。
        * --remove: 删埋点文件（日志保留, 手动删）。

      什么需要它: lint 只能证伪（表缺项/幽灵 flag/重复块），
      "玩家真按这个顺序看到" 只有实跑记录能证明。

游戏只发布 .rpyc 没有 .rpy 源码时，先用 setup/unrpyc.py 反编译再运行本工具。

用法示例:
    python linear_mode.py analyze "D:/games/MyGame-1.0-pc"
    python linear_mode.py add "D:/games/MyGame-1.0-pc"
    python linear_mode.py modify "D:/games/MyGame-1.0-pc" --csv events.csv
"""

import argparse
import ast
import datetime
import importlib.util
import json
import keyword
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_backup_module():
    """从 shared/backup.py 按路径加载，避免非 ASCII 包名导入问题。"""
    path = os.path.join(TOOLS_DIR, "shared", "backup.py")
    spec = importlib.util.spec_from_file_location("lm_backup_module", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


backup = _load_backup_module()

# ---------------------------------------------------------------------------
# 脚本解析
# ---------------------------------------------------------------------------

LABEL_RE = re.compile(r"^(\s*)label\s+([A-Za-z_]\w*)\s*(\([^)]*\))?\s*:")
IDENT_RE = re.compile(r"[A-Za-z_]\w*")
EVENT_DEF_RE = re.compile(r"^\s*(?:define|default)\s+([A-Za-z_]\w*)\s*=\s*Event\s*\(", re.M)

# Ren'Py 引擎特殊标签：永不作为剧情场景、永不重定向
SPECIAL_LABELS = {
    "start", "after_load", "quit", "main_menu", "before_main_menu",
    "splashscreen", "after_warp", "install", "_gallery", "_slideshow",
    "_confirm_screen",
}

# 明显的分支桩/小游戏内部标签（配合对话密度规则双保险）
STUB_PATTERNS = [
    r"^(yes|no|idk|maybe)\d*(cp\d+)?$",
    r"^goto\w*$",
    r"^target\w*$",
    r"\w*shotdone$",
    r"^\w+score$",
    r"\w*pageantend$",
    r"^\w*menu(\d+|cp\d+)?$",
    r"^\w+desire$",
    r"^(fav\w+|nofav|whythatquestion\w*)$",
]

# 这些目录/文件不参与解析
SKIP_DIRS = {"tl", "cache", "saves"}
SKIP_FILES_PREFIX = ("zzz_linear_mode")


class LabelInfo(object):
    __slots__ = ("name", "file", "line", "params", "says", "lines", "end")

    def __init__(self, name, file, line, params):
        self.name = name
        self.file = file
        self.line = line
        self.params = params
        self.says = 0
        self.lines = 0
        self.end = line

    @property
    def hint(self):
        return "%s:%d" % (os.path.basename(self.file), self.line)


def parse_game(game_dir):
    """解析 game/ 下所有 .rpy 的 label 定义与对话密度。

    返回 (labels: dict[name, LabelInfo], files: list[str], duplicates: list)
    """
    game_dir = os.path.normpath(game_dir)
    labels = {}
    duplicates = []
    rpy_files = []

    for root, dirs, files in os.walk(game_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in files:
            if fn.lower().endswith(".rpy"):
                rpy_files.append(os.path.join(root, fn))

    rpy_files.sort()
    for path in rpy_files:
        base = os.path.basename(path)
        if base.startswith(SKIP_FILES_PREFIX):
            continue
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
                raw = fh.read()
        except OSError as exc:
            print("  [WARN] 无法读取 %s: %s" % (path, exc))
            continue

        lines = raw.splitlines()
        current = None
        body_says = 0
        body_lines = 0
        for i, line in enumerate(lines, 1):
            stripped = line.strip()
            m = LABEL_RE.match(line)
            if m and not stripped.startswith("#"):
                if current is not None:
                    current.says = body_says
                    current.lines = body_lines
                    current.end = i - 1
                name = m.group(2)
                if name == "_":
                    # screen 语言的 `label _("文本")` 不是脚本 label（Dissonance
                    # 等游戏常见）；否则会被误报为重复标签，并把 screen 文本
                    # 算进上一个 label 的对话密度。
                    current = None
                    body_says = body_lines = 0
                    continue
                info = LabelInfo(name, path, i, m.group(3))
                if name in labels:
                    duplicates.append((name, labels[name].hint, info.hint))
                else:
                    labels[name] = info
                current = info
                body_says = 0
                body_lines = 0
                continue
            if current is not None:
                body_lines += 1
                if stripped and not stripped.startswith("#"):
                    if stripped[0] in "\"'" or stripped.startswith("renpy.say"):
                        body_says += 1
        if current is not None:
            current.says = body_says
            current.lines = body_lines
            current.end = len(lines)

    return labels, rpy_files, duplicates


def file_sort_key(path):
    """script.rpy / scriptcp2.rpy 排最前并按章节号排序，其余按文件名。"""
    base = os.path.basename(path).lower()
    if base == "script.rpy":
        return (0, 0, base)
    m = re.match(r"^script(?:cp(\d+))?\.rpy$", base)
    if m:
        return (0, int(m.group(1) or 0) + 1, base)
    return (1, 0, base)


def is_stub(name):
    return any(re.match(p, name) for p in STUB_PATTERNS)


def classify(labels, min_says=4):
    """把标签分成 story / nav / special 三类。

    story: 剧情场景候选（对话密度达标、无参数、非桩/特殊标签）
    nav:   其余普通标签（自动跳过的目标）
    """
    story, nav = {}, {}
    for name in sorted(labels, key=lambda n: (file_sort_key(labels[n].file), labels[n].line)):
        info = labels[name]
        if name in SPECIAL_LABELS or name.startswith("_"):
            continue
        if info.params:
            nav[name] = info
            continue
        if is_stub(name):
            nav[name] = info
            continue
        if info.says >= min_says or (info.lines >= 40 and info.says >= 2):
            story[name] = info
        else:
            nav[name] = info
    return story, nav


def ordered_story(story):
    """按 (文件序, 行号) 排出线性顺序。"""
    return sorted(story.values(), key=lambda i: (file_sort_key(i.file), i.line))


# ---------------------------------------------------------------------------
# 线性机制检测
# ---------------------------------------------------------------------------

LINEAR_MARKERS = [
    ("game_mode 变量", re.compile(r"^\s*(?:default|define)\s+game_?mode\w*\b", re.M | re.I)),
    ("模式变量赋值", re.compile(
        r"^\s*(?:\$\s*)?game_?mode\w*\s*=\s*(?:[\"'][^\"']*[\"']|True|False)\b", re.M)),
    # 入口/跳转要能吃下 lineareventlist / linearstuff / linear_start 这类命名：
    # 只认 `label linear` 会漏掉 FriendshipClub 式（入口叫 lineareventlist，
    # 事件末尾 170 处 `jump lineareventlist`），从而误判成「纯沙盒」去叠加补丁。
    ("linear 入口", re.compile(
        r"^\s*label\s+linear(?:stuff|mode|events?\w*|eventlist\w*|_?\d+|_start\w*|_chapter\w*)?\s*:", re.M)),
    ("linear 跳转", re.compile(
        r"\bjump\s+linear(?:stuff|mode|events?\w*|eventlist\w*|_?\d+|_start\w*|_chapter\w*)?(?![A-Za-z_])")),
    ("线性模式判定", re.compile(
        r"\bgame_?mode\w*\s*(?:==|!=)\s*(?:[\"']linear[\"']|True|False)")),
    ("linear 字面量", re.compile(r"[\"']linear[\"']")),
    ("get_event_list 事件表", re.compile(r"def\s+get_event_list\s*\(")),
    ("pick_event 驱动函数", re.compile(r"def\s+pick_event\s*\(")),
    ("模式切换按钮", re.compile(r"SetVariable\(\s*[\"']game_?mode\w*[\"']")),
    ("linear_mode 变量", re.compile(r"\blinear_mode\b")),
]

# 强标记：命中任一即可判定「游戏已内置线性机制」，add 会拒绝叠加补丁。
# 「linear 字面量」故意不算强标记——动画 transform 的 linear 也可能以同名字符串
# 出现，只在 analyze 里作为线索展示，交由人工确认。
STRONG_LINEAR_MARKERS = {
    "game_mode 变量", "模式变量赋值", "linear 入口", "linear 跳转",
    "线性模式判定", "get_event_list 事件表", "pick_event 驱动函数",
    "模式切换按钮", "linear_mode 变量",
}


def has_builtin_linear(hits, event_ids):
    """是否检测到游戏自带线性机制。"""
    return bool(event_ids) or any(hits.get(n) for n in STRONG_LINEAR_MARKERS)


def detect_linear(game_dir, rpy_files):
    """返回 (hits: list[(名称, [file:line...])], event_list_file, event_ids)"""
    hits = {name: [] for name, _ in LINEAR_MARKERS}
    event_list_file = None
    event_ids = []

    for path in rpy_files:
        base = os.path.basename(path)
        if base.startswith(SKIP_FILES_PREFIX):
            continue
        try:
            with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
                text = fh.read()
        except OSError:
            continue

        for name, rx in LINEAR_MARKERS:
            for m in rx.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                hits[name].append("%s:%d" % (base, line_no))

        m = re.search(r"def\s+get_event_list\s*\(", text)
        if m and event_list_file is None:
            event_list_file = path
            block = find_event_list_block(path)
            if block:
                with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
                    lines = fh.read().splitlines()
                body = "\n".join(lines[block[0] - 1:block[1]])
                body = re.sub(r"#.*$", "", body, flags=re.M)
                seen = set()
                for token in IDENT_RE.findall(body):
                    if token not in seen and not keyword.iskeyword(token):
                        seen.add(token)
                        event_ids.append(token)

    return hits, event_list_file, event_ids


def build_event_map(game_dir):
    """扫描 define <var> = Event(id="...", ...) 定义, 返回 {变量名: (id, hint)}。

    事件表里引用的是 Event 对象变量, 真正的跳转标签是 Event 的 id。
    """
    event_map = {}
    for root, dirs, files in os.walk(os.path.normpath(game_dir)):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(files):
            if not fn.lower().endswith(".rpy") or fn.startswith(SKIP_FILES_PREFIX):
                continue
            path = os.path.join(root, fn)
            try:
                with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                continue
            for m in EVENT_DEF_RE.finditer(text):
                var = m.group(1)
                tail = text[m.start():m.start() + 3000]
                close = tail.find("\n)")
                if close == -1:
                    close = tail.find(")\n") + 1
                slice_ = tail[:close if close > 0 else 3000]
                idm = re.search(r'\bid\s*=\s*["\']([^"\']+)["\']', slice_)
                hint = "%s:%d" % (fn, text.count("\n", 0, m.start()) + 1)
                event_map[var] = (idm.group(1) if idm else None, hint)
    return event_map


def extract_router(game_dir, router_label):
    """从 <router_label> 标签体内提取 'if <cond>: / jump <label>' 路由链。

    沙盒游戏的剧情分发通常是路由标签开头一长串 if/jump; FF 快进按这张表
    逐日判定下一个剧情天。返回 [(cond, label), ...]，解析不到返回 []。
    """
    if_re = re.compile(r"^(\s*)(?:if|elif)\s+(.+):\s*(?:#.*)?$")
    jump_re = re.compile(r"^\s*jump\s+([A-Za-z_]\w*)\s*(?:#.*)?$")
    label_re = re.compile(r"^(\s*)label\s+%s\s*[:(]" % re.escape(router_label))
    label_boundary_re = re.compile(r"^label\s+")
    for root, dirs, files in os.walk(os.path.normpath(game_dir)):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(files):
            if not fn.lower().endswith(".rpy") or fn.startswith(SKIP_FILES_PREFIX):
                continue
            path = os.path.join(root, fn)
            try:
                with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
                    lines = fh.read().splitlines()
            except OSError:
                continue
            start = None
            label_indent = 0
            for i, line in enumerate(lines):
                m_label = label_re.match(line)
                if m_label:
                    start = i + 1
                    label_indent = len(m_label.group(1))
                    break
            if start is None:
                continue
            entries = []
            body_indent = None
            i = start
            while i < len(lines):
                line = lines[i]
                stripped = line.strip()
                if not stripped or stripped.startswith("#"):
                    i += 1
                    continue
                indent = len(line) - len(line.lstrip())
                # 标签在 Ren'Py 里是位置标记：主体延续到下一个同级/顶层 label。
                if indent <= label_indent and label_boundary_re.match(stripped):
                    break
                if body_indent is None:
                    body_indent = indent
                if indent != body_indent:
                    i += 1
                    continue
                m = if_re.match(line)
                if m:
                    j = i + 1
                    while j < len(lines) and not lines[j].strip():
                        j += 1
                    jm = jump_re.match(lines[j]) if j < len(lines) else None
                    if jm:
                        entries.append((m.group(2).strip(), jm.group(1)))
                        i = j + 1
                        continue
                i += 1
            return entries
    return []



# ---------------------------------------------------------------------------
# 子命令: analyze
# ---------------------------------------------------------------------------

_NAV_LABEL_NAMES = {
    "daypassage", "daystart", "dayending", "weekdaylunch", "weekendmorn",
    "weekendeve", "weekendwander", "weekendpassage", "phonetalk", "phoneending",
}
_NAV_LABEL_RE = re.compile(r"^(go|weekday|weekend|day)[A-Za-z_]*$")


def detect_navigation_scheduler(labels):
    """检测作者自带的导航层调度器：day*/weekday*/weekend*/go* 标签里的 if->jump 事件链。

    命中说明游戏已经有「日推进 + 事件条件」的真相源；线性模式应当接管
    导航层复用它，而不是另写一套链（两套调度一定会漂移）。
    """
    out = []
    spans = _label_spans(labels)
    for name, body in spans.items():
        if not (name in _NAV_LABEL_NAMES or _NAV_LABEL_RE.match(name)):
            continue
        branches = len(re.findall(
            r"^[ \t]+if\s+.+:\s*\n[ \t]+jump\s+[A-Za-z_]\w*", body, re.M))
        adv = len(re.findall(r"totaldays\s*\+=", body))
        if branches or adv:
            out.append((name, branches, adv))
    out.sort(key=lambda x: (-x[1], x[0]))
    return out


def _report_table_patch(tables, game_dir, chains=None):
    """analyze 的表驱动补丁段落（内置线性 / 仅补丁 两种情况共用）。"""
    order, flag_map, ends = parse_linear_table(tables[0][1]) or ([], {}, set())
    n_flags = len([v for v in flag_map.values() if isinstance(v, str)])
    n_gates = len(flag_map) - n_flags
    print("\n[+] 检测到表驱动线性补丁: %s（%d 条顺序表, flag 映射 %d 条, 门控 %d 条）"
          % (os.path.basename(tables[0][0]), len(order), n_flags, n_gates))
    print("    它不是游戏原生入口，而是外挂补丁（顺序表 + 回调 + 结束标签 %s）。"
          % ("/".join(sorted(ends)[:4]) or "无"))
    print("    验收: python linear_mode.py lint \"%s\" --table" % game_dir)
    if chains:
        print("    另有 %d 个含大量 `if flag == False:` 块的事件文件（如 %s）——"
              % (len(chains), os.path.basename(chains[0][0])))
        print("    多为事件内部钩子，表驱动补丁下不参与调度，可忽略。")


def cmd_analyze(args):
    game_dir = resolve_game_dir(args.game_dir)
    print("=" * 62)
    print("线性模式分析: %s" % game_dir)
    print("=" * 62)

    labels, rpy_files, duplicates = parse_game(game_dir)
    if not rpy_files:
        print("[ERROR] 未找到 .rpy 源码。游戏只发布了 .rpyc 时，先运行:")
        print("        python scripts/unrpyc.py <游戏>/game")
        return 2

    story, nav = classify(labels, min_says=args.min_says)
    print("源码文件: %d 个 | 标签: %d 个 (重复: %d)" % (len(rpy_files), len(labels), len(duplicates)))
    print("场景候选: %d 个 | 导航/辅助标签: %d 个" % (len(story), len(nav)))
    print("读法: 【事实】= 可回查的源码位置与计数;【启发式】= 模式匹配, 可能误报;"
          "【建议】= 路线取舍, 由你定。")

    sched = detect_navigation_scheduler(labels)
    if sched:
        print("\n【启发式】导航层调度器（作者自带的日推进/事件 if 链）:")
        for name, branches, adv in sched[:8]:
            print("    %-16s 事件分支 %2d | 日期推进 %d" % (name, branches, adv))
        print("  【建议】接管导航层（label_overrides + 一个日期函数），复用这些 if 链；")
        print("            不要重造上百块手动链（双真相源必然漂移）。"
              "见 references/sandbox_linear_design.md 三·六")

        total_events = len([n for n in labels if re.match(r"^me\d+$", n)
                            or re.match(r"^[a-z]+event\d+$", n)])
        sched_branches = sum(b for _, b, _ in sched)
        if total_events and sched_branches < total_events * 0.5:
            print("  [!] 调度器只覆盖 %d / %d 个事件：角色事件多挂在地点标签里，"
                  % (sched_branches, total_events))
            print("      只靠接管调度器排不出全序 —— 这类游戏要「顺序表 + 调度器兜底」，")
            print("      顺序表需人工定稿（takeover 只管日推进与主线判据）。")

    hits, event_list_file, event_ids = detect_linear(game_dir, rpy_files)
    core = [n for n in hits if hits[n] and n in STRONG_LINEAR_MARKERS]
    chains = find_chain_files(game_dir, labels)
    tables = find_table_patches(game_dir)
    disabled = find_disabled_chains(game_dir)
    if has_builtin_linear(hits, event_ids):
        print("\n【事实】检测到已内置线性机制:")
        for name in core:
            locs = hits[name][:3]
            more = "" if len(hits[name]) <= 3 else " ...共 %d 处" % len(hits[name])
            print("    %-18s %s%s" % (name, ", ".join(locs), more))
        if event_list_file:
            print("    事件表: %s (%d 个事件)" % (os.path.basename(event_list_file), len(event_ids)))
        # 自带机制优先级最高：先下「用自带入口」的结论，链/表只作补充信息。
        # 旧版在这里先判 tables/chains，于是一条被误判的链就能把「用自带入口」
        # 顶掉，读者（AI 或人）接着就会去改名停用原链、另写一份补丁。
        print("\n  【建议】游戏自带线性入口，直接使用游戏内 Linear 模式。")
        print("        不要叠加 add 补丁，也不要把自带链改名停用(.bak)后另写一份——")
        print("        自带链有问题时先 lint 定位，再最小修复原链。")
        if event_list_file:
            print("        校验/扩充事件表: python linear_mode.py modify \"%s\"" % game_dir)
        if tables:
            _report_table_patch(tables, game_dir, chains)
        if chains:
            print("\n[!] 另检出链式路由文件（可能就是该入口的实现，不一定是第三方补丁）:")
            for path, _text, count in chains[:3]:
                print("    %-24s %4d 块  %s" % (os.path.basename(path), count, path))
            print("    先体检再动它: python linear_mode.py lint \"%s\"" % game_dir)
    elif tables:
        print("\n【事实】未检出模式变量，但发现了表驱动补丁（可能是靠 lin_* / lm_* 变量自己驱动）:")
        _report_table_patch(tables, game_dir, chains)
    elif chains:
        print("\n【事实】未检出模式变量，但发现了链式线性补丁: %s"
              % os.path.basename(chains[0][0]))
        print("    先用 lint 验收这条链；需要重做时按「导航层接管」重建，不要 add 叠加:")
        print("    python linear_mode.py lint \"%s\"" % game_dir)
    else:
        print("\n【事实】未检测到线性机制（纯沙盒/纯线性叙事）。")
        weak = [n for n in hits if hits[n] and n not in STRONG_LINEAR_MARKERS]
        if weak:
            print("[?] 弱线索: %s —— 可能是动画 transform 的 linear，也可能是"
                  "未识别的线性机制，add 前建议人工确认" % ", ".join(weak))
        print("  可用 add 生成剧情目录补丁（悬浮按钮 + 顺序目录 + 自动跳过导航）:")
        print("    python linear_mode.py add \"%s\"" % game_dir)

    if disabled:
        for path, count in disabled[:3]:
            print("\n[INFO] 已停用的链式补丁: %s（%d 块）"
                  % (os.path.basename(path), count))
        print("       这类 .bak 说明旧链被改名停用；若游戏里线性仍在跑，说明有替代补丁生效。")

    if duplicates:
        print("\n[WARN] 重复标签定义（Ren'Py 会告警，可能影响跳转）:")
        for name, a, b in duplicates[:8]:
            print("    %s: %s vs %s" % (name, a, b))

    seq = ordered_story(story)
    print("\n【启发式】剧情场景顺序预览 (前 25 / 共 %d):" % len(seq))
    for i, info in enumerate(seq[:25], 1):
        print("  %3d. %-32s %s" % (i, info.name, info.hint))
    print("\n场景过少? 调整阈值: --min-says (默认 %d), 或用 --include 加入具体标签" % args.min_says)
    print("\n本报告没覆盖: 玩家是否真按这个顺序看到、门控是否都触发 —— 静态分析只能证伪"
          "（表项缺失 / 幽灵 flag / 重复块），证实要靠实跑埋点:")
    print("    python linear_mode.py trace \"%s\"   # 装埋点 → 玩一条线 → --report" % game_dir)
    return 0


# ---------------------------------------------------------------------------
# 子命令: add
# ---------------------------------------------------------------------------

PATCH_TEMPLATE = r"""
## ============================================================================
## zzz_linear_mode.rpy — 线性模式 / 剧情目录补丁 (自动生成，可整体删除还原)
## 由 tools/linear/linear_mode.py 生成于 @DATE@
## 游戏: @GAME@
## 场景数: @COUNT@  (阈值 min_says=@MINSAYS@)
##
## 功能:
##   1. 屏幕右上角仅一个悬浮按钮: Linear = 线性模式开关
##   2. 开启后场景结束进入导航标签时, 自动跳到下一个剧情场景
##   3. Shift+L 打开场景目录: 手动上一/下一/跳转、变量助手 (补设 flag)
##   4. 已播场景自动标记 (lm_done), 目录里打勾; 重进线性可续播
##
## 设计原则: 半自动线性 — 选项与分支保留 (剧情内 menu 玩家自选, 不做自动选),
##           沙盒机制跳过 (导航标签: 日常/地图/时间推进)。表外剧情性标签
##           (如 actualintro) 必须纳入 LM_STORY, 否则会被误当导航跳过。
##
## 说明: 自动播放只重定向"顶层跳转"进入的导航标签; 场景内部 call 的子标签
##       不受影响。个别场景依赖未初始化的变量时, 用 Helper 补设后重跳。
## ============================================================================

default lm_overlay = True
default lm_auto = False
default lm_pos = 0
default lm_done = set()
default lm_expr = ""

init -5 python:
    # (label, 来源提示) 的线性顺序表 — 想调整顺序/增删场景改这里即可
    LM_STORY = [
@STORY@
    ]
    LM_INDEX = {}
    for _i, (_lbl, _hint) in enumerate(LM_STORY):
        LM_INDEX[_lbl] = _i
    LM_STORY_SIZE = len(LM_STORY)
    # 永不重定向的引擎标签
    LM_PROTECT = set([
        "start", "after_load", "quit", "main_menu", "before_main_menu",
        "splashscreen", "_confirm_screen",
    ])

    # 剧情路由表 (linear_mode.py --router 从游戏路由标签的 if/jump 链提取):
    # (条件表达式, 目标标签) — FF 快进按此顺序判定下一个剧情天
    LM_ROUTER = [
@ROUTER@
    ]

    def lm_next_label():
        if renpy.store.lm_pos + 1 < LM_STORY_SIZE:
            return LM_STORY[renpy.store.lm_pos + 1][0]
        return None

    def lm_prev_label():
        if renpy.store.lm_pos - 1 >= 0:
            return LM_STORY[renpy.store.lm_pos - 1][0]
        return None

    def lm_in_call():
        # 处于 call 栈中说明是场景内部子流程, 不做重定向
        try:
            return bool(renpy.game.context().stack)
        except Exception:
            return False

    def lm_router_check():
        # 按游戏路由链顺序判定: 当前是否该进入某个剧情天, 返回标签或 None
        if not LM_ROUTER:
            return None
        ns = vars(renpy.store)
        for cond, lbl in LM_ROUTER:
            try:
                if eval(cond, ns):
                    return lbl
            except Exception:
                continue
        return None

    def lm_router_blocked():
        # 找出因缺失 flag 而卡住的剧情天: 把条件里的裸变量强制为 True 后
        # 条件能通过 = 只差这些变量。返回 (标签, [缺失变量]) 或 None
        if not LM_ROUTER:
            return None
        st = renpy.store
        import re as _lm_re
        for cond, lbl in LM_ROUTER:
            try:
                if eval(cond, vars(st)):
                    continue
            except Exception:
                continue
            idents = []
            for tok in _lm_re.findall(r"[A-Za-z_]\w*", cond):
                if tok in ("and", "or", "not", "True", "False", "totaldays", "day"):
                    continue
                if tok not in idents:
                    idents.append(tok)
            ns = dict(vars(st))
            forced = []
            for tok in idents:
                if not ns.get(tok):
                    ns[tok] = True
                    forced.append(tok)
            if not forced:
                continue
            try:
                if eval(cond, ns):
                    return (lbl, forced)
            except Exception:
                continue
        return None

    # 星期循环长度, 按游戏实际改 (AfterDark: day 0..7 共 8 天; 其他游戏常见 7 天)
    LM_DAY_MOD = 8

    # 好感/天数门控补偿表: label -> (最小 totaldays, [(角色对象名, 好感属性, 最小好感), ...])
    # 线性模式跳过日常导航后 totaldays/affection 冻结, 门控事件条件永远不满足;
    # 进入表内场景前自动补齐累积值 (只补数值, 不补完成 flag — 线性顺序本身保证前置事件先播)。
    # 例: 'izra_5_event': (10, [('Izra', 'affection', 5)])
    # 生成器默认空表; 按游戏调度链 (class_scene / 角色 events 标签的 if/elif) 手动补。
    LM_GATES = {
    }

    def lm_compensate(lbl):
        # 进入表内剧情标签前, 补齐该事件已知的 totaldays/好感门控
        gate = LM_GATES.get(lbl)
        if not gate:
            return
        st = renpy.store
        min_days, affs = gate
        if min_days is not None and getattr(st, 'totaldays', 0) < min_days:
            st.totaldays = min_days
            # 游戏里 totaldays += 1 与 day += 1 同步; day 按 LM_DAY_MOD 循环
            st.day = min_days % LM_DAY_MOD
        for obj_name, attr, minv in affs:
            obj = getattr(st, obj_name, None)
            if obj is None:
                continue
            cur = getattr(obj, attr, 0)
            if cur < minv:
                setattr(obj, attr, minv)

    def lm_ff_to_story():
        # 快进到下个剧情天: 逐日推进日历 (等价于游戏 gotoX 的 totaldays+1 / 星期+1),
        # 每天先问路由链要不要触发剧情; 被缺 flag 卡住就停下提示 (Variable Helper 补)
        st = renpy.store
        for _ in range(120):
            lbl = lm_router_check()
            if lbl:
                renpy.jump(lbl)
                return
            blocked = lm_router_blocked()
            if blocked:
                renpy.notify("FF blocked at %s: set %s" % (blocked[0], ", ".join(blocked[1])))
                return
            st.totaldays = getattr(st, "totaldays", 1) + 1
            # day 合法范围 0..LM_DAY_MOD-1; 原 (day%7)+1 在 day=7 时产出 8 (非法, 星期画面卡死)
            st.day = (getattr(st, "day", 0) + 1) % LM_DAY_MOD
        renpy.notify("FF: no story day within 120 days")

    # init 阶段也会触发 label 回调 (例: gui.init() -> call_in_new_context("_style_reset")
    # 执行 init label _style_reset), 那时 default 变量尚未建立, 直接读 st.lm_auto
    # 会抛 AttributeError 崩在启动。故所有 store 变量一律 getattr 兜底 + 整体 try。
    _lm_callback_warned = [False]

    def lm_label_callback(label, abnormal):
        try:
            st = renpy.store
            if getattr(st, "_in_replay", None):
                return
            if getattr(st, "main_menu", False):
                return
            idx = LM_INDEX.get(label)
            if idx is not None:
                # lm_pos 不存在 = 仍在 init 阶段, 不做任何写入
                if getattr(st, "lm_pos", None) is None:
                    return
                st.lm_pos = idx
                lm_compensate(label)
                if getattr(st, "lm_done", None) is None:
                    st.lm_done = set()
                st.lm_done.add(label)
                return
            if not getattr(st, "lm_auto", False):
                return
            if label in LM_PROTECT or label.startswith("_"):
                return
            if lm_in_call():
                return
            nxt = lm_next_label()
            if nxt and nxt != label:
                st.lm_pos = LM_INDEX[nxt]
                renpy.jump(nxt)
        except renpy.game.JumpException:
            # 跳转异常必须继续传播: 引擎主循环捕获后完成跳转; 若被下面的
            # except Exception 吞掉, 自动播放会"按钮 ON 但永不跳转"
            raise
        except Exception:
            if not _lm_callback_warned[0]:
                _lm_callback_warned[0] = True
                try:
                    renpy.notify("Linear Mode: label callback error (ignored)")
                except Exception:
                    pass

    # 引擎版本自适应: Ren'Py 8.0+ 提供列表形式 config.label_callbacks,
    # 而 7.x (如 7.4.8) 只有单数 config.label_callback。
    # 旧版访问 label_callbacks 会抛 "not a known configuration variable" 直接崩在 init。
    try:
        config.label_callbacks.append(lm_label_callback)
    except Exception:
        _lm_prev_label_callback = config.label_callback
        if _lm_prev_label_callback is None:
            config.label_callback = lm_label_callback
        else:
            def _lm_label_callback_chain(label, abnormal):
                _lm_prev_label_callback(label, abnormal)
                lm_label_callback(label, abnormal)
            config.label_callback = _lm_label_callback_chain

    def lm_go(delta):
        lbl = lm_next_label() if delta > 0 else lm_prev_label()
        if lbl is None:
            renpy.notify("Linear Mode: no more scenes")
            return
        renpy.store.lm_pos = LM_INDEX[lbl]
        renpy.jump(lbl)

    def lm_run_expr():
        expr = (renpy.store.lm_expr or "").strip()
        if not expr:
            return
        try:
            exec(expr, vars(renpy.store))
            renpy.notify("OK: " + expr)
        except Exception as exc:
            renpy.notify("Error: %s" % exc)

    def lm_rows():
        # ("h", 标题) / ("s", label, 显示文本) — 目录按源文件分组
        rows = []
        last_file = None
        for i, (lbl, hint) in enumerate(LM_STORY):
            fname = hint.rsplit(":", 1)[0]
            if fname != last_file:
                last_file = fname
                rows.append(("h", "== %s ==" % fname))
            disp = "%d. %s   (%s)" % (i + 1, lbl, hint)
            if i == renpy.store.lm_pos:
                disp = "{color=#ffd166}{b}" + disp + "{/b}{/color}"
            elif getattr(renpy.store, "lm_done", None) and lbl in renpy.store.lm_done:
                # 已播: 灰色删除线
                disp = "{color=#7f8fa6}{s}" + disp + "{/s}{/color}"
            rows.append(("s", lbl, disp))
        return rows

screen lm_overlay():
    zorder 100
    if not main_menu and lm_overlay:
        frame:
            xpos 0.99
            xanchor 1.0
            ypos 0.015
            background Solid("#000000a8")
            padding (8, 4)
            if lm_auto:
                textbutton "Linear: ON" action ToggleVariable("lm_auto") text_size 16 text_color "#ffd166"
            else:
                textbutton "Linear: OFF" action ToggleVariable("lm_auto") text_size 16 text_color "#aaaaaa"
        key "shift_K_l" action Show("lm_directory")

screen lm_directory():
    modal True
    zorder 101
    add Solid("#000000e6")
    frame:
        xalign 0.5
        yalign 0.5
        xmaximum 1200
        ysize 820
        background Solid("#101014f5")
        padding (24, 18)
        vbox:
            spacing 10
            # Ren'Py 的 [] 插值不支持算术表达式 ([lm_pos+1] 会 NameError), 先算好再直接传给 text
            $ lm_dir_title = "Linear Mode — Scene Directory " + str(lm_pos + 1) + "/" + str(LM_STORY_SIZE)
            text lm_dir_title size 30 color "#ffd166"
            hbox:
                spacing 14
                textbutton "Next Scene" action Function(lm_go, 1)
                textbutton "Prev Scene" action Function(lm_go, -1)
                if LM_ROUTER:
                    textbutton "FF >>" action Function(lm_ff_to_story)
                if lm_auto:
                    textbutton "Linear: ON" action ToggleVariable("lm_auto") text_color "#ffd166"
                else:
                    textbutton "Linear: OFF" action ToggleVariable("lm_auto")
                textbutton "Variable Helper" action Show("lm_helper")
                textbutton "Close" action Hide("lm_directory")
            viewport id "lm_vp":
                mousewheel True
                scrollbars "vertical"
                yfill True
                vbox:
                    spacing 2
                    for row in lm_rows():
                        if row[0] == "h":
                            text row[1] size 20 color "#7f8fa6" yoffset 8
                        else:
                            textbutton row[2]:
                                action [Jump(row[1]), Hide("lm_directory")]
                                background "#00000000"
                                hover_background "#2d3436"
                                text_size 20
                                xfill True
                                xpadding 8

screen lm_helper():
    modal True
    zorder 102
    add Solid("#000000d9")
    frame:
        xalign 0.5
        yalign 0.5
        xmaximum 1000
        background Solid("#101014f5")
        padding (24, 18)
        vbox:
            spacing 10
            text "Variable Helper — 在 store 里执行 python 赋值" size 26 color "#ffd166"
            text "例: some_flag = True    day122 = True    c_lisa_love = 10" size 20 color "#aaaaaa"
            input default "" value VariableInputValue("lm_expr") length 200
            hbox:
                spacing 14
                textbutton "Run" action [Function(lm_run_expr), SetVariable("lm_expr", "")]
                textbutton "Close" action Hide("lm_helper")

init python:
    config.overlay_screens.append("lm_overlay")
"""


def resolve_game_dir(path):
    """接受项目根目录或 game/ 目录，统一返回 game 目录。"""
    path = os.path.normpath(os.path.abspath(path))
    if os.path.isdir(os.path.join(path, "game")):
        return os.path.join(path, "game")
    return path


def cmd_add(args):
    game_dir = resolve_game_dir(args.game_dir)
    if not os.path.isdir(game_dir):
        print("[ERROR] 目录不存在: %s" % game_dir)
        return 2

    out_path = os.path.join(game_dir, args.out or "zzz_linear_mode.rpy")
    if os.path.exists(out_path) and not args.force:
        print("[ERROR] 补丁已存在: %s (覆盖请加 --force, 会先做 .bak 备份)" % out_path)
        return 2

    labels, rpy_files, duplicates = parse_game(game_dir)
    if not rpy_files:
        print("[ERROR] 未找到 .rpy 源码; 先用 scripts/unrpyc.py 反编译 .rpyc")
        return 2

    hits, event_list_file, event_ids = detect_linear(game_dir, rpy_files)
    if has_builtin_linear(hits, event_ids) and not args.force:
        core = [n for n in hits if hits[n] and n in STRONG_LINEAR_MARKERS]
        evidence = ", ".join(core) or "get_event_list 事件表"
        if event_list_file:
            print("[ERROR] 该游戏已内置线性机制 (%s); 直接用 modify 校验/扩充。"
                  % evidence)
        else:
            print("[ERROR] 该游戏已内置线性机制 (%s); 直接使用游戏自带 Linear 入口，"
                  "不要叠加 add 补丁。" % evidence)
        print("        也不要改名停用自带链(.bak)后另写一份——那是乱改；")
        print("        自带链有问题先 lint 定位、最小修复原链。")
        print("        仅当自带机制确已不可用、仍要额外叠加目录补丁时, 加 --force")
        return 2

    story, nav = classify(labels, min_says=args.min_says)
    story_map = {i.name: i for i in story.values()}

    include = [x.strip() for x in (args.include or []) if x.strip()]
    exclude = set(x.strip() for x in (args.exclude or []) if x.strip())
    for name in include:
        if name not in labels:
            print("[ERROR] --include 的标签不存在: %s" % name)
            return 2
        story_map[name] = labels[name]
    for name in exclude:
        story_map.pop(name, None)

    if args.list:
        seq = []
        with open(args.list, "r", encoding="utf-8-sig") as fh:
            for line in fh:
                line = re.sub(r"#.*$", "", line).strip()
                if not line:
                    continue
                name = line.split()[0]
                if name not in labels:
                    print("[ERROR] --list 中的标签不存在: %s" % name)
                    return 2
                seq.append(labels[name])
        if not seq:
            print("[ERROR] --list 文件为空: %s" % args.list)
            return 2
    else:
        seq = ordered_story(story_map)

    if not seq:
        print("[ERROR] 场景候选为空; 降低 --min-says (当前 %d) 或用 --include 指定标签" % args.min_says)
        return 2

    story_lines = "\n".join(
        '        ("%s", "%s"),' % (info.name, info.hint) for info in seq
    )

    router_block = ""
    if args.router:
        router_entries = extract_router(game_dir, args.router)
        if not router_entries:
            print("[ERROR] 未在 label %s 中找到 if/jump 路由链" % args.router)
            return 2
        router_block = "".join("        (%r, %r),\n" % (c, l) for c, l in router_entries)

    patch = (
        PATCH_TEMPLATE
        .replace("@DATE@", datetime.date.today().isoformat())
        .replace("@GAME@", os.path.basename(os.path.dirname(game_dir)))
        .replace("@COUNT@", str(len(seq)))
        .replace("@MINSAYS@", str(args.min_says))
        .replace("@STORY@", story_lines)
        .replace("@ROUTER@", router_block)
    )

    if os.path.exists(out_path):
        backup.create_bak(out_path)
    backup.atomic_write_text(out_path, patch, encoding="utf-8", newline="\n")

    print("=" * 62)
    print("已生成线性模式补丁: %s" % out_path)
    print("场景: %d 个 | 导航标签(自动跳过目标): %d 个 | 阈值 min_says=%d"
          % (len(seq), len(nav), args.min_says))
    if args.router:
        n_router = len([1 for l in router_block.splitlines() if l.strip()])
        print("剧情路由链: %d 条 (来自 label %s)" % (n_router, args.router))
    print("-" * 62)
    print("游戏内用法:")
    print("  1. 启动/读档进入游戏, 右上角只有一个悬浮按钮: Linear = 线性模式开关")
    print("  2. 开启 Linear 后, 场景结束会自动跳进下一个剧情场景, 跳过地图/日程导航")
    print("     (设计原则: 选项与分支保留 — 剧情内 menu 玩家自选; 沙盒机制跳过)")
    print("  3. 跳转后报变量缺失时, 按 Shift+L 打开目录, 用 Variable Helper 补设 flag 再跳")
    print("  4. Shift+L 随时打开场景目录 (手动上一/下一/跳转; 灰色删除线 = 已播)")
    if args.router:
        print("  5. 目录里的 FF >> = 快进到下个剧情天: 自动逐日推进日历跳过日常,")
        print("     被前置 flag 卡住时会提示缺哪个变量 (Variable Helper 补后再按)")
    print("-" * 62)
    print("微调: 直接编辑 %s 里的 LM_STORY 列表 (顺序/增删), 以及" % os.path.basename(out_path))
    print("      LM_GATES 补偿表 (好感/天数门控, 见表内注释格式; 按游戏调度链手动补)")
    print("还原: 删除该文件即可, 不改动任何原游戏脚本")
    return 0


# ---------------------------------------------------------------------------
# 子命令: modify
# ---------------------------------------------------------------------------

def find_event_list_block(path):
    """定位 get_event_list 的 return [ ... ] 行号范围。返回 (start_line, end_line) 或 None"""
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        lines = fh.read().splitlines()
    start = None
    for i, line in enumerate(lines, 1):
        if re.search(r"def\s+get_event_list\s*\(", line):
            start = i
            break
    if start is None:
        return None
    ret = None
    for j in range(start - 1, min(start + 30, len(lines))):
        if re.search(r"return\s*\[", lines[j]):
            ret = j
            break
    if ret is None:
        return None
    # 与 return [ 同缩进的 ']' 即列表结束
    indent = len(lines[ret]) - len(lines[ret].lstrip())
    for k in range(ret + 1, len(lines)):
        stripped = lines[k].strip()
        if stripped.startswith("]") and (len(lines[k]) - len(lines[k].lstrip())) == indent:
            return (ret + 1, k + 1)  # 1-based: 内容行范围(含)
    return None


def cmd_modify(args):
    game_dir = resolve_game_dir(args.game_dir)
    labels, rpy_files, duplicates = parse_game(game_dir)
    if not rpy_files:
        print("[ERROR] 未找到 .rpy 源码; 先用 scripts/unrpyc.py 反编译 .rpyc")
        return 2

    hits, event_list_file, event_ids = detect_linear(game_dir, rpy_files)
    if not event_ids:
        print("[ERROR] 未找到 get_event_list 事件表; 该游戏可能不适合 modify,")
        print("        纯沙盒游戏请用 add 生成剧情目录补丁")
        return 2

    print("=" * 62)
    print("线性模式校验: %s" % game_dir)
    print("=" * 62)
    print("事件表: %s (%d 个条目)" % (os.path.relpath(event_list_file, game_dir), len(event_ids)))

    # 表条目是 Event 对象变量; 跳转标签 = Event(id=...) 的 id
    event_map = build_event_map(game_dir)
    order = []          # (变量名, id, hint)
    unknown = []        # 表里引用但找不到 Event 定义的变量
    for var in event_ids:
        if var in event_map:
            order.append((var, event_map[var][0], event_map[var][1]))
        else:
            unknown.append(var)
    if unknown:
        print("[WARN] %d 个表内变量没有 Event() 定义 (非事件对象或定义缺失):" % len(unknown))
        for var in unknown[:10]:
            print("    %s" % var)

    missing = [(var, eid) for var, eid, _ in order if not eid or eid not in labels]
    if missing:
        print("\n[ERROR] %d 个事件的跳转标签未找到定义 (线性模式跑到会崩溃):" % len(missing))
        for var, eid in missing[:15]:
            print("    %s -> label '%s'" % (var, eid or "?"))
        if len(missing) > 15:
            print("    ... 共 %d 个" % len(missing))
    else:
        print("[OK] 事件表内所有跳转标签都有定义")

    listed = set(var for var, _, _ in order)
    unlisted = []
    for var in sorted(event_map, key=lambda v: event_map[v][1]):
        if var not in listed:
            eid, hint = event_map[var]
            unlisted.append((var, eid, hint))

    if unlisted:
        print("\n[WARN] %d 个事件对象未进事件表 (线性模式永远不会触发):" % len(unlisted))
        for var, eid, hint in unlisted:
            print("    %-36s id=%-28s %s" % (var, eid or "?", hint))
        print("  追加到表尾: python linear_mode.py modify \"%s\" --append-new" % args.game_dir)
    else:
        print("[OK] 没有 Event 对象遗漏出表")

    for name in ("game_mode 变量", "模式切换按钮"):
        if hits[name]:
            print("[OK] %s: %s" % (name, ", ".join(hits[name][:2])))

    if args.csv:
        rows = ["order,event_var,event_id,label_defined,event_def_location"]
        for i, (var, eid, hint) in enumerate(order, 1):
            ok = eid and eid in labels
            rows.append("%d,%s,%s,%s,%s" % (i, var, eid or "?", "yes" if ok else "NO", hint))
        for var, eid, hint in unlisted:
            rows.append(",%s,%s,no,%s" % (var, eid or "?", hint))
        with open(args.csv, "w", encoding="utf-8-sig", newline="") as fh:
            fh.write("\n".join(rows) + "\n")
        print("\n已导出: %s" % args.csv)

    if args.append_new:
        if not unlisted:
            print("\n[OK] 无需追加: 所有 Event 对象都已在事件表中")
            return 0
        block = find_event_list_block(event_list_file)
        if block is None:
            print("[ERROR] 未能定位 get_event_list 的 return [ ... ] 范围")
            return 2
        with open(event_list_file, "rb") as fh:
            raw = fh.read()
        newline = "\r\n" if b"\r\n" in raw else "\n"
        with open(event_list_file, "r", encoding="utf-8-sig", errors="replace") as fh:
            lines = fh.read().splitlines()

        end_line = block[1]  # 1-based, ']' 所在行
        insert_at = end_line - 1
        indent = "      "
        added = [indent + "# appended by linear_mode.py %s" % datetime.date.today().isoformat()]
        for var, eid, hint in unlisted:
            added.append("%s%s," % (indent, var))
        lines[insert_at:insert_at] = added

        if not args.yes:
            print("\n将向 %s 的列表尾部追加 %d 个事件:" % (
                os.path.relpath(event_list_file, game_dir), len(unlisted)))
            for var, eid, hint in unlisted:
                print("    %s (id=%s, %s)" % (var, eid or "?", hint))
            ans = input("确认追加? [y/N] ").strip().lower()
            if ans != "y":
                print("已取消, 未写入")
                return 1

        backup.create_bak(event_list_file)
        backup.atomic_write_text(
            event_list_file, "\n".join(lines) + "\n",
            encoding="utf-8", newline=newline)
        print("[OK] 已追加 %d 个事件 (原文件备份为 .bak)" % len(unlisted))
    return 0


# ---------------------------------------------------------------------------
# 子命令: lint —— 对既有「链式线性补丁」做体检
# ---------------------------------------------------------------------------

_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday"]
_CHAIN_BLOCK_RE = re.compile(
    r"^(\s*)if\s+(.+?):\s*\n(.*?)^\s*jump\s+([A-Za-z_]\w*)", re.M | re.S)


def _read_text(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def _is_chain_text(text, count):
    """链式补丁的形状判定：>=3 个 `if <flag> == False:` 块，
    或 >=2 块且文件里有 `label linear*` 入口。"""
    if count >= 3:
        return True
    return count >= 2 and re.search(r"^label\s+linear", text, re.M) is not None


_CHAIN_IF_RE = re.compile(r"^\s{0,8}if\s+[A-Za-z_]\w*\s*==\s*False\s*:\s*$", re.M)
_LABEL_LINE_RE = re.compile(r"^label\s+([A-Za-z_]\w*)", re.M)

# 判定「这是一个链文件」的密度门槛：单 label 至少排这么多块，且占全文块数 >=60%。
_CHAIN_MIN_BLOCKS = 5
_CHAIN_MIN_DENSITY = 0.6


def _max_chain_blocks_per_label(text):
    """同一个 label 体内最多连续挂了多少个 `if flag == False:` 块。

    真链是一个入口 label 里排 100+ 块；事件脚本里的钩子是每个事件 1~2 块，
    散在几十个 label 里。用「单 label 内的最大块数」就能把两者分开。
    HazelEvents 实测: 总 4 块 / 单 label 最多 1 块 → 不是链。
    """
    ms = list(_LABEL_LINE_RE.finditer(text))
    best = 0
    for i, m in enumerate(ms):
        start = m.end()
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        best = max(best, len(_CHAIN_IF_RE.findall(text[start:end])))
    return best


def find_chain_files(game_dir, labels=None,
                     min_blocks=_CHAIN_MIN_BLOCKS,
                     min_density=_CHAIN_MIN_DENSITY):
    """找疑似线性链文件：单 label 内密集排布 `if <flag> == False:` 块。

    不按文件名猜（`linearstuff.rpy` / `zzz_linear_mode.rpy` 都可能），
    按「形状」识别，避免换了命名就漏检。

    判据：同一个 label 体内至少聚了 `min_blocks` 个这样的块，且占全文块数
    不低于 `min_density`。事件脚本内部的钩子（每个事件 1~2 块，散在几十个
    label 里）会被滤掉；analyze 用严格阈值（>=5 块 / 60%）以免误报，
    lint 显式指定链时用宽松阈值（>=2 块 / 80%）兜住小体量补丁。
    """
    found = []
    for root, dirs, files in os.walk(os.path.normpath(game_dir)):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(files):
            if not fn.lower().endswith(".rpy") or fn.startswith(SKIP_FILES_PREFIX):
                continue
            path = os.path.join(root, fn)
            try:
                text = _read_text(path)
            except OSError:
                continue
            count = len(_CHAIN_IF_RE.findall(text))
            if not count or not _is_chain_text(text, count):
                continue
            # 真链：单 label 里排一大串块（linearstuff 130/148）。事件脚本里
            # 偶尔两三块挨在一起（IrisEvents 2/4、scriptchp2 2/20）不算链——
            # 旧版阈值 >=2 会把它们当补丁，进而把「用自带入口」的结论顶掉。
            per_label = _max_chain_blocks_per_label(text)
            if per_label < min_blocks or per_label < count * min_density:
                continue
            found.append((path, text, count))
    return found


# --- 表驱动补丁（LIN_ORDER / LM_STORY 这类顺序表） ---------------------------

_TABLE_ORDER_RE = re.compile(
    r"^[ \t]*(LIN_ORDER|LM_STORY|LM_SEQ|EVENT_ORDER)[ \t]*=[ \t]*\[", re.M)
_TABLE_FLAG_RE = re.compile(
    r"^[ \t]*(LIN_FLAG|LM_FLAGS|LM_GATES)[ \t]*=[ \t]*\{", re.M)
_TABLE_END_RE = re.compile(
    r"^[ \t]*(LIN_END|LIN_INTERCEPT|LIN_SWITCH|LM_NAV)[ \t]*=[ \t]*\{", re.M)


def _literal_at(text, start):
    """从 start（指向 '[' 或 '{'）起截取平衡的 Python 字面量文本。"""
    if start >= len(text) or text[start] not in "[{":
        return None
    open_ch = text[start]
    close_ch = "]" if open_ch == "[" else "}"
    depth = 0
    i = start
    quote = None
    while i < len(text):
        ch = text[i]
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#":
            nl = text.find("\n", i)
            if nl < 0:
                return None
            i = nl
            continue
        elif ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return None


def _parse_literal(raw):
    try:
        return ast.literal_eval(raw)
    except (ValueError, SyntaxError):
        return None


def parse_linear_table(text):
    """解析表驱动补丁，返回 (order, flag_map, end_labels)；不是表驱动则返回 None。

    order 里的元素可以是 "me1" 或 ("me1", "script.rpy:216") 这类二元组，统一取第一项。
    """
    m = _TABLE_ORDER_RE.search(text)
    if not m:
        return None
    raw = _literal_at(text, m.end() - 1)
    data = _parse_literal(raw) if raw else None
    if not isinstance(data, (list, tuple)):
        return None

    order = []
    for item in data:
        if isinstance(item, str):
            order.append(item)
        elif isinstance(item, (list, tuple)) and item:
            order.append(str(item[0]))

    flags = {}
    m2 = _TABLE_FLAG_RE.search(text)
    if m2:
        raw2 = _literal_at(text, m2.end() - 1)
        d2 = _parse_literal(raw2) if raw2 else None
        if isinstance(d2, dict):
            for k, v in d2.items():
                if isinstance(k, str):
                    # 原样保留：字符串是「完成 flag 名」，元组/列表是门控规格
                    # （LM_GATES 的 (totaldays, [(角色, 属性, 阈值)])），两者校验口径不同
                    flags[k] = v

    ends = set()
    for m3 in _TABLE_END_RE.finditer(text):
        raw3 = _literal_at(text, m3.end() - 1)
        d3 = _parse_literal(raw3) if raw3 else None
        if isinstance(d3, (set, list, tuple)):
            ends.update(str(x) for x in d3)

    return order, flags, ends


_ORDER_SKIP_RE = re.compile(
    r"^(scene|show|hide|play|stop|queue|with|jump|call|window|voice|image|"
    r"transform|style|python|init|label|menu)\b")


def _table_hints(text):
    """顺序表里 ('label', '来源') 的第二个元素 → {label: 来源}。

    parse_linear_table 只保留标签名（lint 只需要名字），事件排列清单要显示
    "这个场景在哪个文件第几行"，所以这里单独再解析一遍字面量。
    """
    m = _TABLE_ORDER_RE.search(text)
    if not m:
        return {}
    raw = _literal_at(text, m.end() - 1)
    data = _parse_literal(raw) if raw else None
    if not isinstance(data, (list, tuple)):
        return {}
    hints = {}
    for item in data:
        if (isinstance(item, (list, tuple)) and len(item) >= 2
                and isinstance(item[0], str) and isinstance(item[1], str)):
            hints.setdefault(item[0], item[1])
    return hints


def _clean_say(text, limit=40):
    text = re.sub(r"\{[^{}]*\}|\[[^\]]*\]", "", text)
    text = text.replace("\\", "").strip()
    text = re.sub(r"\s+", " ", text)
    return text[:limit] + ("..." if len(text) > limit else "")


def _first_say(info):
    """场景块首句（台词或旁白）；跳过指令行与 menu 选项。

    menu 的选项也是 `"..."` 行，直接取第一个引号串会拿到选项文字（"Yes" /
    "Progress the Story."），在清单里等于没写。按缩进跳过 menu 整段。
    """
    if info is None:
        return ""
    try:
        with open(info.file, "r", encoding="utf-8-sig", errors="replace") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return ""
    end = info.end or len(lines)
    menu_indent = None
    for raw in lines[info.line:end]:
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip())
        if menu_indent is not None:
            if indent > menu_indent:
                continue
            menu_indent = None
        if s.startswith("menu"):
            menu_indent = indent
            continue
        if s.startswith("$") or _ORDER_SKIP_RE.match(s):
            continue
        m = re.match(r'^(?:[A-Za-z_]\w*\s+)?"(.+)"\s*$', s)
        if m:
            return _clean_say(m.group(1))
    return ""


def _gate_text(spec):
    """门控规格 (totaldays|None, [(角色, 属性, 整数)]) → 一行可读文本。"""
    if not isinstance(spec, (list, tuple)) or len(spec) != 2:
        return ""
    day, affs = spec
    parts = []
    if isinstance(day, int):
        parts.append("day>=%d" % day)
    if isinstance(affs, (list, tuple)):
        for a in affs:
            if isinstance(a, (list, tuple)) and len(a) == 3 and isinstance(a[2], int):
                parts.append("%s.%s>=%d" % (a[0], a[1], a[2]))
    return " ".join(parts)


def build_order_txt(game_dir, chain_path, order, flag_map, labels, spans, hints,
                    errors, warns, infos):
    """顺序表 → 人读的事件排列清单（lint --txt 用），返回行列表。

    清单要补静态检查给不出的三件事：顺序像不像剧情走法、门控抬升后 day 落在
    哪里、改表前后能 diff。所以每项都带来源行号与场景首句。
    """
    project = os.path.dirname(os.path.normpath(game_dir))
    title = os.path.basename(project) or project
    try:
        rel_src = os.path.relpath(chain_path, project)
    except ValueError:
        rel_src = chain_path
    gates = {k: v for k, v in flag_map.items() if isinstance(v, (tuple, list))}
    flags = {k: v for k, v in flag_map.items() if isinstance(v, str)}
    pos = {n: i for i, n in enumerate(order)}

    lines = []
    add = lines.append
    add("线性模式事件排列 — %s" % title)
    add("=" * 78)
    add("")
    add("生成时间: %s" % datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
    add("数据来源: %s" % rel_src)
    add("表项: %d | 门控: %d | 完成 flag: %d | 静态体检: ERROR %d / WARN %d / INFO %d"
        % (len(order), len(gates), len(flags), len(errors), len(warns), len(infos)))
    add("说明: 线性模式按本表顺序播放；场景内 menu 与分支照常由玩家选，只跳过导航/日常入口。")
    add("")
    add("一、结论")
    add("-" * 78)
    if errors:
        add("结构体检未通过：%d 个 ERROR，先修再谈顺序（明细见第四节）。" % len(errors))
    elif warns:
        add("结构可用：%d 个 WARN 需人工确认（多为出口与顺序观感，见第四节）。" % len(warns))
    else:
        add("结构自洽，表内无矛盾（只是必要条件，真实顺序仍要 trace 实跑对照）。")
    if gates:
        add("门控 %d 条：补偿只升不降，抬到最后一级之后 totaldays 会停在同一档；"
            "场景内凡有 `if day ==` 分支的地方都会固定走同一支，清单已逐条标注。" % len(gates))
    add("")

    groups = []
    for i, name in enumerate(order, 1):
        info = labels.get(name)
        src = hints.get(name) or (info.hint if info else "?")
        fname = src.rsplit(":", 1)[0] if ":" in src else src
        fname = os.path.basename(fname) if fname not in ("", "?") else "?"
        if not groups or groups[-1][0] != fname:
            groups.append((fname, []))
        groups[-1][1].append((i, name, src))

    add("二、逐条排列")
    add("-" * 78)
    for fname, items in groups:
        add("")
        add("== %s  (#%d-#%d) ==" % (fname, items[0][0], items[-1][0]))
        add("-" * 78)
        for i, name, src in items:
            gate = ""
            spec = gates.get(name)
            if spec is not None:
                g = _gate_text(spec)
                if g:
                    gate = "  [门控 %s]" % g
            mark = "" if name in labels else "  <== 游戏里没有这个标签"
            add("%3d. %-26s %s%s%s" % (i, name, src, gate, mark))
            body = spans.get(name, "")
            if name in labels:
                say = _first_say(labels.get(name))
                if say:
                    add("     | %s" % say)
            if re.search(r"\bif\s+day\s*==", body):
                add("     ! 场景内有 if day == 分支：门控抬升后 day 可能长期固定")
            if re.search(r"\btotaldays\s*(>=|<=|==|>|<)", body):
                add("     ! 场景内读 totaldays 做判断")
            jumps = re.findall(r"^[ \t]*jump\s+([A-Za-z_]\w*)\s*$", body, re.M)
            back = []
            for j in jumps:
                if j in pos and pos[j] < i and j not in back:
                    back.append(j)
            if back:
                add("     ! 会跳回更早的表项: %s（可能形成循环）" % ", ".join(back))

    add("")
    add("=" * 78)
    add("三、门控补偿表")
    add("-" * 78)
    if not gates:
        add("  （本表没有 LM_GATES 这类门控规格）")
    for i, name in enumerate(order, 1):
        spec = gates.get(name)
        if spec is None:
            continue
        add("  #%-4d %-26s %s" % (i, name, _gate_text(spec) or "?"))

    add("")
    add("=" * 78)
    add("四、静态体检明细")
    add("-" * 78)
    if not (errors or warns or infos):
        add("  无条目")
    for tag, items in (("ERROR", errors), ("WARN", warns), ("INFO", infos)):
        for item in items:
            add("  [%s] %s" % (tag, item))
    return lines


def find_table_patches(game_dir):
    """找表驱动线性补丁（顺序表形式，而非 if/jump 链）。"""
    found = []
    for root, dirs, files in os.walk(os.path.normpath(game_dir)):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(files):
            # 这里不能跳过 zzz_linear_mode：补丁本身就长这样，跳了就永远检测不到
            if not fn.lower().endswith(".rpy"):
                continue
            path = os.path.join(root, fn)
            try:
                text = _read_text(path)
            except OSError:
                continue
            if _TABLE_ORDER_RE.search(text):
                found.append((path, text))
    return found


def find_disabled_chains(game_dir):
    """找已改名的旧链（*.rpy.bak / *.rpyc.bak），用于「链还在但已停用」的提示。"""
    out = []
    for root, dirs, files in os.walk(os.path.normpath(game_dir)):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in sorted(files):
            if not fn.lower().endswith(".bak"):
                continue
            path = os.path.join(root, fn)
            # 同名 .rpy 还在 → 这只是备份，不是「链被停用」，别报成停用
            active = path[:-4]
            if os.path.exists(active):
                continue
            try:
                text = _read_text(path)
            except OSError:
                continue
            count = len(re.findall(
                r"^\s{0,8}if\s+[A-Za-z_]\w*\s*==\s*False\s*:\s*$", text, re.M))
            if count and _is_chain_text(text, count):
                out.append((path, count))
    return out


def _label_spans(labels):
    """label 名 -> 标签体文本（用 parse_game 的起止行）。"""
    spans = {}
    cache = {}
    for name, info in labels.items():
        if info.file not in cache:
            try:
                cache[info.file] = _read_text(info.file).splitlines()
            except OSError:
                cache[info.file] = []
        lines = cache[info.file]
        if lines:
            spans[name] = "\n".join(lines[info.line - 1:info.end])
    return spans


def _cond_flag(cond):
    m = re.match(r"([A-Za-z_]\w*)\s*==", cond.strip())
    return m.group(1) if m else None


def _expected_flags(label):
    """按社区惯例（LiL/多数游戏）：事件 label 名 -> 同名完成 flag。

    me19          -> mainevent19flag
    saeevent5     -> saeeventcheck5
    """
    m = re.search(r"(\d+)$", label)
    if not m:
        return set()
    n = int(m.group(1))
    if label.startswith("me") and label[2:].isdigit():
        return {"mainevent%dflag" % n}
    base = re.sub(r"\d+$", "", label)
    return {base + "check%d" % n, base + "eventcheck%d" % n}


def _hook_targets(body, chain_labels):
    """标签体里「播完跳回链」的钩子：if 块内的 jump 指向链入口标签。"""
    hits = set()
    for m in re.finditer(r"^([ \t]*)if\b[^\n]*:\s*\n((?:[ ]{4,}.*\n|[ ]*\n)*)", body, re.M):
        for j in re.findall(r"jump\s+([A-Za-z_]\w*)", m.group(2)):
            if j in chain_labels:
                hits.add(j)
    return hits


def _scan_true_flags(rpy_files):
    true_flags = set()
    for path in rpy_files:
        try:
            text = _read_text(path)
        except OSError:
            continue
        for name in re.findall(r"\b([A-Za-z_]\w*)\s*=\s*True", text):
            true_flags.add(name)
    return true_flags


def _reachable_set_flags(labels, spans, start, depth=6):
    """从 start 起沿 jump 走 depth 跳，收集这一路标签体里被置 True 的 flag。

    事件经常拆成 me67 -> me67_2 这类多标签段，只看目标标签体会误报。
    """
    seen = set()
    queue = [(start, 0)]
    out = set()
    while queue:
        name, d = queue.pop(0)
        if name in seen or name not in labels:
            continue
        seen.add(name)
        body = spans.get(name, "")
        out.update(re.findall(r"\b([A-Za-z_]\w*)\s*=\s*True", body))
        if d >= depth:
            continue
        for nxt in re.findall(r"jump\s+([A-Za-z_]\w*)", body):
            if nxt not in seen:
                queue.append((nxt, d + 1))
    return out


_SKIP_TABLE_RE = re.compile(
    r"^[ \t]*(LM_NOREDIRECT|LIN_NOREDIRECT|LM_SKIP|LM_SIBLING|LIN_SIBLING)[ \t]*=[ \t]*(?:set\()?[\[\{]",
    re.M)

# screen 里的跳转不走脚本 jump：`Jump("retry")` 这种目标同样会进 label 回调
_SCREEN_JUMP_RE = re.compile(r'Jump\(\s*"([A-Za-z_]\w*)"')


def _skip_names(text):
    """补丁里「场景内分支」跳过名单（LM_NOREDIRECT / LM_SIBLING 的键）。"""
    names = set()
    for m in _SKIP_TABLE_RE.finditer(text):
        data = _parse_literal(_literal_at(text, m.end() - 1))
        if isinstance(data, (list, tuple, set)):
            names.update(str(x) for x in data)
        elif isinstance(data, dict):
            names.update(str(k) for k in data)
    return names


def _has_dialogue(text):
    """标签体里是否有台词行（"..." / id "..." / id '...'）。

    纯导航标签（day_cycle / weekday_* 之类）没有台词，落穿进去被重定向是线性模式
    的既定行为，不该报；有台词的落穿才是「这段内容会被跳过」。
    """
    for line in (text or "").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if re.match(r"^([A-Za-z_]\w*\s+)?[\"']", s):
            return True
    return False


def _fallthrough_targets(labels, order):
    """表项最后一句不是 jump/return/call 时，它落穿进的标签。

    落穿同样触发 label 回调（renpy/ast.py 的 Label.execute 无条件调），
    目标没登记就会被当成"场景结束"往前跳。
    """
    by_file = {}
    for name, info in labels.items():
        by_file.setdefault(info.file, []).append((info.line, name))
    for v in by_file.values():
        v.sort()
    out = []
    for name in order:
        info = labels.get(name)
        if info is None:
            continue
        seq = by_file.get(info.file, [])
        pos = next((i for i, (_, n) in enumerate(seq) if n == name), None)
        if pos is None or pos + 1 >= len(seq):
            continue
        try:
            lines = _read_text(info.file).splitlines()[info.line - 1:info.end]
        except OSError:
            continue
        body = [x for x in lines if x.strip() and not x.strip().startswith("#")]
        if not body:
            continue
        if re.match(r"(jump|return|call|renpy\.jump|renpy\.return)\b", body[-1].strip()):
            continue
        out.append((name, seq[pos + 1][1]))
    return out


def _screen_bodies(rpy_files):
    """screen 名 -> (文件, 起始行, 屏体文本)。screen 是顶层块，按缩进切。"""
    screens = {}
    for path in rpy_files:
        try:
            lines = _read_text(path).splitlines()
        except OSError:
            continue
        cur, start, buf = None, 0, []
        for i, line in enumerate(lines, 1):
            m = re.match(r"^screen\s+([A-Za-z_]\w*)", line)
            if m:
                if cur:
                    screens.setdefault(cur, (path, start, "\n".join(buf)))
                cur, start, buf = m.group(1), i, [line]
                continue
            if cur is not None:
                if line.strip() and not line.startswith((" ", "\t")):
                    screens.setdefault(cur, (path, start, "\n".join(buf)))
                    cur, buf = None, []
                else:
                    buf.append(line)
        if cur:
            screens.setdefault(cur, (path, start, "\n".join(buf)))
    return screens


def _screen_jump_targets(rpy_files, spans, order):
    """只查「剧情场景真会弹出」的 screen 里的 Jump()。

    沙盒地图/教室/画廊那些 screen 也会 Jump 到导航标签，但线性模式下根本不显示，
    全量报会得到几百条噪声 —— 所以先按 `call screen` / `show screen` 从表内场景
    出发做一次闭包（含 use / 嵌套 call screen），只在这些屏里找。
    """
    screens = _screen_bodies(rpy_files)
    seeds = set()
    for name in order:
        for s in re.findall(r"(?:call|show)\s+screen\s+([A-Za-z_]\w*)", spans.get(name, "")):
            seeds.add(s)
    reach, queue = set(), list(seeds)
    while queue:
        s = queue.pop()
        if s in reach or s not in screens:
            continue
        reach.add(s)
        body = screens[s][2]
        for a, b in re.findall(r"(?:call|show)\s+screen\s+([A-Za-z_]\w*)|use\s+([A-Za-z_]\w*)", body):
            t = a or b
            if t and t not in reach:
                queue.append(t)
    out = []
    for s in sorted(reach):
        path, start, body = screens[s]
        for j, line in enumerate(body.splitlines()):
            for tgt in _SCREEN_JUMP_RE.findall(line):
                out.append(("screen %s (%s:%d)" % (s, os.path.basename(path), start + j), tgt))
    return out


def lint_table(args, game_dir, labels, rpy_files, chain_path, chain_text, table):
    order, flag_map, end_labels = table
    chain_labels = set(re.findall(r"^label\s+([A-Za-z_]\w*)", chain_text, re.M))
    spans = _label_spans(labels)
    true_flags = _scan_true_flags(rpy_files)

    errors, warns, infos = [], [], []

    if not order:
        errors.append("顺序表为空或无法解析（支持 LIN_ORDER / LM_STORY，元素可为 'me1' 或 ('me1', '来源')）")

    # 1) 重复条目
    seen = {}
    for i, name in enumerate(order):
        seen.setdefault(name, []).append(i + 1)

    for name, pos in seen.items():
        if len(pos) > 1:
            errors.append("表项 '%s' 重复出现 %d 次（位置 %s）"
                          % (name, len(pos), ", ".join("#%d" % p for p in pos)))

    # 2) 标签是否存在
    # 补丁自己定义的标签 (时间过渡旁白 lm_time_* / lm_day_between_dreams 等) 不在
    # parse_game 的结果里 (它跳过 zzz_linear_mode 之类的补丁文件), 但确实存在,
    # 不算缺标签。
    missing = [n for n in order if n not in labels and n not in chain_labels]
    if missing:
        for name in missing[:10]:
            errors.append("表项 '%s' 在游戏里不存在（拼错 / 事件被删 / 章节没打包）" % name)
        if len(missing) > 10:
            errors.append("...另有 %d 个表项不存在" % (len(missing) - 10))

    # 3) 完成 flag 映射 / 门控规格（两种口径分开查）
    #    字符串值 = 完成 flag 名 → 查全项目是否真被置 True；
    #    元组/列表值 = LM_GATES 门控规格 (totaldays, [(角色, 属性, 阈值)]) → 查形状，
    #    不能拿它去 true_flags 里找（那必然找不着，会报出一堆假幽灵）。
    if flag_map:
        order_set = set(order)
        orphan = [k for k in flag_map if k not in order_set]
        if orphan:
            warns.append("flag/gate 表的 %d 个键不在顺序表: %s"
                         % (len(orphan), ", ".join(orphan[:6])))
        name_flags = {k: v for k, v in flag_map.items() if isinstance(v, str)}
        gates = {k: v for k, v in flag_map.items() if isinstance(v, (tuple, list))}
        ghosts = [(k, v) for k, v in name_flags.items()
                  if v not in true_flags and v not in ("", None)]
        if ghosts:
            for k, v in ghosts[:6]:
                errors.append("幽灵 flag: '%s' -> '%s' 全项目从未置 True"
                              "（若靠 lin_done 记账可忽略，但沙盒→线性预填会漏这一条）" % (k, v))
            if len(ghosts) > 6:
                errors.append("...另有 %d 个幽灵 flag" % (len(ghosts) - 6))
        bad_gate = []
        for k, spec in gates.items():
            day = spec[0] if len(spec) == 2 else None
            aff = spec[1] if len(spec) == 2 else None
            ok = (len(spec) == 2
                  and (day is None or isinstance(day, int))
                  and isinstance(aff, (list, tuple))
                  and all(isinstance(x, (list, tuple)) and len(x) == 3
                          and isinstance(x[2], int) for x in aff))
            if not ok:
                bad_gate.append(k)
        if bad_gate:
            warns.append("门控表形状不对（应为 (totaldays|None, [(角色, 属性, 整数阈值)])）: %s"
                         % ", ".join(bad_gate[:6]))
        if gates:
            infos.append("门控表 %d 条（LM_GATES）: 只补数值不置 flag，未参与幽灵 flag 判定"
                         % len(gates))

    # 4) 每项出口：钩子 / 跳别的标签 / 什么都没有
    no_exit = []
    end_missing = []
    for name in order:
        if name not in labels:
            continue
        body = spans.get(name, "")
        jumps = re.findall(r"^[ \t]*jump\s+([A-Za-z_]\w*)\s*$", body, re.M)
        hit_end = [j for j in jumps if j in end_labels or j in chain_labels]
        if not jumps:
            no_exit.append(name)
            continue
        # 跳到「表外 + 非结束标签」也正常（事件内部续接），只记录没有钩子的情况
        if not hit_end and not flag_map:
            pass
        for j in hit_end:
            if j in end_labels and j not in labels and j not in chain_labels:
                end_missing.append(j)

    if no_exit:
        warns.append("%d 个表项自身没有任何 jump（播完靠 fall-through 落到下一个标签，"
                     "上游改写法就会断）: %s"
                     % (len(no_exit), ", ".join(no_exit[:6])))
    if end_missing:
        errors.append("结束标签在游戏和补丁里都找不到: %s" % ", ".join(sorted(set(end_missing))))

    # 5) 主线编号回退（me8 -> me19 这种倒退，多为错排）
    me_seq = [(i, int(n[2:])) for i, n in enumerate(order)
              if re.fullmatch(r"me\d+", n)]
    back = [(a, b) for (ia, a), (ib, b) in zip(me_seq, me_seq[1:]) if b < a]
    if back:
        warns.append("主线编号回退 %d 处（如 me%d 之后接 me%d），确认是否故意倒叙"
                     % (len(back), back[0][0], back[0][1]))

    # 6) 表项内部跳到「更靠后的表项」→ 中间项可能被跳过
    idx = {n: i for i, n in enumerate(order)}
    skip_hits = []
    for name in order:
        body = spans.get(name, "")
        for j in re.findall(r"^[ \t]*jump\s+([A-Za-z_]\w*)\s*$", body, re.M):
            if j in idx and idx[j] > idx[name] + 1:
                skip_hits.append((name, j))
    if skip_hits:
        warns.append("%d 处表项内部直接跳到更靠后的表项（会跳过中间 %s），确认顺序"
                     % (len(skip_hits), ", ".join("%s->%s" % h for h in skip_hits[:4])))

    # 7) 表外仍带线性钩子的剧情 label
    table_set = set(order)
    hooked_outside = []
    for name, body in spans.items():
        if name in table_set or name not in labels:
            continue
        if "gamemodelinear" in body and re.search(
                r"jump\s+(%s)" % "|".join(re.escape(c) for c in chain_labels or {"lineareventlist"}), body):
            hooked_outside.append(name)
    if hooked_outside:
        infos.append("表外还有 %d 个带线性钩子的 label（线性流程不播，"
                     "多为事件内部续接；若是独立事件就是漏排）: %s"
                     % (len(hooked_outside), ", ".join(sorted(hooked_outside)[:8])))

    # 8) 场景内分支没登记：落穿进来的 label / screen 里 Jump() 的目标
    #    这两类都不走脚本 `jump`，只看 jump 语句会漏；漏了就会被回调当成
    #    "场景结束"，直接跳到下一场（AfterDark 巷战 QTE 就是这么整段消失的）。
    skip_names = _skip_names(chain_text)
    registered = set(order) | skip_names | set(end_labels) | chain_labels
    bad = []
    for name, target in _fallthrough_targets(labels, order):
        if target in registered or target.startswith("_"):
            continue
        # 落进纯导航标签是线性模式的既定走法（World -> day_cycle 这类），
        # 只有落进带台词的分支才算「内容被跳过」。
        if not _has_dialogue(spans.get(target, "")):
            continue
        bad.append("%s 落穿进 %s" % (name, target))
    for src, target in _screen_jump_targets(rpy_files, spans, order):
        if target in registered or target.startswith("_") or target not in labels:
            continue
        bad.append("%s 里 Jump(\"%s\")" % (src, target))
    if bad:
        warns.append("%d 个场景内分支没登记（不在表、也不在跳过名单）：线性模式会把它们"
                     "当成场景结束而跳到下一场，这些分支的对话/QTE 会被整段静默跳过 —— %s"
                     "（确认是场景内续接就登记进 LM_NOREDIRECT）"
                     % (len(bad), "; ".join(sorted(set(bad))[:5])))

    n_flags = len([v for v in flag_map.values() if isinstance(v, str)])
    n_gates = len(flag_map) - n_flags

    # 事件排列清单（交付物）：相对路径按项目根解析 —— 它是给人读的，放游戏根；
    # 写进 game/ 会被 lint 扫、被 distribute 打包（非 ASCII 文件名还会报 note）。
    txt_path = getattr(args, "txt", None)
    if txt_path:
        try:
            path = txt_path
            if not os.path.isabs(path):
                path = os.path.join(os.path.dirname(os.path.normpath(game_dir)), path)
            txt_lines = build_order_txt(
                game_dir, chain_path, order, flag_map, labels, spans,
                _table_hints(chain_text), errors, warns, infos)
            with open(path, "w", encoding="utf-8-sig", newline="") as fh:
                fh.write("\n".join(txt_lines) + "\n")
            if not getattr(args, "json", False):
                print("\n已导出事件排列: %s" % path)
        except OSError as exc:
            print("\n[WARN] 事件排列写出失败: %s" % exc)

    if getattr(args, "json", False):
        print(json.dumps({
            "chain": chain_path, "mode": "table", "entries": len(order),
            "flags": n_flags, "gates": n_gates, "end_labels": sorted(end_labels),
            "errors": errors, "warnings": warns, "info": infos,
        }, ensure_ascii=False, indent=1))
    else:
        print("=" * 62)
        print("表驱动线性补丁体检: %s" % chain_path)
        print("=" * 62)
        print("表项: %d | 完成 flag 映射: %d | 门控: %d | 结束标签: %d"
              % (len(order), n_flags, n_gates, len(end_labels)))
        for tag, items in (("ERROR", errors), ("WARN", warns), ("INFO", infos)):
            for item in items:
                print("[%s] %s" % (tag, item))
        print("-" * 62)
        print("汇总: ERROR %d | WARN %d | INFO %d" % (len(errors), len(warns), len(infos)))
        if errors:
            print("结论: 不能交付；先修 ERROR（表项不存在 / 幽灵 flag / 结束标签缺失）。")
        elif warns:
            print("结论: 结构可用，WARN 里的出口与顺序问题抽测一下再交付。")
        else:
            print("结论: 顺序表自洽（表内无矛盾，仅是必要条件）。")
        print("边界: 静态检查证伪不证实 —— 没查出问题 ≠ 玩家真按这个顺序看到;"
              "顺序与门控要用 trace 实跑对照。")
    return 1 if errors else 0


TRACE_TEMPLATE = r"""
## zzz_linear_trace.rpy — 运行时埋点 (linear_mode.py trace 生成, 删文件即失效)
## 每进一个 label 追加一行 JSON 到 .cache/linear_trace.jsonl:
##   label / abnormal / totaldays / day / gamemode / in_call
## 新开局与载入存档各打一条 {"event": "start"|"load"} 分隔标记,
## --report 默认只看最后一段 (读档起算), --all 才看全程。
## 只写文件不改状态; 写失败自禁用。

init -4 python:
    import os as _lm_os
    import json as _lm_json
    import time as _lm_time

    # 想多记的变量 (好感/章节号) 加名字即可, 不存在记 null
    _LM_TRACE_VARS = ["totaldays", "day", "gamemode"]

    def _lm_trace_open():
        for base, sub in ((getattr(config, "basedir", None), ".cache"),
                          (getattr(config, "savedir", None), "linear_trace")):
            if not base:
                continue
            try:
                d = _lm_os.path.join(base, sub)
                _lm_os.makedirs(d, exist_ok=True)
                return _lm_os.path.join(d, "linear_trace.jsonl")
            except Exception:
                continue
        return None

    _LM_TRACE_FILE = _lm_trace_open()
    _LM_TRACE_DEAD = [False]

    def _lm_trace_write(rec):
        try:
            with open(_LM_TRACE_FILE, "a", encoding="utf-8") as fh:
                fh.write(_lm_json.dumps(rec, ensure_ascii=False) + "\n")
            return True
        except Exception:
            _LM_TRACE_DEAD[0] = True
            return False

    def _lm_trace_mark(kind):
        # 分段标记: 读档后再看报告, 才不会把「读档点之前没播」当成顺序错误
        if _LM_TRACE_FILE and not _LM_TRACE_DEAD[0]:
            _lm_trace_write({"t": round(_lm_time.time(), 3), "event": kind})

    def _lm_trace(label, abnormal):
        if not _LM_TRACE_FILE or _LM_TRACE_DEAD[0]:
            return
        try:
            st = renpy.store
            if getattr(st, "_in_replay", None):
                return
            if getattr(st, "main_menu", False):
                return
            rec = {"t": round(_lm_time.time(), 3), "label": label,
                   "abnormal": bool(abnormal)}
            for name in _LM_TRACE_VARS:
                val = getattr(st, name, None)
                if val is None or isinstance(val, (int, float, str, bool)):
                    rec[name] = val
            try:
                rec["in_call"] = bool(renpy.game.context().stack)
            except Exception:
                pass
            _lm_trace_write(rec)
        except Exception as e:
            # JumpException 必须原样抛回: 吞掉会让 renpy.jump 失效（已知踩过的坑）
            if type(e).__name__ == "JumpException":
                raise
            _LM_TRACE_DEAD[0] = True      # 其它失败一律自禁用, 埋点不能拖崩游戏

    try:
        config.label_callbacks.append(_lm_trace)
    except Exception:
        _lm_prev = config.label_callback
        if _lm_prev is None:
            config.label_callback = _lm_trace
        else:
            def _lm_trace_chain(label, abnormal):
                _lm_prev(label, abnormal)
                _lm_trace(label, abnormal)
            config.label_callback = _lm_trace_chain

    for _hook, _kind in (("start_callbacks", "start"), ("after_load_callbacks", "load")):
        try:
            getattr(config, _hook).append(lambda k=_kind: _lm_trace_mark(k))
        except Exception:
            pass
"""


def trace_log_path(game_dir):
    return os.path.join(os.path.normpath(game_dir), ".cache", "linear_trace.jsonl")


def parse_trace_log(path):
    """读 jsonl，返回 ([(行号, 记录)], 坏行数)。坏行不抛，只计数。"""
    recs, bad = [], 0
    with open(path, encoding="utf-8-sig", errors="replace") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if isinstance(obj, dict) and (isinstance(obj.get("label"), str)
                                          or obj.get("event") in ("start", "load")):
                recs.append((lineno, obj))
            else:
                bad += 1
    return recs, bad


def _trace_intended_order(game_dir):
    """顺序表里的目标顺序；没有表返回 None（没有表就不猜顺序）。"""
    for path, text in find_table_patches(game_dir):
        parsed = parse_linear_table(text)
        if parsed and parsed[0]:
            return parsed[0], os.path.basename(path)
    return None, None


def _trace_segment(recs):
    """按 start/load 标记切最后一段，返回 (起点说明, 段内记录)。"""
    last = None
    for idx, (_ln, r) in enumerate(recs):
        if r.get("event") in ("start", "load"):
            last = (idx, r["event"])
    if last is None:
        return recs, "无分段标记（全程）"
    idx, ev = last
    return recs[idx + 1:], "%s（日志第 %d 行）" % (
        "新开局" if ev == "start" else "载入存档", recs[idx][0])


def trace_report(args, game_dir):
    log = args.log or trace_log_path(game_dir)
    if not os.path.isfile(log):
        print("[ERROR] 没有埋点日志: %s" % log)
        print("        先跑 `trace <游戏>` 装埋点，进游戏走一条主线，再回来 --report。")
        return 2

    recs, bad = parse_trace_log(log)
    labels, _rpy, _dupes = parse_game(game_dir)
    story, _nav = classify(labels, min_says=args.min_says)
    story_names = set(story)  # classify 返回的是 label 名列表
    order, order_src = _trace_intended_order(game_dir)
    if order:
        story_names |= set(order)
    pos = {}
    for i, name in enumerate(order or []):
        pos.setdefault(name, i)

    errors, warns, infos = [], [], []
    if bad:
        infos.append("坏行 %d 条（写入中断或手改过，已跳过）" % bad)

    # 分段：默认只看最后一个 start/load 标记之后的那一截。
    # 读档起步时，读档点之前的场景本来就没播，不切段会把它算成「顺序错」。
    if getattr(args, "all", False):
        seg, seg_desc = recs, "全程（--all）"
    else:
        seg, seg_desc = _trace_segment(recs)
        if seg_desc.startswith("载入存档") and not seg:
            infos.append("最后一个标记是「载入存档」，其后没有新场景（读档后没继续）")
    if not seg and recs:
        errors.append("最后一段里没有有效记录（载入后没走过任何 label？）")
    elif not recs:
        errors.append("日志里没有有效记录（游戏没进到任何 label？埋点没生效？）")

    seq = [(ln, r) for ln, r in seg if r.get("label") in story_names]

    # 1) 重复播放：同一个剧情场景被推进两次（线性下通常意味着 flag 没置位）
    seen = {}
    for ln, r in seq:
        seen.setdefault(r["label"], []).append(ln)
    for name, lns in sorted(seen.items()):
        if len(lns) > 1:
            warns.append("重复播放: %r 出现 %d 次（日志行 %s）"
                         % (name, len(lns), ", ".join(str(x) for x in lns[:6])))

    # 2) 顺序：只在有顺序表时判（没有表就不猜顺序，避免假结论）
    firsts = []
    got = set()
    for ln, r in seq:
        if r["label"] not in got:
            got.add(r["label"])
            firsts.append((ln, r["label"]))
    if order:
        inv = []
        for i in range(len(firsts)):
            for j in range(i + 1, len(firsts)):
                a, b = firsts[i][1], firsts[j][1]
                if pos.get(a) is None or pos.get(b) is None:
                    continue
                if pos[a] > pos[b]:
                    inv.append((firsts[i][0], a, firsts[j][0], b))
        for ln_a, a, ln_b, b in inv[:8]:
            warns.append("顺序颠倒: %r(第 %d 项, 日志 %d) 先于 %r(第 %d 项, 日志 %d) 播出"
                         % (a, pos[a] + 1, ln_a, b, pos[b] + 1, ln_b))
        if len(inv) > 8:
            infos.append("另有 %d 处顺序颠倒未列出" % (len(inv) - 8))
        # 3) 表外剧情：分类认为是剧情、但表里没排
        outside = sorted(n for n in seen if n not in pos)
        if outside:
            warns.append("表外剧情被播: %d 个 —— %s（漏排，或该标签不该算剧情）"
                         % (len(outside), ", ".join(outside[:8])))
        # 4) 未播：表里有、这次没走到（不算错，只是覆盖不全）
        unplayed = [n for n in order if n not in seen]
        if unplayed:
            tail = ("（从载入点起算，读档前的项本来就没播）"
                    if seg_desc.startswith("载入存档") else "（只覆盖了走过的那条线）")
            infos.append("本次未播 %d / %d 项%s: %s"
                         % (len(unplayed), len(order), tail, ", ".join(unplayed[:8])))
    else:
        infos.append("无顺序表（LM_STORY / LIN_ORDER）：跳过顺序与表外判定，"
                     "只做重复与日期检查；要判顺序先 add 或 modify 出兵顺序表")

    # 5) 日期：totaldays 回退是硬伤；day 长期不动是软伤
    totals = [(ln, r["totaldays"]) for ln, r in seq
              if isinstance(r.get("totaldays"), int)]
    for k in range(1, len(totals)):
        prev_ln, prev_v = totals[k - 1]
        ln, v = totals[k]
        if v < prev_v:
            errors.append("totaldays 回退: 日志 %d 行 %d → %d 行 %d"
                          "（线性下会重播日期门控事件）" % (prev_ln, prev_v, ln, v))
    days = [r.get("day") for _ln, r in seq if isinstance(r.get("day"), int)]
    if len(days) >= 6 and len(set(days[-6:])) == 1:
        warns.append("day 连续 6 个场景停在 %d：日期分支可能根本没推进" % days[-1])

    # 6) 入口信号（读档起步本来就带 abnormal=True，只对正常开局报）
    if seg and seg[0][1].get("abnormal") and not seg_desc.startswith("载入存档"):
        warns.append("第一条记录就带 abnormal=True（异常入口，先确认没跑错模式）")

    head = "运行时对照: %s" % log
    if getattr(args, "json", False):
        print(json.dumps({
            "log": log, "records": len(recs), "bad_lines": bad,
            "segment": seg_desc, "segment_records": len(seg),
            "story_records": len(seq), "order_source": order_src,
            "order_len": len(order or []),
            "errors": errors, "warnings": warns, "info": infos,
        }, ensure_ascii=False, indent=1))
    else:
        print("=" * 62)
        print(head)
        print("=" * 62)
        print("记录: %d 条（坏行 %d）| 起点: %s | 剧情记录: %d 条 | 顺序表: %s"
              % (len(recs), bad, seg_desc, len(seq),
                 ("%d 项 (%s)" % (len(order), order_src)) if order else "无"))
        for tag, items in (("ERROR", errors), ("WARN", warns), ("INFO", infos)):
            for item in items:
                print("[%s] %s" % (tag, item))
        print("-" * 62)
        print("汇总: ERROR %d | WARN %d | INFO %d" % (len(errors), len(warns), len(infos)))
        if errors:
            print("结论: 实跑与预期不符，按上面日志行号去源码定位。")
        elif warns:
            print("结论: 能跑通，但有 %d 处顺序/重复/日期偏差。" % len(warns))
        else:
            print("结论: 这次实跑没查出偏差。")
        print("边界: 只覆盖这一条路线；没走到的分支还得再跑一遍。")
    return 1 if (errors or warns) else 0


def cmd_trace(args):
    game_dir = resolve_game_dir(args.game_dir)
    if not os.path.isdir(game_dir):
        print("[ERROR] 游戏目录不存在: %s" % game_dir)
        return 2
    out_path = os.path.join(game_dir, "zzz_linear_trace.rpy")

    if args.report:
        return trace_report(args, game_dir)

    if args.remove:
        if os.path.isfile(out_path):
            os.remove(out_path)
            print("[OK] 已删除埋点: %s" % out_path)
            print("     日志保留在 %s（不要就直接删）" % trace_log_path(game_dir))
        else:
            print("[-] 没有埋点文件: %s" % out_path)
        return 0

    if os.path.isfile(out_path) and not args.force:
        print("[ERROR] 埋点已存在: %s（要重装加 --force）" % out_path)
        return 2
    if os.path.isfile(out_path):
        backup.create_bak(out_path)
        print("[i] 旧埋点已备份为 .bak")
    backup.atomic_write_text(out_path, TRACE_TEMPLATE, encoding="utf-8", newline="\n")

    log = trace_log_path(game_dir)
    try:
        os.makedirs(os.path.dirname(log), exist_ok=True)
    except OSError as e:
        print("[!] 建不了 %s（%s）；游戏会回退写到 saves 目录" % (os.path.dirname(log), e))
    if os.path.isfile(log):
        os.remove(log)
        print("[i] 已清空旧日志: %s" % log)
    print("[OK] 埋点已装: %s" % out_path)
    print("    步骤: 1) 启动游戏, 走一条主线到结局   2) 退出游戏")
    print("          3) python linear_mode.py trace \"%s\" --report" % game_dir)
    print("    日志: %s（jsonl, 一行一个 label）" % log)
    print("    收工: python linear_mode.py trace \"%s\" --remove" % game_dir)
    return 0


def cmd_lint(args):
    game_dir = resolve_game_dir(args.game_dir)
    labels, rpy_files, _dupes = parse_game(game_dir)
    if not rpy_files:
        print("[ERROR] 未找到 .rpy 源码；只有 .rpyc 时先跑 scripts/unrpyc.py")
        return 2

    if args.chain:
        chain_path = os.path.normpath(args.chain)
        if not os.path.isfile(chain_path):
            print("[ERROR] 指定链文件不存在: %s" % chain_path)
            return 2
        chain_text = _read_text(chain_path)
    else:
        # 阈值放宽松：这里是要「找出待体检的链」，不是给 analyze 下结论
        cands = find_chain_files(game_dir, labels, min_blocks=2, min_density=0.8)
        tables = find_table_patches(game_dir)
        if not cands and not tables:
            print("[-] 未发现链式线性补丁（没有成形的 `if <flag> == False` 调用链，也没有 LIN_ORDER/LM_STORY 顺序表）。")
            print("    纯沙盒游戏请用 add；已有 get_event_list 事件表请用 modify。")
            return 0
        # 表驱动优先：它就是当前生效的调度，链文件多半是退役的旧写法
        if tables:
            chain_path, chain_text = tables[0][0], tables[0][1]
        else:
            chain_path, chain_text, _ = max(cands, key=lambda c: c[2])

    table = parse_linear_table(chain_text)
    if getattr(args, "table", False) or table:
        if not table:
            print("[ERROR] 指定文件里没有顺序表（支持 LIN_ORDER / LM_STORY / LM_SEQ / EVENT_ORDER）")
            return 2
        return lint_table(args, game_dir, labels, rpy_files, chain_path, chain_text, table)

    if getattr(args, "txt", None):
        print("[WARN] --txt 只支持表驱动补丁（LIN_ORDER / LM_STORY）；链式补丁没有固定顺序表")

    blocks = []
    for m in _CHAIN_BLOCK_RE.finditer(chain_text):
        body = m.group(3)
        deltas = [int(x) for x in re.findall(r"totaldays\s*\+=\s*(\d+)", body)]
        blocks.append({
            "line": chain_text.count("\n", 0, m.start()) + 1,
            "cond": m.group(2).strip(),
            "target": m.group(4),
            "delta": sum(deltas) if deltas else 0,
            "hides": re.findall(r"hide\s+(\w+)\s+onlayer", body),
            "shows": re.findall(r"show\s+(\w+)\s+onlayer", body),
        })

    chain_labels = set(re.findall(r"^label\s+([A-Za-z_]\w*)", chain_text, re.M))
    spans = _label_spans(labels)
    true_flags = _scan_true_flags(rpy_files)

    errors, warns, infos = [], [], []

    # 1) 目标标签 / 幽灵 flag / 目标可达段是否置位
    reach_cache = {}
    for b in blocks:
        flag = _cond_flag(b["cond"])
        target = b["target"]
        if target not in labels and target not in chain_labels:
            errors.append("L%d 跳向不存在的标签 '%s'" % (b["line"], target))
            continue
        if not flag:
            continue
        if flag not in true_flags:
            errors.append("L%d 门控 flag '%s' 全项目从未置 True（块会反复触发）"
                          % (b["line"], flag))
            continue
        if target not in reach_cache:
            reach_cache[target] = _reachable_set_flags(labels, spans, target)
        if flag not in reach_cache[target]:
            warns.append("L%d 目标 '%s' 起 6 跳内没置 %s（依赖更远的脚本，回链会重播）"
                         % (b["line"], target, flag))

    # 2) 编号错位（启发式）
    for b in blocks:
        flag = _cond_flag(b["cond"])
        expected = _expected_flags(b["target"])
        if flag and expected and flag not in expected:
            warns.append("L%d 疑似编号错位: 判断 %s，却跳 %s（按惯例应为 %s）"
                         % (b["line"], flag, b["target"],
                            "/".join(sorted(expected))))

    # 3) 重复块
    seen = {}
    for b in blocks:
        seen.setdefault(b["cond"], []).append(b["line"])
    for cond, lines in seen.items():
        if len(lines) > 1:
            warns.append("重复块: '%s' 出现 %d 次 @ %s"
                         % (cond, len(lines), ", ".join("L%d" % x for x in lines)))

    # 4) 日期算术 / hide 与上一块显示不一致
    cur = None
    for b in blocks:
        if b["shows"]:
            show = b["shows"][-1].lower()
            if show in _WEEKDAYS:
                if cur and b["delta"]:
                    exp = _WEEKDAYS[(_WEEKDAYS.index(cur) + b["delta"]) % 7]
                    if exp != show:
                        warns.append("L%d 日期算术: %s +%d 天却显示 %s（应为 %s）"
                                     % (b["line"], cur, b["delta"], show, exp))
                if cur and b["hides"] and b["hides"][0].lower() != cur:
                    warns.append("L%d hide '%s' 与上一块显示 '%s' 不一致（残留日期贴图）"
                                 % (b["line"], b["hides"][0], cur))
                cur = show

    # 5) 钩子覆盖
    no_hook = []
    for b in blocks:
        if b["target"] in labels and not _hook_targets(spans.get(b["target"], ""), chain_labels):
            no_hook.append(b["target"])
    uniq_targets = {b["target"] for b in blocks}
    if uniq_targets:
        infos.append("入口 %d 个，其中 %d 个自身没有返回链的钩子（播完靠事件内部 jump 继续）"
                     % (len(uniq_targets), len(set(no_hook))))

    # 6) 链外覆盖
    chain_flags = {_cond_flag(b["cond"]) for b in blocks}
    outside = sorted(f for f in true_flags
                     if f not in chain_flags
                     and re.search(r"(event|mainevent).*(check|flag)", f))
    if outside:
        infos.append("链外仍置 True 的剧情 flag: %d 个（线性流程不会播放，确认是否有意跳过）"
                     % len(outside))

    # 7) day/week 变量是否被链推进
    if re.search(r"\bday\s*(\+=|=)", chain_text) is None and \
            re.search(r"if\s+day\s*==", "".join(
                _read_text(p) for p in rpy_files if os.path.basename(p) != os.path.basename(chain_path))):
        infos.append("链只推进 totaldays，不推进 day/week，但项目里有按 day 分支的台词"
                     "（线性下会固定走同一分支）")

    if getattr(args, "json", False):
        print(json.dumps({
            "chain": chain_path, "blocks": len(blocks),
            "errors": errors, "warnings": warns, "info": infos,
        }, ensure_ascii=False, indent=1))
    else:
        print("=" * 62)
        print("链式线性补丁体检: %s" % chain_path)
        print("=" * 62)
        print("块: %d | 独立 flag: %d | 入口: %d"
              % (len(blocks), len(chain_flags), len(uniq_targets)))
        for tag, items in (("ERROR", errors), ("WARN", warns), ("INFO", infos)):
            for item in items:
                print("[%s] %s" % (tag, item))
        print("-" * 62)
        print("汇总: ERROR %d | WARN %d | INFO %d" % (len(errors), len(warns), len(infos)))
        if errors:
            print("结论: 这条链不能直接交付；先修 ERROR，再抽测 WARN 里的日期/编号。")
        elif warns:
            print("结论: 无阻断问题，但存在日期/编号类观感缺陷。")
        else:
            print("结论: 链结构自洽（链内无矛盾，仅是必要条件）。")
        print("边界: 静态检查证伪不证实 —— 没查出问题 ≠ 玩家真按这个顺序看到;"
              "顺序与门控要用 trace 实跑对照。")
    return 1 if errors else 0


# ---------------------------------------------------------------------------

def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Ren'Py 线性模式分析/添加/修改工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="示例:\n"
               "  python linear_mode.py analyze MyGame-1.0-pc\n"
               "  python linear_mode.py add MyGame-1.0-pc --min-says 3\n"
               "  python linear_mode.py modify MyGame-pc --csv events.csv\n"
               "  python linear_mode.py lint MyGame-1.0-pc --chain game/linearstuff.rpy\n"
               "  python linear_mode.py trace MyGame-1.0-pc        # 装埋点，玩一遍再 --report\n",
    )
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("analyze", help="分析线性机制与场景结构")
    p.add_argument("game_dir")
    p.add_argument("--min-says", type=int, default=4, help="场景判定对话行数阈值 (默认 4)")
    p.set_defaults(func=cmd_analyze)

    p = sub.add_parser("add", help="为纯沙盒游戏生成线性模式补丁")
    p.add_argument("game_dir")
    p.add_argument("--out", default="zzz_linear_mode.rpy", help="输出文件名 (game/ 下)")
    p.add_argument("--min-says", type=int, default=4, help="场景判定对话行数阈值 (默认 4)")
    p.add_argument("--include", action="append", help="强制纳入的标签 (可多次)")
    p.add_argument("--exclude", action="append", help="强制排除的标签 (可多次)")
    p.add_argument("--list", help="用文本文件指定场景顺序 (每行一个 label, # 后为注释)")
    p.add_argument("--router", help="从该 label 提取 if/jump 剧情路由链, 启用 FF >> 快进 (例: schoolmorning)")
    p.add_argument("--force", action="store_true", help="覆盖已有补丁/无视已检测到线性机制")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("modify", help="校验/扩充已有线性事件表")
    p.add_argument("game_dir")
    p.add_argument("--csv", help="导出线性顺序 CSV 路径")
    p.add_argument("--append-new", action="store_true", help="把未入表的 event_* 标签追加到表尾")
    p.add_argument("--yes", action="store_true", help="跳过追加确认")
    p.set_defaults(func=cmd_modify)

    p = sub.add_parser("lint", help="体检线性补丁（链式 / 顺序表两种写法）")
    p.add_argument("game_dir")
    p.add_argument("--chain", help="补丁文件路径（默认自动找 if 链或 LIN_ORDER/LM_STORY 顺序表）")
    p.add_argument("--table", action="store_true",
                   help="强制按顺序表体检（LIN_ORDER / LM_STORY）")
    p.add_argument("--txt", metavar="PATH",
                   help="同时导出事件排列清单 txt（表驱动专用；相对路径按项目根解析，"
                        "建议写 线性模式事件排列.txt）")
    p.add_argument("--json", action="store_true", help="输出 JSON")
    p.set_defaults(func=cmd_lint)

    p = sub.add_parser("trace", help="运行时埋点：实跑对照顺序表（静态 lint 只能证伪）")
    p.add_argument("game_dir")
    p.add_argument("--report", action="store_true", help="读 .cache/linear_trace.jsonl 出对照报告")
    p.add_argument("--remove", action="store_true", help="卸载埋点（删 zzz_linear_trace.rpy）")
    p.add_argument("--log", help="日志路径（默认 <游戏>/.cache/linear_trace.jsonl）")
    p.add_argument("--all", action="store_true",
                   help="--report 时看全程（默认只看最后一个开局/读档标记之后）")
    p.add_argument("--min-says", type=int, default=4, help="场景判定对话行数阈值 (默认 4)")
    p.add_argument("--force", action="store_true", help="覆盖已有埋点（先 .bak）")
    p.add_argument("--json", action="store_true", help="--report 时输出 JSON")
    p.set_defaults(func=cmd_trace)

    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 0
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
