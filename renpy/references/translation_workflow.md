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
7. **无源码（只有 rpa/rpyc）**：优先 strings 收集法（`RENPY_UPDATE_STRINGS=1` 走遍分支收 `strings.rpy`）+ 收不到的用 `config.replace_text` 兜底；非必要不解包反编译。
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

上下文压缩、中断或换人接手后，最容易犯的错是**从头重跑已完成的活**。进度落 `<项目根>/.cache/translate_state.json`（润色用 `polish_state.json`、创作用 `creation_state.json`，语义一致），字段：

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

**读写走 CLI，别手改 JSON**：`state show|init|advance|decide|check <项目> [--flow translate|polish|creation] [--json]`（CLI 已做原子写 + `.bak`、`done` 幂等去重、`check` 查缺字段/空 `next`）。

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

## 0.5 用户沟通契约（开工前的分工，唯一出处见 polish §用户沟通契约）

面向非技术用户：**用户是决策者，执行者不替用户拍板**。开工前报量级/代价/档位让用户选；风格定调给例句挑；汇报说「改了什么」配对照例句，不堆术语；异常讲「几条没改、为什么、什么影响」。五触点全文见 [translation_polish.md](translation_polish.md) 的「用户沟通契约」节。

## 1. 文件校验（必做）

- 合法翻译文件须包含 `translate` 块（`translate schinese ...:` 或 `translate schinese strings:`）。
- 只有 label/say 没有 translate 块 → 不是翻译文件，跳过并明确提示格式不符。

## 2. 术语表机制（`翻译结果.md`）

翻译前检查项目根是否有 `翻译结果.md`，存在则读取构建术语表，翻译中持续追加且不重复收录。五章：专有名词（主要读这章）、文化梗与背景、不确定内容、意译与润色、审查修正。

> - **机器可读术语表**：跑 `python scripts/names/make_glossary.py <项目> --lang schinese` 出草稿（Character 人名 + strings 配对 + 碰撞报告），再按 §2.5 定稿。草稿/证据/中间产物统一写项目根 `.cache/`。
> - **默认交付物例外**：AiNiee 三栏 xlsx（表头 `原文|译文|备注`，第 1 列非空即收）默认落**游戏根目录** `术语表.xlsx`。备注只写极简消歧/身份提示，**不写备选译法**，无则留空。
> - **边界**：术语表只管专名；逐批语用拍板（称谓、风格、误译模式）记 `.cache/polish/glossary.md`（机制见 [translation_polish.md](translation_polish.md) §17），避免上下文压缩后反复重修。

## 2.5 术语表精读（脚本取证 → AI 判资格）

`make_glossary.py` 只做确定性取证；**术语资格与消歧由 AI 读原文判定**。

1. **读证据文件**：读 `.cache/glossary_draft_<项目名>.json.evidence.jsonl`（含 count/collisions/where），逐条判 `kind=term` 候选。**所有跨会话要复用的中间产物（批次 JSON、账本、略读笔记）必须落 `<项目根>/.cache/`**——系统临时目录会被清空，账本一丢就得重干；只有当次读完即弃的采样才进临时目录。优先复用 `scripts/` 现成脚本或单行命令，不为小事新造脚本。
2. **分批略读原文**：~200 行/批、跨不连续区域采样，像读小说一样读：
   - **资格判据**：**只收专有名词 + 特指称谓**（人名/别名/称号/组织/作品特有概念/作品标题/指代唯一对象的称谓如 `Mr. Hirai`、`Suzu's Mama`）。**地名、系统词（好感度/属性/任务）、引擎 UI 词、普通职业、泛指称谓（Nurse/Maid/Cashier/Everyone）、描述性表达一律不收**。频率只是证据不是资格，低频但指代唯一概念的照收。
   - **Character 提取不豁免**：`Bartender`、`Waiter`、`A Student`、`Crowd` 这类即便进了草稿也必须在定稿剔除。
   - **旧词新用必抓**：普通词在本作中专指概念（如「星核」式叫法），通用模型必翻错，发现即收。
   - **复核张冠李戴**：对照 Character 定义与译文，抓 `Saki→"Sunday"` 式错位。
