# -*- coding: utf-8 -*-
"""linear_mode.py 行为回归：分类、内置线性检测、补丁生成、路由链与事件表。

背景（2026-11-05）：AfterDark 实测暴露的回归全部发生在「模板/正则」而非
CLI 参数层——CHANGELOG 曾声称 JumpException 已回灌模板，但生成器实际没有，
导致新生成的补丁「Linear: ON 但永不跳转」。本文件用临时游戏夹具盯住这些
行为，避免文档与模板再次脱节。
"""

import contextlib
import importlib.util
import io
import json
import os
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_HERE)
_LINEAR = os.path.join(_SCRIPTS, "linear", "linear_mode.py")


def _load_linear():
    spec = importlib.util.spec_from_file_location("_linear_mode_under_test", _LINEAR)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lm = _load_linear()


def _write(root, rel, text):
    path = os.path.join(root, rel)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return path


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _run(argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        rc = lm.main(argv)
    return rc, out.getvalue()


def _sandbox_game(root):
    _write(root, "game/script.rpy", """\
label start:
    \"Start.\"
    jump nav_hub

label nav_hub:
    \"Where to?\"

label yes1:
    \"branch stub\"

label story_one:
    \"One.\"
    \"Two.\"
    \"Three.\"
    \"Four.\"

label story_two:
    \"Alpha.\"
    \"Beta.\"
    \"Gamma.\"
    \"Delta.\"
""")
    return os.path.join(root, "game")


def _builtin_gamemode(root):
    _write(root, "game/script.rpy", """\
default gamemode = \"sandbox\"

label start:
    $ gamemode = \"linear\"
    jump linear

label linear:
    \"Built-in linear entry.\"
    \"Second line.\"
    \"Third line.\"
    \"Fourth line.\"
""")
    return os.path.join(root, "game")


class LinearModeTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="linear_mode_")
        self.root = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def game(self):
        return os.path.join(self.root, "game")


class TestClassification(LinearModeTestBase):
    def test_story_and_nav_are_separated(self):
        game = _sandbox_game(self.root)
        labels, _, duplicates = lm.parse_game(game)
        story, nav = lm.classify(labels, min_says=4)

        self.assertEqual(duplicates, [])
        self.assertIn("story_one", story)
        self.assertIn("story_two", story)
        self.assertIn("nav_hub", nav)
        self.assertIn("yes1", nav)
        self.assertNotIn("story_one", nav)

    def test_screen_language_underscore_label_is_ignored(self):
        _write(self.root, "game/screens.rpy", """\
screen sample():
    vbox:
        label _(\"To Meet this Character?\"):
            style \"confirm_prompt\"

label real_scene:
    \"A.\"
    \"B.\"
    \"C.\"
    \"D.\"
""")
        labels, _, duplicates = lm.parse_game(self.game())

        self.assertEqual(duplicates, [], "screen 的 label _() 不应算脚本标签")
        self.assertNotIn("_", labels)
        self.assertIn("real_scene", labels)


