#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tl_check 崩溃级规则的回归测试（2026-10-11 补）。

这些用例全部来自 Dissonance_0.14 汉化项目的真实损伤，且都经 Ren'Py 8.5.3
lint 确认：

1. **裸 % 未转义** —— 原文写 `99%%`，译文漏成 `99%确定`。引擎把 `%确`
   当转换说明符，抛 `Unknown string format code '%确'`，游戏当场崩。
   这条规则在补上之前完全漏检（旧注释写着「裸 % 是字面量不查」），
   是这次真机 lint 才暴露的覆盖缺口。

2. **BOM / 行尾不被 --fix 改写** —— tl_check 用 utf-8-sig 读却用 utf-8
   写，26 个文件里 22 个的 BOM 被静默剥掉；splitlines + join 又把全部
   CRLF 改成 LF。Ren'Py 能读，但属于用户没要求的改动，且不计入修复报告。

3. **伪插值 [非ASCII]** —— 译文里凭空出现的 `[嗯]` `[你]` 之类。见
   TestPseudoInterpolation：来自 Dissonance_0.14 汉化的 5 处真实闪退。

4. **术语一致性 / 语言分块判定**（2026-10-18 新增，默认关闭的可选维度）——
   规则取自 AiNiee 的 TranslationChecker，落到 tl_check 的 --glossary 与
   --lang-ratio 两个开关上，不在 `all` 里跑，也不要默认改变既有输出。

运行（仅标准库）::

    cd renpy/scripts/tests
    python -m unittest test_tl_check_crash -v
"""

import argparse
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

_HERE = os.path.dirname(os.path.abspath(__file__))
_SDK = os.path.join(os.path.dirname(_HERE), "sdk")
_CHECK = os.path.join(os.path.dirname(_HERE), "checks")
_SHARED = os.path.join(os.path.dirname(_HERE), "shared")
for p in (_SDK, _CHECK, _SHARED):
    if p not in sys.path:
        sys.path.insert(0, p)

import tl_check as T  # noqa: E402


def _run(old, new):
    """跑 compare 并返回 (是否报崩溃, 报出的类别集合)。"""
    issues = []
    T.compare(old, new, "t", issues)
    kinds = {k for _, _lv, k, _ in issues}
    crashed = any(lv == "崩溃" for _, lv, _k, _ in issues)
    return crashed, kinds


class TestBarePercent(unittest.TestCase):
    """裸 % 未转义：真崩溃源，Ren'Py lint 报 Unknown string format code。"""

    # Dissonance 真实六例（原文 %% → 译文 %）
    REAL = [
        ("Or at least I'm 99%% certain I'm not.", "或者说，我九十九%确定自己不是。"),
        (
            "those odds will likely never be at 0%% completely",
            "可能性可能永远也不会降到0%，但",
        ),
        ("it's not like my accuracy is 100%% when", "准确率也不是100%的"),
        ("she's puttin' in 100%% in times like this", "她都付出了100%的努力"),
        ("I'm like 90%% sure she'd accept it", "我大概90%确定她会接受"),
        ("and that 99%% of what happened is Sensei's fault", "而且99%的锅都在于老师"),
    ]

    def test_real_cases_all_crash(self):
        for old, new in self.REAL:
            with self.subTest(new=new[:24]):
                crashed, kinds = _run(old, new)
                self.assertTrue(crashed, msg=f"未报崩溃: {new}")
                self.assertIn("裸%未转义", kinds)

    def test_escaped_properly_is_clean(self):
        """译文正确写成 %% → 不报。"""
        crashed, kinds = _run("I'm 99%% certain.", "我九十九%%确定。")
        self.assertFalse(crashed)
        self.assertNotIn("裸%未转义", kinds)

    def test_source_not_escaped_is_exempt(self):
        """原作自己没转义（上游 bug）→ 译文照抄不背锅。"""
        crashed, kinds = _run("90% sure", "我90%确定")
        self.assertNotIn("裸%未转义", kinds)

    def test_named_format_spec_untouched(self):
        """%(name)s 走另一条规则，不在这里重复报。"""
        crashed, kinds = _run("Hi %(name)s", "你好%(name)s")
        self.assertNotIn("裸%未转义", kinds)

    def test_no_percent_is_clean(self):
        crashed, kinds = _run("no percent here", "没有百分号")
        self.assertFalse(crashed)


