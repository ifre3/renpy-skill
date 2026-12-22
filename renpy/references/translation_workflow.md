# Ren'Py 翻译脚本工作流（汉化）

> 来源：SDK\skills\renpy-translate（已并入本 skill）。用于翻译 `game/tl/<lang>/` 下的翻译脚本 .rpy，保持术语一致 + 地道表达 + 全量审查。

> **环节 → 章节反查**（本文件按流程编号，只读你现在那一步，别通读）：

| 你正在做的环节 | 读哪一节 |
|---|---|
| 跨会话续跑 / 中断后接手 | §0 长流程状态账本 |
| 开工前跟用户确认分工 | §0.5 用户沟通契约 |
| 校验文件 / 术语表机制 / 术语表精读 | §1、§2、§2.5 |
| 同一个人前后译名不一致 | §2.6 中文变体 |
| 只有 rpa/rpyc 没源码 | §2.7 strings 收集法 |
| 开工确认门 / 批次切分 / 提示词写法 | §3.0、§3.1、§3.2 |
| 写译文的基本规则 / 彩蛋硬保留 | §3.3、§3.4 |
| 翻完要审查润色 | §4 审查循环（细法见 translation_polish.md） |
| 解包/开工前判引擎版本 | §5 版本预判 |
| 脚本全绿但玩家看到的还是英文 | §5b 收尾红线、§5b.1 三层口径 |
| 图片/字体/视频的语言级资源、screen 整段替换 | §6、§6b |
| 没源码项目兑底 | §7 `config.replace_text` |
| 目标语言不是中文 | §8、§8b 长度与膨胀 |

## 0. 长流程状态账本（跨会话续跑契约，唯一出处）

汉化是跨会话/多天的长流程。上下文压缩、会话中断、换人接手后，模型最容易犯的错不是单批质量差，而是**从头重跑已完成的活**。约定：

**账本**：进度落 `<项目根>/.cache/translate_state.json`（润色用已脚本化的 `polish_state.json`，创作用 `creation_state.json`——语义一致，各流程自己落）。AI 维护，纯 JSON，字段：

```json
{
  "flow": "translate",
  "phase": "T2",
  "done": ["T0 摸底", "T1 术语表（AI 自行定稿）"],
  "next": "T2 第 7/22 批（.cache/batches/batch_007.md 起未翻）",
  "decisions": {"route": "① AI 直接翻", "scope": "全量", "glossary": "AI 自行定稿"},
  "updated": "2026-10-27"
}
```

**读写走 CLI，别手改 JSON**（2026-12-03）：`state show|init|advance|decide|check <项目> [--flow translate|polish|creation] [--json]`。原子写 + `.bak`，`done` 幂等去重（同批推进两次只留一条），`check` 点名缺字段/空 `next`。手写 JSON 的失效模式是漏去重和写坏丢进度，这两条 CLI 已经挡掉。

**命名阶段**（进度播报与账本 `phase` 都用这套编号）：

| 阶段 | 内容 | 出口判据 |
|------|------|----------|
| T0 | 摸底：版本（`script_version.txt`）/ 规模 / 语言 / 有无已有译文 | 开工确认门问完 |
| T1 | 术语表：`make_glossary.py` 取证 → AI 精读定稿（**定稿门**） | `glossary.json` 落盘 |
| T2 | 分批翻译：按 3.1 切批，逐批落盘 | 全部批次翻完 |
| T3 | 质检修复：`tlcheck` / `integrity` / `fmtlint` / `untranslated` | 退出码 0 |
| T4 | 润色（可选）：转 [translation_polish.md](translation_polish.md) | 终检 0 异常 |
| T5 | 收尾：`tlcoverage` + 固定路线目验（首小时/教程/设置/存读档/关窗）+ 修后回归 | 退出码 0 且路线全过 |

**decisions 落账本（半自动的关键）**：T0 开工确认门、T1 定稿门这类**必须问用户**的决策，用户答过一次就写进 `decisions`，后续会话读账本沿用，**不重问**，只在汇报里带一句「沿用上次决定：……」。「必须问」约束的是不静默替用户决定，不是每会话重问一遍。

**T5 验收路线（2026-11-28 收紧，对齐行业 LQA）**：每条语言跑同一条脚本路线——首小时剧情、教程与按键提示、设置（含语言切换）、存读档与删除确认、关闭游戏确认；相同路线才让语言之间可比（某语言报 6 处溢出、另一语言为 0，是文本属性，不是测试员差异）。高风险区必全覆盖（玩家绕不过、撤不回的：开场、教学、存档确认、错误提示、法务文字），后期彩蛋与收集品可抽样。改过哪一处就回归该场景 + 复跑 `tlcheck`，不要拿总退出码当结论。严重度与行业口径对齐（崩溃≈Critical、显示≈Major/Minor、术语≈语言类），映射表在 [tl_check.md](tl_check.md)。

**续跑仪式**（会话恢复时固定四步）：

