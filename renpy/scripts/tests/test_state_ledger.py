#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""状态账本契约：原子写、幂等推进、结构体检、坏文件不静默。

守的是「跨会话续跑不会因为手写 JSON 而重复或跳批」这条。所以每条用例都对着
一个具体失效模式写：同一批推进两次 → 只留一条；写到一半崩 → 旧账本还在；
账本被编辑器改坏 → 报错退出 2，而不是当成空账本从头再来。
"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_SHARED = os.path.join(_TOOLS, "shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)

import state_ledger as SL  # noqa: E402


class _TmpProject(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = self.tmp.name
        os.makedirs(os.path.join(self.project, "game"), exist_ok=True)

    def run_cli(self, *args):
        """跑 SL.main 但吞掉它的输出（用例只关心返回值与落盘结果）。"""
        with redirect_stdout(io.StringIO()):
            return SL.main(list(args))

    def path(self, flow="translate"):
        return SL.ledger_path(self.project, flow)


class TestRoundTrip(_TmpProject):
    def test_init_creates_ledger_in_cache(self):
        rc = SL.main(["init", self.project, "--phase", "T0", "--next", "T0 摸底"])
        self.assertEqual(rc, 0)
        self.assertTrue(os.path.isfile(self.path()))
        self.assertTrue(self.path().replace(os.sep, "/").endswith(
            "/.cache/translate_state.json"))
        data = SL.load(self.project)
        self.assertEqual(data["flow"], "translate")
        self.assertEqual(data["phase"], "T0")
        self.assertEqual(data["next"], "T0 摸底")

    def test_three_flows_do_not_collide(self):
        SL.main(["init", self.project, "--flow", "polish"])
        SL.save(self.project, SL.empty_ledger("creation"), "creation")
        self.assertTrue(os.path.isfile(SL.ledger_path(self.project, "polish")))
        self.assertTrue(os.path.isfile(SL.ledger_path(self.project, "creation")))
        self.assertIsNone(SL.load(self.project, "translate"))

    def test_advance_is_idempotent(self):
        """同一批推进两次只留一条——重试安全是这条的全部意义。"""
        SL.main(["init", self.project])
        for _ in range(2):
            SL.main(["advance", self.project, "--done", "T2 第 7 批",
                     "--next", "T2 第 8 批"])
        data = SL.load(self.project)
        self.assertEqual(data["done"], ["T2 第 7 批"])
        self.assertEqual(data["next"], "T2 第 8 批")

    def test_decide_overwrites_same_key(self):
        SL.main(["init", self.project])
        SL.main(["decide", self.project, "--set", "route=① AI 直接翻"])
        SL.main(["decide", self.project, "--set", "route=② 人工"])
        data = SL.load(self.project)
        self.assertEqual(data["decisions"]["route"], "② 人工")
        self.assertEqual(len(data["decisions"]), 1)

    def test_updated_stamp_refreshes(self):
        SL.main(["init", self.project])
        SL.save(self.project, SL.load(self.project))
        data = SL.load(self.project)
        self.assertRegex(data["updated"], r"^\d{4}-\d{2}-\d{2}$")


class TestSafety(_TmpProject):
    def test_bak_kept_before_overwrite(self):
        SL.main(["init", self.project])
        SL.main(["advance", self.project, "--done", "T1 术语表"])
        bak = self.path() + ".bak"
        self.assertTrue(os.path.isfile(bak), "覆盖前必须留 .bak")
        with open(bak, encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["done"], [])

    def test_no_tmp_file_left_behind(self):
        SL.main(["init", self.project])
        SL.main(["advance", self.project, "--done", "T0 摸底"])
        self.assertFalse(os.path.exists(self.path() + ".tmp"))

    def test_corrupt_json_raises_instead_of_resetting(self):
        os.makedirs(os.path.dirname(self.path()), exist_ok=True)
        with open(self.path(), "w", encoding="utf-8") as fh:
            fh.write('{"flow": "translate", "done": [')
        with self.assertRaises(SL.LedgerError):
            SL.load(self.project)

    def test_corrupt_json_exits_2_with_message(self):
        os.makedirs(os.path.dirname(self.path()), exist_ok=True)
        with open(self.path(), "w", encoding="utf-8") as fh:
            fh.write("not json at all")
        err = io.StringIO()
        with redirect_stderr(err):
            rc = SL.main(["show", self.project])
        self.assertEqual(rc, 2)
        self.assertIn("不是合法 JSON", err.getvalue())

    def test_init_refuses_to_clobber_without_force(self):
        SL.main(["init", self.project])
        SL.main(["advance", self.project, "--done", "T0 摸底"])
        err = io.StringIO()
        with redirect_stderr(err):
            rc = SL.main(["init", self.project])
        self.assertEqual(rc, 2)
        self.assertEqual(SL.load(self.project)["done"], ["T0 摸底"])

    def test_missing_project_dir_is_argument_error(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = SL.main(["show", os.path.join(self.project, "nope")])
        self.assertEqual(rc, 2)


class TestNormalizeAndValidate(_TmpProject):
    def test_legacy_ledger_without_fields_is_readable(self):
        os.makedirs(os.path.dirname(self.path()), exist_ok=True)
        with open(self.path(), "w", encoding="utf-8") as fh:
            json.dump({"phase": "T2", "done": ["T0", "T0", " T1 "]}, fh,
                      ensure_ascii=False)
        data = SL.load(self.project)
        self.assertEqual(data["flow"], "translate")
        self.assertEqual(data["done"], ["T0", "T0", "T1"])
        self.assertEqual(data["decisions"], {})
        self.assertEqual(data["next"], "")

    def test_validate_names_the_problems(self):
        data = SL.normalize({"flow": "translate", "phase": "TX", "done": [],
                             "next": "", "decisions": {}, "updated": ""},
                            "translate")
        problems = SL.validate(data, "translate")
        joined = " ".join(problems)
        self.assertIn("next 为空", joined)
        self.assertIn("done 为空", joined)
        self.assertIn("缺 updated", joined)
        self.assertIn("不在", joined)

    def test_check_exit_1_when_problems(self):
        os.makedirs(os.path.dirname(self.path()), exist_ok=True)
        with open(self.path(), "w", encoding="utf-8") as fh:
            json.dump({"flow": "translate", "phase": "T2", "done": [],
                       "next": "", "decisions": {}}, fh)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(SL.main(["check", self.project]), 1)

    def test_check_exit_0_when_healthy(self):
        SL.main(["init", self.project, "--next", "T0 摸底"])
        SL.main(["advance", self.project, "--done", "T0 摸底"])
        with redirect_stdout(io.StringIO()):
            self.assertEqual(SL.main(["check", self.project]), 0)


class TestOutput(_TmpProject):
    def test_show_json_is_machine_readable(self):
        SL.main(["init", self.project, "--next", "T0 摸底"])
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = SL.main(["show", self.project, "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["exists"])
        self.assertEqual(payload["next"], "T0 摸底")
        self.assertEqual(payload["phase"], "T0")

    def test_show_missing_ledger_is_not_an_error(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = SL.main(["show", self.project, "--json"])
        self.assertEqual(rc, 0)
        self.assertFalse(json.loads(buf.getvalue())["exists"])

    def test_advance_without_any_field_is_rejected(self):
        err = io.StringIO()
        with redirect_stderr(err):
            rc = SL.main(["advance", self.project])
        self.assertEqual(rc, 2)
        self.assertIn("至少要给", err.getvalue())

    def test_unknown_action_exit_2(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(SL.main(["frobnicate", self.project]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)