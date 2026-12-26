#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_term_lock.py 契约回归。

只测确定性判据：LEAK（该汉化留英文）/ DRIFT（人名被译中文）/ 密文行跳过 /
strings 段覆盖 / 子目录下钻 / 无锁文件报错 / 干净项目通过。不启动游戏。
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_CHECKS = os.path.join(_TOOLS, "checks")
if _CHECKS not in sys.path:
    sys.path.insert(0, _CHECKS)

import check_term_lock as ct  # noqa: E402

LOCK = {
    "translate": {"Bright": "觉醒者", "Cerberus": "刻耳柏洛斯"},
    "keep": {"Kitsune": ["九尾"], "Autumn": ["秋"]},
}


def _project(rpy_body, lock=LOCK, name="tl.rpy"):
    d = Path(tempfile.mkdtemp())
    tl = d / "game" / "tl" / "schinese"
    tl.mkdir(parents=True)
    (tl / name).write_text(rpy_body, encoding="utf-8")
    if lock is not None:
        cache = d / ".cache"
        cache.mkdir()
        (cache / "term_lock.json").write_text(
            json.dumps(lock, ensure_ascii=False), encoding="utf-8")
    return str(d)


def _run(project, *extra):
    return ct.main([project, *extra])


class TermLockTest(unittest.TestCase):
    def test_clean_passes(self):
        body = '''translate schinese a1:

    # k "You are a Bright."
    k "你是一名觉醒者。"
'''
        self.assertEqual(_run(_project(body)), 0)

    def test_leak_detected(self):
        body = '''translate schinese a1:

    # k "You are a Bright."
    k "你是一名 Bright。"
'''
        self.assertEqual(_run(_project(body)), 1)

    def test_leak_gloss_parenthetical_after_dst_exempt(self):
        """紧跟定稿译名的括注原文「觉醒者（Bright）」不算英文残留。"""
        body = '''translate schinese a1:

    # k "Bright is here."
    k "觉醒者（Bright）来了。"
'''
        self.assertEqual(_run(_project(body)), 0)

    def test_leak_unparenthesized_still_detected_even_with_dst(self):
        """句子里虽有定稿译名，但未加括注的裸英文残留仍报 LEAK。"""
        body = '''translate schinese a1:

    # k "Bright and Bright."
    k "觉醒者跟 Bright 说。"
'''
        self.assertEqual(_run(_project(body)), 1)

    def test_subdir_scanned(self):
        body = '''translate schinese a1:

    # k "You are a Bright."
    k "你是一名 Bright。"
'''
        d = Path(tempfile.mkdtemp())
        tl = d / "game" / "tl" / "schinese" / "Girls Scripts"
        tl.mkdir(parents=True)
        (tl / "sub.rpy").write_text(body, encoding="utf-8")
        cache = d / ".cache"
        cache.mkdir()
        (cache / "term_lock.json").write_text(
            json.dumps(LOCK, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(ct.main([str(d)]), 1)

    def test_drift_detected(self):
        body = '''translate schinese a1:

    # k "Kitsune is watching."
    k "九尾在看着。"
'''
        self.assertEqual(_run(_project(body)), 1)

    def test_name_prefix_truncation(self):
        body = '''translate schinese a1:

    # mc "Aut... Autumn?"
    mc "秋……Autumn？"
'''
        self.assertEqual(_run(_project(body)), 1)

    def test_cypher_line_skipped(self):
        body = '''translate schinese a1:

    # mi "Gjbfwj ymj ktc Bright"
    mi "Gjbfwj ymj ktc Bright"
'''
        self.assertEqual(_run(_project(body)), 0)

    def test_strings_section_covered(self):
        body = '''translate schinese strings:

    old "Say you are with Cerberus"
    new "说你和 Cerberus 在一起"
'''
        self.assertEqual(_run(_project(body)), 1)

    def test_missing_lock_returns_2(self):
        body = 'translate schinese a1:\n\n    # k "Hi."\n    k "嗨。"\n'
        self.assertEqual(_run(_project(body, lock=None)), 2)

    def test_glossary_json_fallback_when_no_term_lock(self):
        body = '''translate schinese a1:

    # k "You are a Bright."
    k "你是一名 Bright。"
'''
        d = Path(_project(body, lock=None))
        (d / "glossary.json").write_text(
            json.dumps({"Bright": "觉醒者", "Kitsune": "保留原文"}, ensure_ascii=False),
            encoding="utf-8")
        self.assertEqual(_run(str(d)), 1)
        # 全部按 glossary 译名翻译后通过（保留原文项不报 LEAK）
        (d / "game" / "tl" / "schinese" / "tl.rpy").write_text(
            body.replace("你是一名 Bright。", "你是一名觉醒者。"), encoding="utf-8")
        self.assertEqual(_run(str(d)), 0)

    def test_mixed_strict(self):
        body = '''translate schinese a1:

    # k "You are a Bright."
    k "你是一名 Bright。"

    # k "Bright again."
    k "又是觉醒者。"
'''
        self.assertEqual(_run(_project(body)), 1)

    def test_no_tl_dir_returns_2(self):
        d = Path(tempfile.mkdtemp())
        (d / "game").mkdir()
        self.assertEqual(_run(str(d)), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
