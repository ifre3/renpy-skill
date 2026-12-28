# linear/ — 剧情线性模式（重工作流）

> 本组是**重工作流，不是顺手单跑一段的小工具**：按 `analyze` 判路线 → 复用/生成 → `lint` 证伪与定稿 → 硬闸验证 → 实机 `trace` 的工序走。设计范式见 [../../references/sandbox_linear_design.md](../../references/sandbox_linear_design.md)，统一安全网见 [../README.md](../README.md)。本文件只留子命令速查与判决口径。

给 Ren'Py 游戏增加 / 修改**线性模式**（按顺序自动串剧情，跳过沙盒地图导航）。

| 命令 | 适用游戏 | 作用 |
|---|---|---|
| `analyze <游戏目录>` | 任意 | 检测线性机制（自带入口优先）、**导航层调度器**、链式路由文件，统计场景候选 |
| `lint <游戏目录> [--chain F] [--table] [--txt PATH] [--json]` | 已有补丁（链式 / 表驱动） | 链式：幽灵 flag / 编号错位 / 日期算术 / 重复块 / 钩子覆盖；表驱动：表项存在性 / 完成 flag 真实性 / 出口覆盖 / 编号回退 / 表外漏排 / **场景内分支漏登记**（落穿进来、或 `call screen` 弹出的屏里 `Jump()` 的目标没写进 `LM_NOREDIRECT`，内容会被静默跳过）；`--txt` 另导出人读的事件排列清单 |
| `add <游戏目录>` | 纯沙盒（实验性参考兜底，冻结扩张） | 生成 `game/zzz_linear_mode.rpy` 骨架；默认优先 AI 按配方直接写最小补丁，用 `add` 时也必须改写定稿表与门控 |
| `modify <游戏目录>` | 自带事件表（实验性参考兜底） | 校验完整性、导出 CSV、`--append-new` 追加遗漏；优先在原事件表最小修 |
| `lm_verify.py <游戏目录> [--patch FILE]` | 表式补丁（`zzz_linear_mode.rpy`） | 四项结构审计：A 表完整性 / B 顺序 hazard（提示，非失败）/ C 外部依赖（硬伤）/ D FF 守卫语义；退出码 0 = A/C/D 通过，1 = 有问题。独立脚本不入门面，直接 `python linear/lm_verify.py` 运行 |
| `lm_save_progress.py <游戏目录> [--last N] [--slots a,b] [--history N] [--json]` | 表式补丁 | **不启动游戏读存档**：按时间列出每个存档的 `lm_last`/`lm_pos`/日历/当前执行节点，标出最远进度，并在最近几个存档位置相同且跨 ≥30 分钟时提示「可能在原地打转」；`--history` 附带最后几句对话。用来定位「玩到哪 / 卡在哪」 |
| `lm_redirect_check.py <游戏目录> [--patch FILE]` | 表式补丁 | 离线验证「跳转接管」语义：把补丁里的 `lm_label_callback` 抽出来在假 renpy 环境执行，断言落穿 / `jump` 收尾都要接回下一场，回滚重放与开局读档入口不误跳，表内互跳记账正常。退出码 0 = 通过 |
| `lm_jump_scan.py <游戏目录> [--patch FILE] [--fan-in N] [--json]` | 表式补丁 | 扫**场景体内的 `jump`**：目标是表内场景、跳过集、纯导航（无台词）或高入度调度中心以外的，都判定为「这条分支会被回调当成场景结束而整段跳过」。补 `lint` 第 8 项够不到的菜单选项 `jump` 与普通 `jump`。退出码 0 = 无可疑，1 = 有可疑/动态出口 |

## 主链与辅助脚本分工（哪些进主流程，哪些按需排查）

