#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""patch_glyphs.py — 给字体补齐译文里缺失的字形（字体缺字根因的治本修复）。

背景（2026-12-07 AfterDark 0.26「你XX着站」实录）：
  译文写的「你踉跄着站起来」源文件完全正确，但正文用的字体是精简子集
  （SourceHanSansLite，cmap 仅 11817 字），漏收「踉/跄」等次常用字，
  渲染成方框/XX。玩家看到的就是"字体编码问题"，实为字体字形缺失。

与改译文/换字体相比，补字形是治本且不改观感的方案：
  - 不动译文（不把"踉跄"降级成常用字，保住作者的用词）
  - 不换整款字体（不改全部 2 万多字的视觉风格、不破坏排版）
  - 只把缺的那几个字形从 donors 字体移植进来，风格差异局限在极少数生僻字

流程:
  1. 从 <项目> 定位该语言生效的 CJK 字体（与 check_fonts 同口径）
  2. 收集译文全部汉字，与字体 cmap 求差集 → 缺字清单
  3. 选一个覆盖全部缺字的 donor 字体（--donor 指定，或按候选顺序自动挑）
  4. 把缺字形轮廓按 upem 比例缩放后写入目标字体 → 输出/替换

安全: 默认试运行（只报告缺字 + 将做什么）；--apply 才写；写入前
      ensure_bak 备份（fail-closed）+ 同目录临时文件 + os.replace 原子替换。

依赖: fontTools（可选）——缺失时 fail-closed 报"pip install fonttools"。
用法:
  python patch_glyphs.py <项目> -l schinese                 # 试运行：列缺字 + donor
  python patch_glyphs.py <项目> -l schinese --apply          # 执行补字（写回生效字体）
  python patch_glyphs.py <项目> -l schinese --donor simhei.ttf --apply
  python patch_glyphs.py <项目> -l schinese -o fixed.ttf     # 不覆盖，另存补好的字体
