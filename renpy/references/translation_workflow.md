# Ren'Py 翻译脚本工作流（汉化）

> 用于翻译 `game/tl/<lang>/` 下的 `.rpy`：术语一致 + 地道表达 + 全量审查。下文 `scripts/...` 相对 skill 根目录；`renpy-tools-cli.py` 即 `scripts/renpy-tools-cli.py`。
> **本文件按节号组织，只读你当前环节那节，不必通读。**

## 必要提示（先看这 10 条硬约束，细则按下表查节）

1. **跨会话续跑先读账本**：`python scripts/renpy-tools-cli.py state show <项目>`，从 `next` 接着干，`done` 不重做，`decisions` 不重问用户；进度推进一律用 `state advance` CLI，不手改 JSON。
2. **两个必须停下问用户的门**：① 开工确认门（翻译方式三选一 + 范围 + 风格卡，见 §3.0）；② 术语表定稿门（人名/组织/概念粒度必须先问，未得答复不产出正式 `glossary.json`、不大规模翻正文，见 §2.5）。
3. **术语只收专名与特指称谓**：普通职业、泛指称谓（Nurse/Crowd）、系统词、UI 词不进术语表；`Character` 提取出的普通称谓也要剔除。术语表 `info` 极简、**只给唯一译文、不写备选译法**。
4. **批次边界落在完整条目上**：绝不截断半句；同一场景 label 的块尽量聚合，随批附术语表与上下文。
5. **结构守恒**：只填空的 `new`/`""`，不手改 `old`；`{tag}`、`[插值]`、`%%`、转义逐字保留；已有译文默认跳过。
6. **彩蛋/编码串不套「原文（译文）」**：hex/base64/URL 与谜题彩蛋逐字照留、零括注（含 `[{]%` 要写成 `[[`/`{{`/`%%`）；只有读不懂会断剧情的引文才译进正文，原文最多首次括注一次。
7. **无源码（只有 rpa/rpyc）**：优先 strings 收集法（`RENPY_UPDATE_STRINGS=1` 走遍分支收 `strings.rpy`）+ 收不到的用 `config.replace_text` 兜底；非必要不解包反编译（必须解包/反编译时直接调本机已装 `rpycdec`/`unrpyc` 外部 CLI 先 `--help`，或仓库外 `renpy-script-decompile` 技能，内置 `unrpyc` 仅为不下载薄桥接）。
8. **语言切换别写 `config.language`**：首次默认语言用 `config.default_language`（或 `switch_default_language.py`），语言按钮用 `langbtn` / `Language(...)`。写 `config.language` 会永久锁死玩家切换。
9. **翻译 ID 跟引擎版本绑定**：生成骨架优先用**游戏自带引擎或同版本 SDK**；跨版本（如 8.5→8.6）会让 voice-only 块变孤儿（`§2.5` 故障见 [translation_troubleshooting.md](translation_troubleshooting.md)）。rpyc-only 项目不跑全局 compile。
10. **收尾「全绿 ≠ 翻完」**：必跑 `tlcoverage`（查源脚本有无 tl 文件，`untranslated` 看不见整文件缺失），再按 §5b.1 三层查 screen 硬编码与 Python 数据长文，最后进游戏固定路线目验。

> **环节 → 章节反查**：

| 你正在做的环节 | 读哪一节 |
|---|---|
| 跨会话续跑 / 中断后接手 | §0 长流程状态账本 |
| 开工前跟用户确认分工 | §0.5 用户沟通契约 |
| 校验文件 / 术语表机制 / 术语表精读 | §1、§2、§2.5 |
| 同一个人前后译名不一致 | §2.6 中文变体 |
| 只有 rpa/rpyc 没源码 | §2.7 strings 收集法 |
| 开工确认门 / 风格卡 / 批次切分 / 提示词写法 | §3.0（含风格卡）、§3.1、§3.2 |
| 写译文的基本规则 / 彩蛋硬保留 | §3.3、§3.4 |
| 翻完要审查润色 | §4 审查循环（细法见 [translation_polish.md](translation_polish.md)） |
| 解包/开工前判引擎版本 | §5 版本预判 |
| 脚本全绿但玩家看到的还是英文 | §5b 收尾红线、§5b.1 三层口径 |
| 图片/字体/视频的语言级资源、screen 整段替换 | §6、§6b |
| 没源码项目兜底 | §7 `config.replace_text` |
| 目标语言不是中文 | §8、§8b 长度与膨胀 |

## 0. 长流程状态账本（跨会话续跑契约，唯一出处）

> **适用边界（轻活不套重流程）**：账本只服务**全量/大批量、跨多批甚至跨会话**的长任务。几十句级定点修改、局部精修或审稿返工**不建账本、不走下面的续跑四步仪式**，直接「读原文写译文 → `apply --input` → `tcheck`」收尾（见 §3.1 末尾轻装做法）。

