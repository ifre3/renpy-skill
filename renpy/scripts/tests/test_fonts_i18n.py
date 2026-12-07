# -*- coding: utf-8 -*-
"""check_fonts / check_i18n / shared/rpa_index 契约回归。

回归背景（2026-10-06，AfterDark 0.26 实测）：
- check_assets 的音频/字体检查不做 basename 回退，RPA 打包游戏误报 1566 条缺失；
- tl_check 只扫 tl 顶层，子目录（Girls Scripts/ 等）全部漏检；
- {chaos}/{bt} 这类项目自定义动态标签被当成"未知标签"误报崩溃级；
- 发行版把字体放 renpy/common（DejaVuSans）和 .rpa 里，磁盘-only 检查必误报。

本文件用临时项目 fixture 钉住 check_fonts / check_i18n 的判定边界，
以及 rpa_index 的名字提取（RPA-3.0 XOR / 只取名字不碰数据）。
"""

import importlib.util
import io
import os
import pickle
import shutil
import sys
import tempfile
import unittest
import zlib
from contextlib import redirect_stdout
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_SDK = os.path.join(_TOOLS, "sdk")
_CHECK = os.path.join(_TOOLS, "checks")
_SHARED = os.path.join(_TOOLS, "shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _ToolCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fonts = _load("_check_fonts", os.path.join(_CHECK, "check_fonts.py"))
        cls.i18n = _load("_check_i18n", os.path.join(_CHECK, "check_i18n.py"))

    def _run_tool(self, mod, path):
        """跑工具 main()，返回 (exit_code, stdout)。argparse 吃 sys.argv。"""
        old_argv = sys.argv
        sys.argv = ["prog", str(path)]
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                rc = mod.main()
        finally:
            sys.argv = old_argv
        return rc, buf.getvalue()


class TestCheckFonts(_ToolCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="fonts_check_"))
        self.game = self.root / "game"
        (self.game / "fonts").mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _script(self, line):
        (self.game / "script.rpy").write_text(line + "\n", encoding="utf-8")

    def test_missing_font_ref_fails(self):
        self._script('define gui.text_font = "fonts/ghost.ttf"')
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("ghost.ttf", out)

    def test_present_font_passes(self):
        (self.game / "fonts" / "real.ttf").write_bytes(b"\0")
        self._script('define gui.text_font = "fonts/real.ttf"')
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("所有引用的字体文件都存在", out)

    def test_basename_fallback(self):
        """引用带目录前缀、磁盘上只有 basename → 不误报。"""
        (self.game / "fonts" / "real.ttf").write_bytes(b"\0")
        self._script('define gui.text_font = "fonts/sub/real.ttf"')
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertEqual(rc, 0)

    def test_engine_common_font_counts(self):
        """renpy/common/DejaVuSans.ttf 是引擎自带，加载路径可达 → 不报缺失。"""
        (self.root / "renpy" / "common").mkdir(parents=True)
        (self.root / "renpy" / "common" / "DejaVuSans.ttf").write_bytes(b"\0")
        self._script('define gui.text_font = "DejaVuSans.ttf"')
        rc, _ = self._run_tool(self.fonts, self.root)
        self.assertEqual(rc, 0)

    def test_bare_string_frm_value_flagged(self):
        """font_replacement_map 值是裸字符串 → 渲染期 ValueError，必须拦下。

        Dissonance 0.14 实录：主菜单首次渲染抛
        "too many values to unpack (expected 3)"（引擎 get_font() 三元解包），
        而 renpy lint 查不出（渲染期错误，不是解析期）。"""
        self._script(
            'init python:\n'
            '    config.font_replacement_map[("DejaVuSans.ttf", False, False)] = "ptsan.ttf"')
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("font_replacement_map", out)
        self.assertIn("expected 3", out)

    def test_tuple_frm_value_passes(self):
        """三元组右值（正确写法）不该被误报。"""
        self._script(
            'init python:\n'
            '    config.font_replacement_map[("DejaVuSans.ttf", False, False)] = ("ptsan.ttf", False, False)')
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertNotIn("不是三元组", out)

    def test_frm_value_predicate(self):
        """_frm_value_ok 的判定边界：只有长度 3 的元组/列表算安全。"""
        f = self.fonts._frm_value_ok
        self.assertFalse(f('"fonts/msyh.ttc"'))
        self.assertFalse(f("('a.ttf', True)"))       # 长度 2 同样会崩
        self.assertFalse(f("('a.ttf',)"))            # 长度 1
        self.assertTrue(f("('a.ttf', _b, _i)"))
        self.assertTrue(f("('a.ttf', True, False)"))
        self.assertTrue(f("_some_var"))              # 静态不可判定 → 放行不误报

    def test_cjk_lang_without_font_warns(self):
        """有 schinese 翻译但全项目无 CJK 字体 → 显示级问题，退出码 1。"""
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "script_translated.rpy").write_text(
            'translate schinese strings:\n    old "Start"\n    new "开始"\n',
            encoding="utf-8")
        (self.game / "fonts" / "latin.ttf").write_bytes(b"\0")
        self._script('define gui.text_font = "fonts/latin.ttf"')
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("未发现任何 CJK 字体引用", out)

    def test_cjk_lang_with_tl_override_passes(self):
        """语言目录里做了字体覆盖（fonts/*.otf 引用）→ 接入成立。"""
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (self.game / "fonts" / "NotoSansSC-Regular.otf").write_bytes(b"\0")
        (tl / "style.rpy").write_text(
            'translate schinese style:\n    font "fonts/NotoSansSC-Regular.otf"\n',
            encoding="utf-8")
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("已接入 CJK 字体", out)

    def test_junk_none_lang_dir_flagged(self):
        """tl/None 垃圾目录（工具残留）要点名，且不进语言接入判定。"""
        (self.game / "tl" / "None").mkdir(parents=True)
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertIn("垃圾语言目录", out)
        self.assertNotIn("None         非CJK语言", out)

    def test_runtime_font_machinery_warned(self):
        """屏幕层 `font persistent.*` 运行时求值会压掉 translate 级覆盖 → 必须预警。

        AfterDark 0.26 实测：对白走 font persistent.pref_text_font，
        汉化字体补丁出现「按钮正常、对白异常」。"""
        (self.game / "fonts" / "latin.ttf").write_bytes(b"\0")
        (self.game / "screens.rpy").write_text(
            'text what id "what" font persistent.pref_text_font\n',
            encoding="utf-8")
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("运行时字体", out)

    def test_language_aware_runtime_font_not_flagged(self):
        """已做语言感知适配（font 表达式含 _preferences.language）→ 不再预警。"""
        (self.game / "fonts" / "latin.ttf").write_bytes(b"\0")
        (self.game / "screens.rpy").write_text(
            'text what font ("a.ttf" if _preferences.language == "schinese" else persistent.pref_text_font)\n',
            encoding="utf-8")
        rc, out = self._run_tool(self.fonts, self.root)
        self.assertNotIn("检测到", out)


