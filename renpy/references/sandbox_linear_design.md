# sandbox_linear_design — 沙盒与线性模式：架构范式与社区验证经验

> 场景：写或改带自由探索（沙盒）/ 主线自动推进（线性）的 Ren'Py 游戏。下文 `renpy-tools-cli.py` 即 `scripts/renpy-tools-cli.py`。
> 社区经验来源与更新台账见 [community_playbook.md](community_playbook.md)；线性工具细则见 `scripts/linear/README.md`。

## 必要提示（先看这 12 条，正常干活按路由查对应节即可）

1. **自带线性绝不另写一份**：`linear analyze` 报「已内置线性机制」（`gamemode*` 变量、`label linear*`、`jump linear*`、事件表、模式菜单）→ 直接用自带入口，**不改名停用原链、不叠补丁、不加 `--force` 绕过**；原链有问题先 `linear lint` 再在原文件最小修。哪怕原链是前人 AI 写的半成品，只要它是当前实际入口就原地修（§零）。
2. **先跑 analyze 再选路线**：有导航层调度器（`daypassage`/`weekdaylunch`/`go*` 的 `if → jump` 链）→ **默认三·六「导航层接管」**；调度器只覆盖部分主线、角色事件散落地点标签 → 才考虑三·七「表驱动」；完全无调度器纯沙盒 → `linear add`。作者本人维护源码才用 §三 call 链模板。
3. **选项保留，不用回调自动点菜单**：剧情内 `menu` 让 play 家自己选；别用 mode_callbacks 自动选破坏分支。循环解谜菜单必须原样可玩，不伪造「全自动跳过」。
4. **完成记账打在出口不打在入口**：入口只记当前项，出口才记完成（`lin_done` / 完成 flag），否则玩家中途存档退出后该段剧情被永久跳过。事件 flag 尽量用作者原 flag，不建镜像 flag。
5. **`config.label_callbacks` 两个致命点**：① 在 `default` 变量生效前就触发（splashscreen/_errorhandling），回调首行先 `if getattr(store, "...", None) is None: return`；② `JumpException` 必须原样抛回，吞掉它 `renpy.jump` 静默失效。
6. **场景内分支三条入口全登记进跳过集**（`LM_NOREDIRECT`）：脚本 `jump`、**label 落穿**（上段无 `jump/return` 直接落到下标签）、**screen 动作**（按钮 `Jump("retry")` 等）——漏一条就会演到一半被拉去下一场。循环标签进顺序表，失败重试标签进跳过集。
7. **日期与状态只有一处写入口**：用单一 `lin_advance` 推 `totaldays`/`day`，星期贴图交给作者原标签；不手抄 150 个 `if` 链、不每块 `show monday`。
8. **玩家构建与调试构建分开**：正式交付关调试浮层/目录/FF（如 `LM_DEV_UI=False`），**关掉开关 UI 时必须把自动推进默认打开**（如 `lm_auto = True`）；设置逃生口做在游戏自带的 preferences 界面里（单选 + `selected` 高亮），**别指望控制台**（发行版常 `developer=False`）。
9. **数值补偿替代攒数值**：跳过日常后好感冻结 → 在门控前用补偿表一次性补到阈值；纯攒数值小事件不进表，门控事件本身和顺带给好感的剧情照常排。
10. **累加型剧情 flag 不可预置**：只补数值（好感/天数），不伪造剧情完成 flag；跨角色前置 intro 先排。
11. **`lint` 全绿只证伪，`trace` 实跑才作证**：交付前必跑 `linear lint --table` + `lm_verify` / `lm_jump_scan` + 游戏自带 lint，并跑一次 `linear trace` 实跑主线看 `--report`（重点：`totaldays` 回退、顺序颠倒、重播、表外剧情）。
12. **交付两份东西**：补丁 `.rpy`（放 `game/`，删即还原）+ 事件排列 `<游戏根>/线性模式事件排列.txt`（交付物，**不进 `game/` 也不进 `.cache/`**；从补丁解析生成，表变就重生成）。过程产物落 `.cache/`。