1. `.cache/translate_state.json` 存在 → 先 `state show <项目>`（一行给 phase / done / next / decisions），向用户汇报后再动手
2. 零 token 复查现场与账本是否一致（`renpy-tools-cli.py all` 或对应检查器）；外部改动过文件时**以现场为准**并更新账本
3. 从 `next` 继续；`done` 里的活不重做
4. 每完成一个阶段/批次，**先落账本再继续**：`state advance <项目> --done "T2 第 7 批" --next "T2 第 8 批"`（账本随批次 JSON 一起放 `.cache/`，理由见 2.5 第 1 步）

账本不存在 = 新任务，走正常流程；不存在"先全项目重扫一遍再说"的续跑方式。

## 0.5 用户沟通契约（开工前的分工，唯一出处见 polish §用户沟通契约）

面向非技术用户：**用户是决策者，执行者不替用户拍板**。开工前报量级/代价/档位
让用户选；风格定调给例句让挑；汇报说"改了什么"配对照例句，不堆术语；异常
讲"几条没改、为什么、什么影响"。五触点全文见
[translation_polish.md](translation_polish.md) 的「用户沟通契约」节。

## 1. 文件校验（必做）

- 文件必须包含 `translate` 关键字（如 `translate schinese ...:` 或 `translate schinese strings:`）
- **不是翻译文件**（只有 label/say，无 translate 块）→ 跳过，并明确提示"文件格式不正确，已跳过"

## 2. 术语表机制（`翻译结果.md`）

翻译前先检查项目根目录是否存在 `翻译结果.md`，存在则读取构建术语表；翻译中持续追加，**不重复添加已有条目**。五章节：

| 章节 | 记录内容 |
|------|----------|
| 专有名词 | 人名/地名/特殊术语对照（读取时主要看这章，保证一致性） |
| 文化梗与背景 | 双关、梗、文化背景说明 |
| 不确定内容 | 拿不准的翻译，供人工复核 |
| 意译与润色 | 结构差异大的重大意译及理由 |
| 审查修正 | 修正前后对比 + 原因 |

> 机器可读的 `glossary.json`（供 `names/unify_name_translations.py` 与 `names/apply_glossary_body.py` 消费）不必手工从零写：先跑 `python scripts/names/make_glossary.py <项目> --lang schinese` 生成草稿（自动提取 Character 定义人名 + strings 块配对 + 碰撞/漂移报告），再按下节精读定稿。**草稿与证据默认写项目根 `.cache/` 目录，不散落项目根**（AI 自己的中间产物同此，判据见 2.5 第 1 步）。**默认交付物例外（用户约定）**：AiNiee 三栏 xlsx（`原文|译文|备注`）默认落**游戏根目录** `术语表.xlsx`——表头一行、跳过表头按列序读、第 1 列非空即收，可直接导入 AiNiee；备注极简仅翻译辅助（消歧/身份/简称提示），**不写备选译法**（模型约束只要唯一译文），无则留空。
>
> 术语表只管专名。逐批润色/通读中的**语用拍板项**（角色关系称谓、风格拍板、典型误译模式）记 `.cache/polish/glossary.md` 决策记忆文件，机制见 [translation_polish.md](translation_polish.md) §17——上下文压缩会丢对话里的裁决，不落文件就会反复重修同一类错误。

## 2.5 术语表精读（脚本取证 → AI 判资格）

`make_glossary.py` 只做确定性取证（Character 定义 / strings 配对 / 字面碰撞 / 出现次数）；**术语资格、info 描述、旧词新用识别由 AI 略读全文判定**——脚本不该也不能力化这一步。流程：

1. 读 `.cache/glossary_draft_<项目名>.json.evidence.jsonl`（全部候选含 count/collisions/where；脚本默认写项目根 `.cache/`，路径见运行输出），对 `kind=term` 的候选逐条判定。**你自己的中间产物也进 `<项目根>/.cache/`**——批次 JSON、状态账本、略读笔记这类跨会话/多天还要复用的必须落这里：系统临时目录会被清空，账本一丢就重复润色/重复处理。只有本次会话读完就扔的采样片段才进临时目录（`.cache/` 会随任务积累，交付前清一遍即可）。一次性辅助代码优先复用 scripts/ 现成脚本或单行命令，不为小事新造脚本。
2. 分批略读 tl 对白原文（~200 行/批、从多个不连续区域采样），像读轻小说一样读：
   - **资格判据**（学 LinguaGacha glossary/rule.md）：**只收专有名词 + 特指称谓**——人名/别名/称号/组织/作品特有概念/作品标题/指代唯一对象的称谓（`Suzu's Mama`、`Mr. Hirai` 这类）；**地名、系统词（好感度/属性/任务）、引擎 UI 词、普通职业、泛指称谓（Nurse、Maid、Cashier 这类）、描述性表达一律不收**，按语境翻即可。频率只是证据，不构成资格——低频但身份重要的照收。
   - **Character 提取的同判**：make_glossary 从 Character 定义直接进草稿的条目**不豁免**——职业/称谓/描述性标签（`Bartender`、`Waiter`、`Bird`、`A Student`、`Everyone`、`Ginger Cat`、`Crowd` 这类无专名价值的）即便进了草稿也必须在定稿时剔除，术语表只留专有词汇。
   - **旧词新用必抓**：普通词在这部作品里是专有概念（"星核"式）的，通用翻译模型必翻错，发现即收。这只有读了原文才看得出。
   - **复核人名译名**：Character 定义清单 vs 译文（`Saki→"Sunday"` 式张冠李戴只有读了才看得出）。