class TestBuiltinDetection(LinearModeTestBase):
    def test_detects_gamemode_variable(self):
        game = _builtin_gamemode(self.root)
        labels, files, _ = lm.parse_game(game)
        hits, event_file, event_ids = lm.detect_linear(game, files)

        self.assertTrue(lm.has_builtin_linear(hits, event_ids))
        self.assertIn("game_mode 变量", [n for n in hits if hits[n]])
        self.assertIsNone(event_file)

    def test_detects_gamemodelinear_style(self):
        game = _sandbox_game(self.root)
        _write(self.root, "game/mode.rpy", """\
default gamemodelinear = False

label mode_start:
    $ gamemodelinear = True
    if gamemodelinear == True:
        jump linear_start

label linear_start:
    \"Linear.\"
""")
        labels, files, _ = lm.parse_game(game)
        hits, _, event_ids = lm.detect_linear(game, files)

        self.assertTrue(lm.has_builtin_linear(hits, event_ids))
        self.assertTrue(hits["模式变量赋值"])
        self.assertTrue(hits["线性模式判定"])

    def test_detects_lineareventlist_style(self):
        """FriendshipClub 式：入口叫 lineareventlist，事件末尾 jump 回去。

        旧 regex 是 `label linear\\b` / `jump linear\\b`，两条都吃不下
        lineareventlist，只能靠 gamemodelinear 变量兜住；一旦那行变量被
        重构掉，整套机制就会漏检 → add 叠补丁。
        """
        game = _sandbox_game(self.root)
        _write(self.root, "game/Ev.rpy", """\
label saeevent1:
    \"a\"
    if gamemodelinear == True:
        jump lineareventlist

label lineareventlist:
    if saeeventcheck1 == False:
        jump saeevent1
""")
        labels, files, _ = lm.parse_game(game)
        hits, _, event_ids = lm.detect_linear(game, files)

        self.assertTrue(hits["linear 入口"], hits["linear 入口"])
        self.assertTrue(hits["linear 跳转"], hits["linear 跳转"])
        self.assertTrue(lm.has_builtin_linear(hits, event_ids))

    def test_linear_prefixed_label_is_not_builtin(self):
        """`label linearity_*` 这种撞前缀的动画标签不能算线性入口。"""
        game = _sandbox_game(self.root)
        _write(self.root, "game/anim.rpy", """\
label linearity_test:
    \"x\"
""")
        labels, files, _ = lm.parse_game(game)
        hits, _, event_ids = lm.detect_linear(game, files)

        self.assertFalse(hits["linear 入口"])
        self.assertFalse(lm.has_builtin_linear(hits, event_ids))

    def test_detects_event_list(self):
        game = _sandbox_game(self.root)
        _write(self.root, "game/events.rpy", """\
define ev_a = Event(id=\"scene_a\")
define ev_b = Event(id=\"scene_b\")

def get_event_list():
    return [
        ev_a,
        ev_b,
    ]

label scene_a:
    \"A.\"

label scene_b:
    \"B.\"
""")
        labels, files, _ = lm.parse_game(game)
        hits, event_file, event_ids = lm.detect_linear(game, files)

        self.assertTrue(lm.has_builtin_linear(hits, event_ids))
        self.assertEqual(event_ids, ["ev_a", "ev_b"])
        self.assertIsNotNone(event_file)
        self.assertEqual(
            lm.build_event_map(game),
            {"ev_a": ("scene_a", "events.rpy:1"),
             "ev_b": ("scene_b", "events.rpy:2")},
        )


class TestAddPatch(LinearModeTestBase):
    def _patch(self):
        return _read(os.path.join(self.game(), "zzz_linear_mode.rpy"))

    def test_generated_patch_reraises_jump_exception(self):
        _sandbox_game(self.root)
        rc, out = _run(["add", self.root, "--min-says", "4"])

        self.assertEqual(rc, 0, out)
        patch = self._patch()
        callback = patch.split("def lm_label_callback", 1)[1].split(
            "# 引擎版本自适应", 1)[0]
        self.assertIn("except renpy.game.JumpException:", callback)
        self.assertLess(
            callback.index("except renpy.game.JumpException:"),
            callback.index("except Exception:"),
            "JumpException 必须在兜底 except Exception 之前放行",
        )

    def test_generated_story_list_uses_classification(self):
        _sandbox_game(self.root)
        rc, out = _run(["add", self.root, "--min-says", "4"])

        self.assertEqual(rc, 0, out)
        story = self._patch().split("LM_STORY = [", 1)[1].split("]", 1)[0]
        self.assertIn('"story_one"', story)
        self.assertNotIn('"nav_hub"', story, "低对话量导航标签不应进线性表")
        self.assertNotIn('"yes1"', story, "分支桩标签不应进线性表")

    def test_refuses_builtin_linear_without_force(self):
        game = _builtin_gamemode(self.root)
        rc, out = _run(["add", self.root])

        self.assertEqual(rc, 2)
        self.assertIn("已内置线性机制", out)
        self.assertFalse(os.path.exists(os.path.join(game, "zzz_linear_mode.rpy")))

    def test_force_overrides_builtin_guard(self):
        _builtin_gamemode(self.root)
        rc, out = _run(["add", self.root, "--force"])

        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.exists(
            os.path.join(self.game(), "zzz_linear_mode.rpy")))