3. **定稿前征求用户意见（必做，不得静默定稿）**：读到能概括剧情时停下，给用户一句话简介「此游戏讲……」，再问三选一：
   - **译名单独选择**：列候选（原文 + 次数 + 建议译名）给用户定夺，只收用户点头的条目。
   - **不翻译**：专名保留原文，不产出或留空 `glossary.json`，直接进正文。
   - **AI 自行选择**：按上述判据定稿，继续第 4–6 步。
   - 用户回答前不产出正式 `glossary.json`，也不开始大规模正文翻译。
3b. **汉化粒度必须单独问**：术语表只解决「译成什么」，粒度决定「要不要译」，不问会一半英文一半中文。四类各给默认建议让用户确认：
   - **人名**（全名/姓/昵称）→ 默认**保留原文**（`Kitsune`、`Yejin Park`）。
   - **组织/帮派/阵营**（`Cerberus`）→ 默认**汉化**（刻耳柏洛斯）。
   - **作品特有概念**（超能力者自称 `Bright`、专有道具体系词）→ 默认**汉化**（玩家理解设定的钥匙）。
   - **现实品牌**：药名/商品名默认汉化（`Benadryl`→苯海拉明）；娱乐 IP 与文化梗**面向普通玩家大概率认识才保留原文**，否则音译（`Walter White`→沃尔特·怀特）或意译进梗本体。个别怕断梗的梗只在**首次出现处括注一次**极简出处，不逐句重复。
   - 粒度定稿写 `<项目>/.cache/term_lock.json`（`translate` 原词→译名、`keep` 原名→禁用的中文译法），每次全量/收尾跑 `termlock`（抓漏翻英文、人名误译中文、正文与 UI 不一致三类）。**改译名整批改**：dialogue 与 `translate <lang> strings:` 的 `new` 行一起换。
4. **`info` 极简**：一句话只写身份/关系与必要消歧（`Parker（与 Park 消歧）`）；有碰撞写清何时用本条。无必要信息留空，不写「角色名」式凑数描述，**不写备选译法**。
5. **`src`** 取最短自然稳定边界；仅大小写有真实碰撞才标 `case_sensitive`。
6. **定稿合并**：`glossary.json`（扁平 `{src: dst}` 喂脚本统一）+ `glossary_full.jsonl`（`{src, dst, info, case_sensitive}` 供提示词注入），再跑 `python scripts/names/make_glossary.py <项目> --finalize glossary_full.jsonl` 出完整版 xlsx（`--xlsx PATH` 可改路径）。

## 2.6 中文变体（同一个人前后译名不一致）

`unify_name_translations.py` 常规步骤只认「漏翻英文」和「标准译名」，「露西→鲁茜」式**中文↔中文分歧**会沉在未识别里。用专门两步：

| 步 | 谁做 | 动作 |
|----|------|------|
| `--step zh-discover` | 脚本 | 扫非标准译名且无英文原名的行，按「长度 ±1 且首末字对齐」聚合候选，产出 `.cache/name_zh_variants.json` 与裁决提示词 `name_zh_variants_prompt.md` |
| 裁决 | AI | 判是否同一人、保留哪个写法；补充写法写 `suggestions`，**必须逐字照抄证据行里出现过的片段** |
| `--step zh-apply` | 脚本 | 核对证据真实性，产出 `.cache/name_zh_variants_apply.json` |

- **预过滤**：`scripts/shared/generic_terms.py` 把泛称（Everyone/Girl A）与常用词碎片（个人/所以/你妈）分桶，不送审但留在 JSON；词表误伤直接改这个文件。
- **零重叠变体**（露西↔完全不同的零重合写法）：脚本捞不到，靠 AI 在裁决 `suggestions` 中补出证据行里真实存在的写法。
- **默认人工确认**：裁决标 `"confirmed": true` 才落盘（`--auto --min-confidence 0.9` 才自动放行）。
- **落盘走统一 apply**：`python scripts/translate/autotranslate.py apply <tl_dir> --input .cache/name_zh_variants_apply.json --overwrite`（锚点三重匹配 + 原子写 + `.bak`；回滚用该备份，`unify --rollback` 只管它自己 Step 3 的备份，别混用）。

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

摸底后一口气确认，**翻译方式三选一，默认推荐 ①**：

| 路线 | 适用 | 现实约束（如实告知用户） |
|------|------|------|
| **① AI 直接翻（推荐）** | 默认；小中体量、边翻边修 | 意译原则/术语表/审查循环全套生效；大体量多轮分批 |
| **② 机翻 API** | 零预算先占位 | skill 无内置机翻脚本，免费无 key 接口不稳；直译腔重、标签保护差，产出必过 `tlcheck` + 润色兜底 |
| **③ 自有 API key** | 数万行级、指定模型 | key 只进 LinguaGacha 配置或环境变量，不让用户发会话里；未装 LinguaGacha 给下载选项，不静默装/跳 |

