---
name: renpy
version: 1.1.0
description: "Ren'Py 视觉小说技能：汉化翻译、润色质检、术语锁、字体补字、打包分发、解包存档、写游戏（含线性模式）与排错。要汉化 galgame、修字体方块、给沙盒游戏加线性模式、打包 APK、解包 rpa 或给游戏加画廊时用它。Ren'Py localization / VN translation."
# 主线面向 ≥8.0。7.x 发行版也能用：旧引擎有专门路径（见「注意事项·旧引擎发行版」，
# references/tools_boundaries.md 的引擎版本经验整节是 7.4.8 实测结论），但 lint
# 结果不可信——新 SDK 会把 7.x 的非法 config 当合法掩盖崩溃。
compatibility: "renpy>=7.4（>=8.0 为完整验证范围；7.x 走发行版自带解释器验证）"
metadata:
  openclaw:
    emoji: 🛠️
    permissions: ["file.read", "file.write", "exec"]
    os: ["windows", "linux", "darwin"]
---

# Ren'Py — 全栈技能

统一 CLI 入口：`python scripts/renpy-tools-cli.py <子命令> <项目路径>`（`list` 看全部）。

## 能力总览（用户问「你会 Ren'Py 什么」→ 照这几行答）

- **汉化**：术语表 → 翻译 → 质检 → 润色 → 收尾验收（覆盖对照 / 术语锁 / 名字栏 / 图片文字 / 无源码 strings 法）
- **体检质检**：`all` 一键只读体检；`tlcheck` 三级质检（`--fix` / `--score`）、`fontcheck`、`langcheck`、`termlock`、`analyze`、`payloadscan`
- **写游戏**：从零创作 / 剧本转 .rpy / 画廊·养成数值·设置项 / 字号排版 / 线性模式改造（`linear`）
- **打包分发**：Windows / APK / Web（`scripts/sdk/cli.py` 方法）、资源压缩
- **玩家侧**：解包·反编译、改存档、解锁 CG、攻略（攻略工具在本机 `cache/`，不随包）
- **排错**：崩溃判读、旧引擎发行版验证、SDK 配置、跨平台

> 细项看下面主表，或 `renpy-tools-cli.py list`。

## 你说 → 它做

