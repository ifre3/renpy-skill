#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SDK 适配层的回归：随 Ren'Py 8.6 变化的三处行为。

1. **安卓变体阈值**：8.5 及更早是 `diag >= 6`，8.6 起是 `diag >= 6.95`。
   patch_android_tablet 必须两代都能打/能还原，结构变了要报错而不是假装成功。
2. **mac 解释器目录**：8.x SDK 发布的是 `lib/py3-mac-universal`，旧候选只是兼容。
3. **compile 护栏**：`compile` 会把无同名 .rpy 的 .rpyc 改名 `.rpyc.bak`
   （8.6 起 `--compile` 全局参数也会）——rpyc-only 项目默认拒绝，避免一键毁游戏。
"""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_SETUP = os.path.join(_TOOLS, "setup")
_SDK_DIR = os.path.join(_TOOLS, "sdk")
_CLI = os.path.join(_SDK_DIR, "cli.py")
for p in (_SETUP, _SDK_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


patch_mod = load("patch_android_tablet", os.path.join(_SETUP, "patch_android_tablet.py"))
sdk_common = load("sdk_common", os.path.join(_SDK_DIR, "sdk_common.py"))


def main_py_block(threshold):
    return (
        "    def android_variants():\n"
        "        info = renpy.display.get_info()\n"
        f"        if diag >= {threshold}:\n"
        '            renpy.config.variants.insert(0, "tablet")  # type: ignore\n'
        '            renpy.config.variants.insert(0, "medium")  # type: ignore\n'
        "        else:\n"
        '            renpy.config.variants.insert(0, "phone")  # type: ignore\n'
        '            renpy.config.variants.insert(0, "small")  # type: ignore\n'
        "\n"
        "    return android_variants()\n"
    )


class TestAndroidTabletPatch(unittest.TestCase):
    def test_patches_both_engine_generations(self):
        """6（≤8.5）与 6.95（8.6+）两代结构都要能打，并记住原阈值。"""
        for threshold in ("6", "6.95"):
            with self.subTest(threshold=threshold):
                src = main_py_block(threshold)
                patched, got = patch_mod.patch_text(src)
                self.assertEqual(got, threshold)
                self.assertIn(patch_mod.PATCH_MARKER, patched)
                self.assertNotIn('if diag >=', patched)
                self.assertNotIn('"phone"', patched)
                self.assertIn(f"# Original threshold: {threshold} inches", patched)

    def test_patch_then_restore_roundtrip(self):
        for threshold in ("6", "6.95"):
            with self.subTest(threshold=threshold):
                src = main_py_block(threshold)
                patched, _ = patch_mod.patch_text(src)
                self.assertEqual(patch_mod.restore_text(patched), src)

    def test_apply_twice_refuses(self):
        patched, _ = patch_mod.patch_text(main_py_block("6.95"))
        with self.assertRaises(patch_mod.PatchError):
            patch_mod.patch_text(patched)

    def test_unknown_structure_raises_instead_of_silent_success(self):
        with self.assertRaises(patch_mod.PatchError):
            patch_mod.patch_text("    if diag >= 6:\n        pass\n")

    def test_crlf_preserved(self):
        src = main_py_block("6.95").replace("\n", "\r\n")
        patched, _ = patch_mod.patch_text(src)
        self.assertEqual(patched.count("\n"), patched.count("\r\n"))
        self.assertEqual(patch_mod.restore_text(patched), src)

    def test_status_reads_threshold_without_patch(self):
        self.assertEqual(
            patch_mod.extract_threshold(main_py_block("6.95")), "6.95")
        patched, _ = patch_mod.patch_text(main_py_block("6"))
        self.assertEqual(patch_mod.extract_threshold(patched), "6")


class TestPlatformPython(unittest.TestCase):
    def test_mac_universal_is_a_candidate(self):
        """8.x SDK 只有 py3-mac-universal；找不到就等于 darwin 上所有 SDK 功能不可用。"""
        with tempfile.TemporaryDirectory() as sdk:
            interp = os.path.join(sdk, "lib", "py3-mac-universal", "python")
            os.makedirs(os.path.dirname(interp))
            open(interp, "w").close()
            with mock.patch.object(sys, "platform", "darwin"):
                self.assertEqual(sdk_common.find_platform_python(sdk), interp)


def make_fake_sdk(root):
    os.makedirs(root, exist_ok=True)
    open(os.path.join(root, "renpy.py"), "w").close()
    for rel in ("py3-windows-x86_64/python.exe", "py3-mac-universal/python",
                "py3-linux-x86_64/python"):
        path = os.path.join(root, "lib", rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w").close()
    return root


class TestCompileGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cli = load("sdk_cli", _CLI)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sdk = make_fake_sdk(os.path.join(self.tmp.name, "sdk"))
        self.project = os.path.join(self.tmp.name, "gameproj")
        os.makedirs(os.path.join(self.project, "game"))

    def tearDown(self):
        self.tmp.cleanup()

    def _touch(self, rel, content=""):
        path = os.path.join(self.project, "game", rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)

    def test_rpyc_only_project_is_refused(self):
        """发行版/受保护游戏：默认拒绝，且不去调 SDK。"""
        self._touch("script.rpyc", "not a real rpyc")
        cli = self.cli.RenPyCLI(sdk_path=self.sdk)
        with mock.patch.object(cli, "_run", side_effect=AssertionError("不应执行")):
            with self.assertRaises(RuntimeError) as ctx:
                cli.compile(self.project)
        self.assertIn("keep_orphan_rpyc", str(ctx.exception))

    def test_tl_only_rpy_does_not_count_as_source(self):
        """只加汉化 tl 的 rpyc 游戏同样危险：tl/ 下的 .rpy 不是游戏源码。"""
        self._touch("script.rpyc", "not a real rpyc")
        self._touch("tl/schinese/script.rpy", "translate schinese start_1:\n    pass\n")
        self.assertTrue(self.cli.is_rpyc_only(self.project))

    def test_source_project_still_compiles(self):
        self._touch("script.rpy", 'label start:\n    "hi"\n    return\n')
        cli = self.cli.RenPyCLI(sdk_path=self.sdk)
        fake = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with mock.patch.object(cli, "_run", return_value=fake) as run:
            cli.compile(self.project)
        self.assertEqual(run.call_args.args[0][-1], "compile")

    def test_keep_orphan_rpyc_allows_rpyc_only(self):
        self._touch("script.rpyc", "not a real rpyc")
        cli = self.cli.RenPyCLI(sdk_path=self.sdk)
        fake = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with mock.patch.object(cli, "_run", return_value=fake) as run:
            cli.compile(self.project, keep_orphan_rpyc=True)
        self.assertIn("--keep-orphan-rpyc", run.call_args.args[0])


class TestTranslateCount(unittest.TestCase):
    """translate --count：只统计缺失译文（不写文件）的 SDK 原生参数。"""

    @classmethod
    def setUpClass(cls):
        cls.cli = load("sdk_cli", _CLI)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sdk = make_fake_sdk(os.path.join(self.tmp.name, "sdk"))

    def tearDown(self):
        self.tmp.cleanup()

    def test_count_flag_forwarded(self):
        cli = self.cli.RenPyCLI(sdk_path=self.sdk)
        fake = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with mock.patch.object(cli, "_run", return_value=fake) as run:
            cli.translate("proj", "schinese", count=True)
        args = run.call_args.args[0]
        self.assertIn("--count", args)
        self.assertNotIn("--empty", args)
        self.assertEqual(args[:3], ["proj", "translate", "schinese"])

    def test_default_translate_has_no_count(self):
        cli = self.cli.RenPyCLI(sdk_path=self.sdk)
        fake = subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        with mock.patch.object(cli, "_run", return_value=fake) as run:
            cli.translate("proj", "schinese")
        self.assertNotIn("--count", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)