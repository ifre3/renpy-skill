#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""plan_batches 回归：钉住三条硬约束（2026-10-11 Dissonance 0.14 实测）。

背景：``references/translation_polish.md`` 的策略一写了「~200 句/批」「在
polish_state.json 维护批次状态」，但此前没有任何脚本产出它们。plan_batches
把切批 / 场景分组 / 提示词装上下文 / 账本合成一次遍历，本文件钉住它
**不能退化**的三条：

1. **场景段不被劈开** —— 实测：tl 里 44,409 个块去哈希后 2,129 个场景名，
   但连续同场景段平均仅约 12 条、最长 223 条。所以「每场景一批」会切成
   3,659 批，比不切还糟；正确形态是**以场景为边界、按上限合并相邻场景**。
   只有单场景超上限才按条切，且必须标 ``split=True``。
2. **已 consumed 的批次不再产出** —— 落实「润色只做一轮，越润越差」。
3. **锚点齐全** —— 批次条目必须能直接进 ``autotranslate.py apply``，
   缺 file/line/type/orig 就会被安全网整批跳过。

外加账本不膨胀（重排未消费批次，而不是无限追加）。

2026-10-18 追加 `TestPolishStructureGate`：``merge_polish.py`` 的结构守恒门。
润色只该改措辞不该动结构，但管线里下游两步（merge、apply）都只核锚点，丢标签
要等回填完跑 tl_check 才发现。规则取自 AiNiee 润色阶段的 ResponseChecker。

运行::

    cd renpy/scripts/tests
    python -m unittest test_polish_batches -v