3. **定稿前征求用户意见（必做，不得静默定稿）**：AI 略读到能概括剧情时停下，先给用户一句话简介「此游戏讲……（简略）」，再问术语表怎么选，三选一：
   - **译名单独选择**：把候选清单列给用户（原文 + 出现次数 + AI 建议译名），由用户逐条或整表定夺；定稿只收用户点头的条目
   - **不翻译**：专有名词保留原文，跳过术语表收录与后续统一（`glossary.json` 不产出或为空，直接进正文翻译）
   - **AI 自行选择**：按下方资格判据由 AI 定稿（继续 4–6 步）
   - 用户回答前不要产出 `glossary.json`，也不要开始大规模正文翻译
3b. **汉化粒度必须单独问（2026-12-07 加，EarlierDark 踩过）**：术语表只解决「译成什么」，不解决「要不要译」。同一部作品常被人名保留、概念汉化的混合粒度，不问就必然一半英文一半中文。按四类各问一句，给默认建议：
   - **人名**（含角色全名、姓氏、昵称）→ 默认**保留原文**（`Kitsune`、`Autumn`、`Yejin Park`）
   - **组织 / 帮派 / 阵营**（`Cerberus`）→ 默认**汉化**（刻耳柏洛斯）
   - **作品特有概念**（超能力者自称 `Bright`、道具 `Chromark`）→ 默认**汉化**，因为它们是玩家理解设定的钥匙，留英文等于没翻
   - **现实品牌**（药名 `Benadryl`、频道 `Smosh`、平台 `itch.io`）→ **药名/商品名默认汉化**（苯海拉明）；娱乐 IP 与文化梗**易懂才保留**——门槛是面向普通玩家（而非仅懂原作的特定群体）大概率认识这个英文名，不认识就读不懂的，音译（`Walter White`→沃尔特·怀特）或意译进梗本体（"重温《绝命毒师》"）；个别确有必要保留又怕断梗的，可加极简备注——只在该梗**首次出现处括注一次**（出处一句），不逐句重复；逐案口径记术语表备注列或 decisions_pending
   粒度定稿后写 `<项目>/.cache/term_lock.json`（`translate` 原词→译名、`keep` 原名→禁止的中文译法），每次全量/收尾都跑 `termlock` 校验，它能同时抓「该翻的留英文」「人名被翻成中文」「正文改了 UI 字符串没改」三类。**改就整批改**：正文 dialogue 与 `translate <lang> strings:` 的 `new` 行必须一起换，出现 LEAK 的行数就是漏改数。
4. 收录条目 `info` **极简**：一句话，只写身份/关系 + 必要消歧（如 `A（lo 的姐姐）`、`Parker（与 Park 消歧）`）；不写行号、出现次数、定义文件等取证细节。有 `collisions` 的条目写清"何时用本条译名、其它用法怎么翻"。**没有必要信息的条目 `info` 留空**——不填"角色名""某词的翻译"这类凑数描述。**不写备选译法**（"亦可作X"）——术语表是喂翻译模型的约束（glossary injection / 一致性检查），只给唯一确定译文；备选写法只进人工审校笔记（如 `.cache/` 的略读笔记），不进术语表与 xlsx。
5. `src` 取最短自然稳定边界；仅当大小写存在真实碰撞才标 `case_sensitive`。
6. 定稿合并：确定条目进 `glossary.json`（扁平 `{src: dst}`，喂 unify 统一）；带 info 的完整版存 `glossary_full.jsonl`（`{src, dst, info, case_sensitive}`，AI 翻译/polish时作为提示词注入）。随后跑 `python scripts/names/make_glossary.py <项目> --finalize glossary_full.jsonl` 生成**完整版 xlsx**（备注列取 info，极简仅翻译辅助，无则留空；`--xlsx PATH` 可改输出路径）。

## 2.6 中文变体（同一个人前后译名不一致）

`unify_name_translations.py` 原 Step 2 的变体**只有两种来源**：译文含英文原名（漏翻）、译文含标准译名（ok）。其余一律记 `omitted`——所以「标准是露西，某几批译者写成鲁茜」这种**中文↔中文分歧**永远不会被当成变体上报，只会沉在"未识别"里等人自己翻。补的两步专治这一类：

