# -*- coding: utf-8 -*-
"""Ren'Py 语言码 ↔ 英文展示名映射与默认语言（零依赖叶子模块，只放数据与纯函数）。

## 为什么存在（2026-10-31，第十一批 i18n 参数化）

autotranslate 的翻译 prompt 需要英文语言名（如 "Japanese"），而命令行、
tl 目录名、config.language 用的是 Ren'Py 语言码（如 "japanese"）。过去
`target_language` 写死 "Simplified Chinese"、各检查器 `-l` 默认值各自
硬编码 "schinese"，翻到非中文只能改源码。本模块收口三件事：

- `DEFAULT_LANG`：所有翻译相关 `-l` 参数的唯一默认值出处。
  `tool_registry.DEFAULT_LANG` 从这里 re-export（门面 API 不变）；
- `LANG_DISPLAY_NAMES`：Ren'Py 官方语言码 → 英文展示名。新增语言加一行即可；
- `resolve_language()`：CLI 传入值 → 语言名。语言码自动转展示名，
  自由文本语言名原样透传（AI prompt 认得 "Brazilian Portuguese"）。

语言码与 Ren'Py 官方清单一致：`game/tl/<码>` 目录名、`config.language`
取值、SDK 翻译模板生成命令 `renpy.sh translate <码>` 三处同码。

`DEFAULT_LANG` 只是「项目里连 tl 目录都没有」时的兜底显示值，**不再是**各
`-l/--lang` 的静默默认目标：目标语言优先从 `game/tl/` 现有子目录推断
（`detect_tl_langs` / `resolve_tl_lang`），多门语言必须显式指定。
"""

from pathlib import Path

DEFAULT_LANG = "schinese"

#: Ren'Py 常用语言码 → 英文展示名（给 AI 翻译 prompt 与人类阅读用）。
LANG_DISPLAY_NAMES = {
    "schinese": "Simplified Chinese",
    "tchinese": "Traditional Chinese",
    "japanese": "Japanese",
    "korean": "Korean",
    "english": "English",
    "french": "French",
    "german": "German",
    "spanish": "Spanish",
    "italian": "Italian",
    "russian": "Russian",
    "ukrainian": "Ukrainian",
    "polish": "Polish",
    "czech": "Czech",
    "dutch": "Dutch",
    "portuguese": "Portuguese",
    "brazilian_portuguese": "Brazilian Portuguese",
    "arabic": "Arabic",
    "hebrew": "Hebrew",
    "turkish": "Turkish",
    "vietnamese": "Vietnamese",
    "thai": "Thai",
    "indonesian": "Indonesian",
    "malay": "Malay",
    "filipino": "Filipino",
    "hungarian": "Hungarian",
    "romanian": "Romanian",
    "bulgarian": "Bulgarian",
    "greek": "Greek",
    "finnish": "Finnish",
    "swedish": "Swedish",
    "danish": "Danish",
    "norwegian": "Norwegian",
}


def lang_display_name(code):
    """语言码 → 英文展示名；未知码原样返回（调用方自行兜底）。"""
    return LANG_DISPLAY_NAMES.get(code, code)


def resolve_language(value):
    """CLI 传入值 → 翻译源/目标语言名。

    规则：先按语言码查表（大小写不敏感、容忍首尾空白），命中返回展示名
    （"japanese" → "Japanese"）；未命中视为用户直接给了语言名，原样透传；
    None / 空串原样返回，默认值交给调用方。
    """
    if not value:
        return value
    v = value.strip()
    return LANG_DISPLAY_NAMES.get(v.lower(), v)


# ─── tl 目录推断（2026-12-15：去掉 game/tl/schinese 硬编码默认值）─────
#
# 过去 `-t/--lang` 的默认值硬编码 "schinese"，日/韩项目要么改源码，要么在
# `all` 里静默跳过全部翻译侧检查（找不到 tl/schinese 就当「项目没建 tl」）。
# 现在目标语言从 `game/tl/` 现有子目录推断：唯一才好猜，多门必须显式指定。


class TLDirError(RuntimeError):
    """tl 目标语言无法唯一确定（0 门或多门候选）。调用方转成 CLI 提示。"""