class TestPseudoInterpolation(unittest.TestCase):
    """伪插值 [中文]：2026-10-13 Dissonance_0.14 traceback 的真实闪退。

    tl/schinese 里译者把句首语气词写成了 `[嗯]`、`[你]`。Ren'Py 不管新旧
    是否匹配，任何 [...] 都交给 substitutions 当 Python 表达式 eval，
    于是 `NameError: name '嗯' is not defined`。原文那几句其实是**纯文本**，
    所以既有的 []插值不匹配 规则（新旧差集）虽然会报"多"，但只到显示级，
    这里把它升到崩溃级。
    """

    REAL = [
        # (原文, 译文) —— 5 处真实损伤的代表 3 例
        (
            "I suppose that's an option I have, but since this is Suzu...",
            "[嗯]这确实是我能想到的一个办法，不过既然我们说的是苏苏……",
        ),
        ("What do you-{w} Oh. {w}Ohhhhh.....", "什么啊——噢。[哦]啊啊啊……"),
        (
            "{i}Yoshie's bond has deepened to [yoshie_bond]!{/i}",
            "{i}Yoshie和[你]的羁绊加深到了[yoshie_bond]！{/i}",
        ),
    ]

    def test_real_cases_all_crash(self):
        for old, new in self.REAL:
            with self.subTest(new=new[:24]):
                crashed, kinds = _run(old, new)
                self.assertTrue(crashed, msg=f"漏检: {new[:30]}")
                self.assertIn("伪插值[非ASCII]", kinds)

    def test_bracket_escape_is_clean(self):
        """[[编辑] 是合法转义（输出字面 [），不能误报。"""
        crashed, kinds = _run(
            'mii "{i}Take care.{/i} {size=-10}[[Edited]{/size}"',
            'mii "{i}小心点哦。{/i} {size=-10}[[编辑]{/size}"',
        )
        self.assertFalse(crashed, msg=f"误报合法转义: {kinds}")
        self.assertNotIn("伪插值[非ASCII]", kinds)

    def test_real_interpolation_is_clean(self):
        """真变量名/带旗标/下标里的中文字符串字面量，都不算伪插值。"""
        for name, old, new in [
            ("真变量", "bond [yoshie_bond] pts", "羁绊 [yoshie_bond] 点"),
            ("!t旗标", "val [hp!t] pts", "值 [hp!t] 点"),
            ("下标含中文串", 'name [d["suzu"]] ah', '名 [d["苏苏"]] 啊'),
            ("带空格的属性", "v [player.name] x", "值 [player.name] 哦"),
        ]:
            with self.subTest(name=name):
                _crashed, kinds = _run(old, new)
                self.assertNotIn(
                    "伪插值[非ASCII]", kinds, msg=f"误报合法插值 {name}: {kinds}"
                )


class TestFileRewriteKeepsEncoding(unittest.TestCase):
    """--fix 写回时必须保持 BOM 与行尾，不做静默改写。"""

    def _write(self, text, bom, crlf):
        d = tempfile.mkdtemp()
        game = Path(d) / "game" / "tl" / "schinese"
        game.mkdir(parents=True)
        body = text.replace("\n", "\r\n") if crlf else text
        p = game / "a_translated.rpy"
        raw = body.encode("utf-8")
        if bom:
            raw = b"\xef\xbb\xbf" + raw
        p.write_bytes(raw)
        return p

    def test_bom_and_crlf_preserved(self):
        for bom in (True, False):
            for crlf in (True, False):
                with self.subTest(bom=bom, crlf=crlf):
                    # 一行能被 --fix 改动的译文：花括号内带空格的标签
                    p = self._write(
                        "translate schinese x_1:\n\n"
                        '    # "{i}Hi{/i}"\n'
                        '    "{ i }你好{/i}"\n',
                        bom,
                        crlf,
                    )
                    issues, untr = [], []
                    T.check_file(p, issues, untr, do_fix=True, label="a.rpy")
                    raw = p.read_bytes()
                    self.assertEqual(
                        raw.startswith(b"\xef\xbb\xbf"), bom, msg="BOM 被改写"
                    )
                    self.assertEqual(b"\r\n" in raw, crlf, msg="行尾被改写")


def _write_min_xlsx(path, rows):
    """用标准库造一个最小 xlsx（sharedStrings + sheet1），验证零依赖读取。"""
    ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    shared, index = [], {}
    for row in rows:
        for cell in row:
            if cell not in index:
                index[cell] = len(shared)
                shared.append(cell)
    sst = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<sst xmlns="{ns}">'
        + "".join(f"<si><t>{c}</t></si>" for c in shared)
        + "</sst>"
    )
    body = []
    for r, row in enumerate(rows, 1):
        cells = "".join(
            f'<c r="{"ABCDEFGH"[i]}{r}" t="s"><v>{index[c]}</v></c>'
            for i, c in enumerate(row)
        )
        body.append(f'<row r="{r}">{cells}</row>')
    sheet = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<worksheet xmlns="{ns}"><sheetData>'
        + "".join(body)
        + "</sheetData></worksheet>"
    )
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/sharedStrings.xml", sst)
        z.writestr("xl/worksheets/sheet1.xml", sheet)


