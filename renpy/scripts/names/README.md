# names/ — 人名翻译统一

> 术语与人名统一是「取证 → AI 定稿 → 脚本回填」的工序，不是一键黑盒。策略与术语判资格见 [../../references/translation_workflow.md](../../references/translation_workflow.md)（§2.5–2.6），全局回填契约见 [../README.md](../README.md)。

| 脚本 | 用途 |
|------|------|
| `make_glossary.py` | 术语表草稿生成（生产端）：扫 tl strings 取证，产出 glossary.json 草稿 + 证据 JSONL（`.cache/`）+ 默认落**游戏根目录** `术语表.xlsx`（AiNiee 三栏 `原文|译文|备注`，按列序读取）；`--finalize <定稿>` 据 AI 定稿生成完整版，`--no-xlsx` 纯取证 |
| `apply_glossary_body.py` | 批式正文人名统一（无审核需求时用）：glossary 直改，产出 apply 批次 JSON |
| `unify_name_translations.py` | v6 主流程（需审核/回滚时用）：收集 → 分类 → 统一；另有中文变体两步 `zh-discover` / `zh-apply`（独立的第 4/5 步，不并入默认三步） |

中文变体为什么单开一步：Step 2 的变体只认「译文含英文原名 / 含标准译名」，所以「露西 / 鲁茜」这种**中文↔中文分歧**永远落不进 variants，只会沉到 omitted。两步的分工是 **脚本出确定候选 → AI 只裁决是否同一人/留哪个写法 → 默认人工标 confirmed 才落盘**，`--auto` 才按置信度放行。

```bash
python make_glossary.py <项目> --lang schinese -o glossary.json   # 草稿+证据+xlsx（默认 游戏根/术语表.xlsx）
python make_glossary.py <项目> --finalize glossary_full.jsonl     # AI 定稿 → 完整版 xlsx（备注=info）
python make_glossary.py <项目> --no-xlsx -o glossary.json         # 纯取证，不生成 xlsx
python unify_name_translations.py -g glossary.json -t game/tl/schinese --step collect
python unify_name_translations.py --step classify          # 人工审核 omitted_refs
python unify_name_translations.py --step unify --dry-run   # 预览
python unify_name_translations.py --step unify --apply     # 执行
python unify_name_translations.py --rollback -t game/tl/schinese

# 中文变体（同一个人前后译名不一致）
python unify_name_translations.py -g glossary.json -t game/tl/schinese --step zh-discover
#   → .cache/name_zh_variants.json（候选+证据）、.cache/name_zh_variants_prompt.md（交 AI 裁决）
# AI 裁决存 .cache/name_zh_variants_verdicts.json 后：
python unify_name_translations.py --step zh-apply -t game/tl/schinese           # 只放行 confirmed
python unify_name_translations.py --step zh-apply -t game/tl/schinese --auto --min-confidence 0.9
python ../translate/autotranslate.py apply game/tl/schinese --input game/tl/schinese/.cache/name_zh_variants_apply.json --overwrite
```

中文变体边界：候选只取「长度 = 标准译名 ±1 且首字或末字对齐」的连续汉字片段，**零字符重叠的写法（露西→鲁茜）脚本捞不到**，只进 `unresolved`，由 AI 在裁决的 `suggestions` 里提出、脚本核对是否逐字出现在证据行后才收。AI 提议但不存在的写法会被驳回。回填不自己写文件，走 `autotranslate apply`（锚点三重匹配 + `.bak`）；`--rollback` 只作用于 Step 3 的英文变体替换，两套备份不要混用。

术语表格式：`{"Tomori": "灯里"}` 或 `[{"src": "Tomori", "dst": "灯里"}]`。
AiNiee 导入用 xlsx：表头 `原文|译文|备注`，跳过表头按列序读（第 1 列非空即收）；备注仅放极简消歧辅助（身份/简称/特指提示一句话），**不写备选译法**（模型约束只要唯一译文），无则留空。
资格判定见 [../../references/translation_workflow.md](../../references/translation_workflow.md)。
