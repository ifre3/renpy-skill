# 译文润色方法（可选策略）

> 适用：`game/tl/<lang>/` 已有初翻，需要二次提质或重翻旧稿。下文 `scripts/...` 相对 skill 根目录；工作产物与账本统一写 `<项目根>/.cache/`。
> **怎么读**：正常润色只看「必要提示」+「策略一」；跑具体命令查 `scripts/polish/README.md`；只有遇到对应难题才反查 §7–§19。

## 必要提示（先看这张卡，正常润色按这里走）

**默认路线（策略一，局部或全量提质）**：机械校对洗硬伤（0 token）→ 略读建 `context.md` → `plan_batches.py` 切连续剧本块 → AI 只改真别扭行、只交 `fixes.json` → 结构守恒门 + 改动行抽检 → `apply --overwrite` 回填（自动 `.bak`）→ `tlcheck`/`fmtlint`/`typography` 终检。

1. **只做一轮，不越润越差**：同一行只润一轮；账本记 `consumed` 防重润。想换档位或修特定错，走定向批修，不整篇重润。
2. **剧本块而非表格**：连续场景块渲染、不截断长句、只输出改动行（判据见 §7）。提示词里的角色、语用三问、红线、禁令已由 `plan_batches.py` 从 `scripts/shared/polish_criteria.py` 自动注入，**执行时直接用生成的 `batch_NNN.prompt.md` 即可，不必手抄判据**。
3. **结构守恒与语义兜底分开**：`merge_polish.py` 管标签/变量/`%`/换行守恒；主被动、肯否、施受翻转结构门查不出，靠 `review_fixes.py` 从**改动行**抽核对单判 pass/fix/revert。
4. **回填硬规矩**：`autotranslate.py apply` 覆盖非空译文**必须加 `--overwrite`**（漏加会全部静默 SKIP）；先 `--dry-run` 核 SKIP 数。批次快照过期行跳过不覆盖。
5. **子代理只审稿不写盘**：子代理只交 `fixes.json`，`merge`/`apply`/改账本/跑终检全由分发者单写者执行（见 §9）。
6. **判据唯一出处**：`polish_criteria.py` 管封闭标签/禁令/语用维度；风格规则写 `<项目根>/.cache/style.md`（`plan_batches.py` 自动注入）；专名写根目录 `glossary.json`（`termlock` 可查）。

## 选型速查

| 场景 | 走法 | 说明 |
|------|------|------|
| 机翻味机械硬伤（半角标点、连续「的」、「将会/如果…的话」） | **策略零** `direct_polish.py` | 0 token，只修机械层，不碰语义 |
| 已有初翻想提质、读着像母语者说的 | **策略一（默认）** | 通读场景块，别扭就改、顺的不动 |
| 初翻已很好，只想极简修个别错行 | **策略一B（低扰动）** | 防守式最小改动，拿不准就不改 |
| 还没初翻，想初翻就定好文风 | **策略二/二B** | 初翻挂 `style.md` 或外部工具风格预设 |
| 只想重跑小模型机翻草稿（非 AI 逐句审校） | `autotranslate.py translate --retranslate` | 超简语用提示词整批重翻 + `apply --overwrite`，成本最低、质量是机翻级 |

## 策略一：母语流畅档（默认：母语级流畅，无文学性规定）

标准 = **目标语言母语者读着流畅、像这个角色在这个场合会说的话**；允许多改语序/拆句/补连接词，底线是不增删剧情信息、不翻转肯否主被动、结构守恒、专名一致、只做一轮。

