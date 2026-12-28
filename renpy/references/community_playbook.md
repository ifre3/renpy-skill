# community_playbook — 社区经验学习台账（保持不脱节）

> 用途：把 Ren'Py 社区已验证的经验沉淀成可复查的记录，并定义「何时去社区学什么、
> 怎么验证、怎么入账」。skill 每次吸收社区知识后在此追加，并在 `git log`/`docs/` 维护记录里留痕。
> 与 [sandbox_linear_design.md](sandbox_linear_design.md) 的关系：本文件管**来源与更新机制**，
> 那篇管**已沉淀的设计知识本体**。

## 一、渠道清单（学什么 → 去哪学）

| 渠道 | 学什么 | 频率 |
|------|--------|------|
| Lemma Soft Forums（lemmasoft.renai.us） | 引擎机制答疑、沙盒/事件/时间系统经典帖（t=46258 沙盒事件判定、t=563074 迷你沙盒主循环） | 引擎大版本发布后 / 遇到机制疑问 |
| F95zone（pizzagonemad 等镜像） | mod 实测 bug 清单（LiL Linear Mode Mod 评论区 = 线性化避坑实录）、双模式玩家反馈、汉化/解锁工具生态 | 做线性化/追踪器/解锁前 |
| itch.io devlog + 评论区 | 官方设计决策（Lost in You 双模式原则、Destined Dreams 沙盒重构全过程） | 设计功能时 |
| itch.io 模板/资产市场 | 现成系统封装（Shark303 Sandbox Starter Kit：时间/NPC 调度/关系/手机 UI） | 评估「别人怎么封装」时 |
| Ren'Py 官方文档 / CHANGELOG / GitHub | 引擎能力边界与 8.x 新特性（如 SL2、新的持久化行为） | 每次 8.x 更新发布后 |
| VNDB / vndb 引擎标签 | 用 Ren'Py 的发行版分布（验证某做法是否普遍） | 低频 |

### 一·补、快速找同类工具 / skill 的信息源（2026-12-27 实测可用性）

> 原则：**先搜后写，只读候选文档/元数据，不急着 clone 或安装**。Ren'Py 属于小众垂直领域，通用语义技能商店效果差，优先下面实测能出结果的渠道。

