# polish — 润色与审稿批次编排

本组只做**切批与格式适配**，不直接写 `tl` 文件；唯一写回与标签/变量保护出口是 `../translate/autotranslate.py apply`。

- **润色（`--mode polish`）**：按场景切连续剧本块（默认只给译文），不顺才改、一轮定稿。
- **审稿（`--mode review`）**：按场景切原文 + 译文对照块，只挑错译、漏译、方向反、专名不一致。

流程判据与命令全文见 [../../references/translation_polish.md](../../references/translation_polish.md)。

## 管线图（润色与审稿共用后半段）

```
plan_batches.py --tl <tl目录> --mode polish|review [-o <目录>]
  -> batch_NNN.json（锚点池） + batch_NNN.prompt.md（含判据/红线/剧本块）
  -> AI 按 prompt 只写改动行 fixes_NNN.json（{"file:line": "新译文"}，不改的不写）
  -> merge_polish.py --pool batch_NNN.json --fixes fixes_NNN.json -o apply_NNN.json
       （只补 orig/char/type、剔未变行；打印 ⚠ 方向词变化软提醒，不拦标签）
  -> autotranslate.py apply <tl目录> --input apply_NNN.json --overwrite --dry-run
       （核对 [DRY]/[SKIP] 后去掉 --dry-run 实写：自动 .bak + 原子写 + 保留换行 + validate_translation）
  -> renpy-tools-cli.py state advance <项目> --flow polish|review --done "<批次ID>"  （标完成防重润）
```

## 文件职责

- `plan_batches.py`：切批与 prompt 生成。直接支持 `--tl <目录>` 抽条目，或 `--pool` 读 `extract_say.py` 输出；可选位置参数传 tl 目录。默认输出目录 `<项目>/.cache/polish`（润色）或 `<项目>/.cache/review`（审稿），`-o` 可改。只写 `-o` 目录和 `<项目>/.cache/` 下的统一账本。`glossary.json` 同目录若有 `glossary_notes.json`（或 `--notes` 指定），只把本批命中的人名/说话人极简备注附进 prompt；审稿另附 `polish_criteria.REVIEW_RUBRIC` 裁决基准。
- `merge_polish.py`：纯格式转换。把 `{"file:line": "新译文"}`（也容错接受带 `file/line/trans` 的数组）补全为 `autotranslate.py apply --input` 吃的列表；**不做标签结构拦截**，只在「被/把/不/没/未/别」发生有无翻转时打印 `⚠` 提醒（不影响退出码）。正常产出返回 0，文件读写出错返回 2。
- `extract_say.py`：可选独立抽池工具（把 tl 目录全部 say 条目导成 JSON 池）；`plan_batches.py --tl` 已内置同一解析，日常不必单独跑它。
- `_say_parse.py`：基于 `shared/rpy_syntax.py` 的 say 条目薄解析适配，提供稳定锚点（原文注释行号 `line`）。

## 账本与防重润

统一走 `shared/state_ledger.py`（不再自写 `polish_state.json` schema）：

- 润色 `flow=polish` → `<项目>/.cache/polish_state.json`；审稿 `flow=review` → `<项目>/.cache/review_state.json`。
- `plan_batches` 每次切批把里程碑与 `next` 原子写入账本；`done` 列表里存已完成的批次 ID（首行锚点 `文件:行号`）。
- 重跑 `plan_batches` 默认跳过：`done` 批次覆盖的行、以及已发放但未标 `done` 批次覆盖的行。
- `--reset` 只把未完成批次文件移入 `<输出目录>/_superseded/` 后重切；要连已完成批一起重润需显式再加 `--include-done`。

## 常见坑

- **只改 `-o` 目录不等于已生效**：AI 写完 `fixes_NNN.json` 后必须走 `merge_polish` + `autotranslate.py apply` 才会落进 `tl`；`apply` 报 `[SKIP]` 的条目要逐条看原因（丢标签、原文变动或行号锚点漂移），不要不看输出就标 `done`。
- **审稿一定要 `--mode review`**：润色模式默认只给译文，别拿润色模式去查错译。
- **Windows 路径分隔符**：`merge_polish` 已兼容 `\` 与 `/` 混写，但键里的文件名要与批次池相对路径一致（如子目录 `sub/a.rpy:12`）。
