# -*- coding: utf-8 -*-
"""使用反馈的单一落地：写一条、汇总、体检。

为什么需要（2026-12-12）
------------------------
这套 skill 的读者只有 AI，而 AI 每次会话都是新的：它不会记得上周在哪踩过坑。
没有反馈通道时，同一个失效模式会被反复踩——「工具说全绿其实漏了 C 项」
「照文档做了但命令参数已改」这类事，只能等下一次真人发现。

所以通道要满足三条：
1. **写一条比查文档便宜**：一条命令 + 四个参数，不要求写报告；
2. **机器可读**：JSONL，一行一条，追加不改既有行（并发也不会互相覆盖）；
3. **可聚合**：按 kind×tool 统计，高频项就是下一批该修的东西。

刻意不做：自动提交、自动建 issue、自动改文档。反馈是**线索**不是结论——
攒够同类才值得动代码，单条只作为下一次排查的起点。

写入路径：``renpy/feedback/feedback.jsonl``（随 skill 分发，属于工具知识，
不是项目数据）。用 ``RENPY_FEEDBACK_DIR`` 可指向临时目录（测试用）。
"""

import datetime
import io
import json
import os
import re
import sys

TOOLS_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # scripts/
SKILL_ROOT = os.path.dirname(TOOLS_DIR)                                   # renpy/

#: 类型必须在一个固定枚举里，否则统计失去意义。新增类型要同时改这里和 README。
KINDS = {
    "misjudge": "判错：报了不存在的问题，或把有问题说成全绿",
    "miss": "漏判：该报的没报（如 C 类外部依赖、空译文）",
    "doc-drift": "文档与行为不一致：照文档做会失败或做错",
    "false-step": "流程本身要绕/跑不通：命令、参数、入口找不到",
    "gotcha": "新发现的引擎或作品陷阱：应补进 references",
}

MAX_LEN = {"symptom": 200, "evidence": 300, "fix": 300}
_REQUIRED = ("ts", "kind", "tool", "symptom")
_FIELDS = set(_REQUIRED) | {"evidence", "fix"}
_TOOL_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,60}$")

#: 不许进反馈：本机路径与联系方式属于环境细节，对下一个读者没有价值且会泄漏。
_PRIVACY = (
    (re.compile(r"[A-Za-z]:[\\/]"), "Windows 绝对路径"),
    (re.compile(r"\\[A-Za-z\\]"), "UNC/反斜杠路径"),
    (re.compile(r"(?<![\w.])/(?:home|Users|root)/"), "Unix 家目录路径"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "邮箱"),
)
_UNSAFE_CHARS = re.compile(r"[\x00-\x1f]")


def dir_path():
    return os.environ.get("RENPY_FEEDBACK_DIR") or os.path.join(SKILL_ROOT, "feedback")


def file_path():
    return os.path.join(dir_path(), "feedback.jsonl")


# ── 写 ──────────────────────────────────────────────────────
def validate(entry):
    """返回问题列表；空列表 = 可以入库。字段白名单 + 长度 + 隐私三道闸。"""
    issues = []
    unknown = sorted(set(entry) - _FIELDS)
    if unknown:
        issues.append("未知字段: %s（只收 %s）" % (unknown, sorted(_FIELDS)))
    for key in _REQUIRED:
        if not str(entry.get(key) or "").strip():
            issues.append("缺必填字段: %s" % key)
    if entry.get("kind") and entry["kind"] not in KINDS:
        issues.append("kind 非法: %r（可选 %s）" % (entry["kind"], sorted(KINDS)))
    if entry.get("tool") and not _TOOL_RE.match(str(entry["tool"])):
        issues.append("tool 非法: %r（子命令名或脚本名，字母数字）" % entry["tool"])
    for key, limit in MAX_LEN.items():
        text = str(entry.get(key) or "")
        if len(text) > limit:
            issues.append("%s 超长 %d > %d" % (key, len(text), limit))
        if _UNSAFE_CHARS.search(text):
            issues.append("%s 含控制字符" % key)
        for pat, label in _PRIVACY:
            if pat.search(text):
                issues.append("%s 含%s——只写模式，不写路径/联系方式" % (key, label))
    return issues


def add(kind, tool, symptom, evidence="", fix=""):
    """校验并追加一条。返回 (ok, message)；不合法一律不写（fail-closed）。"""
    entry = {
        "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "kind": kind,
        "tool": tool,
        "symptom": symptom.strip(),
    }
    if evidence.strip():
        entry["evidence"] = evidence.strip()
    if fix.strip():
        entry["fix"] = fix.strip()

    issues = validate(entry)
    if issues:
        return False, "\n".join("  - " + s for s in issues)

    path = file_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    line = json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n"
    # O_APPEND + 单次写：一行不超 PIPE_BUF 时不会与并发写入交错
    with io.open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())
    return True, "已记录：%s / %s" % (kind, tool)