class TestGlossaryConsistency(unittest.TestCase):
    """--glossary 术语一致性：原文命中词条、译文却没出现定稿译名。"""

    def _terms(self, data, suffix=".jsonl"):
        d = tempfile.mkdtemp()
        p = Path(d) / ("g" + suffix)
        if suffix == ".jsonl":
            p.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in data),
                encoding="utf-8",
            )
        else:
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return T.load_glossary_terms(str(p))

    def _kinds(self, old, new, terms):
        issues = []
        T.compare(old, new, "t:1", issues, terms=terms)
        return issues

    def test_missing_term_is_reported(self):
        terms = self._terms([{"src": "Eileen", "dst": "艾琳"}])
        issues = self._kinds("Eileen smiled at me.", "她朝我笑了笑。", terms)
        self.assertIn("术语未落实", {k for _, _lv, k, _ in issues})
        self.assertTrue(any(lv == "术语" for _, lv, _, _ in issues))

    def test_present_term_is_clean(self):
        terms = self._terms([{"src": "Eileen", "dst": "艾琳"}])
        issues = self._kinds("Eileen smiled.", "艾琳朝我笑了笑。", terms)
        self.assertNotIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_whole_word_boundary(self):
        """术语 Ann 不能命中原文里的 Announce——整词边界是必需的。"""
        terms = self._terms([{"src": "Ann", "dst": "安"}])
        issues = self._kinds(
            "Announce the plan to everyone.", "向大家宣布计划。", terms
        )
        self.assertNotIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_case_insensitive(self):
        terms = self._terms([{"src": "Eileen", "dst": "艾琳"}])
        issues = self._kinds("EILEEN is here.", "她来了。", terms)
        self.assertIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_single_letter_ascii_term_dropped(self):
        self.assertEqual(self._terms([{"src": "I", "dst": "我"}]), [])

    def test_rows_without_dst_are_dropped(self):
        """资格待定（dst 空）的词条没有「定稿译名」可核对，直接丢。"""
        self.assertEqual(self._terms([{"src": "Eileen", "dst": ""}]), [])

    def test_flat_json_loader(self):
        terms = self._terms({"Eileen": "艾琳"}, suffix=".json")
        self.assertEqual([(s, d) for s, d, _ in terms], [("Eileen", "艾琳")])

    def test_xlsx_is_read_by_stdlib(self):
        """AiNiee 三栏 xlsx（原文|译文|备注）：零依赖读取，表头不当词条。"""
        d = tempfile.mkdtemp()
        p = Path(d) / "术语表.xlsx"
        _write_min_xlsx(
            p,
            [
                ["原文", "译文", "备注"],
                ["Eileen", "艾琳", ""],
                ["Suzu", "苏苏", "简称"],
            ],
        )
        terms = T.load_glossary_terms(str(p))
        self.assertEqual(
            [(s, dst) for s, dst, _ in terms], [("Eileen", "艾琳"), ("Suzu", "苏苏")]
        )

    def test_missing_glossary_file_is_fail_closed(self):
        """显式点名的输入读不到就报错退出，不能静默变绿。"""
        with self.assertRaises(SystemExit):
            T.load_glossary_terms(os.path.join(tempfile.mkdtemp(), "nope.json"))

    def test_cli_end_to_end(self):
        """走一遍 main：命中缺失术语 → 退出码 1（术语级计入退出码）。"""
        d = tempfile.mkdtemp()
        tl = Path(d) / "game" / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "a.rpy").write_text(
            'translate schinese a_1:\n\n    # "Eileen smiled."\n    "她笑了笑。"\n',
            encoding="utf-8",
        )
        g = Path(d) / "g.jsonl"
        g.write_text(
            json.dumps({"src": "Eileen", "dst": "艾琳"}, ensure_ascii=False),
            encoding="utf-8",
        )
        with self.assertRaises(SystemExit) as cm:
            _main([str(Path(d) / "game"), "--lang", "schinese", "--glossary", str(g)])
        self.assertEqual(cm.exception.code, 1)