同轮确认目标语言（默认按路径推断）与范围（全量重翻 / 只补空缺）。用户只给零散几句直接翻，不走门。开工后用户可随时改方式。

**风格卡（5 条一次问清，落 `<项目根>/.cache/style.md`，每批提示词注入）**：规则不塞术语表；由 `scripts/polish/plan_batches.py` 注入（`--style` 显式指定，或自动向上探测 `<项目根>/.cache/style.md`，命中即整段写进 prompt 压过默认语域判断）。

1. 称谓与敬语：你/您、直呼名字或加称呼、上下级亲疏变化。
2. 脏话与粗俗：等强度替换 / 弱化 / 保留原文。
3. 语体：对白口语化程度、旁白书面度、语气词与停顿去留。
4. 成语/俗语/网络语：可用范围；宁平实还是俏皮；双关允许重造还是保守直译。
5. 数字与格式：阿拉伯/汉字数字、日期货币写法（排版见 [typography.md](typography.md)）。

用户无意见按默认（对白口语、旁白中性、脏话等强度、数字随原文），记入账本 `decisions`。**「对白口语」≠ 全员拉平**：教授/贵族/古人、书信与系统文案照旧书面（判据见 [translation_polish.md](translation_polish.md) §13.3）。

### 3.1 批次切分（AI / API 翻译通用）

- **每批约 1024 token（按原文计）**，按块/条目切；**边界永远落在完整条目上，绝不截半句**（宁可本批不满，长句整条挪下批）。
- 相邻批重叠 2–3 行原文衔接人称与语气；每批随附命中术语表，新术语回写 `翻译结果.md`（新词新用不凭空造名）。
- **上下文包**（每批载荷带四样）：① 同 scene 聚合（`translate schinese <label>_<hash>` 的 label 前缀即场景名，别按条数硬切）；② 在场说话人与听者（听者在前后行看）；③ 一句话场景摘要 + 情感基调；④ 命中术语条目。省的是代词指代/双关/敬语翻车后的大返工。

### 3.2 提示词以目的语言流畅为第一目标

- 角色定位：「你是目标语言的母语本地化译者，用自然的目标语言表达重写原意，不是逐词对应」，流畅优先于字面还原。
- 用正面指令（短句化、贴合角色语气、服从目标语言语法）替代空泛负面禁令。
- 结构保护：`{tag}` / `[插值]` / `%%` / 转义逐字保留；只输出译文，不带解释、不改行号与文件结构。
- **语用对等先于语义对等**：先保住话在做什么（请求/反讽/安抚/调情），暗示、双关、刻意模糊留给读者推，不替作者解释、不把反问改陈述；双关优先等效重造，其次同场景补偿。判据唯一出处见 [translation_polish.md](translation_polish.md) 第 12 节。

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
- **自动豁免**：整行是 hex/base64/URL/路径/UUID → `tlcheck` 未翻译通道免检并回显行数，`screen_quality` 也不报外文残留。夹了汉字或英文单词的行不豁免。
- **人工豁免**：整句刻意保留（拉丁引文等）→ 把**整句**登进 `.cache/glossary_allowlist.txt`（一行一条；词级条目放过不了整句）。
- **审计**：`tlcheck --no-hard-preserve` 关掉两类豁免全按未翻译报。
- **一致性**：同一彩蛋多次出现逐字一致（进术语表备注或白名单）。

## 4. 审查循环（Review & Polish）

- 新翻完成后对全部已翻译内容（含旧译文）做第二轮扫描：生硬直译、语法、角色语气；发现问题直接修并记 `翻译结果.md`「审查修正」。输出总结：成功文件数、修正条目数、跳过文件数。
- **格式问题优先交管线自修**：`autotranslate.py translate` 校验失败会把具体 `issues` 反馈模型重译（`--verify-retries N`，默认 1，`0` 关闭）；仍不合格落 `status=warn` 且默认不回填。残下 warn 才人工处理（`--include-warnings` 放行或改缓存），别让模型盲猜错因。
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
| screen 硬编码 | `text "Day [totaldays]"` | `ui`（缺 `_()` 检测）、`func`（notify/input） | init python 字典 |
| Python 数据长文 | `bio_data = {...}` 说明长句 | `ui` 的「init python 数据长文」小节（只报不判） | 需看渲染处确认是否玩家可见 |