上下文压缩、中断或换人接手后，最容易犯的错是**从头重跑已完成的活**。进度落 `<项目根>/.cache/translate_state.json`（润色用 `polish_state.json`、审稿用 `review_state.json`、创作用 `creation_state.json`，同一套 `state_ledger` 结构），字段：

```json
{
  "flow": "translate",
  "phase": "T2",
  "done": ["T0 摸底", "T1 术语表"],
  "next": "T2 第 7/22 批（.cache/batches/batch_007.md 起未翻）",
  "decisions": {"route": "① AI 直接翻", "scope": "全量"},
  "updated": "2026-12-23"
}
```

**读写走 CLI，别手改 JSON**：`state show|init|advance|decide|check <项目> [--flow translate|polish|review|creation] [--json]`（CLI 已做原子写 + `.bak`、`done` 幂等去重、`check` 查缺字段/空 `next`）。

**阶段编号**（进度播报与 `phase` 统一用）：

| 阶段 | 内容 | 出口判据 |
|------|------|----------|
| T0 | 摸底：版本（`script_version.txt`）/ 规模 / 语言 / 已有译文 | 开工确认门问完 |
| T1 | 术语表：`make_glossary.py` 取证 → AI 精读定稿（**定稿门**） | `glossary.json` 落盘（或用户选不翻译） |
| T2 | 分批翻译：按 §3.1 切批，逐批落盘 | 全部批次翻完 |
| T3 | 质检修复：`tlcheck` / `integrity` / `fmtlint` / `untranslated` | 退出码 0 |
| T4 | 润色（可选）：转 [translation_polish.md](translation_polish.md) | 终检 0 异常 |
| T5 | 收尾：`tlcoverage` + 固定路线目验 + 修后回归 | 退出码 0 且路线全过 |

**decisions 落账本**：开工门、定稿门等「必须问用户」的决策，用户答过一次就写进 `decisions`，后续会话沿用并在汇报里带一句「沿用上次决定：…」，不每会话重问。

**T5 验收路线**：每条语言跑同一条脚本路线——首小时剧情、教程与按键提示、设置（含语言切换）、存读档与删除确认、关闭游戏确认。玩家绕不过撤不回的高风险区（开场、教学、存档确认、错误提示、法务文字）全覆盖，后期彩蛋可抽样。改哪处回归哪处 + 复跑 `tlcheck`。严重度映射见 [tl_check.md](tl_check.md)。

**续跑仪式（固定四步）**：
1. `.cache/translate_state.json` 存在 → 先 `state show <项目>`，向用户汇报 phase/next 后再动手。
2. 零 token 复查现场与账本一致性（`all` 或对应检查器）；外部改过文件时以现场为准并更新账本。
3. 从 `next` 继续，`done` 不重做。
4. 每完成一阶段/批次**先落账本再继续**：`state advance <项目> --done "T2 第 7 批" --next "T2 第 8 批"`（账本与批次产物统一放 `.cache/`，理由见 §2.5 第 1 步）。

账本不存在 = 新任务走正常流程，不搞「先全项目重扫一遍」。

## 0.5 用户沟通契约（开工前的分工，清单见 translation_polish.md「用户沟通契约」节）

面向非技术用户：**用户是决策者，执行者不替用户拍板**。开工前报量级/代价/档位让用户选；风格定调给例句挑；汇报说「改了什么」配对照例句，不堆术语；异常讲「几条没改、为什么、什么影响」。触点清单见 [translation_polish.md](translation_polish.md) 的「用户沟通契约」节。

## 1. 文件校验（必做）

- 合法翻译文件须包含 `translate` 块（`translate schinese ...:` 或 `translate schinese strings:`）。
- 只有 label/say 没有 translate 块 → 不是翻译文件，跳过并明确提示格式不符。

## 2. 术语表机制（`glossary.json` 一份就够）

**正本只有一份**：项目根 `glossary.json`，扁平 `{"原词": "中文译名"}`；保留原文的专名写 `"保留原文"`。这一个文件三处直接通用：`autotranslate translate -g`（批内命中才提示）、`plan_batches.py` 润色切批（自动优先探测根目录 `glossary.json`）、`termlock` 检查（缺 `.cache/term_lock.json` 时自动读根目录 `glossary.json` 查专名漏翻英文/混用）。

- 旧项目若有 `翻译结果.md`（五章 Markdown 术语笔记）或 `术语表.xlsx`（AiNiee 三栏），保留作参考或导出副本即可，**不再要求几份文件同步维护**；要 `翻译结果.md` 做笔记也不强迫五章格式。
- 需要额外抓「保留原名却被译成某个特定中文词」（如 `Kitsune` 被译成「九尾」）时，才另建 `.cache/term_lock.json` 的 `keep` 禁用词表（可选增强，不是必经步骤）。
- 中间草稿与证据统一落 `<项目根>/.cache/`，不往游戏根目录堆散文件。

## 2.5 术语表精读（脚本取证 → AI 判资格 → 一次问清）

