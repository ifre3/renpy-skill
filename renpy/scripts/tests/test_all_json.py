#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""`all --json` 契约：纯 JSON、五态定性、跳过与下一步。

为什么单测聚合层而不是跑真检查器：`all` 一次 19 个子进程、十几秒，测它
等于把回归时间翻倍；而这里要守的是**聚合逻辑**——解析、定性、汇总、下一步。
门面与子进程的接线另用一个假检查器覆盖（`run_all` 里换成临时 ALL_GROUP）。
"""

import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_CLI = os.path.join(_TOOLS, "renpy-tools-cli.py")
_SHARED = os.path.join(_TOOLS, "shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)

import all_report  # noqa: E402


def _load_cli():
    spec = importlib.util.spec_from_file_location("_cli_all_json", _CLI)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


TLCHECK_SAMPLE = """
== [崩溃] 插值标记 (3 处) ==
  game/tl/schinese/a.rpy:12: [x] 缺失
== [显示] 换行 (2 处) ==

共 12 处问题（其中崩溃级 3 处）（术语级 1 处）
"""

PRINT_ITEMS_SAMPLE = """
  [ INFO 未翻译 ]  共 5  已翻 2  未翻 3
    !! L    4 a.rpy   "Hello"
"""

CRASH_SAMPLE = """
Traceback (most recent call last):
  File "x.py", line 1, in <module>