class TestRouterAndModify(LinearModeTestBase):
    def test_extract_router_reads_elif_chain(self):
        game = _sandbox_game(self.root)
        _write(self.root, "game/router.rpy", """\
label yukilibraryevents:
    if storydream1 == 1 and storydream2 == 0:
        jump library_yuki
    elif yukilibraryintro == 0:
        jump yuki_library_intro
    elif Yuki.affection >= 10 and yuki10event == 0:
        jump yuki_10_event
    else:
        jump library_yuki

label after:
    \"x\"
""")
        entries = lm.extract_router(game, "yukilibraryevents")

        self.assertEqual(entries, [
            ("storydream1 == 1 and storydream2 == 0", "library_yuki"),
            ("yukilibraryintro == 0", "yuki_library_intro"),
            ("Yuki.affection >= 10 and yuki10event == 0", "yuki_10_event"),
        ])

    def test_modify_appends_unlisted_events(self):
        game = _sandbox_game(self.root)
        path = _write(self.root, "game/events.rpy", """\
define ev_a = Event(id=\"scene_a\")
define ev_b = Event(id=\"scene_b\")

def get_event_list():
    return [
        ev_a,
    ]

label scene_a:
    \"A.\"

label scene_b:
    \"B.\"
""")
        rc, out = _run(["modify", game, "--append-new", "--yes"])

        self.assertEqual(rc, 0, out)
        text = _read(path)
        self.assertIn("ev_b,", text)
        self.assertTrue(os.path.exists(path + ".bak"))


class TestChainLint(LinearModeTestBase):
    """链式补丁体检：幽灵 flag / 编号错位 / 日期漂移 / 重复块 / 目标缺失。

    背景（2026-11-26）：FriendshipClub 0.18 的 152 块线性链（AI 生成、非作者）
    实测存在 5 处 flag↔label 编号错位、17 处星期算术漂移、1 个从未置 True 的
    门控 flag、1 组重复块。这些错误肉眼不可见，所以固化成 lint + 回归。
    """

    def _chain_game(self, chain_text):
        _write(self.root, "game/script.rpy", """\
default mainevent1flag = False
default mainevent2flag = False
default ghostflag = False

label me1:
    \"one\"
    $ mainevent1flag = True
    jump lineareventlist

label me2:
    \"two\"
    $ mainevent2flag = True
    jump lineareventlist

label me42:
    \"not the right target\"
""")
        _write(self.root, "game/linearstuff.rpy", chain_text)
        return os.path.join(self.root, "game")

    def test_lint_flags_ghost_mismatch_date_and_duplicates(self):
        game = self._chain_game("""\
label lineareventlist:
    if ghostflag == False:
        $ totaldays += 1
        show monday onlayer date
        jump me1
    if mainevent1flag == False:
        $ totaldays += 2
        show friday onlayer date
        jump me2
    if mainevent1flag == False:
        $ totaldays += 2
        show friday onlayer date
        jump me2
    if mainevent2flag == False:
        $ totaldays += 1
        show friday onlayer date
        jump me42
    if mainevent2flag == False:
        $ totaldays += 1
        jump me404
""")
        rc, out = _run(["lint", game])

        self.assertEqual(rc, 1, out)
        self.assertIn("ghostflag", out)
        self.assertIn("从未置 True", out)
        self.assertIn("疑似编号错位", out)
        self.assertIn("日期算术", out)
        self.assertIn("重复块", out)
        self.assertIn("me404", out)

    def test_lint_passes_clean_chain(self):
        game = self._chain_game("""\
label lineareventlist:
    if mainevent1flag == False:
        $ totaldays += 1
        show tuesday onlayer date
        jump me1
    if mainevent2flag == False:
        $ totaldays += 1
        show wednesday onlayer date
        jump me2
""")
        rc, out = _run(["lint", game])

        self.assertEqual(rc, 0, out)
        self.assertIn("链结构自洽", out)

    def test_lint_json_output(self):
        game = self._chain_game("""\
label lineareventlist:
    if ghostflag == False:
        $ totaldays += 1
        jump me1
    if mainevent1flag == False:
        $ totaldays += 1
        jump me1
""")
        rc, out = _run(["lint", game, "--json"])

        self.assertEqual(rc, 1, out)
        self.assertIn('"errors"', out)
        self.assertIn("ghostflag", out)

    def test_lint_without_chain_reports_nothing(self):
        _sandbox_game(self.root)
        rc, out = _run(["lint", self.root])

        self.assertEqual(rc, 0, out)
        self.assertIn("未发现链式线性补丁", out)


