#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""review_fixes 回归：改动行语义抽检单 + prompt 语义方向护栏。

背景（2026-11-24 Dissonance 0.14 实测）：结构守恒门只查标签/插值/格式符，
语义方向翻转（"I start downing drinks" → 「轮到我被灌酒」）穿过全部门禁落盘；
「每批随机抽 10 行」在改动率 ~10% 的库里抽不到改动行。本文件钉住：

1. 抽检对象 = **fixes 改动行**（未改动/无锚点不算），方向词信号行全部优先入单；
2. 抽样确定性（同种子同结果），补足到 n，--all 全量；
3. 核对单含 EN/旧/新 + 五项清单 + 单行修正指引（不是再润一轮）；
4. render_prompt 模板带「语义方向不得翻转」护栏（预防层，与抽检层配套）。

运行::

    cd renpy/scripts/tests
    python -m unittest test_review_fixes -v
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_POLISH = os.path.join(_TOOLS, "polish")
if _POLISH not in sys.path:
    sys.path.insert(0, _POLISH)

import review_fixes as R  # noqa: E402
import plan_batches as P  # noqa: E402


def _e(file, line, orig="Hi", trans="嗨"):
    return {"file": file, "line": line, "type": "tb",
            "orig": orig, "trans": trans, "char": ""}


class TestDirectionDelta(unittest.TestCase):
    def test_passive_added_is_flagged(self):
        """实测案例：主动「我开始灌酒」→ 被动「轮到我被灌酒」。"""
        d = R.direction_delta("接下来就是我开始灌酒的部分了吧",
                              "接下来就是轮到我被灌酒的部分了吧")
        self.assertIn("被+1", d)

    def test_negation_flip_is_flagged(self):
        d = R.direction_delta("我会去的", "我不会去的")
        self.assertIn("不+1", d)

    def test_pure_rewording_has_no_signal(self):
        d = R.direction_delta("我跟你一样是一头雾水", "我和你一样满头雾水")
        self.assertEqual(d, [])

    def test_signal_is_symmetric(self):
        """去掉「被」也是信号（被动→主动同样要人看）。"""
        d = R.direction_delta("他被老师叫走了", "老师叫他走了")
        self.assertIn("被-1", d)


class TestChangedEntries(unittest.TestCase):
    def test_unchanged_and_missing_excluded(self):
        pool = [_e("a.rpy", 1, trans="旧"), _e("a.rpy", 2)]
        fixes = {"a.rpy:1": "新", "a.rpy:2": "嗨", "a.rpy:99": "无锚点"}
        changed, unchanged, missing = R.changed_entries(pool, fixes)
        self.assertEqual([c["line"] for c in changed], [1])
        self.assertEqual(unchanged, ["a.rpy:2"])
        self.assertEqual(missing, ["a.rpy:99"])

    def test_changed_carries_en_old_new(self):
        pool = [_e("a.rpy", 1, orig="Hello", trans="嗨")]
        changed, _, _ = R.changed_entries(pool, {"a.rpy:1": "你好"})
        self.assertEqual(changed[0]["orig"], "Hello")
        self.assertEqual(changed[0]["old"], "嗨")
        self.assertEqual(changed[0]["new"], "你好")


class TestPickReview(unittest.TestCase):
    def _pool_fixes(self):
        pool = [_e("a.rpy", i, trans=f"旧{i}") for i in range(1, 21)]
        fixes = {f"a.rpy:{i}": f"新{i}" for i in range(1, 21)}
        fixes["a.rpy:3"] = "旧3被改了"  # 方向词信号行
        return pool, fixes

    def test_flagged_rows_all_included_first(self):
        pool, fixes = self._pool_fixes()
        changed, _, _ = R.changed_entries(pool, fixes)
        rows = R.pick_review(changed, n=3)
        self.assertEqual(rows[0]["line"], 3)
        self.assertEqual(len(rows), 3)

    def test_flagged_exceeding_n_keeps_all(self):
        pool = [_e("a.rpy", i, trans=f"旧{i}") for i in range(1, 6)]
        fixes = {f"a.rpy:{i}": f"旧{i}被改" for i in range(1, 6)}
        changed, _, _ = R.changed_entries(pool, fixes)
        rows = R.pick_review(changed, n=2)
        self.assertEqual(len(rows), 5)

    def test_deterministic_with_seed(self):
        pool, fixes = self._pool_fixes()
        changed, _, _ = R.changed_entries(pool, fixes)
        a = R.pick_review(changed, n=5, seed=7)
        b = R.pick_review(changed, n=5, seed=7)
        self.assertEqual([r["line"] for r in a], [r["line"] for r in b])

    def test_all_mode_lists_every_changed(self):
        pool, fixes = self._pool_fixes()
        changed, _, _ = R.changed_entries(pool, fixes)
        self.assertEqual(len(R.pick_review(changed, all_rows=True)), 20)


