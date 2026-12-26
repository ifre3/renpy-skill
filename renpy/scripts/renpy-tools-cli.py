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
import difflib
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
import lang_names  # noqa: E402

# 重模块延迟到对应子命令分支再 import：门面每次调用都要付一次解释器启动，
# 普通子命令转发不该白白背上 all_report/doc_index/feedback/state_ledger 的导入。
CHECK_DIR = os.path.join(REG.TOOLS_DIR, "checks")
TRANSLATE_DIR = os.path.join(REG.TOOLS_DIR, "translate")

#: 子命令 → 脚本绝对路径（工具清单只在注册表一处维护）
TOOL_SCRIPTS = {n: REG.script_path(n) for n in REG.TOOL_SCRIPTS}

#: 描述文案、需 tl 集合、吃 tl_dir 集合：都依赖各检查器 CHECKER 声明。
# 过去在模块顶层直接求值，会把 20 个检查器脚本全部 import 进父进程（哪怕只是跑
# --help / list / state）；随后跑单命令还要再 spawn 子进程重新 import 一遍。
# 改为模块级 __getattr__ 首次访问才计算并写回 globals() 缓存（普通 dict/set），
# 测试对 `cli.TOOL_DESC` 的读取、修改与 .clear()/.update() 行为完全不变。
def __getattr__(name):
    if name == "TOOL_DESC":
        val = {n: REG.summary(n) for n in REG.TOOL_SCRIPTS}
    elif name == "NEEDS_TL_DIR":
        val = set(REG.all_requires_tl()) | REG.TL_DIR_WRITERS
    elif name == "TL_DIR_TOOLS":
        val = set(REG.all_takes_tl_dir())
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = val
    return val


def _lazy_global(name):
    """供模块内函数惰性取得上面的缓存全局量（外部改过的 globals 优先）。"""
    if name not in globals():
        __getattr__(name)
    return globals()[name]

# 分组只影响 `list` 的展示与 all 的先后；清单本体在 shared/tool_registry.py。
CHECK_GROUP = REG.CHECK_GROUP
CRASH_GROUP = REG.CRASH_GROUP
I18N_GROUP = REG.I18N_GROUP
STRUCT_GROUP = REG.STRUCT_GROUP
FIX_GROUP = REG.FIX_GROUP
SETUP_GROUP = REG.SETUP_GROUP
POLISH_GROUP = REG.POLISH_GROUP

ALL_GROUP = REG.ALL_GROUP

# 接受 tl_dir 而非项目目录的子脚本（TL_DIR_TOOLS）也在上面的 __getattr__ 惰性解析。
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
    # 这份清单只是快路：没登记的带值选项由下方「优先取真存在的目录」兑底。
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
    candidates = []
    while i < len(rest):
        tok = rest[i]
        if tok in value_opts:
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        candidates.append(tok)
        i += 1
    # 优先取「真实存在的目录」：未登记的 `--flag 值` 夹在前面时，目前会把
    # 它的取值当项目路径；目录判定能挡住这类误判。都不存在时退回首项。
    project = next((c for c in candidates if os.path.isdir(c)),
                   candidates[0] if candidates else None)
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


