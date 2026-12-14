# -*- coding: utf-8 -*-
"""linear 组两个独立脚本的回归：lm_verify 的解析层 + lm_redirect_check 的判定口径。

为什么补这一份（2026-12-12）：这两个脚本此前在磁盘上但没有测试，等于「跑过
AfterDark 一次」就直接当能力交付。它们的失效模式都是**静默放行**：

- `lm_verify.py` 的 C 项（读的 flag 没有任何保障来源）判错 → 补丁带着硬伤发出去，
  玩家在第一场就卡住；A/B 项还能因为格式正确而全绿。
- `lm_redirect_check.py` 就是一份写成脚本的回归（七项跳转接管语义）。它自己
  没有测试，则「判定口径被改坏」这件事只能等下一个真实游戏复现。

这里锁两层：解析层（纯正则，容易悄悄漂）+ 判定层（正例必须过、已知错写法必须
被识破）。fixture 是合成补丁，不依赖任何本机游戏目录。
"""

import contextlib
import importlib.util
import io
import os
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_HERE)


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(
        "_%s_under_test" % name, os.path.join(_SCRIPTS, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lm_verify = _load("lm_verify", os.path.join("linear", "lm_verify.py"))
lm_redirect = _load("lm_redirect_check", os.path.join("linear", "lm_redirect_check.py"))


# ── 合成补丁：语法上是真补丁的子集，够两个脚本各自解析 ──────────────
# 跳转接管逻辑写对：abnormal 只在「回滚重放」时拦，表内互跳先记账再 return。
_PATCH_OK = '''\
init -100 python:
    LM_STORY = [
        ("story1con1", "第一场"),
        ("story1con2", "第二场"),
        ("story1con3", "第三场"),
    ]
    LM_INDEX = {}

    LM_NOREDIRECT = set([
        "puzzle_inside",
    ])

    LM_PROTECT = set([])
    LM_SIBLING = {
        "story1con2": "story1con3",
    }
    LM_LEGACY = {}

    LM_INDEX = {lbl: i for i, lbl in enumerate(LM_STORY)}
    LM_STORY_SIZE = len(LM_STORY)

    def _lm_cur():
        return getattr(renpy.store, "lm_last", "")

    def lm_next_label(lbl):
        i = LM_INDEX.get(lbl)
        if i is None or i + 1 >= LM_STORY_SIZE:
            return None
        return LM_STORY[i + 1][0]

    def lm_label_callback(lbl, abnormal):
        if lbl in LM_INDEX:
            renpy.store.lm_last = lbl
            renpy.store.lm_pos = LM_INDEX[lbl]
            return
        if lbl in LM_NOREDIRECT or lbl in LM_PROTECT:
            return
        last = _lm_cur()
        if last not in LM_INDEX:
            return
        if abnormal and renpy.game.after_rollback:
            return
        nxt = lm_next_label(last)
        if nxt:
            renpy.jump(nxt)

    def lm_go(lbl):
        renpy.jump(lbl)

    LM_ROUTER = [
        ('start', 'story1con1'),
    ]
'''

# 同一补丁，只把 abnormal 判据写错（AfterDark 0.26 实测过的那一版）：
# 「jump 收尾也会 abnormal=True」，于是演完一场永远掉回沙盒地图。
_PATCH_ABNORMAL_FIRST = _PATCH_OK.replace(
    """    def lm_label_callback(lbl, abnormal):
        if lbl in LM_INDEX:
            renpy.store.lm_last = lbl
            renpy.store.lm_pos = LM_INDEX[lbl]
            return
        if lbl in LM_NOREDIRECT or lbl in LM_PROTECT:
            return
        last = _lm_cur()
        if last not in LM_INDEX:
            return
        if abnormal and renpy.game.after_rollback:
            return
""",
    """    def lm_label_callback(lbl, abnormal):
        if abnormal:
            return
        if lbl in LM_INDEX:
            renpy.store.lm_last = lbl
            renpy.store.lm_pos = LM_INDEX[lbl]
            return
        if lbl in LM_NOREDIRECT or lbl in LM_PROTECT:
            return
        last = _lm_cur()
        if last not in LM_INDEX:
            return
""",
)


class _TmpPatch(object):
    def __init__(self, text):
        self.text = text
        self._tmp = None

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        path = os.path.join(self._tmp.name, "zzz_linear_mode.rpy")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.text)
        return path

    def __exit__(self, *exc):
        self._tmp.cleanup()
        return False


class TestPatchParsing(unittest.TestCase):
    """lm_verify 的解析层：四张表 + 条件表达式的 flag 提取。"""

    def test_parse_patch_four_tables(self):
        with _TmpPatch(_PATCH_OK) as path:
            story, noredir, sibling, router = lm_verify.parse_patch(path)
        self.assertEqual(story, ["story1con1", "story1con2", "story1con3"])
        self.assertEqual(noredir, ["puzzle_inside"])
        self.assertEqual(sibling, {"story1con2": "story1con3"})
        self.assertEqual(router, ["story1con1"])

    def test_parse_patch_tolerates_missing_optional_tables(self):
        minimal = _PATCH_OK.replace("""    LM_NOREDIRECT = set([
        "puzzle_inside",
    ])
""", "").replace("""    LM_SIBLING = {
        "story1con2": "story1con3",
    }
""", "")
        with _TmpPatch(minimal) as path:
            story, noredir, sibling, router = lm_verify.parse_patch(path)
        self.assertEqual(len(story), 3)
        self.assertEqual(noredir, [])
        self.assertEqual(sibling, {})

    def test_idents_of_strips_noise(self):
        # 只留裸 flag：字符串字面量、属性链、关键字参数名都不是 flag
        got = lm_verify.idents_of(
            'flag_a and "提示文字" in seen and obj.flag_count > 2 '
            'and check(name_flag="x", ok_flag=True)')
        self.assertIn("flag_a", got)
        self.assertIn("seen", got)          # 裸名就是 flag（哪怕是别人写的）
        # 关键字参数的**名**与**值**都不算 flag（`ok_flag=True` 是调用约定，不是条件）
        for noise in ("提示文字", "obj.flag_count", "name_flag", "ok_flag", "check"):
            self.assertNotIn(noise, got)

    def test_idents_of_drops_engine_and_patch_state(self):
        """引擎内置与补丁自身状态不算作品 flag——否则 B/C 项每次都误报。"""
        self.assertEqual(
            lm_verify.idents_of("lm_done >= 1 and totaldays > 2 and renpy.store.x"),
            [])


class TestRedirectVerdict(unittest.TestCase):
    """lm_redirect_check 的判定口径：7 项全过才算成立，已知错写法必须被识破。"""

    def _run(self, text):
        with _TmpPatch(text) as path:
            game_dir = os.path.dirname(path)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = lm_redirect.main([game_dir, "--patch", path])
        return rc, buf.getvalue()

    def test_correct_patch_passes_all_seven(self):
        rc, out = self._run(_PATCH_OK)
        self.assertEqual(rc, 0, out)
        self.assertIn("[ok]", out)

    def test_abnormal_first_is_rejected(self):
        """`if abnormal: return` 会让 jump 收尾永远不被接管——必须报 FAIL。"""
        rc, out = self._run(_PATCH_ABNORMAL_FIRST)
        self.assertEqual(rc, 1, out)
        self.assertIn("[FAIL]", out)
        self.assertIn("jump 进表外标签", out)

    def test_missing_callback_is_refused(self):
        """不是表式补丁 → 直接拒绝，不能默默返回 0 当成「审计通过」。"""
        with _TmpPatch("init python:\n    pass\n") as path:
            with self.assertRaises(SystemExit) as ctx:
                lm_redirect.main([os.path.dirname(path), "--patch", path])
        self.assertIn("lm_label_callback", str(ctx.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)