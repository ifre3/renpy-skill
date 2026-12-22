#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""入口与仓库卫生契约（2026-11-23 补，落地 README 维护约定 #4 / #6 / #9）。

把原本只写在文档里、靠自觉维护的约定变成测试：

1. **SKILL.md 主表行数上限**——入口是常驻上下文，必须保持「路由」性质。字节数
   会随功能增长必然突破任何固定阈值（历史：15KB 预算逼得每加一行都砍正文），
   故改守行数：它跟「意图类别数」走，增长远慢于功能点。
2. **SKILL.md description 长度上限**——description 同样常驻，挡住「穷举症状关键词」
   式膨胀（收录判据：覆盖意图类别即可）。
3. **SKILL.md 不放代码块**——代码片段与论据下沉 references（唯一出处纪律）。
   历史上 gui.rpy 片段同时躺在 SKILL.md 与 typography.md 两处。
4. **根目录卫生**——分发白名单（package.py INCLUDE_DIRS）之外的根目录必须
   进 .gitignore（本机留档/过程区声明）；根「文件」同理，要么 tracked 白名单
   要么 .gitignore 文件模式。只强制「声明或移走」，不删任何文件。
5. **文档不得写死计数**（2026-12-12 改）——「N 用例 / N 个子命令 / N 项检查 /
   N 个分场景参考」一律禁止。这些数字每批都在变，抄进文档就多一个漂移点；
   历史上真漂过多次（217→280、911→912、test_term_lock 9→10）。要看数字：
   `python renpy-tools-cli.py docs`（现算，不抄）；脚本清单同理改为生成
   （`scripts/INDEX.md`）。

运行::

    cd renpy/scripts/tests
    python -m unittest test_conventions -v
