# Ren'Py Tools — 翻译检查与修复工具集

> **已随 skill 内置**：位于 skill 的 `scripts/`，纯 Python 标准库、零 SDK 依赖、零绝对路径，整体拷贝即可用。
> 可选第三方依赖三个：`requests`（仅 `autotranslate translate`）、`openpyxl`（`make_glossary` 的 xlsx；缺失时默认路径自动降级只出 JSON + 警告，显式 `--xlsx` / `--finalize` 仍 fail-closed）、`fontTools`（仅字形级：`fontcheck` 字形全扫 + `patch_glyphs` 补字，缺失时前者跳过字形节、后者 fail-closed）。其余子命令零第三方依赖。
> SDK 仅 `lint` 子命令需要（`--sdk` 参数或向上扫描 SDK 目录定位）。
> 工具定位是修补检测，不代替专门的翻译打包软件。

## 脚本清单

**不在这里手抄目录树**：全部脚本（路径 / 用途 / 对应子命令）见 [INDEX.md](INDEX.md)，由磁盘和门面注册表生成：

```bash
python renpy-tools-cli.py docs --write   # 新增/删除/改名脚本后跑这一条
python renpy-tools-cli.py docs           # 现算数量（脚本/子命令/检查项/用例/references）
python renpy-tools-cli.py list           # 门面可用的全部子命令
```

数量刻意不写进任何文档：它们每批都在变，抄一次就多一个漂移点。`tests/test_repo_consistency.py` 比对「重新生成的 INDEX.md == 磁盘上的文件」，忘记重生成会红；`tests/test_conventions.py` 禁止文档里出现写死的用例数/子命令数/检查项数。

## 快速开始

```bash
python renpy-tools-cli.py list                          # 列出所有工具
python renpy-tools-cli.py tcheck MyGame-1.0-pc            # 翻译后轻量三检：tlcheck + integrity + termlock
python renpy-tools-cli.py all MyGame-1.0-pc -l schinese # 一键体检（全部只读检查）
python renpy-tools-cli.py all MyGame-1.0-pc --json       # 同上，输出机器可读汇总
python renpy-tools-cli.py state show MyGame-1.0-pc       # 长流程账本（续跑先看这个）
python renpy-tools-cli.py integrity MyGame-1.0-pc -l schinese  # AI 翻译后核心检查
python renpy-tools-cli.py untranslated MyGame-1.0-pc/game/tl/schinese --all  # 空译文
python renpy-tools-cli.py lint MyGame-1.0-pc --sdk D:/renpy-sdk              # SDK lint
python checks/tl_check.py MyGame-1.0-pc                                    # 术语一致性自动探测项目根术语表
python checks/tl_check.py MyGame-1.0-pc --stale                              # 源文漂移/孤儿译文块（可选）
```

**轻量三检用 `tcheck`**：`tcheck <项目根/game目录/tl目录> [-l 语言]` 只跑回填后最核心的 `tlcheck` + `integrity` + `termlock`（无术语表时 `termlock` 自动跳过不算失败；三检只读并发执行、输出按序打印，墙钟接近最慢一项），汇总退出码 `0` = 通过、`1` = 至少一项未过、`2` = 路径/参数错误。需要查全部项目问题（UI/字体/按钮/覆盖度等）再跑 `all`。

`all` 覆盖的项以 `python renpy-tools-cli.py list` 输出为准（`ALL_GROUP` 是唯一出处）。四点与直觉不同，按下面理解才不会误判：

