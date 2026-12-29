---
name: renpy
version: 1.3.0
description: "Ren'Py 视觉小说技能：汉化翻译、润色质检、术语锁、字体补字、打包分发、解包存档、写游戏（含线性模式）与排错。要汉化 galgame、修字体方块、给沙盒加线性模式、打包 APK、解包 rpa 或加画廊时用它。Ren'Py localization / VN translation."
compatibility: "renpy>=7.4（>=8.0 为完整验证范围；7.x 走发行版自带解释器验证）"
metadata:
  openclaw:
    emoji: 🛠️
    permissions: ["file.read", "file.write", "exec"]
    os: ["windows", "linux", "darwin"]
---

# Ren'Py — 全栈技能

统一 CLI：`python scripts/renpy-tools-cli.py <子命令> <项目路径>`（`list` 看全部分组子命令，全量脚本见 [scripts/INDEX.md](scripts/INDEX.md)）。
**请求模糊时**：先跑只读体检 `python scripts/renpy-tools-cli.py all <项目> [-l schinese]`——全部能跑的只读检查并发跑，默认只打结论与最多 3 条证据（原文落 `<项目>/.cache/audit/`，`-v` 打全文，`--json` 出机器汇总）。退出码 1 = 查出问题，不是崩溃。

## 场景路由（唯一意图入口表，按类别查）