def run_checker_json(name, args):
    """通用 `--json`：任一子命令 → 一份机器可读摘要（stdout 纯 JSON）。

    过去只有少数检查器认 --json，其余只能读人类可读文本。这里统一包一层：
    收下子进程输出，复用 all_report 的归一（counts / headline / evidence /
    status），退出码沿用子命令自己的（0/1/2，不压平）。
    """
    import all_report
    rc, text = run_script_captured(name, args, None, echo=False)
    parsed = all_report.parse_output(text)
    payload = {
        "tool": name,
        "status": all_report.status_of(rc, parsed),
        "exit_code": rc,
        "counts": parsed["counts"],
        "headline": parsed["headline"],
        "evidence": all_report.evidence(text),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if rc == 0 else (1 if rc == 1 else 2)


def _generic_json_args(cmd, child_args):
    """`--json` 由门面接管还是原样透传。

    返回去掉 --json 的参数列表 → 门面接管；返回 None → 子命令自己认 --json
    （linear 是 flag 型；charname/payloadscan/tlaudit 后面跟了路径才是原生导出）。
    """
    if cmd in REG.NATIVE_JSON_FLAG:
        return None
    if cmd in REG.NATIVE_JSON_PATH and "--json" in child_args:
        i = child_args.index("--json")
        if i + 1 < len(child_args) and not child_args[i + 1].startswith("-"):
            return None
    return [t for t in child_args if t != "--json"]


def _parse_all_flags(child_args):
    """拆出 all 自己的旗标，其余原样透传给检查器。

    吃四个：`--json`（汇总输出）、`-v/--verbose`（打每项检查原文）、
    `-q/--quiet`（不打任何正文，只留结尾汇总）、`--no-log`（不落日志）。
    **默认两者都不打**——只给结论 + 证据行（见 all_report.render_compact）：
    过去默认把 19 份检查原文全打屏（最小项目 12k 字符）。
    `--json` 不下传——检查器里只有少数支持它，
    下传会让其余在 argparse 上 rc=2，把「工具不支持」伪装成「项目有病」。
    """
    as_json = False
    quiet = False
    no_log = False
    verbose = False
    rest = []
    for tok in child_args:
        if tok == "--json":
            as_json = True
        elif tok in ("-v", "--verbose"):
            verbose = True
        elif tok in ("-q", "--quiet"):
            quiet = True
        elif tok == "--no-log":
            no_log = True
        else:
            rest.append(tok)
    return as_json, quiet, no_log, verbose, rest


def _default_log_dir(project):
    """默认日志目录：`<项目>/.cache/audit/<时间戳>/`，随项目走、可清。"""
    if not project or not os.path.isdir(project):
        return None
    stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    return os.path.join(project, ".cache", "audit", stamp)


def _run_jobs(jobs):
    """并发跑一批检查器（全是只读、互不依赖），结果按 jobs 顺序返回。

    Windows 上每个子进程 ~0.9s 几乎全花在解释器启动/import 上，串行 19 个要 ~19s；
    并发后墙钟时间降到「最慢那个」一档。每个子进程各自捕获 stdout，不共享。
    jobs: [(name, args, log_path, echo), ...] → [(rc, text), ...]
    """
    if not jobs:
        return []
    workers = min(8, os.cpu_count() or 4)
    if workers <= 1 or len(jobs) <= 1:
        return [run_script_captured(*j) for j in jobs]
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(run_script_captured, *j) for j in jobs]
        return [f.result() for f in futs]


def _optional_requirement(name, project, child_args):
    """缺可选前置时不该算「错」，而是「不适用（skip）」。

    termlock 需要 `<项目根>/.cache/term_lock.json`；没建术语锁的项目上它
    退出码 2，会把任意项目的 all 恒定打成「有错误」（all_green 永远 False）。
    给了 --lock 就不猜（用户显式指定路径，让脚本自己报）。
    """
    if name == "termlock" and project:
        if "--lock" in child_args:
            return None
        root = project
        if not os.path.isdir(os.path.join(root, "game")):
            if os.path.basename(root).lower() == "game":
                root = os.path.dirname(root)
        lock = os.path.join(root, ".cache", "term_lock.json")
        gloss = os.path.join(root, "glossary.json")
        if not os.path.isfile(lock) and not os.path.isfile(gloss):
            return ("无术语锁 .cache/term_lock.json 或 glossary.json（先建 glossary.json "
                    "或 make_glossary 建锁；或单跑 termlock --lock <文件>）")
    return None


