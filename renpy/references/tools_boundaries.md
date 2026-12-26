# renpy-tools 工具包边界与通用性（保守使用经验）

> 位置：skill 内置 `scripts/`（历史版本曾置于 `tools/` 与 `<SDK>/tools/`）。结论基于 2026-10-02 全源码审读。
> 用法原则：**通用工具直接跑；半通用先看本页再调参；专用条目当经验用，不要当现成轮子。**

## 通用度分级

`scripts/` 下共 60 个非测试模块（2026-10-25 复核）；下面分级列出主要条目，未列入的为 `shared/` 基础设施（`base_checker`/`namebox`/`rpa_index`/`tool_registry`）与 `sdk/cli.py` 门面、`checks/tag_repair`、`checks/check_typography` 等检查器辅助。

- 【通用 24】`renpy-tools-cli` `tl_check` `check_charname_translation` `check_translation_integrity` `check_untranslated` `check_tl_coverage`(2026-10-25 新增：源↔tl 文件覆盖对照，untranslated 只扫 tl 内部、看不见源脚本没译文文件的缺口) `fix_translation_comments` `patch_renpy_say`(机制) `add_performance_panel` `patch_android_tablet` `remove_translated` `setup_i18n` `unrpyc` `check_auto_trans` `check_crash_risks` `check_duplicate_translations` `check_label_issues` `check_translation_misuse` `check_type_safety` `check_ui_text` `lint_check` `make_glossary` `analyze` `check_assets` `sdk_common` —— 直接用。
- 【半通用 13】`linear_mode` `unify_name_translations` `autotranslate` `sync_namebox_translation` `add_fonts` `switch_default_language` `fix_lang_button` `check_func_text` `check_button_missing_translation` `lint_report` `lint_rpy` `optimize_assets` `urm_install`
- 【专用 8】`fix_missing_tags` `setup_fonts` `extract_say`+`merge_polish`+`screen_suspicious`（润色组三件套，作为管线整体使用）`direct_polish`（无 API 规则层机翻矫正）`screen_quality`（硬性质筛行，配合 screen_suspicious）`plan_batches`（润色切批+剧本提示词）`check_payload`（引流/汉化载荷只读检测）
- 【基础设施】`shared/backup.py`(幂等 .bak+原子写, fail-closed) `shared/rpy_syntax.py` `shared/allowlist.py`(免检白名单单一出处，四工具共用) `shared/generic_terms.py`(中文变体预过滤词表) `checks/common.py` `polish/_say_parse.py`(rpy_syntax 适配器)

### 新补登条目的边界

| 工具 | 边界 | 保守做法 |
|------|------|----------|
| `analyze.py` | 纯正则扫 labels/screens/引用，**不执行** Ren'Py 代码：动态生成的 label、init python 里注册的 screen 都会漏 | 当线索而非结论；关键路径用 `label` 子命令交叉验证 |
| `check_assets.py` | 只比对 `.rpy` 里字面量路径与磁盘文件，`Image("a.png", …)` 之外的构造式路径、运行时拼接路径查不到 | 孤设报告当清理线索，缺失报告优先信（漏报少）。两个例外：8.6 起 `config.image_directories` / `audio_directories` / `special_directory_map` 里的目录也会被引擎搜到，自定义过这些变量的工程先看 config 再判缺失 |
| `sdk_common.py` | SDK 探测走「向上查找」，在 monorepo 里可能命中同仓库的另一个 SDK（8.5 项目旁边放着 8.6 时尤其要确认实际命中的是哪版） | 发现版本可疑时显式传 `--sdk` 覆盖；翻译骨架必须用与目标游戏同版本的引擎（[sdk_config.md](sdk_config.md) 版本对锁） |
| `optimize_assets.py` | 缺 pngquant/jpegoptim/ffmpeg 时**逐文件降级为复制**，但如实报告并以退出码 1 表示「一个都没优化成」 | 看结尾的「成功优化 N 个」，别看「处理结束」那行就以为压过了 |
| `urm_install.py` | URM 安装/卸载/体检。**不下载**（第三方 URL 会漂移，代用户下是替它决定往游戏目录放可执行代码）；安装前门界：引擎 ≥6.99.14 + 非加密 .rpa（不满足直接拒绝）；卸载靠 `.urm_installed.json` 签名精确回滚，**绝不删未签名的文件**（用户手工放的 .rpy 会保留并提示）；URM 是 `.rpa` 而非 `.rpy`，别按 .rpy 方式处理 | 用户自行下载后 `--rpa <路径> --apply`；装上后游戏内按空格验证（quickmenu 齿轮图标）；**解不了画廊**（判据走 `_seen_ever`），开画廊用 unlock_patches.md |
| `setup_fonts.py` | 生成的配置要跟 `add_fonts.py` 的注入路径配套，两套并存易打架 | 新项目走 `setup_i18n.py --font-mode`，老项目已注入字体就别再跑 detect/config |
| `polish/` 三件套 | `extract_say` / `merge_polish` / `screen_suspicious` 是一条管线的三段，单跑任一段无意义；`screen_suspicious` 的 RULES 只覆盖常见翻译腔 | 整条跑；RULES 按项目文风增删 |
| `linear_mode.py` | 1104 行，三种模式（见下表），`modify` 只认 `get_event_list` + `Event(id=)` 事件表；`add` 检测到游戏已有线性机制时拒绝生成（`--force` 可越过） | 先 `analyze` 再选方式；输出是**半成品骨架**，`LM_STORY/LM_GATES` 必须人工定稿（生成器判断不了叙事结构） |