| 类别 | 场景与分支判据 | 动作入口 | 细则 |
|------|---------------|----------|------|
| 体检排错 | 项目体检 / 闪退 / 缺句 / 检查代码问题 | `all` 只读体检；SDK 语法 lint：≥8.0 用 `cli.lint`（`scripts/sdk/cli.py`，或子命令 `lint`），**7.x 改用游戏自带解释器** | [scripts/README.md](scripts/README.md) · [sdk_config.md](references/sdk_config.md) |
| 体检排错 | 崩溃 / traceback | 没有脚本——AI 直接读 traceback 判读（比正则准），再按手册系统排查 | [debugging.md](references/debugging.md) |
| 体检排错 | 旧引擎 7.x 发行版验证 | `cd <游戏根> && ./lib/windows-x86_64/python.exe <启动>.py . lint`；跑 `test` 加 `SDL_VIDEODRIVER=windows`；**改脚本前先 `launcher update_old_game` 保 `old-game/`**（保存档 ID） | [sdk_config.md](references/sdk_config.md) |
| 体检排错 | 分析项目结构 / 多少 label / 悬空引用 | `renpy-tools-cli.py analyze <项目>`（只读，不需 SDK） | [scripts/INDEX.md](scripts/INDEX.md) |
| 体检排错 | 多语言链路 / 语言切换通不通 | `langcheck`（`check_i18n` 只读） | [scripts/INDEX.md](scripts/INDEX.md) |
| 汉化主线 | 汉化这个游戏（有或需建 `game/tl/`） | 走翻译工作流：**skill 不整合专业初翻流程**——整游初翻开工程确认门一次问清：① 用户自行下载/使用 AiNiee、LinguaGacha 等外部工具初翻（不静默装、不仿写）还是 ② 用本 skill 补译工具（`autotranslate` 本地/自有 API 或 AI `scan`+`apply` 直翻补漏）；**术语表定稿前必须停下征求用户**；收尾必跑 `tlcheck` + `tlcoverage` | [translation_workflow.md](references/translation_workflow.md) |
| 汉化主线 | 只有 rpa / rpyc、没有源码 | **strings 收集法**（`RENPY_LANGUAGE` + `RENPY_UPDATE_STRINGS` 生成 `tl/<lang>/strings.rpy` 模板，免解包对白也生效）；解包反编译仅作备选 | [translation_workflow.md](references/translation_workflow.md) §2.7 · [player_tools.md](references/player_tools.md) |
| 汉化主线 | 没有 `tl/` 目录却是中文 / 弹窗推网站拆引流 | 先 `payloadscan` 只读扫描；走 `config.replace_text` 载荷路径。**只删引流，必须保留 `config.replace_text` 及依赖**（删错 = 汉化全没） | [replace_text_hook.md](references/replace_text_hook.md) 第 4 节 |
| 汉化主线 | 中文显示不出来 / 切不到中文 | 有切换入口：只补漏；无入口按序：**① `langbtn --apply` ② `lang` ③ `fonts` ④ `setup_i18n`**（勿跳步重造） | [translation_troubleshooting.md](references/translation_troubleshooting.md) |
| 质检修复 | tl 质检 / 译文插变量崩溃 / 格式引号 | `tlcheck`（崩溃/显示/提示三级，`--fix` 修复，`--score` MQM 记分，`--stale` 查孤儿块；项目有术语表自动校验，`--no-glossary` 关）；格式层 `fmtlint`；丢标签/结构损坏走 `tlcheck --fix --settle`（按原文还原结构） | [tl_check.md](references/tl_check.md) |
| 质检修复 | 覆盖缺口 / AI 译文漏句 / 结构完整性 | `tlcoverage`（源脚本↔tl 覆盖）；`untranslated`（吃 tl 目录，非项目根）；`integrity` | [scripts/INDEX.md](scripts/INDEX.md) |
| 质检修复 | 术语问题：专名漏翻 / 人名误译中文 / 前后译名不一 | 一致性问题 `termlock`（读 `.cache/term_lock.json`，报 LEAK/DRIFT/MIXED；粒度先问用户）；人名前后不一用 `names/unify_name_translations.py --step zh-discover` → AI 裁决 → `--step zh-apply` → `autotranslate.py apply --overwrite` | [translation_workflow.md](references/translation_workflow.md) §2.5–2.6 |
| 润色 | 翻译腔 / 润色 / 译文生硬像 AI | `polish --tl <tl目录> --mode polish`（按场景切连续剧本块，默认只给译文，只写 `-o` 目录）→ AI 只写改动行 `fixes_NNN.json` → `polish/merge_polish.py` 补锚点 → `autotranslate.py apply --input ... --overwrite --dry-run` 核对后落盘（唯一标签/变量校验与 `.bak` 出口）→ `state advance --flow polish --done` 防重润 | [translation_polish.md](references/translation_polish.md) · [polish/README.md](scripts/polish/README.md) |
| 质检修复 | 审稿 / 查错译漏译 / 方向或主被动翻反 | `polish --tl <tl目录> --mode review`（按场景切**原文+译文对照块**；不给原文不审意思）→ AI 只挑意思硬伤写 `fixes_NNN.json` → 同走 `merge_polish.py` + `autotranslate.py apply` 落盘 → `state advance --flow review --done` | [translation_polish.md](references/translation_polish.md) |
| 字体排版 | 整篇方块（字体没接对） vs 零星方块（漏字形） | 整篇：先查字体文件存在与 `font_replacement_map` 三元组，跑 `fontcheck` → `advanced_tools` 全局替换；零星方块：`fontcheck` 第 3 节字形覆盖全扫 → `translate/patch_glyphs.py <项目> -l schinese --apply` 补字 | [advanced_tools.md](references/advanced_tools.md) · [translation_troubleshooting.md](references/translation_troubleshooting.md) 9.3 |
| 字体排版 | 字太小/太大 / 看不清 / outline 发毛不联动 | 改 `gui.rpy` 的 `gui.*_size`（勿改 style 写死值），同步 `style say_dialogue` 的 `outlines`；只读检查 `typography` | [typography.md](references/typography.md) |
| 名字与图片 | 名字栏显示英文 / 名字没汉化 | `charname` 审计 → 缺译名补进术语表 → `sync_namebox_translation.py --stub ... --apply`（或 `namebox` 子命令）。注意 `Character("Name")` 靠 tl 里 `old "名字"` 全串精确匹配 | [namebox_translation.md](references/namebox_translation.md) |
| 名字与图片 | 过场字幕 / 标题 / 按钮字翻不了（烧在图里） | 先 `imagetext scan` 只读盘点出候选与联系表；**图片替换默认不做**，用户明确授权（留 `approval.md`）后才 `scaffold` / `apply --apply` | [image_text_translation.md](references/image_text_translation.md) |
| 打包分发 | 打包 Windows / APK / Web / 加翻译文件 | `scripts/sdk/cli.py` 的 Python 方法：`distribute` / `android_build` / `web_build` / `translate` / `extract_strings` / `merge_strings`（**不是** CLI 子命令）；资源压缩用子命令 `optimize` | [sdk_config.md](references/sdk_config.md) · [tools_boundaries.md](references/tools_boundaries.md) |
| 线性模式 | 给沙盒游戏加线性 / 自动串剧情 | 先只读 `linear analyze` 判路线：**有自带入口直接复用，最小修原链**；纯沙盒/导航层优先按配方由 AI 直接写最小独立 `.rpy` 或最小改调度链（不再用脚本生成补丁）。交付前 `linear lint <项目> --table --txt 线性模式事件排列.txt`（txt 落游戏根，不进 `game/`）+ 同版本引擎 `test` 实跑一段 | [sandbox_linear_design.md](references/sandbox_linear_design.md) · [linear/README.md](scripts/linear/README.md) |
| 写游戏 | 写剧情 / 加画廊 / 养成数值 / 设置项 | AI 直接写 `.rpy`（不背模板），只查陷阱与数值预设 | [snippets.md](references/snippets.md) · [gallery_and_stats.md](references/gallery_and_stats.md) · [renpy_gotchas.md](references/renpy_gotchas.md) |
| 写游戏 | 从零做一个游戏 / 剧本转 .rpy | 美术由用户出，skill 管骨架、占位与接入；剧本先拆分、逐批确认再落盘 | [game_creation_workflow.md](references/game_creation_workflow.md) · [text2script_workflow.md](references/text2script_workflow.md) |
| 玩家侧 | 解包 / 反编译 / 改存档 / 改数值 / 解锁画廊 CG | 见玩家工具地图。**画廊判定看 `_seen_ever`**（用解锁补丁），不是 `_seen_images`；URM（`urm` 子命令，≥6.99.14 不碰原文件）管数值/隐藏选项但**解不了画廊**。反编译/解包首选本机已装外部 CLI 或仓库外 `renpy-script-decompile` 技能；内置 `unrpyc` 子命令只是**不下载**的本机薄桥接（调已装 `rpycdec` 或本地 `unrpyc.py`，缺工具只给安装命令） | [player_tools.md](references/player_tools.md) · [unlock_patches.md](references/unlock_patches.md) |
| 玩家侧 | 自动攻略 / 看选项后果 | 本机 `cache/` 的 Universal Ren'Py Walkthrough（投放 `__urw/`）或 RenPy-WTForge GUI（攻略工具不入分发包，勿与 URM Mod 混淆） | [player_tools.md](references/player_tools.md) |
| 跨会话 | 继续上次的汉化 / 润色 / 创作 | 先 `renpy-tools-cli.py state show <项目> [--flow 名]`（读 `.cache/<flow>_state.json`，**别手改 JSON**），从 `next` 继续、`done` 不重做、`decisions` 不重问 | [translation_workflow.md](references/translation_workflow.md) 第 0 节 |