class TestGlossaryKeepDirective(unittest.TestCase):
    """「保留原文」类词条：判据是译文须保留 src 原样（2026-11-08）。

    这一条是「术语表写保留原文、译文却出现中文译名」唯一能被抓到的路径。
    真实来源：AfterDark 0.26 术语表 45 条人名全部写「保留原文」，而译文里
    Autumn 有 42 行译成了「秋天」。
    """

    def _terms(self, data, **kw):
        return T.load_glossary_terms(
            self._write(json.dumps(data, ensure_ascii=False), ".json"), **kw
        )

    @staticmethod
    def _write(text, suffix):
        p = Path(tempfile.mkdtemp()) / ("g" + suffix)
        p.write_text(text, encoding="utf-8")
        return str(p)

    def _issues(self, old, new, terms):
        issues = []
        T.compare(old, new, "t:1", issues, terms=terms)
        return issues

    def test_keep_directive_flags_translated_name(self):
        terms = self._terms([{"src": "Autumn", "dst": "保留原文"}])
        issues = self._issues("Autumn, are you okay?", "秋天，你还好吗？", terms)
        self.assertIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_keep_directive_clean_when_name_preserved(self):
        terms = self._terms([{"src": "Autumn", "dst": "保留原文"}])
        issues = self._issues("Autumn, are you okay?", "Autumn，你还好吗？", terms)
        self.assertNotIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_keep_directive_is_case_insensitive(self):
        terms = self._terms([{"src": "Autumn", "dst": "keep original"}])
        issues = self._issues("Autumn is here.", "AUTUMN 来了。", terms)
        self.assertNotIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_truncated_form_is_caught(self):
        """`{cps}` 文字动画把名字切成半截：`...Autu-{w=0.1}`。"""
        terms = self._terms([{"src": "Autumn", "dst": "保留原文"}])
        issues = self._issues(
            '"{cps=*5}...Autu-{w=0.1}{nw}{/cps}"',
            '"{cps=*5}...秋天-{w=0.1}{nw}{/cps}"',
            terms,
        )
        self.assertIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_shorter_word_is_not_a_truncated_form(self):
        """实测教训：`skate park.` 不是 `Parker` 的截断形（曾误报 59 处）。"""
        terms = self._terms([{"src": "Parker", "dst": "保留原文"}])
        issues = self._issues("I enter the skate park.", "我走进滑板公园。", terms)
        self.assertNotIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_plain_term_ignores_bracket_interpolation_names(self):
        """变量插值 `[c_saki_master_name]` 里的 saki 不是正文英文人名，不误报。"""
        terms = self._terms([{"src": "Saki", "dst": "咲"}])
        issues = self._issues(
            '"[c_saki_master_name], of course."',
            '"[c_saki_master_name]，当然。"',
            terms,
        )
        self.assertNotIn("术语未落实", {k for _, _lv, k, _ in issues})
        issues_bad = self._issues("Saki smiled at me.", "沙琪对我笑了。", terms)
        self.assertIn("术语未落实", {k for _, _lv, k, _ in issues_bad})

    def test_plain_term_allows_stutter_ellipsis_and_tags_in_dst(self):
        """口吃断字 `N-nami?` → `奈...美？` 与标签截断 `伊{i}香{/i}` 均算落实定稿名。"""
        terms = self._terms([{"src": "Nami", "dst": "奈美"}])
        issues = self._issues("N-nami?", "奈...美？", terms)
        self.assertNotIn("术语未落实", {k for _, _lv, k, _ in issues})
        terms2 = self._terms([{"src": "Ikari", "dst": "伊香"}])
        issues2 = self._issues("Ikari!", "{i}伊{/i}香！", terms2)
        self.assertNotIn("术语未落实", {k for _, _lv, k, _ in issues2})

    def test_keep_term_ignores_name_inside_interpolation(self):
        """保留原文词条也不把插值变量名当成正文保留了英文。"""
        terms = self._terms([{"src": "Autumn", "dst": "保留原文"}])
        issues = self._issues("I saw Autumn.", "我看着 [Autumn] 的方向。", terms)
        self.assertIn("术语未落实", {k for _, _lv, k, _ in issues})

    def test_symbol_only_term_dropped(self):
        """ "???" 这类符号词条没有可核对的译名，收了只会报无法处理的噪音。"""
        self.assertEqual(self._terms([{"src": "???", "dst": "保留原文"}]), [])


class TestGlossaryAllowlist(unittest.TestCase):
    """免检白名单：拟声词 / 刻意保留项不该反复报警。"""

    @staticmethod
    def _write(text, name):
        p = Path(tempfile.mkdtemp()) / name
        p.write_text(text, encoding="utf-8")
        return str(p)

    def test_json_array(self):
        p = self._write('["BZZZT", "TATSUMI"]', "allow.json")
        self.assertEqual(T.load_glossary_allowlist(p), {"BZZZT", "TATSUMI"})

    def test_json_object_with_src_key(self):
        p = self._write('{"src": ["BZZZT"]}', "allow.json")
        self.assertEqual(T.load_glossary_allowlist(p), {"BZZZT"})

    def test_txt_one_per_line(self):
        p = self._write("# 注释\nBZZZT\n\nTATSUMI\n", "allow.txt")
        self.assertEqual(T.load_glossary_allowlist(p), {"BZZZT", "TATSUMI"})

    def test_missing_allowlist_is_empty(self):
        self.assertEqual(T.load_glossary_allowlist("/nonexistent/x.json"), set())

    def test_allowlist_filters_terms(self):
        d = tempfile.mkdtemp()
        gp = Path(d) / "g.json"
        gp.write_text(
            json.dumps(
                [{"src": "BZZZT", "dst": "滋滋"}, {"src": "Eileen", "dst": "艾琳"}]
            ),
            encoding="utf-8",
        )
        terms = T.load_glossary_terms(str(gp), allow={"BZZZT"})
        self.assertEqual([s for s, _d, _m in terms], ["Eileen"])


