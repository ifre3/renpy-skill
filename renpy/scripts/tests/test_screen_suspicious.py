#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""screen_suspicious.py 翻译腔/书面腔规则评分与 CLI 契约回归。

覆盖维度：
1. 书面腔规则组（2026-11-28，配套「默认口语化」护栏）：高权重单命中即候选、
   低权重需叠加、口语行零分、之前/之类类合法词不误伤
2. 原有通道不回退：被动句/英文残留/长度比/未翻译通道照旧
3. CLI 端到端：真实 tl 目录 → candidates.json 锚点齐全

运行（仅用标准库）::

    cd scripts/tests
    python -m unittest test_screen_suspicious -v
"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_HERE = Path(__file__).resolve().parent          # scripts/tests
_TOOLS = _HERE.parent                           # scripts
for p in (_TOOLS, _TOOLS / "polish"):
    s = str(p)
    if s not in sys.path:
        sys.path.insert(0, s)

import screen_suspicious as ss  # noqa: E402


def _entry(orig, trans, **kw):
    e = {"file": "test.rpy", "line": 10, "src_line": 11, "type": "cd",
         "orig": orig, "trans": trans, "char": "e"}
    e.update(kw)
    return e


class TestWrittenRegister(unittest.TestCase):
    """书面腔规则组：命中与评分。"""

    def test_high_weight_word_alone_is_candidate(self):
        score, hits, _ = ss.entry_score(_entry("Then he left.", "随即他就离开了。"))
        self.assertIn("书面词:随即", hits)
        self.assertGreaterEqual(score, 2)

    def test_colloquial_line_clean(self):
        score, hits, _ = ss.entry_score(_entry("Then he left.", "然后他就走了。"))
        self.assertEqual(score, 0)
        self.assertEqual(hits, [])

    def test_low_weight_needs_company(self):
        """低权重（1）单命中不过默认阈值——控噪声。"""
        score, hits, _ = ss.entry_score(_entry("However...", "然而，事情就是这样。"))
        self.assertIn("书面词:然而", hits)
        self.assertLess(score, 2)
        # 叠加低权重规则（这里用被动句）后过阈值
        score2, hits2, _ = ss.entry_score(
            _entry("However, it was found.", "然而，它被发现是错误的。"))
        self.assertGreaterEqual(score2, 2)

    def test_multiple_written_words_stack(self):
        score, hits, _ = ss.entry_score(
            _entry("He smiled.", "他不禁顿时露出了笑容。"))
        self.assertGreaterEqual(score, 4)
        self.assertGreaterEqual(len([h for h in hits if h.startswith("书面词")]), 2)

    def test_legit_words_not_flagged(self):
        """之前/之一/一般 等含常见字的合法词不误伤。"""
        score, hits, _ = ss.entry_score(
            _entry("I'll go after this one.", "这一批之后我再去。"))
        self.assertEqual(score, 0)

    def test_written_words_in_context_of_full_rule_set(self):
        """原有规则不回退：书面词行同时命中被动句时叠加。"""
        score, hits, _ = ss.entry_score(
            _entry("Suddenly, the door was closed.", "门顿时被关上了。"))
        self.assertIn("书面词:顿时", hits)
        self.assertIn("被动句", hits)

    def test_written_structure_rules(self):
        """2026-11-29 增补的结构级规则：进行+动词 / 在…方面 / 书面套语。"""
        score, hits, _ = ss.entry_score(
            _entry("We should conduct an investigation.", "我们应当进行调查工作。"))
        self.assertIn("书面结构:进行+动词", hits)
        score2, hits2, _ = ss.entry_score(
            _entry("In this regard, it matters.", "在这方面，这很要紧。"))
        self.assertIn("书面结构:在…方面", hits2)
        score3, hits3, _ = ss.entry_score(
            _entry("It is worth noting that he left.", "值得注意的是，他离开了。"))
        self.assertIn("书面套语", hits3)

    def test_structure_rules_not_counted_as_written_word(self):
        """结构级前缀「书面结构:/书面套语」不算「书面词:」——分档口径只数单词级。"""
        _score, hits, _ = ss.entry_score(
            _entry("We should conduct an investigation.", "我们应当进行调查工作。"))
        self.assertFalse(any(h.startswith("书面词") for h in hits))

    def test_direct_translation_words_flagged(self):
        """2026-11-29 二次增补：并非/即便/想必 等直译腔（本地实测有锚点）。"""
        for trans in ("这并非我的本意。", "即便这样也无所谓。", "想必你也猜到了。"):
            _score, hits, _ = ss.entry_score(_entry("x", trans))
            self.assertTrue(any(h.startswith("书面词") for h in hits),
                            f"应命中书面词: {trans} -> {hits}")
        _s, hits, _ = ss.entry_score(_entry("x", "这并非我的本意。"))
        self.assertIn("书面词:并非", hits)

    def test_natural_spoken_words_not_flagged(self):
        """反例：竟然/忍不住/恐怕/轻轻 是自然口语，绝不能当书面腔误报。"""
        for trans in ("他竟然真的来了。", "我忍不住笑了。", "恐怕不行啊。",
                      "她轻轻叹了口气。"):
            score, hits, _ = ss.entry_score(_entry("x", trans))
            self.assertFalse(any(h.startswith("书面词") for h in hits),
                             f"口语词不该命中: {trans} -> {hits}")


