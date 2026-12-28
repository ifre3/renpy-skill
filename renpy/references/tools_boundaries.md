# renpy-tools 工具包边界与通用性（保守使用经验）

> 位置：skill 内置 `scripts/`。本页记通用度、边界与接入策略；具体参数以脚本 `--help` 和 `scripts/INDEX.md` 为准。
> 用法原则：**只读小工具直接跑；半通用先看本页再调参；重工作流按主链跑；专用条目当经验用，不当现成轮子。**

## 定位分层与通用度

`scripts/` 对 AI 分两层定位：**小工具**（只读检查、轻量修补，单命令进出、默认只读或试运行）与**重工作流**（机翻主线、线性模式改造，按工序执行；润色/审稿为轻编排批次链，细则见 `translation_workflow.md` / `scripts/linear/README.md` / `translation_polish.md`）。全量脚本清单见自动生成的 `scripts/INDEX.md`，此处只记通用度与边界，不抄全量目录、不写死数量。

- 【只读小工具】`tl_check` `check_charname_translation` `check_translation_integrity` `check_untranslated` `check_tl_coverage` `check_auto_trans` `check_crash_risks` `check_duplicate_translations` `check_label_issues` `check_translation_misuse` `check_type_safety` `check_ui_text` `check_payload` 等 `checks/` 检查器，以及 `analyze`（正则结构分析）：只报告不改文件（显式导出参数除外）。
- 【通用写入/修补小工具】`fix_translation_comments` `patch_renpy_say` `add_performance_panel` `patch_android_tablet` `remove_translated` `setup_i18n`：跨项目直接用，遵守 `--apply` 与 `.bak` 安全网。
- 【半通用，先看下表再调】`unify_name_translations` `autotranslate` `sync_namebox_translation` `add_fonts` `switch_default_language` `fix_lang_button` `check_func_text` `check_button_missing_translation` `lint_report` `lint_rpy` `optimize_assets` `urm_install`。
- 【重工作流，按主链跑】`linear_mode`（见下表，实验性改造 + 审计链）、`autotranslate`（机翻主线的纯文本管线，接口简单但含批次/缓存/重试；同时是润色/审稿的唯一回填通道）。
- 【轻编排批次链】`polish/`（`plan_batches.py --mode polish|review` 切场景剧本块产 prompt → AI 只写改动 `fixes` → `merge_polish.py` 补锚点做薄格式转换 → `autotranslate.py apply` 唯一写回）。前两步只写 `-o` 目录与统一账本，不碰 `tl` 文件；回填步骤不可跳过 `--dry-run` 核对。
- 【专用/经验向】`fix_missing_tags`（高置信映射修补；代码默认空覆盖表，项目专属表走 `--overrides` 外部 JSON；结构性丢标签优先 `tlcheck --fix --settle`）。
- 【基础设施】`shared/backup.py`（幂等 `.bak` + 原子写，fail-closed）、`shared/rpy_syntax.py`、`shared/allowlist.py`（免检白名单单一出处）、`checks/common.py`、`polish/_say_parse.py`，以及 `renpy-tools-cli.py`（门面）、`sdk/cli.py`（SDK Python 门面）。

### 新补登条目的边界