**交付前主链**：`analyze` →（有自带线性就复用原链最小修并 `lint --chain`）/（纯沙盒补丁链：AI 定稿表与门控 → 事件排列 TXT + 顺序分析 → `lm_verify.py` → `lm_redirect_check.py` → `lint --table --txt`）→ `trace --report` 实机跑一段。
下面 4 个 `lm_*` 独立脚本不进 CLI 门面：**前两个表式硬闸在表式主链里必跑**；`lm_jump_scan.py` 用于「改表或加场景后查分支被吞」的定点排查，`lm_save_progress.py` 只在排查玩家卡点/原地打转时按需跑，不必每轮都跑。

按**有无回归与用途**分档（别把线索当硬闸）：

| 脚本 | 回归 | 能当硬闸吗 | 已知失效模式 |
|---|---|---|---|
| `lm_verify.py` | `tests/test_lm_tools.py` 锁解析层 + C 项判据 | **A/C/D 可以**（退出码 1 = 硬伤），B 只提示 | 只认表式补丁：链式补丁（`$ if` 逐句判断）解析出 0 条 LM_STORY，会报「表缺标签」；先 `linear analyze` 确认形态再跑 |
| `lm_redirect_check.py` | 同上，含**负例**（`if abnormal: return` 必须被判 FAIL） | **可以**（七项全过 = 接管语义成立） | 靠 `slice_between("def _lm_cur():", "def lm_goto(")` 抽函数体：补丁改了函数名/缩进会直接 `SystemExit`（显式失败，不静默返回 0）；只覆盖表式补丁 |
| `lm_save_progress.py` | 无（要构造真实存档） | **不能**，只当排查线索 | 实验性：存档 pickle 里的类随引擎/游戏变化，遇未知类回退成 `None`，表现为「某节点读不出」而非假数据；只读，判错不破坏内容。进度判定还要人工看最后几句对白 |
| `lm_jump_scan.py` | 无（启发式） | **不能**，只当线索 | 实验性：表外目标靠「纯导航/入度」判，剧情性表外标签与动态出口（`jump expression`）会误报；退出码 1 只代表「有值得看的」 |

> 口径：**有回归的可以卡交付，启发式的只用来定点抽检**——后者写进硬闸等于把误报率
> 变成验收标准。`lm_save_progress` / `lm_jump_scan` 的误报都应在人工确认后
> `feedback add --kind misjudge` 记一条，攒够同类再改判据。

```bash
python renpy-tools-cli.py linear analyze MyGame-1.0-pc
python renpy-tools-cli.py linear lint MyGame-1.0-pc --chain game/linearstuff.rpy
python renpy-tools-cli.py linear lint MyGame-1.0-pc            # 自动识别链式 / 顺序表
python renpy-tools-cli.py linear lint MyGame-1.0-pc --table    # 强制按 LIN_ORDER/LM_STORY 校验
python renpy-tools-cli.py linear lint MyGame-1.0-pc --table --txt 线性模式事件排列.txt   # 顺带导出人读清单（相对路径落游戏根，别写进 game/）
python renpy-tools-cli.py linear add MyGame-1.0-pc --min-says 4
python renpy-tools-cli.py linear modify MyGame-1.0-pc --csv events.csv --append-new
python linear/lm_verify.py MyGame-1.0-pc          # 表式补丁专项审计（独立脚本，不经门面）
python linear/lm_jump_scan.py MyGame-1.0-pc      # 场景体内 jump 会不会被劫持（解谜/QTE 分支漏登记）
python linear/lm_redirect_check.py MyGame-1.0-pc  # 场景演完会不会被接回下一场（jump 收尾）
python linear/lm_save_progress.py MyGame-1.0-pc --history 3   # 存档看进度 / 卡点
```

**事件排列清单（`--txt PATH`）**：只对表驱动补丁有效（链式补丁没有固定顺序表，会打一行 WARN 后跳过）。相对路径按**项目根**解析——清单是交付给人看的，放游戏根（注意：SKILL.md 通用纪律默认过程产物落 `.cache/`，但本 TXT 是用户明确要求的强制交付物，故落游戏根）；写进 `game/` 会被 lint 扫、被 distribute 打包，非 ASCII 名还会报 note。清单四段：结论 / 逐条排列（序号、label、来源行、门控、场景首句、`if day ==` 与回跳提示）/ 门控补偿表 / 静态体检明细。生成靠解析、不靠手抄，所以改表后能直接 diff。

