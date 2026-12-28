# Ren'Py 玩家侧工具地图

> 原则：**不重写这些工具的功能**。它们是成熟的开源工程（反编译器几千行、存档签名有硬门槛），
> AI 的职责是判断场景 → 调度正确工具 → 处理工具输出。
> 本地工具缺失时先告知用户，经同意用 `pipx` / 独立 venv 安装（不要装进真实引擎 Python 环境），不要现写解析脚本。

## 本地工具优先（renpy-tools 工具包，已内置本 skill：`scripts/`）

汉化质检和崩溃排查**先用本地这套**，再考虑 pip 工具。纯标准库实现，随 skill 携带，无需 SDK（仅 `lint` 子命令需要）。统一入口：

```bash
TOOLS=<skill目录>/renpy/scripts
python "$TOOLS/renpy-tools-cli.py" list            # 列出所有子工具

# 崩溃风险检测（已默认跳过引擎目录；上报前会做作用域核实，误报少）
python "$TOOLS/renpy-tools-cli.py" crash <项目路径>

# 翻译质检：角色/变量/标签/转义完整性
python "$TOOLS/renpy-tools-cli.py" integrity <项目路径> -l schinese
# 空译文/原文=译文 检测（纯标签+标点条目自动归为无需翻译）
python "$TOOLS/renpy-tools-cli.py" untranslated <项目路径>/game/tl/schinese

# 角色名字框完整性：Character("Name") 是否有 old "Name" 字符串翻译
# （名字框走 substitute(translate=True)，缺条目就显示英文；可 --stub 生成待填骨架）
python "$TOOLS/renpy-tools-cli.py" charname <项目路径> -l schinese

# AI 翻译回填（autotranslate.py，安全流程见 scripts/README.md）
```

适用场景对照：汉化后闪退 → `crash`；汉化缺句/质检 → `integrity` + `untranslated`；
字体方块 → renpy_gotchas.md 的 font_replacement_map 方案；rpyc 反编译/提台词 → 优先用已装的
**renpy-script-decompile** 技能（纯 Python，不装任何东西），批量处理或需要 RPA/存档时再用下面的 rpycdec。

## 工具总览

| 工具 | 能力 | 安装 |
|------|------|------|
| **rpycdec**（首选，一个顶五个） | rpyc 反编译、RPA 解包/打包、APK 提取游戏、存档↔JSON（含重签名）、翻译提取 | `pipx install rpycdec==0.2.0`（隔离安装，假 renpy/store 包不能污染真实引擎环境）。2026-12-27 核查：#15 作者已回复在 v0.2.0 修复并纳入 8.4.1/8.5.3 回归语料；但注意主分支 README 子命令已改为 `rpyc decompile` 等新结构，与本 PyPI 版不同，**调用前先跑 `rpycdec --help`**；仍失败回退 unrpyc 或 renpy-script-decompile 技能 |
| **unrpyc** | 仅 rpyc 反编译（经典，兼容到 Ren'Py 6；高级反混淆/翻译替换仍靠它） | GitHub: CensoredUsername/unrpyc（自备本地源码直接跑 `unrpyc.py`；本 skill 的 `unrpyc` 子命令只是不下载的薄桥接） |
| **unrpa** | 仅 RPA 解包（老牌，非首选；RPA 解包优先直接用 `rpycdec unrpa`） | `pipx install unrpa`（PyPI 2.3.0 停在 2019 年且 GPLv3，RPA-3.0 兼容性见 Lattyware/unrpa#50） |
| **rpa-toolkit** | .rpa/.rpi 解包 + .rpyc/.rpymc 反编译（rpatool 停更后的现代替代） | GitHub: regiellis/rpa-toolkit |
| **Universal Ren'Py Mod (URM)** | 通用游戏内 Mod：变量查找/修改/冻结/监控、场景查找与重放、**查看并选择隐藏/锁定选项**、路径 / if 语句检测、存档管理（重命名/移动/删除）、**任意角色显示名重命名**、文本框自定义、quickmenu 自定义 | 0x52.dev（官方）https://0x52.dev/mods/Universal-Ren-Py-Mod-1000，v2.6.2 / 1.1 MB，**要求引擎 ≥6.99.14**；下载 Mod 文件放进游戏 `game/` 目录，不动原游戏文件（官方设计约定：删除即完全还原） |
| **Universal Ren'Py Walkthrough**（BCassO） | **攻略 mod**（不是上面的 Mod）：Alt+W 面板自动显示每个选项的后果与跳转、AST 深度分析、菜单智能识别、变量实时追踪、编译后游戏可用、游戏内自动更新 | 本机留档 `cache/Universal-RenPy-Walkthrough/`（GitHub: BCassO/universal-renpy-walkthrough，要求引擎 ≥6.99.14）；投放式：把 `__urw/` 文件夹拷进游戏 `game/` 目录，不动原游戏文件 |
| **RenPy-WTForge**（huchukato） | 攻略**生成器 GUI**：扫描游戏 rpa/rpyc → 自动分析选项 → 生成带颜色标记的 `wtmod.rpy`（可自定义提示标签 + 画廊解锁器），免写代码 | 本机留档 `cache/RenPy-WTForge/`（GitHub: huchukato/RenPy-WTForge，v1.2.1，Python 3.9+）；`python wt_tool.py` 或双击 `start.bat` |
| **SaveEditOnline / Griviewer** | 网页版存档编辑（无 Python 环境的玩家用） | 网页直接用 |
| **Game Mod Kit** | 在线全家桶：RPA 解包 + rpyc 反编译 + 存档编辑 + APK | gamemodkit.com |
| **Lunatranslator** | 游玩生肉时的 HOOK 提取文本 + 翻译 | GitHub: HIllya51/LunaTranslator（官网 lunatranslator.org），活跃维护 |