class TestSchedulerDetection(LinearModeTestBase):
    def test_detect_navigation_scheduler_from_daypassage_and_weekday_chain(self):
        _write(self.root, "game/Time.rpy", """\
label daypassage:
    if day == 1:
        jump gotues
    if day == 2:
        jump goweds
    else:
        jump weekendpassage

label weekdaylunch:
    if totaldays >= 14 and mainevent8flag == False:
        jump me8
    if totaldays >= 23 and mainevent19flag == False:
        jump me19
    jump nobody

label goweds:
    $ totaldays += 1
    $ day += 1
    jump weekdaylunch
""")
        labels, _, _ = lm.parse_game(self.game())
        sched = lm.detect_navigation_scheduler(labels)

        names = [s[0] for s in sched]
        self.assertIn("daypassage", names)
        self.assertIn("weekdaylunch", names)
        self.assertIn("goweds", names)

    def test_analyze_prefers_builtin_entry_over_chain_rewrite(self):
        """有自带入口 + 有链文件时，结论必须是「用自带入口」，链只作为附带信息。

        2026-12 回归：旧版先判 chains，于是被误判的链（如 IrisEvents 2/4 块）
        会把「用自带入口」顶掉，读者接着就改名停用原链、另写一份补丁。
        """
        _write(self.root, "game/Time.rpy", """\
label daypassage:
    if day == 1:
        jump gotues

label weekdaylunch:
    if totaldays >= 14:
        jump me8
    jump nobody

label me8:
    \"x\"
    $ mainevent8flag = True
""")
        _write(self.root, "game/mode.rpy", """\
default gamemodelinear = False
""")
        _write(self.root, "game/linearstuff.rpy", """\
label lineareventlist:
    if mainevent1flag == False:
        $ totaldays += 1
        jump me1
    if mainevent2flag == False:
        $ totaldays += 1
        jump me2
    if mainevent3flag == False:
        $ totaldays += 1
        jump me3
    if mainevent4flag == False:
        $ totaldays += 1
        jump me4
    if mainevent5flag == False:
        $ totaldays += 1
        jump me5
    if mainevent6flag == False:
        $ totaldays += 1
        jump me6

label me1:
    \"1\"
    $ mainevent1flag = True
    jump lineareventlist

label me2:
    \"2\"
    $ mainevent2flag = True
    jump lineareventlist

label me3:
    \"3\"
    $ mainevent3flag = True
    jump lineareventlist

label me4:
    \"4\"
    $ mainevent4flag = True
    jump lineareventlist

label me5:
    \"5\"
    $ mainevent5flag = True
    jump lineareventlist

label me6:
    \"6\"
    $ mainevent6flag = True
    jump lineareventlist
""")
        rc, out = _run(["analyze", self.root])

        self.assertEqual(rc, 0, out)
        self.assertIn("导航层调度器", out)
        self.assertIn("接管导航层", out)
        self.assertIn("直接使用游戏内 Linear 模式", out)
        self.assertIn("不要叠加 add 补丁", out)
        # 链文件仍要点名，但只是附带信息，不能给「重建」的暗示
        self.assertIn("链式路由文件", out)
        self.assertIn("linearstuff.rpy", out)
        self.assertNotIn("检测到后置链式线性补丁", out)
        self.assertNotIn("决定修补还是重建", out)