**txt 之后的顺序分析（不是交付终点）**：清单出来后按
[references/sandbox_linear_design.md](../../references/sandbox_linear_design.md) 七 逐条定稿：
依赖图读调度 if/elif 链、累加型 flag 前置先播、跨角色 intro 前移、章节交接补旁白缓冲、
主线不被支线打断；单人/后宫先看原生有无分流 flag，无分流不新增恋爱取舍。回归顺序：
`lm_verify.py` → `lm_redirect_check.py` → `lm_jump_scan.py` → `lint --table --txt` → `trace --report`。

**表式补丁专项审计（`lm_verify.py`）**：LM_STORY 变更后必跑。「C 类必须为 0」是
表式线性补丁的交付前提——场景读的 flag 若写入点全在被线性模式跳过的标签里且无
default/define 初始化，线性模式下恒为初始值，分支失效乃至崩溃；B 类 hazard 只是
人工判定提示（quest 文案变体/出口变体可接受，结论写进补丁 header）；D 类把补丁里的
`_lm_cur`/`_lm_ff_allowed` 提到假 renpy 环境真实执行，抓「过滤式 `all(...)` 恒真」与
回跳回归。方法出处见
[references/sandbox_linear_design.md](../../references/sandbox_linear_design.md) 与补丁
header 的顺序变体说明。

**场景体内 jump 劫持扫描（`lm_jump_scan.py`）**：`lint` 第 8 项盯的是「落穿」和
「screen 里 `Jump()`」，但解谜菜单的选项 `jump`、QTE 失败重试的普通 `jump` 走的是
另一条路——它们同样会触发 label 回调，目标没登记就被当成「上一场演完了」直接甩到
下一场。这条扫描按四个条件筛：目标在表内 / 在 `LM_NOREDIRECT|LIN_NOREDIRECT|LM_SKIP`
里 / 目标无台词（纯导航）/ 领入度 ≥ `--fan-in`（默认 4，时间与日程调度中心）。四条都不
满足才报。改表或加场景后与 `lm_verify.py` 一起跑。

**`abnormal` 不能当「这不是场景结束」用（`lm_redirect_check.py`）**：Ren'Py 的
`Jump.execute` 会把 `context.abnormal` 置 True，所以 label 回调里的 `abnormal` 对
**所有 jump 都是 True**，只有落穿才是 False。补丁若写 `if abnormal: return`，凡是
「场景用 `jump <导航标签>` 收尾」的地方都不会被接管 —— 玩家演完一场就掉进沙盒地图，
表现成「线性模式时好时坏、某个场景之后突然开始自由漫游」。正确口径：`abnormal` 只拦
① `renpy.game.after_rollback`（回滚后的重放）② `lm_last` 不在表内（开局 / 读档 /
主菜单入口）；表内标签的记账必须放在 `abnormal` 判断**之前**，否则「场景 A jump 场景
B」时 lm_last 停在 A，B 收尾会退回去重播 A 的下一场（兄弟场景如 con1 -> con3）。
`lm_redirect_check.py` 把这七种入口钉成断言，改回调后先跑它。

**补丁自己定义的标签（时间过渡旁白）**：`lint --table` 与 `lm_jump_scan.py` 都靠
`parse_game` 收集标签，而 `parse_game` 会跳过 `zzz_linear_mode` 补丁文件本身——补丁里
`label lm_time_*:` 这类标签因此会被误报「表项不存在 / 缺标签」。两处都已把补丁里的
`label` 纳入存在性判定（lint 复用 `chain_labels`，scan 另建 `patch_labels` 并跳过其
body 扫描），误报口径：**表项不在源码里 ≠ 表项不存在，先看补丁自己有没有定义**。

