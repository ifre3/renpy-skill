"""仓库自洽性契约：文档说的必须等于代码里有的。

这里不测业务逻辑，只测「文档 ↔ 现实」的一致性。历史上这类缺陷只有两种形态，
对应的守法和 2026-12-12 的简化口径如下：

1. **链接 / 索引 / 命名漂移**（保留测试）：references 没被 SKILL.md 索引、
   文件名非 ASCII、链接指向不存在的文件、分组目录偷偷改名 —— 这些是结构错误，
   没有别的机制能发现。
2. **手抄清单 / 写死数字漂移**（改由生成 + 禁写解决）：
   - 脚本目录树、每文件用例数、子命令数过去要人工同步，漂过多次（217→280、
     911→912、test_term_lock 9→10）。现在 `scripts/INDEX.md` 由
     `shared/doc_index.py` 从磁盘 + 注册表生成，本文件只比对「重新生成 == 磁盘」。
   - 文档里出现「N 用例 / N 个子命令 / N 项检查」一律禁止（见
     `test_conventions.py::TestNoHardcodedDocCounts`），需要数字就现算
     `python renpy-tools-cli.py docs`。

全部纯标准库。
"""

import importlib.util
import os
import re
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))          # scripts/tests
_TOOLS = os.path.dirname(_HERE)                            # scripts
_SKILL_ROOT = os.path.dirname(_TOOLS)                      # renpy
_REPO_ROOT = os.path.dirname(_SKILL_ROOT)                  # 仓库根

_SKILL_MD = os.path.join(_SKILL_ROOT, "SKILL.md")

# 9 个分组目录：代码里靠 import 路径硬编码，macOS 的 NFD 归一化会打穿中文名，
# 所以必须是 ASCII（根 README 维护约定 #1）。
EXPECTED_GROUP_DIRS = {
    "sdk", "checks", "translate", "polish",
    "names", "linear", "setup", "shared", "tests",
}

# 留档/过程区：不是仓库结构，结构测试不扫它们。
_NOT_SCANNED_DIRS = {"cache", "tmp", "docs", ".zcode", ".cache",
                     "__pycache__", ".workbuddy", ".git"}
_NOT_SCANNED_FILES = {"CHANGELOG.md"}


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _md_links(text):
    """抽出 markdown 链接目标里的 .md（跳过纯锚点）。"""
    return {
        m.group(1)
        for m in re.finditer(r"\]\(([^)#]+\.md)\)", text)
    }


def _iter_scanned_md():
    for root, dirs, files in os.walk(_REPO_ROOT):
        dirs[:] = sorted(d for d in dirs if d not in _NOT_SCANNED_DIRS)
        for name in sorted(files):
            if name.endswith(".md") and name not in _NOT_SCANNED_FILES:
                yield os.path.join(root, name)


def _rel(path):
    return os.path.relpath(path, _REPO_ROOT).replace(os.sep, "/")