`make_glossary.py` 只做确定性取证；**术语资格与消歧由 AI 读原文判定**。

1. **读证据**：读 `.cache/glossary_draft_<项目名>.json.evidence.jsonl`（count/collisions/where），跨会话产物都落 `<项目根>/.cache/`。
2. **分批略读原文判资格**（~200 行/批、跨不连续区域采样）：
   - **只收专有名词 + 特指称谓**（人名/别名/组织/作品特有概念/指代唯一对象的称谓如 `Mr. Hirai`）。系统词（好感度/属性）、引擎 UI、普通职业、泛指称谓（Nurse/Everyone/Waiter）、描述性表达一律剔除——**Character 定义不豁免**（`Bartender` 进了草稿也要删）。
   - **重点抓「人名是常见词」与「旧词新用」**：角色名恰好是普通英文/日语词（如 `Yokubo` 本意「欲望」、`Autumn` 本意「秋天」）时，不锁进术语表模型就会把它当人名以外的普通名词翻成「欲望/秋天」，句子直接读不通。这类名字**无论保留原文还是统一汉化都必须进 `glossary.json`**。
   - **复核张冠李戴**：对照 `characters.rpy` 的 `Character(...)` 与译文，抓人名错位。
3. **人名与专名粒度并入开工确认门一次问清**（见 §3.0，不单独再停一轮）：
   - 默认建议：人名保留原文或统一译名（**关键是全篇统一一种**，别一半罗马音一半意译）；组织/作品特有概念默认汉化；现实品牌药名默认汉化，广为人知的娱乐 IP 梗可保留原文。把默认粒度连同少量代表例句交给用户一并拍板，用户说「按默认」就直接定稿。
4. **写定稿 `glossary.json`**：key 取最短自然稳定边界；value 只写唯一译名或 `"保留原文"`（不写备选译法）。跑 `termlock <项目>` 验证无漏翻英文/混用（改名要连同 `strings` 段 `new` 行一起整批改）。用户明确要 xlsx 或消歧 `info` 表时，才跑 `make_glossary.py --finalize` 另出导出副本。

## 2.6 中文变体（同一个人前后译名不一致）

`unify_name_translations.py` 只跑中文变体两步（早期英文变体三步已移除；英文漏翻走术语表 + `apply_glossary_body.py` / `autotranslate`）。「露西→鲁茜」式**中文↔中文分歧**用：

| 步 | 谁做 | 动作 |
|----|------|------|
| `--step zh-discover` | 脚本 | 扫非标准译名且无英文原名的行，按「长度 ±1 且首末字对齐」聚合候选，产出 `.cache/name_zh_variants.json` 与裁决提示词 `name_zh_variants_prompt.md` |
| 裁决 | AI | 判是否同一人、保留哪个写法；补充写法写 `suggestions`，**必须逐字照抄证据行里出现过的片段** |
| `--step zh-apply` | 脚本 | 核对证据真实性，产出 `.cache/name_zh_variants_apply.json` |

- **预过滤**：`scripts/shared/generic_terms.py` 把泛称（Everyone/Girl A）与常用词碎片（个人/所以/你妈）分桶，不送审但留在 JSON；词表误伤直接改这个文件。
- **零重叠变体**（露西↔完全不同的零重合写法）：脚本捞不到，靠 AI 在裁决 `suggestions` 中补出证据行里真实存在的写法。
- **默认人工确认**：裁决标 `"confirmed": true` 才落盘（`--auto --min-confidence 0.9` 才自动放行）。
- **落盘走统一 apply**：`python scripts/translate/autotranslate.py apply <tl_dir> --input .cache/name_zh_variants_apply.json --overwrite`（锚点三重匹配 + 原子写 + `.bak`；回滚用该备份）。

## 2.7 无源码项目（只有 rpa / rpyc）：strings 收集法

只剩 `.rpa`/`.rpyc` 时 `translate` 生不出正常块骨架，优先用引擎字符串收集：

```powershell
# Windows PowerShell：在游戏根目录运行
$env:RENPY_LANGUAGE="schinese"; $env:RENPY_UPDATE_STRINGS="1"
.\<游戏可执行文件>.exe
# 走遍全部分支（菜单、设置、存读档确认、各结局）后正常退出 → 生成 game/tl/schinese/strings.rpy
```

- 只收**经过翻译系统**的串：对白、菜单选项、`_()`/`__()` 包过的界面文本；未标记的 Python/硬编码串走 §7 `config.replace_text`。
- **只收走过的分支**：多结局/隐藏线没玩到就没条目，一次通关 ≠ 全覆盖。
- 生成后是正常 tl 文件，按 §3/§4 翻译并用 `tlcheck` 检查。
- 没有语言入口或默认英文时：首次默认中文用 `config.default_language`（或 `switch_default_language.py`），语言切换入口用 `langbtn` / `Language` action（参考 §0 与 SKILL.md 语言修复顺序），**别写死 `config.language`**。修完跑 `langcheck` 自检。
- 图片/视频/字体按 §6 放 `tl/<lang>/` 同路径覆盖。

