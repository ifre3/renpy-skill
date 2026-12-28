# -*- coding: utf-8 -*-
"""长流程状态账本（translate / polish / review / creation）的读写工具。

## 为什么要有脚本（2026-12-03）

账本契约（`references/translation_workflow.md` 第 0 节）过去靠模型手写 JSON：
读一遍散文约定 → 自己拼 `done` / `next` / `decisions` → 覆盖写盘。这在跨会话
续跑时是最脆的一环——合并去重全靠脑算，写坏一次就是重复翻一批或跳过一批，
而且每次续跑都要把那段契约重新读进上下文。

本模块把三件事变成确定行为：

1. **写盘原子**：先写 `<名字>.tmp` 再 `os.replace`，并留 `<名字>.bak`。
2. **`done` 去重**：重复推进同一项不会写出两条（幂等，可安全重试）。
3. **结构校验**：`check` 把「字段缺失 / 类型不对 / next 为空」点名，不静默通过。

## 契约（字段名不改，改了旧账本就读不出来）

`flow` / `phase` / `done`[list] / `next`[str] / `decisions`[dict] / `updated`。
文件位置固定为 `<项目根>/.cache/<flow>_state.json`。
"""

import json
import os
import sys
from datetime import date

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: flow → 文件名。各流程账本语义一致（review 为审稿流程），只是文件不同。
LEDGER_FILES = {
    "translate": "translate_state.json",
    "polish": "polish_state.json",
    "creation": "creation_state.json",
    "review": "review_state.json",
}

DEFAULT_FLOW = "translate"

#: 已知阶段，只用于提示（不拦截——用户的流程可能自己编号）
KNOWN_PHASES = {
    "translate": ("T0", "T1", "T2", "T3", "T4", "T5"),
    "polish": ("P0", "P1", "P2", "P3"),
    "creation": ("C0", "C1", "C2", "C3"),
    "review": ("R1", "R2"),
}


class LedgerError(Exception):
    """账本读不了/写不了。门面据此返回 2（错误），不是 1（查出问题）。"""


def ledger_path(project, flow=DEFAULT_FLOW):
    name = LEDGER_FILES.get(flow) or f"{flow}_state.json"
    return os.path.join(project, ".cache", name)


def empty_ledger(flow=DEFAULT_FLOW, phase=None):
    return {
        "flow": flow,
        "phase": phase or (KNOWN_PHASES.get(flow) or ("T0",))[0],
        "done": [],
        "next": "",
        "decisions": {},
        "updated": date.today().isoformat(),
    }


def load(project, flow=DEFAULT_FLOW):
    """读账本；不存在返回 None。JSON 坏了抛 LedgerError（不返回半成品）。"""
    path = ledger_path(project, flow)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        raise LedgerError(f"读不了 {path}: {exc}")
    except ValueError as exc:
        raise LedgerError(
            f"账本不是合法 JSON（{path}）：{exc}。修好它，或用 state init --force 重建"
        )
    if not isinstance(data, dict):
        raise LedgerError(f"账本顶层必须是对象，实际是 {type(data).__name__}：{path}")
    return normalize(data, flow)


def normalize(data, flow=DEFAULT_FLOW):
    """补齐缺省字段、纠正类型，保证返回值可直接用（旧账本也能读）。"""
    out = empty_ledger(flow)
    out.update({k: v for k, v in data.items() if v is not None})
    if not isinstance(out.get("done"), list):
        out["done"] = []
    out["done"] = [str(x).strip() for x in out["done"] if str(x).strip()]
    if not isinstance(out.get("decisions"), dict):
        out["decisions"] = {}
    out["decisions"] = {str(k): str(v) for k, v in out["decisions"].items()}
    if not isinstance(out.get("next"), str):
        out["next"] = str(out.get("next") or "")
    if not isinstance(out.get("phase"), str):
        out["phase"] = str(out.get("phase") or "")
    out.setdefault("flow", flow)
    out.setdefault("updated", "")
    return out


