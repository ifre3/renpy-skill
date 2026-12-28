#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_renpy_tools.py — Ren'Py 翻译工具集单元测试

覆盖核心解析逻辑:
  - check_untranslated: has_real_text / is_renpy_tag_line / strip_renpy_tags / scan_file
  - check_translation_integrity: check_pair (变量/标签/转义符检查)
  - unify_name_translations: parse_blocks / _replace_name_in_dialogue
  - autotranslate: protect_rpy_tags / restore_rpy_tags / make_batches / parse_plain_response
  - rpy_syntax / tl_check / backup: 公共解析层、插值标志、原子写与 .bak
  - renpy-tools-cli: 参数透传、all 批次覆盖范围与 tl_dir 换算

运行（仅用标准库，无需 pytest）:
    cd renpy/scripts/tests
    python -m unittest test_renpy_tools -v
    # 或
    python test_renpy_tools.py

若装了 pytest 也可用:
    python -m pytest tests/test_renpy_tools.py -v
"""

import csv
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

# ── 路径设置 ──
_TOOLS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TRANSLATE = os.path.join(_TOOLS, "translate")
_CHECK = os.path.join(_TOOLS, "checks")
_UNIFY = os.path.join(_TOOLS, "names")
_BACKUP = os.path.join(_TOOLS, "shared")
_SDK = os.path.join(_TOOLS, "sdk")
# check_untranslated / check_translation_integrity 已从 translate/ 归位到 checks/
# （2026-10-06），由 _CHECK 提供；_TRANSLATE 仍供 autotranslate 等写入类使用。
for p in (_TRANSLATE, _CHECK, _UNIFY, _BACKUP, _SDK, _TOOLS):
    if p not in sys.path:
        sys.path.insert(0, p)

import check_untranslated  # noqa: E402
import check_translation_integrity as integrity  # noqa: E402
import autotranslate  # noqa: E402
import rpy_syntax  # noqa: E402
import tl_check  # noqa: E402
from backup import atomic_write_text, create_bak  # noqa: E402


# ============================================================================
# check_untranslated 测试
# ============================================================================


class TestHasRealText(unittest.TestCase):
    def test_empty_string(self):
        self.assertFalse(check_untranslated.has_real_text(""))

    def test_ellipsis_only(self):
        self.assertFalse(check_untranslated.has_real_text("..."))
        self.assertFalse(check_untranslated.has_real_text("......"))

    def test_pure_numbers(self):
        self.assertFalse(check_untranslated.has_real_text("123"))

    def test_pure_tags(self):
        self.assertFalse(check_untranslated.has_real_text("{cps=10}"))
        self.assertFalse(check_untranslated.has_real_text("{w=1.0}"))
        self.assertFalse(check_untranslated.has_real_text("[c_name]"))

    def test_english_word(self):
        self.assertTrue(check_untranslated.has_real_text("Hello world"))
        self.assertTrue(check_untranslated.has_real_text("Hi"))

    def test_single_ascii_short(self):
        # 单字符 ASCII 不视为需翻译
        self.assertFalse(check_untranslated.has_real_text("A"))

    def test_cjk_text(self):
        self.assertTrue(check_untranslated.has_real_text("你好世界"))
        self.assertTrue(check_untranslated.has_real_text("Hello 你好"))

    def test_stuttered(self):
        # S-so, I-I 等口吃
        self.assertTrue(check_untranslated.has_real_text("S-so sorry"))

    def test_mixed_tags_and_text(self):
        self.assertTrue(check_untranslated.has_real_text("{b}Hello{/b}"))
        self.assertTrue(check_untranslated.has_real_text("[name] arrived."))

    # game/path 注释由 is_renpy_tag_line 检测，has_real_text 不负责
    # 已在 TestIsRenpyTagLine.test_game_comment 中覆盖


class TestStripRenpyTags(unittest.TestCase):
    def test_strip_curly_tags(self):
        self.assertEqual(check_untranslated.strip_renpy_tags("{b}text{/b}"), "text")

    def test_strip_square_brackets(self):
        self.assertEqual(check_untranslated.strip_renpy_tags("[name]"), "")

    def test_mixed(self):
        # strip_renpy_tags 末尾有 .strip()，尾空格会被裁掉
        self.assertEqual(check_untranslated.strip_renpy_tags("{b}Hi [name]{/b}"), "Hi")

    def test_no_tags(self):
        self.assertEqual(
            check_untranslated.strip_renpy_tags("plain text"), "plain text"
        )

    def test_nested_tags(self):
        self.assertEqual(
            check_untranslated.strip_renpy_tags("{color=#f}{b}text{/b}{/color}"), "text"
        )


class TestIsRenpyTagLine(unittest.TestCase):
    def test_pure_tag_line(self):
        self.assertTrue(check_untranslated.is_renpy_tag_line("{cps=10}"))
        self.assertTrue(check_untranslated.is_renpy_tag_line("{w=1.0}{nw}"))

    def test_game_comment(self):
        self.assertTrue(check_untranslated.is_renpy_tag_line("# game/script.rpy:42"))

    def test_c_var(self):
        self.assertTrue(check_untranslated.is_renpy_tag_line("[c_variable]"))

    def test_real_text(self):
        self.assertFalse(check_untranslated.is_renpy_tag_line("Hello world"))
        self.assertFalse(check_untranslated.is_renpy_tag_line("{b}Hello{/b}"))


class TestScanFile(unittest.TestCase):
    """测试 scan_file。使用 _make_temp_rpy 创建临时文件，tearDown 清理。"""

    def setUp(self):
        self._temp_files = []

    def tearDown(self):
        for p in self._temp_files:
            try:
                os.unlink(p)
            except OSError:
                pass

    def _make_temp_rpy(self, content):
        """创建临时 .rpy 文件，返回路径字符串。"""
        fd, path = tempfile.mkstemp(suffix=".rpy", prefix="test_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
        self._temp_files.append(path)
        return path

    def test_empty_translation_tb(self):
        """translate block 空译文"""
        content = 'translate schinese test_block:\n\n    # "Hello world"\n    ""\n'
        path = self._make_temp_rpy(content)
        items = check_untranslated.scan_file(path, strict=True)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["type"], "tb")
        self.assertEqual(items[0]["orig"], "Hello world")
        self.assertTrue(items[0]["empty"])

    def test_empty_translation_cd(self):
        """角色对话空译文 c_xxx "" """
        content = (
            'translate schinese test_block:\n\n    # c_mc "Good morning"\n    c_mc ""\n'
        )
        path = self._make_temp_rpy(content)
        items = check_untranslated.scan_file(path, strict=True)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["type"], "cd")
        self.assertEqual(items[0]["char"], "c_mc")
        self.assertEqual(items[0]["orig"], "Good morning")

    def test_empty_translation_on(self):
        """old/new 空译文"""
        content = 'translate strings test_block:\n    old "Save Game"\n    new ""\n'
        path = self._make_temp_rpy(content)
        items = check_untranslated.scan_file(path, strict=True)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["type"], "on")
        self.assertEqual(items[0]["orig"], "Save Game")

    def test_already_translated(self):
        """已翻译条目不出现在 strict 模式"""
        content = (
            'translate schinese test_block:\n\n    # "Hello world"\n    "你好世界"\n'
        )
        path = self._make_temp_rpy(content)
        items = check_untranslated.scan_file(path, strict=True)
        self.assertEqual(len(items), 0)

    def test_same_in_non_strict(self):
        """原文=译文在 non-strict 模式被检出"""
        content = 'translate schinese test_block:\n\n    # "Hello"\n    "Hello"\n'
        path = self._make_temp_rpy(content)
        items = check_untranslated.scan_file(path, strict=False)
        self.assertEqual(len(items), 1)
        self.assertFalse(items[0]["empty"])

    def test_same_chinese_is_skipped_in_strict_mode(self):
        content = 'translate schinese test_block:\n\n    # "你好"\n    "你好"\n'
        path = self._make_temp_rpy(content)
        self.assertEqual(check_untranslated.scan_file(path, strict=True), [])
        self.assertEqual(len(check_untranslated.scan_file(path, strict=False)), 1)

    def test_csv_keeps_character_name(self):
        content = 'translate schinese block:\n    # mmc "Hello"\n    mmc ""\n'
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "test.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(content)
            output = os.path.join(tmp, "out.csv")
            count = check_untranslated.export_csv([path], tmp, output, strict=True)
            self.assertEqual(count, 1)
            with open(output, encoding="utf-8-sig", newline="") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(rows[0]["char"], "mmc")

    def test_skip_tag_lines(self):
        """纯标签行不被检出"""
        content = 'translate schinese test_block:\n\n    # "{cps=10}"\n    ""\n'
        path = self._make_temp_rpy(content)
        items = check_untranslated.scan_file(path, strict=True)
        self.assertEqual(len(items), 0)

    def test_multiple_types(self):
        """混合 tb + cd + on 类型"""
        content = (
            "translate schinese block1:\n"
            "\n"
            '    # "Hello"\n'
            '    ""\n'
            "\n"
            '    # c_mc "Hi there"\n'
            '    c_mc ""\n'
            "\n"
            "translate strings block2:\n"
            '    old "Save"\n'
            '    new ""\n'
        )
        path = self._make_temp_rpy(content)
        items = check_untranslated.scan_file(path, strict=True)
        types = sorted(i["type"] for i in items)
        self.assertEqual(types, ["cd", "on", "tb"])


# ============================================================================
# check_translation_integrity 测试
# ============================================================================


class TestCheckPair(unittest.TestCase):
    def test_no_errors(self):
        """正确翻译无错误"""
        errors = integrity.check_pair(
            "Hello [name]", "你好 [name]", 1, "test.rpy", "dialogue"
        )
        self.assertEqual(len(errors), 0)

    def test_lost_variable(self):
        """译文丢失变量"""
        errors = integrity.check_pair("Hi [name]", "嗨", 1, "test.rpy", "dialogue")
        types = [e["type"] for e in errors]
        self.assertIn("LOST_VAR", types)

    def test_extra_variable(self):
        """译文新增变量"""
        errors = integrity.check_pair("Hi", "嗨 [name]", 1, "test.rpy", "dialogue")
        types = [e["type"] for e in errors]
        self.assertIn("EXTRA_VAR", types)

    def test_translated_variable(self):
        """变量名被翻译 [day] -> [一天]"""
        errors = integrity.check_pair(
            "Today is [day]", "今天是 [一天]", 1, "test.rpy", "dialogue"
        )
        types = [e["type"] for e in errors]
        self.assertIn("VAR_TRANSLATED", types)

    def test_lost_tag(self):
        """译文丢失标签"""
        errors = integrity.check_pair(
            "{b}Important{/b}", "重要", 1, "test.rpy", "dialogue"
        )
        types = [e["type"] for e in errors]
        self.assertIn("LOST_TAG", types)

    def test_lost_escape(self):
        """译文丢失 [[ 转义"""
        errors = integrity.check_pair("Value [[0]]", "值 0", 1, "test.rpy", "dialogue")
        types = [e["type"] for e in errors]
        self.assertIn("LOST_ESCAPE", types)

    def test_flag_mismatch(self):
        """译文删除原文已有的 !t 标志"""
        errors = integrity.check_pair("[name!t]", "[name]", 1, "test.rpy", "dialogue")
        types = [e["type"] for e in errors]
        self.assertIn("FLAG_MISMATCH", types)

    def test_adding_translation_flag_is_allowed(self):
        """译文主动增加 !t 以翻译变量值是合法修复，不应误报。"""
        errors = integrity.check_pair("[name]", "[name!t]", 1, "test.rpy", "dialogue")
        self.assertNotIn("FLAG_MISMATCH", [e["type"] for e in errors])
        self.assertEqual(autotranslate.validate_translation("[name]", "[name!t]"), [])

    def test_escape_broken(self):
        """\\n 被拆成字面换行"""
        errors = integrity.check_pair(
            "Line1\\nLine2", "第一行\n第二行", 1, "test.rpy", "dialogue"
        )
        types = [e["type"] for e in errors]
        self.assertIn("ESCAPE_BROKEN", types)

    def test_tags_preserved(self):
        """标签保留正确"""
        errors = integrity.check_pair(
            "{b}Hello{/b} {i}world{/i}",
            "{b}你好{/b} {i}世界{/i}",
            1,
            "test.rpy",
            "dialogue",
        )
        self.assertEqual(len(errors), 0)

    def test_var_with_t_flag(self):
        """带 !t 的变量正确保留"""
        errors = integrity.check_pair(
            "[name!t] says hello", "[name!t] 说你好", 1, "test.rpy", "dialogue"
        )
        self.assertEqual(len(errors), 0)


# ============================================================================
# autotranslate 测试
# ============================================================================


class TestProtectRestoreTags(unittest.TestCase):
    def test_protect_curly(self):
        # {...} 格式标签原样发给模型，不拆占位
        protected, pmap = autotranslate.protect_rpy_tags("{b}text{/b}")
        self.assertEqual(protected, "{b}text{/b}")
        self.assertEqual(pmap, {})

    def test_protect_square(self):
        protected, pmap = autotranslate.protect_rpy_tags("[name]")
        self.assertEqual(protected, "{{P1}}")
        self.assertEqual(pmap, {"P1": "[name]"})

    def test_protect_var_with_flag(self):
        """!t 标志被隐藏在占位词中"""
        protected, pmap = autotranslate.protect_rpy_tags("[c_mc_name!t]")
        self.assertEqual(protected, "{{P1}}")
        self.assertEqual(pmap, {"P1": "[c_mc_name!t]"})

    def test_protect_dedup(self):
        """相同变量映射到同一编号，标签参数里的转义不拆走"""
        protected, pmap = autotranslate.protect_rpy_tags("[x] {i}a{/i} [x] {font=C:\\a.ttf}")
        self.assertEqual(protected, "{{P1}} {i}a{/i} {{P1}} {font=C:\\a.ttf}")
        self.assertEqual(pmap, {"P1": "[x]"})

    def test_restore_curly(self):
        pmap = {"P1": "{b}", "P2": "{/b}"}
        self.assertEqual(
            autotranslate.restore_rpy_tags("{{P1}}text{{P2}}", pmap),
            "{b}text{/b}",
        )

    def test_restore_square(self):
        pmap = {"P1": "[name]"}
        self.assertEqual(autotranslate.restore_rpy_tags("{{P1}}", pmap), "[name]")

    def test_restore_var_with_flag(self):
        pmap = {"P1": "[c_mc_name!t]"}
        self.assertEqual(
            autotranslate.restore_rpy_tags("hi {{P1}}", pmap),
            "hi [c_mc_name!t]",
        )

    def test_round_trip(self):
        original = "{b}Hi [name]{/b} {color=#fff}text{/color}"
        protected, pmap = autotranslate.protect_rpy_tags(original)
        restored = autotranslate.restore_rpy_tags(protected, pmap)
        self.assertEqual(restored, original)

    def test_plain_text_unchanged(self):
        text = "Hello world 123"
        protected, pmap = autotranslate.protect_rpy_tags(text)
        self.assertEqual(protected, text)
        self.assertEqual(pmap, {})
        restored = autotranslate.restore_rpy_tags(protected, pmap)
        self.assertEqual(restored, text)


class TestMakeBatches(unittest.TestCase):
    def test_single_batch(self):
        entries = [{"orig": "short"}]
        batches = autotranslate.make_batches(entries, 1000)
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0]), 1)

    def test_split_batches(self):
        entries = [{"orig": "a" * 600}, {"orig": "b" * 600}]
        batches = autotranslate.make_batches(entries, 1000)
        self.assertEqual(len(batches), 2)

    def test_single_large_entry(self):
        entries = [{"orig": "x" * 2000}]
        batches = autotranslate.make_batches(entries, 1000)
        self.assertEqual(len(batches), 1)

    def test_empty_entries(self):
        batches = autotranslate.make_batches([], 1000)
        self.assertEqual(len(batches), 0)

    def test_exact_boundary(self):
        entries = [{"orig": "a" * 500}, {"orig": "b" * 500}]
        batches = autotranslate.make_batches(entries, 1000)
        self.assertEqual(len(batches), 1)




class TestValidateTranslation(unittest.TestCase):
    def test_valid_translation(self):
        issues = autotranslate.validate_translation("Hello [name]", "你好 [name]")
        self.assertEqual(len(issues), 0)

    def test_none_translation(self):
        issues = autotranslate.validate_translation("Hello", None)
        self.assertEqual(len(issues), 1)

    def test_empty_translation(self):
        issues = autotranslate.validate_translation("Hello", "")
        self.assertEqual(len(issues), 1)

    def test_missing_tag(self):
        issues = autotranslate.validate_translation("{b}Hello{/b}", "你好")
        # 丢失标签 + 开闭标签数量不一致 = 3 条
        self.assertGreaterEqual(len(issues), 1)
        self.assertTrue(any("丢失标签" in i for i in issues))

    def test_missing_variable(self):
        issues = autotranslate.validate_translation("Hi [name]", "嗨")
        self.assertEqual(len(issues), 1)
        self.assertIn("丢失变量", issues[0])

    def test_source_unclosed_tag_mirrored_not_flagged(self):
        # 游戏原文本身就缺闭标签（AfterDark 实测），译文如实保留不应判 warn
        orig = "{size=160}{cps=10}What is your name?"
        trans = "{size=160}{cps=10}你叫什么名字？"
        self.assertEqual(autotranslate.validate_translation(orig, trans), [])
        # 译文自己弄坏结构仍要报
        bad = autotranslate.validate_translation("{b}Hi{/b}", "{b}嗨")
        self.assertTrue(any("标签结构错误" in i for i in bad))


class TestReuseCacheEntry(unittest.TestCase):
    """done 坏条目自愈：复用前再校验一遍（reuse_cache_entry）。"""

    def test_done_valid_reused(self):
        e = {"status": "done", "orig": "Hi [name]", "trans": "嗨 [name]"}
        self.assertTrue(autotranslate.reuse_cache_entry(e))

    def test_done_broken_tags_not_reused(self):
        e = {"status": "done", "orig": "Hi [name]", "trans": "嗨"}
        self.assertFalse(autotranslate.reuse_cache_entry(e))

    def test_done_empty_not_reused(self):
        e = {"status": "done", "orig": "Hi", "trans": ""}
        self.assertFalse(autotranslate.reuse_cache_entry(e))

    def test_warn_kept(self):
        # warn 是「重译后仍不合格」的刻意保留，不在这里翻案
        e = {"status": "warn", "orig": "Hi [name]", "trans": "嗨"}
        self.assertTrue(autotranslate.reuse_cache_entry(e))

    def test_failed_not_reused(self):
        e = {"status": "failed", "orig": "Hi", "trans": None}
        self.assertFalse(autotranslate.reuse_cache_entry(e))


class TestTranslateBatchHelper(unittest.TestCase):
    """_translate_batch：串行 / --workers 并发共用的单批函数（唯一纯文本协议）。"""

    def test_success_returns_entries_without_touching_cache(self):
        batch = [{"file": "a.rpy", "line": 3, "type": "tb", "orig": "Hello [name]"}]
        cfg = {"max_retries": 0, "temperature": 0.2, "request_timeout": 5}
        with mock.patch.object(
            autotranslate, "call_api", return_value="你好 {{P1}}",
        ):
            res = autotranslate._translate_batch(cfg, "sys", batch, [], 1, 1)
        self.assertEqual(res["success"], 1)
        self.assertEqual(res["failed"], 0)
        self.assertEqual(len(res["entries"]), 1)
        self.assertEqual(res["entries"][0]["trans"], "你好 [name]")
        self.assertEqual(res["entries"][0]["status"], "done")

    def test_translate_cli_accepts_workers_flag(self):
        import subprocess

        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        r = subprocess.run(
            [sys.executable, os.path.join(_TRANSLATE, "autotranslate.py"),
             "translate", "--help"],
            capture_output=True, env=env,
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn(b"--workers", r.stdout)
        self.assertIn(b"--retry", r.stdout)
        for gone in (b"--output-format", b"--verify-retries", b"--prompt-profile",
                     b"--include-speaker", b"--retry-failed", b"--retry-warn", b"--fresh"):
            self.assertNotIn(gone, r.stdout)

    def test_temperature_override_and_plain_defaults(self):
        args = autotranslate.argparse.Namespace(temperature=0.5)
        cfg = autotranslate.load_config(args)
        self.assertEqual(cfg["temperature"], 0.5)
        default_cfg = autotranslate.load_config(None)
        self.assertEqual(default_cfg["temperature"], 0.2)
        for gone in ("output_format", "verify_retries", "prompt_profile", "include_speaker"):
            self.assertNotIn(gone, default_cfg)

    def test_term_review_notes_and_non_blocking(self):
        gloss = {"Tomori": "灯里", "Kodoku": "孤独", "Li": "莉", "X": "保留原文"}
        notes = autotranslate.term_review_notes("Tomori saw the Link.", "灯里在附近", gloss)
        self.assertEqual(notes, [])  # Li 不匹配 Link，Tomori 已落实
        notes2 = autotranslate.term_review_notes("Kodoku met Tomori", "他来了", gloss)
        self.assertEqual(len(notes2), 2)
        self.assertTrue(any("Kodoku" in n for n in notes2))
        self.assertTrue(any("Tomori" in n for n in notes2))

        # 代词省略不阻断：status 仍 done，summary 带 [术语复核]
        batch = [{"file": "a.rpy", "line": 1, "type": "cd", "orig": "Tomori is here"}]
        cfg = {"max_retries": 0, "temperature": 0.2}
        with mock.patch.object(autotranslate, "call_api", return_value="她在这儿"):
            res = autotranslate._translate_batch(cfg, "sys", batch, gloss, 1, 1)
        self.assertEqual(res["warned"], 0)
        self.assertEqual(res["success"], 1)
        self.assertEqual(res["entries"][0]["status"], "done")
        self.assertTrue(any("[术语复核]" in s for s in res["summary"]))


class TestPlainTextPipeline(unittest.TestCase):
    """纯文本管线：模型只写译文行，脚本管术语提示、行对齐与变量/标签还原。"""

    def _cfg(self, **kw):
        base = {"max_retries": 0, "temperature": 0.2, "request_timeout": 5, "batch_chars": 500}
        base.update(kw)
        return base

    def test_plain_is_default_and_restores_tags(self):
        batch = [{"file": "a.rpy", "line": 1, "type": "tb", "orig": "It was {b}good{/b} for [name]"}]
        captured = {}

        def fake_api(_cfg, sys_p, user_c):
            captured["sys"] = sys_p
            captured["user"] = user_c
            return "这对 {{P1}} 来说{b}很好{/b}"

        with mock.patch.object(autotranslate, "call_api", side_effect=fake_api):
            res = autotranslate._translate_batch(self._cfg(), "SYS", batch, {}, 1, 1)
        self.assertNotIn('"id"', captured["user"])
        self.assertIn("{b}good{/b}", captured["user"])  # {...} 标签原样进正文
        self.assertIn("{{P1}}", captured["user"])  # [name] 变量换占位
        self.assertNotIn("[name]", captured["user"])
        self.assertEqual(captured["sys"], "SYS")
        self.assertEqual(res["success"], 1)
        self.assertEqual(res["entries"][0]["trans"], "这对 [name] 来说{b}很好{/b}")
        self.assertEqual(res["entries"][0]["status"], "done")

    def test_term_hint_only_when_matched_and_no_source_rewrite(self):
        gloss = {"Tomori": "灯里", "Kosei": "幸成", "Alice": "保留原文"}
        seen = []

        def fake_api(_cfg, sys_p, user_c):
            seen.append((sys_p, user_c))
            return "\n".join("译文" for _ in user_c.splitlines())

        b1 = [{"file": "a.rpy", "line": 1, "type": "tb", "orig": "Tomori met Alice"}]
        b2 = [{"file": "a.rpy", "line": 2, "type": "tb", "orig": "Nobody here"}]
        b3 = [{"file": "a.rpy", "line": 3, "type": "tb", "orig": "Kosei smiled"}]
        with mock.patch.object(autotranslate, "call_api", side_effect=fake_api):
            autotranslate._translate_batch(self._cfg(), "BASE_SYS", b1, gloss, 1, 3)
            autotranslate._translate_batch(self._cfg(), "BASE_SYS", b2, gloss, 2, 3)
            autotranslate._translate_batch(self._cfg(), "BASE_SYS", b3, gloss, 3, 3)

        sys1, user1 = seen[0]
        self.assertIn("Tomori", user1)
        self.assertNotIn("灯里", user1)  # 绝不把中文硬替换进源文
        self.assertIn("Tomori → 灯里", sys1)
        self.assertIn("Alice", sys1)
        self.assertIn("保留原文", sys1)
        self.assertNotIn("Kosei", sys1)  # 本批没出现的词不提示

        sys2, _ = seen[1]
        self.assertEqual(sys2, "BASE_SYS")  # 本批零命中：一字不加

        sys3, _ = seen[2]
        self.assertIn("Kosei → 幸成", sys3)
        self.assertNotIn("Tomori", sys3)

    def test_escaped_quote_turned_curly_quote_not_warned(self):
        orig = r'I asked "Really?" and she said \"fashionable\"'
        trans = '我问“真的吗？”她说“时尚”'
        self.assertEqual(autotranslate.validate_translation(orig, trans), [])
        # 真标签丢失仍照常报，不被弯引号豁免掩盖
        bad = autotranslate.validate_translation(r'{b}Say \"hi\"{/b}', '说“嗨”')
        self.assertTrue(any("{b}" in i for i in bad))

    def test_optional_and_pacing_tags_relaxed_but_strikethrough_strict(self):
        # 节奏标签与斜体标签舍弃或增减不判 warn（{s} 保留）
        orig = r"{i}Wait{/i}{w=0.5} here, [name]{s}God{/s}"
        self.assertEqual(
            autotranslate.validate_translation(orig, r"等等，[name]{s}神{/s}"),
            [],
        )
        # {s} 删除线承载“划掉重说”语义，丢失仍报；{b} 粗体也仍严格
        issues = autotranslate.validate_translation(orig, r"{i}等等{/i}[name]")
        self.assertTrue(any("s}" in i for i in issues), issues)
        self.assertTrue(
            autotranslate.validate_translation(r"{b}Hi{/b}", "嗨")
        )
        # 译文自身未闭合/交叉嵌套仍被结构检查抓到
        bad = autotranslate.validate_translation("hi", r"{i}嗨{/b}")
        self.assertTrue(any("标签结构错误" in i for i in bad), bad)

    def test_integrity_and_tlcheck_align_on_optional_tags_and_source_kana(self):
        # integrity：丢掉完整 {i} 与 {w} 不再算 LOST_TAG；{s} 丢失照旧报错
        self.assertEqual(integrity.check_pair("{i}Hi{/i}{w}", "嗨", 1, "a.rpy"), [])
        # 原文无 {i}、译文多加 {i}（旧_tags 为空时也不能漏删 new_tags）同样豁免
        self.assertEqual(integrity.check_pair("She said balls.", "她{i}说{/i}球了", 1, "a.rpy"), [])
        types = [
            e["type"]
            for e in integrity.check_pair("{s}God{/s}", "上帝", 1, "a.rpy")
        ]
        self.assertIn("LOST_TAG", types)

        # tlcheck：次要标签新旧不一致豁免；原文自带的 あいつ 不算假名残片；新冒出的假名仍报
        def tl_types(old, new):
            issues = []
            tl_check.compare(old, new, "t:1", issues)
            return [typ for _, _, typ, _ in issues]

        self.assertEqual(
            tl_types("Like {i}this{/i}{w=0.5}, right?", "比如这样，对吧？"), []
        )
        self.assertIn("{}标签新旧不一致", tl_types("for {s}God{/s}", "为了上帝"))
        font_old = "Hey, {font=fonts/mikachan.otf}あいつ{/font}."
        font_new = "嘿，{font=fonts/mikachan.otf}あいつ{/font}。"
        self.assertNotIn("残留日文假名", tl_types(font_old, font_new))
        self.assertIn("残留日文假名", tl_types("No way.", "不会吧，そりゃ。"))

    def test_bracket_placeholder_variants_restored(self):
        pmap = {"P1": "[c_mc_name]", "P2": r"\n"}
        norm = autotranslate.normalize_placeholders(
            r"嗨 [P1]，\n下一行[2] 外加幻觉[P9] 与正文序号[9]", pmap
        )
        restored = autotranslate.restore_rpy_tags(norm, pmap)
        self.assertIn("[c_mc_name]", restored)
        self.assertIn(r"\n", restored)
        self.assertNotIn("P9", restored)
        self.assertIn("[9]", restored)
        clean_line = restored.replace(" 外加幻觉 与正文序号[9]", "")
        self.assertEqual(
            autotranslate.validate_translation(r"嗨 [c_mc_name]，\n下一行\n", clean_line),
            [],
        )

    def test_unknown_placeholder_stripped_even_when_map_empty(self):
        norm = autotranslate.normalize_placeholders("你好 {{P1}} 世界 {p9}", {})
        self.assertNotIn("P1", norm)
        self.assertNotIn("P9", norm)
        # pmap 有的占位照常保留并规范成双花括号
        norm2 = autotranslate.normalize_placeholders("{p1}来了 {{P2}}", {"P1": "[name]"})
        self.assertEqual(norm2, "{{P1}}来了 ")

    def test_ellipsis_normalized_when_cjk(self):
        batch = [{"file": "a.rpy", "line": 1, "type": "tb", "orig": "Wait... what?"}]
        with mock.patch.object(autotranslate, "call_api", return_value="等等... 什么？"):
            res = autotranslate._translate_batch(self._cfg(), "SYS", batch, {}, 1, 1)
        self.assertEqual(res["entries"][0]["trans"], "等等…… 什么？")
        self.assertEqual(res["entries"][0]["status"], "done")

    def test_collect_retranslate_includes_nonempty_and_finds_targets(self):
        with tempfile.TemporaryDirectory() as d:
            rpy = os.path.join(d, "ch1.rpy")
            with open(rpy, "w", encoding="utf-8") as f:
                f.write(
                    'translate schinese start_1:\n\n'
                    '    # c_saki "Give it back, Yokubo!"\n'
                    '    c_saki "还给我，Yokubo！"\n\n'
                    'translate schinese strings:\n\n'
                    '    old "Brightness"\n'
                    '    new "亮度"\n'
                )
            items = autotranslate.collect_retranslate(d)
            self.assertEqual(len(items), 2)
            self.assertEqual(items[0]["type"], "cd")
            self.assertEqual(items[0]["char"], "c_saki")
            self.assertEqual(items[1]["type"], "on")
            with open(rpy, encoding="utf-8") as f:
                lines = f.read().splitlines()
            for e in items:
                target, _lit = autotranslate.find_target_line(lines, e, allow_nonempty=True)
                self.assertGreaterEqual(target, 0)
                self.assertEqual(
                    autotranslate.find_target_line(lines, e, allow_nonempty=False)[0], -1)

    def test_call_api_sends_reasoning_effort_none(self):
        import io
        fake_resp = io.BytesIO(json.dumps(
            {"choices": [{"message": {"content": "好"}}]}).encode("utf-8"))
        fake_resp.__enter__ = lambda s: s
        fake_resp.__exit__ = mock.Mock(return_value=False)
        seen_bodies = []

        def fake_urlopen(req, timeout=120):
            seen_bodies.append(json.loads(req.data.decode("utf-8")))
            return fake_resp

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            out = autotranslate.call_api(
                {"api_url": "http://127.0.0.1:1234/v1/chat/completions",
                 "model": "m", "temperature": 0.2, "reasoning_effort": "none"},
                "sys", "hi")
        self.assertEqual(out, "好")
        self.assertEqual(seen_bodies[0].get("reasoning_effort"), "none")

    def test_line_mismatch_bisects_without_shift(self):
        batch = [
            {"file": "a.rpy", "line": i + 1, "type": "tb", "orig": s}
            for i, s in enumerate(["One", "Two", "Three", "Four"])
        ]
        mapping = {"One": "一", "Two": "二", "Three": "三", "Four": "四"}

        def fake_api(_cfg, _sys, user_c):
            lines = user_c.splitlines()
            if len(lines) == 4:
                return "一\n二"  # 整批合并成 2 行，触发二分
            return "\n".join(mapping[x] for x in lines)

        with mock.patch.object(autotranslate, "call_api", side_effect=fake_api):
            res = autotranslate._translate_batch(self._cfg(), "SYS", batch, {}, 1, 1)
        self.assertEqual(res["success"], 4)
        self.assertEqual(res["failed"], 0)
        self.assertEqual([e["trans"] for e in res["entries"]], ["一", "二", "三", "四"])

    def test_code_block_numbering_and_loose_placeholders(self):
        batch = [
            {"file": "a.rpy", "line": 1, "type": "tb", "orig": "{i}A{/i} [name]"},
            {"file": "a.rpy", "line": 2, "type": "tb", "orig": "B"},
        ]
        raw = "```text\n1. {i}你好{/i}{P1}\n2、再见\n```"
        with mock.patch.object(autotranslate, "call_api", return_value=raw):
            res = autotranslate._translate_batch(self._cfg(), "SYS", batch, {}, 1, 1)
        self.assertEqual(res["success"], 2)
        self.assertEqual([e["trans"] for e in res["entries"]], ["{i}你好{/i}[name]", "再见"])

    def test_network_error_no_bisect_and_retry_warn_keeps_old_cache(self):
        # 1) 网络异常不二分放大请求
        batch = [
            {"file": "a.rpy", "line": i, "type": "tb", "orig": f"Line {i}"}
            for i in range(4)
        ]
        with mock.patch.object(
            autotranslate, "call_api",
            side_effect=autotranslate.ApiNetworkError("down"),
        ) as api, mock.patch.object(autotranslate.time, "sleep"):
            res = autotranslate._translate_batch(
                self._cfg(max_retries=2), "SYS", batch, {}, 1, 1
            )
        self.assertEqual(api.call_count, 3)  # max_retries + 1，不二分翻倍
        self.assertEqual(res["failed"], 4)

        # 2) --retry warn：warn 已回填进 .rpy（new 非空）也能重翻；网络失败不覆盖旧 warn 译文
        with tempfile.TemporaryDirectory() as tmp:
            rpy = os.path.join(tmp, "test.rpy")
            with open(rpy, "w", encoding="utf-8") as f:
                f.write(
                    "translate schinese t_abc001:\n"
                    '    # e "Hello [name]"\n'
                    '    e "旧译文" with dissolve\n'
                )
            target = {"file": "test.rpy", "line": 2, "type": "cd", "char": "e", "orig": "Hello [name]"}
            warn_entry = {
                **target, "trans": "{b}旧的警告译文", "status": "warn",
            }
            cache = {"tl_dir": os.path.abspath(tmp), "entries": [warn_entry]}
            autotranslate.save_cache(tmp, cache)

            def _make_args(retry_mode):
                return autotranslate.argparse.Namespace(
                    tl_dir=tmp, api_url="http://127.0.0.1:1/v1/chat/completions",
                    api_key=None, model="m", max_chars=None,
                    skip_same=False, retry=retry_mode, temperature=None,
                    glossary=None, source_language=None, target_language=None,
                    workers=1,
                )

            with mock.patch.object(
                autotranslate, "call_api",
                side_effect=autotranslate.ApiNetworkError("down"),
            ), mock.patch.object(autotranslate.time, "sleep"):
                autotranslate.cmd_translate(_make_args("warn"))

            after = autotranslate.load_cache(tmp)["entries"]
            same_key = [e for e in after if autotranslate.entry_key(e) == autotranslate.entry_key(target)]
            self.assertEqual(len(same_key), 1)  # 无重复 key
            self.assertEqual(same_key[0]["status"], "warn")
            self.assertEqual(same_key[0]["trans"], "{b}旧的警告译文")

            # 3) --retry all 清缓存后重跑；网络失败也保留原 warn（不被空译文覆盖）
            with mock.patch.object(
                autotranslate, "call_api",
                side_effect=autotranslate.ApiNetworkError("down"),
            ), mock.patch.object(autotranslate.time, "sleep"):
                autotranslate.cmd_translate(_make_args("all"))
            after_all = autotranslate.load_cache(tmp)["entries"]
            self.assertTrue(all(e["status"] != "done" for e in after_all))


class TestEscapeForRpy(unittest.TestCase):
    def test_plain_text(self):
        self.assertEqual(autotranslate.escape_for_rpy("hello"), "hello")

    def test_quotes(self):
        self.assertEqual(autotranslate.escape_for_rpy('say "hi"'), 'say \\"hi\\"')

    def test_backslash(self):
        self.assertEqual(autotranslate.escape_for_rpy("a\\b"), "a\\\\b")

    def test_newline(self):
        self.assertEqual(autotranslate.escape_for_rpy("line1\nline2"), "line1\\nline2")


# ============================================================================
# 共享语法解析、完整性检测与安全回填回归测试
# ============================================================================


class TestRpySyntax(unittest.TestCase):
    def test_arbitrary_speaker_and_escaped_quote(self):
        lines = [
            r'    # e "He said \"hi\""',
            r'    e "他说\"喂\""',
        ]
        pairs = list(rpy_syntax.iter_translation_pairs(lines))
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].kind, "cd")
        self.assertEqual(pairs[0].original_speaker, "e")
        self.assertEqual(pairs[0].translated_speaker, "e")
        self.assertEqual(pairs[0].original, 'He said "hi"')
        self.assertEqual(pairs[0].translated, '他说"喂"')

    def test_single_quoted_old_new(self):
        lines = [r"    old 'It\'s ready'", r"    new '准备好了'"]
        pairs = list(rpy_syntax.iter_translation_pairs(lines))
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].kind, "on")
        self.assertEqual(pairs[0].original, "It's ready")
        self.assertEqual(pairs[0].translated, "准备好了")

    def test_single_quote_replacement_preserves_quote_style(self):
        line = r"    new 'It\'s ready'"
        literal = rpy_syntax.parse_new_line(line)
        self.assertIsNotNone(literal)
        replaced = rpy_syntax.replace_literal_content(line, literal, "已准备好")
        self.assertEqual(replaced, "    new '已准备好'")
        line = r"    new 'Quote: \"hi\"'"
        literal = rpy_syntax.parse_new_line(line)
        replaced = rpy_syntax.replace_literal_content(line, literal, '引号："嗨"')
        self.assertEqual(replaced, "    new '引号：\"嗨\"'")

    def test_missing_target_is_reported(self):
        pairs = list(rpy_syntax.iter_translation_pairs(['    # e "Hello"']))
        self.assertEqual(len(pairs), 1)
        self.assertIsNone(pairs[0].translated)
        self.assertIsNone(pairs[0].translated_line)

    def test_target_preserves_say_attributes(self):
        lines = ['    # e "Hello"', '    e "" with dissolve']
        entry = {"line": 1, "type": "cd", "char": "e", "orig": "Hello"}
        target, literal = autotranslate.find_target_line(lines, entry)
        self.assertEqual(target, 1)
        replaced = autotranslate.replace_literal_content(lines[target], literal, "你好")
        self.assertEqual(replaced, '    e "你好" with dissolve')

    def test_stale_anchor_is_rejected(self):
        lines = ['    # e "Changed original"', '    e ""']
        entry = {"line": 1, "type": "cd", "char": "e", "orig": "Hello"}
        self.assertFalse(autotranslate.entry_anchor_matches(lines, entry))
        self.assertEqual(autotranslate.find_target_line(lines, entry)[0], -1)

    def test_safe_project_path_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as base:
            inside = autotranslate.safe_project_path(base, "chapters/a.rpy")
            self.assertIsNotNone(inside)
            self.assertIsNone(autotranslate.safe_project_path(base, "../outside.rpy"))
            self.assertIsNone(autotranslate.safe_project_path(base, base + "/abs.rpy"))


class TestNameboxSynchronizer(unittest.TestCase):
    @staticmethod
    def _load_sync():
        import importlib.util

        path = os.path.join(_TRANSLATE, "sync_namebox_translation.py")
        spec = importlib.util.spec_from_file_location("sync_namebox_translation", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_empty_existing_name_is_updated_not_duplicated(self):
        sync = self._load_sync()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "strings.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(
                    'translate schinese strings:\n\n    old "Hina"\n    new ""\n'
                )
            count = sync.append_translations(
                path,
                [("game/characters.rpy", 10, "Hina", "雏")],
                "schinese",
            )
            self.assertEqual(count, 1)
            with open(path, encoding="utf-8") as stream:
                content = stream.read()
            self.assertEqual(content.count('old "Hina"'), 1)
            self.assertIn('new "雏"', content)
            self.assertTrue(os.path.isfile(path + ".bak"))

    def test_new_name_is_escaped(self):
        sync = self._load_sync()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "strings.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write('translate schinese strings:\n\n    new "Ready"\n')
            count = sync.append_translations(
                path,
                [("game/characters.rpy", 10, 'A"Name', '译"名')],
                "schinese",
            )
            self.assertEqual(count, 1)
            with open(path, encoding="utf-8") as stream:
                content = stream.read()
            self.assertIn(r'old "A\"Name"', content)
            self.assertIn(r'new "译\"名"', content)

    def test_glossary_notes_carry_keep_english_marker(self):
        """「可保留英文」在备注列里，是名字栏的语义指令，必须能读出来。"""
        sync = self._load_sync()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "g.json")
            with open(path, "w", encoding="utf-8") as stream:
                json.dump(
                    [
                        {"原文": "NOT ME", "译文": "不是我", "备注": "可保留英文"},
                        {"原文": "Eri", "译文": "绘里"},
                    ],
                    stream,
                    ensure_ascii=False,
                )
            mapping, notes = sync.load_glossary_with_notes(path)
            self.assertEqual(mapping, {"NOT ME": "不是我", "Eri": "绘里"})
            self.assertEqual(notes, {"NOT ME": "可保留英文"})
            self.assertIn("保留英文", sync.KEEP_ENGLISH_MARKERS)

    def test_build_target_value_keeps_color_tag(self):
        """译名必须塞回标签骨架，否则名字栏掉色。"""
        sync = self._load_sync()
        self.assertEqual(
            sync.build_target_value("{color=#0f37f2}Niwa{/color}", "丹羽"),
            "{color=#0f37f2}丹羽{/color}",
        )
        self.assertEqual(sync.build_target_value("Iito", "饭户"), "饭户")
        self.assertIsNone(sync.build_target_value("{b}Fox{/b} the Fox", "狐狸"))

    def test_write_namebox_file_creates_new_file_without_backup(self):
        """首次生成没有原件可备；ensure_bak 是 fail-closed 的，不能照搬。"""
        sync = self._load_sync()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "zz_namebox.rpy")
            count = sync.write_namebox_file(
                path,
                [
                    (
                        "script.rpy",
                        3,
                        "{color=#0f37f2}Niwa{/color}",
                        "{color=#0f37f2}丹羽{/color}",
                    )
                ],
                "schinese",
            )
            self.assertEqual(count, 1)
            with open(path, encoding="utf-8") as stream:
                content = stream.read()
            self.assertIn('old "{color=#0f37f2}Niwa{/color}"', content)
            self.assertIn('new "{color=#0f37f2}丹羽{/color}"', content)
            self.assertFalse(os.path.isfile(path + ".bak"))


class TestSourcePatchSafety(unittest.TestCase):
    @staticmethod
    def _load_patcher():
        import importlib.util

        path = os.path.join(_TRANSLATE, "patch_renpy_say.py")
        spec = importlib.util.spec_from_file_location("patch_renpy_say", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_non_source_files_are_never_rewritten(self):
        patcher = self._load_patcher()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "asset.png")
            data = b"Hello\x00binary"
            with open(path, "wb") as stream:
                stream.write(data)
            matched, missed = patcher.process_file(
                path,
                [("asset.png", "Hello", "你好")],
                dry_run=False,
            )
            self.assertEqual((matched, missed), (0, 0))
            with open(path, "rb") as stream:
                self.assertEqual(stream.read(), data)

    def test_source_replacement_is_atomic_and_backed_up(self):
        patcher = self._load_patcher()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "script.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write('renpy.say(None, "Hello")\n')
            matched, missed = patcher.process_file(
                path,
                [("script.rpy", '"Hello"', '"你好"')],
                dry_run=False,
            )
            self.assertEqual((matched, missed), (1, 0))
            with open(path, encoding="utf-8") as stream:
                self.assertIn('"你好"', stream.read())
            with open(path + ".bak", encoding="utf-8") as stream:
                self.assertIn('"Hello"', stream.read())


class TestMissingTagFixer(unittest.TestCase):
    @staticmethod
    def _load_fixer():
        import importlib.util

        path = os.path.join(_TRANSLATE, "fix_missing_tags.py")
        spec = importlib.util.spec_from_file_location("fix_missing_tags", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_arbitrary_speaker_is_parsed_and_fixed(self):
        fixer = self._load_fixer()
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "test.rpy")
            content = '    # mmc "{i}really{/i} important"\n    mmc "真的重要"\n'
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(content)
            with open(path, encoding="utf-8") as stream:
                lines = stream.readlines()
            issues = fixer.extract_tag_issues(lines, path, "test.rpy")
            self.assertEqual(len(issues), 1)
            category, new_cn, _confidence = fixer.classify_and_fix(issues[0])
            self.assertEqual(category, "D_i_mapped")
            self.assertEqual(new_cn, "{i}真的{/i}重要")
            fixes, manual = fixer.apply_fixes(issues, tmp, dry_run=False)
            self.assertEqual(len(fixes), 1)
            self.assertEqual(manual, [])
            with open(path, encoding="utf-8") as stream:
                self.assertIn('mmc "{i}真的{/i}重要"', stream.read())
            self.assertTrue(os.path.isfile(path + ".bak"))

    @staticmethod
    def _bare_issue(rel="chapters/ch1.rpy", line=2797, cn="看到它", en="{i}see{/i} it"):
        return {
            "file": rel, "line": line, "cn": cn, "en": en,
            "missing_tags": ["i"], "has_html": False,
            "italic_contents": [], "s_contents": [],
        }

    def test_no_builtin_project_line_overrides(self):
        fixer = self._load_fixer()
        category, _, _ = fixer.classify_and_fix(self._bare_issue())
        self.assertEqual(category, "Z_manual")
        custom = {("chapters/ch1.rpy", 2797): [("看到", "{i}看到{/i}")]}
        category, new_cn, _ = fixer.classify_and_fix(
            self._bare_issue(), overrides=custom
        )
        self.assertEqual(category, "F_override")
        self.assertEqual(new_cn, "{i}看到{/i}它")

    def test_load_overrides_json_normalizes_separators(self):
        fixer = self._load_fixer()
        with tempfile.TemporaryDirectory() as tmp:
            cfg = os.path.join(tmp, "overrides.json")
            with open(cfg, "w", encoding="utf-8") as stream:
                json.dump({"chapters\\ch1.rpy:2797": [["看到", "{i}看到{/i}"]]}, stream)
            loaded = fixer.load_overrides(cfg)
            category, new_cn, _ = fixer.classify_and_fix(
                self._bare_issue(rel="chapters/ch1.rpy"), overrides=loaded
            )
            self.assertEqual(category, "F_override")
            self.assertEqual(new_cn, "{i}看到{/i}它")


class TestUnrpycBridge(unittest.TestCase):
    @staticmethod
    def _load_bridge():
        import importlib.util

        path = os.path.join(_TOOLS, "unrpyc.py")
        spec = importlib.util.spec_from_file_location("unrpyc_bridge", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_pending_filter_skips_existing_rpy(self):
        bridge = self._load_bridge()
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("a.rpyc", "a.rpy", "b.rpyc"):
                with open(os.path.join(tmp, name), "wb") as stream:
                    stream.write(b"x")
            pending, skipped = bridge.pending_rpyc_files(tmp)
            self.assertEqual([os.path.basename(p) for p in pending], ["b.rpyc"])
            self.assertEqual(skipped, 1)
            pending_all, skipped_all = bridge.pending_rpyc_files(tmp, clobber=True)
            self.assertEqual(len(pending_all), 2)
            self.assertEqual(skipped_all, 0)

    def test_pending_skips_tl_and_cache_by_default(self):
        bridge = self._load_bridge()
        with tempfile.TemporaryDirectory() as tmp:
            for rel in ("tl/schinese/a.rpyc", "cache/b.rpyc", "saves/c.rpyc", "sub/d.rpyc"):
                full = os.path.join(tmp, rel.replace("/", os.sep))
                os.makedirs(os.path.dirname(full), exist_ok=True)
                with open(full, "wb") as stream:
                    stream.write(b"x")
            pending, _ = bridge.pending_rpyc_files(tmp)
            self.assertEqual([os.path.basename(p) for p in pending], ["d.rpyc"])
            all_pending, _ = bridge.pending_rpyc_files(tmp, include_tl=True)
            self.assertEqual(sorted(os.path.basename(p) for p in all_pending), ["a.rpyc", "d.rpyc"])

    def test_build_commands_keep_in_place_and_batch(self):
        bridge = self._load_bridge()
        files = [f"f{i}.rpyc" for i in range(3)]
        rpyc_cmds = bridge.build_commands(
            "rpycdec", "rpycdec.exe", files, rpycdec_subcmd=("rpyc", "decompile"), batch_size=2
        )
        self.assertEqual(len(rpyc_cmds), 2)
        self.assertEqual(rpyc_cmds[0], ["rpycdec.exe", "rpyc", "decompile", "f0.rpyc", "f1.rpyc"])
        self.assertNotIn("-o", rpyc_cmds[0])
        unp_cmds = bridge.build_commands("unrpyc", "C:/u/unrpyc.py", files[:1], clobber=True)
        self.assertEqual(unp_cmds[0], [sys.executable, "C:/u/unrpyc.py", "f0.rpyc", "-c"])

    def test_missing_backend_never_downloads_and_returns_2(self):
        bridge = self._load_bridge()
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(bridge.shutil, "which", return_value=None):
                rc = bridge.main([tmp, "--backend", "rpycdec"])
            self.assertEqual(rc, 2)
            self.assertFalse(os.path.exists(os.path.join(_TOOLS, "_unrpyc_src")))


class TestImprovedScanningAndIntegrity(unittest.TestCase):
    def test_scan_arbitrary_speaker_name(self):
        content = 'translate schinese block:\n    # mmc "Hello"\n    mmc ""\n'
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "test.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(content)
            items = check_untranslated.scan_file(path, strict=True)
            self.assertEqual(len(items), 1)
            self.assertEqual(items[0]["type"], "cd")
            self.assertEqual(items[0]["char"], "mmc")

    def test_duplicate_variable_count_is_checked(self):
        errors = integrity.check_pair("[name] and [name]", "你好 [name]", 1, "test.rpy")
        self.assertIn("LOST_VAR", [error["type"] for error in errors])

    def test_repeated_tag_count_is_checked(self):
        errors = integrity.check_pair(
            "{b}one{/b} {b}two{/b}", "{b}中文{/b}", 1, "test.rpy"
        )
        self.assertIn("LOST_TAG", [error["type"] for error in errors])

    def test_changed_tag_parameter_is_reported(self):
        errors = integrity.check_pair(
            "{color=#fff}text{/color}", "{color=#000}文本{/color}", 1, "test.rpy"
        )
        self.assertIn("EXTRA_TAG", [error["type"] for error in errors])

    def test_escaped_brackets_are_not_variables(self):
        errors = integrity.check_pair(
            "[[name]] and {{literal}}", "[[名字]] and {{字面}}", 1, "x.rpy"
        )
        self.assertEqual(errors, [])

    def test_mismatched_tag_nesting(self):
        errors = integrity.check_pair("{b}bold{/b}", "{b}{i}粗体{/b}{/i}", 1, "x.rpy")
        self.assertIn("TAG_MISMATCH", [error["type"] for error in errors])

    def test_standard_and_custom_paired_tags(self):
        cases = [
            ("{font=foo.ttf}文字{/font}", "{font=foo.ttf}文本{/font}"),
            ("{cps=2}...{/cps}", "{cps=2}……{/cps}"),
            ("{glitch}text{/glitch}", "{glitch}文本{/glitch}"),
        ]
        for original, translated in cases:
            with self.subTest(original=original):
                self.assertEqual(
                    integrity.check_pair(original, translated, 1, "x.rpy"), []
                )
                self.assertEqual(
                    autotranslate.validate_translation(original, translated), []
                )

    def test_check_file_arbitrary_speaker_and_missing_target(self):
        content = (
            "translate schinese one:\n"
            '    # mmc "Hello [name!t]"\n'
            '    mmc "你好"\n'
            "\n"
            "translate schinese two:\n"
            '    # e "Missing target"\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "test.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(content)
            types = [error["type"] for error in integrity.check_file(path, "test.rpy")]
            self.assertIn("LOST_VAR", types)
            self.assertIn("COUNT_MISMATCH", types)

    def test_speaker_mismatch(self):
        content = '    # e "Hello"\n    c_mc "你好"\n'
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "test.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write(content)
            types = [error["type"] for error in integrity.check_file(path, "test.rpy")]
            self.assertIn("SPEAKER_MISMATCH", types)


class TestProtectionAndJsonApply(unittest.TestCase):
    def test_escape_tokens_round_trip(self):
        original = r"C:\games\file [[name]] {{literal}}"
        protected, mapping = autotranslate.protect_rpy_tags(original)
        self.assertNotIn("[[name]]", protected)
        self.assertNotIn("{{literal}}", protected)
        self.assertEqual(autotranslate.restore_rpy_tags(protected, mapping), original)
        self.assertEqual(autotranslate.validate_translation(original, original), [])

    def test_complex_renpy_interpolation_round_trip(self):
        original = "值 [player.names[0]] / [score / max_score:.1%] / [mood!t]"
        protected, mapping = autotranslate.protect_rpy_tags(original)
        self.assertNotIn("[player.names[0]]", protected)
        self.assertNotIn("[score / max_score:.1%]", protected)
        self.assertNotIn("[mood!t]", protected)
        self.assertEqual(autotranslate.restore_rpy_tags(protected, mapping), original)
        self.assertEqual(autotranslate.validate_translation(original, original), [])

    def test_complex_interpolation_loss_is_detected(self):
        errors = integrity.check_pair("Name [player.names[0]]", "名字", 1, "test.rpy")
        self.assertIn("LOST_VAR", [error["type"] for error in errors])

    def test_bracket_in_tag_parameter_is_not_interpolation(self):
        original = "{a=[url]}documentation{/a}"
        self.assertEqual(integrity.check_pair(original, original, 1, "x.rpy"), [])
        protected, mapping = autotranslate.protect_rpy_tags(original)
        # {...} 标签连同内部参数原样保留，不拆出 [url]
        self.assertEqual(protected, original)
        self.assertEqual(autotranslate.restore_rpy_tags(protected, mapping), original)

    def _write_fixture(self, tmp, target='    e "" with dissolve'):
        path = os.path.join(tmp, "test.rpy")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write('    # e "Hello [name!t]"\n' + target + "\n")
        return path

    def test_json_apply_is_anchor_checked_and_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_fixture(tmp)
            json_path = os.path.join(tmp, "translations.json")
            with open(json_path, "w", encoding="utf-8") as stream:
                json.dump(
                    [
                        {
                            "file": "test.rpy",
                            "line": 1,
                            "type": "cd",
                            "char": "e",
                            "orig": "Hello [name!t]",
                            "trans": "你好 [name!t]",
                        }
                    ],
                    stream,
                    ensure_ascii=False,
                )
            rc = autotranslate._apply_from_json(tmp, json_path)
            self.assertEqual(rc, 0)
            with open(os.path.join(tmp, "test.rpy"), encoding="utf-8") as stream:
                updated = stream.read()
            self.assertIn('e "你好 [name!t]" with dissolve', updated)
            self.assertTrue(os.path.isfile(os.path.join(tmp, "test.rpy.bak")))

    def test_json_apply_preserves_crlf(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write_fixture(tmp)
            with open(path, "rb+") as stream:
                data = stream.read().replace(b"\n", b"\r\n")
                stream.seek(0)
                stream.write(data)
                stream.truncate()
            json_path = os.path.join(tmp, "translations.json")
            with open(json_path, "w", encoding="utf-8") as stream:
                json.dump(
                    [
                        {
                            "file": "test.rpy",
                            "line": 1,
                            "type": "cd",
                            "char": "e",
                            "orig": "Hello [name!t]",
                            "trans": "你好 [name!t]",
                        }
                    ],
                    stream,
                    ensure_ascii=False,
                )
            self.assertEqual(autotranslate._apply_from_json(tmp, json_path), 0)
            with open(path, "rb") as stream:
                data = stream.read()
            self.assertIn(b"\r\n", data)
            self.assertEqual(data.replace(b"\r\n", b"").find(b"\n"), -1)

    def test_json_apply_does_not_overwrite_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_fixture(tmp, '    e "Old translation" with dissolve')
            json_path = os.path.join(tmp, "translations.json")
            with open(json_path, "w", encoding="utf-8") as stream:
                json.dump(
                    [
                        {
                            "file": "test.rpy",
                            "line": 1,
                            "type": "cd",
                            "char": "e",
                            "orig": "Hello [name!t]",
                            "trans": "你好 [name!t]",
                        }
                    ],
                    stream,
                    ensure_ascii=False,
                )
            rc = autotranslate._apply_from_json(tmp, json_path)
            self.assertEqual(rc, 1)
            with open(os.path.join(tmp, "test.rpy"), encoding="utf-8") as stream:
                self.assertIn("Old translation", stream.read())

            rc = autotranslate._apply_from_json(tmp, json_path, overwrite=True)
            self.assertEqual(rc, 0)
            with open(os.path.join(tmp, "test.rpy"), encoding="utf-8") as stream:
                self.assertIn("你好 [name!t]", stream.read())


class TestAtomicWrite(unittest.TestCase):
    def test_backup_is_created_once_and_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "script.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write("original\n")
            atomic_write_text(path, "first\n", backup=True)
            self.assertEqual(
                autotranslate.atomic_write_text(path, "second\n", backup=True), None
            )
            with open(path, encoding="utf-8") as stream:
                self.assertEqual(stream.read(), "second\n")
            with open(path + ".bak", encoding="utf-8") as stream:
                self.assertEqual(stream.read(), "original\n")

    def test_crlf_input_is_not_doubled(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "script.rpy")
            with open(path, "wb") as stream:
                stream.write(b"one\r\ntwo\r\n")
            atomic_write_text(
                path,
                "one\r\ntwo\r\n",
                backup=False,
                newline="\r\n",
            )
            with open(path, "rb") as stream:
                data = stream.read()
            self.assertEqual(data, b"one\r\ntwo\r\n")
            self.assertNotIn(b"\r\r\n", data)

    def test_invalid_backup_path_blocks_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "script.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write("original\n")
            os.mkdir(path + ".bak")
            with self.assertRaises(OSError):
                atomic_write_text(path, "must-not-write\n", backup=True)
            with open(path, encoding="utf-8") as stream:
                self.assertEqual(stream.read(), "original\n")

    def test_backup_failure_blocks_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "script.rpy")
            with open(path, "w", encoding="utf-8") as stream:
                stream.write("original\n")
            with mock.patch("backup.shutil.copy2", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    create_bak(path)
                with self.assertRaises(OSError):
                    atomic_write_text(path, "must-not-write\n", backup=True)
            with open(path, encoding="utf-8") as stream:
                self.assertEqual(stream.read(), "original\n")


class TestUnifiedCli(unittest.TestCase):
    @staticmethod
    def _load_cli():
        import importlib.util

        path = os.path.join(_TOOLS, "renpy-tools-cli.py")
        spec = importlib.util.spec_from_file_location("renpy_tools_cli", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_child_arguments_are_forwarded_verbatim(self):
        cli = self._load_cli()
        with mock.patch.object(cli, "run_script", return_value=7) as runner:
            rc = cli.main(["integrity", "MyGame", "-l", "schinese"])
        self.assertEqual(rc, 7)
        runner.assert_called_once_with("integrity", ["MyGame", "-l", "schinese"])

    def test_all_returns_failure(self):
        cli = self._load_cli()
        # 批次脚本数随 ALL_GROUP 变化，按实际数量构造返回码，
        # 避免新增检查器后这里的固定列表长度失配（曾因加入 charname 而报 StopIteration）。
        total = len(cli.ALL_GROUP)
        codes = [0] * total
        codes[1] = 1
        with mock.patch.object(cli, "run_script", side_effect=codes):
            rc = cli.main(["all", "MyGame", "-l", "schinese"])
        self.assertEqual(rc, 1)

    def test_all_covers_documented_checks(self):
        """all 必须覆盖 SKILL.md / scripts/README 承诺的检查项。

        回归背景：`all` 曾只跑 CHECK_GROUP + CRASH_GROUP，缺 untranslated /
        integrity / label，用户按文档「缺句先跑 all」却拿不到报告。
        """
        cli = self._load_cli()
        for name in (
            "ui",
            "misuse",
            "func",
            "auto",
            "charname",
            "crash",
            "integrity",
            "label",
            "type",
            "duplicate",
            "button",
            "untranslated",
        ):
            self.assertIn(name, cli.ALL_GROUP)

    def test_all_replaces_project_arg_with_tl_dir_for_untranslated(self):
        """untranslated 吃 tl_dir，all 必须把 <项目> 换算成 <项目>/game/tl/<lang>。

        回归背景：直接透传项目路径会让 untranslated 报「目录不存在」。
        """
        cli = self._load_cli()
        with tempfile.TemporaryDirectory() as proj:
            tl = os.path.join(proj, "game", "tl", "schinese")
            os.makedirs(tl)
            calls = {}

            def fake(name, args, log_path=None, echo=True):
                calls[name] = list(args)
                return 0, ""

            with mock.patch.object(cli, "run_script_captured", side_effect=fake):
                cli.main(["all", proj, "-l", "schinese"])

            self.assertEqual(calls["untranslated"][0], tl)
            # 其余吃项目路径的检查器必须原样拿到项目路径，不能被误换算
            self.assertEqual(calls["ui"][0], proj)
            self.assertEqual(calls["crash"][0], proj)

    def test_all_skips_tl_checks_when_tl_dir_missing(self):
        """没有 game/tl/<lang> 时，翻译侧检查应跳过，而不是各报一次缺目录。"""
        cli = self._load_cli()
        with tempfile.TemporaryDirectory() as proj:
            os.makedirs(os.path.join(proj, "game"))
            calls = []

            def fake(name, args, log_path=None, echo=True):
                calls.append(name)
                return 0, ""

            with mock.patch.object(cli, "run_script_captured", side_effect=fake):
                rc = cli.main(["all", proj, "-l", "schinese"])

            self.assertEqual(rc, 0)
            self.assertNotIn("untranslated", calls)
            self.assertNotIn("integrity", calls)
            self.assertNotIn("charname", calls)
            # 不依赖翻译目录的检查仍要跑
            self.assertIn("ui", calls)
            self.assertIn("crash", calls)
            self.assertIn("label", calls)

    def test_all_follows_custom_language(self):
        """-l 传 japanese 时，tl 目录查找与换算都要跟着换。"""
        cli = self._load_cli()
        with tempfile.TemporaryDirectory() as proj:
            tl = os.path.join(proj, "game", "tl", "japanese")
            os.makedirs(tl)
            calls = {}

            def fake(name, args, log_path=None, echo=True):
                calls[name] = list(args)
                return 0, ""

            with mock.patch.object(cli, "run_script_captured", side_effect=fake):
                cli.main(["all", proj, "-l", "japanese"])

            self.assertEqual(calls["untranslated"][0], tl)


# ============================================================================
# unify_name_translations 测试 (parse_blocks + _replace_name_in_dialogue)
# ============================================================================


class TestParseBlocks(unittest.TestCase):
    def test_dialogue_block(self):
        """c_xxx 对话块"""
        lines = [
            '# c_mc "Hello world"',
            'c_mc "你好世界"',
        ]
        # 需要动态导入，因为模块名含中文
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["en"], 'c_mc "Hello world"')
        self.assertEqual(blocks[0]["cn"], "你好世界")

    def test_narration_block(self):
        """纯叙述块"""
        lines = [
            '# "It was a dark night."',
            '"那是一个黑暗的夜晚。"',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 1)
        self.assertIn("dark night", blocks[0]["en"])
        self.assertEqual(blocks[0]["cn"], "那是一个黑暗的夜晚。")

    def test_old_new_block(self):
        """old/new strings 块"""
        lines = [
            '    old "Save Game"',
            '    new "保存游戏"',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["en"], "Save Game")
        self.assertEqual(blocks[0]["cn"], "保存游戏")

    def test_multiple_blocks(self):
        lines = [
            '# c_a "Hello"',
            'c_a "你好"',
            '# c_b "Goodbye"',
            'c_b "再见"',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 2)

    def test_empty_lines_between(self):
        """注释和译文之间有空行"""
        lines = [
            '# "Hello"',
            "",
            '"你好"',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 1)

    def test_escaped_quote_is_not_truncated(self):
        lines = [
            r'    # c_mc "Tomori said \"hello\""',
            r'    c_mc "秀说\"你好\""',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["en"], r'c_mc "Tomori said \"hello\""')
        self.assertEqual(blocks[0]["cn"], '秀说"你好"')
        new_line, count = unify._replace_name_in_dialogue(lines[1], "秀说", "灯里")
        self.assertEqual(count, 1)
        self.assertEqual(new_line, r'    c_mc "灯里\"你好\""')

    def test_translate_header_skip(self):
        """跳过 translate schinese xxx: 声明行"""
        lines = [
            "translate schinese block_1:",
            "",
            '    # "Hello"',
            '    "你好"',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 1)

    def test_skip_interleaved_comments(self):
        """注释行后紧跟续注释行，不应把续注释当翻译行"""
        lines = [
            "# game/script.rpy:42",
            '    # e "Hello, [name]!"',
            '    e "你好，[name]！"',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 1)
        # 翻译内容应来自 e "..." 行，而非注释行
        self.assertEqual(blocks[0]["cn"], "你好，[name]！")


class TestReplaceNameInDialogue(unittest.TestCase):
    def test_replace_in_speaker_line(self):
        """speaker 简写对话行替换（e "..." / m "..." 等格式）"""
        unify = _import_unify()
        line = '    e "修，你好吗？"'
        new_line, count = unify._replace_name_in_dialogue(line, "修", "秀")
        self.assertEqual(count, 1)
        self.assertIn("秀", new_line)
        self.assertNotIn("修", new_line)
        # 保留 speaker 前缀
        self.assertTrue(new_line.startswith('    e "'))

    def test_replace_in_speaker_line_cjk_boundary(self):
        """speaker 简写行的 CJK 边界保护"""
        unify = _import_unify()
        line = '    m "去休息一下"'
        new_line, count = unify._replace_name_in_dialogue(line, "修", "秀")
        self.assertEqual(count, 0)
        self.assertEqual(new_line, line)

    def test_replace_in_c_xxx_line(self):
        """c_xxx 对话行替换（名字后跟标点，不触发 CJK 边界保护）"""
        unify = _import_unify()
        line = '    c_mc "修，你好"'
        new_line, count = unify._replace_name_in_dialogue(line, "修", "秀")
        self.assertEqual(count, 1)
        self.assertIn("秀", new_line)
        self.assertNotIn("修", new_line)

    def test_replace_in_narration_line(self):
        """叙述行替换（名字后跟标点）"""
        unify = _import_unify()
        line = '    "修走了过来"'
        # "修" 后跟 "走"(CJK)，边界保护触发 -> 不替换
        new_line, count = unify._replace_name_in_dialogue(line, "修", "秀")
        self.assertEqual(count, 0)
        # 改用名字后跟标点的场景
        line2 = '    "修，别走"'
        new_line2, count2 = unify._replace_name_in_dialogue(line2, "修", "秀")
        self.assertEqual(count2, 1)
        self.assertIn("秀", new_line2)

    def test_replace_in_new_line(self):
        """new 译文行替换（名字后跟标点）"""
        unify = _import_unify()
        line = '    new "修的房间"'
        # "修" 后跟 "的"(CJK)，边界保护触发 -> 不替换
        new_line, count = unify._replace_name_in_dialogue(line, "修", "秀")
        self.assertEqual(count, 0)
        # 改用名字后跟标点的场景
        line2 = '    new "修·笔记"'
        new_line2, count2 = unify._replace_name_in_dialogue(line2, "修", "秀")
        self.assertEqual(count2, 1)

    def test_cjk_boundary_protection(self):
        """CJK 边界保护: 修 前后是 CJK 时不替换"""
        unify = _import_unify()
        # "休息" 中 "修" 前无字后有 CJK -> 不替换
        line = '    c_mc "去休息一下"'
        new_line, count = unify._replace_name_in_dialogue(line, "修", "秀")
        self.assertEqual(count, 0)
        self.assertEqual(new_line, line)

    def test_no_match(self):
        """无匹配返回原行"""
        unify = _import_unify()
        line = '    c_mc "你好"'
        new_line, count = unify._replace_name_in_dialogue(line, "修", "秀")
        self.assertEqual(count, 0)
        self.assertEqual(new_line, line)

    def test_non_dialogue_line(self):
        """非对话行不替换"""
        unify = _import_unify()
        line = "translate schinese block_1:"
        new_line, count = unify._replace_name_in_dialogue(line, "修", "秀")
        self.assertEqual(count, 0)
        self.assertEqual(new_line, line)

    def test_first_match_only(self):
        """只替换首次出现（名字后跟标点避免 CJK 边界保护）"""
        unify = _import_unify()
        line = '    c_mc "修修，你好"'
        new_line, count = unify._replace_name_in_dialogue(line, "修修", "秀")
        self.assertEqual(count, 1)

    def test_long_name_no_boundary_check(self):
        """长名 (>2字) 不做 CJK 边界检查"""
        unify = _import_unify()
        line = '    "伊卡里来了"'
        new_line, count = unify._replace_name_in_dialogue(line, "伊卡里", "伊卡莉")
        self.assertEqual(count, 1)
        self.assertIn("伊卡莉", new_line)


# ============================================================================
# TestParseBlocksSourcePath — 源文件路径跳过
# ============================================================================


class TestParseBlocksSourcePath(unittest.TestCase):
    """parse_blocks 必须跳过 # game/xxx.rpy:23 源路径注释行"""

    def test_skip_source_path(self):
        """源路径注释不被当作英文原文"""
        lines = [
            "# game/events/tomori.rpy:23",
            "translate schinese block_1:",
            '    # "And apparently Tomori works here now?"',
            '    "而且显然灯里现在在这里工作？"',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 1)
        self.assertIn("apparently Tomori", blocks[0]["en"])
        self.assertNotIn("game/events", blocks[0]["en"])

    def test_skip_multiple_source_paths(self):
        """连续多个源路径注释都被跳过"""
        lines = [
            "# game/events/nami.rpy:10",
            "translate schinese block_a:",
            '    # "Nami is here."',
            '    "奈美在这里。"',
            "",
            "# game/events/nami.rpy:11",
            "translate schinese block_b:",
            '    # "Nami left."',
            '    "奈美离开了。"',
        ]
        unify = _import_unify()
        blocks = unify.parse_blocks(lines)
        self.assertEqual(len(blocks), 2)
        self.assertIn("Nami is here", blocks[0]["en"])
        self.assertIn("Nami left", blocks[1]["en"])


# ============================================================================
# TestIsNameReference — 角色名引用检测
# ============================================================================


class TestIsNameReference(unittest.TestCase):
    """is_name_reference 的边界情况"""

    def test_match_dialogue(self):
        """英文对话行中的角色名"""
        unify = _import_unify()
        self.assertTrue(
            unify.is_name_reference("And apparently Tomori works here", "Tomori")
        )
        self.assertTrue(unify.is_name_reference("Nami enters the room.", "Nami"))

    def test_no_match_source_path(self):
        """源文件路径中的角色名不匹配"""
        unify = _import_unify()
        self.assertFalse(unify.is_name_reference("game/events/tomori.rpy:23", "Tomori"))
        self.assertFalse(unify.is_name_reference("game/events/nami.rpy:45", "Nami"))

    def test_no_match_speaker_prefix(self):
        """c_tomori 不是 Tomori 的引用（\b 边界保护）"""
        unify = _import_unify()
        self.assertFalse(unify.is_name_reference('c_tomori "Hello"', "Tomori"))
        self.assertFalse(unify.is_name_reference('c_nami "Welcome"', "Nami"))

    def test_ren_not_renpy(self):
        """Ren 不匹配 Ren'Py"""
        unify = _import_unify()
        self.assertFalse(unify.is_name_reference("Ren'Py", "Ren"))

    def test_ren_possessive(self):
        """Ren's（所有格）匹配"""
        unify = _import_unify()
        self.assertTrue(unify.is_name_reference("Ren's room", "Ren"))

    def test_empty_line(self):
        unify = _import_unify()
        self.assertFalse(unify.is_name_reference("", "Tomori"))
        self.assertFalse(unify.is_name_reference(None, "Tomori"))

    def test_case_insensitive(self):
        unify = _import_unify()
        self.assertTrue(unify.is_name_reference("tomori is here", "Tomori"))
        self.assertTrue(unify.is_name_reference("TOMORI!", "Tomori"))


# ============================================================================
# TestStep1Collect — Step 1 收集流程
# ============================================================================


class TestStep1Collect(unittest.TestCase):
    """step1_collect 端到端测试"""

    def test_collect_name_refs(self):
        """收集应记录所有角色名引用，不做分类"""
        import tempfile

        glossary = {"Tomori": "灯里", "Nami": "奈美"}
        lines = [
            "# game/events/test.rpy:1",
            "translate schinese block_1:",
            '    # "Tomori is here."',
            '    "灯里在这里。"',
            "",
            "# game/events/test.rpy:2",
            "translate schinese block_2:",
            '    # "Nami said hello to Tomori."',
            '    "奈美对Tomori说了你好。"',
            "",
            "# game/events/test.rpy:3",
            "translate schinese block_3:",
            '    # "Tomori smiled."',
            '    "她笑了。"',
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tl_dir = os.path.join(tmpdir, "tl", "schinese")
            os.makedirs(tl_dir)
            with open(os.path.join(tl_dir, "test.rpy"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            out_path = os.path.join(tmpdir, "collection.json")

            unify = _import_unify()
            result = unify.step1_collect(glossary, tl_dir, out_path)

            # 收集到 4 条角色名引用（Tomori ×3 + Nami ×1）
            self.assertEqual(result["total_name_refs"], 4)
            self.assertEqual(result["total_blocks"], 3)

            # 验证引用数据结构（不做分类判断）
            tomori_refs = [r for r in result["refs"] if r["en_name"] == "Tomori"]
            self.assertEqual(len(tomori_refs), 3)
            for ref in tomori_refs:
                self.assertNotIn("status", ref)  # 收集阶段不分类
                self.assertEqual(ref["standard"], "灯里")

            nami_refs = [r for r in result["refs"] if r["en_name"] == "Nami"]
            self.assertEqual(len(nami_refs), 1)

            # 术语表也应保存
            self.assertEqual(result["glossary"], glossary)


class TestStep2Classify(unittest.TestCase):
    """step2_classify 端到端测试"""

    def test_variant_grouping(self):
        """分类应正确发现变体并按角色名归组"""
        import tempfile

        glossary = {"Tomori": "灯里", "Nami": "奈美"}
        lines = [
            "# game/events/test.rpy:1",
            "translate schinese block_1:",
            '    # "Tomori is here."',
            '    "灯里在这里。"',  # ok
            "",
            "# game/events/test.rpy:2",
            "translate schinese block_2:",
            '    # "Nami said hello to Tomori."',
            '    "奈美对Tomori说了你好。"',  # Tomori 英文变体
            "",
            "# game/events/test.rpy:3",
            "translate schinese block_3:",
            '    # "Tomori smiled."',
            '    "托莫里笑了。"',  # Tomori 中文变体
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tl_dir = os.path.join(tmpdir, "tl", "schinese")
            os.makedirs(tl_dir)
            with open(os.path.join(tl_dir, "test.rpy"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            collection_path = os.path.join(tmpdir, "collection.json")
            classification_path = os.path.join(tmpdir, "classification.json")

            unify = _import_unify()
            # Step 1: 收集
            unify.step1_collect(glossary, tl_dir, collection_path)
            # Step 2: 分类
            result = unify.step2_classify(collection_path, classification_path)

            names = result["names"]

            # v6 严格模式：Tomori 3 refs -> 1 ok + 1 英文变体 + 1 omitted。
            # 中文“托莫里”不做高误报滑窗猜测，应留给人工/LLM 审核。
            t = names["Tomori"]
            self.assertEqual(t["ok_count"], 1)
            self.assertIn("Tomori", t["variants"])
            self.assertEqual(t["variants"]["Tomori"]["count"], 1)
            self.assertNotIn("托莫里", t["variants"])
            self.assertEqual(t["omitted_count"], 1)
            self.assertEqual(t["omitted_refs"][0]["cn_text"], "托莫里笑了。")

            # Nami: 1 ref -> 1 ok
            n = names["Nami"]
            self.assertEqual(n["ok_count"], 1)
            self.assertEqual(len(n["variants"]), 0)

            # 汇总
            self.assertEqual(result["totals"]["ok"], 2)
            self.assertEqual(result["totals"]["variant_occurrences"], 1)
            self.assertEqual(result["totals"]["variant_kinds"], 1)
            self.assertEqual(result["totals"]["omitted"], 1)

    def test_english_variant(self):
        """译文保留英文名时应识别为变体"""
        import tempfile

        glossary = {"Tomori": "灯里"}
        lines = [
            '# "Tomori is here."',
            '"Tomori在这里。"',
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tl_dir = os.path.join(tmpdir, "tl", "schinese")
            os.makedirs(tl_dir)
            with open(os.path.join(tl_dir, "test.rpy"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
            collection_path = os.path.join(tmpdir, "collection.json")
            classification_path = os.path.join(tmpdir, "classification.json")

            unify = _import_unify()
            unify.step1_collect(glossary, tl_dir, collection_path)
            result = unify.step2_classify(collection_path, classification_path)

            t = result["names"]["Tomori"]
            self.assertEqual(t["ok_count"], 0)
            self.assertIn("Tomori", t["variants"])
            self.assertEqual(t["variants"]["Tomori"]["count"], 1)
            occ = t["variants"]["Tomori"]["occurrences"][0]
            self.assertIn("file", occ)
            self.assertIn("line", occ)
            self.assertIn("cn_text", occ)


class TestStepAliases(unittest.TestCase):
    """--step 编号/名称别名归一（十七轮：与仓库多入口脚本的命名风格对齐）"""

    @classmethod
    def setUpClass(cls):
        cls.mod = _import_unify()

    def test_named_steps(self):
        """collect/classify/unify 分别映射到 1/2/3"""
        self.assertEqual(self.mod.normalize_step("collect"), 1)
        self.assertEqual(self.mod.normalize_step("classify"), 2)
        self.assertEqual(self.mod.normalize_step("unify"), 3)

    def test_numeric_steps_still_accepted(self):
        """编号保留兼容旧命令行"""
        self.assertEqual(self.mod.normalize_step("1"), 1)
        self.assertEqual(self.mod.normalize_step("2"), 2)
        self.assertEqual(self.mod.normalize_step("3"), 3)

    def test_none_means_run_all(self):
        self.assertIsNone(self.mod.normalize_step(None))

    def test_alias_table_is_total(self):
        """别名表闭合：choices 暴露的每个取值都能归一，编号与名称指向同一步。

        2026-11-07 扩表：中文变体是独立的第 4/5 步，不并入默认三步，所以
        是加别名而不是重编号——1/2/3 的旧命令行必须继续可用。
        """
        self.assertEqual(
            self.mod.STEP_ALIASES,
            {
                "1": 1,
                "2": 2,
                "3": 3,
                "collect": 1,
                "classify": 2,
                "unify": 3,
                "4": 4,
                "zh": 4,
                "zh-discover": 4,
                "5": 5,
                "zh-apply": 5,
            },
        )
        # 每个取值都必须能归一（防"表里加了、choices 没接"的漏挂）
        for key, expected in self.mod.STEP_ALIASES.items():
            self.assertEqual(self.mod.normalize_step(key), expected)


# ============================================================================
# 辅助函数# 辅助函数
# ============================================================================


def _temp_rpy(content):
    """已废弃：使用 TestScanFile._make_temp_rpy 代替。"""
    raise NotImplementedError("Use TestScanFile._make_temp_rpy instead")


def _import_unify():
    """动态导入 unify_name_translations 模块。"""
    import importlib

    spec = importlib.util.spec_from_file_location(
        "unify_name_translations",
        os.path.join(_UNIFY, "unify_name_translations.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _import_autotranslate():
    """动态导入 autotranslate 模块。"""
    import importlib

    spec = importlib.util.spec_from_file_location(
        "autotranslate",
        os.path.join(_TRANSLATE, "autotranslate.py"),
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestApplyGlossary(unittest.TestCase):
    """术语表预替换测试"""

    def setUp(self):
        self.at = _import_autotranslate()

    def test_basic_replace(self):
        """英文人名应替换为中文译名"""
        glossary = {"Tomori": "灯里", "Nami": "奈美"}
        text = "Tomori walked to Nami."
        result = self.at.apply_glossary(text, glossary)
        self.assertEqual(result, "灯里 walked to 奈美.")

    def test_no_substr_match(self):
        """单词边界保护：不误伤子串"""
        glossary = {"Li": "莉", "Ren": "莲"}
        # Li 不应匹配 Like 中的 Li
        text = "I like this, Ren said."
        result = self.at.apply_glossary(text, glossary)
        self.assertNotIn("莉", result)  # Like 不被误伤
        self.assertIn("莲", result)  # Ren 被替换

    def test_case_sensitive(self):
        """大小写敏感：只替换精确匹配"""
        glossary = {"Tomori": "灯里"}
        text = "Tomori is here. tomori is not."
        result = self.at.apply_glossary(text, glossary)
        self.assertEqual(result, "灯里 is here. tomori is not.")

    def test_multiple_occurrences(self):
        """同一人名多次出现都替换"""
        glossary = {"Yui": "优衣"}
        text = "Yui said Yui is tired."
        result = self.at.apply_glossary(text, glossary)
        self.assertEqual(result, "优衣 said 优衣 is tired.")

    def test_after_tag_protect(self):
        """在标签保护之后替换，不误伤标签占位词"""
        glossary = {"Tomori": "灯里"}
        text = "{{P1}}Tomori{{P2}} is here."
        result = self.at.apply_glossary(text, glossary)
        self.assertEqual(result, "{{P1}}灯里{{P2}} is here.")

    def test_possessive(self):
        """所有格 's 不影响替换"""
        glossary = {"Tomori": "灯里"}
        text = "Tomori's bag is here."
        result = self.at.apply_glossary(text, glossary)
        self.assertEqual(result, "灯里's bag is here.")

    def test_empty_glossary(self):
        """空术语表不改文本"""
        text = "Tomori is here."
        result = self.at.apply_glossary(text, {})
        self.assertEqual(result, text)

    def test_load_glossary_dict_format(self):
        """加载 {en: zh} 格式术语表"""
        import tempfile

        glossary = {"Tomori": "灯里", "Nami": "奈美"}
        with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(glossary, f, ensure_ascii=False)
            path = f.name
        result = self.at.load_glossary(path)
        self.assertEqual(result, glossary)
        os.unlink(path)

    def test_load_glossary_list_format(self):
        """加载 [{en, zh}] 列表格式术语表"""
        import tempfile

        glossary = [{"en": "Tomori", "zh": "灯里"}, {"en": "Nami", "zh": "奈美"}]
        with tempfile.NamedTemporaryFile(
            "w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(glossary, f, ensure_ascii=False)
            path = f.name
        result = self.at.load_glossary(path)
        self.assertEqual(result, {"Tomori": "灯里", "Nami": "奈美"})
        os.unlink(path)


# ============================================================================
# tl_check 新增规则测试（未闭合[/换行/!t 旗标/说话人正则）
# ============================================================================


class TestTlCheckBrackets(unittest.TestCase):
    def test_balanced(self):
        self.assertFalse(tl_check.brackets_unbalanced("Hi [name]!"))
        self.assertFalse(tl_check.brackets_unbalanced("nested [len(x[i])] ok"))

    def test_unclosed(self):
        self.assertTrue(tl_check.brackets_unbalanced("bad [open"))
        self.assertTrue(tl_check.brackets_unbalanced("deep [a[b]"))

    def test_escape_and_lone_close(self):
        self.assertFalse(tl_check.brackets_unbalanced("literal [[ here"))
        self.assertFalse(tl_check.brackets_unbalanced("lone ] is fine"))


class TestSplitInterpFlags(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(
            tl_check._split_interp_flags("player_name"), ("player_name", "")
        )

    def test_tflag(self):
        self.assertEqual(tl_check._split_interp_flags("x!t"), ("x", "!t"))

    def test_flag_chain(self):
        self.assertEqual(tl_check._split_interp_flags("x!qt"), ("x", "!qt"))

    def test_not_flags(self):
        self.assertEqual(tl_check._split_interp_flags("a != b"), ("a != b", ""))
        self.assertEqual(tl_check._split_interp_flags("x:.1f"), ("x:.1f", ""))


class TestAddTFlags(unittest.TestCase):
    def test_bare_interp(self):
        out, changed = tl_check.add_t_flags("Hi [player_name]!")
        self.assertTrue(changed)
        self.assertEqual(out, "Hi [player_name!t]!")

    def test_idempotent(self):
        out, changed = tl_check.add_t_flags("Hi [player_name!t]!")
        self.assertFalse(changed)
        self.assertEqual(out, "Hi [player_name!t]!")

    def test_format_spec_skipped(self):
        out, changed = tl_check.add_t_flags("score [score:.1f] pts")
        self.assertFalse(changed)

    def test_nested(self):
        out, _ = tl_check.add_t_flags("[d[_return][0]]")
        self.assertEqual(out, "[d[_return][0]!t]")

    def test_allowed_filter(self):
        out, changed = tl_check.add_t_flags("[a] [b]", allowed={"a"})
        self.assertTrue(changed)
        self.assertEqual(out, "[a!t] [b]")

    def test_escape_untouched(self):
        out, changed = tl_check.add_t_flags("literal [[ kept [x]")
        self.assertTrue(changed)
        self.assertEqual(out, "literal [[ kept [x!t]")

    def test_bare_bang_skipped(self):
        out, changed = tl_check.add_t_flags("cmp [a != b]")
        self.assertFalse(changed)


class TestTlCheckCompareNewRules(unittest.TestCase):
    def issue_types(self, old, new):
        issues = []
        tl_check.compare(old, new, "t:1", issues)
        return [typ for _, _, typ, _ in issues]

    def test_unclosed_crash(self):
        self.assertIn(
            "未闭合[插值", self.issue_types("Hello [name] world", "你好 [名字")
        )

    def test_unclosed_exempt_when_old_unclosed(self):
        issues = self.issue_types("Bad [open", "坏的 [坏的")
        self.assertNotIn("未闭合[插值", issues)

    def test_newline_added(self):
        self.assertIn(
            "新增换行符",
            self.issue_types("Line one\nLine two", "第一行\n第二行\n\n第三行"),
        )

    def test_newline_merge_allowed(self):
        issues = self.issue_types("Line one\nLine two\nLine three", "第一行第二行")
        self.assertNotIn("新增换行符", issues)

    def test_flag_loss(self):
        self.assertIn(
            "插值旗标丢失", self.issue_types("Tagged [x!t] name", "旗标 [x] 名字")
        )

    def test_flag_add_allowed(self):
        self.assertEqual(self.issue_types("Hi [x]!", "你好 [x!t]!"), [])


class TestTlCheckSpeakerRegex(unittest.TestCase):
    def test_dotted_speaker(self):
        self.assertIsNotNone(tl_check.COMMENT_DLG_RE.match('# mc.name "Good morning."'))
        self.assertIsNotNone(tl_check.DIALOGUE_RE.match('mc.name "早上好。"'))

    def test_subscript_speaker(self):
        self.assertIsNotNone(tl_check.DIALOGUE_RE.match('the_group[0] "算我一个。"'))

    def test_quoted_speaker(self):
        self.assertIsNotNone(
            tl_check.COMMENT_DLG_RE.match('# "Janitor" "Who goes there?"')
        )
        self.assertIsNotNone(tl_check.DIALOGUE_RE.match('"Janitor" "谁在那儿？"'))

    def test_narration_still_matches(self):
        self.assertIsNotNone(tl_check.COMMENT_DLG_RE.match('# "Who goes there?"'))
        self.assertIsNotNone(tl_check.DIALOGUE_RE.match('"谁在那儿？"'))

    def test_attributes_and_extend(self):
        self.assertIsNotNone(tl_check.DIALOGUE_RE.match('e happy "Hello."'))
        self.assertIsNotNone(tl_check.DIALOGUE_RE.match('extend "Hello."'))

    def test_comment_header_not_matched(self):
        self.assertIsNone(tl_check.COMMENT_DLG_RE.match("# game/script.rpy:15"))


class TestAutotranslateNewlineRule(unittest.TestCase):
    def test_real_newline_flagged(self):
        issues = autotranslate.validate_translation("Hello", "你\n好")
        self.assertTrue(any("真实换行" in i for i in issues))

    def test_orig_newline_allowed(self):
        issues = autotranslate.validate_translation(
            "Line one\nLine two", "第一行\n第二行"
        )
        self.assertFalse(any("真实换行" in i for i in issues))


class TestZhVariantSteps(unittest.TestCase):
    """中文变体两步（zh-discover / zh-apply）。

    回归背景（2026-11-07）：Step 2 的变体只有「含英文原名 / 含标准译名」两种
    来源，中文↔中文分歧（露西 / 鲁茜）永远掉进 omitted。这里锁定新补的两步：
    候选必须来自确定性字符证据、噪声要被剪掉、AI 提议必须逐字可查、默认要
    人工确认、--auto 才按置信度放行。
    """

    SRC = """# game/script.rpy:10
translate schinese say_a:
    # e "Lucy is here."
    e "鲁茜在这里。"
# game/script.rpy:12
translate schinese say_b:
    # e "I saw Lucy."
    e "我看见露希了。"
# game/script.rpy:14
translate schinese say_c:
    # e "Lucy said hi."
    e "露丝打了招呼。"
# game/script.rpy:16
translate schinese say_b2:
    # l "Lucy again."
    l "露希又说话了。"
translate schinese strings:
    old "Lucy"
    new "鲁茜"
"""

    def _discover(self, src=None, glossary=None):
        """在临时 tl 目录跑一遍 zh-discover，返回 (unify, tl_dir, 结果, tempdir)。"""
        import tempfile

        unify = _import_unify()
        tmpdir = tempfile.mkdtemp()
        self.addCleanup(__import__("shutil").rmtree, tmpdir, True)
        tl_dir = os.path.join(tmpdir, "tl", "schinese")
        os.makedirs(tl_dir)
        with open(os.path.join(tl_dir, "script.rpy"), "w", encoding="utf-8") as f:
            f.write(src if src is not None else self.SRC)
        glossary = glossary or {"Lucy": "露西"}
        groups_path = os.path.join(tl_dir, ".cache", "groups.json")
        prompt_path = os.path.join(tl_dir, ".cache", "prompt.md")
        os.makedirs(os.path.dirname(groups_path), exist_ok=True)
        result = unify.step4_discover_zh_variants(
            glossary, tl_dir, groups_path, prompt_path
        )
        return unify, tl_dir, result, tmpdir

    def test_candidate_spans_are_edge_aligned(self):
        """滑窗吞字的形态（看见露 / 见露希）不算候选。"""
        unify = _import_unify()
        found = unify.zh_candidate_spans("我看见露希了。", "露西")
        self.assertIn("露希", found)
        self.assertNotIn("看见露", found)
        self.assertNotIn("见露希", found)

    def test_candidate_spans_miss_zero_overlap(self):
        """零字符重叠的写法脚本不猜——它该出现在 unresolved 里。"""
        unify = _import_unify()
        self.assertEqual(unify.zh_candidate_spans("鲁茜在这里。", "露西"), {})

    def test_standard_and_english_residual_are_skipped(self):
        """已有标准译名、或仍留英文原名的行不进候选池（后者归 Step 2/3）。"""
        src = """translate schinese say_a:
    # e "Lucy is here."
    e "露西在这里。"
translate schinese say_b:
    # e "Lucy left."
    e "Lucy走了。"
"""
        _unify, _tl, result, _tmp = self._discover(src=src)
        self.assertEqual(result["groups"], {})

    def test_discover_marks_noise_and_reviews_real_variants(self):
        """真变体送审；被更短候选包含的吞字形态标成 noise 不送审。"""
        _unify, _tl, result, _tmp = self._discover()
        group = result["groups"]["Lucy"]
        cands = group["candidates"]
        self.assertEqual(cands["露希"]["count"], 2)
        self.assertTrue(cands["露希"]["reviewable"])
        self.assertTrue(cands["露丝"]["reviewable"])
        self.assertTrue(cands["露希了"]["noise"])
        self.assertFalse(cands["露希了"]["reviewable"])

    def test_discover_collects_unresolved_including_strings_block(self):
        """未识别行要带全 apply 需要的锚点：行号、类型、原文、译文。"""
        _unify, _tl, result, _tmp = self._discover()
        unresolved = result["groups"]["Lucy"]["unresolved"]
        by_type = {ref["type"]: ref for ref in unresolved}
        self.assertIn("cd", by_type)
        self.assertIn("on", by_type)  # strings 块的 old/new 也要管
        cd_ref = by_type["cd"]
        self.assertEqual(cd_ref["orig"], "Lucy is here.")
        self.assertEqual(cd_ref["cn"], "鲁茜在这里。")
        self.assertEqual(cd_ref["char"], "e")

    def test_replace_skips_longer_names(self):
        """短写法替换不能拆坏更长的已认可写法（露希亚 里的 露希）。"""
        unify = _import_unify()
        new_text, count = unify._replace_zh_variant(
            "露希亚来了，露希走了。", "露希", "露西", {"露希亚"}
        )
        self.assertEqual(count, 1)
        self.assertEqual(new_text, "露希亚来了，露西走了。")

    def test_verdicts_require_confirmation_by_default(self):
        """默认模式：AI 说有把握也不算数，必须人工标 confirmed。"""
        unify, tl_dir, result, _tmp = self._discover()
        groups = result["groups"]
        verdicts = {
            "groups": [
                {
                    "en": "Lucy",
                    "verdicts": [
                        {
                            "candidate": "露希",
                            "same_person": True,
                            "adopt": "露西",
                            "confidence": 0.99,
                        },
                    ],
                }
            ]
        }
        apply_now, pending, _rejected = unify._resolve_verdicts(
            groups, verdicts, auto=False, min_confidence=0.9
        )
        self.assertEqual(apply_now, {})
        self.assertEqual(len(pending), 1)

        verdicts["groups"][0]["verdicts"][0]["confirmed"] = True
        apply_now, pending, _rejected = unify._resolve_verdicts(
            groups, verdicts, auto=False, min_confidence=0.9
        )
        self.assertEqual(list(apply_now), ["Lucy"])
        self.assertEqual(pending, [])

    def test_auto_mode_uses_confidence_threshold(self):
        """--auto：只放行置信度达标的，低置信仍然待确认。"""
        unify, _tl, result, _tmp = self._discover()
        verdicts = {
            "groups": [
                {
                    "en": "Lucy",
                    "verdicts": [
                        {
                            "candidate": "露希",
                            "same_person": True,
                            "adopt": "露西",
                            "confidence": 0.95,
                        },
                        {
                            "candidate": "露丝",
                            "same_person": True,
                            "adopt": "露西",
                            "confidence": 0.5,
                        },
                    ],
                }
            ]
        }
        apply_now, pending, _rejected = unify._resolve_verdicts(
            result["groups"], verdicts, auto=True, min_confidence=0.9
        )
        applied = [text for text, _adopt, _refs in apply_now["Lucy"]]
        self.assertEqual(applied, ["露希"])
        self.assertEqual(len(pending), 1)

    def test_verdicts_reject_writings_absent_from_evidence(self):
        """AI 提议的写法必须在证据行里逐字出现，否则丢弃（提议权给它，验收权留这里）。"""
        unify, _tl, result, _tmp = self._discover()
        verdicts = {
            "groups": [
                {
                    "en": "Lucy",
                    "suggestions": [
                        {
                            "suggest": "鲁茜",
                            "same_person": True,
                            "adopt": "露西",
                            "confidence": 0.9,
                            "confirmed": True,
                        },
                        {
                            "suggest": "阿露",
                            "same_person": True,
                            "adopt": "露西",
                            "confidence": 0.9,
                            "confirmed": True,
                        },
                    ],
                }
            ]
        }
        apply_now, _pending, rejected = unify._resolve_verdicts(
            result["groups"], verdicts, auto=False, min_confidence=0.9
        )
        applied = [text for text, _adopt, _refs in apply_now["Lucy"]]
        self.assertEqual(applied, ["鲁茜"])
        self.assertTrue(any("阿露" in line for line in rejected))

    def test_step5_emits_apply_batch(self):
        """落盘走 apply 批次格式：字段齐全，能直接喂 autotranslate apply。"""
        import json

        unify, tl_dir, result, tmpdir = self._discover()
        groups_path = os.path.join(tl_dir, ".cache", "groups.json")
        verdicts_path = os.path.join(tmpdir, "verdicts.json")
        out_path = os.path.join(tmpdir, "apply.json")
        with open(verdicts_path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "groups": [
                        {
                            "en": "Lucy",
                            "verdicts": [
                                {
                                    "candidate": "露希",
                                    "same_person": True,
                                    "adopt": "露西",
                                    "confidence": 0.95,
                                    "confirmed": True,
                                },
                            ],
                        }
                    ]
                },
                f,
                ensure_ascii=False,
            )

        rc = unify.step5_build_apply(
            groups_path, verdicts_path, out_path, auto=False, min_confidence=0.9
        )
        self.assertEqual(rc, 0)
        with open(out_path, encoding="utf-8") as f:
            entries = json.load(f)
        self.assertEqual(len(entries), 2)  # 露希 出现在两行
        first = entries[0]
        for field in ("file", "line", "type", "orig", "trans"):
            self.assertIn(field, first)
        self.assertEqual(first["type"], "cd")
        self.assertEqual(first["char"], "e")
        self.assertIn("露西", entries[0]["trans"] + entries[1]["trans"])
        self.assertNotIn("露希", entries[0]["trans"] + entries[1]["trans"])

    def test_step_aliases_cover_zh_steps(self):
        unify = _import_unify()
        self.assertEqual(unify.normalize_step("zh"), 4)
        self.assertEqual(unify.normalize_step("4"), 4)
        self.assertEqual(unify.normalize_step("zh-discover"), 4)
        self.assertEqual(unify.normalize_step("zh-apply"), 5)
        self.assertEqual(unify.normalize_step("5"), 5)


# ============================================================================
# 入口
# ============================================================================

class TestJsonApplyMinimal(unittest.TestCase):
    def _write_fixture(self, tmp, target='    e "" with dissolve'):
        path = os.path.join(tmp, "test.rpy")
        with open(path, "w", encoding="utf-8") as stream:
            stream.write('    # e "Hello [name!t]"\n' + target + "\n")
        return path

    def test_json_apply_minimal_three_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_fixture(tmp)
            jp = os.path.join(tmp, "in.json")
            with open(jp, "w", encoding="utf-8") as f:
                json.dump([{"file": "test.rpy", "orig": "Hello [name!t]", "trans": "你好 [name!t]"}], f, ensure_ascii=False)
            self.assertEqual(autotranslate._apply_from_json(tmp, jp), 0)
            with open(os.path.join(tmp, "test.rpy"), encoding="utf-8") as f:
                self.assertIn('e "你好 [name!t]" with dissolve', f.read())

    def test_json_apply_strings_on_block_without_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "strings.rpy"), "w", encoding="utf-8") as f:
                f.write('translate schinese strings:\n    old "Start Game"\n    new ""\n')
            jp = os.path.join(tmp, "in.json")
            with open(jp, "w", encoding="utf-8") as f:
                json.dump([{"file": "strings.rpy", "orig": "Start Game", "trans": "开始游戏"}], f, ensure_ascii=False)
            self.assertEqual(autotranslate._apply_from_json(tmp, jp), 0)
            with open(os.path.join(tmp, "strings.rpy"), encoding="utf-8") as f:
                self.assertIn('new "开始游戏"', f.read())

    def test_json_apply_wrong_line_falls_back_to_orig(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_fixture(tmp)
            jp = os.path.join(tmp, "in.json")
            # line=2 是译文行号（常见误传），999 是完全偏掉的行号
            for bad_line in (2, 999):
                self._write_fixture(tmp, '    e "Wrong" with dissolve')
                with open(jp, "w", encoding="utf-8") as f:
                    json.dump([{"file": "test.rpy", "line": bad_line, "type": "cd", "orig": "Hello [name!t]", "trans": "你好 [name!t]"}], f, ensure_ascii=False)
                self.assertEqual(autotranslate._apply_from_json(tmp, jp, overwrite=True), 0)
                with open(os.path.join(tmp, "test.rpy"), encoding="utf-8") as f:
                    self.assertIn('e "你好 [name!t]" with dissolve', f.read())

    def test_json_apply_ambiguous_orig_refuses_and_lists_candidates(self):
        import contextlib, io
        with tempfile.TemporaryDirectory() as tmp:
            content = '    # "Hi"\n    ""\n\n    # "Hi"\n    ""\n'
            with open(os.path.join(tmp, "a.rpy"), "w", encoding="utf-8") as f:
                f.write(content)
            jp = os.path.join(tmp, "in.json")
            with open(jp, "w", encoding="utf-8") as f:
                json.dump([{"file": "a.rpy", "orig": "Hi", "trans": "嗨"}], f, ensure_ascii=False)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = autotranslate._apply_from_json(tmp, jp)
            self.assertEqual(rc, 1)
            out = buf.getvalue()
            self.assertIn("候选行号", out)
            self.assertIn("line", out)
            with open(os.path.join(tmp, "a.rpy"), encoding="utf-8") as f:
                self.assertEqual(f.read(), content)  # 未乱写任何一处

            # 补精确 line 后只写指定那一处（第 4 行是第二处注释）
            with open(jp, "w", encoding="utf-8") as f:
                json.dump([{"file": "a.rpy", "line": 4, "orig": "Hi", "trans": "嗨"}], f, ensure_ascii=False)
            self.assertEqual(autotranslate._apply_from_json(tmp, jp), 0)
            with open(os.path.join(tmp, "a.rpy"), encoding="utf-8") as f:
                self.assertEqual(f.read(), '    # "Hi"\n    ""\n\n    # "Hi"\n    "嗨"\n')

    def test_json_apply_outer_quotes_unknown_type_and_single_dict(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._write_fixture(tmp)
            jp = os.path.join(tmp, "in.json")
            # 单条 dict 非数组；type 写成 "dialogue"；trans 多包一对英文引号
            with open(jp, "w", encoding="utf-8") as f:
                json.dump({"file": "test.rpy", "type": "dialogue", "orig": "Hello [name!t]", "trans": '"你好 [name!t]"'}, f, ensure_ascii=False)
            self.assertEqual(autotranslate._apply_from_json(tmp, jp), 0)
            with open(os.path.join(tmp, "test.rpy"), encoding="utf-8") as f:
                self.assertIn('e "你好 [name!t]" with dissolve', f.read())

    def test_json_apply_empty_json_prints_example_hint(self):
        import contextlib, io
        with tempfile.TemporaryDirectory() as tmp:
            jp = os.path.join(tmp, "in.json")
            with open(jp, "w", encoding="utf-8") as f:
                json.dump([], f)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = autotranslate._apply_from_json(tmp, jp)
            self.assertEqual(rc, 1)
            self.assertIn('"orig"', buf.getvalue())
            self.assertIn('"trans"', buf.getvalue())

    def test_cmd_apply_accepts_project_root_directory(self):
        import sys as _sys
        with tempfile.TemporaryDirectory() as tmp:
            tld = os.path.join(tmp, "game", "tl", "schinese")
            os.makedirs(tld)
            with open(os.path.join(tld, "a.rpy"), "w", encoding="utf-8") as f:
                f.write('    # "Hi"\n    ""\n')
            jp = os.path.join(tmp, "in.json")
            with open(jp, "w", encoding="utf-8") as f:
                json.dump([{"file": "a.rpy", "orig": "Hi", "trans": "嗨"}], f, ensure_ascii=False)
            old_argv = _sys.argv
            try:
                _sys.argv = ["autotranslate.py", "apply", tmp, "--input", jp]
                autotranslate.main()
            finally:
                _sys.argv = old_argv
            with open(os.path.join(tld, "a.rpy"), encoding="utf-8") as f:
                self.assertIn('"嗨"', f.read())




if __name__ == "__main__":
    unittest.main(verbosity=2)
