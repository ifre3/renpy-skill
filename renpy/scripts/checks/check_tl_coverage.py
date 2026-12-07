#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""源脚本 ↔ tl 目录覆盖对照：找出没有对应译文的源脚本。

check_untranslated 只保证「tl 目录里没有空译文」，不保证「每个源脚本都有
译文文件」——机翻管线（AiNiee 等）常只导出部分文件，剩下的一半对白在
运行时仍是英文，而上面的检查会报全绿（AfterDark 实测：124 个源脚本只有
70 个 tl 文件，check_untranslated 却 OK）。本检查器补上这个盲区。

原理：Ren'Py 的 tl 生成约定是文件镜像——`game/foo/bar.rpy` 的译文落在
`game/tl/<lang>/foo/bar_translated.rpy`。对源侧与 tl 侧各枚举一次 .rpy，
按相对路径求差集即可，不依赖游戏的任何自定义结构。文件名里夹空格等怪癖
（源 `1hallway2_screen .rpy` vs tl 去掉空格）做一次归一化兜底匹配。

边界（有意不做）：
- 只查文件级覆盖，不查 label 级——文件存在但内容被删空属于 tlcheck 的语义层；
- 字符串行数分「可译文本」与「素材引用」两类计数：`imagebutton idle "x.png"`、
  `add "bg_room"` 这类资源引用不是缺口，混进总数会把 154 行图片路径说成
  「154 行待翻译」（AfterDark 实测：57 个缺口文件里 953 行有 700+ 是素材路径）；
- 运行时动态构造的文本（init python 的 Text() 等）任何覆盖检查都看不见，
  那类走 check_py_literals.py。

用法:
  python check_tl_coverage.py <游戏目录> [-l schinese]

退出码: 0 = 覆盖完整（或缺口文件里没有可译文本，只有素材/界面引用）；
        1 = 存在带可译文本的覆盖缺口。
"""

import argparse
import os
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

_TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (os.path.join(_TOOLS_DIR, "shared"),):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from lang_names import DEFAULT_LANG  # noqa: E402
from base_checker import (  # noqa: E402
    PROJECT, BaseChecker, CheckContext, find_game_dir, iter_rpy,
)


class TlCoverageChecker(BaseChecker):
    """源↔tl 文件覆盖对照。"""

    name = "tlcoverage"
    summary = "源脚本↔tl覆盖对照：找出没有对应译文的源脚本（untranslated 的盲区）"
    takes = PROJECT
    requires_tl = True


#: 门面发现用的实例（契约见 shared/base_checker.py）
CHECKER = TlCoverageChecker()


# 字符串线索行：含双引号字面量、非注释、非纯 define/default/image 声明。
_HINT_LINE = re.compile(r'^\s*(["\']|[A-Za-z_][\w \t]*\s+["\'])')
_DECL_LINE = re.compile(r'^\s*(define|default|image|transform|style|layer)\b')

# 资源引用：扩展名 / 带路径 / 资源指令开头。这些不是待翻译文本。
_ASSET_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".avif",
              ".ogg", ".opus", ".mp3", ".wav", ".mp4", ".webm", ".avi",
              ".ttf", ".otf", ".ttc")
_ASSET_DIRECTIVE = re.compile(
    r"^\s*(add|show|scene|hide|play|queue|stop|voice|at|with|pause|"
    r"imagebutton|imagemap|button|idle|hover|selected|insensitive|"
    r"ground|hover_|idle_|transform|image|window)\b")
_CJK = re.compile(r"[\u4e00-\u9fff]")
_QUOTED = re.compile(r'"([^"\\]*(?:\\.[^"\\]*)*)"|\'([^\'\\]*(?:\\.[^\'\\]*)*)\'')


def _literal_kind(s):
    """把一个字符串字面量判成 text / ui / asset。

    text  = 成句文本或含插值，必然要译；
    ui    = 单词/短语（Back、Quest、Day），仍属界面字面量，计入可译；
    asset = 资源路径/文件名/扩展名，不算缺口。
    """
    t = s.strip()
    if not t:
        return "asset"
    low = t.lower()
    if any(low.endswith(e) for e in _ASSET_EXT):
        return "asset"
    if "/" in t or "\\" in t:
        return "asset"
    if _CJK.search(t) or "[" in t:
        return "text"
    words = re.findall(r"[A-Za-z]{2,}", t)
    if len(words) >= 2 and " " in t:
        return "text"
    return "ui"


def _norm(rel):
    """归一化键：小写 + 去空格，兜底匹配「源/TL 命名怪癖」。"""
    return rel.lower().replace(" ", "")


def _map_tl_rel(rel_in_tl):
    """tl 内相对路径 → 源侧相对路径：去掉 Ren'Py 的 _translated 后缀。"""
    if rel_in_tl.endswith("_translated.rpy"):
        rel_in_tl = rel_in_tl[: -len("_translated.rpy")] + ".rpy"
    return rel_in_tl


def list_tl_files(tl_dir):
    """tl/<lang>/ 下全部 .rpy，返回 [(映射后的源侧路径, 原始路径, tl 内相对路径)]。"""
    out = []
    for dirpath, dirnames, filenames in os.walk(tl_dir):
        dirnames[:] = [d for d in dirnames if d not in ("cache", "__pycache__")]
        for fn in filenames:
            if not fn.endswith(".rpy"):
                continue
            full = os.path.join(dirpath, fn)
            rel_in_tl = os.path.relpath(full, tl_dir).replace(os.sep, "/")
            out.append((_map_tl_rel(rel_in_tl), full, rel_in_tl))
    return out