需**长期维护或双语切换**才考虑解包反编译（见 [player_tools.md](player_tools.md)），回到正常 tl 流程；代价是作者更新后要重新对齐。一次性交付优先收集法，不动包体。

## 3. 翻译规则

### 3.0 开工确认门（项目级翻译必经，一次问清，不连环追问）

**官方 `translate` 短路径与实测陷阱**（2026-12-27 在本机 SDK 与真实游戏副本实测通过，无需 LinguaGacha）：
- 生成基线：匹配版本 SDK 跑 `<sdk_python> <sdk>/renpy.py <项目> translate <lang>`；发行版游戏优先用**游戏自带引擎启动器** `<游戏目录>/lib/py3-*/python.exe <游戏目录>/<Game>.py <临时项目目录> translate <lang>`（用游戏自身引擎版本解析，避免新 SDK 版本差，且项目路径指临时副本不碰原目录）。
- 纯 `.rpyc` 项目官方 `translate` 只读 `.rpy`（只产 `common.rpy`）：先用 `renpy-tools-cli.py unrpyc` 反编译补出 `.rpy`（放在临时项目 `game/` 下）再跑 `translate`。
- 官方骨架目标行默认填入**原文**而非空 `""`：`autotranslate scan` 默认会显示 `0 待翻译`；API 机翻要加 `autotranslate translate <tl_dir> --skip-same`，宿主 AI 翻译用 `scan --skip-same`（或 `collect_pending(..., skip_same=True)`）取 `{file, orig, line}` 后生成 JSON，执行 `autotranslate apply <tl_dir> --input <json> --overwrite` 回填，再跑 `tlcheck` 验收（实测回填数与 `tlcheck` 剩余 `new==old` 数完全吻合）。

**定位边界（2026-12-27 用户明确）：本 skill 不整合专业整游初翻流程**（不内建 AiNiee/LinguaGacha 那种多引擎批量机翻调度、整游工程管理与自动术语库生产管线）。整游初翻只有两条路，先问用户选哪条；初翻完成后，质检、术语统一、补漏与润色提质都由本 skill 接手。

摸底后用**一次提问**（可用单选/多选组合题）把下列决定一起确认，**不要拆成术语门、粒度门、风格门连停三轮**。用户回「按默认/直接开翻」时按下面默认处理（默认优先问外部工具意愿；用户不愿装/没 key 则用补译工具）：

1. **初翻路线（二选一，不含后处理）**：

   | 路线 | 适用 | 现实约束与做法（如实告知用户） |
   |------|------|------|
   | **① 外部专业翻译工具（AiNiee / LinguaGacha 等）** | 整游大体量初翻、想要成熟术语库/批量机翻调度的用户 | **主动询问用户是否已装、或愿不愿意自行下载安装** AiNiee（AGPL-3.0 系，只外部使用不 vendor 不抄代码）或 LinguaGacha，由用户自配模型 API key（可提示本机 SDK 目录已有 `AiNieeOutput/`，若用户有 AiNiee 环境优先复用）。**优先让用户在工具自己的 GUI/CLI 里跑完初翻**产出译文或 `tl` 文件，skill 不代管整游初翻管线；用户明确要求且工具已装时，也可 AI 子进程黑盒调其官方 CLI（先 `--help`）。未安装不静默下载；LinguaGacha 须告知「准备阶段可能改输入目录 + CLI 默认选覆盖式翻译包」，只在干净副本上操作或用 `run -p` 明确指定独立 `game/tl/<lang>/` 包，验收同时看 rc=0 与 JSONL `finished.status=="done"`，发布译作按其 README 显著署名。命令细节见 `tools_boundaries.md` §2 |
   | **② 用 skill 自带补译工具（轻量补译/补漏/小批量）** | 用户不想装外部工具，或只需补漏句、补新增文本、翻小章节/零散 strings | 本 skill 的补译定位，**不当专业整游初翻引擎宣传**：a) 本地 LM Studio 小模型（如 MT3/Hy-MT 1.8B）或自有 OpenAI 兼容 API → `autotranslate.py translate`（默认只补空译文/漏句；官方骨架预填原文须加 `--skip-same`）；b) 不花 API 钱 → 宿主 AI 用 `autotranslate.py scan --skip-same` 取原文，按上下文直翻成 JSON 后 `autotranslate.py apply --input <json> --overwrite` 回填。产出仍需 `tlcheck` 验收 |

   **公共后处理（两路通用，不属于初翻路线本身）**：初翻出来后统一走 `tlcheck`（崩溃/标签/插值）→ `termlock` / `names`（术语与人名一致）→ `tlcoverage`（覆盖缺口）→ 用户要提质再做 `polish` 批次链（审稿 `--mode review` 查错、润色 `--mode polish` 改顺，统一 `autotranslate.py apply` 回填）。