| 工具 | 边界 | 保守做法 |
|------|------|----------|
| `analyze.py` | 纯正则扫 labels/screens/引用，**不执行** Ren'Py 代码：动态生成的 label、init python 里注册的 screen 都会漏 | 当线索而非结论；关键路径用 `label` 子命令交叉验证 |
| `check_assets.py` | 只比对 `.rpy` 里字面量路径与磁盘文件，`Image("a.png", …)` 之外的构造式路径、运行时拼接路径查不到 | 孤设报告当清理线索，缺失报告优先信（漏报少）。两个例外：8.6 起 `config.image_directories` / `audio_directories` / `special_directory_map` 里的目录也会被引擎搜到，自定义过这些变量的工程先看 config 再判缺失 |
| `sdk_common.py` | SDK 探测走「向上查找」，在 monorepo 里可能命中同仓库的另一个 SDK（8.5 项目旁边放着 8.6 时尤其要确认实际命中的是哪版） | 发现版本可疑时显式传 `--sdk` 覆盖；翻译骨架必须用与目标游戏同版本的引擎（[sdk_config.md](sdk_config.md) 版本对锁） |
| `optimize_assets.py` | 缺 pngquant/jpegoptim/ffmpeg 时**逐文件降级为复制**，但如实报告并以退出码 1 表示「一个都没优化成」 | 看结尾的「成功优化 N 个」，别看「处理结束」那行就以为压过了 |
| `urm_install.py` | URM 安装/卸载/体检。**不下载**（第三方 URL 会漂移，代用户下是替它决定往游戏目录放可执行代码）；安装前门界：引擎 ≥6.99.14 + 非加密 .rpa（不满足直接拒绝）；卸载靠 `.urm_installed.json` 签名精确回滚，**绝不删未签名的文件**（用户手工放的 .rpy 会保留并提示）；URM 是 `.rpa` 而非 `.rpy`，别按 .rpy 方式处理 | 用户自行下载后 `--rpa <路径> --apply`；装上后游戏内按空格验证（quickmenu 齿轮图标）；**解不了画廊**（判据走 `_seen_ever`），开画廊用 unlock_patches.md |
| `setup_fonts.py` | 生成的配置要跟 `add_fonts.py` 的注入路径配套，两套并存易打架 | 新项目走 `setup_i18n.py --font-mode`，老项目已注入字体就别再跑 detect/config |
| `polish/` 批次脚本 | `plan_batches` 切场景块生成 prompt 与批次池；`merge_polish` 只补锚点不拦标签 | 润色用 `--mode polish`，查错译用 `--mode review`；标签与变量保护交给 `autotranslate.py apply` |

## 半通用条目的保守经验

