# -*- coding: utf-8 -*-
"""direct_polish 安全规则回归：只改 text 段、结构段原样保留。

新增规则（半角省略号→……）与既有标点规则都必须满足两条：
1. 只改文字，不碰 `{tag}` / `[var]` / `%%` / `\\n`；
2. 不制造空串、不吞掉句末语气。
"""
import os
import sys
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_POLISH = os.path.join(os.path.dirname(_HERE), "polish")
if _POLISH not in sys.path:
    sys.path.insert(0, _POLISH)

import direct_polish as D  # noqa: E402


class TestSafeRules(unittest.TestCase):
    def test_halfwidth_question_and_exclamation(self):
        out, hits = D._apply_rules("真的吗?太好了!", D.SAFE_RULES)
        self.assertEqual(out, "真的吗？太好了！")
        self.assertIn("半角?→全角？", hits)

    def test_halfwidth_ellipsis(self):
        out, hits = D._apply_rules("我……等等，不是...这样....", D.SAFE_RULES)
        self.assertIn("……", out)
        self.assertNotIn("...", out)
        self.assertIn("半角省略号→……", hits)

    def test_ellipsis_keeps_decimal_and_abbrev(self):
        out, _ = D._apply_rules("价格 3.5 元，版本 v1.2。", D.SAFE_RULES)
        self.assertEqual(out, "价格 3.5 元，版本 v1.2。")

    def test_structure_tokens_are_protected(self):
        out, _ = D._apply_rules("{i}Wait...{/i}[pn]...", D.SAFE_RULES)
        self.assertIn("{i}", out)
        self.assertIn("{/i}", out)
        self.assertIn("[pn]", out)
        self.assertIn("{i}Wait……{/i}", out)

    def test_if_then_clause_rule(self):
        out, hits = D._apply_rules("如果你想去的话，我们就出发。", D.SAFE_RULES)
        self.assertEqual(out, "如果你想去，我们就出发。")
        self.assertIn("如果…的话→如果…", hits)

    def test_colon_rule_spares_urls_and_emoticons(self):
        """2026-11-30 AfterDark 实测：致谢文案里 URL 被改成 http：//、:D 表情
        被改成：D。URL 整段抠出后再应用规则，任何标点规则都不会碰 URL 内部；
        非规则的 :D 由冒号规则的拉丁守卫保留。"""
        text = "论坛帖子: https://lemmasoft.renai.us/viewtopic.php?f=51&t=1 他说是:D"
        out, hits = D._apply_rules(text, D.SAFE_RULES)
        self.assertIn("https://lemmasoft.renai.us/viewtopic.php?f=51&t=1", out)
        self.assertIn("帖子：", out)
        self.assertIn(":D", out)
        self.assertIn("半角:→全角：", hits)


if __name__ == "__main__":
    unittest.main(verbosity=2)