class TestSheetAndCLI(unittest.TestCase):
    def test_sheet_contains_evidence_and_checklist(self):
        rows = [{"file": "a.rpy", "line": 1, "orig": "Hello",
                 "old": "嗨", "new": "你好", "flags": ["被+1"]}]
        md = R.render_sheet(rows, "fixes_001",
                            {"changed": 1, "unchanged": 0, "missing": 0})
        for needle in ("Hello", "嗨", "你好", "⚠", "被+1",
                       "pass / fix / revert", "不是再润一轮"):
            self.assertIn(needle, md)
        self.assertEqual(len(R.CHECKLIST), 5)

    def test_main_writes_sheet_and_json(self):
        with tempfile.TemporaryDirectory() as d:
            pool_p = Path(d, "pool.json")
            fix_p = Path(d, "fixes.json")
            pool_p.write_text(json.dumps([_e("a.rpy", 1, "Hello", "嗨")],
                                         ensure_ascii=False), encoding="utf-8")
            fix_p.write_text(json.dumps({"a.rpy:1": "你好"}, ensure_ascii=False),
                             encoding="utf-8")
            out = Path(d, "review.md")
            js = Path(d, "review.json")
            rc = R.main(["--pool", str(pool_p), "--fixes", str(fix_p),
                         "-o", str(out), "--json", str(js)])
            self.assertEqual(rc, 0)
            self.assertIn("你好", out.read_text(encoding="utf-8"))
            self.assertEqual(len(json.loads(js.read_text(encoding="utf-8"))), 1)

    def test_main_empty_fixes_is_zero_not_error(self):
        with tempfile.TemporaryDirectory() as d:
            pool_p = Path(d, "pool.json")
            fix_p = Path(d, "fixes.json")
            pool_p.write_text("[]", encoding="utf-8")
            fix_p.write_text("{}", encoding="utf-8")
            out = Path(d, "review.md")
            rc = R.main(["--pool", str(pool_p), "--fixes", str(fix_p),
                         "-o", str(out)])
            self.assertEqual(rc, 0)
            self.assertIn("无改动行", out.read_text(encoding="utf-8"))

    def test_main_bad_input_returns_2(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d, "bad.json")
            bad.write_text("{not json", encoding="utf-8")
            rc = R.main(["--pool", str(bad), "--fixes", str(bad)])
            self.assertEqual(rc, 2)


class TestPromptDirectionGuard(unittest.TestCase):
    """预防层：render_prompt 模板必须带语义方向护栏（与抽检层配套）。"""

    def test_prompt_forbids_direction_flip(self):
        items = [{"file": "a.rpy", "line": 1, "type": "tb",
                  "orig": "Hi", "trans": "嗨", "char": ""}]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertIn("语义方向不得翻转", md)
        self.assertIn("主动↔被动", md)
        self.assertIn("默认口语化", md)
        self.assertIn("不要把口语台词写得文绉绉", md)

    def test_prompt_guards_register_and_meme(self):
        """2026-11-29 语体护栏：角色语域不一刀切 + 口语化不等于套网络梗。"""
        items = [{"file": "a.rpy", "line": 1, "type": "tb",
                  "orig": "Hi", "trans": "嗨", "char": "e"}]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertIn("语域跟随角色", md)
        self.assertIn("官僚", md)
        self.assertIn("判「不用改」", md)
        self.assertIn("口语化 ≠ 网络梗", md)
        self.assertIn("长线产品", md)

    def test_prompt_requires_orig_check_for_semantic_edits(self):
        """2026-11-25 实证：Tier A 只看译文的"流畅改写"曾把 up here 改成
        方向反转（抽检漏放，全量审计才抓到）——模板必须把"语义敏感改动
        先读 tl 原文注释"写成硬指令，并把兑底从抽检改为轮末全量审计。"""
        items = [{"file": "a.rpy", "line": 1, "type": "tb",
                  "orig": "Hi", "trans": "嗨", "char": ""}]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertIn("语义敏感改动先读原文", md)
        self.assertIn("英文原文", md)
        self.assertIn("轮末全量审计", md)
        self.assertNotIn("其余留给抽检", md)

    def test_prompt_declares_worker_boundary(self):
        """扇出安全：prompt 必须声明审稿者只交 fixes，写操作归分发者。

        旧版尾部写「回填走 apply」，等于邀请子代理自己写 tl——单写者原则
        （账本/.bak 不并发）靠这行声明 + 交接契约（translation_polish §9）守。
        """
        items = [{"file": "a.rpy", "line": 1, "type": "tb",
                  "orig": "Hi", "trans": "嗨", "char": ""}]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertIn("只产出 fixes.json", md)
        self.assertIn("不要自己跑 apply", md)
        self.assertIn("分发者", md)

    def test_prompt_carries_reread_cadence(self):
        """2026-12-10 防漂移：长会话连跑时模型会被自己前几批的产出带偏
        （逐行找茬 / 书面腔回流 / 凑改动），prompt 必须带「每 2 批重读提示词」
        的复位节拍，且明确重读哪几段、不额外产出内容。"""
        items = [{"file": "a.rpy", "line": 1, "type": "tb",
                  "orig": "Hi", "trans": "嗨", "char": ""}]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertIn("重读节拍", md)
        self.assertIn("每审完 2 批", md)
        self.assertIn("你的角色", md)
        self.assertIn("禁止改动", md)
        self.assertIn("逐行找茬", md)
        self.assertIn("凑改动", md)