- **`untranslated` 吃 tl 目录**（不是项目目录），`all` 会自动换算；单独调用时必须自己传 tl 目录。
- **`all` 退出码 1 = 查出了问题**，不是脚本崩溃（崩溃会打印 traceback）。缺 `game/tl/<lang>` 时 `all` 会列明跳过哪些项并提示先跑 `setup_i18n`。
- **`all` 默认只打结论**：非 ok 项一行结论 + 最多 3 条证据行（`file.rpy:12` 这类坐标）+ `next_actions`；不再把每份检查原文打屏（过去最小项目就 12k 字符）。完整原文在 `<项目>/.cache/audit/<时间戳>/<子命令>.log`；想看每项检查原文加 `-v/--verbose`，`-q` 只留结尾汇总，`--no-log` 不落盘。
- **`all` 并发跑**：各检查器只读、互不依赖，默认并发子进程（`_run_jobs`，最多 8 路），墙钟时间降到「最慢那一项」一档；`-v/--verbose` 逐项打原文时仍按顺序跑。门面自身的 `TOOL_DESC` / `NEEDS_TL_DIR` / `TL_DIR_TOOLS` 与聚合模块走惰性加载，跑单个子命令或 `--help` 时父进程不再预先 import 全部检查器模块（Windows 上实测每个命令省掉约 0.4～0.6s 父进程加载开销）。
- **`all --json` 给机器**：stdout 是一份纯 JSON（`summary` + 每项 `status`/`counts`/`headline`/`evidence`/`log` + `next_actions`）；完整正文同上落日志。
- **任一子命令加 `--json` 都有机器可读摘要**：门面统一包一层（`tool`/`status`/`counts`/`headline`/`evidence`）；自带 `--json` 语义的（`linear` / `charname` / `payloadscan` / `tlaudit`）仍走原生。
- **子命令可按文件名叫**：`check_term_lock` / `add_fonts` / `tl_check` 这类别名由脚本文件名派生（`tool_registry.ALIASES`），连字符写法也认；猜错名时报告最近似的 3 个而不是吐全表。
- **`termlock` 缺术语锁时为 skip**（不算错）：没建 `.cache/term_lock.json` 的项目不会把 `all` 恒定打成「有错误」（`--lock <文件>` 时交给脚本自己判）。
- **`state` 管账本**：`show` / `init` / `advance` / `decide` / `check`，读写 `<项目>/.cache/<flow>_state.json`（原子写 + `.bak`，`done` 幂等去重）。跨会话续跑先 `state show`，别再手改 JSON。

`urm` 是写入类，不进 `all`。

## 检查器契约与已知边界

每个检查器在模块顶层声明 `CHECKER`（`name` / `summary` / `takes` / `requires_tl`，契约层在 `shared/base_checker.py`），门面的 name/summary/参数换算都从它派生；「子命令名 → 脚本路径」只在 `shared/tool_registry.py` 维护一张表（路径是文件系统事实，不该由脚本自报）。漏 `-l` 透传由 `test_tool_registry.py` 防复发，只读红线由 `test_checker_contract.py` 钉死。

- **全部只读**，唯一例外是用户显式点名的导出：`check_untranslated --csv`、`check_charname_translation --stub`。会写文件的工具在 `translate/`。
- **`check_label_issues.py` 边界**：两遍扫描（先收集全项目标签再判引用），跨文件跳转不误判；只认**语句位置**的 jump/call（屏蔽对白里的 "jump you"）。已知噪音（WARNING 可忽略）：MISSING_RETURN 会把"靠 jump 结束"的标签算上、ORPHAN_LABEL 是没人跳转的标签。默认跳过 `tl/`（`--include-tl` 可开）。
- **名字框机制**：`who` 显示走 `substitute(translate=True)` → `translate_string`，名字框是否显示中文**取决于 tl 里有没有 `old "名字"` 完全匹配的条目**，与名字定义在哪无关。审计用 `check_charname_translation.py`（`--stub` 可导出待填骨架）——`check_auto_trans.py` 只覆盖 menu 等字符串，不覆盖 `Character("Name")` 里的名字，这个缺口由它补。细则见 [../references/namebox_translation.md](../references/namebox_translation.md)。
- **`tl_check` 的术语一致性自动启用**：项目根 / 游戏目录存在术语表时自动加载校验并随之进入 `all`（理由：漏传 `--glossary` 时 `all` 照样报 OK，而人名早已漂成中文）。`--no-glossary` 关闭，`--glossary-allow` 免检拟声词/刻意保留项。**硬保留行**（`new==old` 且整行是 hex/base64/URL/路径/UUID）默认免检，判据在 `shared/allowlist.py::is_hard_preserve`。分级细则、`--score` MQM 记分卡、`--lang-ratio` 的完整说明见 [../references/tl_check.md](../references/tl_check.md)。
- `checks/lint_rpy.py`（格式错误码 E001–E012，不需 SDK）与 `checks/lint_report.py`（按文件汇总）是独立小工具、未入 CLI，与 `tl_check` 定位不同、互不取代。
- **`check_scene_term_drift.py` 是实验性的**（不入门面）：靠统计猜「同场景同词异译」，已知误报三类（被截断的台词 / 复合词前后缀 / 方位量词后缀）。退出码 1 只代表「值得人眼看一眼」，不能当自动验收。

## translate/ — 写入与修补

