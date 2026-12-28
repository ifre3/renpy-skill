#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""polish 两条极简链（plan_batches + merge_polish + state_ledger）的契约测试。"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

_SCRIPTS = Path(__file__).resolve().parents[1]
for _p in (str(_SCRIPTS / "polish"), str(_SCRIPTS / "shared")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import merge_polish  # noqa: E402
import plan_batches as pb  # noqa: E402
import state_ledger  # noqa: E402


def _write_tl(proj, body, name="ch1.rpy", crlf=False):
    tl = Path(proj) / "game" / "tl" / "schinese"
    tl.mkdir(parents=True, exist_ok=True)
    text = body if crlf else body.replace("\r\n", "\n")
    (tl / name).write_bytes(text.encode("utf-8"))
    return tl


def _read_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8-sig"))


class SceneAndPlanTest(unittest.TestCase):
    def test_scene_map_strips_hash_and_ignores_non_label(self):
        with tempfile.TemporaryDirectory() as td:
            tl = _write_tl(td, "translate schinese cafe_opening_abcd1234:\n    e \"Hi\"\n"
                               "label normal_label:\n    e \"Yo\"\n")
            sm = pb.load_scene_map(tl)
            self.assertEqual(sm.get(("ch1.rpy", 1)), "cafe_opening")
            self.assertNotIn(("ch1.rpy", 3), sm)

    def test_attach_scenes_fallback_to_stem(self):
        entries = [{"file": "chapter_2.rpy", "line": 20, "trans": "你好"}]
        pb.attach_scenes(entries, {})
        self.assertEqual(entries[0]["scene"], "chapter_2")

    def test_plan_keeps_small_scenes_and_splits_large(self):
        def seg(scene, n):
            return [(("a.rpy", scene), [{"file": "a.rpy", "line": i, "orig": "abc", "trans": "一二三"}
                                        for i in range(1, n + 1)])]
        batches = pb.plan(seg("s1", 4) + seg("s2", 4), batch_size=20)
        self.assertEqual(len(batches), 1)
        self.assertFalse(batches[0][2])
        batches = pb.plan(seg("big", 25), batch_size=10)
        self.assertEqual(len(batches), 3)
        self.assertTrue(all(b[2] for b in batches))

    def test_plan_max_chars_budget(self):
        seg = [(("a.rpy", "s1"), [{"file": "a.rpy", "line": 1, "orig": "x" * 20, "trans": "字" * 20}]),
               (("a.rpy", "s2"), [{"file": "a.rpy", "line": 30, "orig": "y" * 20, "trans": "字" * 20}])]
        batches = pb.plan(seg, batch_size=50, max_chars=60)
        self.assertEqual(len(batches), 2)

    def test_oneline_keeps_literal_backslash_n(self):
        self.assertEqual(pb._oneline(r"第一行\n第二行"), r"第一行\n第二行")
        self.assertEqual(pb._oneline("第一行\n第二行"), r"第一行\n第二行")


class PromptContractTest(unittest.TestCase):
    def _items(self):
        return [{"file": "ch1.rpy", "line": 5, "orig": "Never!", "trans": "绝不！", "char": "e", "scene": "sc"}]

    def test_polish_default_gives_trans_only(self):
        p = pb.render_prompt(1, self._items(), ["sc"], False, mode="polish")
        self.assertIn("润色", p)
        self.assertIn("只做一轮", p)
        self.assertIn("已否决的做法", p)
        self.assertIn("没改的行不要出现在 JSON 里", p)
        block = pb._script_block(self._items(), mode="polish")
        self.assertFalse(any("原：" in line for line in block))
        self.assertIn("原：", "\n".join(pb._script_block(self._items(), mode="polish", with_orig=True)))
        self.assertNotIn("每 2 批", p)
        self.assertNotIn("控制样本", p)
        self.assertNotIn("judgements", p)

    def test_review_gives_orig_and_trans_and_low_touch(self):
        p = pb.render_prompt(2, self._items(), ["sc"], False, mode="review", fixes_path="/tmp/fixes_002.json")
        self.assertIn("审稿", p)
        self.assertIn("原：Never!", p)
        self.assertIn("译：绝不！", p)
        self.assertIn("不为措辞审美", p)
        self.assertIn("/tmp/fixes_002.json", p)
        self.assertIn("## 裁决基准", p)
        self.assertIn("GB/T 19682", p)

    def test_review_notes_only_for_hits_and_no_polish_rubric(self):
        items = [{"file": "ch1.rpy", "line": 5, "orig": "Kurumi smiled.", "trans": "胡桃笑了。",
                  "char": "c_kurumi", "scene": "sc"}]
        p = pb.render_prompt(3, items, ["sc"], False, mode="review",
                             glossary_hits=[("Kurumi", "胡桃"), ("Saki", "咲")],
                             term_notes={"Kurumi": "女主之一；女性", "Saki": "女主之一；女性"},
                             speaker_notes={"c_kurumi": "胡桃（女）", "c_mc": "主角（男）"})
        self.assertIn("- Kurumi → 胡桃 ｜ 女主之一；女性", p)
        self.assertIn("- Saki → 咲 ｜ 女主之一；女性", p)
        self.assertIn("c_kurumi", p)
        self.assertIn("胡桃（女）", p)
        self.assertNotIn("c_mc", p)  # 本批没出现的说话人不显示
        self.assertIn("备注只作语境参考", p)
        pol = pb.render_prompt(3, items, ["sc"], False, mode="polish",
                               glossary_hits=[("Kurumi", "胡桃")],
                               term_notes={"Kurumi": "女主之一；女性"},
                               speaker_notes={"c_kurumi": "胡桃（女）"})
        self.assertNotIn("## 裁决基准", pol)
        self.assertIn("Kurumi → 胡桃 ｜ 女主之一；女性", pol)

    def test_load_glossary_notes_structured_and_flat(self):
        with tempfile.TemporaryDirectory() as td:
            structured = Path(td) / "a.json"
            structured.write_text(json.dumps({
                "terms": {"Kurumi": " 女性 "},
                "speakers": {"c_kurumi": "胡桃（女）", "bad": 3},
            }, ensure_ascii=False), encoding="utf-8")
            terms, speakers = pb.load_glossary_notes(str(structured))
            self.assertEqual(terms, {"Kurumi": "女性"})
            self.assertEqual(speakers, {"c_kurumi": "胡桃（女）"})
            flat = Path(td) / "b.json"
            flat.write_text(json.dumps({"Kurumi": "女性"}, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(pb.load_glossary_notes(str(flat)), ({"Kurumi": "女性"}, {}))
            self.assertEqual(pb.load_glossary_notes(str(Path(td) / "missing.json")), ({}, {}))
            self.assertEqual(pb.load_glossary_notes(None), ({}, {}))

    def test_auto_discovers_glossary_notes_in_review_prompt(self):
        with tempfile.TemporaryDirectory() as td:
            body = 'translate schinese s1:\n# c_kurumi "Hi Kurumi"\nc_kurumi "你好啊"\n'
            tl = _write_tl(td, body)
            (Path(td) / "glossary.json").write_text(json.dumps({"Kurumi": "胡桃"}, ensure_ascii=False), encoding="utf-8")
            (Path(td) / "glossary_notes.json").write_text(json.dumps({
                "terms": {"Kurumi": "女主之一；女性"},
                "speakers": {"c_kurumi": "胡桃（女）"},
            }, ensure_ascii=False), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = pb.main(["--tl", str(tl), "--mode", "review"])
            self.assertEqual(rc, 0)
            prompt = (Path(td) / ".cache" / "review" / "batch_001.prompt.md").read_text(encoding="utf-8")
            self.assertIn("Kurumi → 胡桃 ｜ 女主之一；女性", prompt)
            self.assertIn("`c_kurumi`：胡桃（女）", prompt)
            self.assertIn("裁决基准", prompt)


class MergePolishTest(unittest.TestCase):
    def _run_merge(self, pool, fixes):
        with tempfile.TemporaryDirectory() as td:
            pp = Path(td) / "pool.json"
            fp = Path(td) / "fixes.json"
            pp.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
            fp.write_text(json.dumps(fixes, ensure_ascii=False), encoding="utf-8")
            return merge_polish.merge(pp, fp)

    def test_no_structure_gate_on_w_tag_and_unchanged_skipped(self):
        pool = [{"file": "ch1.rpy", "line": 2, "type": "tb", "orig": "Wait {w}go.", "trans": "等等 {w}走", "char": "e"},
                {"file": "ch1.rpy", "line": 5, "type": "tb", "orig": "Ok", "trans": "好"}]
        entries, stats = self._run_merge(pool, {
            "ch1.rpy:2": "等等，我们走",
            "ch1.rpy:5": "好",
            "ch1.rpy:99": "孤儿锚点",
        })
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["orig"], "Wait {w}go.")
        self.assertEqual(entries[0]["trans"], "等等，我们走")
        self.assertEqual(entries[0]["char"], "e")
        self.assertNotIn("_old_trans", entries[0])
        self.assertEqual(stats["unchanged"], ["ch1.rpy:5"])
        self.assertEqual(stats["missing"], ["ch1.rpy:99"])

    def test_bad_entries_and_windows_separator_and_list_fixes(self):
        pool = [{"file": "dir/a.rpy", "line": 10, "orig": "Hi", "trans": "嗨"}]
        with tempfile.TemporaryDirectory() as td:
            pp = Path(td) / "p.json"
            fp = Path(td) / "f.json"
            pp.write_text(json.dumps(pool), encoding="utf-8")
            # list 格式 + Windows 反斜杠路径
            fp.write_text(json.dumps([{"file": "dir\\a.rpy", "line": 10, "trans": "你好啊"}]), encoding="utf-8")
            entries, _ = merge_polish.merge(pp, fp)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["file"], "dir/a.rpy")
            # 空译文与坏行号
            fp.write_text(json.dumps({"dir/a.rpy:10": "   ", "dir/a.rpy:abc": "x"}), encoding="utf-8")
            entries, stats = merge_polish.merge(pp, fp)
            self.assertEqual(entries, [])
            self.assertEqual(len(stats["bad"]), 2)

    def test_direction_warning_is_soft_only(self):
        pool = [{"file": "a.rpy", "line": 1, "orig": "He was hit.", "trans": "他被打了"}]
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "out.json"
            pp = Path(td) / "p.json"
            fp = Path(td) / "f.json"
            pp.write_text(json.dumps(pool, ensure_ascii=False), encoding="utf-8")
            # 去掉「被」+ 新增「不」，方向反转风险
            fp.write_text(json.dumps({"a.rpy:1": "他没挨打"}, ensure_ascii=False), encoding="utf-8")
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = merge_polish.main(["--pool", str(pp), "--fixes", str(fp), "-o", str(out)])
            self.assertEqual(rc, 0)  # 软提醒不改退出码
            self.assertIn("方向词变化提醒", buf.getvalue())
            self.assertEqual(len(_read_json(out)), 1)
            self.assertEqual(merge_polish.direction_delta("不不", "不"), "")


class MainPipelineTest(unittest.TestCase):
    def _run(self, argv):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = pb.main(argv)
        return rc, buf.getvalue()

    def test_default_out_dirs_and_unified_ledgers(self):
        with tempfile.TemporaryDirectory() as td:
            body = ('translate schinese sc1:\n# e "Hi there"\ne "你好吗"\n\n'
                    '# e "Bye"\ne ""\n')
            tl = _write_tl(td, body, crlf=True)
            rc, out = self._run(["--tl", str(tl)])
            self.assertEqual(rc, 0)
            pdir = Path(td) / ".cache" / "polish"
            self.assertTrue((pdir / "batch_001.json").is_file())
            batch = _read_json(pdir / "batch_001.json")
            self.assertEqual(len(batch), 1)  # 空译文被跳过
            led = state_ledger.load(td, "polish")
            self.assertEqual(led["flow"], "polish")
            self.assertEqual(led["phase"], "P1")
            self.assertEqual(state_ledger.validate(led, "polish"), [])
            self.assertTrue((pdir / "batch_001.prompt.md").is_file())

            # review 模式独立输出目录与独立账本
            rc, _ = self._run(["--tl", str(tl), "--mode", "review"])
            self.assertEqual(rc, 0)
            rdir = Path(td) / ".cache" / "review"
            self.assertTrue((rdir / "batch_001.json").is_file())
            self.assertIn("原：Hi there", (rdir / "batch_001.prompt.md").read_text(encoding="utf-8"))
            rled = state_ledger.load(td, "review")
            self.assertEqual(rled["phase"], "R1")
            self.assertEqual(state_ledger.validate(rled, "review"), [])
            with tempfile.TemporaryDirectory() as td2:
                self.assertEqual(state_ledger.main(["init", td2, "--flow", "review"]), 0)
            self.assertEqual(state_ledger.main(["check", td, "--flow", "review"]), 0)

    def test_no_duplicate_issue_and_done_skip_and_reset(self):
        with tempfile.TemporaryDirectory() as td:
            tl = _write_tl(td, 'translate schinese s1:\n# e "A"\ne "甲"\n\n# e "B"\ne "乙"\n')
            rc, _ = self._run(["--tl", str(tl), "-o", str(Path(td) / "out")])
            self.assertEqual(rc, 0)
            out_dir = Path(td) / "out"
            bid1 = _read_json(out_dir / "batch_001.json")[0]["file"] + ":" + str(_read_json(out_dir / "batch_001.json")[0]["line"])

            # 未标 done 重跑：不重发已发放批次
            rc, out = self._run(["--tl", str(tl), "-o", str(out_dir)])
            self.assertEqual(rc, 0)
            self.assertFalse((out_dir / "batch_002.json").exists())

            # 标第一批 done 后新增场景 -> 只切新场景为 batch_002
            led = state_ledger.load(td, "polish")
            state_ledger.advance(led, done=[bid1])
            state_ledger.save(td, led, "polish")
            with open(tl / "ch1.rpy", "a", encoding="utf-8", newline="\n") as f:
                f.write('\n\ntranslate schinese s2:\n# e "C"\ne "丙"\n')
            rc, _ = self._run(["--tl", str(tl), "-o", str(out_dir)])
            self.assertEqual(rc, 0)
            b2 = _read_json(out_dir / "batch_002.json")
            self.assertEqual(len(b2), 1)
            self.assertEqual(b2[0]["trans"], "丙")

            # --reset 只把未完成批（batch_002）移入 _superseded，done 批不动
            rc, _ = self._run(["--tl", str(tl), "-o", str(out_dir), "--reset"])
            self.assertEqual(rc, 0)
            self.assertTrue((out_dir / "batch_001.json").exists())
            self.assertFalse((out_dir / "batch_002.json").exists())
            self.assertTrue((out_dir / "_superseded" / "batch_002.json").exists())

            # 显式 include-done 可重润 done 批
            rc, _ = self._run(["--tl", str(tl), "-o", str(out_dir), "--include-done", "--reset"])
            self.assertEqual(rc, 0)
            all_rows = []
            for p in out_dir.glob("batch_*.json"):
                all_rows.extend(_read_json(p))
            self.assertEqual(len(all_rows), 3)

    def test_corrupt_ledger_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            tl = _write_tl(td, 'translate schinese s1:\n# e "A"\ne "甲"\n')
            cache = Path(td) / ".cache"
            cache.mkdir()
            bad_file = cache / "polish_state.json"
            bad_file.write_bytes(b"{not valid json")
            before = bad_file.read_bytes()
            rc, _ = self._run(["--tl", str(tl)])
            self.assertEqual(rc, 2)
            self.assertEqual(bad_file.read_bytes(), before)

    def test_positional_source_and_pool_input(self):
        with tempfile.TemporaryDirectory() as td:
            tl = _write_tl(td, 'translate schinese s1:\n# e "A"\ne "甲"\n')
            # 位置参数直接传 tl 目录
            rc, _ = self._run([str(tl), "-o", str(Path(td) / "pos_out")])
            self.assertEqual(rc, 0)
            self.assertTrue((Path(td) / "pos_out" / "batch_001.json").is_file())
            # 位置参数传 pool json
            pool_file = Path(td) / "pool.json"
            pool_file.write_text(json.dumps([{"file": "x.rpy", "line": 1, "type": "tb", "orig": "Hi", "trans": "嗨"}]), encoding="utf-8")
            rc, _ = self._run([str(pool_file), "-o", str(Path(td) / "pool_out")])
            self.assertEqual(rc, 0)
            self.assertEqual(_read_json(Path(td) / "pool_out" / "batch_001.json")[0]["trans"], "嗨")

    def test_policy_criteria_exports(self):
        import polish_criteria as pc
        self.assertTrue(pc.banned_for_prompt())
        self.assertEqual(len(pc.pragmatic_questions_for_prompt()), len(pc.PRAGMATIC_QUESTIONS))
        self.assertTrue(pc.pragmatics_for_prompt())


if __name__ == "__main__":
    unittest.main()
