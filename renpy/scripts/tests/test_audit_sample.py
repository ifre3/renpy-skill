# -*- coding: utf-8 -*-
"""人工抽样评分：分层抽样确定性与 MQM 汇总口径回归。

覆盖三件事：
1. 抽样：同种子同样本、hard 优先、按文件限额、短句过滤只作用于 style/clean；
2. 评分单：只读锚点 + EN/ZH 对照 + 五项清单齐全；
3. 汇总：严重度权重、应改率/缺陷率、Wilson 区间、缺 dimension 的拒绝与
   --allow-incomplete 的放行、外推只按条目数给出量级。
"""
import json
import os
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_POLISH = os.path.join(_TOOLS, "polish")
import sys

if _POLISH not in sys.path:
    sys.path.insert(0, _POLISH)

import audit_sample as A  # noqa: E402


def _entry(file, line, orig, trans, type_="tb", hits=None):
    e = {"file": file, "line": line, "type": type_, "orig": orig, "trans": trans}
    if hits is not None:
        e["hits"] = hits
    return e


POOL = [
    _entry("a.rpy", 1, "Hello there, how are you doing today?", "你好，今天过得怎么样？"),
    _entry("a.rpy", 2, "I can't help but wonder about it.", "我不禁对此感到好奇。"),
    _entry("a.rpy", 3, "...", "…"),
    _entry("a.rpy", 4, "", ""),
    _entry("b.rpy", 5, "Shut up.", "闭嘴。"),
    _entry("b.rpy", 6, "We need to go now, quickly.", "我们得赶紧走了。"),
    _entry("b.rpy", 7, "That is a very long sentence to audit.", "这是一句很长的待审句子。"),
    _entry("c.rpy", 8, "Sigh…..", "Sigh….."),
]


class TestPlaceholder(unittest.TestCase):
    def test_placeholder_detection(self):
        self.assertTrue(A.is_placeholder("…"))
        self.assertTrue(A.is_placeholder(" ... "))
        self.assertTrue(A.is_placeholder(""))
        self.assertFalse(A.is_placeholder("嗯。"))


class TestClassify(unittest.TestCase):
    def test_hard_takes_precedence_over_style(self):
        keys = {("a.rpy", 1)}
        buckets = A.classify_entries(POOL, style_keys=keys, hard_keys=keys)
        self.assertEqual([e["line"] for e in buckets["hard"]], [1])
        self.assertEqual(buckets["style"], [])

    def test_blank_and_placeholder_excluded(self):
        buckets = A.classify_entries(POOL, set(), set())
        lines = {e["line"] for s in buckets.values() for e in s}
        self.assertNotIn(3, lines)
        self.assertNotIn(4, lines)
        self.assertIn(8, lines)


class TestSample(unittest.TestCase):
    def test_deterministic_same_seed(self):
        a = A.sample_audit(POOL, {}, {}, n_style=2, n_hard=1, n_clean=2, seed=7)
        b = A.sample_audit(POOL, {}, {}, n_style=2, n_hard=1, n_clean=2, seed=7)
        self.assertEqual([i["file"] + ":" + str(i["line"]) for i in a["items"]],
                         [i["file"] + ":" + str(i["line"]) for i in b["items"]])

    def test_ids_and_counts(self):
        a = A.sample_audit(POOL, {("a.rpy", 2): ["书面词:不禁"]},
                           {("c.rpy", 8): ["外文残留"]},
                           n_style=1, n_hard=1, n_clean=6, seed=1)
        ids = [i["id"] for i in a["items"]]
        self.assertEqual(ids[0], "S001")
        self.assertEqual(ids[1], "H001")
        self.assertTrue(all(i.startswith("C") for i in ids[2:]))
        self.assertEqual(a["meta"]["counts"]["hard"]["sampled"], 1)

    def test_per_file_cap(self):
        a = A.sample_audit(POOL, {}, {}, n_style=0, n_hard=0, n_clean=8,
                           seed=3, per_file=1)
        files = [i["file"] for i in a["items"]]
        self.assertEqual(len(files), len(set(files)))

    def test_min_chars_only_filters_style_and_clean(self):
        # 8 行的译文只有 5 字符；style/clean 过滤掉，hard 不受限
        a = A.sample_audit(POOL, {("c.rpy", 8): ["外文残留"]},
                           {("c.rpy", 8): ["外文残留"]},
                           n_style=0, n_hard=1, n_clean=5, seed=1, min_chars=8)
        self.assertEqual(a["meta"]["counts"]["hard"]["sampled"], 1)
        clean_lines = {i["line"] for i in a["items"] if i["stratum"] == "clean"}
        self.assertNotIn(5, clean_lines)

    def test_hits_copied_to_item(self):
        a = A.sample_audit(POOL, {("a.rpy", 2): ["书面词:不禁", "被动句"]},
                           {}, n_style=1, n_hard=0, n_clean=0, seed=1)
        self.assertEqual(a["items"][0]["hits"], ["书面词:不禁", "被动句"])

    def test_sheet_has_bilingual_and_checklist(self):
        a = A.sample_audit(POOL, {}, {}, n_style=1, n_hard=0, n_clean=1, seed=1)
        text = A.render_sheet(a)
        self.assertIn("EN：", text)
        self.assertIn("ZH：", text)
        self.assertIn("verdict：", text)
        self.assertIn("语义/剧情与原文一致", text)