1. **机械校对前置（0 token）**：跑 `direct_polish.py`（默认 dry-run，看报告再回填，见策略零）+ `renpy-tools-cli.py all <项目>` 里的 `tlcheck`/`fmtlint` 与 `screen_quality.py`（外文残留、假名、半角标点、简繁混排）。先修崩溃与显示级问题，别留给 AI。
2. **略读全文建 `context.md`**：读每章开头+结尾+抽样（约 5–10% 体量），写 `<项目根>/.cache/polish/context.md`，主体是**章节核心**（每章 2–4 条：主线/关键情节、出场人物与关系、专名与伏笔、语气基调）。存在时 `plan_batches.py` 自动在 prompt 加「全局上下文」段（找不到会打 WARN 提醒，可忽略但不建议忽略）。
3. **术语与风格就位**：确认根目录 `glossary.json`（扁平 `{原词: 译名}`，`"保留原文"` 表示不译）已覆盖主要角色与常见词专名；如有特殊文风写 `.cache/style.md`。先用 `plan_batches.py` 试切批生成剧本块：
   `python scripts/renpy-tools-cli.py polish --pool entries.json --tl <tl目录> --candidates <可疑行.json> -o <项目根>/.cache/polish/`
   不传 `--candidates` 或按 `--pool` 全量切批即全量审校；产物（批次 JSON、prompt、`polish_state.json`）都在 `-o` 目录，**不碰 tl**。常用参数：`--max-chars N`（按批内译文总字数装批）、`--context-lines N`（给候选行附前后 N 句上下文，默认 1，只供参考不产生回填锚点）、`--skip-placeholders`（跳过 `...` 纯占位行）。
4. **AI 审稿只交 `fixes.json`**：逐批读生成的 `batch_NNN.prompt.md` 审稿。输出 JSON 对象 `{"file:line": "改动后的整行译文"}`，**没改的行不要列**；遇到专名或语义拿不准的行，对照 tl 里的 `#` 英文原文行核（`render_prompt` 已指明 tl 路径），无把握跳过。`merge_polish.py` 按 `file:line` 补全 `orig/type/char` 锚点并做结构守恒门（标签/插值/`%` 数/换行数不符即剔除，剔除率高先看是不是 prompt 被改坏）。
5. **抽检与回填**：`review_fixes.py` 从改动行抽核对单（方向词信号行全入）→ AI 逐条判 `pass`/`fix`/`revert` 并给修正值 → 应用修正后先 dry-run 再回填：
   ```powershell
   python scripts/translate/autotranslate.py apply <tl目录> --input .cache/polish/fixes_001.json --overwrite --dry-run
   python scripts/translate/autotranslate.py apply <tl目录> --input .cache/polish/fixes_001.json --overwrite
   ```
   `apply` 会校验原文与说话人锚点一致才落笔并自动写 `.bak`。批次 JSON 里 `trans` 存的是润色前旧值，**回滚单元 = 批次**：把旧 `trans` 当新值重新生成一份 fixes JSON 重放 `apply --overwrite` 即精确还原该批。回填后把账本该批标 `consumed=true`（跑 `review_fixes.py --audit ... --write-state` 可一并回填统计），重跑 `tlcheck`/`fmtlint`/`typography` 确认零新增异常。
   - 免检白名单（刻意保留原文的词，防外文残留误报与强改）：项目根 `.cache/glossary_allowlist.json` / `.jsonl` / `.txt`（单一出处 `scripts/shared/allowlist.py`，`glossary.json` 里 `"保留原文"` 的专名也应同步进去或确认已自动豁免）。
   - 漏检自查：局部筛行模式漏了某类错（如某俚语固定错译），提炼成检索种子全库搜同类行定向批修（扩大调查范围，不对已润行反复重润）。链路与脚本细节见 `scripts/polish/README.md`。

## 策略一B：低扰动审稿档

适用：初翻已经不错，宁可少改不要改坏。原则「**大部分句子是好的，保持原样；拿不准就不改**」。

- 用法：先专名统一（§16），筛可疑行后用 `plan_batches.py --batch-size 100`（100–150 质量最佳）切批，独立审稿上下文只审 2–3 批一轮。
- prompt 标准：如需强制防守档，把 `render_prompt` 的「标准」段改为「大部分保持原样，只改确实别扭、词不达意或语气不符的行」；日常直接用默认「读着别扭才改，已经顺的保持原样」多数情况就够。
- 回填与回滚同策略一第 5 步。

## 策略零：无 API 校对档（非润色，`scripts/polish/direct_polish.py`）

