# scripts/ 索引（自动生成，勿手改）

> 生成：`python renpy-tools-cli.py docs --write`　·　数量：`python renpy-tools-cli.py docs`　·　子命令：`python renpy-tools-cli.py list`
> 一致性由 `tests/test_repo_consistency.py` 比对：手改或新增脚本后不重新生成都会红。
> 数量（子命令/检查项/用例）刻意不写在这里——现算，不抄。

## 顶层入口

| 文件 | 用途 | CLI |
|------|------|-----|
| `renpy-tools-cli.py` | renpy-tools 统一 CLI 入口。 | — |
| `unrpyc.py` | unrpyc 反编译 —— 下载 unrpyc 源码后直接 import 反编译 Ren'Py 游戏 .rpyc 文件。 | — |

## sdk/ — SDK 封装（需 Ren'Py SDK）

| 文件 | 用途 | CLI |
|------|------|-----|
| `analyze.py` | Ren'Py 项目结构分析器 — 扫描 labels / screens / images / 悬空引用 | `analyze` |
| `check_assets.py` | Ren'Py 资源完整性检查工具 | — |
| `cli.py` | Ren'Py SDK CLI 封装（瘦身版）— 只保留高频工程操作 | — |
| `optimize_assets.py` | 批量压缩图片/音频，减小发行版包体积。 | `optimize` |
| `sdk_common.py` | Ren'Py SDK 路径检测 — 供本技能各脚本共用 | — |

## checks/ — 只读检查器

| 文件 | 用途 | CLI |
|------|------|-----|
| `check_auto_trans.py` | 检测 Ren'Py 中由字符串翻译系统自动处理的文本（仅交叉引用翻译状态）。（检查器） | `auto` |
| `check_button_missing_translation.py` | 检查 Ren'Py 项目中缺少翻译的 UI 文本，包括:（检查器） | `button` |
| `check_charname_translation.py` | 角色名字框（namebox）翻译完整性检查（检查器） | `charname` |
| `check_crash_risks.py` | check_crash_risks.py — Ren'Py 运行时崩溃风险静态检测（检查器） | `crash` |
| `check_duplicate_translations.py` | 检查 Ren'Py 翻译文件中重复的 old 字符串定义。（检查器） | `duplicate` |
| `check_fonts.py` | check_fonts.py — Ren'Py 字体接入静态测试（只读）。（检查器） | `fontcheck` |
| `check_func_text.py` | 检测 Ren'Py 中函数调用文本缺少 _() 包裹。（检查器） | `func` |
| `check_i18n.py` | check_i18n.py — Ren'Py 多语言切换链路静态测试（只读）。（检查器） | `langcheck` |
| `check_label_issues.py` | Ren'Py 标签问题检测脚本。（检查器） | `label` |
| `check_payload.py` | 载荷体检：识别 Ren'Py 工程里的混淆载荷，并区分「引流」与「汉化」。（检查器） | `payloadscan` |
| `check_scene_term_drift.py` | check_scene_term_drift.py — 同一场景内「同一个词译成两种样子」的检测（只读） | — |
| `check_term_lock.py` | check_term_lock.py — 术语锁一致性检查（只读）。（检查器） | `termlock` |
| `check_tl_coverage.py` | 源脚本 ↔ tl 目录覆盖对照：找出没有对应译文的源脚本。（检查器） | `tlcoverage` |
| `check_translation_integrity.py` | 检查 Ren'Py 翻译文件中的 AI 翻译完整性问题。（检查器） | `integrity` |
| `check_translation_misuse.py` | 检测 Ren'Py 中翻译函数误用和翻译标志缺失。（检查器） | `misuse` |
| `check_type_safety.py` | Ren'Py 类型安全检测 — 仅检测 100% 会崩溃的场景。（检查器） | `type` |
| `check_typography.py` | check_typography.py — Ren'Py 字号与排版合理性静态检查（只读）。（检查器） | `typography` |
| `check_ui_text.py` | 检测 Ren'Py screen 语言中 UI 显示文本的翻译状况。（检查器） | `ui` |
| `check_untranslated.py` | 检查 Ren'Py TL 翻译文件中的未翻译条目（精准版）（检查器） | `untranslated` |
| `common.py` | Ren'Py 翻译检测工具集的共享模块。 | — |
| `lint_check.py` | Ren'Py 翻译 lint 工具 —— 调用 SDK lint + 翻译专项检查 | `lint` |
| `lint_report.py` | Analyze linter results - show actual issues filtered for real problems. | — |
| `lint_rpy.py` | Ren'Py Translation (.rpy) Linter | `fmtlint` |
| `tag_repair.py` | tag_repair.py — 标签/插值结构修复层（供 tl_check --fix --settle 调用） | — |
| `tl_check.py` | tl_check.py — Ren'Py 翻译文件静态质检器 v3（检查器） | `tlcheck` |

