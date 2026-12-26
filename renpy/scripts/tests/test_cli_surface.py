"""CLI 门面契约：每个子命令的 --help 都必须成功返回。

回归背景：`remove_translated` / `patch_android_tablet` 把 `--help` 当成
「未知操作 / 路径不存在」处理并 exit 1。门面把参数原样转发，导致上层
批量探测可用性时会把这两个正常工具误判为不可用。

清单来源：直接读门面的 `TOOL_SCRIPTS`（它本身来自注册表）。这里不再手抄
一份子命令名单——手抄那份是纯冗余，新增子命令时它只会逼人记得改测试，
而「每个注册过的子命令 --help 都能跑」本来就该逐个遍历全局注册表。
"""

import os
import subprocess
import sys
import tempfile
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_CLI = os.path.join(_TOOLS, "renpy-tools-cli.py")


def _load_cli():
    import importlib.util

    spec = importlib.util.spec_from_file_location("_cli_surface", _CLI)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    return cli


def _run(args):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run(
        [sys.executable, _CLI, *args], capture_output=True, env=env
    )


class TestCliSurface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cli = _load_cli()
        cls.subcommands = sorted(cls.cli.TOOL_SCRIPTS)

    def test_registry_is_not_empty(self):
        """遍历注册表的前提：它真的登记了东西（空表会让下面全绿）。"""
        self.assertGreater(len(self.subcommands), 0)

    def test_no_duplicate_script_paths(self):
        """两个子命令指同一个脚本通常是手抄路径写串了。"""
        paths = [os.path.normcase(p) for p in self.cli.TOOL_SCRIPTS.values()]
        self.assertEqual(len(paths), len(set(paths)))

    def test_alias_by_script_stem_resolves(self):
        """按脚本文件名叫也行（check_term_lock / add_fonts）；连字符写法也认。"""
        for name in ("check_term_lock", "add_fonts", "tl_check", "check-term-lock"):
            with self.subTest(cmd=name):
                r = _run([name, "--help"])
                self.assertEqual(r.returncode, 0,
                                 r.stderr.decode("utf-8", "replace")[:200])

    def test_alias_table_is_derived_and_unambiguous(self):
        cli = self.cli
        self.assertGreater(len(cli.REG.ALIASES), 0)
        for alias, target in cli.REG.ALIASES.items():
            self.assertIn(target, cli.TOOL_SCRIPTS)
            self.assertNotIn(alias, cli.TOOL_SCRIPTS)   # 别名不覆盖真名
        # 撞名简写不登记（check_fonts→fonts 撞 setup/fonts）
        self.assertNotEqual(cli.REG.ALIASES.get("fonts"), "fontcheck")
        self.assertNotEqual(cli.REG.ALIASES.get("i18n"), "langcheck")

    def test_unknown_command_suggests_nearest(self):
        r = _run(["termlok"])
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 2)
        self.assertIn("你是不是想用", out)
        self.assertIn("termlock", out)
        self.assertNotIn("可用:", out)     # 有近似项就不再吐全表

    def test_unknown_command_far_from_anything_lists_all(self):
        r = _run(["zzzqqq"])
        out = r.stdout.decode("utf-8", "replace")
        self.assertEqual(r.returncode, 2)
        self.assertIn("可用:", out)

    def test_list_succeeds(self):
        r = _run(["list"])
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace")[:300])
        self.assertIn("all", r.stdout.decode("utf-8", "replace"))

    def test_unknown_command_is_rejected(self):
        r = _run(["no_such_command"])
        self.assertEqual(r.returncode, 2)
        self.assertIn("未知命令", r.stdout.decode("utf-8", "replace"))

    def test_list_rejects_extra_args(self):
        r = _run(["list", "extra"])
        self.assertEqual(r.returncode, 2)

    def test_every_subcommand_help_succeeds(self):
        for name in self.subcommands:
            with self.subTest(cmd=name):
                r = _run([name, "--help"])
                self.assertEqual(
                    r.returncode, 0,
                    f"{name} --help 返回 {r.returncode}: "
                    f"{r.stderr.decode('utf-8', 'replace')[:200]}",
                )

    def test_no_subcommand_shows_help(self):
        r = _run([])
        self.assertEqual(r.returncode, 0)

    def test_root_help_flag(self):
        r = _run(["--help"])
        self.assertEqual(r.returncode, 0)
        out = r.stdout.decode("utf-8", "replace")
        # --help 要能回答「你会什么」：能力大类 + 下一步入口，不是只打 usage
        self.assertIn("Ren'Py 工具集", out)
        self.assertIn("list", out)
        self.assertIn("all <", out)

    def test_docs_stats_and_help(self):
        """docs 是维护入口：--help 成功、统计能出、--json 是纯 JSON。"""
        self.assertEqual(_run(["docs", "--help"]).returncode, 0)
        r = _run(["docs", "--json"])
        self.assertEqual(r.returncode, 0)
        import json
        data = json.loads(r.stdout.decode("utf-8"))
        for key in ("scripts", "subcommands", "all_checks", "references", "test_cases"):
            self.assertIn(key, data)


class TestTCheckCommand(unittest.TestCase):
    def _make_project(self, tmp, with_glossary=False, body=None):
        tld = os.path.join(tmp, "game", "tl", "schinese")
        os.makedirs(tld, exist_ok=True)
        text = body if body is not None else 'translate schinese strings:\n    old "Start"\n    new "开始"\n'
        with open(os.path.join(tld, "strings.rpy"), "w", encoding="utf-8") as f:
            f.write(text)
        if with_glossary:
            import json
            with open(os.path.join(tmp, "glossary.json"), "w", encoding="utf-8") as f:
                json.dump({"Start": "开始"}, f, ensure_ascii=False)
        return tld

    def test_tcheck_help_and_missing_args(self):
        self.assertEqual(_run(["tcheck", "--help"]).returncode, 0)
        self.assertEqual(_run(["tcheck"]).returncode, 2)

    def test_tcheck_accepts_root_and_tl_dir_and_skips_missing_glossary(self):
        with tempfile.TemporaryDirectory() as tmp:
            tld = self._make_project(tmp, with_glossary=False)
            r1 = _run(["tcheck", tmp])
            out1 = (r1.stdout + r1.stderr).decode("utf-8", "replace")
            self.assertEqual(r1.returncode, 0, out1)
            self.assertIn("跳过", out1)
            self.assertIn("三检汇总", out1)
            r2 = _run(["tcheck", tld])  # 不传 -l 也应自动识别目录名 schinese
            self.assertEqual(r2.returncode, 0, (r2.stdout + r2.stderr).decode("utf-8", "replace"))

    def test_tcheck_runs_termlock_and_returns_1_on_real_issue(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._make_project(tmp, with_glossary=True)
            r_ok = _run(["tcheck", tmp, "-l", "schinese"])
            self.assertEqual(r_ok.returncode, 0, (r_ok.stdout + r_ok.stderr).decode("utf-8", "replace"))

        with tempfile.TemporaryDirectory() as tmp2:
            bad_body = 'translate schinese strings:\n    old "{b}Start{/b}"\n    new "开始"\n'
            self._make_project(tmp2, with_glossary=True, body=bad_body)
            r_bad = _run(["tcheck", tmp2])
            self.assertEqual(r_bad.returncode, 1, (r_bad.stdout + r_bad.stderr).decode("utf-8", "replace"))


if __name__ == "__main__":
    unittest.main(verbosity=2)