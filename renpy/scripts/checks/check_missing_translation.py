#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
漏翻检查（只读）：UI 文本 / 函数调用 / 翻译标志 / 翻译误用 / 数据长文。

2026-12-28 收敛为单入口（原 ui / button / misuse / func 四个检查器合一）：
  BUG  — 确定不会翻译或翻错
    - screen 中拼接/插值文本缺 _()（纯字面量由 Ren'Py 自动捕获，归 INFO）
    - text f-string 文本
    - Character("[var]") 缺 !t 翻译标志
    - define/default 中误用 _()（init 阶段返回原值）
    - _()/__() 内 [变量] 插值缺 !t
  WARN — 需要 _() 包裹
    - show text 未包裹
    - renpy.input() / renpy.notify() 提示文本
    - heading/settings_item/tab_button 等自定义屏幕调用文本
  INFO — 字符串翻译系统自动处理 / 仅交叉引用
    - screen 纯字面量（Ren'Py scanstrings.py 自动捕获，无需 _()）
    - Character("Name") 名字框
    - menu 选择项
    - init python 数据字面长文（dict/list 英文正文，只能在渲染处 _()）

翻译知识（Ren'Py 官方文档）:
  - _()  : 标记字符串可翻译，翻译在【显示时】才生效，init 阶段返回原字符串
  - __() : 立即返回翻译后的字符串（适用于 init 阶段需要翻译值的场景）
  - ___(): 立即翻译并执行插值
  - Character("Hina")      : 直接字符串，字符串翻译系统自动匹配，无需 _()
  - Character("[var]")      : 变量引用不会触发翻译，需改为 [var!t]
  - Character(_("[var]"))   : _() 在 init 时返回原字符串，包裹无效
  - define x = _("Ryou")   : init 时 _() 返回 "Ryou"，翻译不生效
  - _("好感度 [points]")   : [points] 插值替换后不翻译，需改为 [points!t]

检测排除模式:
  - 已用 _()/__()/___() 包裹的字符串不再报"缺少 _()"
  - 支持下划线与括号间有空格的写法: _ ("text")

用法:
  python check_missing_translation.py <游戏目录>
  python check_missing_translation.py <游戏目录> -l schinese -o report.txt