def run_check(game_dir, tl_dir, lang, out=sys.stdout):
    """执行对照，返回退出码。逻辑与 argparse 解耦以便复用。"""
    sources = iter_rpy(game_dir)
    tl_files = list_tl_files(tl_dir)

    src_set = {}
    for p in sources:
        rel = os.path.relpath(p, game_dir).replace(os.sep, "/")
        src_set[_norm(rel)] = rel

    tl_keys = {_norm(rel) for rel, _, _ in tl_files}
    # tl 侧自产文件（common.rpy / 引擎串）没有源对应，单独列出作参考
    tl_only = sorted(
        (rel_in_tl for mapped, _, rel_in_tl in tl_files
         if _norm(mapped) not in src_set),
        key=str.lower,
    )

    gaps = []       # [(源相对路径, 可译文本行数, 素材引用行数)]
    hint_total = 0
    asset_total = 0
    for p in sources:
        rel = os.path.relpath(p, game_dir).replace(os.sep, "/")
        if _norm(rel) in tl_keys:
            continue
        text, asset = classify_hint_lines(p)
        gaps.append((rel, text, asset))
        hint_total += text
        asset_total += asset

    covered = len(src_set) - len(gaps)
    out.write("\n" + "=" * 50 + "\n")
    out.write(f"源脚本(不含tl/): {len(src_set)} 个  tl/{lang} 文件: {len(tl_files)} 个  "
              f"有对应译文: {covered} 个\n")
    out.write("=" * 50 + "\n")

    if tl_only:
        out.write(f"\n[INFO] tl 侧 {len(tl_only)} 个文件无源对应（common/引擎串，正常）:\n")
        for rel in tl_only[:5]:
            out.write(f"  - {rel}\n")
        if len(tl_only) > 5:
            out.write(f"  ... 还有 {len(tl_only) - 5} 个\n")

    if not gaps:
        out.write("\n[OK] 所有源脚本都有对应译文文件。\n")
        return 0

    with_text = [g for g in gaps if g[1] > 0]
    asset_only = [g for g in gaps if g[1] == 0]
    out.write(f"\n[!!] {len(gaps)} 个源脚本没有对应译文文件："
              f"其中 {len(with_text)} 个含可译文本（~{hint_total} 行），"
              f"{len(asset_only)} 个只有素材/界面引用（~{asset_total} 行，不算缺口）\n")
    for rel, text, asset in sorted(with_text, key=lambda x: -x[1]):
        tail = f"，素材 {asset}" if asset else ""
        out.write(f"  !! {rel:<50} 文本 ~{text} 行{tail}\n")
    for rel, _t, asset in sorted(asset_only, key=lambda x: -x[2]):
        out.write(f"  -- {rel:<50} 仅素材/界面（{asset} 行引用）\n")
    if with_text:
        out.write("\n这些文件的可译文本在运行时仍是原文语言——check_untranslated\n"
                  "只扫 tl 目录内部，看不见它们。补法：用 SDK 跑\n"
                  "  renpy.py <项目> translate <lang> --ascii\n"
                  "生成缺失骨架后再走翻译管线，或用 AiNiee 等工具补齐。\n"
                  "注意：screen 里 `text \"...\"` 形式的 HUD/按钮（如 Day [totaldays]）\n"
                  "即便补了 tl 骨架也不会生效，必须先加 _()（见 check_ui_text 的 BUG 段）。\n")
    else:
        out.write("\n[OK] 缺口文件里没有可译文本（只有素材/界面引用），不算翻译缺口。\n")
    return 1 if hint_total > 0 else 0


def count_hint_lines(path):
    """含可译文本字面量的行数（不含素材引用）。

    旧口径把 `imagebutton idle "x.png"` 也算「含字符串」，实测把纯图集脚本
    的 154 行图片路径报成 154 行待翻译，缺口总量虚高一个数量级。
    """
    text, _asset = classify_hint_lines(path)
    return text


def classify_hint_lines(path):
    """返回 ``(可译文本行数, 素材引用行数)``，按行归类、文本优先。"""
    text = asset = 0
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                s = line.split("#", 1)[0].rstrip()
                if not s or _DECL_LINE.match(s):
                    continue
                if not _HINT_LINE.match(s):
                    continue
                lits = [a or b for a, b in _QUOTED.findall(s)]
                if not lits:
                    continue
                kinds = [_literal_kind(x) for x in lits]
                if "text" in kinds or "ui" in kinds:
                    # 资源指令行里的裸词（add "bg_room"）不算文本
                    if _ASSET_DIRECTIVE.match(s) and "text" not in kinds:
                        asset += 1
                    else:
                        text += 1
                else:
                    asset += 1
    except OSError:
        pass
    return text, asset


def main():
    ap = argparse.ArgumentParser(
        description="源脚本 ↔ tl 目录覆盖对照（untranslated 的盲区）")
    ap.add_argument("project", help="游戏根目录（含 game/）或 game 目录")
    ap.add_argument("-l", "--language", default=DEFAULT_LANG,
                    help="目标语言（默认 schinese，对应 game/tl/<lang>）")
    args = ap.parse_args()

    game_dir = find_game_dir(args.project)
    if not game_dir:
        print(f"[ERR] 找不到 game 目录：{args.project}", file=sys.stderr)
        return 2
    tl_dir = os.path.join(game_dir, "tl", args.language)
    if not os.path.isdir(tl_dir):
        print(f"[ERR] 不存在 {tl_dir}——还没有该语言的译文，先跑 setup_i18n。",
              file=sys.stderr)
        return 2
    return run_check(game_dir, tl_dir, args.language)


if __name__ == "__main__":
    sys.exit(main())