| 渠道 | 命令 / 用法 | 2026-12-27 实测结果与适用场景 |
|------|-------------|------------------------------|
| WorkBuddy 内置技能/插件市场 | `search_and_install_skills(action='search')`；`search_plugins(type='connector')` | 搜 `Ren'Py`/`游戏翻译`/`AiNiee` 均 **0 个相关结果**（连接器返回无关金融/设计类）。通用办公/编程技能可先查，Ren'Py 垂直领域别指望它 |
| **skills.sh 公开搜索 API（首选）** | `https://www.skills.sh/api/search?q=renpy&limit=8` | **直接可用、JSON 返回**（含 `source` 仓库、`installs` 安装量），一搜就拿到 `ly1ng114/renpy-localization-skill`、`banjtheman/renpy_mcp_server` 等真实同类 skill |
| **GitHub 仓库/代码搜索 + WebSearch（找工具首选）** | `https://api.github.com/search/repositories?q=renpy+localization&sort=updated` 或 WebSearch `RenPy translation skill github`；命中后用 `/repos/<owner>/<repo>` 与 `/git/trees/<branch>?recursive=1` 只读看 star、license、pushed_at 和文件清单 | **找开源工具与 skill 最准、元数据最全**；先看许可证（无 license 的仓库只读思路、不抄代码）与最近提交日期，再决定要不要细读 README |
| skillmd / cultofclaude / claudepluginhub 聚合站 | WebSearch 带 `site:skillmd.com renpy` 或直接搜关键词 | 不 clone 仓库就能在线预览 `SKILL.md` 全文与目录结构（如能看到 `neavo/renpy` 的完整方法论）；适合 2 分钟判断值不值得借鉴 |
| 本机 `find-skills` 技能里的其他注册表 | `D:\workplace\常用skill\find-skills\SKILL.md` 列了 SkillHub / SkillsMP / ClawHub / skill-cn | **对 `renpy` 实测表现差**：SkillHub 语义搜索回退成热榜（电子印章、防骗等无关结果）；SkillsMP 裸 urllib 请求返回 403；ClawHub 与 skill-cn `count=0`。只有找不到时才换英文泛词再试它们 |
| **本机已有 skill 目录（防重复造轮子）** | `D:\workplace\renpy-8.5.3-sdk\skills\`（`renpy-development-skill-cn-master`、`renpy-translate`、`renpy-text2script`、`renpy-reply`）；`C:\Users\Administrator\.workbuddy\skills\`（`renpy-linear-gate`、`vndb-dataset-pipeline`、`github-reuse` 等） | **本机已经躺着同类资产**：`renpy-translate` 来自 `libudu/renpy-skills`（纯提示词翻译 + `翻译结果.md` 术语记忆）；`renpy-linear-gate` 与本仓库 `linear lint` 场景重叠；找轮子前先 `ls` 这些目录。另有 `D:\workplace\renpy++`（本地旧 GUI 工具项目）和 `github-reuse` 技能（专管 GitHub 找轮子→审许可证→验证适配流程） |

#### 速览 GitHub 众多项目与源码：本机可用工具链（2026-12-27 实测）

| 工具 / 服务 | 本机实测 | 适合做什么 |
|---|---|---|
| **GitHub REST API + Python urllib（当前唯一稳定通道）** | `/search/repositories`、`/repos/{owner}/{repo}`、`/git/trees/{branch}?recursive=1`、`/contents/{path}` 全通（无需 token，匿名 60 次/小时；search 另有 10 次/分限流） | **一次拉回几十个候选的 star/许可证/最近提交，再用递归目录树压缩成一张表定位实现文件**；目录树看 `truncated` 字段，读文件优先 `contents` 接口解 base64（`raw.githubusercontent.com` 被挡时的兜底） |
| `gh` CLI | **当前环境未安装**（常见安装路径均无）；`github-reuse` 技能里 2026-09 环境记录有 gh 2.96.0 且 `gh search code` 可用，环境不同 | 若装了 `gh` 且已登录，`gh search repos` / `gh search code` / `gh api --jq` 是最顺手的一行式入口；无 token 时 GitHub 的 `/search/code` 返回 401，所以 `gh search code` 需登录 |
| grep.app | `https://grep.app/api/search?q=...` 被 Vercel Security Checkpoint 挡（返回 HTML 校验页） | 跨仓库搜代码思路不错，但当前网络不可用 |
| DeepWiki | 直连 `deepwiki.com` 返回 429；WebFetch 只能拿到 JS 导航壳 | 暂不作为稳定证据源 |
| 本机 `codegraph` 技能 | 已安装（`D:\workplace\常用skill\编程\codegraph`） | 适合**单个已 clone 仓库**的结构/符号/热点速览，不是跨仓库发现工具 |

**现成速览配方（不用写新脚本，Python 内联跑一次即可）**：
1. `/search/repositories?q=<能力> in:name,description&sort=stars&per_page=15`（**不要用 `in:readme`**，会被 awesome 列表污染；可跑 2–3 个近义.query 合并去重）。
2. 对前 10–14 个候选拉取 `/git/trees/{default_branch}?recursive=1`，按 `SKILL.md|PLAYBOOK|coverage|glossary|patch|save|font|audit|extract` 等关键词过滤关键文件，打印「★ / 许可证 / pushed_at / 文件数 / 关键文件」一张表。
3. 只对表里 2–4 个高信号仓库读 `README.md` 与 1–2 个核心文档/函数骨架（`/contents/{path}` 解 base64），**把思路记成文档配方，不整包 clone、不复制受限源码**。

**本次搜到的同类开源 skill 及可借鉴点（只借思路与 MIT 配方，不整包引入）**：