## 通用纪律（安全 / 环境 / 工程维护）

- **写入安全网**：自研写入类工具默认只读或试运行，`--apply` 才落盘，首次写入自动 `.bak` + 原子替换（备份失败即停止）；本仓库脚本一律不联网下载第三方源码执行。外部工具按其自身规则，先 dry-run 或在游戏副本上跑。
- **过程文件归集**：过程产物落 `<游戏根>/.cache/<yyyymmdd>_<任务>/`（载荷临时文件用 `.renpy-skill-tmp/`），**不进 `game/`**（会被 lint 扫、打包进包）、不散游戏根；整目录/快照备份统一进 `<游戏根>/.cache/backups/<时间戳>_<对象>/`（不在游戏根建 `*_backup_*`）。点号前缀即约定、不设系统隐藏属性；交付/分发前删 `.cache/` 与 `game/**/*.bak` 即可。交付物才留游戏根。skill 目录不回收项目过程文件。
- **SDK 边界**：仅 lint / 编译 / 打包需 SDK（自动检测顺序 `--sdk` → `$RENPY_SDK` → 向上查找 → `_KNOWN_SDK_PATHS`，只在 `sdk_common.py` 一处维护）。缺 SDK 时结构分析、tl 质检、字体、多语言、体检照常做；确需 SDK 时说明后让用户选「下载 SDK / 跳过该步」，**不静默自动下载、不静默跳过**。
- **SDK 8.6 差异**：`--compile`（全局参数）会把无同名 `.rpy` 的 `.rpyc` 改名 `.bak`——rpyc-only 游戏别跑全局 compile（`cli.compile` 已默认拒绝，确需传 `keep_orphan_rpyc=True`）；**生成 tl 用目标引擎同版本 SDK**（摘要算法随版本变，跨版本重跑会让块变孤儿）；`test` 跑完即退（`--persist` 可留）。详见 [sdk_config.md](references/sdk_config.md)。
- **游戏内测试**：testcase 由 AI 直接写进 `.rpy`（`run`/`click`/`advance until screen`/`assert eval`），用 `renpy.py 项目 test` 执行；加 `--savedir <临时目录>` 隔离存档，`--warp <label>` 直跳节点。所有分组目录保持 ASCII（macOS NFD 会打穿中文路径 import）。
- **先查网上再动手（减少维护）**：写解析/修补/桥接代码前，先查官方文档、GitHub Release/Wiki 与 issue（记版本与核查日期；旧 issue 可能已修、外部参数也可能已改）。**能直接跑现成命令就不新写包装脚本**——AI 直接用子进程跑并先 `--help` 核对本机版本参数；官方明确说明 Ren'Py CLI 跨版本可能变化，必须用与目标游戏匹配的 SDK 或游戏自带解释器执行。
- **外部工具接入**：一站式服务靠统一路由，**不 vendor 源码、不魔改 fork、不捆绑/静默下载第三方工具，也不仿写许可证禁止二次开发的工具**（如 LinguaGacha 源码仅展示用途，只能由用户自装后当外部黑盒命令调用）。外部 CLI 优先直接调，确需桥接才写薄封装（没装给安装命令、用户同意再装，无装走内置兜底）；MCP（RenForge / AiNiee 等）只在宿主已连接时路由过去（RenForge 会自动下 SDK，调用前须先告知用户）。自研冻结扩张：不再加多平台机翻协议、全语法正则检查器或线性自动生成器。细则见 [tools_boundaries.md](references/tools_boundaries.md)。
- **踩坑就记一条**：工具判错/漏判/文档漂移/命令要绕 → `python scripts/renpy-tools-cli.py feedback add --kind <类型> --tool <名> --symptom <现象>`（只写模式不写项目路径/游戏名，字段与判据见 [feedback/README.md](feedback/README.md)）。接手长任务前先 `feedback list --tail 5`；同类 ≥2 条才动判定口径。