"""

import fnmatch
import importlib.util
import os
import re
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))          # scripts/tests
_TOOLS = os.path.dirname(_HERE)                            # scripts
_SKILL_ROOT = os.path.dirname(_TOOLS)                      # renpy
_REPO_ROOT = os.path.dirname(_SKILL_ROOT)                  # 仓库根

_SKILL_MD = os.path.join(_SKILL_ROOT, "SKILL.md")

# 入口结构约束（替代已废弃的字节预算 15_000）。字节数会随功能增长必然突破
# 任何固定阈值，还逼人周期性砍正文；结构约束守住「入口=路由」的本质，
# 与内容体积解耦。要涨上限先问：新增的是不是又一条意图路由？
MAX_MAIN_TABLE_ROWS = 26   # 「你说 → 它做」主表数据行；当前 26（已到上限，要加行先改此处并记理由）
MAX_DESCRIPTION_CHARS = 220  # frontmatter description；当前 148，余约 33%


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _load_package():
    """加载仓库根的 package.py，复用它的分发白名单（单点维护）。"""
    spec = importlib.util.spec_from_file_location(
        "_package_conventions", os.path.join(_REPO_ROOT, "package.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestSkillEntryBudget(unittest.TestCase):
    """守「入口 = 路由」的结构，不守字节数——体积会随功能增长，结构不会。"""

    def test_main_table_row_limit(self):
        """主表每一条 = 一条意图路由；行数失控说明入口在退化成知识库。"""
        lines = _read(_SKILL_MD).splitlines()
        try:
            start = next(
                i for i, l in enumerate(lines)
                if l.strip() == "## 你说 → 它做"
            )
        except StopIteration:
            self.fail("SKILL.md 找不到「## 你说 → 它做」主表")
        rows = []
        for line in lines[start + 1:]:
            if line.startswith("## "):
                break
            if line.lstrip().startswith("|"):
                rows.append(line)
        # 扣掉表头行 + 分隔行 = 数据行
        data_rows = max(0, len(rows) - 2)
        self.assertLessEqual(
            data_rows, MAX_MAIN_TABLE_ROWS,
            f"SKILL.md 主表 {data_rows} 行，超上限 {MAX_MAIN_TABLE_ROWS}。"
            f"主表每行 = 一条意图路由；新意图优先合并进既有行，论据下沉 "
            f"references（维护约定 #9）。确需扩表，改 MAX_MAIN_TABLE_ROWS "
            f"并在 docs/ 维护记录或根 README 约定里记理由。",
        )

    def test_description_length_limit(self):
        """description 覆盖意图类别即可，不穷举症状关键词。"""
        m = re.search(r'^description:\s*"(.*)"\s*$', _read(_SKILL_MD), re.M)
        self.assertIsNotNone(m, "SKILL.md 找不到 description 字段")
        n = len(m.group(1))
        self.assertLessEqual(
            n, MAX_DESCRIPTION_CHARS,
            f"SKILL.md description {n} 字符，超上限 {MAX_DESCRIPTION_CHARS}。"
            f"description 只需覆盖意图类别，症状关键词交给主表行；"
            f"确需扩写，改 MAX_DESCRIPTION_CHARS 并在 docs/ 维护记录里记理由。",
        )

    def test_skill_md_has_no_code_fences(self):
        fences = [
            i for i, line in enumerate(_read(_SKILL_MD).splitlines(), 1)
            if line.lstrip().startswith("```")
        ]
        self.assertEqual(
            fences, [],
            f"SKILL.md 出现代码块（行 {fences}）——可复制片段唯一出处在 "
            f"references（如 typography.md 七），入口只留链接（维护约定 #4/#9）。",
        )


class TestRootHygiene(unittest.TestCase):
    def test_root_dirs_whitelisted_or_gitignored(self):
        """白名单外的根目录必须被 .gitignore 声明为本机区。

        分发端早由 package.py 白名单保证干净；缺的是工作端同一条纪律——
        会话残留、工具缓存、过程产物不能以「未声明」状态躺在仓库根。
        """
        pkg = _load_package()
        allowed = set(pkg.INCLUDE_DIRS) | {".git"}
        patterns = []
        for line in _read(os.path.join(_REPO_ROOT, ".gitignore")).splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.endswith("/"):
                patterns.append(line.rstrip("/"))
        offenders = []
        for name in sorted(os.listdir(_REPO_ROOT)):
            if not os.path.isdir(os.path.join(_REPO_ROOT, name)):
                continue
            if name in allowed:
                continue
            if any(fnmatch.fnmatch(name, p) for p in patterns):
                continue
            offenders.append(name)
        self.assertEqual(
            offenders, [],
            f"根目录在白名单外且未进 .gitignore：{offenders}。"
            f"要么移进 tmp/ / cache/，要么加进 .gitignore 声明为本机留档/过程区"
            f"（维护约定 #6）。本测试不删文件，只强制声明。",
        )

    # 目录版只查 isdir 的盲区（2026-12-08 盘点）：两份评估报告 + 一份维护指导
    # 以「未声明」状态在根目录躺了数周——分发端白名单保证不了工作端的声明纪律。
    ROOT_FILE_WHITELIST = {
        "README.md", "LICENSE", ".gitignore", "package.py",
        ".gitattributes",   # git 换行声明，tracked
    }

    def test_root_files_whitelisted_or_gitignored(self):
        """根目录「文件」也必须声明：tracked 白名单或 .gitignore 文件模式。

        与目录版同一条纪律的另一半：报告/导出物/一次性文档不能以「未声明」
        状态躺在仓库根——进 .gitignore、进白名单，或移进 tmp/ / docs/ / cache/。
        """
        patterns = []
        for line in _read(os.path.join(_REPO_ROOT, ".gitignore")).splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if not line.endswith("/"):    # 文件模式；目录模式归上一个用例管
                patterns.append(line)
        offenders = []
        for name in sorted(os.listdir(_REPO_ROOT)):
            if not os.path.isfile(os.path.join(_REPO_ROOT, name)):
                continue
            if name in self.ROOT_FILE_WHITELIST:
                continue
            if any(fnmatch.fnmatch(name, p) for p in patterns):
                continue
            offenders.append(name)
        self.assertEqual(
            offenders, [],
            f"根目录文件既不在 tracked 白名单也不在 .gitignore：{offenders}。"
            f"要么进 .gitignore 声明，要么移进 tmp/ / docs/（本机留档文档），"
            f"要么加进 ROOT_FILE_WHITELIST（仅限 tracked 的仓库基础设施）"
            f"（维护约定 #6）。",
        )


#: 写死计数的形态。数字本身不是错，错在「抄进文档」——它一定会漂。
_COUNT_PATTERNS = (
    (r"\d+\s*用例", "用例数"),
    (r"\d+\s*(?:个\s*)?子命令", "子命令数"),
    (r"\d+\s*项(?:只读)?检查", "检查项数"),
    (r"\d+\s*个分场景参考", "references 数"),
)

_SKIP_DIRS = {"cache", "tmp", "docs", ".zcode", ".cache", "__pycache__",
             ".workbuddy", ".git"}
_SKIP_FILES = {"CHANGELOG.md"}


def find_hardcoded_counts(text):
    """返回 [(行号, 规则名, 命中文本)]。纯函数，便于用合成文本做反证。"""
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for pat, label in _COUNT_PATTERNS:
            for m in re.finditer(pat, line):
                hits.append((lineno, label, m.group(0)))
    return hits


class TestNoHardcodedDocCounts(unittest.TestCase):
    """文档里不许出现写死的计数：要么现算，要么不写。

    2026-12-12 之前，这些数字由 `test_repo_consistency` + `test_count.py`
    逐处比对（"文档写的 == 代码数的"）——那套机制能防漂，但代价是每改一次
    测试就要在两三份文档里找数字。而 AI 根本不需要那些数字：要知道几个就用
    `python renpy-tools-cli.py docs`（现算，不抄）。所以改成「禁写」：
    只留一条规则，没有同步工作。
    """

    def _iter_md(self):
        for root, dirs, files in os.walk(_REPO_ROOT):
            dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
            for name in sorted(files):
                if name.endswith(".md") and name not in _SKIP_FILES:
                    yield os.path.join(root, name)

    def test_no_counts_in_docs(self):
        offenders = []
        for path in self._iter_md():
            rel = os.path.relpath(path, _REPO_ROOT).replace(os.sep, "/")
            for lineno, label, hit in find_hardcoded_counts(_read(path)):
                offenders.append(f"{rel}:{lineno} [{label}] {hit!r}")
        self.assertEqual(
            offenders, [],
            "文档里写了会漂的计数（改成现算 `python renpy-tools-cli.py docs`）：\n  "
            + "\n  ".join(offenders),
        )

    def test_scanner_flags_synthetic_counts(self):
        """反证：扫描器必须真会报；否则上面「空 == 空」会假绿。"""
        text = "\n".join((
            "当前 937 用例",
            "统一 CLI（40 个子命令）",
            "一键体检（20 项只读检查）",
            "（21 个分场景参考）",
            "正常句子：按 3 步走，16 行代码",
        ))
        labels = {label for _, label, _ in find_hardcoded_counts(text)}
        self.assertEqual(len(labels), 4, f"应命中 4 类，实为 {labels}")


if __name__ == "__main__":
    unittest.main(verbosity=2)