只修高置信机械形态（重复标点、半角 `!?`、`1,000` 千分位避让、`将会`→`会`、`如果…的话`→`如果`、连续「的的」、行首 `〔…〕` 残留标记等 SAFE 规则；`被` 字被动与「作为一个」属 REVIEW 规则，加 `--include-review` 才开），绝不碰标签与插值。

```powershell
python scripts/polish/extract_say.py <项目>/game/tl/schinese -o <项目>/.cache/polish/entries.json
python scripts/polish/direct_polish.py <项目>/game/tl/schinese -o <项目>/.cache/polish/direct_fixes.json --report <项目>/.cache/polish/direct_report.json
# 先看 direct_report.json 复核误伤，再 apply --overwrite --dry-run → apply --overwrite
```

## 策略二/二B：外部风格前置与工具审校

愿意重翻或已有外部工具环境时用：初翻导入时挂风格预设（或本仓库 `.cache/style.md` 文风要求）同步定文风；或用工具自带审校技能限定范围审校。注意 Ren'Py 的 `{w}`/`{nw}`/`[变量]`/`%` 保护必须显式写进指令，硬性质筛查本仓库 `screen_quality.py` 已内置，不必为此另装工具。

## 7. 审稿 vs 机翻矫正

早期把批次渲染成 `| file:line | 角色 | 原文 | 译文 |` 表格、截断到 90 字、要求「去翻译腔/改口语/修语法」三件事，模型会退化成逐行找茬。`plan_batches.py` 已固定正确形态（**不要改回表格截断**）：

1. **连续剧本块**（`### 场景` + `` `file:line` 角色：`` + `译：`）让模型读一段戏而非孤立四元组；长句上限 400 字零截断。
2. **Tier 分层给料**：默认 Tier A 只给译文（语病语气读中文就能判，省一半 token）；标 `⚠` 的 Tier B（外文残留、假名、`(?)` 疑虑、长度比异常）另附原文强制对照，避免没原文瞎猜（如把自造词猜成包厢）。
3. **角色是「本地化译者」不是「文字警察」**：判「这句话对这个角色、这个场合会不会这么说」，明写保持原样与拿不准不改；只输出改动行，`merge_polish.py` 再剔除新旧值相同的行，净 token 与改动质量双优。

## 批次大小实测

实测 `--batch-size` 100/150/200/300（同候选池与 tl）：

| batch-size | 相对批数 | 单场景批占比 | 跨 10+ 场景批占比 | 评价 |
|---|---|---|---|---|
| 100 | 最多（×2.2 相对 200） | 27% | **10%** | 上下文最健康，适合质量优先 |
| 150（默认） | 中 | 19% | 21% | 成本/质量平衡点 |
| 200 | 少 | 7% | **37%** | 偏大，四成批混拼多场景碎片 |
| 300 | 最少 | 1% | 59% | 最差，别用 |

连续同场景段中位数常只有十几条，所以 `plan_batches` **以场景为边界合并相邻短场景**到上限，单场景超上限才切并标 `split: true`（prompt 内提示与相邻批同属一场景）。

## 8. 轻度润色无人值守档

目标「读着通顺、事实不错、术语一致」，重点放在**完整性修复 + 一轮全局术语审计**而非逐行雕琢：先 `tlcheck`/`fmtlint`（含 E012 引号奇偶）/`typography` 清零硬性问题 → `termlock` 与 `duplicate` 查一轮专名漂移（敬语「您」等不无脑全局替换）→ 按策略一切批只改真别扭行 → 回填后复检。语气定调、方言抹平还是地域化、尺度与人称关系取舍仍留给用户定（写进 `.cache/style.md`）。

### 用户沟通契约（执行者与决策者的分工）

用户是决策者不是管线工程师，守住五个触点：