> **场景 → 章节反查**（只读你当前环节那节）：

| 你要做什么 | 读哪一节 |
|---|---|
| 先判该不该动（是否自带线性） | 零、铁律 |
| 沙盒/线性关系与共识 | 一 |
| 沙盒事件分层结构 | 二 |
| 作者自用 call 链模板 | 三（第三方别照抄，用三·六） |
| 保留选项、只跳过沙盒重复刷 | 三·五 半自动线性 |
| 给第三方沙盒游戏加线性（默认路线） | 三·六 导航层接管 |
| 表驱动落地 / 场景内分支入口 | 三·七、三·七·一 |
| 玩家构建 vs 调试构建 / 解谜 QTE | 三·七·二、三·七·三 |
| 实跑对照 / trace | 三·八 |
| 事件追踪器 / 提示系统 | 五 |
| 从判断路线到交付的总顺序 | 六 |
| 有事件排列 txt 之后怎么定稿 | 七（7.1–7.5） |
| 社区踩过的坑对照表 | 八 |

## 零、铁律：游戏自带线性模式时，不许「另写一份」

判据（任一命中即视为自带）：`gamemode*` 变量 default/赋值、`label linear*:`、`jump linear*`（含 `jump lineareventlist`）、`get_event_list` 事件表、开局或设置模式菜单。`linear analyze` 会把这些列在「检测到已内置线性机制」下。

命中后的正确做法：
- 直接用游戏内入口，不叠加补丁（`linear add` 会拒绝，别加 `--force` 绕过）。
- **不把原链改名停用**（如 `linearstuff.rpy` → `.bak`）再写一份替身顶上。
- 原链有问题先 `linear lint <游戏>` 定位，再在原文件里最小修复（改错 flag 名、补出口跳转），改完复跑 lint。

**反面教训（FriendshipClub 0.18）**：原链由 `gamemod2` + 170 处 `jump lineareventlist` 驱动，被人改名 `.bak` 换成队列表补丁，实际只需改一行错位 flag（`mainevent66flag`→`mainevent67flag`）。最后恢复成本远高于原地一行修复。

## 一、两种模式的社区共识

- **Linear 模式**：按序自动播主线，砍掉沙盒里刷属性/解锁用的可重复场景；多数玩家首选。
- **Sandbox 模式**：地图探索，事件按 时间 × 地点 × 条件 触发；保留可重复与奖励场景。
- **双模式共存**：开局菜单二选一 + 设置里可切换（或内容未做完时默认线性并隐藏沙盒入口）。两边完成 flag 互认，切回沙盒状态不错乱。

## 二、沙盒范式

典型分层：`时间状态机 → 地图层 screen → 地点层 screen → 调度 label → 事件 label`

1. **时间状态机**：`day` × 时段（拆成 `*_screen` 文件）+ 累计 `totaldays`，推进走 `pass_time()/next_day()`；以游戏实际拆分的 screen 文件为准。
2. **地图/地点层**：按钮对象（如 `Jump("...")`）注册跳转；未解锁地点提示不可用，解锁条件挂在故事 flag 上。
3. **调度 label**：角色入口 label 内是 `if/elif` 条件链（判剧情 flag、好感、时间），`else` 兜底。

**关键规律**：调度 label 的 if/elif 链就是**现成的事件依赖图**——做事件排序和追踪器从这里读，不要另造条件表。

## 三、线性模式实现模板（作者自用 call 链）

> **只给作者自己在主源码里维护用**；给第三方游戏打线性补丁默认看「三·六」，不要照抄这套手写链。

最小骨架：

```renpy
default gamemode = "sandbox"
# 开局/设置菜单选 Linear → $ gamemode = "linear" → jump linear

label linear:
    $ renpy.set_return_stack([])        # 清返回栈，防事件 return 回错处
    if pro_complete == False:  call linear_pro
    if ch1_complete == False:  call linear_ch1
    jump linear_end

label linear_pro:
    if day_one == False:
        call day_one
        $ week = 1                     # 链内手动推进日期，最易漂移的地方
    return
```