| 步 | 谁做 | 动作 |
|----|------|------|
| `--step zh-discover`（4） | 脚本，确定性 | 扫 tl：既非标准译名、又无英文原名的行，按「长度 = 标准译名 ±1 且首字或末字对齐」取连续汉字片段当候选，聚合成组；产出 `.cache/name_zh_variants.json`（候选 + 次数 + 例句 + 未识别行）、`.cache/name_zh_variants_prompt.md`（裁决提示词，证据内联） |
| 裁决 | **AI** | 只判两件事：候选是否与标准译名指同一人、保留哪个写法。证据行里看出来的其它写法可写进 `suggestions`，**必须逐字照抄证据行里出现过的片段** |
| `--step zh-apply`（5） | 脚本，确定性 | 核对裁决（写法必须在证据行里真实出现、`adopt` 必须在组内认可写法中），产出 apply 批次 `.cache/name_zh_variants_apply.json` |

**候选预过滤（2026-11-23）**：字符滑窗分不清「Mami→真美」和「Mom→你妈」——后者这种跨词边界碎片在 LostInYou 实测里占了候选的大头（Everyone→个人×46、Girl→女朋、Both→两者…）。`shared/generic_terms.py` 用两张零依赖词表把它们归桶：英文泛称（Everyone/Both/Girl A/Teacher…）整组默认跳过（组里仍留 JSON），汉语常用词（个人/所以/两个/你妈…）与虚词收尾碎片（暴躁了/妈上）标 `bucket` 不送审；排序改为「首末双对齐优先」，真变体不被碎片压下去。实测 LostInYou：裁决提示词 40,602→13,446 字节（−67%），真变体（真美/佳乃/结衣/章鱼烧哥/嘉音）全部保留。词表误伤可直接在 `shared/generic_terms.py` 增删——脚本不猜语义，只做分桶。

约束与边界（如实告知用户）：

- **零字符重叠的写法脚本捞不到**（露西→鲁茜）：它不会进候选，只进"未识别"，由 AI 在裁决里 `suggest`，脚本再核对是否逐字可查。所以这一步是"脚本提议 + AI 裁决 + 脚本验收"，不是任何一方单独说了算。
- **默认要人工确认**：裁决项必须标 `"confirmed": true` 才落盘；`--auto --min-confidence 0.9` 才按置信度自动放行。错判会把别的角色台词改掉，所以默认不放行。
- **落盘不自己写文件**：`python translate/autotranslate.py apply <tl_dir> --input .cache/name_zh_variants_apply.json --overwrite`——复用它的锚点三重匹配（file/line/原文）、原子写与 `.bak`；回滚用 `.bak` 覆盖回原文件。`unify --rollback` 只作用于它自己的 Step 3 替换，两套备份不要混用。

## 2.7 无源码项目（只有 rpa / rpyc）：strings 收集法

发行版常常只剩 `game/*.rpa` 与 `.rpyc`，没有 `.rpy`——`translate` 命令生不出骨架，`tlcoverage` 也无从对照。官方给非授权汉化留的口子是**字符串翻译**：先让引擎把"实际显示过的文本"收集成模板，再逐条填译文。

```bash
# 1. 收集（Windows PowerShell：$env:RENPY_LANGUAGE="schinese"; $env:RENPY_UPDATE_STRINGS="1"）
RENPY_LANGUAGE=schinese RENPY_UPDATE_STRINGS=1 ./游戏可执行文件
# 2. 走遍全部分支（含菜单、设置、存档确认、结局）后退出
# 3. 得到 game/tl/schinese/strings.rpy（translate schinese strings: 模板，new 全空）
```

- 覆盖的是**经过翻译系统的串**：对白、菜单选项、`_()`/`__()` 包过的界面文本。没标记 `_()` 的 screen 字面量收不到，走 `config.replace_text`（§7）。
- **只收集到走过的分支**：多结局、隐藏线没玩到就没条目。覆盖率与"是否走遍"成正比，不能拿一次通关当全覆盖。
- 生成后它就是普通 tl 文件，按 §3/§4 翻译与审校，`tlcheck` 照常能查。
- 游戏没有语言切换入口时，加 `init python: config.language = "schinese"`（或 `setup_i18n` 生成按钮），否则译文不生效。
- 图片、视频、字体不在收集范围：按 §6 的 `tl/<lang>/` 同路径覆盖处理。

要**长期维护或双语切换**才值得解包反编译（[player_tools.md](player_tools.md)）：`rpatool` 解包 + `unrpyc` 还原 `.rpy`，回到正常 tl 流程；代价是作者更新后要重新对齐。一次性交付优先走上面的收集法，不动包体。

## 3. 翻译规则

### 3.0 开工确认门（项目级翻译必经，一次问清，不连环追问）

摸底（行数规模 / 语言 / 有无已有译文）后一口气确认，**翻译方式三选一，默认推荐 ①**：

| 路线 | 适用 | 现实约束（如实告知用户） |
|------|------|------|
| **① AI 直接翻（推荐）** | 默认路线；小中体量、需边翻边修 | 意译原则 / 术语表 / 审查循环全套生效；大体量多轮分批 |
| **② 机翻 API（Bing/百度等）** | 预算为零、只求先占位 | **skill 无内置机翻脚本**，AI 现场实现且免费无 key 接口不稳定；直译腔重、Ren'Py 标签保护差，产出必过 `tl_check` + 润色轮兜底，总成本未必省 |
| **③ 自有 API key** | 数万行级、想指定模型 / 风格前置重翻 | key 只进 LinguaGacha 应用配置或环境变量，不要求发在会话里；未装 LinguaGacha 时摆下载选项，不静默安装也不静默跳过（与 SDK 缺失同哲学） |