## translate/ — 翻译写入与修补

| 文件 | 用途 | CLI |
|------|------|-----|
| `autotranslate.py` | autotranslate.py — Ren'Py TL 增量批量翻译工具（纯文本管线） | — |
| `fix_missing_tags.py` | fix_missing_tags.py — 修复译文中丢失的 Ren'Py 文本标签 | `fixtags` |
| `fix_translation_comments.py` | TL 注释行英文检测与恢复工具 | `fixcomments` |
| `image_text.py` | 图片烧录文字：rpa 图片上的文字不是字符串，translate 块碰不到；默认只读盘点，替换图片需用户明确授权。 | `imagetext` |
| `patch_glyphs.py` | patch_glyphs.py — 给字体补齐译文里缺失的字形（字体缺字根因的治本修复）。 | — |
| `patch_renpy_say.py` | patch_renpy_say.py — 用外部 CSV 匹配规则替换 Ren'Py game/ 下 renpy.say() 中的硬编码英文文本 | `patchsay` |
| `plain_text.py` | plain_text.py — autotranslate 纯文本模式的内部辅助函数。 | — |
| `sync_namebox_translation.py` | 角色名字框翻译工具 | `namebox` |

## polish/ — 译文润色管线

| 文件 | 用途 | CLI |
|------|------|-----|
| `_say_parse.py` | tl 文件 say 条目解析共用模块（润色工具族的依赖）。 | — |
| `audit_sample.py` | 译文人工抽样评分（筛行之外的「实测质量」）。 | `tlaudit` |
| `direct_polish.py` | 无需 API 的直接润色：基于规则清洗中文翻译腔，不调大模型。 | — |
| `extract_say.py` | 抽取 tl 目录全部 say 条目为 JSON（润色管线的第一步）。 | — |
| `merge_polish.py` | 把 AI 润色稿（file:line -> 新译文）合并为 apply 格式批次 JSON。 | — |
| `plan_batches.py` | 润色批次规划：切批 + 场景边界 + 提示词装上下文 + 批次账本。 | `polish` |
| `review_fixes.py` | 改动行语义抽检单：从 fixes 里定向抽样，补结构守恒门的语义盲区。 | — |
| `screen_quality.py` | 硬性质校筛行：外文残留 / 假名残片 / 半角标点 / 简繁混排 / U+FFFD 缺字 / 相似度漏翻。 | — |
| `screen_suspicious.py` | 翻译腔可疑行筛选（局部润色档的"可疑行"定义）。 | — |
| `trad_chars.py` | 繁体专用字表（简体译文里不应出现的字）。 | — |

## names/ — 人名与术语表

| 文件 | 用途 | CLI |
|------|------|-----|
| `apply_glossary_body.py` | 按术语表统一正文人名：译文中的英文名 → 定标中文（原文同含该名才替换）。 | — |
| `make_glossary.py` | make_glossary.py — 术语表草稿生成 v3（确定性取证端） | — |
| `unify_name_translations.py` | Ren'Py 人名翻译统一脚本 v6 — 三步流程：收集 → 分类 → 统一 | — |

## linear/ — 剧情线性模式