def run_tcheck(child_args):
    """轻量三检：并发跑 tlcheck + integrity + termlock（无术语表自动跳过 termlock，输出按序打印）。

    退出码：0 = 全过（或 termlock 因无术语表跳过且其余全过）；1 = 至少一项检查未通过；
    2 = 路径或参数错误。
    """
    parser = argparse.ArgumentParser(
        prog="renpy-tools-cli.py tcheck",
        description="翻译后轻量三检：tlcheck + integrity + termlock",
    )
    parser.add_argument("path", nargs="?", help="游戏根目录、game 目录或 game/tl/<lang> 目录")
    parser.add_argument("-l", "--lang", default=None, help="目标语言码（不传时单语言目录自动识别）")
    parser.add_argument("--strict", action="store_true", help="termlock 的 MIXED 也计为失败")
    try:
        args = parser.parse_args(child_args)
    except SystemExit as exc:
        code = exc.code
        return int(code) if isinstance(code, int) else 2

    if not args.path:
        parser.print_usage()
        print("tcheck: 缺少路径参数，例：python renpy-tools-cli.py tcheck <游戏根目录> -l schinese")
        return 2

    try:
        project_root, _game_dir, tl_dir, lang = lang_names.resolve_tl_context(args.path, args.lang)
    except lang_names.TLDirError as exc:
        print(f"[ERROR] {exc}")
        return 2

    print("=" * 60)
    print(f"轻量三检  目录: {tl_dir}  语言: {lang}")
    print("=" * 60)

    results = []
    jobs = [
        ("tlcheck", [str(tl_dir), "-l", lang], None, False),
        ("integrity", [str(tl_dir), "-l", lang], None, False),
    ]
    lock_file = os.path.join(str(project_root), ".cache", "term_lock.json")
    gloss_file = os.path.join(str(project_root), "glossary.json")
    has_lock = os.path.isfile(lock_file) or os.path.isfile(gloss_file)
    if has_lock:
        term_args = [str(project_root), "-l", lang]
        if args.strict:
            term_args.append("--strict")
        jobs.append(("termlock", term_args, None, False))

    # 三检全部只读、互不依赖，并发跑让墙钟接近最慢一项；输出仍按固定顺序整段打印
    raw_results = _run_jobs(jobs)
    labels = ["tlcheck", "integrity", "termlock"] if has_lock else ["tlcheck", "integrity"]
    for label, (rc, text) in zip(labels, raw_results):
        print(f"\n--- [{label}] ---")
        if text:
            sys.stdout.write(text if text.endswith("\n") else text + "\n")
        sys.stdout.flush()
        results.append((label, rc))

    if not has_lock:
        print("\n--- [termlock] SKIP（无术语表 glossary.json / term_lock.json，跳过不算失败） ---")
        results.append(("termlock", None))

    print("\n===== 三检汇总 =====")
    failed = 0
    for label, rc in results:
        if rc is None:
            print(f"  {label:10s}: 跳过（无术语表）")
        elif rc == 0:
            print(f"  {label:10s}: 通过")
        else:
            print(f"  {label:10s}: 未通过（rc={rc}，详情见上方输出）")
            failed += 1
    return 1 if failed else 0


