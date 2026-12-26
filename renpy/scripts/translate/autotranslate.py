#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
autotranslate.py — Ren'Py TL 增量批量翻译工具（纯文本管线）

模型只输出一句一行的纯译文；脚本负责变量/转义占位还原、行对齐（不齐自动二分
拆小批）、格式校验与回填。{i}、{size=...} 等 {...} 格式标签原样发给模型，不拆占位；
术语表不预替换进原文，只在本批原文命中时把译名对照附在 system 提示里。

能力一览:
    - 增量: 默认只翻译空条目；--skip-same 包含原文=译文；--retranslate 重翻已有非空旧译文
    - 批量: 按字符数分批（默认 ~500 字符/批），不截断句子；默认请求带 reasoning_effort=none 关思考
    - 断点续传: 缓存进度，中断后再次运行从未完成处继续；--retry {failed,warn,all} 重跑
    - 标签处理: {...} 标签原样发给模型；[...] 变量和 \n、\" 转义用 {{P1}} 占位保护并容错还原
    - 标签校验: 译文回填前检查格式标记数量、完整性和标签嵌套，不过落 warn（不做反馈重译）；
      \" 译成中文弯引号“...”不算丢转义；模型多吐的陌生 {{Pn}} 占位自动剔除
    - 术语按批提示: --glossary 加载扁平 JSON（{原词: 译名 或 "保留原文"}），本批原文命中哪些词才在提示里附哪些对照
    - 安全: 原子写入 + 强制 .bak 备份 + 原文/行号/角色三重匹配
    - 限速: 429 自动退避重试
    - 回填: apply [--overwrite] 写回缓存译文；apply --input / --overwrite 从 JSON 文件回填

用法:
    python autotranslate.py scan      <tl_dir> [--dry-run] [--skip-same]
    python autotranslate.py translate <tl_dir> [--api-url URL] [--api-key KEY]
                                     [--model NAME] [--max-chars N] [--skip-same]
                                     [--retranslate] [--retry {failed,warn,all}]
    python autotranslate.py apply     <tl_dir> [--dry-run] [--overwrite]
    python autotranslate.py apply     <tl_dir> --input translations.json --overwrite
    python autotranslate.py status    <tl_dir>

复用模块:
    - check_untranslated.py: scan_file / collect_rpy_files / has_real_text
    - shared/backup.py: atomic_write_text