2. **范围**：只补空译文（`autotranslate translate` 默认）／重翻已有非空旧译文（`autotranslate translate --retranslate` + `apply --overwrite`，先备份）／润色/审稿提质（`polish` 批次链）。
3. **人名与专名粒度**：给默认建议（人名统一保留原文或统一译名、组织与作品特有概念默认汉化），附 3–5 个代表人名例让用户顺手拍板（结合 §2.5 结果）。
4. **目标语言**：默认按 `game/tl/<lang>/` 路径推断，一并确认即可。

风格与语体规则：用户没特殊要求时用默认（对白自然口语、旁白中性、脏话等强度、数字随原文），**不默认追问 5 条风格卡**。需要固定特殊文风（贵族腔、方言、敬语规则）时写 `<项目根>/.cache/style.md`，由 `plan_batches.py --style` 自动整段注入每批润色 prompt。**「对白口语」≠ 全员拉平**：教授/贵族/古人、书信与系统文案照旧书面（判据见 [translation_polish.md](translation_polish.md) 的「判据与术语」节）。

### 3.1 批次切分（按工具真实行为对齐）

- **`autotranslate.py translate`**：按 `batch_chars`（默认约 500 原文正文字符）切批，单句超长整条独立成批，绝不截半句；同一文件按行号顺序连续进批，天然带上下文。**不在行首加说话人名字前缀**（实测小模型会把人名前缀当成格式标签开始造 `{line}...` 幻觉标签、回显人名或漏行）。
- **AI 手动审校 / 润色**：用 `polish`（`plan_batches.py`）按场景边界合并相邻短场景切批（默认 150 条/批，质量优先 100），连续剧本块渲染、不截断长句、只输出改动行（见 [translation_polish.md](translation_polish.md)）。新确认的人名/专名随时补进根目录 `glossary.json` 一份正本即可。

**大模型亲自下场翻 / 定点精修的最顺手做法（跳过小模型拐棍）**：
- **不用走纯文本占位管线**：剥标签、`{{Pn}}`/`[n]` 占位、超简提示词是给 1.8B 小模型防标签幻觉的拐棍。大模型直接读带 `{tag}`、`[变量]` 的原文翻译并原样保留标签与插值即可（`apply` 回填前仍会做标签/插值校验兜底）。
- **只写极简 JSON 回填**：每条只给 `file`（相对 `game/tl/<lang>`）、`orig`（原文，跟 `#` 注释或 `old` 一字不差）、`trans`（译文文本，不用自带外层英文引号），不需要手算 `line`/`type`/`char`：
  `[{"file": "chapters/ch1.rpy", "orig": "Hello [name!t]", "trans": "你好 [name!t]"}]`
  不给 `line` 时脚本按 `orig` 在该文件唯一匹配定位；若同一原文有多处会拒写并列出候选行号（给那几条补 `"line"` 即注释/`old` 行号再跑）。覆盖已有旧译加 `--overwrite`（不加默认只写空译文），写入前可先加 `--dry-run` 预览。
- **三检一条命令**：回填完跑 `tcheck`，不用分三次敲、也不会因传错项目根/TL 目录报错（三种路径都收）：

  ```bash
  python scripts/translate/autotranslate.py apply "<项目根或tl目录>" --input fixes.json --overwrite
  python scripts/renpy-tools-cli.py tcheck "<项目根或tl目录>" -l schinese
  ```

  `tcheck` 一次跑完 `tlcheck` + `integrity` + `termlock`（项目无 `glossary.json`/术语锁时 `termlock` 自动跳过），汇总退出码 `0` = 全过、`1` = 有未过项、`2` = 路径参数错误。

### 3.2 提示词以目的语言流畅为第一目标

- **`autotranslate.py` 超简提示词（定稿于 `plain_text.py`）**：只讲三件事——贴合语境自然地道、一行对一行不加序号解释、原文已有的花括号标签与 `{{P1}}` 变量占位照抄不增改。
  - **不举具体标签例子**（不在提示词写 `{i}`/`{color=...}`/`{s}` 示例）：实测 1.8B 模型会被示例带毒，给原文没颜色标签的句子自己加 `{color=red}`，或合并相邻划线标签。
  - **语用语境交给三样东西**：①提示词里的「贴合语境、自然地道」；②连续场景批内上下文；③批内命中的 `glossary.json` 专名提示（人名值写 `"保留原文"` 时提示「保留原文不译，原样写 X」，人名不进表则被意译是普通名词）。
- **AI 直接翻 / 审校**：角色定位「本地化译者，用目标语言母语者的话重写原意」，结构保护 `{tag}` / `[插值]` / `%%` / 转义，只输出译文。
- **语用对等先于语义对等**：先保住话在做什么（请求/反讽/安抚/调情），暗示、双关、刻意模糊留给读者推，不替作者解释、不把反问改陈述；双关优先等效重造，其次同场景补偿。判据见 [translation_polish.md](translation_polish.md) 的「判据与术语」与「高频盲区速查」节。