class TestAIisms(unittest.TestCase):
    """AI 套话规则组（2026-11-30）：高权重单命中、口语零分、前缀独立。"""

    def test_high_weight_ai_word_alone(self):
        score, hits, _ = ss.entry_score(
            _entry("Besides, he left a letter.", "此外，他还留下了一封信。"))
        self.assertIn("AI套话:此外", hits)
        self.assertGreaterEqual(score, 2)

    def test_negative_parallelism(self):
        _score, hits, _ = ss.entry_score(
            _entry("It's not just a shoe, it's a promise.",
                   "这不仅仅是一双鞋，而是对自律的承诺。"))
        self.assertIn("AI套话:不是…而是…", hits)

    def test_dash_pile_and_abstract_adverb(self):
        _s1, hits1, _ = ss.entry_score(
            _entry("He — the man — left.", "他——那个男人——走了。"))
        self.assertIn("AI套话:破折号≥2", hits1)
        _s2, hits2, _ = ss.entry_score(
            _entry("She changed it greatly.", "她极大地改变了这一切。"))
        self.assertIn("AI套话:抽象副词", hits2)

    def test_natural_spoken_not_flagged(self):
        for trans in ("我不太清楚。", "然后他就走了。", "她没抬头。", "他低着头，没说话。"):
            _score, hits, _ = ss.entry_score(_entry("x", trans))
            self.assertFalse(any(h.startswith("AI套话") for h in hits),
                             f"口语行不该命中 AI 套话: {trans} -> {hits}")

    def test_ai_prefix_not_counted_as_written_word(self):
        """「AI套话:」前缀独立于「书面词:」，不参与档位统计。"""
        _score, hits, _ = ss.entry_score(
            _entry("Besides, it matters.", "此外，这点很重要。"))
        self.assertTrue(any(h.startswith("AI套话") for h in hits))
        self.assertFalse(any(h.startswith("书面词") for h in hits))


class TestUntranslatedChannel(unittest.TestCase):
    """原有未翻译通道不回退。"""

    def test_same_as_source_flagged(self):
        score, hits, unt = ss.entry_score(
            _entry("Where did everyone go?", "Where did everyone go?"))
        self.assertTrue(unt)


class TestOrigSideSignals(unittest.TestCase):
    """原文侧信号（2026-12-06）：习语词表 + 句尾省略，扫英文原文。

    动机：AfterDark 0.26 三次玩家截图反馈（officially cannot catch a break /
    sells itself / "Back then, he still had reasons to."）译文侧语法通顺，
    中文规则全部漏检——只有扫原文才能进候选池。
    """

    def test_sentence_final_to_ellipsis(self):
        """句尾裸 to = 省略式回答，省掉的动词靠上文补全。"""
        score, hits, _ = ss.entry_score(
            _entry("Back then, he still had reasons to.", "当初，他仍然有理由这样做。"))
        self.assertIn("原文侧省略:句尾to", hits)
        self.assertGreaterEqual(score, 3)

    def test_idiom_sells_itself(self):
        score, hits, _ = ss.entry_score(
            _entry("preventing the end of the world pretty much sells itself, buddy.",
                   "阻止世界末日基本上就是自己说话的最好宣传，伙计。"))
        self.assertIn("原文侧习语:sells itself", hits)
        self.assertGreaterEqual(score, 2)

    def test_idiom_catch_a_break(self):
        score, hits, _ = ss.entry_score(
            _entry("You officially cannot catch a fucking break.",
                   "你官方地无法得到喘息。"))
        self.assertIn("原文侧习语:catch a break", hits)
        self.assertGreaterEqual(score, 2)

    def test_idiom_case_insensitive(self):
        _, hits, _ = ss.entry_score(
            _entry("IT SELLS ITSELF.", "它自己说话的最好宣传。"))
        self.assertIn("原文侧习语:sells itself", hits)

    def test_plain_sentence_no_false_positive(self):
        score, hits, _ = ss.entry_score(_entry("Then he left.", "然后他就走了。"))
        self.assertEqual(score, 0)
        self.assertFalse([h for h in hits if h.startswith("原文侧")])

    def test_mid_sentence_to_not_flagged(self):
        """非句尾 to（不定式）不报。"""
        _, hits, _ = ss.entry_score(
            _entry("I want to go home.", "我想回家。"))
        self.assertFalse([h for h in hits if h.startswith("原文侧")])


class TestCli(unittest.TestCase):
    """CLI 端到端：真实 tl 目录。"""

    def test_end_to_end_written_word_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tl = root / "tl" / "schinese"
            tl.mkdir(parents=True)
            (tl / "script.rpy").write_text(
                "translate schinese:\n\n"
                '    # e "Immediately, he turned around."\n'
                '    e "随即他转过身去。"\n'
                '    # e "See you."\n'
                '    e "回头见。"\n',
                encoding="utf-8")
            out = root / "candidates.json"
            r = subprocess.run(
                [sys.executable, str(_TOOLS / "polish" / "screen_suspicious.py"),
                 str(tl), "-o", str(out)],
                capture_output=True, text=True, encoding="utf-8", errors="replace")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            data = json.loads(out.read_text(encoding="utf-8"))
            suspects = data if isinstance(data, list) else data.get("candidates", [])
            self.assertTrue(any("随即" in str(e.get("trans", "")) for e in suspects))
            hit = next(e for e in suspects if "随即" in str(e.get("trans", "")))
            self.assertIn("书面词:随即", hit["hits"])


if __name__ == "__main__":
    unittest.main()