class TestGlossaryAutoDetect(unittest.TestCase):
    """术语表自动启用：项目里有术语表就校验，不必再传 --glossary。"""

    @staticmethod
    def _args(glossary=None, no_glossary=False):
        return argparse.Namespace(glossary=glossary, no_glossary=no_glossary)

    def test_detects_glossary_json_in_project_root(self):
        d = Path(tempfile.mkdtemp())
        (d / "glossary.json").write_text("{}", encoding="utf-8")
        path, auto, note = T.resolve_glossary(self._args(), d, d / "game")
        self.assertEqual(path, d / "glossary.json")
        self.assertTrue(auto)
        self.assertIsNone(note)

    def test_detects_chinese_named_xlsx_glossary(self):
        d = Path(tempfile.mkdtemp())
        (d / "AfterDark_0.26_术语表.xlsx").write_bytes(b"x")
        path, auto, _ = T.resolve_glossary(self._args(), d, d / "game")
        self.assertEqual(path.name, "AfterDark_0.26_术语表.xlsx")
        self.assertTrue(auto)

    def test_absent_glossary_returns_none(self):
        d = Path(tempfile.mkdtemp())
        self.assertEqual(
            T.resolve_glossary(self._args(), d, d / "game"), (None, False, None)
        )

    def test_no_glossary_emits_hint(self):
        d = Path(tempfile.mkdtemp())
        (d / "术语表.xlsx").write_bytes(b"x")
        path, auto, note = T.resolve_glossary(
            self._args(no_glossary=True), d, d / "game"
        )
        self.assertIsNone(path)
        self.assertFalse(auto)
        self.assertIn("检测到术语表但未校验", note)

    def test_explicit_and_no_glossary_conflict(self):
        with self.assertRaises(SystemExit) as cm:
            T.resolve_glossary(
                self._args(glossary="x.json", no_glossary=True),
                Path(tempfile.mkdtemp()),
                None,
            )
        self.assertEqual(cm.exception.code, 2)

    def test_explicit_wins_over_probe(self):
        d = Path(tempfile.mkdtemp())
        (d / "术语表.xlsx").write_bytes(b"x")
        other = Path(tempfile.mkdtemp()) / "mine.json"
        other.write_text("{}", encoding="utf-8")
        path, auto, _ = T.resolve_glossary(
            self._args(glossary=str(other)), d, d / "game"
        )
        self.assertEqual(path, other)
        self.assertFalse(auto)

    def test_auto_probe_is_lenient_on_broken_file(self):
        """自动探测到的坏术语表只警告，不能把整个 all 拖垮。"""
        p = Path(tempfile.mkdtemp()) / "glossary.json"
        p.write_text("{not json", encoding="utf-8")
        self.assertEqual(T.load_glossary_terms(str(p), strict=False), [])
        with self.assertRaises(SystemExit):
            T.load_glossary_terms(str(p))

    def test_cli_auto_enables_and_flags_untranslated_name(self):
        """端到端：不传 --glossary，项目根的术语表也要生效并报出术语级。"""
        d = Path(tempfile.mkdtemp())
        tl = d / "game" / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "a.rpy").write_text(
            'translate schinese a_1:\n\n    # "Autumn smiled."\n    "秋天笑了。"\n',
            encoding="utf-8",
        )
        (d / "glossary.jsonl").write_text(
            json.dumps({"src": "Autumn", "dst": "保留原文"}, ensure_ascii=False),
            encoding="utf-8",
        )
        with self.assertRaises(SystemExit) as cm:
            _main([str(d / "game"), "--lang", "schinese"])
        self.assertEqual(cm.exception.code, 1)


class TestLanguageRatio(unittest.TestCase):
    """--lang-ratio 语言分块判定（纯启发式，只做块级判定）。"""

    ZH = "她笑了笑，什么也没说。"
    EN = "She smiled and said nothing at all."

    def _rows(self, n_zh, n_en, prefix="a.rpy"):
        return [
            (f"{prefix}:{i}", self.ZH if i <= n_zh else self.EN)
            for i in range(1, n_zh + n_en + 1)
        ]

    def test_english_block_under_chinese_target_is_reported(self):
        issues = T.lang_ratio_issues(self._rows(0, 6), "zh", 0.75)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0][2], "语言不匹配")
        self.assertEqual(issues[0][1], "显示")

    def test_chinese_block_is_clean(self):
        self.assertEqual(T.lang_ratio_issues(self._rows(6, 0), "zh", 0.75), [])

    def test_one_stray_line_is_diluted(self):
        """19 中 + 1 英 = 95% ≥ 阈值：单行误判不该刷屏。"""
        self.assertEqual(T.lang_ratio_issues(self._rows(19, 1), "zh", 0.75), [])

    def test_short_block_is_skipped(self):
        """样本不足不判——4 行都报出来就是噪音。"""
        self.assertEqual(T.lang_ratio_issues(self._rows(0, 4), "zh", 0.75), [])

    def test_kana_block_is_not_chinese(self):
        rows = [(f"a.rpy:{i}", "そりゃそうだよね、そうだよ。") for i in range(1, 6)]
        self.assertEqual(len(T.lang_ratio_issues(rows, "zh", 0.75)), 1)

    def test_lines_without_language_info_are_ignored(self):
        rows = [(f"a.rpy:{i}", "100%") for i in range(1, 6)]
        self.assertEqual(T.lang_ratio_issues(rows, "zh", 0.75), [])

    def test_latin_family_accepts_english(self):
        self.assertEqual(T.lang_ratio_issues(self._rows(0, 6), "latin", 0.75), [])

    def test_language_family_mapping(self):
        self.assertEqual(T.target_lang_family("schinese"), "zh")
        self.assertEqual(T.target_lang_family("tchinese"), "zh")
        self.assertEqual(T.target_lang_family("japanese"), "ja")
        self.assertEqual(T.target_lang_family("english"), "latin")
        self.assertIsNone(T.target_lang_family("russian"))