| 你说 | 它做 |
|------|------|
| 检查代码有没有问题 | `cli.lint` 语法检查 |
| 项目体检 / 闪退 / 缺句 / 名字是英文 | `renpy-tools-cli.py all <项目> -l schinese`（全部只读检查，退出码 1 = 查出问题而非崩溃）。默认只打结论 + 最多 3 条证据行（完整原文落 .cache/audit/，-v/--verbose 才打每项检查原文）。加 `--json` 出机器可读汇总（`summary`/`counts`/`next_actions`）。详解见 [scripts/README.md](scripts/README.md) |
| 多语言链路 / 语言切换通不通 | `langcheck`（check_i18n 只读测试） |
| 字体接没接对 / 切语言会不会方块 | `fontcheck`（check_fonts 只读测试） |
| tl 翻译文件质检 / 译文插入变量导致崩溃 | `tlcheck`（`checks/tl_check.py`，三级报告 + `--fix`；`--stale` 查源文改动后的孤儿块；`--score` 出 MQM 质量记分卡；**分级细则唯一完整出处** = [references/tl_check.md](references/tl_check.md)） |
| 打包 Windows / APK / Web | `scripts/sdk/cli.py` 的 Python 方法（`distribute` / `android_build` / `web_build`）——**不是** `renpy-tools-cli.py` 子命令 |
| 分析项目结构 / 有多少 label | `renpy-tools-cli.py analyze <项目>`（通用结构报告：labels/screens/图片/悬空引用，只读） |
| 给沙盒游戏加线性模式 / 自动串剧情 | 先 `linear analyze` 判路线：**有自带入口就直接用，不改**（不叠 `linear add`；原链有问题跑 `linear lint` 最小修复）；无机制才改造，纯沙盒才 `linear add`。交付前用 `linear lint <项目> --table --txt 线性模式事件排列.txt` 导出人读清单（落游戏根，不写进 `game/`）。事件 txt 之后的顺序分析 / 单人·后宫选项位 / 校验回归步骤见 [references/sandbox_linear_design.md](references/sandbox_linear_design.md) 七 |
| 添加中文翻译 / 导出翻译 | `scripts/sdk/cli.py` 的 Python 方法（`translate` / `extract_strings` / `merge_strings`）——**不是** `renpy-tools-cli.py` 子命令 |
| 写剧情 / 加画廊 / 养成数值 / 设置项 | AI 直接写 .rpy；陷阱见 [references/snippets.md](references/snippets.md)，画廊/数值见 [references/gallery_and_stats.md](references/gallery_and_stats.md) |
| 从零做一个游戏 | [references/game_creation_workflow.md](references/game_creation_workflow.md)（立项确认 → 骨架 → 剧本落盘 → 占位资产 → 逐章验证 → 打包；美术由用户出，skill 只管占位与接入） |
| 解包 / 反编译 / 改存档 / 一键解锁 CG | [references/player_tools.md](references/player_tools.md)、[references/unlock_patches.md](references/unlock_patches.md) |
| 想改数值 / 看隐藏选项 / 重放剧情 | URM（投放式不碰原文件，需引擎 ≥6.99.14）→ player_tools.md。**URM 解不了画廊**（判据是 `_seen_ever` 而非 `_seen_images`），开画廊用 unlock_patches.md |
| 自动攻略 / 看选项后果 / 生成攻略 mod | 本机 `cache/` 两个工具：**Universal Ren'Py Walkthrough**（投放式）· **RenPy-WTForge**（GUI）。⚠️ 与 URM（**Mod**）不是同一工具；见 [references/player_tools.md](references/player_tools.md) 工具表 |
| 名字栏显示英文 / 名字没汉化 | `check_charname_translation.py` 审计 → 缺译名补进术语表 → `sync_namebox_translation.py --stub ... --apply`；三类说话人与全串匹配细则见 [references/namebox_translation.md](references/namebox_translation.md) |
| 同一个人前后译名不一致（露西 / 鲁茜） | `unify_name_translations.py --step zh-discover`（确定候选 + 证据）→ AI 裁决 → `--step zh-apply`（默认要 `confirmed`）→ `autotranslate.py apply --overwrite`；两步细则见 [references/translation_workflow.md](references/translation_workflow.md) 第 2.6 节 |
| 专名该翻没翻 / 人名被译中文 / 正文改了 UI 没改 | `termlock`（读 `.cache/term_lock.json`，报 LEAK/DRIFT/MIXED）；汉化粒度先问用户，见 [translation_workflow.md](references/translation_workflow.md) §2.5 |
| 汉化这个游戏 | [references/translation_workflow.md](references/translation_workflow.md)（**术语表定稿前必须停下征求用户**；`make_glossary.py` 出草稿，AI 定稿后 `--finalize`）。收尾必跑 `tlcoverage`：`untranslated`/`all` 全绿 ≠ 全覆盖；项目根有 `dialogue.tab`（官方 `dialogue <lang>` 导出）时 `untranslated` 会报「清单有、tl 无块」的缺口 |
| 只有 rpa / rpyc、没有源码怎么汉化 | strings 收集法：`RENPY_LANGUAGE` + `RENPY_UPDATE_STRINGS` 玩一遍，自动生成 `tl/<lang>/strings.rpy` 模板（免解包，对白也生效）；覆盖边界与解包备选见 [translation_workflow.md](references/translation_workflow.md) §2.7 |
| 过场字幕/标题/按钮的字翻不了、脚本里搜不到 | 先**只读盘点**：`renpy-tools-cli.py imagetext scan <项目>` → AI 看联系表列出候选与体量；**图片替换是资产级改动，默认不做**，用户明确同意后才 `scaffold` / `apply --apply`。授权门与判据见 [references/image_text_translation.md](references/image_text_translation.md) |
| 翻译腔重 / 润色 / 评估质量 / 无人值守润全篇 | 先**校对**（`direct_polish.py`，0 token）再**润色**（只做一轮 + 账本防重润 + 抽检，评分 `tlaudit`）。长跑**每 2 批重读一次本批提示词**（§10 复位节拍，防同会话漂移）；见 [references/translation_polish.md](references/translation_polish.md) |
| 没有 tl 目录却是中文 / 弹窗推网站 / 想拆引流 | `renpy-tools-cli.py payloadscan <项目>`（只读）。**拆除前必读** [references/replace_text_hook.md](references/replace_text_hook.md) 第 4 节：**只删引流，必须保留** `config.replace_text` 及其依赖（删错 = 汉化全没） |
| 中文显示不出来 / 切不到中文 | 按序：① `langbtn --apply` 修语言按钮写死 ② `lang` 设默认语言 ③ `fonts` 注入字体 ④ 仍无切换入口则 `setup_i18n` 生成。勿重复造轮子 |
| 崩溃 / traceback | 没有脚本——直接给 AI 判读，比正则准；系统性排查见 [references/debugging.md](references/debugging.md) |
| 旧引擎发行版（≥8.0 lint 不可信） | 用**游戏自带解释器**就地验证：`cd <游戏根> && ./lib/windows-x86_64/python.exe <启动>.py . lint`；跑 `test` 必须加 `SDL_VIDEODRIVER=windows`。**改源脚本或升级引擎前先 `launcher update_old_game` 保 `old-game/`**（存档靠 rpyc 里的 ID，见 [sdk_config.md](references/sdk_config.md)）。版本坑见 [references/renpy_gotchas.md](references/renpy_gotchas.md) |
| 继续上次的汉化 / 润色 / 创作（跨会话） | 先 `state show <项目> [--flow 名]`（读 `.cache/<flow>_state.json`，**别手改 JSON**），再按续跑仪式从 `next` 继续、`done` 不重做、`decisions` 不重问。契约唯一出处：[references/translation_workflow.md](references/translation_workflow.md) 第 0 节 |

