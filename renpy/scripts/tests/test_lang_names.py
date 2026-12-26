# -*- coding: utf-8 -*-
"""lang_names（语言码↔展示名映射）与 autotranslate 语言参数覆盖的契约。

回归背景（2026-10-31 第十一批）：autotranslate 的 target_language 写死
"Simplified Chinese" 且无覆盖入口，翻到非中文只能改源码；各检查器 -l
默认值各自硬编码。收口到 shared/lang_names.py 后，这里钉死映射与覆盖链。
"""

import importlib.util
import os
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_SHARED = os.path.join(os.path.dirname(_HERE), "shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)

import lang_names  # noqa: E402

_AUTOTRANSLATE = os.path.join(os.path.dirname(_HERE), "translate", "autotranslate.py")


def _load_autotranslate():
    """按文件路径加载 autotranslate 模块（requests 可缺，scan/apply 不依赖）。"""
    spec = importlib.util.spec_from_file_location("_autotranslate", _AUTOTRANSLATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestLangNames(unittest.TestCase):
    def test_default_lang_is_single_source(self):
        """检查器与门面的默认语言都指向 lang_names.DEFAULT_LANG。"""
        import tool_registry as REG

        self.assertEqual(REG.DEFAULT_LANG, lang_names.DEFAULT_LANG)
        self.assertEqual(lang_names.DEFAULT_LANG, "schinese")

    def test_known_codes_map_to_display_names(self):
        cases = {
            "schinese": "Simplified Chinese",
            "tchinese": "Traditional Chinese",
            "japanese": "Japanese",
            "brazilian_portuguese": "Brazilian Portuguese",
            "korean": "Korean",
        }
        for code, name in cases.items():
            self.assertEqual(lang_names.lang_display_name(code), name)

    def test_unknown_code_passes_through(self):
        self.assertEqual(lang_names.lang_display_name("klingon"), "klingon")

    def test_resolve_language_code_case_insensitive(self):
        self.assertEqual(lang_names.resolve_language("japanese"), "Japanese")
        self.assertEqual(lang_names.resolve_language("  JAPANESE "), "Japanese")

    def test_resolve_language_free_text_passthrough(self):
        self.assertEqual(lang_names.resolve_language("Brazilian Portuguese"), "Brazilian Portuguese")
        self.assertIsNone(lang_names.resolve_language(None))
        self.assertEqual(lang_names.resolve_language(""), "")


class TestAutotranslateLangOverride(unittest.TestCase):
    def test_cli_overrides_win_and_resolve(self):
        """--source/--target-language 覆盖默认值，语言码自动转展示名。"""
        mod = _load_autotranslate()
        args = Namespace(
            api_url=None, api_key=None, model=None, max_chars=None,
            glossary=None, source_language="japanese", target_language="tchinese",
        )
        cfg = mod.load_config(args)
        self.assertEqual(cfg["source_language"], "Japanese")
        self.assertEqual(cfg["target_language"], "Traditional Chinese")

    def test_no_override_keeps_defaults(self):
        """不传参数时保持默认（env 未设置即写死的兜底值）。"""
        mod = _load_autotranslate()
        args = Namespace(
            api_url=None, api_key=None, model=None, max_chars=None,
            glossary=None, source_language=None, target_language=None,
        )
        cfg = mod.load_config(args)
        self.assertEqual(cfg["source_language"], "English")
        self.assertEqual(cfg["target_language"], "Simplified Chinese")


class TestTLDirInference(unittest.TestCase):
    """tl/ 推断目标语言（2026-12-15 去掉 game/tl/schinese 硬编码默认值）。

    规则：显式给的永远优先；没给时只在「恰好一门语言」推断成功，0 门或多门
    都报错——猜错目标语言的代价是整批改错文件。
    """

    def _project(self, langs, with_game_subdir=True):
        root = Path(tempfile.mkdtemp())
        game = root / "game" if with_game_subdir else root
        game.mkdir(parents=True, exist_ok=True)
        for lang in langs:
            (game / "tl" / lang).mkdir(parents=True, exist_ok=True)
        return root, game

    def test_single_lang_inferred(self):
        root, game = self._project(["japanese"])
        self.assertEqual(lang_names.detect_tl_langs(root), ["japanese"])
        # 传项目根或 game 目录都得同一答案
        self.assertEqual(lang_names.detect_tl_langs(game), ["japanese"])
        self.assertEqual(lang_names.resolve_tl_lang(root), "japanese")

    def test_explicit_lang_wins(self):
        """显式语言不受推断约束（也可能是还没建的目标语言）。"""
        root, _ = self._project(["japanese", "korean"])
        self.assertEqual(lang_names.resolve_tl_lang(root, "english"), "english")

    def test_multiple_langs_require_explicit(self):
        root, _ = self._project(["schinese", "japanese"])
        with self.assertRaises(lang_names.TLDirError):
            lang_names.resolve_tl_lang(root)

    def test_no_tl_raises(self):
        root, _ = self._project([])
        self.assertEqual(lang_names.detect_tl_langs(root), [])
        with self.assertRaises(lang_names.TLDirError):
            lang_names.resolve_tl_lang(root)

    def test_none_placeholder_ignored(self):
        """tl/None 是 Ren'Py 的源语言占位，不是可翻译目标。"""
        root, _ = self._project(["None", "schinese"])
        self.assertEqual(lang_names.detect_tl_langs(root), ["schinese"])
        self.assertEqual(lang_names.resolve_tl_lang(root), "schinese")

    def test_resolve_tl_dir_composes_path(self):
        root, game = self._project(["korean"])
        self.assertEqual(lang_names.resolve_tl_dir(root), game / "tl" / "korean")

    def test_checker_context_uses_inference(self):
        """门面不再默认 schinese：日文单语言项目要指向 tl/japanese。"""
        import base_checker

        root, game = self._project(["japanese"])
        ctx = base_checker.CheckContext.from_project(root)
        self.assertEqual(ctx.lang, "japanese")
        self.assertEqual(ctx.tl_dir, game / "tl" / "japanese")


    def test_resolve_tl_context_accepts_root_game_and_tl_dir(self):
        root, game = self._project(["japanese"])
        expected = (root.resolve(), game.resolve(), (game / "tl" / "japanese").resolve(), "japanese")
        for given in (root, game, game / "tl" / "japanese", str(game)):
            with self.subTest(given=str(given)):
                self.assertEqual(lang_names.resolve_tl_context(given), expected)

    def test_resolve_tl_context_multi_lang_and_conflicts(self):
        root, game = self._project(["schinese", "japanese"])
        with self.assertRaises(lang_names.TLDirError):
            lang_names.resolve_tl_context(root)
        _pr, _g, tl, lg = lang_names.resolve_tl_context(root, "japanese")
        self.assertEqual((tl, lg), ((game / "tl" / "japanese").resolve(), "japanese"))
        with self.assertRaises(lang_names.TLDirError):
            lang_names.resolve_tl_context(game / "tl" / "japanese", "schinese")
        with self.assertRaises(lang_names.TLDirError):
            lang_names.resolve_tl_context(root / "not_exist")


if __name__ == "__main__":
    unittest.main()