## 场景 → 命令速查（rpycdec）

以下按 **PyPI 0.2.0** 语法（2026-12-27 核对官方 PyPI README）；若装的是 GitHub 主分支源码，子命令层级已改（PyPI 的 `decompile` / `unrpa` 在主分支变为 `rpyc decompile` / `rpa unpack` 等），具体跑 `rpycdec --help` 看，不要照抄：

```bash
pipx install rpycdec==0.2.0   # 隔离环境安装，避免它附带的假 renpy/store 包与真实引擎冲突

# 解包 RPA（源归档只读；不加 -o 才写当前目录，建议显式给 -o 输出目录）
rpycdec unrpa archive.rpa -o out/
rpycdec unrpa archive.rpa -o out_scripts -s .rpy   # 只抽 .rpy（实测 2.8GB RPA-3.0 归档抽 123 个 rpy 仅数秒）

# 反编译：优先走本 skill 薄桥接（默认跳过已有同名 .rpy，并默认跳过 game/tl、cache、saves 子目录）
python scripts/unrpyc.py <项目目录> --status
python scripts/unrpyc.py <项目目录> --rpycdec /path/to/rpycdec   # 或 pipx 装好后在 PATH 中自动发现
# 直接调 rpycdec（不加 -o 写到各源文件旁边；加 -o 保留相对目录树；扫描整个 game 时它连 tl/*.rpyc 也会反编译）
rpycdec decompile /path/to/game/ -o out_decomp/

# 从 APK 提取游戏 / 存档编辑（extract 出目录后改 JSON，再 restore 重签名）
rpycdec extract-game game.apk -o out/
rpycdec save info slot1-1-save.save
rpycdec save extract slot1-1-save.save ./save_edit
# ... 编辑 ./save_edit 里的变量（通常在 store 命名空间下）...
rpycdec save restore ./save_edit ./slot1-1-fixed.save
```

⚠️ rpyc/rpa/save 内部是 Python pickle，只处理可信来源的文件。

⚠️ **rpyc-only（受保护/发行版）游戏别跑 `compile` 或 `--compile`**：Ren'Py 会把
没有同名 `.rpy` 的 `.rpyc` 改名 `.rpyc.bak`（8.6 起 `--compile` 全局参数也会），
游戏会因此起不来。`scripts/sdk/cli.py` 的 `compile()` 已默认拒绝，确需执行才传
`keep_orphan_rpyc=True`。