1. **开工前报量级与代价，档位让用户拍板**：先报约多少句/批、怎么续跑、全量还是先试一批，不默默跑全量。
2. **风格定调给例句挑，不问空问题**：给原句 + 2–4 种真实改写对比让用户选，不空问「想要什么风格」。
3. **汇报说改了什么并配对照**：报改了多少句、哪几类问题、1–3 组「原译 → 改后」，用「第 X 批 / 约 N%」报进度；内部机制与账本术语不堆砌（首次非用不可时一句话类比解释）。
4. **异常说清影响**：被安全门拦下或跳过的行主动讲「几条没改、为什么、对游玩有无影响」，不静默跳过。
5. **用户定调项不代拍**：人名译名策略（保留原文/音译/意译）、敬语方言、H/俚俗尺度、梗的取舍须用户点头，其余按保守不改继续推进。

## 9. 并行扇出与子代理交接

默认串行（保留 prompt 里的「上一批已定术语」接缝）。只有用户嫌慢要求并行时才开，且**先把 `glossary.json` 定稿冻结、配好白名单与 `context.md`**；并行时提示词里的前批接缝用冻结术语表补齐，切批先把全部 `plan_batches` 批次一次性生成好再分发。

**子代理交接契约（单写者原则）**：

- **最小载荷**：只给 `batch_NNN.prompt.md`、术语表路径、`context.md`（有就给）、`fixes_NNN.json` 输出路径，外加一句「按 prompt 审稿，只交 fixes.json」。**不把技能目录传给审稿子代理**（prompt 已自包含判据与禁改清单，传目录反诱发它自己跑脚本回填）。
- **只产出 fixes**：子代理禁止 `apply`、改账本、改 `tl/`、跑写盘体检——写盘与回填全归分发者。
- **回收先验再合并**：子代理超时或中断的半成品必须过锚点存在性、改动率合理性（突翻数倍或全批都改多为退化）与结构守恒门才采纳，再走抽检 → `apply --dry-run` → `apply --overwrite` → 标 `consumed`。

## 10. 长跑协议（单 agent 无人值守润完整部游戏）

跨会话进度契约（读账本→核对现场→从 `next` 继续→已裁决不重问）见 [translation_workflow.md](translation_workflow.md) 第 0 节；本节管同一轮连续跑几十批不退化。

- **前置不齐不开跑**：`glossary.json` 定稿、白名单就位、`context.md` 章节核心已写、批次已由 `plan_batches` 切好。账本在 `<项目根>/.cache/polish/polish_state.json`。
- **账本即记忆**：每 12 批左右为一段，段落结束落账本与简报、必要时换干净上下文续跑；判断材料全部来自文件（本批 prompt + `glossary.json` + `context.md` + 下条的记忆文件），不靠会话记忆。
- **每批固定七步**：读下一未消费批 prompt → 通读产 `fixes` → `merge_polish.py` 过结构门 → `review_fixes.py` 抽检改动行（方向词全查）→ `apply --dry-run` 核 SKIP 后 `--overwrite` 实写 → `fmtlint` problem 级零新增 → 标 `consumed` 并记一行日志（批号/改动数/异常）再开下一批。
- **每 2 批重读判据防漂移**：第 3、5、7…批开工前，整段重读 prompt 里的「你的角色」「标准」「行为红线」「禁止改动」与 §17 拍板记忆。命中以下信号立即停手重读：本批改动率较前批突翻倍、整段顺滑化改写、为显得干活凑改动、把该保留的短句也改了。复位只重读不重切批、不改账本。
- **决策队列不阻塞**：全局口径分歧（敬语尺度、梗名取舍）写 `.cache/polish/decisions_pending.md`，按「保守＝不改」继续跑，留给用户一次性裁决后走定向批修；只有术语正本未定与红线异常必须停。
- **轮末全量语义审计**：每段结束把该段**全部** `fixes` 交独立上下文逐条对照英文原文判 `pass/fix/revert`（抽检管措辞效率，全量对原文管肯否/主被动/施受翻转漏网）。
- **停机条件（fail-closed，立即停并报断点与原因）**：`apply` 出现非预期锚点 SKIP；`fmtlint` problem 级较基线新增或 E009/E012 出现；单批 merge 剔除率异常高（如 >20%）；连续两批该有改动却零产出；抽检 revert 同一错误形态重复出现（先把该形态写进 `polish_criteria.py` 或风格护栏再继续）。
- **收工验收**：全部 `consumed` 不等于完成——重跑筛行器 + `tlcheck`/`fmtlint`/`typography`/`termlock` 出残留报告，跑一次 §14 控制样本或 §15 `tlaudit` 估漏检，`decisions_pending.md` 交用户。汇报一行一批（批号/累计/改动数/异常），不静默长跑或静默结束。