### 3.3 基本规则

- **只填空位**：只翻 `""` 空译文，已有译文跳过（除非用户要求审查）；`old` 行与 `# character "原文"` 注释不手改。
- 原文以 `# ... "原文"` 注释为准；禁直译禁生硬机翻腔，含义相同且更自然即可。
- 目标语言优先按用户指定，其次看路径 `game/tl/<lang>/` 或块头 `translate <lang> ...`。

### 3.4 彩蛋与非自然语言（硬保留，2026-12-09 加）

判定轴是「**读不懂会不会断剧情**」，不是「是不是外语」：

| 类型 | 处理 | 理由 |
|---|---|---|
| hex / base64 / URL / 路径 / UUID / 校验串 | **逐字复制**，零注释 | 玩家拿去解码或程序读键值，译了直接错/失效 |
| 需要玩家自己解码的谜题彩蛋 | 原文照留，正文**零提示**（连括注都不加） | 括注＝剧透；解法记 `.cache/` 笔记，不进游戏文本 |
| 纯氛围（咒语、铭文、装饰性拉丁文） | 原文照留，不括注 | 陌生感本身就是效果 |
| 承载剧情信息的引文（读不懂断剧情） | 译成中文进正文，原文只在**首次**出现处括注一次 | 可读性优先 |

三条硬约束：
1. **禁通用「原文（译文）」**：全角括号一句多 8–12 em，选项按钮/history/手机端最先溢出，还毁对白节奏。
2. **转义**：保留串里的 `[` `{` `%` 在 `.rpy` 文本中要写成 `[[`、`{{`、`%%`（否则抛 `String ends with an open format operation` 或吞字符，如 `0x7B`）。
3. **等宽字形**：中文替换字体常缺等宽拉丁字形，hex/base64 要对齐就给该行单独挂 `{font=...}` mono 字体，不为此换全局字体。

质检口径（判据唯一出处 `scripts/shared/allowlist.py::is_hard_preserve`）：
- **自动豁免**：整行是 hex/base64/URL/路径/UUID → `tlcheck` 未翻译通道免检并回显行数。夹了汉字或英文单词的行不豁免。
- **人工豁免**：整句刻意保留（拉丁引文等）→ 把**整句**登进 `.cache/glossary_allowlist.txt`（一行一条；词级条目放过不了整句）。
- **审计**：`tlcheck --no-hard-preserve` 关掉两类豁免全按未翻译报。
- **一致性**：同一彩蛋多次出现逐字一致（进术语表备注或白名单）。

## 4. 审查循环（Review & Polish）

- 新翻完成后先做机器一致性扫描（`termlock`、`duplicate`、`tlcheck`），再按需走 `polish --mode review` 对照原文审稿；系统性误译形态可补进 `glossary.json` 或风格卡 `.cache/style.md`，走定向批修，不整篇反复重润。汇报时给成功/警告/跳过条数与典型改前改后例句。
- **格式问题不靠模型自评**：`autotranslate.py translate` 对译文做纯规则校验（标签/变量守恒、配对嵌套），不合格落 `status=warn` 且默认不写回 `.rpy`，不做 issues 反馈重译（小模型会复述提示污染译文）。warn 用 `--retry warn` 重翻，或人工确认后 `apply --include-warnings` 写回（`\"` 引号转义变成中文弯引号“...”不算丢失，不报 warn）。
  - **`autotranslate.py` 纯文本管线速查**：模型只输出一句一行的纯译文。`{...}` 标签原样发给模型；`[...]` 变量、`\n` 与 `\"` 转义由脚本换 `{{Pn}}` 保护并容错还原（兼容 `{P1}`/`[P1]`/`[1]` 变体、自动剔除模型凭空多吐的 `{{Pn}}`/`[Pn]`）。标签数量校验豁免斜体 `{i}` 与停顿 `{w}/{nw}/{p}/{clear}` 的增减（`integrity`/`tlcheck` 同口径），但标签闭合嵌套结构、`{s}` 删除线、粗体 `{b}` 等其余标签与 `[变量]` 仍严格守恒；原文自带的假名昵称不会被 `tlcheck` 误报为假名残片。行数不齐自动二分拆小批重试，断网不二分。请求默认带 `reasoning_effort="none"` 关思考（不识别该参数的服务端自动去掉重试，故本地思考模型通常无需手动改配置）。`-g glossary.json` 不预替换原文，只在本批原文命中时把译名对照附在 system 末尾。本地 OpenAI 兼容端点（LM Studio，纯标准库 `urllib`）直接跑：
    `python scripts/translate/autotranslate.py translate "<tl_dir>" --api-url http://127.0.0.1:1234/v1/chat/completions --model <模型> -g glossary.json --workers 4`
    只补空译文不加额外参数；**重翻已填满的旧译文加 `--retranslate`，随后 `apply --overwrite` 写回（自动 `.bak`，可先 `--dry-run`）**。重跑缓存统一 `--retry {failed,warn,all}`。外部 AI/脚本产出的译文 JSON（每条只需 `file`/`orig`/`trans`）用 `apply --input <json> --overwrite` 回填，三检用 `renpy-tools-cli.py tcheck <项目或tl目录>` 一次跑完。产出按需润色。