要点：完成设 flag 以跳过已播；日期由链手动赋值（节点一多必算术漂移）；数值型门控需补偿；补丁落地用独立 `zzz_linear_mode.rpy`（由 `linear add` 生成，不改原脚本，删即还原）。

## 三·五、半自动线性范式（选项保留、沙盒跳过）

原则一句话：**选项与分支保留，沙盒机制跳过**。
- 保留剧情 `menu`/分支/QTE 判定；跳过地图、时段推进、睡眠过渡等导航标签。
- 形态：label 回调（或 `label_overrides`）在剧情标签播完跳向导航标签时拦截并跳下一个剧情标签。剧情 `menu` 在已进表内，回调不干预，玩家选完继续自动播。

**好感/数值事件取舍**：不排纯攒数值小事件（拖长流程还添 flag 漂移源）；必排好感门控剧情本身（门前用 `LM_GATES` 补到阈值）；顺带给好感的剧情照常排。判据：排它是为了「达标」还是「看剧情」？达标就改补数值，看剧情就保留。

**工具护栏与校验**：
- `linear analyze` 检测：自带线性机制（结论固定优先自带入口）、导航层调度器（`if→jump` 链）、链式路由文件（单 label ≥5 块且占全文 ≥60% 才算链）、后置手写链。
- `linear lint` 查：幽灵门控 flag（判了从不置 True）、flag↔label 编号错位、天数增量与星期不一致、重复块、目标标签不存在/多跳内不置位、入口无返回钩子、表外剧情漏覆盖。**动链前后都跑**（自带链也跑）。

**路线对比**：

| 路线 | 选项/分支 | 顺序来源 | 适用与代价 |
|------|-----------|----------|------------|
| 全自动 | 事件内 menu 保留，忽略触发条件 | 手排链 | 只想纯看剧情的作品；日期/门控需手调 |
| call 链（§三） | 场景内保留 | 手写 call 链 | 作者自用；手维护日期成本高 |
| **导航层接管（§三·六，第三方默认）** | **剧情 menu 保留玩家选** | **复用作者调度器 if 链** | **有原生调度器的第三方游戏；最稳** |
| **表驱动（§三·七）** | **跟随场景** | **显式顺序表 + 播完记账** | **无自带入口、调度器覆盖不全时** |
| 后置手写大链（反面） | 跟随场景 | 上百块手写 if + 镜像 flag | 编号错位/日期漂移/幽灵 flag 高发 |

即便某个线性文件（如 `linearstuff.rpy`）疑似前人外挂补丁，**只要它当前是玩家实际走的 Linear 入口**，就在原文件里修，不改名替换（§零）。

## 三·六、导航层接管范式（第三方改线性的默认路线）

**问题**：游戏已有调度器（按 `day` 分发 + `if flag` 跳事件），再写平行链就有两个真相源，顺序、日期、门控必然漂移。

**做法**：不碰事件脚本，在导航层接管循环：

```renpy
# game/zzz_linear_mode.rpy —— 单文件补丁，删除即还原
init python:
    LIN_NAV = {"daypassage", "daystart", "dayending", "weekdaylunch",
               "weekendmorn", "weekendeve", "goweds", "gothur", "gofri", "gosat", "gosun"}
    config.label_overrides.update({n: "lin_step" for n in LIN_NAV})
    # lin_advance(n) 内统一：store.totaldays += n；按游戏 day 编码推进 store.day；调门控补偿表

label lin_step:
    $ lin_advance(1)
    jump daypassage          # 复用作者分发与事件 if 链
```

要点：
1. 顺序来自作者调度器；调节奏只改 `lin_advance` 步长/门控，不复制 `if` 链。
2. 日期只从 `lin_advance` 一处写；星期贴图交给作者 `go*` 标签，补丁里不 `show`。
3. 完成 flag 由事件自己置，不维护镜像 flag。
4. 旧链文件若存在（如 `linearstuff.rpy`），让它的开关变量保持 False，让旧钩子全部休眠，不用改几十个事件文件。
5. `config.label_overrides` 在 Ren'Py 8.x 可用；要拦「任意跳向导航标签」时再配 `config.label_callbacks` 兜底（记得 `JumpException` 原样抛回）。