同一轮顺带确认：目标语言（默认按路径推断）＋ 范围（全量重翻 / 只补空缺）。用户丢单文件零散几句 → 直接翻，不走此门。开工后用户随时可改方式，不设第二道门。

**风格卡（2026-11-28 加，5 条一次问清，落 `<项目根>/.cache/style.md`，每批提示词注入）**：风格是规则不是词条，不进术语表、不进账本，但换项目不能靠上一轮的隐式习惯。注入由 `scripts/polish/plan_batches.py` 执行：`--style` 显式给路径，不给则从输出目录/条目池/tl 向上探测 `<项目根>/.cache/style.md`，命中即**整段写进每批 prompt 并压过默认口癖判断**；缺卡时脚本会 WARN 一句，语域只能靠模型自己认说话人。

- 称谓与敬语：你/您；直呼名字还是加称呼；上下级、亲疏怎么变
- 脏话与粗俗：等强度替换 / 弱化 / 保留原文（按用户与平台要求定）
- 语体：对白口语化程度、旁白书面度、语气词与停顿是否保留
- 成语/俗语/网络语：可用范围；宁平实还是宁俏皮；双关与梗允许重造/改写，还是保守直译
- 数字与格式：阿拉伯数字/汉字数字、日期与货币写法（排版数值见 [typography.md](typography.md)）

用户没意见就按「对白口语、旁白中性、脏话等强度、数字随原文」默认，并在账本 `decisions` 记一句，后续会话不重问。**「对白口语」指不文绉绉**（没必要的书面词、四字格堆叠、顺滑化改写），不是把全角色拉平——教授/贵族/官僚/古人、书信与系统文案照旧书面，判据见 [translation_polish.md](translation_polish.md) §13.3。

### 3.1 批次切分（AI / API 翻译通用）

- **每批约 1024 token（按原文计）**，按翻译块 / 条目切批；**批次边界永远落在完整条目上，绝不截断句子**——被截的条目整条挪入下批，宁可本批不满也不截半句
- 相邻批重叠 2~3 行原文做上下文衔接，避免人称 / 语气 / 称谓跳变
- 每批随附该批命中的术语表条目；批间发现的新术语回写 `翻译结果.md`（新词新用不许凭空造译名）
- **上下文包（2026-11-28 加，行业公认性价比最高的一项质控）**：除相邻行重叠外，批载荷再带四样——
  ① 所属 scene：`translate schinese <label>_<hash>` 块头的 label 前缀即场景名，同 label 的块整批聚合，别按条数硬切；
  ② 每条在场说话人与听者（`# character "原文"` 只给说话人，听者靠前后行）；
  ③ 该 scene 一句话摘要（谁在哪、在干嘛）＋ 情感基调（日常/争吵/告白/恐怖），供定语气与敬语；
  ④ 术语表命中条目（照旧）。
  成本只是每批多写几行，换来代词指代、双关、敬语不再靠猜；代词与称呼错的返工，比这贵得多

### 3.2 提示词以目的语言流畅为第一目标

- 角色定位写明："你是目标语言的母语本地化译者，任务是**用目标语言自然的表达重写原意**，不是逐词对应"——流畅优先于字面还原
- 正面指令替代负面清单：短句化、口语贴合角色语气、语法服从目标语言习惯；不用"不要中式英语"式空泛禁令
- 结构保护照旧：`{tag}` / `[插值]` / `%%` / 转义符逐字保留；输出只含译文，不带解释、不改动行号与文件结构
- **隐含优先保留（语用层）**：**语用对等先于语义对等**——先保住这句话在做什么（请求、承诺、反讽、安抚、调情），再管命题措辞；暗示、反讽、双关、刻意模糊要让译文读者自己推出来——不替作者解释、不锁定歧义、不把反问改成陈述；双关优先等效重造，其次在同场景别处补偿。判定三问与七类动作的唯一出处 = [translation_polish.md](translation_polish.md) 第 12 节（初翻与润色共用，任意目标语言适用）

### 3.3 基本规则

- **只填空位**：翻译占位符内容为空（`""`）的部分；已有译文自动跳过（除非用户要求审查）
- **原文来源**：行内注释 `# character "原文"` 是翻译依据
- **禁直译、禁中式英语**：意译优先，只要含义相同且更符合目标语言语境即可，不必机械还原句式
- **目标语言判定**：文件路径（`game/tl/english/...`）或 `translate english strings:` 推断；用户指定则优先

### 3.4 彩蛋与非自然语言（硬保留，2026-12-09 加）

英→中项目常拿 hex、拉丁语、base64 做彩蛋。**按功能分档，不要用一条「原文（译文）」格式套全部**——判定轴是「读不懂会不会断剧情」，不是「是不是外语」：