| 工具 | 边界 | 保守做法 |
|------|------|----------|
| `linear_mode.py`（**实验性，冻结 add/modify 扩张**，重工作流）| `add`：单开关 + 回调悬浮补丁骨架（只新增 `game/zzz_linear_mode.rpy`，不改原脚本，删除即还原；菜单仍需手点等边界见 `linear/README.md`）；`modify`：只认 `get_event_list` + `Event(id=)` 事件表；检测到 `game_mode`/`gamemodelinear`/`label linear*`/`jump linear*`/事件表等自带线性机制时拒绝生成（`--force` 才越过，**本 skill 禁止加 `--force`**）。剧本门控（把 if/jump 路由链简化重写进原文件）是经验做法，需另行授权且可能丢前置 flag | 默认路线：只读 `analyze` / `lint` + 由 AI 按 `sandbox_linear_design.md` 配方直接写最小独立 `.rpy`（或接管原导航层调度器）；`add`/`modify` 仅作实验性参考兜底，不再为其加通用场景推导规则。`add` 产出的 `LM_STORY`/`LM_GATES` 必须 AI/人工定稿并用同版本引擎 `test` 实跑一段，不当现成轮子 |
| `unify_name_translations.py` (v6) | 核心通用（不猜测变体，全靠外部 glossary）；残留 SKIP_FILES 默认名（项目根 `renpy_skip_files.json` 可覆盖）。`-t` 不再硬编码 `tl/schinese`：不传时从 `game/tl/` 推断唯一语言，多门语言直接报错要求指定（2026-12-15）。旧版 `unify_names_v2.py` 已移除。中文变体两步（`zh-discover`/`zh-apply`）只认「长度 ±1 且首/末字对齐」的字符证据，零字符重叠写法靠 AI `suggest` 且必须逐字可查 | 单语言项目可省 `--tl-dir`；多语言或想指定非唯一目标时显式传。术语表草稿先用 `names/make_glossary.py` 生成。zh-apply 默认要裁决标 `confirmed`，别用 `--auto` 跳过人工；落盘交给 `autotranslate apply`，不用本脚本的 `.fix_name_backup` |
| `make_glossary.py` | v3 只做确定性取证：Character 定义人名 → 草稿 JSON；strings 配对/碰撞/出现次数 → 证据 JSONL 与报告。**术语资格不脚本判定**，AI 略读流程见 translation_workflow.md「术语表精读」。判据学自 LinguaGacha glossary 技能（身份=资格，频率只是证据）。缺 openpyxl 时默认 xlsx 降级只出 JSON + 警告（显式 `--xlsx`/`--finalize` 仍 fail-closed）。2026-11-23：`--glossary-allow`/自动探测把术语表 `dst=保留原文` 的专名从「未翻译」报告里豁免（AfterDark 实测 57→18） | 草稿直接喂 `names/apply_glossary_body.py`（快速批改）；需逐条审核/中文变体/回滚走 `unify_name_translations.py`；AI 判定后的定稿才合并进正式术语表 |
| `autotranslate.py` | 在线只有纯文本协议（模型出一行一句译文；`plain_text.py` 保护/还原标签与变量，行数不齐二分拆批），旧 JSON 输出开关已删除；`apply --input` 仍吃外部 JSON 文件回填。`{...}` 标签原样发模型，`[...]` 变量与 `\n` 用 `{{Pn}}` 保护。`DEFAULT_CONFIG` 不内置端点（`--api-url` 或环境变量 `RENPY_TRANSLATE_API_URL`），提示词偏 Galgame 翻译 | 定位为本机小模型（LM Studio）或自有 OpenAI 兼容 API 的初翻/补漏工具（与 AI 直接翻、外部工具并列三选一，见 `translation_workflow.md` §3.0）。端点与密钥走环境变量（`RENPY_TRANSLATE_API_URL` / `RENPY_TRANSLATE_API_KEY`）；目标语言用 `--target-language` 或 `RENPY_TRANSLATE_TARGET_LANGUAGE`；思考模型关思考（脚本默认带 `reasoning_effort="none"`） |
| `sync_namebox_translation.py` | 默认目标 `script_translated.rpy`、术语表 `导出_术语表.xlsx` 是自家命名约定 | 永远先看试运行输出（默认不写，`--apply` 才落盘） |
| `add_fonts.py` | 只认 setup_i18n 生成的 `fonts_common.rpy` 与 4 个自家 define 变量名 | 先跑 `setup_i18n.py`，否则拒绝写入是预期行为 |
| `switch_default_language.py` | 依赖 setup_i18n 的 language_selector marker 注释格式 | 同上，配套使用 |
| `fix_lang_button.py` | 只识别 `action Language("x")` 形态的语言按钮（含 `action [ Language(...) ]` 数组写法）；只注入/修复，不新建语言切换入口；按钮显式写明时可能读不到 | 默认试运行看报告；`--apply` 才落盘（自动 .bak）；无语言入口的项目先跑 setup_i18n；按钮文本只用字面量字符串才安全注入 |
| `check_func_text.py` / `check_button_missing_translation.py` | `SCREEN_CALL_KW`（common.py）内置的 screen 名（`game_menu`/`heading`/`settings_item`/`tab_button`）同样非 Ren'Py 标准组件，是历史项目验证过的自定义调用名；游戏用其他自定义名时会漏报 | 放项目根目录的 `checks/renpy_screen_calls.json`（见 `.example`），**不要改代码**。注意只匹配**带括号的调用**（`heading("…")`），字面量 `heading "…"` 不属于此规则 |
| `lint_report.py` / `lint_rpy.py` | 语言已参数化但仍默认 schinese | 非简中项目必须显式传 `-l <lang>`，否则检测不到条目 |

## 专用条目（当经验，不当工具）

