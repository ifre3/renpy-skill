# checks/ — 只读检查器

> 本组是「AI 顺手小工具」的主力：全部只读、单命令进出。统一 CLI 用法与全局安全网见 [../README.md](../README.md)，全量脚本清单见 [../INDEX.md](../INDEX.md)。

只报告问题不改文件；唯一例外是用户显式点名的导出：`check_untranslated --csv`、`check_charname_translation --stub`（`tl_check.py` 在 `checks/` 目录内，但带 `--fix` 才会写文件，同样遵守先备份再原子写）。
想「找出问题」来本组（或 `renpy-tools-cli.py all`），想「修掉问题」去 `../translate/` 或 `../setup/`。

每个检查器声明模块级 `CHECKER`（`name`/`summary`/`takes`/`requires_tl`），门面的子命令由此派生这四项；「子命令名→脚本路径」映射在 `../shared/tool_registry.py` 的 `TOOL_SCRIPTS`。

已知边界与判据出处（细则别在多处抄）：

- **`tl_check` 术语一致性自动启用**：项目根 / 游戏目录存在术语表时自动加载校验并进入 `all`（防漏传 `--glossary` 假绿）；`--no-glossary` 关闭，`--glossary-allow` 免检。硬保留行（`new==old` 且整行是 hex/base64/URL/路径/UUID）默认免检（`shared/allowlist.py`）。三级分级、`--score`、`--stale` 等见 [../../references/tl_check.md](../../references/tl_check.md)。
- **`check_label_issues` 边界**：两遍扫描（先收集全项目标签再判引用），只认**语句位置**的 `jump`/`call`，默认跳过 `tl/`（`--include-tl` 可开）。已知 WARNING 噪音：`MISSING_RETURN` 会把「靠 jump 结束」的标签算上、`ORPHAN_LABEL` 是没人跳转的标签。
- **名字栏机制**：`who` 显示走 `substitute(translate=True)` → `translate_string`，名字框是否显示中文取决于 tl 里有没有 `old "名字"` **完全匹配**的条目，与名字定义位置无关。`check_auto_trans` 只覆盖 menu 等 strings、不覆盖 `Character("Name")`，这个缺口由 `check_charname_translation`（`--stub` 可导出骨架）补。细则见 [../../references/namebox_translation.md](../../references/namebox_translation.md)。
- **`lint_rpy.py` / `lint_report.py`**：tl 格式层检查（E001–E012 等，不需 SDK），未入门面；`lint_report` 按文件汇总。语言默认 `schinese`，非简中项目显式传 `-l <lang>`。
- **`check_missing_translation.py`（子命令 `missing`）**：原 `ui`/`button`/`misuse`/`func` 四合一。纯字面量 screen 文本归 INFO（Ren'Py 自动捕获），拼接/插值文本与 f-string 归 BUG；`Character("[var]")`、`define/default` 误用 `_()`、`_()` 内插值缺 `!t` 归 BUG；`show text`/`renpy.input`/`notify`/自定义屏幕调用归 WARN；`init python` 数据长文只报不判。判据全在源码层，`requires_tl=False`。
