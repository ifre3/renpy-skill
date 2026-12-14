# -*- coding: utf-8 -*-
"""dialogue.tab 交叉验证回归：官方对白清单 vs tl 块 id。

背景（2026-12-14）：`untranslated` / `tlcheck` 只看已存在的 tl 块，
「源脚本里有这句、tl 里连块都没有」看不见；`tlcoverage` 只判文件级。
引擎自带的 `dialogue <lang>` 导出 `dialogue.tab`，第一列就是 translate 块 id，
拿它求差集能补上这一段。这里钉住三件事：
解析口径（表头/转义/strings 行）、块 id 收集（排除 strings/python/style）、
以及「只报告不判红」的退出码语义。

运行（仅标准库）::

    cd renpy/scripts/tests
    python -m unittest test_dialogue_tab -v
"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_SHARED = os.path.join(_TOOLS, "shared")
_CHECKS = os.path.join(_TOOLS, "checks")
for p in (_SHARED, _CHECKS):
    if p not in sys.path:
        sys.path.insert(0, p)

import dialogue_tab as dt  # noqa: E402

HEADER = "Identifier\tCharacter\tDialogue\tFilename\tLine Number\tRen'Py Script\n"


def write_tab(path, rows, header=True):
    """rows 是已经拼好的行（不含换行）。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = (HEADER if header else "") + "".join(r + "\n" for r in rows)
    p.write_text(body, encoding="utf-8")


class TestLoadTab(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_skips_header_and_parses_columns(self):
        tab = self.root / "dialogue.tab"
        write_tab(tab, ["start_abc_1\te\tHello there\tgame/script.rpy\t10\te \"Hello there\""])
        entries = dt.load_tab(tab)
        self.assertEqual(len(entries), 1)
        e = entries[0]
        self.assertEqual(e.identifier, "start_abc_1")
        self.assertEqual(e.character, "e")
        self.assertEqual(e.dialogue, "Hello there")
        self.assertEqual(e.filename, "game/script.rpy")
        self.assertEqual(e.line, "10")

    def test_unescapes_tabs_newlines_and_backslashes(self):
        tab = self.root / "dialogue.tab"
        write_tab(tab, ["start_x\te\ta\\tb\\nc\\\\d\tgame/a.rpy\t3\te \"x\""])
        entries = dt.load_tab(tab)
        self.assertEqual(entries[0].dialogue, "a\tb\nc\\d")

    def test_skips_strings_rows_and_blank_lines(self):
        """`--strings` 导出的行第一列为空（不是块 id），必须跳过。"""
        tab = self.root / "dialogue.tab"
        write_tab(tab, ["\t\tClick to play.\tgame/ui.rpy\t5\t", "", "start_ok\te\tHi\tgame/a.rpy\t1\te \"Hi\""])
        entries = dt.load_tab(tab)
        self.assertEqual([e.identifier for e in entries], ["start_ok"])

    def test_tolerates_short_rows(self):
        tab = self.root / "dialogue.tab"
        write_tab(tab, ["start_only_id"])
        entries = dt.load_tab(tab)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0].dialogue, "")
        self.assertEqual(entries[0].where(), "")