def run_all(child_args):
    import all_report
    TOOL_DESC = _lazy_global("TOOL_DESC")
    NEEDS_TL_DIR = _lazy_global("NEEDS_TL_DIR")
    TL_DIR_TOOLS = _lazy_global("TL_DIR_TOOLS")
    as_json, quiet, no_log, verbose, rest = _parse_all_flags(child_args)
    if as_json:
        quiet = True
    # 逐项检查的标题/原文块只在 --verbose 打；默认档只给结论 + 证据行
    header = verbose and not as_json
    echo = verbose and not quiet and not as_json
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

    if header:
        print("=" * 60)
        print("  ALL: " + " + ".join(ALL_GROUP))
        print("=" * 60)

    entries = []
    if tl_dir:
        if header:
            print(f"tl 目录: {tl_dir}")
            if log_dir:
                print(f"日志目录: {log_dir}")
            print()
    else:
        skipped = sorted(NEEDS_TL_DIR & set(ALL_GROUP))
        # 提示用项目路径（人看得懂），日志里也留一份；--json 时走 stderr 保 stdout 纯净
        print(f"[WARN] 未找到 {project}/game/tl/{lang}", file=sys.stderr if as_json else sys.stdout)
        if header:
            print("       以下翻译侧检查将跳过：")
            print("         " + " ".join(skipped))
            print("       这是预期行为（项目还没建翻译目录），不是错误。")
            print(
                "       想做翻译体检先跑：python setup/setup_i18n.py --path <项目> --lang %s\n"
                % lang
            )

    slots = []          # ALL_GROUP 顺序：("skip", entry) 或 ("job", name, args, log_path)
    for name in ALL_GROUP:
        if name in NEEDS_TL_DIR and not tl_dir:
            slots.append(("skip", all_report.skip_entry(
                name, TOOL_DESC[name], reason=f"无 {lang} 翻译目录")))
            if header:
                print(f"\n--- {name} {'-' * (50 - len(name))}")
                print(f"  -- 跳过：无 {lang} 翻译目录")
            continue

        reason = _optional_requirement(name, project, rest)
        if reason:
            slots.append(("skip", all_report.skip_entry(
                name, TOOL_DESC[name], reason=reason)))
            if header:
                print(f"\n--- {name} {'-' * (50 - len(name))}")
                print(f"  -- 跳过：{reason}")
            continue

        args = rest
        if name in TL_DIR_TOOLS:
            args = _replace_project_arg(rest, project, tl_dir)

        if header:
            print(f"\n--- {name} {'-' * (50 - len(name))}")
            print(f"  {TOOL_DESC[name]}")
            print(f"{'-' * 54}")

        log_path = os.path.join(log_dir, name + ".log") if log_dir else None
        slots.append(("job", name, args, log_path))

    entries = []
    if echo:
        # --verbose 逐项打原文：按 ALL_GROUP 顺序流式跑（打屏才能对着看）
        for s in slots:
            if s[0] == "skip":
                entries.append(s[1])
                continue
            _, name, args, log_path = s
            rc, text = run_script_captured(name, args, log_path, echo=True)
            entry = all_report.build_entry(name, TOOL_DESC[name], rc, text, log_path)
            entries.append(entry)
            if header and entry["status"] not in (all_report.OK,):
                print(f"\n  !! {name} exit code {rc} → {entry['status']}")
    else:
        jobs = [(s[1], s[2], s[3], False) for s in slots if s[0] == "job"]
        outs = iter(_run_jobs(jobs))
        for s in slots:
            if s[0] == "skip":
                entries.append(s[1])
                continue
            _, name, _args, log_path = s
            rc, text = next(outs)
            entry = all_report.build_entry(name, TOOL_DESC[name], rc, text, log_path)
            entries.append(entry)
            if header and entry["status"] not in (all_report.OK,):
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
    elif verbose:
        print(all_report.render_text(payload))
        print("（退出码 1 通常表示「查出了问题」，不是脚本崩溃；崩溃看 traceback）")
    else:
        print(all_report.render_compact(payload))
        print("（退出码 1 通常表示「查出了问题」，不是脚本崩溃；崩溃看 traceback）")

    return 0 if payload["summary"]["all_green"] else 1


