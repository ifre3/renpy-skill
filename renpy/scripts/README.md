# Ren'Py Tools — `scripts/` 脚本与统一 CLI

> **定位**：给 AI 调用的工具箱，分两类——
> - **小工具**：只读检查与轻量修补，单命令进出，默认只读或试运行（如 `checks/`、`setup/` 大部分工具）。AI 按需直接调。
> - **重工作流**：线性模式（`linear/`）、机翻与术语主线（`translate/` + `names/`）。按固定工序跑，主链与验收判据以对应 references 为准，不当顺手小工具随便单跑一段。
> - **轻编排批次链**：润色与审稿（`polish/`）只负责切场景块与薄格式合并，AI 直接按批 prompt 改，统一交 `autotranslate.py apply` 写回，见 [../references/translation_polish.md](../references/translation_polish.md)。

## 依赖与环境边界

- **强制依赖**：纯 Python 标准库，零强制第三方包。`autotranslate.py` 网络层用标准库 `urllib`，**不需要 `requests`**。
- **可选第三方库**（仅特定功能用到时才需要，缺失走降级或 fail-closed 报错）：
  - `openpyxl`：xlsx 读写（`make_glossary.py` 的术语表 xlsx、`sync_namebox_translation.py`、`fix_translation_comments.py`；`make_glossary` 缺库时默认路径降级只出 JSON 并警告，显式 `--xlsx` / `--finalize` 仍 fail-closed）。
  - `fontTools`：字形级处理（`fontcheck` 字形覆盖全扫、`translate/patch_glyphs.py` 补字；缺库时前者跳过字形节、后者 fail-closed）。
- **外部二进制与 SDK**：
  - `optimize` 依赖外部压缩工具（pngquant / jpegoptim / ffmpeg）；缺失时逐文件降级复制，并以退出码 `1` 如实报「一个都没优化成」，别看「处理结束」就以为压过了。
  - CLI 子命令里 `lint` 需要 SDK；编译、打包、生成/合并 strings 走 `sdk/cli.py` 的 Python 方法（`distribute` / `android_build` / `web_build` / `translate` 等，**不是** CLI 子命令），见 [../references/sdk_config.md](../references/sdk_config.md)。`tablet` 需拷入 SDK 目录运行。
- **反编译薄桥接 `unrpyc`**：只调本机已装 `rpycdec`（自动探测 `decompile` / `rpyc decompile` 子命令）或 `--unrpyc-script` 指定的本地 `unrpyc.py`，纯子进程、默认跳过已有 `.rpy`、**绝不下载源码**。缺工具退出码 `2` 并给隔离安装命令。简单场景优先 AI 直接跑外部 CLI（先 `--help` 核对参数）或仓库外 `renpy-script-decompile` 技能。

## 分组索引（细则各归其位，不在本页重复抄流程）

全部脚本路径、用途与对应子命令见自动生成的 [INDEX.md](INDEX.md)。实时子命令列表跑 `python renpy-tools-cli.py list`。

| 目录 | 定位与一句话职责 | 细则入口 |
|------|------------------|----------|
| `checks/` | 只读检查器（小工具）：`tlcheck`、完整性、覆盖、术语锁、字体、载荷等；进 `all` / `tcheck` | [checks/README.md](checks/README.md) |
| `translate/` | 翻译写入与修补：回填、标签修复、补字形、图片烧字、名字框同步 | [translate/README.md](translate/README.md) |
| `names/` | 术语取证（`make_glossary`）与人名/中文变体统一 | [names/README.md](names/README.md) · [../references/translation_workflow.md](../references/translation_workflow.md) |
| `polish/` | **轻编排批次链**：按场景切批（润色/审稿两模式）生成 prompt，AI 写改动 JSON 后薄合并，统一交 `autotranslate apply` 回填 | [polish/README.md](polish/README.md) · [../references/translation_polish.md](../references/translation_polish.md) |
| `linear/` | **重工作流**：线性模式分析、审计与实验性补丁生成（自带线性优先复用） | [linear/README.md](linear/README.md) · [../references/sandbox_linear_design.md](../references/sandbox_linear_design.md) |
| `setup/` | 项目适配写入（小工具为主）：i18n 初始化、字体、语言按钮、URM、平板补丁等 | [setup/README.md](setup/README.md) |
| `sdk/` | Ren'Py 官方 SDK 的 Python 门面（lint / compile / 打包等） | [../references/sdk_config.md](../references/sdk_config.md) |
| `shared/` | 内部基础设施（备份、rpy 解析、注册表、文档生成），AI 不直接调用 | — |

## 统一 CLI 使用要点

```bash
python renpy-tools-cli.py list                           # 门面全部子命令
python renpy-tools-cli.py docs --write                   # 新增/删除/改名脚本后重生成 INDEX.md
python renpy-tools-cli.py all <项目> -l schinese         # 只读体检（默认只打结论）
python renpy-tools-cli.py tcheck <项目或tl目录> [-l 语言] # 轻量三检：tlcheck + integrity + termlock
python renpy-tools-cli.py state show <项目> [--flow 名]  # 长流程跨会话账本（续跑先看）
```