## 11. 按批自适应审稿力度

`plan_batches.py` 切批时 `classify_intensity` 按批内筛行 `hits` 中「书面词:」前缀占比自动选档（只数单词级「书面词:」，不数结构套语；无信号落 `normal`）：

| 档位 | 书面词命中占比 | prompt「标准」段行为 | 适用 |
|---|---|---|---|
| **dense** | ≥ 0.6 | 书面腔属段级问题，允许按场景整段重写措辞与语序（语义、术语、只做一轮不变） | 机翻稿大片书面腔 |
| **normal** | 0.2–0.6 或无信号 | 默认标准：读着别扭才改，顺的保持原样 | 默认 |
| **low** | ≤ 0.2 | 防守最小改动，只改确实别扭行 | 精翻稿零星疑点 |

三档共享底线（语义方向不翻转、语域跟随角色、术语一致、结构守恒、只输出改动行）不变，账本记 `intensity` 供复盘；dense 批务必跑抽检与轮末全量审计。

## 12. 语用层：隐含信息不显化

> 对**初翻与润色**都适用；语用三问与红线已由 `plan_batches.py` 自动写进每批 prompt，本节供审稿者理解判据与人工抽查用（机械筛行词表是中文专用，非中文目标别直接套）。

**总纲：语用对等先于语义对等。** 先保住这句话在做什么（请求/威胁/反讽/安抚/调情/玩笑），再求字面贴合。

- **每句先过三问，三问都过 = 不改**：
  1. **接得上吗**：承接、省略、反问先回看同场前 1–3 句再判。
  2. **人对吗**：这个说话人对这个听者会这么说吗（称呼、敬语、语气强弱）。
  3. **场合对吗**：在场的谁、刚发生什么之下会有人说这话吗（习语/套话按真实场景义）。
  - 按场景取用：多角色对话三问全做；纯旁白独白重点做「场合对吗」与指代一致；一行短应答重点回看前句做「接得上吗」。
- **三条失真判据**：①原文没明说的（不满、暧昧、威胁）译文读者还能不能推出来；②语气词、反问、答非所问、省略、称谓切换这些隐含载体还在不在；③译文有没有替作者加上「他显然很生气」式解释。
- **七类默认动作**：会话含义保语气留白不点破；反讽保正话反说落差不变陈述；双关优先在目标语重造，其次同场景换处补偿，不在台词里加脚注；刻意模糊保不确定度不锁死；称呼敬语随关系阶段变化；停顿省略保节拍不用连接词填满；习语俚语按场景实义意译不逐字直译。
- **显化与解释边界**：只有目标语读者不靠补一个连接词就推不出时才最小补事实关系，不补情绪判断；梗与双关的解释写笔记或 `info`，正文不加「（意为……）」。唯一例外是原文里就是引文彩蛋：按 [translation_workflow.md](translation_workflow.md) §3.4 口径，非看原文断剧情不括注、最多首现括注一次。
- **小模型（1.8B 级）实测踩坑与分工**（LostInYou 等实测）：
  - **角色名碰巧是普通词**（如 `Yokubo` 意为「欲望」，同名角色是人类女高中生而非抽象概念）会被译成普通名词，句子变成「我敲了敲欲望的门」——这不是润色语气能救的，必须把这些人名锁进 `glossary.json`（统一保留原文或统一译成正常汉字人名，并同步统一 NameBox 的 `strings` 译名）后重翻或按 §16 批修。同理，跨批次无术语表导致同一地名译出十几种写法（如城市名被分别译成意译/音译/错译）只能靠固定 `glossary.json` + 定点重翻命中行解决，不要为此整篇重翻通顺的旧译。
  - **英文输入彩蛋问答**：若代码 `renpy.input` 后硬编码比较英文答案（`answer.lower() == "..."`），中文化时绝不能把玩家输入提示只留中文导致输中文卡关，应在译文提示里注明需英文作答（或保留关键英文词拼写），不改动游戏源码逻辑。
  - **自改口删除线梗**（如连续几个 `{s}God{/s} {s}GOD{/s}`）：保留原文 `{s}...{/s}` 标签原样给模型可保住中文划线，但连续多组自改口仍偶有合并或漏改口——属小模型能力边界，抽中标记 `⚠` 的连续 `{s}` 行对照原文逐条修。
  - **跨句双关与委婉粗口**（如 `balls to the wall` 后接 `she said balls`、故意避开脏字说的 `Buttocks`）：初翻单句顺了但梗接不上，润色要连前后 1–3 句一起读、把笑点挪到中文里也成立的词上重造，不许逐句孤立直译。

