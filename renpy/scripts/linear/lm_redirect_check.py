#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lm_redirect_check.py — 离线验证表式线性补丁的「跳转接管」语义

用法:
  python lm_redirect_check.py <游戏目录> [--patch FILE]

为什么需要这条: Ren'Py 的 `Jump.execute` 会把 `context.abnormal` 置 True，
所以 label 回调里的 `abnormal` 参数**不能**当作「这不是场景结束」的凭据 ——
场景用 `jump <导航标签>` 收尾时，abnormal 同样是 True。补丁若写
`if abnormal: return`，这类收尾就永远不会被接管，玩家演完一场就掉进沙盒地图
（AfterDark 0.26 的实测: brighttalk 结尾 jump weekdaybedroomnight_example）。

顺带钉住第二条: 表内场景之间互跳（story1con1 -> story1con3）时，记账必须更新
lm_last/lm_pos，否则下一场收尾会退回去重播兄弟场景。

做法: 从补丁里抽出 _lm_cur/_lm_from_story/lm_next_label/lm_label_callback 原样
执行（假 renpy 环境），跑七种入口断言。退出码 0 = 通过。

判定口径（7 个用例）:
  ① 落穿进表外标签            -> 跳到表里下一条
  ② jump 进表外标签（核心）    -> 同样跳到表里下一条
  ③ 回滚后的重放              -> 不跳（after_rollback）
  ④ 非剧情入口（lm_last 为空/沙盒标签） -> 不跳
  ⑤ 场景 A jump 场景 B       -> 不跳，但 lm_last 更新成 B
  ⑥ 同上                      -> lm_pos 同步
  ⑦ 回滚后的正常落穿          -> 仍然跳（只拦 abnormal 的回滚重放）