class TestStaleDrift(unittest.TestCase):
    """--stale 源文漂移：Ren'Py 以原文摘要作块 ID，源文一改旧译文即成孤儿。

    这是 tl 目录内部检查共同的盲区：untranslated 只看 new 是否为空/等于 old，
    tlcoverage 只看 tl 文件在不在——而源文改动后，旧块自洽、新骨架为空，
    两者都报绿。判据只做「原句在 game/ 源码里还存不存在」的成员判定。
    """

    SOURCE = 'label start:\n    e "A completely different line of text"\n'
    TL_BODY = (
        'translate schinese start_abc:\n\n'
        '    # e "The original line that no longer exists"\n'
        '    e "这句的原文早就改了。"\n'
    )

    def _project(self, source=SOURCE, tl_body=TL_BODY):
        d = Path(tempfile.mkdtemp())
        game = d / "game"
        (game / "tl" / "schinese").mkdir(parents=True)
        (game / "script.rpy").write_text(source, encoding="utf-8")
        (game / "tl" / "schinese" / "a.rpy").write_text(tl_body, encoding="utf-8")
        return d

    def test_collect_reads_source_and_excludes_tl(self):
        d = self._project()
        sources = T.collect_source_literals(d / "game")
        self.assertIn("A completely different line of text", sources)
        # tl/ 自身的原句注释不能进集合，否则孤儿块会自我命中
        self.assertNotIn("The original line that no longer exists", sources)

    def test_whitespace_is_folded(self):
        d = self._project(
            source='label start:\n    e "Hello   there my   friend."\n',
            tl_body='translate schinese start_abc:\n\n'
            '    # e "Hello there my friend."\n'
            '    e "你好，朋友。"\n',
        )
        sources = T.collect_source_literals(d / "game")
        rows = [("a.rpy:4", "Hello  there my friend.")]
        self.assertEqual(T.stale_issues(rows, sources), [])

    def test_gone_source_is_reported(self):
        d = self._project()
        sources = T.collect_source_literals(d / "game")
        rows = [("a.rpy:4", "The original line that no longer exists")]
        issues = T.stale_issues(rows, sources)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0][1], "陈旧")
        self.assertEqual(issues[0][2], "源文已不存在")

    def test_present_source_is_clean(self):
        d = self._project()
        sources = T.collect_source_literals(d / "game")
        rows = [("a.rpy:4", "A completely different line of text")]
        self.assertEqual(T.stale_issues(rows, sources), [])

    def test_short_line_is_skipped(self):
        """短句（量词/拟声词）正常迭代太多，报出来是噪音。"""
        self.assertEqual(T.stale_issues([("a.rpy:4", "Hi there")], set()), [])

    def test_same_source_reported_once(self):
        rows = [("a.rpy:4", "The original line that no longer exists"),
                ("b.rpy:9", "The original line that no longer exists")]
        self.assertEqual(len(T.stale_issues(rows, set())), 1)

    def test_multiline_source_literal_is_matched(self):
        """Ren'Py 允许 say 字符串跨行；跨行字面量 literal_eval 失败会带回引号。"""
        d = self._project(
            source='label start:\n    e "Do I really have to go through it again? '
                   'With all the same emotions\n    and expressions?"\n',
            tl_body='translate schinese start_abc:\n\n'
            '    # e "Do I really have to go through it again? With all the same '
            'emotions and expressions?"\n'
            '    e "我真的要把同样的事再走一遍吗？"\n',
        )
        sources = T.collect_source_literals(d / "game")
        rows = [("a.rpy:4", "Do I really have to go through it again? "
                 "With all the same emotions and expressions?")]
        self.assertEqual(T.stale_issues(rows, sources), [])

    def test_escape_variants_are_folded(self):
        """源文 \\[ \\] \\% \\" 与译文注释 [[ %% " 指同一个字面。"""
        d = self._project(
            source='label start:\n    e "{i}Take care.{/i} {size=-10}\\[Edited\\]{/size}"\n',
            tl_body='translate schinese start_abc:\n\n'
            '    # e "{i}Take care.{/i} {size=-10}[[Edited]{/size}"\n'
            '    e "{i}保重。{/i} {size=-10}[已编辑]{/size}"\n',
        )
        sources = T.collect_source_literals(d / "game")
        rows = [("a.rpy:4", "{i}Take care.{/i} {size=-10}[[Edited]{/size}")]
        self.assertEqual(T.stale_issues(rows, sources), [])

        # 转义引号：源文 \"中\"，译文注释里已是裸引号
        d2 = self._project(
            source='label start:\n    "Even if it is a \\"private\\" school, '
                   'the fact is it lets an amnesiac \\"teach\\"."\n',
            tl_body='translate schinese start_abc:\n\n'
            '    # "Even if it is a \\"private\\" school, the fact is it lets an '
            'amnesiac \\"teach\\"."\n'
            '    "就算它是\\"私立\\"学校，事实也是让一个失忆症患者来\\"教\\"课。"\n',
        )
        sources2 = T.collect_source_literals(d2 / "game")
        rows2 = [("a.rpy:4", 'Even if it is a "private" school, the fact is it '
                  'lets an amnesiac "teach".')]
        self.assertEqual(T.stale_issues(rows2, sources2), [])

    def test_flag_off_by_default(self):
        """有孤儿块但未传 --stale：不报、退出码 0（默认路径不变）。"""
        d = self._project()
        with self.assertRaises(SystemExit) as cm:
            _main([str(d / "game"), "--lang", "schinese"])
        self.assertEqual(cm.exception.code, 0)

    def test_flag_reports_and_exits_nonzero(self):
        d = self._project()
        with self.assertRaises(SystemExit) as cm:
            _main([str(d / "game"), "--lang", "schinese", "--stale"])
        self.assertEqual(cm.exception.code, 1)


