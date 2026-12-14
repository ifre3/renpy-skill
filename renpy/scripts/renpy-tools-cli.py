#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""renpy-tools 统一 CLI 入口。

用法::

    python renpy-tools-cli.py list
    python renpy-tools-cli.py all <项目目录> -l schinese
    python renpy-tools-cli.py integrity <项目目录> -l schinese

命令后的参数会原样传给子脚本。

退出码约定:
    0  - 所有检查通过 / 命令成功
    1  - 检查发现问题（不是脚本崩溃）
    2  - 脚本崩溃 / 参数错误 / 未找到命令

子脚本返回负值（如被信号终止）时会被归一化为 2。
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import time

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

PYTHON = sys.executable

# 工具注册表在 shared/tool_registry.py：子命令→路径、检查器契约元数据、分组。
# 过去这里是两张 33 项手写表（TOOL_SCRIPTS / TOOL_DESC）+ 两个硬编码集合
# （NEEDS_TL_DIR / TL_DIR_TOOLS）；现检查器的 name/summary/takes/requires_tl 由
# 各脚本自己的 CHECKER 声明，门面不再重复维护。动工具清单只改注册表一处。
_SHARED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shared")
if _SHARED not in sys.path:
    sys.path.insert(0, _SHARED)

import tool_registry as REG  # noqa: E402
import all_report  # noqa: E402
import doc_index  # noqa: E402
import feedback  # noqa: E402
import lang_names  # noqa: E402
import state_ledger  # noqa: E402

CHECK_DIR = os.path.join(REG.TOOLS_DIR, "checks")
TRANSLATE_DIR = os.path.join(REG.TOOLS_DIR, "translate")

#: 子命令 → 脚本绝对路径（工具清单只在注册表一处维护）
TOOL_SCRIPTS = {n: REG.script_path(n) for n in REG.TOOL_SCRIPTS}

#: 描述文案。检查器走 CHECKER.summary（脚本自报），非检查器走注册表 TOOL_DESC。
TOOL_DESC = {n: REG.summary(n) for n in REG.TOOL_SCRIPTS}


#: 无 game/tl/<lang> 就无法工作的工具。all 跑之前统一检查一次，避免用户对着
#: 5 段一模一样的报错找原因。检查器部分来自各自 CHECKER.requires_tl。
NEEDS_TL_DIR = set(REG.all_requires_tl()) | REG.TL_DIR_WRITERS

# 分组只影响 `list` 的展示与 all 的先后；清单本体在 shared/tool_registry.py。
CHECK_GROUP = REG.CHECK_GROUP
CRASH_GROUP = REG.CRASH_GROUP
I18N_GROUP = REG.I18N_GROUP
STRUCT_GROUP = REG.STRUCT_GROUP
FIX_GROUP = REG.FIX_GROUP
SETUP_GROUP = REG.SETUP_GROUP
POLISH_GROUP = REG.POLISH_GROUP

ALL_GROUP = REG.ALL_GROUP

# 接受 tl_dir 而非项目目录的子脚本：all 需要替用户把 `<项目>` 换算成
# `<项目>/game/tl/<lang>`，否则把项目路径直接喂给它们必然报「目录不存在」。
# 现在由各脚本的 CHECKER.takes 声明（untranslated 是唯一吃 tl_dir 的）。
TL_DIR_TOOLS = set(REG.all_takes_tl_dir())
DEFAULT_LANG = REG.DEFAULT_LANG


def _split_all_args(child_args):
    """从 all 的透传参数里拆出 (项目目录, 其它参数)。

    只做最小识别：第一个既不以 '-' 开头、也不是某个选项取值的 token 视为项目目录。
    无法可靠判断时返回 None，交由调用方跳过需要 tl_dir 的脚本（而不是传错路径）。

    没给 `-l/--lang` 时返回 None 而非默认语言：目标语言接下来从
    `game/tl/` 现有子目录推断（日/韩项目不再被当成 schinese 而静默跳过）。
    """
    project = None
    rest = list(child_args)
    i = 0
    # 带值的选项：登记在此的选项会连同它的取值一起跳过，否则取值会被误当成
    # 项目路径（--glossary 术语表.xlsx 是 2026-11-08 加的两项）。
    value_opts = {
        "-l",
        "--language",
        "--lang",
        "-o",
        "--output",
        "--csv",
        "--sdk",
        "--glossary",
        "--glossary-allow",
    }
    while i < len(rest):
        tok = rest[i]
        if tok in value_opts:
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        if project is None:
            project = tok
        i += 1
    lang = None
    for flag in ("-l", "--language", "--lang"):
        if flag in rest:
            idx = rest.index(flag)
            if idx + 1 < len(rest) and not rest[idx + 1].startswith("-"):
                lang = rest[idx + 1]
    return project, lang


def _tl_dir_for(project, lang):
    """项目目录 → tl 语言目录；不存在则返回 None。

    `lang` 为空时从 `tl/` 下推断，只在唯一时成立。多门语言返回 None，由
    `run_all` 提示用 `-l` 指定——不拿 DEFAULT_LANG 硬猜，猜错等于把检查
    指向另一门语言，而我报的却是「这台机器没问题」。
    """
    if not project:
        return None
    if not lang:
        langs = lang_names.detect_tl_langs(project)
        if len(langs) != 1:
            return None
        lang = langs[0]
    cand = os.path.join(project, "game", "tl", lang)
    return cand if os.path.isdir(cand) else None