- **轻量三检 `tcheck`**：只跑 `tlcheck` + `integrity` + `termlock`（无术语表时 `termlock` 自动跳过不算失败），并发只读执行、按序打印；退出码 `0` 通过、`1` 至少一项未过、`2` 参数/路径错误。查 UI/字体/按钮/覆盖度等全量问题再跑 `all`（覆盖范围以 `tool_registry.ALL_GROUP` 为准）。
- **`all` 的输出与退出码**：默认只打「非 ok 项一行结论 + 最多几条证据行 + `next_actions`」，完整原文落 `<项目>/.cache/audit/<时间戳>/<子命令>.log`；`-v/--verbose` 打原文并改为顺序执行，`-q` 只留汇总，`--no-log` 不落盘。默认并发子进程（上限见代码 `_run_jobs`）。退出码 `1` 表示查出了问题，不是脚本崩溃（崩溃会有 traceback）。
- **`all --json` 与单命令 `--json`**：`all --json` 让 stdout 只出一份汇总 JSON；其他支持 `--json` 的子命令由门面统一包一层 `{tool, status, counts, headline, evidence}`（`linear` / `charname` / `payloadscan` / `payloadscan` 自带原生 `--json` 的走原生）。
- **路径与别名容错**：`untranslated` 单独调用吃 **tl 目录**（`all` 会自动把项目根换算成 `game/tl/<lang>`）；缺 `game/tl/<lang>` 时 `all` 会列明跳过项并提示先跑 `i18n`。子命令可按脚本文件名或连字符别名调用（如 `tl_check`、`check_term_lock`，由 `tool_registry.ALIASES` 自动派生），猜错名时报告最接近的几个候选。
- **长流程账本 `state`**：子命令 `show / init / advance / decide / check` 读写 `<项目>/.cache/<flow>_state.json`（原子写 + `.bak`，`done` 幂等去重），**别手改 JSON**。

## 写入安全网与回填契约

- **备份与原子写**：自研修改已有文件的工具在首次写入前备份同目录 `.bak`（只首次生成，后续不覆盖，保留最原始版本）；**fail-closed**——备份失败即停止写入；写盘用原子替换，避免中断留下半个文件。恢复：`Copy-Item script.rpy.bak script.rpy -Force`。`unify_name_translations.py` 另有整目录 `.fix_name_backup/` 快照（只管它自己的 unify 步骤，正式落盘优先走 `autotranslate apply`）。
- **写入类三连验证（改工具源码后）**：在样例游戏上按「试运行（核对改动清单）→ `--apply` 落盘（确认 `.bak` 生成）→ 用 `.bak` 回滚后再跑试运行」验证。各工具自身不自动跑 SDK lint/compile，写完要自己跑终验。
- **回填安全规则**（`autotranslate.py apply`）：
  - 核对**行号处的原文、目标角色、目标为空**三者，不凭「附近几行」写入；`--input` 不给 `line` 时按 `orig` 在该文件内唯一匹配定位，多处匹配拒写并列候选行号。
  - 保护 `{tag}`、`[expression!t]`、`[[`/`{{` 与反斜杠转义，写前校验数量、参数与嵌套结构。
  - 默认只填空译文，覆盖非空需显式 `--overwrite`；缓存中 `status=warn` 默认不回填（`--include-warnings` 才用，先人工确认）。
  - 翻译缓存与 `apply` 详解见 [../references/translation_workflow.md](../references/translation_workflow.md) §3.1；机翻调用参数一律以 `autotranslate.py translate --help` 为准。

回填 JSON（`apply --input <json>`）每条最少三个字段，`line` / `type` / `char` 可选：

```json
[{"file": "chapters/ch1.rpy", "orig": "Hello [name!t]", "trans": "你好 [name!t]"}]
```

- `file` 相对翻译目录；`orig` 须与 `old` 行或 `#` 注释里的原文一致；`trans` 写译文本身（不带外层英文引号）。润色管线产出的带 `line/type/char` 完整 JSON 可直接喂入。

## 检查器契约与已知边界

- 检查器在模块顶层声明 `CHECKER`（`name` / `summary` / `takes` / `requires_tl`，契约层 `shared/base_checker.py`）；门面的名称、简介、参数换算由它派生，「子命令名 → 脚本路径」只在 `shared/tool_registry.py` 的 `TOOL_SCRIPTS` 维护。
- **只读红线**：检查器全部只读，唯一例外是用户显式点名的导出（`check_untranslated --csv`、`check_charname_translation --stub`）；`tl_check --fix` 等写入开关须用户明确要求才传。
- 具体检查器的误报边界（`label`、`tlcheck` 术语表自动探测、`lint_rpy` 等）见 [checks/README.md](checks/README.md)。正则/统计类工具（`analyze`、`label`、`check_assets`、`check_scene_term_drift`）只给线索或证伪，结论要交叉验证；测试覆盖以 `scripts/tests/` 实际用例为准。

## 维护与测试

- **索引新鲜度**：`tests/test_repo_consistency.py` 比对「重新生成的 `INDEX.md` == 磁盘」，改脚本后必须跑 `python renpy-tools-cli.py docs --write`。
- **不写死计数**：用例数、子命令数、检查项数一律不抄进文档，需要时跑 `python renpy-tools-cli.py docs` 现算；`tests/test_conventions.py` 会拦截写死计数。
- **开发测试（纯标准库 unittest，无需 pytest）**：普通用户拿 skill 翻译游戏时**不需要**跑这里的 unittest，检查游戏译文跑 `tcheck` / `all` 即可。改 skill 源码时才跑，日常先按测试模块/类定向跑，全量作兜底：

```bash
cd tests
python -m unittest test_term_lock                  # 按模块/类/-k 定向跑（秒级反馈）
python -m unittest test_tl_check_crash -k glossary
python -m unittest discover                        # 全量（慢，发版或改公共底层/门面契约后跑）
```

契约类测试（`test_cli_surface`、`test_tool_registry` 等会起子进程）较慢；可用 `PYTHONDONTWRITEBYTECODE=1` 避免生成 `__pycache__`。

## 许可证

MIT License — 可自由使用、修改、分发。