## 三·七、表驱动落地（无自带线性入口时使用）

> ⚠️ 前置：`linear analyze` **未**报内置线性机制。只有「有调度器但只覆盖主线、角色事件散在地点标签里」（analyze 提示「调度器只覆盖 X / Y 个事件」）时才轮到它；自带入口被它替换就是乱改。

形态（单文件 `default` + `init python` 常量表 + 回调，不改原事件脚本）：

- `default lin_done = []`、`lin_cur = ""`、`lin_pending = ""`
- `LIN_ORDER`：顺序表（唯一手写项）；`LIN_END`：事件出口标签集合；`lin_flag(name)`：label → 它自身完成 flag 的命名映射；回调进表项只记 `lin_cur`，进 `LIN_END` 才 `lin_step`（记账 + 推日期 + 下一项）。

**五条硬经验**：
1. **`LIN_END` 按实测 jump 目标统计**，别凭直觉把 `daystart`/`go*` 也塞进去——事件中途跳过去会被当场切走。
2. **出口才记完成**：入口只写 `lin_cur`；出口 `append` 进 `lin_done`。
3. **切换只在安全点生效**：按钮只写 `lin_pending`，在事件结束/换日标签才真正切换线性开关；点击瞬间跳走会劈断正在播的事件。
4. **沙盒→线性预填容忍幽灵 flag**：按命名规律从原 flag 反推已完成项；全项目从未置 True 的 flag 预填不上，对应事件重播一次属可接受退化。
5. **回调在 `default` 生效前触发**：首行 `if getattr(store, "lin_done", None) is None: return`。

**验收与必交清单**：
- 跑 `linear lint <游戏> --table`（表项存在/重复/完成 flag 真置位/出口覆盖/编号回退/表外钩子漏排，自动识别 `LIN_ORDER`）。
- 交付 `<游戏根>/线性模式事件排列.txt`（序号 / label / 文件:行 / 门控 / 场景首句 / 备注 + 门控表 + 「读在前写在后」flag 清单）：供人眼看顺序、查天数抬升后 `day` 长期固定导致的 `if day ==` 分支、改表前后 diff。脚本从补丁解析表生成，表变重生成。
- 已知边界：表外靠内部 `jump` 续接的后续章节能播但不进 `lin_done`，续播会停在表尾；需精确续播就把该段补进表。

### 三·七·一、场景内分支的三条入口，漏一条就丢一段

回调规则「进了不在表内、又不在跳过集的 label → 跳下一场」。所有**场景内部继续演**的标签都必须进跳过集（`LM_NOREDIRECT`），入口有三类：

| 入口 | 长相 | 漏登记后果 |
|---|---|---|
| 脚本跳转 | `jump sub_branch` | 直接从分支入口被拉走 |
| **落穿** | 上一 label 无 `jump`/`return` 直接落到下 `label` | 演到一半被拉走（整段巷战 QTE 可静默消失） |
| **screen 动作** | `imagebutton ... action Jump("retry")` | 平时看不出，点按钮重试时跳过整场 |

`linear lint --table` 已扫这三类（只算场景内会弹出的屏、滤掉无台词纯导航与沙盒地图噪音）。拿不准某 label 该进跳过集还是顺序表：看它是「场景内继续演（有台词有内跳）」还是「场景结束回导航」。

### 三·七·二、玩家构建与调试构建要分开

目录（Jump 绕过门控与记账）、变量助手（`exec` 改 store）、FF（`eval` 路由 + 循环改 `totaldays` 再回滚）都有副作用，用常量统一关入口而不是删代码：

```renpy
define LM_DEV_UI = False        # 玩家构建：无悬浮按钮/快捷键/FF
default lm_auto = True          # 关掉开关 UI 后默认开线性，否则玩家无法启动线性！
```