def _replace_project_arg(child_args, project, replacement):
    """把透传参数里的项目路径替换为 tl_dir，其余参数原样保留。"""
    out = []
    for tok in child_args:
        out.append(replacement if tok == project else tok)
    return out


def run_script(name, args):
    script = TOOL_SCRIPTS[name]
    cmd = [PYTHON, script] + list(args)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        rc = subprocess.call(cmd, env=env)
    except OSError as exc:
        print(f"[ERROR] 无法启动 {name}: {exc}", file=sys.stderr)
        return 2
    # 归一化退出码：负值（被信号终止）→ 2，其他非 0/1 值 → 1
    if rc < 0:
        return 2
    if rc > 1:
        return 1
    return rc


def run_script_captured(name, args, log_path=None, echo=True):
    """跑一个检查器，边转发边留底，返回 (退出码, 完整输出)。

    `all` 用它：检查器的输出要原样给人看（echo），同时得留一份文本给
    all_report 抽指标、并落盘当日志——不必为了看细节再重跑一遍。

    退出码**不**在这里归一化成 1：`rc=2` 是脚本自己崩了/参数错，跟「查出
    问题」是两件事，压平了就分不出「项目有病」和「工具有病」。
    """
    script = TOOL_SCRIPTS[name]
    cmd = [PYTHON, script] + list(args)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"

    fh = None
    if log_path:
        try:
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            fh = open(log_path, "w", encoding="utf-8", newline="\n")
        except OSError as exc:
            print(f"[WARN] 日志写不了（{log_path}）：{exc}", file=sys.stderr)
            fh = None

    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
    except OSError as exc:
        if fh:
            fh.close()
        msg = f"[ERROR] 无法启动 {name}: {exc}"
        print(msg, file=sys.stderr)
        return 2, msg

    chunks = []
    try:
        for line in proc.stdout:
            chunks.append(line)
            if echo:
                sys.stdout.write(line)
                sys.stdout.flush()
            if fh:
                fh.write(line)
    finally:
        if proc.stdout is not None:
            proc.stdout.close()      # 不关会在 Windows 上漏句柄（ResourceWarning）
        proc.wait()
        if fh:
            fh.close()

    rc = proc.returncode if proc.returncode is not None else 2
    if rc < 0:
        rc = 2
    return rc, "".join(chunks)


def _parse_all_flags(child_args):
    """拆出 all 自己的旗标，其余原样透传给检查器。

    只吃三个：`--json`（汇总输出）、`-q/--quiet`（不打检查器正文）、
    `--no-log`（不落日志）。`--json` 不下传——23 个检查器里只有 5 个支持它，
    下传会让其余 18 个在 argparse 上 rc=2，把「工具不支持」伪装成「项目有病」。
    """
    as_json = False
    quiet = False
    no_log = False
    rest = []
    for tok in child_args:
        if tok == "--json":
            as_json = True
        elif tok in ("-q", "--quiet"):
            quiet = True
        elif tok == "--no-log":
            no_log = True
        else:
            rest.append(tok)
    return as_json, quiet, no_log, rest


def _default_log_dir(project):
    """默认日志目录：`<项目>/.cache/audit/<时间戳>/`，随项目走、可清。"""
    if not project or not os.path.isdir(project):
        return None
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join(project, ".cache", "audit", stamp)