class TestGlyphCoverage(unittest.TestCase):
    """字形覆盖全扫（2026-12-07「你XX着站」缺字类回归）。

    用真实字体文件造 fixture：绝不是字体文件缺失（那由 check_fonts 第一节管），
    而是字体在磁盘上、译文正确、字体 cmap 漏字形——旧版只查接入和样张句，
    这类问题完全抓不到。fontTools 必需，缺失时 skip。
    """
    #: 要从字体里删掉 cmap 映射的字（对应 AfterDark 实录的 11 个缺字）
    MISSING = "踉跄艹瘆嗞呿晖篝啰踮呣"

    @classmethod
    def setUpClass(cls):
        try:
            from fontTools.ttLib import TTFont  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("fontTools 未安装，跳过字形级测试")
        cls.fonts = _load("_check_fonts_glyph", os.path.join(_CHECK, "check_fonts.py"))
        cls.patch = _load("_patch_glyphs", os.path.join(_TOOLS, "translate", "patch_glyphs.py"))

    @classmethod
    def _make_missing_font(cls, dst, keep_chars):
        """从系统中文字体现场造 fixture：只保留 keep_chars 的 cmap，删掉其余。

        这样"缺哪些字"完全可控、不依赖任何外部游戏备份；字体在磁盘上、
        译文正确、仅 cmap 漏字形——精确复刻本次问题的根因。
        """
        from fontTools.ttLib import TTFont
        src = r"C:\Windows\Fonts\simhei.ttf"
        if not os.path.isfile(src):
            raise unittest.SkipTest("系统中文字体 simhei.ttf 不在（非 Windows 环境）")
        f = TTFont(src)
        keep = {ord(c) for c in keep_chars}
        for st in f["cmap"].tables:
            if st.isUnicode():
                st.cmap = {cp: gn for cp, gn in st.cmap.items() if cp in keep}
        f.save(str(dst))

    def _fixture(self, text="你踉跄着站起来，艹瘆嗞呿晖篝啰踮呣。"):
        root = Path(tempfile.mkdtemp(prefix="glyph_cov_"))
        game = root / "game"
        (game / "Fonts").mkdir(parents=True)
        (game / "tl" / "schinese").mkdir(parents=True)
        # 保留译文里的常用字，故意删掉 MISSING 里那些字 → 稳定的缺字 fixture
        keep = "".join(c for c in text if c not in self.MISSING)
        self._make_missing_font(game / "Fonts" / "SourceHanSansLite.ttf", keep)
        (game / "tl" / "schinese" / "patch.rpy").write_text(
            'translate schinese style default:\n    font "Fonts/SourceHanSansLite.ttf"\n',
            encoding="utf-8")
        (game / "tl" / "schinese" / "s.rpy").write_text(
            'translate schinese start_x:\n\n    # e "hi"\n    e "%s"\n' % text,
            encoding="utf-8")
        return root

    def _run(self, mod, args):
        old = sys.argv
        if isinstance(args, (str, Path)):
            args = [str(args)]
        else:
            args = [str(a) for a in args]
        sys.argv = ["prog"] + args
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                rc = mod.main()
        finally:
            sys.argv = old
        return rc, buf.getvalue()

    def test_missing_glyphs_reported(self):
        """译文含字体漏收的次常用字 → fontcheck 第 3 节报出缺字与码点。"""
        root = self._fixture()
        try:
            rc, out = self._run(self.fonts, root)
            self.assertIn("字形覆盖全扫", out)
            self.assertIn("踉", out)
            self.assertIn("U+8E09", out)
            self.assertEqual(rc, 1)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_backup_files_excluded(self):
        """.bak 备份里的缺字不算——否则回滚过的旧文造成假阳性。"""
        root = self._fixture(text="正常译文没有缺字。")
        try:
            game = root / "game"
            (game / "tl" / "schinese" / "old.rpy.bak").write_text(
                'translate schinese x:\n    e "踉跄瘆嗞"\n', encoding="utf-8")
            rc, out = self._run(self.fonts, root)
            # 正文只有常用字 → 字形节应报覆盖完整（.bak 里的缺字被排除）
            self.assertIn("字形覆盖完整", out)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_patch_glyphs_dry_run_then_apply(self):
        """补字工具：试运行不写；--apply 后 cmap 覆盖缺字、生成 .bak。"""
        root = self._fixture()
        try:
            game = root / "game"
            font = game / "Fonts" / "SourceHanSansLite.ttf"
            # 试运行
            rc1, out1 = self._run(self.patch, [str(root), "-l", "schinese"])
            self.assertIn("试运行", out1)
            self.assertFalse((font.parent / (font.name + ".bak")).exists())
            # 写回
            rc2, out2 = self._run(self.patch, [str(root), "-l", "schinese", "--apply"])
            self.assertIn("已写回", out2)
            self.assertTrue((font.parent / (font.name + ".bak")).exists())
            from fontTools.ttLib import TTFont
            _f = TTFont(str(font))
            cm = _f.getBestCmap()
            self.assertIn(0x8E09, cm)  # 踉
            self.assertIn(0x8DC4, cm)  # 跄
            _f.close()
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_collect_chars_skips_bak(self):
        """collect_translation_chars 的口径：只数 CJK、跳过 .bak。"""
        root = self._fixture(text="中文ABC 123")
        try:
            tl = root / "game" / "tl" / "schinese"
            (tl / "x.rpy.bak").write_text("备份踉跄", encoding="utf-8")
            chars = self.fonts.collect_translation_chars(tl)
            self.assertIn("中", chars)
            self.assertNotIn("踉", chars)
            self.assertNotIn("A", chars)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class TestCheckI18n(_ToolCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="i18n_check_"))
        self.game = self.root / "game"
        self.game.mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _script(self, text):
        (self.game / "script.rpy").write_text(text, encoding="utf-8")

    def test_no_tl_dir_passes_with_hint(self):
        self._script("label start:\n    return\n")
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("未启用多语言", out)

    def test_wired_language_passes(self):
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "common.rpy").write_text(
            'translate schinese strings:\n    old "Are you sure?"\n    new "你确定？"\n',
            encoding="utf-8")
        self._script('textbutton "中文" action Language("schinese")')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("有切换入口", out)

    def test_language_target_without_tl_dir_fails(self):
        """Language("japanese") 但没有 tl/japanese → 显示级问题。"""
        self._script('textbutton "日本語" action Language("japanese")')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("没有对应 tl 目录", out)

    def test_tl_without_entry_point_fails(self):
        """有翻译、无按钮、无自定义切换 → 玩家切不过去（fix_lang_button 的对象）。"""
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "common.rpy").write_text(
            'translate schinese strings:\n    old "x"\n    new "x"\n', encoding="utf-8")
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("没有切换入口", out)

    def test_custom_switch_suppresses_entry_warning(self):
        """代码里自己改 _preferences.language 的项目不算"没有入口"。"""
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "common.rpy").write_text(
            'translate schinese strings:\n    old "x"\n    new "x"\n', encoding="utf-8")
        self._script('$renpy.change_language(_preferences.language or "schinese")')
        self._script('if _preferences.language == "schinese":\n    pass')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("自定义切换", out)

    def test_default_language_without_tl_dir_fails(self):
        """config.language 指向不存在的语言 → 启动即回退，显示级问题。"""
        self._script('define config.language = "korean"')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("没有 tl 目录", out)

    def test_config_language_with_switch_entry_warns(self):
        """有切换入口还设 config.language → 玩家选的语言每次启动被覆盖回去。

        引擎 _init_language() 算 `RENPY_LANGUAGE or config.language or
        _preferences.language`，config.language 优先级高于玩家选择。"""
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "a.rpy").write_text(
            'translate schinese strings:\n    old "Start"\n    new "开始"\n',
            encoding="utf-8")
        self._script('define config.language = "schinese"\n'
                     'textbutton "EN" action Language(None)')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("优先级高于玩家选择", out)
        self.assertIn("config.default_language", out)

    def test_config_default_language_is_safe(self):
        """config.default_language 只设初值、玩家可改 → 不该报警。"""
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "a.rpy").write_text(
            'translate schinese strings:\n    old "Start"\n    new "开始"\n',
            encoding="utf-8")
        self._script('define config.default_language = "schinese"\n'
                     'textbutton "ZH" action Language("schinese")\n'
                     'textbutton "EN" action Language(None)')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("config.default_language", out)
        self.assertNotIn("优先级高于玩家选择", out)

    def test_replace_text_hook_coexisting_with_tl_warns(self):
        """钩子与 tl/ 并存：切成英文时 tl 撤了钩子还在 → 必须报。"""
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "a.rpy").write_text(
            'translate schinese strings:\n    old "Start"\n    new "开始"\n',
            encoding="utf-8")
        self._script('config.replace_text = translate_text\n'
                     'textbutton "ZH" action Language("schinese")')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("config.replace_text", out)
        self.assertIn("并存", out)

    def _tl(self, lang="schinese"):
        """建一个最小 tl/<lang>/ 目录（让工具进入多语言分支）。"""
        tl = self.game / "tl" / lang
        tl.mkdir(parents=True)
        (tl / "a.rpy").write_text(
            'translate %s strings:\n    old "Start"\n    new "开始"\n' % lang,
            encoding="utf-8")
        return tl

    def test_replace_text_hook_without_tl_is_informative(self):
        """无 tl/ 而中文全靠钩子（第三方机翻典型形态）→ 点名并指向文档。

        注意：无 tl/ 且无切换代码时工具会提前返回，所以这里要补一个
        Language() 入口让它进入多语言分支——真实机翻项目正是这样：
        没有 tl，但可能残留切换代码。"""
        self._script('config.replace_text = translate_text\n'
                     'textbutton "ZH" action Language("schinese")')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("中文完全依赖此钩子", out)

    def test_obfuscated_payload_flagged(self):
        """exec(zlib.decompress(...)) 混淆载荷要点名，且提示别整块删。"""
        self._tl()
        self._script('exec(zlib.decompress(zlib.decompress(f.read())))')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 1)
        self.assertIn("混淆加载", out)

    def test_no_hook_is_clean(self):
        """没有钩子时该节应明确报干净，而不是空着。"""
        self._tl()
        self._script('define config.default_language = "schinese"')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertIn("汉化只走 tl/", out)

    def test_missing_strings_block_is_hint_only(self):
        """无 strings 块只影响引擎自带界面文案，属提示级，不进退出码。"""
        tl = self.game / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "script.rpy").write_text(
            'translate schinese start_5a1b2c3d:\n\n    # e "Hi"\n    e "嗨"\n',
            encoding="utf-8")
        self._script('textbutton "中文" action Language("schinese")')
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertEqual(rc, 0)
        self.assertIn("无 strings 块", out)

    def test_junk_none_lang_dir_flagged(self):
        (self.game / "tl" / "None").mkdir(parents=True)
        rc, out = self._run_tool(self.i18n, self.root)
        self.assertIn("垃圾语言目录", out)
        self.assertEqual(rc, 1)