def _game_dir(project):
    """项目根或 game 目录 → game 目录。"""
    p = Path(project)
    return p / "game" if (p / "game").is_dir() else p


def detect_tl_langs(project):
    """项目根或 game 目录 → 已存在的 tl/<lang> 语言码（升序）。

    `tl/` 下每个子目录即一门语言（Ren'Py 约定）。忽略隐藏目录与 `None`
    （`tl/None` 是 Ren'Py 的「源语言」占位目录，不是可翻译目标）。
    """
    tl = _game_dir(project) / "tl"
    if not tl.is_dir():
        return []
    return sorted(
        d.name for d in tl.iterdir()
        if d.is_dir() and not d.name.startswith(".") and d.name != "None"
    )


def resolve_tl_lang(project, lang=None):
    """目标语言码：显式给的永远优先；没给才从 tl/ 推断。

    只在「恰好一门语言」时推断成功。0 门（还没建 tl）与多门（多语言项目）
    都抛 TLDirError——猜错目标语言的代价是整批改错文件，宁可报错让人指定。
    """
    if lang:
        return lang
    langs = detect_tl_langs(project)
    if len(langs) == 1:
        return langs[0]
    tl = _game_dir(project) / "tl"
    if not langs:
        raise TLDirError(
            f"{tl} 下没有任何语言目录：先跑 scripts/setup/setup_i18n.py 建 tl 骨架，"
            f"再用 -l/--lang 指定目标语言"
        )
    raise TLDirError(
        f"{tl} 下有多门语言 {langs}：用 -l/--lang 明确指定目标语言（不猜）"
    )


def resolve_tl_dir(project, lang=None):
    """项目 + 语言码 → `game/tl/<lang>` 路径。不校验存在，交给调用方报错。"""
    return _game_dir(project) / "tl" / resolve_tl_lang(project, lang)


def resolve_tl_context(path, lang=None):
    """项目根 / game 目录 / game/tl/<lang> 目录 → ``(project_root, game_dir, tl_dir, lang)``。

    解决各工具入口「有的要项目根、有的要 tl 目录」容易传错层级的问题。
    直接传 ``.../tl/<lang>`` 时以该目录名为准；传项目根或 game 目录时按
    ``resolve_tl_lang`` 推断语言（显式 lang 优先，单语言目录自动识别）。
    目录不存在或语言无法确定时抛 ``TLDirError``。返回均为 ``Path``。
    """
    p = Path(path or ".").resolve()
    if not p.is_dir():
        raise TLDirError(f"目录不存在：{p}")
    if p.parent.name == "tl":
        if lang and p.name != lang:
            raise TLDirError(f"传入目录是 {p.name}，但指定了 -l {lang}，请确认目标语言")
        game_dir = p.parent.parent
        project_root = game_dir.parent if game_dir.name == "game" else game_dir
        return project_root, game_dir, p, p.name

    game_dir = _game_dir(p)
    resolved_lang = resolve_tl_lang(game_dir, lang)
    tl_dir = game_dir / "tl" / resolved_lang
    if not tl_dir.is_dir():
        langs = detect_tl_langs(game_dir)
        hint = f"（现有语言目录：{', '.join(langs)}，用 -l 指定其一）" if langs else "（先建翻译目录）"
        raise TLDirError(f"没有 tl 目录：{tl_dir}{hint}")
    project_root = game_dir.parent if game_dir.name == "game" else game_dir
    return project_root, game_dir, tl_dir, resolved_lang


# 提示词用中文撰写；这里仅判断哪些目标可沿用中文专属例句。
_CHINESE_TARGET_ALIASES = frozenset({
    "schinese", "tchinese", "chinese", "zh", "zh-cn", "zh_cn",
    "zh-hans", "zh-hant", "zh-tw", "zh_tw",
    "simplified chinese", "traditional chinese",
})


def is_chinese_target(value):
    """语言码或展示名是否指中文目标。"""
    return str(value or "").strip().lower() in _CHINESE_TARGET_ALIASES


def prompt_lang_label(value):
    """目标语言在中文提示词中的称呼；缺省沿用中文。"""
    if not value or is_chinese_target(value):
        return "中文"
    return resolve_language(str(value).strip())