# ── 读 ──────────────────────────────────────────────────────
def entries():
    """返回 (合法条目列表, [(行号, 原文, 问题)])。坏行不让整个文件失效。"""
    path = file_path()
    if not os.path.isfile(path):
        return [], []
    good, bad = [], []
    with io.open(path, encoding="utf-8-sig", errors="replace") as fh:
        for no, raw in enumerate(fh, 1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                item = json.loads(raw)
            except ValueError as exc:
                bad.append((no, raw, "JSON 解析失败: %s" % exc))
                continue
            if not isinstance(item, dict):
                bad.append((no, raw, "不是对象"))
                continue
            issues = validate(item)
            if issues:
                bad.append((no, raw, "; ".join(issues)))
            else:
                good.append(item)
    return good, bad


def check():
    """仓库体检：坏行 + 重复（同 kind/tool/症状三条内不动手术，只报）。"""
    good, bad = entries()
    issues = ["第 %d 行: %s（%s）" % (no, why, raw[:120]) for no, raw, why in bad]

    seen = {}
    for item in good:
        key = (item["kind"], item["tool"], item["symptom"])
        seen[key] = seen.get(key, 0) + 1
    for (kind, tool, symptom), n in sorted(seen.items()):
        if n > 1:
            issues.append("重复 %d 次: %s/%s — %s" % (n, kind, tool, symptom))
    return issues, len(good)


def stats():
    good, _ = entries()
    by_kind, by_tool, by_pair = {}, {}, {}
    for item in good:
        by_kind[item["kind"]] = by_kind.get(item["kind"], 0) + 1
        by_tool[item["tool"]] = by_tool.get(item["tool"], 0) + 1
        pair = (item["tool"], item["kind"])
        by_pair[pair] = by_pair.get(pair, 0) + 1
    hot = sorted((p for p in by_pair.items() if p[1] >= 2),
                 key=lambda p: (-p[1], p[0]))
    return {
        "total": len(good),
        "by_kind": by_kind,
        "by_tool": by_tool,
        "hot": ["%s/%s ×%d" % (tool, kind, n) for (tool, kind), n in hot],
    }


# ── CLI ─────────────────────────────────────────────────────
def _fmt(item, index=None):
    head = "%s [%s] %s" % (item["ts"][:10], item["kind"], item["tool"])
    if index is not None:
        head = "#%d %s" % (index, head)
    out = ["- " + head + " — " + item["symptom"]]
    if item.get("evidence"):
        out.append("    证据: " + item["evidence"])
    if item.get("fix"):
        out.append("    修法: " + item["fix"])
    return "\n".join(out)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print("feedback — 使用反馈通道（一行一条，随 skill 分发）")
        print()
        print("  feedback add --kind K --tool T --symptom S [--evidence E] [--fix F] [--dry-run]")
        print("  feedback list [--tail N] [--kind K] [--tool T] [--json]")
        print("  feedback stats [--json]")
        print("  feedback check            # 坏行/重复体检，退出码 1 = 有问题")
        print()
        print("kind: " + " / ".join(sorted(KINDS)))
        print("写之前先看 stats：同类已有 2 条说明是系统性问题，不是偶发。")
        return 0

    sub, rest = argv[0], argv[1:]

    if sub == "add":
        opts = {"kind": "", "tool": "", "symptom": "", "evidence": "", "fix": ""}
        dry = False
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--dry-run":
                dry = True
                i += 1
                continue
            if a.startswith("--") and a[2:] in opts and i + 1 < len(rest):
                opts[a[2:]] = rest[i + 1]
                i += 2
                continue
            print("无法识别的参数: %s" % a)
            return 2
        if dry:
            probe = dict(opts, ts=datetime.datetime.now().isoformat(timespec="seconds"))
            issues = validate(probe)
            print("检查通过（未写入）" if not issues else "\n".join(issues))
            return 0 if not issues else 1
        ok, msg = add(**opts)
        print(("[OK] " if ok else "[REJECT] ") + msg)
        return 0 if ok else 1

    if sub == "list":
        tail, kind, tool, as_json = 10, None, None, False
        i = 0
        while i < len(rest):
            a = rest[i]
            if a == "--json":
                as_json = True
                i += 1
            elif a == "--tail" and i + 1 < len(rest):
                tail = int(rest[i + 1])
                i += 2
            elif a == "--kind" and i + 1 < len(rest):
                kind = rest[i + 1]
                i += 2
            elif a == "--tool" and i + 1 < len(rest):
                tool = rest[i + 1]
                i += 2
            else:
                print("无法识别的参数: %s" % a)
                return 2
        good, bad = entries()
        rows = [r for r in good
                if (kind is None or r["kind"] == kind)
                and (tool is None or r["tool"] == tool)]
        shown = rows[-tail:] if tail > 0 else rows
        if as_json:
            print(json.dumps({"total": len(rows), "entries": shown,
                              "bad_lines": len(bad)}, ensure_ascii=False, indent=2))
            return 0
        if not shown:
            print("（没有反馈记录；路径 %s）" % file_path())
            return 0
        print("%d 条匹配，显示最后 %d 条：" % (len(rows), len(shown)))
        for n, item in enumerate(shown, len(rows) - len(shown) + 1):
            print(_fmt(item, n))
        if bad:
            print("\n[WARN] %d 行不合法，跑 `feedback check` 看明细" % len(bad))
        return 0

    if sub == "stats":
        data = stats()
        if "--json" in rest:
            print(json.dumps(data, ensure_ascii=False, indent=2))
            return 0
        if not data["total"]:
            print("（暂无反馈）")
            return 0
        print("反馈 %d 条" % data["total"])
        print("按类型: " + " / ".join("%s %d" % (k, v) for k, v in sorted(data["by_kind"].items())))
        print("按工具: " + " / ".join("%s %d" % (k, v) for k, v in sorted(data["by_tool"].items())))
        if data["hot"]:
            print("高频（≥2 次，优先修）: " + "; ".join(data["hot"]))
        return 0

    if sub == "check":
        issues, total = check()
        if issues:
            print("[FAIL] %d 个问题（合法条目 %d）" % (len(issues), total))
            for s in issues:
                print("  - " + s)
            return 1
        print("[OK] 反馈文件合法（%d 条）" % total)
        return 0

    print("未知子命令: %s（add / list / stats / check）" % sub)
    return 2


if __name__ == "__main__":
    sys.exit(main())