- `fix_missing_tags.py`：只作高置信映射修补（HTML/size/w/i/s）与 dry-run 人工清单生成。原先内置的 Tomori 系 `MANUAL_OVERRIDES` 行号表已全部清空（防跨游戏同名文件同行号误改）；确需逐条覆盖时用 `--overrides overrides.json`（格式 `{"相对文件:行号": [["查找", "替换"]]}`，键统一正斜杠路径）。结构性标签/插值还原优先 `tlcheck --fix --settle`（走 `checks/tag_repair.py` 以原文注释为真值）。默认人工清单落 `<游戏根>/.cache/fixtags_manual.json`。
- 历史脚本 `unify_names_v2.py`、`fix_name_inconsistencies.py`（deprecated）已于 2026-10-03 移除：均绑定特定游戏角色表，人名统一一律用 `unify_name_translations.py` (v6)。

## 写操作与下载安全网（现行口径）

- 自研写入类统一要求：**默认 dry-run/试运行，`--apply` 落盘，首次写前 `.bak`（fail-closed，备份失败即停）+ 原子替换**，幂等可重跑。个别工具另有快照或 restore（`patch_android_tablet restore`、`unify_name_translations --rollback`），但没有跨工具统一一键回滚（见下节）。
- `tl_check --fix` 回写会把 UTF-8 BOM 去掉（Ren'Py 不受影响）；`lint_report.py` / `lint_rpy.py` 默认 `-l schinese`，非简中项目显式传 `-l <lang>`。
- **反编译无下载例外**：`scripts/unrpyc.py` 自 2026-12-27 起改为纯本地子进程薄桥接（只调本机 PATH 中的 `rpycdec` 或 `--unrpyc-script` 指定的本地文件），**不再下载源码、不再维护镜像与哈希表、不 import 第三方模块**；默认跳过已有 `.rpy`（`-c` 才覆盖）。缺工具返回退出码 `2` 并给安装提示。简单场景优先 AI 直接调外部 CLI（先 `--help`）或仓库外 `renpy-script-decompile` 技能。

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
- **没有跨工具的失败总账**：`autotranslate` 的 failed + error 写在使用者缓存里；润色/审稿的批次进度已统一走 `state_ledger`（`state show --flow polish|review` 可查），但跨工具的机器检查报错仍需跑 `all` 汇总。
- **语义质量没有自动判定**：对错译与语气把关仍靠人 / 模型对照原文审稿（`polish --mode review`），机器规则只做定位与结构校验（`tlcheck --score` 仅作只读记分参考）。

---

## 外部工具接入策略（一站式 ≠ 全部自己维护；2026-12-27 线上核查更新）

本 skill 对用户保持「一个入口说完所有需求」，但**不把第三方工具源码集成或魔改进仓库，不静默下载，也不为单次任务新写复杂桥接脚本**。

### 0. 维护精力最少的选型顺序（先查网上 → 再选最短路径）