## 13. 去 AI 味：让译文像人写的

§12 管意思走没走样，本节管读着像不像人话。**词表是线索不是违规判据**，命中先看角色语域。`screen_suspicious.py` 的「AI套话:」组已收录常见套话（独立前缀，不计入 §11 档位比例），专项查用 `--min-score 1`；词表抓不到的「每段都总结、通篇句式太整齐」靠每章抽 5–10 句通读。

### 13.1 常见六类 AI 味

套话衔接（此外/值得注意的是/总的来说 → 删或换口语）；过度拔高（历史性时刻/深刻地/极大地 → 删评价留动作）；硬凑否定排比（不是…而是… → 拆成直说两句，真有力度才留）；句式过整（每句完整主谓均匀排比 → 允许省主语与短句）；网文比喻（眼神像淬了冰 → 换具体动作或直写）；标点堆叠（破折号分号连用 → 按真实停顿断句）。

### 13.2 三条操作原则

具体优先（「她很难过」→「她没抬头」）；空句找回施动者；先删再加（删掉套话读一遍通了就停，不补新修饰）。

### 13.3 三条不能走偏

- **不是越土越好**：不加错别字、不硬塞「呢/啊」、不堆速朽网络热梗（游戏是长线产品）；人味来自信息密度与节奏。
- **不是所有角色都口语**：教授/贵族/古人、书信、系统通知本该书面；按项目风格卡（`.cache/style.md`，在 [translation_workflow.md](translation_workflow.md) §3.0 定稿，`plan_batches.py` 自动注入）与角色身份裁决。
- **不为躲 AI 检测而改**：目标是母语者读着自然，不是躲检测器，别为拆句伤原意。

## 14. 控制样本：测筛行漏检率

筛行器只能证明选中的行可疑，不能证明没选中的行没问题。控制样本从**候选同文件的非候选行**确定性抽 N 条，按同一 prompt 标准审一遍，与候选批改动率对比：

```powershell
python scripts/polish/plan_batches.py --pool entries.json `
  --candidates candidates.json quality_candidates.json `
  --control-sample 20 --control-seed 42 -o <项目根>/.cache/polish/
python scripts/polish/review_fixes.py --audit --pool control_001.json `
  --fixes control_fixes.json `
  --compare-pool batch_004.json --compare-fixes fixes_004.json `
  --audit-json control_audit.json
