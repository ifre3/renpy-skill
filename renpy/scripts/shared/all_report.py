# -*- coding: utf-8 -*-
"""`all --json` 的聚合层：把各检查器的人类可读输出压成一份机器可读摘要。

## 为什么加这层（2026-12-03）

`all` 一次跑 19 个检查器，每个检查器各说各的格式（`共 N 处` / `未翻 N` /
`== [崩溃] 标签 (N 处) ==` / 自由散文）。消费方是 agent：它本来要把 19 份
报告在上下文里逐份读完，再自己在脑子里汇总——同一件事做两遍，还容易漏。

这层只做三件事，不改任何检查器的输出格式（23 个检查器逐个改不现实，且
会破坏已有测试的快照断言）：

1. **捕获**：门面把子进程 stdout 收下来，同时落盘一份完整日志（原文不丢，
   需要细节时按 `log` 字段去读，不必重跑）。
2. **归一**：用一组窄正则从文本里抽可数指标（问题总数、未翻数、分级计数），
   抽不到就留空——**宁可缺数，不可编数**。
3. **给结论**：ok / issues / crash / error / skip 五态 + `next_actions`。

## 边界

- 这里不放业务判断：什么算问题由各检查器的退出码决定（0=无问题，1=查出问题），
  本层只翻译成可读状态。
- 不解析 ANSI：门面走管道，`isatty()` 为 False，检查器自己就不上色。
"""

import re

#: 检查器输出里可数的几种形态（都来自实测输出，不做泛化猜测）
_RE_ISSUE_TOTAL = re.compile(r"共\s*(\d+)\s*处")
_RE_UNTRANSLATED = re.compile(r"未翻\s*(\d+)")
_RE_COVERED = re.compile(r"已翻\s*(\d+)")
_RE_GROUP = re.compile(r"==\s*\[([^\]]+)\]\s*([^\n(]+?)\((\d+)\s*处\)")
_RE_WARN = re.compile(r"\[WARN\]")
_RE_ERROR = re.compile(r"\[ERROR\]")
_RE_OK = re.compile(r"^\s*OK\b", re.M)
#: 可能是「结论」的行头（检查器收尾用词）。用于挑 headline，不用于判定状态。
_RE_CONCLUSION = re.compile(r"^(共\b|总计|OK\b|✅|❌|⚠️|未发现|全部通过|结果|发现\s*\d)")
_RE_TRACEBACK = re.compile(r"Traceback \(most recent call last\)")

#: 状态常量（消费方按这几个字符串分支，别改成中文）
OK = "ok"
ISSUES = "issues"
CRASH = "crash"
ERROR = "error"
SKIP = "skip"


def parse_output(text):
    """从一份检查器输出里抽指标。

    返回 `{"counts": {...}, "headline": "...", "traceback": bool}`。
    `counts` 只放真的抓到的键：`issue_total` / `untranslated` / `covered` /
    `warn` / `error` / `groups`（分级名 → 条数）。
    """
    counts = {}
    groups = {}

    totals = [int(x) for x in _RE_ISSUE_TOTAL.findall(text)]
    if totals:
        counts["issue_total"] = max(totals)

    un = [int(x) for x in _RE_UNTRANSLATED.findall(text)]
    if un:
        counts["untranslated"] = max(un)

    cov = [int(x) for x in _RE_COVERED.findall(text)]
    if cov:
        counts["covered"] = max(cov)

    n_warn = len(_RE_WARN.findall(text))
    if n_warn:
        counts["warn"] = n_warn
    n_err = len(_RE_ERROR.findall(text))
    if n_err:
        counts["error"] = n_err

    for level, kind, num in _RE_GROUP.findall(text):
        key = level.strip()
        groups[key] = groups.get(key, 0) + int(num)
    if groups:
        counts["groups"] = groups

    return {
        "counts": counts,
        "headline": _headline(text, counts),
        "traceback": bool(_RE_TRACEBACK.search(text)),
    }


def _headline(text, counts):
    """一行结论：优先结论行（共 N 处 / 总计 / OK / ⚠️），其次第一条 WARN/ERROR。

    从末尾往前找——检查器习惯把结论打在报告尾部；取第一条命中的，避免把
    数据行（`Eileen 1 句 裸名 …`）当结论。
    """
    if counts.get("issue_total") is not None:
        line = _line_with(text, _RE_ISSUE_TOTAL)
        if line:
            return line
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for line in reversed(lines):
        if _RE_CONCLUSION.match(line):
            return line
    for line in lines:
        if "[WARN]" in line or "[ERROR]" in line:
            return line
    return lines[-1] if lines else ""