def _print_overview():
    """`--help` / 无参数：先给「能做什么」的速览。

    过去这里只打 usage 和一行「Ren'Py 翻译工具集」——agent 想弄清「你会什么」
    等于白问，还得盲猜子命令名。现在开头就是能力大类 + 三个下一步入口。
    """
    print("Ren'Py 工具集 —— 汉化 / 质检 / 打包 / 写游戏（含线性模式）/ 玩家侧 / 排错")
    print("")
    print("用法: python renpy-tools-cli.py <子命令> [参数...]")
    print("  全部子命令 + 一行描述 : python renpy-tools-cli.py list")
    print("  一键只读体检          : python renpy-tools-cli.py all <项目> -l schinese")
    print("  机器可读              : 任意子命令后加 --json")
    print("  单个子命令用法        : python renpy-tools-cli.py <子命令> --help")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        description="Ren'Py 工具集（汉化 / 质检 / 打包 / 写游戏 / 玩家侧 / 排错）",
        usage="python renpy-tools-cli.py <命令> [参数...]",
        add_help=False,
    )
    parser.add_argument("command", nargs="?", help=argparse.SUPPRESS)
    parser.add_argument("args", nargs="*", help=argparse.SUPPRESS)

    if not argv or argv[0] in ("-h", "--help"):
        _print_overview()
        return 0

    # 命令后的所有 token 原样转发。根 argparse 不能“消费” -l/--sdk 等
    # 子脚本参数，否则看似成功执行，实际使用了错误配置。
    cmd = argv[0]
    child_args = argv[1:]

    # 别名：脚本文件名（check_term_lock / add_fonts / tl_check）与常见连字符写法。
    # agent 按文件名叫是常态，一次猜不中就要多花一个往返（+ 一张全表）。
    if cmd not in TOOL_SCRIPTS and cmd not in ("all", "list", "state",
                                               "docs", "feedback"):
        norm = cmd.replace("-", "_").lower()
        if norm in TOOL_SCRIPTS:
            cmd = norm
        elif norm in REG.ALIASES:
            cmd = REG.ALIASES[norm]

    if cmd == "list":
        if child_args:
            print("[ERROR] list 命令不接受额外参数")
            return 2
        TOOL_DESC = _lazy_global("TOOL_DESC")
        NEEDS_TL_DIR = _lazy_global("NEEDS_TL_DIR")
        print("Ren'Py 工具集 —— 汉化 / 质检 / 打包 / 写游戏（含线性模式）/ 玩家侧 / 排错\n")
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
        print("\n轻量三检: python renpy-tools-cli.py tcheck <项目目录或tl目录> [-l 语言]  (tlcheck + integrity + termlock)")
        print("批量: python renpy-tools-cli.py all <项目目录> -l <语言>")
        print("      默认只打结论 + 证据行（完整原文落 <项目>/.cache/audit/）；-v/--verbose 打每项检查原文")
        print("机器可读: 上面这条加 --json（一份汇总 + 每项日志落 <项目>/.cache/audit/）")
        print("子命令也可按文件名叫（check_term_lock / add_fonts / tl_check 等别名自动解析）")
        print("长流程账本: python renpy-tools-cli.py state show <项目> [--json]")
        print("清单与数量: python renpy-tools-cli.py docs [--write] [--json]")
        print("踩到坑/发现误报: python renpy-tools-cli.py feedback add --kind K --tool T --symptom S")
        return 0

    if cmd == "all":
        return run_all(child_args)

    if cmd in ("tcheck", "tlqc"):
        return run_tcheck(child_args)

    if cmd == "state":
        import state_ledger
        return state_ledger.main(child_args)

    if cmd == "docs":
        import doc_index
        return doc_index.main(child_args)

    if cmd == "feedback":
        import feedback
        return feedback.main(child_args)

    if cmd in TOOL_SCRIPTS:
        if "--json" in child_args:
            rest = _generic_json_args(cmd, child_args)
            if rest is not None:
                return run_checker_json(cmd, rest)
        return run_script(cmd, child_args)

    print(f"未知命令: {cmd}")
    candidates = list(TOOL_SCRIPTS) + list(REG.ALIASES) + ["all", "tcheck", "list", "state", "docs", "feedback"]
    hits = difflib.get_close_matches(cmd, candidates, n=3, cutoff=0.5)
    if hits:
        print("你是不是想用: " + "  /  ".join(hits))
        print("看全部子命令: python renpy-tools-cli.py list")
    else:
        print(f"可用: {', '.join(TOOL_SCRIPTS.keys())}, all, tcheck, list, state, docs, feedback")
    return 2


if __name__ == "__main__":
    sys.exit(main() or 0)