def run_all(child_args):
    as_json, quiet, no_log, rest = _parse_all_flags(child_args)
    if as_json:
        quiet = True
    project, lang = _split_all_args(rest)
    if not lang:
        # 没显式 -l：从 tl/ 推断唯一语言。多门时不要拿 DEFAULT_LANG 硬猜——
        # 那会把翻译侧检查悄悄指向 schinese，报告却是「这台机器没问题」。
        langs = lang_names.detect_tl_langs(project) if project else []
        if len(langs) == 1:
            lang = langs[0]
        else:
            if project and len(langs) > 1 and not as_json:
                print(f"[WARN] tl/ 下有多门语言 {langs}：用 -l 指定目标语言，"
                      f"本次翻译侧检查跳过", file=sys.stderr)
            lang = DEFAULT_LANG
    tl_dir = _tl_dir_for(project, lang)
    log_dir = None if no_log else _default_log_dir(project)

    started = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    t0 = time.time()

    if not as_json:
        print("=" * 60)
        print("  ALL: " + " + ".join(ALL_GROUP))
        print("=" * 60)

    entries = []
    if tl_dir:
        if not as_json:
            print(f"tl 目录: {tl_dir}")
            if log_dir:
                print(f"日志目录: {log_dir}")
            print()
    else:
        skipped = sorted(NEEDS_TL_DIR & set(ALL_GROUP))
        # 提示用项目路径（人看得懂），日志里也留一份
        print(f"[WARN] 未找到 {project}/game/tl/{lang}", file=sys.stderr if as_json else sys.stdout)
        if not as_json:
            print("       以下翻译侧检查将跳过：")
            print("         " + " ".join(skipped))
            print("       这是预期行为（项目还没建翻译目录），不是错误。")
            print(
                "       想做翻译体检先跑：python setup/setup_i18n.py --path <项目> --lang %s\n"
                % lang
            )

    for name in ALL_GROUP:
        if name in NEEDS_TL_DIR and not tl_dir:
            entries.append(all_report.skip_entry(name, TOOL_DESC[name],
                                                 reason=f"无 {lang} 翻译目录"))
            if not as_json:
                print(f"\n--- {name} {'-' * (50 - len(name))}")
                print(f"  -- 跳过：无 {lang} 翻译目录")
            continue

        args = rest
        if name in TL_DIR_TOOLS:
            args = _replace_project_arg(rest, project, tl_dir)

        if not as_json:
            print(f"\n--- {name} {'-' * (50 - len(name))}")
            print(f"  {TOOL_DESC[name]}")
            print(f"{'-' * 54}")

        log_path = os.path.join(log_dir, name + ".log") if log_dir else None
        rc, text = run_script_captured(name, args, log_path, echo=not quiet)
        entry = all_report.build_entry(name, TOOL_DESC[name], rc, text, log_path)
        entries.append(entry)
        if not as_json and entry["status"] not in (all_report.OK,):
            print(f"\n  !! {name} exit code {rc} → {entry['status']}")

    payload = all_report.build_payload(
        entries, project=project, lang=lang, tl_dir=tl_dir,
        started=started, elapsed=round(time.time() - t0, 1), log_dir=log_dir,
        setup_hint=(
            f'python setup/setup_i18n.py --path "{project}" --lang {lang}'
            if project else None
        ),
    )

    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(all_report.render_text(payload))
        print("（退出码 1 通常表示「查出了问题」，不是脚本崩溃；崩溃看 traceback）")

    return 0 if payload["summary"]["all_green"] else 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="Ren'Py 翻译工具集",
        usage="python renpy-tools-cli.py <命令> [参数...]",
        add_help=False,
    )
    parser.add_argument("command", nargs="?", help=argparse.SUPPRESS)
    parser.add_argument("args", nargs="*", help=argparse.SUPPRESS)

    if not argv:
        parser.print_help()
        return 0
    if argv[0] in ("-h", "--help"):
        parser.print_help()
        return 0

    # 命令后的所有 token 原样转发。根 argparse 不能“消费” -l/--sdk 等
    # 子脚本参数，否则看似成功执行，实际使用了错误配置。
    cmd = argv[0]
    child_args = argv[1:]

    if cmd == "list":
        if child_args:
            print("[ERROR] list 命令不接受额外参数")
            return 2
        print("Ren'Py 翻译工具集\n")
        print("检查类 (只读，`all` 会跑):")
        for name in ALL_GROUP:
            print(f"  {name:14s} {TOOL_DESC[name]}")
        needs = sorted(NEEDS_TL_DIR & set(ALL_GROUP))
        print(f"\n上面 {len(ALL_GROUP)} 项中，{'/'.join(needs)}")
        print("需要 game/tl/<lang> 存在；没有时 all 会明确跳过并提示先跑 setup_i18n。")
        print("\n修补/写入类 (默认试运行，--apply/--execute 才落盘):")
        for name in FIX_GROUP + SETUP_GROUP:
            print(f"  {name:14s} {TOOL_DESC[name]}")
        if POLISH_GROUP:
            print("\n润色编排 (写 -o 目录，不碰 tl 文件；需显式调用):")
            for name in POLISH_GROUP:
                print(f"  {name:14s} {TOOL_DESC[name]}")
        print("\n其他 (只读，需显式调用):")
        grouped = set(ALL_GROUP) | set(FIX_GROUP) | set(SETUP_GROUP) | set(POLISH_GROUP)
        for name in TOOL_DESC:
            if name not in grouped:
                print(f"  {name:14s} {TOOL_DESC[name]}")
        print("\n批量: python renpy-tools-cli.py all <项目目录> -l <语言>")
        print("机器可读: 上面这条加 --json（一份汇总 + 每项日志落 <项目>/.cache/audit/）")
        print("长流程账本: python renpy-tools-cli.py state show <项目> [--json]")
        print("清单与数量: python renpy-tools-cli.py docs [--write] [--json]")
        print("踩到坑/发现误报: python renpy-tools-cli.py feedback add --kind K --tool T --symptom S")
        return 0

    if cmd == "all":
        return run_all(child_args)

    if cmd == "state":
        return state_ledger.main(child_args)

    if cmd == "docs":
        return doc_index.main(child_args)

    if cmd == "feedback":
        return feedback.main(child_args)

    if cmd in TOOL_SCRIPTS:
        return run_script(cmd, child_args)

    print(f"未知命令: {cmd}")
    print(f"可用: {', '.join(TOOL_SCRIPTS.keys())}, all, list, state, docs, feedback")
    return 2


if __name__ == "__main__":
    sys.exit(main() or 0)