## 半通用条目的保守经验

| 工具 | 边界 | 保守做法 |
|------|------|----------|
| `linear_mode.py`（1816 行，三种模式，**实验性**）| **剧本门控（经验做法，未内置脚本）**：把路由标签 if/jump 链简化成「totaldays 达标 && 本天未播」写回剧本（FriendshipClub 式节点门控，需授权改原文件；条件简化会丢弃前置 flag → 剧情连续性可能有小跳跃）。**悬浮补丁（linear_mode.py add）**：单开关 + 回调顶层重定向；菜单仍需手点、repeatable 长对话场景不跳；**检测到 `game_mode`/`gamemode`/`gamemodelinear`/`label linear*`（含 `lineareventlist`）/`jump linear*`/事件表等内置线性机制时拒绝生成**（`--force` 才越过），并在提示里明说「不要改名停用原链后另写一份」，避免补丁与自带模式打架。**modify 专用**：只认 `get_event_list` + `Event(id=)` 事件表（LostInYou 自有机制）。add 的场景推导含 LostInYou 式桩标签与 `script.rpy` 命名假设（`--min-says/--include/--exclude/--list` 校正）；`extract_router` 能读 if/elif 全分支与缩进 label | 先 `analyze` 再选方式；路由链集中在单标签 → 用剧本门控（自行改写剧本，不要找现成脚本）；不想改原文件 → 悬浮补丁；有事件表 → modify；内置线性机制的游戏直接用自带入口，缺陷用 `lint` + 原文件最小修复 |
| `unify_name_translations.py` (v6) | 核心通用（不猜测变体，全靠外部 glossary）；残留 SKIP_FILES 默认名（项目根 `renpy_skip_files.json` 可覆盖）。`-t` 不再硬编码 `tl/schinese`：不传时从 `game/tl/` 推断唯一语言，多门语言直接报错要求指定（2026-12-15）。旧版 `unify_names_v2.py` 已移除。中文变体两步（`zh-discover`/`zh-apply`）只认「长度 ±1 且首/末字对齐」的字符证据，零字符重叠写法靠 AI `suggest` 且必须逐字可查 | 单语言项目可省 `--tl-dir`；多语言或想指定非唯一目标时显式传。术语表草稿先用 `names/make_glossary.py` 生成。zh-apply 默认要裁决标 `confirmed`，别用 `--auto` 跳过人工；落盘交给 `autotranslate apply`，不用本脚本的 `.fix_name_backup` |
| `make_glossary.py` | v3 只做确定性取证：Character 定义人名 → 草稿 JSON；strings 配对/碰撞/出现次数 → 证据 JSONL 与报告。**术语资格不脚本判定**，AI 略读流程见 translation_workflow.md「术语表精读」。判据学自 LinguaGacha glossary 技能（身份=资格，频率只是证据）。缺 openpyxl 时默认 xlsx 降级只出 JSON + 警告（显式 `--xlsx`/`--finalize` 仍 fail-closed）。2026-11-23：`--glossary-allow`/自动探测把术语表 `dst=保留原文` 的专名从「未翻译」报告里豁免（AfterDark 实测 57→18） | 草稿直接喂 `names/apply_glossary_body.py`（快速批改）；需逐条审核/中文变体/回滚走 `unify_name_translations.py`；AI 判定后的定稿才合并进正式术语表 |
| `autotranslate.py` | 唯一在线机翻协议为纯文本一行一句（不做 issues 反馈重译，纯规则校验不过落 warn，`--retry {failed,warn,all}` 重跑；JSON 仅保留 `apply --input` 文件回填）。`{...}` 标签原样发模型，`[...]` 变量与 `\n` 用 `{{Pn}}` 保护。DEFAULT_CONFIG 不内置端点（`--api-url` 或环境变量 `RENPY_TRANSLATE_API_URL` 提供 OpenAI 兼容端点），默认方向简中，提示词是 Galgame 中文化专用文本 | 端点与密钥走环境变量（`RENPY_TRANSLATE_API_URL` / `RENPY_TRANSLATE_API_KEY`）；目标语言用 `--target-language`（语言码或英文名）或 `RENPY_TRANSLATE_TARGET_LANGUAGE` 覆盖，**不必改源码**；思考模型（如 Spark）先关思考再跑 |
| `sync_namebox_translation.py` | 默认目标 `script_translated.rpy`、术语表 `导出_术语表.xlsx` 是自家命名约定 | 永远先看试运行输出（默认不写，`--apply` 才落盘） |
| `add_fonts.py` | 只认 setup_i18n 生成的 `fonts_common.rpy` 与 4 个自家 define 变量名 | 先跑 `setup_i18n.py`，否则拒绝写入是预期行为 |
| `switch_default_language.py` | 依赖 setup_i18n 的 language_selector marker 注释格式 | 同上，配套使用 |
| `fix_lang_button.py` | 只识别 `action Language("x")` 形态的语言按钮（含 `action [ Language(...) ]` 数组写法）；只注入/修复，不新建语言切换入口；按钮显式写明时可能读不到 | 默认试运行看报告；`--apply` 才落盘（自动 .bak）；无语言入口的项目先跑 setup_i18n；按钮文本只用字面量字符串才安全注入 |
| `check_func_text.py` / `check_button_missing_translation.py` | `SCREEN_CALL_KW`（common.py）内置的 screen 名（`game_menu`/`heading`/`settings_item`/`tab_button`）同样非 Ren'Py 标准组件，是历史项目验证过的自定义调用名；游戏用其他自定义名时会漏报 | 放项目根目录的 `checks/renpy_screen_calls.json`（见 `.example`），**不要改代码**。注意只匹配**带括号的调用**（`heading("…")`），字面量 `heading "…"` 不属于此规则 |
| `lint_report.py` / `lint_rpy.py` | 语言已参数化但仍默认 schinese | 非简中项目必须显式传 `-l <lang>`，否则检测不到条目 |

