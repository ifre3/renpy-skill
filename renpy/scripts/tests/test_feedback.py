# -*- coding: utf-8 -*-
"""feedback 通道回归：格式契约、隐私拦截、坏行可见、聚合口径。

这条通道的失效方式是**静默**的：写进去一条看不懂的记录，或拒收时只报一句
「失败」，下一个 AI 就会跳过它——通道存在但没人用。所以这里锁三件事：

1. 拒收必须给出**可改的理由**（不是只有 rc=1）；
2. 收下的记录必须能被 `list`/`stats` 原样读回（写了但读不出等于没写）；
3. `check` 必须真的能看见坏行（否则坏数据越攒越多，且没人发现）。
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
import importlib.util

_HERE = os.path.dirname(os.path.abspath(__file__))
_SHARED = os.path.join(os.path.dirname(_HERE), "shared")

spec = importlib.util.spec_from_file_location(
    "_feedback_under_test", os.path.join(_SHARED, "feedback.py"))
fb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fb)


class _Sandbox(unittest.TestCase):
    """每条用例一个空目录；不碰仓库里真实的 feedback.jsonl。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self._old = os.environ.get("RENPY_FEEDBACK_DIR")
        os.environ["RENPY_FEEDBACK_DIR"] = self._tmp.name
        self.addCleanup(self._restore_env)

    def _restore_env(self):
        if self._old is None:
            os.environ.pop("RENPY_FEEDBACK_DIR", None)
        else:
            os.environ["RENPY_FEEDBACK_DIR"] = self._old

    def _run(self, *argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = fb.main(list(argv))
        return rc, buf.getvalue()

    def _append_raw(self, *lines):
        os.makedirs(fb.dir_path(), exist_ok=True)
        with io.open(fb.file_path(), "a", encoding="utf-8", newline="\n") as fh:
            for line in lines:
                fh.write(line + "\n")


class TestValidate(_Sandbox):

    def _issues(self, **kw):
        entry = dict(ts="2026-12-12T00:00:00+08:00", kind="misjudge",
                     tool="untranslated", symptom="漏报空译文")
        entry.update(kw)
        return fb.validate(entry)

    def test_valid_entry_passes(self):
        self.assertEqual(self._issues(), [])

    def test_unknown_field_rejected(self):
        self.assertTrue(any("未知字段" in s for s in self._issues(game="AfterDark")))

    def test_unknown_kind_rejected_with_choices(self):
        issues = self._issues(kind="随便写")
        self.assertTrue(any("kind 非法" in s for s in issues))

    def test_missing_required_rejected(self):
        issues = self._issues(symptom="  ")
        self.assertTrue(any("symptom" in s for s in issues))

    def test_tool_must_be_an_identifier(self):
        self.assertTrue(any("tool 非法" in s for s in self._issues(tool="../../etc/passwd")))

    def test_length_limit(self):
        self.assertTrue(any("超长" in s for s in self._issues(symptom="x" * 201)))

    def test_privacy_path_intercepted(self):
        for bad in ("D:/games/x", r"\\server\share", "/home/u/game", "/Users/u/game"):
            issues = self._issues(evidence="在 %s 下复现" % bad)
            self.assertTrue(any("路径" in s for s in issues), bad)

    def test_privacy_email_intercepted(self):
        self.assertTrue(any("邮箱" in s for s in self._issues(fix="问 a.b@c.com")))

    def test_control_chars_intercepted(self):
        self.assertTrue(any("控制字符" in s for s in self._issues(symptom="换\n行")))


class TestWriteAndRead(_Sandbox):

    def test_add_then_list_roundtrip(self):
        rc, out = self._run("add", "--kind", "miss", "--tool", "lm_verify",
                            "--symptom", "C 类外部依赖为 0 被当成通过",
                            "--fix", "看 C 段输出，不只看退出码")
        self.assertEqual(rc, 0, out)
        rc, out = self._run("list", "--tail", "5")
        self.assertEqual(rc, 0)
        self.assertIn("lm_verify", out)
        self.assertIn("C 类外部依赖", out)

    def test_add_rejects_and_writes_nothing(self):
        rc, out = self._run("add", "--kind", "nope", "--tool", "x", "--symptom", "s")
        self.assertEqual(rc, 1)
        self.assertIn("kind 非法", out)
        self.assertEqual(fb.entries()[0], [])

    def test_dry_run_does_not_write(self):
        rc, _ = self._run("add", "--dry-run", "--kind", "gotcha", "--tool", "all",
                          "--symptom", "某类报错会在 all 里被归成 skipped")
        self.assertEqual(rc, 0)
        self.assertEqual(fb.entries()[0], [])

    def test_unicode_roundtrip(self):
        ok, _ = fb.add("gotcha", "fonts", "带 {color=} 的名字栏全串匹配失败")
        self.assertTrue(ok)
        self.assertEqual(fb.entries()[0][0]["symptom"], "带 {color=} 的名字栏全串匹配失败")

    def test_absent_file_is_not_an_error(self):
        rc, out = self._run("stats")
        self.assertEqual(rc, 0)
        self.assertIn("暂无", out)


class TestCheckAndStats(_Sandbox):

    def test_check_flags_bad_line_with_line_number(self):
        self._append_raw('{"kind": "misjudge", "tool": "x", "symptom": "s", '
                         '"ts": "2026-12-12T00:00:00+08:00"}',
                         '{"kind": "wrong", "tool": "x", "symptom": "s", '
                         '"ts": "2026-12-12T00:00:00+08:00"}')
        rc, out = self._run("check")
        self.assertEqual(rc, 1)
        self.assertIn("第 2 行", out)
        self.assertIn("kind 非法", out)

    def test_check_flags_duplicates(self):
        for _ in range(2):
            fb.add("miss", "untranslated", "同一句重复不算缺失")
        rc, out = self._run("check")
        self.assertEqual(rc, 1)
        self.assertIn("重复", out)

    def test_stats_counts_and_hot_pair(self):
        fb.add("misjudge", "untranslated", "症状甲")
        fb.add("misjudge", "untranslated", "症状乙")
        fb.add("gotcha", "fonts", "症状丙")
        data = fb.stats()
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["by_kind"]["misjudge"], 2)
        self.assertEqual(data["hot"], ["untranslated/misjudge ×2"])

    def test_bad_line_does_not_kill_the_whole_file(self):
        fb.add("miss", "untranslated", "合法条目")
        self._append_raw("不是 json")
        good, bad = fb.entries()
        self.assertEqual(len(good), 1)
        self.assertEqual(len(bad), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)