class TestDefaultTabPath(unittest.TestCase):
    def test_finds_basedir_tab(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tl = root / "game" / "tl" / "schinese"
            tl.mkdir(parents=True)
            write_tab(root / "dialogue.tab", [])
            self.assertEqual(dt.default_tab_path(tl), root / "dialogue.tab")

    def test_returns_none_when_missing_or_too_shallow(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tl = root / "game" / "tl" / "schinese"
            tl.mkdir(parents=True)
            self.assertIsNone(dt.default_tab_path(tl))
            self.assertIsNone(dt.default_tab_path(Path("schinese")))


class TestBlockIds(unittest.TestCase):
    def test_collects_ids_and_excludes_statement_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            tl = Path(tmp) / "game" / "tl" / "schinese"
            (tl / "sub").mkdir(parents=True)
            (tl / "_backup").mkdir()
            (tl / "script.rpy").write_text(
                "translate schinese start_abc_1:\n"
                "    e \"你好\"\n"
                "\n"
                "translate schinese strings:\n"
                "    old \"Start\"\n"
                "    new \"开始\"\n"
                "translate schinese python:\n"
                "    pass\n"
                "translate schinese style say_dialogue:\n"
                "    size 24\n",
                encoding="utf-8",
            )
            (tl / "sub" / "chapter.rpy").write_text(
                "translate schinese chapter_ff00:\n    e \"一\"\n", encoding="utf-8")
            (tl / "_backup" / "old.rpy").write_text(
                "translate schinese backup_zz:\n    e \"x\"\n", encoding="utf-8")
            ids = dt.collect_block_ids(tl)
            self.assertEqual(ids, {"start_abc_1", "chapter_ff00"})


class TestCrossCheck(unittest.TestCase):
    def test_reports_missing_and_counts_covered(self):
        entries = [
            dt.TabEntry("a", "e", "Hi", "game/a.rpy", "1"),
            dt.TabEntry("b", "e", "Bye", "game/a.rpy", "2"),
            dt.TabEntry("b", "e", "Bye", "game/a.rpy", "2"),  # 重复 id 只算一次
            dt.TabEntry("c", "e", "Hm", "game/a.rpy", "3"),
        ]
        covered, missing = dt.cross_check(entries, {"a", "b"})
        self.assertEqual(covered, 2)
        self.assertEqual([m.identifier for m in missing], ["c"])

    def test_summarize_text_and_limit(self):
        entries = [dt.TabEntry(f"id{i}", "e", "x", "game/a.rpy", str(i)) for i in range(20)]
        text, missing = dt.summarize(entries, set(), limit=5)
        self.assertEqual(missing, 20)
        self.assertIn("清单 20 条", text)
        self.assertIn("缺块 20", text)
        self.assertIn("另有 15 条", text)

    def test_summarize_quiet_when_all_covered(self):
        entries = [dt.TabEntry("a", "e", "Hi", "game/a.rpy", "1")]
        text, missing = dt.summarize(entries, {"a"})
        self.assertEqual(missing, 0)
        self.assertNotIn("以下 id", text)


class TestUntranslatedIntegration(unittest.TestCase):
    """端到端：跑 CLI，确认交叉验证会打印、且不改退出码。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.tl = root / "game" / "tl" / "schinese"
        self.tl.mkdir(parents=True)
        (self.tl / "script.rpy").write_text(
            "# game/script.rpy:10\n"
            "translate schinese start_abc_1:\n"
            "    # e \"Hello\"\n"
            "    e \"你好\"\n",
            encoding="utf-8",
        )
        write_tab(
            root / "dialogue.tab",
            [
                "start_abc_1\te\tHello\tgame/script.rpy\t10\te \"Hello\"",
                "start_missing_9\te\tGoodbye\tgame/script.rpy\t20\te \"Goodbye\"",
            ],
        )
        self.root = root
        self.script = os.path.join(_CHECKS, "check_untranslated.py")

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, *extra):
        return subprocess.run(
            [sys.executable, self.script, str(self.tl), *extra],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )

    def test_prints_crosscheck_without_changing_exit_code(self):
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("对白清单交叉验证", r.stdout)
        self.assertIn("清单 2 条", r.stdout)
        self.assertIn("缺块 1", r.stdout)
        self.assertIn("start_missing_9", r.stdout)

    def test_no_tab_suppresses_section(self):
        r = self._run("--no-tab")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("对白清单交叉验证", r.stdout)

    def test_explicit_tab_path(self):
        moved = self.root / "elsewhere" / "dialogue.tab"
        moved.parent.mkdir()
        (self.root / "dialogue.tab").replace(moved)
        r = self._run("--dialogue-tab", str(moved))
        self.assertIn("缺块 1", r.stdout)


if __name__ == "__main__":
    unittest.main()