退出码: 0=无缺字/成功, 1=有缺字(试运行)或失败, 2=用法/路径/fontTools缺失
"""
import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

_TOOLS = str(Path(__file__).resolve().parent.parent)
for _p in (_TOOLS, os.path.join(_TOOLS, "checks"), os.path.join(_TOOLS, "shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from backup import ensure_bak  # noqa: E402
from check_fonts import (  # noqa: E402  复用检查器的扫描口径，避免两处漂移
    FONT_EXTS,
    collect_translation_chars,
    find_game_dir,
    font_cmap,
)

# 自动挑选 donor 的顺序（都是 Windows 常见全字库字体；优先黑体/无衬线，
# 与游戏正文常见的黑体风格相近）。用户可用 --donor 覆盖。
DONOR_CANDIDATES = (
    "msyh.ttc", "simhei.ttf", "Deng.ttf", "simsun.ttc",
    "simfang.ttf", "simkai.ttf", "STXIHEI.TTF", "STSONG.TTF",
)
WINDOWS_FONTS = r"C:\Windows\Fonts"


def _fonttools():
    try:
        from fontTools.ttLib import TTFont  # noqa: F401
        return True
    except ImportError:
        return False


def locate_active_font(game_dir, lang):
    """定位该语言生效的 CJK 正文字体（磁盘文件）。复用 check_fonts 的口径。"""
    from check_fonts import collect_refs, scan_font_coverage
    refs, per_lang, _, _ = collect_refs(game_dir)
    tl_dir = game_dir / "tl" / lang
    if not tl_dir.is_dir():
        return None, tl_dir
    chars = collect_translation_chars(tl_dir)
    if not chars:
        return None, tl_dir

    ordered, seen = [], set()
    for ref in list(per_lang.get(lang, ())) + [r for r, _, _ in refs]:
        key = os.path.basename(ref).lower()
        if key in seen:
            continue
        seen.add(key)
        cand = game_dir / ref
        if not cand.is_file():
            cand = game_dir / key
        if cand.is_file() and cand.suffix.lower() in FONT_EXTS:
            ordered.append(cand)
    best, best_cover = None, -1
    for fp in ordered:
        cmap = font_cmap(fp)
        if not cmap:
            continue
        cover = sum(n for ch, n in chars.items() if ord(ch) in cmap)
        if cover > best_cover:
            best, best_cover = fp, cover
    return best, tl_dir


def missing_chars(tl_dir, font_path):
    """返回 {缺字: 次数}。"""
    chars = collect_translation_chars(tl_dir)
    cmap = font_cmap(font_path)
    if cmap is None:
        return None
    return {ch: n for ch, n in chars.items() if ord(ch) not in cmap}


def pick_donor(need_codes, explicit=None):
    """挑一个覆盖全部缺字的 donor 字体路径。explicit 为文件名或绝对路径。"""
    if explicit:
        p = Path(explicit)
        if not p.is_absolute():
            p = Path(WINDOWS_FONTS) / explicit
        if not p.is_file():
            return None
        cmap = font_cmap(p)
        if cmap and all(c in cmap for c in need_codes):
            return p
        return None
    for name in DONOR_CANDIDATES:
        p = Path(WINDOWS_FONTS) / name
        if not p.is_file():
            continue
        cmap = font_cmap(p)
        if cmap and all(c in cmap for c in need_codes):
            return p
    return None


def patch_font(base_path, donor_path, need_codes, out_path):
    """把 donor 里 need_codes 的字形缩放到 base 的 upem 后写入 out_path。"""
    from fontTools.ttLib import TTFont
    from fontTools.pens.ttGlyphPen import TTGlyphPen
    from fontTools.pens.transformPen import TransformPen

    base = TTFont(str(base_path))
    donor = TTFont(str(donor_path), fontNumber=0)
    scale = base["head"].unitsPerEm / donor["head"].unitsPerEm

    base_glyf = base["glyf"]
    base_hmtx = base["hmtx"]
    d_glyf = donor["glyf"]
    d_hmtx = donor["hmtx"]
    d_cmap = donor.getBestCmap()
    base_order = list(base.getGlyphOrder())

    added = 0
    for uni in need_codes:
        dgn = d_cmap.get(uni)
        if dgn is None:
            continue
        gname = "uni%04X" % uni
        base_order.append(gname)
        pen = TTGlyphPen(None)
        tpen = TransformPen(pen, (scale, 0, 0, scale, 0, 0))
        d_glyf[dgn].draw(tpen, d_glyf)
        base_glyf.glyphs[gname] = pen.glyph()
        adv, lsb = d_hmtx[dgn]
        base_hmtx[gname] = (round(adv * scale), round(lsb * scale))
        for st in base["cmap"].tables:
            if st.isUnicode():
                st.cmap[uni] = gname
        added += 1

    base.setGlyphOrder(base_order)
    base["maxp"].numGlyphs = len(base_order)
    base.save(str(out_path))
    # 显式关闭：Windows 上 TTFont 持有文件句柄，不关会让临时目录清理失败
    base.close()
    donor.close()
    return added


def atomic_replace_bytes(src, dst, backup=True):
    """二进制原子替换：先备份 dst，再从 src 写入同目录临时文件后 os.replace。"""
    if backup:
        ensure_bak(str(dst))  # fail-closed：备份失败即抛，不继续覆盖
    tmp = dst.with_name("." + dst.name + ".tmp")
    try:
        shutil.copyfile(str(src), str(tmp))
        os.replace(str(tmp), str(dst))
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="给字体补齐译文里缺失的字形")
    ap.add_argument("project", help="项目根目录或 game 目录")
    ap.add_argument("-l", "--language", "--lang", dest="lang", default="schinese")
    ap.add_argument("--donor", default=None,
                    help="字形来源字体（文件名或绝对路径）；缺省自动挑选全字库字体")
    ap.add_argument("--apply", action="store_true", help="写回生效字体；缺省只试运行")
    ap.add_argument("-o", "--out", default=None,
                    help="另存补好的字体到指定路径（不覆盖原字体；与 --apply 互斥）")
    args = ap.parse_args(argv)

    if not _fonttools():
        print("[错误] 需要 fontTools：pip install fonttools", file=sys.stderr)
        return 2
    game_dir = find_game_dir(Path(args.project))
    if not game_dir:
        print("[错误] 未找到 game/ 目录: %s" % args.project, file=sys.stderr)
        return 2
    if args.apply and args.out:
        ap.error("--apply 与 -o 互斥：要么写回原字体，要么另存")

    font_path, tl_dir = locate_active_font(game_dir, args.lang)
    if font_path is None or not tl_dir.is_dir():
        print("[错误] 未定位到 %s 的生效字体或译文目录（tl/%s）" % (args.lang, args.lang),
              file=sys.stderr)
        return 2

    missing = missing_chars(tl_dir, font_path)
    if missing is None:
        print("[错误] 无法读取字体 cmap: %s" % font_path, file=sys.stderr)
        return 2
    print("生效字体: %s" % font_path)
    print("缺字: %d 个，共 %d 处" % (len(missing), sum(missing.values())))
    if not missing:
        print("✅ 字形覆盖完整，无需补字")
        return 0
    top = sorted(missing.items(), key=lambda x: -x[1])
    print("  " + "  ".join("%s(U+%04X)×%d" % (ch, ord(ch), n) for ch, n in top[:20]))

    donor = pick_donor([ord(c) for c in missing], args.donor)
    if donor is None:
        print("[错误] 找不到覆盖全部缺字的 donor 字体；请用 --donor 指定一个全字库字体",
              file=sys.stderr)
        return 2
    print("字形来源: %s" % donor)

    if not args.apply and not args.out:
        print("\n[试运行] 未写任何文件。确认后加 --apply 写回，或 -o <路径> 另存。")
        return 1

    with tempfile.TemporaryDirectory(prefix="glyph_patch_") as td:
        out = Path(td) / "patched.ttf"
        added = patch_font(font_path, donor, [ord(c) for c in missing], out)
        # 复验
        cm = font_cmap(out)
        leftover = [c for c in missing if ord(c) not in cm] if cm else list(missing)
        if leftover:
            print("[错误] 补字后仍有缺字，已放弃写入: %s" % "".join(leftover),
                  file=sys.stderr)
            return 2
        if args.out:
            shutil.copyfile(str(out), str(args.out))
            print("✅ 已另存补字字体（补入 %d 字形）: %s" % (added, args.out))
        else:
            atomic_replace_bytes(out, font_path, backup=True)
            print("✅ 已写回生效字体（补入 %d 字形）: %s" % (added, font_path))
            print("   原字体备份: %s.bak（删掉即可回滚）" % font_path)
            print("   下一步：清 game/cache/ 并重启游戏让字体重新加载")
    return 0


if __name__ == "__main__":
    sys.exit(main())