**过渡旁白标签的约定**：线性模式跳掉日程循环后，场景之间少了「过了一天／到了傍晚」
的落点。补法是在表里插只播旁白的标签（`lm_time_*` / `lm_day_between_dreams`），三条硬
约束：① 只播旁白，不写剧情 flag、不动 `totaldays`/`day`（日历仍由 `LM_GATES` 补偿），
否则会改到门控；② 标签本身放进 `LM_STORY`，存档停在过渡上也落在正确位置；③ 出口必须
是「跳到表里下一条」（统一函数 `lm_leave_transition()`）——顶层 `return` 在没有 call
栈时会被引擎当成「游戏结束」直接回主菜单。补丁新增的英文旁白要给简中译文时，`translate`
的 id = `label + "_" + md5(encode_say_string(what) + "\r\n")[:8]`（每句 say 单独一组）；
生成后以 `lint` 里「schinese translation contains N dialogue blocks」是否等于源块数为
命中判据。

**路线判断**：`analyze` 若报「导航层调度器」（`daypassage`/`weekdaylunch`/`go*` 带
if→jump 链），说明作者已有事件真相源，应**接管导航层复用**（见
[references/sandbox_linear_design.md](../../references/sandbox_linear_design.md) 三·六），
不要手抄上百块调用链——FriendshipClub 0.18 的 152 块 AI 链就是反面样本（5 处编号错位、
17 处日期漂移、1 个幽灵 flag、1 组重复块）。

`add` 只新增 `game/zzz_linear_mode.rpy`，**不改原脚本，删除即还原**。

**实验性**：生成的 `LM_STORY` / `LM_GATES` 是自动推导的骨架，剧情性表外标签与
状态补偿仍需人工定稿。`add` 检测到游戏已有线性机制（`game_mode`/`gamemode`/
`gamemodelinear`/`label linear*` 含 `lineareventlist`/`jump linear*`/事件表等）时会
拒绝生成并列出证据，并在提示里禁止「改名停用原链后另写一份」，确需叠加补丁用
`--force`。

**这套工具达不到「保证能跑通」的目标（重要）**：表式线性补丁是**启发式改造**，
审计只能证伪、不能证实——A/B/C/D 全绿、`lint` ERROR 0、Ren'Py lint 干净的补丁照样
会在某一场景之后把玩家扔回沙盒地图。所以对外一律按**实验性功能**描述，交付口径是
「需实机跑通一段再交付」，不是「审计通过就能用」。已知的失效模式（都是 AfterDark
实际踩过的）:

| 失效模式 | 表现 | 看什么 |
|---|---|---|
| `abnormal` 守卫拦掉 jump 收尾 | 演完某场就掉回地图，其他场正常（看起来「时好时坏」） | `lm_redirect_check.py` |
| 场景内分支没登记 | 解谜/QTE/菜单分支整段静默跳过 | `lm_jump_scan.py` |
| 读到未写的 flag | 分支走错、任务文案错位、甚至崩 | `lm_verify.py` B/C 类 |
| 日历只补不推 | `totaldays` 冲到 30 后冻住，台词里的星期对不上 | 人工（`lm_save_progress.py` 看 d 值） |
| 排序依赖人工判断 | 顺序看着能跑但叙事倒置（先拿到道具后看到来源） | 事件 txt 逐条过一遍 |
| 改表后旧存档错位 | `lm_pos` 是下标，重排后指向不同场景 | 按 label 名存 `lm_last`，重排后读档核对 |

进度与卡点不要靠猜：`lm_save_progress.py` 直接读存档，一条命令看「最远到哪、最近几
次是不是原地打转、最后几句对话是什么」。

**自带入口优先**：`analyze` 一旦报「检测到已内置线性机制」，结论固定为「用游戏内
Linear 入口」，链/表只作附带信息；原链有缺陷用 `lint` 定位后在原文件最小修复。
链文件按「单 label 内 ≥5 块且占全文 ≥60%」识别，散块（如 `IrisEvents` 2/4）不再误报。
2026-12 教训：把自带 `linearstuff.rpy` 改名 `.bak`、换队列表补丁属于乱改，恢复成本
远高于一行编号修复。已知边界与手动干预方式见 [../../references/tools_boundaries.md](../../references/tools_boundaries.md)。