"""

import argparse
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# 共享常量/函数统一定义在 common.py（SCREEN_CALL_KW 按游戏补充时只改那一处）
# 本目录显式入 sys.path：safe_path 解释器（-P / PYTHONSAFEPATH）不自动加脚本目录。
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

from common import (
    TRANS_FUNC_PAT,
    RENPY_FUNC_KW,
    SCREEN_CALL_KW,
    SKIP_PREFIX,
    SKIP_SUFFIX,
    SKIP_WORDS,
    TEXT_KW,
    decode_quoted_literal,
    load_trans,
    print_items,
    red,
    scan_files,
    should_skip,
    yellow,
)
# 契约层在 shared/（跨组共享，故按相对路径加入 sys.path）
_SHARED_CONTRACT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "../shared")
if _SHARED_CONTRACT_DIR not in sys.path:
    sys.path.insert(0, _SHARED_CONTRACT_DIR)

from lang_names import DEFAULT_LANG  # noqa: E402
from base_checker import PROJECT, BaseChecker  # noqa: E402


class MissingTranslationChecker(BaseChecker):
    """漏翻检查（源码层，不依赖 tl 目录）。

    判据在 .rpy 源码：按钮/UI 文本有没有进 translate strings、函数调用有没有
    _()、翻译标志与误用。tl 只用来交叉引用「已翻/未翻」，缺 tl 时同样能报。
    """

    name = "missing"
    summary = "漏翻与翻译标志检查：UI/函数/纯字面/误用/数据长文（只读）"
    takes = PROJECT
    requires_tl = False


#: 门面发现用的实例（契约见 shared/base_checker.py）
CHECKER = MissingTranslationChecker()


# ── text_属性名（不检测）──
TEXT_PROP_RE = re.compile(
    r"\btext_(font|size|color|align|xalign|yalign|outlines|"
    r"idle_color|hover_color|selected_color|insensitive_color|"
    r"idle|hover|selected|insensitive|bold|italic|underline|strikethrough|"
    r"kerning|line_spacing|line_leading|justify|"
    r"hover_bold|selected_bold|hover_italic|selected_italic)\b"
)


# ── 检测函数 ──────────────────────────────────────────────────────────


def is_pure_literal(text: str) -> bool:
    """判断字符串是否为纯字面量（无拼接、无插值、非 f-string）。

    纯字面量如 text "Cancel" 会被 renpy/translation/scanstrings.py 自动捕获，
    不需要 _() 包裹。拼接/插值文本则必须手动 _()。
    """
    if text.startswith("f\"") or text.startswith("f'"):
        return False

    unescaped = text.replace('\\"', 'XX').replace("\\'", 'XX')
    for delim in ['+"', "+'", '+"', "+'"]:
        if delim in unescaped:
            return False

    if "[" in text:
        return False

    return True


def check_ui(lines, rel):
    """扫描 screen 中的文本显示语句。

    返回 (bug, info)：
      bug  — 拼接/插值文本缺 _()，确定不会被翻译系统捕获
      info — 纯字面量，Ren'Py 自动处理，仅交叉引用翻译状态
    """
    results_bug = []
    results_info = []
    in_say = False
    kw_pat = "|".join(TEXT_KW)
    pat = re.compile(
        r"\b(" + kw_pat + r")\s+(?!" + TRANS_FUNC_PAT + r")(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')"
    )
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        if s.startswith("screen say("):
            in_say = True
        elif in_say and re.match(r"^screen\s", s):
            in_say = False
        if in_say or s.startswith("style ") or (
            TEXT_PROP_RE.search(s) and re.match(r"\s*text_", s)
        ):
            continue
        for m in pat.finditer(s):
            raw = m.group(2)
            text = decode_quoted_literal(raw)
            if not should_skip(text):
                entry = {"line": no, "text": text, "file": rel}
                if is_pure_literal(raw):
                    results_info.append(entry)
                else:
                    results_bug.append(entry)
    return results_bug, results_info


def check_showtext(lines, rel):
    """检测 show text "..." 未用 _() 包裹。"""
    results = []
    pat = re.compile(
        r"show\s+text\s+(?!" + TRANS_FUNC_PAT + r')("((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\')'
    )
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        m = pat.search(s)
        if m:
            text = decode_quoted_literal(m.group(1))
            if not should_skip(text):
                results.append({"line": no, "text": text, "file": rel})
    return results


def check_char(lines, rel):
    """检测 Character("名字") 中缺少翻译的名字
    注意: Character("Hina") 不需要 _() 包裹，字符串翻译系统自动匹配。
    此检测仅用于交叉引用翻译状态。"""
    results = []
    for no, line in enumerate(lines, 1):
        for m in re.finditer(r'Character\(\s*("(?:[^"\\]|\\.)*")', line):
            n = decode_quoted_literal(m.group(1))
            if not n.startswith("["):
                results.append({"line": no, "text": n, "file": rel})
        for m in re.finditer(r'Character\(\s*.*?name\s*=\s*("(?:[^"\\]|\\.)*")', line):
            n = decode_quoted_literal(m.group(1))
            if not n.startswith("["):
                results.append({"line": no, "text": n, "file": rel})
        for m in re.finditer(r"Character\(\s*('(?:[^'\\]|\\.)*')", line):
            n = decode_quoted_literal(m.group(1))
            if not n.startswith("["):
                results.append({"line": no, "text": n, "file": rel})
    return results


def check_char_var_no_t(lines, rel):
    """检测 Character("[variable]") 中变量引用缺少 !t 翻译标志。"""
    results = []
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        for m in re.finditer(r"Character\((?:_{1,3}\s*\()?\"\[([^\]!]+)\]\"", line):
            var_name = m.group(1)
            if f"[{var_name}!t]" not in line:
                results.append(
                    {
                        "line": no,
                        "text": f"[{var_name}]",
                        "file": rel,
                        "note": "缺 !t — 改为 [{0}!t]".format(var_name),
                    }
                )
        for m in re.finditer(r"Character\((?:_{1,3}\s*\()?\'\[([^\]!]+)\]\'", line):
            var_name = m.group(1)
            if f"[{var_name}!t]" not in line:
                results.append(
                    {
                        "line": no,
                        "text": f"[{var_name}]",
                        "file": rel,
                        "note": "缺 !t — 改为 [{0}!t]".format(var_name),
                    }
                )
    return results


def check_interpolation_no_t(lines, rel):
    """检测 UI 文本中 [变量] 插值缺少 !t 翻译标志。"""
    results = []
    trans_func_str = re.compile(r'_{1,3}\s*\(\s*("((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\')\s*\)')
    interp_no_t = re.compile(r"\[([^\]!]+)\]")
    numeric_var = re.compile(r"^\d+$")

    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        for tm in trans_func_str.finditer(s):
            content = decode_quoted_literal(tm.group(1))
            if not content:
                continue
            for im in interp_no_t.finditer(content):
                var_name = im.group(1).strip()
                if numeric_var.match(var_name):
                    continue
                if "." in var_name:
                    continue
                if f"[{var_name}!t]" in content or f"[{var_name}!ti]" in content:
                    continue
                results.append(
                    {
                        "line": no,
                        "text": f"[{var_name}]",
                        "file": rel,
                        "note": f"在翻译字符串 _() 内 [{{var_name}}] 缺 !t — 若值需翻译改为 [{{var_name}}!t]".format(
                            var_name=var_name
                        ),
                        "context": content,
                    }
                )
    return results


def check_define_default_misuse(lines, rel):
    """检测 define/default 中错误使用 _() 的情况。"""
    results = []
    pat = re.compile(r'^(?:define|default)\s+\w+\s*=\s*_\(("((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\')\)')
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        m = pat.match(s)
        if m:
            text = decode_quoted_literal(m.group(1))
            results.append(
                {
                    "line": no,
                    "text": text,
                    "file": rel,
                    "note": "_() 在 init 时返回原值，改用 __() 或 [var!t]",
                }
            )
    return results


def check_renpy_func(lines, rel):
    """检测 renpy.input("提示") / renpy.notify("文本") 中未用 _() 包裹的字符串。"""
    results = []
    kw_pat = "|".join(re.escape(k) for k in RENPY_FUNC_KW)
    pat = re.compile(
        r"\b(" + kw_pat + r")\s*\(\s*(?!" + TRANS_FUNC_PAT + r")(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')"
    )
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        for m in pat.finditer(s):
            raw = m.group(2)
            text = decode_quoted_literal(raw)
            if not should_skip(text):
                results.append(
                    {"line": no, "text": text, "file": rel, "func": m.group(1)}
                )
    return results


def check_screen_calls(lines, rel):
    """检测 use heading("...") / use settings_item("...") 等自定义屏幕调用中的文本。"""
    results = []
    kw_pat = "|".join(re.escape(k) for k in SCREEN_CALL_KW)
    pat = re.compile(
        r"(?:use\s+)?\b("
        + kw_pat
        + r")\s*\(\s*(?!"
        + TRANS_FUNC_PAT
        + r")(\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')"
    )
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        for m in pat.finditer(s):
            raw = m.group(2)
            text = decode_quoted_literal(raw)
            if not should_skip(text):
                results.append(
                    {"line": no, "text": text, "file": rel, "screen": m.group(1)}
                )
    return results


def check_menu_choices(lines, rel):
    """检测 menu 选项中的纯文本选项（仅交叉引用翻译状态）。"""
    results = []
    in_menu = False
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        if re.match(r"menu\s*(\([^)]*\))?\s*:", s):
            in_menu = True
            continue
        if in_menu:
            if line and not line[0].isspace() and s:
                in_menu = False
                continue
            m = re.match(
                r"(?!"
                + TRANS_FUNC_PAT
                + r')("((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\')\s*(if\s+.+?)?\s*:',
                s,
            )
            if m:
                text = decode_quoted_literal(m.group(1))
                if not should_skip(text):
                    results.append({"line": no, "text": text, "file": rel})
    return results


def check_fstring_text(lines, rel):
    """检测 text f"..." 模式 — f-string 中混合了可翻译文本。"""
    results = []
    pat = re.compile(r'\btext\s+f("((?:[^"\\]|\\.)*)"|\'((?:[^\'\\]|\\.)*)\')')
    for no, line in enumerate(lines, 1):
        s = line.strip()
        if s.startswith("#"):
            continue
        if s.startswith("style "):
            continue
        for m in pat.finditer(s):
            raw = m.group(1)
            results.append(
                {"line": no, "text": "f" + raw, "file": rel, "note": "f-string"}
            )
    return results


# ── init python 数据字面长文 ────────────────────────────────────────────────
# 2026-12-06 AfterDark 实测盲区：`bio_data = {"Autumn": {"Description": "Your
# adopted sister with a tomboyish personality..."}}` 由 screen 循环渲染，玩家
# 点角色资料就看到 112 行英文；它既不在 say 里，也没有 text 语句，ui/untranslated
# /tlcoverage 三项全绿。这类文本**只能**在渲染处 `_()`，init 里的 `_()` 在语言
# 设定前求值，等于不翻。
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_ASSET_TAIL = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".ogg", ".mp3", ".wav",
               ".ttf", ".otf", ".mp4", ".webm", ".rpy", ".json")
_KEYVAL_RE = re.compile(
    r'^\s*(?:"([^"]{1,40})"|\'([^\']{1,40})\')\s*:\s*'
    r'(?:"([^"]{20,})"|\'([^\']{20,})\')\s*[,}]?\s*[,}]?\s*$'
)
_BARE_STR_RE = re.compile(r'^\s*(?:"([^"]{20,})"|\'([^\']{20,})\')\s*[,}]?\s*$')


def _is_prose(value, min_words=3):
    """英文正文判据：够长、有空格、不是路径/资源名。"""
    v = value.strip()
    if not v or _CJK_RE.search(v):
        return False
    low = v.lower()
    if any(low.endswith(t) for t in _ASSET_TAIL):
        return False
    if "\\" in v or "/" in v:
        return False
    return " " in v and len(re.findall(r"[A-Za-z]{2,}", v)) >= min_words


def check_python_literals(lines, rel):
    """扫 `init python:` 块里的数据长文（dict 值 / 列表字符串）。

    只报不改：这些串是否玩家可见取决于有没有被 screen 渲染，工具判不了，
    所以归 INFO，不进「未翻译」计数、不影响退出码。
    """
    results = []
    block_indent = None
    for no, line in enumerate(lines, 1):
        s = line.strip()
        indent = len(line) - len(line.lstrip())
        if re.match(r"^init\s+(-?\d+\s+)?python\b", s) or s == "init python:":
            block_indent = indent
            continue
        if block_indent is not None:
            if s and indent <= block_indent:
                block_indent = None
            else:
                if s.startswith("#"):
                    continue
                m = _KEYVAL_RE.match(line)
                if m:
                    key = m.group(1) or m.group(2)
                    val = m.group(3) or m.group(4)
                    if _is_prose(val):
                        results.append({"line": no, "file": rel,
                                        "text": f"{key}: {val[:48]}…"})
                    continue
                m = _BARE_STR_RE.match(line)
                if m:
                    val = m.group(1) or m.group(2)
                    if _is_prose(val, min_words=5):
                        results.append({"line": no, "file": rel,
                                        "text": val[:48] + "…"})
    return results


# ── 输出 ──────────────────────────────────────────────────────────────


def main():
    ap = argparse.ArgumentParser(description="检测 Ren'Py 漏翻与翻译标志问题（UI/函数/误用/数据长文）")
    ap.add_argument("project", help="游戏目录（含 game/）")
    ap.add_argument("-l", "--language", default=DEFAULT_LANG)
    ap.add_argument("-o", "--output", help="输出报告文件")
    args = ap.parse_args()

    project = os.path.abspath(args.project)
    if not os.path.isdir(project):
        print(f"目录不存在: {project}")
        sys.exit(1)

    game = os.path.join(project, "game")
    tl_path = (
        os.path.join(game, "tl") if os.path.isdir(game) else os.path.join(project, "tl")
    )

    trans = load_trans(tl_path, args.language)
    print(f"翻译条目: {len(trans)}")

    rpy_files = scan_files(project)
    print(f"扫描文件: {len(rpy_files)} 个\n")

    # ── BUG 级别：必须修复 ──
    ui_bug = []          # screen 拼接/插值文本缺 _()
    fstr_results = []    # text f-string
    var_not_results = []  # Character("[var]") 缺 !t
    misuse_results = []  # define/default 中 _() 无效
    interp_no_t_results = []  # _() 内 [变量] 缺 !t

    # ── WARN 级别：需要 _() 包裹 ──
    st_results = []
    func_results = []
    screen_results = []

    # ── INFO 级别：仅参考，自动翻译 ──
    ui_info = []         # screen 纯字面量
    char_results = []
    menu_results = []
    py_results = []      # init python 数据长文

    for fpath in rpy_files:
        try:
            with open(fpath, "r", encoding="utf-8") as f:
                lines = f.read().splitlines(keepends=False)
        except Exception as e:
            print(f"  跳过 {fpath}: {e}", file=sys.stderr)
            continue
        rel = os.path.relpath(fpath, os.path.dirname(game))

        # BUG 级别
        bug, info = check_ui(lines, rel)
        ui_bug.extend(bug)
        ui_info.extend(info)
        fstr_results.extend(check_fstring_text(lines, rel))
        var_not_results.extend(check_char_var_no_t(lines, rel))
        misuse_results.extend(check_define_default_misuse(lines, rel))
        interp_no_t_results.extend(check_interpolation_no_t(lines, rel))

        # WARN 级别
        st_results.extend(check_showtext(lines, rel))
        func_results.extend(check_renpy_func(lines, rel))
        screen_results.extend(check_screen_calls(lines, rel))

        # INFO 级别
        char_results.extend(check_char(lines, rel))
        menu_results.extend(check_menu_choices(lines, rel))
        py_results.extend(check_python_literals(lines, rel))

    # ── 输出：按严重程度排序 ──
    print("\n" + "=" * 60)
    print(red("  [ BUG ] 必须修复 — 翻译不会生效"))
    print("=" * 60)
    print_items(ui_bug, trans, "拼接/插值文本 (textbutton/text/label)", severity="bug")
    print_items(fstr_results, trans, "text f-string (混合插值与文本)", severity="bug")
    print_items(
        var_not_results, trans, "Character('[var]') 缺 !t 翻译标志", severity="bug"
    )
    print_items(
        misuse_results,
        trans,
        "define/default 中 _() 无效（init时不翻译）",
        severity="bug",
    )
    print_items(
        interp_no_t_results,
        trans,
        "_() 内 [变量] 缺 !t（插值替换后不翻译）",
        severity="bug",
    )

    print("\n" + "=" * 60)
    print(yellow("  [ WARN ] 需要加 _() 包裹"))
    print("=" * 60)
    print_items(st_results, trans, "show text", severity="warn")
    print_items(func_results, trans, "renpy.input/notify 提示文本", severity="warn")
    print_items(
        screen_results,
        trans,
        "自定义屏幕调用文本 (heading/settings_item 等)",
        severity="warn",
    )

    print("\n" + "=" * 60)
    print("  [ INFO ] 仅参考 — 字符串翻译系统自动处理")
    print("=" * 60)
    print_items(ui_info, trans, "纯字面文本 (自动处理)", severity="info")
    print_items(
        char_results,
        trans,
        "Character 名字框（无需 _()，字符串翻译自动匹配）",
        severity="info",
    )
    print_items(
        menu_results, trans, "menu 选择项（Ren'Py 自动提取翻译）", severity="info"
    )

    if py_results:
        print("\n" + "=" * 60)
        print(yellow("  [ INFO ] init python 数据长文 — 只能在渲染处 _()"))
        print("=" * 60)
        print_items(py_results, {}, "Python 数据长文 (资料/说明文本)", severity="info")

    counted = (
        ui_bug
        + fstr_results
        + var_not_results
        + misuse_results
        + interp_no_t_results
        + st_results
        + func_results
        + screen_results
        + ui_info
        + char_results
        + menu_results
    )
    total_bug = (
        len(ui_bug)
        + len(fstr_results)
        + len(var_not_results)
        + len(misuse_results)
        + len(interp_no_t_results)
    )
    total_warn = len(st_results) + len(func_results) + len(screen_results)
    total_info = len(ui_info) + len(char_results) + len(menu_results)
    total = total_bug + total_warn + total_info
    total_uncov = sum(1 for i in counted if i["text"] not in trans)

    print(f"\n{'=' * 60}")
    print(
        f"总计: {total} 条  |  {red(f'BUG {total_bug}')}  |  "
        f"{yellow(f'WARN {total_warn}')}  |  INFO {total_info}"
    )
    print(f"未翻 {total_uncov} 条")
    if py_results:
        print(
            f"另有 Python 数据长文 {len(py_results)} 条（不计入上表与退出码："
            "是否玩家可见取决于渲染处，需人工确认；补法是在 screen 里 _()，"
            "init 里的 _() 在语言设定前求值、等于不翻）"
        )

    if args.output:
        sections = [
            ("BUG", [
                (ui_bug, "拼接/插值文本 (textbutton/text/label)"),
                (fstr_results, "text f-string"),
                (var_not_results, "Character('[var]') 缺 !t"),
                (misuse_results, "define/default 中 _() 无效"),
                (interp_no_t_results, "_() 内 [变量] 缺 !t"),
            ]),
            ("WARN", [
                (st_results, "show text"),
                (func_results, "renpy.input/notify"),
                (screen_results, "自定义屏幕调用"),
            ]),
            ("INFO", [
                (ui_info, "纯字面文本 (自动处理)"),
                (char_results, "Character 名字框"),
                (menu_results, "menu 选择项"),
                (py_results, "Python 数据长文"),
            ]),
        ]
        with open(args.output, "w", encoding="utf-8") as fo:
            fo.write("Ren'Py 翻译检测报告\n")
            fo.write(f"游戏: {project}\n语言: {args.language}\n\n")
            for sev, items_list in sections:
                fo.write(f"\n{'=' * 40}\n")
                fo.write(f"[ {sev} ]\n")
                fo.write(f"{'=' * 40}\n")
                for items, title in items_list:
                    fo.write(f"\n--- {title} ---\n")
                    for i in items:
                        status = "已翻" if i["text"] in trans else "未翻"
                        extra = ""
                        if "func" in i:
                            extra = f" [{i['func']}]"
                        elif "screen" in i:
                            extra = f" [{i['screen']}]"
                        elif "note" in i:
                            extra = f" ({i['note']})"
                        fo.write(
                            f'  {sev}\t{status}\t{i["file"]}:{i["line"]}\t"{i["text"]}"{extra}'
                        )
                        if i["text"] in trans:
                            fo.write(f' -> "{trans[i["text"]]}"')
                        fo.write("\n")
        print(f"\n报告已保存: {args.output}")

    return 1 if total_bug or total_uncov else 0


if __name__ == "__main__":
    sys.exit(main() or 0)