| 项目 | 许可证 / 热度（2026-12-27） | 值得借鉴的思路（需用才读对应 reference，不预写脚本） |
|------|----------------------------|------------------------------------------------------|
| `Waiyakorn1879/for-the-plot` | MIT，~11★，2026-12 仍活跃 | 纯 stdlib 小脚本 + 文档配方路线；`game/<lang>_patch/` 即插即用补丁目录（游戏更新后按英文原文键仍可命中、无需 SDK、卸载=删目录，契合非破坏交付）；`custom-subsystems.md` 专查手机消息/成就/数据表等提取盲区（对应本 skill `tlcoverage`/`payloadscan`）；按角色建立语气档案（speaker profile） |
| `S0ra233/Game-translation-skill` | MIT，~4★，2026-12 活跃 | 多引擎统一后端 + read-back 验证思路；Ren'Py 部分在 `game_translation/engines/renpy/`，只作交叉核对参考，**不引入它的多引擎框架** |
| `ly1ng114/renpy-localization-skill` | **无 LICENSE（默认保留所有权利）**，~0★ | 仅可读 `SKILL.md`/文档参考思路：动态/持久化字符串审计、存档兼容性（改 label/变量名会导致旧存档失效，这点可写进交付提醒）；**禁止复制其脚本代码** |
| `banjtheman/renpy_mcp_server` | MIT，71★，作者已发布 Skill 版并附 `docs/MIGRATING_TO_SKILL.md` | **社区实证「MCP 重服务 → 轻 skill 直接改 `.rpy` + 小 helper」是降维护方向**：其迁移文档明确 skill 不再需要常驻 MCP server，AI 直接编辑工作区 `.rpy`、用 helper 跑 lint/build，与本 skill「少维护、薄工具」方向一致 |

## 二、已验证经验账（按入库时间倒序）

> 每条约格式：经验 — 来源 — 验证方式 — 入库日期。
> 「验证方式」分三级：源码核实（读了实际脚本/源码）/ 作者原话（开发者直接声明）/
> 玩家实测（多人复现的 bug 或反馈）。引用必须可追溯，写进文档时保留来源 URL。

### 2026-10-26 批次（首批入库）

1. **双模式设计原则**（linear 全剧情、sandbox 自由+可重复/奖励；设置可随时切换；
   linear 更受欢迎）— Lost in You 作者 atrX 在 itch 评论区原话 — 作者原话 —
   https://atrx.itch.io/lost-in-you/comments?before=136
2. **线性链实现模板**（`label linear` + `renpy.set_return_stack([])` + 按完成 flag
   依次 call + 手动 `$ week = N` + "{i}Days pass...{/i}"）— Dissonance 0.14
   `game/linear.rpy` — 源码核实 — 本机已解包发行版
3. **线性化 bug 预警清单**（乱序触发、day 计数缺失 softlock、flag 漏设重复播放、
   好感门控需补偿、双模式切换状态错乱）— LiL Linear Mode Mod v0.3.1 评论区玩家实测 —
   玩家实测 — https://pizzagonemad.com/threads/lessons-in-love-linear-mode-mod-v0-3-1-crustlord12.215252/
4. **flag 命名规律**（「99% 场景 label 名 == 完成变量名」，可自动化枚举事件）— LiL
   mod 作者 crustlord12 评论区说明 — 作者原话 — 同上 URL
5. **沙盒主循环模式**（`call screen` → 按钮 SetVariable location + Return →
   `call expression "label_"+location` → jump 回循环）— Lemma Soft t=563074
   迷你沙盒示例 — 帖内代码 — https://lemmasoft.renai.us/forums/viewtopic.php?p=563074
6. **事件可玩性判断**（维护 available missions 列表；python 函数/类封装判定，避免
   散落 if/elif）— Lemma Soft t=46258 经典帖 — 帖内讨论 —
   https://lemmasoft.renai.us/forums/viewtopic.php?t=46258
7. **时间状态机封装**（`next_time() / new_day() / do_pass_time()` + 地图 token +
   NPC 调度 + 手机 UI 的完整沙盒模板）— Shark303 Sandbox & Life-Sim Starter Kit —
   模板文档 — https://shark303-studio.itch.io/renpy-sandbox-life-sim-starter-kit
8. **沙盒提示/追踪是玩家公认需求**（Holiday Island FAQ：无攻略、靠手机 hint + mod；
   LiL 需要线性 mod 因沙盒主线难挖）— Holiday Island 官方 FAQ PDF + LiL mod 简介 —
   作者原话/官方文档 — https://attachments.f95zone.com/2019/02/259496_Holiday_Island_Guide_FAQ_0.1.4.2.pdf