| 类型 | 处理 | 理由 |
|---|---|---|
| hex / base64 / URL / 路径 / UUID / 校验串 | **逐字复制**：不音译、不改标点、零注释 | 不是语言，译了就是错——玩家拿去解码对不上，存档键/校验串直接失效 |
| 需要玩家自己解码的谜题彩蛋 | 原文照留，正文**零提示**（连括注都不加） | 括注译文＝剧透，谜题就废了；解法写 `.cache/` 笔记或攻略侧，不进游戏文本 |
| 纯氛围（咒语、祷文、铭文、装饰性拉丁文） | 原文照留，不括注 | 陌生感本身就是效果；译成中文等于替作者解释 |
| 承载剧情信息的引文（读不懂就断剧情） | **译成中文进正文**，原文只在**首次出现处**括注一次 | 与 2.5「易懂才保留」同口径：可读性优先，彩蛋留在括注里 |

三条硬约束：

1. **不要通用「原文（译文）」**：全角括号＋原文一句就多 8–12 em，固定宽度控件（选项按钮、`history`、手机版）最先溢出；逐句括注还会把对白节奏毁掉。只有第 4 类、只有首次。
2. **转义**：`.rpy` 文本里 `[` 是插值、`{` 是文本标签。保留下来的串若含 `[ ] { } %`，必须写成 `[[`、`{{`、`%%`——否则渲染抛 `String ends with an open format operation`，或静默吞字符（hex 里 `0x7B` 这类是高频翻车点）。
3. **字体**：中文替换字体未必有等宽拉丁字形，逐字符对齐的 hex/base64 会参差。要对齐就给那一行单独挂 mono 字体（`{font=...}` 或专用 style），不为整部游戏换字体。

质检口径（判据唯一出处 `scripts/shared/allowlist.py::is_hard_preserve`）：

- **自动豁免**：整行由 hex/base64/URL/路径/UUID 构成 → `tlcheck` 的未翻译通道不计，单独回显「硬保留行免检 N 处」；`screen_quality` 也不算外文残留（否则润色会把彩蛋「修」成中文）。夹了汉字或英文单词的行**不豁免**（`密码是 deadbeef01` 照旧要人看）。
- **人工豁免**：整句刻意保留（拉丁引文、氛围原文）→ 把**整句**登进 `.cache/glossary_allowlist.txt` 一行一条。词级条目（`Sumu`）放过不了整句，避免把「Sumu is here」这种真漏翻当成刻意保留。
- **审计**：`tlcheck --no-hard-preserve` 关掉上面两类豁免，全按未翻译报。
- **一致性**：同一个彩蛋多次出现必须逐字相同，进术语表备注或白名单，不靠人记。

## 4. 审查循环（Review & Polish）

- 新翻译完成后，**必须**对全部已翻译内容（含旧译文）做第二轮扫描
- 检查：中式英语/生硬直译、语法、语气是否符合角色性格、是否地道
- 发现问题直接修正，并在 `翻译结果.md` 的"审查修正"章节记录对比
- 输出总结：成功翻译文件数、审查修正条目数、跳过文件数
- **格式问题优先交给管线自修，别先人工过一遍**：`autotranslate.py translate` 校验不通过时，会把校验器算出的 `issues` 原样反馈给模型重译该条（`--verify-retries N`，默认 1，`0` 关闭）；重译后仍不合格才落 `status=warn`，默认不回填。残下的 warn 再走人工：`--include-warnings` 放行，或直接改缓存。判断依据要给校验器：它会说明"丢了哪个标签/哪个变量标志被改写"，不要让模型自己猜错在哪
- 用户仍不满意或要求系统性润色时 → 用同目录的[译文润色方法](translation_polish.md)（双角色两阶段 / LinguaGacha 路线，按预算自选）

## 5. 版本预判（解包 / 开工前）

- 解包后先看 `game/script_version.txt`，内容即构建该游戏的引擎版本（如 `8.3.7`）。**低于 7.5 的引擎对中文兼容差**（字体回退/编码问题多），评估是否值得接
- 本地 SDK 跑 lint / 重编译时，**SDK 版本应 ≥ script_version.txt**；旧引擎发行版别用 8.x 专属 API 与 8.0 lint（会漏报 7.x 崩溃，详见 [renpy_gotchas.md](renpy_gotchas.md) 版本兼容条目）
- 改完译文进游戏不生效 → 先清翻译缓存再排查（`del /s /q game\tl\*.rpyc` + 删 `game/cache`，见 gotchas 翻译缓存条目）

## 5b. 收尾红线：脚本全绿 ≠ 玩家看到的都是中文

`check_untranslated` 只扫 tl 目录**内部**（空译文/new==old），`check_auto_trans` 只对已捕获的字符串交叉核对——**源脚本根本没有译文文件时，两者都看不见**（AfterDark 实测：124 个源脚本只有 70 个 tl 文件，`check_untranslated` 报 OK，玩家照样满屏英文）。收尾必须跑：

```bash
python renpy-tools-cli.py tlcoverage <项目> -l schinese   # 源脚本↔tl 文件覆盖对照
```