## 交付前验收表（收工判定只认这张表）

各流程细节在 references，但「什么叫做完」只看这张表：命令跑完不算完，信号过线才算。

| 任务 | 必跑 | 过线信号 | 只能人看 |
|------|------|----------|----------|
| 汉化 | `all <项目> -l <lang>` → `tlcoverage` → `termlock` →（有 SDK）`cli.translate(..., count=True)` + `cli.compile` | rc=0；coverage 无缺口；termlock 无 LEAK/DRIFT/MIXED；`count` 报 0 missing；compile 零错（rpyc-only 项目别跑 compile） | 开场、设置、错误提示、存档确认的观感 |
| 润色 | 各批 `autotranslate apply` 后跑 `tcheck`（或 `tlcheck` / `fmtlint`） | `apply` 无未解释的 `[SKIP]`；`tcheck` 无较基线新增问题；`merge_polish` 的方向词提醒已核对 | 双关与笑点是否还成立、角色口吻是否一致 |
| 审稿 | 各批 `autotranslate apply` 后跑 `tcheck` + `tlcoverage`（有 SDK 再跑 `lint`） | 修正已落盘且无标签拒写跳过；`tlcoverage` 无缺口；lint 无新增 error | 关键剧情梗与文化梗的最终定夺 |
| 线性模式 | `linear lint <项目> --table` | 表项齐全、无重复、完成 flag 真被置位（`trace` 属实验性，另须 `trace --report` 实机验证一段） | 剧情连续性、单人·后宫选项位 |
| 写游戏 / 打包 | `cli.lint`（≥8.0）或游戏自带解释器（7.x），再 `distribute` | lint 无 error；产物存在且能启动 | 美术接位、占位资产是否该换 |
| 解包 / 改档 / 解锁 | 只读盘点（`analyze` / `imagetext scan`） | 原文件 hash 未变；改动清单与授权范围一致 | 授权范围是否只这一批 |
| 图片字替换 | 授权门 → `apply --apply` | `approval.md` 有记录；`.bak` 已生成 | 擦字残留、排版是否错位 |

## 知识与工具索引（按需打开，不常驻）

- **参考知识分类总索引**：[references/README.md](references/README.md)——全部参考文档按「汉化与载荷 / 质检润色与一致性 / 字体排版与引擎 / 写游戏与线性 / 玩家侧与解锁 / 排错与 SDK 维护」分类列出适用时机；主表未列到的细节先查它。
- **脚本与子命令清单**：全量脚本与对应子命令见自动生成的 [scripts/INDEX.md](scripts/INDEX.md)（改脚本后跑 `renpy-tools-cli.py docs --write` 重生成）；子命令实时列表跑 `renpy-tools-cli.py list`；各组维护细则见 `scripts/<组>/README.md`。
- **维护本 skill 的测试**：改完 `scripts/` 跑 `cd scripts/tests && python -m unittest discover`（纯标准库）。新增 reference：挂进 [references/README.md](references/README.md) 对应分类（ASCII 小写下划线文件名），本文件只在出现新意图路由时更新场景表。