要点：
1. 关 UI 就 `lm_auto` 默认 True；screen 外层同时用 `if LM_DEV_UI:` 守卫（防被 Show 出来点空）。
2. 玩家侧逃生开关做在游戏自带 `preferences` 屏里：与现有选项同构的单选（`SetVariable("lm_auto", ...)` + `selected lm_auto` / `selected (not lm_auto)` 双向高亮）。发行版常 `developer=False`，别指望 Shift+O 控制台。
3. 调试时改 `LM_DEV_UI = True` 全套回来。

### 三·七·三、解谜 / QTE 场景：循环不是死锁，要看三处登记

| 观感 | 真实原因 | 处理 |
|---|---|---|
| 反复回同一菜单像卡住 | 失败分支重置状态后 `jump` 回起点（正常设计） | 循环标签放顺序表，失败标签放 `LM_NOREDIRECT` |
| 这段剧情直接没了 | 场景内 jump 目标没登记被回调切走 | 跑 `lm_jump_scan.py` 补登记 |
| 一按 ESC/右键跳场 | `_` 开头标签放行、保护集或 keymap 设置 | 查 `config.keymap` 覆盖与 `suppress_overlay` |

要点：循环体菜单只要有能推进的选项就不是死锁；玩家构建没有「跳过解谜」按钮，**不要把菜单自动选掉**把解谜变随机通过；顺序表无需为解谜特调顺序，只调登记集。

自查（在 `scripts/` 目录下跑，`linear/` 脚本）：
`python linear/lm_verify.py <游戏>`（表完整/顺序/外部依赖/FF 守卫）+ `python linear/lm_jump_scan.py <游戏>`（场景内 jump 劫持扫描；跳过表内目标、跳过集成员、无台词纯导航及入度 ≥ `--fan-in`（默认 4）的调度中心）。

## 三·八、运行时真相：trace 实跑对照

静态 lint 只能证伪（查标签存在、幽灵 flag、出口钩子），**证明不了**实际观看顺序、`totaldays` 单调、门控事件不重播。所以交付必须有一次实跑对照。

`linear trace` 装临时埋点补丁（`game/zzz_linear_trace.rpy`，删文件即还原），走 `config.label_callbacks`（异常回退/串联 7.x `config.label_callback`，不覆盖别人回调），向 `<游戏>/.cache/linear_trace.jsonl` **只追加** JSON 行。

要点：
- 不改游戏状态；`_in_replay` / `main_menu` 跳过；记录 `totaldays`、`day` 等基础类型白名单变量（`_LM_TRACE_VARS`）。
- **读档分段**：新开与读档各写 `{"event":"start"|"load"}`，`--report` 默认只算最后一段（`--all` 看全程）——不分段会把「读档后没播的前半段」误报成未播/顺序错。
- **`JumpException` 原样抛回**；其余异常自禁用；写盘失败自禁用（`basedir` 不可写回退 `savedir`），绝不拖崩游戏。
- `linear trace <游戏> --report` 六个判定：重复播放 / 顺序颠倒（含逆序对数）/ 表外剧情被播 / **`totaldays` 回退**（硬伤）/ `day` 连续停滞 / 未播覆盖（INFO，只代表本线没走到）。退出码 0 无偏差 / 1 有偏差 / 2 无日志，`--json` 给机器。没有顺序表时只做重复与日期判定并明说跳过顺序判定。
- 报告里的行号是第几个 label 事件（同时给顺序表位次「第 N 项」），不是 `.rpy` 行号。
- 局限：只证明这一次走的分支跑对；换路线重跑前备份或清旧日志。

## 五、事件追踪器 / 提示系统

三种社区验证形态：
1. **官方 Event Tracker**（LiL）：遍历事件表 + 按原 flag 改色显示已解锁/已完成，不写攻略文字。
2. **Hint 提示面板**：自定义 screen + 手写条件表显示触发条件文字，满足变绿；纯加 screen 不改事件逻辑、不碰存档，安全可逆。
3. **可接任务清单**：完成一件加新条目，用函数/类封装判定替代散落 `if/elif`。