```powershell
cd scripts/translate
$env:RENPY_TRANSLATE_API_URL = "https://你的端点/v1/chat/completions"
$env:RENPY_TRANSLATE_API_KEY = "你的密钥"          # 只放环境变量，不写入源码或 JSON

python autotranslate.py scan game/tl/schinese     # 1. 扫描空译文（不调 API）
python autotranslate.py translate game/tl/schinese --max-chars 1000   # 2. 翻译到缓存，可中断重跑
python autotranslate.py translate game/tl/japanese --target-language japanese   # 翻到非中文：语言码或语言名均可
python autotranslate.py apply game/tl/schinese --dry-run              # 3. 先预览
python autotranslate.py apply game/tl/schinese                        # 4. 回填
```

安全规则（`#` 原文 / `new` 部分）：

- 回填前核对**行号处的原文、目标角色、目标为空**三者，不凭"附近几行"写入。
- 保护 `{tag}`、`[expression!t]`、`[[`/`{{` 与反斜杠转义；回填前校验数量、参数与嵌套结构。
- 默认禁止覆盖非空译文，确需覆盖显式 `--overwrite`；`status=warn` 默认不回填（`--include-warnings` 才用）。
- `.bak` + 原子替换；备份失败即停止（fail-closed）。
- 只有 `translate` 子命令需要 `requests`；`scan/apply/status` 无需第三方库。

CLI 的 `tl_dir` 位置参数传**项目根目录、`game` 目录或 `game/tl/<lang>` 目录**均可（自动定位翻译目录）。

回填 JSON 格式（`apply --input <json>`）——**每条只需三个字段**：

```json
[{"file": "chapters/ch1.rpy", "orig": "Hello [name!t]", "trans": "你好 [name!t]"}]
```

- `file` 相对翻译目录；`orig` 须与 `old` 行或 `#` 注释里的原文一致；`trans` 写译文内容本身（不用自带外层英文引号）。
- `line`（`#` 注释或 `old` 行的 1 基行号）、`type`（`tb`/`on`/`cd`）、`char` 全部可选。不给 `line` 时按 `orig` 在该文件内**唯一匹配**定位；同一原文多处匹配会**拒写并列出候选行号**（补 `line` 再跑即可）；`line` 填偏了但原文吻合也会自动兜底定位。覆盖已有非空旧译仍需显式加 `--overwrite`（默认只写空译文）。
- 安全规则不变（只填空或显式 `--overwrite`、原文锚点与角色核对、标签/插值校验、路径不越界、`.bak` + 原子替换）。润色管线产出的带 `line/type/char` 完整 JSON 同样原样兼容。

## polish/ — 译文润色（trans 的下游）

`extract_say.py` 抽条目 → `screen_suspicious.py`（翻译腔）+ `screen_quality.py`（硬性质：外文残留/假名/半角标点/简繁混排/相似度漏翻）零 token 筛行 → `direct_polish.py`（可选，无 API 规则层先洗机翻味，--apply 回填） → `plan_batches.py` 按场景切批并生成每批**连续剧本块**提示词（不截断长句、角色为本地化译者、带语用与否决清单、只输出改动行） → AI 审稿产出 `fixes.json`（+ 可选 `judgements.json`） → `merge_polish.py` → `translate/autotranslate.py apply --overwrite`。全部不碰 tl 直到回填那一步。**机翻矫正（规则层）与审稿（AI 层）是两层，不要混为一谈**——详见 polish/README.md 与 [../references/translation_polish.md](../references/translation_polish.md)。

两道门闸在三层上的位置：

- **`merge_polish.py` 的结构守恒门**（规则取自 AiNiee 润色阶段的 ResponseChecker）：逐条拿润色稿与**润色前译文**比对标签 `{}`／插值 `[]`／`%` 格式符多重集与换行数，对不上的条目**不入批次**、单列原因并以退出码 1 提示。基线取「润色前译文」而非英文原文，判据才收窄成「这次润色有没有引入新损伤」。
- **`review_fixes.py` 的语义抽检**（补结构门够不着的语义方向翻转）：方向词（被/把/让/使/令 + 否定词）次数变化的行**全部**标 ⚠ 入单，其余按种子补足。只读，不碰 tl。

## names/ — 人名翻译统一

分工：`make_glossary` 取证（**脚本只做确定性取证，资格判断交给 AI 略读全文**）→ 快速批改用 `apply_glossary_body` → 需逐条审核/中文变体/回滚时走 `unify_name_translations` v6（收集 → 分类 → 统一，`--rollback` 一键回滚）。