## 分支判据（条件不满足就换路，别照抄上一行）

| 条件 | 判据 | 是 → | 否 → |
|------|------|------|------|
| 中文但 `game/tl/` 不存在 | 跑 `payloadscan` | 载荷路径：按第 4 节**只删引流**，保 `replace_text`（删错 = 汉化全没） | 正常 tl 路径：`tlcheck` / `untranslated` |
| 想改数值 / 开隐藏内容 | 画廊判定走 `_seen_ever`？ | 是 → [unlock_patches.md](references/unlock_patches.md) | 否（`_seen_images` 类）→ URM（≥6.99.14，不碰原文件） |
| lint 结果可不可信 | 游戏引擎版本 | 7.x → **只用**游戏自带 `lib/.../python.exe` 验证，SDK lint 不可信 | ≥8.0 → `cli.lint` |
| 中文显示不出来 | 已有语言切换入口？ | 有 → 只 `langbtn` / `fonts` 补漏 | 无 → ① `langbtn --apply` ② `lang` ③ `fonts` ④ `setup_i18n`，**按序，勿跳步重造** |
| 崩溃 / traceback | —— | 直接给 AI 判读（比正则准），系统性排查走 [debugging.md](references/debugging.md) | —— |

> **请求模糊时**（拿不准用户在问哪一类）：先跑 `renpy-tools-cli.py all <项目> -l schinese`——全部只读检查，会自己列明跳过哪些项并提示先补什么。先让它吐依据，比先猜快。

## 注意事项