class TestMqmScore(unittest.TestCase):
    """MQM 式质量记分（--score）：维度/严重度/千字率/发布线（2026-11-29）。"""

    def test_maps_levels_to_dimensions(self):
        issues = [("a:1", "崩溃", "未知文本标签", ""),
                  ("a:2", "显示", "空译文", ""),
                  ("a:3", "术语", "术语未落实", ""),
                  ("a:4", "陈旧", "源文漂移", "")]
        sc = T.mqm_score(issues, [], 1000)
        dims = sc["by_dim"]
        self.assertIn("设计/技术", dims)   # 崩溃
        self.assertIn("流畅", dims)        # 显示
        self.assertIn("术语", dims)
        self.assertIn("准确性", dims)      # 陈旧
        self.assertEqual(sc["by_severity"]["critical"], 1)
        self.assertEqual(sc["by_severity"]["major"], 2)   # 显示 + 术语

    def test_untranslated_counts_as_accuracy_minor(self):
        sc = T.mqm_score([], [("a:1", "Good morning.")], 1000)
        self.assertIn("准确性", sc["by_dim"])
        self.assertEqual(sc["by_severity"]["minor"], 1)

    def test_fix_level_not_penalized(self):
        """--fix 已处理项（[修复]）不计罚。"""
        sc = T.mqm_score([("a:1", "修复", "已自动修复", "")], [], 1000)
        self.assertEqual(sc["raw_penalty"], 0.0)
        self.assertEqual(sc["verdict"], "pass")

    def test_per_kchar_rate_and_verdict(self):
        """千字率按罚分/字数×1000；≤9 pass、>18 fail、中间 review。"""
        one_major = [("a:1", "显示", "空译文", "")]
        self.assertEqual(T.mqm_score(one_major, [], 1000)["score"], 5.0)  # 5/千字
        self.assertEqual(T.mqm_score(one_major, [], 1000)["verdict"], "pass")
        sc = T.mqm_score(one_major, [], 200)      # 25/千字 → fail
        self.assertEqual(sc["score"], 25.0)
        self.assertEqual(sc["verdict"], "fail")
        sc2 = T.mqm_score(one_major, [], 500)     # 10/千字 → review
        self.assertEqual(sc2["score"], 10.0)
        self.assertEqual(sc2["verdict"], "review")

    def test_empty_project_is_pass(self):
        sc = T.mqm_score([], [], 0)
        self.assertEqual(sc["score"], 0.0)
        self.assertEqual(sc["verdict"], "pass")


class TestCheckFileStats(unittest.TestCase):
    """--score 依赖的字数统计：stats 为 None 时不改变原行为。"""

    def _tl(self, d, body):
        tl = Path(d) / "game" / "tl" / "schinese"
        tl.mkdir(parents=True)
        (tl / "script.rpy").write_text(body, encoding="utf-8")
        return tl

    def test_stats_accumulate_when_requested(self):
        with tempfile.TemporaryDirectory() as d:
            tl = self._tl(d, 'translate schinese s_1a2b3c4d:\n\n'
                            '    # e "Hello there."\n    e "你好呀。"\n')
            issues, unt, stats = [], [], {"chars": 0, "lines": 0}
            T.check_file(tl / "script.rpy", issues, unt, stats=stats)
            self.assertEqual(stats["lines"], 1)
            self.assertGreater(stats["chars"], 0)

    def test_stats_none_is_backward_compatible(self):
        with tempfile.TemporaryDirectory() as d:
            tl = self._tl(d, 'translate schinese s_1a2b3c4d:\n\n'
                            '    # e "Hello there."\n    e "你好呀。"\n')
            issues, unt = [], []
            T.check_file(tl / "script.rpy", issues, unt)  # 不传 stats 不报错
            self.assertEqual(unt, [])