"""

import argparse
import io
import os
import re
import sys
import textwrap

IDENT = r"[A-Za-z_]\w*"


def read(path):
    with io.open(path, encoding="utf-8-sig", errors="replace") as fh:
        return fh.read()


def find_patch(game_dir):
    for root, dirs, files in os.walk(game_dir):
        dirs[:] = [d for d in dirs if d not in ("tl", "cache", "saves")]
        for fn in files:
            if fn.startswith("zzz_linear_mode") and fn.endswith(".rpy"):
                return os.path.join(root, fn)
    return None


def slice_between(src, start_pat, end_pat):
    a = src.index(start_pat)
    b = src.index(end_pat, a) if end_pat else len(src)
    return src[a:b]


def main(argv=None):
    ap = argparse.ArgumentParser(description="表式线性补丁的跳转接管语义审计")
    ap.add_argument("game_dir")
    ap.add_argument("--patch", default=None)
    args = ap.parse_args(argv)

    game_dir = os.path.abspath(args.game_dir)
    if not os.path.isdir(game_dir):
        raise SystemExit("游戏目录不存在: %s" % game_dir)
    if not os.path.isdir(os.path.join(game_dir, "game")):
        game_dir = os.path.dirname(game_dir)

    patch = args.patch or find_patch(game_dir)
    if not patch:
        raise SystemExit("没找到表式线性补丁 (默认找 zzz_linear_mode.rpy)")
    src = read(patch)

    if "def lm_label_callback" not in src:
        raise SystemExit("补丁里没有 lm_label_callback，这不是表式补丁?")

    story_body = slice_between(src, "LM_STORY = [", "LM_INDEX = {}")
    story = [m[0] for m in re.findall(r'\(\s*"([^"]+)",\s*"([^"]+)"\s*\)', story_body)]
    if not story:
        raise SystemExit("LM_STORY 解析失败")

    def opt_dict(name, end_pat):
        try:
            body = slice_between(src, name + " = {", end_pat)
        except ValueError:
            return {}
        return dict(re.findall(r'"([^"]+)":\s*"([^"]+)"', body))

    def opt_set(name):
        try:
            body = slice_between(src, name + " = set([", "])")
        except ValueError:
            return set()
        return set(re.findall(r'"([^"]+)"', body))

    legacy = opt_dict("LM_LEGACY", "}")
    sibling = opt_dict("LM_SIBLING", "}")
    noredirect = opt_set("LM_NOREDIRECT")
    protect = opt_set("LM_PROTECT")

    funcs = slice_between(src, "    def _lm_cur():", "    def lm_go(")

    class Jump(Exception):
        pass

    class Store(object):
        pass

    class Game(object):
        store = Store()
        after_rollback = False

    Game.JumpException = Jump

    class Renpy(object):
        store = Store()
        game = Game()

        class _If(object):
            pass

        interface = _If()

        @staticmethod
        def jump(target):
            raise Jump(target)

        @staticmethod
        def notify(msg):
            pass

        @staticmethod
        def hide_screen(name):
            pass

    cfg = type("Config", (), {"label_callbacks": [], "label_callback": None})
    ns = {
        "LM_STORY": [(l, "") for l in story],
        "LM_INDEX": {l: i for i, l in enumerate(story)},
        "LM_STORY_SIZE": len(story),
        "LM_LEGACY": legacy,
        "LM_SIBLING": sibling,
        "LM_NOREDIRECT": noredirect,
        "LM_PROTECT": protect,
        "renpy": Renpy,
        "config": cfg,
        "lm_compensate": lambda lbl: None,
        "lm_reset_ui": lambda: None,
        "lm_in_call": lambda: False,
        "_lm_callback_warned": [False],
    }
    exec(compile(textwrap.dedent(funcs), "<patch>", "exec"), ns)
    cb = ns["lm_label_callback"]

    nav = None
    for cand in ("weekday_evening", "day_cycle", "class_scene", "weekdaybedroomnight_example"):
        if cand not in ns["LM_INDEX"]:
            nav = cand
            break
    if nav is None:
        nav = "_nav_probe"

    fails = []

    def run(desc, label, abnormal, last, after_rollback=False, expect_jump=None):
        st = Renpy.store
        st.lm_last = last
        st.lm_pos = ns["LM_INDEX"].get(last, 0)
        st.lm_auto = True
        st.lm_done = set()
        Renpy.game.after_rollback = after_rollback
        jumped = None
        try:
            cb(label, abnormal)
        except Jump as e:
            jumped = e.args[0]
        if expect_jump is None:
            if jumped is not None:
                fails.append("%s: 不该跳, 却跳到 %s" % (desc, jumped))
        elif jumped != expect_jump:
            fails.append("%s: 期望跳到 %s, 实际 %r" % (desc, expect_jump, jumped))
        return st

    first, second, third = story[0], story[1], story[2]

    run("① 落穿进表外标签", nav, False, first, expect_jump=second)
    run("② jump 进表外标签", nav, True, first, expect_jump=second)
    run("③ 回滚后的重放", nav, True, first, after_rollback=True, expect_jump=None)
    run("④ 非剧情入口 (lm_last 空)", nav, True, "", expect_jump=None)
    run("④ 非剧情入口 (lm_last=沙盒标签)", nav, True, nav, expect_jump=None)
    st = run("⑤ 场景 A jump 场景 B", third, True, first, expect_jump=None)
    if st.lm_last != third:
        fails.append("⑤ lm_last 应更新为 %s, 实际 %s" % (third, st.lm_last))
    if st.lm_pos != ns["LM_INDEX"][third]:
        fails.append("⑥ lm_pos 未同步: %s" % st.lm_pos)
    run("⑦ 回滚后的正常落穿", nav, False, first, after_rollback=True, expect_jump=second)

    print("补丁: %s" % patch)
    print("LM_STORY %d 条 | 表外出口: %s" % (len(story), nav))
    if fails:
        print("[FAIL] 跳转接管语义不成立:")
        for f in fails:
            print("  " + f)
        print("  改法: abnormal 只拦 ① renpy.game.after_rollback ② lm_last 不在表内；")
        print("        表内标签的记账必须在 abnormal 判断之前。")
        return 1

    print("[ok] 落穿/jump 收尾都接管；回滚与开局入口不误跳；表内记账正常")
    return 0


if __name__ == "__main__":
    sys.exit(main())