- 用户要求系统润色 → [translation_polish.md](translation_polish.md)。

## 5. 版本预判（解包 / 开工前）

- 先看 `game/script_version.txt` 得构建引擎版本（如 `8.3.7`）；低于 7.5 中文兼容性差需先评估。
- lint/重编译 SDK 版本应 **≥ `script_version.txt`**；旧 7.x 发行版别用 8.x API 或单靠 8.0 lint（会漏 7.x 崩溃，用自带解释器 lint，见 [renpy_gotchas.md](renpy_gotchas.md)）。
- 改完译文进游戏不生效 → 先清翻译缓存（删 `game/tl/` 下 `.rpyc` 与 `game/cache`，见 [renpy_gotchas.md](renpy_gotchas.md) 翻译缓存条；删前确认 `.rpy` 完好且有备份）。

## 5b. 收尾红线：脚本全绿 ≠ 玩家看到的都是中文

`untranslated` 只扫 tl 目录内部空译/`new==old`，`auto` 只交叉核对已捕获字符串——**源脚本根本没有 tl 文件时两者都看不见**。收尾必跑：

```powershell
python scripts/renpy-tools-cli.py tlcoverage <项目> -l schinese
```

按 tl 镜像约定（`game/foo/bar.rpy` → `game/tl/<lang>/foo/bar_translated.rpy`）求差集。缺口用游戏自带引擎（或同版本 SDK）生成缺失骨架再补翻。

> **骨架生成必须用目标游戏自带引擎或同版本 SDK**：翻译 ID 摘要算法随版本变（8.5→8.6 会让 voice-only 块变孤儿，见 [translation_troubleshooting.md](translation_troubleshooting.md) §2.5）。

即便覆盖补满，骨架仍天然漏三类（任何覆盖检查都看不见）：运行时构造文本（`init python` 的 `Text()`、字符串拼接）、骨架生成后改动的源文本、`gui.rpy` 变量/style 里部分烤死字符串。

### 5b.1 三层各管一段（回答"到底翻完没"的唯一口径）

| 层 | 例子 | 谁管 | 单看它会漏什么 |
|---|---|---|---|
| 剧情 say / menu | `e "Hello"`、menu 选项 | `untranslated`（tl 内部）、`tlcoverage`（文件有无） | screen 硬编码、Python 数据 |
| screen 硬编码 | `text "Day [totaldays]"` | `missing`（缺 `_()` 检测，含 notify/input） | init python 字典 |
| Python 数据长文 | `bio_data = {...}` 说明长句 | `missing` 的「init python 数据长文」小节（只报不判） | 需看渲染处确认是否玩家可见 |

判「翻完」的顺序：
1. `tlcoverage`：看没有 tl 文件的源脚本——注意输出已分「可译文本」与「仅素材引用」，`imagebutton idle "x.png"`、`add "bg_room"` 命中**不是缺口**。
2. `untranslated`：看 tl 内空译与 `new==old`（人名/日期/密文故意保留的逐条判，不盲改）。
3. `missing`：抓 screen 里缺 `_()` 的硬编码（如 `Day [totaldays]` HUD）和 `notify`/`input` 漏翻。
4. `missing` 的「init python 数据长文」：查图鉴/角色资料字典里的长句。
5. `centered` 过场独白属 say 系会进 tl，抽查几条确认即可。
6. 图片烤字只能进游戏目验，**默认只记录不替换**（授权门见 [image_text_translation.md](image_text_translation.md)）。
7. 只有 rpa/rpyc 的项目结合 §2.7 `strings.rpy` 收集情况判断（没收集到 ≠ 没文本）。
8. **自定义子系统单独点名**（手机消息/电脑/社交动态/成就/图鉴数据表）：它们常绕过 `tl` 骨架。先查文本是否作为字面量传给可命名的函数（如 `new_message("...")`），再区分「每次重建列表」还是「`.append()` 写入持久历史」两种形态；若渲染前做大写化，字典查找需归一化。思路来源 `for-the-plot`（MIT）`references/custom-subsystems.md`。

**给 screen 补 `_()` 的坑**：`text _("...")` 只保字面量 key；含插值的串（`"Day [totaldays]"`）补 `_()` 后还要**有对应 `strings` 条目**，否则 key 原样显示。`init python` 里写 `_()` 在语言设定**之前**求值等于没翻，必须在渲染处（screen 表达式）套 `_()`。

最终交付判据 = 检查退出码 0 + 进游戏抽查主菜单/设置/存读档 + 上面步骤过完。