| 文件 | 用途 | CLI |
|------|------|-----|
| `linear_mode.py` | linear_mode.py — Ren'Py 游戏线性模式分析 / 添加 / 修改工具 | `linear` |
| `lm_jump_scan.py` | lm_jump_scan.py — 扫「场景体内的 jump 会不会被线性回调劫持」 | — |
| `lm_redirect_check.py` | lm_redirect_check.py — 离线验证表式线性补丁的「跳转接管」语义 | — |
| `lm_save_progress.py` | lm_save_progress.py — 不启动游戏，直接读存档看线性模式玩到哪、有没有卡住 | — |
| `lm_verify.py` | lm_verify.py — 表式线性补丁 (zzz_linear_mode.rpy) 三项结构审计 | — |

## setup/ — 项目适配（写入类）

| 文件 | 用途 | CLI |
|------|------|-----|
| `add_fonts.py` | Ren'Py 字体添加脚本 | `fonts` |
| `add_performance_panel.py` | Ren'Py 性能面板添加脚本 | `perfpanel` |
| `fix_lang_button.py` | Ren'Py 语言按钮修复脚本 | `langbtn` |
| `patch_android_tablet.py` | 安卓平板模式打包工具 | `tablet` |
| `remove_translated.py` | remove_translated.py - 移除文件名中所有叠加的 _translated 后缀 | `rmsuffix` |
| `setup_fonts.py` | Ren'Py 字体适配配置工具 | — |
| `setup_i18n.py` | Ren'Py 多语言项目基础设施搭建工具 | `i18n` |
| `switch_default_language.py` | Ren'Py 默认语言切换脚本 | `lang` |
| `urm_install.py` | URM（Universal Ren'Py Mod）安装 / 卸载 / 体检 | `urm` |

## shared/ — 共享模块（库，无 CLI）

| 文件 | 用途 | CLI |
|------|------|-----|
| `all_report.py` | `all --json` 的聚合层：把各检查器的人类可读输出压成一份机器可读摘要。 | — |
| `allowlist.py` | 免检白名单的单一出处：探测、解析、命中判断。 | — |
| `backup.py` | backup.py — Ren'Py 工具集共享备份模块 | — |
| `base_checker.py` | 检查器契约层：把"有哪些检查器、各自吃什么、只读吗"从门面手写表搬进脚本自己。 | — |
| `dialogue_tab.py` | dialogue.tab 交叉验证：用官方对白清单当权威口径，检查 tl 里有没有缺块。 | — |
| `doc_index.py` | 脚本清单与数量统计的单一生成器（读者只有 AI，所以不手写目录树）。 | — |
| `feedback.py` | 使用反馈的单一落地：写一条、汇总、体检。 | — |
| `generic_terms.py` | 中文变体发现用的两张词表：英文泛称 + 汉语高频非人名词。 | — |
| `lang_names.py` | Ren'Py 语言码 ↔ 英文展示名映射与默认语言（零依赖叶子模块，只放数据与纯函数）。 | — |
| `namebox.py` | 名字栏（namebox）识别与字符串翻译查找的共享实现。 | — |
| `polish_criteria.py` | 润色判据单一出处：封闭标签集 / 已否决做法 / 语用检查维度。 | — |
| `rpa_index.py` | rpa_index.py — 读取 Ren'Py .rpa 归档的文件名清单（不做解包）。 | — |
| `rpy_syntax.py` | Ren'Py 翻译文本的轻量解析工具。 | — |
| `state_ledger.py` | 长流程状态账本（translate / polish / creation）的读写工具。 | — |
| `tool_registry.py` | 门面注册表：检查器元数据从各脚本自己的 CHECKER 读取，不再手写 TOOL_DESC。 | — |

## tests/ — 契约测试（unittest）