class TestAllArgPassthrough(_ToolCase):
    """回归：统一 CLI 的 all 会把 -l/--language 原样转发给每个检查器
    （house 约定，见 check_crash_risks.py 同名参数），两个新工具必须
    接受该参数而不是 argparse 报错 rc=2 被门面归一成 1。
    2026-10-06 冒烟实测：LostInYou/FriendshipClub 的 all 中 fontcheck/
    langcheck 因此零输出退出。"""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="passthru_"))
        (self.root / "game").mkdir(parents=True)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _run_tool(self, mod, extra):
        old_argv = sys.argv
        sys.argv = ["prog", str(self.root)] + extra
        buf = io.StringIO()
        try:
            with redirect_stdout(buf):
                rc = mod.main()
        finally:
            sys.argv = old_argv
        return rc, buf.getvalue()

    def test_check_fonts_accepts_lang_flag(self):
        rc, _ = self._run_tool(self.fonts, ["-l", "schinese"])
        self.assertEqual(rc, 0)

    def test_check_i18n_accepts_lang_flag(self):
        rc, _ = self._run_tool(self.i18n, ["-l", "schinese"])
        self.assertEqual(rc, 0)


class TestRpaIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rpa_index_"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _make_rpa(self, path, names, key=0x42424242):
        """只写索引不写数据：archive_names 只读名字，offset 不会被解引用。"""
        index = {n: [(0 ^ key, 1 ^ key)] for n in names}
        blob = zlib.compress(pickle.dumps(index))
        body_offset = 24  # 头行之后随便留一段
        header = ("RPA-3.0 %x %x\n" % (body_offset, key)).encode()
        data = header + b"\0" * (body_offset - len(header)) + blob
        Path(path).write_bytes(data)

    def test_rpa30_xor_names_extracted(self):
        from rpa_index import archive_names
        game = self.tmp / "game"
        game.mkdir()
        self._make_rpa(game / "archive.rpa", ["images/bg room.png", "audio/Music/Cafe.mp3"])
        names, errors = archive_names(game)
        self.assertEqual(errors, [])
        self.assertIn("images/bg room.png", names)
        self.assertIn("audio/music/cafe.mp3", names)  # 小写归一化

    def test_broken_archive_is_skipped_with_error(self):
        from rpa_index import archive_names
        game = self.tmp / "game"
        game.mkdir()
        (game / "bad.rpa").write_bytes(b"NOTRPA nothing here\n")
        names, errors = archive_names(game)
        self.assertEqual(names, set())
        self.assertEqual(len(errors), 1)
        self.assertIn("bad.rpa", errors[0])

    def test_names_by_ext_filter(self):
        from rpa_index import names_by_ext
        got = names_by_ext({"a.PNG", "b.mp3", "c/dejavusans.ttf"}, {".png", ".ttf"})
        self.assertEqual(got, {"a.png", "c/dejavusans.ttf"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