9. **翻译工具会破坏 renpy 脚本变量（社区已知 bug）**：AiNiee 7.1.1 专门修复
   「renpy 翻译后变量消失」；同步改进 renpy 人名剔除方法 — AiNiee 更新日志（3DM 转载）—
   作者原话 — https://github.com/NEKOparapa/AiNiee
10. **MTool 分句切割损害翻译质量（第三方文档实锤）**：LinguaGacha 项目文档记录
    MTool 把文本按分句/碎片导出影响译文连贯性，AiNiee 为此提供 MTool Optimizer
    长句重组；对照：skill 的润色管线本就「不截断长句、连续剧本块」 — RuneTranslate
    对比页 — 第三方文档 — https://runetranslate.com/es/compare/mtool
11. **unrpyc 双分支维护与混淆边界**：master(v2, Py3, Ren'Py 8) / legacy(v1, Py2,
    Ren'Py 6-7)；作者明确不参与混淆军备竞赛（deobfuscation 仅基础框架，专游戏
    混淆不接 feature）— unrpyc README — 源码核实 —
    https://github.com/CensoredUsername/unrpyc
12. **社区工具生态持续活跃（2026 年下半年实测）**：AiNiee 6.4k★ 2026-10-26 更新、
    MTool 2026-10-22 发版（Ren'Py 支持插件 336MB）、RenpyThief v6.7.11 2026-10-04、
    rpycdec 0.2.0 2026-09-20、unrpyc-pure(npm, JS) 1.1.0 2026-03 —
    各发布页核实 — 发行页核实 — 见下节「工具生态地图」

## 三、更新机制（怎么保持不脱节）

- **触发时机**：① 用户问「社区怎么做 X」且当前无沉淀；② 引擎 8.x 新版本发布；
  ③ 要实现的机制存在已知社区先例（线性化/追踪器/沙盒重构/双模式）；④ 本机拿到新的
  解包发行版（Dissonance/AfterDark 这类）且脚本可读。
- **学习流程**：按渠道清单检索 → 优先找能读源码的（发行版脚本 > 帖内代码 > 二手描述）
  → 提取可验证事实 → 标注「源码核实/作者原话/玩家实测」→ 写入本台账 +
  需要的 references → 挂 references/README.md 对应分类（新意图类别才动 SKILL.md 场景路由）→ 跑 `scripts/tests` 回归（变更历史交给 `git log`，不再手写台账）。
- **验证纪律**：能读源码的不引二手；引用附来源 URL；入库日期必填；玩家实测类结论
  写「多人复现」而非「普遍现象」。
- **定期复查**：每次 Ren'Py 8.x 发布后，抽查本台账与 renpy_gotchas.md 是否仍成立
  （引擎行为可能变）；社区经验若被新版本推翻，在台账原条目上标注「已过期 + 日期」，
  不静默删除。

## 四、社区工具生态地图（2026-10-26 调查）

> 用途：知道社区有什么、何时用它们而不是 skill、以及 skill 的对应关系。
> 「选谁」的判据：**AI 无人值守全链路 → skill；人类玩家点 GUI/跨引擎/实时翻译 →
> 社区工具；反编译/逆向 → 社区标准工具（skill 只作兜底）**。

> **分层（2026-10-26 用户澄清）**：社区资产分两类，别混为一谈——
> ① **大工具**（AiNiee/MTool/unrpyc 这类面向人的成品软件，见下表）；
> ② **个人脚本 + 社区经验**（Lemma Soft 帖内脚本、Starter Kit 模板、玩家 mod、
>   开发者 devlog 经验、命名规律/bug 清单这类知识）——后者是 skill 的**上游信号源**：
>   个人脚本无需测试因为一次性使用，skill 的价值是把它们**验证 → 沉淀 → 变成可重复
>   工具**；对 skill 而言②的优先级高于①（①多是人用 GUI，AI 驱动不了）。

| 工具 | 形态 | 定位 | 维护状态 | 与 skill 的关系 |
|------|------|------|----------|----------------|
| unrpyc（CensoredUsername） | CLI（Py3/Py2 双分支） | .rpyc 反编译标准（含反混淆与 -t 高级参数） | 活跃（2026-07 文档更新） | skill 首选仓库外 `renpy-script-decompile` 技能或本机已装 unrpyc；内置 `unrpyc.py` 自 2026-12-27 改为**不下载**的本地子进程薄桥接（2026-12-27 核查） |
| rpycdec（cnfatal） | PyPI 包 | .rpyc/.rpymc 反编译、RPA/APK、存档 JSON、翻译提取 | 0.2.0（2026-09-20，MIT） | 解包/反编译/存档首选外部黑盒（`pipx` 隔离装，附假 renpy/store 包）；#15 作者回复 v0.2.0 已修，extract-translate 有 Open #16 慎作模板源；**主分支子命令已改为 `rpyc decompile` 等，与 PyPI 0.2.0 不同，先 `--help`**（2026-12-27 核查） |
| LinguaGacha（neavo） | 桌面 app + 官方无人值守 CLI（`cli.exe translate` / `run`） | 翻译特化 AGENT；原生直读完整 RenPy 目录、自动附字体、可交独立 `tl` 包或覆盖式包 | v0.155.0（2026-12-25） | **源码保留所有权利、禁止集成/修改/分发/二次开发** → 只准用户自装后当外部黑盒命令调用，禁 vendor/仿写；发布译作须显著署名；CLI 默认选第一项（覆盖式包）且准备阶段会改输入目录，须跑副本或用 `run -p` 明确指定独立 tl 包；验收看 rc=0 + `finished.status="done"`（[README](https://github.com/neavo/LinguaGacha) · [CLIMode](https://github.com/neavo/LinguaGacha/wiki/CLIMode) · [RenPy 指南](https://github.com/neavo/LinguaGacha/wiki/BestPracticeForRenPy)，2026-12-27 核查） |
| unrpyc-pure（asakura-minami） | npm / 浏览器 | 反编译 + 生成翻译模板 + 解 rpa | 2026-03（1.1.0） | 跨语言参考；`--gen-translate text chinese` 思路与 skill translate 同构 |
| AiNiee（NEKOparapa） | GUI，6.4k★ | AI 翻译全流程（术语表/思维链/润色/增量） | 2026-10-26 仍在更新（7.x） | 术语表三栏格式（原文\|译文\|备注）已对齐；**其「renpy 变量消失」修复是 skill tl_check 可借鉴的检查维度** |
| AiNiee-Next（ShadowLoveElysia） | TUI/CLI，文件夹监听全自动 | 系列作品增量术语 + 防剧透术语注入 | 2026-05 | 与 skill「AI 无人工补位」同思路的社区实现 |
| MTool | GUI（付费订阅），跨 18 引擎 | 实时翻译/注入 + 变量编辑器 | 2026-10-22 发版（Ren'Py 插件先行版 336MB） | 玩家向；分句切割损害质量（LinguaGacha 文档），skill 润色管线不截断长句即针对同类问题 |
| RenpyThief / LunaTranslator / GalTransl / Sakura | GUI | OCR/注入式实时翻译、补丁制作、VN 专用 LLM | 均活跃（2026-09/10） | 外挂汉化生态，与内嵌补丁流程互补 |
| Ren'Py 官方（SDK） | CLI + Launcher | lint / translate / 打包 / Automated Testing（8.5 起）；8.6 起 SDL3、测试跑完即退 | 8.6.2（2026-11） | skill 的 lint/打包/翻译导出走官方能力；8.5↔8.6 行为差异与版本对锁见 [sdk_config.md](sdk_config.md) |
| GenPy（genpy.org，闭源商业） | GUI（云端 + 桌面，免费档 + 付费额度） | 一体化 VN 创作工作室：故事视图/演出编辑器/屏幕编辑器/插件/项目校验/导出 | 官网 2026 GenPy 3（活跃） | **人类向 GUI，无 CLI/API 文档 → AI 驱动不了，不纳入 skill 工具链**；产出即标准 Ren'Py 项目（`.genpy` 只是编辑器元数据可忽略）→ 用户拿它做的项目，汉化/质检/打包流程直接可用。未实测 |