class TestHardPreserve(unittest.TestCase):
    """整行硬保留：hex/URL/路径照抄是正解，不是「未翻译」（2026-12-09 加）。

    来源：英→中项目里用 hex / 拉丁语做彩蛋，`new==old` 被报成未翻译，噪声之外
    还会怂恿人去「翻译」`0x4E2D`——译了彩蛋就废了。判据在
    shared/allowlist.py::is_hard_preserve（纯内容判定），整句刻意保留走白名单。
    """

    def _scan(self, body, allow=None, keep_line=True):
        with tempfile.TemporaryDirectory() as d:
            tl = Path(d) / "game" / "tl" / "schinese"
            tl.mkdir(parents=True)
            (tl / "script.rpy").write_text(body, encoding="utf-8")
            issues, unt, hard = [], [], []
            T.check_file(
                tl / "script.rpy",
                issues,
                unt,
                allow=allow or frozenset(),
                hard_keep=hard,
                keep_line=keep_line,
            )
            return issues, unt, hard

    def test_hex_line_is_not_untranslated(self):
        _i, unt, hard = self._scan(
            'translate schinese s_1a2b3c4d:\n\n'
            '    # e "deadbeef01"\n    e "deadbeef01"\n'
        )
        self.assertEqual(unt, [])
        self.assertEqual(len(hard), 1)

    def test_url_line_in_strings_block_is_not_untranslated(self):
        _i, unt, hard = self._scan(
            'translate schinese strings:\n\n'
            '    old "https://example.com/egg?id=7"\n'
            '    new "https://example.com/egg?id=7"\n'
        )
        self.assertEqual(unt, [])
        self.assertEqual(len(hard), 1)

    def test_bare_hex_without_digits_is_not_exempted(self):
        """`deadbeef` 这类纯字母串可能是英文词，不能自动免检。"""
        _i, unt, _h = self._scan(
            'translate schinese s_1a2b3c4d:\n\n'
            '    # e "deadbeef"\n    e "deadbeef"\n'
        )
        self.assertEqual(len(unt), 1)

    def test_mixed_line_with_chinese_is_still_reported(self):
        """夹了汉字的行必须人看，不能自动免检。

        用 `deadbeef01`（连续拉丁 ≥3，本来就会被未翻译通道抓到）做对照：
        夹中文后判据不成立，仍照旧报出。
        """
        _i, unt, hard = self._scan(
            'translate schinese s_1a2b3c4d:\n\n'
            '    # e "密码是 deadbeef01"\n    e "密码是 deadbeef01"\n'
        )
        self.assertEqual(len(unt), 1)
        self.assertEqual(hard, [])

    def test_short_hex_with_prefix_is_recognized(self):
        """`0x` 前缀是强信号：短串也判硬保留（未翻译通道本来就不报它）。"""
        _i, unt, hard = self._scan(
            'translate schinese s_1a2b3c4d:\n\n'
            '    # e "0x4E2D"\n    e "0x4E2D"\n'
        )
        self.assertEqual(unt, [])
        self.assertEqual(len(hard), 1)

    def test_latin_quote_needs_allowlist(self):
        """氛围类拉丁引文默认仍报未翻译——要不要留是作品口径，得登记。"""
        body = (
            'translate schinese s_1a2b3c4d:\n\n'
            '    # e "Et tu, Brute?"\n    e "Et tu, Brute?"\n'
        )
        _i, unt, _h = self._scan(body)
        self.assertEqual(len(unt), 1)
        _i, unt, hard = self._scan(body, allow={"et tu, brute?"})
        self.assertEqual(unt, [])
        self.assertEqual(len(hard), 1)

    def test_allowlisted_word_does_not_excuse_whole_sentence(self):
        """白名单是词级条目时不该放过整句漏翻（只有整句登记才豁免）。"""
        _i, unt, _h = self._scan(
            'translate schinese s_1a2b3c4d:\n\n'
            '    # e "Sumu is here."\n    e "Sumu is here."\n',
            allow={"sumu"},
        )
        self.assertEqual(len(unt), 1)

    def test_keep_line_false_reports_again(self):
        """--no-hard-preserve 的语义：审计漏翻时全部按未翻译报。"""
        body = (
            'translate schinese s_1a2b3c4d:\n\n'
            '    # e "deadbeef01"\n    e "deadbeef01"\n'
        )
        _i, unt, hard = self._scan(body, keep_line=False)
        self.assertEqual(len(unt), 1)
        self.assertEqual(hard, [])


class TestLangFlagAliases(unittest.TestCase):
    """`-l` / `--language` / `--lang` 三个写法指同一目标语言。

    2026-12-20 之前 `-l/--language` 落在 `dest="lang2"` 上不参与逻辑，
    `all <项目> -l japanese` 透传过来会被静默忽略——tlcheck 拿默认 schinese
    去找 tl 目录，报「找不到 tl/schinese」。
    """

    def _proj(self, lang):
        d = Path(tempfile.mkdtemp())
        tl = d / "game" / "tl" / lang
        tl.mkdir(parents=True)
        (tl / "a.rpy").write_text(
            'translate %s a_1:\n\n    # "Hello."\n    "你好。"\n' % lang,
            encoding="utf-8",
        )
        return d

    def test_dash_l_selects_target_language(self):
        d = self._proj("japanese")
        with self.assertRaises(SystemExit) as cm:
            _main([str(d / "game"), "-l", "japanese"])
        self.assertEqual(cm.exception.code, 0)

    def test_all_three_spellings_agree(self):
        d = self._proj("japanese")
        codes = []
        for flag in ("-l", "--language", "--lang"):
            with self.assertRaises(SystemExit) as cm:
                _main([str(d / "game"), flag, "japanese"])
            codes.append(cm.exception.code)
        self.assertEqual(codes, [0, 0, 0])


def _main(argv):
    old = sys.argv
    sys.argv = ["tl_check.py"] + argv
    try:
        T.main()
    finally:
        sys.argv = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