提示表条目含 `(id, 角色, 标题, 条件表达式, 提示文字)`，用函数按条件判定高亮；若条件用 `eval` 字符串求值，只放人工维护的可信条件并限制命名空间，不拼玩家输入。

## 六、给 AI 的落地顺序

0. `linear analyze <游戏>` 先判路线：有导航层调度器 → 三·六；无调度器纯沙盒 → `linear add`；已有后置手写链 → 下一步验收（注意：只要它当前是实际生效的 Linear 入口，优先原地最小修，不改名替换）。
1. **验收既有链**：`linear lint <游戏> [--chain game/xxx.rpy]`——ERROR（幽灵 flag、目标不存在）多则不宜沿用；WARN（错位、日期算术、重复块）少逐条修。退出码 1 表示查出问题非崩溃。
2. 纯沙盒 `linear add <游戏>` 生成补丁；事件顺序仍要读调度 label 的 if/elif 链梳理。
3. **先最小链实机抽测**（主线 + 1~2 条角色链）再扩展，不一次全量排线。
4. 时间变量统一走单一 `lin_advance`（适配本作 `day/week/time/totaldays` 编码），不多处赋值。
5. 游戏自带 lint（查 `jump` 目标不存在等编译期问题）+ `linear lint` 复核。
6. `linear trace` 装埋点实走一条主线 → `--report`；绿了才算「这条线这次跑对」，其它分支另跑。

**反模式清单（都翻过车）**：

| 反模式 | 后果 | 正确做法 |
|---|---|---|
| 手抄上百块 `if flag==False → jump` 平行链 | 编号错位、幽灵 flag、重复块 | 导航层接管（三·六） |
| 每块自己 `show <weekday>` 改贴图 | `totaldays` 与贴图不一致 | 交给作者 `go*`，单一日期函数 |
| 给每个事件建镜像完成 flag | 与事件原 flag 不同步 → 重播 | 读作者原有 flag |
| 把后置手写链当原生自带直接用 | analyze 说自带实则满是缺陷 | 先 `linear lint` 验收，入口在原地修 |
| `jump` 硬接章节绕开调度循环 | 章末绕开链直接进下一章 | 交接也走调度器/统一循环 |
| `lint` 全绿直接交付 | 乱序/重播/日期不动静态全隐身 | `linear trace --report` 实跑对照 |
| 跳过日程后两段梦/章节交接直接相接 | 刚醒又遇幻觉，节奏断裂 | 交接处补纯旁白过渡标签（不改 flag，登记跳过集，见 7.2） |
| 把单人/后宫取舍写成强制跳转 | 替玩家定线、改原生结局 | 查原生分流 flag；无分流只预留开关（7.3） |

## 七、事件排列 txt 之后：顺序分析与线性化定稿步骤

> 前置：补丁顺序表和 `<游戏根>/线性模式事件排列.txt` 已生成。流程：**分析 → 排序定稿 → 补丁落地 → 静态校验 → 运行时对照**。不要直接在 txt 草稿上改补丁。

### 7.1 先跑工具把事实摊开

| 步 | 动作（CLI 子命令 `linear` 或直接跑 `scripts/linear/` 下脚本） | 产出 |
|----|------|------|
| ① 机制体检 | `renpy-tools-cli.py linear analyze <游戏>` | 自带机制/调度器/候选剧情标签与路线建议 |
| ② 静态 lint | `linear lint <游戏> --table --txt 线性模式事件排列.txt`（经 CLI `linear` 透传或 `linear_mode.py`） | 表结构/flag/出口/编号检查 + 重生成 txt |
| ③ 表式专项 | `python linear/lm_verify.py <游戏>` | 结构完整 / 顺序 hazard / 外部依赖 / FF 守卫 |
| ④ jump 扫描 | `python linear/lm_jump_scan.py <游戏>` | 场景体内 jump 是否被回调劫持 |
| ⑤ 运行时对照 | `linear trace <游戏>` → 实跑主线 → `--report` | 重播 / 乱序 / 表外剧情 / 日期回退与停滞 |