`make_glossary.py` 默认产出三件套：草稿 JSON + 证据 JSONL（项目根 `.cache/`）+ AiNiee 三栏术语表 xlsx（`原文|译文|备注`）→ 默认游戏根 `术语表.xlsx`。AI 精读证据判资格、定稿（写入 `glossary_full.jsonl`）后跑 `--finalize` 生成含备注的完整版；`--no-xlsx` 关掉 xlsx 走纯取证。缺 openpyxl 时默认 xlsx 自动降级跳过并警告（显式 `--xlsx` / `--finalize` 仍 fail-closed）。

v6 严格模式**不做滑动窗口猜测**（v5 误报率 ~70%）：变体只有"译文含英文原名"这一种可靠来源，其余归为 `omitted` 交人工/LLM。**"零误报"只对"是人名"成立**——Character 里的 `Bartender`、`A Student` 等泛称会进草稿，定稿时须剔除只留专有词汇。格式见 [names/README.md](names/README.md)。

## linear/ — 剧情线性模式

给 Ren'Py 游戏加/改**线性模式**（按顺序自动串剧情，跳过沙盒地图导航）。**子命令表与参数以 [linear/README.md](linear/README.md) 为准**，这里只留判决口径：

- **先判路线**：`analyze` 报「导航层调度器」→ 走「接管导航层」（`config.label_overrides` 指到统一循环，事件顺序/门控复用作者 if 链）；**不要手抄上百块调用链**——FriendshipClub 0.18 的 152 块 AI 链即反面样本（5 处 flag↔label 编号错位、17 处星期算术漂移、1 个从未置 True 的幽灵 flag、1 组重复块）。
- **`lint` 只证伪、不证实**：它查「表/链自身有没有矛盾」，不是「玩家真的按这个顺序看到」；结论行固定带边界提示。要证实顺序与门控用 `trace`（埋点 `config.label_callbacks`，删 `game/zzz_linear_trace.rpy` 即还原）。
- **表式补丁**（`LIN_ORDER`/`LM_STORY` + 回调）交付前跑 [linear/lm_verify.py](linear/lm_verify.py)（A 表完整性 / B 顺序 hazard 提示 / C 外部依赖硬伤必须为 0 / D FF 守卫语义）；`lm_jump_scan.py` 补「场景体内 jump 被回调劫持」的口子；`lm_redirect_check.py` 钉「jump 收尾也要接回下一场」；`lm_save_progress.py` 不启动游戏读存档看进度。
- **实验性边界**：`add` 会拒绝自带线性机制的游戏；场景候选靠「对话密度 + 桩标签过滤」推导，表外剧情性标签必须手工纳入；`LM_GATES` / `LM_DAY_MOD` 需按游戏调度链手动校准。**`add`/`trace` 属实验性功能**——会用「整段剧情被跳过」「重播/原地打转」的方式坏，发现手段是 `lint` → `trace --report`，离线审计只能证伪，交付前必须实机跑一段。设计范式见 [../references/sandbox_linear_design.md](../references/sandbox_linear_design.md)。

## setup/ — 写入类工具

安全网是「默认试运行 + `--apply` 落盘 + 首次 `.bak`」。改完任一写入类工具，在样例游戏上跑三连：**试运行**（核对改动清单）→ **落盘**（确认 `.bak` 生成）→ **回滚**（`Copy-Item <文件>.bak <文件> -Force`，再跑试运行确认行为一致）。

```bash
python setup_i18n.py --path <game> --lang schinese        # 初始化多语言（建 game/tl/）
python add_fonts.py <game> path/to/font.ttf               # 添加字体（位置参数 fonts，可多个）
python switch_default_language.py <game> schinese         # 切换默认语言
python fix_lang_button.py <game> --apply                  # 修语言按钮写死（先试运行）
```

## 典型工作流

```
1. python setup/setup_i18n.py ...                     → 初始化多语言（建 game/tl/）
2. python renpy-tools-cli.py all <项目> -l schinese  → 一键体检
3. python renpy-tools-cli.py integrity <项目>        → 变量/角色/标签结构与转义
4. python renpy-tools-cli.py untranslated <tl目录> --csv → 缺句清单
5. python names/unify_name_translations.py ...       → 统一角色名翻译
6. python renpy-tools-cli.py all <项目> -l schinese  → 最终校验（退出码 0 才算收尾）
```

## 备份机制

所有会**修改已有文件**的工具在首次写入前，把原文件备份为同目录 `.bak`（`script.rpy` → `script.rpy.bak`）。

- `.bak` 只在首次生成，后续不覆盖，保留最原始版本
- **fail-closed**：备份创建失败会停止写入，不会"只警告后继续覆盖"
- 回填与缓存写入用原子替换，避免中断留下半个文件
- 恢复：`Copy-Item script.rpy.bak script.rpy -Force`
- `unify_name_translations.py` 另有整目录 `.fix_name_backup/` 快照，双层保障