它利用 Ren'Py 的 tl 文件镜像约定（`game/foo/bar.rpy` → `game/tl/<lang>/foo/bar_translated.rpy`）按路径求差集，不依赖游戏结构，自定义程度高的项目也适用。缺口补法：用 `renpy.py <项目> translate <lang>` 生成缺失骨架再走管线，或让机翻工具补齐那几个文件。

> 生成骨架用**哪个**引擎有讲究：翻译 ID 是源码摘要，摘要算法随版本变。
> 优先用目标游戏自带引擎（`游戏根/lib/py3-*/python` + `renpy.py`），或至少让 SDK
> 版本与游戏引擎版本对齐；8.5 项目用 8.6 SDK 重跑会让 voice-only 块整类变孤儿
> （[translation_troubleshooting.md](translation_troubleshooting.md) 2.5）。

即使覆盖补满，Ren'Py 的译文骨架仍天然不全——以下几类**任何覆盖检查都看不见**，只能进游戏目验或读代码：

- 运行时构造的文本（init python 里 `Text()`、字符串拼接/插值变量）
- tl 生成之后才新增/改动的源文本（骨架是生成那天引擎所见的快照）
- `gui.rpy` 变量与 style 里烤死的字符串（部分进 `translate strings`，部分不进）

### 5b.1 三层各管一段（回答"到底翻完没"的唯一口径）

玩家看到的文字分三层，检查器也分三层，**任何单层全绿都不等于翻完**：

| 层 | 长什么样 | 谁管 | 单看它会漏什么 |
|---|---|---|---|
| 剧情 say / menu | `e "Hello"`、`menu:` 选项 | `untranslated`（tl 内部空译/new==old）、`tlcoverage`（有没有 tl 文件） | screen 硬编码、Python 数据 |
| screen 硬编码 | `text "Day [totaldays]"` | `ui`（有没有 `_()`）、`func`（notify/input） | init python 里的字典 |
| Python 数据长文 | `bio_data = {"X": {"Description": "长句…"}}` | `ui` 的「init python 数据长文」小节 | 它只报不判，是否玩家可见要看渲染处 |

判"翻完"的操作顺序（AfterDark 实测有效）：

1. `tlcoverage`：先看**还有哪些源脚本没有 tl 文件**——注意输出已分「可译文本」与「仅素材/界面引用」两类，`imagebutton idle "x.png"`、`add "bg_room"` 这类命中**不是缺口**，别拿文件总数当缺口数
2. `untranslated`：tl 内部空译与 new==old。`new==old` 未必是漏译——凯撒密文、`{cps}` 符号、人名/日期格式**故意**保留，逐条看再判
3. `ui` + `func`：`Day [totaldays]` 这种 HUD 往往 50+ 文件各一处，全在 screen 里硬编码且缺 `_()`，tl 里 0 命中
4. `ui` 的「init python 数据长文」：角色资料页、图鉴说明常写成字典在 screen 里循环渲染，任何 tl 检查都看不见
5. 过场独白（`centered` 段）属 say 系，正常会进 tl；抽查若干条确认有中文即可，不必逐条
6. 图片烤字只能目验：进游戏看主菜单、按钮、CG 内嵌字幕；**默认只记录不替换**，是否处理按 [image_text_translation.md](image_text_translation.md) 〇 的授权门走
7. 只有 rpa/rpyc 的项目：`strings.rpy` 收集覆盖（§2.7）——条目只来自走过的分支，没条目 ≠ 没文本

**给 screen 补 `_()` 有两个坑**：`text _("...")` 只对纯字面量有效，插值串（`"Day [totaldays]"`）要写成 `text _("Day [totaldays]")` 后**再补对应 strings 条目**，否则退化成 key 原样显示；`init python` 里写 `_()` 是在语言设定**之前**求值，等于没翻，必须在渲染处（screen 表达式）套 `_()`。

所以最终判据是「退出码 0 + 进游戏抽查主菜单/设置/存读档界面 + 上面 5 步逐层过」，不要拿单次扫描输出当交付结论。

## 6. 图片 / 视频 / 字体的语言级资源覆盖

文本翻译之外，Ren'Py 支持把资源**按原路径同名**放进 `tl/<lang>/` 下，切换到该语言时引擎优先加载，原文件零改动：
```
game/tl/schinese/images/ui/title.png      # 覆盖 game/images/ui/title.png
game/tl/schinese/videos/op.webm           # 覆盖同名视频（须 webm/VP9）
game/tl/schinese/fonts/MiSans-Regular.ttf
```

- **图片烤字 / 图片 UI**：**不在默认汉化范围，默认不做**。用户明确要求时，先按 [image_text_translation.md](image_text_translation.md) 〇 只读盘点（多少帧 / 哪些场景）并拿到明确同意，再替换；PS 或去字脚本抹掉原文后导出同名 png 放 `tl/<lang>/images/`，不改原图
- **视频内嵌字幕**：重压导出后转 webm（Ren'Py 只认 webm）；格式不对会静默不播
- **合成字体（保持原游戏字体风格）**：FontCreator 打开原英文字体 + 中文字体，把 CJK 字形按相同码点选择性粘贴进原字体，字形转换器调粗细，导出后**原名**放 `tl/schinese/fonts/`。常规字体注入用 `scripts/setup/setup_fonts.py` 即可，不必合成
- 语言切换按钮 / 默认语言：`scripts/setup/fix_lang_button.py` + `switch_default_language.py`（三件套排查顺序见 SKILL.md 注意事项）