**交付时如实告知的存档边界**：真实存档目录以运行时 `renpy.config.savedir` 为准（`game/saves` 常是打包附带的未用存档）；读档后，**存档里存下来的 `store` 变量与回退日志中的旧文本仍显示原文**，只有新渲染的对白走新译文；若汉化过程中改过 label 名或变量名，旧存档可能失效，尽量避免并提前提醒用户。若交付采用独立 `game/<lang>_patch/` 目录（见 [replace_text_hook.md](replace_text_hook.md) §6），说明删除该目录即可还原。

## 6. 图片 / 视频 / 字体的语言级资源覆盖

按原相对路径同名放进 `tl/<lang>/` 下，切到该语言时引擎优先加载，原文件零改动：

```
game/tl/schinese/images/ui/title.png      # 覆盖 game/images/ui/title.png
game/tl/schinese/videos/op.webm           # 覆盖视频（须 webm/VP9，否则可能静默不播）
game/tl/schinese/fonts/MiSans-Regular.ttf
```

- **图片烤字**：**默认不做**，用户明确要求时先按 [image_text_translation.md](image_text_translation.md) 授权门只读盘点并拿同意；处理后导同名 png 放 `tl/<lang>/images/`，不改原图。
- **合成字体**（保原风格）：把中文字形按同码点合并进原英文字体，原名放 `tl/<lang>/fonts/`；常规注入直接用 `fonts` 子命令（`scripts/setup/add_fonts.py`），不必合成。
- 语言按钮/默认语言：`langbtn`、`lang` 子命令（`fix_lang_button.py` / `switch_default_language.py`），顺序见 SKILL.md 与 [translation_troubleshooting.md](translation_troubleshooting.md)。

### 6b. screen / label 整段替换（按语言换定义）

```renpy
translate schinese screen preferences():
    # 整屏重写；没重写的部分沿用原定义

translate schinese label chapter1:
    # 整段剧情重写

translate None screen main_menu():
    # None = 所有语言生效（适合加语言按钮），写前确认没别的语言块改同一屏
```

- 适合界面重排版、加语言菜单、整段台词重写。
- 坑：替换的是**定义**，已进入的 label 切语言后不会自动切版；`translate None` 盖住所有语言分支。
- 只改文案别用这层：改 `tl/<lang>/*.rpy` 串才能被 `tlcheck` 等工具统计。

## 7. 查缺补漏兜底：`config.replace_text`

官方机制收不进来的顽固文本（动态拼接、第三方 screen 硬编码），oldnew 和额外提取都失败后的**最后手段**：

```rpy
init python:
    def _rep(s):
        s = s.replace("Long fragment with context", "长串优先替换")
        s = s.replace("Short", "短串最后")
        return s
    config.replace_text = _rep
```

- 纯文本替换不解析 `{}`/`[]`；多条规则**长的放前面**（短串先吃掉长串子串）。
- 兜底顺序：oldnew strings（`translate <lang> strings:`）→ 额外提取 → `config.replace_text`；**无源码/长期维护**还可优先考虑官方 `config.say_menu_text_filter` 整句字典 + 独立 `game/<lang>_patch/` 目录（见 [replace_text_hook.md](replace_text_hook.md) §6）。
- 第三方发行版用本钩子做机翻（无 `tl/`、载荷伪装音频）的识别与拆引流**保留钩子**见 [replace_text_hook.md](replace_text_hook.md)。

## 8. 目标语言不是中文时（i18n 速查）

链路按语言码 `game/tl/<码>` 工作，中文只是默认参数：

- `autotranslate.py translate <tl目录> --target-language japanese`（或环境变量 `RENPY_TRANSLATE_TARGET_LANGUAGE`；源语言 `--source-language`），语言展示名映射在 `scripts/shared/lang_names.py`。
- 检查器 `-l` 传目标语言码；术语表脚本对任意语言对可用。
- 拉丁/西里尔一般无需换字体；RTL（阿拉伯/希伯来语）Ren'Py 原生支持不完善，不向用户承诺。
- 中文专用的语域/口语化判据非中文目标别硬套；非中文目标做润色或审稿时给 `polish` 传 `--lang <语言码或语言名>`，让 prompt 写明对应目标语。

### 8b 长度与膨胀（非中文目标才需要算）

英→中通常短 20–30% 不做膨胀预算；英→德/法/俄（+15–30%）才需按**渲染宽度**预算（宽/全角 1.0 em、拉丁 0.5 em，用 `unicodedata.east_asian_width`，含 `[...]` 插值不估）：

- 短按钮/选项/标题（源文 ≤12 字符）：≤1.15×；HUD 数值标签 ≤1.10×
- 普通 UI `strings` 常量：≤1.30×；对白段落可到 1.5×（自动换行，风险是行数撑高框而非右截断）

`tlcheck` 不做膨胀预算；现象与修复见 [translation_troubleshooting.md](translation_troubleshooting.md) §4.4。