```

- 产出 `control_001.json` / `.prompt.md`，记在账本 `control` 键下，**不占批号、不进 `batches`、不影响 `consumed` 续跑**；同种子同一样本，重跑跳过， `--reset` 重抽。`--audit` 只打改动率与 `reason` 分流（`hard` 硬性问题 / `style` 语体问题），不写核对单；控制样本里确认的真问题先审后可正常 merge/apply，但**先审计再决定**，别直接混入普通批。
- **判读**（小样只看趋势，跨 3–5 批看方向）：控制改动率远低于候选 → 筛行有效，维持阈值；控制 ≈ 候选 → 筛行没筛掉多少，先试 `--min-score 1` 或放宽候选池；控制 > 候选 → 规则漏了问题，看 reason 是 `hard`（补硬规则/专名定向批）还是 `style`（调提示词或档位，而不是盲目堆词表）。

## 15. 人工抽样评分（CLI `tlaudit`）

`polish`/`tlaudit`（脚本 `audit_sample.py`）做固定种子三层抽样 + MQM 记分，分别估**筛行精度**与**漏检率**（只出评分单不修稿）：

- **三层**：`style`（`screen_suspicious` 命中，看语体筛得准不准）、`hard`（`screen_quality` 命中，看硬筛准不准）、`clean`（两层都没命中，看漏了多少问题）。默认每层各 20 条，`--seed` 固定可复现；`--min-chars`（默认 8）只滤 style/clean，hard 短漏翻不滤；`--per-file` 防单章吃光样本。
- **评分**：`verdict` = `pass` 0 / `minor` 1 / `major` 5 / `critical` 10；major+critical 必填 `dimension`（accuracy/fluency/terminology/style/format/pragmatics）。结果分开报**应改率**（minor 及以上占比）与**缺陷率**（major+critical 占比），附 Wilson 95% 区间。
- **读法**：`style` 应改率低 → 提示词或档位太激进、误报多，先调提示词别加词表；`clean` 应改率 >15–20% → 漏检明显，试 `--min-score 1` 或扩池；`hard` 应改率高但缺陷率低 → 方向对、阈值偏松。20–60 条只看趋势，不外推全书精确错误率。

## 16. 专名统一：三种形态与各自工具

| 形态 | 例子 | 工具/做法 | 边界 |
|---|---|---|---|
| A. 英文残留 | 译文还含 `Herald` / `Kosei` | `names/apply_glossary_body.py` | 原文译文都含该英文名时替换，安全 |
| B. 中文变体、与定稿共享字符 | 艾丽丝/艾丽斯 | `unify_name_translations.py --step zh-discover/zh-apply`（见 [translation_workflow.md](translation_workflow.md) §2.6） | 字符有重叠才能被滑窗捞到 |
| C. 零字符重叠 | `Yokubo` 被译成「欲望」→ 想统一为保留原文或另一译名 | **无全自动替换工具**，走下面定向流程 | 普通名词也常用「欲望」，绝不全局裸替换 |

**零重叠变体与「人名译成普通词」定向批修流程**：

1. **只圈原文词界命中该专名的行**（`orig` 含 `Yokubo`），列出当前译文供审。
2. **候选归集**：若译文里混着固定错词（如全被译成「欲望」）或 n-gram 高频非基线片段，列成候选；排除普通词独立成句的正常用法。
3. **AI 对照原文验样**：每个候选抽若干行确认该行确指这个人物/专名（如「欲望」在原文含 `Yokubo` 的句子里指角色名，而原文不含 `Yokubo` 的 `desire/lust` 句不动）。
4. **定点生成 fixes JSON 回填**：只对这些 `file:line` 写替换后的译文（value 走保留原名则直接替换该人名片段、长名先于短名防子串互吃），用 `autotranslate.py apply --overwrite --dry-run` 核锚点再实写，随后跑 `termlock` 查正文与 `strings` 段是否同步改齐。
5. 不同专名不共用变体表；批量替换后抽约 10 行通读确认语义未变。已消费候选由 `plan_batches` 按 `(file, line)` 自动去重，不手工过滤。

## 17. 语用拍板记忆（可选，跨会话/长项目用）

`glossary.json` 只管「这个词译成什么」，管不了「这个角色该怎么称呼对方、这类梗决定怎么处理」。长项目或跨会话审稿时，把这些裁决记到 `<项目根>/.cache/polish/glossary.md`（与账本同目录；短任务一次性跑完可不建，写 `.cache/style.md` 即可），分五小节即可：

1. 用户拍板项（用户明确说改/不改的事，如「人名一律保留英文」）。
2. 角色关系与称谓（谁是谁、正确称呼、易错点，如「A 是主角养姐不是妹妹」）。
3. 风格与语域规则（或直接指 `.cache/style.md` 路径）。
4. 典型误译形态（`原文形态 → 错译 → 正解`，供全库检索种子用）。
5. 待裁决项（拿不准的问题清单，对应 `decisions_pending.md`）。

**规则**：每批审前扫一遍相关条目，审后只追加可复用规则（不记个案流水、不重复记）；每隔若干批跑一次 `termlock` + `tlcheck` 抽查专名与结构。

**工序补丁（通读长项目时最易踩）**：批次 JSON 是切批时点快照，落笔前先确认当前文件该行译文与批次快照一致，被前序轮次改过的不覆盖（防回退新译文）；复杂转义行解析用 `rpy_syntax.py` 的 `parse_*` 函数，不用 `.*` 脆弱正则自己拆引号。

## 18. 判据出处与统计回填

封闭标签 `JUDGE_LABELS`（`must/may/keep/false/hold`）、禁令 `BANNED_PRACTICES`、语用维度 `PRAGMATIC_CHECKS` / `PRAGMATIC_QUESTIONS` 的唯一出处都是 `scripts/shared/polish_criteria.py`：`plan_batches.py` 负责注入 prompt，`review_fixes.py` 负责统计归一，改判据只改这一个文件（`polish_criteria.py` 是代码判据表，`test` 里钉住了 key 集合，改结构先跑测试）。

模型交 `judgements.json` 后跑：

```powershell
python scripts/polish/review_fixes.py --audit --pool batch_001.json --fixes fixes_001.json `
  --judgements judgements_001.json --write-state <项目>/.cache/polish/polish_state.json
```