def _line_with(text, pattern):
    for line in text.splitlines():
        if pattern.search(line):
            return line.strip()
    return ""


def status_of(rc, parsed):
    """退出码 + 输出 → 五态之一。

    顺序有讲究：rc==2 且带 traceback 才算崩溃；rc==2 但没 traceback 是参数/
    路径错误（`error`）；rc==1 是「查出了问题」，不是失败。
    """
    if rc == 0:
        return OK
    if rc == 1:
        return ISSUES
    if parsed.get("traceback"):
        return CRASH
    return ERROR


def skip_entry(name, summary, reason=""):
    """跳过项。`counts`/`headline` 留空——别塞假数据。"""
    return {
        "name": name,
        "summary": summary,
        "status": SKIP,
        "reason": reason,
        "exit_code": None,
    }


def build_entry(name, summary, rc, text, log_path=None):
    """跑完一条：解析输出 → 定性 → 组装。解析只做一次。"""
    parsed = parse_output(text)
    status = status_of(rc, parsed)
    entry = {
        "name": name,
        "summary": summary,
        "status": status,
        "exit_code": rc,
        "counts": parsed["counts"],
        "headline": parsed["headline"],
    }
    ev = evidence(text)
    if ev:
        entry["evidence"] = ev
    if log_path:
        entry["log"] = log_path
    return entry


#: 能定位到「文件:行」的行（tlcheck / integrity / typography 等）
_RE_FILELINE = re.compile(r"[\w.\-/\\]+\.(?:rpy|rpyc|csv|json|txt|md|py):\d+")


def evidence(text, limit=3, width=140):
    """从检查器原文里挑最多 limit 条「能定位问题」的短行。

    启发式挑行，**不改判据**：只认带坐标的行（`file.rpy:12:`）、`!!` 打头的
    明细行（auto/button 的 `!! L 4 a.rpy "Hello"`）、`⚠️` 提示行（fontcheck /
    langcheck）、`<-` 来源行（charname）。挑不到就返回空列表——宁可缺，不可编。

    默认档（不带 --verbose）用它把 19 份报告压成「每项最多 3 行」——完整原文
    仍在日志文件里，需要时按 log 字段去读。
    """
    out = []
    seen = set()
    for raw in text.splitlines():
        line = raw.strip()
        if len(line) < 4:
            continue
        if set(line) <= set("=-─ \t"):
            continue
        if line.startswith("--- ") or line.startswith("== ["):
            continue
        if line.startswith("→") or line.startswith("->"):
            continue
        hit = (
            bool(_RE_FILELINE.search(line))
            or line.startswith("!!")
            or line.startswith("[!!]")
            or "⚠" in line
            or " <- " in line
        )
        if not hit:
            continue
        if len(line) > width:
            line = line[:width - 1] + "…"
        if line in seen:
            continue
        seen.add(line)
        out.append(line)
        if len(out) >= limit:
            break
    return out


def summarize(entries):
    """各状态计数 + 是否全绿。"""
    out = {OK: 0, ISSUES: 0, CRASH: 0, ERROR: 0, SKIP: 0}
    for e in entries:
        out[e["status"]] = out.get(e["status"], 0) + 1
    out["total"] = len(entries)
    out["all_green"] = out[ISSUES] == 0 and out[CRASH] == 0 and out[ERROR] == 0
    return out


def next_actions(entries, project, lang, tl_dir, setup_hint=None):
    """下一步可执行的命令，按「先补前提、再看细节」排序。

    只给能直接复制执行的整行命令；不给建议性的散文。
    """
    actions = []
    skipped = [e["name"] for e in entries if e["status"] == SKIP]
    if skipped and not tl_dir:
        actions.append(
            setup_hint
            or f'python setup/setup_i18n.py --path "{project}" --lang {lang}'
        )
    for e in entries:
        if e["status"] == ISSUES:
            actions.append(
                f'python renpy-tools-cli.py {e["name"]} "{project}" -l {lang}'
            )
    for e in entries:
        if e["status"] == CRASH:
            actions.append(
                f'看 {e.get("log", "<日志>")} 的 traceback（{e["name"]} 自身崩了，'
                f"不是项目的问题）"
            )
        elif e["status"] == ERROR:
            actions.append(
                f'python renpy-tools-cli.py {e["name"]} "{project}" -l {lang}  # 先看用法/路径'
            )
    return actions


