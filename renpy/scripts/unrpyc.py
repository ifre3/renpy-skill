#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""反编译薄桥接：调用本机已装 rpycdec 或本地 unrpyc.py（不下载、不 import 第三方代码）。

用法:
  python scripts/unrpyc.py <项目目录>                    # 自动选本机 rpycdec，其次 --unrpyc-script
  python scripts/unrpyc.py <项目目录> -c                 # 覆盖已存在的 .rpy
  python scripts/unrpyc.py <项目目录> --include-tl       # 也反编译 game/tl 下的 .rpyc（cache/saves 始终跳过）
  python scripts/unrpyc.py <项目目录> --backend rpycdec --rpycdec <路径>
  python scripts/unrpyc.py <项目目录> --backend unrpyc --unrpyc-script <unrpyc.py 路径>
  python scripts/unrpyc.py --status                      # 只查看本机可用工具

边界（减少维护）：
- 绝不联网下载源码、不做镜像切换、不在当前进程 import 反编译器。
- 缺工具时只打印安装命令并以退出码 2 结束；安装须由用户决定。
- 本桥接只做「反编译 .rpyc → .rpy」通用子集；反混淆、翻译替换（-t）等专用参数
  请直接运行你自己的 unrpyc.py，不经本桥接。
- rpycdec 会附带假 `renpy` / `store` 包，建议用 pipx 或独立 venv 隔离安装。
"""

import argparse
import os
import shutil
import subprocess
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

INSTALL_HINT = (
    "未找到可用反编译工具（本桥接不自动下载）。可选：\n"
    "  1) 隔离安装 rpycdec（推荐）：pipx install rpycdec==0.2.0\n"
    "  2) 本机已有 unrpyc 源码：加 --unrpyc-script <路径/unrpyc.py>\n"
    "也可直接按 references/player_tools.md 手动调用外部命令。"
)

BATCH_SIZE = 40


def find_rpyc_files(game_dir, include_tl=False):
    """扫描 .rpyc；cache/、saves/ 始终跳过，tl/ 默认跳过（避免把已有译文反编译进 tl 目录）。"""
    result = []
    skip_dirs = {"cache", "saves"} if include_tl else {"cache", "saves", "tl"}
    for root, dirs, fnames in os.walk(game_dir):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in skip_dirs]
        for f in fnames:
            if f.endswith((".rpyc", ".rpymc")):
                result.append(os.path.join(root, f))
    return sorted(result)


def pending_rpyc_files(game_dir, clobber=False, include_tl=False):
    """返回 (待反编译文件列表, 因已有同名 .rpy 而跳过的数量)。默认不覆盖已有源码。"""
    all_files = find_rpyc_files(game_dir, include_tl=include_tl)
    if clobber:
        return all_files, 0
    pending = [f for f in all_files if not os.path.isfile(f[:-1])]
    return pending, len(all_files) - len(pending)


def _batched(seq, size):
    for i in range(0, len(seq), size):
        yield seq[i:i + size]


def build_commands(backend, exe_or_script, files, clobber=False,
                   rpycdec_subcmd=("decompile",), batch_size=BATCH_SIZE):
    """纯函数：生成子进程 argv 列表（不写盘、不探测环境，便于单测）。

    rpycdec 不传 `-o`：默认落回每个源文件旁边，保持目录结构且不被 -o 摊平文件名。
    """
    cmds = []
    for batch in _batched(files, batch_size):
        if backend == "rpycdec":
            cmds.append([exe_or_script, *rpycdec_subcmd, *batch])
        elif backend == "unrpyc":
            argv = [sys.executable, exe_or_script, *batch]
            if clobber:
                argv.append("-c")
            cmds.append(argv)
        else:
            raise ValueError(f"未知后端: {backend}")
    return cmds


def detect_rpycdec_subcmd(exe):
    """兼容 rpycdec 子命令漂移：PyPI 0.2.0 为 `decompile`，主分支改为 `rpyc decompile`。"""
    for sub in (("decompile",), ("rpyc", "decompile")):
        try:
            r = subprocess.run(
                [exe, *sub, "--help"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
            )
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            return sub
    raise RuntimeError(f"rpycdec 探测失败（`{exe} decompile --help` 与 `rpyc decompile --help` 均不可用）")


def pick_backend(args):
    """按显式 backend / auto 顺序返回 (backend, target)；找不到返回 (None, None)。"""
    rpycdec_exe = args.rpycdec or shutil.which("rpycdec")
    unrpyc_script = args.unrpyc_script
    if unrpyc_script and not os.path.isfile(unrpyc_script):
        print(f"[ERROR] --unrpyc-script 文件不存在: {unrpyc_script}", file=sys.stderr)
        return None, None

    order = {
        "auto": ("rpycdec", "unrpyc"),
        "rpycdec": ("rpycdec",),
        "unrpyc": ("unrpyc",),
    }[args.backend]
    for name in order:
        if name == "rpycdec" and rpycdec_exe:
            return name, rpycdec_exe
        if name == "unrpyc" and unrpyc_script:
            return name, unrpyc_script
    return None, None


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="反编译薄桥接（只调本机已装工具，绝不下载）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="高级参数（-t 翻译替换、--try-harder 反混淆、-p 并发等）请直接运行本机 unrpyc.py。",
    )
    ap.add_argument("project", nargs="?", help="Ren'Py 项目目录（含 game/）或 game 目录")
    ap.add_argument("-c", "--clobber", action="store_true", help="覆盖已存在的 .rpy")
    ap.add_argument("--include-tl", action="store_true", help="同时扫描 tl/ 子目录（cache/、saves/ 始终跳过）")
    ap.add_argument("--backend", choices=("auto", "rpycdec", "unrpyc"), default="auto")
    ap.add_argument("--rpycdec", help="rpycdec 可执行文件路径（默认查 PATH）")
    ap.add_argument("--unrpyc-script", help="本地已有的 unrpyc.py 路径（不代下载）")
    ap.add_argument("--status", action="store_true", help="查看本机可用反编译工具")
    args = ap.parse_args(argv)

    if args.status:
        rp = args.rpycdec or shutil.which("rpycdec")
        us = args.unrpyc_script if (args.unrpyc_script and os.path.isfile(args.unrpyc_script)) else None
        print(f"rpycdec: {rp or '未找到'}")
        print(f"unrpyc.py: {us or '未指定（可用 --unrpyc-script 指定本地文件）'}")
        print("提示：本桥接不下载源码；也可直接用 `rpycdec --help` 走外部 CLI。")
        return 0

    if not args.project:
        ap.error("需要 <项目目录>（或仅查状态加 --status）")

    game_dir = os.path.abspath(args.project)
    if os.path.isdir(os.path.join(game_dir, "game")):
        game_dir = os.path.join(game_dir, "game")
    if not os.path.isdir(game_dir):
        print(f"[ERROR] 找不到目录: {args.project}（需为 game/ 或含 game/ 的项目根）", file=sys.stderr)
        return 2

    backend, target = pick_backend(args)
    if not backend:
        print(INSTALL_HINT, file=sys.stderr)
        return 2

    rpyc_files, skipped = pending_rpyc_files(game_dir, args.clobber, include_tl=args.include_tl)
    if skipped:
        print(f"跳过 {skipped} 个已有同名 .rpy 的文件（覆盖请加 -c）")
    if not rpyc_files:
        print("没有待反编译的 .rpyc 文件")
        return 0

    subcmd = ("decompile",)
    if backend == "rpycdec":
        try:
            subcmd = detect_rpycdec_subcmd(target)
        except RuntimeError as e:
            print(f"[ERROR] {e}\n{INSTALL_HINT}", file=sys.stderr)
            return 2

    print(f"后端: {backend} ({target})，待处理 {len(rpyc_files)} 个文件")
    cmds = build_commands(backend, target, rpyc_files, clobber=args.clobber, rpycdec_subcmd=subcmd)
    for idx, cmd in enumerate(cmds, 1):
        r = subprocess.run(cmd)
        if r.returncode != 0:
            print(f"[ERROR] 第 {idx}/{len(cmds)} 批返回退出码 {r.returncode}，已中止后续批次", file=sys.stderr)
            return 1
    print(f"反编译完成，共处理 {len(rpyc_files)} 个文件（请用目标引擎 lint/启动验证结果）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