1. **先查网上现况再写代码**：遇到解包、反编译、机翻、标签修复、线性模式需求，先查官方文档、PyPI/GitHub Release、Wiki 和最新 issue（记录核查日期与版本号）。旧笔记和旧 issue 经常已过期（本次实测：rpycdec #15 在 v0.2.0 已由作者回复修复，但仓库旧文档还写着 8.4+ 会崩）。
2. **官方同版本 CLI / 运行时机制优先**：官方 CLI 页明确警告 **“The CLI isn't a stable interface”**（不同 Ren'Py 版本可能变），所以调用时锁死目标游戏同版本 SDK（7.x 直接用游戏发行版自带解释器），不要为了省事拿本机最新版 SDK 硬套。核过的官方命令（[renpy.org/doc/html/cli.html](https://www.renpy.org/doc/html/cli.html) / [官方 cli.rst](https://github.com/renpy/renpy/blob/master/sphinx/source/cli.rst)）：
   - 脚本验证：`renpy.py <proj> lint --error-code --all-problems`（另有官方开关 `--check-unclosed-tags`、`--no-orphan-tl`；覆盖范围随引擎版本变，先看该版本 `--help`）。
   - 翻译骨架与缺口：`renpy.py <proj> translate <lang> --count`（只报缺句不写文件）、`translate <lang>`（保留已有译文补空）、`dialogue <lang> --strings`（导出 `dialogue.tab` 供审校，不建 tl 文件）、`extract_strings`。
   - 实机验证：`renpy.py <proj> test`（官方 testcase，配合 `--savedir` 隔离存档）或发行版解释器 `lint`。
   - 官方 strings 收集法（`RENPY_LANGUAGE` + `RENPY_UPDATE_STRINGS`）来自官方翻译文档（[translation.html](https://doc.renpy.cn/zh-CN/translation.html)），比自写解包/导出器简单得多，rpyc-only 游戏优先用。
3. **现成外部 CLI 直接跑（AI 子进程 + `--help`），优先于新写 Python 桥接脚本**：外部 CLI 参数同样会漂。本次线上核查发现：`rpycdec` PyPI 0.2.0 版本的子命令是 `rpycdec decompile` / `unrpa` / `extract-translate`，而 GitHub 主分支 README 已改为 `rpycdec rpyc decompile` / `rpa unpack` / `translate extract`。因此：
   - 简单一两步命令由 AI 直接 `subprocess` 跑，先 `--help` 确认本机版本参数，跑完解析结果即可，**不进 `scripts/`**。
   - 确需写桥接（如保留 `unrpyc` 子命令兼容）时必须：黑盒子进程、不 import 第三方内部模块、不静默下载、缺工具只给安装命令；如已有测试钉住或接口漂移频繁，优先提示用户直接跑外部命令。
4. **隔离安装第三方 Python 工具**：如 `rpycdec` wheel 会安装假 `renpy` / `store` 包（官方 README 明确要求避开装有真实 Ren'Py 的环境），优先 `pipx install rpycdec==0.2.0` 或独立 venv；缺工具经用户同意才安装，不装则退回官方 strings 收集法、`config.replace_text` 或已装的其他工具。

### 1. 反编译 / 解包 / 存档（走现成黑盒，不养下载器）

- **首选本机已装 `rpycdec` 或 `unrpyc`，或仓库外 `renpy-script-decompile` 技能**。
  - `rpycdec`：PyPI 0.2.0（2026-09-20，MIT，Python ≥3.10）官方测试覆盖 7.6.3 / 8.2.3 / 8.4.1 / 8.5.3；issue #15 作者回复已在 v0.2.0 修复并纳入回归语料。子命令与参数以 [PyPI 页](https://pypi.org/project/rpycdec/) 和本机 `--help` 为准。
  - 存档与解包：rpycdec 同时覆盖 RPA 解包/打包、APK 提取与存档 JSON 往返（含重签名），比分别装 `unrpa`（PyPI 2.3.0 停在 2019 年且 GPLv3）再拼反编译更省事。
  - 翻译模板提取**禁用 `rpycdec extract-translate`**（2026-12-27 在 Ren'Py 8.5.3 项目的 0.2.0 实测复现问题）：它会把 `game/tl/` 下已有的各语言译文也当成原文一起抽取（自带 70 句英文、含 13 种语言 tl 的示例项目被抽出 910 句对白），并在 `-o` 下生成 `tl/<lang>/game/script.rpy` 和 `tl/<lang>/game/tl/czech/script.rpy` 这类多套一层 `game/`、混入其他语言路径的目录。改用官方 `renpy.py <项目> translate <lang>`（需磁盘 `.rpy`）或 strings 收集法（见 `translation_workflow.md` §2/§3.0 短路径配方）。
  - **官方 `translate` 在纯 `.rpyc` 项目上只产 `common.rpy`**（同日本机实测：目录里只有 5 个 `.rpyc` 无 `.rpy` 时退出码仍为 0，但不生成 `script.rpy` 等对白块，因为翻译生成器读磁盘 `.rpy` 源文件）。纯编译游戏要么先 `unrpyc` / `rpycdec decompile` 补出 `.rpy` 再跑 `translate`，要么直接用 strings 收集法。
  - 安全边界：`.rpyc` / `.rpa` / `.save` 含 pickle，只处理用户授权且来源可信的文件。8.6 新魔数产物见 `player_tools.md` 实验性提示。

### 2. 大批量外部初翻（AiNiee / LinguaGacha 等）：skill 不整合专业初翻流程，由用户选择外部工具或内置补译

> **分工口径（2026-12-27 用户明确）**：本 skill **不整合专业翻译初翻流程**。遇到整游初翻需求，在开工确认门直接询问用户：① 是否自行下载/使用 AiNiee、LinguaGacha 等专业工具（用户自装自配 key，优先在工具自身界面/CLI 跑完初翻，交回本 skill 做质检、术语统一、补漏与润色；已装且用户要求时才黑盒子进程调用，绝不静默安装）；② 还是用本 skill 的**补译工具**（`autotranslate.py` 本地/自有 API 补译或宿主 AI `scan`+`apply` JSON 回填）。

**「只下载必要部分 / 仿写必要工具」评估结论（2026-12-27 对 v0.155.0 Windows zip 做 HTTP Range 目录解析 + 读取公开构建脚本核实，未下载整包）：默认不做部分抽包，也不重写它的私有解析器。**
- **部分下载省不了多少**：Release 没有 CLI 独立包（整包 `Windows_x64.zip` 约 203.7 MB）。`cli.exe` 压缩后不足 1 MB，公开 `buildtools/builder/cli/main.go` 证实它只是用 `subprocess` 拉起同目录 `app.exe --cli` 的转发器；`app.exe` 是 Electron 主程序（压缩约 112.6 MB），`cli-entry.ts` 注释明确任务必须加载 Electron 宿主。用 HTTP Range 只抽运行必需文件、砍掉字体/locales/界面 pak，压缩量仍约 **171.7 MB（只占整包省约 15% / 约 32 MB）**——为省这点量去维护远端 zip Range 抽取器不划算。
- **Ren'Py 核心能力不在可单读的 Markdown 里**：该版 `package.json` 自述已是 "All-in-One Translation AGENT Harness"（基于 `@earendil-works/pi-ai` 与内置 `uv` 驱动 Agent 现场跑脚本）；`builtin/skills/renpy/` 只有 `SKILL.md` + `rpy.md` + `tl.md` 三份说明，没有独立翻译脚本。真正的目录解析与 `.rpyc` 二进制改写、`tl` 基线生成都在打包进 `app.asar` 的后端里；默认交付模式是移走 `.rpy`、改写 `.rpyc` 的覆盖式翻译包。
- **不装它时的短路径**：按 `translation_workflow.md` §3.0 的初翻二选一执行——用户愿装外部工具就用 AiNiee/LinguaGacha 初翻后交回 skill 质检；不愿装才用本 skill 补译工具（`rpycdec`/`unrpa` 补源码或官方 `translate` 基线 → `autotranslate` 补译/AI JSON 回填 → `tlcheck`），外加本 skill 的字体/名字框工具（`config.font_replacement_map` 与 `style western → unicode` 本就是官方机制，写配方即可，不用抄实现）。
- 另核实一处引擎机制（Ren'Py 8.5.3 源码 `renpy/text/text.py` 中 `kind == TEXT` 时调用 `renpy.config.replace_text`）：`config.replace_text` 确实在文本按标签切分后对**纯文本片段**回调，含标签整句不会一次性命中——用它做整句替换兜底时必须清楚这一边界（本仓库 `payloadscan` 即为此设）。
- 若用户**已自行安装** LinguaGacha 且明确要调用，再按下面的黑盒规则执行：

线上核查来源：[neavo/LinguaGacha README](https://github.com/neavo/LinguaGacha)、[CLIMode Wiki](https://github.com/neavo/LinguaGacha/wiki/CLIMode)、[BestPracticeForRenPy Wiki](https://github.com/neavo/LinguaGacha/wiki/BestPracticeForRenPy)（核查于 2026-12-27，README 标最新版本 v0.155.0，2026-12-25）：

- **能力确实对口**：原生支持完整 Ren'Py 游戏目录（含 `.rpa`、自动解包/反编译/补字体），支持交付「覆盖式翻译包」或「独立 `tl` 语言包」；有无人值守 CLI：
  - Windows：`cli.exe translate -i <游戏目录> -t ZH -o <输出目录> [-c <config.json>]`；macOS `LinguaGacha --cli ...`；Linux `./LinguaGacha.AppImage --cli ...`。
  - 自定义任务：`cli.exe run -p "<明确写明交付独立 tl 语言包等要求>" -t ZH -o <输出目录>`。
  - 配置：默认只读复用桌面端 `userdata/config.json` 的模型/密钥设置；stdout 是 JSONL 事件流，**必须同时检查退出码 `0` 且收到 `finished` 事件 `status: "done"`**（退出码 1 运行失败、2 参数错误；`finished.outputs` 给实际落盘目录）。
- **硬限制（必须如实告知用户）**：
  1. **许可证**：作者明确「保留所有权利，源码仅作展示用途，禁止一切形式的集成、修改、分发、转售或二次开发」。因此 **skill 绝不复制源码、绝不「简单仿写」它的解析/保护/管线逻辑、绝不打包或代下载它的可执行程序**；只能在用户已自行安装并配置好后，经用户选择作为外部进程命令直接调用（也不在本 skill 里为它新写永久封装代码）。README 另要求发布用其翻译的作品时**显著提及 LinguaGacha**，发布前向用户说明（商用条件以作者当期条款为准）。
  2. **会动输入目录 + 默认交付是覆盖式**：官方 Wiki 明确 `translate` 传游戏目录时，解包/准备阶段**可能改动磁盘上的输入游戏目录**（`-o` 只决定导出位置，清理临时工程不回滚对原目录的解包改动）；且交互提问在 CLI 下自动选第一项推荐项，默认导出模式又是「覆盖式翻译包」，独立 `tl` 语言包是第二种模式。
  3. **因此安全用法只有两条**：① 先把干净游戏**完整复制一份副本**，在副本上跑 `translate`（接受覆盖式就再用副本验证）；② 要非破坏的独立 `tl` 包时，优先用 `run -p` 在提示词里写明「生成标准 `game/tl/<lang>/` 独立语言包，不覆盖原脚本」并核对 `finished.outputs` 里确实是 `tl` 目录。完成后仍需跑本 skill 的 `tcheck` 和官方同版本引擎 `lint` / `test` 验收。

### 3. 通用纪律（许可证、MCP 与自研护城河）

1. **不 vendor、不 fork 魔改、不抄受限源码**：上游发版合并与许可证冲突都是持续维护税（如 AiNiee 为 AGPL-3.0 系、LinguaGacha 源码禁二次开发，本仓库为 MIT——只黑盒调用或借鉴非代码层的事实经验，不复制实现）。
2. **MCP 只在宿主已连接时路由**：实机截图、控件坐标/重叠/对比度检查可路由 RenForge；流程图、dead ends、重命名可路由 RenPy MCP；大批量机翻可路由 AiNiee MCP。宿主没接就不强求用户装。**例外警示**：RenForge 默认会自动查找甚至自动下载 SDK，调用其工具前必须先向用户说明。
3. **核心护城河继续自研，其余冻结扩张**：`tl` 标签/插值/`!t` 三级质检、术语锁、名字栏全串匹配、载荷扫描（保 `config.replace_text`）、`.bak` + 原子写——这些社区工具做不好或需要结合本流程，继续维护但**不再盲目加规则**。
4. **新代码准入四问（答不满就不写新脚本）**：① 网上/官方/已装 CLI 是不是一条命令就能做？② 写成 references 配方让 AI 现场改 `.rpy` 是不是更简单？③ 不 vendor 许可证允不允许？④ 半年后上游变了，删掉它会不会比修它更省事？——新脚本优先写「小而纯的函数」，重流程默认沉淀为文档配方。
5. **快速找同类工具 / skill**：先按 [community_playbook.md](community_playbook.md) §一·补 的实测渠道清单查（`skills.sh` API + GitHub 搜索 + skillmd 预览 + 本机已有 skill 目录最快），别在返回热榜的通用语义商店上空耗。