## 回归测试

纯标准库 unittest，无需 pytest。**先分清两件事，别把测试用错地方**：

1. **用 skill 翻译游戏（普通用户 / 执行翻译任务的 AI）不需要跑这里的 `unittest`。** 这些是「测 skill 脚本自身逻辑」的开发测试，不检查你的游戏译文；检查游戏译文跑 `renpy-tools-cli.py tcheck <项目目录>` 即可（直接扫游戏 `.rpy`，秒级）。
2. **改 skill 源码时才跑开发测试，日常默认只跑对应的「测试类」，不要上来就跑全量。**

```bash
cd tests

# 日常按场景只跑对应测试类（进程内直跑，通常亚秒到几秒出反馈）
python -m unittest test_renpy_tools.TestProtectionAndJsonApply test_renpy_tools.TestJsonApplyMinimal  # 改 apply / JSON 回填
python -m unittest test_term_lock                                                                        # 改 termlock
python -m unittest test_lang_names.TestTLDirInference                                                    # 改语言/路径推断
python -m unittest test_tl_check_crash -k glossary                                                       # 改 tlcheck 某判据：用 -k 过滤相关测试
python -m unittest test_cli_surface.TestTCheckCommand                                                    # 改门面 tcheck 子命令

# 以下才需要跑慢契约测试或全量：
# - 改了门面注册表/契约（test_tool_registry、test_checker_contract）或整个门面 --help 契约（test_cli_surface 整文件）
# - 改了公共解析/路径底层（shared/rpy_syntax.py、shared/lang_names.py、shared/base_checker.py）→ 相关类测完后再跑一次全量兜底
# - 准备打包发版前 → 跑一次全量
python -m unittest discover            # 全量（分钟级，仅作兜底，不作日常单点修改的第一步反馈）
```

为什么按「测试类」拆而不是按「测试文件」拆：`test_cli_surface`（逐个起子进程跑 `--help`）和 `test_tool_registry`（逐个实跑检查器）这类契约测试**一个文件就要跑几十秒**；改函数逻辑时跑它们纯属白等。`unittest` 原生支持「模块.类名」和 `-k 关键字`，不装 pytest 也能把反馈压到一秒级。

跑测试会生成 `__pycache__`（`.gitignore` 已忽略；分发前请清理），可用 `PYTHONDONTWRITEBYTECODE=1` 禁止生成。

**测试的职责分工**（改测试前先想清楚要守哪一类）：

- **行为测试**（绝大多数）：解析层 / 回填安全 / 各检查器的误报边界。防回退，是资产。
- **契约测试**：门面 `--help` 全通、检查器只读红线、账本原子写、`INDEX.md` 新鲜度、入口结构（单一「场景路由」小节/description 长度/无代码块、参考可从索引到达）。守结构漂移。
- 文档里**不写数字**：用例数、子命令数、检查项数一律由 `python renpy-tools-cli.py docs` 现算；`test_conventions.py` 会拦住任何写死的计数。

## 覆盖范围与盲区

**有测试**：公共解析层（`shared/rpy_syntax.py`、`shared/backup.py`）、`tl_check`、`autotranslate` 回填安全、`check_untranslated`、`check_translation_integrity`、`unify_name_translations`、`fix_missing_tags`、`sync_namebox_translation`、`check_crash_risks`（误报边界双向断言）、CLI 参数透传与 `all` 批次/tl_dir 换算、门面全子命令 `--help` 契约、线性模式生成器、`check_fonts` / `check_i18n` / `rpa_index`、外置 JSON 配置加载器、`urm_install`、`checks/` 中零覆盖检查器（`check_type_safety` / `check_duplicate_translations` / `check_func_text` / `check_ui_text` / `check_translation_misuse` / `check_auto_trans` / `check_button_missing_translation`）。

**零测试**（使用时留意）：`sdk/` 下 `analyze` / `check_assets` / `setup_i18n` / `setup_fonts`、`setup/` 下 6 个写入类工具、`checks/` 下 `check_label_issues` 与 `lint_check`。

`optimize_assets.py` 曾是真 bug 源（`.m4a` 未处理导致 `TypeError`、GBK 控制台 emoji `UnicodeEncodeError`、把全量降级说成「优化完成」）。已修但仍无自动化测试——它依赖外部二进制（pngquant/jpegoptim/ffmpeg），没有这些工具的机器上只会走降级路径，测不出压缩逻辑本身。

## 许可证

MIT License — 可自由使用、修改、分发。