输出四列：**原始候选 / 有效命中 / 拟改 / 保留**（有效命中 = 原始候选 − 误报 − 待核；`--write-state` 是 `batch.counts` 唯一写入口）。注意看**未标 = 有效命中 − 拟改 − 保留 − 说改未改**：未标 > 0 说明 `judgements` 没交全、四列不可信（工具会打 ⚠），补交再算。不带 `judgements` 也能只看改动率。

## 19. 语用专项审稿（**实验性**）

> **实验性，未充分验证**：只在部分已润区试跑过判据，流程覆盖不全。不得替代策略一主线、不得直接全库铺开；正式使用前须先拿一段真实场景实机验证并请用户确认结果。

- **适用场景**：`polish_state.json` 已标 `consumed=true` 的区域里，还剩一批「意思对、标签对、但语气别扭/语用错位」的句子（筛行器抓不到特征词）。按场景块行段圈定范围（如某段 label 对应的 tl 区间），不调用 `plan_batches` 重切全库。
- **账本完全隔离**：单独记 `<项目根>/.cache/polish/pragmatic/prag_state.json`（每条 `no / scope / entries / fixes / rate / fixes_file / applied`），fixes 存 `pragmatic/fixes_prag_NNN.json`（值是裸译文，不带角色前缀与引号）。**绝不回写原账本 `consumed`**；默认只落盘不自动 `apply`，merge 与用户点头后才写回并把 `applied` 置 true。
- **判据与输入**：判据直接用 §12 三问与 §12 七类动作（不另造八维清单摊给模型），输入按场景补场景头（谁和谁、在哪、刚发生什么）+ 说话人代号映射 + 相邻上下文；`reason` 写一句话理由即可。模型动作倾向保守：单批改动率 >30% 视为逐行找茬回退重审，并对改动行跑 `review_fixes.py --audit` 防语义翻转穿门。
- **已知局限**：无规则层召回兜底，只能靠控制样本（§14）和人工抽样估漏检；换轮松紧会波动，延续每 2 批重读判据；只在部分主线验过，不外推到未验分支或其他目标语言。

## 来源（方法经验出处）

- [18 万字游戏对白 AI 辅助翻译流程分享（indienova）](https://indienova.com/indie-game-development/180000-word-game-dialogue-translated-from-chinese-to-english-ai-assisted-completion-in-5-days/)（初稿大改一轮有效、二轮收益递减的经验来源）
- [拆分 Prompt 两轮翻译润色（宝玉）](https://baoyu.io/blog/prompt-engineering/divide-your-prompt-to-mutiple-prompts)
- [LinguaGacha](https://github.com/neavo/LinguaGacha)（部分硬性质规则与词表经验已移植到 `screen_quality.py` / `polish_criteria.py`）