### 6b. screen / label 整段替换（按语言换定义）

文本级翻译之外，Ren'Py 允许按语言替换**整段定义**：

```renpy
translate schinese screen preferences():
    # 整屏重写；没重写的部分沿用原定义

translate schinese label chapter1:
    # 整段剧情重写（含跳转、变量）

translate None screen main_menu():
    # None = 所有语言生效，适合加语言按钮、改版式
```

- 适合：界面要重排版（中文更长）、菜单要加语言选择、个别 label 的台词要整体重写。
- 坑：替换的是**定义**，不是运行期映射——切语言后已进入的 label 不会自动切到另一版；`translate None` 的 screen 会盖住所有语言分支，写之前先确认没有别的语言块改同一屏。
- 只改文案时不要用这层：直接改 `tl/<lang>/*.rpy` 的串更省事，也才能被 `tlcheck` 统计到。

## 7. 查缺补漏兜底：`config.replace_text`

官方 translate 机制收不进来的顽固文本（动态拼接、第三方 screen 硬编码），oldnew 和额外文本提取都失败后的**最后手段**——渲染期对文本做纯文本替换：

```rpy
init python:
    def replace_text(s):
        s = s.replace("Long fragment with context", "长串优先替换")
        s = s.replace("Short", "短串最后")
        return s
    config.replace_text = replace_text
```

- 只支持纯文本（不含 `{}`/`[]` 语法处理），多条规则时**长的放前面**（短串会先吃掉长串的子串）
- 兜底顺序：oldnew strings（新建 rpy，首行 `translate schinese strings:`）→ 额外文本提取（`check_untranslated.py` / 工具箱）→ `config.replace_text`
- 引擎源码依据（`text.py:2320` / `2881`、`extras.py:191`）、以及**第三方发行版用本钩子做机翻**（无 `tl/`、载荷伪装成音频）的识别与拆除 → [replace_text_hook.md](replace_text_hook.md)

## 8. 目标语言不是中文时（i18n 速查）

翻译链路按 Ren'Py 语言码工作（`game/tl/<码>`），中文只是默认值不是前提：

- **AI 翻译**：`autotranslate.py translate <tl目录> --target-language japanese`
  （语言码或语言名都行，`korean`、"Brazilian Portuguese" 均可；也可用环境变量
  `RENPY_TRANSLATE_TARGET_LANGUAGE`）。源语言同理 `--source-language`。
  语言码→英文展示名映射收在 `scripts/shared/lang_names.py`，prompt 里用的是语言名。
- **检查器**：所有 `-l` 参数照常传目标语言码，默认值统一出自
  `lang_names.DEFAULT_LANG`（现为 schinese）。
- **术语表**：`names/` 组（make_glossary / apply_glossary_body）对任意语言对工作，
  人名术语表结构与语言无关。
- **字体**：拉丁/西里尔目标语言通常无需换字体；RTL（阿拉伯语/希伯来语）需要
  引擎级支持，Ren'Py 原生不完善，不要向用户承诺。
- **润色启发式的边界**：`polish/` 管线的可疑行规则（被动句、英文词≥4、夹生词）
  是中文译文专用启发式，非中文目标不要跑 polish 中文规则，直接跳过该环节。

### 8b 长度与膨胀（非中文目标才需要算）

中文相对英文通常短 20~30%，所以**汉化不做膨胀预算**；反过来英→德/法/俄才是重灾区（+15~30%，长复合词撑破按钮）。接非中文目标时按区域给预算，按**渲染宽度**算，不按字符数也不按字节数（同一个串按字节算会误杀、按字符算会放过）：

- 按钮/选项/标题（源文 ≤ 12 字符）：≤ 1.15×；HUD 数值标签 ≤ 1.10×
- 普通 UI 常量（`translate <lang> strings:` 块）：≤ 1.30×
- 对白段落可到 1.5×——Ren'Py 自动换行，风险是行数变多撑高文本框，不是右边缘截断
- 估算口径：宽/全角字符记 1.0 em、拉丁字符记 0.5 em（`unicodedata.east_asian_width` 即可，零依赖）；含 `[...]` 插值的串不估（值不在文本里）

`tlcheck` 不做这项（中文目标低收益）；按上表人工抽查，或让 AI 逐条核。现象与修复见 [translation_troubleshooting.md](translation_troubleshooting.md) 4.4。

## 典型示例

```rpy
# game/scripts/ch1.rpy:15
translate schinese ch1_start_a1b2c3d5:

    # e "真是拿你没办法。"
    e ""
```
→ 意译为 `e "You're hopeless."`（不要直译 "Really can't do anything with you"）。