def save(project, data, flow=DEFAULT_FLOW):
    """原子写 + `.bak`。返回落盘路径。"""
    path = ledger_path(project, flow)
    directory = os.path.dirname(path)
    try:
        os.makedirs(directory, exist_ok=True)
    except OSError as exc:
        raise LedgerError(f"建不了目录 {directory}: {exc}")

    if os.path.isfile(path):
        try:
            with open(path, "rb") as src, open(path + ".bak", "wb") as dst:
                dst.write(src.read())
        except OSError as exc:
            # fail-closed：备份不成就别覆盖，账本比这次写入重要
            raise LedgerError(f"写前备份失败，已停止（{path}.bak）：{exc}")

    data = dict(data)
    data["updated"] = date.today().isoformat()
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except OSError as exc:
        try:
            if os.path.isfile(tmp):
                os.remove(tmp)
        except OSError:
            pass
        raise LedgerError(f"写账本失败（{path}）：{exc}")
    return path


def advance(data, done=None, next_step=None, phase=None):
    """推进：追加 done（幂等去重）、更新 next / phase。至少给一项。"""
    done = [str(d).strip() for d in (done or []) if str(d).strip()]
    if not done and next_step is None and phase is None:
        raise LedgerError("advance 至少要给 --done / --next / --phase 之一")
    if done:
        existing = {d.strip() for d in data["done"]}
        for d in done:
            if d not in existing:
                data["done"].append(d)
                existing.add(d)
    if next_step is not None:
        data["next"] = str(next_step)
    if phase is not None:
        data["phase"] = str(phase)
    return data


def decide(data, pairs):
    """落用户决策：`decisions[key]=value`，同一 key 覆盖（用户改主意以新的为准）。"""
    if not pairs:
        raise LedgerError("decide 需要 --set key=value（可重复）或 --key/--value")
    for key, value in pairs:
        key = str(key).strip()
        if not key:
            raise LedgerError("decisions 的 key 不能为空")
        data["decisions"][key] = str(value)
    return data


def validate(data, flow=DEFAULT_FLOW):
    """结构体检，返回问题列表（空 = 健康）。不抛异常，供 `state check` 打印。"""
    problems = []
    if not data.get("flow"):
        problems.append("缺 flow 字段")
    elif data["flow"] != flow:
        problems.append(f'flow 是 {data["flow"]!r}，与 --flow {flow} 不一致')
    if not data.get("phase"):
        problems.append("缺 phase（阶段编号）")
    elif data["phase"] not in KNOWN_PHASES.get(flow, ()):
        problems.append(
            f'phase={data["phase"]!r} 不在 {flow} 的已知阶段 '
            f'{"/".join(KNOWN_PHASES.get(flow, ()))} 内（自定义编号可忽略）'
        )
    if not data.get("next"):
        problems.append("next 为空：续跑时无法知道从哪继续")
    if not data.get("done"):
        problems.append("done 为空：一次都没推进过？")
    if len(set(data.get("done") or [])) != len(data.get("done") or []):
        problems.append("done 里有重复项（旧账本手写留下的）")
    if data.get("updated") in (None, ""):
        problems.append("缺 updated（最后更新时间）")
    return problems


def _line(data, path, exists=True):
    done = " | ".join(data["done"]) if data["done"] else "(空)"
    dec = " | ".join(f"{k}={v}" for k, v in data["decisions"].items()) or "(空)"
    return "\n".join([
        f"path={path}",
        f"exists={'yes' if exists else 'no'}",
        f"flow={data['flow']}  phase={data['phase']}  updated={data['updated']}",
        f"next={data['next'] or '(空)'}",
        f"done({len(data['done'])}): {done}",
        f"decisions({len(data['decisions'])}): {dec}",
    ])