| 场景 | 说明 |
|------|------|
| **工具回归测试** | 改完 `scripts/` 必跑：`cd scripts/tests && python -m unittest discover`（纯标准库）。脚本清单用 `python renpy-tools-cli.py docs --write` 重生成（`tests/test_repo_consistency.py` 比对；数量看 `docs`，不写进文档） |
| **踩到坑就记一条** | 工具判错/漏判、文档与实际不符、命令要绕 → `feedback add`（一条命令，JSONL 入库随包分发）。**接手任务前先 `feedback list --tail 5`**；同类 ≥2 条才动判定口径。格式与判据：[feedback/README.md](feedback/README.md) |
| **跨会话长流程** | 汉化/润色/创作均按第 0 节账本契约续跑：读账本 → 零 token 复查 → 从 `next` 继续；用户门决定落 `decisions`，同一项目不重问 |
| **写入类工具安全网** | 首次写入自动 `.bak`（fail-closed，备份失败即停止）+ 原子替换；多数默认试运行，`--apply` 才落盘 |
| **过程文件落盘** | 按项目归集到 `<游戏根>/.cache/<yyyymmdd>_<任务>/`（账本/audit/trace 已在此，载荷走 `.renpy-skill-tmp/`）。**不进 `game/`**（lint 会扫、distribute 会打包、中文名报 note），不散在游戏根；交付物才留游戏根。skill 目录不回收项目过程文件 |
| **无 `tl/` 的中文（第三方机翻）** | 显示中文但 `game/tl/` 不存在 → 走 `config.replace_text`；`langcheck` 会点名它并指向 [replace_text_hook.md](references/replace_text_hook.md)，`tl_check` 仍只认 tl 目录 |
| **跨平台** | `scripts/` 下 9 个分组目录全 ASCII（macOS NFD 归一化会让中文路径 import 失效），darwin 可直接用 |
| SDK 路径 | 自动检测（`sdk_common.py`）：`--sdk` → `$RENPY_SDK` → 向上查找 → `_KNOWN_SDK_PATHS`（本机路径只在此一处维护）。仅 `lint` 需要 SDK；其余免 SDK 可用 |
| **SDK 缺失时给用户判断** | 先说明当前任务是否真需 SDK（结构分析/资源检查/tl_check/字体/多语言/体检都不需要，照常执行）；确需 lint/编译/打包时让用户二选一：①下载 SDK ②跳过该步。**不要静默自动下载，也不要静默跳过** |
| 游戏内测试 | 没有脚本——Ren'Py testcase 语法（`run`/`click`/`advance until screen`/`assert eval`）AI 直接写进 .rpy，用 `renpy.py 项目 test` 执行。8.6 起跑完即退出（想留在游戏里加 `--persist`），过滤器层级改用 `.`；自动化跑加 `--savedir <临时目录>` 隔离存档，验证单个节点用 `--warp <label>` 直跳 |
| **SDK 8.6 行为差异** | `--compile`（全局参数）会把无同名 `.rpy` 的 `.rpyc` 改名 `.bak`——rpyc-only 游戏别跑 `compile`/`--compile`（`cli.compile` 已默认拒绝，确需传 `keep_orphan_rpyc=True`）；`--version` 只打印版本号；`test` 跑完即退（`--persist`）；**生成 tl 用目标引擎同版本**（摘要算法随版本变，8.5 项目用 8.6 重跑会让 voice-only 块变孤儿）。细节：[sdk_config.md](references/sdk_config.md) |
| **反编译 `.rpyc`** | 首选仓库外的 `renpy-script-decompile` 技能（纯 Python、不下载任何东西）；内置 `scripts/unrpyc.py` **只是兜底**，它会下载并执行第三方代码，别默认走它。8.6 产出的 rpyc 未实测（实验性）。工具选型与版本坑见 [references/player_tools.md](references/player_tools.md) |
| 导出 JSON | 已删 `export.py`——官方 `translate` 命令够用 |

## 交付前验收表（唯一「什么叫做完」出口）

各流程的验收细节散在 references 里，但**收工判定只认这张表**：命令跑完不算完，信号过线才算。人眼项自动化替代不了，漏做等于假交付。