## 专用条目（当经验，不当工具）

- `fix_missing_tags.py`：框架（丢失标签 A-F 分类 + manual_fixes.json 流程）可复用，但 MANUAL_OVERRIDES 49 条 (文件,行号)、ITALIC_MAP 全部绑定 Tomori 系项目。换游戏只把它当 dry-run 报告生成器，逐条人工处理。
- 历史脚本 `unify_names_v2.py`、`fix_name_inconsistencies.py`（deprecated）已于 2026-10-03 移除：均绑定特定游戏角色表，人名统一一律用 `unify_name_translations.py` (v6)。

## 写操作风险表（2026-10-02 P1 修补后）

| 操作 | 状态 |
|------|------|
| `tl_check.py --fix` | ✅ 已修：原子写 + 首次 .bak（fail-closed） |
| `add_performance_panel.py --remove` | ✅ 已修：删除前先 create_bak |
| `sync_namebox_translation.py` | ✅ 已修：默认试运行，`--apply` 才写 |
| `fix_lang_button.py` | ✅ 新建即合规：默认试运行、`atomic_write_text(backup=True)` 写前 .bak、幂等（已有目标语言则跳过） |
| `lint_report.py` / `lint_rpy.py` | ✅ 已修：`-l/--lang` 参数化（默认 schinese；换语言必须显式传） |
| `check_button_missing_translation.py` | ✅ 已修：复制函数改回 `from common import`，SCREEN_CALL_KW 单点维护 |
| 其余全部写路径 | 均有 .bak / 备份目录 / dry-run / fail-closed |

> 注意：`tl_check --fix` 回写会把 UTF-8 BOM 去掉（原行为即如此，Ren'Py 不受影响）。

## 引擎版本经验