（③④ 在 `renpy/scripts` 目录下执行，或写全 `scripts/linear/` 路径；具体子命令透传参数以 `renpy-tools-cli.py linear --help` 为准。）

### 7.2 顺序分析要点（对照原生调度器逐条过 txt）

1. 依赖从调度 label 的 if/elif 链读，不另造条件表。
2. **累加型剧情 flag 不可预置**：前置剧情必须先播置位；只补数值（好感/天数），不补累加剧情 flag。
3. **跨角色前置先排**：A 弧要求 B 弧 intro 已置位时，把 B 的 intro 前移到 A 链前。
4. **梦/章节交接留缓冲**：原生隔日程循环，跳日程后直接相接会像刚醒又遇幻觉——补纯旁白过渡标签（不改 flag），并登记跳过集防被切走。
5. **主线不被支线打断**：主线弧集中成段，支线按初见 → 好感门控 → 收尾分段排。
6. **天数抬升后的星期固定**：补偿表只升不降，天数抬上去后 `day` 可能长期固定；凡有 `if day ==` 分支的点出来确认固定走的一支可接受。
7. **读在前 / 写在后**：标为 hazard 的逐条判是有意变体还是顺序错；可接受的写进补丁 header，不可接受的调顺序。

### 7.3 单人 / 后宫模式选项位

- 先看原生是否已有路线/结局分流 flag（`ending`/`route`/`harem` 变量或结局菜单）。
  - **已有分流**：按路线各排一份表（或表项带 route 标注），门控/路由按路线补；菜单照常给玩家选，不替玩家定线。
  - **无分流**：不新增恋爱取舍，差异只体现在支线角色场景收录与否；需扩展时预留一个跟随原生的模式开关变量。
- 不做：把后宫事件从单人线硬删成空壳、强制跳转选谁、预置改变原生结局的 flag。
- 模式开关做成 preferences 屏内与原生同构的单选 + `selected` 高亮。

### 7.4 沙盒推进改线性：节奏与日期适配

- 有 `daypassage`/`weekdaylunch` 调度链走三·六；日期只从单一 `lin_advance` 写，星期贴图交给作者标签。
- 好感冻结用门前补偿表补数值，纯攒数值小事件不进表。
- 先最小链（主线 + 1–2 角色链）实机抽测再扩展。
- 交付物 = 补丁 `.rpy` + 游戏根 `线性模式事件排列.txt`；过程产物落 `.cache/<日期>_<任务>/`，不进 `game/`。

### 7.5 校验回归（补丁改动后必跑）

`lm_verify.py`（外部依赖须为 0）→ `lm_jump_scan.py` → `linear lint --table --txt`（复核 + 重生成 txt）→ `linear trace --report`（看日期回退/乱序/表外）→ 游戏自带 lint（抓 `jump` 目标不存在）。

## 八、线性化社区预警（真实玩家 bug 对照表）

| 预警 | 后果 | 对策 |
|------|------|------|
| 事件乱序触发 | 剧情矛盾、支线缺失 | 梳理调度 if 链依赖，前置支线先排 |
| 未维护 day/星期计数 | 星期事件无限循环 softlock | 日期由单一推进函数明确递增 |
| 完成 flag 漏设 | 同一事件重复播放 | 每个事件播完必须置位原 flag |
| 完成标记打在入口 | 中途退出 → 该事件被永久跳过 | 入口只记当前，出口才记账（两种出口都覆盖） |
| 数值门控无补偿 | 没达标也播后续事件 / 卡住 | 二进制 flag 与数值分开，数值统一补偿 |
| 切回 sandbox 状态对不上 | 存档进度错乱 | 双模式共享同一套原完成 flag |

**命名规律**：部分游戏（如 LiL）场景 label 名与完成变量名相同——可按 `label 名 → 同名变量` 自动枚举，不必手写映射表；但别假定所有游戏都满足，以源码核实为准。