class TestReasonClassification(unittest.TestCase):
    """改动分流：style / hard / mixed / unknown；只做账本统计，不改判定。"""

    def test_hits_style(self):
        self.assertEqual(
            R.classify_reason("随即他走了", "他马上走了", ["书面词:随即"]),
            "style")

    def test_hits_hard(self):
        self.assertEqual(
            R.classify_reason("Kosei 说", "伟世说", ["外文残留"]), "hard")

    def test_hits_mixed(self):
        self.assertEqual(
            R.classify_reason("Kosei 随即说", "伟世马上说",
                              ["外文残留", "书面词:随即"]), "mixed")

    def test_fallback_style_and_hard(self):
        self.assertEqual(R.classify_reason("随即他走了", "他马上走了"), "style")
        self.assertEqual(R.classify_reason("Kosei said", "伟世说"), "hard")

    def test_tags_do_not_trigger_hard(self):
        self.assertEqual(
            R.classify_reason("{size=16}你好{/size}", "{size=16}您好{/size}"),
            "style")

    def test_no_hard_signal_defaults_style(self):
        self.assertEqual(R.classify_reason("你好", "您好"), "style")


class TestAuditCounts(unittest.TestCase):
    def test_counts_and_rate(self):
        pool = [_e("a.rpy", i, trans=f"旧{i}") for i in range(1, 11)]
        fixes = {f"a.rpy:{i}": f"新{i}" for i in range(1, 4)}
        stats = R.audit_counts(pool, fixes)
        self.assertEqual(stats["pool"], 10)
        self.assertEqual(stats["changed"], 3)
        self.assertEqual(stats["not_output"], 7)
        self.assertEqual(stats["change_rate"], 0.3)

    def test_explicit_unchanged_and_missing(self):
        pool = [_e("a.rpy", 1, trans="旧"), _e("a.rpy", 2, trans="旧")]
        fixes = {"a.rpy:1": "旧", "a.rpy:99": "新"}
        stats = R.audit_counts(pool, fixes)
        self.assertEqual(stats["changed"], 0)
        self.assertEqual(stats["explicit_unchanged"], 1)
        self.assertEqual(stats["missing"], 1)
        self.assertEqual(stats["change_rate"], 0.0)

    def test_reasons_summarized(self):
        pool = [_e("a.rpy", 1, trans="随即他走了"),
                _e("a.rpy", 2, trans="Kosei 说")]
        fixes = {"a.rpy:1": "他马上走了", "a.rpy:2": "伟世说"}
        stats = R.audit_counts(pool, fixes)
        self.assertEqual(stats["reasons"], {"style": 1, "hard": 1})


class TestAuditCLI(unittest.TestCase):
    def test_audit_json_with_compare(self):
        with tempfile.TemporaryDirectory() as d:
            p1 = Path(d, "ctrl.json")
            f1 = Path(d, "ctrl_fixes.json")
            p2 = Path(d, "batch.json")
            f2 = Path(d, "batch_fixes.json")
            p1.write_text(json.dumps(
                [_e("a.rpy", i, trans=f"旧{i}") for i in range(1, 5)],
                ensure_ascii=False), encoding="utf-8")
            f1.write_text(json.dumps(
                {"a.rpy:1": "新1", "a.rpy:2": "新2"}, ensure_ascii=False),
                encoding="utf-8")
            p2.write_text(json.dumps(
                [_e("a.rpy", i, trans=f"旧{i}") for i in range(1, 5)],
                ensure_ascii=False), encoding="utf-8")
            f2.write_text(json.dumps(
                {f"a.rpy:{i}": f"新{i}" for i in range(1, 4)},
                ensure_ascii=False), encoding="utf-8")
            out = Path(d, "audit.json")
            rc = R.main(["--audit", "--pool", str(p1), "--fixes", str(f1),
                         "--compare-pool", str(p2), "--compare-fixes", str(f2),
                         "--audit-json", str(out)])
            self.assertEqual(rc, 0)
            data = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(data["target"]["changed"], 2)
            self.assertEqual(data["target"]["change_rate"], 0.5)
            self.assertEqual(data["compare"]["changed"], 3)
            self.assertEqual(data["compare"]["change_rate"], 0.75)

    def test_sheet_marks_reason(self):
        rows = [{"file": "a.rpy", "line": 1, "orig": "Hello",
                 "old": "随即", "new": "马上", "flags": [], "reason": "style"}]
        md = R.render_sheet(rows, "fixes_001",
                            {"changed": 1, "unchanged": 0, "missing": 0})
        self.assertIn("【style】", md)


if __name__ == "__main__":
    unittest.main(verbosity=2)