- `config.label_callbacks`（列表）为 8.x 形态；7.x 只有单数 `config.label_callback`，旧版访问列表名直接抛 "not a known configuration variable"（7.4.8.1895 实测崩 init；官方 changelog 确认改名）。给不确定版本的游戏写补丁：先 try 列表再回退单数并链式调用。
- init 阶段也会触发 label 回调（如 `gui.init()` → `_style_reset`），此时 `default` 变量未建立，读 store 一律 `getattr` 兜底 + 整体 try。
- **屏幕体读 store 变量也必须走 getattr 助手**：7.4.8 的 `Default.set_default` 只对「不在存档 `_defaults_set`/`ever_been_changed` 里」的变量落地（ast.py 实证）；换补丁版本后读旧存档时，同名变量会被跳过 default 又不存在 → `NameError`。避免屏幕与 default 变量同名，读一律 `getattr(renpy.store, "x", fallback)`。
- **回调/兜底 except Exception 会吞 `renpy.jump`**：7.4.8 的 `renpy.jump()` 就是 `raise JumpException`（exports.py L1902 实证）；包裹 jump 的 try 必须先 `except JumpException: raise` 再 `except Exception`，否则自动跳转变「报 error 不跳转」（Sensei Overnight 实测）。
- **官方线性模式的另一种形态**：`gamemodelinear = True/False` 赋值 + 事件 junction 处 `if gamemodelinear == True:` 门控（FriendshipClub 式，170+ 处），入口标签常叫 `lineareventlist` / `lineareventlistchp2`。analyze 已加「模式变量赋值 / linear 开关判定 / `label linear*` / `jump linear*`」四类标记检测它；这类游戏直接用自带线性模式（开局选 Linear），**不要叠我们的 add 补丁，也不要把自带链改名 `.bak` 后另写一份**——链有缺陷就在原文件里最小修复（2026-12 教训：一行 flag 编号错位，换来一次整套替换 + 手工恢复）。
- 旧引擎发行版验证优先用游戏自带解释器：`cd <游戏根> && lib/<平台>/python.exe <启动>.py . lint`（比本机新 SDK lint 更真实，新 SDK 会把 7.x 的非法 config 当合法）。
- Ren'Py `[]` 插值不支持算术（`[lm_pos+1]` NameError），先 `$` 算好再传。


## 本 skill 不保障什么（未实现清单，2026-12-21 补）

> 借鉴 for-the-plot 的写法：「没写的保护，误以为有」比知道没有更糟。下列都不做，
> 别把它们当成默认保障。

- **不保证游戏能跑**：所有只读检查只能证伪，不能证明「能跑通」；要实机 / `test` 跑一段才算（实验性功能的验证口径同此）。
- **写入后不自动编译**：写类工具落盘后不会自动跑 SDK lint / compile；终验得自己跑（≥8.0：`cli.lint` / `cli.compile`；7.x 走游戏自带解释器）。
- **没有统一一键回滚**：`.bak` 就在被改文件旁（首次写前生成、fail-closed），回滚 = 手工换回；个别工具自带 restore（`patch_android_tablet restore`、`unify_name_translations` 回滚）。
- **写入前不做 round-trip 校验**：不会把要写的 .rpy 回读 parse 再比对；依赖各自的前置 validate + 写后跑 `tlcheck` / `all`。
- **没有跨工具的失败总账**：`autotranslate` 的 failed + error 写在使用者缓存里，`polish` 的待决写 `decisions_pending.md`——没有统一汇总。
- **翻译质量没有自动判定**：MQM 打分 / 抽样仍靠人 / 模型（`audit_sample`），机器规则只做定位。

---

## 外部工具接入策略（一站式 ≠ 全部自己维护）

本 skill 对用户保持「一个入口说完所有需求」，但**不把第三方工具源码集成或魔改进仓库，也不静默下载**：

1. **不 vendor、不 fork 魔改**：魔改第三方源码意味着每次上游发版都要手工合并，维护负担不可持续；且存在许可证边界（例如 AiNiee 属 AGPL-3.0 系，本仓库为 MIT，只借鉴思路或外部调用，不复制源码）与 exe/zip 捆绑带来的杀软误报、跨平台问题。
2. **不静默下载**：包括 SDK 和外部工具。缺失时只 `shutil.which` 探测，给用户一条明确的安装命令（如 `pipx install rpycdec`），经用户同意才执行；用户不装就走内置兜底路径，不静默跳过也不硬报错卡死。
3. **外部 CLI 走黑盒薄桥接**：只写参数转换 + subprocess 调用 + 输出汇总（不 import 其内部源码），上游升级用包管理器升级即可。适用：解包/反编译/存档转换可桥接 `rpycdec` 或固定版 `unrpyc` + `unrpa`；大批量长挂机 API 机翻可用 AiNiee-Next CLI。内置 `autotranslate.py` 退居轻量补漏，不继续加多引擎平台功能。
4. **MCP 只在宿主已连接时路由**：实机截图、控件坐标/重叠/对比度检查可路由 RenForge；流程图、dead ends、重命名可路由 RenPy MCP；大批量机翻可路由 AiNiee MCP。宿主没接对应 MCP 就不强求用户装，直接退回内置方案（`renpy.py test` + SDK lint、`autotranslate.py` 等）。**例外警示**：RenForge 默认会自动查找甚至自动下载 SDK，调用其工具前必须先向用户说明这一点，不得借它违背「不静默下载 SDK」铁律。
5. **核心护城河不外包**：`tl` 标签/插值/`!t` 三级质检、术语锁、名字栏全串匹配、载荷扫描（保 `config.replace_text`）、`.bak` + 原子写——这些是社区工具不做的差异化能力，继续自研维护。