def _parse_kv(items):
    pairs = []
    for item in items or []:
        if "=" not in item:
            raise LedgerError(f"--set 要写成 key=value，收到 {item!r}")
        k, v = item.split("=", 1)
        pairs.append((k, v))
    return pairs


def _emit(data, path, exists, as_json):
    if as_json:
        payload = {"path": path, "exists": exists}
        if exists:
            payload.update(data)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(_line(data, path, exists))


def main(argv=None):
    """`state` 子命令的实现，也被 renpy-tools-cli.py 直接调用。"""
    import argparse

    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(
            "用法: state <show|init|advance|decide|check> <项目目录> [选项]\n"
            "\n"
            "  show     读账本（--json 输出机器可读）\n"
            "  init     建账本（已存在要 --force 才覆盖）\n"
            "  advance  推进：--done 文本（可重复）/ --next 文本 / --phase T2\n"
            "  decide   落用户决策：--set key=value（可重复）\n"
            "  check    结构体检，有问题退出码 1\n"
            "\n"
            "  --flow translate|polish|review|creation   选哪本账（默认 translate）\n"
            "  --json                            机器可读输出\n"
            "\n"
            "账本位置: <项目>/.cache/<flow>_state.json（原子写 + .bak）"
        )
        return 0

    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("action")
    parser.add_argument("project", nargs="?")
    parser.add_argument("--flow", default=DEFAULT_FLOW)
    parser.add_argument("--phase")
    parser.add_argument("--next", dest="next_step")
    parser.add_argument("--done", action="append", default=[])
    parser.add_argument("--set", dest="sets", action="append", default=[])
    parser.add_argument("--key")
    parser.add_argument("--value")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--json", action="store_true")
    try:
        args = parser.parse_args(argv)
    except SystemExit:
        return 2

    action = args.action
    if action in ("-h", "--help"):
        return main([])
    if not args.project:
        print("[ERROR] 缺项目目录：state <action> <项目目录>", file=sys.stderr)
        return 2
    if not os.path.isdir(args.project):
        print(f"[ERROR] 项目目录不存在：{args.project}", file=sys.stderr)
        return 2

    path = ledger_path(args.project, args.flow)
    try:
        data = load(args.project, args.flow)

        if action == "show":
            if data is None:
                _emit(empty_ledger(args.flow), path, False, args.json)
                return 0
            _emit(data, path, True, args.json)
            return 0

        if action == "check":
            if data is None:
                print(f"无账本：{path}", file=sys.stderr)
                return 1
            problems = validate(data, args.flow)
            if args.json:
                print(json.dumps({"path": path, "problems": problems},
                                 ensure_ascii=False, indent=2))
            elif problems:
                for p in problems:
                    print(f"  !! {p}")
            else:
                print("账本结构正常")
            return 1 if problems else 0

        if action == "init":
            if data is not None and not args.force:
                print(f"[ERROR] 账本已存在：{path}（要重建加 --force）", file=sys.stderr)
                return 2
            data = empty_ledger(args.flow, args.phase)
            data["next"] = args.next_step or ""
            saved = save(args.project, data, args.flow)
            _emit(data, saved, True, args.json)
            return 0

        if action == "advance":
            if data is None:
                data = empty_ledger(args.flow, args.phase)
            data = advance(data, args.done, args.next_step, args.phase)
            saved = save(args.project, data, args.flow)
            _emit(data, saved, True, args.json)
            return 0

        if action == "decide":
            pairs = _parse_kv(args.sets)
            if args.key:
                pairs.append((args.key, args.value or ""))
            if data is None:
                data = empty_ledger(args.flow)
            data = decide(data, pairs)
            saved = save(args.project, data, args.flow)
            _emit(data, saved, True, args.json)
            return 0

        print(f"[ERROR] 未知 action: {action}（可用 show/init/advance/decide/check）",
              file=sys.stderr)
        return 2
    except LedgerError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())