class TestTableLint(LinearModeTestBase):
    """表驱动补丁体检（LIN_ORDER / LIN_FLAG / LIN_END）。

    背景（2026-11-28）：FriendshipClub 0.18 的线性补丁从「152 块 if 链」改成
    「151 条顺序表 + 播完记账 + 可切换」后，旧的 lint 只会把 `jump expression`
    误报成「跳向不存在的标签 'expression'」，真该查的四件事（表项是否存在、
    flag 是否真被置位、出口是否有钩子、表外是否漏排）一件都查不了。
    """

    def _table_game(self,
                    order="'me1', 'me2'",
                    flags='"me1": "mainevent1flag", "me2": "mainevent2flag"',
                    ends='"lineareventlist", "dayending"'):
        _write(self.root, "game/script.rpy", """\
default mainevent1flag = False
default mainevent2flag = False

label me1:
    \"one\"
    $ mainevent1flag = True
    jump lineareventlist

label me2:
    \"two\"
    $ mainevent2flag = True
    jump dayending

label dayending:
    \"end\"
""")
        _write(self.root, "game/zzz_linear_mode.rpy", """\
default lin_done = []

init -2 python:
    LIN_ORDER = [%s]
    LIN_FLAG = {%s}
    LIN_END = {%s}


label lineareventlist:
    $ _lin_nxt = lin_next()
    jump expression _lin_nxt
""" % (order, flags, ends))
        return self.root

    def test_table_lint_clean(self):
        rc, out = _run(["lint", self._table_game()])

        self.assertEqual(rc, 0, out)
        self.assertIn("表驱动线性补丁体检", out)
        self.assertIn("顺序表自洽", out)

    def test_table_lint_missing_label_and_ghost_flag(self):
        game = self._table_game(order="'me1', 'me9'",
                                flags='"me1": "mainevent1flag", "me9": "ghostflag"')
        rc, out = _run(["lint", game])

        self.assertEqual(rc, 1, out)
        self.assertIn("不存在", out)
        self.assertIn("幽灵 flag", out)

    def test_table_lint_duplicate_entries(self):
        rc, out = _run(["lint", self._table_game(order="'me1', 'me2', 'me1'")])

        self.assertEqual(rc, 1, out)
        self.assertIn("重复出现", out)

    def test_table_lint_json_mode(self):
        import json as _json
        rc, out = _run(["lint", self._table_game(), "--json"])
        data = _json.loads(out)

        self.assertEqual(rc, 0, out)
        self.assertEqual(data["mode"], "table")
        self.assertEqual(data["entries"], 2)

    def test_parse_linear_table_accepts_tuples(self):
        text = ('init python:\n'
                '    LIN_ORDER = [("me1", "script.rpy:216"), "me2"]\n'
                '    LIN_END = {"dayending"}\n')
        order, flags, ends = lm.parse_linear_table(text)

        self.assertEqual(order, ["me1", "me2"])
        self.assertEqual(flags, {})
        self.assertEqual(ends, {"dayending"})

    def test_parse_linear_table_rejects_plain_rpy(self):
        self.assertIsNone(lm.parse_linear_table('label start:\n    "hi"\n'))

    def test_analyze_recognizes_table_patch(self):
        rc, out = _run(["analyze", self._table_game()])

        self.assertEqual(rc, 0, out)
        self.assertIn("表驱动线性补丁", out)
        self.assertIn("--table", out)

    def test_find_chain_files_ignores_event_internal_hooks(self):
        """事件脚本里每个事件 1 个 `if flag == False` 钩子，不该被当成链。"""
        _write(self.root, "game/Ev.rpy", """\
label ev1:
    \"a\"
    if mainevent1flag == False:
        jump ev2

label ev2:
    \"b\"
    if mainevent1flag == False:
        jump ev3

label ev3:
    \"c\"
    if mainevent1flag == False:
        jump ev4

label ev4:
    \"d\"
""")
        labels, _, _ = lm.parse_game(self.root)
        self.assertEqual(lm.find_chain_files(self.root, labels), [])