⚠️ **反编译 8.6 产物属实验性**：8.6.2 的 rpyc 魔数由 `_2025-07-06` 换为 `_2026-08-05`
（源码摘要口径变了，8.5 的 rpyc 在 8.6 下会被当作过期重编译，rpyc-only 游戏则原样加载）。
rpycdec / unrpyc 对 8.6 新结构未实测；失败就回退另一个工具或 renpy-script-decompile，
别把“能解 8.5”当成“能解 8.6”。

## 存档位置（按平台）

存档目录名 = 游戏内 `config.save_directory` 的值（不是游戏名）：

| 平台 | 路径 |
|------|------|
| Windows | `%APPDATA%\RenPy\<save_directory>\`（老游戏可能在 `游戏目录\game\saves\`） |
| macOS | `~/Library/RenPy/<save_directory>/` |
| Linux | `~/.renpy/<save_directory>/` |
| Android | `Android/data/<游戏包名>/files/saves/`（新版安卓需系统文件管理器或 ADB 访问） |
| iOS | 应用沙盒内，需越狱或应用内导出 |

目录内容：`<页码>-<槽位>-save.save`（存档）、`persistent`（全局解锁数据）、`quick-*.save`（快速存档）。

## 常见玩法链路

先判断需求属于哪一类，再选工具：**不碰文件**（投放式，删完即还原）→ **碰文件/存档**（改后不好回退）。

| 需求 | 首选 | 备注 |
|------|------|------|
| 解锁全 CG / 全结局 | **投放式补丁** → [unlock_patches.md](unlock_patches.md) | 不写 persistent，删文件即还原。**URM 替代不了**（判据不同，见下节） |
| 回看已过剧情 / 场景重放、选隐藏或锁定选项 | **URM** | 其场景重放基于看过的 **label**，不是看过的**图片** |
| 改变量 / 冻结数值 / 看隐藏 if 路径 | **URM** | 实时生效，不写文件 |
| 改角色**显示名**（不改资料库） | **URM** | 运行时生效 |
| 改角色**资料库译名**（全局永久，含 tl 文件） | `scripts/names/apply_glossary_body.py`（或中文变体 `unify_name_translations.py`） | 产出 apply 批次 JSON，经 `autotranslate apply` 落盘（`.bak` 回滚） |
| 修存档里的进度 | **URM** 存档管理，或编辑 `persistent`（同目录、无扩展名，rpycdec save extract 同样适用） | 文件级改动需重签名 |
| 汉化生肉 | 解包 → `rpycdec decompile` 拿到脚本 → 翻译 `.rpy` 的 `tl/` 目录 → 打包回 game/（或直接以 .rpy 散文件覆盖，Ren'Py 优先加载 .rpy） | 本 skill 的主场景，见 translation_workflow.md |
| 只有 APK 的游戏 | `rpycdec extract-game` | 比解压 APK 再找 assets 手动抽省事得多 |

### 为什么「全 CG 解锁」不用 URM

两者都是投放式、都不碰原文件，但判据走的是**不同的 persistent 字典**（官方 `persistentexports.py`）：

| persistent 键 | 记录什么 | 谁在读 |
|------|------|------|
| `_seen_images` | 看过的**图片** | `renpy.seen_image()` → 画廊解锁判定本体 |
| `_seen_ever` | 看过的 **label** | 场景重放（URM） |

URM 的「场景查找与重放」建立在 `_seen_ever` 上，**解不了画廊**。用 URM 往回放看过的剧情段，画廊里的 CG 仍然锁着。要开画廊必须走 unlock_patches.md 的旁路（`renpy.seen_image` 恒真 / 清空 Gallery conditions）。

反过来：若用户要的是「重看已看过的剧情」而不是「开没看过的」，那 URM 更方便——不要拿 unlock_patches 那套重东西。

## 开发者侧对应操作

玩家侧的"改游戏"若由开发者自己做，等价操作见 `renpy-tools-cli.py list` 与 [../scripts/INDEX.md](../scripts/INDEX.md)：`lint`（改完校验）、`sdk/cli.py` 的 `compile`（重新编译）、`translate`（官方翻译文件流程，比 extract-translate 更规范）。