| 任务 | 必跑 | 过线信号 | 只能人看 |
|------|------|----------|----------|
| 汉化 | `all <项目> -l <lang>` → `tlcoverage` → `termlock` →（有 SDK）`cli.translate(..., count=True)` + `cli.compile` | rc=0；coverage 无缺口；termlock 无 LEAK/DRIFT/MIXED；`count` 报 0 missing dialogue、0 missing string；compile 零错（rpyc-only 项目别跑 compile） | 开场、设置、错误提示、存档确认的观感 |
| 润色 | 筛行器全库重跑 + `tl_check` / `fmtlint` | 残留可解释；无较基线新增；抽检不 revert | 双关与笑点是否还成立 |
| 线性模式 | `linear lint <项目> --table` | 表项齐全、无重复、完成 flag 真被置位 | 剧情连续性、单人·后宫选项位 |
| 写游戏 / 打包 | `cli.lint`（≥8.0）或游戏自带解释器（7.x），再 `distribute` | lint 无 error；产物存在且能启动 | 美术接位、占位资产是否该换 |
| 解包 / 改档 / 解锁 | 只读盘点（`analyze` / `imagetext scan`） | 原文件 hash 未变；改动清单与授权范围一致 | 授权范围是否只这一批 |
| 图片字替换 | 〇 授权门 → `apply --apply` | `approval.md` 有记录；`.bak` 已生成 | 擦字残留、排版是否错位 |

> 口径冲突以本表「过线信号」为准；`all` 退出码 1 是「查出问题」不是崩溃（崩溃看 traceback）。新增流程时同步补一行，否则它没有收工定义。

## 参考知识（按场景索引）

> 分区轴与命名契约的唯一出处：[references/README.md](references/README.md)。新增参考必须挂进下面分区，否则一致性测试会拦。

**写游戏 / 引擎行为**（AI 直接写 .rpy，不背模板；只收模型记不全、易过时的内容）：

- [renpy_gotchas.md](references/renpy_gotchas.md) — 引擎陷阱（字体静默回退、缩进只数空格、define vs default、SL2 坑）
- [snippets.md](references/snippets.md) — 非显性技巧（F2 热键、Scroll 三参、拖放契约、历史屏/侧头像）
- [typography.md](references/typography.md) — 中文字号/行距/outline 数值表与可复制 gui.rpy
- [gallery_and_stats.md](references/gallery_and_stats.md) — 画廊、养成数值、性能预设
- [advanced_tools.md](references/advanced_tools.md) — 字体修改 4 法 + 语言联动
- [game_creation_workflow.md](references/game_creation_workflow.md) — 从零创作主线
- [text2script_workflow.md](references/text2script_workflow.md) — 剧本 → .rpy 规范（动工前先拆分剧本、逐批与用户确认细节）
- [sandbox_linear_design.md](references/sandbox_linear_design.md) — 沙盒/线性架构范式（自带入口铁律、双模式设计、导航层接管、call 链边界、lint 证伪/trace 实证、txt 之后顺序分析与单人/后宫选项位；来源见 community_playbook）

**汉化**（`translation_*` 家族命名一致）：

- [translation_workflow.md](references/translation_workflow.md) — 翻译工作流（**术语表定稿前必须征求用户**）
- [translation_troubleshooting.md](references/translation_troubleshooting.md) — 汉化故障手册（现象→原因→修复，10 章）
- [replace_text_hook.md](references/replace_text_hook.md) — `config.replace_text` 载荷识别与**拆除**（唯一完整出处）
- [translation_polish.md](references/translation_polish.md) — 译文润色策略
- [tl_check.md](references/tl_check.md) — tl 质检分级细则（唯一完整出处，工具对齐命名）
- [namebox_translation.md](references/namebox_translation.md) — 名字栏：三类说话人 + **全串精确匹配**
- [image_text_translation.md](references/image_text_translation.md) — 图片烧录文字：授权门（默认不做）/判定/检测判据/`image_text.py` 工作流/RuneTranslate 等工具边界

**玩家侧 / 解锁**：