class TestChainShape(LinearModeTestBase):
    """链文件按「单 label 内块密度」判定，不看总块数。

    误判（IrisEvents 2/4、scriptchp2 2/20 被当成链）会让 analyze 把
    「用自带入口」的结论顶掉，这正是 2026-12 那次乱改的起点。
    """

    def test_scattered_hooks_are_not_a_chain(self):
        _write(self.root, "game/Ev.rpy", """\
label ev1:
    \"a\"
    if mainevent1flag == False:
        jump ev2
    if mainevent2flag == False:
        jump ev3

label ev2:
    \"b\"
    if mainevent3flag == False:
        jump ev4
    if mainevent4flag == False:
        jump ev5
""")
        labels, _, _ = lm.parse_game(self.root)
        self.assertEqual(lm.find_chain_files(self.root, labels), [])

    def test_dense_dispatcher_is_a_chain(self):
        body = ["label lineareventlist:"]
        for i in range(1, 7):
            body += ["    if mainevent%dflag == False:" % i,
                     "        $ totaldays += 1",
                     "        jump me%d" % i]
        _write(self.root, "game/linearstuff.rpy", "\n".join(body) + "\n")

        labels, _, _ = lm.parse_game(self.root)
        found = lm.find_chain_files(self.root, labels)
        self.assertEqual([os.path.basename(p) for p, _, _ in found],
                         ["linearstuff.rpy"])

    def test_backup_of_active_chain_is_not_disabled(self):
        """linearstuff.rpy.bak 与原文件并存 = 普通备份，不能报成「链已停用」。"""
        _write(self.root, "game/linearstuff.rpy", """\
label lineareventlist:
    if mainevent1flag == False:
        jump me1
    if mainevent2flag == False:
        jump me2
    if mainevent3flag == False:
        jump me3
""")
        _write(self.root, "game/linearstuff.rpy.bak",
               _read(os.path.join(self.root, "game/linearstuff.rpy")))

        self.assertEqual(lm.find_disabled_chains(self.root), [])