def _load_doc_index():
    spec = importlib.util.spec_from_file_location(
        "_doc_index_consistency", os.path.join(_TOOLS, "shared", "doc_index.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestScriptIndexIsGenerated(unittest.TestCase):
    """scripts/INDEX.md 必须等于「现在重新生成」的结果。

    这是手抄目录树的替代：新增/删除/改名脚本、或脚本 docstring 第一行变了，
    只要没跑 `docs --write`，这里就会红。红的时候不是叫人去「改文档」，而是
    去跑那一条命令——文档本身没有第二种写法。
    """

    @classmethod
    def setUpClass(cls):
        cls.doc_index = _load_doc_index()

    def test_index_matches_regeneration(self):
        path = os.path.join(_TOOLS, "INDEX.md")
        self.assertTrue(os.path.isfile(path),
                        "scripts/INDEX.md 不存在——跑 `renpy-tools-cli.py docs --write`")
        with open(path, encoding="utf-8") as fh:
            on_disk = fh.read()
        self.assertEqual(
            on_disk, self.doc_index.render(),
            "scripts/INDEX.md 与磁盘不一致（新增/改名脚本或改了 docstring 后没重生成）。"
            "跑：python renpy-tools-cli.py docs --write",
        )

    def test_every_script_is_listed(self):
        """反向兜底：生成器漏掉某类文件时，上面「生成==磁盘」会假绿。"""
        text = _read(os.path.join(_TOOLS, "INDEX.md"))
        on_disk = set(self.doc_index._iter_py())
        missing = sorted(rel for rel in on_disk
                         if os.path.basename(rel) not in text)
        self.assertEqual(missing, [], f"这些脚本没进 INDEX.md：{missing}")


class TestReferentialIntegrity(unittest.TestCase):
    """链接、目录、脚本清单三者互指不缺。"""

    def test_markdown_links_resolve(self):
        """所有 .md 链接必须能落到真实文件。

        全库扫描（除留档区）：不只查入口文档——references 与分组 README
        内部的交叉链接曾经不在扫描面里，属盲区。
        """
        checked = 0
        for path in _iter_scanned_md():
            base = os.path.dirname(path)
            for link in _md_links(_read(path)):
                target = os.path.normpath(os.path.join(base, link))
                self.assertTrue(
                    os.path.isfile(target),
                    f"{_rel(path)} 里的死链 [{link}]({link}) -> {target}",
                )
                checked += 1
        self.assertGreater(checked, 0, "一条 .md 链接都没解析到，正则该更新了")

    def test_every_reference_is_indexed(self):
        """references/ 下每个文件都必须能从分类索引到达（无孤儿）。

        分层索引契约：SKILL.md 是薄入口，链接 references/README.md；
        参考文档可以直接挂在 SKILL.md 路由表里，也可以只挂在分类索引
        README.md 里——两者任一为即可，不再强制全部直链进 SKILL.md。
        """
        ref_dir = os.path.join(_SKILL_ROOT, "references")
        on_disk = {
            f for f in os.listdir(ref_dir)
            if f.endswith(".md") and f != "README.md"
        }
        self.assertTrue(on_disk, "references/ 是空的？")

        skill_text = _read(_SKILL_MD)
        self.assertIn(
            "references/README.md",
            skill_text.replace(os.sep, "/"),
            "SKILL.md 必须链接分类总索引 references/README.md",
        )
        skill_links = {
            os.path.basename(l) for l in _md_links(skill_text)
            if l.startswith("references/")
        }
        readme_links = {
            os.path.basename(l)
            for l in _md_links(_read(os.path.join(ref_dir, "README.md")))
            if os.path.basename(l) != "README.md"
        }
        reachable = (skill_links | readme_links) - {"README.md"}
        self.assertEqual(
            on_disk - reachable, set(),
            f"这些 references 没被 SKILL.md 或 references/README.md 索引："
            f"{sorted(on_disk - reachable)}",
        )

    def test_reference_names_are_ascii_and_regular(self):
        """references/ 文件名合规：ASCII、小写、仅 [a-z0-9_]（README.md 豁免）。

        命名规则唯一出处：references/README.md。
        """
        ref_dir = os.path.join(_SKILL_ROOT, "references")
        bad = [
            f for f in os.listdir(ref_dir)
            if f != "README.md"
            and not re.fullmatch(r"[a-z0-9_]+\.md", f)
        ]
        self.assertEqual(
            bad, [],
            f"references 文件名不合命名契约（见 references/README.md）：{bad}",
        )

    def test_group_dirs_are_ascii_and_complete(self):
        """分组目录：全 ASCII，且不多不少就是这 9 个。

        __pycache__ 是跑过 CLI/测试后的字节码缓存，不算分组目录，
        否则「跑完脚本再跑测试」必误报。
        """
        found = {
            d for d in os.listdir(_TOOLS)
            if d != "__pycache__"
            and os.path.isdir(os.path.join(_TOOLS, d))
        }
        self.assertEqual(
            found, EXPECTED_GROUP_DIRS,
            f"分组目录与约定不符。多出：{sorted(found - EXPECTED_GROUP_DIRS)}；"
            f"缺少：{sorted(EXPECTED_GROUP_DIRS - found)}",
        )
        non_ascii = sorted(d for d in found if not d.isascii())
        self.assertEqual(
            non_ascii, [],
            f"分组目录名必须 ASCII（macOS NFD 会打穿 import）：{non_ascii}",
        )


class TestLicenseIsPresent(unittest.TestCase):
    """scripts/README.md 末尾声称 MIT，仓库就得真有 LICENSE。"""

    def test_license_file_exists(self):
        for name in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
            if os.path.isfile(os.path.join(_REPO_ROOT, name)):
                break
        else:
            self.fail("仓库根没有 LICENSE 文件，但 scripts/README.md 声称 MIT License")

    def test_license_is_mit(self):
        text = _read(os.path.join(_REPO_ROOT, "LICENSE"))
        self.assertIn("MIT License", text)
        self.assertIn("WITHOUT WARRANTY OF ANY KIND", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)