"""

import argparse
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from functools import lru_cache

# UTF-8 输出（Windows 终端兼容）
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# 让本脚本能 import 同目录和上级目录的模块
_HERE = os.path.dirname(os.path.abspath(__file__))
_TOOLS = os.path.dirname(_HERE)
_BACKUP_DIR = os.path.join(_TOOLS, "shared")
_CHECKS_DIR = os.path.join(_TOOLS, "checks")
for p in (_HERE, _TOOLS, _BACKUP_DIR, _CHECKS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from check_untranslated import scan_file, collect_rpy_files, has_real_text  # noqa: E402
from backup import atomic_write_text  # noqa: E402
from lang_names import TLDirError, resolve_language, resolve_tl_context  # noqa: E402
from rpy_syntax import (  # noqa: E402
    OPTIONAL_EMPHASIS_TAG_NAMES,
    encode_rpy_string_content,
    is_optional_text_tag,
    iter_bracket_spans,
    parse_new_line,
    parse_old_line,
    parse_original_comment,
    parse_translation_line,
    replace_literal_content as replace_rpy_literal_content,
)
from plain_text import (  # noqa: E402
    append_term_hints,
    build_plain_system_prompt,
    match_batch_terms,
    normalize_placeholders,
    parse_plain_response,
)


# ============================================================================
# 配置
# ============================================================================

DEFAULT_CONFIG = {
    # 不内置任何服务端点：用 --api-url 参数或环境变量 RENPY_TRANSLATE_API_URL
    # 指定 OpenAI 兼容端点。密钥绝不写入源码，优先 RENPY_TRANSLATE_API_KEY。
    "api_url": os.environ.get("RENPY_TRANSLATE_API_URL", ""),
    "api_key": os.environ.get("RENPY_TRANSLATE_API_KEY"),
    "model": "auto",
    "source_language": os.environ.get("RENPY_TRANSLATE_SOURCE_LANGUAGE", "English"),
    "target_language": os.environ.get(
        "RENPY_TRANSLATE_TARGET_LANGUAGE", "Simplified Chinese"
    ),
    "batch_chars": 500,  # 每批约 N 字符（纯文本模式下控制单行批规模，降低错行率）
    "batch_interval_sec": 0.5,  # 串行时批与批之间的间隔（并发模式不 sleep）
    "request_timeout": 120,
    "max_retries": 2,
    "temperature": 0.2,
    "reasoning_effort": os.environ.get("RENPY_TRANSLATE_REASONING_EFFORT", "none"),
}


def load_config(args=None):
    """返回配置，优先用命令行参数覆盖默认值。"""
    cfg = dict(DEFAULT_CONFIG)
    if args is not None:
        if getattr(args, "api_url", None):
            cfg["api_url"] = args.api_url
        if getattr(args, "api_key", None):
            cfg["api_key"] = args.api_key
        if getattr(args, "model", None):
            cfg["model"] = args.model
        if getattr(args, "max_chars", None):
            cfg["batch_chars"] = args.max_chars
        if getattr(args, "temperature", None) is not None:
            cfg["temperature"] = args.temperature
        if getattr(args, "glossary", None):
            cfg["glossary_path"] = args.glossary
        if getattr(args, "source_language", None):
            cfg["source_language"] = resolve_language(args.source_language)
        if getattr(args, "target_language", None):
            cfg["target_language"] = resolve_language(args.target_language)
    return cfg


# ============================================================================
# 术语表预替换
# ============================================================================


def load_glossary(glossary_path):
    """加载术语表 JSON，返回 {en_name: zh_name} 字典。

    支持两种格式:
      1. {"Tomori": "灯里", ...}          — 直接映射
      2. [{"en": "Tomori", "zh": "灯里"}, ...] — 列表格式
    """
    if not glossary_path or not os.path.isfile(glossary_path):
        return {}
    with open(glossary_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        return {k: v for k, v in data.items() if k and v}
    if isinstance(data, list):
        result = {}
        for item in data:
            if isinstance(item, dict):
                en = item.get("en") or item.get("english") or item.get("original")
                zh = item.get("zh") or item.get("chinese") or item.get("translation")
                if en and zh:
                    result[en] = zh
        return result
    return {}


def apply_glossary(text, glossary):
    """工具函数：在文本中把人名替换为标准中文译名（机翻主流程不调用，仅保留备用）。

    使用 \b 单词边界 + 精确匹配，不误伤子串。
    例如 "Tomori" 不会匹配 "Tomorin"，"Li" 不会匹配 "Like"。
    """
    if not glossary:
        return text
    for en_name, zh_name in glossary.items():
        pattern = _term_word_re(en_name)
        text = pattern.sub(lambda _m, z=zh_name: z, text)
    return text


@lru_cache(maxsize=8192)
def _term_word_re(en_name):
    """与 apply_glossary 同口径的词边界正则（带缓存，参考 AiNiee 正则缓存做法）。"""
    return re.compile(r"\b" + re.escape(en_name) + r"\b")


def term_review_notes(orig, trans, glossary):
    """术语复核提示：原文命中术语、译文未见定译名时返回提示列表（空表返回 []）。

    借鉴 AiNiee 术语检查器（terminology_checker）：只报告「原文有 src、译文未见 dst」，
    不据此自动判 warn 重译——中文里把人名省略成「他/她/你」是合理表达，硬重译会误伤。
    与 apply_glossary 共用词边界正则与大小写口径；匹配正则做 lru_cache 缓存。
    """
    notes = []
    if not glossary or not orig or not trans:
        return notes
    for src, dst in glossary.items():
        if not src or not dst or not _term_word_re(src).search(orig):
            continue
        if dst in ("保留原文", "保留原样", "keep", "keep original"):
            if src not in trans:
                notes.append(f'"{src}"（应保留原文）')
        elif dst not in trans:
            notes.append(f'"{src}"→"{dst}"')
    return notes


# ============================================================================
# 缓存
# ============================================================================

CACHE_FILENAME = ".autotranslate_cache.json"


def cache_path(tl_dir):
    return os.path.join(tl_dir, CACHE_FILENAME)


def load_cache(tl_dir):
    """加载翻译缓存。不存在或损坏时返回空骨架。"""
    path = cache_path(tl_dir)
    skeleton = {"tl_dir": os.path.abspath(tl_dir), "entries": []}
    if not os.path.isfile(path):
        return skeleton
    try:
        with open(path, "r", encoding="utf-8-sig") as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        return skeleton
    if not isinstance(data, dict) or not isinstance(data.get("entries", []), list):
        return skeleton
    data.setdefault("tl_dir", os.path.abspath(tl_dir))
    data["entries"] = [entry for entry in data["entries"] if isinstance(entry, dict)]
    return data


def save_cache(tl_dir, cache):
    """原子写缓存，避免进程中断留下半个 JSON。"""
    path = cache_path(tl_dir)
    cache["tl_dir"] = os.path.abspath(tl_dir)
    payload = json.dumps(cache, ensure_ascii=False, indent=2)
    atomic_write_text(path, payload, encoding="utf-8")


def entry_key(entry):
    """缓存身份包含原文，防止源文件变化后误用旧行号缓存。"""
    return (
        entry.get("file"),
        entry.get("line"),
        entry.get("type"),
        entry.get("char", ""),
        entry.get("orig", ""),
    )


def reuse_cache_entry(entry):
    """缓存条目能否直接复用（status done/warn 且不是坏条目）。

    - status=done 但校验不过（标签/变量丢了、空译文）→ 不复用，丢回待翻译重翻：
      旧版校验器或手改缓存留下的坏条目，下次 translate 自愈。
    - status=warn 是「重译后仍不合格」的刻意保留，不在本函数翻案。
    """
    status = entry.get("status")
    if status not in ("done", "warn"):
        return False
    if status == "done":
        trans = entry.get("trans")
        if not isinstance(trans, str) or not trans.strip():
            return False
        if validate_translation(entry.get("orig", ""), trans):
            return False
    return True


# ============================================================================
# 扫描（复用 check_untranslated）
# ============================================================================


def collect_pending(tl_dir, skip_same=False):
    """扫描所有 .rpy，返回待翻译条目列表。

    每条: {"file": 相对路径, "line": 行号, "type": tb/on/cd, "orig": 原文}
    skip_same=False (默认): 只收空译文 new ""
    skip_same=True: 也收原文=译文的条目
    """
    rpy_files = collect_rpy_files(tl_dir)
    pending = []
    for rpy in rpy_files:
        items = scan_file(rpy, strict=not skip_same)
        if not items:
            continue
        rel = os.path.relpath(rpy, tl_dir).replace(os.sep, "/")
        for it in items:
            orig = it["orig"]
            if not has_real_text(orig):
                continue
            # strict=True 只返回 empty；strict=False 返回 empty + same
            # skip_same=True 时 strict=False，两者都收
            # skip_same=False 时 strict=True，只收 empty
            entry = {
                "file": rel,
                "line": it["line"],
                "type": it["type"],
                "orig": orig,
            }
            if it["type"] == "cd":
                entry["char"] = it.get("char", "")
            pending.append(entry)
    return pending


def collect_retranslate(tl_dir):
    """收集全部含真实文本的台词与 strings old/new 条目（含已有非空旧译文）。

    供 `translate --retranslate` 重翻质量差的旧译文（如整包已有机翻草稿）；
    条目结构与锚点与 `find_target_line(allow_nonempty=True)` 完全对齐。
    """
    entries = []
    for rpy in collect_rpy_files(tl_dir):
        lines, _ = read_text_lines(rpy)
        rel = os.path.relpath(rpy, tl_dir).replace(os.sep, "/")
        for i, line in enumerate(lines):
            lineno = i + 1
            old = parse_old_line(line)
            if old is not None:
                if has_real_text(old.value):
                    entries.append({
                        "file": rel, "line": lineno, "type": "on", "orig": old.value,
                    })
                continue
            src = parse_original_comment(line)
            if src is not None and has_real_text(src[0].value):
                speaker = src[1] or ""
                e = {
                    "file": rel,
                    "line": lineno,
                    "type": "cd" if speaker else "tb",
                    "orig": src[0].value,
                }
                if speaker:
                    e["char"] = speaker
                entries.append(e)
    return entries


# ============================================================================
# 分批
# ============================================================================


def make_batches(entries, max_chars):
    """按字符数累加分批，返回 [[entry,...], ...]。

    单条超过 max_chars 时单独成批（不切割原文）。
    """
    batches = []
    cur = []
    cur_chars = 0
    for e in entries:
        n = len(e["orig"])
        if cur and cur_chars + n > max_chars:
            batches.append(cur)
            cur, cur_chars = [], 0
        cur.append(e)
        cur_chars += n
    if cur:
        batches.append(cur)
    return batches


# ============================================================================
# Ren'Py 格式处理 —— {...} 标签原样给模型，只把变量和转义换成 {{Pn}} 占位
# ============================================================================
# 为什么不保护 {i}...{/i}：实测拆成 {{P1}}...{{P2}} 后，模型会先把强调词翻进中文
# 主句、再把两个占位符丢到句尾乱填内容，而数量校验看不出来；原样发 {...} 标签模型更认识。
# 变量 [c_mc_name!t] 隐藏 !t 标志防模型改写；\n 转义若原样给可能被展开成真换行搞乱行对齐。

# 校验器 _format_spans 用的完整 token 扫描（{...} 标签 + [...] 变量 + 转义），保持不变。
_PROTECT_RE = re.compile(
    r"\{\{P\d+\}\}"
    r"|\\(?:[^\r\n]|$)"
    r"|\[\["
    r"|\{\{(?=[^{])"
    r"|(?<!\{)\{(?!\{)[^}\n]+\}(?!\})"
    r"|(?<!\[)\[[a-zA-Z_][a-zA-Z0-9_]*(?:![A-Za-z]+)?\](?!\])"
)


def _format_spans(text):
    """返回所有格式标记片段的非重叠半开区间（供 validate_translation 使用）。"""
    spans = {(match.start(), match.end()) for match in _PROTECT_RE.finditer(text or "")}
    spans.update(iter_bracket_spans(text or ""))

    merged = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


_CURLY_TAG_RE = re.compile(r"(?<!\{)\{(?!\{)[^}\n]+\}(?!\})")
_DBL_BRACE_LITERAL_RE = re.compile(r"\{\{[^{}\n]*\}\}")
_VAR_OR_ESC_RE = re.compile(r"\\(?:[^\r\n]|$)|\[\[")


def _placeholder_spans(text):
    """送模型前需要换成 {{Pn}} 的区间：仅 [...] 变量、反斜杠转义、[[ / {{...}} 字面转义。"""
    text = text or ""
    spans = set(iter_bracket_spans(text))
    dbl_lits = [m.span() for m in _DBL_BRACE_LITERAL_RE.finditer(text)]
    spans.update(dbl_lits)

    # 把 {...} 标签与 {{...}} 字面块抹成空格（保持下标不变），避免标签参数里的
    # 反斜杠或 [url]（如 {font=C:\a.ttf}、{a=[url]}）被单独拆出破坏标签。
    chars = list(text)
    for m in _CURLY_TAG_RE.finditer(text):
        for i in range(m.start(), m.end()):
            chars[i] = " "
    for start, end in dbl_lits:
        for i in range(start, end):
            chars[i] = " "
    masked = "".join(chars)
    for m in _VAR_OR_ESC_RE.finditer(masked):
        spans.add((m.start(), m.end()))

    merged = []
    for start, end in sorted(spans):
        if merged and start < merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def protect_rpy_tags(text):
    """把变量和转义替换为 {{Pn}} 占位词；{...} 格式标签原样保留在正文中。

    返回 (protected_text, placeholder_map)。
    同一变量/转义字符串在同一条内始终映射到同一编号。
    """
    placeholder_map = {}
    reverse_map = {}
    counter = [0]

    def register(original):
        if original in reverse_map:
            return "{{" + reverse_map[original] + "}}"
        counter[0] += 1
        placeholder = "P" + str(counter[0])
        placeholder_map[placeholder] = original
        reverse_map[original] = placeholder
        return "{{" + placeholder + "}}"

    chunks = []
    cursor = 0
    for start, end in _placeholder_spans(text):
        chunks.append(text[cursor:start])
        chunks.append(register(text[start:end]))
        cursor = end
    chunks.append(text[cursor:])
    return "".join(chunks), placeholder_map


def restore_rpy_tags(text, placeholder_map):
    """将 {{Pn}} 占位词还原为原始 Ren'Py 标签。"""
    for p, original in placeholder_map.items():
        text = text.replace("{{" + p + "}}", original)
    return text


# ============================================================================
# API 调用
# ============================================================================


class ApiHttpError(Exception):
    """OpenAI 兼容接口返回非 2xx HTTP 状态码。"""

    def __init__(self, status_code, body=""):
        self.status_code = status_code
        self.body = body or ""
        super().__init__(f"HTTP {status_code}" + (f": {self.body}" if self.body else ""))


class ApiNetworkError(Exception):
    """网络连接、超时或响应传输中断。"""


def call_api(cfg, system_prompt, user_content):
    """调用 OpenAI 格式的 chat/completions（标准库 urllib，零第三方依赖），返回 assistant 文本。

    失败抛 ApiHttpError / ApiNetworkError / ValueError / KeyError，重试由外层处理。
    """
    payload = {
        "model": cfg["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_content},
        ],
        "temperature": cfg["temperature"],
    }
    # 默认关闭思考链：纯文本短翻译不需要 reasoning，开着只会拖慢甚至吃光 token 留白正文。
    # 若服务端（部分云端 API）不识别该参数，下方收到 400 自动去掉重试一次。
    if cfg.get("reasoning_effort", "none"):
        payload["reasoning_effort"] = cfg.get("reasoning_effort", "none")
    headers = {"Content-Type": "application/json"}
    if cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {cfg['api_key']}"

    def _post(body):
        req = urllib.request.Request(
            cfg["api_url"],
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        return urllib.request.urlopen(req, timeout=cfg.get("request_timeout", 120))

    try:
        try:
            with _post(payload) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")[:400]
            except Exception:
                pass
            if (exc.code == 400 and "reasoning_effort" in payload
                    and "reasoning" in body.lower()):
                payload.pop("reasoning_effort", None)
                with _post(payload) as resp:
                    raw = resp.read().decode("utf-8", errors="replace")
            else:
                raise ApiHttpError(exc.code, body[:200]) from exc
    except urllib.error.HTTPError as exc:
        raise ApiHttpError(exc.code, "") from exc
    except (OSError, http.client.HTTPException) as exc:
        raise ApiNetworkError(f"{type(exc).__name__}: {str(exc)[:160]}") from exc

    obj = json.loads(raw)
    return obj["choices"][0]["message"]["content"]


# ============================================================================
# API 重试（HTTP 退避）
# ============================================================================


def call_api_with_retry(cfg, system_prompt, user_content, max_retries=None):
    """单条调用的 HTTP 退避重试，返回 assistant 文本。

    失败抛最后一次异常。批级流程的失败语义是「整批标记 failed」，与这里
    「单条重译失败就保留上一版」不同，所以不复用批内那套内联循环。
    """
    retries = cfg["max_retries"] if max_retries is None else max_retries
    last_error = None
    for attempt in range(retries + 1):
        try:
            return call_api(cfg, system_prompt, user_content)
        except ApiHttpError as exc:
            last_error = exc
            status = exc.status_code
            if status == 429:
                time.sleep(5 * (attempt + 1))
                continue
            if (
                status is not None
                and 400 <= status < 500
                and status
                not in (
                    408,
                    409,
                    425,
                )
            ):
                raise
            time.sleep(2**attempt)
        except (ApiNetworkError, ValueError, KeyError) as exc:
            last_error = exc
            time.sleep(2**attempt)
    if last_error is not None:
        raise last_error
    raise RuntimeError("call_api_with_retry: 重试预算耗尽且无异常记录")


def _format_tokens(text):
    """提取必须原样保留的标签、变量和转义序列。"""
    text = text or ""
    return [text[start:end] for start, end in _format_spans(text)]


_VARIABLE_TOKEN_RE = re.compile(r"^\[(.+)\]$")
_VARIABLE_FLAG_RE = re.compile(r"^(.*?)(!+[A-Za-z]+)$")


def tags_in_text(text):
    """提取文本中的 Ren'Py 格式标记，返回集合（兼容旧 API）。"""
    return set(_format_tokens(text))


# 成对标签：开标签 -> 闭标签
PAIRED_TAGS = {
    "alpha": "/alpha",
    "alt": "/alt",
    "art": "/art",
    "axis": "/axis",
    "instance": "/instance",
    "feature": "/feature",
    "b": "/b",
    "i": "/i",
    "u": "/u",
    "a": "/a",
    "plain": "/plain",
    "font": "/font",
    "color": "/color",
    "outlinecolor": "/outlinecolor",
    "size": "/size",
    "noalt": "/noalt",
    "s": "/s",
    "shader": "/shader",
    "rt": "/rt",
    "rb": "/rb",
    "k": "/k",
    "cps": "/cps",
}


def _unbalanced_paired_tags(text):
    stack = []
    errors = []
    token_re = re.compile(r"\{(/?)([a-zA-Z]+)(?:=[^}]*)?\}")
    for match in token_re.finditer(text or ""):
        closing, name = match.group(1), match.group(2)
        if name not in PAIRED_TAGS:
            continue
        expected_close = PAIRED_TAGS.get(name)
        if not closing and expected_close:
            stack.append(name)
        elif closing:
            close_name = closing + name
            if not stack:
                errors.append(f"多余闭标签 {{{close_name}}}")
            elif stack[-1] != name:
                errors.append(f"嵌套错误: 期望 {{/{stack[-1]}}}，实际 {{{close_name}}}")
                if name in stack:
                    while stack and stack[-1] != name:
                        stack.pop()
                    if stack:
                        stack.pop()
            else:
                stack.pop()
    if stack:
        errors.append("未闭合标签: " + ", ".join("{" + name + "}" for name in stack))
    return errors


def validate_translation(orig, trans):
    """校验译文变量、核心标签、转义及标签闭合嵌套结构。

    次要标签（节奏 {w}/{nw}/{p}/{clear}、斜体 {i}）允许舍弃或增减；
    {s} 删除线（删改语义）、{color}/{font}/{size}/{a} 等仍严格守恒。
    """
    issues = []
    if trans is None:
        return ["译文为空（解析失败）"]
    if not trans.strip():
        return ["译文为空字符串"]

    # 真实换行检查：Ren'Py 字符串不支持跨行，AI 把原文的 \n 转义"贴心"
    # 展开成真实换行是最常见违规形态。原文本身含换行（多行模板）时译文
    # 同形不算违规；写盘时 escape_for_rpy 会把真实换行安全转回 \n。
    if ("\n" in trans or "\r" in trans) and "\n" not in orig and "\r" not in orig:
        issues.append(
            "译文包含原文没有的真实换行——请把换行写成 \\n 转义"
            "（反斜杠+n 两字符），与原文的 \\n 位置一一对应"
        )

    orig_tokens = _format_tokens(orig)
    trans_tokens = _format_tokens(trans)
    orig_vars = []
    trans_vars = []
    orig_other = Counter()
    trans_other = Counter()
    for token in orig_tokens:
        match = _VARIABLE_TOKEN_RE.fullmatch(token)
        if match:
            content = match.group(1)
            flag_match = _VARIABLE_FLAG_RE.match(content)
            if flag_match:
                orig_vars.append((flag_match.group(1), flag_match.group(2).lstrip("!")))
            else:
                orig_vars.append((content, ""))
        elif token != r'\"' and not is_optional_text_tag(token):
            # `\"` 只是引号转义，译成中文弯引号“...”合法，不计入差集误报；
            # 节奏标签（{w}/{nw}/{p}）与斜体标签（{i}）允许舍弃，也不计差集。
            orig_other[token] += 1
    for token in trans_tokens:
        match = _VARIABLE_TOKEN_RE.fullmatch(token)
        if match:
            content = match.group(1)
            flag_match = _VARIABLE_FLAG_RE.match(content)
            if flag_match:
                trans_vars.append(
                    (flag_match.group(1), flag_match.group(2).lstrip("!"))
                )
            else:
                trans_vars.append((content, ""))
        elif token != r'\"' and not is_optional_text_tag(token):
            trans_other[token] += 1

    missing = orig_other - trans_other
    extra = trans_other - orig_other
    if missing:
        issues.append(
            "丢失标签/转义: "
            + ", ".join(f"{token}×{count}" for token, count in sorted(missing.items()))
        )
    if extra:
        issues.append(
            "新增/改写格式标记: "
            + ", ".join(f"{token}×{count}" for token, count in sorted(extra.items()))
        )

    orig_var_counts = Counter(name for name, _flag in orig_vars)
    trans_var_counts = Counter(name for name, _flag in trans_vars)
    for name, count in (orig_var_counts - trans_var_counts).items():
        issues.append(f"丢失变量: [{name}]×{count}")
    for name, count in (trans_var_counts - orig_var_counts).items():
        issues.append(f"新增变量: [{name}]×{count}")
    for name in sorted(set(orig_var_counts) & set(trans_var_counts)):
        old_flags = Counter(flag for var_name, flag in orig_vars if var_name == name)
        new_flags = Counter(flag for var_name, flag in trans_vars if var_name == name)
        # 原文无 !t、译文主动增加 !t 是合法翻译修复；原文已有标志时不能丢。
        if any(old_flags) and old_flags != new_flags:
            issues.append(f"变量标志被删除或改写: [{name}]")

    # 只把译文「比原文多出来」的结构错误算翻译问题：游戏原文本身可能就带未闭合
    # 标签（如 {size=160}{cps=10}...{/cps} 缺 {/size}），模型如实保留不应判 warn。
    orig_unbalanced = set(_unbalanced_paired_tags(orig))
    for detail in _unbalanced_paired_tags(trans):
        if detail not in orig_unbalanced:
            issues.append("标签结构错误: " + detail)

    # 保留更具体的开闭数量提示，便于人工定位（斜体 {i} 豁免，上方闭合/嵌套检查仍兜底）。
    for tag_open, tag_close in PAIRED_TAGS.items():
        if tag_open in OPTIONAL_EMPHASIS_TAG_NAMES:
            continue
        orig_open = len(re.findall(r"\{%s(?:=[^}]*)?\}" % re.escape(tag_open), orig))
        orig_close = len(re.findall(r"\{%s\}" % re.escape(tag_close), orig))
        trans_open = len(re.findall(r"\{%s(?:=[^}]*)?\}" % re.escape(tag_open), trans))
        trans_close = len(re.findall(r"\{%s\}" % re.escape(tag_close), trans))
        if orig_open != trans_open:
            issues.append(
                f"{{{tag_open}}}开标签数量不一致(原文{orig_open}译文{trans_open})"
            )
        if orig_close != trans_close:
            issues.append(
                f"{{{tag_close}}}闭标签数量不一致(原文{orig_close}译文{trans_close})"
            )

    return issues


# ============================================================================
# 命令实现
# ============================================================================


def escape_for_rpy(text):
    """把运行时文本转义为双引号 .rpy 字符串内容。"""
    return encode_rpy_string_content(text, '"')


def entry_anchor_matches(lines, entry):
    """验证缓存行号处仍是预期原文，防止陈旧缓存写到错误条目。"""
    try:
        index = int(entry.get("line", 0)) - 1
    except (TypeError, ValueError):
        return False
    if index < 0 or index >= len(lines):
        return False

    expected = entry.get("orig")
    if not isinstance(expected, str):
        return False
    if entry.get("type") == "on":
        parsed = parse_old_line(lines[index])
    else:
        source = parse_original_comment(lines[index])
        parsed = source[0] if source is not None else None
    return parsed is not None and parsed.value == expected


def find_target_line(lines, entry, allow_nonempty=False, max_gap=10):
    """在原文之后查找唯一匹配的译文目标，返回 ``(索引, literal)``。"""
    try:
        start = int(entry.get("line", 0))
    except (TypeError, ValueError):
        return -1, None
    if not entry_anchor_matches(lines, entry):
        return -1, None

    expected_char = entry.get("char", "") if entry.get("type") == "cd" else ""
    for index in range(start, min(start + max_gap, len(lines))):
        line = lines[index]
        if parse_old_line(line) is not None or parse_original_comment(line) is not None:
            break
        if entry.get("type") == "on":
            parsed = parse_new_line(line)
            speaker = ""
        else:
            target = parse_translation_line(line)
            parsed = target[0] if target is not None else None
            speaker = target[1] if target is not None else ""
        if parsed is None:
            continue
        if expected_char and speaker != expected_char:
            continue
        if not expected_char and entry.get("type") == "tb" and speaker:
            continue
        if not allow_nonempty and parsed.value != "":
            continue
        return index, parsed
    return -1, None


def replace_literal_content(line, literal, translated):
    """替换字符串内容并保留缩进、角色前缀、空白及尾部 say 属性。"""
    return replace_rpy_literal_content(line, literal, translated)


def read_text_lines(filepath):
    """读取翻译文件并返回 ``(lines, newline)``，保留原换行风格。"""
    with open(filepath, "r", encoding="utf-8", newline="") as stream:
        content = stream.read()
    newline = "\r\n" if "\r\n" in content else "\n"
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    return normalized.split("\n"), newline


def safe_project_path(base_dir, relative_path):
    """解析翻译目录内路径，拒绝 ``..`` 越界和绝对路径。"""
    if not isinstance(relative_path, str) or not relative_path:
        return None
    if os.path.isabs(relative_path):
        return None
    base = os.path.abspath(base_dir)
    candidate = os.path.abspath(os.path.join(base, relative_path.replace("/", os.sep)))
    try:
        common = os.path.commonpath([base, candidate])
    except ValueError:
        return None
    if os.path.normcase(common) != os.path.normcase(base):
        return None
    return candidate


# ----------------------------------------------------------------------------
# scan
# ----------------------------------------------------------------------------


def _resolve_cli_tl_dir(raw_path):
    """把 CLI 传入的项目根 / game 目录 / tl 目录统一解析成翻译目录路径。

    散装非标准目录（直接含 .rpy 且非游戏根）原样兼容；解析失败打印原因并返回 None。
    """
    try:
        _root, _game, tl_path, _lang = resolve_tl_context(raw_path, None)
        return str(tl_path)
    except TLDirError as exc:
        if (
            os.path.isdir(raw_path)
            and not os.path.isdir(os.path.join(raw_path, "game"))
            and any(fn.endswith(".rpy") for fn in os.listdir(raw_path))
        ):
            return os.path.abspath(raw_path)
        print(f"[ERROR] 找不到翻译目录: {exc}")
        return None


def cmd_scan(args):
    tl_dir = _resolve_cli_tl_dir(args.tl_dir)
    if not tl_dir:
        sys.exit(1)
    args.tl_dir = tl_dir

    print(f"扫描 {tl_dir} ...\n")
    pending = collect_pending(tl_dir, skip_same=getattr(args, "skip_same", False))

    by_file = {}
    for e in pending:
        by_file.setdefault(e["file"], []).append(e)

    if getattr(args, "dry_run", False):
        for e in pending:
            preview = e["orig"][:80].replace("\n", " ")
            print(f"  {e['file']}:{e['line']}  [{e['type']}]  {preview}")
        print()
        print("=" * 50)
        print(f"Total: {len(pending)} 待翻译 (dry-run)")
        return pending

    for e in pending:
        preview = e["orig"][:80].replace("\n", " ")
        print(f"  {e['file']}:{e['line']}  [{e['type']}]  {preview}")

    print()
    print("=" * 50)
    print(f"Total: {len(pending)} 待翻译")
    print(f"Files: {len(by_file)}")
    for f in sorted(by_file):
        chars = sum(len(e["orig"]) for e in by_file[f])
        print(f"  {f}: {len(by_file[f])} 条 / {chars} 字符")
    return pending


# ----------------------------------------------------------------------------
# translate
# ----------------------------------------------------------------------------


def _translate_batch(cfg, system_prompt, batch, glossary, batch_no, total_batches):
    """纯文本单批翻译（串行 / --workers 并发共用）：只在内存算结果，不碰缓存与写盘。

    - 术语表不预替换进原文：只在本批命中时在 system 末尾附译名对照。
    - 行数与输入不一致：二分拆小批重试，避免一句错行带歪整批。
    - 网络/HTTP 异常：不二分放大请求，本子批直接标 failed。
    - 不做 issues 反馈重译（避免小模型复述提示污染译文），格式不过落 warn。
    """
    protected_items = []
    for e in batch:
        protected, pmap = protect_rpy_tags(e["orig"])
        protected_items.append((e, protected, pmap))

    batch_terms = match_batch_terms([p for _, p, _ in protected_items], glossary)
    batch_sys = append_term_hints(system_prompt, batch_terms)
    net_err = ""

    def _run(sub_items):
        nonlocal net_err
        user_text = "\n".join(p for _, p, _ in sub_items)
        try:
            resp = call_api_with_retry(cfg, batch_sys, user_text)
        except Exception as exc:
            net_err = f"{type(exc).__name__}: {str(exc)[:120]}"
            return [(e, pmap, None, "failed") for e, _, pmap in sub_items]
        lines = parse_plain_response(resp, len(sub_items))
        if lines is not None:
            return [(e, pmap, raw, None) for (e, _, pmap), raw in zip(sub_items, lines)]
        if len(sub_items) == 1:
            return [(sub_items[0][0], sub_items[0][2], None, "failed")]
        mid = len(sub_items) // 2
        return _run(sub_items[:mid]) + _run(sub_items[mid:])

    pairs = _run(protected_items)
    entries = []
    summary = []
    success = warned = failed = 0
    term_miss_total = 0
    term_miss_samples = []

    for entry, pmap, raw, forced_status in pairs:
        ce_base = {
            "file": entry["file"],
            "line": entry["line"],
            "type": entry["type"],
            "orig": entry["orig"],
        }
        if entry.get("char"):
            ce_base["char"] = entry["char"]
        if forced_status == "failed" or raw is None or not str(raw).strip():
            failed += 1
            entries.append({
                **ce_base,
                "trans": None,
                "status": "failed",
                "error": net_err or "纯文本行数对不上或空译文（二分重试后仍未对齐）",
            })
            continue

        norm = normalize_placeholders(str(raw).strip(), pmap)
        restored = restore_rpy_tags(norm, pmap)
        # 含中文的正文把半角三连点统一为中文省略号（脚本侧排版兜底，不占提示词）
        if re.search(r"[\u4e00-\u9fff]", restored):
            restored = restored.replace("...", "……")
        issues = validate_translation(entry["orig"], restored)
        status = "done" if not issues else "warn"
        if issues:
            warned += 1
            summary.append(f"    [WARN] {entry['file']}:{entry['line']} {issues}")
        else:
            success += 1
            t_notes = term_review_notes(entry["orig"], restored, glossary)
            if t_notes:
                term_miss_total += 1
                if len(term_miss_samples) < 3:
                    term_miss_samples.append(
                        f"{entry['file']}:{entry['line']} 原文有 {', '.join(t_notes)}"
                    )
        entries.append({**ce_base, "trans": restored, "status": status})

    if term_miss_total:
        summary.append(
            f"    [术语复核] 本批 {term_miss_total} 条译文未见指定译名（代词省略可忽略）："
            + "；".join(term_miss_samples)
        )
    return {
        "entries": entries,
        "success": success,
        "warned": warned,
        "failed": failed,
        "summary": summary,
        "last_err": net_err,
    }


def cmd_translate(args):
    tl_dir = _resolve_cli_tl_dir(args.tl_dir)
    if not tl_dir:
        sys.exit(1)
    args.tl_dir = tl_dir

    cfg = load_config(args)
    glossary = load_glossary(cfg.get("glossary_path"))
    print(f"API: {cfg['api_url']}")
    print(f"Model: {cfg['model']}")
    print(f"批次大小: ~{cfg['batch_chars']} 字符/批")
    print(f"限速间隔: {cfg['batch_interval_sec']}s/批")
    print("输出协议: 纯文本（模型只写译文行；{...} 标签原样保留，脚本管变量还原与行对齐）")
    print("校验兜底: 不做反馈重译，标签/变量校验不过落 warn（可用 --retry warn 重跑）")
    print(f"语言: {cfg['source_language']} → {cfg['target_language']}")
    print(f"采样温度: {cfg['temperature']}")
    if glossary:
        print(f"术语表: {cfg.get('glossary_path', '')} ({len(glossary)} 条，按批命中才提示)")
    else:
        print("术语表: 无")
    print()

    skip_same = getattr(args, "skip_same", False)
    retranslate = bool(getattr(args, "retranslate", False))
    pending = collect_retranslate(tl_dir) if retranslate else collect_pending(tl_dir, skip_same=skip_same)

    # 加载缓存并处理 --retry（放在 pending 判空之前：warn 可能已回填进 .rpy 而扫不到）
    cache = load_cache(tl_dir)
    cache["model"] = cfg["model"]
    cache["api_url"] = cfg["api_url"]
    if retranslate:
        # 重翻非空旧译文：先剔除本轮范围内旧缓存，杜绝旧 done 命中导致「假重翻」
        pend_keys = {entry_key(e) for e in pending}
        cache["entries"] = [e for e in cache["entries"] if entry_key(e) not in pend_keys]
        print("重翻模式 (--retranslate): 包含已有非空译文；写回请用 apply --overwrite（自动 .bak）")
    retry_mode = getattr(args, "retry", None)
    removed_warn_map = {}
    if retry_mode == "all":
        cache["entries"] = []
        print("--retry all: 已清空旧缓存，本次空译文全部重翻")
    elif retry_mode == "warn":
        removed_warn_entries = [e for e in cache["entries"] if e.get("status") == "warn"]
        removed_warn_map = {entry_key(e): e for e in removed_warn_entries}
        cache["entries"] = [e for e in cache["entries"] if e.get("status") != "warn"]
        if removed_warn_entries:
            print(f"--retry warn: 已清出 {len(removed_warn_entries)} 条 warn 缓存，重新翻译")
        # 若 warn 曾被 --include-warnings 回填进 .rpy（new 非空），collect_pending 扫不到，
        # 把缓存里的 warn 原文也补回 pending 一起重翻。
        pend_keys = {entry_key(e) for e in pending}
        extra_pending = []
        for e in removed_warn_entries:
            cand = {
                "file": e["file"], "line": e["line"], "type": e["type"], "orig": e["orig"],
            }
            if e.get("char"):
                cand["char"] = e["char"]
            if entry_key(cand) not in pend_keys:
                extra_pending.append(cand)
                pend_keys.add(entry_key(cand))
        if extra_pending:
            pending = pending + extra_pending
    elif retry_mode == "failed":
        before_n = len(cache["entries"])
        cache["entries"] = [e for e in cache["entries"] if e.get("status") != "failed"]
        dropped = before_n - len(cache["entries"])
        if dropped:
            print(f"--retry failed: 已清出 {dropped} 条 failed 缓存，重新翻译")
    if not pending:
        print("[OK] 没有待翻译条目")
        return
    done_keys = {entry_key(e) for e in cache["entries"] if reuse_cache_entry(e)}
    healing = [
        e for e in cache["entries"]
        if e.get("status") == "done" and not reuse_cache_entry(e)
    ]
    if healing:
        print(
            f"缓存自愈: {len(healing)} 条 done 条目校验不过（标签/变量丢或空译文），"
            "丢回待翻译重翻"
        )

    # warn 属于已完成翻译，默认不自动重翻（要重翻用 --retry warn）；
    # failed 不在 done_keys 里，空译文再次 translate 本来就会重试。
    todo = [e for e in pending if entry_key(e) not in done_keys]
    print(
        f"待翻译: {len(pending)} 总计 / {len(pending) - len(todo)} 已完成 / {len(todo)} 本次处理\n"
    )

    if not todo:
        print("[OK] 全部已完成，可用 apply 写回")
        return

    batches = make_batches(todo, cfg["batch_chars"])
    total_batches = len(batches)
    print(f"分批: {total_batches} 批\n")

    system_prompt = build_plain_system_prompt(cfg["source_language"], cfg["target_language"])

    success = 0
    failed = 0
    warned = 0
    t_start = time.time()
    workers = max(1, int(getattr(args, "workers", 1) or 1))

    def _report(res, batch_no, batch_len):
        if res["failed"] and not (res["success"] or res["warned"]):
            print(
                f"  [批 {batch_no}/{total_batches}] ✗ 失败 ({batch_len} 条): "
                f"{res['last_err']}"
            )
            return
        elapsed = time.time() - t_start
        partial = f"（本批另有 {res['failed']} 条失败待重试）" if res["failed"] else ""
        print(
            f"  [批 {batch_no}/{total_batches}] ✓ {batch_len - res['failed']}/{batch_len} 条  累计 "
            f"{success} 成功 / {warned} 警告 / {failed} 失败{partial}  ({elapsed:.0f}s)"
        )
        for line in res["summary"]:
            print(line)

    def _commit(res):
        nonlocal success, failed, warned
        success += res["success"]
        warned += res["warned"]
        failed += res["failed"]
        new_keys = {entry_key(e) for e in res["entries"]}
        old_map = {entry_key(x): x for x in cache["entries"]} if new_keys else {}
        if new_keys:
            # 重跑条目先剔除同 key 旧记录，避免缓存里同一句堆积多条
            cache["entries"] = [e for e in cache["entries"] if entry_key(e) not in new_keys]
        for e in res["entries"]:
            # 重跑已有 warn 译文若遇网络失败，不覆盖掉原本可人工确认的旧 warn 译文
            if e.get("status") == "failed" and e.get("trans") is None:
                old_warn = old_map.get(entry_key(e)) or removed_warn_map.get(entry_key(e))
                if old_warn and old_warn.get("status") == "warn" and old_warn.get("trans"):
                    cache["entries"].append(old_warn)
                    continue
            cache["entries"].append(e)

    if workers > 1 and len(batches) > 1:
        # --workers: 请求/解析/校验都在工作线程里跑；缓存合并与写盘仍在主线程串行
        # （save_cache 只由主线程调用），所以缓存文件不会并发写坏。
        # 并发时不 sleep 批间隔（并发度本身就是速率控制）。
        from concurrent.futures import ThreadPoolExecutor

        print(f"并发: {workers} 路（缓存合并与写盘仍在主线程）")
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(_translate_batch, cfg, system_prompt, batch, glossary,
                            i + 1, total_batches)
                for i, batch in enumerate(batches)
            ]
            for i, fut in enumerate(futures):
                res = fut.result()
                _commit(res)
                _report(res, i + 1, len(batches[i]))
                save_cache(tl_dir, cache)
    else:
        for i, batch in enumerate(batches):
            res = _translate_batch(cfg, system_prompt, batch, glossary,
                                   i + 1, total_batches)
            _commit(res)
            _report(res, i + 1, len(batch))
            save_cache(tl_dir, cache)
            time.sleep(cfg["batch_interval_sec"])

    elapsed = time.time() - t_start
    print()
    print("=" * 50)
    print(
        f"完成: {success} 成功 / {warned} 警告 / {failed} 失败 / {len(todo)} 总计"
    )
    print(f"耗时: {elapsed:.0f}s  平均: {elapsed / max(len(todo), 1):.1f}s/条")
    if warned:
        print(
            f"\n有 {warned} 条警告（标签/变量校验未过），默认不回填；"
            "可用 --retry warn 重跑这些条目，或人工确认后加 --include-warnings 应用"
        )
    if failed:
        print(f"\n{failed} 条失败，再跑一次 translate（或加 --retry failed）即可重试")
    print(f'\n下一步: python autotranslate.py apply "{tl_dir}"'
          + (" --overwrite" if retranslate else ""))


# ----------------------------------------------------------------------------
# apply
# ----------------------------------------------------------------------------


def cmd_apply(args):
    tl_dir = _resolve_cli_tl_dir(args.tl_dir)
    if not tl_dir:
        return 1
    args.tl_dir = tl_dir

    # --input 模式: 从 JSON 文件加载翻译结果直接回填
    input_file = getattr(args, "input", None)
    if input_file:
        return _apply_from_json(
            tl_dir,
            input_file,
            getattr(args, "dry_run", False),
            overwrite=getattr(args, "overwrite", False),
        )

    cache = load_cache(tl_dir)
    allowed_statuses = {"done"}
    if getattr(args, "include_warnings", False):
        allowed_statuses.add("warn")
    done = [
        e
        for e in cache["entries"]
        if e.get("status") in allowed_statuses
        and isinstance(e.get("trans"), str)
        and e.get("trans") != ""
        and not e.get("applied")
    ]
    if not done:
        warning_count = sum(1 for e in cache["entries"] if e.get("status") == "warn")
        print("[ERROR] 缓存中没有可安全应用的翻译，请先运行 translate")
        if warning_count:
            print(
                f"  另有 {warning_count} 条 warn；人工修正缓存后可用 "
                "--include-warnings 应用"
            )
        return 1

    by_file = {}
    for entry in done:
        by_file.setdefault(entry["file"], []).append(entry)

    dry = args.dry_run
    total = 0
    skipped = 0
    print(
        f"准备写回 {len(done)} 条翻译到 {len(by_file)} 个文件"
        + ("（DRY-RUN，不实际写入）" if dry else "")
    )
    print()

    for rel_path, entries in sorted(by_file.items()):
        abs_path = safe_project_path(tl_dir, rel_path)
        if abs_path is None or not os.path.isfile(abs_path):
            print(f"  [SKIP] 非法或不存在的文件路径: {rel_path}")
            skipped += len(entries)
            continue

        lines, newline = read_text_lines(abs_path)

        prepared = []
        for entry in sorted(entries, key=lambda item: item["line"]):
            target, literal = find_target_line(
                lines, entry, allow_nonempty=bool(getattr(args, "overwrite", False))
            )
            if target < 0:
                print(
                    f"  [SKIP] {rel_path}:{entry['line']} "
                    "原文已变化、目标非空或找不到安全位置"
                )
                continue
            old_line = lines[target]
            new_line = replace_literal_content(old_line, literal, entry["trans"])
            if dry:
                print(f"  [DRY] {rel_path}:{target + 1}")
                print(f"        - {old_line.rstrip()}")
                print(f"        + {new_line}")
            else:
                lines[target] = new_line
            prepared.append((entry, target))

        if dry:
            total += len(prepared)
            skipped += len(entries) - len(prepared)
            continue

        if not prepared:
            skipped += len(entries)
            continue

        try:
            atomic_write_text(
                abs_path,
                "\n".join(lines),
                encoding="utf-8",
                backup=True,
                newline=newline,
            )
        except OSError as exc:
            print(f"  [ERROR] {rel_path} 写入失败: {exc}")
            skipped += len(prepared)
            continue

        for entry, _target in prepared:
            entry["applied"] = True
        total += len(prepared)
        print(f"  {rel_path}: 写入 {len(prepared)} 条")

    if not dry:
        save_cache(tl_dir, cache)

    print()
    print("=" * 50)
    print(f"完成: {total} 写入 / {skipped} 跳过")
    if not dry and total:
        print("已自动备份为 .bak 文件")
        print(f'\n验证: python check_untranslated.py "{tl_dir}"')
    return 0 if total else 1


def _strip_outer_quotes(text):
    """剥掉 AI 多包的一层英文双引号（仅当整串恰好是一对完整包裹引号时）。"""
    if (
        isinstance(text, str)
        and len(text) >= 2
        and text.startswith('"')
        and text.endswith('"')
        and re.fullmatch(r'"(?:[^"\\]|\\.)*"', text)
    ):
        return text[1:-1]
    return text


def _orig_candidates(orig):
    """返回 orig 的可接受原文形式（原样 + 去掉多余外层引号版本）。"""
    out = {orig}
    unq = _strip_outer_quotes(orig)
    if unq != orig:
        out.add(unq)
    return out


def _iter_source_anchors(lines):
    """收集文件中全部原文锚点：``(0基行索引, mode, 解码后原文)``。

    mode 为 ``on``（strings 的 ``old`` 行）或 ``dlg``（``# 角色 "原文"`` 注释）。
    """
    anchors = []
    for idx, line in enumerate(lines):
        old_lit = parse_old_line(line)
        if old_lit is not None:
            anchors.append((idx, "on", old_lit.value))
            continue
        comment = parse_original_comment(line)
        if comment is not None:
            anchors.append((idx, "dlg", comment[0].value))
    return anchors


def _find_after_anchor(lines, anchor_idx0, mode, orig_value, char_want, allow_nonempty):
    """在给定原文锚点之后定位可写入的译文行，返回 ``(target_idx, literal)`` 或 ``(-1, None)``。"""
    sub = {
        "line": anchor_idx0 + 1,  # find_target_line 的 line 为 1 基锚点行号
        "orig": orig_value,
        "type": "on" if mode == "on" else ("cd" if char_want else "t"),
        "char": char_want or "",
    }
    target, literal = find_target_line(lines, sub, allow_nonempty=allow_nonempty)
    if target < 0 or literal is None:
        return -1, None
    if char_want and mode != "on":
        parsed = parse_translation_line(lines[target])
        speaker = parsed[1] if parsed is not None else ""
        if speaker != char_want:
            return -1, None
    return target, literal


def _locate_json_target(lines, entry, allow_nonempty, anchor_cache=None):
    """按宽松输入定位唯一安全的目标译文行。

    返回 ``(target_idx, literal, err_reason)``：成功时 ``err_reason`` 为空串。
    优先走给定 ``line``；未给或定位失败时按 ``orig`` 全文唯一匹配兜底；
    多处相同原文无法确定时拒绝猜测并列出候选行号。
    """
    orig = entry["orig"]
    accept = _orig_candidates(orig)
    char_want = entry.get("char") if isinstance(entry.get("char"), str) else ""
    type_hint = entry.get("type") if entry.get("type") in ("tb", "on", "cd") else None
    line_val = entry.get("line")

    if isinstance(line_val, int) and not isinstance(line_val, bool):
        # 1) 严格按原 line 约定（1 基注释/old 行号）走一次
        strict_entry = {
            "line": line_val,
            "orig": orig,
            "type": type_hint or ("on" if _is_old_anchor(lines, line_val - 1, accept) else "t"),
            "char": char_want if type_hint in (None, "cd") else "",
        }
        if strict_entry["type"] != "cd":
            strict_entry["char"] = ""
        t_idx, lit = find_target_line(lines, strict_entry, allow_nonempty=allow_nonempty)
        if t_idx >= 0 and lit is not None:
            if char_want and type_hint != "on":
                parsed = parse_translation_line(lines[t_idx])
                speaker = parsed[1] if parsed is not None else ""
                if speaker == char_want:
                    return t_idx, lit, ""
            elif not char_want:
                return t_idx, lit, ""
        # 2) 容错常见错位：把译文行号当 line、或 0 基行号差 1（仅在原文 orig 吻合时采信）
        for anchor_idx0 in (line_val - 1, line_val - 2, line_val):
            for a_idx0, mode, a_val in _get_anchors(lines, anchor_cache):
                if a_idx0 == anchor_idx0 and a_val in accept:
                    t_idx, lit = _find_after_anchor(
                        lines, a_idx0, mode, a_val, char_want, allow_nonempty
                    )
                    if t_idx >= 0 and lit is not None:
                        return t_idx, lit, ""

    # 3) 按 orig 匹配所有原文锚点
    matched = [
        (a_idx0, mode, a_val)
        for a_idx0, mode, a_val in _get_anchors(lines, anchor_cache)
        if a_val in accept
    ]
    if not matched:
        return -1, None, (
            f"原文在该文件未找到（orig 需与 old 或 # 注释里的原文一字不差）：{orig[:60]!r}"
        )

    if type_hint:
        want_mode = "on" if type_hint == "on" else "dlg"
        typed = [m for m in matched if m[1] == want_mode]
        if typed:
            matched = typed

    found = []
    seen_targets = set()
    for a_idx0, mode, a_val in matched:
        t_idx, lit = _find_after_anchor(
            lines, a_idx0, mode, a_val, char_want, allow_nonempty
        )
        if t_idx >= 0 and lit is not None and t_idx not in seen_targets:
            seen_targets.add(t_idx)
            found.append((t_idx, lit))

    if len(found) == 1:
        return found[0][0], found[0][1], ""
    if len(found) > 1:
        if all(lit.value == entry["trans"] for _t, lit in found):
            return found[0][0], found[0][1], ""
        cand_lines = sorted(
            a_idx0 + 1 for a_idx0, _m, _v in matched
        )[:8]
        return -1, None, (
            f"原文在该文件对应 {len(found)} 处可写位置，无法确定改哪一处，未写入；"
            f"请给该条补 \"line\"（#注释/old 行的 1 基行号）指定其一，候选行号：{cand_lines}"
        )

    # 原文在但一个可写槽位都没拿到：区分「未开覆盖」与「结构问题」
    if not allow_nonempty:
        non_empty_found = False
        for a_idx0, mode, a_val in matched:
            t_idx, _lit = _find_after_anchor(
                lines, a_idx0, mode, a_val, char_want, True
            )
            if t_idx >= 0:
                non_empty_found = True
                break
        if non_empty_found:
            return -1, None, "目标译文已非空，跳过（覆盖旧译需加 --overwrite）"

    return -1, None, "找到原文锚点，但未找到匹配的可回填译文行（或角色 char 不匹配）"


def _get_anchors(lines, anchor_cache):
    if anchor_cache is not None:
        key = id(lines)
        if key not in anchor_cache:
            anchor_cache[key] = _iter_source_anchors(lines)
        return anchor_cache[key]
    return _iter_source_anchors(lines)


def _is_old_anchor(lines, idx0, accept):
    if 0 <= idx0 < len(lines):
        lit = parse_old_line(lines[idx0])
        return lit is not None and lit.value in accept
    return False


def _apply_from_json(tl_dir, json_path, dry_run=False, overwrite=False):
    """从 JSON 加载翻译结果并安全回填。

    极简格式：每条只需 ``file``（相对 tl 目录路径）、``orig``（原文）、``trans``（译文）。
    ``line``（注释/old 行的 1 基行号）、``type``、``char`` 均可选；未给 ``line`` 时按
    ``orig`` 在该文件内唯一匹配定位，多处歧义则拒写并列出候选行号。

    默认只写空译文；覆盖非空译文必须显式传入 ``--overwrite``。路径越界、标签/插值
    格式损坏或角色不匹配都会跳过并说明原因。
    """
    if not os.path.isfile(json_path):
        print(f"Error: JSON 文件不存在: {json_path}")
        return 1

    try:
        with open(json_path, "r", encoding="utf-8-sig") as stream:
            items = json.load(stream)
    except (OSError, ValueError) as exc:
        print(f"Error: 无法读取 JSON: {exc}")
        return 1

    if isinstance(items, dict) and isinstance(items.get("entries"), list):
        items = items["entries"]
    elif isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        print("[ERROR] JSON 顶层必须是数组、单条对象，或含 entries 数组的对象")
        return 1

    valid = []
    invalid_reasons = []
    for idx, item in enumerate(items, 1):
        if not isinstance(item, dict):
            invalid_reasons.append(f"第 {idx} 项不是对象")
            continue
        rel = item.get("file")
        if not isinstance(rel, str) or not rel:
            invalid_reasons.append(f"第 {idx} 项缺少字符串字段 file")
            continue
        if safe_project_path(tl_dir, rel) is None:
            invalid_reasons.append(f"第 {idx} 项 file 非法或越界: {rel!r}")
            continue
        orig = item.get("orig")
        trans = item.get("trans")
        if not isinstance(orig, str) or not orig:
            invalid_reasons.append(f"第 {idx} 项 ({rel}) 缺少非空字符串 orig")
            continue
        if not isinstance(trans, str) or trans == "":
            invalid_reasons.append(f"第 {idx} 项 ({rel}) 缺少非空字符串 trans")
            continue

        norm = dict(item)
        norm["file"] = rel
        norm["orig"] = orig
        norm["trans"] = _strip_outer_quotes(trans)
        ln = item.get("line")
        if isinstance(ln, int) and not isinstance(ln, bool):
            norm["line"] = ln
        elif isinstance(ln, str) and ln.strip().isdigit():
            norm["line"] = int(ln.strip())
        else:
            norm.pop("line", None)
        valid.append(norm)

    if not valid:
        print("[ERROR] JSON 中没有结构有效的可回填翻译条目。")
        print('每条最少只需: {"file": "chapters/ch1.rpy", "orig": "Hello", "trans": "你好"}（line/type 可选）')
        for reason in invalid_reasons[:10]:
            print(f"  - {reason}")
        return 1

    by_file = {}
    for entry in valid:
        by_file.setdefault(entry["file"], []).append(entry)

    total = 0
    skipped = len(items) - len(valid)
    anchor_cache = {}
    print(
        f"从 {json_path} 加载 {len(valid)} 条有效翻译，回填到 {len(by_file)} 个文件"
        + ("（DRY-RUN，不实际写入）" if dry_run else "")
        + ("（允许覆盖非空译文）" if overwrite else "（仅写空译文）")
    )
    if invalid_reasons:
        print(f"（另有 {len(invalid_reasons)} 条结构不完整已跳过，示例：{invalid_reasons[0]}）")
    print()

    for rel_path, entries in sorted(by_file.items()):
        abs_path = safe_project_path(tl_dir, rel_path)
        if abs_path is None or not os.path.isfile(abs_path):
            print(f"  [SKIP] 文件不存在: {rel_path}")
            skipped += len(entries)
            continue

        lines, newline = read_text_lines(abs_path)

        prepared = []
        sortable = sorted(
            entries, key=lambda item: (item.get("line") is None, item.get("line") or 0)
        )
        for entry in sortable:
            line_label = entry.get("line") or "auto"
            issues = validate_translation(entry["orig"], entry["trans"])
            if issues:
                print(f"  [SKIP] {rel_path}:{line_label} 译文格式异常: {issues}")
                skipped += 1
                continue
            target, literal, err = _locate_json_target(
                lines, entry, allow_nonempty=overwrite, anchor_cache=anchor_cache
            )
            if target < 0:
                print(f"  [SKIP] {rel_path}:{line_label} {err}")
                skipped += 1
                continue
            if literal.value == entry["trans"]:
                print(f"  [SAME] {rel_path}:{target + 1} 已经是目标译文")
                skipped += 1
                continue

            old_line = lines[target]
            new_line = replace_literal_content(old_line, literal, entry["trans"])
            if dry_run:
                print(f"  [DRY] {rel_path}:{target + 1}")
                print(f"        - {old_line.rstrip()}")
                print(f"        + {new_line}")
            else:
                lines[target] = new_line
            prepared.append(entry)

        if dry_run:
            total += len(prepared)
            continue
        if not prepared:
            continue

        try:
            atomic_write_text(
                abs_path,
                "\n".join(lines),
                encoding="utf-8",
                backup=True,
                newline=newline,
            )
        except OSError as exc:
            print(f"  [ERROR] {rel_path} 写入失败: {exc}")
            skipped += len(prepared)
            continue
        total += len(prepared)
        print(f"  {rel_path}: 写入 {len(prepared)} 条")

    print()
    print("=" * 50)
    print(f"完成: {total} 写入 / {skipped} 跳过")
    if not dry_run and total:
        print("已自动备份为 .bak 文件")
    return 0 if total else 1


# ----------------------------------------------------------------------------
# status
# ----------------------------------------------------------------------------


def cmd_status(args):
    tl_dir = _resolve_cli_tl_dir(args.tl_dir)
    if not tl_dir:
        sys.exit(1)
    args.tl_dir = tl_dir
    pending = collect_pending(tl_dir, skip_same=getattr(args, "skip_same", False))
    cache = load_cache(tl_dir)

    by_file = {}
    for e in pending:
        by_file.setdefault(e["file"], []).append(e)

    done_count = sum(1 for e in cache["entries"] if e.get("status") == "done")
    warn_count = sum(1 for e in cache["entries"] if e.get("status") == "warn")
    failed_count = sum(1 for e in cache["entries"] if e.get("status") == "failed")

    # 已完成但已写回检测：与 pending 取交集判断还剩多少
    done_keys = {entry_key(e) for e in cache["entries"] if reuse_cache_entry(e)}
    remaining = [e for e in pending if entry_key(e) not in done_keys]

    print(f"扫描: {len(pending)} 待翻译 ({len(by_file)} 文件)")
    print(f"缓存: {done_count} 已完成 / {warn_count} 警告 / {failed_count} 失败")
    print(f"剩余: {len(remaining)} 待翻译")
    if cache.get("model"):
        print(f"模型: {cache['model']}")
    if remaining:
        chars = sum(len(e["orig"]) for e in remaining)
        print(f"剩余字符量: {chars} (预计 {(chars // 1000) + 1} 批)")


# ============================================================================
# 入口
# ============================================================================


def positive_int(value):
    number = int(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("必须是大于 0 的整数")
    return number


def main():
    ap = argparse.ArgumentParser(
        description="Ren'Py TL 增量批量翻译工具（纯文本管线）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""\
Examples:
  python autotranslate.py scan      "game/tl/schinese"
  python autotranslate.py scan      "game/tl/schinese" --dry-run --skip-same
  python autotranslate.py translate "game/tl/schinese" --api-url http://127.0.0.1:1234/v1/chat/completions --model my-model
  python autotranslate.py translate "game/tl/schinese" --skip-same --max-chars 400
  python autotranslate.py translate "game/tl/schinese" -g glossary.json
  python autotranslate.py translate "game/tl/schinese" --retry warn
  python autotranslate.py apply     "game/tl/schinese" --dry-run
  python autotranslate.py apply     "game/tl/schinese"
  python autotranslate.py apply     "<项目根或tl目录>" --input translations.json --overwrite
  python autotranslate.py apply     "game/tl/schinese" --include-warnings
  python autotranslate.py status    "game/tl/schinese"

API key:
  Windows PowerShell: $env:RENPY_TRANSLATE_API_KEY="your-key"
  Git Bash / Linux:   RENPY_TRANSLATE_API_KEY=your-key python autotranslate.py ...
""",
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="扫描待翻译条目")
    p_scan.add_argument("tl_dir")
    p_scan.add_argument("--dry-run", action="store_true", help="只扫描不翻译")
    p_scan.add_argument(
        "--skip-same", action="store_true", help="包含原文=译文条目（默认只扫空译文）"
    )
    p_scan.set_defaults(func=cmd_scan)

    p_trans = sub.add_parser("translate", help="批量翻译，写入缓存")
    p_trans.add_argument("tl_dir")
    p_trans.add_argument("--api-url", help="API 地址 (覆盖默认)")
    p_trans.add_argument(
        "--api-key",
        help="API Key（推荐改用环境变量 RENPY_TRANSLATE_API_KEY，避免泄露）",
    )
    p_trans.add_argument("--model", help="模型名 (覆盖默认)")
    p_trans.add_argument(
        "--max-chars",
        type=positive_int,
        help="每批最大字符数 (默认 500)",
    )
    p_trans.add_argument(
        "--source-language",
        help="源语言：语言码（japanese）或语言名（Brazilian Portuguese）(覆盖默认，可用环境变量 RENPY_TRANSLATE_SOURCE_LANGUAGE)",
    )
    p_trans.add_argument(
        "--target-language",
        help="目标语言：语言码（tchinese/japanese/korean 等）或任意语言名 (覆盖默认，语言码自动转展示名，可用环境变量 RENPY_TRANSLATE_TARGET_LANGUAGE)",
    )
    p_trans.add_argument(
        "--glossary",
        "-g",
        help="术语表 JSON 路径（仅在本批命中时在提示里附译名对照，不改写原文）",
    )
    p_trans.add_argument("--skip-same", action="store_true", help="也翻译原文=译文条目")
    p_trans.add_argument(
        "--retranslate",
        action="store_true",
        help="重翻已有非空旧译文（收全部含文本台词与 strings 块，不复用旧 done 缓存；写回用 apply --overwrite）",
    )
    p_trans.add_argument(
        "--retry",
        choices=["failed", "warn", "all"],
        default=None,
        help="重跑范围：failed 清 failed 缓存重翻（空译文失败项默认识别重试）；warn 重翻格式警告项（含已回填 warn）；all 清空全部缓存重翻",
    )
    p_trans.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="采样温度 (默认 0.2，偏稳)",
    )
    p_trans.add_argument(
        "--workers",
        type=int,
        default=1,
        metavar="N",
        help="并发批数（默认 1 = 串行；本地端点可开 4 路。请求/校验并发，缓存合并与写盘仍在主线程）",
    )
    p_trans.set_defaults(func=cmd_translate)

    p_apply = sub.add_parser("apply", help="把缓存写回 .rpy")
    p_apply.add_argument("tl_dir")
    p_apply.add_argument("--dry-run", action="store_true", help="只预览不写入")
    p_apply.add_argument(
        "--input",
        help='从 JSON 回填（每条只需 file/orig/trans，line 可选；格式如 [{"file":"a.rpy","orig":"Hi","trans":"嗨"}]）',
    )
    p_apply.add_argument(
        "--include-warnings",
        action="store_true",
        help="允许应用缓存中 status=warn 的译文（人工确认后使用）",
    )
    p_apply.add_argument(
        "--overwrite",
        action="store_true",
        help="允许覆盖非空译文（含缓存模式与 --input；默认禁止）",
    )
    p_apply.set_defaults(func=cmd_apply)

    p_status = sub.add_parser("status", help="显示进度")
    p_status.add_argument("tl_dir")
    p_status.add_argument("--skip-same", action="store_true", help="包含原文=译文条目")
    p_status.set_defaults(func=cmd_status)

    args = ap.parse_args()
    result = args.func(args)
    return result if isinstance(result, int) else 0


if __name__ == "__main__":
    sys.exit(main() or 0)