class TestTrace(LinearModeTestBase):
    """运行时埋点 + 实跑对照（静态 lint 补不上的那一半）。"""

    def _game(self, order=("me1", "me2", "me3")):
        body = ["label start:", '    "Start."', "    jump hub", "",
                "label hub:", '    "Where to?"', ""]
        for name in ("me1", "me2", "me3", "me4"):
            body += ["label %s:" % name,
                     '    "%s a."' % name, '    "%s b."' % name,
                     '    "%s c."' % name, '    "%s d."' % name, ""]
        _write(self.root, "game/script.rpy", "\n".join(body))
        _write(self.root, "game/zzz_linear_mode.rpy", """\
init -2 python:
    LIN_ORDER = [%s]
""" % ", ".join("'%s'" % x for x in order))
        return self.root

    def _log(self, rows):
        path = lm.trace_log_path(os.path.join(self.root, "game"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            for row in rows:
                if isinstance(row, str):
                    fh.write(row + "\n")
                else:
                    fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        return path

    @staticmethod
    def _rec(label, totaldays, day=1, abnormal=False):
        return {"t": 0.0, "label": label, "abnormal": abnormal,
                "totaldays": totaldays, "day": day}

    def test_install_writes_patch_with_callbacks(self):
        game = self._game()
        rc, out = _run(["trace", self.root])

        self.assertEqual(rc, 0, out)
        patch = _read(os.path.join(self.root, "game", "zzz_linear_trace.rpy"))
        self.assertIn("config.label_callbacks.append", patch)
        self.assertIn("linear_trace.jsonl", patch)
        self.assertIn('getattr(config, "basedir"', patch)
        self.assertIn('getattr(config, "savedir"', patch)
        self.assertTrue(os.path.isdir(os.path.join(self.root, "game", ".cache")))

    def test_install_twice_requires_force(self):
        self._game()
        _run(["trace", self.root])
        rc, out = _run(["trace", self.root])

        self.assertEqual(rc, 2, out)
        self.assertIn("--force", out)

        rc, out = _run(["trace", self.root, "--force"])
        self.assertEqual(rc, 0, out)
        self.assertTrue(os.path.isfile(
            os.path.join(self.root, "game", "zzz_linear_trace.rpy.bak")))

    def test_remove_deletes_patch(self):
        self._game()
        _run(["trace", self.root])
        rc, out = _run(["trace", self.root, "--remove"])

        self.assertEqual(rc, 0, out)
        self.assertFalse(os.path.isfile(
            os.path.join(self.root, "game", "zzz_linear_trace.rpy")))

    def test_report_without_log_is_usage_error(self):
        self._game()
        rc, out = _run(["trace", self.root, "--report"])

        self.assertEqual(rc, 2, out)
        self.assertIn("没有埋点日志", out)

    def test_report_clean_run_passes(self):
        self._game()
        self._log([self._rec("start", 0), self._rec("hub", 0),
                   self._rec("me1", 1, 1), self._rec("me2", 2, 2),
                   self._rec("me3", 3, 3)])
        rc, out = _run(["trace", self.root, "--report"])

        self.assertEqual(rc, 0, out)
        self.assertIn("没查出偏差", out)
        self.assertIn("3 项", out)

    def test_report_flags_duplicate_and_totaldays_rollback(self):
        self._game()
        self._log([self._rec("me1", 1), self._rec("me1", 0)])

        rc, out = _run(["trace", self.root, "--report"])
        self.assertEqual(rc, 1, out)
        self.assertIn("重复播放", out)
        self.assertIn("totaldays 回退", out)

    def test_report_flags_order_inversion_and_unplayed(self):
        self._game()
        self._log([self._rec("me2", 1), self._rec("me1", 2)])

        rc, out = _run(["trace", self.root, "--report"])
        self.assertEqual(rc, 1, out)
        self.assertIn("顺序颠倒", out)
        self.assertIn("me3", out)          # 未播项要点名
        self.assertIn("本次未播", out)

    def test_report_flags_out_of_table_story(self):
        """脚本里像剧情的 me4 没排进表 → 表外剧情被播。"""
        self._game(order=("me1", "me2", "me3"))
        self._log([self._rec("me1", 1), self._rec("me4", 2)])

        rc, out = _run(["trace", self.root, "--report"])
        self.assertEqual(rc, 1, out)
        self.assertIn("表外剧情被播", out)

    def test_report_without_table_skips_order_checks(self):
        _sandbox_game(self.root)
        self._log([{"t": 0.0, "label": "story_one", "abnormal": False,
                    "totaldays": 1, "day": 1}])

        rc, out = _run(["trace", self.root, "--report"])
        self.assertEqual(rc, 0, out)
        self.assertIn("无顺序表", out)

    def test_report_tolerates_bad_lines(self):
        self._game()
        self._log(["not json", self._rec("me1", 1)])

        rc, out = _run(["trace", self.root, "--report"])
        self.assertEqual(rc, 0, out)
        self.assertIn("坏行 1 条", out)

    def test_report_json_payload(self):
        self._game()
        self._log([self._rec("me1", 1)])
        rc, out = _run(["trace", self.root, "--report", "--json"])

        data = json.loads(out)
        self.assertEqual(rc, 0, out)
        self.assertEqual(data["records"], 1)
        self.assertEqual(data["order_len"], 3)
        self.assertIn("warnings", data)

    # --- 分段：读档起步不应被当成顺序错误 ---

    def test_load_marker_cuts_earlier_segment(self):
        self._game()
        self._log([{"event": "start"}, self._rec("me1", 1), self._rec("me2", 2),
                   self._rec("me3", 3), {"event": "load"}, self._rec("me2", 2)])
        rc, out = _run(["trace", self.root, "--report"])

        self.assertEqual(rc, 0, out)          # 载入后 me2 单条，别拿它和前面比出「颠倒」
        self.assertIn("载入存档", out)
        self.assertIn("读档前的项本来就没播", out)

    def test_disorder_after_load_is_still_reported(self):
        self._game()
        self._log([{"event": "load"}, self._rec("me3", 3), self._rec("me1", 1)])
        rc, out = _run(["trace", self.root, "--report"])

        self.assertEqual(rc, 1, out)
        self.assertIn("顺序颠倒", out)

    def test_all_flag_ignores_markers(self):
        self._game()
        self._log([{"event": "start"}, self._rec("me3", 3), self._rec("me1", 1),
                   {"event": "load"}, self._rec("me2", 2)])
        rc, out = _run(["trace", self.root, "--report", "--all"])

        self.assertEqual(rc, 1, out)
        self.assertIn("顺序颠倒", out)
        self.assertIn("全程", out)

    def test_abnormal_entry_after_load_is_not_warned(self):
        self._game()
        self._log([{"event": "load"},
                   self._rec("me1", 1, abnormal=True)])
        rc, out = _run(["trace", self.root, "--report"])

        self.assertEqual(rc, 0, out)
        self.assertNotIn("异常入口", out)

    def test_trailing_load_without_scenes(self):
        self._game()
        self._log([{"event": "start"}, self._rec("me1", 1), {"event": "load"}])
        rc, out = _run(["trace", self.root, "--report"])

        self.assertEqual(rc, 1, out)
        self.assertIn("读档后没继续", out)


class TestTableGates(LinearModeTestBase):
    """LM_GATES 是门控规格表，不是完成 flag 映射——别拿它去查「是否置 True」。"""

    def _gate_game(self, gates):
        _write(self.root, "game/script.rpy", """\
label start:
    jump me1

label me1:
    "one a"
    "one b"
    "one c"
    "one d"

label me2:
    "two a"
    "two b"
    "two c"
    "two d"
    jump start
""")
        _write(self.root, "game/zzz_linear_mode.rpy", """\
init -2 python:
    LM_STORY = ["me1", "me2"]
    LM_GATES = {
%s
    }
""" % gates)
        return self.root

    def test_gate_specs_are_not_ghost_flags(self):
        game = self._gate_game(
            "        'me1': (10, [('Izra', 'affection', 5)]),\n"
            "        'me2': (None, [('Mei', 'affection', 8)]),")
        rc, out = _run(["lint", game, "--table"])

        self.assertEqual(rc, 0, out)
        self.assertNotIn("[ERROR]", out)
        self.assertIn("门控表 2 条", out)
        self.assertIn("门控: 2", out)

    def test_malformed_gate_spec_warns(self):
        game = self._gate_game("        'me1': (10, 'not-a-list'),")
        rc, out = _run(["lint", game, "--table"])

        self.assertEqual(rc, 0, out)          # 形状问题只 WARN，不当阻断
        self.assertIn("门控表形状不对", out)

    def test_string_value_still_checked_as_flag(self):
        """字符串值仍是完成 flag，幽灵判定必须保留。"""
        game = self._gate_game("        'me1': 'ghostflag',")
        rc, out = _run(["lint", game, "--table"])

        self.assertEqual(rc, 1, out)
        self.assertIn("幽灵 flag", out)
        self.assertIn("ghostflag", out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