- [player_tools.md](references/player_tools.md) — 解包/存档/汉化/重放工具地图
- [unlock_patches.md](references/unlock_patches.md) — 解锁画廊/CG/回放（补丁全文）
- `cache/` 留档工具（不入 git、不入分发包，本机可用）：**Universal Ren'Py Walkthrough**（攻略 mod，投放 `__urw/`）+ **RenPy-WTForge**（攻略生成 GUI）——主表有登记，工具细节在 player_tools.md 工具表 |

**排错 / 工程**：

- [debugging.md](references/debugging.md) — 排错指南
- [sdk_config.md](references/sdk_config.md) — SDK 配置与 CLI 速查
- [tools_boundaries.md](references/tools_boundaries.md) — 工具通用度分级与写操作风险表
- [community_playbook.md](references/community_playbook.md) — 社区经验学习台账（渠道清单 / 已验证经验 / 保持不脱节的更新机制）

---

## AI 使用快速参考卡（让模型无人工补位独立完成）

### 触发词 → 对应动作

| 用户说 | AI 应先做 | 再做 |
|--------|----------|------|
| "字太小/太大" / "对白看不清" | 确认是哪一处（对白/名字/选项/UI/历史）→ 对应 `gui.*_size` | 改 `gui.rpy` 变量（非 style 写死值），见 [typography.md](references/typography.md) |
| "中文显示方块" / "切语言方块"（**整篇**方块） | 先检查字体文件是否存在，再看 `font_replacement_map` 是否三元组 | 跨 `check_fonts.py`；按 [advanced_tools.md](references/advanced_tools.md) 方法 2 补全局替换 |
| "个别字显示方框/XX" / "你XX着站"（**零星**方块，译文其实正确） | `fontcheck` 第 3 节字形覆盖全扫——不靠截图逐个猜 | 确认字体子集漏字形后 `translate/patch_glyphs.py <项目> -l schinese --apply` 补字（自动备份）；三类解法与判据见 [translation_troubleshooting.md](references/translation_troubleshooting.md) 9.3 |
| "字号不联动" / "描边发毛" | outline 是写死像素需同步调 | 改 `style say_dialogue` 的 `outlines`，见 [typography.md](references/typography.md) 六 |

> 其余意图见主表。本表只收主表未覆盖的**视觉类判据**。

> 视觉类失败速查（`font_replacement_map` 裸串 / `config.language` 锁死 / outline 不联动 / 字号偏小 / 行距粘连 / 分辨率不缩放）：根因与修复数值唯一出处 = [renpy_gotchas.md](references/renpy_gotchas.md) + [typography.md](references/typography.md)，此处不复制正文。

> 入口约定（测试在守，见 `test_conventions.py`）：主表 = 触发 + 命令 + 链接，论据下沉 references；不放代码块；description 覆盖意图类别；收录判据：模型能闭眼写对 → 不收录。**不卡字节数**（体积会随功能增长），改守结构——主表行数 ≤ 26、description ≤ 220 字符。

### 踩到坑 → 记一条（别只在脑子里纠错）

本 skill 的读者是 AI，下一次会话不会记得这次踩过什么。遇到「照工具/文档做了但结果不一样」就用一条命令落盘：`python scripts/renpy-tools-cli.py feedback add --kind <类型> --tool <子命令或脚本名> --symptom "输入特征→错误结果" --evidence "怎么发现的" --fix "怎么绕过去"`。

- `misjudge` 判错 / `miss` 漏判 / `doc-drift` 文档与实际不符 / `false-step` 命令要绕 / `gotcha` 新陷阱。具体判据与反例：[feedback/README.md](feedback/README.md)
- **只写模式不写项目**：禁本机路径、游戏名、原文、邮箱（写完就被拒收，`--dry-run` 可先知）
- 接手长任务前先 `feedback list --tail 5`；`feedback stats` 看高频 — 同类 ≥2 条才是系统性问题，单条只当线索
- 不写：一次性项目数据、已写在 references 里的常识、对具体译文的意见（那些走术语表与人工裁决）