def build_payload(entries, project=None, lang=None, tl_dir=None,
                  started=None, elapsed=None, log_dir=None, setup_hint=None):
    """最终 JSON 主体。字段顺序固定，方便人读和 diff。"""
    payload = {
        "tool": "renpy-tools",
        "command": "all",
        "project": project,
        "lang": lang,
        "tl_dir": tl_dir,
        "started": started,
        "elapsed_sec": elapsed,
        "log_dir": log_dir,
        "summary": summarize(entries),
        "checks": entries,
    }
    payload["next_actions"] = next_actions(entries, project, lang, tl_dir,
                                           setup_hint=setup_hint)
    return payload


def render_compact(payload):
    """默认档（`all` 不带 --verbose）：只有结论 + 能定位的证据行，不打全部原文。

    过去的默认是「19 份检查原文原样打屏」——最小项目就 12k 字符，agent 还得
    自己从 12k 里找哪几行算结论。现在默认只给：非 ok 项的一行结论 + 最多
    3 条证据行 + 下一步；完整原文在日志目录里（或加 --verbose 当场重放）。
    """
    s = payload["summary"]
    lines = []
    head = []
    if payload.get("lang"):
        head.append(f"lang={payload['lang']}")
    if payload.get("tl_dir"):
        head.append(f"tl={payload['tl_dir']}")
    if head:
        lines.append("ALL 体检  " + "  ".join(head))
    bad = [e for e in payload["checks"] if e["status"] in (ISSUES, CRASH, ERROR)]
    for e in bad:
        bits = [f'[{e["status"]}] {e["name"]:11s}']
        c = e.get("counts") or {}
        if c.get("issue_total") is not None:
            bits.append(f'共 {c["issue_total"]} 处')
        elif c.get("untranslated") is not None:
            bits.append(f'未翻 {c["untranslated"]} 条')
        if e.get("headline"):
            bits.append("— " + e["headline"])
        lines.append(" ".join(bits))
        head_txt = (e.get("headline") or "").strip()
        for ev in e.get("evidence", ()):
            if ev.strip() == head_txt:
                continue          # 已作结论行打过，不重复
            lines.append("    " + ev)
    skipped = [e["name"] for e in payload["checks"] if e["status"] == SKIP]
    if skipped:
        lines.append("[skip] " + ", ".join(skipped))

    lines.append("")
    lines.append(
        "汇总: 通过 {ok} / 有问题 {issues} / 崩溃 {crash} / 错误 {error} / 跳过 {skip}"
        .format(ok=s[OK], issues=s[ISSUES], crash=s[CRASH],
                error=s[ERROR], skip=s[SKIP])
    )
    extra = []
    if s.get("total") is not None:
        extra.append(f"共 {s['total']} 项")
    if payload.get("elapsed_sec") is not None:
        extra.append(f"用时 {payload['elapsed_sec']}s")
    if extra:
        lines[-1] += "（" + " · ".join(extra) + "）"
    if payload.get("log_dir"):
        lines.append(f"完整原文: {payload['log_dir']}/<name>.log（加 -v/--verbose 也可当场打印）")
    else:
        lines.append("完整原文: 加 -v/--verbose 打印每项检查原文")
    if payload["next_actions"]:
        lines.append("下一步:")
        for a in payload["next_actions"]:
            lines.append("  " + a)
    return "\n".join(lines)


def render_text(payload):
    """人看的紧凑汇总（--verbose 模式 / --json 关闭时的结尾块）。"""
    s = payload["summary"]
    lines = ["", "=" * 60, "  汇总", "=" * 60]
    lines.append(
        "  通过 {ok} / 有问题 {issues} / 崩溃 {crash} / 错误 {error} / 跳过 {skip}"
        .format(ok=s[OK], issues=s[ISSUES], crash=s[CRASH],
                error=s[ERROR], skip=s[SKIP])
    )
    bad = [e for e in payload["checks"] if e["status"] in (ISSUES, CRASH, ERROR)]
    for e in bad:
        bits = [f'  [{e["status"]}] {e["name"]}']
        c = e.get("counts") or {}
        if c.get("issue_total") is not None:
            bits.append(f'（共 {c["issue_total"]} 处）')
        elif c.get("untranslated") is not None:
            bits.append(f'（未翻 {c["untranslated"]} 条）')
        if e.get("headline"):
            bits.append("- " + e["headline"])
        lines.append(" ".join(bits))
    if payload.get("log_dir"):
        lines.append(f"  完整日志: {payload['log_dir']}")
    if payload["next_actions"]:
        lines.append("  下一步:")
        for a in payload["next_actions"]:
            lines.append("    " + a)
    return "\n".join(lines)