"""

import contextlib
import io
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

import merge_polish as M  # noqa: E402
import plan_batches as P  # noqa: E402
import review_fixes as R  # noqa: E402

_SHARED = os.path.join(_TOOLS, "shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)
import polish_criteria as PC  # noqa: E402


def _e(file, line, scene_hint=None, char="", orig="Hi", trans="嗨"):
    d = {"file": file, "line": line, "src_line": line + 1,
         "type": "cd" if char else "tb",
         "orig": orig, "trans": trans, "char": char}
    if scene_hint is not None:
        d["scene"] = scene_hint
    return d


class TestPromptTargetLanguage(unittest.TestCase):
    """中文提示词只替换目标语判据，不把中文例句发给非中文目标。"""

    def test_default_keeps_chinese_examples(self):
        prompt = P.render_prompt(1, [_e("a.rpy", 1, "s1")], ["s1"],
                                 False, [], [], None)
        self.assertIn("中文母语者", prompt)
        self.assertIn("『随即』→『马上』", prompt)

    def test_non_chinese_target_has_no_chinese_style_examples(self):
        prompt = P.render_prompt(1, [_e("a.rpy", 1, "s1", trans="こんにちは")],
                                 ["s1"], False, [], [], None,
                                 target_lang="Japanese")
        self.assertIn("Japanese 母语者", prompt)
        self.assertNotIn("『随即』→『马上』", prompt)
        self.assertNotIn("四字格与成语", prompt)
        self.assertIn("接得上吗", prompt)

    def test_translation_prompt_keeps_chinese_for_chinese_target(self):
        from importlib.util import module_from_spec, spec_from_file_location
        path = Path(_TOOLS, "translate", "autotranslate.py")
        spec = spec_from_file_location("autotranslate_prompt_test", path)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        prompt = module.build_plain_system_prompt("English", "Simplified Chinese")
        self.assertIn("English", prompt)
        self.assertIn("Simplified Chinese", prompt)
        self.assertIn("贴合语境", prompt)
        # 不举具体标签名例子，防止小模型给原文没有的句子硬加 {color}/{i} 标签
        for tag_name in ("{i}", "{/i}", "{color", "{s}"):
            self.assertNotIn(tag_name, prompt)

    def test_translation_prompt_removes_chinese_examples_for_other_target(self):
        from importlib.util import module_from_spec, spec_from_file_location
        path = Path(_TOOLS, "translate", "autotranslate.py")
        spec = spec_from_file_location("autotranslate_prompt_test_other", path)
        module = module_from_spec(spec)
        spec.loader.exec_module(module)
        prompt = module.build_plain_system_prompt("English", "Japanese")
        self.assertIn("English", prompt)
        self.assertIn("Japanese", prompt)
        self.assertNotIn("Simplified Chinese", prompt)
        for tag_name in ("{i}", "{/i}", "{color", "{s}"):
            self.assertNotIn(tag_name, prompt)

    def test_cli_lang_writes_target_to_prompt(self):
        with tempfile.TemporaryDirectory() as d:
            pool = Path(d, "pool.json")
            pool.write_text(json.dumps([_e("a.rpy", 1, "s1")], ensure_ascii=False),
                            encoding="utf-8")
            old = sys.argv
            sys.argv = ["plan_batches.py", "--pool", str(pool),
                        "--lang", "japanese", "-o", str(Path(d, "polish"))]
            try:
                P.main()
            finally:
                sys.argv = old
            prompt = Path(d, "polish", "batch_001.prompt.md").read_text(
                encoding="utf-8")
            self.assertIn("Japanese 母语者", prompt)


class TestSceneSegmentation(unittest.TestCase):
    """以场景为边界切段，同一场景的多次出现算多段。"""

    def test_contiguous_same_scene_is_one_segment(self):
        entries = [_e("a.rpy", i, "scene_x") for i in range(1, 6)]
        segs = P.build_scene_segments(entries)
        self.assertEqual(len(segs), 1)
        self.assertEqual(len(segs[0][1]), 5)

    def test_scene_change_starts_new_segment(self):
        entries = ([_e("a.rpy", i, "s1") for i in range(1, 4)]
                   + [_e("a.rpy", i, "s2") for i in range(4, 7)])
        segs = P.build_scene_segments(entries)
        self.assertEqual(len(segs), 2)

    def test_same_scene_twice_is_two_segments(self):
        """场景在文件里出现两次 → 两个段，不硬合并（它们本来不连续）。"""
        entries = ([_e("a.rpy", i, "s1") for i in range(1, 4)]
                   + [_e("a.rpy", i, "s2") for i in range(4, 7)]
                   + [_e("a.rpy", i, "s1") for i in range(7, 10)])
        segs = P.build_scene_segments(entries)
        self.assertEqual(len(segs), 3)

    def test_file_change_starts_new_segment(self):
        entries = [_e("a.rpy", 1, "s1"), _e("b.rpy", 2, "s1")]
        self.assertEqual(len(P.build_scene_segments(entries)), 2)


class TestBatchPlanning(unittest.TestCase):
    """合并相邻场景装满一批；不劈开段。"""

    def test_small_segments_are_merged(self):
        """实测常态：每段约 12 条，必须合并成 ~200 条一批。"""
        segs = [(("a.rpy", f"s{i}"), [_e("a.rpy", j, f"s{i}")
                                      for j in range(i * 20, i * 20 + 12)])
                for i in range(1, 21)]  # 20 段 × 12 = 240 条
        batches = P.plan(segs, 200)
        self.assertEqual(sum(len(b[0]) for b in batches), 240)
        self.assertGreater(len(batches), 1)
        for items, _scenes, split in batches:
            self.assertFalse(split)
            self.assertLessEqual(len(items), 200)

    def test_segment_not_split_across_batches(self):
        """一个 100 条的段必须整段进某批，不能被 200 上限劈开。"""
        big = [_e("a.rpy", i, "big") for i in range(1, 101)]
        segs = [(("a.rpy", "big"), big)]
        batches = P.plan(segs, 200)
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0][0]), 100)

    def test_oversized_segment_is_split_and_flagged(self):
        """单场景超过上限才按条切，且每片都标 split=True。"""
        big = [_e("a.rpy", i, "huge") for i in range(1, 451)]
        segs = [(("a.rpy", "huge"), big)]
        batches = P.plan(segs, 200)
        self.assertEqual(len(batches), 3)
        self.assertEqual(sum(len(b[0]) for b in batches), 450)
        for items, scenes, split in batches:
            self.assertTrue(split, "被切开的大场景必须标 split=True")
            self.assertEqual(scenes, ["huge"])
            self.assertLessEqual(len(items), 200)

    def test_all_entries_preserved(self):
        segs = [(("a.rpy", f"s{i}"), [_e("a.rpy", j, f"s{i}")
                                      for j in range(i * 10, i * 10 + 7)])
                for i in range(1, 30)]
        batches = P.plan(segs, 200)
        got = [e["line"] for _it, _s, _sp in batches for e in _it]
        want = [e["line"] for _k, items in segs for e in items]
        self.assertEqual(sorted(got), sorted(want))


class TestApplyAnchors(unittest.TestCase):
    """批次条目必须能直接进 autotranslate apply。"""

    def test_entry_has_required_fields(self):
        e = _e("a.rpy", 12, char="t")
        out = P._entry_for_apply(e)
        for k in ("file", "line", "type", "orig", "trans"):
            self.assertIn(k, out)
        self.assertEqual(out["char"], "t")
        self.assertIsInstance(out["line"], int)

    def test_no_char_for_narration(self):
        out = P._entry_for_apply(_e("a.rpy", 1))
        self.assertNotIn("char", out)

    def test_new_trans_replaces(self):
        out = P._entry_for_apply(_e("a.rpy", 1), new_trans="润色后")
        self.assertEqual(out["trans"], "润色后")


class TestLedgerIdempotency(unittest.TestCase):
    """已 consumed 的批次不再产出；账本不膨胀。"""

    def _run(self, entries, out, state=None):
        pool = os.path.join(out, "pool.json")
        Path(pool).write_text(json.dumps(entries, ensure_ascii=False),
                              encoding="utf-8")
        if state is not None:
            Path(out, "polish_state.json").write_text(
                json.dumps(state, ensure_ascii=False), encoding="utf-8")
        argv = ["plan_batches.py", "--pool", pool, "-o", out,
                "--batch-size", "50"]
        old = sys.argv
        sys.argv = argv
        try:
            P.main()
        finally:
            sys.argv = old
        return json.loads(Path(out, "polish_state.json").read_text(encoding="utf-8"))

    def test_consumed_batch_not_reproduced(self):
        with tempfile.TemporaryDirectory() as d:
            entries = [_e("a.rpy", i, "s1") for i in range(1, 201)]
            st = self._run(entries, d)
            n_first = len(st["batches"])
            self.assertGreater(n_first, 1)
            # 标第一批为已完成
            st["batches"][0]["consumed"] = True
            st2 = self._run(entries, d, st)
            # 账本总量不变（未消费的重排，已消费的保留）
            self.assertEqual(len(st2["batches"]), n_first)
            consumed = [b for b in st2["batches"] if b["consumed"]]
            self.assertEqual(len(consumed), 1)

    def test_ledger_does_not_grow_on_rerun(self):
        """重跑不能无限追加——这是实现时真踩过的 bug。"""
        with tempfile.TemporaryDirectory() as d:
            entries = [_e("a.rpy", i, "s1") for i in range(1, 201)]
            st = self._run(entries, d)
            n = len(st["batches"])
            for _ in range(3):
                st = self._run(entries, d, st)
            self.assertEqual(len(st["batches"]), n,
                             "重复运行让账本膨胀了——未消费批次应被重排而非追加")

    def test_consumed_entries_excluded_from_candidates(self):
        """已消费的行不能再进候选批（批级 first-anchor 去重挡不住行级重叠）。"""
        with tempfile.TemporaryDirectory() as d:
            entries = [_e("a.rpy", i, "s1") for i in range(1, 21)]
            pool = os.path.join(d, "pool.json")
            cand = os.path.join(d, "cand.json")
            Path(pool).write_text(json.dumps(entries, ensure_ascii=False),
                                  encoding="utf-8")

            def run(lines, state=None):
                Path(cand).write_text(json.dumps(
                    [{"file": "a.rpy", "line": i, "hits": ["书面词:此外"]}
                     for i in lines], ensure_ascii=False), encoding="utf-8")
                if state is not None:
                    Path(d, "polish_state.json").write_text(
                        json.dumps(state, ensure_ascii=False), encoding="utf-8")
                old = sys.argv
                sys.argv = ["plan_batches.py", "--pool", pool,
                            "--candidates", cand, "-o", d, "--batch-size", "20",
                            "--no-skip-unchanged"]
                try:
                    P.main()
                finally:
                    sys.argv = old
                return json.loads(Path(d, "polish_state.json").read_text(
                    encoding="utf-8"))

            st = run([1, 2])
            st["batches"][0]["consumed"] = True
            st2 = run([1, 2, 3], st)
            fresh = [b for b in st2["batches"] if not b["consumed"]]
            self.assertEqual(len(fresh), 1)
            batch = json.loads(Path(d, fresh[0]["json"]).read_text(
                encoding="utf-8"))
            lines = {e["line"] for e in batch}
            self.assertEqual(lines, {3}, "已消费行 1/2 又进了新批，会重润")

    def test_batch_files_written(self):
        with tempfile.TemporaryDirectory() as d:
            entries = [_e("a.rpy", i, "s1") for i in range(1, 201)]
            st = self._run(entries, d)
            for b in st["batches"]:
                self.assertTrue(Path(d, b["json"]).is_file())
                self.assertTrue(Path(d, b["prompt"]).is_file())


class TestPromptContent(unittest.TestCase):
    """提示词必须自带禁改清单，否则 AI 会破坏标签/插值/百分号。"""

    def test_do_not_touch_present(self):
        items = [_e("a.rpy", 1, "s1", char="t")]
        md = P.render_prompt(1, items, ["s1"], False, [("t", 1)], [], None)
        self.assertIn("{tag}", md)
        self.assertIn("[var]", md)
        self.assertIn("%%", md)

    def test_split_flag_shows_warning(self):
        items = [_e("a.rpy", 1, "big")]
        md = P.render_prompt(1, items, ["big"], True, [], [], None)
        self.assertIn("同一场景", md)

    def test_prev_terms_carried_over(self):
        """跨批术语必须带过去，否则术语会漂移；且必须声明快照可能过时、
        与正本冲突时以正本为准（2026-11-25：Dissonance 内嵌列表仍写
        Nao 保留拉丁名，正本已改奈绪）。"""
        items = [_e("a.rpy", 1, "s1")]
        md = P.render_prompt(2, items, ["s1"], False, [],
                             ["敦子→Atsuko"], None)
        self.assertIn("敦子→Atsuko", md)
        self.assertIn("快照", md)
        self.assertIn("正本为准", md)

    def test_tl_hint_rendered_for_orig_lookup(self):
        """tl_hint 传入时写进 prompt，供审稿者读原文注释核语义；不传不出现。"""
        items = [_e("a.rpy", 1, "s1")]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None,
                             allow=frozenset(), tl_hint="game/tl/schinese")
        self.assertIn("game/tl/schinese", md)
        md2 = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertNotIn("tl 根目录", md2)

    def test_prompt_lists_all_entries(self):
        items = [_e("a.rpy", i, "s1") for i in range(1, 11)]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None)
        for e in items:
            self.assertIn(f"{e['file']}:{e['line']}", md)


class TestNativeFluencyPrompt(unittest.TestCase):
    """母语流畅档（2026-10-27）：prompt 默认必须是母语者流畅标准，且带 context 提示。

    背景：文档把默认档从「低扰动审校」升为「母语流畅」，但 render_prompt 模板一度
    仍是旧文案——标准没落到 AI 实际读到的指令里。这里钉住模板本身。
    """

    def _md(self, items, context=None):
        return P.render_prompt(1, items, ["s1"], False, [], [], None, context)

    def test_native_speaker_standard_present(self):
        md = self._md([_e("a.rpy", 1, "s1")])
        self.assertIn("母语", md)
        self.assertIn("流畅", md)

    def test_more_active_rewrite_allowed(self):
        md = self._md([_e("a.rpy", 1, "s1")])
        self.assertIn("语序重组", md)

    def test_context_hint_only_when_given(self):
        md = self._md([_e("a.rpy", 1, "s1")])
        self.assertNotIn("全局上下文", md)
        md2 = self._md([_e("a.rpy", 1, "s1")],
                       context="/p/.cache/polish/context.md")
        self.assertIn("全局上下文", md2)
        self.assertIn("context.md", md2)


class TestAdaptiveIntensity(unittest.TestCase):
    """按批自适应审稿力度（2026-11-29）：判据只数「书面词:」前缀的命中占比。"""

    def _item(self, hits):
        return {"file": "a.rpy", "line": 1, "type": "tb",
                "orig": "Hi", "trans": "嗨", "hits": hits}

    def test_dense_when_written_words_dominate(self):
        items = [self._item(["书面词:随即"]) for _ in range(4)]
        items.append(self._item(["被动句"]))
        level, diag = P.classify_intensity(items)
        self.assertEqual(level, "dense")
        self.assertGreaterEqual(diag["ratio"], P.INTENSITY_DENSE_RATIO)

    def test_low_when_few_written_words(self):
        items = [self._item(["书面词:然而"]) for _ in range(1)]
        items += [self._item(["被动句"]) for _ in range(6)]
        level, diag = P.classify_intensity(items)
        self.assertEqual(level, "low")
        self.assertLessEqual(diag["ratio"], P.INTENSITY_LOW_RATIO)

    def test_normal_in_between(self):
        items = [self._item(["书面词:随即"]) for _ in range(2)]
        items += [self._item(["被动句"]) for _ in range(3)]
        self.assertEqual(P.classify_intensity(items)[0], "normal")

    def test_no_hits_signal_defaults_normal(self):
        items = [{"file": "a.rpy", "line": 1, "type": "tb",
                  "orig": "Hi", "trans": "嗨"} for _ in range(3)]
        level, diag = P.classify_intensity(items)
        self.assertEqual(level, "normal")
        self.assertEqual(diag["signal"], "none")

    def test_structure_hits_not_counted_as_written(self):
        """结构级前缀不算书面词——避免「进行/在…方面」把档位误推到 dense。"""
        items = [self._item(["书面结构:进行+动词"]) for _ in range(5)]
        self.assertEqual(P.classify_intensity(items)[0], "low")

    def test_prompt_std_section_switches_by_level(self):
        items = [_e("a.rpy", 1, "s1")]
        dense = P.render_prompt(1, items, ["s1"], False, [], [], None,
                                intensity="dense")
        low = P.render_prompt(1, items, ["s1"], False, [], [], None,
                              intensity="low")
        normal = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertIn("整段重写", dense)
        self.assertIn("段级问题", dense)
        self.assertIn("防守式最小改动", low)
        self.assertIn("读着别扭", normal)
        self.assertNotIn("整段重写", normal)

    def test_guards_shared_across_all_levels(self):
        """三档共享护栏：换的是「改多少」，不是「能不能改语义」。"""
        items = [_e("a.rpy", 1, "s1")]
        for level in P.INTENSITY_LEVELS:
            md = P.render_prompt(1, items, ["s1"], False, [], [], None,
                                 intensity=level)
            for needle in ("语义方向不得翻转", "默认口语化", "语域跟随角色",
                           "口语化 ≠ 网络梗", "习语不逐字直译",
                           "隐含信息不显化", "不要 AI 套话", "语义敏感改动先读原文",
                           "只做一轮"):
                self.assertIn(needle, md, f"{level} 缺护栏: {needle}")

    def test_ledger_records_intensity(self):
        with tempfile.TemporaryDirectory() as d:
            pool = os.path.join(d, "pool.json")
            cands = os.path.join(d, "cands.json")
            entries = [_e("a.rpy", i, "s1", trans="然而他随即离开了。")
                       for i in range(1, 21)]
            Path(pool).write_text(json.dumps(entries, ensure_ascii=False),
                                  encoding="utf-8")
            Path(cands).write_text(json.dumps(
                [{"file": "a.rpy", "line": i, "hits": ["书面词:随即"]}
                 for i in range(1, 21)], ensure_ascii=False), encoding="utf-8")
            argv = ["plan_batches.py", "--pool", pool, "--candidates", cands,
                    "-o", d, "--batch-size", "50"]
            old = sys.argv
            sys.argv = argv
            try:
                P.main()
            finally:
                sys.argv = old
            st = json.loads(Path(d, "polish_state.json").read_text(encoding="utf-8"))
            self.assertTrue(st["batches"])
            for b in st["batches"]:
                self.assertEqual(b["intensity"], "dense")
                self.assertIn("ratio", b["intensity_diag"])
            # hits 不能污染回填锚点
            batch = json.loads(Path(d, st["batches"][0]["json"]).read_text(
                encoding="utf-8"))
            self.assertTrue(all("hits" not in e and "score" not in e
                                for e in batch))


class TestStyleCard(unittest.TestCase):
    """风格卡注入（2026-12-06）：决定「本项目该口语到什么程度」。

    回归背景：``translation_workflow.md`` 声称风格卡「每批提示词注入」，但
    ``render_prompt`` 没有任何 style 入口——``.cache/style.md`` 只躺在文档里，
    语域跟随角色全靠模型自己从上下文猜说话人。缺卡时「口语化」会被当成全角色
    拉平，教授、贵族、书信也变学生腔；有卡时项目级规则压过默认口癖判断。
    """

    CARD = "语体：对白口语；教授与书信场景保持书面。\n称谓：用「您」。"

    def test_injected_before_default_judgement(self):
        items = [_e("a.rpy", 1, "s1")]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None,
                             style_card=self.CARD)
        self.assertIn("风格卡", md)
        self.assertIn("教授与书信场景保持书面", md)
        # 顺序也要紧：卡必须写在「默认口语化」之前，且声明压过默认判断，
        # 否则模型先信默认口癖，卡就成了事后注解。
        self.assertLess(md.index("风格卡"), md.index("默认口语化"))
        self.assertIn("以本卡为准", md)

    def test_absent_by_default(self):
        items = [_e("a.rpy", 1, "s1")]
        md = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertNotIn("风格卡", md)

    def test_shared_across_levels(self):
        items = [_e("a.rpy", 1, "s1")]
        for level in P.INTENSITY_LEVELS:
            md = P.render_prompt(1, items, ["s1"], False, [], [], None,
                                 intensity=level, style_card=self.CARD)
            self.assertIn("风格卡", md, f"{level} 缺风格卡")

    def test_truncated(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "style.md")
            p.write_text("语" * (P.STYLE_CARD_MAX_CHARS + 50), encoding="utf-8")
            got = P.read_style_card(p)
            self.assertLessEqual(len(got), P.STYLE_CARD_MAX_CHARS + 20)
            self.assertIn("已截断", got)

    def test_probed_from_project_root(self):
        with tempfile.TemporaryDirectory() as d:
            cache = Path(d, ".cache")
            cache.mkdir()
            (cache / "style.md").write_text(self.CARD, encoding="utf-8")
            out = cache / "polish"
            out.mkdir()
            self.assertEqual(P.find_style_card(out).resolve(),
                             (cache / "style.md").resolve())

    def test_cli_injects_into_prompt_and_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            pool = Path(d, "pool.json")
            pool.write_text(json.dumps([_e("a.rpy", i, "s1") for i in range(1, 6)],
                                       ensure_ascii=False), encoding="utf-8")
            card = Path(d, "style.md")
            card.write_text(self.CARD, encoding="utf-8")
            old = sys.argv
            sys.argv = ["plan_batches.py", "--pool", str(pool),
                        "--style", str(card), "--batch-size", "50",
                        "-o", str(Path(d, "polish"))]
            try:
                P.main()
            finally:
                sys.argv = old
            prompt = Path(d, "polish", "batch_001.prompt.md").read_text(
                encoding="utf-8")
            self.assertIn("教授与书信场景保持书面", prompt)
            st = json.loads(Path(d, "polish", "polish_state.json").read_text(
                encoding="utf-8"))
            self.assertEqual(st["style_card"], str(card))

    def test_cli_warns_when_missing(self):
        """缺卡不静默：语体没定就得让调用方看见，否则全靠默认口味碰运气。"""
        with tempfile.TemporaryDirectory() as d:
            pool = Path(d, "pool.json")
            pool.write_text(json.dumps([_e("a.rpy", 1, "s1")], ensure_ascii=False),
                            encoding="utf-8")
            old = sys.argv
            sys.argv = ["plan_batches.py", "--pool", str(pool),
                        "-o", str(Path(d, "polish"))]
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    P.main()
            finally:
                sys.argv = old
            self.assertIn("未找到风格卡", buf.getvalue())


class TestControlSample(unittest.TestCase):
    """控制样本：从候选同文件的非候选行确定性抽样，用于估筛行漏检率。"""

    def _pool(self, n=30, fname="a.rpy"):
        return [_e(fname, i, "s1", trans=f"译文{i}") for i in range(1, n + 1)]

    def test_deterministic_with_seed(self):
        pool = self._pool()
        wanted = {("a.rpy", i) for i in range(1, 11)}
        a = P.select_control_sample(pool, wanted, 5, 7)
        b = P.select_control_sample(pool, wanted, 5, 7)
        self.assertEqual([e["line"] for e in a], [e["line"] for e in b])
        self.assertEqual(len(a), 5)

    def test_excludes_candidates_and_unreviewable(self):
        pool = self._pool()
        pool += [_e("a.rpy", 31, "s1", trans=""),
                 _e("a.rpy", 32, "s1", trans="...")]
        wanted = {("a.rpy", i) for i in range(1, 11)}
        picked = P.select_control_sample(pool, wanted, 50, 7)
        lines = {e["line"] for e in picked}
        self.assertFalse(lines & set(range(1, 11)))
        self.assertNotIn(31, lines)
        self.assertNotIn(32, lines)

    def test_scope_is_candidate_files(self):
        pool = self._pool(20, "a.rpy") + self._pool(20, "b.rpy")
        wanted = {("a.rpy", i) for i in range(1, 6)}
        picked = P.select_control_sample(pool, wanted, 10, 7)
        self.assertTrue(picked)
        self.assertTrue(all(e["file"] == "a.rpy" for e in picked))

    def test_capped_by_available(self):
        pool = self._pool(3)
        picked = P.select_control_sample(pool, {("a.rpy", 1)}, 50, 7)
        self.assertEqual(len(picked), 2)

    def test_prompt_has_control_note(self):
        items = [_e("a.rpy", 1, "s1")]
        md = P.render_prompt(0, items, ["s1"], False, [], [], None, control=True)
        self.assertIn("控制样本", md)
        self.assertIn("被筛行器选中", md)
        normal = P.render_prompt(1, items, ["s1"], False, [], [], None)
        self.assertNotIn("控制样本", normal)

    def test_bookish_examples_present(self):
        md = P.render_prompt(1, [_e("a.rpy", 1, "s1")], ["s1"], False, [], [], None)
        self.assertIn("『随即』→『马上』", md)
        self.assertIn("『进行确认』→『确认』", md)

    def test_cli_writes_control_without_touching_batches(self):
        with tempfile.TemporaryDirectory() as d:
            pool = os.path.join(d, "pool.json")
            cands = os.path.join(d, "cands.json")
            entries = self._pool(30)
            Path(pool).write_text(json.dumps(entries, ensure_ascii=False),
                                  encoding="utf-8")
            Path(cands).write_text(json.dumps(
                [{"file": "a.rpy", "line": i, "hits": ["书面词:随即"]}
                 for i in range(1, 11)], ensure_ascii=False), encoding="utf-8")
            argv = ["plan_batches.py", "--pool", pool, "--candidates", cands,
                    "-o", d, "--batch-size", "50", "--control-sample", "5",
                    "--control-seed", "7"]
            old = sys.argv
            sys.argv = argv
            try:
                P.main()
            finally:
                sys.argv = old
            st = json.loads(Path(d, "polish_state.json").read_text(encoding="utf-8"))
            self.assertEqual(st["control"]["count"], 5)
            ctrl = json.loads(Path(d, "control_001.json").read_text(encoding="utf-8"))
            self.assertEqual(len(ctrl), 5)
            self.assertFalse({e["line"] for e in ctrl} & set(range(1, 11)))
            self.assertTrue(all("hits" not in e for e in ctrl))
            for b in st["batches"]:
                batch = json.loads(Path(d, b["json"]).read_text(encoding="utf-8"))
                self.assertFalse({e["line"] for e in batch}
                                 & {e["line"] for e in ctrl})


class TestPromptIsScriptNotTable(unittest.TestCase):
    """提示词必须是「连续剧本 + 允许不改」，而不是逐行矫正表（2026-10-18）。

    背景：Dissonance 0.14 实测，旧版提示词有三个结构性问题——
    1. 渲染成 `| file:line | 角色 | 原文 | 译文 |` 表格，每行孤立，模型看不到
       前后句，遑论「上下文流畅」；
    2. 原文/译文一律截断到 90 字，实测 39.4% 的行原文被砍半，模型读半句无法
       判断语病与衔接；
    3. 角色定义是「去翻译腔/改口语/修正语法」三件事，等于鼓励逐行找茬，
       与本项目自己的结论「润色只做一轮、越润越差」相悖。
    """

    def _md(self, items):
        return P.render_prompt(1, items, ["s1"], False, [], [], None)

    def test_no_markdown_table(self):
        items = [_e("a.rpy", i, "s1") for i in range(1, 6)]
        md = self._md(items)
        self.assertNotIn("| file:line |", md)
        self.assertNotIn("|---|---|---|---|", md)

    def test_scene_heading_present(self):
        items = [_e("a.rpy", 1, "s1"), _e("a.rpy", 2, "s1"), _e("a.rpy", 3, "s2")]
        md = self._md(items)
        self.assertIn("s1", md)
        self.assertIn("s2", md)

    def test_long_line_not_truncated(self):
        """长句必须完整给出——审稿读半句没法判断通不通顺。

        只查剧本段：禁改清单里 `{cps=…}` 本身就带省略号，那是模板文本，
        与内容截断无关。译文在 Tier A/B 下都会给，原文只在 Tier B 给。
        """
        long_en = "A" * 300
        long_zh = "汉" * 300
        items = [_e("a.rpy", 1, "s1", orig=long_en, trans=long_zh)]
        md = self._md(items)
        script = md.split("## 剧本", 1)[-1]
        self.assertIn(long_zh, script)
        self.assertNotIn("…", script)


class TestTierSplit(unittest.TestCase):
    """Tier A 只给译文、Tier B 才给原文（2026-10-18）。

    依据：语病/语序/冗余/语气靠译文就能判断；语义/术语/完整性必须对照原文，
    否则是瞎猜（实测教训：把 `私室` 猜成「包厢」）。
    """

    def _md(self, items):
        return P.render_prompt(1, items, ["s1"], False, [], [], None)

    def test_plain_chinese_is_tier_a(self):
        self.assertEqual(P.classify_entry({"orig": "Hello there.", "trans": "你好啊。"})[0], "A")

    def test_foreign_residue_is_tier_b(self):
        tier, reasons = P.classify_entry(
            {"orig": "I call the one and only Absuko...",
             "trans": "我拨通了那位唯一的 Absuko……"})
        self.assertEqual(tier, "B")
        self.assertTrue(reasons)

    def test_kana_is_tier_b(self):
        tier, _ = P.classify_entry({"orig": "こんにちは", "trans": "こんにちは"})
        self.assertEqual(tier, "B")

    def test_suspiciously_short_is_tier_b(self):
        """译文远短于原文 → 疑似漏译，必须对照原文。"""
        tier, reasons = P.classify_entry({
            "orig": "I went to the store and bought some bread and milk for breakfast",
            "trans": "我去了商店。"})
        self.assertEqual(tier, "B")
        self.assertTrue(any("漏译" in r for r in reasons))

    def test_placeholder_is_tier_a(self):
        """纯占位行无可审内容，不该升级到 Tier B 白白带原文。"""
        self.assertEqual(P.classify_entry({"orig": "...", "trans": "..."})[0], "A")

    def test_tier_a_hides_original(self):
        md = self._md([_e("a.rpy", 1, "s1", orig="Secret English line here.",
                          trans="普通中文句子。")])
        script = md.split("## 剧本", 1)[-1]
        self.assertNotIn("Secret English line", script)

    def test_tier_b_shows_original_and_marker(self):
        md = self._md([_e("a.rpy", 1, "s1", orig="I call the one and only Absuko...",
                          trans="我拨通了那位唯一的 Absuko……")])
        script = md.split("## 剧本", 1)[-1]
        self.assertIn("Absuko", script)
        self.assertIn("⚠", script)

    def test_tags_do_not_trigger_tier_b(self):
        """{tag} [插值] 不该被当成外文残留。"""
        tier, _ = P.classify_entry({
            "orig": "Hi", "trans": "{i}你好{/i}，[name]！"})
        self.assertEqual(tier, "A")

    def test_allows_unchanged(self):
        """提示词必须给「不修改」留出口，并允许省略未改动行。"""
        items = [_e("a.rpy", 1, "s1")]
        md = self._md(items)
        self.assertIn("保持原样", md)
        self.assertIn("只列出", md)

    def test_editor_framing_not_fix_three_things(self):
        """角色是本地化译者（语用对等），不是「做三件事」的矫正清单。"""
        items = [_e("a.rpy", 1, "s1")]
        md = self._md(items)
        self.assertIn("本地化译者", md)
        self.assertIn("语用", md)
        self.assertIn("连贯", md)


class TestUnchangedLinesDropped(unittest.TestCase):
    """merge_polish：模型输出了「与旧译文相同」的行 → 不回填。"""

    def _merge(self, pool_trans, new_trans):
        d = tempfile.mkdtemp()
        pool = Path(d) / "pool.json"
        fixes = Path(d) / "fixes.json"
        out = Path(d) / "batch.json"
        pool.write_text(json.dumps(
            [{"file": "a.rpy", "line": 10, "type": "tb", "orig": "Hi",
              "trans": pool_trans}], ensure_ascii=False), encoding="utf-8")
        fixes.write_text(json.dumps({"a.rpy:10": new_trans}, ensure_ascii=False),
                         encoding="utf-8")
        rc = M.main(["--pool", str(pool), "--fixes", str(fixes), "-o", str(out)])
        return rc, json.loads(out.read_text(encoding="utf-8"))

    def test_identical_translation_dropped(self):
        """模型判断「不用改」并原样输出 → 不入批次（回填与否等价，且污染 diff）。"""
        rc, entries = self._merge("嗨", "嗨")
        self.assertEqual(rc, 0)
        self.assertEqual(entries, [])

    def test_genuine_edit_kept(self):
        rc, entries = self._merge("嗨", "嗨呀")
        self.assertEqual(rc, 0)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["trans"], "嗨呀")


class TestSceneMap(unittest.TestCase):
    """场景 label 回扫（去哈希 + 上溯匹配原文注释行）。"""

    def test_label_hash_stripped(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "a.rpy").write_text(
                'translate schinese foo_1a2b3c4d:\n\n    # "Hi"\n    "嗨"\n',
                encoding="utf-8")
            m = P.load_scene_map(d)
            self.assertIn(("a.rpy", 1), m)
            self.assertEqual(m[("a.rpy", 1)], "foo")

    def test_attach_scenes_finds_label_above(self):
        """原文注释在 label 行下面 2 行：必须能上溯找到。"""
        scene_map = {("a.rpy", 1): "foo"}
        entries = [_e("a.rpy", 3)]
        P.attach_scenes(entries, scene_map)
        self.assertEqual(entries[0]["scene"], "foo")

    def test_missing_tl_dir_degrades_gracefully(self):
        self.assertEqual(P.load_scene_map("/nonexistent/xyz"), {})


class TestPolishStructureGate(unittest.TestCase):
    """merge_polish 的结构守恒门：润色稿不能破坏标签/插值/换行。

    基线是**润色前译文**（与 AiNiee 的 PolisherTask 同口径），不是英文原文——
    这样判据收窄成「这次润色有没有引入新损伤」，历史遗留的结构损伤不会卡住整批。
    判据与 checks/tl_check.py 同口径：只拦「丢/多结构 token」与「换行数增加」；
    润色前译文有换行而润色后合并断行不拦（中英排版允许不同断行）。
    """

    def _merge(self, prev_trans, new_trans, orig="Hi there"):
        d = tempfile.mkdtemp()
        pool = Path(d) / "pool.json"
        fixes = Path(d) / "fixes.json"
        out = Path(d) / "batch.json"
        pool.write_text(json.dumps(
            [{"file": "a.rpy", "line": 10, "type": "tb", "orig": orig,
              "trans": prev_trans}], ensure_ascii=False), encoding="utf-8")
        fixes.write_text(json.dumps({"a.rpy:10": new_trans}, ensure_ascii=False),
                         encoding="utf-8")
        rc = M.main(["--pool", str(pool), "--fixes", str(fixes), "-o", str(out)])
        return rc, json.loads(out.read_text(encoding="utf-8"))

    def test_clean_polish_passes(self):
        rc, entries = self._merge(
            '她说："{i}你好{/i} [name]！"', '她轻声说："{i}你好呀{/i} [name]！"')
        self.assertEqual(rc, 0)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["trans"], '她轻声说："{i}你好呀{/i} [name]！"')

    def test_lost_tag_is_rejected(self):
        """润色把 {i}/{/i} 润丢了 → 不入批次（否则整句失衡会 raise）。"""
        rc, entries = self._merge('"{i}你好{/i}"', '"你好呀"')
        self.assertEqual(rc, 1)
        self.assertEqual(entries, [])

    def test_added_interpolation_is_rejected(self):
        """润色凭空加了 [嗯] → 引擎当 Python 表达式 eval（NameError）。"""
        rc, entries = self._merge('"嗨"', '"嗨 [嗯]"')
        self.assertEqual(rc, 1)
        self.assertEqual(entries, [])

    def test_single_line_split_is_rejected(self):
        rc, entries = self._merge('"嗨"', '"嗨\\n你好"')
        self.assertEqual(rc, 1)
        self.assertEqual(entries, [])

    def test_empty_translation_is_rejected(self):
        rc, entries = self._merge('"嗨"', "   ")
        self.assertEqual(rc, 1)
        self.assertEqual(entries, [])

    def test_merged_newline_is_allowed(self):
        """润色前译文有换行、润色合并成一行：不拦（与 tl_check「新增换行符」同口径）。"""
        rc, entries = self._merge('"第一行\\n第二行"', '"第一行第二行"')
        self.assertEqual(rc, 0)
        self.assertEqual(len(entries), 1)

    def test_percent_format_preserved(self):
        rc, entries = self._merge('"99%%确定，%(who)s"', '"有99%%的把握，%(who)s"')
        self.assertEqual(rc, 0)
        self.assertEqual(len(entries), 1)

    def test_dropped_percent_escape_is_rejected(self):
        """润色把 %% 润成单个 % → 引擎抛 Unknown string format code。"""
        rc, entries = self._merge('"99%%确定"', '"99%确定"')
        self.assertEqual(rc, 1)
        self.assertEqual(entries, [])

    def test_preexisting_damage_does_not_block(self):
        """历史遗留的结构损伤（原文有 {i} 而译文早就丢了）不该卡住润色。

        这道门只管「这次润色引入了什么」，结构修复是 tl_check --fix --settle 的活。
        """
        rc, entries = self._merge('"你好 [name]"', '"你好呀 [name]"',
                                  orig='"{i}Hi{/i} [name]"')
        self.assertEqual(rc, 0)
        self.assertEqual(len(entries), 1)

    def test_missing_anchor_still_only_warns(self):
        """原有行为不变：无锚点只警告、退出码仍是 0。"""
        d = tempfile.mkdtemp()
        pool = Path(d) / "pool.json"
        fixes = Path(d) / "fixes.json"
        out = Path(d) / "batch.json"
        pool.write_text("[]", encoding="utf-8")
        fixes.write_text(json.dumps({"a.rpy:99": "嗨"}), encoding="utf-8")
        rc = M.main(["--pool", str(pool), "--fixes", str(fixes), "-o", str(out)])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(out.read_text(encoding="utf-8")), [])

    def test_structure_diff_helper_reports_both_directions(self):
        problems = M.structure_diff('"{i}x{/i} [a]"', '"{i}х{/i} [a] [b]"')
        self.assertTrue(any("多" in p for p in problems), problems)


class TestBudgetContextIncremental(unittest.TestCase):
    """2026-11-23 效率改造的契约：预算切批 / 候选上下文 / 增量指纹 / 白名单豁免。"""

    def _entries(self, n, text="嗯", scene="s1", fname="a.rpy", start=1):
        return [{"file": fname, "line": start + i, "type": "tl", "orig": "ok",
                 "trans": text, "scene": scene} for i in range(n)]

    def test_max_chars_packs_short_scenes_beyond_row_limit(self):
        """短对白批按体量装批：200 行短句在预算内合成一批，纯行数模式则要两批。"""
        segs = [((f"f{i}.rpy", f"s{i}"), self._entries(40, "嗯")) for i in range(5)]
        self.assertEqual(len(P.plan(segs, 150)), 2)
        self.assertEqual(len(P.plan(segs, 150, 200)), 1)

    def test_max_chars_still_splits_oversized_scene(self):
        """单场景超预算：按条切且标 split，不漏行。"""
        segs = [(("f.rpy", "big"), self._entries(400, "这是一句十个字的译文"))]
        batches = P.plan(segs, 150, 1000)
        self.assertEqual(sum(len(b[0]) for b in batches), 400)
        self.assertTrue(all(b[2] for b in batches))
        self.assertTrue(len(batches) >= 4)

    def test_plan_keeps_legacy_behavior_without_budget(self):
        segs = [(("f.rpy", "s1"), self._entries(120)), (("f.rpy", "s2"), self._entries(120))]
        batches = P.plan(segs, 150)
        self.assertEqual([len(b[0]) for b in batches], [120, 120])
        self.assertFalse(any(b[2] for b in batches))

    def test_allowlisted_residue_no_longer_tier_b(self):
        e = {"file": "a.rpy", "line": 1, "orig": "Sumu said hi.", "trans": "Sumu 说你好。"}
        self.assertEqual(P.classify_entry(e)[0], "B")
        self.assertEqual(P.classify_entry(e, {"sumu"})[0], "A")

    def test_partially_allowlisted_residue_still_tier_b(self):
        e = {"file": "a.rpy", "line": 1, "orig": "Sumu said hello.",
             "trans": "Sumu 说 hello。"}
        self.assertEqual(P.classify_entry(e, {"sumu"})[0], "B")

    def test_attach_context_only_within_same_scene(self):
        rows = self._entries(3, "第一句", scene="s1", start=1)
        rows += self._entries(2, "另一场", scene="s2", start=10)
        P.attach_context(rows, 1)
        self.assertEqual(rows[1]["ctx_prev"], "第一句")
        self.assertEqual(rows[1]["ctx_next"], "第一句")
        self.assertNotIn("ctx_next", rows[2])       # 末句没有后继（不跨场景）
        self.assertNotIn("ctx_prev", rows[3])       # 另一场景首句不接上一场

    def test_context_disabled_by_zero(self):
        rows = self._entries(2)
        P.attach_context(rows, 0)
        self.assertNotIn("ctx_next", rows[0])

    def test_file_digests_track_content_changes(self):
        rows = self._entries(3)
        before = P.file_digests(rows)
        rows[1]["trans"] = "改了"
        after = P.file_digests(rows)
        self.assertNotEqual(before["a.rpy"], after["a.rpy"])

    def test_allowlist_loader_reads_project_cache(self):
        sys.path.insert(0, os.path.join(_TOOLS, "shared"))
        from allowlist import load_allowlist_set
        root = Path(tempfile.mkdtemp())
        cache = root / ".cache"
        cache.mkdir()
        (cache / "glossary_allowlist.json").write_text(
            json.dumps({"src": ["Sumu", "koikatsu"]}), encoding="utf-8")
        allow, path = load_allowlist_set(root)
        self.assertEqual(allow, {"sumu", "koikatsu"})
        self.assertTrue(path and path.name == "glossary_allowlist.json")


class TestPolishCriteria(unittest.TestCase):
    """判据三件套（2026-12-15）：封闭标签 / 否决清单 / 语用维度。"""

    def test_labels_are_closed_five(self):
        self.assertEqual(PC.label_keys(), ("must", "may", "keep", "false", "hold"))
        for k in PC.label_keys():
            self.assertTrue(PC.JUDGE_LABELS[k]["zh"])
            self.assertTrue(PC.JUDGE_LABELS[k]["rule"])

    def test_normalize_accepts_aliases(self):
        self.assertEqual(PC.normalize_label("必改"), ("must", True))
        self.assertEqual(PC.normalize_label("  KEEP "), ("keep", True))
        self.assertEqual(PC.normalize_label("pass"), ("keep", True))
        self.assertEqual(PC.normalize_label("误报"), ("false", True))

    def test_unknown_label_falls_back_to_hold(self):
        """自造类别不许进统计——兜底成待核并标不合法。"""
        self.assertEqual(PC.normalize_label("差不多行"), ("hold", False))
        self.assertEqual(PC.normalize_label(None), ("hold", False))

    def test_banned_practices_carry_evidence_level(self):
        self.assertGreaterEqual(len(PC.BANNED_PRACTICES), 5)
        for p in PC.BANNED_PRACTICES:
            self.assertIn(p["evidence"], ("实测", "经验"))
            self.assertTrue(p["ban"] and p["why"])

    def test_pragmatic_checks_present(self):
        """语用维度必须覆盖称呼/会话含义/语气强度这三类高频错位。"""
        names = [n for n, _ in PC.PRAGMATIC_CHECKS]
        self.assertGreaterEqual(len(names), 5)
        self.assertEqual(len(names), len(set(names)))
        self.assertTrue(any("称呼" in n for n in names))
        self.assertTrue(any("会话含义" in n for n in names))
        self.assertTrue(any("语气强度" in n for n in names))


class TestPromptInjectsCriteria(unittest.TestCase):
    """三件套必须真的落进 AI 读到的提示词，而不是只躺在模块里。"""

    def _md(self):
        return P.render_prompt(1, [_e("a.rpy", 1, "s1")], ["s1"], False,
                               [], [], None)

    def test_banned_section_present(self):
        md = self._md()
        self.assertIn("已否决的做法", md)
        self.assertIn("永不执行", md)
        self.assertIn(PC.BANNED_PRACTICES[0]["name"], md)

    def test_pragmatic_section_present(self):
        md = self._md()
        self.assertIn("语用检查", md)
        self.assertIn(PC.PRAGMATIC_CHECKS[0][0], md)

    def test_pragmatic_questions_injected(self):
        """三问机制常驻提示词（小模型档只给三问 + 八维名速查）。"""
        md = self._md()
        self.assertEqual(len(PC.PRAGMATIC_QUESTIONS), 3)
        for q, _ in PC.PRAGMATIC_QUESTIONS:
            self.assertIn(q, md)
        # 默认不展开八维解释（省 token、防指令稀释），只留名字
        self.assertNotIn(PC.PRAGMATIC_CHECKS[-1][1], md)

    def test_judgements_and_labels_present(self):
        md = self._md()
        self.assertIn("judgements.json", md)
        for k in PC.label_keys():
            self.assertIn(f"`{k}`", md)


class TestAuditFourColumns(unittest.TestCase):
    """四列口径：原始候选 / 有效命中 / 拟改 / 保留（+ 误报/待核/未标）。"""

    def _pool(self, n):
        return [_e("a.rpy", i) for i in range(1, n + 1)]

    def _fixes(self, lines):
        return {f"a.rpy:{i}": "改过的译文" for i in lines}

    def test_four_columns_math(self):
        pool = self._pool(10)
        fixes = self._fixes([1, 2, 3])
        judg = {f"a.rpy:{i}": {"label": "keep", "reason": "语域"}
                for i in (4, 5, 6, 7)}
        judg.update({f"a.rpy:{i}": {"label": "false"} for i in (8, 9)})
        judg["a.rpy:10"] = {"label": "hold"}
        s = R.audit_counts(pool, fixes, None, judg)
        self.assertEqual(s["candidates"], 10)
        self.assertEqual(s["false"], 2)
        self.assertEqual(s["hold"], 1)
        self.assertEqual(s["effective"], 7)      # 10 - 2 - 1
        self.assertEqual(s["changed"], 3)
        self.assertEqual(s["keep"], 4)
        self.assertEqual(s["unlabeled"], 0)      # 7 - 3 - 4

    def test_unlabeled_flagged_when_ledger_incomplete(self):
        pool = self._pool(10)
        s = R.audit_counts(pool, self._fixes([1]), None,
                           {"a.rpy:2": {"label": "keep"}})
        self.assertEqual(s["unlabeled"], 8)      # 10 - 1 - 1
        self.assertIn("未标", R.format_audit("x", s))

    def test_invalid_label_counted_as_hold(self):
        s = R.audit_counts(self._pool(4), {}, None,
                           {"a.rpy:1": {"label": "自造"}})
        self.assertEqual(s["invalid_labels"], 1)
        self.assertEqual(s["hold"], 1)
        self.assertEqual(s["effective"], 3)

    def test_no_judgements_keeps_legacy_shape(self):
        s = R.audit_counts(self._pool(4), self._fixes([1]))
        self.assertNotIn("labels", s)
        self.assertEqual(s["changed"], 1)

    def test_write_state_backfills_batch_counts(self):
        out = Path(tempfile.mkdtemp()) / "polish_state.json"
        out.write_text(json.dumps({"batches": [
            {"no": 96, "counts": {"candidates": 0}}]}), encoding="utf-8")
        stats = R.audit_counts(self._pool(10), self._fixes([1, 2]), None,
                               {"a.rpy:3": {"label": "false"}})
        rc = R._write_counts(out, 96, stats)
        self.assertEqual(rc, 0)
        state = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(state["batches"][0]["counts"]["candidates"], 10)
        self.assertEqual(state["batches"][0]["counts"]["changed"], 2)
        self.assertEqual(state["batches"][0]["counts"]["false"], 1)

    def test_batch_no_from_pool_name(self):
        self.assertEqual(R._batch_no_from("batch_096.json"), 96)
        self.assertEqual(R._batch_no_from("entries.json"), -1)


class TestGlossaryHitInjection(unittest.TestCase):
    """只注入本批命中的术语（同 renpy-translator 的按批匹配注入，省读全表的 token）。"""

    def test_hits_from_orig_and_trans(self):
        pairs = [("Bright", "觉醒者"), ("Kitsune", "九尾"), ("Alice", "爱丽丝")]
        items = [_e("a.rpy", 1, orig="Bright said hi", trans="觉醒者说你好")]
        hits = P.glossary_hits_for_items(pairs, items)
        names = [s for s, _ in hits]
        self.assertIn("Bright", names)
        self.assertNotIn("Alice", names)

    def test_hits_by_translated_name(self):
        pairs = [("Kitsune", "九尾")]
        items = [_e("a.rpy", 1, orig="(kitsune noise)", trans="九尾的叫声")]
        self.assertIn(("Kitsune", "九尾"), P.glossary_hits_for_items(pairs, items))

    def test_short_ascii_terms_not_matched(self):
        pairs = [("I", "我")]
        items = [_e("a.rpy", 1, orig="I see", trans="我看见")]
        self.assertEqual(P.glossary_hits_for_items(pairs, items), [])

    def test_render_prompt_lists_hits_instead_of_read_whole(self):
        items = [_e("a.rpy", 1, orig="Bright", trans="觉醒者")]
        md = P.render_prompt(1, items, ["s1"], False, [], [], "术语表.xlsx",
                             glossary_hits=[("Bright", "觉醒者")])
        self.assertIn("Bright → 觉醒者", md)
        self.assertIn("未列出的不代表不存在", md)
        md2 = P.render_prompt(1, items, ["s1"], False, [], [], "术语表.xlsx")
        self.assertIn("润色前先读", md2)

    def test_load_glossary_pairs_from_xlsx(self):
        try:
            from openpyxl import Workbook
        except ImportError:
            self.skipTest("openpyxl 不可用")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "术语表.xlsx")
            wb = Workbook()
            ws = wb.active
            ws.append(["原文", "译文", "备注"])
            ws.append(["Bright", "觉醒者", ""])
            wb.save(path)
            self.assertEqual(P.load_glossary_pairs(path), [("Bright", "觉醒者")])

    def test_glossary_json_preferred_and_loaded(self):
        with tempfile.TemporaryDirectory() as d:
            gpath = os.path.join(d, "glossary.json")
            with open(gpath, "w", encoding="utf-8") as f:
                f.write('{"Yokubo": "保留原文", "Bright": "觉醒者"}')
            # 同时存在 xlsx 名称文件时也优先选 glossary.json
            open(os.path.join(d, "术语表.xlsx"), "wb").close()
            self.assertEqual(P.find_glossary(d), gpath)
            pairs = P.load_glossary_pairs(gpath)
            self.assertIn(("Yokubo", "保留原文"), pairs)
            self.assertIn(("Bright", "觉醒者"), pairs)
            items = [_e("a.rpy", 1, orig="Yokubo smiled", trans="Yokubo 笑了")]
            md = P.render_prompt(1, items, ["s1"], False, [], [], gpath,
                                 glossary_hits=[("Yokubo", "保留原文")])
            self.assertIn("保留原文不译", md)
            self.assertNotIn("回写进去", md)


if __name__ == "__main__":
    unittest.main(verbosity=2)
