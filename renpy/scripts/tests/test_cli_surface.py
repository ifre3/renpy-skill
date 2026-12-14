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

    def test_docs_stats_and_help(self):
        """docs 是维护入口：--help 成功、统计能出、--json 是纯 JSON。"""
        self.assertEqual(_run(["docs", "--help"]).returncode, 0)
        r = _run(["docs", "--json"])
        self.assertEqual(r.returncode, 0)
        import json
        data = json.loads(r.stdout.decode("utf-8"))
        for key in ("scripts", "subcommands", "all_checks", "references", "test_cases"):
            self.assertIn(key, data)


if __name__ == "__main__":
    unittest.main(verbosity=2)