KeyError: 'foo'
"""


class TestParseOutput(unittest.TestCase):
    def test_issue_total_and_groups(self):
        p = all_report.parse_output(TLCHECK_SAMPLE)
        self.assertEqual(p["counts"]["issue_total"], 12)
        self.assertEqual(p["counts"]["groups"], {"崩溃": 3, "显示": 2})
        self.assertIn("共 12 处问题", p["headline"])
        self.assertFalse(p["traceback"])

    def test_translation_counts(self):
        p = all_report.parse_output(PRINT_ITEMS_SAMPLE)
        self.assertEqual(p["counts"]["untranslated"], 3)
        self.assertEqual(p["counts"]["covered"], 2)

    def test_traceback_flagged(self):
        self.assertTrue(all_report.parse_output(CRASH_SAMPLE)["traceback"])

    def test_headline_prefers_conclusion_over_data_row(self):
        text = "Eileen                     1 句  裸名\n共 1 个角色缺译名\n"
        self.assertEqual(all_report.parse_output(text)["headline"],
                         "共 1 个角色缺译名")

    def test_empty_output_does_not_invent_counts(self):
        p = all_report.parse_output("")
        self.assertEqual(p["counts"], {})
        self.assertEqual(p["headline"], "")


class TestStatusOf(unittest.TestCase):
    def test_four_states(self):
        ok = all_report.parse_output("OK 未发现崩溃\n")
        self.assertEqual(all_report.status_of(0, ok), all_report.OK)
        self.assertEqual(all_report.status_of(1, ok), all_report.ISSUES)
        crash = all_report.parse_output(CRASH_SAMPLE)
        self.assertEqual(all_report.status_of(2, crash), all_report.CRASH)
        self.assertEqual(all_report.status_of(2, ok), all_report.ERROR)

    def test_issue_status_is_not_failure(self):
        """rc=1 是「查出问题」，不能算崩溃——这是全库退出码口径。"""
        self.assertNotEqual(
            all_report.status_of(1, all_report.parse_output("")),
            all_report.CRASH,
        )


class TestPayload(unittest.TestCase):
    def test_summary_and_green(self):
        entries = [
            all_report.build_entry("a", "desc a", 0, "OK 好了"),
            all_report.skip_entry("b", "desc b", "无 tl"),
        ]
        payload = all_report.build_payload(entries, project="P", lang="schinese",
                                           tl_dir=None)
        self.assertEqual(payload["summary"]["ok"], 1)
        self.assertEqual(payload["summary"]["skip"], 1)
        self.assertTrue(payload["summary"]["all_green"])
        self.assertEqual(payload["summary"]["total"], 2)

    def test_next_actions_put_prerequisite_first(self):
        entries = [
            all_report.skip_entry("integrity", "d", "无 tl"),
            all_report.build_entry("tlcheck", "d", 1, "共 2 处问题"),
        ]
        payload = all_report.build_payload(entries, project="P", lang="schinese",
                                           tl_dir=None)
        actions = payload["next_actions"]
        self.assertIn("setup_i18n", actions[0])
        self.assertTrue(any("renpy-tools-cli.py tlcheck" in a for a in actions))

    def test_skip_entry_has_no_fake_numbers(self):
        e = all_report.skip_entry("x", "d", "无 tl")
        self.assertNotIn("counts", e)
        self.assertEqual(e["exit_code"], None)


FAKE_CHECKER = '''\
import sys
if "--fail" in sys.argv:
    print("== [崩溃] 插值 (2 处) ==")
    print("  a.rpy:12: x")
    print("共 2 处问题")
    sys.exit(1)
print("OK 未发现问题")
sys.exit(0)
'''


class TestEvidence(unittest.TestCase):
    """默认摘要档的证据行提取：只挑能定位问题的短行，挑不到就空。"""

    def test_picks_fileline_and_marked_lines(self):
        text = (
            "== [崩溃] 未知文本标签 (1 处) ==\n"
            "  script.rpy:11: {bad}\n"
            "  a.rpy:3 — 变量丢失\n"
            "    !! L    4 a.rpy   \"Hello\"\n"
            "   ⚠️  schinese   未接 CJK 字体\n"
            "   Eileen  4 句  裸名  <- script.rpy\n"
            "\n"
            "============================================================\n"
        )
        ev = all_report.evidence(text, limit=3)
        self.assertEqual(len(ev), 3)
        self.assertIn("script.rpy:11: {bad}", ev)

    def test_no_evidence_returns_empty(self):
        self.assertEqual(all_report.evidence("OK 未发现问题\n"), [])

    def test_evidence_skips_decorations_and_advice(self):
        text = "        -> 跑 fix_lang_button 补语言按钮\n====================\n"
        self.assertEqual(all_report.evidence(text), [])


class TestRenderCompact(unittest.TestCase):
    def _payload(self):
        entries = [
            all_report.build_entry(
                "tlcheck", "d", 1,
                "== [崩溃] 标签 (2 处) ==\n  a.rpy:12: x\n共 2 处问题\n"),
            all_report.build_entry("ui", "d", 0, "OK 好了\n"),
            all_report.skip_entry("termlock", "d", "无术语锁"),
        ]
        return all_report.build_payload(entries, project="P", lang="schinese",
                                        tl_dir="P/game/tl/schinese",
                                        elapsed=1.2, log_dir="P/.cache/audit/x")

    def test_compact_has_conclusion_evidence_and_next(self):
        out = all_report.render_compact(self._payload())
        self.assertIn("汇总", out)
        self.assertIn("通过 1", out)
        self.assertIn("a.rpy:12: x", out)        # 证据行在
        self.assertIn("[skip] termlock", out)
        self.assertIn("下一步", out)
        self.assertNotIn("=== [崩溃]", out)      # 标题行不打

    def test_compact_is_much_smaller_than_raw_text(self):
        payload = self._payload()
        raw = "\n".join(e.get("headline", "") for e in payload["checks"])
        compact = all_report.render_compact(payload)
        self.assertLess(len(compact), 600)


class TestSplitAndFlags(unittest.TestCase):
    def test_parse_all_flags_accepts_verbose(self):
        as_json, quiet, no_log, verbose, rest = \
            _load_cli()._parse_all_flags(["P", "-l", "schinese", "-v", "--no-log"])
        self.assertTrue(verbose)
        self.assertTrue(no_log)
        self.assertFalse(as_json)
        self.assertEqual(rest, ["P", "-l", "schinese"])

    def test_split_all_args_prefers_existing_dir(self):
        cli = _load_cli()
        with tempfile.TemporaryDirectory() as d:
            proj = os.path.join(d, "proj")
            os.makedirs(proj)
            # 未知的带值选项（--weird val）夹在前面：val 不是目录，应跳过
            project, lang = cli._split_all_args(
                ["--weird", "val", proj, "-l", "japanese"])
            self.assertEqual(project, proj)
            self.assertEqual(lang, "japanese")

    def test_optional_requirement_termlock_without_lock(self):
        cli = _load_cli()
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "game", "tl", "schinese"))
            reason = cli._optional_requirement("termlock", d, [])
            self.assertTrue(reason and "term_lock" in reason)
            self.assertIsNone(
                cli._optional_requirement("termlock", d, ["--lock", "x.json"]))
            # 建了锁就不再 skip
            cache = os.path.join(d, ".cache")
            os.makedirs(cache)
            open(os.path.join(cache, "term_lock.json"), "w", encoding="utf-8").write("{")
            self.assertIsNone(cli._optional_requirement("termlock", d, []))


JSON_FAKE_CHECKER = '''\
import sys
if "--json" in sys.argv:
    print("unexpected --json passed down", file=sys.stderr)
    sys.exit(2)
if "--fail" in sys.argv:
    print("== [崩溃] 插值 (2 处) ==")
    print("  a.rpy:12: x")
    print("共 2 处问题")
    sys.exit(1)
print("OK 未发现问题")
'''


class TestGenericJson(unittest.TestCase):
    """任一副本子命令加 --json → 统一机器可读摘要（门面包装）。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fake = os.path.join(self.tmp.name, "fake_json_check.py")
        with open(self.fake, "w", encoding="utf-8") as fh:
            fh.write(JSON_FAKE_CHECKER)
        self.cli = _load_cli()
        self._saved = dict(self.cli.TOOL_SCRIPTS)
        self.cli.TOOL_SCRIPTS["fakejson"] = self.fake
        self.addCleanup(self._restore)

    def _restore(self):
        self.cli.TOOL_SCRIPTS.clear()
        self.cli.TOOL_SCRIPTS.update(self._saved)

    def _run(self, args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.cli.main(args)
        return rc, buf.getvalue()

    def test_json_wrapped_and_flag_stripped(self):
        rc, out = self._run(["fakejson", "--json", "--fail"])
        self.assertEqual(rc, 1)
        payload = json.loads(out)          # 纯 JSON
        self.assertEqual(payload["tool"], "fakejson")
        self.assertEqual(payload["status"], all_report.ISSUES)
        self.assertEqual(payload["counts"]["issue_total"], 2)
        self.assertIn("a.rpy:12: x", payload["evidence"])

    def test_json_ok_path(self):
        rc, out = self._run(["fakejson", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(out)
        self.assertEqual(payload["status"], all_report.OK)


class TestRunAllWiring(unittest.TestCase):
    """门面接线：子进程输出被捕获、汇总成 JSON、退出码按 all_green 决定。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = self.tmp.name
        self.fake = os.path.join(root, "fake_check.py")
        with open(self.fake, "w", encoding="utf-8") as fh:
            fh.write(FAKE_CHECKER)
        self.project = os.path.join(root, "proj")
        os.makedirs(os.path.join(self.project, "game", "tl", "schinese"))

        self.cli = _load_cli()
        self._saved = (self.cli.ALL_GROUP, dict(self.cli.TOOL_SCRIPTS),
                       dict(self.cli.TOOL_DESC), set(self.cli.NEEDS_TL_DIR),
                       set(self.cli.TL_DIR_TOOLS))
        self.cli.ALL_GROUP = ["fake"]
        self.cli.TOOL_SCRIPTS["fake"] = self.fake
        self.cli.TOOL_DESC["fake"] = "假检查器"
        self.cli.NEEDS_TL_DIR = set()
        self.cli.TL_DIR_TOOLS = set()

    def tearDown(self):
        (self.cli.ALL_GROUP, scripts, desc, needs, takes) = self._saved
        self.cli.TOOL_SCRIPTS.clear()
        self.cli.TOOL_SCRIPTS.update(scripts)
        self.cli.TOOL_DESC.clear()
        self.cli.TOOL_DESC.update(desc)
        self.cli.NEEDS_TL_DIR = needs
        self.cli.TL_DIR_TOOLS = takes

    def _run(self, extra=()):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.cli.run_all([self.project, "-l", "schinese", "--json",
                                   "--no-log", *extra])
        return rc, buf.getvalue()

    def test_json_is_pure_and_parsable(self):
        rc, out = self._run()
        self.assertEqual(rc, 0)
        payload = json.loads(out)          # 有任何杂质就会在这里炸
        self.assertEqual(payload["command"], "all")
        self.assertEqual(payload["summary"]["ok"], 1)
        self.assertTrue(payload["summary"]["all_green"])
        self.assertEqual(payload["checks"][0]["name"], "fake")

    def test_issues_exit_1_with_counts(self):
        rc, out = self._run(("--fail",))
        self.assertEqual(rc, 1)
        payload = json.loads(out)
        check = payload["checks"][0]
        self.assertEqual(check["status"], all_report.ISSUES)
        self.assertEqual(check["counts"]["issue_total"], 2)
        self.assertFalse(payload["summary"]["all_green"])

    def test_text_mode_still_prints_human_summary(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = self.cli.run_all([self.project, "-l", "schinese", "--no-log"])
        out = buf.getvalue()
        self.assertEqual(rc, 0)
        self.assertIn("汇总", out)
        self.assertIn("通过 1", out)

    def test_default_text_is_compact_verbose_restores_echo(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.cli.run_all([self.project, "-l", "schinese", "--no-log", "--fail"])
        compact = buf.getvalue()
        self.assertNotIn("== [崩溃] 插值 (2 处) ==", compact)   # 不打检查器原文
        self.assertIn("共 2 处问题", compact)                  # 结论在
        self.assertIn("a.rpy:12: x", compact)                  # 证据行在

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.cli.run_all([self.project, "-l", "schinese", "--no-log",
                              "-v", "--fail"])
        verbose = buf.getvalue()
        self.assertIn("== [崩溃] 插值 (2 处) ==", verbose)


if __name__ == "__main__":
    unittest.main(verbosity=2)