| 文件 | 用途 | CLI |
|------|------|-----|
| `test_all_json.py` | `all --json` 契约：纯 JSON、五态定性、跳过与下一步。（测试） | — |
| `test_audit_sample.py` | 人工抽样评分：分层抽样确定性与 MQM 汇总口径回归。（测试） | — |
| `test_checker_contract.py` | 检查器契约层回归（shared/base_checker.py，2026-10-06 引入）。（测试） | — |
| `test_checks_zoo.py` | checks/ 零覆盖检查器的契约回归（2026-10-05 补）。（测试） | — |
| `test_cli_surface.py` | CLI 门面契约：每个子命令的 --help 都必须成功返回。（测试） | — |
| `test_config_loaders.py` | 外置配置加载器的回归（2026-10-05 新增，零测试覆盖的两个 loader）。（测试） | — |
| `test_conventions.py` | 入口与仓库卫生契约（2026-11-23 补，落地 README 维护约定 #4 / #6 / #9）。（测试） | — |
| `test_crash_risks.py` | check_crash_risks 检测器行为回归（此前 26KB 的最大检查器零测试覆盖）。（测试） | — |
| `test_dialogue_tab.py` | dialogue.tab 交叉验证回归：官方对白清单 vs tl 块 id。（测试） | — |
| `test_direct_polish.py` | direct_polish 安全规则回归：只改 text 段、结构段原样保留。（测试） | — |
| `test_feedback.py` | feedback 通道回归：格式契约、隐私拦截、坏行可见、聚合口径。（测试） | — |
| `test_fmtlint.py` | fmtlint（`checks/lint_rpy.py`）回归：钉住 2026-10-11 归位时修掉的三处误报。（测试） | — |
| `test_fonts_i18n.py` | check_fonts / check_i18n / shared/rpa_index 契约回归。（测试） | — |
| `test_lang_names.py` | lang_names（语言码↔展示名映射）与 autotranslate 语言参数覆盖的契约。（测试） | — |
| `test_linear_mode.py` | linear_mode.py 行为回归：分类、内置线性检测、补丁生成、路由链与事件表。（测试） | — |
| `test_lm_tools.py` | linear 组两个独立脚本的回归：lm_verify 的解析层 + lm_redirect_check 的判定口径。（测试） | — |
| `test_namebox_shared.py` | shared/namebox.py 的名字栏识别与**引擎等价**的翻译查找（2026-10-18）。（测试） | — |
| `test_names_glossary.py` | names/make_glossary.py 的人名取证：define + 颜色标签写法（2026-10-13）。（测试） | — |
| `test_polish_batches.py` | plan_batches 回归：钉住三条硬约束（2026-10-11 Dissonance 0.14 实测）。（测试） | — |
| `test_renpy_tools.py` | test_renpy_tools.py — Ren'Py 翻译工具集单元测试（测试） | — |
| `test_repo_consistency.py` | 仓库自洽性契约：文档说的必须等于代码里有的。（测试） | — |
| `test_review_fixes.py` | review_fixes 回归：改动行语义抽检单 + prompt 语义方向护栏。（测试） | — |
| `test_say_parse_contract.py` | say 条目解析器契约回归测试（原"新旧解析器差分验证"的可复现版本）。（测试） | — |
| `test_screen_quality.py` | screen_quality.py 硬性质校筛行的契约与误报边界回归。（测试） | — |
| `test_screen_suspicious.py` | screen_suspicious.py 翻译腔/书面腔规则评分与 CLI 契约回归。（测试） | — |
| `test_sdk_compat.py` | SDK 适配层的回归：随 Ren'Py 8.6 变化的三处行为。（测试） | — |
| `test_state_ledger.py` | 状态账本契约：原子写、幂等推进、结构体检、坏文件不静默。（测试） | — |
| `test_tag_repair.py` | tag_repair 结构修复层回归测试。（测试） | — |
| `test_term_lock.py` | check_term_lock.py 契约回归。（测试） | — |
| `test_tl_check_crash.py` | tl_check 崩溃级规则的回归测试（2026-10-11 补）。（测试） | — |
| `test_tl_coverage.py` | check_tl_coverage 契约回归：源↔tl 文件覆盖对照。（测试） | — |
| `test_tool_registry.py` | 注册表与门面分发回归（shared/tool_registry.py，2026-10-06 引入）。（测试） | — |
| `test_typography.py` | check_typography.py 契约回归。（测试） | — |
| `test_urm_install.py` | urm_install.py 的行为回归。（测试） | — |
| `test_write_tools_smoke.py` | 零覆盖写入类工具的冒烟契约（2026-10-11 补）。（测试） | — |