class TestScore(unittest.TestCase):
    def _audit(self, verdicts, strata=None):
        items = []
        for i, v in enumerate(verdicts, 1):
            s = (strata or ["style"] * len(verdicts))[i - 1]
            items.append({"id": f"X{i}", "file": "a.rpy", "line": i,
                          "stratum": s, "orig": "o", "trans": "一二三四五",
                          "verdict": v,
                          "dimension": None if v == "pass" else "fluency",
                          "note": ""})
        return {"meta": {}, "items": items}

    def test_weights_and_rates(self):
        r = A.score_audit(self._audit(["pass", "minor", "major", "critical"]))
        self.assertEqual(r["overall"]["points"], 0 + 1 + 5 + 10)
        self.assertEqual(r["overall"]["defects"], 2)
        self.assertEqual(r["overall"]["changes"], 3)
        self.assertAlmostEqual(r["overall"]["defect_rate"], 0.5)
        self.assertAlmostEqual(r["overall"]["change_rate"], 0.75)
        self.assertEqual(r["severity"]["critical"], 1)

    def test_per_1k_uses_sample_chars(self):
        r = A.score_audit(self._audit(["major", "major"]))
        # 每条 5 字，共 10 字；10 分 → 1000 分/千字
        self.assertAlmostEqual(r["per_1k_chars"], 1000.0)

    def test_wilson_interval(self):
        lo, hi = A.wilson_interval(0, 10)
        self.assertAlmostEqual(lo, 0.0, places=6)
        self.assertLess(hi, 0.35)
        lo, hi = A.wilson_interval(10, 10)
        self.assertGreater(lo, 0.65)
        self.assertAlmostEqual(hi, 1.0, places=6)
        self.assertEqual(A.wilson_interval(0, 0), (0.0, 0.0))

    def test_defect_without_dimension_rejected(self):
        a = self._audit(["major"])
        a["items"][0]["dimension"] = None
        with self.assertRaises(ValueError):
            A.score_audit(a)

    def test_missing_verdict_requires_allow_incomplete(self):
        a = self._audit(["pass", "major"])
        a["items"][1]["verdict"] = None
        with self.assertRaises(ValueError):
            A.score_audit(a)
        r = A.score_audit(a, allow_incomplete=True)
        self.assertEqual(r["scored"], 1)
        self.assertEqual(r["missing"], 1)

    def test_projection_by_entries_only_uses_ci(self):
        a = self._audit(["major", "pass", "pass", "pass"])
        r = A.score_audit(a, project_entries=1000)
        self.assertAlmostEqual(r["projected"]["defect_entries"], 250.0)
        lo, hi = r["projected"]["defect_entries_range"]
        self.assertLess(lo, 250.0)
        self.assertGreater(hi, 250.0)

    def test_strata_summary(self):
        a = self._audit(["major", "pass", "minor", "pass"],
                        ["style", "style", "clean", "clean"])
        r = A.score_audit(a)
        self.assertEqual(r["by_stratum"]["style"]["defects"], 1)
        self.assertEqual(r["by_stratum"]["clean"]["changes"], 1)
        self.assertEqual(r["by_stratum"]["hard"]["n"], 0)


class TestCli(unittest.TestCase):
    def test_sample_and_score_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            pool = os.path.join(tmp, "entries.json")
            with open(pool, "w", encoding="utf-8") as fh:
                json.dump(POOL, fh, ensure_ascii=False)
            style = os.path.join(tmp, "style.json")
            hard = os.path.join(tmp, "hard.json")
            with open(style, "w", encoding="utf-8") as fh:
                json.dump([{"file": "a.rpy", "line": 2, "hits": ["书面词:不禁"]}], fh)
            with open(hard, "w", encoding="utf-8") as fh:
                json.dump([{"file": "c.rpy", "line": 8, "hits": ["外文残留"]}], fh)
            out = os.path.join(tmp, "audit.json")
            sheet = os.path.join(tmp, "audit.md")
            rc = A.main(["sample", pool, "--style", style, "--hard", hard,
                         "--n-style", "1", "--n-hard", "1",
                         "--n-clean", "2", "--seed", "5", "-o", out, "--sheet", sheet])
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(sheet))
            audit = json.load(open(out, encoding="utf-8"))
            self.assertEqual(len(audit["items"]), 4)
            for it in audit["items"]:
                it["verdict"] = "pass"
            with open(out, "w", encoding="utf-8") as fh:
                json.dump(audit, fh, ensure_ascii=False)
            report = os.path.join(tmp, "report.md")
            rc = A.main(["score", out, "-o", report])
            self.assertEqual(rc, 0)
            self.assertIn("缺陷率", open(report, encoding="utf-8").read())

    def test_no_subcommand_returns_2(self):
        self.assertEqual(A.main([]), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