判「翻完」的顺序：
1. `tlcoverage`：看没有 tl 文件的源脚本——注意输出已分「可译文本」与「仅素材引用」，`imagebutton idle "x.png"`、`add "bg_room"` 命中**不是缺口**。
2. `untranslated`：看 tl 内空译与 `new==old`（人名/日期/密文故意保留的逐条判，不盲改）。
3. `ui` + `func`：抓 screen 里缺 `_()` 的硬编码（如 `Day [totaldays]` HUD）和 `notify`/`input` 漏翻。
4. `ui` 的「init python 数据长文」：查图鉴/角色资料字典里的长句。
5. `centered` 过场独白属 say 系会进 tl，抽查几条确认即可。
6. 图片烤字只能进游戏目验，**默认只记录不替换**（授权门见 [image_text_translation.md](image_text_translation.md)）。
7. 只有 rpa/rpyc 的项目结合 §2.7 `strings.rpy` 收集情况判断（没收集到 ≠ 没文本）。

**给 screen 补 `_()` 的坑**：`text _("...")` 只保字面量 key；含插值的串（`"Day [totaldays]"`）补 `_()` 后还要**有对应 `strings` 条目**，否则 key 原样显示。`init python` 里写 `_()` 在语言设定**之前**求值等于没翻，必须在渲染处（screen 表达式）套 `_()`。

最终交付判据 = 检查退出码 0 + 进游戏抽查主菜单/设置/存读档 + 上面步骤过完。

## 6. 图片 / 视频 / 字体的语言级资源覆盖

按原相对路径同名放进 `tl/<lang>/` 下，切到该语言时引擎优先加载，原文件零改动：

```
game/tl/schinese/images/ui/title.png      # 覆盖 game/images/ui/title.png
game/tl/schinese/videos/op.webm           # 覆盖视频（须 webm/VP9，否则可能静默不播）
game/tl/schinese/fonts/MiSans-Regular.ttf
```

- **图片烤字**：**默认不做**，用户明确要求时先按 [image_text_translation.md](image_text_translation.md) 授权门只读盘点并拿同意；处理后导同名 png 放 `tl/<lang>/images/`，不改原图。
- **合成字体**（保原风格）：把中文字形按同码点合并进原英文字体，原名放 `tl/<lang>/fonts/`；常规注入直接用 `fonts` 子命令（`scripts/setup/setup_fonts.py`），不必合成。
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
- 兜底顺序：oldnew strings（`translate <lang> strings:`）→ 额外提取 → `config.replace_text`。
- 第三方发行版用本钩子做机翻（无 `tl/`、载荷伪装音频）的识别与拆引流**保留钩子**见 [replace_text_hook.md](replace_text_hook.md)。

## 8. 目标语言不是中文时（i18n 速查）

链路按语言码 `game/tl/<码>` 工作，中文只是默认参数：

- `autotranslate.py translate <tl目录> --target-language japanese`（或环境变量 `RENPY_TRANSLATE_TARGET_LANGUAGE`；源语言 `--source-language`），语言展示名映射在 `scripts/shared/lang_names.py`。
- 检查器 `-l` 传目标语言码；术语表脚本对任意语言对可用。
- 拉丁/西里尔一般无需换字体；RTL（阿拉伯/希伯来语）Ren'Py 原生支持不完善，不向用户承诺。
- `polish/` 的可疑行规则是**中文译文专用启发式**，非中文目标跳过中文规则筛行，别硬套。

### 8b 长度与膨胀（非中文目标才需要算）

英→中通常短 20–30% 不做膨胀预算；英→德/法/俄（+15–30%）才需按**渲染宽度**预算（宽/全角 1.0 em、拉丁 0.5 em，用 `unicodedata.east_asian_width`，含 `[...]` 插值不估）：

- 短按钮/选项/标题（源文 ≤12 字符）：≤1.15×；HUD 数值标签 ≤1.10×
- 普通 UI `strings` 常量：≤1.30×；对白段落可到 1.5×（自动换行，风险是行数撑高框而非右截断）

`tlcheck` 不做膨胀预算；现象与修复见 [translation_troubleshooting.md](translation_troubleshooting.md) §4.4。
